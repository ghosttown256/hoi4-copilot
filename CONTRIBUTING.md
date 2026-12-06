# Contributing to HOI4 Co-Pilot

Thank you for helping. This page covers reporting a problem, working on the code,
updating the dependencies and making a release.

## Reporting a problem

Open an [issue](https://github.com/ghosttown256/hoi4-copilot/issues). The most useful
report says:

- which tool or question it was, and the in-game date of the save;
- what the game shows and what Co-Pilot answered;
- your operating system, Python version, assistant app, game version, DLC and mods.

For an installation problem, name the first numbered step of the guide that failed and
paste the text of the error.

Please do not attach your own save files or settings files to a public issue. A short
description, or a few lines of the save that show the problem, is enough.

## Setting up

You need Python 3.11 or newer and git. The installer builds the same private
environment that players get; add pytest to it:

```sh
git clone https://github.com/ghosttown256/hoi4-copilot.git
cd hoi4-copilot
python3 scripts/install.py --connect none
.venv/bin/python -m pip install "pytest>=8"
```

On Windows use `py scripts\install.py --connect none` and
`.venv\Scripts\python -m pip install "pytest>=8"`. In the commands below, replace
`.venv/bin/python` with `.venv\Scripts\python`.

The tests always use the code in `src/`, so an edit is picked up at once. The copy that
your assistant starts is the installed one; run the installer again to refresh it, or
make it follow your edits with `.venv/bin/python -m pip install --no-deps -e .`.

## Running the checks

```sh
.venv/bin/python -m pytest
.venv/bin/python scripts/smoke_test.py --synthetic
.venv/bin/python scripts/generate_catalog.py
.venv/bin/python scripts/release.py --check
```

| Command | What it checks |
|---|---|
| `pytest` | The whole test suite. It needs no game, no saves and no network. |
| `smoke_test.py --synthetic` | Starts the server the way an assistant does and reads the bundled sample campaign through it. |
| `generate_catalog.py` | Rewrites `docs/tool-catalog.json` and the tool table in the README from `catalog.py`. Commit the result. |
| `release.py --check` | The version has a changelog entry, the generated files are current, the lock file fits `pyproject.toml`, and no private path, e-mail address, real save or wrong line ending is in the repository. |

Continuous integration runs the same on Windows, macOS and Linux with the oldest and the
newest supported Python, and once a week against the newest releases of the
dependencies ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

It also runs the player ZIP check on each of the three systems:

```sh
.venv/bin/python scripts/check_player_zip.py
```

The script builds the ZIP that players download, unpacks it into a folder with spaces in
its name and installs from it with the starter a player double-clicks. Then it installs
again over a damaged `.venv`, which the installer has to keep under another name, and
runs the command the installer printed for a user folder in another place. You can run
it yourself: it needs a committed working folder, the internet and a few minutes, and
writes only to `dist/` and to a test folder of its own. It shows the installer's output
while it runs, and a step that hangs is ended after 20 minutes together with everything
it started. It sets `HOI4_COPILOT_NO_PAUSE`, which lets `install-windows.bat` end without
waiting for a key.

## The rules of this project

1. **Read-only.** The server never writes a file, starts a program or opens a network
   connection. The only code that writes is `configure-text-saves --apply` in `cli.py`
   and the installer, and both are run by a person, not by a model.
2. **Unknown stays unknown.** A value that the save or the game files do not provide is
   left out or reported as unknown. Never return a guess, and never return zero for
   "not found". A list that was cut says so with `total`, `returned` and `truncated`.
3. **The public interface only grows.** Tool names, parameters and existing result keys
   stay as they are. Add keys; do not rename, remove or change the meaning of one
   without a new major version. `docs/tool-catalog.json` is the published interface.
4. **Every fix comes with a test.** Tests build a small made-up save in the test itself
   (see `tests/regression/` for many examples). Real campaigns do not belong in the
   repository; the only save file is the synthetic `tests/fixtures/campaign.hoi4`.
5. **One dependency.** The package needs the MCP SDK and the Python standard library,
   nothing else. Think twice before adding a second one.
6. **Works on Windows, macOS and Linux.** Build paths with `pathlib`, pass
   `encoding='utf-8'` when opening text, and do not assume a case-sensitive file system
   or `/` as the separator.

## Where things are

| Path | Contents |
|---|---|
| `src/hoi4_copilot/server.py` | The MCP transport: lists the tools and passes calls on. |
| `src/hoi4_copilot/catalog.py` | Every tool with its title, description, parameters and limits, as data. |
| `src/hoi4_copilot/present.py` | What a model sees: argument repair, defaults, the size budget, the error format. |
| `src/hoi4_copilot/service.py` | Routing, choosing the save and the country, status and logs. |
| `src/hoi4_copilot/saves.py`, `clausewitz.py` | Finding and reading save files; the parser. |
| `src/hoi4_copilot/intelligence.py` | The campaign answers: economy, army, wars, supply, comparisons, history. |
| `src/hoi4_copilot/gamefiles.py`, `geography.py` | The installed game's rules, names and map. |
| `src/hoi4_copilot/triggers.py`, `actions.py`, `peace.py`, `ingredients.py` | Requirements, available focuses and decisions, peace conferences, the parts behind a number. |
| `src/hoi4_copilot/cli.py`, `settings.py` | The command line and the folders it uses. |
| `scripts/` | The installer, the self-test, the catalog generator, the release check and the player ZIP check. |
| `skills/` | The optional advisor skill for assistants. |
| `tests/` | The test suite; `tests/regression/` holds the tests for the findings of the [audit of 1.0.0](docs/AUDIT-1.0.0.md). |

How the parts work together is described in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Changing or adding a tool

1. Describe it in `catalog.py`. A description says what the tool returns and when to
   use it, in words a small model can follow.
2. Implement it below `service.py` and add tests.
3. Run `scripts/generate_catalog.py` and commit the regenerated files.
4. Add a line to the changelog under the next version.

## Updating the dependencies

`pyproject.toml` names the one direct dependency as a range (`mcp>=1.30,<3`).
`requirements.lock` pins the exact set that was tested, for Windows, macOS and Linux at
once, with a checksum for every file. The installer installs that set and falls back to
the newest compatible versions only when a pinned package has no build for the
computer.

To move to the newest releases, install [uv](https://docs.astral.sh/uv/) and run, in the
repository folder:

```sh
uv pip compile pyproject.toml --universal --generate-hashes --upgrade -o requirements.lock
```

Then run the installer and the checks above, and commit `requirements.lock`. Do this
when the weekly CI run reports a problem with a new release, when a security advisory
names one of the pinned packages, and before each release.

- **A new major version of the MCP SDK**: raise the upper bound in `pyproject.toml`
  only after the test suite and the smoke test pass with it. `server.py` contains the
  few lines that differ between SDK 1 and SDK 2; the `sdk-range` job in CI tests both.
  Keep `server.py` and the protocol tests in `tests/regression/test_surfaceB_*.py`
  free of names that exist in only one of the two lines.
- **A new Python version**: add it to the matrix in `.github/workflows/ci.yml` and to
  the classifiers in `pyproject.toml`, and regenerate the lock file so it contains
  builds for it.
- **Raising the oldest supported Python**: change `requires-python` in
  `pyproject.toml` and `MINIMUM` in `scripts/install.py`. A test keeps the two equal.
- The GitHub Actions used by CI are pinned to commits; Dependabot proposes updates
  once a month ([.github/dependabot.yml](.github/dependabot.yml)).

## Making a release

Players download the source ZIP that GitHub builds from the `main` branch, so what is
on `main` is what they install. Keep `main` working, and make changes on a branch with
a pull request so CI runs first.

1. Set the version in `src/hoi4_copilot/__init__.py`. It is the only place: the package
   metadata, the server and the catalog read it from there.
2. Add a section for it to `CHANGELOG.md`.
3. Run `scripts/generate_catalog.py` and the checks. `scripts/release.py --check` must
   pass.
4. Merge to `main` when CI is green on all three systems.
5. Tag the commit (`git tag v1.2.3 && git push origin v1.2.3`) and, if you like, create
   a GitHub Release from the tag with the changelog section as its text.

`python scripts/release.py` builds `dist/HOI4-Copilot-<version>.zip` with a checksum
from the committed files, with the same content as GitHub's source ZIP, if you want to
hand someone a file directly. `python scripts/check_player_zip.py` builds it as well and
then installs from it the way a player would.

The project is not published on PyPI. `pip install .` from the folder works and is what
the installer does; a source distribution built from the tree would lack the documents,
the scripts and the skill, so add a `MANIFEST.in` before publishing one.

Before a release it is worth following one of the player guides
([Windows](docs/WINDOWS.md), [macOS](docs/MACOS.md)) from a fresh download and checking
one real save against the game.

## After a game patch

The estimates (stability, war support, political power, consumer goods) read every
kind of thing that can carry a modifier: ideas, traits, laws, decisions and so on. A
patch can add a new kind. With the game installed, run

```sh
.venv/bin/python -m hoi4_copilot.ingredients "<game folder>"
```

It lists the kinds the estimates do not read yet and exits with status 1 when there
are any. [Checks that need the real game](docs/REAL-GAME-CHECKS.md) lists what else is
worth confirming with the game at hand.

## Line endings and file modes

`.gitattributes` keeps every text file with LF line endings. The exception is
`install-windows.bat`: it needs CRLF to run reliably, so it is stored with CRLF and git
never converts it. If your editor saves it with LF, the release check says so.
`install-macos.command` must stay executable
(`git update-index --chmod=+x install-macos.command` after creating it on Windows).
The release check verifies both.
