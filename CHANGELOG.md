# Changelog

All notable changes to HOI4 Co-Pilot will be documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/) and the project
follows [Semantic Versioning](https://semver.org/). The public API is defined by
[docs/tool-catalog.json](docs/tool-catalog.json) and the invariants described in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## [1.0.0] - 2026-12-05

Initial public open-source release under the GNU Affero General Public License v3.0 (AGPL-3.0).

### Added
- **27 read-only MCP tools**, 2 resources (`hoi4://status`, `hoi4://guide`), and 2 prompt templates (`campaign_briefing`, `campaign_debrief`) built with the official Python MCP SDK (`mcp>=1.10,<2`).
- **Clausewitz save & game-file parser:** Lazy span-based text parser covering saves, national focuses, decisions, ideas/spirits, laws, technologies, doctrines, advisors/characters, traits, equipment, MIOs, special projects, straits/canals (`map/adjacency_rules.txt`), defines, scripted triggers/effects, and English localisation.
- **In-process trigger & modifier evaluation:** Evaluates decision/focus prerequisites, targeted decisions, coring options, strait/canal passage states, and ingredient breakdowns for political power, stability, war support, factories, and peace conference bids — explicitly marking unprovable engine runtime checks as `unknown`.
- **Cross-platform support (Python 3.11+):** Default Steam and Paradox user-data path detection for Windows, Linux, and macOS, plus environment overrides (`HOI4_DATA_DIR`, `HOI4_SAVE_DIRS`, `HOI4_GAME_DIR`).
- **Model-friendly surface:** Flat JSON schemas, forgiving country-name/tag resolution, response-budget truncation (`HOI4_MAX_RESPONSE_CHARS`), optional reduced tool set (`HOI4_TOOLS=core`), and companion AI skill (`skills/hoi4-play-advisor`).
