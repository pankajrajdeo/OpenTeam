"""No test may see the settings, the rooms or the token of the person who runs it."""
import os
import tempfile

for name in list(os.environ):
    if name.startswith(("CREWROOM_", "FAKE_")):
        del os.environ[name]
os.environ["CREWROOM_HOME"] = tempfile.mkdtemp(prefix="crewroom-tests-")
