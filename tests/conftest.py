"""No test may see the settings, the rooms, the token or the CLIs of the person who runs it."""
import os
import tempfile
from pathlib import Path

from openteam.agents.adapters import ADAPTERS

for name in list(os.environ):
    if name.startswith(("OPENTEAM_", "FAKE_")):
        del os.environ[name]
os.environ["OPENTEAM_HOME"] = tempfile.mkdtemp(prefix="openteam-tests-")
for adapter in ADAPTERS.values():
    os.environ[adapter.env_var] = str(Path(__file__).parent / "fakes" / adapter.program)
os.environ["OPENTEAM_GH_BIN"] = str(Path(__file__).parent / "fakes" / "gh")
os.environ["FAKE_GH"] = tempfile.mkdtemp(prefix="openteam-gh-")
