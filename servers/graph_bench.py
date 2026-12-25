#!/usr/bin/env python3
"""Score a code graph against the Perl source it was built from.

graph_bench.py REPO_ROOT [GRAPH_DB]

Ground truth is a plain scan of lib/ for `module::function(` calls, so it does not depend on
the graph. Reports, for cross-module calls: how many the graph links to the right function
(recall), and how many linked call edges are really on a line naming that function (precision).
Exit 1 if either is under 90%.
"""
import collections
import os
import re
import sqlite3
import subprocess
import sys

SUB = re.compile(r"^\s*sub\s+(\w+)")
CALL = re.compile(r"(?<![\w:>$@%])((?:\w+::)+)(\w+)\s*\(")


def perl_files(root):
    out = subprocess.run(["git", "-C", root, "ls-files", "lib/*.pm"], capture_output=True, text=True).stdout
    return [f for f in out.split("\n") if f and os.path.isfile(os.path.join(root, f))]


def main():
    root = os.path.realpath(sys.argv[1])
    path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(root, ".code-review-graph", "graph.db")
    db = sqlite3.connect("file:%s?immutable=1" % path, uri=True)
    text, home = {}, collections.defaultdict(set)
    for f in perl_files(root):
        with open(os.path.join(root, f), errors="replace") as h:
            text[f] = h.read().split("\n")
        pkg = next((m[1] for m in (re.match(r"\s*package\s+([\w:]+)", x) for x in text[f]) if m), None)
        for x in text[f]:
            m = SUB.match(x)
            if m and pkg:
                home[pkg + "::" + m[1]].add(f)
    truth = set()
    for f, lines in text.items():
        pod = False
        for n, x in enumerate(lines, 1):
            pod = x.startswith("=") and not x.startswith("=cut") or pod and not x.startswith("=cut")
            if x.startswith("__END__"):
                break
            if pod or x.lstrip().startswith("#"):
                continue
            for m in CALL.finditer(re.sub(r"\s#.*$", "", x)):
                where = home.get(m[1] + m[2])
                if where and len(where) == 1 and f not in where:
                    truth.add((f, n, next(iter(where)), m[2]))
    linked, wrong, total = set(), 0, 0
    rows = db.execute("SELECT e.file_path, e.line, n.file_path, n.name FROM edges e JOIN nodes n "
                      "ON n.qualified_name = e.target_qualified WHERE e.kind='CALLS' AND e.file_path LIKE '%.pm'")
    rel = lambda p: os.path.relpath(p, root) if os.path.isabs(p) else p
    for src, line, dst, name in rows:
        src, dst = rel(src), rel(dst)
        if src not in text or src == dst:
            continue
        total += 1
        linked.add((src, line, dst, name))
        near = " ".join(text[src][max(0, line - 1):line + 2]) if line else ""
        wrong += not re.search(r"\b%s\b" % re.escape(name), near)
    hit = len(truth & linked)
    fns = {(d, n) for _, _, d, n in truth}
    seen = {(d, n) for _, _, d, n in truth & linked}
    recall, precision = hit / (len(truth) or 1), 1 - wrong / (total or 1)
    print("cross-module Perl calls in source  %d" % len(truth))
    print("linked to the right function       %d (%.1f%%)" % (hit, 100 * recall))
    print("called functions with a known caller %d of %d" % (len(seen), len(fns)))
    print("linked edges that check out        %.1f%% of %d" % (100 * precision, total))
    return 0 if recall >= .9 and precision >= .9 else 1


if __name__ == "__main__":
    sys.exit(main())
