"""JNI analysis of one native library.

Confidence levels (used everywhere in the reports):
  Confirmed        an exported Java_* symbol (binding by name is defined by the JNI specification), or a
                   RegisterNatives table entry whose (name, signature) matches exactly ONE native method of a
                   DEX class AND that class' name string is referenced by the very code that references the table
                   and calls RegisterNatives (static cross-reference; x86-64 and AArch64 only).
  Strong Evidence  a complete JNINativeMethod entry (name + valid JNI signature + function pointer inside executable
                   code) found in a table, plus either a unique DEX match or a RegisterNatives call in JNI_OnLoad -
                   but without the cross-reference proof above.
  Candidate        partial evidence only (several DEX classes fit, only class-like strings exist, a RegisterNatives
                   call site outside JNI_OnLoad, ...).
  Unknown          the library shows signs of dynamic registration but nothing could be recovered.
Nothing is ever invented: when the Java class cannot be derived from evidence it is reported as null."""
import bisect
import re
import struct
import time

from .elfinfo import Elf, ElfError

REGISTER_NATIVES_INDEX = 215          # position of RegisterNatives in the JNINativeInterface function table
NAME_RE = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]{0,100}$")
SIG_RE = re.compile(r"^\((?:\[*(?:[BCDFIJSZ]|L[^;()\[]+;))*\)\[*(?:[BCDFIJSZV]|L[^;()\[]+;)$")
CLASS_STR_RE = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*(?:/[A-Za-z0-9_$]+)+$")
FRAMEWORK_PREFIX = ("android/", "java/", "javax/", "dalvik/", "libcore/", "kotlin/", "org/json/", "org/w3c/")
HINT_WORDS = ("menu", "imgui", "overlay", "floating", "hack", "cheat", "mod", "settings", "config", "egl", "gles",
              "surface", "touch", "input", "dialog", "bridge")


# ============================================================ JNI name mangling
def mangle(text: str) -> str:
    """JNI mangling of a class path ('a/b/C'), a method name or an argument signature (JNI spec, 'Resolving native method names')."""
    out = []
    for ch in text:
        if ch == "/":
            out.append("_")
        elif ch == "_":
            out.append("_1")
        elif ch == ";":
            out.append("_2")
        elif ch == "[":
            out.append("_3")
        elif ch.isascii() and ch.isalnum():
            out.append(ch)
        else:
            for cu in struct.unpack("<%dH" % (len(ch.encode("utf-16-le")) // 2), ch.encode("utf-16-le")):
                out.append("_0%04x" % cu)
    return "".join(out)


def jni_symbol(fqcn: str, method: str, arg_sig: str = None) -> str:
    """The exported symbol name the VM would look for.  `arg_sig` is the part between '(' and ')' (long form only)."""
    s = "Java_" + mangle(fqcn.replace(".", "/")) + "_" + mangle(method)
    if arg_sig is not None:
        s += "__" + mangle(arg_sig)
    return s


def split_descriptors(sig: str):
    """'ILjava/lang/String;[I' -> ['I', 'Ljava/lang/String;', '[I'] (None if malformed)."""
    out, i = [], 0
    while i < len(sig):
        j = i
        while j < len(sig) and sig[j] == "[":
            j += 1
        if j >= len(sig):
            return None
        if sig[j] == "L":
            k = sig.find(";", j)
            if k < 0:
                return None
            j = k
        elif sig[j] not in "BCDFIJSZ":
            return None
        out.append(sig[i:j + 1])
        i = j + 1
    return out


def decode_jni_symbol(sym: str):
    """Decode 'Java_...' following the JNI escape rules (_1 '_', _2 ';', _3 '[', _0XXXX UTF-16 unit, '_' = '/').
    Returns None when `sym` is not a Java_ symbol.  The class/method split is the last single '_' before the optional
    '__' overload suffix; where a name starts with a digit 0-3 the encoding is inherently ambiguous - callers should
    confirm against the DEX (mangle(class, method) == symbol), which is exact."""
    if not sym.startswith("Java_") or len(sym) <= 5:
        return None
    s = sym[5:]
    parts, cur, escapes, units = [], [], [], []
    i = 0

    def flush_units():
        if units:
            cur.append(struct.pack("<%dH" % len(units), *units).decode("utf-16-le", "replace"))
            units.clear()
    while i < len(s):
        c = s[i]
        if c != "_":
            flush_units()
            cur.append(c)
            i += 1
            continue
        n = s[i + 1] if i + 1 < len(s) else ""
        if n in ("1", "2", "3"):
            flush_units()
            cur.append({"1": "_", "2": ";", "3": "["}[n])
            escapes.append("_" + n)
            i += 2
        elif n == "0" and re.fullmatch(r"[0-9a-fA-F]{4}", s[i + 2:i + 6] or ""):
            units.append(int(s[i + 2:i + 6], 16))
            escapes.append(s[i:i + 6])
            i += 6
        else:
            flush_units()
            parts.append("".join(cur))
            cur = []
            i += 1
    flush_units()
    parts.append("".join(cur))
    boundary = next((k for k, p in enumerate(parts) if p == "" and k >= 2), None)
    head = parts[:boundary] if boundary is not None else parts
    sigparts = parts[boundary + 1:] if boundary is not None else None
    if len(head) < 2 or any(p == "" for p in head):
        return None
    method = head[-1]
    cls_parts = head[:-1]
    fqcn = ".".join(cls_parts)
    arg_sig = "/".join(sigparts) if sigparts is not None else None
    return {"symbol": sym, "package": ".".join(cls_parts[:-1]), "class": cls_parts[-1], "fqcn": fqcn,
            "method": method, "overloaded": sigparts is not None, "arg_signature": arg_sig,
            "arg_types": (split_descriptors(arg_sig) if arg_sig else []) if sigparts is not None else None,
            "escapes": escapes,
            "ambiguous": bool(re.search(r"__[0-3]", s))}


# ============================================================ code scanning
def _rn_offset(elf):
    return REGISTER_NATIVES_INDEX * elf.ptr


def find_register_natives_sites(elf, deadline=None):
    """Instruction sites that load the RegisterNatives entry (slot 215) out of a JNIEnv function table.
    Returns [{"address": int, "kind": str}].  A hit is an *indication*, not a proof (see module doc)."""
    sites = []
    off = _rn_offset(elf)
    m = elf.machine
    for va, fo, ln in elf.exec_ranges():
        blob = elf.data[fo:fo + ln]
        if m == 183:      # AArch64: LDR Xt, [Xn, #1720]   (0xF9435C00 | Rn<<5 | Rt)
            for x in re.finditer(rb"[\x00-\xff][\x5c-\x5f]\x43\xf9", blob):
                if x.start() % 4 == 0:
                    sites.append({"address": va + x.start(), "kind": "arm64 ldr [xN,#0x6b8]"})
        elif m == 40:     # ARM: A32 LDR Rt,[Rn,#0x35c] and T32 LDR.W Rt,[Rn,#0x35c]
            for x in re.finditer(rb"\x5c[\x03\x13\x23\x33\x43\x53\x63\x73\x83\x93\xa3\xb3\xc3\xd3\xe3\xf3][\x90-\x9f][\x05\x15\x25\x35\x45\x55\x65\x75\x85\x95\xa5\xb5\xc5\xd5\xe5\xf5]", blob):
                if x.start() % 4 == 0:
                    sites.append({"address": va + x.start(), "kind": "arm32 ldr [rN,#0x35c]"})
            for x in re.finditer(rb"[\xd0-\xdf]\xf8\x5c[\x03\x13\x23\x33\x43\x53\x63\x73\x83\x93\xa3\xb3\xc3\xd3\xe3\xf3]", blob):
                if x.start() % 2 == 0:
                    sites.append({"address": va + x.start() + 1, "kind": "thumb2 ldr.w [rN,#0x35c]"})
        elif m in (62, 3):   # x86-64 (0x6b8) / x86 (0x35c): mov/call/jmp with a disp32 of the slot offset
            disp = struct.pack("<I", off)
            for x in re.finditer(re.escape(disp), blob):
                i = x.start()
                ok = False
                if i >= 2 and blob[i - 2] in (0x8B, 0xFF) and blob[i - 1] & 0xC0 == 0x80 and blob[i - 1] & 7 != 4:
                    ok = blob[i - 2] == 0x8B or (blob[i - 1] >> 3) & 7 in (2, 4)
                    start = i - 2
                elif i >= 3 and blob[i - 3] in (0x8B, 0xFF) and blob[i - 2] & 0xC7 == 0x84:
                    ok = blob[i - 3] == 0x8B or (blob[i - 2] >> 3) & 7 in (2, 4)
                    start = i - 3
                if ok:
                    sites.append({"address": va + start, "kind": "x86 mov/call [reg+0x%x]" % off})
        if deadline and time.monotonic() > deadline:
            break
    return sites


def code_refs(elf, start, end):
    """Addresses that code in [start, end) points at, for x86-64 (RIP-relative LEA) and AArch64 (ADRP+ADD).
    Other architectures: empty set (the caller then cannot reach 'Confirmed')."""
    out = set()
    o = elf.v2o(start)
    if o is None:
        return out
    blob = elf.data[o:o + max(0, end - start)]
    if elf.machine == 62:
        for x in re.finditer(rb"[\x48\x4c]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]", blob):
            p = x.start()
            if p + 7 <= len(blob):
                disp = struct.unpack_from("<i", blob, p + 3)[0]
                out.add(start + p + 7 + disp)
    elif elf.machine == 183:
        recent = {}
        for idx in range(len(blob) // 4):
            w = struct.unpack_from("<I", blob, idx * 4)[0]
            pc = start + idx * 4
            if w & 0x9F000000 == 0x90000000:                        # ADRP
                imm = ((w >> 5) & 0x7FFFF) << 2 | ((w >> 29) & 3)
                if imm & (1 << 20):
                    imm -= 1 << 21
                recent[w & 31] = ((pc & ~0xFFF) + (imm << 12), idx)
            elif w & 0xFFC00000 in (0x91000000, 0x91400000):        # ADD Xd, Xn, #imm12{, lsl #12}
                rn = (w >> 5) & 31
                if rn in recent and idx - recent[rn][1] <= 8:
                    imm12 = (w >> 10) & 0xFFF
                    if w & 0x400000:
                        imm12 <<= 12
                    out.add(recent[rn][0] + imm12)
    return out


# ============================================================ JNINativeMethod tables
def find_native_tables(elf, deadline=None):
    """Recover {name, signature, fnPtr} triples (JNINativeMethod arrays) from the data segments, using the
    relocated pointer values.  Returns [{"address", "entries": [...]}] sorted by address."""
    slots, _imports, _info = elf.relocations()
    ptr = elf.ptr

    def val(a):
        v = slots.get(a)
        return v if v is not None else elf.word_v(a)
    if slots:
        candidates = sorted(slots)
    else:
        candidates = []
        for va, _fo, ln in elf.data_ranges():
            candidates.extend(range(va, va + ln - 3 * ptr + 1, ptr))
            if len(candidates) > 4_000_000:
                break
    found = {}
    for n, a in enumerate(candidates):
        if deadline and n % 5000 == 0 and time.monotonic() > deadline:
            break
        pn = val(a)
        if not pn:
            continue
        name = elf.cstr_v(pn, 128)
        if not name or not NAME_RE.fullmatch(name.decode("latin-1")):
            continue
        ps = val(a + ptr)
        sg = elf.cstr_v(ps, 400) if ps else None
        if not sg or not SIG_RE.fullmatch(sg.decode("latin-1")):
            continue
        fp = val(a + 2 * ptr)
        if not fp:
            continue
        fn = fp & ~1 if elf.machine == 40 else fp
        if not elf.in_exec(fn):
            continue
        found[a] = {"slot": a, "name": name.decode("latin-1"), "signature": sg.decode("latin-1"),
                    "function": fn, "thumb": bool(elf.machine == 40 and fp & 1)}
    tables, cur = [], None
    for a in sorted(found):
        if cur and a == cur["entries"][-1]["slot"] + 3 * ptr:
            cur["entries"].append(found[a])
        else:
            cur = {"address": a, "entries": [found[a]]}
            tables.append(cur)
    return tables


# ============================================================ DEX cross-check helper
class DexNativeIndex:
    """What the analyzer knows from DEX about native methods: used to name the Java class of a native function."""

    def __init__(self, classes=()):
        self.by_name = {}
        self.class_names = set()
        for c in classes:
            self.class_names.add(c.name)
            for m in c.native_methods:
                self.by_name.setdefault(m.name, []).append({"class": c.name, "proto": m.proto, "dex": c.dex_name,
                                                            "descriptor": c.descriptor})

    def match(self, name, proto):
        return [x for x in self.by_name.get(name, []) if x["proto"] == proto]

    def match_symbol(self, symbol):
        """All (class, native method) pairs whose JNI mangling equals `symbol` (exact: resolves decode ambiguity)."""
        out = []
        for name, lst in self.by_name.items():
            for x in lst:
                short = jni_symbol(x["class"], name)
                if symbol == short:
                    out.append(dict(x, form="short"))
                elif symbol.startswith(short + "__"):
                    args = x["proto"][1:x["proto"].index(")")]
                    if symbol == jni_symbol(x["class"], name, args):
                        out.append(dict(x, form="long"))
        return out


# ============================================================ library analysis
def _func_at(funcs, starts, addr):
    i = bisect.bisect_right(starts, addr) - 1
    if i < 0:
        return None
    f = funcs[i]
    base = f.value & ~1
    if f.size and addr >= base + f.size:
        return None
    return f


def analyze_library(data: bytes, name="lib.so", dex_index=None, budget_seconds=120, deep=True):
    """Full report for one library (a dict, JSON-serialisable).  Never raises for malformed input."""
    deadline = time.monotonic() + budget_seconds
    rep = {"name": name, "size": len(data), "limitations": []}
    try:
        elf = Elf(data)
    except ElfError as e:
        rep.update({"supported": False, "error": str(e)})
        return rep
    except (struct.error, IndexError, ValueError, OverflowError) as e:
        rep.update({"supported": False, "error": "malformed ELF: %s" % e})
        return rep
    try:
        return _analyze(elf, rep, dex_index, deadline, deep)
    except (struct.error, IndexError, ValueError, OverflowError, MemoryError) as e:
        rep.update({"supported": True, "abi": elf.abi, "error": "analysis stopped by malformed data: %s" % e})
        return rep


def _analyze(elf, rep, dex_index, deadline, deep=True):
    dyn = elf.dynsyms()
    stat = elf.symtab()
    rep.update({
        "supported": elf.abi != "unknown", "abi": elf.abi, "machine": elf.machine_name, "bits": elf.bits,
        "elf_type": {2: "EXEC", 3: "DYN"}.get(elf.e_type, str(elf.e_type)),
        "soname": elf.dynamic.get("soname"), "needed": elf.dynamic.get("needed"),
        "has_section_headers": bool(elf.sections), "symbols_source": getattr(elf, "dynsym_source", "none"),
        "static_symbols": len(stat), "stripped": not stat,
    })
    if elf.abi == "unknown":
        rep["limitations"].append("unsupported machine type: only ARM64, ARMv7, x86 and x86-64 are analysed")
    if not elf.sections:
        rep["limitations"].append("no usable section headers: symbols were read through PT_DYNAMIC; section names unavailable")
    exports = [s for s in dyn if s.defined and s.name]
    imports = sorted({s.name for s in dyn if not s.defined and s.name})
    rep["exports"] = {"count": len(exports), "functions": [s.as_dict() for s in exports if s.type in ("FUNC", "GNU_IFUNC")][:5000],
                      "other_count": sum(1 for s in exports if s.type not in ("FUNC", "GNU_IFUNC"))}
    rep["imports"] = {"count": len(imports), "names": imports[:5000]}
    rep["static_symbol_names_sample"] = [s.name for s in stat if s.name and s.defined][:200]

    # ---- exported Java_* symbols
    jni_exports = []
    seen = set()
    for s in list(dyn) + list(stat):
        if s.defined and s.name.startswith("Java_") and s.name not in seen:
            seen.add(s.name)
            d = decode_jni_symbol(s.name)
            entry = {"symbol": s.name, "address": s.value, "size": s.size, "table": "dynsym" if s.dynamic else "symtab"}
            if d is None:
                entry.update({"decoded": None, "confidence": "Candidate",
                              "evidence": ["symbol starts with Java_ but could not be decoded as JNI name"]})
            else:
                entry["decoded"] = d
                entry["confidence"] = "Confirmed"
                entry["evidence"] = ["exported symbol %s in %s (JNI binds by name)" % (s.name, "dynsym" if s.dynamic else "symtab")]
                if dex_index is not None:
                    hits = dex_index.match_symbol(s.name)
                    entry["dex_match"] = [{"class": h["class"], "dex": h["dex"], "form": h["form"], "signature": h["proto"]} for h in hits]
                    if len(hits) == 1:
                        entry["decoded"]["fqcn_verified_by_dex"] = hits[0]["class"]
                        entry["decoded"]["fqcn"] = hits[0]["class"]
                        entry["decoded"]["signature_verified_by_dex"] = hits[0]["proto"]
                        entry["evidence"].append("re-mangling DEX class %s and signature %s reproduces the symbol exactly" % (hits[0]["class"], hits[0]["proto"]))
                    else:
                        entry["evidence"].append("no DEX native method re-mangles to this symbol (class may live in another APK/DEX or decode is ambiguous)")
            jni_exports.append(entry)
    rep["jni_exports"] = jni_exports

    # ---- JNI_OnLoad
    funcs = elf.all_function_symbols()
    starts = [f.value & ~1 for f in funcs]
    onload = next((s for s in list(dyn) + list(stat) if s.defined and s.name == "JNI_OnLoad"), None)
    onunload = next((s for s in dyn if s.defined and s.name == "JNI_OnUnload"), None)
    rep["jni_onload"] = ({"present": True, "address": onload.value & ~1, "size": onload.size, "thumb": bool(elf.machine == 40 and onload.value & 1),
                          "exported_dynamic": onload.dynamic} if onload else {"present": False})
    rep["jni_onunload_present"] = bool(onunload)
    on_start = onload.value & ~1 if onload else None
    on_end = (on_start + (onload.size or 0x800)) if onload else None

    rep["native_methods"] = [{"how": "exported Java_* symbol", "class": (j["decoded"] or {}).get("fqcn"), "method": (j["decoded"] or {}).get("method"),
                              "signature": ((j["decoded"] or {}).get("signature_verified_by_dex") or (j.get("dex_match", [{}])[0].get("signature") if len(j.get("dex_match", [])) == 1 else None)) if str((j["decoded"] or {}).get("signature_verified_by_dex") or (j.get("dex_match", [{}])[0].get("signature") if len(j.get("dex_match", [])) == 1 else "")).startswith("(") else None,
                              "arg_signature": (j["decoded"] or {}).get("arg_signature"), "address": j["address"],
                              "confidence": j["confidence"], "symbol": j["symbol"]} for j in jni_exports]
    if not deep:
        rep["deep"] = False
        rep["limitations"].append("shallow analysis (symbols and Java_* exports only); RegisterNatives/strings not examined for this library")
        return rep
    rep["deep"] = True

    # ---- RegisterNatives
    sites = find_register_natives_sites(elf, deadline)
    for s in sites:
        f = _func_at(funcs, starts, s["address"])
        s["function"] = f.name if f else None
        s["in_jni_onload"] = bool(onload and on_start <= s["address"] < on_end)
    tables = find_native_tables(elf, deadline)
    class_strings = []
    hints = set()
    str_addr = {}
    for va, st in elf.strings():
        low = st.lower()
        if CLASS_STR_RE.match(st) and 5 <= len(st) <= 200:
            class_strings.append((va, st))
            str_addr[st] = va
        for w in HINT_WORDS:
            if w in low and len(hints) < 300 and len(st) < 120:
                hints.add(st)
    lib_classes = {st for _, st in class_strings}
    onload_sites = [s for s in sites if s["in_jni_onload"]]
    rep["register_natives"] = {
        "call_sites_total": len(sites),
        "call_sites_in_jni_onload": len(onload_sites),
        "call_sites": sites[:200],
        "note": "A RegisterNatives call site is detected by the machine instruction that loads slot 215 of the JNIEnv function table; "
                "it is an indication, not proof." if sites else "No instruction loading the RegisterNatives slot was found.",
        "relocation_info": elf.relocations()[2],
    }

    # which code references which table / class string
    xref_funcs = {}
    if elf.machine in (62, 183):
        spans = []
        for s in sites:
            f = _func_at(funcs, starts, s["address"])
            if f:
                spans.append((f.value & ~1, (f.value & ~1) + (f.size or 0x800)))
            else:
                spans.append((max(s["address"] - 0x400, 0), s["address"] + 0x400))
        if onload:
            spans.append((on_start, on_end))
        for sp in set(spans):
            xref_funcs[sp] = code_refs(elf, *sp)

    exported_by_method = {}
    for exported in jni_exports:
        decoded = exported.get("decoded")
        if decoded and decoded.get("method") and decoded.get("fqcn"):
            exported_by_method.setdefault(decoded["method"], []).append(decoded)

    registered = []
    for t in tables:
        tbl_addr = t["address"]
        for e in t["entries"]:
            rec = {"native_method": e["name"], "signature": e["signature"], "function_address": e["function"],
                   "table_address": tbl_addr, "class": None, "class_candidates": [], "evidence": [
                       "JNINativeMethod-shaped entry at 0x%x: name string, valid JNI signature, function pointer into executable code" % e["slot"]]}
            f = _func_at(funcs, starts, e["function"])
            if f:
                rec["function_symbol"] = f.name
            matches = dex_index.match(e["name"], e["signature"]) if dex_index is not None else []
            in_lib = [m for m in matches if m["class"].replace(".", "/") in lib_classes]
            arg_descriptor = e["signature"][1:e["signature"].find(")")]
            export_hits = []
            for decoded in exported_by_method.get(e["name"], []):
                if decoded.get("overloaded") and decoded.get("arg_signature") != arg_descriptor:
                    continue
                export_hits.append(decoded)
            referenced_by_table_code = set()
            reg_code = False
            for (a, b), refs in xref_funcs.items():
                if tbl_addr in refs or e["slot"] in refs:
                    reg_code = any(a <= s["address"] < b for s in sites)
                    referenced_by_table_code |= {st for st, va in str_addr.items() if va in refs}
            conf = "Candidate"
            if len(matches) == 1:
                m = matches[0]
                rec["class"] = m["class"]
                rec["class_source_dex"] = m["dex"]
                rec["evidence"].append("DEX class %s declares native %s%s (unique match)" % (m["class"], e["name"], e["signature"]))
                if m["class"].replace(".", "/") in referenced_by_table_code and reg_code:
                    conf = "Confirmed"
                    rec["evidence"].append("the code that references this table and calls RegisterNatives also references the string '%s' (static cross-reference)" % m["class"].replace(".", "/"))
                elif onload_sites or reg_code:
                    conf = "Strong Evidence"
                    rec["evidence"].append("library calls RegisterNatives (%s) but the table/class cross-reference could not be proven%s" % (
                        "in JNI_OnLoad" if onload_sites else "elsewhere",
                        "" if elf.machine in (62, 183) else " (cross-referencing is implemented for x86-64 and AArch64 only)"))
                    if m["class"].replace(".", "/") in lib_classes:
                        rec["evidence"].append("class name string '%s' is present in the library" % m["class"].replace(".", "/"))
                else:
                    conf = "Candidate"
                    rec["evidence"].append("no RegisterNatives call site found: the table may be unused or registered by obfuscated code")
            elif len(export_hits) == 1 and (
                not matches or any(m["class"] == export_hits[0]["fqcn"] for m in matches)
            ):
                decoded = export_hits[0]
                rec["class"] = decoded["fqcn"]
                rec["evidence"].append(
                    "same ELF exports %s, whose JNI name resolves to %s.%s; matching method name/signature is present in the RegisterNatives table"
                    % (next(j["symbol"] for j in jni_exports if j.get("decoded") == decoded),
                       decoded["fqcn"], decoded["method"])
                )
                if matches:
                    rec["class_candidates"] = [m["class"] for m in matches]
                conf = "Strong Evidence"
            elif len(matches) > 1:
                rec["class_candidates"] = [m["class"] for m in matches]
                if len(in_lib) == 1 and onload_sites:
                    rec["class"] = in_lib[0]["class"]
                    conf = "Strong Evidence"
                    rec["evidence"].append("%d DEX classes declare this native method; only %s has its name string inside the library" % (len(matches), in_lib[0]["class"]))
                else:
                    rec["evidence"].append("%d DEX classes declare native %s%s: class not determined" % (len(matches), e["name"], e["signature"]))
            else:
                rec["class_candidates"] = sorted(lib_classes - {c for c in lib_classes if c.startswith(FRAMEWORK_PREFIX)})[:20]
                rec["evidence"].append("no DEX native method with this name and signature%s: Java class unknown" % (
                    "" if dex_index is not None else " (no DEX supplied)"))
                conf = "Strong Evidence" if onload_sites else "Candidate"
                if conf == "Strong Evidence":
                    rec["evidence"].append("RegisterNatives is called in JNI_OnLoad; entry itself is a complete name+signature+function triple")
            rec["confidence"] = conf
            registered.append(rec)
    rep["register_natives"]["tables"] = [{"address": t["address"], "entries": len(t["entries"])} for t in tables]
    rep["registered_methods"] = registered
    if sites and not tables:
        rep["register_natives"]["status"] = "Unknown"
        rep["register_natives"]["status_detail"] = ("RegisterNatives is called (%s) but no JNINativeMethod table could be recovered: "
                                                    "tables may be built at runtime, encrypted, or use relocations this reader does not support" %
                                                    ("in JNI_OnLoad" if onload_sites else "outside JNI_OnLoad"))
        rep["limitations"].append("dynamic registration suspected but not resolvable statically; use runtime tracing (e.g. Frida hooking RegisterNatives) to confirm")
    elif tables:
        rank = {"Confirmed": 3, "Strong Evidence": 2, "Candidate": 1}
        rep["register_natives"]["status"] = max((r["confidence"] for r in registered), key=lambda c: rank.get(c, 0))
    else:
        rep["register_natives"]["status"] = "None found" if not jni_exports else "Not used (Java_ symbols present)"
    if not jni_exports and not tables and not sites:
        rep["limitations"].append("no Java_* symbol, no JNINativeMethod table and no RegisterNatives instruction found: "
                                  "the library may be packed/encrypted, or not a JNI library")
    rep["class_name_strings"] = {"count": len(class_strings),
                                 "app_like": [st for _, st in class_strings if not st.startswith(FRAMEWORK_PREFIX)][:300],
                                 "framework_like": [st for _, st in class_strings if st.startswith(FRAMEWORK_PREFIX)][:100],
                                 "note": "strings shaped like JNI class names; hints only - not evidence of registration"}
    rep["hint_strings"] = sorted(hints)[:150]
    # unified view of every native method the library is known/suspected to implement
    methods = []
    for j in jni_exports:
        d = j.get("decoded")
        methods.append({"how": "exported Java_* symbol", "class": d["fqcn"] if d else None, "method": d["method"] if d else None,
                        "signature": d.get("arg_signature") if d else None, "address": j["address"],
                        "confidence": j["confidence"], "symbol": j["symbol"]})
    for r in registered:
        methods.append({"how": "RegisterNatives table", "class": r["class"], "method": r["native_method"], "signature": r["signature"],
                        "address": r["function_address"], "confidence": r["confidence"], "class_candidates": r["class_candidates"]})
    rep["native_methods"] = methods
    if time_exceeded(deadline):
        rep["limitations"].append("time budget exhausted: results may be partial")
        rep["partial"] = True
    return rep


def time_exceeded(deadline):
    return time.monotonic() > deadline