# Connect your assistant

Co-Pilot is a local **MCP server**: a small program that an AI assistant app starts on
your computer and talks to. Any app that supports local ("stdio") MCP servers can use
it. Install Co-Pilot first ([Windows](WINDOWS.md), [macOS](MACOS.md),
[Linux](INSTALL.md#manual-installation-and-linux)); the installer then connects the app
for you or prints the exact line to paste.

| App | How it is connected |
|---|---|
| [Claude Desktop](#claude-desktop) | The installer writes the settings file (with a backup) |
| [Claude Code](#claude-code) | One command, printed by the installer |
| [Codex](#codex) | One command, printed by the installer |
| [Other apps](#other-apps) (Antigravity, Cursor, LM Studio, VS Code, …) | Paste the printed settings, or let the installer write a JSON settings file you name |
| [ChatGPT in a browser](#chatgpt-in-a-browser) | Not directly: it cannot start programs on your computer |

Every app starts Co-Pilot the same way: the Python inside the Co-Pilot folder, with the
arguments `-I -X utf8 -m hoi4_copilot.cli serve`.

- macOS and Linux: `<Co-Pilot folder>/.venv/bin/python`
- Windows: `<Co-Pilot folder>\.venv\Scripts\python.exe`

The installer fills in the path to your copy. When connecting Claude Code or Codex on
Windows, use the command for your terminal if the installer shows separate **PowerShell**
and **Command Prompt** headings. [Windows command examples](WINDOWS.md#commands-for-powershell-and-command-prompt).

## Claude Desktop

Run the installer and choose **1**, or run it with the option directly:

```sh
python3 scripts/install.py --connect claude-desktop
```

```powershell
py scripts\install.py --connect claude-desktop
```

The installer shows the settings file and the entry before it writes anything, keeps a
backup next to the file (`claude_desktop_config.backup-<date>-<time>.json`; an earlier
backup is never overwritten), and leaves every other server and every other setting in
the file as it is. If the settings file is a link to a file in another place, that file
is changed and backed up, and the link stays. A file that is locked (macOS) or read-only
(Windows) is reported before anything is written.

Then **quit Claude Desktop completely** and open it again:

- Windows: right-click the Claude icon in the notification area, then **Quit**.
- macOS: **Claude → Quit Claude** (⌘ Q).

Check: **Settings → Developer** lists `hoi4-copilot` as running.

<details>
<summary>Doing it by hand</summary>

In Claude Desktop open **Settings → Developer → Edit Config**. That opens
`claude_desktop_config.json`:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

Add the entry inside `"mcpServers"` (create that object if the file is empty). On
Windows every backslash in a path is written twice:

```json
{
  "mcpServers": {
    "hoi4-copilot": {
      "command": "C:\\HOI4-Copilot\\.venv\\Scripts\\python.exe",
      "args": ["-I", "-X", "utf8", "-m", "hoi4_copilot.cli", "serve"]
    }
  }
}
```

`python scripts/install.py --connect other` prints this block with your real path.

</details>

If the installer cannot find Claude Desktop's settings folder, open Claude Desktop once
and try again, or pass the file that **Edit Config** opens:
`--connect claude-desktop --config "<path to claude_desktop_config.json>"`.

### The advisor skill (optional, recommended)

The skill teaches the assistant how to use the tools well: which tool answers which
question, to check rules in the game files instead of trusting memory, and how to treat
values the save does not contain. The installer builds it as
`skill-zips/hoi4-play-advisor.zip` in the Co-Pilot folder.

In Claude Desktop open **Settings → Capabilities → Skills**, choose **Upload skill** and
pick that ZIP. After an update of Co-Pilot, upload the new ZIP again.

## Claude Code

Run the installer and choose **2**; it prints a line like this one with your real path,
quoted the way your system's terminal needs it, and with your folder settings if you
gave any. Run it once in a terminal:

```sh
claude mcp add --scope user hoi4-copilot -- "/path/to/hoi4-copilot/.venv/bin/python" -I -X utf8 -m hoi4_copilot.cli serve
```

In a new Claude Code session, `/mcp` shows whether it is connected. To replace an
existing entry, run `claude mcp remove hoi4-copilot` first.

The installer cannot read Claude Code's settings. If your game or its user folder is not
in the default place, give `--game-dir`, `--data-dir` and `--save-dir` each time you run
the installer, so that the lines it prints name your folders. The same holds for Codex.

Skill: copy the folder `skills/hoi4-play-advisor` into `~/.claude/skills/` (create the
`skills` folder if it does not exist).

## Codex

Run the installer and choose **3**; it prints a line like this one with your real path:

```sh
codex mcp add hoi4-copilot -- "/path/to/hoi4-copilot/.venv/bin/python" -I -X utf8 -m hoi4_copilot.cli serve
```

Codex keeps its servers in `~/.codex/config.toml`, which is TOML, not JSON. The same
entry written by hand:

```toml
[mcp_servers.hoi4-copilot]
command = "/path/to/hoi4-copilot/.venv/bin/python"
args = ["-I", "-X", "utf8", "-m", "hoi4_copilot.cli", "serve"]
```

On Windows write the path with forward slashes or doubled backslashes inside the quotes.

## Other apps

Run the installer and choose **4**. It prints the entry in the JSON form most apps use.

- Apps with a JSON settings file that has an `"mcpServers"` object (Antigravity, Cursor,
  LM Studio and others): paste the entry into that object, or let the installer do it
  with a backup: `--connect other --config "<path to that file>"`. Use the path the app
  itself shows for its MCP settings file.
- Apps with a form: enter the Python path as the command and the five values as
  arguments.

Restart the app afterwards.

## ChatGPT in a browser

ChatGPT's website cannot start a program on your computer, so it cannot use a local
server like this one directly. It needs a server that is reachable over HTTPS, which
this project does not provide. Use one of the desktop or command-line apps above.

## Folders in other places

If the game or the saves are not where Co-Pilot looks by default, give the folder to the
installer together with `--connect …`. The installer stores it in the app's entry, or
adds it to the printed command:

```sh
python3 scripts/install.py --connect claude-desktop --game-dir "/Volumes/Games/SteamLibrary/steamapps/common/Hearts of Iron IV"
```

All settings are listed in the [installation reference](INSTALL.md#settings).

## Check what the assistant sees

In a new chat, ask in this order:

1. "Show the HOI4 Co-Pilot server status." It should report the version, the save
   folder and whether the game files were found.
2. "List my Hearts of Iron IV saves."
3. "Brief me on my latest save." The answer names your country, the file and the
   in-game date.

If the first question already fails, the app is not connected: restart it completely and
check its MCP or developer settings for an error message next to `hoi4-copilot`.

## What the assistant receives

Co-Pilot reads files on your computer and answers the assistant's questions. Those
answers go to the assistant app and, with it, to the company that runs the model, like
everything else in the chat. They contain campaign data, the names of your save files
and, in the status report, the folders Co-Pilot uses. Nothing is sent anywhere by
Co-Pilot itself.
