# Installation reference

For a first installation follow the step-by-step guide for your system:
**[Windows](WINDOWS.md)** or **[macOS](MACOS.md)**, then
[connect your assistant](CLIENTS.md). This page is the reference behind those guides:
what the installer does, manual installation and Linux, every setting, updating,
removing and troubleshooting.

## What you need

| | |
|---|---|
| Operating system | Windows 10 or 11, macOS (Apple Silicon or Intel), or Linux |
| Python | 3.11 or newer; the newest release (3.15 at the time of writing) is recommended. The standard download from [python.org](https://www.python.org/downloads/) is all that is needed. |
| Internet | Only while installing, to download Python packages. Co-Pilot itself never goes online. |
| Disk space | About 150 MB, almost all of it the private Python environment |
| Game | Hearts of Iron IV, for advice on your own campaign. The installer's self-test works without it. |
| Assistant | An app that supports local MCP servers: Claude Desktop, Claude Code, Codex and [others](CLIENTS.md) |

## What the installer does

`install-windows.bat` and `install-macos.command` only find a suitable Python and start
`scripts/install.py`, which does the work and is the same on every system:

1. **Checks Python** (3.11 or newer).
2. **Creates a private environment** in the folder `.venv` inside the Co-Pilot folder.
   Your system Python and other programs are not touched. A `.venv` that cannot be used
   (it is incomplete, or another Python version made it) is never deleted: the installer
   renames it to `.venv-old-<date>-<time>`, says so and creates a new one. Delete the
   renamed folder when you need nothing from it.
3. **Installs the packages.** First the tested set from `requirements.lock`, where every
   file is checked against a recorded SHA-256 checksum. If that set has no ready-made
   build for your computer (an Intel Mac, a brand-new Python version), the installer
   says so and installs the newest compatible versions instead. If a checksum does not
   match, it stops.
4. **Tests the result**: it starts the installed server exactly as an assistant would
   and reads the bundled sample campaign (Spain, 1 August 1940). It also builds
   `skill-zips/hoi4-play-advisor.zip`, the advisor skill in the form assistants accept.
5. **Looks for your game and saves** and tells you what it found. If the game files are
   missing it asks for the game folder.
6. **Offers to connect an assistant.** Only for a JSON settings file (Claude Desktop, or
   one you name) does it write anything outside its own folder, after showing the
   change and with a backup next to the file. For other apps it prints the command.

At the end it prints the next step: the command that lets the game write readable
saves, with the `settings.txt` it will change on the line below. When the game's user
folder is not the default one, the printed command names that folder. The installer
knows the folder from `--data-dir`, from Claude Desktop's entry (or the file you gave
with `--config`), or from `HOI4_DATA_DIR` set in the terminal it runs in.
On Windows, if you see separate **PowerShell** and **Command Prompt** commands, copy
the one for your terminal. [Example with a custom folder](WINDOWS.md#commands-for-powershell-and-command-prompt).

It cannot read the settings of Claude Code or Codex, or an entry you pasted into another
app. With those assistants, give `--game-dir`, `--data-dir` and `--save-dir` again each
time you run the installer, if your folders are not the default ones.

Running it again is always safe: it repairs, updates and keeps the settings that are
already in your assistant's entry.

### Installer options

```text
python scripts/install.py [options]

--connect claude-desktop | claude-code | codex | other | none
                      connect this assistant without asking; "none" only installs and tests
--config FILE         the settings file to use with --connect claude-desktop or --connect other
--yes                 write the settings file without asking for confirmation
--game-dir FOLDER     the game folder (contains "common" and "localisation")
--data-dir FOLDER     the game's user folder (contains settings.txt and "save games")
--save-dir FOLDER     a folder with saves; repeat for several
--latest              install the newest compatible packages instead of the tested set
```

On Windows start it with `py scripts\install.py`, on macOS and Linux with
`python3 scripts/install.py`.

## Manual installation and Linux

The installer is ordinary Python and runs on Linux as well:

```sh
python3 scripts/install.py
```

On Debian and Ubuntu install the venv module first (`sudo apt install python3-venv`).

To do the same by hand, from the Co-Pilot folder:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes --only-binary :all: -r requirements.lock
.venv/bin/python -m pip install --no-deps .
.venv/bin/python scripts/smoke_test.py --synthetic
```

On Windows the environment's Python is `.venv\Scripts\python.exe`. Without the lock
file, `pip install .` alone installs the newest compatible packages.

The last command must print one line that contains `"success": true`,
`"fixture_player": "SPR"` and `"fixture_date": "1940.8.1.1"`.

## Settings

Co-Pilot needs no configuration when the game and the saves are in their default places.
Everything else is set with environment variables in the assistant's entry for
`hoi4-copilot`; the installer options `--game-dir`, `--data-dir` and `--save-dir` write
the first three for you.

| Variable | Meaning | Default |
|---|---|---|
| `HOI4_GAME_DIR` | The installed game: the folder that contains `common` and `localisation`. | Steam's default library on each system; on Linux also Steam installed from Flatpak or Snap |
| `HOI4_DATA_DIR` | The game's user folder: contains `settings.txt`, `save games` and `logs`. | `Documents/Paradox Interactive/Hearts of Iron IV`. On Windows the Documents folder is asked from Windows, so a folder moved by OneDrive backup is found. On Linux `~/.local/share/Paradox Interactive/Hearts of Iron IV`, also below a Flatpak or Snap Steam. |
| `HOI4_SAVE_DIRS` | One or more folders with `.hoi4` files, in place of `save games`. Separate several with `;` on Windows and `:` on macOS and Linux. | `save games` inside the user folder |
| `HOI4_TOOLS` | `all`, `core` (the 14 most used tools, for apps or models that struggle with many tools) or a list of tool names separated by commas, spaces or semicolons. A list in which no name is recognised stops the server with a message; single unknown names are reported in the server status. | `all` |
| `HOI4_MAX_RESPONSE_CHARS` | Upper limit for one answer in characters (at least 4000). Larger results are shortened and say so. | `36000` |
| `HOI4_STRUCTURED_CONTENT` | `1` also sends each result as structured content. Only for programs that need it; most assistants would then receive every answer twice, and the limit above counts the text copy only. | off |

Notes:

- Write complete paths. `~` at the start is understood; `%USERPROFILE%` and `$HOME`
  are not expanded. A path that cannot be used is answered with `INVALID_PATH`, and a
  game folder that was not accepted is named, with the reason, in the server status.
- Ask your assistant for the "server status" (the tool `hoi4_get_server_status`) to see
  the folders and settings in force.
- In a JSON settings file every backslash of a Windows path is doubled:
  `"HOI4_GAME_DIR": "D:\\SteamLibrary\\steamapps\\common\\Hearts of Iron IV"`.
- The commands you type yourself (`hoi4-copilot doctor`, `call`,
  `configure-text-saves`) do not read the assistant's settings. They use the same
  defaults, environment variables set in your terminal, and the options `--data-dir`
  and `--save-dir`, which go before the command name:
  `hoi4-copilot --data-dir "<folder>" doctor`. The command that the installer prints
  at the end names the user folder whenever the installer knows that it is not the
  default one ([how it knows](#what-the-installer-does)).

An example entry with two save folders on Windows:

```json
{
  "mcpServers": {
    "hoi4-copilot": {
      "command": "C:\\HOI4-Copilot\\.venv\\Scripts\\python.exe",
      "args": ["-I", "-X", "utf8", "-m", "hoi4_copilot.cli", "serve"],
      "env": {
        "HOI4_GAME_DIR": "D:\\SteamLibrary\\steamapps\\common\\Hearts of Iron IV",
        "HOI4_SAVE_DIRS": "C:\\Users\\you\\Documents\\Paradox Interactive\\Hearts of Iron IV\\save games;D:\\HOI4 cloud saves"
      }
    }
  }
}
```

## The command line

The installer puts the command `hoi4-copilot` into the private environment:
`.venv/bin/hoi4-copilot` on macOS and Linux, `.venv\Scripts\hoi4-copilot.exe` on
Windows.

| Command | What it does |
|---|---|
| `hoi4-copilot doctor` | Shows the version, the folders in use with their complete paths, whether the game files were found and the text-save setting. Reads only. |
| `hoi4-copilot configure-text-saves` | Shows the change that would make the game write readable saves. With `--apply` it writes `save_as_binary=no` into the game's `settings.txt`, after saving a copy next to it. This is the only command in the project that changes a game file, and only when you run it. |
| `hoi4-copilot call TOOL --args '{"…": "…"}'` | Calls one tool and prints the JSON an assistant would receive, for example `hoi4-copilot call hoi4_list_saves`. |
| `hoi4-copilot serve` | Runs the MCP server on standard input and output. Assistants start it this way; typed in a terminal it simply waits. |

## Updating

Co-Pilot is updated by replacing the folder and running the installer again.

- **From a ZIP**: unpack the new version to a new folder, quit your assistant, run the
  installer in the new folder and choose your assistant again so that its settings
  point at the new folder. Then delete the old folder. Folder settings in the
  assistant's entry are kept.
- **From git**: `git pull`, then run the installer again. The installer copies the
  program into `.venv`, so a pull alone does not change what the assistant runs.

To go back to an earlier version, do the same with the earlier ZIP or commit.

The advisor skill is separate from the server: upload or copy it again after an update
([how](CLIENTS.md#the-advisor-skill-optional-recommended)).

## Removing

1. Remove the entry `hoi4-copilot` from your assistant's settings and restart it.
2. Delete the Co-Pilot folder. The installer created nothing outside it, apart from the
   entry you just removed and the backup files next to that settings file.
3. Optional: remove `save_as_binary=no` from the game's `settings.txt` (or restore the
   copy that `configure-text-saves --apply` made next to it) to return to binary saves.

## Dependencies

Co-Pilot has one direct dependency: the official
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (`mcp`), version
1.30 or newer, including the 2.x line. Everything else in `requirements.lock` is what
the SDK itself needs. Parsing saves and game files uses only Python's standard library.

`requirements.lock` is one file for Windows, macOS and Linux and for Python 3.11 to
3.15. It is generated, not edited by hand; [CONTRIBUTING.md](../CONTRIBUTING.md#updating-the-dependencies)
has the one command that refreshes it.

## Troubleshooting

Start with `hoi4-copilot doctor`: it shows which folders are used and what was found.

### Installing

| Symptom | Cause and fix |
|---|---|
| "Python 3.11 or newer was not found" / "This is Python 3.9" | Install Python from python.org, open a **new** terminal window and run the installer again. On macOS the built-in `/usr/bin/python3` is too old and is skipped on purpose. |
| Windows: "Windows protected your PC" | Shown for scripts downloaded from the internet. **More info → Run anyway**, or run `py scripts\install.py` in PowerShell. |
| macOS: the `.command` file "cannot be opened" | Run `python3 scripts/install.py` in Terminal instead ([how](MACOS.md#3-run-the-installer)). |
| "The private Python environment (.venv) could not be created" | On Linux the venv module is missing (`sudo apt install python3-venv`). Otherwise the lines above the message give the reason; the standard Python from python.org usually solves it. |
| "The folder .venv … could not be renamed" | The existing `.venv` cannot be used, and something still has it open: usually an assistant that is running Co-Pilot. Quit the assistant completely and run the installer again, or rename the folder yourself. |
| A folder `.venv-old-…` appeared in the Co-Pilot folder | The installer found a `.venv` it could not use (incomplete, or made by another Python version) and kept it under that name instead of deleting it. Delete it when you need nothing from it; it can be 60 MB or more. |
| "Note: this check used `HOI4_DATA_DIR` …" (or another `HOI4_…` name) | That variable is set in the terminal the installer runs in. The check used it, and so do the commands you type there. An assistant app may not see it: run the installer with the option the note names (`--data-dir`, `--game-dir`, `--save-dir`) to store the folder in the assistant's entry. |
| "The Python packages could not be installed" | No internet connection, a proxy, or a file in use. Check the connection, quit your assistant and run the installer again. pip's own message above that line names the cause. |
| "A downloaded package did not match the checksum" | Usually a damaged download: run the installer again. If it repeats, please report it; do not work around it. |
| "The tested package set has no ready-made build for this computer" | Information, not an error: the installer continues with the newest compatible versions (expected on Intel Macs and brand-new Python versions). |
| Windows: an error about a file name or path that is too long | Move the folder to a short path such as `C:\HOI4-Copilot` and run the installer again. |
| "The installed server did not pass its test" | Run the installer once more. If it fails again, open an issue with the lines it printed. |

### Connecting

| Symptom | Cause and fix |
|---|---|
| The assistant does not list `hoi4-copilot` | It reads its settings only at start: quit it completely and open it again. |
| The assistant lists it with an error | The folder was moved or deleted, or `.venv` is damaged. Run the installer again and reconnect. |
| "The settings folder of Claude Desktop was not found" | Open Claude Desktop once, or pass the settings file with `--config` ([details](CLIENTS.md#claude-desktop)). |
| "… is not valid JSON" | The assistant's settings file has a syntax error from an earlier manual edit. Fix it (the message gives line and column) or restore a backup; the installer changed nothing. |
| "… cannot be changed: it is locked" / "it is marked read-only" | The assistant's settings file is locked (macOS) or read-only (Windows). Nothing was written. Untick the box that the message names and run the installer again. |
| "… could not be written" | The settings file or its folder is write-protected, or the app has the file open. The file is unchanged. Close the app, check the file's properties and run the installer again. |
| Every answer arrives twice | `HOI4_STRUCTURED_CONTENT` is set to `1`. Remove it. |

### Reading your campaign

| Answer from the assistant | Cause and fix |
|---|---|
| `NO_SAVES` | No save was found. Save once in the game, or point Co-Pilot at the right folder with `--data-dir` or `--save-dir`. |
| `BINARY_SAVE` | The newest save is binary (Ironman, or made before text saves were switched on). Run `hoi4-copilot configure-text-saves --apply` with the game closed, then save again in a normal campaign. You can also ask for an older text save by its file name. |
| The country, date or file is not the one you expect | Co-Pilot uses the newest file in the save folder. Ask for the save by name, or check `HOI4_SAVE_DIRS` if you keep saves in several places. |
| Names appear as tags, or rules, map and decisions are missing | The game files were not found. Run the installer again with `--game-dir`. |
| A value is reported as unknown or is missing | The save does not contain it, or it cannot be proven from the files. That is deliberate: see [Known issues](KNOWN-ISSUES.md). |
| A number differs from the game's screen | Check that the save is current (the answer shows the in-game date). If it still differs, please [report it](../README.md#help) with the date and both numbers. |
| Answers are cut short | Results are limited to `HOI4_MAX_RESPONSE_CHARS`. Ask a narrower question (one country, one region), or raise the limit if your assistant accepts larger results. |
| A campaign with mods gives odd rules | Rules are read from the installed game folder, not from mod folders. Answers for such a save carry the warning `MODS_NOT_READ`. See [Known issues](KNOWN-ISSUES.md#mods). |
| `SAVE_INCOMPLETE` | The save file is cut off, usually because it was read while the game was still writing it or a copy was interrupted. Save again. |
| The warning `SAVE_TIME_IN_FUTURE` | The file's time lies ahead of your computer's clock (a copied file, or a changed clock), so its age is unknown. Check the in-game date in the answer. |
| `NO_HOME_FOLDER` | The system reports no home folder for the account that runs the assistant. Set `HOI4_DATA_DIR` to the game's user folder. |
