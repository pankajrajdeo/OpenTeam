# Contributing

Thank you. [AGENTS.md](AGENTS.md) holds the layout, the commands and the rules that must stay true. It is written for people and for coding agents alike. Everybody who takes part follows the [code of conduct](CODE_OF_CONDUCT.md).

- **A bug**: open an issue with the output of `openteam doctor`, or send a fix with a test that fails without it, in an existing test where one sets up the same case.
- **A CLI changed its options**: use the issue form for that. It is the most useful report of all, because the tests use stand-ins and cannot notice it.
- **A new coding agent**: one class and a fake. [docs/ADAPTERS.md](docs/ADAPTERS.md) has the steps and a checklist.
- **A new feature**: open an issue first. OpenTeam is for one person and one computer, and stays small. "Later" in [docs/DESIGN.md](docs/DESIGN.md) says what fits.
- **A security problem**: in private, see [SECURITY.md](SECURITY.md).

Before you send a pull request: run `python -m pytest -q -n auto` (no account and no model call is needed), add no dependency and no build step, and remove names, home folders, tokens and session ids. You agree that your work is published under the [Apache 2.0 licence](LICENSE).

## Making a release

1. Write the version into `src/openteam/__init__.py` and `CITATION.cff`, and its date into [CHANGELOG.md](CHANGELOG.md).
2. When the tests on `main` are green, make a release on GitHub with the tag `v` and the version, such as `v0.1.0`.

[release.yml](.github/workflows/release.yml) then builds the package, checks it, and puts it on PyPI. It needs no password: PyPI trusts this workflow, in the environment `pypi`.
