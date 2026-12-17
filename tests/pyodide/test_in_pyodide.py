"""The calculation tests again, in the site's own Python and on the code the site ships.

    python3 tools/build_site.py && pytest -m pyodide

Needs Node, but no browser. Left out of a plain pytest run."""

import importlib
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
PACKAGES = ("pytest", "_pytest", "pluggy", "iniconfig", "packaging", "pygments")


@pytest.mark.pyodide
def test_calculations_in_pyodide():
    if not (ROOT / "dist" / "site" / "fin_ale.zip").exists():
        pytest.fail("Run python3 tools/build_site.py first.")
    folders = {name: str(Path(importlib.import_module(name).__file__).parent) for name in PACKAGES}
    folders["py.py"] = str(Path(folders["pytest"]).with_name("py.py"))  # a single file, part of pytest
    done = subprocess.run(["node", Path(__file__).with_name("run.mjs"), json.dumps(folders)],
                          capture_output=True, text=True, timeout=300, check=False)
    print(done.stdout[-5000:], done.stderr[-5000:])
    assert done.returncode == 0 and " passed" in done.stdout
