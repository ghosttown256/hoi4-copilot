# Install, connect and recover

Back to the [README](../README.md). Related: [save formats](SAVES-AND-ROSETTA.md), [architecture](ARCHITECTURE.md).

## Cross-platform quick install (Windows, Linux, macOS)

Requires **Python 3.11 or newer** (`mcp>=1.10,<2`). Developed and verified primarily on macOS; Windows and Linux use standard Steam and Paradox user-data path layouts and should work identically.

```sh
git clone https://github.com/ghosttown256/hoi4-copilot.git
cd hoi4-copilot
python3 -m venv .venv
# Linux / macOS:
.venv/bin/pip install -e .
# Windows (PowerShell — use `python -m venv .venv`):
# .venv\Scripts\pip install -e .
```

Verify the server on the included synthetic fixture save:

```sh
.venv/bin/python -m hoi4_copilot.cli --data-dir tests/fixtures --save-dir tests/fixtures doctor
```

Then point your MCP client (Claude Desktop, Claude Code, OpenAI Codex, ChatGPT, Antigravity, or any stdio MCP host) at `.venv/bin/python -m hoi4_copilot.cli serve` (or `.venv\Scripts\python.exe` on Windows). If your HOI4 saves or game folder are in a custom location, set `HOI4_DATA_DIR`, `HOI4_SAVE_DIRS`, and/or `HOI4_GAME_DIR` in the client `env` block.

## macOS isolated release runtime

Target: macOS on Apple Silicon, **standard CPython 3.15.2** (or Python 3.11+ via `pip install -e .`), with HOI4 x86_64
under Rosetta. The MCP parses files and needs no architecture match with HOI4.
It does not use Rosetta memory offsets, native plugins, process injection or
Accessibility automation.

Use Python’s [official universal2 installer](https://www.python.org/downloads/release/python-3152/).
The expected official executable is:

```text
/Library/Frameworks/Python.framework/Versions/3.15/bin/python3.15
```

`install.command` also recognizes Homebrew’s `python3.15` or one on PATH. It
rejects Python 3.9 and requires 3.15.2 ≤ version < 3.16. Later 3.15 maintenance
versions are accepted but should be retested. Avoid a free-threaded build for
this tested dependency set. For Apple Silicon, prefer a native arm64 Terminal
and Python; `doctor` shows the actual process architecture.

## Install the isolated release

Open Terminal at the release archive directory and run:

```sh
./install.command
```

The installer copies the release into a content-identified version directory,
creates `.venv`, installs `requirements.lock`, makes the package importable in that
venv, verifies a real synthetic MCP connection, and emits `client-config/`
fragments. It never overwrites existing installations or edits client settings by itself. Keep the
printed installed path: all following commands run **inside that directory**.

The source is file-mode read-only after installation and a release manifest is
checked on every launch. These prevent accidental drift; an owner with terminal
access can unlock files, so they are not an authentication boundary.

```sh
./launch.command doctor
.venv/bin/python scripts/smoke_test.py --synthetic
```

If macOS blocks a downloaded script, inspect it and use the platform’s normal
open/permission flow. Do not disable Gatekeeper or grant Full Disk Access by
default. For save access, grant only the client’s needed Documents access in
Privacy & Security → Files and Folders where macOS requests it.

## Claude Desktop

The user config is `~/Library/Application Support/Claude/claude_desktop_config.json`.
Preview the new entry; then explicitly apply it:

```sh
.venv/bin/python scripts/configure_clients.py --client claude-desktop
.venv/bin/python scripts/configure_clients.py --client claude-desktop --apply
```

Only `mcpServers.hoi4-copilot` is added. Existing same-name entries require
`--replace`. Before-copies are private under
`~/.local/state/hoi4-copilot/backups/`, never inside the release directory. Reload the client
connection through its UI and verify it in a fresh chat.

Claude Desktop’s personal Skills import flow is separate from MCP configuration.
Import the ZIP under `skill-zips/` if that client offers Skills import;
check both imported and enabled state. A filesystem copy alone does not prove
that a Desktop personal skill is installed. If the current UI has no Skills
import, attach the skill text/reference manually or use Claude Code below.

## Claude Code

`client-config/claude-code.txt` contains an absolute-path command generated for
the installed release. Run that command, then check `/mcp`.

```sh
.venv/bin/python scripts/configure_clients.py --client claude-code-skills
.venv/bin/python scripts/configure_clients.py --client claude-code-skills --apply
```

This installs the skill folder under `~/.claude/skills/`. Verify its presence
in a fresh session, and use `/hoi4-play-advisor` for the first test. Official
references: [Claude MCP](https://code.claude.com/docs/en/mcp),
[Claude skills](https://code.claude.com/docs/en/skills).

## Antigravity

Current shared configuration is `~/.gemini/config/mcp_config.json` and shared
skills are under `~/.gemini/config/skills/`:

```sh
.venv/bin/python scripts/configure_clients.py --client antigravity
.venv/bin/python scripts/configure_clients.py --client antigravity --apply
.venv/bin/python scripts/configure_clients.py --client antigravity-skills
.venv/bin/python scripts/configure_clients.py --client antigravity-skills --apply
```

Use the app’s **View raw config** / **Open MCP Config** to verify the actual file
used by an older installation. If it points to a legacy location, pass its exact
path using `--config` instead of writing duplicate configs everywhere. Refresh
MCP and inspect Customizations/Skills in a new chat.

Official references: [MCP](https://antigravity.google/docs/mcp?tab=ide),
[customization discovery](https://antigravity.google/docs/customization-discovery/).

## Custom paths and Steam Cloud

The default Paradox Interactive user-data folder is:
- **Windows / macOS:** `~/Documents/Paradox Interactive/Hearts of Iron IV` (or `%USERPROFILE%\Documents\Paradox Interactive\Hearts of Iron IV`)
- **Linux:** `~/.local/share/Paradox Interactive/Hearts of Iron IV` (if present, or `~/Documents/Paradox Interactive/Hearts of Iron IV`)

This is **not** the Steam game installation or `hoi4.app`.

For custom user data or cloud saves, add explicit absolute env values to the new
client entry:

```json
{
  "HOI4_DATA_DIR": "/absolute/path/to/Hearts of Iron IV",
  "HOI4_SAVE_DIRS": "/absolute/local/save games:/absolute/cloud/save games"
}
```

Three optional variables tune what a model sees; none is needed for normal use:

| Variable | Default | Effect |
|---|---|---|
| `HOI4_TOOLS` | `all` | `core` advertises 12 tools; a comma list advertises exactly those |
| `HOI4_MAX_RESPONSE_CHARS` | `36000` | Ceiling for one result (minimum 4000) |
| `HOI4_STRUCTURED_CONTENT` | off | `1` also sends each result as `structuredContent` |

`HOI4_GAME_DIR` points at the game installation (the folder that contains
`common/` and `localisation/`) when it is not in the default place; without the
game files, names, rules, map and decision data are unavailable and results say so.

Do not scan the entire home folder or guess a Steam account directory. A listed
save ID includes its root number to disambiguate duplicate filenames. Paths are
expanded in the CLI/environment, but generated executable paths are absolute.

## Verify and rollback

From each client: status → actual newest save → player briefing → a targeted
section. Status should report the installed release version (`1.0.0`) and your Python
version, `tools/list` should expose 27 read-only tools (`readOnlyHint: true` on every tool),
and every save-backed result should start with `save` (file, game date, age);
`debug=true` adds the version and hash.
A synthetic test cannot prove a saved client connection works.

After successful verification, if upgrading from an earlier local installation, disable any old server entry in that client and keep its backup until satisfied. To roll back, restore only the affected skill/entry from its backup rather than overwriting unrelated client config changes.

No settings change is needed to roll back the MCP. If the optional settings CLI
was used later, its exact sibling backup can restore that individual file while
HOI4 is closed.

## Stable path for macOS updates

Install with `install.py --activate` and point each client once at the `current` link:
`configure_clients.py --client claude-desktop --via-current --replace --apply` (with the Claude
desktop app quit: it writes its own configuration back while running), the same for `antigravity`,
and for Claude Code the command in `client-config/claude-code-current.txt`. Later releases only need
`install.py --activate`; new terminal Claude Code and Antigravity sessions start the new release.
The Claude desktop app starts its servers once, when the app opens, so quit it (`Cmd+Q`) and reopen it after activating a new version. Skills: `configure_clients.py --client claude-code-skills
--via-current --replace --apply` links them to `current/skills`, so they follow `--activate` too.
Antigravity skills are copies: run `--client antigravity-skills --replace --apply` from
`current` after each activation. Never leave duplicate skill folders inside a skills folder, not even
hidden ones: Claude Code loads them as extra skills. To roll back, run `install.py
--activate` from an older release folder, or point `current` back at that folder.

