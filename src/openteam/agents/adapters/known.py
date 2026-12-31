"""The agents that OpenTeam knows by name and that speak the Agent Client Protocol. A person adds one with a press; OpenTeam installs none.

Each command and install line was compared on 2026-12-30 with the registry of the protocol
(https://cdn.agentclientprotocol.com/registry/v1/latest/registry.json) and with the maker's own page, which is `source`. `tested` is a
version that did real turns inside our fence. `started` is one of which only the start was seen, without an account. The others were
never run here."""
from __future__ import annotations

import json
from typing import NamedTuple


class Known(NamedTuple):
    label: str
    about: str
    site: str
    source: str
    install: str | None         # the maker's own line. It is shown, never run
    command: tuple              # what starts it as an ACP agent
    own: tuple                  # its folders, below the home folder: sessions, sign-in, logs. "data:x" is x in each of the usual places
    sign_in: str                # how to sign in, as the end of "To sign in, ..."
    tested: str | None = None
    started: str | None = None
    env: dict = {}              # what every turn of it needs
    mac: str | None = None      # why it does not start inside the fence of a Mac
    asking: dict | None = None  # what makes it ask before each step. None: not known, so it never works where the person is asked first


ASK = {**dict.fromkeys(("*", "bash", "shell", "edit", "write", "patch", "webfetch", "websearch", "task", "external_directory"), "ask"), "execute": "deny"}

KNOWN = {
    "opencode": Known(
        "OpenCode", "Open source, with models of many makers, some of them free", "https://opencode.ai", "https://opencode.ai/docs/",
        "curl -fsSL https://opencode.ai/v2/install | bash", ("opencode", "acp"), ("data:opencode",), "run `opencode auth login` in a terminal",
        tested="2.7.0", env={"OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_PROJECT_CONFIG": "1"},
        # version 1 reads the first, version 2 the second. `execute` runs a script that calls the other tools, and asks for none of them
        asking={"OPENCODE_PERMISSION": json.dumps(ASK), "OPENCODE_CONFIG_CONTENT": json.dumps({"permission": ASK})}),
    "gemini-cli": Known(
        "Gemini CLI", "Google’s open source agent, for API keys and company licences. A personal Google plan uses Antigravity", "https://geminicli.com", "https://github.com/google-gemini/gemini-cli",
        "npm install -g @google/gemini-cli", ("gemini", "--acp"), (".gemini",), "run `gemini` in a terminal and choose a way there", started="0.74.1"),
    "cursor": Known(
        "Cursor", "The agent of the Cursor editor, with your Cursor plan", "https://cursor.com/cli", "https://cursor.com/install",
        "curl https://cursor.com/install -fsS | bash", ("cursor-agent", "acp"), (".cursor", ".config/cursor"), "run `cursor-agent login` in a terminal. A login that it keeps in the keychain does not reach it here"),
    "copilot": Known(
        "GitHub Copilot", "GitHub’s agent, with your Copilot plan", "https://github.com/features/copilot/cli", "https://github.com/github/copilot-cli",
        "npm install -g @github/copilot", ("copilot", "--acp"), (".copilot", "data:copilot"), "give it COPILOT_GITHUB_TOKEN here. Its usual login is in the keychain, which stays closed to it"),
    "goose": Known(
        "goose", "Open source, by Block, with models of many makers", "https://block.github.io/goose", "https://github.com/block/goose",
        "brew install block-goose-cli", ("goose", "acp"), ("data:goose",), "run `goose configure` in a terminal and choose not to store the key in the keyring, which stays closed to it"),
    "pi": Known(
        "Pi", "A small open source agent, through its ACP adapter", "https://pi.dev", "https://github.com/svkozak/pi-acp",
        "npm install -g @earendil-works/pi-coding-agent pi-acp", ("pi-acp",), (".pi",), "run `pi-acp --terminal-login` in a terminal", started="0.0.36"),
    "deepagents": Known(
        "Deep Agents", "LangChain’s open source agent", "https://docs.langchain.com/oss/javascript/deepagents/overview", "https://docs.langchain.com/oss/javascript/deepagents/acp",
        "npm install -g deepagents-acp", ("deepagents-acp",), (".deepagents",),
        "give it ANTHROPIC_API_KEY or OPENAI_API_KEY here", started="0.1.48"),
    "qwen": Known(
        "Qwen Code", "Alibaba’s open source agent", "https://qwenlm.github.io/qwen-code-docs/en/users/overview", "https://github.com/QwenLM/qwen-code",
        "npm install -g @qwen-code/qwen-code@latest", ("qwen", "--acp"), (".qwen",), "run `qwen` in a terminal and enter `/auth`", started="0.35.1"),
    "kimi": Known(
        "Kimi Code", "Moonshot AI’s agent", "https://moonshotai.github.io/kimi-code/", "https://github.com/MoonshotAI/kimi-code",
        "curl -fsSL https://code.kimi.com/kimi-code/install.sh | bash", ("kimi", "acp"), (".kimi-code", ".kimi"), "run `kimi login` in a terminal", started="2.9.1"),
    "grok": Known(
        "Grok Build", "The agent of xAI", "https://x.ai/cli", "https://docs.x.ai/build/overview",
        "curl -fsSL https://x.ai/cli/install.sh | bash", ("grok", "--no-auto-update", "agent", "stdio"), (".grok",), "run `grok login` in a terminal", started="1.0.122"),
    "droid": Known(
        "Factory Droid", "The agent of Factory", "https://factory.ai/product/cli", "https://docs.factory.ai/cli/getting-started/quickstart",
        "curl -fsSL https://app.factory.ai/cli | sh", ("droid", "exec", "--output-format", "acp-daemon"), (".factory",), "run `droid` in a terminal",
        started="1.42.0", env={"DROID_DISABLE_AUTO_UPDATE": "true", "FACTORY_DROID_AUTO_UPDATE_ENABLED": "false"}),
    "cline": Known(
        "Cline", "Open source, with models of many makers", "https://cline.bot/cli", "https://docs.cline.bot/cline-cli/installation",
        "npm install -g cline", ("cline", "--acp"), (".cline",), "run `cline auth` in a terminal",
        mac="its start reads the keychain, which stays closed to it (seen with version 3.0.77)"),
    "vibe": Known(
        "Mistral Vibe", "Mistral’s open source agent", "https://mistral.ai/products/vibe", "https://github.com/mistralai/mistral-vibe",
        "curl -LsSf https://mistral.ai/vibe/install.sh | bash", ("vibe-acp",), (".vibe",), "run `vibe` in a terminal")}


def made(name: str, entry: dict):
    """The adapter of an agent that the person added; None for an entry that cannot be read."""
    from .a2a import A2A
    from .acp import Acp
    from .copilot import Copilot
    if entry.get("kind") == "known":
        return {"copilot": Copilot}.get(name, Acp)(name, KNOWN[name], entry.get("env")) if name in KNOWN else None
    label = str(entry.get("label") or name)
    if entry.get("kind") == "command" and entry.get("command"):
        words = tuple(map(str, entry["command"]))
        program = words[0].rpartition("/")[2]
        return Acp(name, Known(label, "", "", "", None, words, (f".{program}", f"data:{program}") if program else (), "sign in with the program itself, in a terminal"), entry.get("env"))
    if entry.get("kind") == "url" and entry.get("url"):
        return A2A(name, entry)
    return None
