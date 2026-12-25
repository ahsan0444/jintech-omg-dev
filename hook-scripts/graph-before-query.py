#!/usr/bin/env python3
"""
PreToolUse hook (graph query tools): bring the graph up to date before it answers.

code-review-graph: compares file contents with the hashes in the graph and re-parses only what
differs (servers/graph_fresh.py). product-graph: rebuilt when a route, template or style file changed.
A checkout whose graph cannot be trusted is refused, with the reason, instead of answering wrongly.
If a refresh takes too long it carries on in the background and Claude is told the answer may be old.

Output contract (PreToolUse JSON): silent, additionalContext, or deny. Fail-open on internal errors.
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
WAIT = int(os.environ.get('OMG_GRAPH_WAIT', '25'))
sys.path.insert(0, SERVERS)


def say(text=None, deny=None):
    if text or deny:
        h = {'hookEventName': 'PreToolUse'}
        h.update({'permissionDecision': 'deny', 'permissionDecisionReason': deny} if deny else {'additionalContext': text})
        print(json.dumps({'hookSpecificOutput': h}))
    sys.exit(0)


def top(path):
    r = subprocess.run(['git', '-C', path, 'rev-parse', '--show-toplevel'], capture_output=True, text=True, timeout=5)
    return r.stdout.strip() if r.returncode == 0 else ''


def code_graph(root):
    import graph_fresh
    if graph_fresh.is_fresh(root):
        return
    log = open(os.path.join(root, '.code-review-graph', 'fresh.log'), 'w') if os.path.isdir(
        os.path.join(root, '.code-review-graph')) else subprocess.DEVNULL
    # Own session: if we stop waiting, the refresh still finishes.
    p = subprocess.Popen([PY, os.path.join(SERVERS, 'graph_fresh.py'), root], stdout=subprocess.PIPE, stderr=log,
                         text=True, start_new_session=True)
    try:
        out = json.loads((p.communicate(timeout=WAIT)[0] or '{}').strip().split('\n')[-1] or '{}')
    except subprocess.TimeoutExpired:
        say('The code graph for %s is still catching up with recent changes (large update, running in the background). '
            'This answer may be out of date: confirm it with grep, or ask again in a minute.' % root)
    status = out.get('status')
    if status in ('partial', 'none'):
        say(deny='There is no complete code graph for %s, so an answer would be wrong. Use grep here.' % root)
    if status == 'error' or status is None:
        say('The code graph for %s could not be refreshed (%s). Confirm its answer with grep.' % (root, out.get('error', 'no output')))
    if out.get('failed'):
        say('These files could not be parsed, so the graph holds their old version: %s.' % ', '.join(out['failed']))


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
    tool, inp = d.get('tool_name', ''), d.get('tool_input') or {}
    if not os.path.exists(PY) or sys.platform == 'win32':
        return
    if 'product-graph' in tool:
        return product_graph(inp.get('repo') or 'omg')
    if tool.endswith(('build_or_update_graph_tool', 'embed_graph_tool', 'list_repos_tool', 'run_postprocess_tool')):
        return
    cwd = d.get('cwd') or os.getcwd()
    asked = inp.get('repo_root')
    here = top(cwd)
    root = top(asked) if asked and os.path.isdir(asked) else here
    if not root:
        return
    if tool.endswith(('get_affected_flows_tool', 'list_flows_tool', 'get_flow_tool')):
        say(deny='Stored flows are not kept, because they go stale on every edit. For "which routes reach this function" run: '
                 'python3 "%s" "%s" <module::function>' % (os.path.join(SERVERS, 'graph_routes.py'), root))
    code_graph(root)
    if here and os.path.realpath(here) != os.path.realpath(root) and os.path.basename(root) == 'omg' and '/omg' in here:
        say('This graph describes %s, not the checkout you are working in (%s). Pass repo_root="%s" for that one.' % (root, here, here))


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)
