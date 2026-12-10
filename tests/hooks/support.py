"""Helpers for the hook tests: running the hook script as the agent would."""
import json
import os
import subprocess
import sys

from tests.support import PLUGIN_ROOT

HOOK = PLUGIN_ROOT / "hooks" / "dmem_hook.py"
IDENTITY = PLUGIN_ROOT / "src" / "dmem" / "identity.py"


def run_hook(event: str, payload: object, home, python: str = sys.executable,
             path: str | None = None) -> subprocess.CompletedProcess:
    """Run the hook script for one event with `payload` on stdin (a str is sent as is) and DMEM_HOME at `home`;
    `path` replaces PATH (to put a stand-in git first)."""
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    env = {**os.environ, "DMEM_HOME": str(home), **({"PATH": path} if path is not None else {})}
    return subprocess.run([python, "-I", str(HOOK), event], input=stdin, capture_output=True, text=True,
                          timeout=30, check=False, env=env)
