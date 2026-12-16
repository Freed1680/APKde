#!/usr/bin/env python3
"""Static compatibility check for CleanSpeedo.install's engine function-pointer hook."""
from __future__ import annotations

import argparse
import struct
from pathlib import Path


TARGETS = {
    # Derived from CleanSpeedo.install MOVZ/MOVK constants:
    # clean161: table 0x30d4b20, target 0x180941c
    # cleanmem: table 0x30f6c78, target 0x1824810
    "1.61": (0x30D4B20, 0x180941C),
    "1.73": (0x30F6C78, 0x1824810),
}
TABLE_BYTES = 0x140
TABLE_FIRST_ENTRY = 0x10
TABLE_END_ENTRY = 0x140
ENTRY_SIZE = 8
TARGET_WINDOW = 16


def parse_elf(data: bytes):
    if len(data) < 64 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("expected ELF64 little-endian engine payload")
    h = struct.unpack_from("<16sHHIQQQIHHHHHH", data, 0)
    if h[2] != 183:
        raise ValueError(f"expected AArch64 ELF machine 183, got {h[2]}")
    phoff, phentsize, phnum = h[5], h[9], h[10]
    loads = []
    for i in range(phnum):
        p = struct.unpack_from("<IIQQQQQQ", data, phoff + i * phentsize)
        p_type, flags, off, va, _pa, filesz, memsz, _align = p
        if p_type == 1:
            loads.append((flags, off, va, filesz, memsz))
    return loads


def locate(data: bytes, loads, rva: int, size: int):
    for flags, off, va, filesz, _memsz in loads:
        if va <= rva and rva + size <= va + filesz:
            file_off = off + rva - va
            return bool(flags & 1), bool(flags & 2), file_off, data[file_off : file_off + size]
    return False, False, None, None


def audit(path: Path, table_rva: int, target_rva: int):
    data = path.read_bytes()
    loads = parse_elf(data)
    table_exec, table_write, table_fileoff, table_bytes = locate(data, loads, table_rva, TABLE_BYTES)
    target_exec, _target_write, target_fileoff, target_bytes = locate(data, loads, target_rva, TARGET_WINDOW)
    if table_bytes is None:
        raise ValueError(f"{path}: hook pointer table is not file-backed at {table_rva:#x}")
    if target_bytes is None:
        raise ValueError(f"{path}: hook target is not file-backed at {target_rva:#x}")
    entries = []
    for delta in range(TABLE_FIRST_ENTRY, TABLE_END_ENTRY, ENTRY_SIZE):
        value = struct.unpack_from("<Q", table_bytes, delta)[0]
        if value:
            entries.append((delta, value))
    hits = [(delta, value) for delta, value in entries if value == target_rva]
    return {
        "table_exec": table_exec,
        "table_write": table_write,
        "table_fileoff": table_fileoff,
        "table_bytes": table_bytes,
        "target_exec": target_exec,
        "target_fileoff": target_fileoff,
        "target_bytes": target_bytes,
        "entries": entries,
        "hits": hits,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--legacy-engine", required=True, type=Path)
    parser.add_argument("--hotfix-engine", required=True, type=Path)
    parser.add_argument("--engine-version", required=True, choices=tuple(TARGETS))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    table_rva, target_rva = TARGETS[args.engine_version]
    old = audit(args.legacy_engine, table_rva, target_rva)
    new = audit(args.hotfix_engine, table_rva, target_rva)

    table_equal = old["table_bytes"] == new["table_bytes"]
    target_equal = old["target_bytes"] == new["target_bytes"]
    entries_equal = old["entries"] == new["entries"]
    hook_lookup_matches = (
        old["table_write"] and new["table_write"]
        and old["target_exec"] and new["target_exec"]
        and len(old["hits"]) == 1 and len(new["hits"]) == 1
        and old["hits"][0][0] == new["hits"][0][0]
        and table_equal and target_equal and entries_equal
    )

    lines = [
        f"CleanSpeedo.install hook audit — Engine {args.engine_version}",
        f"Pointer table RVA: 0x{table_rva:x}; target function RVA: 0x{target_rva:x}",
        f"Legacy table: fileoff={old['table_fileoff']:#x}, writable={old['table_write']}, {len(old['entries'])} nonzero entries",
        f"HOTFIX table: fileoff={new['table_fileoff']:#x}, writable={new['table_write']}, {len(new['entries'])} nonzero entries",
        f"Target slot match (legacy/HOTFIX): {old['hits']} / {new['hits']}",
        f"Pointer table bytes identical: {table_equal}",
        f"Parsed pointer list identical: {entries_equal}",
        f"Hook target 16-byte code windows identical: {target_equal}",
        f"Hook target in executable segment (legacy/HOTFIX): {old['target_exec']} / {new['target_exec']}",
        f"Static hook lookup preconditions match: {hook_lookup_matches}",
        "Limits: validates the on-disk writable table, target RVA and target code window; does not execute the hook or prove Android runtime relocation/mprotect success.",
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if hook_lookup_matches else 1


if __name__ == "__main__":
    raise SystemExit(main())
