#!/usr/bin/env python3
"""Which routes reach a function? Standard library only.

graph_routes.py REPO_ROOT FUNCTION [--depth N] [--max N]

FUNCTION is a name, or module::name when several modules define it. Walks callers upward through
the code graph (refresh it first: any graph query does) and matches the route table in lib/OMG*.pm.
Depth 4 by default: in this codebase the callers of a typical helper are all found by then.
"""
import argparse
import collections
import glob
import os
import re
import sqlite3
import sys

ROUTE = re.compile(r"""^\s*(ajax|any|get|post|put|patch|del)\b(.*?)['"]([^'"]*/[^'"]*)['"].*?=>\s*\\&([\w:]+)""")


def routes(root):
    out = collections.defaultdict(list)
    for f in sorted(glob.glob(os.path.join(root, "lib", "OMG*.pm"))):
        with open(f, errors="replace") as h:
            for n, line in enumerate(h, 1):
                m = ROUTE.match(line)
                if m:
                    verbs = re.findall(r"['\"](get|post|put|patch|delete)['\"]", m[2], re.I)
                    out[m[4]].append(("%s %s" % ("/".join(verbs).upper() or m[1].upper(), m[3]), "%s:%d" % (os.path.relpath(f, root), n)))
    return out


def main():
    ap = argparse.ArgumentParser(usage=__doc__)
    ap.add_argument("root")
    ap.add_argument("function")
    ap.add_argument("--depth", type=int, default=4)
    ap.add_argument("--max", type=int, default=25)
    a = ap.parse_args()
    root = os.path.realpath(a.root)
    db = sqlite3.connect(os.path.join(root, ".code-review-graph", "graph.db"), timeout=10)
    module, _, name = a.function.rpartition("::")
    start = [q for q, f in db.execute("SELECT qualified_name, file_path FROM nodes WHERE name=? AND kind='Function'", (name,))
             if not module or os.path.splitext(os.path.basename(f))[0] == module.split("::")[-1]]
    if not start:
        sys.exit("The graph has no function %s. Templates are not indexed: use grep." % a.function)
    if len(start) > 1:
        sys.exit("Several functions match; name the module:\n" + "\n".join("  " + os.path.relpath(s, root) for s in start))
    short = lambda q: os.path.splitext(os.path.basename(q.rpartition("::")[0]))[0] + "::" + q.rpartition("::")[2]
    table, seen, level, hits = routes(root), {start[0]: None}, [start[0]], []
    for depth in range(a.depth + 1):
        for q in level:
            for r, where in table.get(short(q), ()):
                chain, x = [], q
                while x:
                    chain.append(short(x))
                    x = seen[x]
                hits.append((depth, r, where, " -> ".join(chain)))
        nxt = []
        for q in level:
            for (s,) in db.execute("SELECT DISTINCT source_qualified FROM edges WHERE kind='CALLS' AND target_qualified=?", (q,)):
                if s not in seen:
                    seen[s] = q
                    nxt.append(s)
        level = nxt
    print("%d route%s reach%s %s within %d calls" % (len(hits), "" if len(hits) == 1 else "s", "es" if len(hits) == 1 else "", short(start[0]), a.depth))
    for depth, r, where, chain in hits[:a.max]:
        print("  %-55s %s  %s" % (r, where, chain))
    if len(hits) > a.max:
        print("  ... and %d more (nearest shown first)" % (len(hits) - a.max))
    if level:
        print("Stopped at depth %d with %d callers left to follow; raise --depth to go on." % (a.depth, len(level)))


if __name__ == "__main__":
    main()
