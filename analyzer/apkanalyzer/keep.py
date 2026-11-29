"""Keep-list generation.

Final lists = automatic selection  UNION  every user entry (workflow input, input/analyze/custom-keep.txt,
edited keep-*.txt).  Nothing the user lists is ever overwritten; `keep-report.json` records why each entry is in.

Selection:  menu candidates (confidence >= min_conf)  +  classes bound to the analysed library's natives
            +  the manifest <application> class  +  user classes
Expansion:  nested classes (Outer$Inner both ways)  ->  dependency closure over referenced classes that exist in the DEX
            (depth `dep_depth`, never into the excluded library prefixes, capped at `max_classes`)."""
import os

from . import util
from .dex import descriptor_to_name
from .menu import CONF_RANK

DEFAULT_EXCLUDE = ("androidx.", "android.", "kotlin.", "kotlinx.", "java.", "javax.", "dalvik.", "com.google.android.",
                   "com.google.firebase.", "org.jetbrains.", "org.intellij.")


def parse_user_entries(text_or_lines):
    """Accepts a comma/newline separated string or a list of lines.  '#' starts a comment."""
    if isinstance(text_or_lines, str):
        text_or_lines = text_or_lines.replace(",", "\n").splitlines()
    out = []
    for line in text_or_lines:
        line = line.split("#", 1)[0].strip()
        if line:
            out.append(line)
    return out


def classify_entry(entry, class_names, class_list_prefixes):
    """-> (kind 'class'|'package', normalised dotted name, found_in_dex)"""
    s = entry.strip()
    if s.startswith("L") and s.endswith(";") and "/" in s:
        s = s[1:-1]
    s = s.replace("/", ".")
    wildcard = s.endswith(".*")
    if wildcard:
        s = s[:-2]
    s = s.rstrip(".")
    if not wildcard and s in class_names:
        return "class", s, True
    if wildcard or s in class_list_prefixes:
        return "package", s, s in class_list_prefixes
    last = s.rsplit(".", 1)[-1]
    if "$" in s or (last[:1].isupper()):
        return "class", s, False
    return "package", s, False


def generate(classes, candidates, jni_classes=(), manifest_packages=(), app_classes=(), user_entries=(),
             dep_depth=2, max_classes=3000, min_conf="Medium", max_auto_package_classes=150, exclude=DEFAULT_EXCLUDE):
    """classes: {dotted name: DexClass}.  Returns a dict (see keys at the end)."""
    names = set(classes)
    prefixes = set()
    pkg_count = {}
    for n in names:
        p = n.rsplit(".", 1)[0] if "." in n else ""
        pkg_count[p] = pkg_count.get(p, 0) + 1
        parts = p.split(".")
        for i in range(1, len(parts) + 1):
            prefixes.add(".".join(parts[:i]))
    nested = {}
    for n in names:
        if "$" in n:
            nested.setdefault(n.split("$", 1)[0], []).append(n)
    prov = {}            # class -> set of reasons
    pkg_prov = {}

    def add_class(n, why):
        if n in names or n:
            prov.setdefault(n, set()).add(why)

    # ---- user entries first (they win every capacity decision)
    unmatched = []
    user_classes, user_pkgs = [], []
    for e in user_entries:
        kind, nm, found = classify_entry(e, names, prefixes)
        if not found:
            unmatched.append({"entry": e, "treated_as": kind,
                              "note": "no matching class/package in the analysed DEX files; kept in the list anyway "
                                      "(it may live in a DEX that was not analysed)"})
        (user_classes if kind == "class" else user_pkgs).append(nm)
    for n in user_classes:
        add_class(n, "user: custom keep")
    for p in user_pkgs:
        pkg_prov.setdefault(p, set()).add("user: custom keep")
    # ---- automatic selection
    min_rank = CONF_RANK[min_conf]
    for c in candidates:
        if CONF_RANK[c["confidence"]] >= min_rank:
            add_class(c["class"], "menu candidate (%s, score %s)" % (c["confidence"], c["score"]))
            if c["confidence"] == "High" and pkg_count.get(c["package"], 10 ** 9) <= max_auto_package_classes:
                pkg_prov.setdefault(c["package"], set()).add("package of a High-confidence menu candidate (%d classes)" % pkg_count[c["package"]])
    unmatched_auto = []
    for n in sorted(jni_classes):
        if n in names:
            add_class(n, "implements native methods of the analysed library")
        else:
            unmatched_auto.append({"class": n, "note": "named by a native symbol/registration of the library but not defined in the analysed DEX files; not added"})
    for n in app_classes:
        if n:
            add_class(n, "manifest <application> class")
    for p in manifest_packages:
        if p:
            pkg_prov.setdefault(p, set()).add("manifest package")
    # ---- classes of kept packages count as selected (for the dependency walk only)
    selected = set(prov)
    seeds = set(selected)
    for p in pkg_prov:
        for n in names:
            if n.startswith(p + ".") and len(seeds) < max_classes:
                seeds.add(n)
    # ---- nested classes
    def nest(n):
        out = set()
        outer = n.split("$", 1)[0]
        if "$" in n and outer in names:
            out.add(outer)
        out |= set(nested.get(outer, []))
        return out - {n}
    for n in list(seeds):
        for m in nest(n):
            if m not in prov:
                prov.setdefault(m, set()).add("nested/outer class of " + n)
    # ---- dependency closure
    truncated = False
    frontier = {n for n in set(prov) | seeds if n in names}
    seen = set(frontier)
    for depth in range(1, max(0, dep_depth) + 1):
        nxt = set()
        for n in frontier:
            c = classes[n]
            for t in c.type_refs:
                d = descriptor_to_name(t)
                if d in names and d not in seen and not d.startswith(exclude):
                    nxt.add(d)
                    prov.setdefault(d, set()).add("dependency (depth %d) of %s" % (depth, n))
        nxt -= seen
        for d in list(nxt):
            for m in nest(d):
                if m not in seen and m not in prov:
                    prov.setdefault(m, set()).add("nested/outer class of " + d)
                    nxt.add(m)
        seen |= nxt
        frontier = nxt
        if len(prov) >= max_classes:
            truncated = True
            break
    # capacity: drop dependency-only entries beyond the cap, never user/candidate ones
    if len(prov) > max_classes:
        truncated = True
        droppable = sorted(n for n, w in prov.items() if all(x.startswith(("dependency", "nested")) for x in w))
        for n in droppable[:len(prov) - max_classes]:
            del prov[n]
    classes_out = sorted(prov)
    # packages that are already covered by a broader kept package are redundant
    pkgs = sorted(pkg_prov)
    return {
        "packages": pkgs,
        "classes": classes_out,
        "provenance": {"packages": {p: sorted(w) for p, w in sorted(pkg_prov.items())},
                       "classes": {c: sorted(w) for c, w in sorted(prov.items())}},
        "unmatched_user_entries": unmatched,
        "unmatched_auto_entries": unmatched_auto,
        "dependency_truncated": truncated,
        "settings": {"dep_depth": dep_depth, "max_classes": max_classes, "min_confidence": min_conf,
                     "max_auto_package_classes": max_auto_package_classes, "excluded_prefixes": list(exclude)},
    }


def smali_path(class_name):
    """com.x.Foo$Bar -> com/x/Foo$Bar.smali"""
    return class_name.replace(".", "/") + ".smali"


def write_outputs(result, outdir, jni_lines):
    os.makedirs(outdir, exist_ok=True)
    hdr = ["Generated by apkanalyzer. Edit freely: add your own lines to input/analyze/custom-keep.txt (they are merged, never overwritten).",
           "One entry per line. Lines starting with # are comments."]
    util.write_lines(os.path.join(outdir, "keep-packages.txt"), result["packages"],
                     hdr + ["Packages: everything under the package (sub-packages included) is kept by scripts/slim.sh."])
    util.write_lines(os.path.join(outdir, "keep-classes.txt"), result["classes"],
                     hdr + ["Classes (dotted names; nested classes as Outer$Inner). slim.sh keeps Outer.smali and Outer$*.smali."])
    util.write_lines(os.path.join(outdir, "jni-symbols.txt"), jni_lines,
                     ["symbol<TAB>java class<TAB>method<TAB>signature<TAB>confidence<TAB>library [abi]",
                      "Class/method are only filled when supported by evidence."])
    util.write_json(os.path.join(outdir, "keep-report.json"), {k: result[k] for k in
                    ("provenance", "unmatched_user_entries", "unmatched_auto_entries", "dependency_truncated", "settings")})
