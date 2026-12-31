"""The download of the speech model on a bad connection, from a place that is gone and then from the spare one."""
import hashlib

from openteam.server import voice


def test_a_broken_download_goes_on_where_it_stopped(tmp_path, monkeypatch):
    data = bytes(range(256)) * 40
    (tmp_path / "whole").write_bytes(data)
    curl = tmp_path / "curl"                # gives 4,000 bytes a call, then the connection breaks
    curl.write_text(f"""#!/bin/sh
case "$*" in *gone.invalid*) echo 'The requested URL returned error: 401' >&2; exit 22;; esac
while [ "$1" != --output ]; do shift; done
had=$(wc -c < "$2" 2>/dev/null || echo 0)
echo $((had)) >> "{tmp_path}/calls"
tail -c +$((had + 1)) "{tmp_path}/whole" | head -c 4000 >> "$2"
[ $((had + 4000)) -ge {len(data)} ] || {{ echo 'connection reset' >&2; exit 56; }}
""")
    curl.chmod(0o755)
    monkeypatch.setattr(voice.shutil, "which", lambda name: str(curl))
    monkeypatch.setattr(voice, "PAUSES", (0,))
    voice._download(["https://gone.invalid/x", "https://spare.invalid/x"], tmp_path / "model", hashlib.sha256(data).hexdigest(), len(data))
    assert (tmp_path / "model").read_bytes() == data and not (tmp_path / "model.part").exists()
    assert (tmp_path / "calls").read_text().split() == ["0", "4000", "8000"]
