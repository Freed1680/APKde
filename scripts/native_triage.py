#!/usr/bin/env python3
"""Read-only triage of Ghidra function-index.tsv files (engine payloads).

Usage: native_triage.py <root-dir> [--out FILE] [--match SUBSTR]

Walks <root-dir> for function-index.tsv files whose path contains --match
(default "/engine/"), and prints Markdown: status totals, address-region
coverage, class families, biggest still-deferred groups and JNI-looking names.
Pure stdlib. Does not run Ghidra and does not modify anything.
"""
import argparse
import csv
import os
import re
import sys
from collections import Counter, defaultdict

BUCKET_SHIFT = 21  # 2 MiB address buckets
FAMILY_RE = re.compile(r'^(?:[a-z]+|C(?=[A-Z]))')
SPECIAL = ('Global', '<EXTERNAL>', '')


def strip_templates(s):
    out, depth = [], 0
    for ch in s:
        if ch == '<':
            depth += 1
        elif ch == '>':
            if depth:
                depth -= 1
        elif depth == 0:
            out.append(ch)
    return ''.join(out)


def group_key(q):
    if q in SPECIAL:
        return q or 'Global'
    parts = [p for p in strip_templates(q).split('::') if p]
    return '::'.join(parts[:2]) if parts else q


def family_key(q):
    if q in SPECIAL:
        return q or 'Global'
    first = strip_templates(q).split('::')[0]
    m = FAMILY_RE.match(first)
    return m.group(0) if m else 'other'


def human(n):
    for unit in ('B', 'KiB', 'MiB', 'GiB'):
        if n < 1024 or unit == 'GiB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.1f} {unit}'
        n /= 1024.0


def load(path):
    rows = []
    with open(path, newline='', encoding='utf-8', errors='replace') as f:
        rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        header = next(rd, None)
        if not header:
            return rows
        idx = {name: i for i, name in enumerate(header)}
        def col(r, name, pos):
            i = idx.get(name, pos)
            return r[i] if i < len(r) else ''
        for r in rd:
            if not r:
                continue
            try:
                entry = int(col(r, 'entry', 0), 16)
            except ValueError:
                continue
            try:
                size = int(col(r, 'body_addresses', 3))
            except ValueError:
                size = 0
            rows.append((entry, col(r, 'name', 1), col(r, 'qualified_name', 2),
                         size, col(r, 'decompile_status', 4)))
    return rows


def table(headers, data):
    out = ['| ' + ' | '.join(headers) + ' |',
           '|' + '|'.join('---' for _ in headers) + '|']
    for row in data:
        out.append('| ' + ' | '.join(str(c) for c in row) + ' |')
    return out


def summarize(label, rows):
    out = [f'## {label}', '']
    total_bytes = sum(r[3] for r in rows)
    st = Counter(r[4] for r in rows)
    code = [r for r in rows if r[2] != '<EXTERNAL>']
    named = [r for r in code if not r[1].startswith('FUN_')]
    out.append(f'- functions: {len(rows)} (external stubs: {len(rows) - len(code)}), code bytes: {human(total_bytes)}')
    out.append('- status: ' + ', '.join(f'{k}={v}' for k, v in st.most_common()))
    if code:
        out.append(f'- named (not FUN_): {len(named)} of {len(code)} ({100.0 * len(named) / len(code):.0f}%)')
    out.append('')

    # address regions
    b = defaultdict(lambda: [0, 0, 0, 0, 0])  # n, ok, deferred, named, bytes
    for entry, name, q, size, status in code:
        x = b[entry >> BUCKET_SHIFT]
        x[0] += 1
        x[1] += status == 'ok'
        x[2] += status.startswith('deferred')
        x[3] += not name.startswith('FUN_')
        x[4] += size
    out += ['### Address regions (2 MiB)', '']
    data = []
    for k in sorted(b):
        n, ok, de, nm, by = b[k]
        data.append((f'0x{k << BUCKET_SHIFT:08x}', n, ok, de, nm, human(by)))
    out += table(['from', 'funcs', 'ok', 'deferred', 'named', 'bytes'], data) + ['']

    # families
    fam = defaultdict(lambda: [0, 0, 0, 0, 0])  # n, ok, deferred, bytes, deferred bytes
    grp = defaultdict(lambda: [0, 0, 0, 0, 0])
    for entry, name, q, size, status in code:
        for d, key in ((fam, family_key(q)), (grp, group_key(q))):
            x = d[key]
            x[0] += 1
            x[1] += status == 'ok'
            if status.startswith('deferred'):
                x[2] += 1
                x[4] += size
            x[3] += size
    out += ['### Families by total bytes (top 40)', '']
    data = [(k, v[0], v[1], v[2], human(v[3]), human(v[4]))
            for k, v in sorted(fam.items(), key=lambda kv: -kv[1][3])[:40]]
    out += table(['family', 'funcs', 'ok', 'deferred', 'bytes', 'deferred bytes'], data) + ['']
    out += ['### Class groups by deferred bytes (top 60)', '']
    data = [(k[:70], v[0], v[1], v[2], human(v[3]), human(v[4]))
            for k, v in sorted(grp.items(), key=lambda kv: -kv[1][4])[:60]]
    out += table(['group', 'funcs', 'ok', 'deferred', 'bytes', 'deferred bytes'], data) + ['']

    # JNI-looking names
    jni = [r for r in rows if r[1].startswith(('Java_', 'JNI_On')) or 'RegisterNatives' in r[1]]
    out += [f'### JNI-looking names ({len(jni)})', '']
    out += table(['entry', 'name', 'status'], [(f'0x{r[0]:08x}', r[1][:80], r[4]) for r in jni[:50]]) + ['']
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root')
    ap.add_argument('--out')
    ap.add_argument('--match', default='/engine/')
    a = ap.parse_args()
    files = []
    for d, _, fs in os.walk(a.root):
        if 'function-index.tsv' in fs:
            p = os.path.join(d, 'function-index.tsv')
            if a.match in p.replace(os.sep, '/'):
                files.append(p)
    files.sort()
    out = ['# Native triage (function-index.tsv)', '',
           'Generated read-only from an existing AnalysisReport. Names come from symbols; '
           'nothing here is original source.', '']
    if not files:
        out.append(f'No function-index.tsv matching "{a.match}" under {a.root}.')
    for p in files:
        m = re.search(r'engine/([^/]+)/function-index\.tsv$', p.replace(os.sep, '/'))
        label = m.group(1) if m else os.path.relpath(p, a.root)
        out += summarize(label, load(p))
    text = '\n'.join(out) + '\n'
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0 if files else 1


if __name__ == '__main__':
    sys.exit(main())
