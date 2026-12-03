"""Test package: every test run gets its own throw-away DMEM_HOME, so no test can touch real data."""
import atexit
import os
import shutil
import tempfile

REAL_HOME = os.environ.get("DMEM_HOME") or os.path.join(os.path.expanduser("~"), ".decision-memory")  # read-only checks only
_HOME = tempfile.mkdtemp(prefix="dmem-test-home-")
os.environ["DMEM_HOME"] = _HOME
atexit.register(shutil.rmtree, _HOME, True)
