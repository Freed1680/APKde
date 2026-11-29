"""Synthetic binary XML (AXML) and APK-zip builders for the tests (not produced by aapt)."""
import struct
import zipfile


def _pool(strings, utf8=False):
    data = bytearray()
    offs = []
    for s in strings:
        offs.append(len(data))
        if utf8:
            b = s.encode("utf-8")
            assert len(s) < 128 and len(b) < 128
            data += bytes([len(s), len(b)]) + b + b"\x00"
        else:
            data += struct.pack("<H", len(s)) + s.encode("utf-16-le") + b"\x00\x00"
    while len(data) % 4:
        data.append(0)
    hsize = 28
    sstart = hsize + 4 * len(strings)
    flags = 0x100 if utf8 else 0
    size = sstart + len(data)
    return struct.pack("<HHIIIIII", 1, hsize, size, len(strings), 0, flags, sstart, 0) + \
        struct.pack("<%dI" % len(strings), *offs) + bytes(data)


def build_axml(root, utf8=False, resource_ids=None):
    """root = (tag, {attr: value}, [children]).  Values: str, bool, int.  Attr names may be 'ns:name'
    (namespace uri = android) or plain.  If resource_ids is given ({name: id}), the string pool entries of those
    attribute names are emptied so the parser must fall back to the resource-id map."""
    strings = ["android", "http://schemas.android.com/apk/res/android"]
    idx = {s: i for i, s in enumerate(strings)}

    def S(s):
        if s not in idx:
            idx[s] = len(strings)
            strings.append(s)
        return idx[s]

    events = []

    def walk(node):
        tag, attrs, kids = node
        a = []
        for k, v in attrs.items():
            ns = 1 if k.startswith("android:") else NO
            name = k.split(":", 1)[1] if ":" in k else k
            a.append((ns, name, v))
        events.append(("start", tag, a))
        for c in kids:
            walk(c)
        events.append(("end", tag, None))
    NO = 0xFFFFFFFF
    walk(root)
    # intern in a stable order
    for ev in events:
        S(ev[1])
        if ev[0] == "start":
            for _, n, v in ev[2]:
                S(n)
                if isinstance(v, str):
                    S(v)
    res_map = None
    name_override = {}
    if resource_ids:
        # attribute names must come first in the pool to line up with the resource map
        names = list(resource_ids)
        rest = [s for s in strings if s not in names]
        strings[:] = names + rest
        idx.clear()
        idx.update({s: i for i, s in enumerate(strings)})
        res_map = struct.pack("<HHI", 0x0180, 8, 8 + 4 * len(names)) + struct.pack("<%dI" % len(names), *[resource_ids[n] for n in names])
        name_override = {n: True for n in names}
    pool_strings = list(strings)
    if resource_ids:
        for n in resource_ids:
            pool_strings[idx[n]] = ""        # name only recoverable through the resource map
    body = bytearray()
    body += struct.pack("<HHIIIII", 0x0100, 16, 24, 1, 0xFFFFFFFF, idx["android"], idx["http://schemas.android.com/apk/res/android"])
    for ev in events:
        if ev[0] == "start":
            attrs = ev[2]
            chunk = struct.pack("<HHIII", 0x0102, 16, 0, 1, 0xFFFFFFFF)
            chunk += struct.pack("<IIHHHHHH", NO, idx[ev[1]], 20, 20, len(attrs), 0, 0, 0)
            for ns, n, v in attrs:
                if isinstance(v, bool):
                    chunk += struct.pack("<IIIHBBI", ns, idx[n], NO, 8, 0, 0x12, 0xFFFFFFFF if v else 0)
                elif isinstance(v, int):
                    chunk += struct.pack("<IIIHBBI", ns, idx[n], NO, 8, 0, 0x10, v & 0xFFFFFFFF)
                else:
                    chunk += struct.pack("<IIIHBBI", ns, idx[n], idx[v], 8, 0, 0x03, idx[v])
            chunk = chunk[:4] + struct.pack("<I", len(chunk)) + chunk[8:]
            body += chunk
        else:
            body += struct.pack("<HHIIIII", 0x0103, 16, 24, 1, 0xFFFFFFFF, NO, idx[ev[1]])
    body += struct.pack("<HHIIIII", 0x0101, 16, 24, 1, 0xFFFFFFFF, idx["android"], idx["http://schemas.android.com/apk/res/android"])
    pool = _pool(pool_strings, utf8)
    out = pool + (res_map or b"") + bytes(body)
    return struct.pack("<HHI", 0x0003, 8, 8 + len(out)) + out


def manifest(package, activities=(), services=(), permissions=(), receivers=(), version_code=1, debuggable=False,
             launcher=None, extra_app_attrs=None, utf8=False, resource_ids=None):
    app_attrs = {"android:label": "Game", "android:debuggable": debuggable}
    app_attrs.update(extra_app_attrs or {})
    kids = []
    for a in activities:
        filt = []
        if a == launcher:
            filt = [("intent-filter", {}, [("action", {"android:name": "android.intent.action.MAIN"}, []),
                                            ("category", {"android:name": "android.intent.category.LAUNCHER"}, [])])]
        kids.append(("activity", {"android:name": a, "android:exported": a == launcher}, filt))
    for s in services:
        kids.append(("service", {"android:name": s, "android:exported": False}, []))
    for r in receivers:
        kids.append(("receiver", {"android:name": r}, []))
    root = ("manifest", {"package": package, "android:versionCode": version_code, "android:versionName": "1.%d" % version_code},
            [("uses-sdk", {"android:minSdkVersion": 21, "android:targetSdkVersion": 33}, [])]
            + [("uses-permission", {"android:name": p}, []) for p in permissions]
            + [("application", app_attrs, kids)])
    return build_axml(root, utf8=utf8, resource_ids=resource_ids)


def layout(*tags_and_texts):
    kids = [(t, {"android:text": txt} if txt else {}, []) for t, txt in tags_and_texts]
    return build_axml(("LinearLayout", {}, kids))


def build_zip(path, entries, deflate=True):
    """entries: {name: bytes}.  Names are written exactly as given (including hostile ones)."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED if deflate else zipfile.ZIP_STORED) as z:
        for name, data in entries.items():
            z.writestr(zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED if deflate else zipfile.ZIP_STORED)
    return path
