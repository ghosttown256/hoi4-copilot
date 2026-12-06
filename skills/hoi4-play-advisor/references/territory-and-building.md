# Territory and building

Back to the [skill](../SKILL.md). Rules that these answers rely on are looked up as
described in [game rules](game-rules.md).

## Which states to core

Call `hoi4_get_country_details(fields=["territory"])`.

- `core_decisions` are the decisions in the save that core the player's own non-core states.
  Each requirement is checked against the save (`met` / `ready`: yes, no or
  unknown), with the cost and `max_now` (how many can be afforded in a row right now).
- Prioritise among the `ready` states by manpower, factories and resistance, which
  are listed per state in `non_core_owned`.
- A state without `core_via` has no known core decision. Say so; do not invent a
  path.
- Occupied states (`owner` is not the player) can typically not be cored before
  peace.

## Owned, annexed or only occupied

`hoi4_get_country_details(fields=["occupation"])` lists each occupied state with
name, factories (`mil` / `civ` / `dock`), infrastructure, category, manpower,
resistance and compliance.

- `owner` is shown only when it differs from the occupied country. `owner` = the player
  means annexed: it can typically be integrated or cored through decisions. No
  `owner` means the state still belongs to the opponent and is only occupied. Say
  this before recommending to core.
- Factory numbers are buildings in the state, not actual production from it,
  which depends on compliance. Weigh them with resistance, compliance and manpower.
- State names come from the game installation. If they are missing, the game was
  not found: `hoi4_get_server_status` says so.

## Where the player can build

Call `hoi4_get_states(free_slots=true)`: the states held by the player that have free
building slots (`total` / `used` / `queued` / `free`), marked `core`,
`owned non-core` or `occupied`. `build_costs` gives the base construction cost
per building and `infrastructure_speed`: each infrastructure level adds +20 %
construction speed (×1.6 at 3, ×2.0 at 5) to the buildings it lists. Each state row
has `construction_speed`. Use it to weigh "infrastructure first or factories":
days ≈ cost ÷ (factory output × construction_speed × other bonuses); the other
bonuses (laws, ideas, technologies) are not summed, so give relative comparisons
between states, not exact days.

- `occupied` = owned by another country and held by the player. It is not annexed.
- In occupied states, the player can build ONLY what the game marks `allied_build`
  (`occupied_buildable` / `build_rule.buildable_here`: Infrastructure, Supply Hub,
  Air Base, Naval Base, Radar Station). `factories_allowed: false` means no civilian
  or military factories, dockyards or other slot buildings there, so the free slots
  of such a state are not room for factories.
- Suggest factories in owned states (core or owned non-core) and infrastructure or
  supply in occupied ones. Owned non-core states (for example annexed ones) can
  build everything.
- What infrastructure gives in an occupied state depends on compliance. Look it up
  (`kind="compliance_modifier"` or `kind="occupation_law"`) instead of guessing.
- Building slots for one state: `building_slots` in `hoi4_get_states(query="...")`.
- Requested factories or dockyards above the active ones are a deliberate setup,
  so new factories are assigned automatically. Never present it as a problem or
  something to check. The briefing mentions it only as `info` at an extreme gap.

## Who owns or holds a state or port

Call `hoi4_get_states(query="X, Y")`.

- `owner` is whom the state belongs to; `controller` is who holds it now
  (`province_control` when the state is split between holders).
- `naval_base` is the port level; 0 means no port.
- `hoi4_get_states(controlled_by="country")` lists the foreign states a country
  holds, grouped by owner.
- Land the player's troops conquer can end up under an ally's control. Say what the save
  shows and do not assume ownership.
- A query answers at most 12 terms; `not_processed` and `more_matches` say what
  was left out.

## Resources

Call `hoi4_get_resources(resource="steel")` (omit `resource` for all).

- Per resource: produced, export quota from the trade law and the amount actually
  exported, imports, use by production lines, other use, `net` (negative = deficit),
  contributions from subjects, and the top producing states with infrastructure and
  free slots.
- The save does not record exports per buyer. Say so instead of guessing.
- A top state with `factories_allowed: false` is occupied: infrastructure can raise
  extraction there, a slot building cannot be built.
- Use this for "where does my steel deficit come from" and for where to place
  resource buildings; check the building's own rule with `hoi4_lookup_game_data`.
