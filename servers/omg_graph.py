"""OMG code graph: Perl, JavaScript, Template Toolkit and SQL in one small database.

Standard library only. Everything is re-read in seconds, so the graph is rebuilt per changed file
and links are recomputed from names each time: there is nothing left over to go stale.

Links: Perl call -> Perl function, Perl string -> database function, database function -> database
function, route -> handler, JS/template URL -> route, template -> included template, JS call -> JS function.
A link is stored as sure (one possible target) or maybe (the name fits several).
"""
import collections
import hashlib
import os
import re
import sqlite3
import subprocess
import unicodedata

VERSION = "7"
SKIP = re.compile(r"(^|/)(node_modules|vendor|dist|dist-lib|dbscripts|\.git|\.claude|\.code-review-graph)/|\.min\.|\.module\.js$|\.umd\.js$|^public/common/")
KINDS = {".pm": "perl", ".pl": "perl", ".t": "perl", ".psgi": "perl", ".js": "js", ".mjs": "js", ".tt": "tt", ".sql": "sql", ".py": "py"}

P_SUB = re.compile(r"^\s*sub\s+(\w+)", re.M)
P_PKG = re.compile(r"^\s*package\s+([\w:]+)", re.M)
P_QUAL = re.compile(r"(?<![\w$@%>])(?<!::)(\\&)?((?:\w+::)+)(\w+)\b(?!::)(\s*\()?")
P_BARE = re.compile(r"(?<![\w:$@%&>{])(\w+)\s*\(")
P_SELF = re.compile(r"\$(?:self|class|this)\s*->\s*(\w+)")
P_CLASS = re.compile(r"(?<![\w:$@%>])((?:\w+::)*\w+)\s*->\s*(\w+)\b")
P_TT = re.compile(r"""\btemplate\s*\(?\s*['"]([\w./-]+)['"]""")
P_USE = re.compile(r"^\s*(?:use|require)\s+([A-Za-z][\w:]+)", re.M)
ROUTE = re.compile(r"""^\s*(ajax|any|get|post|put|patch|del)\b\s*\(?\s*(\[[^\]]*\]\s*(?:=>|,)?)?\s*['"]([^'"]*)['"][^;\n]*?=>\s*\\&([\w:]+)""", re.M)
J_DEF = re.compile(r"""(?:^|[\s;{,(=])(?:(?:async\s+)?function\s*\*?\s+(\w+)\s*\(|(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:function\b|(?:\([^()]*\)|\w+)\s*=>)|((?:\w+\.)+\w+)\s*=\s*(?:async\s*)?function\b|(\w+)\s*:\s*(?:async\s*)?function\b)|^\s*(?:async\s+|static\s+|get\s+|set\s+)*(\w+)\s*\([^()]*\)\s*\{\s*$|^\s*(\w+)\s*:\s*(?:async\s*)?(?:\([^()]*\)|\w+)\s*=>""", re.M)
J_OWNER = re.compile(r"(?:(?:const|let|var)\s+(\w+)|((?:\w+\.)*\w+))\s*=\s*(?:\w+(?:\.\w+)*\s*\|\|\s*)?(?:\{|new\s+class\b|\(?\s*(?:async\s*)?function\b[^{]*\{|\(?\([^()]*\)\s*=>\s*\{)|\bclass\s+(\w+)[^{]*\{|(\w+)\s*:\s*\{")
J_CALL = re.compile(r"(\.\s*)?(?<![\w$])((?:[\w$]+\.)*)([\w$]+)\s*\(")
COMMON_JS = set("add addClass ajax append apply assign attr bind blur call change clear click clone close closest concat contains create css data destroy each empty end exec extend fadeIn fadeOut fetch fill filter find first focus forEach format get getData has hasClass hide html includes indexOf init insert is isEmpty join keys last length load map match next off on open parent parents parse play pop position prepend prev prop push reduce refresh remove removeAttr removeClass render replace reset resolve reverse save scroll search select serialize set setData show siblings size slice some sort splice split start stop substring success test text then toggle toggleClass toString trigger trim unshift update val value values width height".split())
PY_RESERVED = set("if for while with return and or not in is lambda print def class except raise assert yield del elif await".split())
J_RESERVED = set("if for while switch catch return function typeof await new else do with super constructor in of delete void".split())
URL = re.compile(r"""['"`](/[A-Za-z_][^'"`\s<>]*)""")
STOP = set("a an and are as at be by for from get has have how i in into is it its me my of on or that the this to was what when "
           "where which who will with after before does do if not".split())
WORD = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
IDENT = re.compile(r"[A-Za-z_]\w{2,}")
COMMENT = re.compile(r"^\s*(?:#+|//+|/?\*+|<!--|--)\s?(.*?)(?:\*/|-->)?\s*$")
TT_INC = re.compile(r"""<%-?\s*(?:INCLUDE|PROCESS|WRAPPER)\s+["']?([\w./-]+\.tt)""")
SQL_DEF = re.compile(r"create\s+(?:or\s+replace\s+)?(function|procedure|view|materialized\s+view)\s+(?:if\s+not\s+exists\s+)?\"?(?:\w+\"?\.\"?)?(\w+)", re.I)
PY_DEF = re.compile(r"^(\s*)(?:async\s+)?(def|class)\s+(\w+)", re.M)


def words(s):
    return [w.lower() for w in WORD.findall(s)]


def place(rel):
    """Folder and file words: lib/resources/resources_helper.pm -> resources helper."""
    parts = re.sub(r"\.\w+$", "", rel).split("/")
    return " ".join(dict.fromkeys(w for p in parts if p not in ("lib", "public", "javascripts", "views", "Functions") for w in words(p)))


def comment_above(lines, start):
    out, i = [], start - 2
    while i >= 0 and len(out) < 12:
        m = COMMENT.match(lines[i]) if lines[i].strip() else None
        if not m or lines[i].startswith("#!"):
            break
        out.append(m[1])
        i -= 1
    return re.sub(r"[-=*#_]{3,}", " ", " ".join(reversed(out))).strip()[:400]


def blank(m):
    return re.sub(r"[^\n]", " ", m.group(0))


def clean(kind, s):
    """Same length and line numbers, with comments blanked."""
    if kind == "perl":
        s = re.sub(r"^=[a-zA-Z].*?(?:^=cut\b.*?$|\Z)", blank, s, flags=re.S | re.M)
        s = re.sub(r"^__(?:END|DATA)__.*", blank, s, flags=re.S | re.M)
        return re.sub(r"(?m)(^|[\s;{}()])#[^\n]*", lambda m: m.group(1) + " " * (len(m.group(0)) - len(m.group(1))), s)
    if kind in ("js", "tt"):
        s = re.sub(r"/\*.*?\*/|<!--.*?-->|<%#.*?%>", blank, s, flags=re.S)
        return re.sub(r"(?m)(^|[\s;{}()])//[^\n]*", lambda m: m.group(1) + " " * (len(m.group(0)) - len(m.group(1))), s)
    if kind == "sql":
        return re.sub(r"/\*.*?\*/|--[^\n]*", blank, s, flags=re.S)
    return re.sub(r"(?m)(^|\s)#[^\n]*", lambda m: m.group(1) + " " * (len(m.group(0)) - len(m.group(1))), s)


def parse(kind, rel, src):
    """(defs, refs): defs = (name, scope, kind, line, end); refs = (def index or None, how, scope, name, line)."""
    s, defs, refs = clean(kind, src), [], []
    starts = [0] + [m.end() for m in re.finditer("\n", s)]
    import bisect
    at = lambda pos: bisect.bisect_right(starts, pos)
    total = len(starts)
    if kind == "perl":
        pkgs = [(at(m.start(1)), m[1]) for m in P_PKG.finditer(s)] or [(1, os.path.splitext(os.path.basename(rel))[0])]
        pkg = lambda ln: next((p for l, p in reversed(pkgs) if l <= ln), pkgs[0][1])
        for m in P_SUB.finditer(s):
            ln = at(m.start(1))
            defs.append([m[1], pkg(ln), "function", ln, total])
    elif kind in ("js", "tt"):
        for m in J_DEF.finditer(s):
            name = next((g for g in m.groups() if g), None)
            if not name or name in J_RESERVED:
                continue
            scope, _, name = name.rpartition(".")
            defs.append([name, scope, "function", at(m.start(m.lastindex)), total])
        if kind == "tt":
            refs += [(None, "include", "", m[1], at(m.start())) for m in TT_INC.finditer(s)]
    elif kind == "sql":
        for m in SQL_DEF.finditer(s):
            defs.append([m[2].lower(), "db", "view" if "view" in m[1].lower() else "dbfunction", at(m.start()), total])
    elif kind == "py":
        for m in PY_DEF.finditer(s):
            defs.append([m[3], "", "class" if m[2] == "class" else "function", at(m.start(2)), total])
    # a function ends at its closing brace when that is easy to see, else where the next one starts
    lines = s.split("\n")
    if kind in ("perl", "js", "tt"):
        bare = [re.sub(r"'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"", "", x) if "{" in x or "}" in x else "" for x in lines]
        depth, before = 0, []                    # brace depth before each line
        for x in bare:
            before.append(depth)
            depth += x.count("{") - x.count("}")
        before.append(depth)

    def closes(ln, limit):
        base, seen = before[ln - 1], False
        for n in range(ln, min(total, ln + 6000) + 1):
            seen = seen or "{" in bare[n - 1]
            if seen and before[n] <= base:
                return n
        return limit
    for i, d in enumerate(defs):
        nxt = defs[i + 1][3] - 1 if i + 1 < len(defs) else total
        d[4] = max(d[3], nxt)
        if kind in ("perl", "js", "tt"):
            d[4] = min(closes(d[3], nxt), max(d[3], nxt)) if kind == "perl" else closes(d[3], d[4])
    if kind in ("js", "tt") and defs:            # obj = { fn() {} }, class X, module functions: remember the owner
        owners = []
        for m in J_OWNER.finditer(s):
            ln = at(m.start(m.lastindex))
            owners.append((ln, closes(ln, ln), next(x for x in m.groups() if x)))
        for d in defs:
            if not d[1]:
                inside = [o for o in owners if o[0] <= d[3] <= o[1] and not (o[0] == d[3] and o[2].split(".")[-1] == d[0])]
                if inside:
                    d[1] = max(inside, key=lambda o: o[0])[2]
    owner = [None] * (total + 2)
    for i, d in enumerate(defs):                 # later, more deeply nested functions overwrite their container
        for ln in range(d[3], min(d[4], total) + 1):
            owner[ln] = i
    add = lambda how, scope, name, pos: refs.append((owner[at(pos)], how, scope, name, at(pos)))
    if kind == "perl":
        for m in P_QUAL.finditer(s):
            if m[4] or m[1]:
                add("ref" if m[1] else "call", m[2][:-2], m[3], m.start(3))
        for m in P_BARE.finditer(s):
            add("bare", "", m[1], m.start(1))
        for m in P_SELF.finditer(s):
            add("self", "", m[1], m.start(1))
        for m in P_CLASS.finditer(s):
            add("call", m[1], m[2], m.start(2))
        for m in P_TT.finditer(s):
            add("include", "", m[1] if m[1].endswith(".tt") else m[1] + ".tt", m.start(1))
        for m in P_USE.finditer(s):
            add("use", "", m[1], m.start(1))
        for m in ROUTE.finditer(s):
            verbs = re.findall(r"\b(get|post|put|patch|delete|del)\b", m[2] or "", re.I)
            refs.append((None, "route", ("/".join(verbs) or m[1]).upper() + " " + m[3], m[4], at(m.start(1))))
    if kind in ("js", "tt"):
        for m in J_CALL.finditer(s):
            o = owner[at(m.start(3))]
            if m[3] in J_RESERVED or o is not None and defs[o][0] == m[3] and defs[o][3] == at(m.start(3)):
                continue                         # a keyword, or the definition itself
            # "$(x).val(" has a receiver we cannot name: mark it, so it is never taken for a plain call
            add("jscall", m[2][:-1] or ("?" if m[1] else ""), m[3], m.start(3))
        for m in URL.finditer(s):
            add("url", "", m[1], m.start(1))
    if kind == "py":
        for m in J_CALL.finditer(s):
            o = owner[at(m.start(3))]
            if m[3] not in PY_RESERVED and not (o is not None and defs[o][0] == m[3] and defs[o][3] == at(m.start(3))):
                add("pycall", m[2][:-1] or ("?" if m[1] else ""), m[3], m.start(3))
        for m in re.finditer(r"^\s*@[\w.]*\b(?:tool|route|get|post|put|patch|delete|command|fixture|errorhandler)\b", s, re.M):
            refs.append((None, "decorated", "", "", at(m.end())))
    if kind in ("perl", "sql"):
        for m in re.finditer(r"\b(?:public\.)?([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\s*(\()?", s):
            add("db", "(" if m[2] else "", m[1], m.start(1))
    return defs, refs


def tracked(root):
    r = subprocess.run(["git", "-C", root, "ls-files", "-co", "--exclude-standard", "-z"], capture_output=True, text=True)
    return [f for f in r.stdout.split("\0") if os.path.splitext(f)[1] in KINDS and not SKIP.search(f)]


def build(roots, out):
    """roots: {label: path}. Parses files whose content is new, then links everything again."""
    db = sqlite3.connect(out, timeout=30, isolation_level=None)
    db.execute("PRAGMA journal_mode=WAL")
    ok = db.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone() and \
        db.execute("SELECT v FROM meta WHERE k='version'").fetchone() == (VERSION,)
    db.execute("BEGIN IMMEDIATE")
    if not ok:
        for t in ("file", "def", "ref", "link", "meta", "fts"):
            db.execute("DROP TABLE IF EXISTS " + t)
        db.execute("CREATE TABLE file(id INTEGER PRIMARY KEY, path TEXT UNIQUE, kind TEXT, mtime INTEGER, size INTEGER, sha TEXT)")
        db.execute("CREATE TABLE def(id INTEGER PRIMARY KEY, file INTEGER, name TEXT, scope TEXT, kind TEXT, line INTEGER, end INTEGER)")
        db.execute("CREATE TABLE ref(id INTEGER PRIMARY KEY, file INTEGER, src INTEGER, how TEXT, scope TEXT, name TEXT, line INTEGER)")
        db.execute("CREATE TABLE link(src INTEGER, dst INTEGER, file INTEGER, line INTEGER, how TEXT, sure INTEGER)")
        db.execute("CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT)")
        db.execute("CREATE VIRTUAL TABLE fts USING fts5(name, words, place, doc, body, tokenize='porter unicode61')")
        for x in ("def(file)", "def(name)", "ref(file)", "link(src)", "link(dst)", "link(file)"):
            db.execute("CREATE INDEX i_%s ON %s" % (re.sub(r"\W", "_", x), x))
        db.execute("INSERT INTO meta VALUES('version',?)", (VERSION,))
    known = {p: (i, m, z, h) for i, p, m, z, h in db.execute("SELECT id,path,mtime,size,sha FROM file")}
    now, changed = set(), 0
    for root in roots.values():
        for rel in tracked(root):
            p = os.path.join(root, rel)
            try:
                st = os.stat(p)
            except OSError:
                continue
            now.add(p)
            old = known.get(p)
            if old and (old[1], old[2]) == (st.st_mtime_ns, st.st_size):
                continue
            with open(p, errors="replace") as f:
                src = f.read()
            sha = hashlib.sha1(src.encode("utf-8", "replace")).hexdigest()
            if old and old[3] == sha:
                db.execute("UPDATE file SET mtime=?, size=? WHERE id=?", (st.st_mtime_ns, st.st_size, old[0]))
                continue
            changed += 1
            if old:
                drop(db, old[0])
            kind = KINDS[os.path.splitext(p)[1]]
            fid = db.execute("INSERT INTO file(path,kind,mtime,size,sha) VALUES(?,?,?,?,?)", (p, kind, st.st_mtime_ns, st.st_size, sha)).lastrowid
            defs, refs = parse(kind, rel, src)
            if kind == "tt":                     # the template itself can be searched for and linked to
                defs.append([os.path.basename(p), "", "template", 1, src.count("\n") + 1])
            ids = [db.execute("INSERT INTO def(file,name,scope,kind,line,end) VALUES(?,?,?,?,?,?)", (fid, n, sc, k, a, b)).lastrowid for n, sc, k, a, b in defs]
            lines, where = src.split("\n"), place(rel)
            for i, (n, sc, k, a, b) in zip(ids, defs):
                body = lines[a - 1:min(b, a + (60 if k == "template" else 120))]
                seen = dict.fromkeys(w for x in body if len(x) < 500 for y in IDENT.findall(x) for w in words(y) if w not in STOP and len(w) > 2)
                db.execute("INSERT INTO fts(rowid,name,words,place,doc,body) VALUES(?,?,?,?,?,?)",
                           (i, n, " ".join(words(n)), where, comment_above(lines, a), " ".join(seen)[:1500]))
            top = ids[-1] if kind == "tt" else None   # code outside functions belongs to the template
            db.executemany("INSERT INTO ref(file,src,how,scope,name,line) VALUES(?,?,?,?,?,?)",
                           [(fid, ids[o] if o is not None else top, h, sc, n, ln) for o, h, sc, n, ln in refs])
    gone = [v[0] for p, v in known.items() if p not in now]
    for i in gone:
        drop(db, i)
    if changed or gone or not ok:
        link(db)
        db.execute("INSERT OR REPLACE INTO meta VALUES('stamp', ?)", (str(__import__("time").time_ns()),))
    db.execute("COMMIT")
    db.close()
    return changed, len(gone)


def drop(db, fid):
    for (i,) in db.execute("SELECT id FROM def WHERE file=?", (fid,)).fetchall():
        db.execute("DELETE FROM fts WHERE rowid=?", (i,))
    for t, c in (("def", "file"), ("ref", "file"), ("file", "id")):
        db.execute("DELETE FROM %s WHERE %s=?" % (t, c), (fid,))


def link(db):
    db.execute("DELETE FROM link")
    kind = dict(db.execute("SELECT id, kind FROM file"))
    path = dict(db.execute("SELECT id, path FROM file"))
    by_scope, in_file, js, dbf, py = (collections.defaultdict(list) for _ in range(5))
    for i, f, n, sc, k in db.execute("SELECT id,file,name,scope,kind FROM def"):
        in_file[(f, n)].append(i)
        if kind[f] == "perl":
            by_scope[(sc, n)].append(i)
        elif kind[f] in ("js", "tt"):
            js[n].append((i, f, sc))
        elif kind[f] == "sql":
            dbf[n].append(i)
        elif kind[f] == "py":
            py[n].append((i, os.path.splitext(os.path.basename(path[f]))[0]))
    home = {i: f for i, f in db.execute("SELECT id, file FROM def")}
    pages = collections.defaultdict(list)        # template name -> its definitions
    for i, n, f in db.execute("SELECT id, name, file FROM def WHERE kind='template'"):
        pages[n].append((i, path[f]))
    uses = collections.defaultdict(set)
    refs = db.execute("SELECT file,src,how,scope,name,line FROM ref").fetchall()
    for f, _, how, _, n, _ in refs:
        if how == "use":
            uses[f].add(n)
    routes, out = [], []
    for f, src, how, sc, n, ln in refs:
        hit, sure = [], 1
        if how in ("call", "ref"):
            hit = by_scope.get((sc, n), [])
        elif how == "self":
            hit = in_file.get((f, n), [])
        elif how == "bare":
            hit = in_file.get((f, n), []) or [i for u in uses[f] for i in by_scope.get((u, n), [])]
        elif how == "db":                        # same name in several files: overloads, link them all
            hit, sure = dbf.get(n, []), 1 if sc or len(dbf.get(n, [])) == 1 else 0
            if src in hit or src is None and any(home[i] == f for i in hit):
                continue                         # a function's own name in its header, DROP or COMMENT
        elif how == "include":
            c = pages.get(os.path.basename(n), [])
            hit = [i for i, p in c if p.endswith("/" + n)] or [i for i, _ in c]
        elif how == "route":
            m, _, fn = n.rpartition("::")
            hit = by_scope.get((m, fn), [])
            routes += [(sc, i, f, ln) for i in hit[:1]]
        elif how == "pycall":
            same, c, last = in_file.get((f, n), []), py.get(n, []), sc.split(".")[-1]
            hit = same if not sc or last in ("self", "cls") else [i for i, m in c if m == last]
            if not hit and n not in COMMON_JS:   # imported under its own name, or a method of some object
                hit, sure = [i for i, _ in c], int(not sc and len(c) == 1)
        elif how == "jscall":
            c = js.get(n, [])
            if not sc:                           # plain call: this file, else a top-level function elsewhere
                hit = in_file.get((f, n), []) or [x[0] for x in c if not x[2] and kind[x[1]] == "js"]
            elif sc.split(".")[-1] in ("this", "self", "me", "that"):
                hit = in_file.get((f, n), [])
            else:                                # obj.fn(): the owner's last name must match, or it is only a maybe
                last = sc.split(".")[-1]
                own = [x[0] for x in c if x[2] and x[2].split(".")[-1] == last]
                loose = [x for x in c if n not in COMMON_JS]
                hit = own or [x[0] for x in loose if x[1] == f] or [x[0] for x in loose]
                sure = int(bool(own))
        if hit and len(hit) <= 6:
            out += [(src, i, f, ln, how, int(sure and len(hit) == 1)) for i in dict.fromkeys(hit)]
    # URLs in JS and templates -> route handlers
    table = collections.defaultdict(list)
    for r, i, _, _ in routes:
        p = r.split(" ", 1)[1].strip("/").split("/")
        table[p[0]].append((p, i))
    for f, src, how, _, n, ln in refs:
        if how == "url":
            u = re.sub(r"[?#].*", "", n).strip("/").split("/")
            if len(u[-1]) < 3 and len(u) < 2:
                continue
            hit = {i for p, i in table.get(u[0], ()) if len(p) == len(u) and all(a == b or a.startswith(":") for a, b in zip(p, u))}
            if hit and len(hit) <= 3:
                out += [(src, i, f, ln, "url", int(len(hit) == 1)) for i in hit]
    db.executemany("INSERT INTO link VALUES(?,?,?,?,?,?)", out)
    db.execute("DROP TABLE IF EXISTS route")
    db.execute("CREATE TABLE route(route TEXT, dst INTEGER, file INTEGER, line INTEGER)")
    db.executemany("INSERT INTO route VALUES(?,?,?,?)", routes)


# ---------------------------------------------------------------- search
WEIGHTS = "12.0, 8.0, 3.0, 4.0, 2.5"            # name, words, place, doc, body
MODEL = os.environ.get("OMG_GRAPH_MODEL", "")   # folder with model_qint8_arm64.onnx and tokenizer.json
_session, _matrix = None, {}


def word_pieces(vocab, text, limit=128):
    """WordPiece token ids, as the model's own tokenizer makes them for lower-cased text."""
    out = [vocab["[CLS]"]]
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    for w in re.findall(r"[^\W_]+|[^\w\s]|_", text):
        a, ids = 0, []
        while a < len(w) and len(w) <= 100:
            b = len(w)
            while b > a and ("##" if a else "") + w[a:b] not in vocab:
                b -= 1
            if b == a:
                ids = []
                break
            ids.append(vocab[("##" if a else "") + w[a:b]])
            a = b
        out += ids or [vocab["[UNK]"]]
    return out[:limit - 1] + [vocab["[SEP]"]]


def encode(texts):
    """Sentence vectors with a small local model. Raises ImportError or OSError when it is not installed."""
    global _session
    import numpy as np
    if _session is None:
        import json
        import onnxruntime
        with open(os.path.join(MODEL, "tokenizer.json")) as f:
            vocab = json.load(f)["model"]["vocab"]
        opt = onnxruntime.SessionOptions()
        opt.intra_op_num_threads = 4
        opt.log_severity_level = 3
        _session = vocab, onnxruntime.InferenceSession(os.path.join(MODEL, "model_qint8_arm64.onnx"), opt, providers=["CPUExecutionProvider"])
    vocab, run = _session
    out, order = [None] * len(texts), sorted(range(len(texts)), key=lambda i: len(texts[i]))
    for a in range(0, len(order), 64):
        part = order[a:a + 64]
        rows = [word_pieces(vocab, texts[i]) for i in part]
        ids = np.zeros((len(rows), max(map(len, rows))), "int64")
        for a, r in enumerate(rows):
            ids[a, :len(r)] = r
        mask = (np.arange(ids.shape[1]) < np.array([len(r) for r in rows])[:, None]).astype("int64")
        h = run.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        v = (h * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        for i, x in zip(part, v.astype("float32")):
            out[i] = x
    return np.array(out)


def meaning_texts(db):
    for i, w, pl, doc in db.execute("SELECT rowid, words, place, doc FROM fts"):
        s = ("%s. %s. %s" % (w, pl, doc[:200])).strip()
        yield i, hashlib.sha1(s.encode()).hexdigest(), s


def vectors(vec_path):
    v = sqlite3.connect(vec_path, timeout=30)
    v.execute("CREATE TABLE IF NOT EXISTS vec(hash TEXT PRIMARY KEY, v BLOB)")
    return v


def embed(graph_path, vec_path):
    """Compute the vectors that are missing. Shared by all checkouts: the key is the text itself."""
    db, v = sqlite3.connect(graph_path, timeout=30), vectors(vec_path)
    have = {h for (h,) in v.execute("SELECT hash FROM vec")}
    todo = list({h: s for _, h, s in meaning_texts(db) if h not in have}.items())
    db.close()
    for a in range(0, len(todo), 512):
        part = todo[a:a + 512]
        v.executemany("INSERT OR REPLACE INTO vec VALUES(?,?)", [(h, x.tobytes()) for (h, _), x in zip(part, encode([s for _, s in part]))])
        v.commit()
    v.close()
    return len(todo)


def by_meaning(db, vec_path, key, query, n):
    import numpy as np
    stamp = db.execute("SELECT v FROM meta WHERE k='stamp'").fetchone()
    v = vectors(vec_path)
    size = v.execute("SELECT count(*) FROM vec").fetchone()[0]
    if _matrix.get(key, (None,))[0] != (stamp, size):
        have = dict(v.execute("SELECT hash, v FROM vec"))
        rows = [(i, have[h]) for i, h, _ in meaning_texts(db) if h in have]
        if not rows:
            return []
        _matrix[key] = ((stamp, size), [i for i, _ in rows], np.frombuffer(b"".join(x for _, x in rows), "float32").reshape(len(rows), -1))
    v.close()
    _, ids, m = _matrix[key]
    score = m @ encode([" ".join(words(query)) or query])[0]
    return [(ids[i], float(score[i])) for i in np.argsort(-score)[:n]]


def by_words(db, query, n):
    toks = list(dict.fromkeys(w for w in words(query) if w not in STOP and len(w) > 1))
    raw = [r for r in re.findall(r"\w{3,}", query) if r.lower() not in STOP]
    if not toks and not raw:
        return []
    q = " OR ".join('"%s"' % x for x in dict.fromkeys(toks + [r.lower() for r in raw]))
    rows = db.execute("SELECT rowid, bm25(fts, " + WEIGHTS + "), name, words, place, doc FROM fts WHERE fts MATCH ? ORDER BY 2 LIMIT ?", (q, n * 4)).fetchall()
    exact, out = {r.lower() for r in raw}, []
    for i, s, name, w, pl, doc in rows:
        near = set((w + " " + pl + " " + doc.lower()).split())
        cover = sum(x in near or x.rstrip("s") in near or x + "s" in near for x in toks) / (len(toks) or 1)
        out.append((i, -s * (0.5 + cover) * (6 if name.lower() in exact else 1)))
    return sorted(out, key=lambda x: -x[1])[:n]


def search(db, key, query, limit=10, vec_path=None):
    """[([def ids of one name], score)]. Falls back to words alone when the model is not installed."""
    lists = [by_words(db, query, 60)]
    known = re.fullmatch(r"\s*\w+\s*", query) and db.execute("SELECT 1 FROM def WHERE name=? COLLATE NOCASE", (query.strip(),)).fetchone()
    if vec_path and not known:                    # an exact name needs no guessing
        try:
            lists.append(by_meaning(db, vec_path, key, query, 60))
        except Exception:                        # model missing or unusable: words alone still answer
            pass
    score = collections.defaultdict(float)
    for hits in lists:
        for rank, (i, _) in enumerate(hits):
            score[i] += 1 / (12 + rank)
    # The same name in controller, helper, dao and database is one idea in several layers: one result.
    group = collections.OrderedDict()
    for i, s in sorted(score.items(), key=lambda x: -x[1]):
        name = db.execute("SELECT name FROM def WHERE id=?", (i,)).fetchone()[0]
        group.setdefault(name.lower(), [s, []])[1].append(i)      # placed by its best layer
    return [(ids, s) for s, ids in sorted(group.values(), key=lambda x: -x[0])[:limit]]
