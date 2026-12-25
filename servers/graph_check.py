#!/usr/bin/env python3
"""Compare omg-graph with an independent, line-by-line scan of the Perl source.

graph_check.py REPO_ROOT

Checks every `module::function(` call between modules: is it in the graph, on that line, linked to
the right file? And the other way round: does each linked line really name the function?
Exit 1 if either is under 98%.
"""
import collections
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import omg_graph_server as server  # noqa: E402


def main():
    gr = server.Graph(sys.argv[1])
    root = gr.root
    files = [f for f in subprocess.run(["git", "-C", root, "ls-files", "lib/*.pm"], capture_output=True, text=True).stdout.split("\n")
             if f and os.path.isfile(os.path.join(root, f))]
    text, home = {}, collections.defaultdict(set)
    for f in files:
        with open(os.path.join(root, f), errors="replace") as h:
            text[f] = h.read().split("\n")
        pkg = next((m[1] for m in (re.match(r"\s*package\s+([\w:]+)", x) for x in text[f]) if m), None)
        for x in text[f]:
            m = re.match(r"\s*sub\s+(\w+)", x)
            if m and pkg:
                home[pkg + "::" + m[1]].add(f)
    truth = set()
    for f, lines in text.items():
        pod = False
        for n, x in enumerate(lines, 1):
            pod = not x.startswith("=cut") and (pod or bool(re.match(r"=[a-z]", x)))
            if x.startswith("__END__"):
                break
            if pod or x.lstrip().startswith("#"):
                continue
            for m in re.finditer(r"(?<![\w:>$@%])((?:\w+::)+)(\w+)\s*\(", re.sub(r"\s#.*$", "", x)):
                where = home.get(m[1] + m[2])
                if where and len(where) == 1 and f not in where:
                    truth.add((f, n, next(iter(where)), m[2]))
    linked = {(gr.rel(a), n, gr.rel(b), name) for a, n, b, name in gr.q(
        "SELECT x.path,l.line,y.path,d.name FROM link l JOIN def d ON d.id=l.dst JOIN file x ON x.id=l.file JOIN file y ON y.id=d.file "
        "WHERE x.kind='perl' AND y.kind='perl' AND l.sure=1")}
    named = sum(bool(re.search(r"\b%s\b" % re.escape(name), text[f][n - 1])) for f, n, _, name in linked if f in text)
    checked = sum(f in text for f, *_ in linked)
    recall, precision = len(truth & linked) / (len(truth) or 1), named / (checked or 1)
    print("calls between modules in the source  %d\nin the graph, to the right function   %d (%.2f%%)" % (len(truth), len(truth & linked), 100 * recall))
    print("linked lines that name the function   %.2f%% of %d" % (100 * precision, checked))
    for t in sorted(truth - linked)[:5]:
        print("  missing: %s:%d -> %s %s" % t)
    return 0 if min(recall, precision) >= .98 else 1


if __name__ == "__main__":
    sys.exit(main())
