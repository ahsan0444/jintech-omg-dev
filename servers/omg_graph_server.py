#!/usr/bin/env python3
"""omg-graph MCP server (stdio). Standard library only; meaning search needs the optional model.

The graph is brought up to date before every answer (0.2 s when nothing changed), for whichever
checkout is asked about, so there is no build step, no hook and no stale answer.

Command line, for checks and scripts:  omg_graph_server.py REPO_ROOT TOOL [ARGUMENT]
"""
import collections
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
HOME = os.path.abspath(os.path.expanduser(os.environ.get("AGENT_OS_HOME", "~/.agent-os")))
DATA = os.environ.get("OMG_GRAPH_DATA") or os.path.join(HOME, ".cache", "omg-graph")
os.environ.setdefault("OMG_GRAPH_MODEL", os.path.join(DATA, "model"))
import omg_graph as g  # noqa: E402

VEC = os.path.join(DATA, "vectors.db")
HUB = 150                                        # a function with more callers than this is plumbing: do not trace through it
_busy = threading.Lock()

TEST = re.compile(r"(^|/)(t|tests?|__tests__)/|(^|/)test_\w+\.py$|\.(test|spec)\.m?js$")

TOOLS = [
    ("search", "Find functions, templates, routes' handlers and database functions by name, words or meaning. Start here.",
     {"query": "What it does or what it is called; several words are fine"}, ["query"]),
    ("function", "Everything about one function, template or database function: where it is, every caller, what it calls, the database "
     "functions it uses and the routes that reach it.", {"name": "Name, module::name, or file path::name"}, ["name"]),
    ("trace", "Follow one request end to end. Give a route or URL to go down: pages that call it, handler, Perl, database functions. "
     "Give a database function to go up to the routes.", {"target": "Route, URL or database function"}, ["target"]),
    ("file", "Outline of a file: its functions with line ranges and how many callers each has.", {"path": "Path, relative to the repo"}, ["path"]),
    ("impact", "What the current changes can affect: each changed function with its callers, the routes that reach it, and whether it is tested or very long. Riskiest first.",
     {"base": "Git ref to compare with. Default: uncommitted changes, or the last commit if there are none"}, []),
]


def top(path):
    r = subprocess.run(["git", "-C", path or ".", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if r.returncode:
        raise ValueError("%s is not in a git repository" % path)
    return os.path.realpath(r.stdout.strip())


def companion(root):
    """The database repo that belongs to this app repo: agent-os config first, else a sibling <name>_db."""
    main = subprocess.run(["git", "-C", root, "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True).stdout.strip()
    main = os.path.dirname(main)
    try:
        with open(os.path.join(HOME, "config.yml")) as f:
            m = re.search(r"repo_root:\s*(\S+)[^-]*?db_repo_root:\s*(\S+)", f.read())
        if m and os.path.realpath(os.path.expanduser(m[1])) == os.path.realpath(main) and os.path.isdir(os.path.expanduser(m[2])):
            return os.path.realpath(os.path.expanduser(m[2]))
    except OSError:
        pass
    return main + "_db" if os.path.isdir(main + "_db") else None


class Graph:
    def __init__(self, root):
        self.root = top(root)
        os.makedirs(DATA, exist_ok=True)
        self.path = os.path.join(DATA, "%s-%s.db" % (os.path.basename(self.root), hashlib.sha1(self.root.encode()).hexdigest()[:8]))
        roots = {"app": self.root}
        db = companion(self.root)
        if db:
            roots["db"] = db
        self.dbroot = db
        self.changed = g.build(roots, self.path)
        self.c = sqlite3.connect(self.path, timeout=20)
        threading.Thread(target=self.embed, daemon=True).start()

    def embed(self):
        if _busy.acquire(blocking=False):
            try:
                g.embed(self.path, VEC)
            except Exception:
                pass
            finally:
                _busy.release()

    def q(self, sql, *a):
        return self.c.execute(sql, a).fetchall()

    def rel(self, p):
        for r in (self.root, self.dbroot):
            if r and p.startswith(r + "/"):
                return p[len(r) + 1:] if r == self.root else os.path.basename(r) + p[len(r):]
        return p

    def d(self, i):
        n, sc, k, a, b, p, fk = self.q("SELECT d.name,d.scope,d.kind,d.line,d.end,f.path,f.kind FROM def d JOIN file f ON f.id=d.file WHERE d.id=?", i)[0]
        label = n if k in ("template", "view", "dbfunction") else (sc or os.path.splitext(os.path.basename(p))[0]) + ("::" if fk == "perl" else ".") + n
        return {"id": i, "name": n, "label": label, "kind": k, "line": a, "end": b, "path": self.rel(p), "lang": fk}

    def at(self, d):
        return "%s  %s:%d" % (d["label"], d["path"], d["line"])

    def find(self, name):
        name = name.strip().strip("`&\\")
        where, _, n = name.replace("->", "::").rpartition("::")
        if not where and "." in name and not name.endswith(".tt"):
            where, _, n = name.rpartition(".")
        rows = [self.d(i) for (i,) in self.q("SELECT id FROM def WHERE name=?", n)] or [self.d(i) for (i,) in self.q("SELECT id FROM def WHERE name=? COLLATE NOCASE", n)]
        if where:
            w = where.split("::")[-1]
            rows = [d for d in rows if d["label"].startswith(where + "::") or d["label"].startswith(where + ".") or where.endswith(d["path"]) or
                    os.path.splitext(os.path.basename(d["path"]))[0] == os.path.splitext(os.path.basename(w))[0]]
        return rows

    def routes_to(self, i, depth=5, stop=60):
        """[(route, where, chain)], nearest first, and whether plumbing cut the walk short."""
        prev, level, out, cut = {i: None}, [i], [], False
        for _ in range(depth + 1):
            for x in level:
                for r, p, ln in self.q("SELECT r.route,f.path,r.line FROM route r JOIN file f ON f.id=r.file WHERE r.dst=?", x):
                    chain, y = [], x
                    while y is not None:
                        chain.append(self.d(y)["label"])
                        y = prev[y]
                    out.append((r, "%s:%d" % (self.rel(p), ln), " -> ".join(chain)))
            if len(out) >= stop:
                return out, True
            nxt = []
            for x in level:
                up = self.q("SELECT DISTINCT l.src FROM link l WHERE l.dst=? AND l.sure=1 AND l.src IS NOT NULL AND l.how!='url'", x)
                if x != i and len(up) > HUB:
                    cut = True
                    continue
                for (s,) in up:
                    if s not in prev:
                        prev[s] = x
                        nxt.append(s)
            level = nxt
        return out, cut or bool(level)

    # ------------------------------------------------------------ tools
    def search(self, query, limit=10):
        hits = g.search(self.c, self.path, query, limit, VEC)
        out = []
        for ids, _ in hits:
            ds = [self.d(i) for i in ids]
            doc = next((x for i in ids for (x,) in self.q("SELECT doc FROM fts WHERE rowid=?", i) if x), "")
            out.append(self.at(ds[0]) + ("  - " + doc[:110] if doc else ""))
            out += ["    also " + self.at(d) for d in ds[1:5]]
        return "\n".join(out) or "Nothing matches. Try other words, or grep for literal text."

    def function(self, name):
        rows = self.find(name)
        if not rows:
            near = self.search(name.split("::")[-1], 5)
            return "No function, template or database function is called %s.\nClosest:\n%s" % (name, near)
        if len(rows) > 1 and len({(d["label"], d["lang"]) for d in rows}) > 1:
            return "%d definitions are called %s. Ask again with one of:\n%s" % (len(rows), name, "\n".join("  " + self.at(d) for d in rows[:30]))
        return "\n\n".join(self.describe(d) for d in rows[:3])

    def describe(self, d):
        i, out = d["id"], ["%s  %s:%d-%d" % (d["label"], d["path"], d["line"], d["end"])]
        doc = self.q("SELECT doc FROM fts WHERE rowid=?", i)[0][0]
        if doc:
            out.append("  " + doc[:300])
        inn = self.q("SELECT l.src,f.path,l.line,l.how,l.sure FROM link l JOIN file f ON f.id=l.file WHERE l.dst=? ORDER BY f.path,l.line", i)

        def who(rows, cap):
            by = collections.OrderedDict()
            for s, p, ln, how, _ in rows:
                by.setdefault((self.d(s)["label"] if s else "(file level)", self.rel(p)), []).append(ln)
            lines = ["  %s  %s:%s" % (n, p, ",".join(map(str, dict.fromkeys(ls)))) for (n, p), ls in by.items()]
            return lines[:cap] + (["  ... and %d more" % (len(lines) - cap)] if len(lines) > cap else []), len(lines)
        sure, maybe = [r for r in inn if r[4] and r[3] not in ("route", "ref")], [r for r in inn if not r[4]]
        lines, n = who(sure, 40)
        out += ["%s (%d):" % ("Included or rendered by" if d["kind"] == "template" else "Called by", n)] + lines if n else \
            ["Called by: nothing found" + (" for certain" if maybe else "") + (
                ". Python may still call it through a decorator, callback or framework" if d["lang"] == "py" and not maybe else "")]
        if d["kind"] == "function" and d["lang"] in ("perl", "py", "js"):
            tests = sorted({self.rel(r[1]) for r in inn if TEST.search(self.rel(r[1]))})
            out.append("Tests: " + (", ".join(tests[:6]) if tests else "none call it directly"))
        refs = [r for r in inn if r[3] == "ref" and not any(x[3] == "route" and x[1:3] == r[1:3] for x in inn)]
        if refs:
            out += ["Passed as a reference in:"] + who(refs, 10)[0]
        if maybe:
            lines, n = who(maybe, 12)
            out += ["Possible callers, same name but owner unclear (%d):" % n] + lines
        down = self.q("SELECT DISTINCT dst,how,sure FROM link WHERE src=?", i)
        calls = [self.d(x)["label"] for x, how, s in down if s and how not in ("db", "url", "include")]
        dbf = sorted({self.d(x)["name"] for x, how, _ in down if how == "db"})
        inc = sorted({self.d(x)["path"] for x, how, _ in down if how == "include"})
        url = sorted({r for x, how, _ in down if how == "url" for (r,) in self.q("SELECT route FROM route WHERE dst=?", x)})
        for title, xs in (("Calls", list(dict.fromkeys(calls))), ("Database functions", dbf), ("Templates", inc), ("Routes it requests", url)):
            if xs:
                out.append("%s (%d): %s%s" % (title, len(xs), ", ".join(xs[:40]), " ..." if len(xs) > 40 else ""))
        if d["lang"] in ("perl", "sql") or d["kind"] == "template":
            rs, more = self.routes_to(i)
            if rs:
                out += ["Routes that reach it (%s%d):" % ("at least " if more else "", len(rs))] + ["  %s  %s  via %s" % r for r in rs[:12]]
                if len(rs) > 12:
                    out.append("  ... and %d more" % (len(rs) - 12))
        return "\n".join(out)

    def trace(self, target):
        t = target.strip()
        path = re.sub(r"^\w+://[^/]+|^(?:GET|POST|PUT|PATCH|DELETE|ANY|AJAX)(?:/\w+)*\s+|[?#].*$", "", t)
        if not path.startswith("/"):
            rows = [d for d in self.find(t) if d["kind"] in ("dbfunction", "view")]
            if not rows:
                return self.function(t)
            return "\n\n".join(self.describe(d) for d in rows[:3])
        want = path.strip("/").split("/")
        rows = []
        for r, i, p, ln in self.q("SELECT r.route,r.dst,f.path,r.line FROM route r JOIN file f ON f.id=r.file"):
            have = r.split(" ", 1)[1].strip("/").split("/")
            if len(have) == len(want) and all(a == b or a.startswith(":") or b.startswith(":") for a, b in zip(have, want)):
                rows.append((sum(a != b for a, b in zip(have, want)), r, i, "%s:%d" % (self.rel(p), ln)))
        rows = [r for r in rows if r[0] == min(x[0] for x in rows)]
        if not rows:
            part = [r for (r,) in self.q("SELECT DISTINCT route FROM route WHERE route LIKE ?", "%" + path.strip("/") + "%")]
            return "No route matches %s.%s" % (path, "\nSimilar:\n  " + "\n  ".join(part[:20]) if part else "")
        out = []
        for _, r, i, where in rows[:4]:
            out.append("%s  %s\nHandler: %s" % (r, where, self.at(self.d(i))))
            pages = self.q("SELECT DISTINCT l.src,f.path,l.line FROM link l JOIN file f ON f.id=l.file WHERE l.dst=? AND l.how='url' ORDER BY f.path", i)
            if pages:
                out += ["Requested from (%d):" % len(pages)] + ["  %s  %s:%d" % (self.d(s)["label"] if s else "(file level)", self.rel(p), ln) for s, p, ln in pages[:15]]
            prev, level, seen_db, calls, tpl = {i: None}, [i], [], [], []
            for depth in range(6):
                nxt = []
                for x in level:
                    for y, how in self.q("SELECT DISTINCT dst,how FROM link WHERE src=? AND (sure=1 OR how='db') AND how NOT IN ('url','route')", x):
                        if y in prev:
                            continue
                        prev[y] = x
                        d = self.d(y)
                        if how == "db":
                            seen_db.append(y)
                        elif how == "include":
                            tpl.append(d["path"])
                        elif self.q("SELECT count(DISTINCT src) FROM link WHERE dst=?", y)[0][0] <= HUB:
                            calls.append((depth + 1, d))
                            nxt.append(y)
                level = nxt
            out += ["Perl it runs (%d; shared plumbing left out):" % len(calls)] + ["  %s%s" % ("  " * (n - 1), self.at(d)) for n, d in calls[:30]] if calls else []
            if len(calls) > 30:
                out.append("  ... and %d more" % (len(calls) - 30))
            if tpl:
                out.append("Templates (%d): %s" % (len(tpl), ", ".join(tpl[:15])))
            if seen_db:
                out.append("Database functions (%d):" % len(seen_db))
                for y in seen_db[:25]:
                    chain, x = [], prev[y]
                    while x is not None:
                        chain.append(self.d(x)["label"].split("::")[-1])
                        x = prev[x]
                    out.append("  %s  via %s" % (self.at(self.d(y)), " -> ".join(reversed(chain))))
                if len(seen_db) > 25:
                    out.append("  ... and %d more" % (len(seen_db) - 25))
            out.append("")
        return "\n".join(out).strip()

    def file(self, path):
        p = path if os.path.isabs(path) else os.path.join(self.root, path)
        ids = self.q("SELECT id FROM file WHERE path=?", os.path.realpath(p)) or self.q("SELECT id FROM file WHERE path LIKE ?", "%/" + path.lstrip("/"))
        if not ids:
            return "%s is not in the graph. It covers .pm .pl .t .js .tt .py and .sql files that git tracks or would track." % path
        if len(ids) > 1:
            return "Several files match:\n" + "\n".join("  " + self.rel(self.q("SELECT path FROM file WHERE id=?", i)[0][0]) for (i,) in ids[:20])
        rows = self.q("SELECT d.name,d.scope,d.kind,d.line,d.end,(SELECT count(DISTINCT coalesce(l.src,-l.file)) FROM link l WHERE l.dst=d.id AND l.sure=1 AND l.how!='route') "
                      "FROM def d WHERE d.file=? ORDER BY d.line", ids[0][0])
        return "%s: %d definitions (lines, name, callers)\n%s" % (path, len(rows), "\n".join(
            "%d-%d %s%s %d" % (a, b, sc + "." if sc and "::" not in sc and k == "function" and path.endswith((".js", ".tt")) else "", n, c) for n, sc, k, a, b, c in rows))

    def impact(self, base=""):
        run = lambda *a: subprocess.run(["git", "-C", self.root, *a], capture_output=True, text=True).stdout
        base = base.strip()
        if base.startswith("-"):
            return "base must be a git ref"
        if base:                                 # what this branch changed, not what the base gained meanwhile
            fork = run("merge-base", base, "HEAD").strip()
            if not fork:
                return "%s is not a known git ref" % base
        title, diff = "since " + base, run("diff", "-U0", "--no-color", fork, "--") if base else ""
        if not base:
            title, diff = "uncommitted", run("diff", "-U0", "--no-color", "HEAD", "--")
            if not diff.strip():
                title, diff = "in the last commit", run("diff", "-U0", "--no-color", "HEAD~1", "HEAD", "--")
        hit, f = collections.OrderedDict(), None
        for x in diff.split("\n"):
            if x.startswith("+++ "):
                f = os.path.join(self.root, x[6:]) if x != "+++ /dev/null" else None
            m = re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", x)
            if m and f:
                a = int(m[1])
                b = a + max(int(m[2] or 1), 1) - 1
                rows = self.q("SELECT d.id FROM def d JOIN file f ON f.id=d.file WHERE f.path=? AND d.line<=? AND d.end>=? AND d.kind!='template' ORDER BY d.end-d.line LIMIT 1", f, b, a) or \
                    self.q("SELECT d.id FROM def d JOIN file f ON f.id=d.file WHERE f.path=? AND d.kind='template'", f)
                for (i,) in rows:
                    hit[i] = 1
        if not hit:
            return "No known function or template changed (%s)." % title
        out, rows = ["Changes %s: %d functions or templates" % (title, len(hit))], []
        for i in hit:
            n = self.q("SELECT count(DISTINCT coalesce(src,-file)) FROM link WHERE dst=? AND sure=1 AND how!='route'", i)[0][0]
            rs, more = self.routes_to(i)
            rows.append((n, rs, more, self.d(i), any(TEST.search(self.rel(p)) for (p,) in self.q(
                "SELECT DISTINCT f.path FROM link l JOIN file f ON f.id=l.file WHERE l.dst=?", i))))
        rows.sort(key=lambda r: (-len(r[1]), -r[0]))
        for n, rs, more, d, tested in rows[:40]:
            size = d["end"] - d["line"] + 1
            flags = (", %d lines long" % size if size > 150 and d["kind"] == "function" else "") + ("" if tested or d["kind"] == "template" else ", no test calls it")
            out.append("%s\n  %d callers%s, %s%d routes%s" % (self.at(d), n, flags, "at least " if more and rs else "", len(rs), ": " + ", ".join(dict.fromkeys(r[0] for r in rs[:6])) if rs else ""))
        if len(rows) > 40:
            out.append("... and %d more" % (len(rows) - 40))
        return "\n".join(out)


def call(name, args):
    if name not in [t[0] for t in TOOLS]:
        raise ValueError("unknown tool " + name)
    args = dict(args or {})
    gr = Graph(args.pop("repo_root", None) or os.getcwd())
    allowed = {t[0]: list(t[2]) + (["limit"] if t[0] == "search" else []) for t in TOOLS}[name]
    text = getattr(gr, name)(**{k: v for k, v in args.items() if k in allowed})
    gr.c.close()
    return text


def serve():
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if "id" not in m:
            continue
        how, p, res, err = m.get("method"), m.get("params") or {}, None, None
        if how == "initialize":
            res = {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": "omg-graph", "version": g.VERSION},
                   "instructions": "Code graph of the OMG repos: Perl, JavaScript, templates, routes and database functions. It is refreshed before "
                   "every answer. Use it before grep for who calls what, where something lives, and what a route or change touches. Pass repo_root "
                   "for the checkout you work in. Use grep for literal text."}
        elif how == "tools/list":
            res = {"tools": [{"name": n, "description": d, "annotations": {"readOnlyHint": True, "openWorldHint": False}, "inputSchema": {
                "type": "object", "required": need, "properties": dict(
                    {k: {"type": "string", "description": v} for k, v in props.items()},
                    **({"limit": {"type": "integer", "description": "Default 10"}} if n == "search" else {}),
                    repo_root={"type": "string", "description": "Any path inside the checkout. Default: current folder"})}} for n, d, props, need in TOOLS]}
        elif how == "tools/call":
            try:
                res = {"content": [{"type": "text", "text": call(p.get("name"), p.get("arguments"))}]}
            except Exception as e:
                res = {"content": [{"type": "text", "text": "%s: %s" % (type(e).__name__, e)}], "isError": True}
        elif how == "ping":
            res = {}
        else:
            err = {"code": -32601, "message": "method not found"}
        print(json.dumps(dict({"jsonrpc": "2.0", "id": m["id"]}, **({"error": err} if err else {"result": res}))), flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 2:
        tool = next((t for t in TOOLS if t[0] == sys.argv[2]), None) or sys.exit(__doc__)
        t0 = time.time()
        print(call(tool[0], dict({"repo_root": sys.argv[1]}, **({next(iter(tool[2])): sys.argv[3]} if len(sys.argv) > 3 else {}))))
        print("(%.1f s)" % (time.time() - t0), file=sys.stderr)
    else:
        serve()
