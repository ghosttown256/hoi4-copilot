# Known issues and limits

Back to the [README](../README.md). Related: [changelog](../CHANGELOG.md),
[saves](SAVES-AND-ROSETTA.md), [architecture](ARCHITECTURE.md).

Co-Pilot reads files: your save and the rule files of the installed game. It does not
see the running game. A value it cannot prove from those files is left out or reported
as `unknown`; it is never guessed and never shown as zero. This page says where that
happens, what is not read at all, and which limits apply.

## The short version

- Only **text saves** are read. Ironman and other binary saves are recognised and
  refused ([how to switch](SAVES-AND-ROSETTA.md#switching-to-text-saves)).
- Answers describe the **saved moment**, not the running game. Save again to update.
- **Mods are not read.** Rules, names and the map come from the installed game folder.
- Estimates (stability, war support, political power, factories, peace prices) name
  what they could not count. When they differ from the game's screen, the screen is
  right.
- This version was checked with made-up saves and on macOS. A real campaign and a
  real Windows desktop are the two checks that are still missing; see
  [what has not been checked](#what-has-not-been-checked).

## What has not been checked

Version 1.1.0 is the result of a [review of 1.0.0](AUDIT-1.0.0.md) that had no real
campaign to work with. Every test builds a small made-up save and made-up game files.
That proves that the code does what it means to do; it cannot prove that a real save is
laid out the way the code expects.

- **58 findings are open** because only the game can settle them, and **58 fixes rest
  on an assumption** about a real save or a game rule.
  [Checks that need the real game](REAL-GAME-CHECKS.md) lists all of them, each as a
  check that takes a few minutes with the game.
- **Windows and Linux**: finding the folders (a Documents folder moved by OneDrive,
  Steam from Flatpak or Snap) and the installer were tested by simulating those systems
  and are run by continuous integration. They were not tried by hand on a Windows
  desktop for this release.
- **Speed and memory** were measured with generated saves of about 54 MB: the first
  call took 2 to 3 seconds and a history over 8 saves 14 to 16 seconds on a fast
  laptop. A real late-game save can differ.

If an answer contradicts what the game shows, please
[report it](../CONTRIBUTING.md#reporting-a-problem) with the in-game date and both
values.

## Mods

Co-Pilot reads the folder of the installed game and nothing else: no mod folder in the
user directory and no Steam Workshop folder. In a campaign with mods the save is still
read, but rules, names, the map and prices are those of the unmodded game.

A save that lists mods gets the warning `MODS_NOT_READ` on every answer, with the
number of mods. The warning relies on the save naming its mods under the key `mods`;
that key has not been confirmed on a real save, so a missing warning does not prove an
unmodded campaign.

A mod that replaces the game's files in place (inside the game folder itself) is read
like the game. A broken file there is skipped and named in
`hoi4_get_server_status` under `game_files.skipped`.

## Numbers that can differ from the game's screen

The game computes its windows while it runs. Co-Pilot rebuilds the same numbers from
the save and the game files, and says which parts it had to leave out.

| Number | What to know |
|---|---|
| Stability and war support | The save holds only the base values. `stability_estimate` and `war_support_estimate` add the sources that can be read and list the others under `not_counted`; `complete` is false, and `range_pct` gives the lowest and highest value when a term is open. |
| Laws that need stability or war support | Checked against every value the estimate can take. Where the answers differ the law is `unknown`; otherwise the row is marked `based_on_estimate`. Check the law screen before spending political power. |
| Political power per day | `daily_estimate` adds what the save shows. The upkeep of improving relations and some event-only modifiers are not in the save; `not_counted` names what was skipped. A requirement on `political_power_daily` stays `unknown`. |
| Factories | Factories in occupied states are not computed: the construction panel carries `not_counted` with a note. A state you own that another country controls is left out of your total and reported as `in_owned_states_held_by_others`. When the rule for non-core states cannot be read, `owned_between` gives a range. |
| Consumer goods | Two rules are not modelled and no note marks them: how the share an overlord takes (`mic_to_overlord_factor`) meets the minimum consumer goods, and how exported resources are split by trade influence. |
| Peace conference prices | The price of a state follows the game's cost modifiers. Reading the saved bid status (standing, contested, dropped) and the surcharges built on it (x1.15, x1.2) is not confirmed on a save from the middle of a conference. Demands to change a government or liberate a country are not priced. |
| Peace score left over | As far as is known, score you do not spend buys nothing later. The save cannot confirm this. |
| World tension | `world_tension_raw` is the number as saved. Whether a save writes it as a share or as points is unconfirmed; `world_tension_pct` is left out when the number cannot be a share. |
| Special projects, air wings, agency upgrades | The unit of several saved progress and strength numbers is unconfirmed. They are passed on as saved, under keys ending in `_raw` or with a note. |
| Research | The scalars of a research slot are passed on as saved; which of them is the progress is unconfirmed. |
| Technology prerequisites | When a technology has several parents the files do not say whether one is enough; `prerequisite_techs_note` says so. |
| Full control of a state | `has_full_control_of_state` and `is_fully_controlled_by` are read as "holds every province", whoever owns the state. This follows how the game's rules use them and is not confirmed in the game. |
| Who controls a state | Some answers read the controller saved on the state, others the controllers saved on its provinces. A save that writes only one of them can get answers that disagree. |
| Kill ratio and casualties | During the first battles of a war the saved casualties can still read 0. |

## What a save does not hold

These values exist only in the running game, so no tool returns them:

- current stability and war support (only the base values are saved);
- the progress of a focus that has not been started, and how fast a faction manifest
  advances;
- the supply flow the game calculates; `hoi4_get_logistics` measures the distance to
  hubs, ports and railways instead;
- the front lines as drawn on the map, and the air superiority percentage of the air
  window;
- hidden details of how rivals contest a state in a peace conference;
- ship names that are generated from name lists.

## What is not read or not evaluated

- **Binary saves.** Nothing is decoded or converted.
- **Mod folders**, as described above.
- **Languages other than English** for names: the English localisation of the game is
  used. The assistant still answers in your language.
- **Some blocks of the save**: `combat_data_entry`, `weather` and the per-country `ai`
  block. Land battles in progress are read from `combat`.
- **Continuous focuses** can be looked up but are not checked for availability.
- **Rules the evaluator does not know.** A requirement it cannot check is `unknown`
  and named under `not_evaluated`; it never counts as met. `is_debug` is taken as off.
  A check for a country flag is `unknown` when the country has no saved flags block.
- **Script constants** (`@name`) are resolved in costs and in the modifiers the
  estimates read. In two places a modifier written with a constant is still skipped:
  building modifiers of a country and the values of dynamic modifiers.
- **The map**: provinces at the left and the right edge of the map are not linked
  across the edge, and a few kinds of rows in `map/adjacencies.csv` are not used. When
  a map file is missing or damaged, `hoi4_get_borders` and the server status say so
  (`map_notes`, `map`); the other map answers do not repeat it.
- **Occupied-state coring**: `territory.core_decisions` covers coring decisions with an
  explicit list of states; decisions that target a state through a rule are evaluated
  by `hoi4_get_available_actions`.

## Limits

| Limit | Value |
|---|---|
| Size of a save (also after unpacking a ZIP save) | 512 MiB |
| ZIP saves | at most 16 members, at most 500 times larger unpacked than packed |
| Entries in one block of a save | 1,000,000 |
| Saves in the save folders | 10,000 |
| One answer | 36,000 characters by default (`HOI4_MAX_RESPONSE_CHARS`, at least 4,000) |
| Armies per theatre in `hoi4_get_army_theatres` | the 22 largest; `theatre` asks for one theatre |
| Saves in `hoi4_get_campaign_history` | 8, found among the 16 newest files |
| Countries in `hoi4_compare_countries` | 12 |
| Log lines from `hoi4_read_logs` | the last 256 KiB of each log file |
| A save counts as old | after 10 minutes (the answer then carries `save.stale`) |

The size limit, the age limit and the cache size are fixed; there is no setting for
them.

- **An answer that is too large** is shortened in this order: fewer rows, then whole
  sections, then explanatory texts, then rows of the longest lists. Whatever was left
  out is named (`data.sections_omitted`, `data.explanations_omitted`,
  `data.lists_cut`) with the call that fetches it.
- **Memory.** A loaded save is kept as text plus an index. The text takes one byte per
  character, or two or four when the save contains characters outside Latin-1 (names
  in Cyrillic, Chinese and so on). The two most recent saves stay in memory. The limit
  on entries bounds one block, not the whole save.
- **A save with a byte that is not valid UTF-8 is refused** (`SAVE_ENCODING`, with the
  position of the byte). Whether real saves ever contain one is unknown.
- **`hoi4_get_campaign_history`** parses older saves on demand and can take 10 to 30
  seconds for large saves. A repeated call is faster.
- **The first call that needs game rules** builds an index of the game files and takes
  a few seconds. Later calls check whether the files changed and reuse it.
- **`hoi4_read_logs`** sends the last lines of the game's logs as the game wrote them.
  They can contain folder paths and the names of other players in multiplayer.
- **A custom `HOI4_TOOLS` list** can leave out `hoi4_list_saves` and
  `hoi4_get_server_status`; a few help texts still name them.
- **Python 3.11.0 to 3.11.4** have a fault in their regular-expression engine. Co-Pilot
  detects it and reads rules such as `tag != GER` with a second pattern that gives the
  same result. Updating Python removes the detour.

## Installing and connecting

- The installer writes into the Co-Pilot folder only. The single exception is the
  settings file of an assistant that you ask it to connect, and then it shows the
  change first and keeps a backup next to the file.
- The installer never deletes a `.venv` folder. One it cannot use (incomplete, or made
  by another Python version) is renamed to `.venv-old-<date>-<time>` and stays until you
  delete it; each can take 60 MB or more.
- On Windows, PowerShell and Command Prompt interpret some folder names differently.
  When the installer labels commands by terminal, use the matching line and keep its
  quotes. [Windows command examples](WINDOWS.md#commands-for-powershell-and-command-prompt).
- The installer remembers folders only from Claude Desktop's entry, or from the file
  given with `--config`. It cannot read the settings of Claude Code or Codex: with those,
  give `--game-dir`, `--data-dir` and `--save-dir` on every run if your folders are not
  the default ones.
- A settings file that names `"mcpServers"` twice is read the way every JSON reader
  reads it: the last one counts.
- ChatGPT in a browser cannot start a program on your computer, so it cannot use
  Co-Pilot. [Connecting your assistant](CLIENTS.md) lists what works.
- On macOS the game runs through Rosetta on Apple Silicon. Co-Pilot does not need
  Rosetta; it only reads the files.
