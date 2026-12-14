#!/usr/bin/env python3
"""Build searchable source/dependency indexes from JADX's reconstructed Java/Kotlin tree."""
import argparse, json, re
from pathlib import Path

DECL = re.compile(r"^\s*(?:(?:public|protected|private|abstract|final|static|sealed|open|data|inner|expect|actual)\s+)*(?:class|interface|enum|object|record)\s+([A-Za-z_$][\w$]*)", re.M)
PACKAGE = re.compile(r"^\s*package\s+([\w.]+)", re.M)
IMPORT = re.compile(r"^\s*import\s+(?:static\s+)?([\w.*]+)", re.M)
NATIVE = re.compile(r"\bnative\s+(?:synchronized\s+)?[\w.$<>?\[\]]+\s+([\w$]+)\s*\(([^)]*)\)", re.M)
METHOD = re.compile(r"^\s*(?:(?:public|protected|private|static|final|abstract|synchronized|native|default|inline|suspend|override)\s+)*(?:[\w.$<>?, \[\]]+)\s+([A-Za-z_$][\w$]*)\s*\(([^;{}]*)\)\s*(?:throws\s+[^\{]+)?\s*\{", re.M)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--source",required=True)
    ap.add_argument("--out",required=True)
    a=ap.parse_args()
    root=Path(a.source); out=Path(a.out); out.mkdir(parents=True,exist_ok=True)
    files=[]; classes=[]; imports_map={}
    for p in sorted([*root.rglob("*.java"),*root.rglob("*.kt")]):
        try: text=p.read_text(encoding="utf-8",errors="replace")
        except OSError: continue
        pkg=(PACKAGE.search(text).group(1) if PACKAGE.search(text) else "")
        imports=sorted(set(IMPORT.findall(text)))
        declarations=[m.group(1) for m in DECL.finditer(text)]
        natives=[{"name":m.group(1),"parameters":m.group(2).strip()} for m in NATIVE.finditer(text)]
        methods=[{"name":m.group(1),"parameters":re.sub(r"\s+"," ",m.group(2)).strip()} for m in METHOD.finditer(text)]
        rel=p.relative_to(root).as_posix()
        record={"file":rel,"language":p.suffix[1:],"package":pkg,"classes":declarations,"imports":imports,
                "native_methods":natives,"method_declarations":methods[:2000]}
        files.append(record)
        for name in declarations:
            classes.append({"name":(pkg+"." if pkg else "")+name,"file":rel,"package":pkg,"language":p.suffix[1:]})
        imports_map[rel]=imports
    by_package={}
    for c in classes: by_package.setdefault(c["package"],[]).append(c["name"])
    report={"schema":1,"source_kind":"JADX reconstructed source","files_scanned":len(files),
            "classes_found":len(classes),"packages":{k:sorted(v) for k,v in sorted(by_package.items())},
            "files":files,"limitations":["JADX output is reconstructed, not original source.",
            "Regex-based method extraction is an index aid, not a complete Java/Kotlin parser.",
            "Imports indicate declared dependencies, not necessarily runtime call relationships."]}
    (out/"source-index.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    lines=["# Reconstructed source index","",f"- Files scanned: {len(files)}",f"- Classes found: {len(classes)}","",
           "## Packages"]
    for pkg,names in sorted(by_package.items()):
        lines += [f"### {pkg or '(default package)'}",*[f"- `{n}`" for n in sorted(names)],""]
    lines += ["## Native method declarations"]
    for f in files:
        for n in f["native_methods"]:
            lines.append(f"- `{f['package']}.{','.join(f['classes'])}::{n['name']}({n['parameters']})` — {f['file']}")
    lines += ["","## Limitations",*[f"- {x}" for x in report["limitations"]],""]
    (out/"SOURCE-INDEX.md").write_text("\n".join(lines),encoding="utf-8")
    print(json.dumps({"files_scanned":len(files),"classes_found":len(classes),"output":str(out)},indent=2))
if __name__=="__main__": main()
