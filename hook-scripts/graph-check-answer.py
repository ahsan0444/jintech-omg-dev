#!/usr/bin/env python3
"""
PostToolUse hook (query_graph callers_of, impact radius): check the answer against the source.

callers_of: searches the working tree for calls to the function and reports any file the graph
left out, including .tt templates, which the graph does not index. Perl calls are matched by
module (`module::function`), so same-named functions elsewhere are not reported.
get_impact_radius at depth 2+: says so when the result covers too much of the repo to mean anything.

Output contract (PostToolUse JSON): additionalContext or silent. Fail-open on any error.
"""
import json
import os
import re
import subprocess
import sys

SHOW = 12


def payload(resp):
    """The tool's JSON, whichever way the client wrapped it."""
    if isinstance(resp, str):
        try:
            return payload(json.loads(resp))
        except ValueError:
            return {}
    if isinstance(resp, list):
        return payload(next((x.get('text', '') for x in resp if isinstance(x, dict) and x.get('text')), ''))
    if isinstance(resp, dict):
        if 'status' in resp or 'results' in resp:
            return resp
        for k in ('structuredContent', 'structured_content', 'content', 'result'):
            if resp.get(k):
                return payload(resp[k])
    return {}


def search(root, pattern, *globs):
    r = subprocess.run(['git', '-C', root, 'grep', '--untracked', '-nIP', pattern, '--', *globs],
                       capture_output=True, text=True, timeout=8)
    for line in r.stdout.split('\n'):
        p = line.split(':', 2)
        if len(p) == 3 and not re.match(r'\s*(?:#|//|\*)', p[2]) and '.min.' not in p[0]:
            yield p[0], int(p[1]), p[2].strip()


def check_callers(ans, root):
    path, _, fn = str(ans.get('target', '')).rpartition('::')
    if not path.startswith('/') or not fn:
        return None
    fn = fn.split('.')[-1]
    root = subprocess.run(['git', '-C', os.path.dirname(path), 'rev-parse', '--show-toplevel'],
                          capture_output=True, text=True, timeout=5).stdout.strip() or root
    home = os.path.relpath(os.path.realpath(path), os.path.realpath(root))
    name = re.escape(fn)
    if path.endswith(('.pm', '.pl')):
        with open(path, errors='replace') as f:
            m = re.search(r'^\s*package\s+([\w:]+)', f.read(20000), re.M)
        module = re.escape(m.group(1) if m else os.path.basename(path).rsplit('.', 1)[0])
        # \&module::fn is a route or callback reference: the graph has no edge for it either.
        hits = list(search(root, r'(?<![\w:])%s::%s\b' % (module, name), '*.pm', '*.pl', '*.t', '*.tt'))
    elif path.endswith(('.js', '.mjs', '.ts')):
        hits = [h for h in search(root, r'(?<![\w$])%s\s*\(' % name, '*.js', '*.tt', '*.html', '*.ts')
                if not re.search(r'function\s+%s\b|^(?:async\s+)?%s\s*\([^)]*\)\s*\{' % (name, name), h[2])]
    else:
        return None
    shown = ans.get('results') or []
    known = {os.path.relpath(os.path.realpath(r['file_path']), os.path.realpath(root)) for r in shown if r.get('file_path')}
    total = ans.get('result_count') or len(shown)
    if total > len(shown):                           # abridged answer: compare the counts instead
        if len(hits) <= 40:
            return 'The answer shows %d of %d. All places in the source that refer to %s:\n%s' % (
                len(shown), total, fn, '\n'.join('  %s:%d' % h[:2] for h in hits))
        found = sum(h[0] != home for h in hits)
        return None if found <= total * 1.05 + 1 else (
            'Source check: the graph counts %d calls to %s, the source has about %d outside its own file. Grep for the full list.' % (total, fn, found))
    missing = [h for h in hits if h[0] not in known and h[0] != home]
    if not missing:
        return None
    n = len({h[0] for h in missing})
    return ('Source check: the graph missed calls to %s in %d file%s. Treat these as callers too%s:\n%s%s' % (
        fn, n, '' if n == 1 else 's', '' if path.endswith(('.pm', '.pl')) else ' unless another function shares the name',
        '\n'.join('  %s:%d: %s' % (f, l, t[:120]) for f, l, t in missing[:SHOW]),
        '\n  ... and %d more: grep for the rest.' % (len(missing) - SHOW) if len(missing) > SHOW else ''))


def check_not_found(target, root):
    """The graph has no such function: often it lives in a template, which is not indexed."""
    fn = re.split(r'::|\.|/', target.strip())[-1]
    if not re.fullmatch(r'[A-Za-z_]\w{3,}', fn):
        return None
    hits = list(search(root, r'(?<![\w$])%s\b' % fn, '*.pm', '*.pl', '*.t', '*.js', '*.tt', '*.py', '*.sql'))
    if not hits:
        return None
    return 'The graph does not know %s (it does not index templates or SQL), but the source has it in %d places:\n%s%s' % (
        fn, len(hits), '\n'.join('  %s:%d: %s' % (f, l, t[:120]) for f, l, t in hits[:SHOW]),
        '\n  ...' if len(hits) > SHOW else '')


def main():
    d = json.load(sys.stdin)
    tool, inp = d.get('tool_name', ''), d.get('tool_input') or {}
    ans, text = payload(d.get('tool_response')), None
    if tool.endswith('query_graph_tool') and inp.get('pattern') == 'callers_of' and ans.get('status') == 'ok':
        text = check_callers(ans, d.get('cwd') or os.getcwd())
    elif tool.endswith('query_graph_tool') and ans.get('status') == 'not_found':
        text = check_not_found(str(inp.get('target') or ''), inp.get('repo_root') or d.get('cwd') or os.getcwd())
    elif tool.endswith('get_impact_radius_tool') and int(inp.get('max_depth') or 2) > 1:
        text = ('At depth 2 and more, shared helpers link most of this repo together (depth 2 from one helper reaches about '
                '60% of all functions), so this list is not evidence of impact. Use max_depth=1, then callers_of on the functions you changed.')
    if text:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': text}}))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
