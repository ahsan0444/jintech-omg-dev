#!/usr/bin/env python3
"""Persistent venv shared by every plugin version (macOS/Linux).

The plugin cache dir changes on each version bump, so a venv inside it would be rebuilt on every
update. It lives in the persistent plugin data dir instead, keyed by the requirements hash, is
built once by a DETACHED process, and servers/venv is just a symlink to it. The same worker
fetches the small language model that search by meaning uses, and checks it against a known hash.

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
    both = b''
    for f in (req, os.path.join(plugin_root, 'servers', 'product-graph', 'requirements.txt')):
        if os.path.exists(f):
            with open(f, 'rb') as h:
                both += h.read()
    key = hashlib.sha1(both).hexdigest()[:8]
    shared = os.path.join(_data_dir(), 'venv-' + key)
    return req, shared, os.path.join(plugin_root, 'servers', 'venv')


def link_if_ready(plugin_root):
    try:
        _, shared, venv = _paths(plugin_root)
        if os.path.exists(os.path.join(venv, '.ready')):
            return True
        if not os.path.exists(os.path.join(shared, '.ready')):
            return False
        if os.path.islink(venv):
            os.unlink(venv)
        elif os.path.isdir(venv):            # partial venv left by an interrupted install
            import shutil
            shutil.rmtree(venv)
        os.symlink(shared, venv)
        return os.path.exists(os.path.join(venv, '.ready'))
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


MODEL_URL = 'https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main/'
MODEL_FILES = {
    'onnx/model_qint8_arm64.onnx': '4278337fd0ff3c68bfb6291042cad8ab363e1d9fbc43dcb499fe91c871902474',
    'tokenizer.json': 'be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037',  # gitleaks:allow (public checksum)
}


def _model():
    """Fetch the model once. A file that does not match its hash is discarded."""
    import urllib.request
    home = os.path.abspath(os.path.expanduser(os.environ.get('AGENT_OS_HOME', '~/.agent-os')))
    d = os.path.join(os.environ.get('OMG_GRAPH_DATA') or os.path.join(home, '.cache', 'omg-graph'), 'model')
    os.makedirs(d, exist_ok=True)
    for name, want in MODEL_FILES.items():
        path = os.path.join(d, os.path.basename(name))
        if os.path.exists(path):
            continue
        with urllib.request.urlopen(MODEL_URL + name, timeout=300) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != want:
            raise SystemExit('model file %s does not match its expected hash' % name)
        with open(path + '.tmp', 'wb') as f:
            f.write(data)
        os.replace(path + '.tmp', path)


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
        _model()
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
