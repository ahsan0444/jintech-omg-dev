#!/usr/bin/env python3
"""Persistent venv shared by every plugin version (macOS/Linux).

The plugin cache dir changes on each version bump, so a venv inside it was rebuilt
(1.5 GB: torch + sentence-transformers) on every update. That install outlives the
MCP 30 s connect timeout, got killed half-way, and left a broken venv. Now the venv
lives in the persistent plugin data dir, keyed by the requirements hash, is built
once by a DETACHED process, and servers/venv is just a symlink to it.

  link_if_ready(plugin_root) -> True when servers/venv is usable (symlinks if needed)
  install_detached(plugin_root) -> start the one-off install in the background
  python3 _shared_venv.py install <plugin_root>   (the detached worker)
"""
import hashlib
import os
import subprocess
import sys
import time

LOCK_SECS = 30 * 60


def _data_dir():
    return os.environ.get('CLAUDE_PLUGIN_DATA') or os.path.expanduser(
        '~/.claude/plugins/data/jintech-omg-dev-jintech-claude-marketplace')


def _paths(plugin_root):
    req = os.path.join(plugin_root, 'servers', 'requirements.txt')
    key = hashlib.sha1(open(req, 'rb').read()).hexdigest()[:8]
    shared = os.path.join(_data_dir(), 'venv-' + key)
    return req, shared, os.path.join(plugin_root, 'servers', 'venv')


def link_if_ready(plugin_root):
    try:
        _, shared, venv = _paths(plugin_root)
        crg = os.path.join(venv, 'bin', 'code-review-graph')
        if os.path.exists(crg):
            return True
        if not os.path.exists(os.path.join(shared, '.ready')):
            return False
        if os.path.islink(venv):
            os.unlink(venv)
        elif os.path.isdir(venv):            # partial venv left by an interrupted install
            import shutil
            shutil.rmtree(venv)
        os.symlink(shared, venv)
        return os.path.exists(crg)
    except Exception:
        return False


def install_detached(plugin_root):
    _, shared, _ = _paths(plugin_root)
    d = _data_dir()
    os.makedirs(d, exist_ok=True)
    lock = os.path.join(d, 'venv-install.lock')
    if os.path.exists(lock) and time.time() - os.path.getmtime(lock) < LOCK_SECS:
        return
    open(lock, 'w').close()
    with open(os.path.join(d, 'venv-install.log'), 'a') as log:
        subprocess.Popen([sys.executable, os.path.abspath(__file__), 'install', plugin_root],
                         stdout=log, stderr=log, start_new_session=True)


def _install(plugin_root):
    req, shared, _ = _paths(plugin_root)
    if sys.version_info < (3, 12):
        sys.exit('Python 3.12+ required')
    py = os.path.join(shared, 'bin', 'python3')
    try:
        subprocess.run([sys.executable, '-m', 'venv', shared], check=True)
        subprocess.run([py, '-m', 'pip', 'install', '--quiet', '-r', req], check=True)
        pg = os.path.join(plugin_root, 'servers', 'product-graph', 'requirements.txt')
        if os.path.exists(pg):
            subprocess.run([py, '-m', 'pip', 'install', '--quiet', '-r', pg], check=True)
        open(os.path.join(shared, '.ready'), 'w').close()
        link_if_ready(plugin_root)
        print('shared venv ready:', shared)
    finally:
        try:
            os.unlink(os.path.join(_data_dir(), 'venv-install.lock'))
        except OSError:
            pass


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'install':
        _install(sys.argv[2])
