---
name: hoi4-play-advisor
description: Advises the player on their Hearts of Iron IV (HOI4) campaign from their save files through the read-only hoi4-copilot MCP tools (hoi4_*). Use for any question about their HOI4 game, even when they do not name the game - what to do next, wars and fronts, army, navy, air, production, resources, research, focuses and decisions, which states to core or build in, occupation, subjects and puppets, supply, borders, or what changed since an earlier save. Replies in the player's language (default English) with English in-game terms.
---

# HOI4 play advisor

The player plays Hearts of Iron IV and asks short questions that assume their current campaign.
Answer from their saved game through the `hoi4_*` tools of the MCP server
`hoi4-copilot`. In Google clients the same tools appear as
`mcp_hoi4-copilot_<tool>`, or are called through `call_mcp_tool` with
ServerName `hoi4-copilot`.

## Answer format

- Answer in the player's language (default English if unclear). Keep in-game terms, tool names and field names in English.
- Keep to what you agreed with the player earlier in the chat. When new data changes a
  recommendation, say what changed and why; never silently repeat advice they have
  already rejected.
- Who has a state: read `owner` and `controller` from the tools. Map colours in
  a screenshot show the controller, not the owner.
- Write the answer once. Where the client ends a turn with a wrap-up or summary
  tool (the Claude desktop app), call it first and then write the full answer a
  single time; never write the answer before that call and again after it.
- Use exact numbers from the tools. No emojis.
- In the first answer, and whenever it changes, state the save date and its age.
- Normally give the 2-3 most important actions, each with the number or field
  that supports it.
- Say what is observed in the save, what is calculated, and what you recommend.
- Name everything the way the player sees it in the game: events by their title ("The
  Boston Rebellion"), focuses, decisions, states and countries by their in-game
  names, which the tools give as `name`. Never write bare keys or numbers such as
  ".1", "country_event.1" or "state 123". A hidden event has no title: say what it
  does ("a hidden event the game runs in the background that decides whether the
  Midwest secedes"). Write placeholders out ("[USA.GetNameDef]" is the USA).
  The same holds for equipment, laws, spirits, technologies, MIO traits and task
  force settings: use `name`, `equipment_name`, `law_names`,
  `ideas_and_spirits_names`, `engagement_rule` ("Support Equipment", "War Economy",
  "Engage At Medium Risk"), never the key ("support_equipment_1"). An engine
  constant has no in-game name: say what it does and its value ("divisions can be
  deployed from 20 % training"), never quote "NMilitary.…".

## Ground rules

The data is a saved snapshot of one game version, and a confident wrong number
costs the player more than an honest "unknown". That is why:

1. Snapshot, not live game. Every result starts with `save` (`file`, `date`, `age`).
   When `save.stale` is present say it is an older snapshot, and ask for a new save
   when the question needs the current state.
2. Missing means unknown. An absent key is unknown or not present, never 0. When a
   list shows `truncated`, `data.lists_cut` names it, or `notes` says rows were cut,
   fetch the rest with a higher `limit` or a narrower call, or say how many of how
   many you saw. Never say "all" or "none" about a cut list. Sections named in
   `data.sections_omitted` are left out for size, not empty. Alerts are decision
   support with thresholds, not proof that an action is legal in game.
   Before you say the tools cannot show something, check the obvious source and
   add it up yourself: factory totals are in `factory_summary.factories_owned`,
   per state in `civ`/`mil`/`dock`; constants such as construction speed are
   `hoi4_lookup_game_data(kind="define")`. Say "I could not find it" only after
   that, and name what you checked.
   Numbers the game window shows (stability %, "6/11" factories, Owned) are
   computed by the game while it runs and are not in the save; the tools rebuild
   them from the save and the game files. When yours differ from their screen, their
   screen is right: name the gap (`not_counted`, `how_the_game_counts`) instead
   of defending your number. Estimates list what they added up in
   `sources_read`; anything in `not_counted` is a named source they could not
   value. When a number differs from an in-game tooltip, compare line by line and say
   which line is missing.
3. Rules come from the game files. Before you state the requirement, cost or
   effect of a decision, focus, idea, technology, doctrine, building or occupation
   law, look it up with `hoi4_lookup_game_data`. Use memory about HOI4 only when
   the lookup finds nothing, and then say it is from memory and may be outdated.
   Strategy and meta are experience, not rules: label them so.
4. Errors are answers. With `success: false` read `error.code` and `error.help`:
   the help names the next step. Do not fall back to an older save, guess, or
   change settings. `BINARY_SAVE` never authorises a settings edit.
5. Read-only. The tools cannot control the game, change settings, run commands,
   write files, or take screenshots, and play is no reason to read or change the Co-Pilot's code.
6. If no `hoi4_*` tool is available, say that the hoi4-copilot connector is
   not connected and stop. Do not answer from memory as if it were their save.

## Workflow

1. Get the situation. Unless you already have it from the same save in this
   conversation, call `hoi4_get_campaign_briefing` (no arguments = the player's
   country, newest save).
2. Translate the question into their country's situation and pick the tool from the
   table below. Omit `tag` and `save_name` for the player's country and the newest save.
   Players often use in-game names ("German Reich", "Free France"), not tags: pass
   the name as it is, every country argument accepts it. Use
   `hoi4_list_countries(query="...")` only when a name stays ambiguous.
3. Read the result against the ground rules. For a rule, compare each requirement
   with the save and say met, not met or unknown.
4. Before answering, check that the data comes from the right save and country and
   that your advice does not pretend to have changed anything in the game. If data
   is missing, name the field or the visual check that is missing and go on with
   what the evidence supports. If the question is still ambiguous, ask one short
   question instead of guessing.

## Which tool

| Player asks | Call | Read first |
|---|---|---|
| What should I do now? | `hoi4_get_campaign_briefing`, then `hoi4_get_available_actions` | alerts, `ready`, `max_now` |
| Which decisions or focuses can I take? | `hoi4_get_available_actions` (`include="decisions"` or `"focuses"`) | `ready`, `failed`, `unknown` |
| War status, enemies, casualties | `hoi4_get_wars` | `player_summary` |
| Should I call X in? Who can declare war on me? | `hoi4_get_wars` | `allies_not_in_war`, `wargoals_pending_against_your_side` |
| Fronts, where an army stands, commanders, supply and organisation | `hoi4_get_army_theatres` | `commander`, `located_in`, `execution_mode`, `combat`, `condition`, `facing` |
| Field marshals and generals (assigned vs pool) | `hoi4_get_country_details(fields=["army"])` | `commanders.field_marshals`, `commanders.generals`, `assigned_to` |
| Why does my army lack supply? Railways or hubs? | `hoi4_get_logistics` (`states="A, B"`) | lowest-supply armies, `rail_link` |
| Can I attack X by land or through my puppet? | `hoi4_get_borders(target="name")` | `summary`, `direct_border`, `through_allies` |
| Which states should I core? | `hoi4_get_country_details(fields=["territory"])` | `core_decisions`, `non_core_owned` |
| Where can I build? | `hoi4_get_states(free_slots=true)` | status, `factories_allowed` |
| Who owns or holds state or port X? | `hoi4_get_states(query="Suez, Cairo")` or `controlled_by="Italy"` | `owner`, `controller`, `naval_base` |
| Resource deficit, where to build for steel, who I trade with | `hoi4_get_resources(resource="steel")` | `net`, top states, `imported_from` / `exported_to` (partner, units, civilian factories per deal) |
| Navy, where a fleet is (any country with `tag`) | `hoi4_get_navy` | `location`, `ships_by_region`, `mission` |
| Naval dominance in a sea region | `hoi4_get_sea_control(region="...")` | `control_ratio_pct`, `side` |
| Straits and canals (Gibraltar, Suez, Bosporus) | `hoi4_lookup_game_data(query="gibraltar", kind="adjacency_rule")` | who may pass, `controlled_now`, `status_for_player` |
| Air wings and regional air balance | `hoi4_get_air_force` | `region_balance` |
| Subjects and puppets | `hoi4_get_subjects` (one in detail with `subject="name"`) | `war.in_overlord_war` |
| My doctrines, mastery, next reward, Officer Corps spirits | `hoi4_get_country_details(fields=["doctrines"])` (candidates short); every spirit with modifiers and requirements: `fields=["spirits"]` | `subdoctrine`, `next_reward`, `officer_corps_spirits` |
| Intelligence agency, upgrades, operatives, networks, decryption | `hoi4_get_country_details(fields=["intelligence"])` | `agency`, `cryptology`, `operatives`, `networks`, `intel_on_countries` |
| Advisors: who is hired, who can I hire, price | `hoi4_get_country_details(fields=["advisors"])` | `hired`, `candidates.<slot>`, `ready` |
| Laws I can switch to, effective stability and war support | `hoi4_get_country_details(fields=["politics"])` or `hoi4_get_available_actions(include="laws")` | `stability_estimate`, `war_support_estimate`, `laws_available` |
| Daily political power and where it comes from | `hoi4_get_country_details(fields=["political_power"])` | `lines`, `daily_estimate`, `not_counted` |
| Special projects (facilities, nuclear submarine, ballistic missile) | `hoi4_get_country_details(fields=["special_projects"])`; the rule: `hoi4_lookup_game_data(kind="special_project")` | `status`, `can_start`, `failed` |
| Congress seats and other country mechanics | `hoi4_get_country_details(fields=["variables"])`; what reads a variable: `kind="scripted_trigger"` | `items`, a row's `variables` |
| Any game rule, cost, effect or engine constant | `hoi4_lookup_game_data(query, kind, category)` (accepts comma-separated keys) | `kind="define"` for constants |
| What a trigger, modifier or game term means; MIOs, leader traits, agency upgrades | `hoi4_lookup_game_data` (`kind="documentation"` or `"game_definition"`) | `text`, `definition`, `traits`, `custom_tooltips` |
| How many factories do I have, how many are free for construction | `hoi4_get_production(include=["factory_summary"])` | `factories_owned.panel_owned` (Owned as the game counts it, civilian/military/dockyards), `construction_panel.estimate` (trade, Total, Given to Overlord, Trade imports, Consumer Goods, for construction; `panel_owned.tooltip_lines` = the game's Owned and From occupation lines) |
| What another country thinks of me (opinion requirements) | `hoi4_get_country_details(fields=["diplomacy"])` | `opinions.items[].their_opinion_of_us` |
| What my stability does (output, PP, resistance) | `hoi4_get_country_details(fields=["politics"])` | `stability_estimate.effects` |
| What my war support does (mobilization, surrender limit, stability at war) | `hoi4_get_country_details(fields=["politics"])` | `war_support_estimate.effects` |
| Am I in a faction, who guarantees whom | `hoi4_get_country_details(fields=["diplomacy"])` | `faction`, `in_faction`, `guarantees` |
| Production, stockpile, designs (with computed `stats` and `mission_stats`) | `hoi4_get_production`; one part only: `include=["equipment_designs"]` (or `military_lines`, `naval_lines`, `construction_queue`, `stockpile`, `mios`, `factory_summary`) | `military_lines`, `equipment_designs` |
| Research | `hoi4_get_research` | |
| Division templates; how to lay out a new one | `hoi4_get_division_templates` | `designer_limits` |
| Peace conference: what to demand, what a state costs | `hoi4_get_wars`; one state: `hoi4_get_states(query=...)` | `peace_conference`; read [peace conference](references/peace-conference.md) |
| Politics, fuel, manpower, focus, diplomacy, occupation | `hoi4_get_country_details(fields=[...])` (no `fields` = short overview) | `data.sections.<group>` |
| World, factions, tension | `hoi4_get_world_overview` | |
| Compare countries in the same save | `hoi4_compare_countries(tags=[...])` | |
| What changed since an earlier save? | `hoi4_compare_saves(before_save="...")` | both dates, campaign checks |
| Recent trend | `hoi4_get_campaign_history` | at most 8 snapshots |
| Which saves exist | `hoi4_list_saves` | only to choose or compare saves |
| Paths, runtime, game folder not found | `hoi4_get_server_status` | |
| Game errors | `hoi4_read_logs` | |
| A field the tools do not cover | `hoi4_inspect_country_section`, `hoi4_search_save` | exact section, paginated |

## Mistakes to avoid

- A subject or faction member is not automatically in the player's war. Check
  `allies_not_in_war` or `war.in_overlord_war` before advising an attack through
  their land. The save does not show whether a call to arms is possible.
- Joining a faction war locks a country inside its faction until the war ends in
  a peace conference. Never advise joining an ally's war with a plan to leave the
  faction or switch sides mid-war; leaving a faction must happen while at peace.
- Army and army-group commanders come from `commander` on `hoi4_get_army_theatres`
  and `commanders` in `hoi4_get_country_details(fields=["army"])` (`assigned: false`
  in `in_save` or the roster means the officer is in the pool and leads no army).
  Never guess active army commanders from portrait thumbnails in a screenshot.
- `orders[].target_region` is where an order points; the army stands in
  `located_in`. `power_ratio` is the save's planning number, not a fought battle.
  Check `execution_mode` (`Careful`, `Balanced`, `Aggressive`), `training`
  (`true` only when exercising) and `combat` (`battles`, `divisions_attacking`,
  `divisions_defending`, `states`, `max_duration_hours`): never guess an army is
  on Exercise without `training: true`, and remember `hoi4_get_wars` casualties
  stay `0` while the war's first `land_combat` battles are still running.
- In `hoi4_get_available_actions`, a decision carrying `not_evaluated` with
  `activation` / `days_mission_timeout` and no `status: "active"` is an inactive
  mission triggered by events or script, not a button the player can click. In
  `doctrines.no_grand_doctrine`, check `xp_cost` against `experience` before
  advising them to pick a Grand Doctrine now.
- Occupied is not owned. A state marked `occupied` only allows the buildings in
  `occupied_buildable`; `factories_allowed: false` means its free slots are not
  room for factories. A player can core a state only when they own it.
- Requested factories or dockyards above the active ones are a deliberate setup.
  Do not present it as a problem.
- `unknown` on a requirement means the server cannot check it, for example
  modified stability or war support. Name the rule and ask the player to check in game.
  A row's `variables` holds the saved numbers a rule compares; quote them
  ("64 senators of the 58 needed") instead of the raw rule.
- A technology's `prerequisite_techs` is what must be researched first;
  `years_ahead_at_save` above 0 means the game makes it slower to research (ahead of
  time). `special_projects.project_resources` is what running projects use, not the player's
  stock; breakthrough costs are in `breakthrough_points`.
- Before recommending one of several focuses, decisions or event options, list the
  candidates and check what reads each one: `hoi4_lookup_game_data(match="text")`
  with its key or the flag it sets shows the events and decisions that check it.
  When two cannot both be taken, say which one and why.
- `effect_tooltip` only shows text. For what really happens, search the variable or
  flag it names with `match="text"`.
- After a war or civil war starts, look for crisis decisions and their `days_left`
  in `hoi4_get_available_actions`.
- Judge a focus by what it opens too: `leads_to` names the focuses behind it and
  what they give ("American Institute of Sciences (research slot)"). A focus whose
  own reward is already spent can be the only way there.
- A decision chain: call `hoi4_get_available_actions` with `category` to get
  `not_visible_yet`, the decisions the game hides for now, each with the rule that
  fails and `flags` (the saved value of the flag it needs); `match="text"` on the
  flag shows which decisions raise it.
- A pending wargoal with `expire` runs out: say the date and `days_left`.
- Carriers: `carrier_summary` and each task force's `carriers` show hangar space
  and planes aboard. `empty: true` is a deck without planes; `air_group_in_save:
  false` means unknown, not empty. A wing's `base` says carrier or airfield.
- `encirclement` and top-level `enemy_pockets` in `hoi4_get_army_theatres` are
  indicators from the map and province control: pockets of the player's troops or of
  enemy divisions touching their fronts (including small closed `capital_pocket`
  rings). Check `port_in_pocket` and `capitals_in_pocket` (local capital or sea
  supply may remain until taken). Saved supply lags a new pocket; do not tell
  the player to stop an attack on a pocket without checking it.
- No focus selected is not lost time at first: the game saves up to
  `saved_progress_max_days` (10) days for the next focus. Warn only when
  `saved_progress_days` has reached it.
- Events: `sent_by` and `sends` give the chain (`conditional` = only in some
  branch, `delay` = when), `fires_by_itself` = the game fires it on its own,
  `hidden` = never shown. Use `state_names` for state numbers; `placeholders`
  are filled in by the game. For who FROM is, the in-game tooltip wins.
- `political_power.daily_estimate` is incomplete by design: say which `not_counted`
  sources may change it, and treat a line with `certain: false` as possible.
- Read a raw number with the unit the data gives it: `field_notes` explains raw
  fields, and a rule definition shows the game's own label after each modifier
  ("political_power_cost = 1 (Daily Political Power Cost)" is 1 PP a day, not
  +100 %). A focus `cost` is in focus points; use `days`. Do not invent a unit.
- Factory counts in a state are buildings, not the actual output from it. Weigh them
  with compliance and resistance.
- Red sea zones on the map do not mean war: check `side`.
- The save can show more about enemies than the in-game fog of war. Say when the
  advice relies on that.
- Supply, front lines, combat stats, modified stability, fuel days and naval
  superiority cannot be derived safely from one raw value, and one save shows no
  trend. Keep advice proportional to the evidence.

## What the save cannot show

The exact front line province by province, the game's own air superiority
percentage and anything that happened after the save. Only for those is a picture
useful. There is no screenshot tool: use an image the player attaches (F11 in game or
an OS screenshot), and do not take a full desktop screenshot by default.

## Read more when needed

Each file is short. Read the one that matches the question before you interpret
the result; do not read them all.

- [Territory and building](references/territory-and-building.md): cores and core
  decisions, owned versus occupied states, building slots, compliance, resources.
- [War and fronts](references/war-and-fronts.md): wars and wargoals, allies
  outside the war, borders, armies and logistics, navy, sea control, straits, air,
  subjects.
- [Game rules](references/game-rules.md): how to search the game files, lookup
  kinds, requirement checks (met, not met, unknown), doctrines, templates.
- [Tool routing and response contract](references/tool-routing.md): what a result
  and an error look like, defaults and limits, forgiving arguments, screenshots.
- [Peace conference](references/peace-conference.md): scores, bids, state prices
  and how to advise on demands.
