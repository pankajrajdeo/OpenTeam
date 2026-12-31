#!/bin/sh
# Sets up OpenTeam: gets uv (which brings its own Python), installs OpenTeam with it, starts it, and on a Mac builds the app.
# It needs no administrator password. `sh install.sh --dry-run` only says what it would do.
set -eu

FROM="${OPENTEAM_FROM:-https://github.com/pankajrajdeo/OpenTeam/archive/refs/heads/main.tar.gz}"
DRY=""

say() { printf '%s\n' "$*"; }
run() { if [ -n "$DRY" ]; then say "would run: $*"; else "$@"; fi; }

main() {
    [ "${1:-}" = "--dry-run" ] && DRY=1
    case "$(uname -s)" in
        Darwin | Linux) ;;
        *) say "OpenTeam runs on macOS, and on Linux without a promise. This is $(uname -s)."; exit 1 ;;
    esac

    PATH="$HOME/.local/bin:$PATH:$HOME/.gemini/bin"
    found=""
    for agent in claude codex agy; do command -v "$agent" >/dev/null 2>&1 && found="$found $agent"; done
    if [ -z "$found" ]; then
        say "OpenTeam works with Claude Code, Codex and Antigravity, and none of them was found."
        say "Install one, sign in to it with your own plan, and run this again:"
        say "  Claude Code  https://code.claude.com/docs/en/setup"
        say "  Codex        https://developers.openai.com/codex/cli"
        say "  Antigravity  https://antigravity.google"
        exit 1
    fi
    say "Found:$found"

    if ! command -v uv >/dev/null 2>&1; then
        say "Getting uv from astral.sh"
        if [ -n "$DRY" ]; then say "would run: the installer from https://astral.sh/uv/install.sh"; else curl -LsSf https://astral.sh/uv/install.sh | sh; fi
    fi
    run uv tool install --force --python ">=3.11" "openteam @ $FROM"
    run openteam install
    if [ "$(uname -s)" = Darwin ] && xcode-select --print-path >/dev/null 2>&1 && run openteam app install; then
        run open "$HOME/Applications/OpenTeam.app"
        say "OpenTeam is in the Applications folder of your home."
    else
        run openteam open
    fi
    say "If something does not work: openteam doctor"
}

main "$@"        # at the end, so that a download that broke off runs nothing
