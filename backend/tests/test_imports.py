"""Each module must import on its own. A full test run hides import cycles, because earlier
tests load modules in an order that happens to work."""

import pkgutil
import subprocess
import sys

import pytest

import mediaopt

MODULES = sorted(m.name for m in pkgutil.walk_packages(mediaopt.__path__, "mediaopt."))

CHECK = """
import importlib, sys
try:
    importlib.import_module(sys.argv[1])
except ModuleNotFoundError as e:
    if e.name and not e.name.startswith("mediaopt"):
        sys.exit(3)  # a package for another platform, such as pywin32
    raise
"""


@pytest.mark.parametrize("name", MODULES)
def test_module_imports_alone(name):
    r = subprocess.run([sys.executable, "-c", CHECK, name], capture_output=True, text=True, timeout=120)
    if r.returncode == 3:
        pytest.skip(f"{name} needs a package this platform does not have")
    assert r.returncode == 0, r.stderr[-2000:]
