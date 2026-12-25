"""Runs the JavaScript tests of the formula and analyst engines (needs Node.js; skipped when it is not installed)."""
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
@pytest.mark.parametrize("js", ["formula.test.js", "analyst.test.js", "quality.test.js"])
def test_engine(js):
    r = subprocess.run(["node", str(HERE / js)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "passed" in r.stdout
