# HOI4 Co-Pilot

Read-only campaign intelligence MCP server for **Hearts of Iron IV** (HOI4).

It reads your newest HOI4 text save file alongside the installed game's script files, map data, and English localisation so an AI assistant (such as Claude Desktop, Claude Code, OpenAI Codex, ChatGPT, Antigravity, or any stdio MCP client) can give accurate, save-grounded advice about wars, fronts, supply, production, focuses, decisions, doctrines, straits, and peace conferences. The MCP server itself never modifies your game, settings, or save files — it only requires you to enable text saves once (`save_as_binary=no` in `settings.txt`) so HOI4 writes readable non-Ironman saves.

Version **1.0.0** · [GNU AGPL v3](LICENSE) · [Changelog](CHANGELOG.md)

---

## Highlights

- **27 read-only MCP tools** covering wars, fronts, supply hubs/railways, building slots, resources, production, navy, sea control, closed straits/canals, air balance, research, advisors, doctrines, subjects, intelligence, and peace conferences.
- **Reads your installed game rules directly** (`common/`, `events/`, `map/`, `localisation/`) instead of relying on stale LLM memory.
- **Strict honesty contract**: missing or unverified fields are reported as `unknown` rather than silently guessed as `0`. Every save-backed response starts with the save filename, in-game date, and save age.
- **Built for both fast and frontier models**: forgiving country-name resolution (tags, in-game names, cosmetic tags, typos), automatic response-budget clamping, flat JSON schemas, and structured error recovery.
- **Companion AI skill included** (`skills/hoi4-play-advisor`).

---

## Platform & Save Requirements

- **OS & Game Version:** Windows, Linux, and macOS (developed and battle-tested on macOS with Python 3.15 and HOI4 `v1.19.3`; cross-platform Steam/Paradox paths and `>=3.11` Python support included). Older HOI4 versions (such as `1.16` or `1.17`) are untested: core save and game-file reading is generic, while newer mechanics such as the reworked doctrine mastery system, naval dominance, and coal/energy may be unavailable or reported as `unknown`.
- **Save format:** **Text saves only** (`save_as_binary=no`, non-Ironman). Binary/Ironman saves are detected and rejected cleanly rather than misread.

### Enabling text saves (one-time)

Open your HOI4 `settings.txt` (in your Paradox Interactive user data folder) and set:

```text
save_as_binary=no
```

Or preview/apply safely with a backup using the CLI:

```sh
hoi4-copilot configure-text-saves          # preview only
hoi4-copilot configure-text-saves --apply  # creates a timestamped backup first
```

*(Close HOI4 before editing `settings.txt`, then create a new non-Ironman save in-game. Note: uncompressed text saves use more disk space — typically ~50–100 MB per save instead of ~5–15 MB — and can save slightly slower in the late game. Ironman saves remain binary and unaffected, and you can revert to `save_as_binary=yes` at any time.)*

---

## Quick Start

### Option A: Standard Python install (Windows, Linux, macOS — Python 3.11+)

Clone the repository and create a virtual environment:

- **macOS / Linux:**
  ```sh
  git clone https://github.com/ghosttown256/hoi4-copilot.git
  cd hoi4-copilot
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -e .
  hoi4-copilot doctor
  ```
- **Windows (PowerShell):**
  ```powershell
  git clone https://github.com/ghosttown256/hoi4-copilot.git
  cd hoi4-copilot
  python -m venv .venv
  .venv\Scripts\Activate.ps1
  pip install -e .
  hoi4-copilot doctor
  ```
  *(If PowerShell restricts script activation, skip `Activate.ps1` and run `.venv\Scripts\pip install -e .` and `.venv\Scripts\hoi4-copilot doctor` directly.)*

Connect your MCP client (Claude Desktop, Claude Code, OpenAI Codex, ChatGPT, Antigravity, or any stdio MCP host) using the full path to your `.venv` Python:

```json
{
  "mcpServers": {
    "hoi4-copilot": {
      "command": "/ABSOLUTE/PATH/TO/hoi4-copilot/.venv/bin/python",
      "args": ["-m", "hoi4_copilot.cli", "serve"],
      "env": {
        "PYTHONDONTWRITEBYTECODE": "1"
      }
    }
  }
}
```

*(On Windows, point `"command"` to `C:\\path\\to\\hoi4-copilot\\.venv\\Scripts\\python.exe`.)*

If your HOI4 user-data folder or Steam library is in a custom location, add `HOI4_DATA_DIR`, `HOI4_SAVE_DIRS`, or `HOI4_GAME_DIR` inside `"env"`.

### Option B: macOS isolated release installer (`install.command`)

On macOS with Python 3.15.2+, you can also use `./install.command` to install a hash-verified, read-only release into `~/Library/Application Support/HOI4 Copilot/releases/` and generate client config fragments automatically. See [docs/INSTALL.md](docs/INSTALL.md).

---

## Companion Skill (Optional)

- `skills/hoi4-play-advisor/`: Teaches your AI assistant how to query the 27 tools efficiently, cross-check rules from the game files instead of memory, avoid common HOI4 pitfalls (puppets outside wars, closed straits, `unknown` triggers), and reply in your language.

---

## Tools

<!-- TOOLS:BEGIN -->
| Tool | Use it for | Arguments |
|---|---|---|
| `hoi4_get_campaign_briefing` ★ ◆ | Start here for broad questions such as "what should I do now" or "how is my campaign going". | `tag`, `save_name`, `previous_save`, `limit` |
| `hoi4_get_country_details` ★ ◆ | One country's saved data by section. | `tag`, `fields`, `save_name`, `limit`, `debug` |
| `hoi4_get_wars` ★ ◆ | War status: every war grouped into sides with factions, who has capitulated or is in exile, divisions fielded, casualties and kill ratio against each enemy of the player, pending wargoals, the player's subjects and faction members not in the war (allies_not_in_war), and a running peace conference (score, bids, state prices). | `tag`, `save_name` |
| `hoi4_get_army_theatres` ◆ | Fronts and armies: theatres, army groups and armies with commander, division count and template mix, where each army stands (located_in), orders, enemies faced, enemy_fronts (states and ports), supply %, organisation, dig-in and planning power ratio. | `tag`, `save_name` |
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
| `hoi4_get_division_templates` | Division templates in use: battalions with their grid position, support companies and regimental support, and how many divisions use each template. | `tag`, `save_name`, `limit` |
| `hoi4_get_world_overview` | The world at the saved date: the player's country, game date and version, world tension, factions with their members, active wars and the country tags present. | `save_name`, `limit` |
| `hoi4_compare_countries` | Key numbers side by side for 1 to 12 countries from the same save: political power, stability, war support, free manpower, fuel, convoys, divisions, experience and factories. | `tags`, `save_name` |
| `hoi4_compare_saves` | What changed between two saves of the same campaign: the difference in each key metric and the national focuses completed in between. | `before_save`, `save_name`, `tag` |
| `hoi4_get_campaign_history` | Key metrics from the most recent saves of the current campaign (at most 8), newest file first, to show a trend. | `tag`, `save_name`, `limit` |
| `hoi4_list_countries` ◆ | Find countries by tag or in-game name; typos are tolerated. | `query`, `save_name`, `limit`, `offset` |
| `hoi4_list_saves` | The save files found, newest first: save id, filename, format (text, zip, binary or unreadable), size and age. | `limit` |
| `hoi4_inspect_country_section` | Raw text of one direct block of a country in the save, in pages of 6,000 characters with next_offset. | `section`, `tag`, `save_name`, `offset` |
| `hoi4_search_save` | Literal, case-sensitive text search inside one direct block of a country in the save. | `section`, `query`, `tag`, `save_name`, `offset`, `limit` |
| `hoi4_get_server_status` | Diagnose the server: version, Python, the save folders and whether they exist, the save_as_binary setting (read only), whether the game files were found, capabilities and cache counters. | – |
| `hoi4_read_logs` | The last lines of the game's own log files (game.log, system.log, error.log), for diagnosing crashes or script errors. | `lines` |

★ entry point (hosts that defer tools are asked to keep it loaded) · ◆ in the reduced `HOI4_TOOLS=core` set (12 tools). 27 tools in total; every tool also accepts `debug=true`.
<!-- TOOLS:END -->

There are also two resources (`hoi4://status`, `hoi4://guide`) and two prompt templates (`campaign_briefing`, `campaign_debrief`). Exact schemas live in [docs/tool-catalog.json](docs/tool-catalog.json), generated from `src/hoi4_copilot/catalog.py` via `scripts/generate_catalog.py`.

---

## Security & Read-Only Guarantee

The server is **100% read-only**. It does **not** control HOI4, inject into the game process, modify saves or `settings.txt`, run shell commands, write files, or capture screenshots.

---

## Documentation

| Read | For |
|---|---|
| [CHANGELOG.md](CHANGELOG.md) | Release history |
| [docs/INSTALL.md](docs/INSTALL.md) | Detailed installation, client setup, and custom paths |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Parser design, public API contract, and invariants |
| [docs/SAVES-AND-ROSETTA.md](docs/SAVES-AND-ROSETTA.md) | Save formats, freshness, text saves, and macOS Rosetta notes |
| [docs/KNOWN-ISSUES.md](docs/KNOWN-ISSUES.md) | Known gaps and unverified edge cases |

---

## Disclaimer & License

Copyright (c) 2026 ghosttown256. Released under the [GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE). Hearts of Iron IV and Clausewitz are trademarks of Paradox Interactive AB; this project is an independent fan-made tool and is not affiliated with or endorsed by Paradox Interactive.
