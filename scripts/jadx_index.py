#!/usr/bin/env python3
"""Index an APK with jadx-headless-mcp (MCP over stdio) and write a class/method list for menu-candidate ranking.

Idea and tool names (load_apk, get_app_info, list_classes, get_class_summary) come from the rea project (MIT), see reference/rea/.
Read-only: the APK is only loaded and listed, never changed.

usage: jadx_index.py --jar JAR --apk APK --out OUT.json [--words a,b,c] [--max-classes N] [--heap-mb N]
exit: 0 ok | 1 failed (a report with the error is still written when possible)
"""
import argparse
import json
import queue
import subprocess
import sys
import threading
import time


class Mcp:
    """Smallest possible MCP stdio client: newline-delimited JSON-RPC."""

    def __init__(self, cmd, errfile):
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errfile, text=True, bufsize=1)
        self.q = queue.Queue()
        self.n = 0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                self.q.put(json.loads(line))
            except ValueError:
                self.q.put({"_raw": line[:300]})
        self.q.put({"_eof": True})

    def _send(self, obj):
        self.p.stdin.write(json.dumps(obj) + "\n")
        self.p.stdin.flush()

    def notify(self, method, params=None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

    def request(self, method, params, timeout):
        self.n += 1
        rid = self.n
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        end = time.time() + timeout
        while True:
            try:
                m = self.q.get(timeout=max(0.1, end - time.time()))
            except queue.Empty:
                raise TimeoutError("%s: no answer in %ss" % (method, timeout))
            if m.get("_eof"):
                raise RuntimeError("%s: server exited (see jadx-server.log)" % method)
            if m.get("id") == rid and ("result" in m or "error" in m):
                if "error" in m:
                    raise RuntimeError("%s: %s" % (method, json.dumps(m["error"])[:500]))
                return m["result"]

    def call(self, name, args, timeout=300):
        r = self.request("tools/call", {"name": name, "arguments": args}, timeout)
        text = "".join(c.get("text", "") for c in r.get("content", []) if c.get("type") == "text")
        if r.get("isError"):
            raise RuntimeError("%s: %s" % (name, text[:500]))
        try:
            return json.loads(text)
        except ValueError:
            return text

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=20)
        except Exception:
            self.p.kill()


def _names(res):
    """Class names out of whatever shape the search tool answers with (list or dict-with-list, str or dict items)."""
    if isinstance(res, dict):
        for k in ("items", "classes", "results", "matches"):
            if isinstance(res.get(k), list):
                res = res[k]
                break
    out = []
    if isinstance(res, list):
        for x in res:
            if isinstance(x, str):
                out.append(x)
            elif isinstance(x, dict):
                n = x.get("fqn") or x.get("full_name") or x.get("class_name") or x.get("name")
                if isinstance(n, str):
                    out.append(n)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", required=True)
    ap.add_argument("--apk", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--words", default="menu,overlay,hack,cheat,mod,trainer,float,window,imgui,native")
    ap.add_argument("--max-classes", type=int, default=150)
    ap.add_argument("--package", default="", help="only search classes under this FQN prefix (e.g. com.ea); empty = all")
    ap.add_argument("--heap-mb", type=int, default=5000)
    ap.add_argument("--skip-prefix", default="android.,androidx.,java.,javax.,kotlin.,kotlinx.,com.google.,dalvik.,sun.")
    a = ap.parse_args()

    report = {"schema": 1, "apk": a.apk, "words": [], "tools": [], "app": None, "class_count": None,
              "matches": {}, "classes": {}, "errors": [],
              "note": "Name words are search hints only; confidence must come from evidence (see menu-candidates.json)."}
    words = [w.strip() for w in a.words.split(",") if w.strip()]
    report["words"] = words
    errlog = open(a.out + ".server.log", "w")
    cli = None
    ok = False
    try:
        cli = Mcp(["java", "-Xmx%dm" % a.heap_mb, "-jar", a.jar], errlog)
        init = cli.request("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                          "clientInfo": {"name": "apkde-jadx-index", "version": "1"}}, 120)
        report["server"] = init.get("serverInfo")
        cli.notify("notifications/initialized")
        tools = cli.request("tools/list", {}, 60).get("tools", [])
        report["tools"] = sorted(t.get("name", "") for t in tools)
        need = {"load_apk", "search_classes_by_keyword", "get_class_summary"}
        if not need <= set(report["tools"]):
            raise RuntimeError("server lacks tools: %s" % sorted(need - set(report["tools"])))
        loaded = cli.call("load_apk", {"path": a.apk, "threads": 1, "resources": "full"}, timeout=1800)
        report["load"] = loaded
        total = loaded.get("class_count") if isinstance(loaded, dict) else None
        report["class_count"] = total
        if "get_app_info" in report["tools"]:
            report["app"] = cli.call("get_app_info", {})
        schemas = {t.get("name"): (t.get("inputSchema") or {}).get("properties", {}) for t in tools}
        report["tool_schemas"] = {n: sorted(schemas.get(n, {})) for n in ("list_classes", "search_classes_by_keyword", "get_class_summary")}
        skip = tuple(p.strip() for p in a.skip_prefix.split(",") if p.strip())
        kw_props = schemas.get("search_classes_by_keyword", {})
        report["keyword_tool"] = next((t for t in tools if t.get("name") == "search_classes_by_keyword"), None)
        kw_arg = next((k for k in ("search_term", "keyword", "query", "keywords", "text", "name") if k in kw_props), None)
        if not kw_arg:
            raise RuntimeError("search_classes_by_keyword has no usable text argument: %s" % sorted(kw_props))
        seen = []
        for w in words:
            args = {kw_arg: w}
            if a.package and "package" in kw_props:
                args["package"] = a.package
            for lim in ("count", "limit", "max_results"):
                if lim in kw_props:
                    args[lim] = 2000
            res = cli.call("search_classes_by_keyword", args, timeout=300)
            raw = json.dumps(res)
            report.setdefault("keyword_reply_sample", {})[w] = raw[:400]
            found = _names(res)
            if skip:
                found = [c for c in found if not c.startswith(skip)]
            report["matches"][w] = sorted(set(found))
            for c in report["matches"][w]:
                if c not in seen:
                    seen.append(c)
        report["matches_unique"] = len(seen)
        for c in seen[: a.max_classes]:
            try:
                s = cli.call("get_class_summary", {"class_name": c}, timeout=120)
                report["classes"][c] = {
                    "methods": [{"name": m.get("name"), "signature": m.get("signature")} for m in s.get("methods", [])],
                    "fields": [{"name": f.get("name"), "type": f.get("type")} for f in s.get("fields", [])],
                    "inner_classes": s.get("inner_classes", [])}
            except Exception as e:  # one bad class must not stop the index
                report["errors"].append("%s: %s" % (c, str(e)[:200]))
        report["classes_summarised"] = len(report["classes"])
        report["truncated"] = len(seen) > a.max_classes
        ok = True
    except Exception as e:
        report["errors"].append(str(e)[:500])
    finally:
        if cli:
            cli.close()
        errlog.close()
        with open(a.out, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
    print("jadx index: ok=%s class_count=%s matches=%s summarised=%s errors=%d" % (
        ok, report.get("class_count"), report.get("matches_unique"), report.get("classes_summarised"), len(report["errors"])))
    for e in report["errors"][:5]:
        print("  error:", e)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
