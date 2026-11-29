"""A pure-Python reader for Dalvik .dex files (format versions 035-041, single-dex layout).

What it gives the rest of the analyzer, per class: descriptor, access flags, super class, interfaces,
fields, methods (with a *normalised* code hash) and the classes / methods / strings the code refers to.

Normalised code hash: the raw instruction words of a method cannot be compared across two DEX files because
they contain string/type/field/method *indices* that differ from file to file.  Every index operand is
therefore replaced by what it points to (the string, the type descriptor, "Lowner;->name(proto)") before
hashing, so identical code in two differently-packed DEX files gives the same hash.

Not compared (documented limitation): annotations, static initial values and debug info."""
import hashlib
import struct
import zlib

from .util import log

NO_INDEX = 0xFFFFFFFF
ACC = {0x1: "public", 0x2: "private", 0x4: "protected", 0x8: "static", 0x10: "final", 0x20: "synchronized",
       0x40: "volatile/bridge", 0x80: "transient/varargs", 0x100: "native", 0x200: "interface", 0x400: "abstract",
       0x800: "strict", 0x1000: "synthetic", 0x2000: "annotation", 0x4000: "enum", 0x10000: "constructor"}
ACC_NATIVE = 0x100
ACC_INTERFACE = 0x200

K_NONE, K_STRING, K_STRING32, K_TYPE, K_FIELD, K_METHOD, K_METHOD_PROTO, K_RAW_IDX = range(8)


def _build_tables():
    w = [1] * 256
    k = [K_NONE] * 256

    def rng(a, b, width, kind=K_NONE):
        for op in range(a, b + 1):
            w[op] = width
            k[op] = kind
    rng(0x02, 0x02, 2); rng(0x03, 0x03, 3); rng(0x05, 0x05, 2); rng(0x06, 0x06, 3)
    rng(0x08, 0x08, 2); rng(0x09, 0x09, 3)
    rng(0x13, 0x13, 2); rng(0x14, 0x14, 3); rng(0x15, 0x15, 2); rng(0x16, 0x16, 2)
    rng(0x17, 0x17, 3); rng(0x18, 0x18, 5); rng(0x19, 0x19, 2)
    rng(0x1A, 0x1A, 2, K_STRING); rng(0x1B, 0x1B, 3, K_STRING32)
    rng(0x1C, 0x1C, 2, K_TYPE); rng(0x1F, 0x20, 2, K_TYPE); rng(0x22, 0x23, 2, K_TYPE)
    rng(0x24, 0x25, 3, K_TYPE)
    rng(0x26, 0x26, 3); rng(0x29, 0x29, 2); rng(0x2A, 0x2C, 3)
    rng(0x2D, 0x3D, 2); rng(0x44, 0x51, 2)
    rng(0x52, 0x6D, 2, K_FIELD)
    rng(0x6E, 0x72, 3, K_METHOD); rng(0x74, 0x78, 3, K_METHOD)
    rng(0x90, 0xAF, 2); rng(0xD0, 0xE2, 2)
    rng(0xFA, 0xFB, 4, K_METHOD_PROTO)
    rng(0xFC, 0xFD, 3, K_RAW_IDX); rng(0xFE, 0xFF, 2, K_RAW_IDX)
    return w, k


WIDTH, KIND = _build_tables()


class DexError(Exception):
    pass


def mutf8_decode(b: bytes) -> str:
    """Modified UTF-8 (NUL as C0 80, supplementary characters as surrogate pairs) -> str."""
    if b.isascii():
        return b.decode("ascii")
    try:
        s = b.replace(b"\xc0\x80", b"\x00").decode("utf-8", "surrogatepass")
        return s.encode("utf-16", "surrogatepass").decode("utf-16")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return b.decode("utf-8", "replace")


def uleb128(data, pos):
    result = 0
    shift = 0
    while True:
        if pos >= len(data):
            raise DexError("truncated LEB128")
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7
        if shift > 35:
            raise DexError("overlong LEB128")


class DexMethod:
    __slots__ = ("name", "proto", "access", "code_hash", "ninsn", "registers", "has_code", "code_error")

    def __init__(self, name, proto, access):
        self.name = name
        self.proto = proto
        self.access = access
        self.code_hash = None
        self.ninsn = 0
        self.registers = 0
        self.has_code = False
        self.code_error = None

    @property
    def key(self):
        return self.name + self.proto

    @property
    def is_native(self):
        return bool(self.access & ACC_NATIVE)


class DexClass:
    __slots__ = ("descriptor", "access", "superclass", "interfaces", "source_file", "fields", "methods",
                 "type_refs", "method_refs", "field_refs", "strings", "error", "dex_name", "_sig")

    def __init__(self, descriptor):
        self.descriptor = descriptor
        self.access = 0
        self.superclass = None
        self.interfaces = []
        self.source_file = None
        self.fields = []            # (name, type, access)
        self.methods = []           # DexMethod
        self.type_refs = frozenset()
        self.method_refs = frozenset()   # "Lowner;->name"
        self.field_refs = frozenset()
        self.strings = frozenset()       # const-string operands (length-limited)
        self.error = None
        self.dex_name = None
        self._sig = None

    @property
    def name(self):
        """Dotted class name, e.g. com.example.Foo$Bar."""
        return descriptor_to_name(self.descriptor)

    @property
    def package(self):
        n = self.name
        return n.rsplit(".", 1)[0] if "." in n else ""

    @property
    def native_methods(self):
        return [m for m in self.methods if m.is_native]

    def signature(self):
        """Stable hash of everything that defines the class (code included, via normalised hashes)."""
        if self._sig is None:
            parts = ["%x" % self.access, self.superclass or "", ",".join(self.interfaces)]
            parts += sorted("F%s:%s:%x" % f for f in self.fields)
            parts += sorted("M%s:%x:%s" % (m.key, m.access, m.code_hash or "-") for m in self.methods)
            self._sig = hashlib.sha256("\n".join(parts).encode("utf-8", "surrogatepass")).hexdigest()
        return self._sig


def descriptor_to_name(d: str) -> str:
    if d.startswith("L") and d.endswith(";"):
        return d[1:-1].replace("/", ".")
    return d


def name_to_descriptor(n: str) -> str:
    return "L" + n.replace(".", "/") + ";"


class DexFile:
    def __init__(self, data: bytes, name="classes.dex"):
        self.data = data
        self.name = name
        self.size = len(data)
        self.sha256 = hashlib.sha256(data).hexdigest()
        self._str_cache = {}
        self._parse_header()

    # ------------------------------------------------------------------ header
    def _parse_header(self):
        d = self.data
        if len(d) < 0x70 or d[:4] != b"dex\n":
            raise DexError("not a DEX file (bad magic or shorter than the 112-byte header)")
        self.version = d[4:7].decode("ascii", "replace")
        (self.checksum, ) = struct.unpack_from("<I", d, 8)
        self.signature = d[12:32].hex()
        (file_size, header_size, endian, link_size, link_off, map_off,
         s_n, s_off, t_n, t_off, p_n, p_off, f_n, f_off, m_n, m_off, c_n, c_off, data_size, data_off
         ) = struct.unpack_from("<20I", d, 32)
        if endian != 0x12345678:
            raise DexError("unsupported endian tag 0x%08x" % endian)
        if header_size < 0x70:
            raise DexError("bad header_size %d" % header_size)
        self.file_size_field = file_size
        self.counts = {"strings": s_n, "types": t_n, "protos": p_n, "fields": f_n, "methods": m_n, "classes": c_n}
        self.offsets = {"strings": s_off, "types": t_off, "protos": p_off, "fields": f_off, "methods": m_off,
                        "classes": c_off, "map": map_off}
        for label, (n, off, sz) in {"string_ids": (s_n, s_off, 4), "type_ids": (t_n, t_off, 4),
                                    "proto_ids": (p_n, p_off, 12), "field_ids": (f_n, f_off, 8),
                                    "method_ids": (m_n, m_off, 8), "class_defs": (c_n, c_off, 32)}.items():
            if n and (off < 0x70 or off + n * sz > self.size):
                raise DexError("%s table (%d entries at 0x%x) lies outside the %d byte file" % (label, n, off, self.size))
        self.header = {
            "version": self.version, "file_size_field": file_size, "actual_size": self.size,
            "size_matches": file_size == self.size,
            "checksum": "%08x" % self.checksum,
            "checksum_ok": (zlib.adler32(d[12:]) & 0xFFFFFFFF) == self.checksum,
            "signature_ok": hashlib.sha1(d[32:]).hexdigest() == self.signature,
            "counts": self.counts,
        }
        self._types = struct.unpack_from("<%dI" % t_n, d, t_off) if t_n else ()
        self._string_offs = struct.unpack_from("<%dI" % s_n, d, s_off) if s_n else ()

    # ------------------------------------------------------------------ pools
    def string(self, i):
        v = self._str_cache.get(i)
        if v is None:
            if not 0 <= i < len(self._string_offs):
                raise DexError("string index %d out of range" % i)
            off = self._string_offs[i]
            if off >= self.size:
                raise DexError("string data offset out of file")
            _, p = uleb128(self.data, off)
            end = self.data.find(b"\x00", p)
            if end < 0:
                raise DexError("unterminated string")
            v = mutf8_decode(self.data[p:end])
            self._str_cache[i] = v
        return v

    def type(self, i):
        if not 0 <= i < len(self._types):
            raise DexError("type index %d out of range" % i)
        return self.string(self._types[i])

    def proto(self, i):
        """Proto descriptor like '(ILjava/lang/String;)V'."""
        c = getattr(self, "_proto_cache", None)
        if c is None:
            c = self._proto_cache = {}
        v = c.get(i)
        if v is None:
            if not 0 <= i < self.counts["protos"]:
                raise DexError("proto index out of range")
            _shorty, ret, params_off = struct.unpack_from("<3I", self.data, self.offsets["protos"] + 12 * i)
            params = []
            if params_off:
                (n,) = struct.unpack_from("<I", self.data, params_off)
                params = [self.type(t) for t in struct.unpack_from("<%dH" % n, self.data, params_off + 4)]
            v = "(" + "".join(params) + ")" + self.type(ret)
            c[i] = v
        return v

    def field(self, i):
        """(owner descriptor, name, type descriptor)"""
        if not 0 <= i < self.counts["fields"]:
            raise DexError("field index out of range")
        cls, typ, name = struct.unpack_from("<HHI", self.data, self.offsets["fields"] + 8 * i)
        return self.type(cls), self.string(name), self.type(typ)

    def method(self, i):
        """(owner descriptor, name, proto descriptor)"""
        c = getattr(self, "_meth_cache", None)
        if c is None:
            c = self._meth_cache = {}
        v = c.get(i)
        if v is None:
            if not 0 <= i < self.counts["methods"]:
                raise DexError("method index out of range")
            cls, proto, name = struct.unpack_from("<HHI", self.data, self.offsets["methods"] + 8 * i)
            v = (self.type(cls), self.string(name), self.proto(proto))
            c[i] = v
        return v

    # ------------------------------------------------------------------ classes
    def classes(self):
        """All classes of this file.  A class that cannot be parsed is returned with .error set."""
        out = []
        base = self.offsets["classes"]
        for i in range(self.counts["classes"]):
            try:
                cls = self._parse_class(base + 32 * i)
            except (DexError, struct.error, IndexError, UnicodeError, RecursionError) as e:
                try:
                    (ci,) = struct.unpack_from("<I", self.data, base + 32 * i)
                    desc = self.type(ci)
                except Exception:
                    desc = "<class_def #%d>" % i
                cls = DexClass(desc)
                cls.error = str(e)
                log.warning("%s: class %s not fully parsed: %s", self.name, desc, e)
            cls.dex_name = self.name
            out.append(cls)
        return out

    def _parse_class(self, off):
        (class_idx, access, super_idx, ifaces_off, src_idx, _annot, class_data_off, _static
         ) = struct.unpack_from("<8I", self.data, off)
        cls = DexClass(self.type(class_idx))
        cls.access = access
        cls.superclass = self.type(super_idx) if super_idx != NO_INDEX else None
        cls.source_file = self.string(src_idx) if src_idx != NO_INDEX else None
        if ifaces_off:
            (n,) = struct.unpack_from("<I", self.data, ifaces_off)
            cls.interfaces = [self.type(t) for t in struct.unpack_from("<%dH" % n, self.data, ifaces_off + 4)]
        types = {cls.superclass, *cls.interfaces}
        mrefs, frefs, strs = set(), set(), set()
        if class_data_off:
            d = self.data
            p = class_data_off
            sf, p = uleb128(d, p)
            inf, p = uleb128(d, p)
            dm, p = uleb128(d, p)
            vm, p = uleb128(d, p)
            if sf + inf + dm + vm > self.size:
                raise DexError("implausible member counts in class_data_item")
            for count in (sf, inf):
                idx = 0
                for _ in range(count):
                    diff, p = uleb128(d, p)
                    acc, p = uleb128(d, p)
                    idx += diff
                    owner, fname, ftype = self.field(idx)
                    cls.fields.append((fname, ftype, acc))
                    _add_class_type(types, ftype)
            for count in (dm, vm):
                idx = 0
                for _ in range(count):
                    diff, p = uleb128(d, p)
                    acc, p = uleb128(d, p)
                    code_off, p = uleb128(d, p)
                    idx += diff
                    owner, mname, proto = self.method(idx)
                    m = DexMethod(mname, proto, acc)
                    for t in _descriptor_types(proto):
                        types.add(t)
                    if code_off:
                        try:
                            self._parse_code(m, code_off, types, mrefs, frefs, strs)
                        except (DexError, struct.error, IndexError) as e:
                            m.code_error = str(e)
                    cls.methods.append(m)
        types.discard(None)
        types.discard(cls.descriptor)
        cls.type_refs = frozenset(types)
        cls.method_refs = frozenset(mrefs)
        cls.field_refs = frozenset(frefs)
        cls.strings = frozenset(strs)
        return cls

    # ------------------------------------------------------------------ code
    def _parse_code(self, m, off, types, mrefs, frefs, strs):
        d = self.data
        registers, _ins, _outs, _tries, _dbg, insns_size = struct.unpack_from("<4HII", d, off)
        end = off + 16 + insns_size * 2
        if end > self.size:
            raise DexError("code_item runs past the end of the file")
        units = struct.unpack_from("<%dH" % insns_size, d, off + 16) if insns_size else ()
        h = hashlib.sha1()
        h.update(struct.pack("<HHH", registers, _ins, _outs))
        pos = 0
        n_insn = 0
        resolve_str, resolve_type, resolve_field, resolve_method, resolve_proto = (
            self.string, self.type, self.field, self.method, self.proto)
        while pos < insns_size:
            u0 = units[pos]
            op = u0 & 0xFF
            if op == 0 and u0 in (0x0100, 0x0200, 0x0300):     # switch / array payload pseudo-instruction
                if u0 == 0x0100:
                    width = units[pos + 1] * 2 + 4
                elif u0 == 0x0200:
                    width = units[pos + 1] * 4 + 2
                else:
                    ew = units[pos + 1]
                    size = units[pos + 2] | (units[pos + 3] << 16)
                    width = (size * ew + 1) // 2 + 4
                kind = K_NONE
            else:
                width = WIDTH[op]
                kind = KIND[op]
            if pos + width > insns_size:
                raise DexError("instruction at unit %d runs past the code array" % pos)
            n_insn += 1
            if kind == K_NONE:
                h.update(struct.pack("<%dH" % width, *units[pos:pos + width]))
            else:
                h.update(struct.pack("<H", u0))
                if kind == K_STRING:
                    s = resolve_str(units[pos + 1])
                    h.update(b"S" + s.encode("utf-8", "surrogatepass") + b"\x00")
                    if len(s) <= 200 and len(strs) < 400:
                        strs.add(s)
                elif kind == K_STRING32:
                    s = resolve_str(units[pos + 1] | (units[pos + 2] << 16))
                    h.update(b"S" + s.encode("utf-8", "surrogatepass") + b"\x00")
                    if len(s) <= 200 and len(strs) < 400:
                        strs.add(s)
                elif kind == K_TYPE:
                    t = resolve_type(units[pos + 1])
                    h.update(b"T" + t.encode() + b"\x00")
                    _add_class_type(types, t)
                    if width == 3:
                        h.update(struct.pack("<H", units[pos + 2]))
                elif kind == K_FIELD:
                    o, fn, ft = resolve_field(units[pos + 1])
                    h.update(("F%s->%s:%s" % (o, fn, ft)).encode() + b"\x00")
                    _add_class_type(types, o)
                    _add_class_type(types, ft)
                    frefs.add("%s->%s" % (o, fn))
                elif kind == K_METHOD:
                    o, mn, pr = resolve_method(units[pos + 1])
                    h.update(("M%s->%s%s" % (o, mn, pr)).encode() + b"\x00")
                    _add_class_type(types, o)
                    mrefs.add("%s->%s" % (o, mn))
                    h.update(struct.pack("<%dH" % (width - 2), *units[pos + 2:pos + width]))
                elif kind == K_METHOD_PROTO:
                    o, mn, pr = resolve_method(units[pos + 1])
                    h.update(("M%s->%s%s|%s" % (o, mn, pr, resolve_proto(units[pos + 3]))).encode() + b"\x00")
                    _add_class_type(types, o)
                    mrefs.add("%s->%s" % (o, mn))
                    h.update(struct.pack("<H", units[pos + 2]))
                else:      # call-site / method-handle / method-type: index not resolved, kept raw
                    h.update(struct.pack("<%dH" % (width - 1), *units[pos + 1:pos + width]))
            pos += width
        m.has_code = True
        m.code_hash = h.hexdigest()
        m.ninsn = n_insn
        m.registers = registers


def _add_class_type(types, desc):
    """Add `desc` (array dimensions stripped) to `types` when it is a class type, not a primitive."""
    d = desc.lstrip("[")
    if d.startswith("L"):
        types.add(d)


def _descriptor_types(proto):
    """Class descriptors mentioned in a proto '(ILfoo/Bar;[Lx/Y;)V'."""
    out = []
    i = 0
    n = len(proto)
    while i < n:
        c = proto[i]
        if c == "L":
            j = proto.find(";", i)
            if j < 0:
                break
            out.append(proto[i:j + 1])
            i = j + 1
        else:
            i += 1
    return out


def read_dex(data: bytes, name="classes.dex"):
    return DexFile(data, name)
