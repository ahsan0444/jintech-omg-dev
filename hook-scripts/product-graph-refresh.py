#!/usr/bin/env python3
"""
PreToolUse hook (product-graph tools): rebuild the product graph first if a route, template,
style or registry file changed since the last build. About a second. omg-graph needs no such
hook: its server refreshes itself.

Output contract (PreToolUse JSON): silent, or additionalContext when the rebuild failed. Fail-open.
"""
import glob
import hashlib
import json
import os
import subprocess
import sys

PLUGIN_ROOT = os.environ.get('CLAUDE_PLUGIN_ROOT', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SERVERS = os.path.join(PLUGIN_ROOT, 'servers')
PY = os.path.join(SERVERS, 'venv', 'bin', 'python3')
WAIT = 25


def say(text):
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'additionalContext': text}}))
    sys.exit(0)


def product_graph(name):
    home = os.path.abspath(os.path.expanduser(os.environ.get('AGENT_OS_HOME', '~/.agent-os')))
    root = data = ''
    with open(os.path.join(home, 'config.yml')) as f:
        cur = {}
        for line in f:
            line = line.split(' #')[0].strip()
            if line.startswith('- '):
                cur, line = {}, line[2:]
            if ':' in line:
                k, v = line.split(':', 1)
                cur[k.strip()] = v.strip()
            if cur.get('name') == name and cur.get('repo_root'):
                root, data = os.path.expanduser(cur['repo_root']), os.path.join(home, cur.get('data') or name)
    if not root:
        return
    h = hashlib.sha1()
    for pat in ('lib/OMG*.pm', 'views/**/*.tt', 'public/css/**/*.scss', 'public/custom/**/*.scss'):
        for p in sorted(glob.glob(os.path.join(root, pat), recursive=True)):
            st = os.stat(p)
            h.update(('%s|%d|%d\n' % (p, st.st_mtime_ns, st.st_size)).encode())
    for p in sorted(glob.glob(os.path.join(data, 'registry', 'features', '*.yml'))):
        h.update(('%s|%d\n' % (p, os.stat(p).st_mtime_ns)).encode())
    mark = os.path.join(data, '.product-graph', 'inputs.sig')
    if os.path.exists(mark) and open(mark).read() == h.hexdigest():
        return
    r = subprocess.run([PY, os.path.join(SERVERS, 'product-graph', 'build.py'), '--repo', name], capture_output=True, text=True, timeout=WAIT)
    if r.returncode:
        say('The product graph could not be rebuilt after recent changes. Confirm its answer against the files.')
    with open(mark, 'w') as f:
        f.write(h.hexdigest())


def main():
    d = json.load(sys.stdin)
    if os.path.exists(PY) and 'product-graph' in d.get('tool_name', ''):
        product_graph((d.get('tool_input') or {}).get('repo') or 'omg')


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)
