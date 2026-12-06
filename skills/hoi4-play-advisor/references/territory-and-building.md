# Territory and building

Back to the [skill](../SKILL.md). Rules that these answers rely on are looked up as described in
[game rules](game-rules.md).

Contents: which states to core, owned or only occupied, where the player can build, who owns or
holds a state or port, resources and trade, factories.

## Which states to core

Call `hoi4_get_country_details(fields=["territory"])`.

- `core_decisions` are the coring decisions from the installed game files that target the
  player's own non-core states. Each requirement is checked against the save (`met` / `ready`:
  yes, no or unknown), with the cost and `max_now` (how many can be afforded in a row right now).
- Prioritise among the `ready` states by manpower, factories and resistance, which are listed per
  state in `non_core_owned`.
- A state without `core_via` has no coring decision in that list. That list only knows decisions
  that name their target states. Before you say no core path is known, check
  `hoi4_get_available_actions(include="decisions")` for a decision that targets the state, and
  `hoi4_lookup_game_data(query="add_core_of", match="text")` for decisions that add a core. Only
  then say so; do not invent a path.
- Occupied states (`owner` is not the player) can typically not be cored before peace. A player
  can core a state only when they own it.

## Owned, annexed or only occupied

`hoi4_get_country_details(fields=["occupation"])` lists each occupied state with name, factories
(`mil` / `civ` / `dock`), infrastructure, category, manpower, resistance and compliance.

- `owner` is shown only when it differs from the occupied country. `owner` = the player means
  annexed: it can typically be integrated or cored through decisions. No `owner` means the state
  still belongs to the opponent and is only occupied. Say this before recommending to core.
- Factory numbers are buildings in the state, not actual output from it, which depends on
  compliance. Weigh them with resistance, compliance and manpower.
- State names come from the game installation. If they are missing, the game was not found:
  `hoi4_get_server_status` says so.

## Where the player can build

Call `hoi4_get_states(free_slots=true)`: the states held by the player that have free building
slots (`total` / `used` / `queued` / `free`), marked `core`, `owned non-core` or `occupied`.
`states_cut` appears when not all of them are shown: raise `limit`.

- `occupied` = owned by another country and held by the player. It is not annexed.
- In an occupied state the player can build only what `occupied_buildable` /
  `build_rule.buildable_here` lists: the buildings the game files mark `allied_build` (typically
  infrastructure, supply hubs, air and naval bases and radar). `factories_allowed: false` means no
  civilian or military factories, dockyards or other slot buildings there, so the free slots of
  such a state are not room for factories.
- Suggest factories in owned states (core or owned non-core) and infrastructure or supply in
  occupied ones. Owned non-core states (for example annexed ones) can build everything.
- `build_costs` gives the base construction cost per building and `infrastructure_speed`: how
  much each infrastructure level adds to the construction speed of the buildings it lists. Each
  state row has its `construction_speed`.
- "Infrastructure first or factories": days ≈ cost ÷ (factory output × `construction_speed` ×
  other bonuses). The other bonuses (laws, ideas, technologies) are not summed, so give relative
  comparisons between states, not exact days.
- What infrastructure gives in an occupied state depends on compliance. Look it up
  (`kind="compliance_modifier"` or `kind="occupation_law"`) instead of guessing.
- Building slots for one state: `building_slots` in `hoi4_get_states(query="...")`.

## Who owns or holds a state or port

Call `hoi4_get_states(query="X, Y")`.

- `owner` is whom the state belongs to; `controller` is who holds it now (`province_control` when
  the state is split between holders). Map colours in a screenshot show the controller.
- `naval_base` is the port level; 0 means no port. Coastal port states also carry `cores`,
  `naval_supply_hub` and `naval_headquarters`.
- `hoi4_get_states(controlled_by="country")` lists the foreign states a country holds, grouped by
  owner.
- Land the player's troops conquer can end up under an ally's control. Say what the save shows
  and do not assume ownership.
- A query answers at most 12 terms; `not_processed` and `more_matches` say what was left out.
- During a peace conference a state row has `peace_conference` with its prices (see
  [peace conference](peace-conference.md)).

## Resources and trade

Call `hoi4_get_resources(resource="steel")` (omit `resource` for all).

- Per resource: produced, export quota from the trade law and the amount actually exported,
  imports, use by production lines, other use, `net` (negative = deficit), contributions from
  subjects, and the top producing states with infrastructure and free slots.
- Trade partners: `imported_from` and `exported_to` list the saved trade deals per resource, each
  with the other country (`tag`, `name`), the units delivered (`amount`) and the civilian
  factories the buyer pays (`factories`). `convoy_efficiency` appears when convoys are being lost.
  Only the 8 largest deals are listed: `imported_from_count` / `exported_to_count` give the full
  number. `trade_deals.import_factories` is the "Trade imports" line of the construction panel. For
  a resource without these lists, say that no trade deal was found in the save, not that the
  player trades with nobody.
- A top state with `factories_allowed: false` is occupied: infrastructure can raise extraction
  there, a slot building cannot be built.
- Use this for "where does my steel deficit come from" and for where to place resource buildings;
  check the building's own rule with `hoi4_lookup_game_data`.

## Factories

- "How many factories do I have": `hoi4_get_production(include=["factory_summary"])`.
  `factories_owned.panel_owned` is Owned as the game counts it; `construction_panel.estimate` says
  how many are free for construction (see [reading results](reading-results.md)).
- Factory counts in a state are buildings, not the actual output from it. Weigh them with
  compliance and resistance.
- Requested factories or dockyards above the active ones are a deliberate setup, so new factories
  are assigned automatically. Never present it as a problem or something to check. The briefing
  mentions it only as `info` at an extreme gap.
