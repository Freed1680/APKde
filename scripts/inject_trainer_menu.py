#!/usr/bin/env python3
"""Install the blank trainer menu (project-template/trainer-menu) into an apktool project and hook it into ONE Activity.

usage: inject_trainer_menu.py --project work/base --activity com.example.Main --apk base.apk [--template project-template/trainer-menu]

A classes*.dex file can hold at most 65,536 method/field/type/proto ids. A dex that is already full cannot take even one
new reference (apktool then fails with 'Unsigned short value out of range: 65536'). So with --apk the script reads the id
counts from every classes*.dex header of the APK and:
  - hooks the requested Activity if its dex has room; otherwise walks up its superclasses (only classes that are in the
    project) and hooks the nearest one whose dex has room (onResume of a superclass also runs for the subclass)
  - puts the menu classes into the highest-numbered dex that has room for them
Hook: if the class has onResume()V, `TrainerMenu.attach(this)` is inserted right after its invoke-super; otherwise a
`public onResume()V` (super call + attach) is appended. The superclass used by invoke-super is read from the class's own
'.super' line (nothing is guessed).
Exit 1 with nothing changed when: the Activity .smali is missing/ambiguous, no class in the chain has room, the class is
already hooked, or the menu classes already exist in the project.
"""
import argparse
import os
import re
import shutil
import struct
import sys
import zipfile

HOOK_CLASS = "Lcom/apkde/trainer/TrainerMenu;"
ATTACH_LINE = "    invoke-static {p0}, Lcom/apkde/trainer/TrainerMenu;->attach(Landroid/app/Activity;)V"
LIMIT = 65536
# free ids a dex must still have (generous margins; the hook adds ~3 methods + 1 type, the menu ~35 methods, ~16 types)
NEED_HOOK = {"methods": 8, "types": 4, "protos": 4}
NEED_MENU = {"methods": 64, "fields": 8, "types": 32, "protos": 16}

METHOD = """
.method public onResume()V
    .locals 0

    invoke-super {{p0}}, {sup}->onResume()V

    invoke-static {{p0}}, Lcom/apkde/trainer/TrainerMenu;->attach(Landroid/app/Activity;)V

    return-void
.end method
"""


def die(msg):
    sys.stderr.write("ERROR: %s\n" % msg)
    sys.exit(1)


def smali_dirs(project):
    return sorted((d for d in os.listdir(project) if re.fullmatch(r"smali(_classes\d+)?", d)),
                  key=lambda d: int(re.sub(r"\D", "", d) or 1))


def dex_counts(apk):
    """{smali folder name: {strings,types,protos,fields,methods}} from the dex headers inside the APK."""
    out = {}
    with zipfile.ZipFile(apk) as z:
        for n in z.namelist():
            m = re.fullmatch(r"classes(\d*)\.dex", n)
            if not m:
                continue
            with z.open(n) as f:
                h = f.read(0x70)
            if len(h) < 0x70 or h[:4] != b"dex\n":
                continue
            vals = [struct.unpack_from("<I", h, off)[0] for off in (0x38, 0x40, 0x48, 0x50, 0x58)]
            key = "smali" if m.group(1) == "" else "smali_classes%s" % m.group(1)
            out[key] = dict(zip(("strings", "types", "protos", "fields", "methods"), vals))
    return out


def fits(c, need):
    return all(LIMIT - c[k] >= v for k, v in need.items())


def locate(project, dirs, cls_path):
    hits = [d for d in dirs if os.path.isfile(os.path.join(project, d, cls_path + ".smali"))]
    return hits


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--activity", required=True, help="fully qualified class name, e.g. com.example.Main")
    ap.add_argument("--apk", help="the APK the project was decoded from (to read dex id counts)")
    ap.add_argument("--template", default="project-template/trainer-menu")
    a = ap.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9_.$]+", a.activity):
        die("bad activity class name")
    dirs = smali_dirs(a.project)
    if not dirs:
        die("no smali*/ folder in %s (is it a full apktool decode?)" % a.project)
    counts = dex_counts(a.apk) if a.apk else {}
    if counts:
        print("dex id counts (free = 65536 - used):")
        for d in dirs:
            c = counts.get(d)
            if c:
                print("  %-15s methods %5d (free %5d)  fields %5d (free %5d)  types %5d (free %5d)  protos %5d (free %5d)" % (
                    d, c["methods"], LIMIT - c["methods"], c["fields"], LIMIT - c["fields"],
                    c["types"], LIMIT - c["types"], c["protos"], LIMIT - c["protos"]))
            else:
                print("  %-15s (no matching dex header found)" % d)
    if os.path.isdir(os.path.join(a.project, dirs[0], "com", "apkde", "trainer")) or any(
            os.path.exists(os.path.join(a.project, d, "com", "apkde", "trainer")) for d in dirs):
        die("com/apkde/trainer already exists in the project")

    # chain: requested class, then its superclasses that live in the project
    chain = []
    cur, seen = a.activity.replace(".", "/"), set()
    while cur and cur not in seen:
        seen.add(cur)
        hits = locate(a.project, dirs, cur)
        if len(hits) > 1:
            die("%s.smali found in %d smali folders (need exactly 1)" % (cur, len(hits)))
        if not hits:
            if not chain:
                die("%s.smali not found in the project" % cur)
            break
        path = os.path.join(a.project, hits[0], cur + ".smali")
        txt = read(path)
        chain.append((cur, hits[0], path, txt))
        m = re.search(r"^\.super L([^;]+);\s*$", txt, re.M)
        cur = m.group(1) if m else None

    pick = None
    for cls, d, path, txt in chain:
        if not counts:
            pick = (cls, d, path, txt)
            break
        c = counts.get(d)
        ok = bool(c) and fits(c, NEED_HOOK)
        print("hook candidate %s in %s: %s" % (cls.replace("/", "."), d, "has room" if ok else "NO room (dex full)" if c else "no dex info"))
        if ok:
            pick = (cls, d, path, txt)
            break
    if not pick:
        die("no class in the chain %s has room in its dex" % " -> ".join(c[0].replace("/", ".") for c in chain))
    cls, hook_dir, path, txt = pick

    m = re.search(r"^\.super (L[^;]+;)\s*$", txt, re.M)
    if not m:
        die("no '.super' line in %s" % path)
    sup = m.group(1)
    if HOOK_CLASS in txt:
        die("%s already calls the trainer menu" % cls)

    menu_dir = None
    for d in reversed(dirs):
        if not counts or (counts.get(d) and fits(counts[d], NEED_MENU)):
            menu_dir = d
            break
    if not menu_dir:
        die("no dex has room for the menu classes (need free: %s)" % NEED_MENU)

    src = os.path.join(a.template, "smali", "com", "apkde", "trainer")
    if not os.path.isdir(src):
        die("template folder not found: %s" % src)

    # ---- hook edit (computed first; nothing is written until everything is known to work) ----
    pat = re.compile(r"^\.method\s+(?:[\w-]+\s+)*onResume\(\)V\s*$(.*?)^\.end method", re.M | re.S)
    mm = pat.search(txt)
    if mm:
        sm = re.search(r"^[ \t]*invoke-super \{p0\}, [^\s]+->onResume\(\)V[ \t]*$", mm.group(1), re.M)
        if not sm:
            die("%s defines onResume()V but without a plain 'invoke-super {p0}, ...->onResume()V' - add the attach() call by hand" % cls)
        ins = mm.start(1) + sm.end()
        new_txt = txt[:ins] + "\n\n" + ATTACH_LINE + txt[ins:]
        how = "inserted after the existing invoke-super in onResume()V"
    else:
        new_txt = txt if txt.endswith("\n") else txt + "\n"
        new_txt += METHOD.format(sup=sup)
        how = "appended a new public onResume()V (super call + attach)"

    dst = os.path.join(a.project, menu_dir, "com", "apkde", "trainer")
    shutil.copytree(src, dst)
    with open(path, "w", encoding="utf-8") as f:
        f.write(new_txt)

    print("menu classes -> %s (%d files)" % (os.path.relpath(dst, a.project), len(os.listdir(dst))))
    print("hook -> %s/%s.smali: %s (superclass %s)" % (hook_dir, cls, how, sup))
    if cls != a.activity.replace(".", "/"):
        print("note: the requested class's own dex had no room, so its superclass %s is hooked instead; it runs for %s too" % (
            cls.replace("/", "."), a.activity))


if __name__ == "__main__":
    main()
