"""No test may see the settings, the rooms, the token or the CLIs of the person who runs it."""
import os
import tempfile
from pathlib import Path

from crewroom.agents.adapters import ADAPTERS

for name in list(os.environ):
    if name.startswith(("CREWROOM_", "FAKE_")):
        del os.environ[name]
os.environ["CREWROOM_HOME"] = tempfile.mkdtemp(prefix="crewroom-tests-")
for adapter in ADAPTERS.values():
    os.environ[adapter.env_var] = str(Path(__file__).parent / "fakes" / adapter.program)
os.environ["CREWROOM_GH_BIN"] = str(Path(__file__).parent / "fakes" / "gh")
os.environ["FAKE_GH"] = tempfile.mkdtemp(prefix="crewroom-gh-")
