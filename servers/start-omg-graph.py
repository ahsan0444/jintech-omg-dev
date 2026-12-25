#!/usr/bin/env python3
"""Start the omg-graph MCP server at once, with whatever is installed.

The graph and word search need only Python. Search by meaning needs onnxruntime and a 23 MB model:
if they are missing they are installed in the background, and used from the next start.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("CLAUDE_PLUGIN_ROOT", os.path.dirname(HERE))
SERVER = os.path.join(HERE, "omg_graph_server.py")
sys.path.insert(0, HERE)

if __name__ == "__main__":
    py = sys.executable
    if sys.platform != "win32":
        try:
            import _shared_venv
            if _shared_venv.link_if_ready(ROOT):
                py = os.path.join(ROOT, "servers", "venv", "bin", "python3")
            else:
                _shared_venv.install_detached(ROOT)
        except Exception as e:                   # the graph must start even if the extras cannot
            print("[jintech-omg-dev] search by meaning unavailable: %s" % e, file=sys.stderr)
        os.execv(py, [py, SERVER])
    sys.exit(subprocess.run([py, SERVER]).returncode)
