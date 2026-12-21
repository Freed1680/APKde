#!/usr/bin/env python3
"""Compare V2 e173 and V4 libgtav SSL-context initialization paths."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from capstone import CS_ARCH_ARM64, CS_MODE_ARM, Cs
from scripts.inspect_v4_task_vtables import (
    collect_global_store_contexts,
    parse_elf,
    scan_global_code_references,
)

MARKERS = (
    "s_RosSslCtx",
    "GetInsecureSslCtx",
    "wolfSSL_Init",
    "rlInit",
    "GetSslCtx",
    "UseHttps",
)

def summarize_symbols(symbols):
    found = []
    for sym in symbols:
        if sym["type"] != 2 and "s_RosSslCtx" not in sym["name"]:
            continue
        if any(marker in sym["name"] for marker in MARKERS):
            found.append({
                "name": sym["name"],
                "address": hex(sym["value"]),
                "size": sym["size"],
                "type": sym["type"],
            })
    found.sort(key=lambda x: (x["name"], int(x["address"], 16)))
    return found

def disassemble(image, map_va, address, size, label, md):
    fileoff, _ = map_va(address)
    if fileoff is None:
        return f"### {label} @ {address:#x}\nNOT FILE-BACKED\n"
    code = image[fileoff:fileoff + size]
    lines = [f"### {label} @ {address:#x} size={len(code)}"]
    for insn in md.disasm(code, address):
        lines.append(
            f"0x{insn.address:08x}: {insn.bytes.hex():<16} {insn.mnemonic:<8} {insn.op_str}"
        )
    return "\n".join(lines) + "\n"

def analyze(path: Path, md):
    image = path.read_bytes()
    loads, map_va, symbols, relocated, relocation_types, sections = parse_elf(image)
    summary = {
        "path": str(path),
        "size_bytes": len(image),
        "sha256": hashlib.sha256(image).hexdigest(),
        "load_segments": len(loads),
        "relocation_types": {str(k): v for k, v in sorted(relocation_types.items())},
        "symbols": summarize_symbols(symbols),
        "ssl_globals": [],
        "ssl_reference_count": 0,
        "ssl_store_contexts": [],
        "disassembly": [],
    }
    ssl_globals = [s for s in symbols if "s_RosSslCtx" in s["name"]]
    for glob in ssl_globals:
        refs = scan_global_code_references(image, loads, symbols, glob["value"])
        summary["ssl_globals"].append({
            "name": glob["name"], "address": hex(glob["value"]), "size": glob["size"],
            "references": refs,
        })
        summary["ssl_reference_count"] += len(refs)
    summary["ssl_store_contexts"] = collect_global_store_contexts(
        image, map_va, symbols,
        [{"symbol": g["name"], "address": hex(g["value"]), "code_references":
          scan_global_code_references(image, loads, symbols, g["value"])} for g in ssl_globals]
    )

    for sym in symbols:
        if sym["type"] != 2 or sym["size"] <= 0:
            continue
        if "GetInsecureSslCtx" in sym["name"]:
            summary["disassembly"].append(disassemble(
                image, map_va, sym["value"], sym["size"], sym["name"], md
            ))
        if "wolfSSL_Init" in sym["name"]:
            summary["disassembly"].append(disassemble(
                image, map_va, sym["value"], sym["size"], sym["name"], md
            ))
    for ctx in summary["ssl_store_contexts"]:
        store_pc = int(ctx["store_pc"], 16)
        start = store_pc - 0x40
        summary["disassembly"].append(disassemble(
            image, map_va, start, 0x60,
            f'{ctx["function"]} initializer around global store', md
        ))
    return summary

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--v2", required=True, type=Path)
    parser.add_argument("--v4", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    md.detail = True
    v2 = analyze(args.v2, md)
    v4 = analyze(args.v4, md)

    report = {
        "v2": v2,
        "v4": v4,
        "symbol_presence_comparison": {
            name: {
                "v2": any(name in symbol["name"] for symbol in v2["symbols"]),
                "v4": any(name in symbol["name"] for symbol in v4["symbols"]),
            }
            for name in MARKERS
        },
        "conclusion_checks": {
            "v2_has_ssl_global": bool(v2["ssl_globals"]),
            "v4_has_ssl_global": bool(v4["ssl_globals"]),
            "v2_global_store_count": sum(
                1 for c in v2["ssl_store_contexts"]
            ),
            "v4_global_store_count": sum(
                1 for c in v4["ssl_store_contexts"]
            ),
            "v4_insecure_context_factory_found": any(
                "GetInsecureSslCtx" in s["name"] for s in v4["symbols"]
            ),
            "v4_wolfssl_init_found": any(
                "wolfSSL_Init" in s["name"] for s in v4["symbols"]
            ),
        },
    }

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "v2-v4-ssl-init-comparison.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    for label, build in (("v2", v2), ("v4", v4)):
        text = "\n\n".join(build["disassembly"])
        (args.out / f"{label}-ssl-init-disassembly.txt").write_text(text + ("\n" if text else ""))

    summary = {
        "v2_sha256": v2["sha256"],
        "v4_sha256": v4["sha256"],
        "v2_ssl_global_count": len(v2["ssl_globals"]),
        "v4_ssl_global_count": len(v4["ssl_globals"]),
        "v2_ssl_reference_count": v2["ssl_reference_count"],
        "v4_ssl_reference_count": v4["ssl_reference_count"],
        "v2_global_store_count": len(v2["ssl_store_contexts"]),
        "v4_global_store_count": len(v4["ssl_store_contexts"]),
        "v2_ssl_symbols": len(v2["symbols"]),
        "v4_ssl_symbols": len(v4["symbols"]),
    }
    (args.out / "ssl-init-run-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))

    if not v4["ssl_store_contexts"]:
        raise SystemExit("V4 SSL global store site was not recovered")
    if not any("GetInsecureSslCtx" in s["name"] for s in v4["symbols"]):
        raise SystemExit("V4 GetInsecureSslCtx factory symbol is missing")
    if not any("wolfSSL_Init" in s["name"] for s in v4["symbols"]):
        raise SystemExit("V4 wolfSSL_Init symbol is missing")

if __name__ == "__main__":
    main()
