# Contributing

Thank you. [AGENTS.md](AGENTS.md) holds the layout, the commands and the rules that must stay true, for people and coding agents alike. Everybody who takes part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Easy ways to help

- **Try it and say how it went**, with the issue form "I tried it". A report from Linux or from a Mac with Apple silicon helps most.
- **Take an issue marked `good first issue`.** Each says when it is finished.

## What to send

- **A bug**: open an issue with the output of `openteam doctor`, or send a fix with a test that fails without it (in an existing test, if one sets up the same case).
- **A CLI changed its options**: use the issue form for that. It is the most useful report, because the tests use stand-ins and cannot notice it.
- **A new coding agent**: one class and a fake. [docs/develop/adapters.md](docs/develop/adapters.md) has the steps.
- **A new feature**: ask in the Discussions first. OpenTeam is for one person and one computer, and stays small. "Later" in [docs/develop/design.md](docs/develop/design.md) says what fits.
- **A security problem**: in private, see [SECURITY.md](SECURITY.md).

## Before a pull request

- Run `python -m pytest -q -n auto`. No account or model call is needed.
- Run `ruff check` for Python and `npx prettier@3.10.3 --write src/openteam/web` for the page. GitHub checks both.
- Add no dependency and no build step. Ruff and Prettier are tools for you, not parts of OpenTeam.
- Remove names, home folders, tokens and session ids.

You agree that your work is published under the [Apache 2.0 licence](LICENSE).

## Making a release

1. Write the version into `src/openteam/__init__.py`, `CITATION.cff` and `plugin/server.json` (twice), and its date into [CHANGELOG.md](CHANGELOG.md).
2. When the tests on `main` are green, make a release on GitHub with the tag `v` and the version, such as `v0.1.0`.

[release.yml](.github/workflows/release.yml) then builds the package, checks it, and publishes it to PyPI. It needs no password: PyPI trusts this workflow, in the environment `pypi`.
