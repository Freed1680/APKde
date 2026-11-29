"""Menu code discovery.

Words such as Menu / Overlay / Hack / Cheat are SEARCH HINTS ONLY: a name that contains them adds a little score but can
never lift a class above "Low" on its own.  Confidence comes from evidence that does not depend on naming:

  hard evidence kinds
    jni_binding_confirmed / jni_binding_strong   the class' native method is implemented by the analysed library
    loads_native_library      the class calls System.loadLibrary / load and holds the library's name as a string constant
    native_methods_declared   the class declares `native` methods
    overlay_api               the class calls WindowManager.addView / Settings.canDrawOverlays
    manifest_component        declared as activity / service / receiver / provider
    layout_custom_view        used as a custom view tag in a layout XML
    calls_native_bridge       the class references a class that declares native methods bound by the library
    only_in_one_apk / changed_vs_other  the class differs between the two APKs (from the DEX comparison)

  Confidence:  High   = a confirmed/strong JNI binding, or (loads the library AND (overlay API OR declares natives))
               Medium = two or more hard evidence kinds, or one hard kind with a total score >= 6
               Low    = anything else that scored; `hint_only` is true when no hard evidence exists at all."""
import re
import struct

from .dex import descriptor_to_name

HINTS = {          # word -> weight (tokens of the class / package / method name, case-insensitive)
    "modmenu": 3, "floatingmenu": 3, "menu": 2, "overlay": 2, "floating": 1, "float": 1, "hack": 2, "cheat": 2,
    "customview": 1, "nativebridge": 2, "native": 1, "bridge": 1, "dialog": 1, "settings": 1, "config": 1,
    "configuration": 1, "esp": 1, "imgui": 2, "mod": 1,
}
UI_SUPERS = {"Landroid/view/View;", "Landroid/view/ViewGroup;", "Landroid/widget/FrameLayout;", "Landroid/widget/LinearLayout;",
             "Landroid/widget/RelativeLayout;", "Landroid/app/Dialog;", "Landroid/app/Activity;", "Landroid/app/Service;",
             "Landroid/widget/PopupWindow;", "Landroid/app/DialogFragment;", "Landroidx/fragment/app/DialogFragment;",
             "Landroid/content/BroadcastReceiver;", "Landroid/view/SurfaceView;", "Landroid/opengl/GLSurfaceView;"}
LOAD_LIB = ("Ljava/lang/System;->loadLibrary", "Ljava/lang/System;->load", "Ljava/lang/Runtime;->loadLibrary",
            "Ljava/lang/Runtime;->load")
OVERLAY = ("Landroid/view/WindowManager;->addView", "Landroid/provider/Settings;->canDrawOverlays",
           "Landroid/view/WindowManager;->updateViewLayout")
CONF_RANK = {"High": 3, "Medium": 2, "Low": 1}


def tokens(name):
    """'com.x.FloatingMenuView$Inner' -> lowercase word set incl. camel-case parts and the joined form."""
    raw = re.split(r"[.$_/]", name)
    out = set()
    for part in raw:
        low = part.lower()
        if low:
            out.add(low)
        for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", part):
            out.add(w.lower())
    return out


def hint_hits(text_tokens, joined):
    hits = {}
    for w, weight in HINTS.items():
        if w in text_tokens or (len(w) > 4 and w in joined):
            hits[w] = weight
    return hits


def arsc_strings(data: bytes, limit=100000):
    """Global string pool of resources.arsc (just the strings; no table parsing)."""
    try:
        t, hs, size = struct.unpack_from("<HHI", data, 0)
        if t != 0x0002:
            return []
        off = hs
        ct, chs, csz = struct.unpack_from("<HHI", data, off)
        if ct != 0x0001:
            return []
        n, _ns, flags, sstart, _ss = struct.unpack_from("<5I", data, off + 8)
        offs = struct.unpack_from("<%dI" % min(n, limit), data, off + chs)
        utf8 = bool(flags & 0x100)
        out = []
        for o in offs:
            p = off + sstart + o
            if utf8:
                l = data[p]
                p += 2 if l & 0x80 else 1
                bl = data[p]
                p += 1
                if bl & 0x80:
                    bl = ((bl & 0x7F) << 8) | data[p]
                    p += 1
                out.append(data[p:p + bl].decode("utf-8", "replace"))
            else:
                (l,) = struct.unpack_from("<H", data, p)
                p += 2
                if l & 0x8000:
                    p += 2
                out.append(data[p:p + l * 2].decode("utf-16-le", "replace"))
        return out
    except (struct.error, IndexError):
        return []


def discover(apks, lib_basename=None, dex_diff=None, limit=300):
    """apks: [{"label": "base"|"other", "classes": [DexClass], "manifest": dict|None, "layouts": {class: [layout names]},
               "native": [library reports (analyze_library dicts) of the target library]}]
    dex_diff: result of dexdiff.compare_dex (used for the only_in / changed evidence).  Returns the candidate document body."""
    lib_stem = (lib_basename or "").lower()
    if lib_stem.startswith("lib") and lib_stem.endswith(".so"):
        lib_stem = lib_stem[3:-3]
    elif lib_stem.endswith(".so"):
        lib_stem = lib_stem[:-3]
    changed_names, added_b, removed_a = set(), set(), set()
    if dex_diff:
        cl = dex_diff["class"]
        changed_names = {c["class"] for c in cl["changed"]["items"]}
        added_b = {c["class"] for c in cl["added"]["items"]}
        removed_a = {c["class"] for c in cl["removed"]["items"]}
    merged = {}          # class name -> candidate record
    unresolved_native = []
    for apk in apks:
        label = apk["label"]
        by_desc = {c.descriptor: c for c in apk["classes"]}
        natives_here = {c.name for c in apk["classes"] if c.native_methods}
        # JNI bindings from the library report(s): class -> [(method, confidence, how, abi)]
        bound = {}
        for rep in apk.get("native", []):
            for nm in rep.get("native_methods", []):
                if nm.get("class"):
                    bound.setdefault(nm["class"], []).append((nm.get("method"), nm.get("confidence"), nm.get("how"), rep.get("abi"), rep.get("name")))
                else:
                    unresolved_native.append({"apk": label, "library": rep.get("name"), "abi": rep.get("abi"), "method": nm.get("method"),
                                              "signature": nm.get("signature"), "address": nm.get("address"),
                                              "confidence": nm.get("confidence"), "how": nm.get("how"),
                                              "note": "Java class could not be derived from evidence; not invented"})
        manifest = apk.get("manifest") or {}
        comps = {}
        for kind, lst in (manifest.get("components") or {}).items():
            for c in lst:
                comps[c["name"]] = (kind, c)
        app_cls = ((manifest.get("application") or {}).get("name"))
        perms = set(manifest.get("uses_permissions") or [])
        # who extends a UI class (resolved through the DEX super-chain)
        def ui_super(c, depth=0):
            s = c.superclass
            while s and depth < 12:
                if s in UI_SUPERS:
                    return s
                nxt = by_desc.get(s)
                s = nxt.superclass if nxt else None
                depth += 1
            return None
        bridge_classes = set(bound) | natives_here
        for c in apk["classes"]:
            if c.error:
                continue
            ev, score = [], 0
            hard = set()

            def add(kind, pts, text, hard_kind=True):
                nonlocal score
                ev.append({"kind": kind, "points": pts, "detail": text})
                score += pts
                if hard_kind:
                    hard.add(kind)
            name = c.name
            nt = tokens(name)
            hits = hint_hits(nt, name.lower().replace(".", "").replace("$", "").replace("_", ""))
            if hits:
                pts = min(sum(hits.values()), 4)
                add("name_hint", pts, "name/package contains search hint(s) %s (hint only, not proof)" % sorted(hits), hard_kind=False)
            if name in comps:
                kind, cinfo = comps[name]
                pts = 1 if cinfo.get("launcher") else 3
                add("manifest_component", pts, "declared in AndroidManifest as %s%s" % (kind[:-1] if kind.endswith("s") else kind,
                                                                                       " (launcher)" if cinfo.get("launcher") else ""))
                if kind == "services" and "android.permission.SYSTEM_ALERT_WINDOW" in perms:
                    add("overlay_permission_context", 1, "service in an app holding SYSTEM_ALERT_WINDOW", hard_kind=False)
            if app_cls and name == app_cls:
                add("manifest_component", 1, "the <application> class")
            if c.native_methods:
                add("native_methods_declared", 3, "declares native method(s): %s" % ", ".join(sorted({m.name for m in c.native_methods})[:8]))
            if name in bound:
                best = max(bound[name], key=lambda b: {"Confirmed": 3, "Strong Evidence": 2, "Candidate": 1}.get(b[1], 0))
                kind = {"Confirmed": "jni_binding_confirmed", "Strong Evidence": "jni_binding_strong"}.get(best[1], "jni_binding_candidate")
                pts = {"Confirmed": 6, "Strong Evidence": 5}.get(best[1], 2)
                add(kind, pts, "library %s binds native %s (%s, %s)" % (best[4], best[0], best[2], best[1]),
                    hard_kind=kind != "jni_binding_candidate")
            loads = any(r in c.method_refs for r in LOAD_LIB)
            if loads and lib_stem and any(lib_stem == s.lower() or lib_stem + ".so" == s.lower() or "lib" + lib_stem + ".so" == s.lower() for s in c.strings):
                add("loads_native_library", 5, "calls System.loadLibrary/load with the constant '%s'" % lib_stem)
            elif loads:
                add("loads_native_library_other", 1, "calls System.loadLibrary/load (library name constant not '%s')" % lib_stem, hard_kind=False)
            ov = [r for r in OVERLAY if r in c.method_refs]
            if ov:
                add("overlay_api", 3, "calls " + ", ".join(o.split(";->")[1] for o in ov) + " (floating UI)")
            us = ui_super(c)
            if us:
                add("ui_superclass", 1, "extends %s" % descriptor_to_name(us), hard_kind=False)
            if name in (apk.get("layouts") or {}):
                add("layout_custom_view", 3, "used as a custom view in layout(s): %s" % ", ".join(sorted(apk["layouts"][name])[:5]))
            sh = [s for s in c.strings if any(w in s.lower() for w in ("menu", "hack", "cheat", "god mode", "overlay"))]
            if sh:
                add("string_hint", min(len(sh), 2), "string constants with hint words: %s" % ", ".join(repr(s[:40]) for s in sorted(sh)[:3]),
                    hard_kind=False)
            refs_bridge = sorted(descriptor_to_name(t) for t in c.type_refs if descriptor_to_name(t) in bridge_classes and descriptor_to_name(t) != name)
            if refs_bridge and name not in bound:
                add("calls_native_bridge", 2, "references class(es) with native methods: %s" % ", ".join(refs_bridge[:4]))
            if dex_diff:
                if label == "other" and name in added_b:
                    add("only_in_one_apk", 2, "class exists only in the compare APK")
                elif label == "base" and name in removed_a:
                    add("only_in_one_apk", 2, "class exists only in the base APK")
                elif name in changed_names:
                    add("changed_vs_other", 2, "class differs between the two APKs")
            if score < 3 or (not hard and score < 4):
                continue
            rec = merged.get(name)
            methods = sorted({m.name for m in c.native_methods} | {m.name for m in c.methods if hint_hits(tokens(m.name), m.name.lower())})[:12]
            libs = sorted({"%s [%s]" % (b[4], b[3]) for b in bound.get(name, [])})
            if rec is None:
                rec = {"package": c.package, "class": name, "methods": methods, "source_dex": {}, "present_in": [],
                       "native_libraries": libs, "score": 0, "evidence": [], "_hard": set()}
                merged[name] = rec
            rec["source_dex"][label] = c.dex_name
            rec["present_in"].append(label)
            if score > rec["score"]:
                rec["score"] = score
                rec["evidence"] = ev
                rec["methods"] = methods
            rec["_hard"] |= hard
            rec["native_libraries"] = sorted(set(rec["native_libraries"]) | set(libs))
    out = []
    for rec in merged.values():
        kinds = {e["kind"] for e in rec["evidence"]}
        hard = rec.pop("_hard")
        strong_jni = bool(kinds & {"jni_binding_confirmed", "jni_binding_strong"})
        if strong_jni or ("loads_native_library" in kinds and ("overlay_api" in kinds or "native_methods_declared" in kinds)):
            conf = "High"
        elif len(hard) >= 2 or (len(hard) == 1 and rec["score"] >= 6):
            conf = "Medium"
        else:
            conf = "Low"
        rec["confidence"] = conf
        rec["hint_only"] = not hard
        rec["reasons"] = [e["detail"] for e in sorted(rec["evidence"], key=lambda e: -e["points"])][:6]
        out.append(rec)
    out.sort(key=lambda r: (-CONF_RANK[r["confidence"]], -r["score"], r["class"]))
    return {"candidates": out[:limit], "candidates_total": len(out), "candidates_truncated": len(out) > limit,
            "unresolved_native": unresolved_native[:500]}
