# Game rules: look them up, do not remember them

Back to the [skill](../SKILL.md). What the player can do right now is in
[decisions, focuses and events](decisions-and-focuses.md).

Contents: what can be looked up, how to search, searching inside definitions, reading a
definition, technologies, doctrines, effects whose numbers are counts, templates and designs.

The files of the game version the player has installed are behind `hoi4_lookup_game_data`. Use
the lookup instead of memory, and instead of shell commands against the game folder. It works
even when no save can be read.

## What can be looked up

| `kind` | Contents |
|---|---|
| `any` (default) | every kind below except `define` and `wiki` |
| `decision`, `decision_category` | requirements, cost, targets, effects |
| `focus` | national focuses; hits show `completed_by_player` |
| `idea` | ideas, national spirits and laws |
| `technology` | technologies with `prerequisite_techs` |
| `event` | events by id or title (for example civil wars) |
| `character` | country leaders, advisors and generals, with `roles` |
| `doctrine` | grand doctrines, subdoctrines (with rewards) and tracks in one search |
| `grand_doctrine`, `subdoctrine`, `doctrine_track` | the same three, separately |
| `adjacency_rule` | straits and canals: who may pass, `controlled_now` |
| `occupation_law`, `compliance_modifier` | occupation laws, compliance and resistance effects |
| `building`, `state_category` | buildings and their rules, slots per state category |
| `special_project` | special projects and their requirements |
| `scripted_trigger`, `scripted_effect` | the game's named conditions and effects that rules refer to |
| `game_definition` | other files under common/: units, MIOs, traits, agency upgrades, modifiers, equipment |
| `documentation` | the game's own script documentation: what a trigger, effect or modifier means |
| `define` | engine constants (fuel, supply, navy, production) with their comments; only when asked for by kind |
| `wiki` | the old wiki copy inside the game folder; only when asked for by kind, often outdated: prefer every other kind and say when an answer rests on it |

Names and descriptions are English, as in the game. Name lists go up to `limit=200`.

## How to search

- Look up every mechanic before you explain or recommend it: requirement, cost, effect, what a
  focus or decision does, what unlocks something.
- Search with keywords from the question or the screenshot (`guerrilla`, `maquis`, `core`) or with
  the country's prefix (`SPR_`, `SPA_`). An exact key or name, comma-separated keys, and three or
  fewer hits return full definitions (twelve for `define`). More hits return names only, so narrow
  the query.
- In-game names can differ from the key: `air_subdoctrine_dive_bombers` is "Pinpoint Strikes".
  Search by name or keyword. A query with spaces also matches keys with underscores ("dive bomb").
- A long text comes in parts. Call again with `offset` set to the `definition_next_offset` of a
  definition, or to the `text_next_offset` of a `documentation` or `wiki` page, for the rest.
- When a rule depends on patch or DLC, this lookup is the primary source for the player's
  installed version. The definitions may be newer than an old save.

## Searching inside definitions

The default search matches names and keys only. `match="text"` searches inside the definitions.

- What reads or sets a flag or a variable: `hoi4_lookup_game_data(query="<flag or variable>",
  match="text")`. Add `kind="scripted_trigger"`, `"scripted_effect"`, `"decision"` or `"event"`
  to narrow it. Without `match="text"` such a query finds nothing, and that does not mean nothing
  reads the variable.
- A condition as written in script also works: `query="ruling_party = fascism"`.

## Reading a definition

- Definitions are raw game script. Translate them into plain words; do not quote script directly.
- In state-targeted decisions `ROOT` is the country and `FROM` is the target state. `targets` are
  state ids: a detailed row gives their names in `state_names`.
- Compare each requirement with the save and say for each one: **met**, **not met** or
  **unknown**. Sources: `territory` (compliance, resistance, core), metrics (political power,
  army / navy / air experience), production (stockpile), focus (completed).
- Memory about HOI4 may be used only when the lookup finds nothing, and must then be marked as
  uncertain and possibly outdated. Strategy and meta (what is strong) are not in the game files:
  mark them as experience, not as a rule.

## Technologies

- `prerequisite_techs` lists the technologies that lead to this one in the tree together with its
  hard dependencies, in one list. `prerequisites_researched` names the ones the player has. The
  data does not say whether one researched path is enough or all are needed: do not call a
  technology blocked because one of several is missing. Say which are researched and point to the
  research tree in game.
- `years_ahead_at_save` above 0 means the game makes it slower to research (ahead of time).

## Doctrines

The current setup is in `hoi4_get_country_details(fields=["doctrines"])`: grand doctrine per
folder, subdoctrine per track, rewards reached, mastery, `next_reward` with `mastery_needed` and
the days at the current rate, alternatives, and army / navy / air XP.

- `no_grand_doctrine` lists the open folders with `xp_cost` and `xp_type`. Check `xp_cost` against
  `experience` before advising the player to pick a Grand Doctrine now.
- Before you suggest spending XP on a subdoctrine in a track, check whether that track already has
  one (`subdoctrine` is set). If it has, it is a switch and not a new choice: say so, and what is
  lost (rewards and mastery).
- What switching costs and what is kept is an engine rule, not in the game files or their
  documentation: say so and point to the in-game tooltip.
- `cost_reductions` apply to the XP cost of grand doctrines and subdoctrines in that folder; `uses`
  is how many purchases remain.

## Effects whose numbers are counts

`add_offsite_building = { type = arms_factory level = 8 }` gives 8 offsite buildings of that type:
factories that belong to the country but stand in no state and need no building slot. `level` is
the number of buildings, not a building level (the game's own text for the same variable reads
"Offsite Civilian Factories: N"). Say "8 offsite military factories", never "level 8".

## Templates and designs

`hoi4_get_division_templates` has battalions, support companies and regimental support, and
`designer_limits`: the designer grid from the installed game (battalion columns and rows, support
slots, and how many battalions a column needs before a regimental support slot opens under it).

- Read `designer_limits` before you propose a layout, and lay out battalions to open the
  regimental slots you want (in 1.19: 15 battalions as 5 columns of 3 open all 5 slots; 3 columns
  of 5 open 3). Slots open in order: fill the slot above, fill the column to the left.
- The 5th battalion row exists only with `extra_battalion_row.reached`: a milestone of the land
  grand doctrine, given when one track is complete. Never propose 5-high columns before that; say
  which track and reward are missing instead.
- Look at the player's existing equipment, doctrines and the division's role before you propose a
  template. Do not guess slots, combat width or patch-specific bonuses: combat stats are not in
  the save.
- Equipment designs are in `hoi4_get_production(include=["equipment_designs"])` with computed
  `stats` and `mission_stats`.
