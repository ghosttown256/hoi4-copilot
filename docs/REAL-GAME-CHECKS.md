# Checks that need the real game

Version 1.0.0 was reviewed with small made-up saves and game files, because no real
campaign was available ([the audit](AUDIT-1.0.0.md) has the details). Some questions
cannot be settled that way: how the game lays out a block in a real save, which unit a
saved number has, or what the game itself does in a case the files do not describe.

This page lists them. Each one takes a few minutes for someone who has the game:

- **Open findings** (58): nothing was changed on a guess. The answer decides what the
  code should do.
- **Fixed on an assumption** (58): the code was changed to the most likely reading and a
  test pins it. The check confirms the reading or shows that it has to change.

## How to help

1. Pick a check. The number in front (for example `intel1-05`) leads to the finding in
   the audit pages, which say what the code does now.
2. Do what it says: look into a save or a game file with a text editor, or try it in the
   game. Text saves are plain text; [Saves](SAVES-AND-ROSETTA.md) explains how to get one.
3. Open an [issue](https://github.com/ghosttown256/hoi4-copilot/issues) with the number
   of the check in the title. Give the game version, your DLC, what you saw, and the few
   lines of the save or game file that show it. Please do not attach whole save files.

One real late-game save answers many of these at once, so even a single check helps.

## Reading saves, the parser and the command line

Findings: [audit/saves.md](audit/saves.md).

### Open findings: reading saves, the parser and the command line

- **platforms-13**: On Windows: while the server reads a large save, let the game autosave over the same file and note whether the game reports an error or keeps the old file.
- **platforms-25**: On Linux with `XDG_DATA_HOME` set to another folder: note where the game writes its user data.
- **reading-18**: Does the game ever write a quoted string ending in a backslash, for example a country or unit name typed by the player?
- **reading-25**: Do real saves ever hold bytes that are not valid UTF-8, for example names from old versions or mods? If so, decide whether to replace them instead of refusing the save.

### Fixed on an assumption: reading saves, the parser and the command line

- **docs-07**: In real text saves: can the last top-level entry be "key=" with an empty value, and is there a closing key that always comes last? If the first is possible the new `SAVE_INCOMPLETE` check would refuse a sound save.
- **platforms-02**: On Windows with OneDrive backup of Documents: confirm where the game writes "save games" and that server status shows that folder with no `HOI4_DATA_DIR` set. The known-folder and registry code has never run on Windows.
- **platforms-05**: On Linux with Steam from Flatpak and from Snap: confirm the user-data and game folders match the paths the server tries.
- **reading-19**: When a modifier block repeats a key: does the game apply the first value, the last, or the sum? The server now uses the first everywhere.
- **security-02**: In a late-game and a heavily modded save: note the entry count of the largest block and compare it with the limit of 1,000,000.

## Game files and the map

Findings: [audit/game-files.md](audit/game-files.md).

### Open findings: game files and the map

- **gamefiles1-24**: Compare one tank, one ship and one plane design in the in-game designer with stats/resources of `hoi4_get_production`: does a model inherit from parent or only from archetype, and does its resources block replace or merge?
- **gamefiles1-25**: In common/technologies, look for a technology named only in `sub_technologies`, and research one technology with two incoming paths to see whether one researched parent is enough.
- **gamefiles2-15**: List keys inside `sub_technologies` blocks in common/technologies/\*.txt that no path leads to, and try to research one before its parent technology is researched.
- **gamefiles2-24**: Pick a technology that two others lead to (`leads_to_tech` in common/technologies/\*.txt), research only one parent and see whether it becomes researchable; repeat for one listed under dependencies.
- **ingredients-18**: In the real map/provinces.bmp list the province ids in pixel column 0 and in the last column; if any is land, check in game whether the two edge provinces of a row are adjacent.
- **ingredients-20**: In the installed map/adjacencies.csv list rows whose third column is not exactly sea or impassable, and sea rows between two sea provinces with an empty ninth column.
- **performance-19**: On a real installation, time the first `hoi4_lookup_game_data` call and note the memory of the process after it.

### Fixed on an assumption: game files and the map

- **gamefiles1-02**: Call `hoi4_lookup_game_data` query="\*" for each generic folder (`dynamic_modifiers`, `autonomous_states`, `continuous_focus`, factions, raids, `peace_conference/`...) and check no row key is an inner block name such as modifier, rule, enable or focus.
- **gamefiles1-10**: Read `game_files.skipped` in `hoi4_get_server_status` on the unmodded game: list which shipped files are reported as "damaged and repaired" and confirm their definitions are still found.
- **gamefiles1-17**: In the real `00_defines.lua`, check whether any constant is assigned twice, uses an expression or sits in a --[[ ]] comment, and that its looked-up value matches the file.
- **gamefiles1-19**: Search the real localisation files for lines of the form KEY:0"Text" (no blank) and confirm their names now appear in lookups.
- **gamefiles2-07**: In real script, confirm that every block key around a `country_event` call that changes scope matches `SCOPE_KEY` (tags, state ids, ROOT/FROM/PREV chains, `every_/random_/all_/any_` loops, owner, controller, `capital_scope`, overlord, `faction_leader`, prefix:name).
- **gamefiles2-21**: Look up one decision and one technology whose cost is written as @constant in the real files and compare the shown number with the in-game tooltip.
- **ingredients-16**: Load the real map once: `hoi4_get_server_status` map.notes should not report border pixels in a colour that is no province, and loading should take as long as before.
- **peace-20**: Confirm the define names read by `peace_bid_factors` exist in `common/defines/00_defines.lua` of the installed version; conference evidence lists any that were replaced by defaults.

## Requirements, available actions, peace conferences and estimates

Findings: [audit/rules.md](audit/rules.md).

### Open findings: requirements, available actions, peace conferences and estimates

- **actions-17**: In a real save, find the key that names the country's focus tree (on the country or inside focus = { }), also after a tree was replaced by `load_focus_tree`, and whether completed focuses of the old tree stay.
- **actions-18**: In a save taken while a timed decision, a mission, a state-targeted and a country-targeted decision run: read `country/decision_status` and note the list names, whether target is a scalar or a block, the values of state, and what state=completed means on `active_timed_decision`.
- **ingredients-19**: In the installed common/doctrines look at the entries of rewards = { } and milestones = { }: are modifiers written directly in the entry or inside modifier = { }?
- **ingredients-21**: In a real save find an `active_targeted_decision` with state=completed and days&gt;0 and see whether the same decision key is also in that country's `decision_to_remove`.
- **ingredients-22**: In a real save of a country controlling a landmark, see whether the landmark key stands under the state's buildings, under provinces/&lt;id&gt;/buildings, or both.
- **peace-05**: In any real save, check that every major has major=yes in its country block and non-majors have no major key.
- **peace-10**: In a mid-conference save with a standing puppet demand: does the saved puppet action carry state=&lt;id&gt;, and is the loser already under `active_peace/subject`; do status codes other than 2/3/4 occur.
- **peace-13**: Compare the in-game value tooltip of three loser states (one with a naval base, one with changed resources, one damaged or with extra slots) line by line with `hoi4_get_states` value; also note whether a state's saved buildings block holds keys that are not buildings (they now raise the value note).
- **peace-14**: In a turn-3+ save where one winner demanded nothing in a turn and a rival demand stood two turns: count the bidding blocks per winner, look for a saved turn/round key, and compare the rival state's window price with the tool (x1.15 or x1.30).
- **regress2-18**: Take a `fire_only_once` decision and a repeatable one with `days_re_enable`, save later, and check whether `decision_to_re_enable` { days = 0 } stays for good on the first and ever appears on the second.
- **triggers-07**: In-game tooltip of a rule written with a bare = (`has_political_power` = 50, `num_of_controlled_states` = 1, `check_variable` = { x = 5 }): "at least" or "equals"?
- **triggers-21**: In a real text save after script filled a state array, note the key form (name^0 = ...) and the exact number stored for a known state id; confirm the x100000 / 2^30 decoding.
- **triggers-22**: After a script ran `save_global_event_target_as`, search the save root for `saved_event_target`: key name, nesting and fields of a country target and of a state target.
- **triggers-23**: `documentation/triggers_documentation` entry for `has_country_leader`: default of `ruling_only`, and whether non-ruling party leaders count without it.

### Fixed on an assumption: requirements, available actions, peace conferences and estimates

- **actions-01**: Check that a mission that is not running has no entry in `decision_status`, and whether a country that never took a decision still has an (empty) `decision_status` block.
- **actions-03**: While a state-targeted decision runs, check how `active_targeted_decision` writes its target (plain state id expected).
- **actions-06**: See whether the game still displays a running mission whose visible has turned false.
- **actions-08**: See how the game shows a decision category whose available is false (greyed with its decisions, or hidden).
- **actions-14**: With a capitulated country, confirm in game that only focuses with `available_if_capitulated` = yes can be started.
- **actions-24**: Confirm on a release / restore decision that `target_non_existing` = yes makes countries without states valid targets, and how many shipped decisions use it without a targets list.
- **gamefiles1-08**: In a real 1.19 text save made with one DLC disabled in the launcher: does root dlcs={ } list every enabled DLC by its descriptor name and omit the disabled one?
- **hygiene-06**: Run python -m `hoi4_copilot.ingredients` "&lt;game folder&gt;" on the real installation and add every UNHANDLED carrier to CARRIERS (or read it in `held_sources`).
- **ingredients-01**: In a real save look at how a country's `dynamic_modifier` entries are written: one block or several, and whether a switched-off modifier is saved with enabled=no.
- **ingredients-02**: With an unmodded save and game folder, `stability_estimate.not_counted` must not list any "(idea: not defined in the game files)" or trait entry; if it does, find which folder defines that key.
- **ingredients-10**: In a real save find a ruling character whose definition has two `country_leader` roles: how many `country_leader` blocks does `character_manager` hold for it, and is ideology the party or a sub-ideology?
- **ingredients-25**: In game, set a balance of power exactly on a boundary shared by two ranges and see which range applies (the code takes the first in file order).
- **peace-01**: In a save from turn 2+ of a conference, read `status` of an AI winner's uncontested demand from an earlier turn and of a state the player was contested on (`active_peace/history/<TAG>/bidding/actions`), and compare both window prices with `take_cost`; if the standing demand is saved as 3, swap the two filters in `Peace.bid_factor` and reword `BID_STATUS`.
- **peace-04**: For a loser state fully occupied by a winner, check that the state has controller=&lt;winner&gt; and that `hoi4_get_states` then settles `is_fully_controlled_by` with the game map present; check whether any vanilla cost modifier uses that trigger.
- **peace-08**: When a rival bids in a later turn on a state the player holds a standing demand on, see what status the player's earlier record and the rival's record get in the save, and whether the window shows the state as contested.
- **peace-09**: In a save taken after a conference ended: does `active_peace` keep winners/losers or only `done`, what shape `done` has, and does the game ever write a second `active_peace` block.
- **regress2-19**: In the kind of save described for triggers-22: what other payloads (character, province) `saved_event_target` carries; and in game, whether a country is offered itself as the target of a `target_trigger` decision.
- **triggers-01**: In a real save, confirm a state's own variables are stored as variables={ name=value name^0=value } inside the state block, as for countries.
- **triggers-02**: Occupy every province of an enemy-owned state and hover a decision or focus using `has_full_control_of_state` (or read `documentation/triggers_documentation`): is ownership required?
- **triggers-04**: What `all_owned_state` / `all_controlled_state` / `all_core_state` give in game for a country with no such state at all (the evaluator answers "no").
- **triggers-09**: Whether 1.19 still accepts an else nested inside an if block (search vanilla files for it); the evaluator reads only the sibling form and answers unknown for the nested one.
- **triggers-12**: Does a real save write flags={ } for a country with no flags, or leave the block out? If it is left out, `has_country_flag` could answer "no" there instead of unknown.

## Campaign answers

Findings: [audit/campaign.md](audit/campaign.md).

### Open findings: campaign answers

- **actions-19**: In `common/ideas/_economic.txt` and `_manpower.txt`: do `civilian_economy`, `free_trade`, `export_focus`, `limited_exports`, `volunteer_only` have `removal_cost` = -1 and no available block? If so, drop the filter in `laws_available`.
- **claims1-04**: Same files as actions-19; then compare `hoi4_get_available_actions(include="laws`") with the in-game law screen for a 1936 start.
- **claims2-24**: In countries/&lt;TAG&gt;/technology of a 1.19 text save: is there a slots child, are its children named or anonymous, which scalar is the progress, and do empty slots appear as { }?
- **ingredients-17**: In a real save of a country with casualties, read the sign of `heroes_dying_war_support_penalty` (and the bombing / convoy keys) and compare with the war support tooltip.
- **intel1-05**: In the root of a real 1.19 text save: is threat a block with one scalar or with nested entries, is there a root `world_tension` key, and in which unit against the top-bar percentage?
- **intel1-15**: In common/modifiers find `gain_focus`: `political_power_gain` or `political_power_cost`; then compare `daily_estimate` with the in-game Political Power tooltip for a country with a running focus and a known percentage modifier.
- **intel1-16**: In a real 1.19 text save, does states/&lt;id&gt; of a fully occupied state hold controller="TAG"? Then compare `logistics.manpower_free` with the top bar.
- **intel1-17**: From the modifier documentation in the game folder: which cost-factor keys apply to `high_command`, theorist and the chiefs? Compare one in-game advisor price.
- **intel1-18**: In game, hire a general who has a chief and a high-command role into one post: is the other post still offered for that person?
- **intel1-20**: In a real save compare type and postfix of `order_instance` records for an army with only a front line and one with an offensive arrow: which one is the order kind?
- **intel2-19**: In a save with a running special project compare `program_status/project_pool/project/<key>/progress/prototype_state/project_progress` with the percentage on the facility card: 0-1, 0-100 or points.
- **intel2-20**: List the definition= values of ships in a save with super-heavy battleships or modded hulls and compare with the type of each ship sub-unit in common/units (`capital_ship` / `screen_ship`).
- **intel2-21**: In a save where exactly one country has military access to another, read `active_relations/<other>/military_access`: which of first and second is the country that received access?
- **intel2-22**: In game, hold one required province of a strait while an unrelated neutral holds the other, then read the strait tooltip and try to move a fleet through: friend, neutral or contested?
- **intel2-23**: In a save taken after faction leadership changed, check whether the faction block has a leader key and whether members still starts with the current leader.
- **intel3-22**: On a real save with a reinforcing air wing (e.g. 63/100 in game) compare `strategic_air/<TAG>/air_wing_pool/air_wings/count` with the sum of the wing's equipment amounts; if count is the ordered size, total the amounts instead.
- **intel3-23**: In a real save look at: doctrine `cost_reduction` (flat, nested or repeated); occupation `state_garrison_data`; a track's rewards and mastery after the 2nd reward; `unit_modifiers` type=rewards ids; production line resources/need with and without a deficit; the country buildings block.
- **intel4-12**: In a save with an agency: `intelligence_agency/upgrades` (key=level or list), upgrade + `upgrade_progress` keys and unit, where cryptology sits and its amount/decryption keys, `intel_network` strength keys, popularity scale; in the game: NIntel define names.
- **intel4-21**: `country/characters/character_status` of officers selectable in game: is `unit_leader=yes` always written, and is the key absent or =no for the others?
- **intel4-24**: `diplomacy/active_relations/<other>/war_relation` in both countries of one war pair: present once or twice, and with which first/second.
- **intel5-04**: Same save as invariants-22: if occupied states carry states/&lt;id&gt;/controller, `province_controllers`() should fall back province controller -&gt; state controller -&gt; owner; if not, the state-level readers need the province records.
- **intel5-19**: Is a held wargoal written under the actor only or also under the recipient (compare id and `wargoaldata_actor` in both blocks), and does any diplomacy/wargoals record keep an expire date earlier than the save date?
- **intel5-25**: Compare the building-slot total of a state with extra shared slots and a slot technology against the in-game tooltip: are the extra slots multiplied by the factor, and do state modifiers (`local_building_slots`, `local_building_slots_factor`) change the total?
- **intel6-23**: In a real text save, look at provinces={ &lt;id&gt;={ ... } }: is `victory_points` written for every province that has victory points, only for changed ones, or not at all? If not for all, read them from history/states.
- **intel6-24**: In a real save, find an `order_instance` with `virtual_creator` under `theatres/orders_group`: is the value a scalar or an { id=... type=... } block, and do such orders also carry `virtual_order=yes`?
- **invariants-22**: In a real 1.19 text save with one wholly occupied and one split state: does states/&lt;id&gt; carry controller=, do its provinces/&lt;id&gt; carry controller=, and is a province controller written where it differs from the state owner or from the state controller? Then derive control in one place.
- **regress3-20**: Same as intel1-05; keep only the layouts seen and fix the unit of each.

### Fixed on an assumption: campaign answers

- **intel3-07**: For one trade deal compare the seller's "from trade" civilian factories in game with the deal's `required_cic` and `lended_cic` in the save, and check that export deal records always carry `required_cic`.
- **intel3-09**: Hover the construction panel of a country with offsite and non-core factories: confirm Owned = core + counted non-core and From occupation = offsite.
- **intel3-14**: Check whether a real save always keeps the doctrine tracks in the grand doctrine's order; if a save ever differs, confirm the row marked `track_mismatch` shows the subdoctrine under the right track.
- **intel4-01**: Keys under `root/strategic_operatives/strategic_operative` against the position of the tag in root/countries (0- or 1-based), and the index base of country/intel.
- **intel4-02**: Operative state values (captured, ...) and how an operative on a running operation is saved; that FROM in common/operations rules is the target country.
- **intel4-03**: That the agency works on one upgrade at a time, the key of the running upgrade (upgrade or `current_upgrade`), and whether `is_created` is written as no or left out before the agency exists.
- **intel4-14**: One character block of a ruling leader in `character_manager`: `country_leaders={` `country_leader={` } } or a bare `country_leader={` } block.
- **intel4-16**: A civil-war save: that the dynamic tag keeps `original_tag` in its country block and the game names it `<ORIGINAL>_<ideology>`.
- **intel4-20**: country/operations/finished of a country that completed operations: the shape of the entries (TAG count pairs or something else).
- **intel5-06**: Does a real save store railways as `provinces/<id>/buildings/rail_way` with a level per province? If railways are saved elsewhere, every built hub now reads `rail_in_province` false.
- **intel5-10**: For a country with origin records below efficiency 1: does the sum of amount x efficiency over its own origin records equal resources/produced, or does the sum of the raw amounts? (`amount_before_efficiency` shows the raw figure.)
- **intel5-13**: When a country joins a running war (guarantee, call to arms), what `first_was_instigator` does its new `war_relation` get? This decides how often `roles_known` is false in large wars.
- **intel5-22**: On a line short of a resource: is the saved amount the full requirement and the saved need the missing part, as `hoi4_get_production` and now `hoi4_get_resources` read them?
- **skill-05**: In the construction panel of a country with offsite factories and counted non-core factories, hover Owned and From occupation and note which line holds which part; adjust `tooltip_lines` and the field note if it differs.

## Routing, countries, save selection and status

Findings: [audit/service.md](audit/service.md).

### Open findings: routing, countries, save selection and status

- **security-25**: Read the tails of a real game.log, system.log and error.log and see whether they hold home-folder paths, the OS account name or online player names before deciding to filter what `hoi4_read_logs` sends.
- **service-24**: Time a cold `hoi4_get_server_status` and the doctor command on a real installation (with and without mods) and confirm other tools answer meanwhile.

### Fixed on an assumption: routing, countries, save selection and status

- **ingredients-14**: Time an ordinary save-tool call on a real installation: each call now stats the game, localisation and map source files to notice changes.

## What the assistant sees: tools, arguments, size limit and protocol

Findings: [audit/interface.md](audit/interface.md).

### Fixed on an assumption: what the assistant sees: tools, arguments, size limit and protocol

- **claims1-01**: Call `hoi4_get_army_theatres` on a late-game save with 60+ armies: the answer must fit 36,000 characters, keep every theatre and count the cut armies in `data.lists_cut`.
- **claims2-04**: Open a real text save and look at its first lines: are player, date and `game_unique_id` plain key=value lines within the first 4096 bytes and outside any block? If `game_unique_id` comes later, `hoi4_list_saves` rows will lack `campaign_id` (they still carry date and player).
- **intel6-02**: Call `hoi4_get_army_theatres` on a late-game major: how many armies per theatre and characters per army row does it have, and does the default call fit the 36,000 budget or get cut to 11 or 5 armies per theatre? That tells whether default limit 22 is right.
- **performance-06**: With `HOI4_MAX_RESPONSE_CHARS=4000` call `hoi4_get_campaign_briefing` on a real mid-game save and confirm it answers (explanations and some rows left out, all named).
- **surface-07**: With `HOI4_MAX_RESPONSE_CHARS=4000` read the units block of a real save with `hoi4_inspect_country_section` and follow `next_offset` to the end: every page must be answered.

## The advisor skill

Findings: [audit/skill.md](audit/skill.md).

### Open findings: the advisor skill

- **skill-12**: In 1.19 take a technology with two incoming path links from different technologies, research one parent only and see whether it can be researched; then split `prerequisite_techs` into any-of and all-of.
- **skill-13**: In `common/peace_conference/cost_modifiers` of 1.19, read the category names and multipliers for states the taker controls and for cores of an ally, and compare them with `by_category` in `hoi4_get_states`.
- **skill-25**: Check whether the game menu can be opened and a save made while the peace conference window is open, and whether any quick-save key exists; then name the exact step in peace-conference.md.

### Fixed on an assumption: the advisor skill

- **skill-08**: In a save with a wargoal justification running, look for `diplomacy/timed_wargoal` in the country block and its fields; if the record has another name, fix the reader and the skill sentence.
- **skill-11**: Leave peace score unspent, press Confirm and Exit, and look for any later use of that score; then either drop the entry in Known issues or keep the wording "as far as is known".
- **skill-22**: For one subject compare `points_in_level` / `points_needed_for_next` with the "x/1000 points until ..." line of the in-game autonomy tooltip.

## Documents and tests

Findings: [audit/docs.md](audit/docs.md).

### Open findings: documents and tests

- **performance-20**: On one real late-game text save, note: the file size; the length of the `hoi4_get_army_theatres` answer and the number of armies of a major; whether the text holds a character above U+00FF (which doubles the memory of the decoded text); how many equipment designs carry modules; how many state-targeted decisions a country is shown; and the time of the first call and of `hoi4_get_campaign_history` on an ordinary PC.
