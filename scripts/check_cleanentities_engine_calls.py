#!/usr/bin/env python3
"""Compare CleanEntities engine-call target windows across legacy and HOTFIX ELF payloads.

This is a conservative static ABI probe. It only recognizes AArch64 calls whose
target is formed from the engine module base stored at [x27, #16], then a
constant offset loaded with MOVZ/MOVK into a register and added to x8.
It does not claim to discover every indirect call or data reference.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import struct
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CallTarget:
    callsite: int
    rva: int


def parse_symbol_address(text: str, symbol: str) -> int:
    pattern = re.compile(
        rf"^\s*([0-9a-f]+)\s+<{re.escape(symbol)}@@Base>:\s*$",
        re.MULTILINE,
    )
    match = pattern.search(text)
    if not match:
        raise ValueError(f"missing symbol in disassembly: {symbol}")
    return int(match.group(1), 16)


def parse_symbol_size(text: str, symbol: str) -> int:
    for line in text.splitlines():
        if symbol not in line:
            continue
        match = re.search(
            rf"\s[0-9a-f]+:\s+[0-9a-f]+\s+(\d+)\s+FUNC\s+GLOBAL\s+DEFAULT\s+\d+\s+{re.escape(symbol)}(?:\s|$)",
            line,
        )
        if match:
            return int(match.group(1))
    raise ValueError(f"missing dynamic-symbol size: {symbol}")


def parse_calls(disassembly: str, dynsym: str) -> list[CallTarget]:
    answer = "Java_com_thegwchr_fuzzy_CleanEntities_answer"
    packs = "Java_com_thegwchr_fuzzy_CleanPacks_armNative"
    start = parse_symbol_address(disassembly, answer) + parse_symbol_size(dynsym, answer)
    end = parse_symbol_address(disassembly, packs)
    if start >= end:
        raise ValueError(f"bad CleanEntities worker range: {start:#x}..{end:#x}")

    instructions: list[tuple[int, str, str]] = []
    for line in disassembly.splitlines():
        match = re.match(
            r"\s*([0-9a-f]+):\s+[0-9a-f]+\s+([a-zA-Z0-9_.]+)\s*(.*)$",
            line,
        )
        if match:
            address = int(match.group(1), 16)
            if start <= address < end:
                instructions.append((address, match.group(2), match.group(3).strip()))

    regs: dict[str, object] = {}
    targets: set[tuple[int, int]] = set()
    for address, mnemonic, operands in instructions:
        dest_match = re.match(r"([xw])(\d+),", operands)
        mov = re.match(
            r"w(\d+),\s*#(0x[0-9a-f]+|[0-9]+)(?:,\s*lsl\s+#(\d+))?",
            operands,
        )
        if dest_match and mnemonic not in ("movz", "movk") and dest_match.group(2) != "8":
            regs.pop("x" + dest_match.group(2), None)

        if mnemonic in ("movz", "movk") and mov:
            reg = "x" + mov.group(1)
            immediate = int(mov.group(2), 0)
            shift = int(mov.group(3) or "0")
            if mnemonic == "movz":
                regs[reg] = immediate << shift
            else:
                regs[reg] = (int(regs.get(reg, 0)) & ~(0xFFFF << shift)) | (immediate << shift)
            continue

        if mnemonic == "ldr" and re.match(r"x8,\s*\[x27,\s*#16\]", operands):
            regs["x8"] = ("ENGINE_BASE", 0)
            continue

        if mnemonic == "ldr" and re.match(r"x8,", operands):
            regs.pop("x8", None)
            continue

        if mnemonic == "add" and operands.startswith("x8,"):
            register_add = re.match(r"x8,\s*x8,\s*x(\d+)", operands)
            immediate_add = re.match(r"x8,\s*x8,\s*#(0x[0-9a-f]+|[0-9]+)", operands)
            state = regs.get("x8")
            if register_add and isinstance(state, tuple) and state[0] in ("ENGINE_BASE", "ENGINE"):
                offset = regs.get("x" + register_add.group(1))
                if isinstance(offset, int):
                    regs["x8"] = ("ENGINE", int(state[1]) + offset)
                else:
                    regs.pop("x8", None)
            elif immediate_add and isinstance(state, tuple) and state[0] == "ENGINE":
                regs["x8"] = ("ENGINE", int(state[1]) + int(immediate_add.group(1), 0))
            else:
                regs.pop("x8", None)
            continue

        if mnemonic == "sub" and operands.startswith("x8,"):
            immediate_sub = re.match(r"x8,\s*x8,\s*#(0x[0-9a-f]+|[0-9]+)", operands)
            state = regs.get("x8")
            if immediate_sub and isinstance(state, tuple) and state[0] == "ENGINE":
                regs["x8"] = ("ENGINE", int(state[1]) - int(immediate_sub.group(1), 0))
            else:
                regs.pop("x8", None)
            continue

        if mnemonic == "blr" and operands == "x8":
            state = regs.get("x8")
            if isinstance(state, tuple) and state[0] == "ENGINE":
                targets.add((address, int(state[1])))
            regs.pop("x8", None)
            continue

        if re.match(r"(?:x8|w8),", operands):
            regs.pop("x8", None)

    return [CallTarget(site, rva) for site, rva in sorted(targets)]


def parse_elf_segments(data: bytes):
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("expected ELF64 little-endian payload")
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", data, 0)
    if header[2] != 183:
        raise ValueError(f"expected AArch64 ELF machine 183, got {header[2]}")
    phoff, phentsize, phnum = header[5], header[9], header[10]
    segments = []
    for i in range(phnum):
        program = struct.unpack_from("<IIQQQQQQ", data, phoff + i * phentsize)
        p_type, flags, offset, vaddr, _paddr, filesz, memsz, _align = program
        if p_type == 1:
            segments.append((flags, offset, vaddr, filesz, memsz))
    if not segments:
        raise ValueError("ELF has no PT_LOAD segments")
    return segments


def read_window(data: bytes, segments, rva: int, size: int = 16):
    for flags, file_offset, vaddr, file_size, _mem_size in segments:
        if vaddr <= rva and rva + size <= vaddr + file_size:
            offset = file_offset + (rva - vaddr)
            return bool(flags & 1), offset, data[offset : offset + size]
    return False, None, None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--disassembly", required=True, type=Path)
    parser.add_argument("--dynsym", required=True, type=Path)
    parser.add_argument("--legacy-engine", required=True, type=Path)
    parser.add_argument("--hotfix-engine", required=True, type=Path)
    parser.add_argument("--engine-version", required=True, choices=("1.61", "1.73"))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    calls = parse_calls(
        args.disassembly.read_text(errors="replace"),
        args.dynsym.read_text(errors="replace"),
    )
    legacy = args.legacy_engine.read_bytes()
    hotfix = args.hotfix_engine.read_bytes()
    legacy_segments = parse_elf_segments(legacy)
    hotfix_segments = parse_elf_segments(hotfix)

    rows = []
    bad = []
    for call in calls:
        old_exec, old_off, old_bytes = read_window(legacy, legacy_segments, call.rva)
        new_exec, new_off, new_bytes = read_window(hotfix, hotfix_segments, call.rva)
        equal = old_bytes is not None and old_bytes == new_bytes
        row = (
            call.callsite,
            call.rva,
            old_exec,
            old_off,
            old_bytes,
            new_exec,
            new_off,
            new_bytes,
            equal,
        )
        rows.append(row)
        if not old_exec or not new_exec or not equal:
            bad.append(row)

    unique_targets = sorted({call.rva for call in calls})
    lines = [
        f"CleanEntities engine call-target audit — Engine {args.engine_version}",
        f"Unique engine call targets: {len(unique_targets)}; call sites: {len(calls)}",
        "Scope: code after the CleanEntities_answer JNI stub up to CleanPacks.armNative.",
        "Recognized pattern: x8 loaded from [x27,#16], adjusted by MOVZ/MOVK constant, then BLR x8.",
        "Window: first 16 bytes at each target. Byte equality is static evidence only, not runtime proof.",
        "",
        "callsite\trva\tlegacy_exec\tlegacy_fileoff\tlegacy_bytes\thotfix_exec\thotfix_fileoff\thotfix_bytes\texact_equal",
    ]
    for callsite, rva, old_exec, old_off, old_bytes, new_exec, new_off, new_bytes, equal in rows:
        lines.append(
            f"0x{callsite:x}\t0x{rva:x}\t{int(old_exec)}\t"
            f"{'-' if old_off is None else hex(old_off)}\t{old_bytes.hex() if old_bytes else '-'}\t"
            f"{int(new_exec)}\t{'-' if new_off is None else hex(new_off)}\t"
            f"{new_bytes.hex() if new_bytes else '-'}\t{int(equal)}"
        )
    lines += [
        "",
        f"Summary: {len(rows)-len(bad)}/{len(rows)} call sites point to executable, byte-identical 16-byte windows.",
        f"Unique targets with unmapped/non-executable/different windows: {len({row[1] for row in bad})}",
        "Limits: this parser only recognizes x27-relative engine function pointers materialized in x8. It does not cover data references, other register patterns, indirect callbacks, or runtime behavior.",
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:6]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
