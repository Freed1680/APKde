#!/usr/bin/env python3
"""Fast, read-only ELF inspection of V4 GameTransaction task vtables.

This avoids a second full Ghidra import. It resolves Itanium RTTI/vtable symbols
and AArch64 RELA pointers directly from the existing launcher.V4 libgtav.so.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import struct
from pathlib import Path

TASKS = {
    "HeartBeat": "32HeartBeatGameTransactionHttpTask",
    "GetCatalog": "33GetCatalogGameTransactionHttpTask",
    "GetBalance": "33GetBalanceGameTransactionHttpTask",
    "SessionRestart": "37SessionRestartGameTransactionHttpTask",
    "SessionStart": "35SessionStartGameTransactionHttpTask",
    "GetCatalogVersion": "25GetCatalogVersionHttpTask",
}
SLOTS = {
    "GetServiceEndpoint": 0x88,
    "GetServerAppName": 0x90,
    "ContentType": 0x98,
    "GetServiceName": 0xA0,
    "GetHttpVerb": 0xA8,
    "ApplyServiceTokenHeader": 0xE8,
    "UsesGSToken": 0x110,
}

def fail(message):
    raise SystemExit(f"ERROR: {message}")

def parse_elf(image):
    if len(image) < 64 or image[:4] != b"\x7fELF":
        fail("input is not ELF")
    if image[4] != 2 or image[5] != 1:
        fail("expected little-endian ELF64")
    machine = struct.unpack_from("<H", image, 18)[0]
    if machine != 183:
        fail(f"expected AArch64 (machine 183), got {machine}")
    phoff = struct.unpack_from("<Q", image, 32)[0]
    shoff = struct.unpack_from("<Q", image, 40)[0]
    phentsize, phnum = struct.unpack_from("<HH", image, 54)
    shentsize, shnum = struct.unpack_from("<HH", image, 58)
    shstrndx = struct.unpack_from("<H", image, 62)[0]
    if phentsize < 56 or shentsize < 64:
        fail("unexpected ELF header entry sizes")
    loads = []
    for i in range(phnum):
        off = phoff + i * phentsize
        p_type, p_flags, p_offset, p_vaddr, _, p_filesz, p_memsz, _ = struct.unpack_from("<IIQQQQQQ", image, off)
        if p_type == 1:
            loads.append({"vaddr": p_vaddr, "offset": p_offset, "filesz": p_filesz, "memsz": p_memsz, "flags": p_flags})
    def map_va(va):
        for seg in loads:
            if seg["vaddr"] <= va < seg["vaddr"] + seg["filesz"]:
                return seg["offset"] + va - seg["vaddr"], seg
        return None, None
    sections = []
    for i in range(shnum):
        off = shoff + i * shentsize
        values = struct.unpack_from("<IIQQQQIIQQ", image, off)
        sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, sh_info, sh_align, sh_entsize = values
        sections.append({
            "name_offset": sh_name, "name": "", "type": sh_type, "flags": sh_flags,
            "addr": sh_addr, "offset": sh_offset, "size": sh_size,
            "link": sh_link, "info": sh_info, "align": sh_align, "entsize": sh_entsize,
        })
    if shstrndx < len(sections):
        name_sec = sections[shstrndx]
        name_table = image[name_sec["offset"]:name_sec["offset"] + name_sec["size"]]
        for sec in sections:
            start = sec["name_offset"]
            end = name_table.find(b"\0", start) if start < len(name_table) else -1
            sec["name"] = name_table[start:end].decode("utf-8", "replace") if end >= 0 else ""
    symbols_by_table = {}
    all_symbols = []
    for table_index, sec in enumerate(sections):
        if sec["type"] not in (2, 11) or sec["entsize"] < 24 or sec["link"] >= len(sections):
            continue
        strsec = sections[sec["link"]]
        strings = image[strsec["offset"]:strsec["offset"] + strsec["size"]]
        symbols = []
        for off in range(sec["offset"], sec["offset"] + sec["size"], sec["entsize"]):
            if off + 24 > len(image):
                break
            st_name, st_info, st_other, st_shndx, st_value, st_size = struct.unpack_from("<IBBHQQ", image, off)
            end = strings.find(b"\0", st_name) if st_name < len(strings) else -1
            name = strings[st_name:end].decode("utf-8", "replace") if end >= 0 else ""
            sym = {"name": name, "value": st_value, "size": st_size, "type": st_info & 0x0F, "bind": st_info >> 4, "shndx": st_shndx}
            symbols.append(sym)
            if name and st_shndx != 0:
                all_symbols.append(sym)
        symbols_by_table[table_index] = symbols
    relocated = {}
    relocation_types = {}
    for sec in sections:
        if sec["type"] != 4 or sec["entsize"] < 24:
            continue
        symbols = symbols_by_table.get(sec["link"], [])
        for off in range(sec["offset"], sec["offset"] + sec["size"], sec["entsize"]):
            if off + 24 > len(image):
                break
            r_offset, r_info, r_addend = struct.unpack_from("<QQq", image, off)
            r_type = r_info & 0xFFFFFFFF
            sym_index = r_info >> 32
            relocation_types[r_type] = relocation_types.get(r_type, 0) + 1
            resolved = None
            if r_type == 1027:
                resolved = r_addend & 0xFFFFFFFFFFFFFFFF
            elif r_type == 257:
                if sym_index < len(symbols):
                    resolved = (symbols[sym_index]["value"] + r_addend) & 0xFFFFFFFFFFFFFFFF
            elif r_type in (1025, 1026):
                if sym_index < len(symbols):
                    resolved = (symbols[sym_index]["value"] + r_addend) & 0xFFFFFFFFFFFFFFFF
            if resolved is not None:
                relocated[r_offset] = resolved
    return loads, map_va, all_symbols, relocated, relocation_types, sections

def find_function_symbol(symbols, target, preferred_name=None):
    exact = [s for s in symbols if s["type"] == 2 and s["value"] == target]
    if preferred_name:
        preferred = [s for s in exact if preferred_name in s["name"]]
        if preferred:
            exact = preferred
    if exact:
        exact.sort(key=lambda s: (s["size"] == 0, s["bind"] == 0, s["name"]))
        return exact[0]
    containing = [s for s in symbols if s["type"] == 2 and s["size"] > 0 and s["value"] <= target < s["value"] + s["size"]]
    if containing:
        containing.sort(key=lambda s: s["size"])
        return containing[0]
    return None

def constant_return(image, map_va, symbol):
    if not symbol or symbol["size"] <= 0 or symbol["size"] > 64:
        return {"value": None, "reason": "no small function symbol"}
    fileoff, _ = map_va(symbol["value"])
    if fileoff is None or fileoff + symbol["size"] > len(image):
        return {"value": None, "reason": "function bytes are not file-backed"}
    code = image[fileoff:fileoff + symbol["size"]]
    saw_value = None
    saw_ret = False
    for off in range(0, len(code) - 3, 4):
        insn = struct.unpack_from("<I", code, off)[0]
        if insn in (0xD503201F, 0xD503245F):
            continue
        if insn == 0x2A1F03E0:  # MOV W0, WZR (ORR W0, WZR, WZR)
            saw_value = 0
            continue
        if (insn & 0xFFE0001F) == 0x52800000:
            saw_value = (insn >> 5) & 0xFFFF
            continue
        if (insn & 0xFFE0001F) == 0x12800000:
            saw_value = (~((insn >> 5) & 0xFFFF)) & 0xFFFFFFFF
            continue
        if insn == 0xD65F03C0:
            saw_ret = True
            break
        return {"value": None, "reason": f"non-constant instruction 0x{insn:08x} at +0x{off:x}"}
    if saw_ret and saw_value is not None:
        return {"value": saw_value, "reason": "constant W0 followed by RET"}
    return {"value": None, "reason": "constant-return pattern not proven"}

def decode_adrp_add_ret_pointer(image, map_va, symbol):
    """Decode common ADRP-based ADD/LDR pointer getters returning X0."""
    if not symbol or symbol["size"] < 12 or symbol["size"] > 32:
        return {"target": None, "reason": "function size is outside the supported pattern"}
    fileoff, _ = map_va(symbol["value"])
    if fileoff is None or fileoff + symbol["size"] > len(image):
        return {"target": None, "reason": "function bytes are not file-backed"}
    code = image[fileoff:fileoff + symbol["size"]]
    words = [struct.unpack_from("<I", code, off)[0] for off in range(0, len(code) - 3, 4)]
    for index in range(len(words) - 2):
        adrp, access, ret = words[index:index + 3]
        if (adrp & 0x9F000000) != 0x90000000:  # ADRP Xn, signed page delta
            continue
        if ret != 0xD65F03C0:
            continue
        immlo = (adrp >> 29) & 0x3
        immhi = (adrp >> 5) & 0x7FFFF
        imm21 = (immhi << 2) | immlo
        if imm21 & (1 << 20):
            imm21 -= 1 << 21
        pc = symbol["value"] + index * 4
        page = (pc & ~0xFFF) + (imm21 << 12)
        base_reg = adrp & 0x1F
        dest_reg = access & 0x1F
        source_reg = (access >> 5) & 0x1F
        if dest_reg != 0 or source_reg != base_reg:
            continue
        if (access & 0xFFC0001F) == 0x91000000:  # ADD X0, Xn, #imm12{, LSL #12}
            imm12 = (access >> 10) & 0xFFF
            shift = (access >> 22) & 1
            target = page + (imm12 << (12 if shift else 0))
            return {"target": hex(target & 0xFFFFFFFFFFFFFFFF), "kind": "address", "reason": "ADRP Xn + ADD X0,Xn + RET"}
        if (access & 0xFFC00000) == 0xF9400000:  # LDR X0, [Xn, #imm12 * 8]
            imm12 = (access >> 10) & 0xFFF
            target = page + imm12 * 8
            load_offset, _ = map_va(target)
            loaded_value = None
            if load_offset is not None and load_offset + 8 <= len(image):
                loaded_value = hex(struct.unpack_from("<Q", image, load_offset)[0])
            return {
                "target": hex(target & 0xFFFFFFFFFFFFFFFF),
                "kind": "loaded_global_pointer",
                "loaded_value": loaded_value,
                "reason": "ADRP Xn + LDR X0,[Xn] + RET",
            }
    return {"target": None, "reason": "pointer-getter pattern not proven"}

def function_code_hex(image, map_va, symbol):
    if not symbol or symbol["size"] <= 0 or symbol["size"] > 64:
        return None
    fileoff, _ = map_va(symbol["value"])
    if fileoff is None or fileoff + symbol["size"] > len(image):
        return None
    return image[fileoff:fileoff + symbol["size"]].hex()

def decode_adrp_page(insn, pc):
    if (insn & 0x9F000000) != 0x90000000:
        return None
    immlo = (insn >> 29) & 0x3
    immhi = (insn >> 5) & 0x7FFFF
    imm21 = (immhi << 2) | immlo
    if imm21 & (1 << 20):
        imm21 -= 1 << 21
    return (pc & ~0xFFF) + (imm21 << 12), insn & 0x1F

def scan_global_code_references(image, loads, symbols, target):
    """Find file-backed AArch64 ADRP sequences that access one exact global."""
    page_target = target & ~0xFFF
    references = []
    for seg in loads:
        if not (seg["flags"] & 1) or seg["filesz"] < 4:
            continue
        start = seg["offset"]
        end = min(len(image), start + seg["filesz"])
        for fileoff in range(start, end - 3, 4):
            insn = struct.unpack_from("<I", image, fileoff)[0]
            pc = seg["vaddr"] + fileoff - start
            decoded = decode_adrp_page(insn, pc)
            if not decoded or decoded[0] != page_target:
                continue
            page, base_reg = decoded
            candidates = []
            for step in range(1, 9):
                access_off = fileoff + step * 4
                if access_off + 4 > end:
                    break
                access = struct.unpack_from("<I", image, access_off)[0]
                # Unsigned-immediate scalar/vector LDR/STR family.
                if (access & 0x3B000000) == 0x39000000 and ((access >> 5) & 0x1F) == base_reg:
                    size = (access >> 30) & 0x3
                    scale = 1 << size
                    imm12 = (access >> 10) & 0xFFF
                    effective = page + imm12 * scale
                    if effective == target:
                        opc = (access >> 22) & 0x3
                        action = "store" if opc == 0 else "load"
                        candidates.append({
                            "instruction_offset": hex(access_off - fileoff),
                            "instruction": hex(access),
                            "access": action,
                            "width_bytes": scale,
                            "data_register": access & 0x1F,
                        })
                # ADD (immediate) can materialize the exact global address.
                if (access & 0x7F000000) == 0x11000000 and ((access >> 5) & 0x1F) == base_reg:
                    if access & 0x40000000:  # SUB immediate
                        continue
                    imm12 = (access >> 10) & 0xFFF
                    shift = (access >> 22) & 1
                    effective = page + (imm12 << (12 if shift else 0))
                    if effective == target:
                        candidates.append({
                            "instruction_offset": hex(access_off - fileoff),
                            "instruction": hex(access),
                            "access": "address",
                            "data_register": access & 0x1F,
                        })
            if not candidates:
                continue
            fn = find_function_symbol(symbols, pc)
            window_start = max(start, fileoff - 8)
            window_end = min(end, fileoff + 40)
            refs = {
                "pc": hex(pc),
                "function": None if fn is None else fn["name"],
                "function_address": None if fn is None else hex(fn["value"]),
                "function_size": None if fn is None else fn["size"],
                "adrp_instruction": hex(insn),
                "base_register": base_reg,
                "accesses": candidates,
                "instruction_window": image[window_start:window_end].hex(),
            }
            if refs not in references:
                references.append(refs)
    references.sort(key=lambda r: int(r["pc"], 16))
    return references

def list_init_array_entries(image, sections, map_va, relocated, symbols):
    entries = []
    for sec in sections:
        if sec["name"] not in (".init_array", ".preinit_array", ".fini_array"):
            continue
        if sec["entsize"] not in (0, 8):
            continue
        for pos in range(0, sec["size"], 8):
            location = sec["addr"] + pos
            fileoff = sec["offset"] + pos
            if fileoff + 8 > len(image):
                continue
            raw = struct.unpack_from("<Q", image, fileoff)[0]
            value = relocated.get(location, raw)
            fn = find_function_symbol(symbols, value)
            entries.append({
                "array": sec["name"], "location": hex(location),
                "raw": hex(raw), "resolved": hex(value),
                "function": None if fn is None else fn["name"],
                "function_address": None if fn is None else hex(fn["value"]),
            })
    return entries

def branch_link_target(insn, pc):
    if (insn & 0xFC000000) != 0x94000000:
        return None
    imm26 = insn & 0x03FFFFFF
    if imm26 & 0x02000000:
        imm26 -= 0x04000000
    return (pc + (imm26 << 2)) & 0xFFFFFFFFFFFFFFFF

def list_function_aliases(symbols, address):
    exact = [
        s for s in symbols
        if s["type"] == 2 and s["value"] == address and s["size"] > 0
    ]
    if exact:
        return exact
    containing = [
        s for s in symbols
        if s["type"] == 2 and s["size"] > 0
        and s["value"] <= address < s["value"] + s["size"]
    ]
    if containing:
        smallest = min(s["size"] for s in containing)
        return [s for s in containing if s["size"] == smallest]
    return []

def collect_global_store_contexts(image, map_va, symbols, reference_reports):
    contexts = []
    for report_item in reference_reports:
        for ref in report_item["code_references"]:
            for access in ref["accesses"]:
                if access["access"] != "store":
                    continue
                adrp_pc = int(ref["pc"], 16)
                store_pc = adrp_pc + int(access["instruction_offset"], 16)
                context = {
                    "global_symbol": report_item["symbol"],
                    "global_address": report_item["address"],
                    "function": ref["function"],
                    "function_address": ref["function_address"],
                    "store_pc": hex(store_pc),
                    "store_instruction": access["instruction"],
                    "called_functions_before_store": [],
                }
                for delta in range(-0x40, 0, 4):
                    call_pc = store_pc + delta
                    call_fileoff, _ = map_va(call_pc)
                    if call_fileoff is None or call_fileoff + 4 > len(image):
                        continue
                    insn = struct.unpack_from("<I", image, call_fileoff)[0]
                    target = branch_link_target(insn, call_pc)
                    if target is None:
                        continue
                    aliases = list_function_aliases(symbols, target)
                    context["called_functions_before_store"].append({
                        "call_pc": hex(call_pc),
                        "instruction": hex(insn),
                        "target": hex(target),
                        "symbols": [
                            {"name": s["name"], "address": hex(s["value"]), "size": s["size"]}
                            for s in aliases
                        ],
                        "target_bytes": function_code_hex(image, map_va, aliases[0]) if aliases else None,
                    })
                contexts.append(context)
    return contexts

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("elf", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    image = args.elf.read_bytes()
    loads, map_va, symbols, relocated, relocation_types, sections = parse_elf(image)
    ssl_symbols = [s for s in symbols if "s_RosSslCtx" in s["name"]]
    ssl_reference_reports = []
    for ssl_symbol in ssl_symbols:
        ssl_reference_reports.append({
            "symbol": ssl_symbol["name"],
            "address": hex(ssl_symbol["value"]),
            "size": ssl_symbol["size"],
            "code_references": scan_global_code_references(image, loads, symbols, ssl_symbol["value"]),
        })
    init_entries = list_init_array_entries(image, sections, map_va, relocated, symbols)
    ssl_store_contexts = collect_global_store_contexts(image, map_va, symbols, ssl_reference_reports)
    by_name = {}
    for sym in symbols:
        by_name.setdefault(sym["name"], sym)
    results = []
    missing = []
    for task, encoded in TASKS.items():
        vtable_name = "_ZTV" + encoded
        vt = by_name.get(vtable_name)
        if not vt:
            missing.append(vtable_name)
            continue
        ap = vt["value"] + 0x10
        ap_fo, _ = map_va(ap)
        row = {
            "task": task, "class": encoded, "vtable_symbol": vtable_name,
            "vtable_elf_va": hex(vt["value"]), "vtable_size": vt["size"],
            "primary_address_point_elf_va": hex(ap),
            "primary_address_point_file_offset": None if ap_fo is None else hex(ap_fo),
            "slots": {},
        }
        if ap_fo is None:
            row["error"] = "primary address point is not file-backed"
        else:
            for slot_name, slot_offset in SLOTS.items():
                location = ap + slot_offset
                slot_fo, _ = map_va(location)
                if slot_fo is None or slot_fo + 8 > len(image):
                    row["slots"][slot_name] = {"offset": hex(slot_offset), "pointer": None, "symbol": None}
                    continue
                raw = struct.unpack_from("<Q", image, slot_fo)[0]
                target = relocated.get(location, raw)
                target_symbol = find_function_symbol(symbols, target, slot_name)
                row["slots"][slot_name] = {
                    "offset": hex(slot_offset), "pointer": hex(target),
                    "raw": hex(raw), "relocated": location in relocated,
                    "symbol": None if target_symbol is None else target_symbol["name"],
                    "symbol_value": None if target_symbol is None else hex(target_symbol["value"]),
                    "symbol_size": None if target_symbol is None else target_symbol["size"],
                }
            # Scan the complete primary vtable for SSL-context and HTTPS-policy
            # virtuals. Their offsets differ from the already-known policy slots.
            security_slots = []
            for slot_offset in range(0, max(0, vt["size"] - 0x10), 8):
                location = ap + slot_offset
                slot_fo, _ = map_va(location)
                if slot_fo is None or slot_fo + 8 > len(image):
                    continue
                raw = struct.unpack_from("<Q", image, slot_fo)[0]
                target = relocated.get(location, raw)
                aliases = [
                    s for s in symbols
                    if s["type"] == 2 and s["value"] == target
                    and ("GetSslCtx" in s["name"] or "UseHttps" in s["name"])
                ]
                if aliases:
                    security_slots.append({
                        "offset": hex(slot_offset),
                        "pointer": hex(target),
                        "symbols": sorted({s["name"] for s in aliases}),
                        "constant_returns": {
                            s["name"]: constant_return(image, map_va, s)["value"]
                            for s in aliases if "UseHttps" in s["name"]
                        },
                    })
            row["security_virtual_slots"] = security_slots
        results.append(row)
    direct_methods = []
    for sym in symbols:
        if sym["type"] == 2 and sym["name"] and any(
            marker in sym["name"] for marker in ("UsesGSToken", "GetHttpVerb", "GetSslCtx", "UseHttps")
        ):
            direct_methods.append({
                "name": sym["name"], "address": hex(sym["value"]), "size": sym["size"],
                "constant_return": (
                    constant_return(image, map_va, sym)
                    if "GetSslCtx" not in sym["name"] else
                    {"value": None, "reason": "pointer-return body not decoded by the bool/int recognizer"}
                ),
                "pointer_getter": (
                    decode_adrp_add_ret_pointer(image, map_va, sym)
                    if "GetSslCtx" in sym["name"] else None
                ),
                "code_hex": (
                    function_code_hex(image, map_va, sym)
                    if "GetSslCtx" in sym["name"] else None
                ),
            })
    direct_methods.sort(key=lambda s: (s["name"], int(s["address"], 16)))
    report = {
        "source": str(args.elf), "sha256": hashlib.sha256(image).hexdigest(),
        "elf_machine": "AArch64", "load_segments": len(loads),
        "relocation_types": {str(k): v for k, v in sorted(relocation_types.items())},
        "resolved_relocation_slots": len(relocated),
        "task_vtables_expected": len(TASKS), "task_vtables_found": len(results),
        "missing_vtables": missing, "task_vtables": results,
        "direct_policy_and_verb_methods": direct_methods,
        "security_virtual_methods": [
            m for m in direct_methods if "GetSslCtx" in m["name"] or "UseHttps" in m["name"]
        ],
        "ssl_context_data_symbols": [
            {"name": s["name"], "address": hex(s["value"]), "size": s["size"]}
            for s in ssl_symbols
        ],
        "ssl_context_reference_reports": ssl_reference_reports,
        "ssl_context_store_contexts": ssl_store_contexts,
        "init_array_entries": init_entries,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "task-vtable-report.json").write_text(json.dumps(report, indent=2) + "\n")
    with (args.out / "task-vtable-report.tsv").open("w") as out:
        out.write("task\tvtable\tprimary_ap\tUsesGSToken_target\tUsesGSToken_return\tGetHttpVerb_target\tGetHttpVerb_return\n")
        for row in results:
            token = row["slots"].get("UsesGSToken", {})
            verb = row["slots"].get("GetHttpVerb", {})
            token_method = next((m for m in direct_methods if m["address"] == token.get("pointer") and "UsesGSToken" in m["name"]), None)
            verb_method = next((m for m in direct_methods if m["address"] == verb.get("pointer") and "GetHttpVerb" in m["name"]), None)
            token_return = None if token_method is None else token_method["constant_return"]["value"]
            verb_return = None if verb_method is None else verb_method["constant_return"]["value"]
            out.write("\t".join([
                row["task"], row["vtable_elf_va"], row["primary_address_point_elf_va"],
                str(token.get("symbol") or token.get("pointer")),
                str(token_return), str(verb.get("symbol") or verb.get("pointer")), str(verb_return),
            ]) + "\n")
    with (args.out / "security-vtable-slots.tsv").open("w") as out:
        out.write("task\tGetSslCtx_offsets\tGetSslCtx_target\tGetSslCtx_return_source\tUseHttps_candidate_offsets\tUseHttps_constant_return\n")
        for row in results:
            ssl_slots = [
                slot for slot in row.get("security_virtual_slots", [])
                if any("GetSslCtx" in name for name in slot["symbols"])
            ]
            https_slots = [
                slot for slot in row.get("security_virtual_slots", [])
                if any("UseHttps" in name for name in slot["symbols"])
            ]
            ssl_targets = sorted({slot["pointer"] for slot in ssl_slots})
            ssl_methods = [
                m for m in direct_methods
                if "GetSslCtx" in m["name"] and m["address"] in ssl_targets
            ]
            pointer_results = sorted({
                m["pointer_getter"]["target"] for m in ssl_methods
                if m["pointer_getter"] and m["pointer_getter"]["target"]
            })
            https_returns = sorted({
                str(m["constant_return"]["value"])
                for m in direct_methods
                if "UseHttps" in m["name"] and m["constant_return"]["value"] is not None
            })
            out.write("\t".join([
                row["task"],
                ",".join(sorted({slot["offset"] for slot in ssl_slots})),
                ",".join(ssl_targets),
                ",".join(pointer_results) or "unresolved",
                ",".join(sorted({slot["offset"] for slot in https_slots})),
                ",".join(https_returns) or "unresolved",
            ]) + "\n")
    (args.out / "ssl-global-code-references.json").write_text(
        json.dumps(ssl_reference_reports, indent=2) + "\n"
    )
    (args.out / "init-array-entries.json").write_text(
        json.dumps(init_entries, indent=2) + "\n"
    )
    (args.out / "ssl-global-store-contexts.json").write_text(
        json.dumps(ssl_store_contexts, indent=2) + "\n"
    )
    with (args.out / "ssl-global-code-references.tsv").open("w") as out:
        out.write("global\tpc\tfunction\tfunction_address\taccesses\tinstruction_window\n")
        for report_item in ssl_reference_reports:
            for ref in report_item["code_references"]:
                out.write("\t".join([
                    report_item["address"], ref["pc"], str(ref["function"]),
                    str(ref["function_address"]),
                    json.dumps(ref["accesses"], separators=(",", ":")),
                    ref["instruction_window"],
                ]) + "\n")
    print(json.dumps({
        "sha256": report["sha256"], "task_vtables_found": report["task_vtables_found"],
        "task_vtables_expected": report["task_vtables_expected"], "missing_vtables": missing,
        "policy_methods_found": len(direct_methods),
        "ssl_context_data_symbols": len(report["ssl_context_data_symbols"]),
        "ssl_global_code_references": sum(len(x["code_references"]) for x in ssl_reference_reports),
        "ssl_global_store_contexts": len(ssl_store_contexts),
        "init_array_entries": len(init_entries),
        "output": str(args.out / "task-vtable-report.json"),
    }, indent=2))
    if missing:
        fail("one or more required task vtable symbols were not found; preserve partial report")

if __name__ == "__main__":
    main()
