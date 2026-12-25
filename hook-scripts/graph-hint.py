#!/usr/bin/env python3
"""
PreToolUse hook (Grep, Bash): the first time a session greps a code folder, mention omg-graph.

The grep always runs. Only a segment of the command that really is a grep over a whole code folder
counts; single files, file globs and multi-word text do not. Said once per session and repo.
OMG_GRAPH_HINT=off silences it.

Output contract (PreToolUse JSON): additionalContext or silent exit 0. Fail-open on any error.
"""
import json
import os
import re
import subprocess
import sys

COVERED = re.compile(r'^(lib|views|public/javascripts|tasks|integrations|Functions)(/|$)')
GREP = re.compile(r'\s*(?:\w+=\S*\s+)*(?:(?:git\s+)?[ef]?grep|rg)\b')


def covered(token, cwd, root):
    """True when the token is a code folder of the repo, not a file or glob in it."""
    t = os.path.expanduser(token.strip('\'";,'))
    rel = os.path.relpath(os.path.realpath(os.path.join(cwd, t)), os.path.realpath(root))
    return bool(COVERED.match(rel)) and not re.search(r'\.\w{1,4}$', rel)


def main():
    d = json.load(sys.stdin)
    tool, inp = d.get('tool_name', ''), d.get('tool_input') or {}
    cwd = d.get('cwd') or os.getcwd()
    if os.environ.get('OMG_GRAPH_HINT') == 'off' or tool not in ('Grep', 'Bash'):
        return
    if tool == 'Grep':
        targets, pattern = [inp.get('path') or ''], inp.get('pattern') or ''
    else:
        cmd = inp.get('command') or ''
        m = re.match(r'\s*cd\s+("[^"]+"|\'[^\']+\'|\S+)\s*(?:&&|;)', cmd)
        if m:
            cwd = os.path.normpath(os.path.join(cwd, os.path.expanduser(m[1].strip('\'"'))))
        greps = [s for s in re.split(r'&&|\|\||[;|\n]', cmd) if GREP.match(s)]
        targets = [t for s in greps for t in s.split()[1:] if not t.startswith('-')]
        q = re.search(r'([\'"])(.+?)\1', ' '.join(greps))
        pattern = q[2] if q else ''
    if not targets or re.search(r'\s', pattern.strip()) or not os.path.isdir(cwd):
        return
    r = subprocess.run(['git', '-C', cwd, 'rev-parse', '--show-toplevel'], capture_output=True, text=True, timeout=5)
    root = r.stdout.strip()
    if r.returncode or not re.match(r'omg', os.path.basename(root)) and '/omg/' not in root or not any(t and covered(t, cwd, root) for t in targets):
        return
    home = os.path.abspath(os.path.expanduser(os.environ.get('AGENT_OS_HOME', '~/.agent-os')))
    mark = os.path.join(home, '.cache', 'graph-hint-%s.json' % re.sub(r'[^\w-]', '', d.get('session_id') or 'default'))
    try:
        with open(mark) as f:
            seen = json.load(f)
    except (OSError, ValueError):
        seen = []
    if root in seen:
        return
    os.makedirs(os.path.dirname(mark), exist_ok=True)
    with open(mark, 'w') as f:
        json.dump(seen + [root], f)
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'additionalContext': (
        'For who calls what, where something lives, or what a route touches, the omg-graph tools (search, function, trace, file, impact; '
        'repo_root="%s") answer in one call across Perl, JavaScript, templates and database functions, and are always current. '
        'Grep is right for literal text.' % root)}}))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
