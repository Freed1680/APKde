#!/usr/bin/env python3
"""Apply a bounded RAR-import patch to the legacy NSModFiles Smali workspace."""
from __future__ import annotations
import argparse
import hashlib
import re
import shutil
from pathlib import Path

RAR_BRANCH = r'''
    const-string v0, ".rar"
    invoke-virtual {v1, v0}, Ljava/lang/String;->endsWith(Ljava/lang/String;)Z
    move-result v0
    if-eqz v0, :cond_rar_not
    .line 166
    new-instance v0, Ljava/util/ArrayList;
    invoke-direct {v0}, Ljava/util/ArrayList;-><init>()V
    .line 167
    new-instance v1, Ljava/io/File;
    const-string v5, "in.rar"
    invoke-direct {v1, v2, v5}, Ljava/io/File;-><init>(Ljava/io/File;Ljava/lang/String;)V
    .line 168
    invoke-static {p2, v1, v2}, Lcom/thegwchr/fuzzy/NSModFiles;->copy(Ljava/io/InputStream;Ljava/io/File;Ljava/io/File;)V
    :try_start_rar
    new-instance p2, Lcom/thegwchr/fuzzy/NSModFiles$$ExternalSyntheticLambda3;
    invoke-direct {p2}, Lcom/thegwchr/fuzzy/NSModFiles$$ExternalSyntheticLambda3;-><init>()V
    invoke-static {v1, v2, p2, v3}, Lcom/thegwchr/fuzzy/NSModFiles;->extractRar(Ljava/io/File;Ljava/io/File;Ljava/util/function/Predicate;Lcom/thegwchr/fuzzy/NSModFiles$Result;)V
    :try_end_rar
    .catchall {:try_start_rar .. :try_end_rar} :catchall_rar
    .line 169
    invoke-virtual {v1}, Ljava/io/File;->toPath()Ljava/nio/file/Path;
    move-result-object p2
    invoke-static {p2}, Ljava/nio/file/Files;->deleteIfExists(Ljava/nio/file/Path;)Z
    .line 170
    invoke-static {v2}, Lcom/thegwchr/fuzzy/NSModFiles;->staged(Ljava/io/File;)Ljava/util/List;
    move-result-object p2
    invoke-interface {p2}, Ljava/util/List;->iterator()Ljava/util/Iterator;
    move-result-object p2
    :goto_rar
    invoke-interface {p2}, Ljava/util/Iterator;->hasNext()Z
    move-result v1
    if-eqz v1, :cond_rar_done
    invoke-interface {p2}, Ljava/util/Iterator;->next()Ljava/lang/Object;
    move-result-object v1
    check-cast v1, Ljava/lang/String;
    invoke-static {v1}, Lcom/thegwchr/fuzzy/NSModFiles;->map(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v5
    filled-new-array {v1, v5}, [Ljava/lang/String;
    move-result-object v1
    invoke-interface {v0, v1}, Ljava/util/List;->add(Ljava/lang/Object;)Z
    goto :goto_rar
    .line 171
    :cond_rar_done
    invoke-interface {v0}, Ljava/util/List;->isEmpty()Z
    move-result p2
    if-nez p2, :cond_rar_empty
    new-array p1, v4, [[Ljava/lang/String;
    invoke-interface {v0, p1}, Ljava/util/List;->toArray([Ljava/lang/Object;)[Ljava/lang/Object;
    move-result-object p1
    check-cast p1, [[Ljava/lang/String;
    invoke-static {p0, v2, v3, p1}, Lcom/thegwchr/fuzzy/NSModFiles;->place(Ljava/io/File;Ljava/io/File;Lcom/thegwchr/fuzzy/NSModFiles$Result;[[Ljava/lang/String;)V
    goto :goto_1
    :cond_rar_empty
    new-instance p0, Lcom/thegwchr/fuzzy/NSModFiles$Refused;
    const/4 p2, 0x1
    invoke-direct {p0, p2, p1}, Lcom/thegwchr/fuzzy/NSModFiles$Refused;-><init>(ILjava/lang/String;)V
    throw p0
    :catchall_rar
    move-exception p0
    invoke-virtual {v1}, Ljava/io/File;->toPath()Ljava/nio/file/Path;
    move-result-object p1
    invoke-static {p1}, Ljava/nio/file/Files;->deleteIfExists(Ljava/nio/file/Path;)Z
    throw p0
    :cond_rar_not
    .line 172
    const-string v0, ".oiv"
'''.strip("\n")

NOOP_STREAM = """.class Lcom/thegwchr/fuzzy/NSModFiles$1;
.super Ljava/io/OutputStream;
.source "NSModFiles.java"

.annotation system Ldalvik/annotation/EnclosingClass;
    value = Lcom/thegwchr/fuzzy/NSModFiles;
.end annotation
.annotation system Ldalvik/annotation/InnerClass;
    accessFlags = 0x0
    name = null
.end annotation

.method constructor <init>()V
    .locals 0
    invoke-direct {p0}, Ljava/io/OutputStream;-><init>()V
    return-void
.end method
.method public write(I)V
    .locals 0
    return-void
.end method
.method public write([BII)V
    .locals 0
    return-void
.end method
"""

PREDICATE = """.class public final synthetic Lcom/thegwchr/fuzzy/NSModFiles$$ExternalSyntheticLambda3;
.super Ljava/lang/Object;
.source "D8$$SyntheticClass"

# interfaces
.implements Ljava/util/function/Predicate;

.method public synthetic constructor <init>()V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method public final test(Ljava/lang/Object;)Z
    .locals 0
    check-cast p1, Ljava/lang/String;
    invoke-static {p1}, Lcom/thegwchr/fuzzy/NSModFiles;->lambda$addRar$0(Ljava/lang/String;)Z
    move-result p0
    return p0
.end method
"""

LAMBDA_METHOD = """.method static synthetic lambda$addRar$0(Ljava/lang/String;)Z
    .locals 0
    invoke-static {p0}, Lcom/thegwchr/fuzzy/NSModFiles;->map(Ljava/lang/String;)Ljava/lang/String;
    move-result-object p0
    if-eqz p0, :cond_0
    const/4 p0, 0x1
    return p0
    :cond_0
    const/4 p0, 0x0
    return p0
.end method
"""

def method_block(text: str, signature: str) -> str:
    start = text.find(signature)
    if start < 0:
        raise ValueError(f"Missing method: {signature}")
    end = text.find(".end method", start)
    if end < 0:
        raise ValueError(f"Unterminated method: {signature}")
    return text[start:end + len(".end method")]

def insert_before_method(text: str, signature: str, block: str) -> str:
    at = text.find(signature)
    if at < 0:
        raise ValueError(f"Missing insertion point: {signature}")
    return text[:at] + block.rstrip() + "\n\n" + text[at:]

def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--legacy", type=Path, required=True)
    ap.add_argument("--v2", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    a = ap.parse_args()

    legacy_smali = a.legacy / "smali_classes5/com/thegwchr/fuzzy/NSModFiles.smali"
    v2_smali = a.v2 / "smali_classes5/com/thegwchr/fuzzy/CleanModFiles.smali"
    if not legacy_smali.is_file() or not v2_smali.is_file():
        raise FileNotFoundError("Expected NSModFiles/CleanModFiles Smali files are missing")

    junrar_src = a.v2 / "smali_classes5/com/github/junrar"
    junrar_dst = a.legacy / "smali_classes5/com/github/junrar"
    junrar_files = sorted(junrar_src.rglob("*.smali"))
    if len(junrar_files) != 107:
        raise ValueError(f"Expected 107 Junrar Smali files from Part 01, found {len(junrar_files)}")
    if junrar_dst.exists() and any(junrar_dst.rglob("*.smali")):
        raise ValueError("Legacy Junrar destination is not empty; refusing to overwrite")

    manifest = a.legacy / "AndroidManifest.xml"
    original_manifest = digest(manifest)
    signature_files = sorted(a.legacy.rglob("*CleanSignature*.smali"))
    signature_hashes = {p.relative_to(a.legacy).as_posix(): digest(p) for p in signature_files}

    text = legacy_smali.read_text(encoding="utf-8")
    v2 = v2_smali.read_text(encoding="utf-8")

    field_anchor = ".field private static final MOST_ENTRIES:I = 0x4e20"
    if text.count(field_anchor) != 1:
        raise ValueError("Unexpected NSModFiles static-field layout")
    text = text.replace(field_anchor, field_anchor + "\n\n.field private static final NOWHERE:Ljava/io/OutputStream;", 1)

    clinit = method_block(text, ".method static constructor <clinit>()V")
    if "NSModFiles$1" in clinit:
        raise ValueError("No-op stream already initialized")
    clinit_new = clinit.replace(
        "    return-void\n.end method",
        "    new-instance v0, Lcom/thegwchr/fuzzy/NSModFiles$1;\n\n"
        "    invoke-direct {v0}, Lcom/thegwchr/fuzzy/NSModFiles$1;-><init>()V\n\n"
        "    sput-object v0, Lcom/thegwchr/fuzzy/NSModFiles;->NOWHERE:Ljava/io/OutputStream;\n\n"
        "    return-void\n.end method",
        1,
    )
    if clinit_new == clinit:
        raise ValueError("Could not initialize no-op stream")
    text = text.replace(clinit, clinit_new, 1)

    anchor = '    .line 165\n    :cond_4\n    const-string v0, ".oiv"'
    if text.count(anchor) != 1:
        raise ValueError("Unexpected NSModFiles.add OIV branch layout")
    text = text.replace(anchor, "    .line 165\n    :cond_4\n" + RAR_BRANCH, 1)

    helper = method_block(v2, ".method private static extractRar(")
    helper = helper.replace("Lcom/thegwchr/fuzzy/CleanModFiles", "Lcom/thegwchr/fuzzy/NSModFiles")
    text = insert_before_method(text, ".method private static index(", helper)
    text = insert_before_method(text, ".method static map(", LAMBDA_METHOD)

    legacy_smali.write_text(text, encoding="utf-8")
    for source in junrar_files:
        target = junrar_dst / source.relative_to(junrar_src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    package_dir = legacy_smali.parent
    (package_dir / "NSModFiles$1.smali").write_text(NOOP_STREAM, encoding="utf-8")
    (package_dir / "NSModFiles$$ExternalSyntheticLambda3.smali").write_text(PREDICATE, encoding="utf-8")

    updated = legacy_smali.read_text(encoding="utf-8")
    required_refs = set(re.findall(r"Lcom/github/junrar/[A-Za-z0-9_$/]+;", updated))
    defined = set()
    for p in junrar_dst.rglob("*.smali"):
        m = re.search(r"^\.class\b.*?\s(Lcom/github/junrar/[A-Za-z0-9_$/]+;)", p.read_text(encoding="utf-8"), re.M)
        if m:
            defined.add(m.group(1))
    unresolved = sorted(required_refs - defined)
    if unresolved:
        raise ValueError(f"Unresolved Junrar descriptors: {unresolved}")
    if digest(manifest) != original_manifest:
        raise ValueError("AndroidManifest.xml changed unexpectedly")
    for rel, old_hash in signature_hashes.items():
        if digest(a.legacy / rel) != old_hash:
            raise ValueError(f"CleanSignature file changed: {rel}")

    a.report.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# RAR import migration patch",
        "",
        "- Base workspace: legacy launcher.apk Run #25.",
        "- Feature reference: launcherV2.apk Run #30 Part 01.",
        "- Patched existing NSModFiles; did not replace the full V2 CleanModFiles manager.",
        "- Added RAR branch, Junrar-backed extractRar, safe-path predicate, and no-op output stream.",
        f"- Junrar Smali classes copied: {len(junrar_files)}.",
        f"- Junrar descriptors referenced by patched NSModFiles: {len(required_refs)}; unresolved: {len(unresolved)}.",
        f"- AndroidManifest SHA-256 unchanged: {original_manifest}.",
        f"- CleanSignature Smali files checked unchanged: {len(signature_hashes)}.",
        "- Static patch only; device runtime behavior is not yet tested.",
        "",
    ]
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))

if __name__ == "__main__":
    main()
