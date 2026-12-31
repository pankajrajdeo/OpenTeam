"""OpenTeam.app: a window, a menu bar item and notices for the running program, built on this Mac.

It holds no program of its own and no token. launchd keeps the daemon; the app asks `openteam open`
for a one-time link. Built here with `swiftc`, so nothing is downloaded and no Apple account is needed.
"""
from __future__ import annotations

import hashlib
import os
import platform
import plistlib
import shutil
import sys
import tempfile
from pathlib import Path

from .. import __version__
from . import config, install

BUNDLE = "com.openteam.app"
SOURCES = Path(__file__).resolve().parent / "macapp"
ICON = Path(__file__).resolve().parent.parent / "web" / "assets" / "icon-512.png"
NO_SWIFT = ("The app is built on this Mac and needs Apple's command line tools. Run `xcode-select --install`, then "
            "`openteam app install` again. Until then `openteam open` shows the page in your browser.")


def path() -> Path:
    return Path.home() / "Applications" / "OpenTeam.app"


def info(app: Path) -> dict | None:
    """The Info.plist of an app that we built, else None."""
    try:
        found = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None
    return found if found.get("CFBundleIdentifier") == BUNDLE else None


def compiler() -> list[str] | None:
    if os.environ.get("OPENTEAM_SWIFTC"):   # a stand-in, for tests
        return [os.environ["OPENTEAM_SWIFTC"]]
    # /usr/bin/swiftc is there on every Mac and only opens an installer when the tools are not.
    if sys.platform != "darwin" or install._run(["xcode-select", "--print-path"]).returncode:
        return None
    return ["xcrun", "swiftc"]


def settings() -> dict:
    """What is written into the app: how it starts the command line program."""
    env = {"OPENTEAM_HOME": str(config.home())}
    if os.environ.get("OPENTEAM_PORT"):
        env["OPENTEAM_PORT"] = os.environ["OPENTEAM_PORT"]
    made_from = hashlib.sha256(b"".join(file.read_bytes() for file in sorted(SOURCES.glob("*.swift")))).hexdigest()[:16]
    return {"OpenTeamCommand": install.command("open", "--no-browser"), "OpenTeamEnvironment": env, "OpenTeamSources": made_from}


def build(app: Path, name: str, ident: str, more: dict) -> None:
    """Compile into a folder of its own and put it in place only when all went well."""
    swiftc = compiler()
    if not swiftc:
        raise install.InstallError(NO_SWIFT)
    app.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=app.parent, prefix=".openteam-app-") as scratch:
        fresh = Path(scratch) / app.name
        programs, resources = fresh / "Contents" / "MacOS", fresh / "Contents" / "Resources"
        programs.mkdir(parents=True)
        resources.mkdir()
        done = install._run([*swiftc, "-O", "-target", f"{platform.machine()}-apple-macos12.0", "-o", str(programs / "OpenTeam"),
                             *sorted(map(str, SOURCES.glob("*.swift")))], timeout=600)
        if done.returncode:
            raise install.InstallError(f"the app could not be compiled:\n{done.stderr.strip()[-1500:]}")
        if swiftc[0] == "xcrun":
            _as_new(programs / "OpenTeam")
        _icon(Path(scratch), resources / "icon.icns")
        (fresh / "Contents" / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleName": name, "CFBundleDisplayName": name, "CFBundleIdentifier": ident, "CFBundleExecutable": "OpenTeam",
            "CFBundlePackageType": "APPL", "CFBundleShortVersionString": __version__, "CFBundleVersion": __version__,
            "CFBundleIconFile": "icon", "LSMinimumSystemVersion": "12.0", "NSHighResolutionCapable": True,
            "LSMultipleInstancesProhibited": True, "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
            "NSMicrophoneUsageDescription": f"{name} listens only while you dictate a message. The words are written "
                                            "on this computer, and no sound is kept.",
            "NSDownloadsFolderUsageDescription": f"{name} saves the files that you download here.", **more}))
        if shutil.which("codesign"):
            signed = install._run(["codesign", "--force", "--sign", "-", str(fresh)])
            if signed.returncode:
                raise install.InstallError(f"the app could not be signed: {signed.stderr.strip()[-500:]}")
        shutil.rmtree(app, ignore_errors=True)
        fresh.rename(app)


def _as_new(program: Path) -> None:
    """WebKit switches newer parts of the web off for a program that was built with tools older than macOS 14,
    among them the popovers that the page uses. So such a program says that it was built with those of 14."""
    sdk = install._run(["xcrun", "--show-sdk-version"]).stdout.strip()
    if sdk.split(".")[0].isdigit() and int(sdk.split(".")[0]) < 14:
        marked = program.with_name("marked")
        done = install._run(["xcrun", "vtool", "-set-build-version", "macos", "12.0", "14.0", "-replace",
                             "-output", str(marked), str(program)])
        if done.returncode:
            raise install.InstallError(f"the app could not be prepared: {done.stderr.strip()[-500:]}")
        marked.replace(program)


def _icon(scratch: Path, target: Path) -> None:
    """Without these tools the app has the plain icon of macOS."""
    if not (shutil.which("sips") and shutil.which("iconutil") and ICON.is_file()):
        return
    images = scratch / "icon.iconset"
    images.mkdir()
    for size, file in ((16, "16x16"), (32, "16x16@2x"), (32, "32x32"), (64, "32x32@2x"), (128, "128x128"),
                       (256, "128x128@2x"), (256, "256x256"), (512, "256x256@2x"), (512, "512x512")):
        install._run(["sips", "-z", str(size), str(size), str(ICON), "--out", str(images / f"icon_{file}.png")])
    install._run(["iconutil", "--convert", "icns", "--output", str(target), str(images)])


def add(dry: bool = False) -> int:
    app = path()
    if app.exists() and not info(app):
        raise install.InstallError(f"{app} is another program; move it away first")
    if not install.script().exists():
        raise install.InstallError("run `openteam install` first")
    install._say(dry, f"build {app}")
    if not dry:
        install._plain(dry, "Building the Mac app, about a minute")
        there = app.exists()
        build(app, "OpenTeam", BUNDLE, settings())
        if there:
            print("The app is new. If it is open, quit it and open it again.")
    return 0


def show() -> bool:
    """Opens the app, only in the home of the person who asks: a trial has another one."""
    if sys.platform != "darwin":
        return False
    import pwd
    if not info(path()) or Path.home() != Path(pwd.getpwuid(os.getuid()).pw_dir):
        return False
    return install._run(["/usr/bin/open", str(path())]).returncode == 0


def current(found: dict) -> bool:
    return found.get("CFBundleShortVersionString") == __version__ and all(found.get(k) == v for k, v in settings().items())


def refresh(dry: bool = False) -> None:
    """For `openteam install`: an app that is there follows a new version. A failure stops nothing else."""
    found = info(path())
    if found and not current(found):
        try:
            add(dry)
        except install.InstallError as error:
            print(f"The app stays as it was. {error}", file=sys.stderr)


def remove(dry: bool = False) -> int:
    app, library = path(), Path.home() / "Library"
    if not info(app):
        return 0
    install._say(dry, f"remove {app}")
    if dry:
        return 0
    shutil.rmtree(app)
    (library / "LaunchAgents" / f"{BUNDLE}.login.plist").unlink(missing_ok=True)
    for folder in ("WebKit", "Caches", "HTTPStorages"):   # what the window kept of the page
        shutil.rmtree(library / folder / BUNDLE, ignore_errors=True)
    (library / "HTTPStorages" / f"{BUNDLE}.binarycookies").unlink(missing_ok=True)
    return 0


def check():
    """For doctor: (ok, what, how to fix), only where an app can be."""
    found = info(path())
    if found:
        yield ((True, f"the app is at {path()}", "") if current(found)
               else (False, f"the app at {path()} is of another version or setup", "run `openteam app install`"))
    elif sys.platform == "darwin":
        yield None, "there is no OpenTeam app", "optional: `openteam app install`"
