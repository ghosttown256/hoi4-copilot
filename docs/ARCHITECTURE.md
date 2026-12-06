# Architecture

Back to the [README](../README.md). Related: [installation reference](INSTALL.md),
[known issues](KNOWN-ISSUES.md), [contributing](../CONTRIBUTING.md).

HOI4 Co-Pilot is a local program that an AI assistant starts and talks to over standard
input and output, using the [Model Context Protocol](https://modelcontextprotocol.io/)
(MCP). It reads the player's save files and the rule files of the installed game, and
answers questions about the campaign. It never writes a file, never starts a program
and never opens a network connection.

This page describes how the parts work together and which rules the code keeps.

## The path of one call

```text
Assistant app (Claude Desktop, Claude Code, Codex, …)
        │  MCP over stdin/stdout
        ▼
server.py        transport: lists the tools, runs each call in a worker thread,
        │        returns one text block per result
        ▼
present.py       what a model sees: repairs tool names and arguments, applies the
        │        defaults, keeps the answer inside the size limit, one error format
        │        (catalog.py holds every tool's title, description and limits as data)
        ▼
service.py       one request at a time: chooses the save and the country, routes the
        │        call, adds warnings; also status, save list and logs
        │
        ├── saves.py           finds and reads save files inside the configured folders
        │     └── clausewitz.py    the parser for the game's text format
        │
        ├── intelligence.py    the campaign answers: economy, army, navy, air, wars,
        │     │                supply, occupation, comparisons, history
        │     ├── actions.py       decisions and focuses that can be taken now
        │     ├── triggers.py      evaluates requirements: yes, no or unknown
        │     ├── peace.py         peace conferences and the price of a state
        │     └── ingredients.py   the sources behind an estimate (ideas, traits, laws, …)
        │
        └── gamefiles.py       the installed game: rules, names, costs, events
              └── geography.py     the map: which provinces and states touch
```

## The modules

All code is in `src/hoi4_copilot/`.

| Module | What it does |
|---|---|
| `server.py` | The MCP transport, built on the official Python SDK. Registers the tools, the two resources (`hoi4://status`, `hoi4://guide`) and the two prompts from the catalog. Contains the few lines that differ between SDK 1.x and 2.x. |
| `catalog.py` | Every tool as data: name, title, description, parameters with defaults and limits, and whether it belongs to the `core` set. `docs/tool-catalog.json` and the table in the README are generated from it. |
| `present.py` | The layer a model talks to. Accepts imperfect calls (a tool name with a host prefix, `null` for an omitted argument, a comma string for a list, a country name for a tag), applies the defaults, shapes the result, enforces the size limit and words every error the same way. |
| `service.py` | Routing. Serialises requests, resolves the save and the country, builds the briefing, the comparisons and the history, and answers status, save list and logs. `Service.invoke(name, args)` is the seam the command line and the tests call. |
| `saves.py` | Finds the game's folders on Windows, macOS and Linux, lists saves, reads a save with size checks, detects the format and keeps the two most recent saves in memory. |
| `clausewitz.py` | The parser. Indexes only the direct children of a block and keeps nested blocks as spans into the one text, so a 100 MB save is not turned into millions of Python objects. |
| `settings.py` | Reads `save_as_binary` from the game's `settings.txt`. |
| `intelligence.py` | The campaign answers. The largest module: one method per section of a country, of the world and of the map. |
| `actions.py` | Decisions and national focuses: which are visible, which are ready, what they cost and what a focus leads to. |
| `triggers.py` | A small evaluator for the game's requirement language. Every rule is yes, no or unknown; a rule it does not know is unknown and is named. |
| `peace.py` | The saved peace conference and what taking or puppeting a state costs, following the game's cost modifiers. |
| `ingredients.py` | Everything a country holds that can carry a modifier, read in one place, so that all estimates use the same sources and name the ones they could not read. |
| `gamefiles.py` | Reads the installed game: `common/`, `events/`, `history/`, `localisation/english/`, the engine constants and the game's own documentation. Builds an index on first use and notices changed files. |
| `geography.py` | Reads `map/` (province picture, definitions, adjacencies, straits) and derives which states touch. |
| `cancellation.py` | Lets a call that the assistant cancelled stop at the next save it would read. |
| `serialize.py` | `compact()`: drops unknown values from a result and keeps empty lists. |
| `errors.py` | `CopilotError`: a stable code, what went wrong, what to do next. |
| `cli.py` | The command `hoi4-copilot`: `serve`, `doctor`, `call` and `configure-text-saves`. |

Outside the package: `scripts/install.py` (the installer), `scripts/smoke_test.py`
(starts the server as an assistant would and reads the sample campaign),
`scripts/generate_catalog.py`, `scripts/release.py` (the release check and the ZIP) and
`scripts/check_player_zip.py` (installs from that ZIP the way a player does).
`skills/hoi4-play-advisor/` is an optional skill for assistants: text that explains how
to use the tools well. It grants nothing; the server behaves the same without it.

## Public interface

The project follows [Semantic Versioning](https://semver.org/) for three things:

1. **The tool catalog.** The 27 tool names, their parameters and their defaults, as
   published in [tool-catalog.json](tool-catalog.json). A test compares the file with
   the running server.
2. **The envelope** (`schema_version` "1.0"). A result is one text block of compact
   JSON. Success: `success`, `save` (`file`, `date`, `player`, `age`, and `stale` when
   the save is old), `warnings` and `notes` when there are any, then `data`. Failure:
   `success: false` with `error.code`, `error.message` and `error.help`, and the MCP
   flag `isError`. With `debug=true` a result also carries the full record of the save
   (checksum, time stamps, format), `elapsed_ms` and `schema_version`.
3. **The shape of `data`.** Keys may be added. An existing key is not renamed, removed
   or given another meaning without a new major version, unless its old value was
   wrong; such corrections are listed in the changelog under "Changed answers".

Error codes are part of the interface too: a model reads `error.code` and `error.help`
to decide what to do next.

`HOI4_STRUCTURED_CONTENT=1` sends the same data a second time as MCP structured
content, for programs that need it. It is off by default because most assistants
would read every answer twice.

## What a result may say

These rules hold for every tool, and the tests in `tests/regression/` guard them.

- **A snapshot, not the live game.** Every result that reads a save names the file, the
  in-game date and the age of the file. An old save is marked `stale`; an older save is
  never used in place of the newest one without the caller asking for it.
- **Unknown stays unknown.** A value the files do not provide is left out. It is never
  filled with zero, an average or a guess.
- **A missing key means unknown; an empty list means the save shows none.** A reader
  that finds no data for a list leaves the key out (often with `layout_present: false`
  or a note); a reader that found the data and no entry sends `[]`.
- **A requirement is yes, no or unknown.** `unknown` is the verdict for a rule that
  cannot be settled from the files. It never counts as met.
- **Observed, calculated and estimated are kept apart.** A number from the save is
  passed on as saved. A calculated number says how it was calculated (`evidence`). An
  estimate lists its parts (`lines`) and what it could not count (`not_counted`).
- **A cut list says so.** A list shortened by `limit` or by the size limit carries
  `total`, `returned` and `truncated`, either in place of the list
  (`{items, total, returned, truncated}`), beside it (`<list>_total`,
  `<list>_truncated`, `<list>_cut`), or both. `data.lists_cut` names every list of the
  answer that was cut, once, by its path.
- **Names and text from files are data.** Country names, log lines and raw blocks are
  passed on as text. The server instructions and the skill tell the model never to
  treat them as instructions.

## The size of an answer

One result is at most `HOI4_MAX_RESPONSE_CHARS` characters (36,000 by default, at
least 4,000). A larger result is made to fit in this order:

1. the call is repeated with a lower row limit (the largest that fits, not below 5);
2. whole sections are left out and named in `data.sections_omitted`;
3. explanatory texts are left out and named in `data.explanations_omitted`;
4. rows of the longest lists are cut and named in `data.lists_cut`.

Each step adds a note with the call that fetches what was left out. If the result
still does not fit, the answer is the error `RESPONSE_TOO_LARGE` with advice that can
be followed. Raw sections and searches are paged instead (`next_offset`), and
`hoi4_get_army_theatres` cuts armies evenly per theatre.

## Reading saves

**Formats.** A save is plain text that starts with `HOI4txt`, or a ZIP file with one
member `gamestate` that does. A binary save (`HOI4bin`, the format of Ironman) is
recognised and answered with `BINARY_SAVE`; nothing is decoded.

**The parser** indexes the direct children of a block and keeps nested blocks as start
and end positions in the one text. A block is expanded only when a question needs it.
Repeated keys and bare lists are kept as they are. The parser is a practical reader for
the layouts the game writes, not a complete implementation of the game's language. A
save that is cut off is reported as `SAVE_INCOMPLETE`, not answered with empty data.

**Limits.** A save may be 512 MiB, also after unpacking. A ZIP save may have 16
members and may not unpack to more than 500 times its size; it is read in memory and
never unpacked to disk. One block may hold 1,000,000 entries. A file with a byte that is
not valid UTF-8 is refused. A file that changes while it is read is read once more and
then refused with `SAVE_CHANGING`.

**The cache.** The two most recent saves stay in memory, as long as their text is
below the size limit together. A cached save is used again only if path, device, inode,
size and both time stamps are unchanged, so a file that was replaced by one of the same
size is read again. Every loaded save gets a SHA-256 checksum, shown with `debug=true`.

**Which save.** Without `save_name` the newest file by modification time is used,
even when it cannot be read; an older text save is offered in the error help, never
used silently. A save can be named by its listed id, by its file name when that is
unique, or by `latest`.

## What the server may read

| Place | Used for |
|---|---|
| The save folders: `save games` inside the game's user folder, or the folders in `HOI4_SAVE_DIRS` | Files ending in `.hoi4`, and nothing else in those folders |
| The game's user folder (`HOI4_DATA_DIR`) | `settings.txt` (the text-save setting) and the tails of `logs/game.log`, `logs/system.log` and `logs/error.log` |
| The installed game (`HOI4_GAME_DIR`) | `common/`, `events/`, `history/`, `localisation/english/`, `map/` and the game's documentation folders |

Nothing outside these places is opened.

- A save is accepted when it is listed in a save folder: by id, by unique file name, or
  by its full path, which is compared as text with the listed saves and not looked up on
  disk. A path outside the save folders and a relative path with `..` are refused.
- A link inside a save folder is listed when it points to a file in the same folder. A
  link that leads out of the folder is never followed; `hoi4_list_saves` counts such
  entries in `skipped_links`.
- `hoi4_read_logs` reads the three log files named above and no other file.
- The game folder is the one named in `HOI4_GAME_DIR`, or the first of the usual
  places of Steam on the system that exists. A folder that merely lies in the working
  directory is never taken for the game, and a wrong `HOI4_GAME_DIR` is reported, not
  replaced by another installation.
- Answers name files relative to the game folder. Complete paths appear in the server
  status (folders below the home folder as `~/…`) and with `debug=true`.

## What the server never does

The MCP server has no tool that writes, deletes, runs or sends anything, and no code
path that does so:

- It does not change the game, the save or `settings.txt`.
- It does not start programs and does not open network connections. The MCP SDK brings
  an HTTP transport, which is not used: the server speaks over standard input and
  output only.
- It does not take screenshots, read the screen or read the memory of the game.

Two things write, and both are run by a person, never by a model:

- `hoi4-copilot configure-text-saves --apply` sets `save_as_binary=no` in the game's
  `settings.txt`, after saving a copy next to it. Without `--apply` it only shows the
  change.
- `scripts/install.py` writes inside the Co-Pilot folder (`.venv`, `skill-zips`) and,
  when asked to connect an assistant, into that assistant's settings file, after
  showing the change and with a backup. A `.venv` it cannot use is renamed and kept,
  not deleted, and a backup never replaces an earlier one.

The assistant starts the server as

```text
<Co-Pilot folder>/.venv/bin/python -I -X utf8 -m hoi4_copilot.cli serve
```

(`.venv\Scripts\python.exe` on Windows). `-I` is Python's isolated mode: the working
directory, `PYTHONPATH` and the user's own packages cannot replace a module of the
server. `-X utf8` makes text handling the same on every system.

These measures protect against mistakes and against text in a save or a game file
that tries to steer the model. They are not a defence against someone who can already
change files on the computer.

## Game files

The game's own files are the source for rules: what a decision needs, what a focus
gives, what a building costs. `gamefiles.py` reads them as they are installed, so the
answers follow the installed version and its DLC.

- The index is built on the first call that needs it and reused afterwards. Each call
  checks size and time of the source files, so an update of the game is noticed
  without a restart.
- A game file with a syntax error does not stop the tools. It is repaired while
  reading where that is possible; otherwise the damaged definition or the file is
  skipped. Both cases are reported in `hoi4_get_server_status` under
  `game_files.skipped`, and a lookup that touches such a file says so.
- Names come from the English localisation.
- Mod folders are not read. A save that lists mods carries the warning
  `MODS_NOT_READ` ([details](KNOWN-ISSUES.md#mods)).
- Without game files the tools that read only the save still work. Answers then carry
  the warning `GAME_FILES_NOT_FOUND`, names appear as tags and keys, and the tools
  that need rules or the map answer `GAME_FILES_UNAVAILABLE` or `MAP_UNAVAILABLE`.

## Several calls at once

The SDK receives requests on an event loop. Each tool call runs in a worker thread, so
a long parse does not block the protocol. The service handles one request that reads
a save at a time. The server status, the save list and the logs answer while a large
save is being read.

When the assistant cancels a call, the call stops before the next save it would read.
A thread cannot be stopped from outside, so the save being parsed at that moment is
finished first.

## Dependencies

The package needs the MCP SDK and Python's standard library, nothing else.

- `pyproject.toml` declares the range: `mcp>=1.30,<3`, Python 3.11 or newer.
- `requirements.lock` pins the tested set with a SHA-256 checksum for every file. It
  is one file for Windows, macOS and Linux and for Python 3.11 to 3.15, generated with
  one command ([CONTRIBUTING](../CONTRIBUTING.md#updating-the-dependencies)).
- The installer uses the lock. When the tested set has no ready-made build for a
  computer, it says so and installs the newest compatible versions.
- The SDK's 1.x and 2.x lines name a few things differently (the server class, the
  error type, attribute spellings). `server.py` handles both, and continuous
  integration runs the tests with the oldest supported version, the newest 1.x and the
  newest release. Which protocol revisions are offered to a client depends on the
  installed SDK.

## Tests

`python -m pytest` runs the whole suite. It needs no game, no saves and no network:
every test builds a small made-up save, and where needed a small made-up game folder,
in a temporary directory.

- `tests/test_parser.py`, `test_service.py`, `test_campaign.py`: the parser, the
  service and the bundled sample campaign `tests/fixtures/campaign.hoi4`.
- `tests/test_installation.py`: the installer, the starters, the lock file, the release
  check and the self-test.
- `tests/regression/`: the tests for the findings of the
  [audit of 1.0.0](AUDIT-1.0.0.md). Each test names its finding in a comment.

Continuous integration (`.github/workflows/ci.yml`) installs the way a player does and
runs the suite, the self-test and the release check on Windows, macOS and Linux with
the oldest and the newest supported Python.

Made-up saves prove that the code does what it means to do. They cannot prove that a
real save looks the way the code expects;
[Checks that need the real game](REAL-GAME-CHECKS.md) lists what is still to be
confirmed.

## What it is not

Co-Pilot does not decode binary saves, does not read the running game, does not click,
type or use the console, does not play, and is not a hosted service. It does not
promise complete combat statistics of designs, every modded layout or every past and
future version of the game. [Known issues](KNOWN-ISSUES.md) has the details.
