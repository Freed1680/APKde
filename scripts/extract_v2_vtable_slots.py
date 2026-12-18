#!/usr/bin/env python3
"""Resolve V2 engine vtable slots to ELF virtual addresses and relocation addends."""

from __future__ import annotations

import argparse
import struct
from dataclasses import dataclass
from pathlib import Path

PT_LOAD = 1
PF_X = 1
SHT_RELA = 4
R_AARCH64_RELATIVE = 1027

VTABLES = {
    "e161": 0x03290360,
    "e173": 0x032B24B8,
}
SLOT_COUNT = 12
TARGET_SLOT = 8  # byte offset +0x40


@dataclass(frozen=True)
class Segment:
    offset: int
    vaddr: int
    filesz: int
    memsz: int
    flags: int


@dataclass(frozen=True)
class Relocation:
    offset: int
    kind: int
    symbol_index: int
    addend: int


class ELF64:
    def __init__(self, path: Path):
        self.path = path
        self.data = path.read_bytes()
        if len(self.data) < 64 or self.data[:4] != b"\x7fELF":
            raise ValueError(f"{path} is not an ELF file")
        if self.data[4] != 2:
            raise ValueError(f"{path} is not ELF64")
        if self.data[5] != 1:
            raise ValueError(f"{path} is not little-endian ELF")
        self.phoff = struct.unpack_from("<Q", self.data, 32)[0]
        self.shoff = struct.unpack_from("<Q", self.data, 40)[0]
        self.phentsize, self.phnum = struct.unpack_from("<HH", self.data, 54)
        self.shentsize, self.shnum = struct.unpack_from("<HH", self.data, 58)
        if self.phentsize < 56 or self.phoff + self.phentsize * self.phnum > len(self.data):
            raise ValueError(f"{path} has an invalid ELF64 program-header table")
        self.segments: list[Segment] = []
        for i in range(self.phnum):
            at = self.phoff + i * self.phentsize
            p_type, flags = struct.unpack_from("<II", self.data, at)
            offset, vaddr, _paddr, filesz, memsz = struct.unpack_from("<QQQQQ", self.data, at + 8)
            if p_type == PT_LOAD:
                self.segments.append(Segment(offset, vaddr, filesz, memsz, flags))
        self.relocations: dict[int, Relocation] = {}
        self._read_relocations()

    def virtual_to_offset(self, address: int, size: int = 1) -> int:
        for segment in self.segments:
            if segment.vaddr <= address and address + size <= segment.vaddr + segment.filesz:
                return segment.offset + address - segment.vaddr
        raise ValueError(f"VA 0x{address:x} (+0x{size:x}) is not file-backed by a PT_LOAD segment")

    def is_executable(self, address: int) -> bool:
        return any(
            segment.flags & PF_X
            and segment.vaddr <= address < segment.vaddr + segment.memsz
            for segment in self.segments
        )

    def _read_relocations(self) -> None:
        if self.shnum == 0:
            return
        if self.shentsize < 64 or self.shoff + self.shentsize * self.shnum > len(self.data):
            raise ValueError(f"{self.path} has an invalid ELF64 section-header table")
        for i in range(self.shnum):
            at = self.shoff + i * self.shentsize
            sh_type = struct.unpack_from("<I", self.data, at + 4)[0]
            sh_offset = struct.unpack_from("<Q", self.data, at + 24)[0]
            sh_size = struct.unpack_from("<Q", self.data, at + 32)[0]
            sh_entsize = struct.unpack_from("<Q", self.data, at + 56)[0]
            if sh_type != SHT_RELA:
                continue
            entry_size = sh_entsize or 24
            if entry_size < 24 or sh_offset + sh_size > len(self.data) or sh_size % entry_size:
                continue
            for pos in range(sh_offset, sh_offset + sh_size, entry_size):
                r_offset, r_info, r_addend = struct.unpack_from("<QQq", self.data, pos)
                self.relocations[r_offset] = Relocation(
                    r_offset,
                    r_info & 0xFFFFFFFF,
                    r_info >> 32,
                    r_addend,
                )

    def vtable_slots(self, vtable_va: int, count: int = SLOT_COUNT):
        start = self.virtual_to_offset(vtable_va, count * 8)
        for slot in range(count):
            slot_va = vtable_va + slot * 8
            raw = struct.unpack_from("<Q", self.data, start + slot * 8)[0]
            relocation = self.relocations.get(slot_va)
            candidate = raw
            if relocation and relocation.kind == R_AARCH64_RELATIVE:
                candidate = relocation.addend
            yield slot, slot_va, raw, relocation, candidate, self.is_executable(candidate)


def locate_engine(root: Path, engine: str) -> Path:
    matches = [
        path for path in root.rglob(f"{engine}.bin")
        if path.is_file() and "launcherV2" in path.parts
    ]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one launcherV2 {engine}.bin, found {len(matches)}")
    return matches[0]


def extract(root: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    report = [
        "# V2 engine refresh-rate update-object vtable slots",
        "",
        "The +0x40 virtual slot is slot 8 (zero-based). Raw values and RELA addends are reported separately.",
        "An executable-range match is a static address resolution only; runtime dispatch is not demonstrated by this file alone.",
        "",
    ]
    for engine, vtable_va in VTABLES.items():
        elf_path = locate_engine(root, engine)
        elf = ELF64(elf_path)
        report += [
            f"## {engine}",
            "",
            f"- ELF: {elf_path}",
            f"- Vtable VA: 0x{vtable_va:08x}",
            f"- Target virtual slot: +0x40 (slot {TARGET_SLOT})",
            "",
            "| Slot | Slot VA | Raw qword | Relocation | Candidate target | Executable PT_LOAD? |",
            "|---:|---:|---:|---|---:|---|",
        ]
        lines = [
            f"V2 {engine}: vtable=0x{vtable_va:08x}, target-slot=8 (+0x40)",
            f"ELF={elf_path}",
        ]
        for slot, slot_va, raw, reloc, candidate, executable in elf.vtable_slots(vtable_va):
            if reloc:
                relocation_text = f"type={reloc.kind}, sym={reloc.symbol_index}, addend=0x{reloc.addend & 0xFFFFFFFFFFFFFFFF:016x}"
            else:
                relocation_text = "none"
            status = "yes" if executable else "no"
            report.append(
                f"| {slot} | 0x{slot_va:08x} | 0x{raw:016x} | {relocation_text} | 0x{candidate:016x} | {status} |"
            )
            lines.append(
                f"slot={slot:02d} slot_va=0x{slot_va:08x} raw=0x{raw:016x} "
                f"reloc={relocation_text} candidate=0x{candidate:016x} executable={status}"
            )
        report.append("")
        (out / f"{engine}-vtable-slots.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "vtable-slot-index.md").write_text("\n".join(report) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path, help="Unpacked launcherV2 CleanSourceProject")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    extract(args.root, args.out)
    print("Resolved V2 update-object vtable slots for e161 and e173")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
