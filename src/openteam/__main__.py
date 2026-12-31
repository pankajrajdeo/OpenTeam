"""The `openteam` command. Modules are imported inside each command, so that one which fails to
load (or an optional package that is missing) does not take the others with it."""
from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

if sys.version_info < (3, 11):  # before the imports that need it
    sys.exit(f"OpenTeam needs Python 3.11 or later. This is {sys.version.split()[0]} at {sys.executable}.")

from . import __version__
from .system import config
from .system.client import Failed, get, post, printable, request

LOG_LIMIT = 5_000_000


def clock(at) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(at)) if at else ""


# ---- commands ------------------------------------------------------------------------------------------------

def rotate_logs() -> None:
    """What launchd captures (*.out.log) grows for ever; the daemon's own log rotates itself. Keep one
    older copy. Truncating keeps launchd's open handle good."""
    for log in (config.home() / "logs").glob("*.out.log"):
        try:
            if log.stat().st_size > LOG_LIMIT:
                shutil.copyfile(log, log.with_suffix(".log.1"))
                os.truncate(log, 0)
        except OSError:
            pass


def serve(args):
    from .server import http as server

    def keep_small():
        while True:
            rotate_logs()
            time.sleep(3600)

    threading.Thread(target=keep_small, daemon=True).start()
    return server.main()


def stdio(args):
    from .server import bridge

    return bridge.main()


def install_(args):
    from .agents import adapters
    from .system import install

    folders = {a.name: getattr(args, a.name) for a in adapters.ADAPTERS.values() if a.account_option}
    install.verbose = args.verbose
    if args.command == "uninstall":
        return goodbye(folders, args.dry_run) if args.delete_data else install.uninstall(folders, args.dry_run)
    failed = install.install(folders, args.dry_run, args.now)
    if args.dry_run:
        return failed
    if args.open:
        return first_open()
    print("Ready. `openteam` opens the page.")
    return failed


def goodbye(folders, dry: bool) -> int:
    """`uninstall --delete-data`: a backup of the conversations is made beside the folder first, and nothing is deleted when that fails."""
    from .engine import backup
    from .system import install
    from .system.callers import Refused

    where = config.home().parent
    print(f"This takes OpenTeam off this computer and deletes {config.shown_home()}: conversations, settings, memory and the saved earlier states of your files.\n"
          f"A backup of conversations, settings and memory is made first, in {backup.shown(where)}. Keys and sign-ins are not in it. Your projects are not touched.")
    if dry:
        return install.uninstall(folders, True, delete=True)
    if not sys.stdin.isatty():
        raise Failed("this asks you to confirm; run it in Terminal")
    if install.busy():
        raise Failed("agents are at work. Wait until they are done, then try again.")
    if input("Make the backup and delete everything? [y/N] ").strip().lower() not in ("y", "yes"):
        return print("Nothing was changed.") or 0
    try:
        made = backup.make("before-delete", where=where)
        print(f"Backup saved: {where / made['name']}\nTo bring it back later: openteam restore {where / made['name']}")
    except Refused as error:
        if error.code != "nothing":          # nothing was ever saved: then there is nothing to keep
            raise
    return install.uninstall(folders, False, delete=True)


def backup_(args):
    from .engine import backup

    done = backup.make("manual")
    backup.prune()
    print(f"Saved {backup.shown(backup.folder())}/{done['name']} ({done['size'] / 1_000_000:.1f} MB).")


def restore_(args):
    from .engine import backup
    from .system import install

    if not args.file:
        found = backup.listed()
        print("\n".join(f"{b['name']}  {clock(b['at'])}  {b['size'] / 1_000_000:.1f} MB" for b in found) if found else "There are no backups yet. `openteam backup` makes one.")
        return print(f"They are in {backup.shown(backup.folder())}. `openteam restore NAME` puts one back.") if found else 0
    path = backup.named(args.file)
    print("This puts the conversations and settings of that backup back. What happened since is replaced, after a backup of now is made first.\n"
          "Who may sign in and write stays as it is now.")
    if sys.stdin.isatty() and input("Go on? [y/N] ").strip().lower() not in ("y", "yes"):
        return print("Nothing was changed.") or 0
    if install.health() is not None:                    # it is running: it puts the files back itself, and only when nobody works
        name = path.name if path.parent == backup.folder() else json.load(request("/api/backups/import", timeout=120, body={"path": str(path)}))["name"]
        with request("/api/backups/restore", timeout=900, body={"name": name}) as reply:
            done = json.load(reply)
    else:
        done = backup.restore_offline(str(path))
    print(f"Put back the backup of {clock(done['at'])}." + (f" What was there before is the backup {done['before']}." if done.get("before") else ""))


def reclaim(args):
    from .engine import core, upkeep

    c = core.open_core()
    seen = c.upkeep.reclaim(dry=True, compact=False)
    print(f"The database is {seen['size'] / 1_000_000:.0f} MB. Taking out old output of {seen['steps']} steps in conversations quiet for {upkeep.OLD_DAYS} days, "
          f"{seen['checks']} checks and {seen['news']} old news would free about {seen['freed'] / 1_000_000:.0f} MB. Conversations, answers, changes and failed steps stay.")
    if args.dry_run or (sys.stdin.isatty() and input("Do it, and make the database smaller? [y/N] ").strip().lower() not in ("y", "yes")):
        return print("Nothing was changed.") or 0
    done = c.upkeep.reclaim(dry=False)
    print(f"The database is {done.get('size_after', done['size']) / 1_000_000:.0f} MB now." + (f" {done['why']}" if done["why"] else ""))


def first_open():
    """The end of install.sh: the app where one can be built, else the page in the browser."""
    from .system import app, install, unit

    if not install.ready():
        return print("Now start it with `openteam serve`, and open the page with `openteam open`.")
    if app.compiler():
        try:
            if not app.info(app.path()):      # one that is there was brought up to date by the install
                app.add()
            if app.show():
                return print("Ready. OpenTeam is opening. Later you find it with Command and Space: type OpenTeam.")
        except install.InstallError as error:
            print(f"The Mac app was left out: {error}", file=sys.stderr)
    print("Ready. This machine has no screen, so open the link below from your own." if unit.headless() else
          "Ready. OpenTeam is opening in your browser. Later type `openteam` in Terminal to open it again.")
    show_page(quiet=True)


def begin(args):
    """`openteam` alone: sets it up or updates it after a yes, then opens the page."""
    from .system import install, unit

    if not sys.stdin.isatty():
        return parser().print_help()
    running = (install.health() or {}).get("version")
    if running != __version__:
        what = f"Update OpenTeam from {running} to {__version__}?" if running else "Set up OpenTeam on this computer?"
        print("It starts by itself when you log in, and connects itself with Claude Code, Codex and Antigravity where they are.")
        if input(f"{what} [Y/n] ").strip().lower() not in ("", "y", "yes"):
            return print("Nothing was changed. `openteam install --dry-run` shows each step.")
        install.install()          # a program that it could not be connected with is named, and stops nothing
        if not install.ready():
            return print("Now start it with `openteam serve`, and open the page with `openteam open`.")
        print("Ready." if unit.headless() else "Ready. OpenTeam is opening in your browser.")
        return show_page(quiet=True)
    show_page()


def start(args):
    from .system import install

    return install.start()


def app_(args):
    from .system import app

    return app.add() if args.action == "install" else app.remove()


def doctor(args):
    from .system import install

    failed = install.doctor()
    try:
        took = get("/api/state").get("page_ready_ms")
        if took is not None:
            print(f"ok   the page took {took / 1000:.1f} s to be ready the last time it was opened here")
        refused = install.refused(get("/api/usage")["harnesses"])
    except Failed:
        return failed      # `install.doctor` has said that the daemon does not answer
    for note in refused:
        print(f"FIX  {printable(note)}")
        failed = 1
    return failed


def status(args):
    state = get("/api/state")
    print(f"openteam {state.get('version', __version__)} at {config.url()}")
    rooms = get(f"/api/rooms?limit={args.limit}")
    if not rooms:
        print("No conversations yet.")
    for room in rooms:
        print(printable(f"{room['id']}  {room.get('state') or '-':<11} {clock(room.get('updated_at'))}  "
                        f"{room.get('name', '')}  [{', '.join(room.get('seats') or [])}]"))


def routine(args):
    if args.action == "list":
        found = get("/api/routines")["routines"]
        if not found:
            print("No routines yet. Make one on the page under Routines.")
        for one in found:
            state = "paused" if one["paused"] else f"next {clock(one['next'])}" if one["next"] else "done"
            last = one["history"][0]["state"] if one["history"] else "never ran"
            print(printable(f"{one['id']:>3}  {one['name']:<28} {state:<22} last: {last}"))
        return 0
    if not args.name:
        raise Failed(f"name the routine: openteam routine {args.action} NAME")
    what = "resume" if args.action == "pause" and args.off else args.action
    with request(f"/api/routines/{urllib.parse.quote(args.name, safe='')}/{what}", body={}) as reply:
        done = json.load(reply)
    print(printable(f"Started in conversation {done['room']}." if what == "run" else "Paused." if what == "pause" else "Running again on its times."))
    return 0


def pause_(args):
    on = args.command == "pause"
    post("/api/pause", {"on": on})
    print("Everything is paused. Nothing is lost. `openteam go-on` lets it go on." if on else "It goes on.")


def open_page(args):
    show_page(args.no_browser)


def show_page(no_browser: bool = False, quiet: bool = False) -> None:
    from .engine import core
    from .system import unit

    if unit.headless():       # there is no screen to open it on
        no_browser, quiet = True, False
    link = f"{config.url()}/#code={core.open_core().login_code()}"
    if not quiet:
        print(f"{link}\nThe link works once, for ten minutes.")
    if not no_browser:
        unit.browse(link)


def describe(event: dict) -> str | None:
    data, kind = event.get("data") or {}, event.get("type")
    if kind in ("message", "notice"):
        if "sender" in data:
            return f"{data['sender']} ({data.get('kind')}): {data.get('text', '')}"
        return str(data.get("text") or data)
    if kind == "turn":
        error = f": {data['error']}" if data.get("error") else ""
        return f"  {data.get('seat')} {data.get('state')}{error}"
    if kind == "run":
        extra = data.get("question") or data.get("summary") or ""
        return f"work {data.get('run')} {data.get('state')}" + (f": {extra}" if extra else "")
    return None


def follow(path: str, last: int | None = None):
    """Events from the stream, reconnecting where it broke off."""
    while True:
        headers = {"Last-Event-ID": str(last)} if last is not None else {}
        try:
            with request(path, headers, timeout=60) as stream:
                for raw in stream:
                    line = raw.decode("utf-8", "replace").rstrip("\r\n")
                    if line.startswith("id:"):
                        last = int(line[3:])
                    elif line.startswith("data:"):
                        yield json.loads(line[5:])
        except (OSError, Failed):
            if last is None:
                raise
        time.sleep(2)


def watch_(args):
    from .system import watch

    return watch.run(get, printable, args.room, args.once)


def tail(args):
    path = f"/api/events?after=0&room={args.room}" if args.room else "/api/events"
    if args.room:
        get(f"/api/rooms/{args.room}")  # a wrong id fails here instead of waiting for ever
    try:
        for event in follow(path):
            line = describe(event)
            if line:
                print(printable(f"{'' if args.room else str(event.get('room')) + '  '}{line}"), flush=True)
    except KeyboardInterrupt:
        pass


def export(args):
    data = get(f"/api/rooms/{args.room}")
    if args.json:
        print(json.dumps(data, indent=1))
        return
    room = data.get("room") or {}
    print(printable(f"# {room.get('name', args.room)}\n\nConversation {args.room}, {room.get('cwd', '')}\n"))
    for seat in data.get("seats") or []:
        print(printable(f"- {seat['name']}: {seat['harness']} {seat.get('model') or ''}".rstrip()))
    for message in data.get("messages") or []:
        print(printable(f"\n## {message['sender']} ({message['kind']}) {clock(message.get('at'))}\n\n"
                        f"{message['text']}"))


def hours(value: str) -> float:
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([mhd])", value)
    if not match:
        raise argparse.ArgumentTypeError("use a time such as 30m, 8h or 2d")
    return float(match.group(1)) * {"m": 1 / 60, "h": 1, "d": 24}[match.group(2)]


def grant(args):
    """Only here, on the machine: no front door can give itself write access."""
    from .engine import core

    c = core.open_core()
    if not args.project:
        for g in c.grants():
            print(f"{g['project']}  {g['door']}  {'write' if g['write'] else 'read'}  until {clock(g['expires'])}")
    elif args.revoke:
        print(f"revoked {c.revoke(args.project, args.door)}")
    elif not args.write:
        raise Failed("reading needs no grant; add --write to allow writing")
    else:
        g = c.grant(args.project, args.door, write=True, hours=args.expires)
        print(f"{args.door} may write in {args.project} until {clock(g.get('expires'))}")


def share(args):
    from .engine import core
    from .system.callers import OWNER

    done = core.open_core().share_room(OWNER, args.room, not args.off, args.door)
    print(f"{args.room} is " + ("no longer shared" if args.off else f"shared with {config.app_name(done['door'])}"))


def team_(args):
    if args.action == "list":
        for team in get("/api/groups"):
            who = ", ".join(f"{m['name']} ({' '.join(filter(None, [m['harness'], m.get('model')]))}, {m['part']})" for m in team["members"])
            print(printable(f"{team['name']}  {team['about'] or ''}\n  {who}" + (f"\n  {team['problem']}" if team["problem"] else "")))
        return
    if not args.name or not args.task:
        raise Failed('name the group and its task: openteam group run NAME "task"')
    found = next((t["name"] for t in get("/api/groups") if t["name"].lower() == args.name.lower()), None)
    if not found:
        raise Failed(f"there is no group {args.name!r}; `openteam group list` shows them")
    ident = str(uuid.uuid4())
    done = post("/api/thread", {"origin_ref": f"web:{ident}", "text": args.task, "to": [found], "project": args.project, "access": args.access if args.project else None,
                                "request_id": ident})
    print(f"{found} works on it: {done['room']}\nFollow it with `openteam tail {done.get('team_room', done['room'])}`, or on the page: {config.url()}/#room={done['room']}")


def prune(args):
    from .engine import core

    print(f"removed {core.open_core().prune(args.days)} conversations idle for {args.days} days or more")


def delete(args):
    from .engine import core

    c = core.open_core()
    for room in args.room:
        c.delete_room(room)
        print(f"deleted {room}")


def chat_(args):
    from .system import install

    app = importlib.import_module(f"openteam.channels.{args.command}")
    if args.action == "on":
        install.chat_on(args.command, args.dry_run)
    elif args.action == "off":
        install.chat_off(args.command, args.dry_run)
    elif args.action == "status":
        for key, value in app.link_status().items():
            print(f"{key}: {value if isinstance(value, str) else 'yes' if value else 'no'}")
        if args.command == "teams":
            print("\n" + app.LIMITS)
    elif args.action == "setup":
        if Path(sys.prefix).resolve() == install.venv().resolve():
            install.ensure_sdk(args.command)
        app.setup()
    else:
        app.run()


def remote_(args):
    from .engine.core import open_core
    from .server import remote

    if args.action == "on":
        done = remote.turn_on()
        print(f"Ran: {done['command']}\nPhone access is on: {done['url']}\n"
              "Next: open `openteam open`, then Settings > Phone and chat apps > Your phone, and show a code to pair your phone.")
    elif args.action == "off":
        done = remote.turn_off()
        print("\n".join(filter(None, [f"Ran: {done['command']}" if done.get("command") else "", done.get("note"), "Phone access is off."])))
    else:
        now = remote.status()
        print(f"Phone access is {'on' if now['on'] else 'off'}." + (f" Address: {now['url']}" if now["on"] and now["url"] else ""))
        if now["problem"]:
            print(f"{now['problem']} {now['next'] or ''}".strip())
        for d in remote.devices(open_core()):
            print(printable(f"  {d['id']}  {d['name']}  paired {clock(d['paired'])}  last used {clock(d['seen'])}"))


def desk_(args):
    from .crew import desk
    return desk.cli(args)


HELP = """People and coding agents as one team.

  openteam              set it up, bring it up to date, or open the page
  openteam doctor       say what is wrong, and what to do about it
  openteam app install  build the Mac app: the page in a window of its own
  openteam uninstall    take it off this computer; your conversations stay

Everything else is on the page. `openteam --help-all` lists every command.
"""


class Short(argparse.ArgumentParser):
    """`--help` names the few commands that a person needs."""

    def format_help(self) -> str:
        return HELP

    def format_all(self) -> str:
        return super().format_help()


class HelpAll(argparse.Action):
    def __call__(self, parser, *_):
        parser._print_message(parser.format_all(), sys.stdout)
        parser.exit()


def parser() -> argparse.ArgumentParser:
    from .agents import adapters

    top = Short(prog="openteam", usage="openteam [COMMAND]", description="People and coding agents as one team. Without a command: set it up, or open the page.")
    top.add_argument("--help-all", action=HelpAll, nargs=0, help="list every command")
    top.add_argument("--version", action="version", version=__version__)
    top.set_defaults(run=begin)
    commands = top.add_subparsers(dest="command", metavar="COMMAND", prog="openteam", parser_class=argparse.ArgumentParser)

    def add(name, run, help_text):
        sub = commands.add_parser(name, help=help_text, description=help_text)
        sub.set_defaults(run=run)
        return sub

    add("serve", serve, "run OpenTeam in the foreground")
    add("stdio", stdio, "the MCP bridge that clients start")
    for name, text in (("install", "install and register with the clients found"),
                       ("uninstall", "undo install; conversations are kept")):
        sub = add(name, install_, text)
        for a in adapters.ADAPTERS.values():
            if a.account_option:
                sub.add_argument(f"--{a.account_option}", dest=a.name, action="append", default=[], metavar="DIR",
                                 help=f"another {a.account_var} to register with (repeatable)")
        sub.add_argument("--dry-run", action="store_true", help="only say what would be done")
        sub.add_argument("--verbose", action="store_true", help="say every step, with its files and folders")
        if name == "uninstall":
            sub.add_argument("--delete-data", action="store_true", help="also delete conversations and settings, after a backup of them")
        if name == "install":
            sub.add_argument("--open", action="store_true", help="then build the Mac app where that is possible, and open it")
            sub.add_argument("--now", action="store_true", help="restart even while agents are working")
    add("start", start, "start OpenTeam again when it does not answer")
    add("backup", backup_, "save a backup of conversations, settings and memory now")
    add("restore", restore_, "put a backup back, or list them").add_argument("file", nargs="?", metavar="BACKUP")
    add("reclaim", reclaim, "take old output out of the database and make it smaller").add_argument("--dry-run", action="store_true", help="only say what would be freed")
    add("pause", pause_, "pause everything: what is at work, routines and channel agents")
    add("go-on", pause_, "let everything that was paused go on")
    add("app", app_, "the OpenTeam app for this Mac: a window, a menu bar item and notices").add_argument("action", choices=["install", "remove"])
    add("status", status, "whether OpenTeam answers, and recent conversations").add_argument("--limit", type=int, default=15)
    add("doctor", doctor, "check the installation and say how to fix it")
    add("open", open_page, "open the web page, signed in").add_argument("--no-browser", action="store_true")
    sub = add("watch", watch_, "see a conversation at work: each member, its sub-agents and what they do now")
    sub.add_argument("room", nargs="?", metavar="ID", help="a conversation id from `openteam status`; without one, the latest that is at work")
    sub.add_argument("--once", action="store_true", help="print it once and end")
    add("tail", tail, "follow a conversation, or everything new").add_argument("room", nargs="?", metavar="ID")
    sub = add("export", export, "print a conversation as Markdown")
    sub.add_argument("room", metavar="ID")
    sub.add_argument("--json", action="store_true")
    sub = add("grant", grant, "allow the web page or a chat app to write in a project for a while")
    sub.add_argument("--project")
    sub.add_argument("--write", action="store_true")
    sub.add_argument("--door", choices=["web", *config.CHATS], default="slack")
    sub.add_argument("--expires", type=hours, default=8.0, metavar="TIME", help="30m, 8h (default) or 2d")
    sub.add_argument("--revoke", action="store_true")
    sub = add("share", share, "show a conversation in Slack, Microsoft Teams or Telegram")
    sub.add_argument("room", metavar="ID")
    sub.add_argument("--door", choices=config.CHATS, help="which one; default: the one that is on")
    sub.add_argument("--off", action="store_true")
    sub = add("routine", routine, "tasks that run by themselves")
    sub.add_argument("action", choices=["list", "run", "pause"])
    sub.add_argument("name", nargs="?")
    sub.add_argument("--off", action="store_true", help="with pause: let it run again")
    add("remote", remote_, "use the page from a phone, over Tailscale").add_argument("action", choices=["on", "off", "status"])
    sub = add("desk", desk_, "channel agents: list them, switch them on or off, check them")
    sub.add_argument("action", choices=["list", "on", "off", "check"])
    sub.add_argument("name", nargs="?")
    about = "list your groups, or give one a task"
    groups = add("group", team_, about)
    older = commands.add_parser("team", description=about)      # the older name: it works and is not listed
    older.set_defaults(run=team_)
    for sub in (groups, older):
        sub.add_argument("action", choices=["list", "run"])
        sub.add_argument("name", nargs="?")
        sub.add_argument("task", nargs="?")
        sub.add_argument("--project", help="the project it works in; without one it reads no files")
        sub.add_argument("--access", choices=["read", "ask", "write"], default="read",
                         help="read (default): Read only. ask: Ask before changes, on the page. write: Work without asking, for its working member")
    add("prune", prune, "remove old conversations").add_argument("--days", type=int, default=30)
    add("delete", delete, "delete conversations").add_argument("room", nargs="+", metavar="ID")
    for name, text in (("slack", "talk to your team from Slack"), ("teams", "talk to your team from Microsoft Teams (a preview)"),
                       ("telegram", "talk to your team from Telegram")):
        sub = add(name, chat_, text)
        sub.add_argument("action", choices=["setup", "on", "off", "status", "run"])
        sub.add_argument("--dry-run", action="store_true")
    return top


def main(argv=None) -> None:
    args = parser().parse_args(argv)         # `--version` and `--help` end here, on every system
    if sys.platform == "win32":
        sys.exit("On Windows, OpenTeam runs inside WSL 2: run `wsl --install`, then use the Linux install line there.")
    try:
        code = args.run(args)
    except (KeyboardInterrupt, EOFError):
        code = 130
    except Exception as error:
        # our own errors carry a message for the person; anything else is a bug and keeps its traceback
        message = getattr(error, "message", None) or (
            str(error) if type(error).__name__ in ("Failed", "InstallError", "ConfigError") else None)
        if not message:
            raise
        print(f"openteam: {message}", file=sys.stderr)
        next_step = getattr(error, "next", None)
        if next_step:
            print(next_step, file=sys.stderr)
        code = 1
    sys.exit(code if isinstance(code, int) else 0)


if __name__ == "__main__":
    main()
