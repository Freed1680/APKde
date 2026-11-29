"""Uniform, defensive access to the inputs the analyzer accepts:

  * an APK / ZIP / JAR file (including a ZIP that only holds already-extracted classes*.dex),
  * a single raw .dex file,
  * a directory (an extracted APK or extracted ZIP).

Nothing here modifies the input.  Names are kept exactly as stored (so a hostile name such as
"../x" is *reported*, never extracted)."""
import os
import posixpath
import re
import zipfile

from . import util
from .util import log


class PackageError(Exception):
    """The input cannot be used at all (missing, not a ZIP, ...)."""


def unsafe_name(name: str):
    """Return a reason string if a ZIP entry name could escape an extraction directory, else None."""
    if "\x00" in name:
        return "NUL byte in name"
    if name.startswith("/") or name.startswith("\\"):
        return "absolute path"
    if re.match(r"^[A-Za-z]:", name):
        return "drive letter"
    parts = re.split(r"[\\/]", name)
    if ".." in parts:
        return "'..' path component (path traversal)"
    if "\\" in name:
        return "backslash in name"
    return None


class Package:
    def __init__(self, path):
        self.path = path
        self.label = os.path.basename(path.rstrip("/\\")) or path
        self.kind = None            # 'apk' | 'zip' | 'dex' | 'dir'
        self.issues = []            # list of {"level","code","message","entry"}
        self._zf = None
        self._infos = {}            # name -> [ZipInfo, ...]   (more than one = duplicate entry)
        self._dir_root = None
        self._raw = None            # raw .dex bytes
        self._sizes = {}
        self._hash = {}
        self._bytes_read = 0
        self._open()

    # ------------------------------------------------------------------ open
    def issue(self, level, code, message, entry=None):
        self.issues.append({"level": level, "code": code, "message": message, "entry": entry})
        (log.warning if level in ("warning", "error") else log.info)("%s: %s%s", self.label, message,
                                                                    f" [{entry}]" if entry else "")

    def _open(self):
        p = self.path
        if os.path.isdir(p):
            self.kind = "dir"
            self._dir_root = os.path.abspath(p)
            n = 0
            for root, dirs, files in os.walk(self._dir_root):
                for fn in files:
                    full = os.path.join(root, fn)
                    if os.path.islink(full):
                        self.issue("warning", "symlink", "symbolic link skipped", os.path.relpath(full, self._dir_root))
                        continue
                    rel = os.path.relpath(full, self._dir_root).replace(os.sep, "/")
                    self._sizes[rel] = os.path.getsize(full)
                    n += 1
                    if n > util.MAX_ENTRIES:
                        raise PackageError(f"{p}: more than {util.MAX_ENTRIES} files")
            return
        if not os.path.isfile(p):
            raise PackageError(f"{p}: file not found")
        with open(p, "rb") as f:
            head = f.read(8)
        if head[:4] == b"dex\n":
            self.kind = "dex"
            with open(p, "rb") as f:
                self._raw = f.read(util.MAX_ENTRY_BYTES + 1)
            if len(self._raw) > util.MAX_ENTRY_BYTES:
                raise PackageError(f"{p}: DEX larger than the {util.MAX_ENTRY_BYTES} byte limit")
            self._sizes["classes.dex"] = len(self._raw)
            return
        if not zipfile.is_zipfile(p):
            raise PackageError(f"{p}: not a ZIP/APK/DEX file (corrupt or wrong type)")
        try:
            self._zf = zipfile.ZipFile(p)
            infos = self._zf.infolist()
        except (zipfile.BadZipFile, OSError, NotImplementedError) as e:
            raise PackageError(f"{p}: cannot read ZIP directory: {e}")
        if len(infos) > util.MAX_ENTRIES:
            raise PackageError(f"{p}: {len(infos)} entries exceeds the limit of {util.MAX_ENTRIES}")
        for info in infos:
            if info.filename.endswith("/"):
                continue                      # directory entry
            self._infos.setdefault(info.filename, []).append(info)
        for name, lst in self._infos.items():
            self._sizes[name] = lst[0].file_size
            why = unsafe_name(name)
            if why:
                self.issue("warning", "unsafe-name", f"unsafe entry name ({why}); never extracted", name)
            if len(lst) > 1:
                self.issue("warning", "duplicate-entry",
                           f"{len(lst)} entries share this name; the first one is used for analysis", name)
            if lst[0].file_size > util.MAX_ENTRY_BYTES:
                self.issue("warning", "too-large", f"entry is {lst[0].file_size} bytes (limit {util.MAX_ENTRY_BYTES}); not read", name)
        names = set(self._infos)
        self.kind = "apk" if "AndroidManifest.xml" in names else "zip"
        if self.kind == "zip" and not any(n.lower().endswith(".dex") for n in names):
            self.issue("warning", "not-an-apk", "ZIP has neither AndroidManifest.xml nor any .dex file")

    # ------------------------------------------------------------------ access
    def names(self):
        return sorted(self._sizes)

    def has(self, name):
        return name in self._sizes

    def size(self, name):
        return self._sizes.get(name)

    def duplicates(self):
        return {n: len(l) for n, l in self._infos.items() if len(l) > 1}

    def read(self, name, index=0):
        """Bytes of an entry, or None if it cannot be read (the reason is recorded as an issue)."""
        if name not in self._sizes:
            return None
        if self._sizes[name] > util.MAX_ENTRY_BYTES:
            return None
        if self._bytes_read + self._sizes[name] > util.MAX_TOTAL_BYTES:
            raise PackageError(f"{self.label}: total bytes read exceeded the limit of {util.MAX_TOTAL_BYTES}")
        try:
            if self.kind == "dex":
                data = self._raw
            elif self.kind == "dir":
                with open(os.path.join(self._dir_root, *name.split("/")), "rb") as f:
                    data = f.read()
            else:
                data = self._zf.read(self._infos[name][index])
        except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, EOFError, ValueError) as e:
            self.issue("error", "entry-unreadable", f"cannot read entry: {e}", name)
            return None
        self._bytes_read += len(data)
        return data

    def sha256(self, name):
        if name not in self._hash:
            data = self.read(name)
            self._hash[name] = util.sha256(data) if data is not None else None
        return self._hash[name]

    def dex_names(self):
        """classes.dex, classes2.dex, ... at the root first (numeric order), then any other *.dex."""
        root = [n for n in self.names() if re.fullmatch(r"classes\d*\.dex", n)]

        def key(n):
            m = re.fullmatch(r"classes(\d*)\.dex", n)
            return int(m.group(1) or 1)
        root.sort(key=key)
        other = [n for n in self.names() if n.lower().endswith(".dex") and n not in root]
        return root + other

    def lib_names(self):
        return [n for n in self.names() if re.match(r"lib/[^/]+/[^/]+\.so$", n)]

    def extract(self, dest, only=None):
        """Extract (safe names only) into `dest`.  Returns the list of extracted names."""
        done = []
        total = 0
        os.makedirs(dest, exist_ok=True)
        root = os.path.realpath(dest)
        for name in self.names():
            if only and not only(name):
                continue
            if unsafe_name(name):
                continue
            target = os.path.realpath(os.path.join(root, *name.split("/")))
            if not (target == root or target.startswith(root + os.sep)):
                self.issue("warning", "unsafe-name", "resolved outside the destination; skipped", name)
                continue
            data = self.read(name)
            if data is None:
                continue
            total += len(data)
            if total > util.MAX_TOTAL_BYTES:
                raise PackageError("extraction exceeded the total byte limit")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(data)
            done.append(name)
        return done

    def close(self):
        if self._zf:
            self._zf.close()
            self._zf = None


def open_package(path):
    return Package(path)


def category(name):
    """Coarse category of an entry name, used in reports."""
    if name == "AndroidManifest.xml":
        return "manifest"
    if re.fullmatch(r"classes\d*\.dex", name):
        return "dex"
    if name.lower().endswith(".dex"):
        return "dex-other"
    if name.startswith("lib/"):
        return "native"
    if name.startswith("res/") or name == "resources.arsc":
        return "resources"
    if name.startswith("assets/"):
        return "assets"
    if name.startswith("META-INF/"):
        return "meta-inf"
    ext = posixpath.splitext(name)[1].lower()
    if ext in (".xml", ".json", ".properties", ".cfg", ".conf", ".ini", ".txt", ".yml", ".yaml", ".plist"):
        return "config"
    return "other"
