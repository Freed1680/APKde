"""A small, defensive ELF reader for Android native libraries (little-endian, ELF32 / ELF64).

It works WITHOUT section headers (packed / hand-stripped libraries often drop them): symbols are then found
through PT_DYNAMIC (DT_SYMTAB / DT_STRTAB with the symbol count taken from DT_HASH or DT_GNU_HASH).
Relocations are read for RELA, REL, RELR and the Android packed format (APS2), because the JNINativeMethod
tables used by RegisterNatives are only readable once the relative relocations have been applied."""
import re
import struct

MACHINES = {183: ("arm64-v8a", "AArch64"), 40: ("armeabi-v7a", "ARM"), 3: ("x86", "x86"), 62: ("x86_64", "x86-64")}
PT_LOAD, PT_DYNAMIC = 1, 2
PF_X, PF_W, PF_R = 1, 2, 4
SHT_SYMTAB, SHT_DYNSYM = 2, 11
STT = {0: "NOTYPE", 1: "OBJECT", 2: "FUNC", 3: "SECTION", 4: "FILE", 5: "COMMON", 6: "TLS", 10: "GNU_IFUNC"}
STB = {0: "LOCAL", 1: "GLOBAL", 2: "WEAK"}

# relocation types that are "base + addend" (RELATIVE) and "symbol + addend" (ABS), per machine
RELATIVE = {183: 1027, 40: 23, 3: 8, 62: 8}
ABS = {183: 257, 40: 2, 3: 1, 62: 1}
GLOB_DAT = {183: 1025, 40: 21, 3: 6, 62: 6}
JUMP_SLOT = {183: 1026, 40: 22, 3: 7, 62: 7}

D_NEEDED, D_PLTRELSZ, D_HASH, D_STRTAB, D_SYMTAB, D_RELA, D_RELASZ, D_STRSZ, D_SYMENT, D_SONAME = 1, 2, 4, 5, 6, 7, 8, 10, 11, 14
D_REL, D_RELSZ, D_PLTREL, D_JMPREL, D_RELRSZ, D_RELR = 17, 18, 20, 23, 35, 36
D_GNU_HASH = 0x6FFFFEF5
D_ANDROID_REL, D_ANDROID_RELSZ, D_ANDROID_RELA, D_ANDROID_RELASZ = 0x6000000F, 0x60000010, 0x60000011, 0x60000012


class ElfError(Exception):
    pass


class Sym:
    __slots__ = ("name", "value", "size", "type", "bind", "shndx", "dynamic")

    def __init__(self, name, value, size, info, shndx, dynamic):
        self.name, self.value, self.size = name, value, size
        self.type = STT.get(info & 0xF, str(info & 0xF))
        self.bind = STB.get(info >> 4, str(info >> 4))
        self.shndx = shndx
        self.dynamic = dynamic

    @property
    def defined(self):
        return self.shndx != 0

    def as_dict(self):
        return {"name": self.name, "address": self.value, "size": self.size, "type": self.type, "bind": self.bind}


class Elf:
    def __init__(self, data: bytes):
        self.data = data
        d = data
        if len(d) < 52 or d[:4] != b"\x7fELF":
            raise ElfError("not an ELF file")
        cls, endian = d[4], d[5]
        if cls not in (1, 2):
            raise ElfError("invalid ELF class %d" % cls)
        if endian != 1:
            raise ElfError("big-endian ELF is not supported (Android ABIs are little-endian)")
        self.is64 = cls == 2
        self.ptr = 8 if self.is64 else 4
        self.bits = 64 if self.is64 else 32
        try:
            if self.is64:
                (self.e_type, self.machine, _v, self.entry, self.phoff, self.shoff, _fl, _eh, self.phentsize, self.phnum,
                 self.shentsize, self.shnum, self.shstrndx) = struct.unpack_from("<HHIQQQIHHHHHH", d, 16)
            else:
                (self.e_type, self.machine, _v, self.entry, self.phoff, self.shoff, _fl, _eh, self.phentsize, self.phnum,
                 self.shentsize, self.shnum, self.shstrndx) = struct.unpack_from("<HHIIIIIHHHHHH", d, 16)
        except struct.error:
            raise ElfError("truncated ELF header")
        self.abi, self.machine_name = MACHINES.get(self.machine, ("unknown", "machine %d" % self.machine))
        self.segments = self._program_headers()
        self.sections = self._section_headers()
        self.dynamic = self._dynamic()
        self._dynsyms = None
        self._symtab = None
        self._relocs = None

    # ------------------------------------------------------------------ headers
    def _program_headers(self):
        out = []
        if not self.phoff or not self.phnum:
            return out
        if self.phnum > 512:
            raise ElfError("implausible program header count")
        for i in range(self.phnum):
            o = self.phoff + i * self.phentsize
            try:
                if self.is64:
                    t, fl, off, va, _pa, fsz, msz, al = struct.unpack_from("<IIQQQQQQ", self.data, o)
                else:
                    t, off, va, _pa, fsz, msz, fl, al = struct.unpack_from("<IIIIIIII", self.data, o)
            except struct.error:
                raise ElfError("program header table runs past the end of the file")
            out.append({"type": t, "flags": fl, "offset": off, "vaddr": va, "filesz": fsz, "memsz": msz})
        return out

    def _section_headers(self):
        out = []
        if not self.shoff or not self.shnum:
            return out
        if self.shnum > 4096 or self.shoff + self.shnum * (self.shentsize or 1) > len(self.data):
            return out              # table missing / truncated / hand-edited: continue without sections
        try:
            for i in range(self.shnum):
                o = self.shoff + i * self.shentsize
                if self.is64:
                    nm, t, fl, addr, off, sz, link, info, al, es = struct.unpack_from("<IIQQQQIIQQ", self.data, o)
                else:
                    nm, t, fl, addr, off, sz, link, info, al, es = struct.unpack_from("<IIIIIIIIII", self.data, o)
                out.append({"name_off": nm, "type": t, "flags": fl, "addr": addr, "offset": off, "size": sz,
                            "link": link, "info": info, "entsize": es})
        except struct.error:
            return []
        if 0 < self.shstrndx < len(out):
            st = out[self.shstrndx]
            for s in out:
                s["name"] = self._cstr(st["offset"] + s["name_off"], limit=st["offset"] + st["size"])
        for s in out:
            s.setdefault("name", "")
        return out

    def _cstr(self, off, limit=None, maxlen=4096):
        if off < 0 or off >= len(self.data):
            return ""
        end = self.data.find(b"\x00", off, min(len(self.data), limit if limit else len(self.data), off + maxlen))
        if end < 0:
            end = min(len(self.data), off + maxlen)
        return self.data[off:end].decode("utf-8", "replace")

    # ------------------------------------------------------------------ address mapping
    def v2o(self, vaddr):
        for s in self.segments:
            if s["type"] == PT_LOAD and s["vaddr"] <= vaddr < s["vaddr"] + s["filesz"]:
                return s["offset"] + (vaddr - s["vaddr"])
        return None

    def o2v(self, off):
        for s in self.segments:
            if s["type"] == PT_LOAD and s["offset"] <= off < s["offset"] + s["filesz"]:
                return s["vaddr"] + (off - s["offset"])
        return None

    def in_exec(self, vaddr):
        return any(s["type"] == PT_LOAD and s["flags"] & PF_X and s["vaddr"] <= vaddr < s["vaddr"] + s["memsz"]
                   for s in self.segments)

    def read_v(self, vaddr, n):
        o = self.v2o(vaddr)
        if o is None or o + n > len(self.data):
            return None
        return self.data[o:o + n]

    def cstr_v(self, vaddr, maxlen=512):
        o = self.v2o(vaddr)
        if o is None:
            return None
        end = self.data.find(b"\x00", o, o + maxlen)
        if end < 0:
            return None
        return self.data[o:end]

    def word_v(self, vaddr):
        b = self.read_v(vaddr, self.ptr)
        return int.from_bytes(b, "little") if b else None

    # ------------------------------------------------------------------ dynamic
    def _dynamic(self):
        dyn = {"needed": [], "soname": None, "raw": {}}
        seg = next((s for s in self.segments if s["type"] == PT_DYNAMIC), None)
        off = size = None
        if seg:
            off, size = seg["offset"], seg["filesz"]
        else:
            sec = next((s for s in self.sections if s["type"] == 6), None)       # SHT_DYNAMIC
            if sec:
                off, size = sec["offset"], sec["size"]
        if off is None or off + size > len(self.data):
            return dyn
        fmt, step = ("<qQ", 16) if self.is64 else ("<iI", 8)
        names = []
        for p in range(off, off + size, step):
            tag, val = struct.unpack_from(fmt, self.data, p)
            if tag == 0:
                break
            if tag == D_NEEDED:
                names.append(val)
            dyn["raw"].setdefault(tag, val)
            if tag == D_SONAME:
                dyn["soname_off"] = val
        stro = dyn["raw"].get(D_STRTAB)
        so = self.v2o(stro) if stro is not None else None
        if so is None:
            sec = next((s for s in self.sections if s["name"] == ".dynstr"), None)
            so = sec["offset"] if sec else None
        dyn["strtab_off"] = so
        if so is not None:
            dyn["needed"] = [self._cstr(so + n) for n in names]
            if "soname_off" in dyn:
                dyn["soname"] = self._cstr(so + dyn["soname_off"])
        return dyn

    # ------------------------------------------------------------------ symbols
    def _read_syms(self, sym_off, count, str_off, dynamic):
        out = []
        esz = 24 if self.is64 else 16
        if count > 2_000_000 or sym_off + count * esz > len(self.data):
            count = max(0, min(count, (len(self.data) - sym_off) // esz, 2_000_000))
        for i in range(count):
            o = sym_off + i * esz
            if self.is64:
                nm, info, _oth, shndx, val, sz = struct.unpack_from("<IBBHQQ", self.data, o)
            else:
                nm, val, sz, info, _oth, shndx = struct.unpack_from("<IIIBBH", self.data, o)
            out.append(Sym(self._cstr(str_off + nm) if str_off is not None else "", val, sz, info, shndx, dynamic))
        return out

    def dynsyms(self):
        if self._dynsyms is not None:
            return self._dynsyms
        syms = []
        sec = next((s for s in self.sections if s["type"] == SHT_DYNSYM), None)
        if sec and sec["link"] < len(self.sections):
            esz = sec["entsize"] or (24 if self.is64 else 16)
            syms = self._read_syms(sec["offset"], sec["size"] // esz, self.sections[sec["link"]]["offset"], True)
            self.dynsym_source = "section .dynsym"
        else:
            raw = self.dynamic["raw"]
            so = self.v2o(raw[D_SYMTAB]) if D_SYMTAB in raw else None
            if so is not None and self.dynamic.get("strtab_off") is not None:
                n = self._dynsym_count()
                syms = self._read_syms(so, n, self.dynamic["strtab_off"], True)
                self.dynsym_source = "PT_DYNAMIC (no usable section headers)"
            else:
                self.dynsym_source = "none"
        self._dynsyms = syms[1:] if syms else []        # entry 0 is the null symbol
        return self._dynsyms

    def _dynsym_count(self):
        raw = self.dynamic["raw"]
        if D_HASH in raw:
            b = self.read_v(raw[D_HASH], 8)
            if b:
                return struct.unpack("<II", b)[1]               # nchain == number of symbols
        if D_GNU_HASH in raw:
            base = raw[D_GNU_HASH]
            b = self.read_v(base, 16)
            if b:
                nb, symoff, bloom, _shift = struct.unpack("<IIII", b)
                if nb > 1 << 22 or bloom > 1 << 22:
                    return 0
                bucket_v = base + 16 + bloom * self.ptr
                bk = self.read_v(bucket_v, 4 * nb)
                if bk is None:
                    return 0
                top = max(struct.unpack("<%dI" % nb, bk)) if nb else 0
                if top < symoff:
                    return symoff
                chain_v = bucket_v + 4 * nb
                i = top
                for _ in range(1 << 21):
                    w = self.read_v(chain_v + 4 * (i - symoff), 4)
                    if w is None:
                        return i
                    if struct.unpack("<I", w)[0] & 1:
                        return i + 1
                    i += 1
        return 0

    def symtab(self):
        """Static symbols (.symtab) - empty when the library was stripped."""
        if self._symtab is None:
            sec = next((s for s in self.sections if s["type"] == SHT_SYMTAB), None)
            self._symtab = []
            if sec and sec["link"] < len(self.sections):
                esz = sec["entsize"] or (24 if self.is64 else 16)
                self._symtab = self._read_syms(sec["offset"], sec["size"] // esz, self.sections[sec["link"]]["offset"], False)[1:]
        return self._symtab

    def all_function_symbols(self):
        """Defined FUNC symbols (dynamic and static), sorted by address - for naming the function an address is in."""
        seen = {}
        for s in list(self.dynsyms()) + list(self.symtab()):
            if s.defined and s.type in ("FUNC", "GNU_IFUNC") and s.name:
                seen[(s.value & ~1, s.name)] = s
        return sorted(seen.values(), key=lambda s: s.value)

    # ------------------------------------------------------------------ relocations
    def relocations(self):
        """-> (pointer_slots {vaddr: target vaddr}, import_slots {vaddr: symbol name}, info)"""
        if self._relocs is not None:
            return self._relocs
        slots, imports = {}, {}
        info = {"rela": 0, "rel": 0, "relr": 0, "android_packed": 0, "errors": []}
        raw = self.dynamic["raw"]
        syms = self.dynsyms()
        rel_t, abs_t = RELATIVE.get(self.machine), ABS.get(self.machine)
        imp_types = {GLOB_DAT.get(self.machine), JUMP_SLOT.get(self.machine), abs_t}

        def sym_of(idx):
            return syms[idx - 1] if 0 < idx <= len(syms) else None

        def handle(offset, rtype, symidx, addend, has_addend):
            if rtype == rel_t:
                if not has_addend:
                    b = self.read_v(offset, self.ptr)
                    addend = int.from_bytes(b, "little") if b else 0
                slots[offset] = addend & ((1 << self.bits) - 1)
            elif rtype in imp_types and symidx:
                s = sym_of(symidx)
                if s is None:
                    return
                if s.defined and rtype == abs_t:
                    if not has_addend:
                        b = self.read_v(offset, self.ptr)
                        addend = int.from_bytes(b, "little") if b else 0
                    slots[offset] = (s.value + addend) & ((1 << self.bits) - 1)
                elif not s.defined:
                    imports[offset] = s.name

        def table(addr, size, rela):
            o = self.v2o(addr) if addr is not None else None
            if o is None or size <= 0:
                return
            esz = (24 if rela else 16) if self.is64 else (12 if rela else 8)
            n = min(size // esz, 4_000_000)
            for i in range(n):
                p = o + i * esz
                if p + esz > len(self.data):
                    break
                if self.is64:
                    if rela:
                        off, inf, add = struct.unpack_from("<QQq", self.data, p)
                    else:
                        off, inf = struct.unpack_from("<QQ", self.data, p)
                        add = 0
                    handle(off, inf & 0xFFFFFFFF, inf >> 32, add, rela)
                else:
                    if rela:
                        off, inf, add = struct.unpack_from("<IIi", self.data, p)
                    else:
                        off, inf = struct.unpack_from("<II", self.data, p)
                        add = 0
                    handle(off, inf & 0xFF, inf >> 8, add, rela)
            info["rela" if rela else "rel"] += n

        table(raw.get(D_RELA), raw.get(D_RELASZ, 0), True)
        table(raw.get(D_REL), raw.get(D_RELSZ, 0), False)
        if raw.get(D_JMPREL) is not None:
            table(raw[D_JMPREL], raw.get(D_PLTRELSZ, 0), raw.get(D_PLTREL, D_REL) == D_RELA)
        if not any(k in raw for k in (D_RELA, D_REL)) and self.sections:       # no dynamic info: try sections
            for s in self.sections:
                if s["type"] in (4, 9) and s["flags"] & 2:
                    table(s["addr"], s["size"], s["type"] == 4)
        # RELR
        if D_RELR in raw:
            self._relr(raw[D_RELR], raw.get(D_RELRSZ, 0), slots, info)
        # Android packed relocations
        for tag_addr, tag_size, rela in ((D_ANDROID_RELA, D_ANDROID_RELASZ, True), (D_ANDROID_REL, D_ANDROID_RELSZ, False)):
            if tag_addr in raw:
                blob = self.read_v(raw[tag_addr], raw.get(tag_size, 0))
                if blob:
                    try:
                        for off, inf, add in decode_aps2(blob, self.is64):
                            handle(off, inf & (0xFFFFFFFF if self.is64 else 0xFF), inf >> (32 if self.is64 else 8), add, rela)
                            info["android_packed"] += 1
                    except (ValueError, IndexError) as e:
                        info["errors"].append("android packed relocations: %s" % e)
        if not any(k in raw for k in (D_ANDROID_RELA, D_ANDROID_REL, D_RELA, D_REL)):
            for s in self.sections:                      # section-only fallback for SHT_ANDROID_REL(A)
                if s["type"] in (0x60000001, 0x60000002):
                    blob = self.data[s["offset"]:s["offset"] + s["size"]]
                    try:
                        for off, inf, add in decode_aps2(blob, self.is64):
                            handle(off, inf & (0xFFFFFFFF if self.is64 else 0xFF), inf >> (32 if self.is64 else 8), add,
                                   s["type"] == 0x60000002)
                            info["android_packed"] += 1
                    except (ValueError, IndexError) as e:
                        info["errors"].append("android packed section: %s" % e)
        self._relocs = (slots, imports, info)
        return self._relocs

    def _relr(self, addr, size, slots, info):
        o = self.v2o(addr)
        if o is None or size <= 0:
            return
        w = self.ptr
        bits = w * 8 - 1
        nxt = 0
        for p in range(o, min(o + size, len(self.data)), w):
            e = int.from_bytes(self.data[p:p + w], "little")
            if e & 1 == 0:
                slots[e] = int.from_bytes(self.read_v(e, w) or b"\0" * w, "little")
                nxt = e + w
            else:
                bm = e >> 1
                for i in range(bits):
                    if bm >> i & 1:
                        a = nxt + i * w
                        slots[a] = int.from_bytes(self.read_v(a, w) or b"\0" * w, "little")
                nxt += bits * w
            info["relr"] += 1

    # ------------------------------------------------------------------ strings
    def data_ranges(self):
        """(vaddr, file offset, length) of every non-executable PT_LOAD; the whole file if there are none."""
        r = [(s["vaddr"], s["offset"], s["filesz"]) for s in self.segments
             if s["type"] == PT_LOAD and not s["flags"] & PF_X and s["filesz"]]
        return r or [(0, 0, len(self.data))]

    def load_ranges(self):
        """(vaddr, file offset, length) of every PT_LOAD (older linkers keep .rodata inside the executable segment)."""
        r = [(s["vaddr"], s["offset"], s["filesz"]) for s in self.segments if s["type"] == PT_LOAD and s["filesz"]]
        return r or [(0, 0, len(self.data))]

    def strings(self, min_len=4, max_count=200000):
        """Printable ASCII strings in all loadable segments: [(vaddr, str)]."""
        out = []
        pat = re.compile(rb"[\x20-\x7e]{%d,}" % min_len)
        for va, off, ln in self.load_ranges():
            blob = self.data[off:off + ln]
            for m in pat.finditer(blob):
                out.append((va + m.start(), m.group().decode("ascii")))
                if len(out) >= max_count:
                    return out
        return out

    def exec_ranges(self):
        return [(s["vaddr"], s["offset"], s["filesz"]) for s in self.segments
                if s["type"] == PT_LOAD and s["flags"] & PF_X and s["filesz"]]


def decode_aps2(blob: bytes, is64: bool):
    """Android packed relocations (APS2) -> [(r_offset, r_info, r_addend)]."""
    if blob[:4] != b"APS2":
        raise ValueError("missing APS2 magic")
    pos = 4
    mask = (1 << (64 if is64 else 32)) - 1

    def sleb():
        nonlocal pos
        result = 0
        shift = 0
        while True:
            b = blob[pos]
            pos += 1
            result |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                if b & 0x40:
                    result -= 1 << shift
                return result
            if shift > 70:
                raise ValueError("overlong SLEB128")
    total = sleb()
    offset = sleb()
    info = 0
    addend = 0
    out = []
    while len(out) < total:
        gsize = sleb()
        gflags = sleb()
        grouped_info = gflags & 1
        grouped_delta = gflags & 2
        grouped_addend = gflags & 4
        has_addend = gflags & 8
        delta = sleb() if grouped_delta else 0
        if grouped_info:
            info = sleb()
        if has_addend and grouped_addend:
            addend = (addend + sleb()) & mask
        elif not has_addend:
            addend = 0
        for _ in range(gsize):
            offset = (offset + (delta if grouped_delta else sleb())) & mask
            if not grouped_info:
                info = sleb()
            if has_addend and not grouped_addend:
                addend = (addend + sleb()) & mask
            out.append((offset, info & mask, addend - (1 << (64 if is64 else 32)) if addend >> (63 if is64 else 31) & 1 and has_addend else addend))
            if len(out) > 4_000_000:
                raise ValueError("too many relocations")
    return out
