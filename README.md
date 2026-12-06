# HOI4 Co-Pilot

Ask an AI assistant about **your own** Hearts of Iron IV campaign, and get answers that
come from your save file and your installed game instead of from the model's memory.

> *"Brief me on my latest save. Where is my supply worst, which focus can I take next,
> and how are my wars going?"*

Co-Pilot is a small program that runs on your computer. Your assistant (Claude Desktop,
Claude Code, Codex and other apps that support local MCP servers) starts it and asks it
questions; Co-Pilot reads your newest save and the game's own rule files and answers
with names and numbers. It only reads. It cannot change your game, your saves or your
settings.

**Windows, macOS and Linux** · Python 3.11 or newer · [Changelog](CHANGELOG.md) ·
[License: AGPL-3.0](LICENSE)

## Install

About ten minutes. You need the game, an assistant app and Python.

| | Windows | macOS |
|---|---|---|
| **1. Python** | Install it from [python.org](https://www.python.org/downloads/) | Install it from [python.org](https://www.python.org/downloads/) |
| **2. Co-Pilot** | [Download the ZIP](https://github.com/ghosttown256/hoi4-copilot/archive/refs/heads/main.zip) and extract it to a folder you keep, such as `C:\HOI4-Copilot` | [Download the ZIP](https://github.com/ghosttown256/hoi4-copilot/archive/refs/heads/main.zip), unpack it and move the folder somewhere it can stay |
| **3. Installer** | Double-click `install-windows.bat` | Double-click `install-macos.command` |
| **Full guide** | **[Install on Windows](docs/WINDOWS.md)** | **[Install on macOS](docs/MACOS.md)** |

The installer sets up a private Python environment inside the folder, tests itself on a
bundled sample campaign, tells you whether it found your game and your saves, and
connects Claude Desktop for you (or prints the one line to paste for other apps).

Then, once: let the game write readable saves (the installer prints the command), save
your campaign, and ask your assistant for a briefing. Ironman saves cannot be read.

Other apps: [Connect your assistant](docs/CLIENTS.md) · Linux, manual installation, all
settings and troubleshooting: [Installation reference](docs/INSTALL.md)

## What you can ask

- "What should I do now?" A briefing of the whole campaign with the most urgent points.
- "Which national focuses can I start, and what does each need?"
- "Which decisions are available, and what is blocking the others?"
- "How are my wars going? Who has capitulated, and who is not in the war yet?"
- "Where is my supply worst, and which hub or port is the bottleneck?"
- "Which resources am I short of, and who could I trade with?"
- "What is in my production lines and my construction queue?"
- "Compare my industry and army with Germany's."
- "What changed since my previous save?"
- "Can my fleet pass the Bosporus right now?"
- "What can I take in this peace conference, and what does it cost?"

Rules are looked up in your installed game (focus trees, decisions, technologies,
doctrines, straits, defines), so the answers fit your game version rather than an old
wiki page. With the optional [advisor skill](docs/CLIENTS.md#the-advisor-skill-optional-recommended)
the assistant also knows which tool to use for which question.

## What it reads, and what it never does

- **Reads**: text saves (`.hoi4`) in the game's `save games` folder, the installed
  game's rule, name and map files, and on request the game's own log files.
- **Never**: changes a file, controls the game, attaches to the game process, takes
  screenshots, runs other programs or opens a network connection.
- **Unknown stays unknown.** A value the save does not contain is reported as unknown or
  left out, never guessed and never shown as zero. A list that was shortened says so.
- **Mods are not read.** Rules, names and the map come from the installed game folder.
  The save of a modded campaign is still read, and every answer then says that the mod
  files were not.
- **Your data.** Co-Pilot answers the assistant; the assistant app sends those answers
  to its model like the rest of the chat. They include campaign data, save file names
  and, in the status report, folder paths.

One command changes a game file, and only when you run it yourself:
`hoi4-copilot configure-text-saves --apply` sets `save_as_binary=no` in the game's
`settings.txt` after saving a copy of the file.

What cannot be read from a save, and which numbers are estimates, is listed in
[Known issues](docs/KNOWN-ISSUES.md).

## Tools

<!-- TOOLS:BEGIN -->
| Tool | Use it for | Arguments |
|---|---|---|
| `hoi4_get_campaign_briefing` ★ ◆ | Start here for broad questions such as "what should I do now" or "how is my campaign going". | `tag`, `save_name`, `previous_save`, `limit` |
| `hoi4_get_country_details` ★ ◆ | One country's saved data by section. | `tag`, `fields`, `save_name`, `limit`, `debug` |
| `hoi4_get_wars` ★ ◆ | War status: every war grouped into sides with factions, who has capitulated or is in exile, divisions fielded, casualties against each enemy of the player and the overall kill ratio, pending wargoals, the player's subjects and faction members not in the war (allies_not_in_war), and a running peace conference (score, bids, state prices). | `tag`, `save_name` |
| `hoi4_get_army_theatres` ◆ | Fronts and armies: theatres, army groups and armies with commander, division count and template mix, where each army stands (located_in), orders, enemies faced, enemy_fronts (states and ports), supply %, organisation, dig-in and planning power ratio. | `theatre`, `tag`, `save_name`, `limit` |
| `hoi4_get_available_actions` ◆ | What the country can do now: decisions in the categories it can see, each with ready yes/no/unknown, failed and unknown requirements, cost, targets, max_now and active or cooldown status; the national focuses that can be started next with prerequisites, requirements, days, exclusions and what each leads to; and available laws (include="laws"). | `include`, `category`, `tag`, `save_name`, `limit` |
| `hoi4_lookup_game_data` ★ ◆ | Rules from the installed game folder, to use instead of memory: decisions, focuses, ideas (spirits, laws), technologies (with prerequisites), events, characters, doctrines, straits (kind="adjacency_rule"), occupation laws, buildings, special projects, scripted triggers/effects, other common/ files (kind="game_definition": units, MIOs, traits, agency upgrades, modifiers, equipment), documentation, constants (kind="define") and wiki. | `query`, `kind`, `category`, `limit`, `match`, `offset`, `tag`, `save_name` |
| `hoi4_get_states` ◆ | Named states: owner and controller (split per province when contested), port level, factories, building slots (total, used, queued, free), victory points, strategic region and the player's divisions there. | `query`, `controlled_by`, `free_slots`, `tag`, `save_name`, `limit` |
| `hoi4_get_borders` ◆ | Land borders from the game map and saved province control. | `target`, `tag`, `save_name` |
| `hoi4_get_subjects` ◆ | The overlord's subjects as compact rows: in-game name, autonomy level, whether each is in the overlord's wars (yes, partial or no), divisions, free manpower, factories, states, current focus and bordering countries. | `overlord_tag`, `subject`, `save_name`, `limit` |
| `hoi4_get_logistics` ◆ | Supply network from saved buildings and the game map: for each army (lowest supply first) the nearest own or allied supply hub and port in land-province steps, whether that hub has rail to a port or the capital, divisions over 4 steps from a hub, railway in the area, and damaged hubs. | `states`, `tag`, `save_name`, `limit` |
| `hoi4_get_resources` ◆ | Resource ledger: produced, export quota, exported, imported, use by production lines, other use, net balance (negative = deficit), contributions from subjects, trade deals (partner, units, civilian factories each) and the top producing states with infrastructure and free slots. | `resource`, `tag`, `save_name`, `limit` |
| `hoi4_get_sea_control` | Naval dominance per sea region: each country's control ratio % (the figure in the in-game tooltip), dominance points, and whether it is on the player's own side, allied, enemy or neutral; plus the air balance over the same region. | `region`, `tag`, `save_name`, `limit` |
| `hoi4_get_production` | Production: military and naval lines with factories, efficiency and output, the construction queue, a factory summary, equipment stockpile, designs and military-industrial organisations; include picks parts. | `include`, `tag`, `save_name`, `limit` |
| `hoi4_get_navy` | Navy: fleets and task forces with ship classes, mission, engagement rule, repair settings, where each task force is ("port: <state>" or "sea: <region>"), ships per sea region, ranges, reachable regions and the planes aboard each carrier. | `tag`, `save_name`, `limit` |
| `hoi4_get_air_force` | Air force: wings with aircraft type and count, equipment, mission, effectiveness and base, plus region_balance: own, allied and enemy effective air superiority per strategic region. | `tag`, `save_name`, `limit` |
| `hoi4_get_research` | Research: the technologies already researched with their level, and the project in each research slot with its saved progress. | `tag`, `save_name`, `limit` |
| `hoi4_get_division_templates` | Division templates in use: battalions with their grid position, support companies and regimental support, and how many fielded divisions use each template (fielded_divisions). | `tag`, `save_name`, `limit` |
| `hoi4_get_world_overview` | The world at the saved date: the player's country, game date and version, world tension, factions with their members, active wars and the country tags present. | `save_name`, `limit` |
| `hoi4_compare_countries` | Key numbers side by side for 1 to 12 countries from the same save: political power, stability, war support, free manpower, fuel, convoys, divisions, experience and factories. | `tags`, `save_name` |
| `hoi4_compare_saves` | What changed between two saves of the same campaign: the difference in each key metric and the national focuses completed in between. | `before_save`, `save_name`, `tag` |
| `hoi4_get_campaign_history` | Key metrics from the most recent saves of the current campaign (at most 8), newest file first, to show a trend. | `tag`, `save_name`, `limit` |
| `hoi4_list_countries` ◆ | Find countries by tag or in-game name; typos are tolerated. | `query`, `save_name`, `limit`, `offset` |
| `hoi4_list_saves` ◆ | The save files found, newest first: save id, filename, format (text, zip, binary or unreadable), size and age; for a text save also the game date, player and campaign_id read from the start of the file (left out when not found there). | `limit` |
| `hoi4_inspect_country_section` | Raw text of one direct block of a country in the save, in pages of up to 6,000 characters with next_offset. | `section`, `tag`, `save_name`, `offset` |
| `hoi4_search_save` | Literal, case-sensitive text search inside one direct block of a country in the save. | `section`, `query`, `tag`, `save_name`, `offset`, `limit` |
| `hoi4_get_server_status` ◆ | Diagnose the server: version, Python, the save folders and whether they exist, the save_as_binary setting (read only), whether the game files were found, capabilities and cache counters. | – |
| `hoi4_read_logs` | The last lines of the game's own log files (game.log, system.log, error.log), for diagnosing crashes or script errors. | `lines` |

★ entry point (hosts that defer tools are asked to keep it loaded) · ◆ in the reduced `HOI4_TOOLS=core` set (14 tools). 27 tools in total; every tool also accepts `debug=true`.
<!-- TOOLS:END -->

There are also two resources (`hoi4://status`, `hoi4://guide`) and two prompt templates
(`campaign_briefing`, `campaign_debrief`). The exact definitions an assistant receives
are in [docs/tool-catalog.json](docs/tool-catalog.json). That file and the table above
are generated from `src/hoi4_copilot/catalog.py` by `scripts/generate_catalog.py`.

## Documentation

| Read | For |
|---|---|
| [Install on Windows](docs/WINDOWS.md) · [Install on macOS](docs/MACOS.md) | Step by step, from Python to the first briefing; updating and removing |
| [Connect your assistant](docs/CLIENTS.md) | Claude Desktop, Claude Code, Codex and other apps; the advisor skill |
| [Installation reference](docs/INSTALL.md) | What the installer does, Linux, every setting, the command line, troubleshooting |
| [Saves](docs/SAVES-AND-ROSETTA.md) | Text and binary saves, which save is used, how fresh an answer is |
| [Known issues](docs/KNOWN-ISSUES.md) | Estimates, values a save cannot provide, what is not read, limits |
| [Checks that need the real game](docs/REAL-GAME-CHECKS.md) | Open questions that someone with the game can settle in a few minutes each |
| [Architecture](docs/ARCHITECTURE.md) | How the server is built, the public interface and its rules |
| [Audit of 1.0.0](docs/AUDIT-1.0.0.md) | Every finding of the review of version 1.0.0, what was done about it and the test that guards it |
| [Contributing](CONTRIBUTING.md) | Running the tests, updating dependencies, making a release |
| [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [Notices](NOTICE.md) | History, reporting a vulnerability, licences and trademarks |

## Help

- Installation or connection trouble: the [troubleshooting tables](docs/INSTALL.md#troubleshooting).
- A wrong or missing value: [open an issue](https://github.com/ghosttown256/hoi4-copilot/issues)
  with the tool or question, the in-game date, what the game shows and what Co-Pilot
  answered. Your operating system, Python version, game version, DLC and mods help.
- A security problem: see [SECURITY.md](SECURITY.md).

## License

Copyright (c) 2026 ghosttown256. Released under the
[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE).

Hearts of Iron IV and Clausewitz are trademarks of Paradox Interactive AB. This is an
independent fan-made tool, not affiliated with or endorsed by Paradox Interactive.
