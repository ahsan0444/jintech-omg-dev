#!/usr/bin/env python3
"""Link Perl `module::function(...)` calls in graph.db to the function they call.

link_perl_calls.py GRAPH_DB

The graph stores such a call as "resources_helper::checkAccess" but the function itself as
"/repo/lib/resources/resources_helper.pm::checkAccess", so callers_of, callees_of, impact radius
and flows never see cross-module Perl calls. This rewrites the call's target to the function's
own name. Runs after every graph update; only unlinked edges are touched, so it can run any
number of times. A name is linked only when exactly one function can be meant:
  - module::function  -> the one file declaring that package
  - function          -> the same file, else the one function of that name in a module it imports
Also drops embeddings of nodes that no longer exist: they take search slots and return nothing.
"""
import collections
import os
import sqlite3
import sys


def link(path):
    db = sqlite3.connect(path, timeout=20, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        subs = {}                                  # (file, function) -> node name
        for qn, name, f in db.execute("SELECT qualified_name, name, file_path FROM nodes "
                                      "WHERE kind IN ('Function','Test') AND file_path LIKE '%.p_'"):
            subs[(f, name)] = qn
        files = collections.defaultdict(set)       # package -> files declaring it
        for name, f in db.execute("SELECT name, file_path FROM nodes WHERE kind='Class' AND file_path LIKE '%.p_'"):
            files[name].add(f)
        by_base = collections.defaultdict(set)     # fallback when the package node is missing
        for f in {f for f, _ in subs}:
            by_base[os.path.splitext(os.path.basename(f))[0]].add(f)
        imports = collections.defaultdict(set)
        for f, t in db.execute("SELECT DISTINCT file_path, target_qualified FROM edges "
                               "WHERE kind='IMPORTS_FROM' AND file_path LIKE '%.p_'"):
            imports[f] |= files.get(t) or ({t} if t.startswith("/") else set())
        known = {r[0] for r in db.execute("SELECT qualified_name FROM nodes")}

        todo = []
        for i, t, src in db.execute("SELECT id, target_qualified, file_path FROM edges "
                                    "WHERE kind='CALLS' AND file_path LIKE '%.p_'"):
            if t in known:
                continue
            pkg, _, fn = t.rpartition("::")
            if pkg:
                where = files.get(pkg) or (by_base.get(pkg) if "::" not in pkg else None) or set()
                hits = {subs[(f, fn)] for f in where if (f, fn) in subs}
            else:
                hits = {subs[(src, fn)]} if (src, fn) in subs else \
                    {subs[(f, fn)] for f in imports.get(src, ()) if (f, fn) in subs}
            if len(hits) == 1:
                todo.append((hits.pop(), i))
        db.executemany("UPDATE edges SET target_qualified=? WHERE id=?", todo)
        dropped = 0
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='embeddings'").fetchone():
            dropped = db.execute("DELETE FROM embeddings WHERE qualified_name NOT IN "
                                 "(SELECT qualified_name FROM nodes)").rowcount
        db.execute("COMMIT")
        return len(todo), dropped
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.path.isfile(sys.argv[1]):
        sys.exit(__doc__)
    print("linked %d calls, dropped %d stale embeddings" % link(sys.argv[1]))
