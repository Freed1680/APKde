#!/usr/bin/env python3
"""Extract V2 engine functions that read the JNI refresh-rate globals."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

HEADER = re.compile(r"^/\* (?:[A-Za-z0-9_]+:)?([0-9a-fA-F]{8}) (.+) \*/$")
GLOBAL_TARGETS = {
    "e161": ("DAT_0405fab8", "DAT_0405fe28", "DAT_0405fe30", "DAT_0405fe38", "DAT_04147358", "PTR_FUN_03290360"),
    "e173": ("DAT_0408f1b8", "DAT_0408f528", "DAT_0408f530", "DAT_0408f538", "DAT_0417c818", "PTR_FUN_032b24b8"),
}
CALL_TARGETS = {
    "e161": ("FUN_019c5558", "FUN_02094b70"),
    "e173": ("FUN_019e0bd0", "FUN_020b179c"),
}
EXACT_FUNCTION_ADDRESSES = {
    "e161": {"007e8a98", "019c1784", "019c1898"},
    "e173": {"007eecb8", "019dcdfc", "019dcf10"},
}
VTABLE_BASES = {"e161": 0x03290360, "e173": 0x032B24B8}
VTABLE_SLOT_COUNT = 12
CONTEXT_LINES = 45
FULL_FUNCTION_LIMIT = 120_000


def iter_functions(path: Path):
    """Yield (header, lines) for each Ghidra function block, streaming the file."""
    header = None
    body: list[str] = []
    with path.open("r", encoding="utf-8", errors="replace") as src:
        for line in src:
            clean = line.rstrip("\r\n")
            if HEADER.match(clean):
                if header is not None:
                    yield header, body
                header = clean
                body = [line]
            elif header is not None:
                body.append(line)
    if header is not None:
        yield header, body


def _excerpt(lines: list[str], hits: list[int]) -> list[str]:
    windows = []
    for hit in hits:
        start = max(0, hit - CONTEXT_LINES)
        end = min(len(lines), hit + CONTEXT_LINES + 1)
        if windows and start <= windows[-1][1]:
            windows[-1] = (windows[-1][0], max(windows[-1][1], end))
        else:
            windows.append((start, end))
    result = []
    for start, end in windows:
        result.append(f"/* excerpt: source lines {start + 1}-{end} */\n")
        result.extend(lines[start:end])
        result.append("\n")
    return result


def extract_engine(engine: str, source: Path, out_dir: Path) -> list[tuple[str, str, str, int, str]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    globals_ = GLOBAL_TARGETS[engine]
    call_targets = CALL_TARGETS[engine]
    vtable_symbols = tuple(
        f"{prefix}_{VTABLE_BASES[engine] + slot * 8:08x}"
        for slot in range(VTABLE_SLOT_COUNT)
        for prefix in ("PTR_FUN", "DAT")
    )
    symbol_targets = globals_ + vtable_symbols
    destination = out_dir / f"{engine}-refresh-rate-consumers.txt"
    rows = []
    with destination.open("w", encoding="utf-8") as out:
        out.write(f"/* V2 {engine}: pseudocode functions referencing refresh-rate globals or their consumers. */\n\n")
        for header, lines in iter_functions(source):
            header_match = HEADER.match(header)
            assert header_match is not None
            address, name = header_match.groups()
            global_hits = [
                i for i, line in enumerate(lines)
                if any(symbol in line for symbol in symbol_targets)
            ]
            call_hits = [] if any(target in name for target in call_targets) else [
                i for i, line in enumerate(lines)
                if any(target in line for target in call_targets)
            ]
            address_hit = address.lower() in EXACT_FUNCTION_ADDRESSES[engine]
            hit_lines = sorted(set(global_hits + call_hits + ([0] if address_hit else [])))
            if not hit_lines:
                continue
            found = sorted({symbol for line in lines for symbol in symbol_targets if symbol in line})
            if not any(target in name for target in call_targets):
                found += sorted({target for line in lines for target in call_targets if target in line})
            if address_hit:
                found.append("EXACT_ADDRESS")
            found = sorted(set(found))
            body_chars = sum(len(line) for line in lines)
            mode = "full" if body_chars <= FULL_FUNCTION_LIMIT else "context excerpts"
            rows.append((address.lower(), name, ",".join(found), len(hit_lines), mode))
            out.write(header + "\n")
            if mode == "full":
                out.writelines(lines)
            else:
                out.writelines(_excerpt(lines, hit_lines))
            out.write("\n\n")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path, help="Unpacked CleanSourceProject artifact")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    summary = [
        "# V2 refresh-rate global consumers",
        "",
        "Static Ghidra pseudocode extraction only; reference matches do not prove runtime reachability or frame-pacing impact.",
        "",
    ]
    for engine in ("e161", "e173"):
        candidates = [
            path for path in args.root.rglob(f"{engine}.bin/functions-and-pseudocode.c")
            if "launcherV2" in path.parts
        ]
        if len(candidates) != 1:
            parser.error(f"expected exactly one launcherV2 {engine} pseudocode file, found {len(candidates)}")
        rows = extract_engine(engine, candidates[0], args.out)
        summary += [f"## {engine}", "", f"Matching functions: {len(rows)}", ""]
        if rows:
            summary += [
                "| ELF address | Function | Matched globals/calls | Matching lines | Export |",
                "|---|---|---|---:|---|",
            ]
            summary += [
                f"| 0x{addr} | {name.replace('|', '/')} | {symbols} | {hits} | {mode} |"
                for addr, name, symbols, hits, mode in rows
            ]
        else:
            summary.append("No functions referenced the selected globals.")
        summary.append("")
        print(f"{engine}: {len(rows)} function(s) reference refresh-rate data, scheduler calls or update object")

    (args.out / "refresh-rate-consumer-index.md").write_text(
        "\n".join(summary) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
