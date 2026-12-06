"""Helpers for the hook tests: running the hook script as the agent would."""
import json
import os
import subprocess
import sys

from tests.support import PLUGIN_ROOT

HOOK = PLUGIN_ROOT / "hooks" / "dmem_hook.py"
IDENTITY = PLUGIN_ROOT / "src" / "dmem" / "identity.py"


def run_hook(event: str, payload: object, home, python: str = sys.executable) -> subprocess.CompletedProcess:
    """Run the hook script for one event with `payload` on stdin (a str is sent as is) and DMEM_HOME at `home`."""
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run([python, "-I", str(HOOK), event], input=stdin, capture_output=True, text=True,
                          timeout=30, check=False, env={**os.environ, "DMEM_HOME": str(home)})
