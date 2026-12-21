#!/usr/bin/env python3
"""Compare V2 e173 and V4 libgtav SSL-context initialization paths."""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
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
    "GetSecureSslCtx",
    "wolfSSL_Init",
    "rlInit",
    "GetSslCtx",
    "UseHttps",
    "GameTransactionBaseHttpTask9Configure",
    "fiCloudHandle3Get",
    "fiCloudHandle4Post",
    "rlHttpTask9Configure",
    "netHttpRequest4Init",
    "netHttpRequest7Connect",
    "ProcessBuffer",
    "InitSSL_Ctx",
    "InitSSL",
    "DoVerifyCallback",
    "ProcessPeerCerts",
    "wolfSSL_check_domain_name",
    "GetCreateEndpoint",
    "netTcp12WorkerUpdate",
    "netRelay6Update",
    "DoHandShakeMsgType",
    "SendData",
    "ReceiveData",
    "HandleTlsResumption",
)

# Narrow HTTP/SSL bridge functions whose V4 symbol bodies can be compared at
# the same VA/size in V2 e173, even when V2 omits some local symbol names.
HTTP_BRIDGE_MARKERS = (
    "GameTransactionBaseHttpTask9Configure",
    "fiCloudHandle3Get",
    "fiCloudHandle4Post",
    "rlHttpTask9Configure",
    "netHttpRequest4Init",
    "netHttpRequest7Connect",
)

# Core TLS functions that consume the SSL-context mode fields or verify peers.
TLS_CORE_MARKERS = (
    "ProcessBuffer",
    "InitSSL_Ctx",
    "InitSSL",
    "DoVerifyCallback",
    "ProcessPeerCerts",
    "wolfSSL_check_domain_name",
)

# Functions that directly call hostname validation or TLS handshake helpers.
TLS_CALLER_MARKERS = (
    "GetCreateEndpoint",
    "netTcp12WorkerUpdate",
    "netRelay6Update",
    "DoHandShakeMsgType",
    "SendData",
    "ReceiveData",
    "HandleTlsResumption",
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

def select_tls_api_xref_targets(path: Path):
    """Use V4's full ELF symbol table to select wolfSSL API call targets."""
    image = path.read_bytes()
    _, _, symbols, _, _, _ = parse_elf(image)
    grouped = {}
    for sym in symbols:
        if sym["type"] != 2 or sym["size"] <= 0 or sym["value"] <= 0:
            continue
        name = sym["name"]
        if not (name.startswith("wolfSSL_") or name in (
            "ProcessBuffer", "ProcessPeerCerts", "DoVerifyCallback",
            "InitSSL", "InitSSL_Ctx", "InitSSL_Suites",
        )):
            continue
        row = grouped.setdefault(sym["value"], {
            "address": sym["value"],
            "names": [],
            "sizes": [],
        })
        if name not in row["names"]:
            row["names"].append(name)
        if sym["size"] not in row["sizes"]:
            row["sizes"].append(sym["size"])
    return [grouped[key] for key in sorted(grouped)]


def scan_direct_bl_xrefs(path: Path, target_specs):
    """Find direct AArch64 BL instructions targeting known wolfSSL functions.

    This is a raw 32-bit instruction scan over executable PT_LOAD segments,
    not a full Capstone disassembly. It intentionally does not claim to find
    indirect calls, function-pointer dispatch, or tail-call branches.
    """
    image = path.read_bytes()
    loads, _, symbols, _, _, _ = parse_elf(image)
    targets = {
        spec["address"]: {
            "address": hex(spec["address"]),
            "names": spec["names"],
            "sizes": spec["sizes"],
            "direct_bl_sites": [],
            "direct_bl_site_count": 0,
        }
        for spec in target_specs
    }
    function_symbols = [
        sym for sym in symbols
        if sym["type"] == 2 and sym["size"] > 0 and sym["value"] > 0
    ]
    scanned_bytes = 0
    scanned_instructions = 0
    executable_segments = 0
    for seg in loads:
        if not (seg["flags"] & 1):  # PT_LOAD PF_X
            continue
        start = seg["offset"]
        end = min(start + seg["filesz"], len(image))
        byte_count = max(0, end - start)
        byte_count -= byte_count % 4
        if byte_count < 4:
            continue
        executable_segments += 1
        scanned_bytes += byte_count
        view = memoryview(image)[start:start + byte_count]
        for index, (word,) in enumerate(struct.iter_unpack("<I", view)):
            scanned_instructions += 1
            if (word & 0xFC000000) != 0x94000000:  # AArch64 BL imm26
                continue
            imm26 = word & 0x03FFFFFF
            if imm26 & 0x02000000:
                imm26 -= 0x04000000
            pc = seg["vaddr"] + index * 4
            destination = (pc + (imm26 << 2)) & 0xFFFFFFFFFFFFFFFF
            hit = targets.get(destination)
            if hit is None:
                continue
            hit["direct_bl_site_count"] += 1
            if len(hit["direct_bl_sites"]) >= 256:
                continue
            owners = [
                sym for sym in function_symbols
                if sym["value"] <= pc < sym["value"] + sym["size"]
            ]
            owners.sort(key=lambda sym: (sym["size"], sym.get("bind", 0) == 0, sym["name"]))
            hit["direct_bl_sites"].append({
                "call_site": hex(pc),
                "instruction": f"0x{word:08x}",
                "caller": owners[0]["name"] if owners else None,
                "caller_address": hex(owners[0]["value"]) if owners else None,
            })
    return {
        "path": str(path),
        "sha256": hashlib.sha256(image).hexdigest(),
        "executable_segment_count": executable_segments,
        "scanned_executable_bytes": scanned_bytes,
        "scanned_instructions": scanned_instructions,
        "targets": [targets[address] for address in sorted(targets)],
    }


def analyze(path: Path, md, expected_ssl_address=None, extra_function_specs=()):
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
            or "GetSecureSslCtx" in sym["name"]
            or "wolfSSL_Init" in sym["name"]
            or "wolfSSL_CTX_new_ex" in sym["name"]
            or "GetSslCtx" in sym["name"]
            or ("rlInit" in sym["name"] and sym["size"] > 500)
            or any(marker in sym["name"] for marker in HTTP_BRIDGE_MARKERS)
            or any(marker in sym["name"] for marker in TLS_CORE_MARKERS)
            or (
                sym["size"] <= 20000
                and any(marker in sym["name"] for marker in TLS_CALLER_MARKERS)
            )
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

    # The V2 e173 payload has the same executable virtual layout but omits
    # some local function names. Use V4's verified symbol addresses/sizes to
    # inspect the exact corresponding V2 bytes instead of relying on symbol names.
    for spec in extra_function_specs:
        address = spec["address"]
        size = spec["size"]
        if size <= 0 or size > 20000 or (address, size) in seen_functions:
            continue
        seen_functions.add((address, size))
        fileoff, _ = map_va(address)
        code = image[fileoff:fileoff + size] if fileoff is not None else b""
        label = spec["name"] + " [address/size borrowed from V4 symbol table]"
        calls = direct_calls(image, map_va, symbols, address, size, md)
        relevant_functions.append({
            "name": label,
            "address": hex(address),
            "size": size,
            "code_sha256": hashlib.sha256(code).hexdigest() if code else None,
            "direct_calls": calls,
            "symbol_present_in_this_build": any(
                s["type"] == 2 and s["value"] == address for s in symbols
            ),
            "cross_build_symbol": spec["name"],
        })
        disassembly_parts.append(disassemble(
            image, map_va, address, size, label, md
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

def select_ssl_related_function_specs(path: Path):
    """Select named SSL/TLS functions once from V4's rich symbol table.

    The selected VA/size ranges are then scanned in both V2 and V4, so the
    stripped V2 symbol names do not hide equivalent function bodies.
    """
    image = path.read_bytes()
    _, _, symbols, _, _, _ = parse_elf(image)
    markers = (
        "wolfSSL", "GetSecureSslCtx", "GetInsecureSslCtx", "GetSslCtx", "rlInit",
        *HTTP_BRIDGE_MARKERS,
        *TLS_CORE_MARKERS,
        *TLS_CALLER_MARKERS,
    )
    grouped = {}
    for sym in symbols:
        if sym["type"] != 2 or sym["size"] <= 0 or sym["value"] <= 0:
            continue
        if not any(marker in sym["name"] for marker in markers):
            continue
        key = (sym["value"], sym["size"])
        row = grouped.setdefault(key, {
            "address": sym["value"],
            "size": sym["size"],
            "names": [],
        })
        if sym["name"] not in row["names"]:
            row["names"].append(sym["name"])
    return sorted(grouped.values(), key=lambda row: (row["address"], row["size"]))


def scan_context_field_offsets(path: Path, md, function_specs, offsets=(0x99, 0x9b), max_hits=5000):
    """Scan only known SSL/TLS-related function bodies, not every executable byte."""
    image = path.read_bytes()
    loads, map_va, _, _, _, _ = parse_elf(image)
    hits = []
    grouped = {}
    scanned_function_count = 0
    scanned_function_bytes = 0

    for spec in function_specs:
        address = spec["address"]
        size = spec["size"]
        fileoff, seg = map_va(address)
        if fileoff is None or seg is None or fileoff + size > seg["offset"] + seg["filesz"]:
            continue
        code = image[fileoff:fileoff + size]
        scanned_function_count += 1
        scanned_function_bytes += size
        for insn in md.disasm(code, address):
            for operand in insn.operands:
                if operand.type != 3 or operand.mem.disp not in offsets:
                    continue
                access = (
                    "read" if insn.mnemonic.startswith(("ldr", "ldur", "ldp", "ldnp"))
                    else "write" if insn.mnemonic.startswith(("str", "stur", "stp", "stnp"))
                    else "other"
                )
                names = spec["names"]
                row = {
                    "pc": hex(insn.address),
                    "instruction": insn.bytes.hex(),
                    "mnemonic": insn.mnemonic,
                    "operands": insn.op_str,
                    "field_offset": hex(operand.mem.disp),
                    "base_register": insn.reg_name(operand.mem.base),
                    "access": access,
                    "function": names[0] if names else None,
                    "function_address": hex(address),
                    "function_size": size,
                    "function_aliases": names[:12],
                }
                if len(hits) < max_hits:
                    hits.append(row)
                key = (address, size)
                group = grouped.setdefault(key, {
                    "address": hex(address),
                    "size": size,
                    "names": names,
                    "access_counts": {},
                })
                count_key = f'{row["field_offset"]}:{access}'
                group["access_counts"][count_key] = group["access_counts"].get(count_key, 0) + 1

    function_rows = []
    for (address, size), group in sorted(grouped.items()):
        fileoff, _ = map_va(address)
        code = image[fileoff:fileoff + size] if fileoff is not None else b""
        group["sha256"] = hashlib.sha256(code).hexdigest() if code else None
        function_rows.append(group)
    return {
        "path": str(path),
        "sha256": hashlib.sha256(image).hexdigest(),
        "selection": "V4 symbol-table SSL/TLS function VA ranges reused for both builds",
        "candidate_function_count": len(function_specs),
        "scanned_function_count": scanned_function_count,
        "scanned_function_bytes": scanned_function_bytes,
        "target_offsets": [hex(x) for x in offsets],
        "hit_count_total": sum(sum(g["access_counts"].values()) for g in function_rows),
        "hit_count_exported": len(hits),
        "hit_truncated": sum(sum(g["access_counts"].values()) for g in function_rows) > len(hits),
        "hits": hits,
        "functions": function_rows,
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--v2", required=True, type=Path)
    parser.add_argument("--v4", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    md.detail = True
    tls_api_xref_targets = select_tls_api_xref_targets(args.v4)
    v4_tls_direct_xrefs = scan_direct_bl_xrefs(args.v4, tls_api_xref_targets)
    v2_tls_direct_xrefs = scan_direct_bl_xrefs(args.v2, tls_api_xref_targets)
    v4 = analyze(args.v4, md)
    v4_ssl_address = None
    if v4["named_ssl_global_symbols"]:
        v4_ssl_address = int(v4["named_ssl_global_symbols"][0]["address"], 16)
    elif v4["get_ssl_ctx_getters"]:
        getter = v4["get_ssl_ctx_getters"][0]["pointer_getter"]
        if getter.get("target"):
            v4_ssl_address = int(getter["target"], 16)
    # Recover the two factory bodies and the wolfSSL callees reached
    # directly from them. This lets V2 be disassembled at the same addresses
    # even where its ELF symbol table omits the names.
    v4_factory_functions = [
        fn for fn in v4["relevant_functions"]
        if any(marker in fn["name"] for marker in (
            "GetInsecureSslCtx", "GetSecureSslCtx", "wolfSSL_Init", "wolfSSL_CTX_new_ex"
        ))
    ]
    factory_targets = {
        int(fn["address"], 16) for fn in v4_factory_functions
    }
    extra_specs = [
        {"name": fn["name"], "address": int(fn["address"], 16), "size": fn["size"]}
        for fn in v4_factory_functions
    ]
    extra_spec_keys = {(spec["address"], spec["size"]) for spec in extra_specs}
    # Include only the relevant HTTP/SSL bridge and core TLS functions.
    # Reuse their exact V4 VA/size ranges to inspect V2 even when symbols are stripped.
    for fn in v4["relevant_functions"]:
        if not any(
            marker in fn["name"]
            for marker in (*HTTP_BRIDGE_MARKERS, *TLS_CORE_MARKERS, *TLS_CALLER_MARKERS)
        ):
            continue
        key = (int(fn["address"], 16), fn["size"])
        if key not in extra_spec_keys:
            extra_specs.append({
                "name": fn["name"],
                "address": key[0],
                "size": key[1],
            })
            extra_spec_keys.add(key)
    # Add direct wolfSSL entry points referenced by either context factory.
    for fn in v4_factory_functions:
        if not any(marker in fn["name"] for marker in ("GetInsecureSslCtx", "GetSecureSslCtx", "wolfSSL_Init")):
            continue
        for call in fn["direct_calls"]:
            for alias in call["symbols"]:
                if "wolfSSL" in alias["name"] and int(alias["address"], 16) not in factory_targets:
                    factory_targets.add(int(alias["address"], 16))
                    extra_specs.append({
                        "name": alias["name"],
                        "address": int(alias["address"], 16),
                        "size": alias["size"],
                    })
    v2 = analyze(
        args.v2, md,
        expected_ssl_address=v4_ssl_address,
        extra_function_specs=extra_specs,
    )

    # Use V4's rich symbol table to select SSL/TLS functions once, then
    # inspect only those exact VA ranges in both builds. This avoids a full
    # disassembly of 125+ MB of executable segments and preserves V2 evidence
    # even when V2 has stripped local function names.
    ssl_consumer_specs = select_ssl_related_function_specs(args.v4)
    v2_field_accesses = scan_context_field_offsets(args.v2, md, ssl_consumer_specs)
    v4_field_accesses = scan_context_field_offsets(args.v4, md, ssl_consumer_specs)
    v2_field_functions = {
        (fn["address"], fn["size"]): fn for fn in v2_field_accesses["functions"]
    }
    v4_field_functions = {
        (fn["address"], fn["size"]): fn for fn in v4_field_accesses["functions"]
    }
    field_function_comparisons = []
    for key in sorted(set(v2_field_functions) & set(v4_field_functions)):
        fn2 = v2_field_functions[key]
        fn4 = v4_field_functions[key]
        field_function_comparisons.append({
            "address": key[0],
            "size": key[1],
            "names_v2": fn2["names"],
            "names_v4": fn4["names"],
            "access_counts_v2": fn2["access_counts"],
            "access_counts_v4": fn4["access_counts"],
            "sha256_v2": fn2["sha256"],
            "sha256_v4": fn4["sha256"],
            "byte_identical": fn2["sha256"] is not None and fn2["sha256"] == fn4["sha256"],
        })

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
    v2_functions = {
        (fn.get("cross_build_symbol", fn["name"].split(" [address/size")[0]), fn["address"]): fn
        for fn in v2["relevant_functions"]
    }
    v4_functions = {
        (fn["name"], fn["address"]): fn for fn in v4["relevant_functions"]
    }
    cross_build_function_comparisons = []
    for key, v4_fn in sorted(v4_functions.items()):
        v2_fn = v2_functions.get(key)
        if v2_fn is None:
            continue
        cross_build_function_comparisons.append({
            "name": key[0],
            "address": key[1],
            "size_v2": v2_fn["size"],
            "size_v4": v4_fn["size"],
            "sha256_v2": v2_fn["code_sha256"],
            "sha256_v4": v4_fn["code_sha256"],
            "byte_identical": (
                v2_fn["code_sha256"] is not None
                and v2_fn["code_sha256"] == v4_fn["code_sha256"]
                and v2_fn["size"] == v4_fn["size"]
            ),
            "v2_symbol_present": v2_fn.get("symbol_present_in_this_build", True),
        })
    http_ssl_bridge_comparisons = [
        fn for fn in cross_build_function_comparisons
        if any(marker in fn["name"] for marker in HTTP_BRIDGE_MARKERS)
    ]
    tls_core_function_comparisons = [
        fn for fn in cross_build_function_comparisons
        if any(marker in fn["name"] for marker in TLS_CORE_MARKERS)
    ]
    tls_caller_function_comparisons = [
        fn for fn in cross_build_function_comparisons
        if any(marker in fn["name"] for marker in TLS_CALLER_MARKERS)
    ]
    report = {
        "v2": v2,
        "v4": v4,
        "cross_build_function_comparisons": cross_build_function_comparisons,
        "http_ssl_bridge_function_comparisons": http_ssl_bridge_comparisons,
        "tls_core_function_comparisons": tls_core_function_comparisons,
        "tls_caller_function_comparisons": tls_caller_function_comparisons,
        "tls_direct_call_xrefs": {
            "target_selection_source": "V4 ELF symbol table; same target VAs scanned in both builds",
            "v2": v2_tls_direct_xrefs,
            "v4": v4_tls_direct_xrefs,
        },
        "context_field_accesses": {
            "v2": v2_field_accesses,
            "v4": v4_field_accesses,
        },
        "context_field_function_comparisons": field_function_comparisons,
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
    (args.out / "context-field-accesses.json").write_text(
        json.dumps(report["context_field_accesses"], indent=2) + "\n"
    )
    (args.out / "context-field-function-comparisons.json").write_text(
        json.dumps(field_function_comparisons, indent=2) + "\n"
    )
    (args.out / "http-ssl-bridge-comparisons.json").write_text(
        json.dumps(http_ssl_bridge_comparisons, indent=2) + "\n"
    )
    (args.out / "tls-core-function-comparisons.json").write_text(
        json.dumps(tls_core_function_comparisons, indent=2) + "\n"
    )
    (args.out / "tls-caller-function-comparisons.json").write_text(
        json.dumps(tls_caller_function_comparisons, indent=2) + "\n"
    )
    (args.out / "tls-direct-call-xrefs.json").write_text(
        json.dumps(report["tls_direct_call_xrefs"], indent=2) + "\n"
    )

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
        "cross_build_function_comparisons": cross_build_function_comparisons,
        "http_ssl_bridge_function_count": len(http_ssl_bridge_comparisons),
        "tls_core_function_comparisons": tls_core_function_comparisons,
        "tls_core_function_count": len(tls_core_function_comparisons),
        "tls_caller_function_comparisons": tls_caller_function_comparisons,
        "tls_caller_function_count": len(tls_caller_function_comparisons),
        "tls_api_xref_target_count": len(tls_api_xref_targets),
        "tls_direct_bl_reference_count_v2": sum(
            target["direct_bl_site_count"] for target in v2_tls_direct_xrefs["targets"]
        ),
        "tls_direct_bl_reference_count_v4": sum(
            target["direct_bl_site_count"] for target in v4_tls_direct_xrefs["targets"]
        ),
        "wolfssl_check_domain_name_direct_bl_sites_v2": next(
            (target["direct_bl_sites"] for target in v2_tls_direct_xrefs["targets"]
             if "wolfSSL_check_domain_name" in target["names"]), []
        ),
        "wolfssl_check_domain_name_direct_bl_sites_v4": next(
            (target["direct_bl_sites"] for target in v4_tls_direct_xrefs["targets"]
             if "wolfSSL_check_domain_name" in target["names"]), []
        ),
        "all_compared_functions_byte_identical": (
            len(cross_build_function_comparisons) > 0
            and all(fn["byte_identical"] for fn in cross_build_function_comparisons)
        ),
        "ssl_consumer_candidate_functions": len(ssl_consumer_specs),
        "context_field_scan_bytes_v2": v2_field_accesses["scanned_function_bytes"],
        "context_field_scan_bytes_v4": v4_field_accesses["scanned_function_bytes"],
        "context_field_accesses_v2": v2_field_accesses["hit_count_total"],
        "context_field_accesses_v4": v4_field_accesses["hit_count_total"],
        "context_field_functions_v2": len(v2_field_accesses["functions"]),
        "context_field_functions_v4": len(v4_field_accesses["functions"]),
        "context_field_function_comparisons": field_function_comparisons,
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
