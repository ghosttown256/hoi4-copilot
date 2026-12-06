# War and fronts

Back to the [skill](../SKILL.md). For rules (straits, doctrines) see
[game rules](game-rules.md).

## Countries by name

The player often uses the names from the game ("German Reich", "Free France"), not
tags. Names depend on ideology and cosmetic tag; the tools return `name` beside
`tag`. Every country argument (`tag`, `tags`, `overlord_tag`, `target`,
`controlled_by`, `subject`) accepts a tag, an in-game name with typos, or an
everyday name ("Britain", "United Kingdom"); a non-exact match is reported in
`notes`. Look first for the name in results you already have (for example `name`
in subjects). Use `hoi4_list_countries(query="...")` only when a name is still
ambiguous; it returns the closest names with a `match` score. Ask the player for the tag
only when that gives no clear hit either.

## War status and who is in the war

`hoi4_get_wars` in one call: sides, factions, capitulated and exiled members,
divisions, casualties and kill ratio per enemy. Do not rebuild wars from diplomacy.

- Side totals: use `player_war` (your faction and subjects against everyone at
  war with them), which matches the in-game War Summary. The `attackers` /
  `defenders` totals come from the whole war graph and can include parallel wars
  (China against Japan); do not quote them as the player's war losses.

- A subject or faction member is not automatically in the player's war.
  `player_summary.allies_not_in_war` lists those with no saved war against the player's
  enemies (`in_war`: no or partial, `relation`, `fielded_divisions`).
  `hoi4_get_subjects` shows `war.in_overlord_war` per subject. Check this before
  talking about fronts or attacks through their territory.
- "Should I call X in?": say they are outside the war, and weigh what they add
  (divisions, factories, position) against their territory becoming a target. The
  save does not show whether a call to arms is possible right now; ask the player to check
  the diplomacy screen.
- Leaving a faction: joining a faction war locks the country in that faction until
  peace. If a player plans to leave their faction, they must leave while at peace — never
  advise joining a faction war and leaving the faction later.
- Wargoals: `wargoals_pending_against_your_side` and `your_side_wargoals_pending`
  are wargoals that are not yet a war; `expire` and `days_left` say when one runs out. A country's own wargoals are in
  `hoi4_get_country_details(tag=..., fields=["diplomacy"])` under `wargoals`.
  Wargoal justifications still in progress are not parsed from saves; say so.

## Can the player attack X

`hoi4_get_borders(target="X")` uses the game map and the saved province control.

- Read `summary` first. `direct_border` and the player's own bordering states;
  `direct.own_state_supply` and `direct.target_state_supply` show supply hubs,
  ports, railway level and `nearest_hub` (in land steps when a border state has
  no hub of its own) on both sides of the border. `through_allies` lists each
  subject or faction member bordering the target with `at_war_with_target`, and
  `player_divisions_there`.
- Troops cannot attack from an ally with `at_war_with_target: no` until that ally is called
  in. That rule is in `note` as a general engine rule, not read from the game
  files, so ask the player to confirm in game when the answer depends on it.
- `direct_border: no` with `impassable_border` means the countries meet only in
  impassable terrain (desert, jungle) where troops may not enter. Say so and point
  to the real routes in `through_allies` or the sea route.
- Without `target`: all neighbours, and allies outside the war that border the player's
  enemies. Control is per province, shown with state names. Sea routes and naval
  invasions are not covered.

## Armies, fronts and supply

`hoi4_get_army_theatres`: theatres, army groups, armies, commanders, orders, enemies faced.

- Commanders: each army and army group carries `commander` (omitted when
  unassigned), and `hoi4_get_country_details(fields=["army"])` lists the full
  `commanders` roster (`assigned_to` vs `assigned: false`). Never infer active
  army leaders from portrait thumbnails in a screenshot.

- Where an army stands is `located_in`. `orders[].target_region` is the order's
  TARGET, not the army's position. Never place an army from its order.
- `power_ratio` is the save's planning figure, not an observed battle. Check
  `execution_mode` (`Careful`, `Balanced`, `Aggressive`), `training` (`true`
  when exercising) and `combat` (`battles`, `divisions_attacking`,
  `divisions_defending`, `states`, `max_duration_hours` from ongoing
  `land_combat` blocks; `hoi4_get_wars` casualties can still read `0` until the
  first battles end).
- A field marshal's army group can hold the order itself. Armies under it then
  show `orders_from_army_group`, and `army_groups` lists the group's orders,
  facing and power. An army without its own `orders` is not idle when it has
  `orders_from_army_group`.
- Pockets and encircled enemies: check top-level `enemy_pockets` directly on the
  `hoi4_get_army_theatres` call (lists closed pockets touching the player's fronts with
  `enemy_divisions`, `by_country`, `capitals_in_pocket`, `port_in_pocket`), and
  call `hoi4_get_army_theatres(tag=<enemy>)` for per-army `encirclement` and
  `condition.all_out_of_supply` / `out_of_supply_divisions`; compare two saves to
  see whether a pocketed army still exists. Do this before asking for a picture.
- `condition` (supply %, low or out-of-supply divisions, organisation, dig-in),
  `facing` and `enemy_fronts` tell which enemies each army faces.
- "Why does my army lack supply" and "railways or supply hubs, where":
  `hoi4_get_logistics`: per army (lowest supply first) the nearest hub and port in
  land-province steps, `divisions_over_4_steps`, `rail_link` (is the hub connected
  by rail to a port or the capital), and railways in the area. `states="A, B"`
  adds rail level, hubs and ports per state. The game's own supply calculation is
  not saved: use the numbers as indicators and say so. `condition.avg_supply_gain`
  is the saved daily supply per division; when an army with a connected, nearby hub
  still lacks supply, say the cause is not in the save (throughput, the hub's load
  from other armies, motorisation) and point to the supply map in game.

## Navy, sea control and straits

- `hoi4_get_navy(tag=...)`: `location` is "port: <state>" or "sea: <region>",
  `ships_by_region`, and `mission` (hold, patrol, strike_force, convoy_raiding ...
  read from the game's defines). Use it for "where is their fleet".
  `engagement_rule` is the game's name for the setting; `automatic_split_off` and
  `detached_activity` (repairing, refitting, reinforcing) explain a "- (Detached)"
  task force. `repair_priority_code` is a raw number: do not name it.
  `carriers` and `carrier_summary`: hangar space and planes aboard per carrier;
  wings with 0 planes on a deck are an empty carrier. `hoi4_get_air_force` names
  each wing's `base` (carrier or state).
- `hoi4_get_sea_control(region="X")`: per country `control_ratio_pct` (the "control
  ratio" in the game's tooltip), dominance points, `side` (own, allied, enemy,
  neutral), the air balance in the same region, and `straits` / top-level
  `closed_straits` when an adjacency-rule strait or canal is closed to navy or
  trade. Without `region`: the regions where the player, allies or enemies have dominance.
  Red areas on the map do not mean war; check `side`.
- Naval invasions and closed straits: `hoi4_get_army_theatres` flags naval invasion
  orders whose sea route crosses a closed strait/canal (`blocked_by_straits`,
  `strait_warning`); `hoi4_get_borders(target="X")` surfaces `relevant_straits`
  and closes any naval passage warning in `summary`.
- "Why can X sail through Gibraltar / Suez / the Bosporus":
  `hoi4_lookup_game_data(query="gibraltar", kind="adjacency_rule")`: who may pass
  (friend, neutral, contested, enemy; army, navy, submarine, trade),
  `controlled_now` for the provinces that control the strait, and
  `status_for_player` evaluated from the save. Neutrals may typically pass,
  enemies may not (submarines are often an exception).

## Air and subjects

- `hoi4_get_air_force` → `region_balance`: own, allied and enemy effective air
  superiority summed per strategic region. The game's own air superiority
  percentage is not in the save.
- `hoi4_get_subjects` gives short rows (states, divisions, factories,
  neighbours). Ask for one subject in full with `subject="name"` only when the
  question needs its politics, focus or army.
- Autonomy: each subject row has `autonomy` from the subject's own record:
  `current_name`, `next_name`, `progress`, `path`, and the `min_freedom_level` of
  the current and next level from the game files. The exact threshold is an
  engine calculation; say how far along it is, not a date.

## Use the save before asking for pictures

The save holds more than a map screenshot suggests: supply, organisation and
dig-in per army, the enemies each army faces, air balance per region, state names
with factories, resistance and compliance, and who borders whom. What it cannot
show is the front line province by province, the game's own air superiority
percentage and the live state. Only for those is a picture useful.
