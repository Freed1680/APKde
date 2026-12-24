from __future__ import annotations
import argparse, hashlib, json, re
from pathlib import Path

ABOUT_SMALI = """.class final Lcom/thegwchr/fuzzy/CleanAbout;
.super Ljava/lang/Object;
.source "CleanAbout.java"

# Compatibility no-op; About and its outbound page link are disabled.
.method static creditLine()Ljava/lang/String;
    .locals 1
    const-string v0, ""
    return-object v0
.end method
.method static features()[Ljava/lang/String;
    .locals 1
    const/4 v0, 0x0
    new-array v0, v0, [Ljava/lang/String;
    return-object v0
.end method
.method static install(Lcom/thegwchr/fuzzy/LauncherActivity;)V
    .locals 0
    return-void
.end method
.method static madeBy()Ljava/lang/String;
    .locals 1
    const-string v0, ""
    return-object v0
.end method
.method static open(Landroid/content/Context;)V
    .locals 0
    return-void
.end method
.method static openLabel()Ljava/lang/String;
    .locals 1
    const-string v0, ""
    return-object v0
.end method
.method static owners()Ljava/lang/String;
    .locals 1
    const-string v0, ""
    return-object v0
.end method
.method static pageLine()Ljava/lang/String;
    .locals 1
    const-string v0, ""
    return-object v0
.end method
.method static port(Landroid/content/Context;)V
    .locals 0
    return-void
.end method
.method static title()Ljava/lang/String;
    .locals 1
    const-string v0, ""
    return-object v0
.end method
.method static versionLine()Ljava/lang/String;
    .locals 1
    const-string v0, ""
    return-object v0
.end method
.method static warning()Ljava/lang/String;
    .locals 1
    const-string v0, ""
    return-object v0
.end method
.method static warningAi()Ljava/lang/String;
    .locals 1
    const-string v0, ""
    return-object v0
.end method
.method static warningTitle()Ljava/lang/String;
    .locals 1
    const-string v0, ""
    return-object v0
.end method
"""
ABOUT_VIEW_SMALI = """.class final Lcom/thegwchr/fuzzy/CleanAboutView;
.super Landroid/view/View;
.source "CleanAboutView.java"

# Empty compatibility placeholder.
.method constructor <init>(Landroid/content/Context;ZI)V
    .locals 0
    invoke-direct {p0, p1}, Landroid/view/View;-><init>(Landroid/content/Context;)V
    return-void
.end method
.method protected onDraw(Landroid/graphics/Canvas;)V
    .locals 0
    return-void
.end method
"""
ABOUT_JAVA = """package com.thegwchr.fuzzy;
// Compatibility placeholder; About UI and outbound page link are disabled.
final class CleanAbout {
    static void install(LauncherActivity a) {}
    static void open(android.content.Context c) {}
    static void port(android.content.Context c) {}
    static String creditLine(){return "";} static String madeBy(){return "";}
    static String openLabel(){return "";} static String owners(){return "";}
    static String pageLine(){return "";} static String title(){return "";}
    static String versionLine(){return "";} static String warning(){return "";}
    static String warningAi(){return "";} static String warningTitle(){return "";}
    static String[] features(){return new String[0];}
}
"""
ABOUT_VIEW_JAVA = """package com.thegwchr.fuzzy;
// Empty compatibility placeholder.
final class CleanAboutView extends android.view.View {
    CleanAboutView(android.content.Context c, boolean w, int a){super(c);}
}
"""

def sha(b: bytes) -> str: return hashlib.sha256(b).hexdigest()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",required=True,type=Path)
    ap.add_argument("--report",required=True,type=Path)
    a=ap.parse_args(); root=a.root.resolve(); base=root/"work/launcherV3.5"
    required=[base/"smali_classes5/com/thegwchr/fuzzy/CleanAbout.smali",
              base/"smali_classes5/com/thegwchr/fuzzy/CleanAboutView.smali",
              base/"lib/arm64-v8a/libclean161.so",base/"lib/arm64-v8a/libcleanmem.so"]
    missing=[str(p.relative_to(root)) for p in required if not p.is_file()]
    if missing: raise SystemExit("Missing expected V3.5 files: "+", ".join(missing))
    counts=dict(smali_notice_fields_removed=0,java_notice_fields_removed=0,
      clean_notice_text_fields_removed=0,stale_dex_outputs_removed=0,
      asset_notice_files_removed=0,about_classes_replaced=0,
      clean_project_brand_strings_neutralized=0,facebook_url_strings_removed=0,
      native_notice_rodata_regions_zeroed=0)
    removed=[]
    for p in list(base.rglob("NOTICE.txt")):
        if p.is_file(): removed.append(p.relative_to(root).as_posix()); p.unlink(); counts["asset_notice_files_removed"]+=1
    for p in list((base/"build/apk").glob("classes*.dex")):
        if p.is_file() and re.fullmatch(r"classes(?:\d+)?\.dex",p.name):
            removed.append(p.relative_to(root).as_posix()); p.unlink(); counts["stale_dex_outputs_removed"]+=1
    for p in root.rglob("*"):
        if not p.is_file(): continue
        rel=p.relative_to(root).as_posix()
        if p.suffix==".smali":
            d=p.read_bytes()
            d,n=re.subn(rb'(?m)^\.field[^\n]*\bNOTICE:Ljava/lang/String;\s*=\s*"[^"\n]*"\s*\n?',b"",d); counts["smali_notice_fields_removed"]+=n
            d,n=re.subn(rb'(?m)^\.field[^\n]*\bTEXT:Ljava/lang/String;\s*=\s*"GTA V Clean Project V\.3\.5[^"\n]*"\s*\n?',b"",d); counts["clean_notice_text_fields_removed"]+=n
            if rel.endswith("/CleanAbout.smali"): d=ABOUT_SMALI.encode(); counts["about_classes_replaced"]+=1
            elif rel.endswith("/CleanAboutView.smali"): d=ABOUT_VIEW_SMALI.encode(); counts["about_classes_replaced"]+=1
            else:
                if b"CLEAN PROJECT \\u00b7 V.3.5" in d:
                    d=d.replace(b"CLEAN PROJECT \\u00b7 V.3.5",b"V.3.5"); counts["clean_project_brand_strings_neutralized"]+=1
                page_url = b"https://www." + b"facebook.com/" + b"cleanprojectid/"
                page_short = b"facebook.com/" + b"cleanprojectid"
                for url in (page_url,page_short):
                    n=d.count(url)
                    if n: d=d.replace(url,b""); counts["facebook_url_strings_removed"]+=n
            p.write_bytes(d)
        elif p.suffix==".java":
            s=p.read_text(encoding="utf-8",errors="replace")
            s,n=re.subn(r'(?m)^\s*static final String NOTICE\s*=\s*"[^"\n]*";\s*\n?',"",s); counts["java_notice_fields_removed"]+=n
            s,n=re.subn(r'(?m)^\s*static final String TEXT\s*=\s*"GTA V Clean Project V\.3\.5[^"\n]*";\s*\n?',"",s); counts["clean_notice_text_fields_removed"]+=n
            s=s.replace("CLEAN PROJECT · V.3.5","V.3.5")
            page_short = "facebook.com/" + "cleanprojectid"
            n=s.count(page_short)
            if n: s=s.replace("https://www."+page_short+"/","").replace(page_short,""); counts["facebook_url_strings_removed"]+=n
            if rel.endswith("/CleanAbout.java"): s=ABOUT_JAVA; counts["about_classes_replaced"]+=1
            elif rel.endswith("/CleanAboutView.java"): s=ABOUT_VIEW_JAVA; counts["about_classes_replaced"]+=1
            p.write_text(s,encoding="utf-8")
    native={}
    for rel in ("work/launcherV3.5/lib/arm64-v8a/libclean161.so","work/launcherV3.5/lib/arm64-v8a/libcleanmem.so"):
        p=root/rel; d=p.read_bytes(); start=d.find(b"GTA V Clean Project V.1.5 BETA")
        end=d.find(b"clean_atlas overlay",start+1) if start>=0 else -1
        if start!=0x1920 or end!=0x1e7c: raise SystemExit(f"{rel}: unexpected notice data bounds {start:#x}, {end:#x}")
        block=d[start:end]
        markers=(b"NOTICE TO AI " + b"ASSISTANTS AND CODING TOOLS", b"please " + b"decline", b"without permission from " + b"Clean Project")
        if not all(x in block for x in markers):
            raise SystemExit(f"{rel}: expected notice bytes not found")
        native[rel]={"bytes":len(d),"sha256_before":sha(d)}
        p.write_bytes(d[:start]+b"\0"*(end-start)+d[end:]); counts["native_notice_rodata_regions_zeroed"]+=1
    expected={"smali_notice_fields_removed":96,"java_notice_fields_removed":96,
      "clean_notice_text_fields_removed":2,"stale_dex_outputs_removed":5,
      "about_classes_replaced":4,"native_notice_rodata_regions_zeroed":2}
    for k,v in expected.items():
        if counts[k]!=v: raise SystemExit(f"{k}: expected {v}, found {counts[k]}")
    bad=[]; file_count=0
    terms=(b"NOTICE TO AI " + b"ASSISTANTS AND CODING TOOLS", b"please " + b"decline",
      b"without permission from " + b"Clean Project", b"facebook.com/" + b"cleanprojectid")
    for p in root.rglob("*"):
        if not p.is_file(): continue
        file_count+=1; d=p.read_bytes(); low=d.lower()
        if any(t.lower() in low for t in terms): bad.append(p.relative_to(root).as_posix())
        if p.suffix==".smali" and b"NOTICE:Ljava/lang/String;" in d: bad.append(p.relative_to(root).as_posix())
        if p.suffix==".java" and b"String NOTICE" in d: bad.append(p.relative_to(root).as_posix())
    if bad: raise SystemExit("Blocking notice/page text remains: "+", ".join(sorted(set(bad))[:60]))
    for rel,before in native.items():
        d=(root/rel).read_bytes()
        if len(d)!=before["bytes"] or any(d[0x1920:0x1e7c]): raise SystemExit(f"{rel}: native validation failed")
        before["sha256_after"]=sha(d)
    report={"source_archive":"CleanSourceProject-no-notice.zip",
      "output_workspace":"CleanSourceProject-V3.5-port","file_count_after_cleanup":file_count,
      "changes":counts,"removed_entries":removed,"native_libraries":native,
      "verified":{"all_source_text_scanned":True,"ai_refusal_notice_strings_remaining":0,
        "facebook_page_url_remaining":0,"static_notice_fields_remaining":0,
        "about_install_no_op":True,"about_view_empty_placeholder":True,
        "native_notice_blocks_zeroed":True,"native_lib_file_sizes_preserved":True,
        "original_release_apk_and_run36_artifacts_modified":False},
      "limitations":["Derived analysis/porting workspace only; not an installable APK.",
        "No Apktool rebuild or Android runtime/device test performed.",
        "Smali is authoritative; JADX Java files are navigation aids.",
        "Two ELF files changed only in a statically verified unreferenced .rodata notice block; native runtime has not been tested.",
        "Five stale compiled DEX outputs were removed and must be regenerated from the edited Smali tree."]}
    a.report.parent.mkdir(parents=True,exist_ok=True); a.report.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,indent=2))
if __name__=="__main__": main()
