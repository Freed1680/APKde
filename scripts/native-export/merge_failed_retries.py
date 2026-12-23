#!/usr/bin/env python3
import csv
import glob
import os
import sys
from collections import Counter
from pathlib import Path

if len(sys.argv) != 3:
    raise SystemExit("usage: merge_failed_retries.py <shards_dir> <out_dir>")

shards = Path(sys.argv[1])
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
rows = []
pseudocode = []
summaries = []
for path in sorted(shards.glob("retry-shard-*.tsv")):
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        rows.extend(reader)
for path in sorted(shards.glob("retry-shard-*.c")):
    text = path.read_text(encoding="utf-8", errors="replace")
    if text.strip():
        pseudocode.append(text)
for path in sorted(shards.glob("retry-shard-*.done")):
    summaries.append(path.read_text(encoding="utf-8").strip())

with (out / "retry-index.tsv").open("w", encoding="utf-8", newline="") as handle:
    fields = ["entry","namespace","name","original_body_addresses","original_prototype","retry_status","retry_prototype","error_message"]
    writer = csv.DictWriter(handle, fieldnames=fields, delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)

(out / "retry-pseudocode.c").write_text("\n".join(pseudocode), encoding="utf-8")
counts = Counter(row["retry_status"] for row in rows)
attempted = sum(int(part.split("=",1)[1]) for line in summaries for part in line.split() if part.startswith("attempted="))
selected = sum(int(part.split("=",1)[1]) for line in summaries for part in line.split() if part.startswith("selected="))
recovered = counts.get("recovered",0)
failed_again = counts.get("failed_again",0) + counts.get("retry_exception",0)
missing = counts.get("missing_function",0)
lines = [
    "payload=e173.bin",
    f"retry_rows={len(rows)}",
    f"selected={selected}",
    f"attempted={attempted}",
    f"recovered={recovered}",
    f"failed_again={failed_again}",
    f"missing_function={missing}",
    f"retry_timeout_seconds={os.environ.get('RETRY_TIMEOUT_SECONDS','240')}",
    f"pseudocode_characters={sum(len(s) for s in pseudocode)}",
    "",
    "status_counts:"
] + [f"{key}={value}" for key,value in sorted(counts.items())] + ["", "shard_summaries:"] + summaries
(out / "retry-summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
if selected != 30 or attempted + missing != 30:
    raise SystemExit(f"Unexpected retry coverage: selected={selected} attempted={attempted} missing={missing}")
