"""The first things a visitor runs must work without FluentControl."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from fluentvibe.catalog import index_exists

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(index_exists(), reason="covers machines without a catalog index")


def _run(args: list[str], cwd: Path) -> str:
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run(
        [sys.executable, *args], cwd=cwd, env=env, capture_output=True, encoding="utf-8"
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_readme_quickstart_runs(tmp_path):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    code = re.search(r"```python\n(from fluentvibe import.*?)```", readme, re.DOTALL).group(1)
    script = tmp_path / "quickstart.py"
    script.write_text(code, encoding="utf-8")
    assert "volume_ul=20.0" in _run([str(script)], tmp_path)


def test_simple_transfer_example_simulates(tmp_path):
    out = _run([str(ROOT / "examples" / "simple_transfer.py")], tmp_path)
    assert "volume_ul=20.0" in out
