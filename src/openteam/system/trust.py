"""Certificates for what OpenTeam itself fetches from the web.

A company often checks encrypted traffic with a certificate of its own, which stands in the keychain of the Mac. Browsers take it from
there and Python does not, so that some services answer and others fail. Here Python gets those that macOS trusts too, and no others.
"""
from __future__ import annotations

import functools
import re
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

SECURITY, KEYCHAIN = "/usr/bin/security", "/Library/Keychains/System.keychain"      # an administrator's password is needed to write there
SYSTEM = Path("/etc/ssl/cert.pem")
ONE = r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----"


def _ask(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([SECURITY, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)


@functools.cache
def added() -> str:
    """The certificates of the system keychain with which macOS itself would accept a website."""
    if sys.platform != "darwin":
        return ""
    good = []
    try:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, "one.pem")
            for one in dict.fromkeys(re.findall(ONE, _ask("find-certificate", "-a", "-p", KEYCHAIN).stdout, re.S)):
                file.write_text(one + "\n")
                if _ask("verify-cert", "-c", str(file), "-p", "ssl", "-l", "-L").returncode == 0:      # as an authority, without asking the web
                    good.append(one)
    except (OSError, subprocess.SubprocessError):
        pass
    return "\n".join(good)


def context() -> ssl.SSLContext:
    made = ssl.create_default_context()
    if not made.cert_store_stats()["x509_ca"] and SYSTEM.is_file():      # a Python that came without any
        made.load_verify_locations(SYSTEM)
    if added():
        made.load_verify_locations(cadata=added())
        made.verify_flags &= ~ssl.VERIFY_X509_STRICT       # new in Python 3.13; certificates of companies often leave out what it asks for
    return made


def use() -> None:
    """From now on for every connection of this process that brings no context of its own."""
    ssl._create_default_https_context = context
