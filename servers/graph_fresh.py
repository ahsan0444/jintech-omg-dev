#!/usr/bin/env python3
"""Make a repo's code graph match the files on disk, then link Perl calls. Prints one JSON line.

graph_fresh.py REPO_ROOT [--maintain]      (run with the plugin venv's Python)

Staleness is judged by content: the graph stores a hash per file, so edits from any editor,
pulls, branch switches, stashes and reverts are all seen, and nothing else is re-parsed.
A linked worktree with no usable graph gets a copy of the main checkout's graph first.
--maintain also embeds new functions for search and compacts the database (slow; background only).
"""
import fcntl
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import link_perl_calls  # noqa: E402

PARTIAL_NODES = 500


def git(root, *a):
    r = subprocess.run(["git", "-C", root, *a], capture_output=True, text=True, timeout=20)
    return r.stdout if r.returncode == 0 else ""


def count_nodes(db):
    if not os.path.exists(db):
        return 0
    try:
        c = sqlite3.connect(db, timeout=5)
        n = c.execute("SELECT count(*) FROM nodes").fetchone()[0]
        c.close()
        return n
    except sqlite3.Error:
        return 0


def signature(root):
    """Cheap fingerprint of every file git knows here: path, time, size. Standard library only."""
    h = hashlib.sha1()
    for rel in sorted(set(git(root, "ls-files", "-co", "--exclude-standard", "-z").split("\0"))):
        try:
            st = os.stat(os.path.join(root, rel))
            h.update(("%s|%d|%d\n" % (rel, st.st_mtime_ns, st.st_size)).encode())
        except OSError:
            h.update((rel + "|gone\n").encode())
    return h.hexdigest()


def is_fresh(root):
    """True when nothing changed since the last refresh, neither files nor graph. About 0.2 s."""
    root = os.path.realpath(root)
    d = os.path.join(root, ".code-review-graph")
    try:
        with open(os.path.join(d, "fresh.sig")) as f:
            if f.read() != signature(root):
                return False
        c = sqlite3.connect(os.path.join(d, "graph.db"), timeout=5)
        m = dict(c.execute("SELECT key, value FROM metadata WHERE key IN ('last_updated','perl_linked_at')"))
        c.close()
        return bool(m) and m.get("last_updated") == m.get("perl_linked_at")
    except (OSError, sqlite3.Error):
        return False


def main_checkout(root):
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.dirname(common) if os.path.basename(common) == ".git" else ""


def seed_from_main(root, db):
    """Copy the main checkout's graph into a worktree and rewrite its paths."""
    main = main_checkout(root)
    src = os.path.join(main, ".code-review-graph", "graph.db")
    if not main or os.path.realpath(main) == os.path.realpath(root) or count_nodes(src) < PARTIAL_NODES:
        return False
    os.makedirs(os.path.dirname(db), exist_ok=True)
    ignore = os.path.join(os.path.dirname(db), ".gitignore")
    if not os.path.exists(ignore):
        with open(ignore, "w") as f:
            f.write("*\n")
    tmp = db + ".seed"
    if os.path.exists(tmp):
        os.unlink(tmp)
    a, b = sqlite3.connect(src, timeout=20), sqlite3.connect(tmp)
    a.backup(b)
    a.close()
    old, new = main.rstrip("/") + "/", root.rstrip("/") + "/"
    for table, cols in (("nodes", ("qualified_name", "file_path")), ("embeddings", ("qualified_name",)),
                        ("edges", ("source_qualified", "target_qualified", "file_path"))):
        if b.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
            for c in cols:
                b.execute("UPDATE %s SET %s = ? || substr(%s, ?) WHERE substr(%s, 1, ?) = ?" % (table, c, c, c),
                          (new, len(old) + 1, len(old), old))
    if b.execute("SELECT 1 FROM sqlite_master WHERE name='embeddings'").fetchone():
        b.execute("DELETE FROM embeddings WHERE qualified_name NOT IN (SELECT qualified_name FROM nodes)")
    b.commit()
    b.execute("VACUUM")
    b.execute("PRAGMA journal_mode=DELETE")
    b.close()
    for x in ("-wal", "-shm"):
        if os.path.exists(db + x):
            os.unlink(db + x)
    os.replace(tmp, db)
    return True


def derived_data(store):
    """Rebuild what is computed from nodes, and drop what would otherwise go stale unnoticed."""
    from code_review_graph.communities import detect_communities, store_communities
    c = store._conn
    # Stored flows refer to node ids that change on every re-parse; graph_routes.py answers live instead.
    for t in ("flow_memberships", "flow_snapshots", "flows"):
        if c.execute("SELECT 1 FROM %s LIMIT 1" % t).fetchone():
            c.execute("DELETE FROM " + t)
    c.execute("DELETE FROM risk_index WHERE node_id NOT IN (SELECT id FROM nodes)")
    c.commit()
    store_communities(store, detect_communities(store))


def differences(root, conn, cache):
    """Files whose content differs from what the graph parsed, and files the graph should drop."""
    from code_review_graph.incremental import _load_ignore_patterns, _should_ignore
    from code_review_graph.parser import CodeParser
    # The ignore file is often untracked, so a worktree lacks it: use the main checkout's.
    own = os.path.exists(os.path.join(root, ".code-review-graphignore"))
    parser, patterns = CodeParser(), _load_ignore_patterns(Path(root if own else main_checkout(root) or root))
    have = {}
    for f, h in conn.execute("SELECT file_path, max(file_hash) FROM nodes GROUP BY file_path"):
        if f.startswith(root + "/"):
            have[f[len(root) + 1:]] = h
    listed = [f for f in git(root, "ls-files", "-co", "--exclude-standard", "-z").split("\0") if f]
    wanted, changed, seen = set(), [], {}
    for rel in listed:
        full = os.path.join(root, rel)
        if _should_ignore(rel, patterns) or parser.detect_language(Path(full)) is None:
            continue
        try:
            st = os.stat(full)
            old = cache.get(rel)
            if old and old[0] == st.st_mtime_ns and old[1] == st.st_size:
                sha = old[2]
            else:
                with open(full, "rb") as f:
                    sha = hashlib.sha256(f.read()).hexdigest()
        except OSError:
            continue
        wanted.add(rel)
        # A file that parsed to nothing is not in the graph: remember it so it is not retried.
        empty = bool(old) and len(old) > 3 and old[3] and old[2] == sha
        seen[rel] = [st.st_mtime_ns, st.st_size, sha, empty]
        if have.get(rel) != sha and not empty:
            changed.append(rel)
    return changed, [f for f in have if f not in wanted], seen


def refresh(root, maintain=False):
    t0 = time.time()
    root = os.path.realpath(root)
    db = os.path.join(root, ".code-review-graph", "graph.db")
    out = {"root": root, "status": "fresh", "updated": 0, "removed": 0, "linked": 0}
    main_ok = os.path.isdir(os.path.join(root, ".git"))
    if main_ok and not os.path.exists(db):
        return dict(out, status="none")          # never built: not ours to create
    os.makedirs(os.path.dirname(db), exist_ok=True)
    with open(os.path.join(os.path.dirname(db), "fresh.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if count_nodes(db) < PARTIAL_NODES and not main_ok:
            if not seed_from_main(root, db):
                return dict(out, status="partial")
            out["seeded"] = True
        from code_review_graph.graph import GraphStore
        from code_review_graph.incremental import incremental_update
        from code_review_graph.tools.build import _run_postprocess
        note = os.path.join(os.path.dirname(db), "fresh.json")
        try:
            with open(note) as f:
                cache = json.load(f)
        except (OSError, ValueError):
            cache = {}
        before = signature(root)                 # taken first, so an edit made meanwhile is caught next time
        store = GraphStore(db)
        try:
            changed, gone, seen = differences(root, store._conn, cache)
            if changed or gone:
                res = incremental_update(Path(root), store, changed_files=changed + gone)
                _run_postprocess(store, {}, "minimal", changed_files=changed + gone)
                parsed = {r[0] for r in store._conn.execute("SELECT DISTINCT file_path FROM nodes")}
                failed = {e["file"] for e in res.get("errors", [])}
                for rel in changed:
                    seen[rel][3] = os.path.join(root, rel) not in parsed and rel not in failed
                out.update(status="updated", updated=len(changed), removed=len(gone))
                if failed:
                    out["failed"] = sorted(failed)[:10]
            stamp = store.get_metadata("last_updated") or "?"
            relink = store.get_metadata("perl_linked_at") != stamp
        finally:
            store.close()
        if relink:
            out["linked"], out["stale_embeddings"] = link_perl_calls.link(db)
            store = GraphStore(db)
            try:
                derived_data(store)
            finally:
                store.close()
            c = sqlite3.connect(db, timeout=20)
            c.execute("INSERT OR REPLACE INTO metadata(key, value) VALUES('perl_linked_at', ?)", (stamp,))
            c.commit()
            c.close()
        with open(note + ".tmp", "w") as f:
            json.dump(seen, f)
        os.replace(note + ".tmp", note)
        if "failed" not in out:
            with open(os.path.join(os.path.dirname(db), "fresh.sig"), "w") as f:
                f.write(before)
        if maintain:
            subprocess.run([sys.executable, os.path.join(HERE, "_run_embed.py"), root], stdout=subprocess.DEVNULL)
            c = sqlite3.connect(db, timeout=60, isolation_level=None)
            free, pages = (c.execute("PRAGMA " + p).fetchone()[0] for p in ("freelist_count", "page_count"))
            if free * 4 > pages:
                c.execute("VACUUM")
            c.close()
    out["seconds"] = round(time.time() - t0, 2)
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2 or not os.path.isdir(sys.argv[1]):
        sys.exit(__doc__)
    try:
        print(json.dumps(refresh(sys.argv[1], "--maintain" in sys.argv)))
    except Exception as e:
        print(json.dumps({"root": sys.argv[1], "status": "error", "error": "%s: %s" % (type(e).__name__, e)}))
        sys.exit(1)
