"""Small shared helpers (stdlib only)."""
import hashlib
import json
import logging
import os

log = logging.getLogger("apkanalyzer")

# Resource limits (override with the same-named environment variables).
MAX_ENTRY_BYTES = int(os.environ.get("APKA_MAX_ENTRY_BYTES", 512 * 1024 * 1024))   # one file inside an APK
MAX_TOTAL_BYTES = int(os.environ.get("APKA_MAX_TOTAL_BYTES", 4 * 1024 * 1024 * 1024))  # all extracted bytes
MAX_ENTRIES = int(os.environ.get("APKA_MAX_ENTRIES", 200000))
MAX_LIST = int(os.environ.get("APKA_MAX_LIST", 50000))   # cap for long lists in reports (the count is always exact)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path, chunk=1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def cap(items, limit=None):
    """Return (list cut to `limit`, truncated?)."""
    limit = MAX_LIST if limit is None else limit
    items = list(items)
    return (items[:limit], len(items) > limit)


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, sort_keys=False)
        f.write("\n")


def write_lines(path, lines, header=None):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if header:
            for h in header:
                f.write("# " + h + "\n")
        for line in lines:
            f.write(line + "\n")


def read_list_file(path):
    """Read a keep-style text file: one entry per line, '#' comments and blanks ignored."""
    out = []
    if not path or not os.path.isfile(path):
        return out
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if line:
                out.append(line)
    return out


def setup_logging(verbose=False, logfile=None):
    handlers = [logging.StreamHandler()]
    if logfile:
        os.makedirs(os.path.dirname(os.path.abspath(logfile)), exist_ok=True)
        handlers.append(logging.FileHandler(logfile, encoding="utf-8"))
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(levelname)s %(message)s", handlers=handlers, force=True)
