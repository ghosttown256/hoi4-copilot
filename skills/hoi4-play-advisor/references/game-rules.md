# Game rules: look them up, do not remember them

Back to the [skill](../SKILL.md).

The files of the game version the player has installed are behind `hoi4_lookup_game_data`.
Use the lookup instead of memory, and instead of shell commands against the game
folder. It works even when no save can be read.

## What can be looked up

| `kind` | Contents |
|---|---|
| `decision`, `decision_category` | requirements, cost, targets, effects |
| `focus` | national focuses; hits show `completed_by_player` |
| `idea` | ideas and national spirits |
| `technology` | technologies |
| `event` | events by id or title (e.g. civil wars) |
| `character` | country leaders, advisors and generals, with `roles` |
| `doctrine` | grand doctrines, subdoctrines (with rewards) and tracks in one search; or `grand_doctrine`, `subdoctrine`, `doctrine_track` separately |
| `adjacency_rule` | straits and canals: who may pass, `controlled_now` |
| `occupation_law`, `compliance_modifier` | occupation laws, compliance and resistance effects |
| `building`, `state_category` | buildings and their rules, slots per state category |
| `define` | engine constants (fuel, supply, navy, production) with their comments |
| `any` (default) | everything except `define` |

Names and descriptions are English, as in the game. A long definition comes in
parts: call again with `offset=definition_next_offset` for the rest. Name lists
go up to `limit=200`.

## How to search

- Look up every mechanic before you explain or recommend it: requirement, cost,
  effect, what a focus or decision does, what unlocks something.
- Search with keywords from the question or the screenshot (`guerrilla`, `maquis`,
  `core`) or with the country's prefix (`SPR_`, `SPA_`). An exact key or name, and three
  or fewer hits, return full definitions (twelve for `define`); more hits return
  names only, so narrow the query.
- In-game names can differ from the key: `air_subdoctrine_dive_bombers` is
  "Pinpoint Strikes". Search by name or keyword. A query with spaces also matches
  keys with underscores ("dive bomb").
- When a rule depends on patch or DLC, this lookup is the primary source for the player's
  installed version. The definitions may be newer than an old save.

## Reading a definition

- Definitions are raw game script. Translate them into plain words; do not quote
  script directly.
- In state-targeted decisions `ROOT` is the country and `FROM` is the target
  state. `targets` are state IDs: connect them to names through `territory` or
  `occupation`.
- Compare each requirement with the save and say for each one: **met**, **not
  met** or **unknown**. Sources: `territory` (compliance, resistance, core),
  metrics (political power, army / navy / air experience), production (stockpile),
  focus (completed).
- Memory about HOI4 may be used only when the lookup finds nothing, and must then
  be marked as uncertain and possibly outdated. Strategy and meta (what is strong)
  are not in the game files: mark them as experience, not as a rule.

## What the player can do now

`hoi4_get_available_actions`: the decisions in the categories their country can see
and the focuses they can start next, each with `ready` (yes / no / unknown),
`failed`, `unknown`, cost, days and `max_now` (how many in a row they can afford).
Combine it with the wars and the briefing alerts.

`unknown` means the server cannot check a rule, for example modified stability or
war support, which the save does not store. Name the rule and ask the player to check it
in game. Do not guess. Completed non-targeted `fire_only_once` decisions are
omitted; a row whose `not_evaluated` lists `activation` or `days_mission_timeout`
without `status: "active"` is an inactive mission, not a clickable decision.

## Doctrines

The current setup is in `hoi4_get_country_details(fields=["doctrines"])`: grand
doctrine per folder (`no_grand_doctrine` lists open folders with `xp_cost` and
`xp_type`, so check `experience` before advising a purchase right now),
subdoctrine per track, rewards reached, mastery,
`next_reward` with `mastery_needed` and the days at the current rate,
alternatives, and army / navy / air XP.

Before you suggest spending XP on a subdoctrine in a track, check whether that
track already has one (`subdoctrine` is set). If it has, it is a switch and not a
new choice: say so, and what is lost (rewards and mastery).

What switching costs and what is kept is an engine rule, not in the game files or
their documentation: say so and point to the in-game tooltip. `cost_reductions`
apply to the XP cost of grand doctrines and subdoctrines in that folder; `uses`
is how many purchases remain.

## Effects whose numbers are counts

- `add_offsite_building = { type = arms_factory level = 8 }` gives 8 offsite
  buildings of that type: factories that belong to the country but stand in no
  state and need no building slot. `level` is the number of buildings, not a
  building level (the game's own text for the same variable reads "Offsite
  Civilian Factories: N"). Say "8 offsite military factories", never "level 8".

## Templates and designs

`hoi4_get_division_templates` has battalions, support companies and regimental
support, and `designer_limits`: the designer grid from the installed game
(battalion columns and rows, support slots, and how many battalions a column needs
before a regimental support slot opens under it). Read `designer_limits` before you
propose a layout and lay out battalions to open the regimental slots you want (in
1.19: 15 battalions as 5 columns of 3 open all 5 slots; 3 columns of 5 open 3).
Slots open in order (fill the slot above, fill the column to the left). The 5th
battalion row exists only with `extra_battalion_row.reached`: a milestone of the
land grand doctrine, given when one track is complete. Never propose 5-high columns
before that; say which track and reward are missing instead.
Look at the player's existing equipment, doctrines and the division's role before you
propose a template. Do not guess slots, combat width or patch-specific bonuses;
combat stats are not in the save.
