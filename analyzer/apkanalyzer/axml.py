"""Reader for Android binary XML (the compiled AndroidManifest.xml and res/**/*.xml inside an APK),
plus plain-text XML (what apktool writes), a manifest summary and a manifest diff."""
import struct
import xml.etree.ElementTree as ET

from .util import log

RES_XML = 0x0003
RES_STRING_POOL = 0x0001
RES_XML_RESOURCE_MAP = 0x0180
RES_START_ELEMENT = 0x0102
RES_END_ELEMENT = 0x0103
RES_START_NS = 0x0100
NO_ENTRY = 0xFFFFFFFF

# attribute resource ids -> names, used only when the string pool has no (or an empty) attribute name
ATTR_BY_ID = {0x01010000: "theme", 0x01010001: "label", 0x01010002: "icon", 0x01010003: "name", 0x01010006: "permission",
              0x0101000E: "enabled", 0x0101000F: "debuggable", 0x01010010: "exported", 0x01010011: "process",
              0x01010018: "authorities", 0x0101001D: "launchMode", 0x0101001F: "configChanges", 0x01010024: "value",
              0x01010025: "resource", 0x0101020C: "minSdkVersion", 0x01010270: "targetSdkVersion",
              0x0101021B: "versionCode", 0x0101021C: "versionName", 0x010104EA: "extractNativeLibs",
              0x01010003 + 0x100000: "text"}


class AxmlError(Exception):
    pass


class Element:
    __slots__ = ("tag", "attrs", "children", "text")

    def __init__(self, tag):
        self.tag = tag
        self.attrs = {}        # local name -> string value
        self.children = []
        self.text = None

    def find_all(self, tag):
        for c in self.children:
            if c.tag == tag:
                yield c

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


def _string_pool(d, off):
    ctype, hsize, size = struct.unpack_from("<HHI", d, off)
    n, nstyles, flags, sstart, _ = struct.unpack_from("<5I", d, off + 8)
    if n > 1_000_000 or off + hsize + 4 * n > len(d):
        raise AxmlError("implausible string pool")
    offs = struct.unpack_from("<%dI" % n, d, off + hsize)
    utf8 = bool(flags & 0x100)
    base = off + sstart
    out = []
    for o in offs:
        p = base + o
        try:
            if utf8:
                l = d[p]
                p += 1
                if l & 0x80:
                    p += 1
                bl = d[p]
                p += 1
                if bl & 0x80:
                    bl = ((bl & 0x7F) << 8) | d[p]
                    p += 1
                out.append(d[p:p + bl].decode("utf-8", "replace"))
            else:
                (l,) = struct.unpack_from("<H", d, p)
                p += 2
                if l & 0x8000:
                    (l2,) = struct.unpack_from("<H", d, p)
                    p += 2
                    l = ((l & 0x7FFF) << 16) | l2
                out.append(d[p:p + l * 2].decode("utf-16-le", "replace"))
        except (IndexError, struct.error):
            out.append("")
    return out


def _fmt(dtype, data, raw, pool):
    if raw != NO_ENTRY and 0 <= raw < len(pool):
        return pool[raw]
    if dtype == 0x03:
        return pool[data] if 0 <= data < len(pool) else ""
    if dtype == 0x12:
        return "true" if data else "false"
    if dtype == 0x10:
        return str(struct.unpack("<i", struct.pack("<I", data))[0])
    if dtype == 0x11:
        return "0x%x" % data
    if dtype == 0x01:
        return "@0x%08x" % data
    if dtype == 0x02:
        return "?0x%08x" % data
    if dtype == 0x04:
        return repr(struct.unpack("<f", struct.pack("<I", data))[0])
    return "type%02x:0x%x" % (dtype, data)


def parse_binary_xml(d: bytes) -> Element:
    if len(d) < 8 or struct.unpack_from("<H", d, 0)[0] != RES_XML:
        raise AxmlError("not a binary XML document")
    pool, res_ids, stack, root = [], [], [], None
    off = struct.unpack_from("<H", d, 2)[0]
    total = min(struct.unpack_from("<I", d, 4)[0], len(d))
    while off + 8 <= total:
        ctype, hsize, size = struct.unpack_from("<HHI", d, off)
        if size < 8 or off + size > len(d):
            raise AxmlError("chunk at 0x%x has a bad size" % off)
        if ctype == RES_STRING_POOL:
            pool = _string_pool(d, off)
        elif ctype == RES_XML_RESOURCE_MAP:
            res_ids = list(struct.unpack_from("<%dI" % ((size - hsize) // 4), d, off + hsize))
        elif ctype == RES_START_ELEMENT:
            ns, name, a_start, a_size, a_count = struct.unpack_from("<IIHHH", d, off + 16)
            el = Element(pool[name] if 0 <= name < len(pool) else "?")
            p = off + 16 + a_start
            for _ in range(a_count):
                ans, aname, raw, vsize, _r0, dtype, data = struct.unpack_from("<IIIHBBI", d, p)
                p += a_size or 20
                nm = pool[aname] if 0 <= aname < len(pool) else ""
                if not nm and aname < len(res_ids):
                    nm = ATTR_BY_ID.get(res_ids[aname], "attr_0x%08x" % res_ids[aname])
                el.attrs[nm or "?"] = _fmt(dtype, data, raw, pool)
            if stack:
                stack[-1].children.append(el)
            else:
                root = root or el
            stack.append(el)
        elif ctype == RES_END_ELEMENT:
            if stack:
                stack.pop()
        off += size
    if root is None:
        raise AxmlError("document has no root element")
    return root


def _from_et(e) -> Element:
    el = Element(e.tag.split("}")[-1])
    for k, v in e.attrib.items():
        el.attrs[k.split("}")[-1]] = v
    el.text = (e.text or "").strip() or None
    for c in e:
        el.children.append(_from_et(c))
    return el


def parse_xml(d: bytes) -> Element:
    """Binary AXML or plain-text XML -> Element tree."""
    if d[:2] == b"\x03\x00":
        return parse_binary_xml(d)
    try:
        return _from_et(ET.fromstring(d))
    except ET.ParseError as e:
        raise AxmlError("not binary or text XML: %s" % e)


# ------------------------------------------------------------------ manifest
COMPONENT_TAGS = {"activity": "activities", "activity-alias": "activity_aliases", "service": "services",
                  "receiver": "receivers", "provider": "providers"}


def _resolve(pkg, name):
    if not name:
        return name
    if name.startswith("."):
        return (pkg or "") + name
    if "." not in name and pkg:
        return pkg + "." + name
    return name


def manifest_info(root: Element) -> dict:
    if root.tag != "manifest":
        raise AxmlError("root element is <%s>, not <manifest>" % root.tag)
    pkg = root.attrs.get("package", "")
    info = {"package": pkg, "version_code": root.attrs.get("versionCode"), "version_name": root.attrs.get("versionName"),
            "uses_permissions": sorted({e.attrs.get("name", "") for t in ("uses-permission", "uses-permission-sdk-23")
                                         for e in root.find_all(t)}),
            "permissions_declared": sorted({e.attrs.get("name", "") for e in root.find_all("permission")}),
            "components": {v: [] for v in COMPONENT_TAGS.values()}, "meta_data": []}
    sdk = next(root.find_all("uses-sdk"), None)
    info["min_sdk"] = sdk.attrs.get("minSdkVersion") if sdk else None
    info["target_sdk"] = sdk.attrs.get("targetSdkVersion") if sdk else None
    app = next(root.find_all("application"), None)
    info["application"] = None
    if app:
        info["application"] = {"name": _resolve(pkg, app.attrs.get("name", "")) or None,
                               "label": app.attrs.get("label"), "debuggable": app.attrs.get("debuggable"),
                               "extract_native_libs": app.attrs.get("extractNativeLibs"),
                               "allow_backup": app.attrs.get("allowBackup"), "theme": app.attrs.get("theme")}
        for md in app.find_all("meta-data"):
            info["meta_data"].append({"name": md.attrs.get("name"), "value": md.attrs.get("value") or md.attrs.get("resource")})
        for tag, key in COMPONENT_TAGS.items():
            for c in app.find_all(tag):
                actions, cats = [], []
                for f in c.find_all("intent-filter"):
                    actions += [a.attrs.get("name") for a in f.find_all("action")]
                    cats += [a.attrs.get("name") for a in f.find_all("category")]
                rec = {"name": _resolve(pkg, c.attrs.get("name", "")), "exported": c.attrs.get("exported"),
                       "enabled": c.attrs.get("enabled"), "permission": c.attrs.get("permission"),
                       "process": c.attrs.get("process"), "actions": sorted(set(actions)), "categories": sorted(set(cats)),
                       "launcher": "android.intent.category.LAUNCHER" in cats}
                if tag == "activity-alias":
                    rec["target"] = _resolve(pkg, c.attrs.get("targetActivity", ""))
                if tag == "provider":
                    rec["authorities"] = c.attrs.get("authorities")
                info["components"][key].append(rec)
    return info


def parse_manifest(data: bytes) -> dict:
    return manifest_info(parse_xml(data))


def diff_manifest(a: dict, b: dict) -> dict:
    """Semantic difference of two manifest summaries."""
    out = {"package": [a["package"], b["package"]] if a["package"] != b["package"] else None,
           "version": None, "permissions_added": sorted(set(b["uses_permissions"]) - set(a["uses_permissions"])),
           "permissions_removed": sorted(set(a["uses_permissions"]) - set(b["uses_permissions"])),
           "components_added": [], "components_removed": [], "components_changed": [], "application_changed": {}}
    if (a["version_code"], a["version_name"]) != (b["version_code"], b["version_name"]):
        out["version"] = {"a": [a["version_code"], a["version_name"]], "b": [b["version_code"], b["version_name"]]}
    for key in COMPONENT_TAGS.values():
        ma = {c["name"]: c for c in a["components"][key]}
        mb = {c["name"]: c for c in b["components"][key]}
        out["components_added"] += [{"type": key, "name": n} for n in sorted(set(mb) - set(ma))]
        out["components_removed"] += [{"type": key, "name": n} for n in sorted(set(ma) - set(mb))]
        for n in sorted(set(ma) & set(mb)):
            diffs = {k: [ma[n].get(k), mb[n].get(k)] for k in ma[n] if ma[n].get(k) != mb[n].get(k)}
            if diffs:
                out["components_changed"].append({"type": key, "name": n, "changes": diffs})
    aa, ab = a.get("application") or {}, b.get("application") or {}
    out["application_changed"] = {k: [aa.get(k), ab.get(k)] for k in set(aa) | set(ab) if aa.get(k) != ab.get(k)}
    out["sdk_changed"] = {k: [a[k], b[k]] for k in ("min_sdk", "target_sdk") if a[k] != b[k]}
    return out


def layout_summary(root: Element) -> dict:
    """Custom view classes (tags with a dot), and text-like attribute values, of one layout."""
    custom, texts = set(), set()
    for e in root.walk():
        if "." in e.tag:
            custom.add(e.tag)
        for k in ("text", "hint", "contentDescription", "title", "label", "class", "name"):
            v = e.attrs.get(k)
            if v and not v.startswith("@") and len(v) < 200:
                if k in ("class", "name") and "." in v:
                    custom.add(v)
                elif k not in ("class", "name"):
                    texts.add(v)
    return {"custom_views": sorted(custom), "texts": sorted(texts)[:100]}
