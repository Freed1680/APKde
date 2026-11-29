"""Builds small but structurally valid DEX files for the tests (NOT real Android DEX output: they only
exercise the parser).  Checksum and SHA-1 signature are computed, so the parser's integrity checks are real."""
import hashlib
import struct
import zlib


def uleb(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def mutf8(s):
    return s.replace("\x00", "\u0000").encode("utf-8").replace(b"\x00", b"\xc0\x80")


class Code:
    """A tiny assembler.  Each call returns self so calls can be chained."""
    def __init__(self, registers=2, ins=1, outs=0):
        self.registers, self.ins, self.outs = registers, ins, outs
        self.items = []          # ('raw', [units]) or ('idx', kind, payload)

    def raw(self, *units):
        self.items.append(("raw", list(units)))
        return self

    def nop(self):
        return self.raw(0x0000)

    def return_void(self):
        return self.raw(0x000E)

    def const4(self, reg, val):
        return self.raw(0x12 | (reg << 8) | ((val & 0xF) << 12))

    def const_string(self, reg, s):
        self.items.append(("str", 0x1A, reg, s))
        return self

    def const_string_jumbo(self, reg, s):
        self.items.append(("str32", 0x1B, reg, s))
        return self

    def new_instance(self, reg, desc):
        self.items.append(("type", 0x22, reg, desc))
        return self

    def check_cast(self, reg, desc):
        self.items.append(("type", 0x1F, reg, desc))
        return self

    def invoke(self, op, owner, name, proto, regs=()):
        self.items.append(("meth", op, owner, name, proto, list(regs)))
        return self

    def invoke_static(self, owner, name, proto, regs=()):
        return self.invoke(0x71, owner, name, proto, regs)

    def invoke_virtual(self, owner, name, proto, regs=()):
        return self.invoke(0x6E, owner, name, proto, regs)

    def sget_object(self, reg, owner, name, typ):
        self.items.append(("field", 0x62, reg, owner, name, typ))
        return self

    def packed_switch_payload(self, n):
        return self.raw(0x0100, n, 0, 0, *([0, 0] * n))

    def fill_array_payload(self, elem_width, data):
        size = len(data) // elem_width
        units = [0x0300, elem_width, size & 0xFFFF, size >> 16]
        padded = bytes(data) + (b"\x00" if len(data) % 2 else b"")
        units += list(struct.unpack("<%dH" % (len(padded) // 2), padded))
        return self.raw(*units)


def build_dex(classes, version="035", fix_checksum=True):
    """classes: list of dicts
         {"name": "Lcom/x/A;", "super": "Ljava/lang/Object;", "access": 1, "interfaces": [],
          "source": "A.java", "fields": [(name, typedesc, access)],
          "methods": [{"name": "m", "proto": "(I)V", "access": 1, "code": Code() | None}]}"""
    strings, types, protos, fields, methods = set(), set(), set(), set(), set()

    def T(d):
        types.add(d)
        strings.add(d)
        return d

    def P(proto):
        # proto "(ILx;)V" -> (shorty-ish string, ret, params)
        params, i = [], 1
        while proto[i] != ")":
            j = i
            while proto[j] == "[":
                j += 1
            j = proto.index(";", j) + 1 if proto[j] == "L" else j + 1
            params.append(proto[i:j])
            i = j
        ret = proto[i + 1:]
        shorty = ("L" if ret[0] in "L[" else ret) + "".join("L" if p[0] in "L[" else p for p in params)
        strings.add(shorty)
        T(ret)
        for p in params:
            T(p)
        protos.add((shorty, ret, tuple(params)))
        return (shorty, ret, tuple(params))

    def F(owner, name, typ):
        T(owner), T(typ), strings.add(name)
        fields.add((owner, name, typ))

    def M(owner, name, proto):
        T(owner), strings.add(name), P(proto)
        methods.add((owner, name, proto))

    for c in classes:
        T(c["name"])
        if c.get("super"):
            T(c["super"])
        for i in c.get("interfaces", []):
            T(i)
        if c.get("source"):
            strings.add(c["source"])
        for f in c.get("fields", []):
            F(c["name"], f[0], f[1])
        for m in c.get("methods", []):
            M(c["name"], m["name"], m["proto"])
            code = m.get("code")
            if code:
                for it in code.items:
                    if it[0] in ("str", "str32"):
                        strings.add(it[3])
                    elif it[0] == "type":
                        T(it[3])
                    elif it[0] == "meth":
                        M(it[2], it[3], it[4])
                    elif it[0] == "field":
                        F(it[3], it[4], it[5])

    sl = sorted(strings, key=lambda s: s.encode("utf-16-be"))
    sidx = {s: i for i, s in enumerate(sl)}
    tl = sorted(types, key=lambda t: sidx[t])
    tidx = {t: i for i, t in enumerate(tl)}
    pl = sorted(protos, key=lambda p: (tidx[p[1]], [tidx[x] for x in p[2]]))
    pidx = {p: i for i, p in enumerate(pl)}
    fl = sorted(fields, key=lambda f: (tidx[f[0]], sidx[f[1]], tidx[f[2]]))
    fidx = {f: i for i, f in enumerate(fl)}

    def proto_key(proto):
        return P(proto)
    ml = sorted(methods, key=lambda m: (tidx[m[0]], sidx[m[1]], pidx[proto_key(m[2])]))
    midx = {m: i for i, m in enumerate(ml)}

    cl_sorted = list(classes)       # class_defs in the given order (superclass-before-subclass not enforced)
    # ---- layout
    hdr = 0x70
    off_s = hdr
    off_t = off_s + 4 * len(sl)
    off_p = off_t + 4 * len(tl)
    off_f = off_p + 12 * len(pl)
    off_m = off_f + 8 * len(fl)
    off_c = off_m + 8 * len(ml)
    data_off = off_c + 32 * len(cl_sorted)
    blob = bytearray()

    def here():
        return data_off + len(blob)

    def align(n):
        while (data_off + len(blob)) % n:
            blob.append(0)

    # string data
    s_offs = []
    for s in sl:
        s_offs.append(here())
        blob += uleb(len(s.encode("utf-16-le")) // 2) + mutf8(s) + b"\x00"
    # type lists
    tl_offs = {}
    for p in pl:
        if p[2] and p[2] not in tl_offs:
            align(4)
            tl_offs[p[2]] = here()
            blob += struct.pack("<I", len(p[2])) + struct.pack("<%dH" % len(p[2]), *[tidx[x] for x in p[2]])
    iface_offs = {}
    for c in cl_sorted:
        if c.get("interfaces"):
            align(4)
            iface_offs[c["name"]] = here()
            blob += struct.pack("<I", len(c["interfaces"])) + struct.pack("<%dH" % len(c["interfaces"]),
                                                                        *[tidx[x] for x in c["interfaces"]])
    # code items
    code_offs = {}
    for c in cl_sorted:
        for m in c.get("methods", []):
            code = m.get("code")
            if not code:
                continue
            units = []
            for it in code.items:
                if it[0] == "raw":
                    units += it[1]
                elif it[0] == "str":
                    units += [it[1] | (it[2] << 8), sidx[it[3]]]
                elif it[0] == "str32":
                    units += [it[1] | (it[2] << 8), sidx[it[3]] & 0xFFFF, sidx[it[3]] >> 16]
                elif it[0] == "type":
                    units += [it[1] | (it[2] << 8), tidx[it[3]]]
                elif it[0] == "field":
                    units += [it[1] | (it[2] << 8), fidx[(it[3], it[4], it[5])]]
                elif it[0] == "meth":
                    regs = it[5] + [0] * (5 - len(it[5]))
                    argc = len(it[5])
                    units += [(argc << 12) | (regs[4] << 8) | it[1], midx[(it[2], it[3], it[4])],
                              regs[0] | (regs[1] << 4) | (regs[2] << 8) | (regs[3] << 12)]
            align(4)
            code_offs[(c["name"], m["name"], m["proto"])] = here()
            blob += struct.pack("<4HII", code.registers, code.ins, code.outs, 0, 0, len(units))
            blob += struct.pack("<%dH" % len(units), *units)
    # class data
    cd_offs = {}
    for c in cl_sorted:
        fs = c.get("fields", [])
        ms = c.get("methods", [])
        if not fs and not ms:
            continue
        sfields = sorted([f for f in fs if f[2] & 0x8], key=lambda f: fidx[(c["name"], f[0], f[1])])
        ifields = sorted([f for f in fs if not f[2] & 0x8], key=lambda f: fidx[(c["name"], f[0], f[1])])
        direct = [m for m in ms if m["access"] & (0x8 | 0x2 | 0x10000)]
        virtual = [m for m in ms if m not in direct]
        key = lambda m: midx[(c["name"], m["name"], m["proto"])]
        direct.sort(key=key)
        virtual.sort(key=key)
        cd_offs[c["name"]] = here()
        blob += uleb(len(sfields)) + uleb(len(ifields)) + uleb(len(direct)) + uleb(len(virtual))
        for group in (sfields, ifields):
            prev = 0
            for f in group:
                i = fidx[(c["name"], f[0], f[1])]
                blob += uleb(i - prev) + uleb(f[2])
                prev = i
        for group in (direct, virtual):
            prev = 0
            for m in group:
                i = key(m)
                co = code_offs.get((c["name"], m["name"], m["proto"]), 0)
                blob += uleb(i - prev) + uleb(m["access"]) + uleb(co)
                prev = i
    # map list (minimal: just the header item; the parser does not use it)
    align(4)
    map_off = here()
    blob += struct.pack("<I", 1) + struct.pack("<HHII", 0, 0, 1, 0)
    total = data_off + len(blob)

    body = bytearray()
    for o in s_offs:
        body += struct.pack("<I", o)
    for t in tl:
        body += struct.pack("<I", sidx[t])
    for p in pl:
        body += struct.pack("<III", sidx[p[0]], tidx[p[1]], tl_offs.get(p[2], 0))
    for f in fl:
        body += struct.pack("<HHI", tidx[f[0]], tidx[f[2]], sidx[f[1]])
    for m in ml:
        body += struct.pack("<HHI", tidx[m[0]], pidx[proto_key(m[2])], sidx[m[1]])
    for c in cl_sorted:
        body += struct.pack("<8I", tidx[c["name"]], c.get("access", 1),
                            tidx[c["super"]] if c.get("super") else 0xFFFFFFFF,
                            iface_offs.get(c["name"], 0),
                            sidx[c["source"]] if c.get("source") else 0xFFFFFFFF,
                            0, cd_offs.get(c["name"], 0), 0)
    header = bytearray(0x70)
    header[0:8] = b"dex\n" + version.encode() + b"\x00"
    struct.pack_into("<20I", header, 32, total, 0x70, 0x12345678, 0, 0, map_off,
                     len(sl), off_s, len(tl), off_t, len(pl), off_p, len(fl), off_f, len(ml), off_m,
                     len(cl_sorted), off_c, total - data_off, data_off)
    out = bytearray(header) + body + blob
    if fix_checksum:
        out[12:32] = hashlib.sha1(bytes(out[32:])).digest()
        struct.pack_into("<I", out, 8, zlib.adler32(bytes(out[12:])) & 0xFFFFFFFF)
    return bytes(out)
