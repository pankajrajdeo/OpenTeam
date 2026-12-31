"""Dictation for the web page: fetches a small speech model once and lets the page have it.

The model is TinyASR (github.com/dkaraush/tinyasr, Apache-2.0, by Telegram). It runs inside the browser, so no sound ever
reaches the daemon or the network. Nothing is fetched before the owner asks. Every file is pinned by its SHA-256.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from ..system import config
from ..system.callers import Refused

ENGINE = "https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/web/"
MODELS = "https://huggingface.co/TelegramMessenger/TinyASR/resolve/0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models/"
# name: (SHA-256, bytes). The threaded builds are for browsers that share memory, the others for the rest.
# The engine and the pack with English also hang at the first release of OpenTeam, in case their makers take them away.
SPARE = "https://github.com/pankajrajdeo/OpenTeam/releases/download/v0.1.0/"
SPARED = "en-es-it-pt"
COMMON = {
    "silero_vad.onnx.gz": ("4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13", 1936861),
    "tinyasr-mt-relaxed.wasm": ("a129bb4e1eb5beabd3bdf544fc0491c7d3231d2f01aad5d1273eeb960dc4923f", 935138),
    "tinyasr-mt.wasm": ("80207fee72bef4b7302531f47707c33529e33c2d49f2e6cb9b9f227e8c91676e", 940066),
    "tinyasr-relaxed.wasm": ("02f5b68c069a71596817992adfdfeb1657e979b39fdb9463c48ecbef7acf1e1d", 881201),
    "tinyasr.wasm": ("feaf674f85b66ff80243397f3c10f103d5eef92ffae277490601ea45af2eb0e7", 885977),
}
PACKS = {  # by the languages they know
    "am": ("51a75b6df8bdc1b1d220015c5a9849499dfe63b8e1c59b7e9d4fa5777f6bb827", 36730123),
    "ar": ("5fe1ead077de58c3ad899b9ca8f25bf64797872ca8f8a380d41a8ed927e8cbb4", 31288207),
    "be": ("550c75a2e67f7d9a8f9a294a30d174ea3d4e6823035ce7905581f034c406f744", 36771925),
    "bg-sr-hr-bs-sl-mk": ("633afa5ce0d5f8395bf340c40d74135e8c688e9039d7a29b2f3793ceb1fe55a9", 36792926),
    "bn": ("acf676cdf33b97072f83224a5af7af105f1a4d86d7e448b6a4afc5d387cba791", 35834382),
    "el": ("d3f8672c1908d2bcc34c92ee33b32ea89deea0c0e94559b923d5b4a7f3cc2361", 35845004),
    "en-es-it-pt": ("7f2dcfcf16abd076769291aff538afa48ae08697c1ec69b90c7b9896f28b2e20", 32201841),
    "en-fa": ("026ec5da9f9eede7619f2c18e1fe2766a389dd6368f998572d2edc7cb9e36411", 30111631),
    "en-km": ("3c967ecf85208ef859f8610084df306b844f01a82f072aeda1413f960774d590", 30127841),
    "en-ru-uk": ("5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53", 33400935),
    "fa": ("aaec798b1752cac92070a21f76ade1eb5773d118990345006f92891978a81514", 35815700),
    "fr-de": ("bad824503ae2250abab9004e36e863746e540209e01200a2294314e185a6b226", 32274593),
    "gu-bn-pa-si-or-as": ("5199fb8981ed019731d7baa1b078043607814b9c10ee76f0ef741a4583d9c83d", 38290793),
    "he": ("dcda824d137c690816796803af6dfccaab82beb3a1d9387e446803b12aa2d365", 37799563),
    "hi-mr-ur": ("5f537351717b1770462a9d5b5c073e02a8f861b7610afcf517f7b7127cff3840", 31845599),
    "hu-fi-et": ("1a9748a89206e1dd0d34111d36e9c26e6ce81118da9258287601adcaaebca353", 37774766),
    "id-ms": ("6182c427226c7ac59e92690fb86cde8414eba8ecb41af1d048bfb19d0e552756", 31307751),
    "ja": ("a45ae9ceefd835f445129186d305162ee40a2c7603b2c8bd762e4a51cbb303d7", 38764152),
    "ka-hy": ("28977ea8f4dae34968e1bc8f717dc8c34773fdbad97e5991c4fa369e22e5d73b", 36813389),
    "kk-ky": ("8cebf29c2f128fbbeed46a93681f47303dc80d0418a723671ba56fe2c2da1f06", 37766871),
    "ko": ("90628502ceb88b0d06f7d47a0d01f2a2c5be7ff5df940050c8a58837396a24f0", 37771646),
    "ku": ("9036cad19914bbdef6e57e75632c397bfea8a38fa2c247ac07098deb73e4b04a", 36787172),
    "lt-lv": ("908d833e27a77289c20ff114b9567e45836d33eb7b79af037df649906b7d6991", 36807639),
    "mn": ("4ad0c074a4996f2e7de27a96504b5967fb53dc218b1c701c7c7b34d87f50f295", 36715471),
    "my": ("d0deec7b8c745e5f66424c3b98e745d300b0c5f881372a040216dfcbdffda7ce", 35838550),
    "nl-sv-no-da-is-af": ("f3953e13b986071c11fc333ae6d9ca973fc0a67e9364fb5203e4ac7082e8d234", 38278216),
    "pl-cs-sk": ("571550b959e5214de3d8426db75cf108eda63bb532795200c32f0838fbb91849", 31813790),
    "ro-sq": ("3ded1e7a2330cf38ebabbf1521d90f91ab6f3c32fbf01be009910fc190546d91", 36809390),
    "ta-te-kn-ml": ("650a602c38c3472f0edc7aed79419fa059dc1b8887dc2e49e2333503add04853", 38749394),
    "tg": ("33eaf337b15c98673606e8865be06aa5847c329aed16fd623ac80cdf46592785", 36742404),
    "th-lo": ("eb8454822468b5d6b84846cd51ad92b1714278d435cefb818f8b43de68916e5c", 36804890),
    "tk": ("17c8a03f92f6a80f3d20536fea81b685b8fe801f7b2226c767cf0f27fb27c967", 36778359),
    "tr-az": ("84120b4649fa4d0d44888ef149d03cac9e4cdfd895d3dd17739f07cc63c85f67", 31313514),
    "tt-ba": ("ef115fb5378a2dfed47504c39383fb64a57561fdc417044e1732a2959b7feb7c", 37754690),
    "uz": ("525696fb30a35ca5adb5615faec55553f451b9c2aa5401b33fa15bec2ae833b6", 34192850),
    "vi": ("3181dd5e2382c447fb09e204b90dd43f5cf93d44dab32ee20bb2b162cee139bb", 36794081),
    "yue": ("8e7cce5aed5c546930259bb7f0eb5073b72194c2a403775b5b30e00c32fec29e", 39728127),
    "zh": ("5c381dab6ed388ac485c957835e3fe0d67edaebf00c98163b0666dabab478eea", 37248441),
}


PAUSES = (1, 2, 4, 8, 15)            # seconds before another try, as long as nothing comes
CURL_NO_RESUME = (33, 36)            # the server cannot go on in the middle
GONE = re.compile(r"error: (401|403|404|410)\b")  # Hugging Face says 401 when there is no such place any more


def folder() -> Path:
    return config.home() / "voice"


def _files(language: str) -> dict[str, tuple[str, int]]:
    pack = next((name for name in PACKS if language in name.split("-")), None)
    if not pack:
        raise Refused("unknown_language", f"There is no speech model for {language!r}.", allowed=languages())
    return {**COMMON, f"{pack}.tzf.gz": PACKS[pack]}


def languages() -> list[str]:
    return sorted({code for name in PACKS for code in name.split("-")})


class Voice:
    """One download at a time, in the background."""

    def __init__(self):
        self._lock = threading.Lock()
        self._busy: dict | None = None   # {language, files}
        self._error: str | None = None

    def state(self, language: str = "en") -> dict:
        files = _files(language)
        have = {name: size for name, (_, size) in files.items() if (folder() / name).is_file()}
        with self._lock:
            busy = bool(self._busy and self._busy["language"] == language)
            error = self._error
        done = sum(have.values()) + sum(_size(_part(folder() / name)) for name in files if name not in have)
        kept = [{"pack": pack, "languages": pack.split("-"), "bytes": size} for pack, (_, size) in PACKS.items() if _model(pack).is_file()]
        return {"language": language, "languages": languages(), "kept": kept, "ready": len(have) == len(files), "downloading": busy, "error": error,
                "bytes": sum(size for _, size in files.values()), "done": done,
                "pack": next(name for name in files if name.endswith(".tzf.gz"))}

    def fetch(self, language: str) -> dict:
        files = _files(language)
        with self._lock:
            if self._busy and self._busy["language"] != language:
                raise Refused("busy", "Another speech model is being downloaded.", 409, next="Try again when it is done.")
            if not self._busy:
                self._busy, self._error = {"language": language}, None
                threading.Thread(target=self._run, args=(files,), daemon=True).start()
        return self.state(language)

    def remove(self, pack: str) -> dict:
        if pack not in PACKS:
            raise Refused("not_found", "There is no such speech model.", 404)
        with self._lock:
            if self._busy:
                raise Refused("busy", "A speech model is being downloaded.", 409, next="Try again when it is done.")
            _model(pack).unlink(missing_ok=True)
            if not any(_model(other).is_file() for other in PACKS):         # the engine is of no use alone
                for name in COMMON:
                    (folder() / name).unlink(missing_ok=True)
        return self.state()

    def _run(self, files: dict) -> None:
        error = None
        try:
            folder().mkdir(parents=True, exist_ok=True, mode=0o700)
            for name, (digest, size) in files.items():
                if not (folder() / name).is_file():
                    places = [ENGINE if name.endswith(".wasm") else MODELS, *([SPARE] if name in COMMON or name == _model(SPARED).name else [])]
                    _download([place + name for place in places], folder() / name, digest, size)
        except (OSError, RuntimeError) as problem:
            error = str(problem)
        with self._lock:
            self._busy, self._error = None, error

    @staticmethod
    def file(name: str) -> Path:
        """Only the names listed here, so a request cannot reach another file."""
        path = folder() / name
        if name not in COMMON and name.removesuffix(".tzf.gz") not in PACKS or not path.is_file():
            raise Refused("not_found", "No such file.", 404)
        return path


def _model(pack: str) -> Path:
    return folder() / f"{pack}.tzf.gz"


def _part(target: Path) -> Path:
    return target.with_name(target.name + ".part")


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _download(places: list[str], target: Path, digest: str, size: int) -> None:
    problem = None
    for url in places:
        try:
            return _fetch(url, target, digest, size)
        except RuntimeError as error:
            problem = problem or error
    raise problem


def _fetch(url: str, target: Path, digest: str, size: int) -> None:
    """With curl, which trusts the certificates of the system; Python often has none of its own. What a broken connection
    left is kept, and the next try goes on from there, also after a restart."""
    curl = shutil.which("curl") or "/usr/bin/curl"
    part, problem, pauses = _part(target), "", list(PAUSES)
    while True:
        before = _size(part)
        if before < size:
            done = subprocess.run([curl, "--fail", "--silent", "--show-error", "--location", "--proto", "=https", "--proto-redir", "=https",
                                   "--connect-timeout", "20", "--max-time", "900", "--speed-limit", "1000", "--speed-time", "20",
                                   "--max-filesize", str(size), "--continue-at", "-", "--output", str(part), url],
                                  capture_output=True, text=True)
            problem = f"The speech model could not be downloaded: {done.stderr.strip()[-200:] or 'curl failed'}" if done.returncode else ""
            if GONE.search(done.stderr):
                raise RuntimeError(problem)
            if done.returncode in CURL_NO_RESUME:
                part.unlink(missing_ok=True)
        if not problem:
            if _digest(part) == digest:
                part.chmod(0o600)
                os.replace(part, target)
                return
            part.unlink(missing_ok=True)
            problem = f"{target.name} is not the file that was expected, so it was not kept."
        if _size(part) > before:                            # it goes forward, so the patience starts anew
            pauses = list(PAUSES)
        if not pauses:
            raise RuntimeError(problem)
        time.sleep(pauses.pop(0))
        problem = ""


def _digest(path: Path) -> str:
    found = hashlib.sha256()
    with open(path, "rb") as data:
        while block := data.read(1 << 20):
            found.update(block)
    return found.hexdigest()
