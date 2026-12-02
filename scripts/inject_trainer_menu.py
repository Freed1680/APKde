#!/usr/bin/env python3
"""Install the blank trainer menu (project-template/trainer-menu) into an apktool project and hook it into ONE Activity.

usage: inject_trainer_menu.py --project work/base --activity com.example.Main [--template project-template/trainer-menu]

- copies trainer-menu/smali/com/apkde/trainer/*.smali into the highest-numbered smali*/ folder of the project
- appends `public onResume()V` to the Activity's own .smali: it calls the superclass onResume, then TrainerMenu.attach(this)
- the superclass used by invoke-super is read from the Activity's own '.super' line (nothing is guessed)
- refuses (exit 1, nothing changed) if the Activity .smali is missing/ambiguous, already defines onResume()V,
  already contains the hook, or the menu classes already exist in the project
"""
import argparse
import os
import re
import shutil
import sys

HOOK_CLASS = "Lcom/apkde/trainer/TrainerMenu;"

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--activity", required=True, help="fully qualified class name, e.g. com.example.Main")
    ap.add_argument("--template", default="project-template/trainer-menu")
    a = ap.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9_.$]+", a.activity):
        die("bad activity class name")
    dirs = smali_dirs(a.project)
    if not dirs:
        die("no smali*/ folder in %s (is it a full apktool decode?)" % a.project)

    rel = a.activity.replace(".", "/") + ".smali"
    hits = [d for d in dirs if os.path.isfile(os.path.join(a.project, d, rel))]
    if len(hits) != 1:
        die("%s found in %d smali folders (need exactly 1)" % (rel, len(hits)))
    path = os.path.join(a.project, hits[0], rel)
    with open(path, encoding="utf-8") as f:
        txt = f.read()

    m = re.search(r"^\.super (L[^;]+;)\s*$", txt, re.M)
    if not m:
        die("no '.super' line in %s" % path)
    sup = m.group(1)
    if sup == "Ljava/lang/Object;":
        die("%s does not extend an Activity (.super is java/lang/Object)" % a.activity)
    if re.search(r"^\.method\s+(?:[\w-]+\s+)*onResume\(\)V\s*$", txt, re.M):
        die("%s already defines onResume()V - add the attach() call by hand (see trainer-menu/README-TH.md)" % a.activity)
    if HOOK_CLASS in txt:
        die("%s already calls the trainer menu" % a.activity)

    src = os.path.join(a.template, "smali", "com", "apkde", "trainer")
    if not os.path.isdir(src):
        die("template folder not found: %s" % src)
    for d in dirs:
        if os.path.exists(os.path.join(a.project, d, "com", "apkde", "trainer")):
            die("com/apkde/trainer already exists in %s" % d)
    dst = os.path.join(a.project, dirs[-1], "com", "apkde", "trainer")
    shutil.copytree(src, dst)

    if not txt.endswith("\n"):
        txt += "\n"
    txt += METHOD.format(sup=sup)
    with open(path, "w", encoding="utf-8") as f:
        f.write(txt)

    print("menu classes -> %s (%d files)" % (os.path.relpath(dst, a.project), len(os.listdir(dst))))
    print("hook -> %s/%s : onResume() calls %s->onResume() then TrainerMenu.attach(this)" % (hits[0], rel, sup))


if __name__ == "__main__":
    main()
