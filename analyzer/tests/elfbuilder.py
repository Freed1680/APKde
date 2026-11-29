"""Builds tiny synthetic ELF shared objects (no section headers - symbols are reachable only through PT_DYNAMIC),
so the parser can be exercised for ARM64 / ARMv7 / x86, which gcc on the build machine cannot produce.
The machine code inside is hand-assembled, just enough to carry the RegisterNatives slot load and
ADRP/ADD references; it is NOT executable library code."""
import struct

M_X86, M_ARM, M_X64, M_A64 = 3, 40, 62, 183
REL_RELATIVE = {M_A64: 1027, M_ARM: 23, M_X86: 8, M_X64: 8}
TABLE_BASE = 0x4000


def sleb(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if (n == 0 and not b & 0x40) or (n == -1 and b & 0x40):
            out.append(b)
            return bytes(out)
        out.append(b | 0x80)


def aps2_encode(relocs, is64, with_addend):
    """relocs: [(offset, info, addend)] sorted by offset.  One group, grouped by info."""
    out = bytearray(b"APS2")
    out += sleb(len(relocs)) + sleb(0)
    out += sleb(len(relocs)) + sleb(1 | (8 if with_addend else 0)) + sleb(relocs[0][1])
    off, add = 0, 0
    for o, _i, a in relocs:
        out += sleb(o - off)
        off = o
        if with_addend:
            out += sleb(a - add)
            add = a
    return bytes(out)


def relr_encode(addrs, w):
    bits = w * 8 - 1
    out, i, addrs = [], 0, sorted(addrs)
    while i < len(addrs):
        a = addrs[i]
        out.append(a)
        nxt = a + w
        i += 1
        while True:
            bm = 0
            while i < len(addrs) and (addrs[i] - nxt) % w == 0 and 0 <= (addrs[i] - nxt) // w < bits:
                bm |= 1 << ((addrs[i] - nxt) // w)
                i += 1
            if not bm:
                break
            out.append((bm << 1) | 1)
            nxt += bits * w
    return b"".join(x.to_bytes(w, "little") for x in out)


# ---- hand assembler helpers
def a64_adrp(rd, pc, target):
    pages = ((target & ~0xFFF) - (pc & ~0xFFF)) >> 12
    imm = pages & 0x1FFFFF
    return struct.pack("<I", 0x90000000 | ((imm & 3) << 29) | ((imm >> 2) << 5) | rd)


def a64_add(rd, rn, imm12):
    return struct.pack("<I", 0x91000000 | (imm12 << 10) | (rn << 5) | rd)


def a64_ldr_x(rt, rn, offset):
    return struct.pack("<I", 0xF9400000 | ((offset // 8) << 10) | (rn << 5) | rt)


A64_RET = struct.pack("<I", 0xD65F03C0)


def a64_blr(rn):
    return struct.pack("<I", 0xD63F0000 | (rn << 5))


def a64_lea_ref(rd, pc, target):
    """adrp rd,page ; add rd,rd,#lo12 -> 8 bytes"""
    return a64_adrp(rd, pc, target) + a64_add(rd, rd, target & 0xFFF)


def build_elf(machine, text_fn, methods=(), class_strs=(), reloc="rela", undefined=(), soname="libtest.so",
              needed=("liblog.so",), thumb=False):
    """text_fn(info) -> (text_bytes, funcs, method_fn_offsets)
         info: {"text_base", "table", "class_addr": {str: vaddr}}
         funcs: [(name, text_offset, size)] exported FUNC symbols;  method_fn_offsets: text offset per entry of `methods`
       methods: [(name, signature)] -> one JNINativeMethod table at TABLE_BASE."""
    is64 = machine in (M_X64, M_A64)
    ptr = 8 if is64 else 4
    ehsize, phsize = (64, 56) if is64 else (52, 32)
    esym = 24 if is64 else 16
    nph = 3
    # strings
    rodata = bytearray()
    raddr = {}

    def put(s):
        if s not in raddr:
            raddr[s] = len(rodata)
            rodata.extend(s.encode() + b"\x00")
    for n, sg in methods:
        put(n), put(sg)
    for c in class_strs:
        put(c)
    # we do not know funcs yet: dynsym size depends on the number of funcs -> ask text_fn twice (first with dummy bases)
    probe_text, probe_funcs, _ = text_fn({"text_base": 0x2000, "table": TABLE_BASE,
                                          "class_addr": {c: 0x2000 for c in class_strs}})
    names = [n for n, _o, _s in probe_funcs]
    dynstr = bytearray(b"\x00")
    stroff = {}

    def dstr(s):
        if s not in stroff:
            stroff[s] = len(dynstr)
            dynstr.extend(s.encode() + b"\x00")
        return stroff[s]
    for s in list(undefined) + names + [soname] + list(needed):
        dstr(s)
    nsyms = 1 + len(undefined) + len(names)
    nslots = 3 * len(methods)
    if reloc == "relr":
        rel_size_guess = ptr * max(1, nslots)
    elif reloc == "aps2":
        rel_size_guess = 64 + 8 * nslots
    elif reloc == "rela":
        rel_size_guess = nslots * (24 if is64 else 12)
    else:
        rel_size_guess = nslots * (16 if is64 else 8)

    def align(n, a=16):
        return (n + a - 1) // a * a
    o = ehsize + nph * phsize
    dynsym_off = align(o)
    dynstr_off = align(dynsym_off + nsyms * esym)
    hash_off = align(dynstr_off + len(dynstr))
    hash_size = 8 + 4 + 4 * nsyms
    rel_off = align(hash_off + hash_size)
    rodata_off = align(rel_off + rel_size_guess + 16)
    text_base = align(rodata_off + len(rodata))
    # real text now that the bases are known
    class_addr = {c: rodata_off + raddr[c] for c in class_strs}
    text, funcs, fn_offs = text_fn({"text_base": text_base, "table": TABLE_BASE, "class_addr": class_addr})
    assert [f[0] for f in funcs] == names
    seg1_end = text_base + len(text)
    assert seg1_end < TABLE_BASE, "synthetic ELF too large for the fixed data base"
    # table + relocation entries
    table = bytearray()
    slots = []
    for i, (n, sg) in enumerate(methods):
        fn = text_base + fn_offs[i] + (1 if thumb else 0)
        for j, tgt in enumerate((rodata_off + raddr[n], rodata_off + raddr[sg], fn)):
            slots.append((TABLE_BASE + (i * 3 + j) * ptr, tgt))
            table += (tgt if reloc in ("rel", "relr") or (reloc == "aps2" and not is64) else 0).to_bytes(ptr, "little")
    rtype = REL_RELATIVE[machine]
    dyn_tags = []
    rel_blob = b""
    if reloc == "rela":
        for a, t in slots:
            rel_blob += struct.pack("<QQq", a, rtype, t) if is64 else struct.pack("<IIi", a, rtype, t)
        dyn_tags += [(7, rel_off), (8, len(rel_blob)), (9, 24 if is64 else 12)]
    elif reloc == "rel":
        for a, t in slots:
            rel_blob += struct.pack("<QQ", a, rtype) if is64 else struct.pack("<II", a, rtype)
        dyn_tags += [(17, rel_off), (18, len(rel_blob)), (19, 16 if is64 else 8)]
    elif reloc == "relr":
        rel_blob = relr_encode([a for a, _ in slots], ptr)
        dyn_tags += [(36, rel_off), (35, len(rel_blob)), (37, ptr)]
    elif reloc == "aps2":
        with_add = is64
        rel_blob = aps2_encode([(a, rtype, t) for a, t in slots], is64, with_add)
        dyn_tags += [(0x60000011 if with_add else 0x6000000F, rel_off), (0x60000012 if with_add else 0x60000010, len(rel_blob))]
    else:
        raise ValueError(reloc)
    assert len(rel_blob) <= rel_size_guess + 16, (len(rel_blob), rel_size_guess)
    # dynamic
    dynamic_off = TABLE_BASE + align(len(table), 16)
    tags = [(1, dstr(n)) for n in needed] + [(14, dstr(soname)), (5, dynstr_off), (6, dynsym_off), (10, len(dynstr)),
                                              (11, esym), (4, hash_off)] + dyn_tags + [(0, 0)]
    dynamic = b"".join(struct.pack("<qQ" if is64 else "<iI", t, v) for t, v in tags)
    seg2_end = dynamic_off + len(dynamic)
    # dynsym
    syms = bytearray(b"\x00" * esym)
    for n in undefined:
        syms += struct.pack("<IBBHQQ", stroff[n], 0x12, 0, 0, 0, 0) if is64 else struct.pack("<IIIBBH", stroff[n], 0, 0, 0x12, 0, 0)
    for n, off, size in funcs:
        v = text_base + off + (1 if thumb else 0)
        syms += struct.pack("<IBBHQQ", stroff[n], 0x12, 0, 1, v, size) if is64 else struct.pack("<IIIBBH", stroff[n], v, size, 0x12, 0, 1)
    # hash (sysv, one bucket)
    hsh = struct.pack("<II", 1, nsyms) + struct.pack("<I", 0) + b"\x00" * (4 * nsyms)
    # assemble file
    f = bytearray(b"\x00" * seg2_end)
    f[0:16] = b"\x7fELF" + bytes([2 if is64 else 1, 1, 1, 0]) + b"\x00" * 8
    if is64:
        struct.pack_into("<HHIQQQIHHHHHH", f, 16, 3, machine, 1, 0, ehsize, 0, 0, ehsize, phsize, nph, 0, 0, 0)
    else:
        struct.pack_into("<HHIIIIIHHHHHH", f, 16, 3, machine, 1, 0, ehsize, 0, 0, ehsize, phsize, nph, 0, 0, 0)

    def ph(i, t, fl, off, va, fsz, msz):
        if is64:
            struct.pack_into("<IIQQQQQQ", f, ehsize + i * phsize, t, fl, off, va, va, fsz, msz, 0x1000)
        else:
            struct.pack_into("<IIIIIIII", f, ehsize + i * phsize, t, off, va, va, fsz, msz, fl, 0x1000)
    ph(0, 1, 5, 0, 0, seg1_end, seg1_end)                                          # R+X
    ph(1, 1, 6, TABLE_BASE, TABLE_BASE, seg2_end - TABLE_BASE, seg2_end - TABLE_BASE)  # R+W
    ph(2, 2, 6, dynamic_off, dynamic_off, len(dynamic), len(dynamic))
    f[dynsym_off:dynsym_off + len(syms)] = syms
    f[dynstr_off:dynstr_off + len(dynstr)] = dynstr
    f[hash_off:hash_off + len(hsh)] = hsh
    f[rel_off:rel_off + len(rel_blob)] = rel_blob
    f[rodata_off:rodata_off + len(rodata)] = rodata
    f[text_base:text_base + len(text)] = text
    f[TABLE_BASE:TABLE_BASE + len(table)] = table
    f[dynamic_off:dynamic_off + len(dynamic)] = dynamic
    return bytes(f), {"text_base": text_base, "table": TABLE_BASE, "class_addr": class_addr, "rodata": rodata_off,
                      "slots": slots}
