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
    decode_adrp_add_ret_pointer,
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
    lines = [f"### {label} @ {address:#x} size={len(code)} sha256={hashlib.sha256(code).hexdigest()}"]
    for insn in md.disasm(code, address):
        lines.append(
            f"0x{insn.address:08x}: {insn.bytes.hex():<16} {insn.mnemonic:<8} {insn.op_str}"
        )
    return "\n".join(lines) + "\n"

def direct_calls(image, map_va, symbols, address, size, md):
    fileoff, _ = map_va(address)
    if fileoff is None:
        return []
    code = image[fileoff:fileoff + size]
    calls = []
    seen = set()
    for insn in md.disasm(code, address):
        if insn.mnemonic != "bl" or not insn.operands:
            continue
        target = insn.operands[0].imm
        if target in seen:
            continue
        seen.add(target)
        aliases = [
            s for s in symbols
            if s["type"] == 2 and s["size"] > 0
            and s["value"] <= target < s["value"] + s["size"]
        ]
        aliases.sort(key=lambda s: (s["value"] != target, s["size"], s["name"]))
        calls.append({
            "call_site": hex(insn.address),
            "target": hex(target),
            "symbols": [
                {"name": s["name"], "address": hex(s["value"]), "size": s["size"]}
                for s in aliases[:8]
            ],
        })
    return calls

def analyze(path: Path, md, expected_ssl_address=None):
    image = path.read_bytes()
    loads, map_va, symbols, relocated, relocation_types, sections = parse_elf(image)

    get_ssl_symbols = [
        s for s in symbols if s["type"] == 2 and "GetSslCtx" in s["name"]
        and s["size"] > 0 and s["size"] <= 64
    ]
    getter_targets = []
    getter_details = []
    for sym in get_ssl_symbols:
        decoded = decode_adrp_add_ret_pointer(image, map_va, sym)
        if decoded.get("target"):
            target = int(decoded["target"], 16)
            getter_targets.append(target)
        else:
            target = None
        fileoff, _ = map_va(sym["value"])
        code_hex = None
        if fileoff is not None and fileoff + sym["size"] <= len(image):
            code_hex = image[fileoff:fileoff + sym["size"]].hex()
        getter_details.append({
            "name": sym["name"], "address": hex(sym["value"]),
            "size": sym["size"], "code_hex": code_hex,
            "pointer_getter": decoded,
        })

    named_ssl_globals = [s for s in symbols if "s_RosSslCtx" in s["name"]]
    target_by_address = {}
    for glob in named_ssl_globals:
        target_by_address[glob["value"]] = glob["name"]
    for target in getter_targets:
        target_by_address.setdefault(target, f"unnamed-global@{target:#x}")
    if expected_ssl_address is not None:
        target_by_address.setdefault(expected_ssl_address, f"cross-build-expected-global@{expected_ssl_address:#x}")

    reference_reports = []
    for address, name in sorted(target_by_address.items()):
        refs = scan_global_code_references(image, loads, symbols, address)
        reference_reports.append({
            "symbol": name, "address": hex(address),
            "is_named_symbol": any(g["value"] == address for g in named_ssl_globals),
            "code_references": refs,
        })
    ssl_store_contexts = collect_global_store_contexts(
        image, map_va, symbols, reference_reports
    )
    ssl_reference_count = sum(len(item["code_references"]) for item in reference_reports)

    relevant_functions = []
    disassembly_parts = []
    seen_functions = set()
    for sym in symbols:
        if sym["type"] != 2 or sym["size"] <= 0:
            continue
        wanted = (
            "GetInsecureSslCtx" in sym["name"]
            or "wolfSSL_Init" in sym["name"]
            or "GetSslCtx" in sym["name"]
            or ("rlInit" in sym["name"] and sym["size"] > 500)
        )
        if not wanted or (sym["value"], sym["size"]) in seen_functions:
            continue
        seen_functions.add((sym["value"], sym["size"]))
        fileoff, _ = map_va(sym["value"])
        code = image[fileoff:fileoff + sym["size"]] if fileoff is not None else b""
        calls = direct_calls(image, map_va, symbols, sym["value"], sym["size"], md)
        relevant_functions.append({
            "name": sym["name"],
            "address": hex(sym["value"]),
            "size": sym["size"],
            "code_sha256": hashlib.sha256(code).hexdigest() if code else None,
            "direct_calls": calls,
        })
        disassembly_parts.append(disassemble(
            image, map_va, sym["value"], sym["size"], sym["name"], md
        ))
    for ctx in ssl_store_contexts:
        store_pc = int(ctx["store_pc"], 16)
        start = store_pc - 0x40
        disassembly_parts.append(disassemble(
            image, map_va, start, 0x60,
            f'{ctx["function"]} initializer around global store', md
        ))

    return {
        "path": str(path),
        "size_bytes": len(image),
        "sha256": hashlib.sha256(image).hexdigest(),
        "load_segments": len(loads),
        "relocation_types": {str(k): v for k, v in sorted(relocation_types.items())},
        "symbols": summarize_symbols(symbols),
        "named_ssl_global_symbols": [
            {"name": s["name"], "address": hex(s["value"]), "size": s["size"]}
            for s in named_ssl_globals
        ],
        "get_ssl_ctx_getters": getter_details,
        "ssl_reference_targets": reference_reports,
        "ssl_reference_count": ssl_reference_count,
        "ssl_store_contexts": ssl_store_contexts,
        "relevant_functions": relevant_functions,
        "disassembly": disassembly_parts,
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--v2", required=True, type=Path)
    parser.add_argument("--v4", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    md.detail = True
    v4 = analyze(args.v4, md)
    v4_ssl_address = None
    if v4["named_ssl_global_symbols"]:
        v4_ssl_address = int(v4["named_ssl_global_symbols"][0]["address"], 16)
    elif v4["get_ssl_ctx_getters"]:
        getter = v4["get_ssl_ctx_getters"][0]["pointer_getter"]
        if getter.get("target"):
            v4_ssl_address = int(getter["target"], 16)
    v2 = analyze(args.v2, md, expected_ssl_address=v4_ssl_address)

    v2_getter_targets = {
        getter["pointer_getter"].get("target")
        for getter in v2["get_ssl_ctx_getters"]
        if getter["pointer_getter"].get("target")
    }
    v4_getter_targets = {
        getter["pointer_getter"].get("target")
        for getter in v4["get_ssl_ctx_getters"]
        if getter["pointer_getter"].get("target")
    }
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
            "v2_has_named_ssl_global": bool(v2["named_ssl_global_symbols"]),
            "v4_has_named_ssl_global": bool(v4["named_ssl_global_symbols"]),
            "v2_getter_targets_v4_ssl_global": (
                hex(v4_ssl_address) in v2_getter_targets if v4_ssl_address is not None else False
            ),
            "v2_getter_targets": sorted(v2_getter_targets),
            "v4_getter_targets": sorted(v4_getter_targets),
            "v2_ssl_reference_count_at_v4_global_address": v2["ssl_reference_count"],
            "v4_ssl_reference_count": v4["ssl_reference_count"],
            "v2_global_store_count": len(v2["ssl_store_contexts"]),
            "v4_global_store_count": len(v4["ssl_store_contexts"]),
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
        "v2_named_ssl_global_count": len(v2["named_ssl_global_symbols"]),
        "v4_named_ssl_global_count": len(v4["named_ssl_global_symbols"]),
        "v2_get_ssl_ctx_targets": sorted(v2_getter_targets),
        "v4_get_ssl_ctx_targets": sorted(v4_getter_targets),
        "v2_ssl_reference_count_at_v4_global_address": v2["ssl_reference_count"],
        "v4_ssl_reference_count": v4["ssl_reference_count"],
        "v2_global_store_count": len(v2["ssl_store_contexts"]),
        "v4_global_store_count": len(v4["ssl_store_contexts"]),
        "v2_relevant_functions": len(v2["relevant_functions"]),
        "v4_relevant_functions": len(v4["relevant_functions"]),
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
