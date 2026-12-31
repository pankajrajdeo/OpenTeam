#!/bin/sh
# Sets up OpenTeam: gets uv (which brings its own Python), installs OpenTeam with it, starts it (on Linux as a user service of systemd), and on a Mac builds the app.
# Where none of the programs it works with is there, it asks which subscription you have and runs that maker's own installer.
# It needs no administrator password. `sh install.sh --dry-run` only says what it would do; `--verbose` shows every step.
set -eu

WHAT="openteam${OPENTEAM_FROM:+ @ $OPENTEAM_FROM}"      # the newest release on PyPI, or what the variable names
DRY=""
VERBOSE=""

say() { printf '%s\n' "$*"; }

# Runs something without a word, unless it goes wrong or --verbose was given. It never reads this script or waits for a key.
run() {
    if [ -n "$DRY" ]; then say "would run: $*"; return; fi
    if [ -n "$VERBOSE" ]; then "$@" </dev/null; return; fi
    if "$@" >"$work/said" 2>&1 </dev/null; then return; else code=$?; fi
    tail -n 12 "$work/said"
    return "$code"
}

# Fetches a script whole before a line of it runs. A page instead of a script, as some networks answer, is not run.
fetch() {
    if ! curl -fsSL --proto '=https' -o "$work/script" "$1" </dev/null; then
        say "$1 could not be fetched. Check the internet connection, then run this again."
        exit 1
    fi
    case "$(head -c 2 "$work/script")" in
        '#!') ;;
        *) say "$1 did not answer with an installer. A company network may block it, or it is not offered in your country."; exit 1 ;;
    esac
}

# The makers' own installers, each as its documentation gives it (read on 31 December 2026). All three install into the home folder:
# no administrator password, no Homebrew, no Node. The page offers the same ones: `installer` in src/openteam/agents/adapters/.
maker() {
    case "$1" in
        claude)      # https://code.claude.com/docs/en/setup: curl -fsSL https://claude.ai/install.sh | bash
            label="Claude Code" by="Anthropic" address="https://claude.ai/install.sh" shell=bash ;;
        codex)       # https://learn.chatgpt.com/docs/codex/cli: curl -fsSL https://chatgpt.com/codex/install.sh | sh
            label="Codex" by="OpenAI" address="https://chatgpt.com/codex/install.sh" shell=sh ;;
        agy)         # https://antigravity.google/docs/getting-started?tab=cli: curl -fsSL https://antigravity.google/cli/install.sh | bash
            label="Antigravity" by="Google" address="https://antigravity.google/cli/install.sh" shell=bash ;;
    esac
}

# Reads one line from the person into $answer, also while this script itself comes through a pipe.
ask() {
    printf '%s ' "$1"
    if [ -t 0 ]; then read -r answer || answer=""; else read -r answer </dev/tty || answer=""; fi
}

# None of the programs is here: which one can the person use, and may it be installed?
get_a_program() {
    say "OpenTeam works with the AI subscription you already have, and the program for it is not on this computer yet."
    if [ ! -t 0 ] && ! (: </dev/tty) 2>/dev/null; then
        say "Nobody can be asked here. Install one of these, then run this again:"
        for one in claude codex agy; do maker "$one"; say "  $label  curl -fsSL $address | $shell"; done
        exit 1
    fi
    say "Which one do you pay for?"
    say "  1  Claude"
    say "  2  ChatGPT"
    say "  3  Google AI"
    while :; do
        ask "Type 1, 2 or 3, or only press Return to stop:"
        case "$answer" in
            1) program=claude; break ;;
            2) program=codex; break ;;
            3) program=agy; break ;;
            "") say "Nothing was installed."; exit 1 ;;
        esac
    done
    maker "$program"
    say "The program for it is $label. $by's own installer puts it into your home folder: $address"
    ask "Install $label now? Type y for yes:"
    case "$answer" in
        y | Y | yes | Yes | YES) ;;
        *) say "Nothing was installed. You can run this again at any time."; exit 1 ;;
    esac
    say "Installing $label. This can take a few minutes."
    if [ -n "$DRY" ]; then say "would run: the installer from $address"; return; fi
    fetch "$address"
    if ! run env CODEX_NON_INTERACTIVE=1 "$shell" "$work/script" || ! command -v "$program" >/dev/null 2>&1; then
        say "$label could not be installed. Try again later, or see what $by says: $address"
        exit 1
    fi
}

# A Mac without Apple's command line tools has no git, which undo, changes and separate copies need. Apple's own installer brings it.
get_apple_tools() {
    [ "$(uname -s)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1 || return 0
    say "Apple's command line tools are not on this Mac. OpenTeam needs them to show and undo what changed."
    if [ -n "$DRY" ]; then say "would ask, then run: xcode-select --install"; return; fi
    if [ ! -t 0 ] && ! (: </dev/tty) 2>/dev/null; then say "Get them later with: xcode-select --install"; return; fi
    ask "Install Apple's tools now? Type y for yes:"
    case "$answer" in
        y | Y | yes | Yes | YES)
            if xcode-select --install >/dev/null 2>&1; then say "Press Install in Apple's window. This goes on meanwhile."
            else say "Apple's installer did not open. Get the tools later with: xcode-select --install"; fi ;;
        *) say "Left out. You can get them later, also with a button on the page." ;;
    esac
}

main() {
    for word in "$@"; do
        case "$word" in
            --dry-run) DRY=1 ;;
            --verbose) VERBOSE=1 ;;
            *) say "This knows --dry-run and --verbose, not $word."; exit 2 ;;
        esac
    done
    case "$(uname -s)" in
        Darwin | Linux) ;;
        MINGW* | MSYS* | CYGWIN*) say "On Windows, OpenTeam runs inside WSL 2: run wsl --install in PowerShell, then paste this line in the Linux window."; exit 1 ;;
        *) say "OpenTeam runs on macOS and Linux, and on Windows inside WSL 2. This is $(uname -s)."; exit 1 ;;
    esac
    if [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ]; then
        say "Run this without sudo. It installs into your own home folder and needs no administrator password."
        exit 1
    fi
    work="$(mktemp -d)"
    trap 'rm -rf "$work"' EXIT

    PATH="$HOME/.local/bin:$PATH:$HOME/.gemini/bin:${OPENTEAM_LOOK_IN-/opt/homebrew/bin:/usr/local/bin}"      # where the page looks too
    found=""
    for program in claude codex agy; do command -v "$program" >/dev/null 2>&1 && found=1; done
    [ -n "$found" ] || get_a_program
    get_apple_tools

    say "Getting OpenTeam"
    if ! command -v uv >/dev/null 2>&1; then      # https://docs.astral.sh/uv/getting-started/installation/
        if [ -n "$DRY" ]; then say "would run: the installer from https://astral.sh/uv/install.sh"; else fetch https://astral.sh/uv/install.sh; run sh "$work/script"; fi
    fi
    # Always the Python of uv: a program in our own name can be made from it, and that is the name in the questions of macOS.
    export UV_PYTHON_PREFERENCE=only-managed
    # Some networks put a certificate of their own in between. The system knows it, uv by itself does not (two names, for older and newer uv).
    export UV_NATIVE_TLS=true UV_SYSTEM_CERTS=true
    run uv tool install --force --python ">=3.11" "$WHAT"
    [ -n "$DRY" ] || PATH="$(uv tool dir --bin):$PATH"
    if [ -n "$DRY" ]; then say "would run: openteam install --open"; return; fi
    openteam install --open ${VERBOSE:+--verbose} </dev/null
}

main "$@"        # at the end, so that a download that broke off runs nothing
