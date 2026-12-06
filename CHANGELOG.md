# Changelog

All notable changes to HOI4 Co-Pilot are recorded in this file. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project follows
[Semantic Versioning](https://semver.org/). The public interface is the tool catalog in
[docs/tool-catalog.json](docs/tool-catalog.json) together with the rules in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#public-interface).

## [1.1.0] - 2026-12-06

Version 1.0.0 was reviewed from end to end: the parser, the readers of the game files,
every tool, the installer, the packaging and the documents. The review recorded 749
findings. This release fixes 684 of them; 58 stay open until someone can check them
against the running game, and 7 were settled differently or left to the owner. The
[audit of 1.0.0](docs/AUDIT-1.0.0.md) lists every finding with what was done about it
and the test that guards it, and [Known issues](docs/KNOWN-ISSUES.md) says what is still
uncertain.

The release also brings one installer for Windows, macOS and Linux, step-by-step guides
for [Windows](docs/WINDOWS.md) and [macOS](docs/MACOS.md), support for the current MCP
SDK, a test suite and continuous integration.

No tool was removed or renamed, and no parameter changed its meaning. Some answers
changed where 1.0.0 stated something it could not know or used one key for two things;
they are listed under [Changed answers](#changed-answers).

### Upgrading from 1.0.0

1. Download the new version and unpack it to a new folder (or `git pull`).
2. Quit your assistant and run the installer for your system: `install-windows.bat`,
   `install-macos.command`, or `python3 scripts/install.py` on Linux. The guides for
   [Windows](docs/WINDOWS.md) and [macOS](docs/MACOS.md) show every step.
3. Let the installer connect your assistant again. The folder settings of the existing
   entry (`HOI4_GAME_DIR`, `HOI4_DATA_DIR`, `HOI4_SAVE_DIRS`) and its other options are
   kept; only the command that starts the server is replaced.
4. Upload or copy the advisor skill again: `skill-zips/hoi4-play-advisor.zip`, which the
   installer builds ([how](docs/CLIENTS.md#the-advisor-skill-optional-recommended)).
5. macOS only: 1.0.0 installed itself under
   `~/Library/Application Support/HOI4 Copilot/releases`. That folder is no longer used
   and can be deleted once the assistant works with the new installation.

### Added

- **One installer for Windows, macOS and Linux.** `install-windows.bat` and
  `install-macos.command` start `scripts/install.py`, which builds a private environment
  in `.venv`, installs the tested packages with checksum verification, tests the
  installed server on a bundled sample campaign, looks for the game and the saves, and
  connects Claude Desktop, Claude Code, Codex or another app (`--connect`). It needs
  nothing but a standard Python. It is careful with what is already there: a `.venv` it
  cannot use is renamed and kept, never deleted; every backup of a settings file gets a
  name of its own; a settings file that is locked is reported before anything is
  written, and one that is a link keeps its link; and the commands it prints name the
  folders in use, so the next step changes the right `settings.txt`. On Windows it
  prints shell-specific commands when paths need different quoting in PowerShell and
  Command Prompt.
- **Guides.** [docs/WINDOWS.md](docs/WINDOWS.md), [docs/MACOS.md](docs/MACOS.md) and
  [docs/CLIENTS.md](docs/CLIENTS.md) for players; a rewritten
  [installation reference](docs/INSTALL.md), [architecture](docs/ARCHITECTURE.md),
  [known issues](docs/KNOWN-ISSUES.md) and [saves](docs/SAVES-AND-ROSETTA.md) page;
  [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and an issue template.
- **A test suite and continuous integration.** The tests run without the game, personal
  saves or a network connection. `tests/regression/` covers the fixed findings. The
  workflow in `.github/workflows/ci.yml` installs as a player does and runs everything
  on Windows, macOS and Linux with Python 3.11 and 3.15, and with the oldest and the
  newest supported MCP SDK. On each system it also builds the ZIP that players download,
  unpacks it into a folder with spaces in its name and installs from it with the starter
  a player double-clicks (`scripts/check_player_zip.py`).
- **MCP SDK 2.x.** The server runs on SDK 1.30 and newer and on the 2.x line
  (`mcp>=1.30,<3`). `requirements.lock` pins the tested set, with checksums, for all
  three systems and for Python 3.11 to 3.15.
- **Cancelling.** A tool call the assistant cancels stops reading saves; the error code
  is `CANCELLED`.
- **Mods are named.** A save that lists mods carries the warning `MODS_NOT_READ`,
  because rules, names and the map are read from the installed game only.
- **Finding the folders.** On Windows the data folder is found when Documents was moved
  (for example by OneDrive backup). On Linux, Steam installed from Flatpak or Snap is
  found.
- **`hoi4_get_army_theatres`** has the parameters `theatre` (one theatre by name) and
  `limit` (armies per theatre, at most 22).
- **`HOI4_TOOLS`** accepts tool names separated by commas, spaces or semicolons, and
  `core` now has 14 tools: `hoi4_list_saves` and `hoi4_get_server_status` were added so
  that a small tool set can still explain why no save was read.
- **New error codes:** `CANCELLED`, `INVALID_PATH`, `INVALID_TOOL_SELECTION`,
  `NO_HOME_FOLDER`, `NO_PLAYER_IN_SAVE`, `SAVE_BLOCK_LIMIT`, `SETTINGS_NOT_WRITABLE`.
  **New warnings:** `MODS_NOT_READ`, `SAVE_TIME_IN_FUTURE`.
- **Server status** shows the settings in force (the answer size limit, the enabled
  tools, names in `HOI4_TOOLS` that were not recognised), whether the map is complete,
  and why a configured game folder was not accepted.
- **The advisor skill** has a shorter core and eight reference files, and its ZIP
  carries the licence and the version it was built from.
- **After a game patch** `python -m hoi4_copilot.ingredients "<game folder>"` lists
  kinds of modifier sources the estimates do not read yet.
- A licence notice in every source file, script and installer starter.

### Changed answers

Tool names, parameters and the envelope (`success`, `save`, `data`, `warnings`,
`notes`) are unchanged. These values and keys changed because the old ones were wrong,
misleading or too large to send:

- **An empty list now means "the save shows none".** 1.0.0 dropped every empty list,
  so "none" and "unknown" looked the same. A missing key still means unknown.
- **`world_tension_raw`** is the number as saved. `world_tension_pct` is left out when
  the saved number cannot be a share.
- **`hoi4_get_resources`:** `production_lines_need` is the shortfall the lines report;
  the earlier figure is under the new key `production_lines_use`.
- **Notes that were repeated on every row are sent once.** `hoi4_get_subjects`: the
  `autonomy.note` and `autonomy.effects_note` of each row are now `autonomy_notes` at
  the top. `hoi4_compare_countries` and `hoi4_get_campaign_history`:
  `factories_owned.how_the_game_counts` of each row is now `factories_owned_note`.
- **Occupation:** `territories[].states` is an object with `items`, `total`, `returned`
  and `truncated` instead of a plain list, and `core_decisions` follows `limit`
  (`core_decisions_count`).
- **`hoi4_get_doctrines`:** `limit` also bounds the alternatives (`alternatives_total`).
- **Comparisons and history:** the save records inside `hoi4_compare_saves` and
  `hoi4_get_campaign_history` carry `age` and leave out the checksum, the time stamps
  and the format unless `debug` is set. Key-number rows no longer repeat the factory
  panel. Rows of `hoi4_compare_saves` are named `factories_owned.civilian`,
  `resource_deficits.steel` and so on.
- **Cut lists:** every shortened list is reported once under `data.lists_cut`, by the
  path of the list. Lists of state names no longer end with a "+N more" entry.
- **`hoi4_get_army_theatres`** returns the 22 largest armies of each theatre and says
  how many there are; 1.0.0 returned all of them and could exceed the size limit.
- **Paths:** the server status shows folders below the home folder as `~/…` unless
  `debug` is set, and game-rule lookups name the game folder with `debug` only.
- **Laws:** a law whose requirement on stability or war support depends on an estimate
  is `unknown`, or carries `based_on_estimate` with an `estimate_note`.
- **Decisions:** a mission that is not running is `ready: no`; a decision category
  carries `available` (yes, no or unknown); decisions left out of the default list are
  counted (`not_ready_omitted`, `taken_once_omitted`) with a note on how to list them.
- **Focuses:** `gives` no longer lists effects aimed at other countries, and random
  effects read "chance of".
- **Full control of a state** (`has_full_control_of_state`, `is_fully_controlled_by`)
  no longer asks for ownership.
- **Peace conferences:** `per_loser` totals include the states you already demand,
  `winners` lists every saved winner, and an unknown bid status is a text, not a number.
- **`hoi4_list_saves`:** a file that cannot be read has the format `unreadable` with a
  `reason` (1.0.0 said `unknown`).
- **Intelligence agency:** upgrades and operation targets follow `limit` (default 10)
  instead of fixed lengths, and `ready` can be `unknown`.
- **The age of a save** is worded in steps that do not jump (seconds up to 2 minutes,
  minutes up to 2 hours, hours up to 2 days).
- **A repeated key in one block** gives its first value everywhere in an answer.
- **A wrong `HOI4_TOOLS` value** stops the server with `INVALID_TOOL_SELECTION` when no
  name in it is recognised. 1.0.0 silently enabled all 27 tools.
- **A save without a countries section** is `SAVE_INCOMPLETE`.
- **`hoi4-copilot call`** rejects unknown and wrongly typed arguments
  (`UNKNOWN_ARGUMENT`, `INVALID_ARGUMENTS`) before a save is read.

### Removed

- `install.command`, `launch.command`, `release-manifest.json`,
  `scripts/configure_clients.py` and `scripts/verify_integrity.py`: the versioned
  macOS installation with its launcher and hash manifest. The assistant now starts the
  Python of the private environment directly, in isolated mode (`-I`), and the release
  check works from the files git tracks.
- The committed `skill-zips/hoi4-play-advisor.zip`. The installer builds it from the
  skill files, so it can no longer differ from them.

### Dependencies and tooling

- Python 3.11 or newer; tested with 3.11 and 3.15.
- One direct dependency: `mcp>=1.30,<3` (1.0.0 declared `mcp>=1.10,<2`, a range whose
  lower end could not serve a tool result). The lock pins SDK 2.3.0.
- The build needs `setuptools>=77.0.3`, the first version that accepts the licence
  field as written. The licence itself is unchanged.
- The version is written in one place, `src/hoi4_copilot/__init__.py`.
  `scripts/release.py --check` compares the changelog, the generated catalog and the
  lock file with it, and looks for private paths, real saves and wrong line endings.
- `.gitattributes` keeps LF line endings everywhere and CRLF for the Windows starter.
- Dependabot proposes updates of the GitHub Actions once a month.

### Fixed

421 corrections, each with the number of its finding in the
[audit](docs/AUDIT-1.0.0.md). Findings that share a cause appear once.

#### Reading saves and finding folders

- A save that ends right after "key=" is reported as incomplete. (docs-07)
- A save without a countries section is reported as incomplete instead of answering with empty data. (reading-02)
- Strings with many escaped characters no longer cost extra memory per escape. (reading-13)
- A repeated key in a block gives the same value in every part of one answer. (reading-19)
- configure-text-saves --apply refuses a read-only or locked settings.txt before writing anything. (platforms-16)
- A folder setting that cannot be resolved gives the error `INVALID_PATH` instead of a traceback. (reading-09)
- An empty --data-dir or --save-dir no longer selects the working directory. (reading-14)
- configure-text-saves --apply: a refused write leaves no backup files and says that nothing changed. (reading-24)
- The server starts on a Python built without the lzma module. (packaging-25)
- One tool call scans the save folders once instead of once per loaded save. (performance-14)
- Windows: the save folder is found when Documents was moved, for example by OneDrive backup. (platforms-02)
- An absolute save name outside the save folders is refused without being looked up on disk. (platforms-04)
- Linux: saves and game files of Steam installed from Flatpak or Snap are found by default. (platforms-05)
- Server status says why a configured game folder was not accepted. (platforms-10)
- `NO_SAVES` names a missing save folder and how to set it, instead of asking the player to save again. (platforms-11)
- `hoi4_list_saves` reports how many linked entries were skipped. (platforms-19)
- The server starts without a home folder when `HOI4_DATA_DIR` is set; otherwise it says what to set. (platforms-21)
- A save whose file name is not valid UTF-8 can be selected by its listed id. (platforms-23)
- Archive errors name the save file and say what to do next. (protocol-18)
- `hoi4_list_saves` with no saves says which folders were searched and what to do. (protocol-20)
- Windows: OneDrive Documents folders are tried when the default user-data folder does not exist. (reading-01)
- A damaged ZIP save is always reported as `INVALID_ARCHIVE`. (reading-03)
- A relative `HOI4_GAME_DIR` is turned into an absolute path at start. (reading-07)
- The snapshot cache limit counts real memory, also for saves with non-Latin text. (reading-08)
- A ZIP save with too many members is refused before its member list is read. (reading-12)
- Saves named ".HOI4" are found; hidden ".`_name.hoi4`" files are no longer listed as unreadable saves. (reading-15)
- Messages no longer call the fixed size and age limits "configured". (reading-17)
- The shown age of a save no longer jumps at unit changes. (reading-20)
- Saves in a second save folder are listed on volumes that report no inode numbers. (regress2-17)
- A save with an absurdly large block is refused, and server status answers while a save is being read. (security-02)
- A folder in the working directory can no longer be taken for the installed game. (security-03)
- `SAVE_DIR_UNREADABLE` no longer suggests Full Disk Access. (security-15)
- A wrong `HOI4_GAME_DIR` is no longer silently replaced by another installation. (security-17)
- A save dated in the future has no age and carries the warning `SAVE_TIME_IN_FUTURE`. (security-18)
- A symbolic link that stays inside the save folder is listed as a save. (security-21)
- On Python 3.11.0 to 3.11.4 a rule such as tag != GER is read correctly (those releases have a fault in their regular-expression engine). (floors-10)

#### Game files and the map

- With no national focus left to start, the answer says that continuous focuses are not evaluated and where to look them up. (actions-25)
- Batches of more than twelve exact keys return full definitions. (claims1-15)
- One typo in an event, character or special project no longer stops every game-data tool; the definition is skipped and reported. (gamefiles1-01)
- A common/ file with one or two definitions is indexed by those definitions, not by their inner blocks. (gamefiles1-02)
- A typo in a unit, trait, idea-category, modifier or equipment file no longer makes the briefing and country tools fail. (gamefiles1-03)
- A definition with a syntax error can no longer slip into the index unreported when an earlier file was dropped. (gamefiles1-05)
- A syntax error in a game file is described as a game-file problem; nothing tells the player to save again. (gamefiles1-06)
- Every continuous focus can be looked up by its id, name and text. (gamefiles1-07)
- The test suite reads game files from small made-up game folders. (gamefiles1-09)
- A game file that had to be repaired while reading is named in lookups and in the server status. (gamefiles1-10)
- Changed character templates, state history files and wiki pages are noticed without restarting the server. (gamefiles1-11)
- An `on_action` merged from several files names all of them, and a typo in one file no longer breaks its lookup. (gamefiles1-13)
- An industrial organisation no longer lists inherited traits it removes, nor inherited bonuses an override deletes. (gamefiles1-14)
- A shortened industrial-organisation trait bonus is marked with `bonus_truncated`. (gamefiles1-15)
- A technology lists every equipment type it enables instead of the first twelve. (gamefiles1-16)
- Engine constants follow Lua: block comments, repeated names, indented tables and simple arithmetic are read correctly. (gamefiles1-17)
- A second ideas, characters, technologies, buildings or `state_categories` block in one file is indexed too. (gamefiles1-18)
- Localisation lines written KEY:0"Text" are read, and colour codes with a digit no longer show in names. (gamefiles1-19)
- A game folder without common/ is reported as holding no game rules instead of looking complete. (gamefiles1-20)
- The event sender index holds far less memory. (gamefiles1-21)
- File paths in answers use forward slashes on Windows too. (gamefiles1-22)
- A very long line in `00_defines.lua` can no longer stall the first game-data call. (gamefiles1-23)
- Reading a long definition page by page no longer loses characters between pages. (gamefiles2-01)
- A broken game or mod file is skipped and reported instead of being blamed on the save. (gamefiles2-02)
- A batch of exact keys keeps its full definitions; keys beyond limit are counted in detail. (gamefiles2-03)
- Asking for an exact key returns its definition even when other keys contain the same words. (gamefiles2-04)
- Chance weights in a `random_list` are no longer shown as state names. (gamefiles2-06)
- Events fired from chance branches and effect blocks are attributed to the right country. (gamefiles2-07)
- `sent_by` now finds events fired by ideas, technologies, characters and `on_action` lists. (gamefiles2-08)
- Looking up one definition no longer parses and keeps every event sender in memory. (gamefiles2-09)
- A lookup mentions game files it had to skip when they concern the question. (gamefiles2-10)
- A batch lookup names the keys it found nothing for (`not_found`). (gamefiles2-11)
- Event rows show the description and option texts the event itself names. (gamefiles2-12)
- Autonomy levels can be looked up by id, in-game name, folder and text. (gamefiles2-13)
- A focus reward lists only what the country taking it gets; random effects read "chance of". (gamefiles2-14)
- Sub-technologies are no longer described as having nothing to research first. (gamefiles2-15)
- Long engine constants can be continued with offset; an offset that applies to nothing is said so. (gamefiles2-16)
- Lists shortened inside a lookup row state their full length (`<field>_total`). (gamefiles2-17)
- Two definitions that share a key in different common/ folders are both found by key, folder listing and text search. (gamefiles2-19)
- The no-match message says engine constants were searched only when they were. (gamefiles2-20)
- A cost or value written through a file constant (@name) shows its real value and is priced correctly in available actions. (gamefiles2-21)
- Engine constants are read from code, not comments, and exponent notation is understood. (gamefiles2-22)
- Design stats that leave out a module the game files do not define say so (`stats_partial`, `modules_not_found`). (gamefiles2-23)
- A technology with several prerequisites notes that any-or-all is not known from the files. (gamefiles2-24)
- Paged definitions join to the full text at every page size. (gamefiles2-25)
- Peace rule texts use the installed bid factors and say which built-in defaults were used. (peace-20)
- Peace cost modifiers given as script constants are applied, or reported when unreadable. (peace-22)
- State resources and categories ignore commented-out lines in state history files. (peace-23)
- Text search over game files no longer keeps a second copy of the script in memory. (performance-12)
- The server status checks the game files for changes once per call instead of twice. (performance-15)
- An offset beyond the end of a definition is reported instead of returning an empty text. (protocol-21)
- Odd wiki pages and very deep nesting no longer cost excessive time. (security-14)
- Border answers and the server status now say when the map is incomplete (for example a missing map/adjacencies.csv). (ingredients-12)
- A provinces.bmp from which no border can be read is refused instead of answering that countries share no border. (ingredients-13)
- A damaged row in map/definition.csv no longer disables the map tools; a missing map file is named in the error. (ingredients-15)
- A damaged or wrong provinces.bmp can no longer use many times its size in memory; it is refused with a reason. (ingredients-16)

#### Requirements, decisions, focuses, peace conferences and estimates

- Custom costs are checked, and a mission that is not running is no longer shown as ready. (actions-01)
- A category asked for by name whose decisions are all hidden for now is returned, not "no match". (actions-02)
- A state a decision is already running or cooling down on is no longer counted as a ready target. (actions-03)
- Decisions left out of the default list are now counted, with a note on how to list them. (actions-05)
- Running decisions and missions are always listed with status and `days_left`, even when hidden now. (actions-06)
- Closed focus branches are left out; a DLC-gated branch is unknown when the save lists no DLC. (actions-07)
- A decision category that is locked no longer lists its decisions as ready or sorts first. (actions-08)
- Joint focuses a tree pulls in are offered with the tree. (actions-09)
- A decision whose cooldown has 0 days left is no longer reported as on cooldown. (actions-11)
- `leads_to` no longer advertises focuses that can never be taken, and names other prerequisites. (actions-12)
- With a row limit, ready decisions of every category are shown before not-ready ones. (actions-13)
- A capitulated country is offered only focuses that set `available_if_capitulated`. (actions-14)
- Focus days follow the installed `FOCUS_POINT_DAYS`, and the focus in progress shows `days_left`. (actions-15)
- A joint focus in progress no longer makes the server report a focus tree called "joint". (actions-16)
- When the save names no focus tree it is inferred from the saved focuses if they point to exactly one. (actions-17)
- A timed decision saved with a state the server does not know is now "unknown" instead of "already active". (actions-18)
- Cut focus exclusions, descriptions and per-target reasons now say they were cut. (actions-22)
- A decision whose cost is a script constant or variable is "unknown", not free and ready. (actions-23)
- Decisions that target a country that does not exist yet (release, restore) are evaluated. (actions-24)
- `decisions_total` counts the same decisions with and without the category filter. (claims1-10)
- Repeated `hoi4_get_available_actions` calls on one save reuse the evaluated decision list. (performance-11)
- Without a states block in the save a country target is unknown, not ready. (regress2-10)
- Failed rules of a target that is not ready carry `failed_total` when cut to two. (regress2-11)
- A joint focus no tree pulls in gives `tree_known` false, not a list of every joint focus. (regress2-14)
- One-shot decisions already taken are counted (`taken_once_omitted`) instead of vanishing. (regress2-18)
- `max_now` is written when it is 1; a missing `max_now` means unknown. (skill-10)
- Maintainers can check after a game patch that no new kind of modifier source is missing from the estimates. (hygiene-06)
- Dynamic modifiers saved as disabled no longer count towards stability and political power; all saved blocks are read. (ingredients-01)
- Estimates name held ideas, traits, decisions and landmarks they could not read instead of leaving them out silently. (ingredients-02)
- Advisor and law prices, the popularity stability factor and the overlord share no longer lose the third decimal of a factor. (ingredients-05)
- Ruling leader traits are read from the ruling character itself, not from another character with the same template. (ingredients-06)
- For a leader saved with several roles only the ruling party's role counts; if that cannot be told, it is named, not guessed. (ingredients-10)
- Modifiers written with a script constant (@name) are counted, or named in `not_counted` when the constant is not defined. (ingredients-11)
- A balance of power that the game files cannot place is named in `not_counted` instead of being ignored. (ingredients-25)
- Peace prices: a rival's standing demand now adds x1.15 and a contested state is priced as a re-bid (x1.2), as the rules text says. (peace-01)
- `demands_by_loser` counts now add up: a state re-bid successfully is yours, no longer also contested. (peace-02)
- Peace cost modifiers gated on a country existing now check whether it owns a state. (peace-03)
- Peace prices: `is_fully_controlled_by` no longer requires owning the state; unknown control is listed as an unknown modifier. (peace-04)
- Peace cost modifiers that compare with ROOT/FROM (`has_government` = ROOT, tag = root) are now evaluated instead of dropped. (peace-06)
- Faction-rule peace discounts now apply when the save keeps factions inside a `factions` block. (peace-07)
- `hoi4_get_wars` now reports a rival who bids on your demanded state in a later turn (`rival_bid_since`). (peace-08)
- A finished peace conference now names its winners and losers and says whether the asked country took part. (peace-09)
- Peace bids now show the puppet or liberate target and label unknown status codes. (peace-10)
- `per_loser` totals now cover every state of the loser and show what you already demand and what is left to pay. (peace-11)
- `hoi4_get_states` now says when you already demand a state or its owner was puppeted in the conference. (peace-15)
- `hoi4_get_wars`: `per_loser_total` says when the per-loser list is cut to six rows. (peace-16)
- `hoi4_get_wars`: unsure peace prices now come with `cost_range`, also per loser. (peace-17)
- Peace conference winners with no score left are now listed; `winners_total` added. (peace-18)
- State value: missing population or a building the game files do not define is now named and flagged (`value_unsure`). (peace-19)
- Peace costs are rounded once from the exact state value (fixes prices that were one off). (peace-21)
- A peace bid saved without a negotiator no longer fails `hoi4_get_wars`. (peace-24)
- Core-state quantifiers are unknown for a country without a saved cores block. (regress2-07)
- A saved event target that is not a country or state is no longer treated as absent. (regress2-19)
- Variable and array checks inside a state scope no longer use the country's numbers; the state's own values or unknown. (triggers-01)
- A law rule on stability or war support is checked against every value the estimate can take: unknown where the answers differ, otherwise marked `based_on_estimate`. (triggers-03)
- `all_controlled_state` / `all_core_state` are unknown, not "no", when membership of every candidate state is uncertain. (triggers-04)
- FROM now always means the decision target, and owner = { } rules are checked on the owner country, not on the state. (triggers-05)
- An if whose limit fails now holds inside OR and NOT, as it already did on its own. (triggers-06)
- controller = { } is unknown when who holds the state is unknown, instead of assuming the owner. (triggers-08)
- An else without a preceding if is reported as unknown instead of being demanded as a requirement. (triggers-09)
- `has_doctrine` is unknown, not "no", when the save holds no doctrine data for the country. (triggers-10)
- `is_capital` and `is_core_of` are unknown for a country whose block saves no capital or cores. (triggers-11)
- `has_country_flag` gives one answer in every form: unknown when the country has no saved flags block. (triggers-12)
- `has_government` = ROOT or a country tag compares governments instead of failing against an ideology name. (triggers-14)
- A country flag saved without a number is shown as "set" on decision and focus rows. (triggers-15)
- Rows say when their variables or flags evidence was cut (`variables_total`, `flags_total`) and show missing variables as "not set". (triggers-16)
- `any_neighbor_state` is unknown when a neighbouring state is missing from the save, not a confident "no". (triggers-17)
- A state whose owner the save does not give is unknown for ownership rules, not "owned by nobody". (triggers-18)
- Rules like tag != SPR are unknown instead of being read as tag = SPR. (triggers-19)
- The legend of available actions states that `is_debug` is taken as off, so debug-only decisions are not listed. (triggers-20)
- Decisions with many state targets are evaluated much faster: country-level state quantifiers are walked once. (triggers-24)
- Tests cover the requirement evaluator, with truth tables and unknown-stays-unknown checks. (triggers-25)
- `has_full_control_of_state` and `is_fully_controlled_by` no longer ask for ownership: holding every province of the state is enough. (triggers-02)

#### Campaign answers

- `max_now` counts political power gates, command power and navy/air XP costs, and is left out when a cost cannot be followed. (actions-04)
- Laws the server leaves out of the options are now named (`not_listed`) instead of silently missing. (actions-19)
- Armies with no supply hub in reach now say so (found: false) instead of losing every hub key. (claims1-02)
- Sea regions, the focus list and diplomacy opinions now say when they were cut (truncated flag, `lists_cut` and note). (claims1-07)
- Sea control never answers a different sea for an unmatched name; it lists what was not found and the closest saved names. (claims1-08)
- Army theatre and state answers send explanatory text only for the fields they contain. (claims1-24)
- Air region balance shows unknown, not 0, for air superiority the save does not hold, and describes what it covers. (claims2-12)
- Save comparison names each save briefly; full provenance only with debug. (claims2-22)
- Modifier sources whose value is not in the save are named as not counted instead of silently treated as zero. (ingredients-03)
- Estimate sections label a source the same way everywhere and list the autonomy level among the sources read. (ingredients-23)
- Law readiness no longer gives a firm yes/no on war support or stability when the estimate leaves a term open; such rows are marked. (intel1-01)
- Stability and war support estimates no longer guess the war role; an unsaved role is listed under `not_counted` with its real values. (intel1-02)
- Advisor candidates whose visible rule fails are no longer listed as ready to hire. (intel1-03)
- A held law from a mod, a later patch or a country-specific list is now recognised as the current law and no longer offered as an option. (intel1-04)
- World tension now says which save layout it was read from and how. (intel1-05)
- A character with two advisor roles in one slot now has each role judged by its own rules. (intel1-08)
- World tension is unknown, not 0 %, when its entries cannot be read, and is never negative. (intel1-09)
- The focus section, the political power estimate and the briefing now agree on whether a focus is selected. (intel1-10)
- State manpower counts every held state and is marked incomplete when a held state has no manpower pool. (intel1-11)
- A production line with no working factory no longer shows an average efficiency. (intel1-12)
- Production field notes no longer contradict the data they are sent with. (intel1-13)
- A cut advisor candidate list is now reported in `lists_cut`, and cut trait lists carry `traits_total`. (intel1-14)
- Division templates now say that `combat_width` is the base width without technology or doctrine changes. (intel1-21)
- A law or advisor that is unknown because political power cannot be read now says so. (intel1-22)
- Tests cover the stability, war support, political power, law and advisor estimates. (intel1-23)
- `world_tension_raw` now holds the number in the save instead of a derived fraction. (intel1-25)
- Diplomacy opinions say when rows were cut; each row lists the five largest opinion modifiers and how many exist. (intel2-01)
- `hoi4_get_sea_control` flags a cut region list and states that regions are ordered by enemy dominance share. (intel2-02)
- Navy no longer reports 0 task forces in port and at sea when the game map is unavailable; unplaced ones are counted. (intel2-03)
- Political power lines say when they were cut and still add up to the daily estimate. (intel2-06)
- Diplomacy subjects follow limit and the autonomy legend is stated once, so large overlords get an answer. (intel2-07)
- Special projects no longer report "0 can start now" without game files or a zero count without a saved project pool. (intel2-08)
- The extra battalion row is reported as unknown, not "not reached", when the save has no doctrine record. (intel2-09)
- The briefing counts divisions by template name instead of raw template ids. (intel2-10)
- Carrier summary no longer shows a partial plane total as complete. (intel2-12)
- Occupation garrison and factory sums are left out, with observed sums and counts, when a record is missing. (intel2-13)
- Occupation no longer states a default garrison when the save holds no occupation record for the country. (intel2-14)
- Cut commander and faction member lists are flagged the standard way and appear in `lists_cut`. (intel2-15)
- The variables section counts what it leaves out and names the raw-block tools for variables beyond the limit. (intel2-16)
- Regression tests now cover strait status, military access, carriers, special projects and diplomacy helpers. (intel2-24)
- Factories in a state you own but another country holds are no longer counted as yours; they are listed separately. (intel3-01)
- Construction panel says which occupied-state factories its estimate leaves out. (intel3-02)
- Construction queue: a province building is no longer shown with its province id as the state when game files are missing. (intel3-03)
- Officer Corps spirits are "unknown", not ready, when the branch experience is not in the save. (intel3-04)
- Territory: a cut core-decision list is marked with its full count, and every state keeps its `core_via` entry. (intel3-05)
- The "Owned may be one lower" hint no longer appears when there is nothing that could round down. (intel3-06)
- One trade deal is now worth the same number of civilian factories for the seller and the buyer. (intel3-07)
- Construction panel never shows negative factories or more in use than the total; the uncapped demand is shown beside it. (intel3-08)
- The construction panel note and `tooltip_lines` now describe the same Owned / From occupation split. (intel3-09)
- Without the game's non-core factory rule, Owned is given as a range instead of an invented number. (intel3-12)
- Regression tests now cover Owned factories, trade factories, consumer goods, the construction panel and Officer Corps spirits. (intel3-13)
- A saved doctrine track is shown under the track its subdoctrine belongs to, not by its position in the save. (intel3-14)
- Doctrine reward effects, track alternatives and MIO trait texts say when they were cut, and are cut at whole entries. (intel3-15)
- Doctrine lookup no longer says a doctrine is inactive when the save holds no doctrine record. (intel3-16)
- Air region balance counts the player's subjects and overlord on the friendly side. (intel3-17)
- Occupation: the states of each territory are cut to limit and say so (items, total, returned, truncated). (intel3-18)
- Officer Corps spirits are ready only when the saved experience really covers the cost; shown experience is rounded down. (intel3-19)
- Air: active mission wings are unknown, not 0, when the save holds no wing layout. (intel3-20)
- Territory lists that were cut now appear in `lists_cut` and in the "Some lists were cut" note. (intel3-21)
- Intel networks no longer depend on how many countries a save holds. (intel4-01)
- Operations: ready now checks the operation rules and free operatives, and can be unknown; unchecked parts are named. (intel4-02)
- Agency upgrades are no longer shown as ready while the agency is missing or another upgrade is in progress. (intel4-03)
- Intelligence: upgrade and operation lists follow limit and say when they were cut. (intel4-04)
- Cryptology figures are left out, with a note, when the game files cannot say what completed upgrades give (no more 0 / 12000). (intel4-05)
- Operatives: a mission saved as a block now shows its kind and target. (intel4-06)
- Intelligence: saved networks, tokens, operations and intel are reported even when the agency block is missing. (intel4-07)
- `max_now` is no longer 0 or too low for a decision that spends army experience without requiring it. (intel4-08)
- Character lookup: a save without character records says the holder is unknown instead of "nobody recruited". (intel4-10)
- Tests now execute the intelligence, commander and character readers. (intel4-11)
- A commander is no longer shown leading a formation whose saved leader has the same id but another type. (intel4-13)
- The country-leader role of a saved character is read the same way everywhere, in either saved form. (intel4-14)
- `has_equipment` is unknown, not no, when stock of an unidentified type could decide it. (intel4-15)
- Dynamic civil-war countries (D01) are named after the country they split from and can be found by name. (intel4-16)
- Intelligence evidence states the crypto define values actually used and says when a built-in default replaced one. (intel4-18)
- The ruling leader and its traits are kept when another party's leader cannot be resolved. (intel4-19)
- Intelligence: unsaved network strength, operation counts and decryption progress are left out instead of 0 or 1. (intel4-20)
- Cryptology: fractional upgrade values are summed instead of being cut per level. (intel4-22)
- Three-way wars: a side's casualties no longer include losses of a war fought inside the other side. (intel5-01)
- Logistics counts the hubs, ports and railways of your subjects and your overlord as your side, also without a shared faction. (intel5-02)
- Logistics and borders state their search limit (14 and 8 land steps) and report "none found" explicitly. (intel5-03)
- Autonomy effects keep their saved key as description when the game has no text for it (mods, scripted effects). (intel5-05)
- A supply hub beside a railway is no longer reported as rail-connected; the answer shows the railway is only next to it. (intel5-06)
- Subjects with more than 8 autonomy effects show the largest ones and say how many there are. (intel5-09)
- Resources: `top_states` and `from_subjects` use the same figure (amount x efficiency) and show the saved amount when it differs. (intel5-10)
- Logistics no longer reports 0 hubs, ports or railways when the save has no province records or the map lacks the state. (intel5-11)
- Wars: the side that opened a conflict is the attacker, not the side with more declarations; ties are reported as unknown. (intel5-13)
- Wars: a wargoal a faction member holds against you or another member is now listed. (intel5-16)
- Wars: an enemy with no losses yet keeps the start date of its war and who declared it. (intel5-17)
- Resources: `production_lines_need` is now the unmet need, as in `hoi4_get_production`; what the lines use is `production_lines_use`. (intel5-22)
- Internal cleanup of the supply and resource code (dead fallback, unread fields, a catch-all except). (intel5-24)
- Army theatres no longer report island or overseas garrisons as encircled when no enemy land surrounds them. (intel6-01)
- Country comparison rows hold key numbers only, so twelve countries fit the response budget. (intel6-03)
- Pocket checks treat land of subjects, overlords and countries granting military access as friendly. (intel6-04)
- Save comparison shows changes in owned factories and resource deficits. (intel6-05)
- Enemy states and ports behind a front are listed nearest first, and cuts are counted. (intel6-06)
- Army theatres no longer fail when a pocket spans a state without a localised name. (intel6-07)
- Saves of one campaign compare even when the DLC or mod list changed; the change is noted. (intel6-08)
- The campaign briefing sends the factory panel once. (intel6-10)
- The limit of free building slot states is now the number of states returned. (intel6-11)
- Two separate pockets in one state are reported as two pockets. (intel6-12)
- The low air effectiveness alert checks every wing and keeps its evidence to the limit. (intel6-13)
- The no-focus alert reports saved focus days for every way a save can spell "no focus". (intel6-14)
- Free building slots no longer call states non-core when the save does not list cores. (intel6-15)
- State queries no longer fail for a state whose provinces another state file took over. (intel6-16)
- The factory request alert still appears when one production line lacks a count. (intel6-17)
- Build-cost note quotes multipliers from the installed game rules, not fixed figures. (intel6-19)
- World overview lists only countries that hold states and gives world tension as saved. (intel6-20)
- `controlled_by` state lists follow limit and count the states left out. (intel6-21)
- Building-slot questions without game files now name the missing game files. (intel6-22)
- Added regression tests for pockets, fronts, land battles, building slots and state control. (intel6-25)
- Sea control, air balance, logistics and encirclement checks treat your subjects and overlord as your side, like the war tools do. (invariants-05)
- A briefing of a country without saved values no longer claims there are no alerts. (invariants-21)
- Design statistics are computed only for the designs shown, not for every design of every country. (performance-08)
- Subject lists, country comparisons and campaign history give their explanations once per answer instead of once per row. (performance-09)
- Faster war, overview and briefing answers in saves with large factions. (performance-17)
- The campaign briefing computes production, army and air once per call. (performance-18)
- Empty army theatre and state answers are no longer mostly legend text. (protocol-23)
- Shortened lists in army theatres (orders, enemy fronts, pockets) now say how many rows exist. (regress1-03)
- The "No focus selected" alert no longer claims 0 saved days when the save holds no progress value. (regress1-05)
- A damaged world tension value no longer breaks the world overview on the command line. (regress1-08)
- A corrupt, enormous number in a save no longer makes whole tools fail. (regress1-09)
- An unexpected value type in a design version or an idea list no longer makes tools fail. (regress1-10)
- A scalar world tension above 1 is reported as unreadable instead of as a hundred times less tension. (regress1-14)
- Army theatres mark the cut to 22 armies per theatre and can filter by theatre or army name. (regress3-01)
- Factory summary states how Owned and From occupation are split and that the split is not checked against the game tooltip. (skill-05)
- `hoi4_get_country_details` accepts `fields=["equipment_designs`"] like the other production parts. (tolerance-18)
- `hoi4_get_states` and `hoi4_get_sea_control` send an empty list when no state is split and no strait is closed. (claims1-22)
- `hoi4_get_logistics` leaves armies out, with a note, when the save holds no unit data, instead of reporting none. (invariants-21)

#### Countries, save selection, status and logs

- A list the save shows to be empty is now sent as an empty list instead of a missing key. (surface-04)
- The legend of `hoi4_get_available_actions` defines every key it mentions. (actions-20)
- A category hidden at the saved date is reported as matched but not visible. (actions-21)
- A decision category closed to the country is explained instead of denied. (claims1-13)
- The briefing is no longer flagged as cut for its technology sample. (claims1-21)
- Campaign history limit counts saves of the campaign, not files in the folder. (claims2-01)
- An exact country tag is always the first row of `hoi4_list_countries`. (claims2-08)
- Searching the country list for England returns the United Kingdom, not a look-alike. (claims2-09)
- Repeated country blocks are announced and each can be read. (claims2-13)
- Server status shows the configuration in effect. (claims2-15)
- Long comma lists in `hoi4_list_countries` are searched in full. (claims2-19)
- A text search for doctrines returns doctrines only. (gamefiles2-05)
- Fault messages say where to report them. (hygiene-07)
- Server status no longer sends the full home folder path. (hygiene-10)
- Changed map files are picked up without waiting for a new save. (ingredients-14)
- `hoi4_get_resources` tells a missing resource ledger from a wrong resource name. (intel5-21)
- The selected save is always part of its own history, and a cut history says so. (invariants-04)
- Lookup progress for another country is labelled with that country, not as the player's. (invariants-07)
- Every shortened list is named under `lists_cut`. (invariants-09)
- The briefing carries the factory summary once. (invariants-13)
- A save without a player asks for a tag and still answers rule lookups. (invariants-16)
- The briefing names the division templates in the division mix. (invariants-24)
- Campaign history no longer makes the next call parse the newest save again. (protocol-02)
- Campaign history says how many older files it did not examine. (protocol-07)
- Status, save list and logs answer while a large save is being read. (protocol-11)
- Save records in compare and history answers are shorter; file fingerprints need debug. (protocol-22)
- Tool results and errors carry no absolute local paths unless debug is on. (reading-22)
- An unknown tool name is reported as such on direct calls. (reading-23)
- Changed game files reach every tool at once. (regress2-08)
- `hoi4_lookup_game_data` says when an offset could not be used. (regress3-09)
- The advice to raise limit appears only when a higher limit can help. (regress3-10)
- Tags asked for in a long list no longer vanish from the country list. (regress3-11)
- Campaign history and save comparison agree on which saves belong together. (regress3-15)
- When law or decision rules are missing the answer says unknown and why. (regress3-17)
- Error messages name the file without the full local path. (security-06)
- Log and settings files reached through a link out of the data folder are not read. (security-13)
- A country name is no longer matched to another country that only shares an adjective. (service-01)
- An existing decision category with nothing to show is no longer reported as not found. (service-02)
- Country errors point to a list tool that knows the same names. (service-03)
- Spain, Russia and similar names pick the country that holds land in the save. (service-04)
- Server status shows a rejected game folder and what an accepted one holds. (service-05)
- A wrong argument or a server fault is no longer reported as a problem with the save. (service-09)
- `hoi4_get_sea_control` marks a cut list and names region terms that matched nothing. (service-10)
- A guessed state name is announced; a tie between states is not answered. (service-11)
- Lookup and save tools no longer disagree after a game update. (service-12)
- Answers about another country name it and keep player for the saved player. (service-14)
- States left out of an answer are counted once and named. (service-17)
- An unreadable log is reported as unreadable, not as absent. (service-19)
- `hoi4_read_logs` reads only files inside the HOI4 data folder. (service-20)
- The command-line call checks tool names and arguments like the server does. (service-22)
- Each term of a comma list gets the same typo tolerance as a single country query. (service-23)
- State lists of up to 12 names are accepted; anything left out is listed. (surface-19)
- `hoi4_list_countries` finds countries by the everyday names the other tools accept. (tolerance-02)
- Demonyms such as British or German resolve to the right country. (tolerance-03)
- A state is never swapped for the one with the opposite direction in its name. (tolerance-04)
- `hoi4_compare_countries` compares each country once, however it was spelled. (tolerance-17)
- Errors echo only a short piece of the text that was sent. (tolerance-21)
- The UK, the US and U.S.A. are understood; unrelated words get no country suggestions. (tolerance-24)
- The legend of `hoi4_get_available_actions` explains only the parts that were asked for, and explains law rows. (claims1-24)
- A save that lists mods carries the warning `MODS_NOT_READ`: rules, names and the map come from the installed game, not from mod folders. (docs-13)
- A cosmetic tag shown by `hoi4_list_countries` is accepted as the name of its country. (docs-16)

#### Tools, arguments, size limit and protocol

- `hoi4_get_division_templates`: each template row now says how many fielded divisions use it (`fielded_divisions`). (claims2-03)
- Server instructions: a missing list can also mean that none was found, not only "unknown". (claims2-06)
- Server instructions no longer claim that every result starts with a save header; only results that read a save do. (claims2-18)
- `hoi4_get_wars` description now matches the result: losses per enemy and one overall kill ratio. (intel5-23)
- `hoi4_get_army_theatres`: large army lists are cut to the largest armies and marked instead of failing; new theatre and limit arguments. (intel6-02)
- Server instructions now state that names, log lines and raw blocks from files are data, never instructions. (security-19)
- `HOI4_TOOLS=core` now includes `hoi4_list_saves` and `hoi4_get_server_status` (14 tools); instructions and prompts follow the enabled tools. (surface-03)
- `hoi4_lookup_game_data`: file= and filename= are read as the file filter (category), no longer as a save name. (surface-11)
- country, nation and `country_tag` now mean the same argument on one tool (target on `hoi4_get_borders`, overlord on `hoi4_get_subjects`). (tolerance-23)
- `hoi4_get_army_theatres` answers for very large armies: armies are cut per theatre and the cut is counted. (claims1-01)
- `hoi4_get_available_actions`: include with two parts (e.g. "decisions,laws") returns those two parts only. (claims1-06)
- A higher limit never returns fewer rows than a lower one; the server keeps the largest limit that fits the budget. (claims1-11)
- `hoi4_search_save` searches the query exactly as given, including leading and trailing blanks. (claims2-20)
- When an argument is given twice under two names with different values, the error names both names that were sent. (claims2-23)
- The campaign briefing now answers at the smallest response budget (4,000 characters) instead of failing. (performance-06)
- Tool names with the host prefix `mcp__hoi4-copilot__` are recognised. (protocol-09)
- With debug=true the answer starts with the save identity, like every other answer. (protocol-14)
- Suggestions for an unknown tool name now point to the tool that answers the topic, or are left out. (protocol-16)
- A response-budget setting that cannot be used is reported at start and by `hoi4_get_server_status`. (protocol-19)
- Removed dead code left from a tool that no longer exists. (regress3-23)
- `hoi4_get_server_status` shows which tools are enabled and which `HOI4_TOOLS` names were not recognised. (security-16)
- A very long number for limit is clamped like any other large number instead of reported as a server fault. (security-23)
- `hoi4_get_country_details`: a requested part (mios, stockpile, spirits) stays a part when sections are left out. (surface-01)
- A batch lookup that is too large keeps full definitions for the rows it returns and counts the rows left out. (surface-02)
- When an answer cannot be made to fit, the error only gives advice that can be followed. (surface-06)
- `hoi4_inspect_country_section` returns smaller pages when the response budget is small, so every block can be read. (surface-07)
- Notes about cut lists no longer contradict each other and only suggest steps that are possible. (surface-08)
- A failed call still reports how the tool name and arguments were read. (surface-12)
- A save named none, null, nil or undefined can be selected by its filename, and the answer says when such a word was read as "not given". (surface-14)
- debug with a value that is not true or false is refused; an unknown field next to "all" is named in a note. (surface-17)
- Error answers stay inside the response budget and no longer repeat very long input in full. (surface-18)
- `HOI4_TOOLS` accepts spaces or semicolons between names; status shows the settings in force. (surface-20)
- Fitting an answer to the response budget needs far fewer recomputations of the tool. (surface-24)
- `hoi4_list_saves`: rows of text saves now carry the game date, player and `campaign_id`, so saves of one campaign can be told apart. (claims2-04)
- `campaign_debrief` prompt: the save name is passed on exactly as given; a misspelt prompt argument is answered with the valid names. (claims2-16)
- `hoi4://guide` describes argument repair as it works and no longer mentions maintenance workflows that do not exist. (claims2-17)
- The installation reference says that `HOI4_STRUCTURED_CONTENT=1` sends the data twice and that `HOI4_MAX_RESPONSE_CHARS` counts the text block only. (performance-16)
- A cancelled or abandoned tool call now stops after the save it is reading instead of parsing every remaining save. (protocol-01)
- Reading `hoi4://status` no longer stops the server when a configured path holds a non-UTF-8 byte; it returns what the status tool returns. (protocol-06)
- Prompt arguments (objective, `before_save`) are now published with descriptions. (protocol-12)
- Unknown resources, prompts and prompt arguments now get the MCP error codes (-32002, -32602) and a plain message. (protocol-13)
- The server no longer opens a .env file in the working directory of the MCP client. (security-22)
- `TOOL_NOT_ENABLED` now names the real alternative for the refused tool, or says that there is none. (tolerance-10)
- The `hoi4://status` resource shows the settings in force, like the `hoi4_get_server_status` tool. (surface-04)

#### The advisor skill

- Skill: states its licence and how to match it to the server version. (skill-19)
- Skill: lists every sign of a cut list the tools really use, not only truncated. (skill-01)
- Finding what reads a variable or flag: skill and variables section now point to match="text". (skill-06)
- Skill: explains what to do when the server runs the reduced tool set (`HOI4_TOOLS`). (skill-09)
- Skill: `prerequisite_techs` is no longer described as "all must be researched first". (skill-12)
- Skill: an older text save may be used after a binary save, but only when the player agrees. (skill-14)
- Skill: shorter core, briefing only for broad questions, details moved into eight reference files. (skill-17)
- The skill text is now tested against the tool catalog (tools, arguments, sections, lookup kinds, links). (skill-20)
- Skill: says which results carry no save block (errors, status, save list, logs, saveless lookups). (skill-24)
- Skill: lookup kinds table is complete (24 kinds) and names `text_next_offset`. (skill-15)
- Skill: repaired an ambiguous sentence about rival winners in the peace reference. (hygiene-24)
- Skill: unspent peace score is described as experience, not as a fact read from the game. (skill-11)
- Skill: peace price modifiers are read from the result instead of quoted from memory. (skill-13)
- Skill: no longer names F5 as a save key for the peace conference. (skill-25)
- Skill: trade partners per resource (`imported_from` / `exported_to`) are described instead of denied. (skill-02)
- Skill: checks state-targeted coring decisions before saying a state has no core path. (skill-03)
- Skill: lists all 18 country sections and explains `data.sections_omitted`. (regress3-14)
- Skill: case and plural tolerance is claimed only for the arguments that have it. (tolerance-20)
- Skill: wargoal justifications in progress are described as returned when the save holds them. (skill-08)
- Skill: long reference files start with a contents line; navy, air and subjects have their own file. (skill-18)
- Skill: war losses are described as per-enemy losses plus one overall kill ratio. (skill-21)
- Skill: autonomy answers use the exact points to the next level that the tool returns. (skill-22)
- Skill: repaired two garbled sentences (closed-strait warning, rival winners). (skill-23)

#### Installing, packaging and documents

The findings about the installer, the packaging, the dependencies and the documents
were settled by the new installer, the new lock file and the rewritten pages listed
above. [The audit page for installing](docs/audit/install.md) and
[the one for documents and tests](docs/audit/docs.md) say what was done for each.

#### Fixed along the way

Problems that were found and fixed while working on the findings above:

- `unknown_targets` of a state-targeted decision was cut to 6 without a count; `unknown_targets_total` is added when longer.
- A `decision_to_remove` entry now makes the decision active even when `active_timed_decision` carries an unknown state for it, as `has_decision` reads it.
- A running decision of a category asked for by name is listed once, as a row, not also under `not_visible_yet`.
- A --[[ ]] block comment that ends on its own line no longer hides the constant written after it on that line.
- GameData.index() records a skip row when the game folder has no common/ folder, so "found" is not the whole story.
- `mio_traits`() honours an organisation-level `delete_included_values` = { `initial_trait` }, as `mio_org_modifiers`() already did.
- `autonomy_levels` reads files through the shared text reader and reports an unparsable file as skipped instead of raising.
- `event_senders` and `focus_gives` stop at 64 levels of nesting instead of recursing without bound.
- Province and adjacency ids in the CSV files are read only when they are ASCII digits; another Unicode digit no longer raises and takes the map down.
- A read error names the file relative to the game folder (never the folder path); provinces.bmp is read once instead of twice when it is unusable.
- Grand doctrines, subdoctrines, faction rules and goals, running decisions, dynamic modifiers and autonomy levels the game files do not define are named in `not_counted` as well.
- `support_estimates`: when world tension is absent or unreadable the war support estimate names it in `not_counted` instead of silently dropping the term.
- `support_estimates`: estimates gain `range_pct` when an unsaved war role leaves a numbered term open (lowest and highest value).
- manpower(): a country none of whose held states has a manpower pool gets null sums instead of 0.
- `special_projects`: `program_status` without a `project_pool` block no longer yields counts 0/0/0 and a `not_in_pool` list of every project; a note says the pool is not in the save.
- `region_matches`(): "Mediterranean Sea" / "the ..." is widened to every region carrying the name and reported in `data.read_as`, instead of one arbitrary region.
- occupation: a garrison entry without a `manpower_pool` block is counted (`states_without_pool`) instead of read as 0 men.
- Other shortened lists in army theatres and states also carry a `<list>_cut` count: enemy pocket states and `by_country`, army-group orders, combat states, `pocket_states`, partly held states.
- rules.prices no longer promises "every cost modifier" from `hoi4_get_states`; it says cost modifiers by category, which is what that tool returns.
- A scope word used as a block key (root = { }) is resolved in any letter case too.
- `state_prices` (`hoi4_get_states`) isolates layout faults the same way as `conference_summary`: the state row keeps its data and gets a note.
- With several finished `active_peace` blocks the last saved is reported with `conferences_saved` and a sentence saying so.
- `SAVE_ENCODING` names the offset of the first byte that is not UTF-8.
- `human_age` answers unknown for a value that is not a finite number instead of raising.
- `HOI4_*` values that hold only blanks count as not set.
- Entry uses slots: about 30 percent less memory per parsed entry.
- Common demonyms (British, French, German, American and others) and "united states of america" added to the everyday country names.
- `page_chars` for raw sections is clamped to 200-8,000 instead of being trusted.
- Server status gains tools.configured (whether `HOI4_TOOLS` is set).
- IO and log errors give the file name and the system reason, never the absolute path.
- Campaign history remembers each older file's campaign identity per fingerprint, so repeated history calls do not parse them again.
- Direct calls reject unknown and wrongly typed arguments (`UNKNOWN_ARGUMENT`, `INVALID_ARGUMENTS`) before any save is read.
- Wars, states and borders answers carry a country key naming the country they describe.
- `core_decisions` are described as coming from the installed game files (not "in the save"); the buildings allowed in occupied states and the infrastructure speed bonus are read from the result instead of hard-coded.
- Decision targets: a detailed lookup row carries `state_names`, so the model no longer has to map ids through another tool.
- One wording for casualties during the first battles ("can still read 0") instead of three strengths in three places.
- A ready row without `max_now`: say it can be taken now, do not state how many times.
- Documents the keys the peace changes add (`rival_bid_since`, `already_demanded_by_you`, `remaining_take_cost`, `per_loser_total`, `cost_range`, `value_unsure`), each worded "when present".
- The routing table now names all 27 tools (`hoi4_list_countries` was only in the workflow text); the description is third person and 591 characters.
- `data.lists_cut` made by the presenter: one entry per path with returned/total (and lists when several lists share the path); the service note about `lists_cut` is replaced by one note with the next step.
- The guess for an unknown field needs a valid section name inside it or a close spelling (0.8); "bogus" no longer suggests "focus".
- `HOI4_STRUCTURED_CONTENT` with a value that is neither true nor false is reported as a problem instead of silently off.
- The `hoi4://status` resource answers whatever `HOI4_TOOLS` enables (it does not go through the tool gate) and now really has the shape of `hoi4_get_server_status`, as its description says.
- `campaign_briefing` is registered only when `hoi4_get_campaign_briefing` is enabled; the objective is stripped before it is inserted.

## [1.0.0] - 2026-12-05

Initial public open-source release under the GNU Affero General Public License v3.0 (AGPL-3.0).

### Added
- **27 read-only MCP tools**, 2 resources (`hoi4://status`, `hoi4://guide`), and 2 prompt templates (`campaign_briefing`, `campaign_debrief`) built with the official Python MCP SDK (`mcp>=1.10,<2`).
- **Clausewitz save & game-file parser:** Lazy span-based text parser covering saves, national focuses, decisions, ideas/spirits, laws, technologies, doctrines, advisors/characters, traits, equipment, MIOs, special projects, straits/canals (`map/adjacency_rules.txt`), defines, scripted triggers/effects, and English localisation.
- **In-process trigger & modifier evaluation:** Evaluates decision/focus prerequisites, targeted decisions, coring options, strait/canal passage states, and ingredient breakdowns for political power, stability, war support, factories, and peace conference bids — explicitly marking unprovable engine runtime checks as `unknown`.
- **Cross-platform support (Python 3.11+):** Default Steam and Paradox user-data path detection for Windows, Linux, and macOS, plus environment overrides (`HOI4_DATA_DIR`, `HOI4_SAVE_DIRS`, `HOI4_GAME_DIR`).
- **Model-friendly surface:** Flat JSON schemas, forgiving country-name/tag resolution, response-budget truncation (`HOI4_MAX_RESPONSE_CHARS`), optional reduced tool set (`HOI4_TOOLS=core`), and companion AI skill (`skills/hoi4-play-advisor`).
