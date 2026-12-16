#!/usr/bin/env python3
"""Run the exact migrated NSModFiles bytecode on a JVM using dex2jar."""
from __future__ import annotations
import argparse
import base64
import hashlib
import os
import shutil
import struct
import subprocess
import zipfile
import zlib
from pathlib import Path

# Minimal Junrar upstream test fixture: rar4.rar
# junrar/junrar blob SHA 4cde363a7fe70d217316f83d9ff3cd65adb1b5fa
VALID_RAR_B64 = """UmFyIRoHAM+QcwAADQAAAAAAAAAJl3QggCkABwAAAAcAAAACun0Zem4DYz0d
MAkAIAAAAEZJTEUxLlRYVGZpbGUxDQo8d3QggCkABwAAAAcAAAAC48NfeHED
Yz0dMAkAIAAAAEZJTEUyLlRYVGZpbGUyDQrEPXsAQAcA"""
# Junrar upstream password/encrypted fixture
# junrar/junrar blob SHA 88d0b44029529b0b2eff82fdce42583fe2dcedbe
ENCRYPTED_RAR_B64 = """UmFyIRoHAM6Zc4AADQAAAAAAAAC5PWsXQCo7KTFMRRa743HEkQGnfYjGSpKH
t825oSyxCV2WDs3/AhC15uLyC1vdqD3ZMfc1QT5xF6bbvZU5vlm7C1ewuX2z
pB/y0IluICILdJAyPey4XXsY0qQOAhCYeXgNFqlwuBxUOrk9axdAKjspjUYt
P7PIL6k2eg0gENTs9Q=="""

def rename_rar4_members(data: bytes, replacements: dict[str, str]) -> bytes:
    if not data.startswith(b"Rar!\x1a\x07\x00"):
        raise ValueError("Fixture is not RAR4")
    out = bytearray(data[:7])
    pos = 7
    found: set[str] = set()
    while pos + 7 <= len(data):
        kind = data[pos + 2]
        head_size = struct.unpack_from("<H", data, pos + 5)[0]
        if head_size < 7 or pos + head_size > len(data):
            raise ValueError("Invalid RAR4 header")
        header = bytearray(data[pos:pos + head_size])
        if kind == 0x74:
            name_size = struct.unpack_from("<H", header, 26)[0]
            name_start = 32
            name_end = name_start + name_size
            if name_end > len(header):
                raise ValueError("Invalid RAR4 filename length")
            old_name = bytes(header[name_start:name_end]).decode("ascii")
            new_name = replacements.get(old_name, old_name).encode("ascii")
            header = header[:name_start] + new_name + header[name_end:]
            struct.pack_into("<H", header, 5, len(header))
            struct.pack_into("<H", header, 26, len(new_name))
            struct.pack_into("<H", header, 0, zlib.crc32(header[2:]) & 0xffff)
            found.add(old_name)
            packed_size = struct.unpack_from("<I", data, pos + 7)[0]
            data_start = pos + head_size
            out.extend(header)
            out.extend(data[data_start:data_start + packed_size])
            pos = data_start + packed_size
        else:
            out.extend(header)
            pos += head_size
            if kind == 0x7b:
                break
    if set(replacements) - found:
        raise ValueError("Expected member names were not present in the RAR fixture")
    out.extend(data[pos:])
    return bytes(out)

def run(command: list[str]) -> None:
    subprocess.run(command, check=True)

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", type=Path, required=True)
    ap.add_argument("--dex2jar", type=Path, required=True)
    ap.add_argument("--android-jar", type=Path, required=True)
    ap.add_argument("--harness", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    a = ap.parse_args()

    work = a.report.parent / "rar-jvm-test-work"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    with zipfile.ZipFile(a.apk) as apk:
        dex_names = sorted(
            (n for n in apk.namelist() if n == "classes.dex" or
             (n.startswith("classes") and n.endswith(".dex"))),
            key=lambda n: 1 if n == "classes.dex" else int(n[7:-4]),
        )
        if "classes5.dex" not in dex_names:
            raise RuntimeError(f"classes5.dex missing; found {dex_names}")
        jars = []
        for dex_name in dex_names:
            dex_path = work / dex_name
            dex_path.write_bytes(apk.read(dex_name))
            jar_path = work / (dex_name + ".jar")
            run([str(a.dex2jar), "-f", str(dex_path), "-o", str(jar_path)])
            if not jar_path.is_file():
                raise RuntimeError(f"dex2jar did not create {jar_path}")
            jars.append(jar_path)

    valid = rename_rar4_members(base64.b64decode(VALID_RAR_B64), {"FILE1.TXT": "common.rpf"})
    traversal = rename_rar4_members(base64.b64decode(VALID_RAR_B64), {"FILE1.TXT": "../common.rpf"})
    malformed = valid[:max(20, len(valid) // 2)]
    encrypted = base64.b64decode(ENCRYPTED_RAR_B64)
    fixtures = work / "fixtures"
    fixtures.mkdir()
    (fixtures / "valid.rar").write_bytes(valid)
    (fixtures / "traversal.rar").write_bytes(traversal)
    (fixtures / "malformed.rar").write_bytes(malformed)
    (fixtures / "encrypted.rar").write_bytes(encrypted)

    classes_dir = work / "harness-classes"
    classes_dir.mkdir()
    cp = os.pathsep.join([str(p) for p in jars] + [str(a.android_jar)])
    run(["javac", "-cp", cp, "-d", str(classes_dir), str(a.harness)])
    runtime_cp = os.pathsep.join([str(classes_dir), cp])
    result_root = work / "runtime"
    result_root.mkdir()
    run([
        "java", "-noverify", "-cp", runtime_cp, "RarMigrationHarness",
        str(result_root), str(fixtures / "valid.rar"), str(fixtures / "traversal.rar"),
        str(fixtures / "malformed.rar"), str(fixtures / "encrypted.rar"),
    ])

    a.report.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# RAR migration JVM runtime tests",
        "",
        f"- APK SHA-256: {hashlib.sha256(a.apk.read_bytes()).hexdigest()}",
        f"- DEX files converted: {len(jars)} ({', '.join(p.name for p in jars)})",
        "- Execution target: exact NSModFiles.add bytecode from the built APK, converted from DEX to JVM class files.",
        "- Environment: host JVM with Android API stubs and verifier disabled because dex2jar does not emit JVM stack-map frames for Android exception handlers; not Android ART/device validation.",
        "- Cases: valid RAR4, path traversal containment, malformed/encrypted RAR rejection and staging cleanup, ZIP regression, RPF regression.",
        "- All six runtime assertions passed.",
        "",
    ]
    a.report.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))

if __name__ == "__main__":
    main()
