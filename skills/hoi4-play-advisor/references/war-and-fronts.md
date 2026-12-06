# War and fronts

Back to the [skill](../SKILL.md). Fleets, air and subjects are in
[navy, air and subjects](navy-air-subjects.md); rules are looked up as in
[game rules](game-rules.md).

Contents: countries by name, war status and who is in the war, wargoals, can the player attack
X, armies and fronts, pockets, supply, the save before a picture.

## Countries by name

The player often uses the names from the game ("German Reich", "Free France"), not tags. Names
depend on ideology and cosmetic tag; the tools return `name` beside `tag`. Every country argument
accepts a tag, an in-game name with typos, or an everyday name. Look first for the name in
results you already have (for example `name` in subjects). Use
`hoi4_list_countries(query="...")` only when a name is still ambiguous: it returns the closest
names with a `match` score. Ask the player for the tag only when that gives no clear hit either.

## War status and who is in the war

`hoi4_get_wars` in one call: sides, factions, capitulated and exiled members, divisions, losses
per enemy and one overall kill ratio. Do not rebuild wars from diplomacy.

- Losses: each row of `player_summary.enemies` has `enemy_losses` and `player_losses`.
  `player_summary.kill_ratio` is the total over all enemies. Quote a ratio for one enemy only from
  that enemy's own row: its `kill_ratio` when the row has one, otherwise its two loss numbers.
- Side totals: use `player_war` (the player's faction and subjects against everyone at war with
  them), which matches the in-game War Summary. The `attackers` / `defenders` totals come from
  the whole war graph and can include parallel wars (China against Japan). Do not quote them as
  the player's war losses.
- Casualties can still read `0` while the war's first `land_combat` battles are running.
- A subject or faction member is not automatically in the player's war.
  `player_summary.allies_not_in_war` lists those with no saved war against the player's enemies
  (`in_war`: no or partial, `relation`, `fielded_divisions`). `hoi4_get_subjects` shows
  `war.in_overlord_war` per subject. Check this before talking about fronts or attacks through
  their territory.
- "Should I call X in?": say they are outside the war, and weigh what they add (divisions,
  factories, position) against their territory becoming a target. The save does not show whether a
  call to arms is possible right now: ask the player to check the diplomacy screen.
- Leaving a faction: joining a faction war locks the country in that faction until the war ends
  in a peace conference. Leaving must happen while at peace. Never advise joining an ally's war
  with a plan to leave the faction or switch sides mid-war.

## Wargoals

- `wargoals_pending_against_your_side` and `your_side_wargoals_pending` are wargoals that are not
  yet a war. A pending wargoal with `expire` runs out: say the date and `days_left`.
- A country's own wargoals are in `hoi4_get_country_details(tag=..., fields=["diplomacy"])` under
  `wargoals`.
- A justification still in progress: the same section returns `active_justifications` (target,
  type, days) when the save holds such a record. The record name the server reads has not been
  confirmed on a real save, so when the list is absent say that the save shows no justification
  record, not that none is running, and ask the player to check the diplomacy screen.

## Can the player attack X

`hoi4_get_borders(target="X")` uses the game map and the saved province control.

- Read `summary` first. Then `direct_border` and the player's own bordering states.
  `direct.own_state_supply` and `direct.target_state_supply` show supply hubs, ports, railway level
  and `nearest_hub` (in land steps when a border state has no hub of its own) on both sides.
- `through_allies` lists each subject or faction member bordering the target with
  `at_war_with_target` and `player_divisions_there`; `through_allies_count` is the full number.
- Troops cannot attack from an ally with `at_war_with_target: no` until that ally is called in.
  That rule is in `note` as a general engine rule, not read from the game files, so ask the
  player to confirm in game when the answer depends on it.
- `direct_border: no` with `impassable_border` means the countries meet only in impassable
  terrain (desert, jungle) where troops may not enter. Say so and point to the real routes in
  `through_allies` or the sea route.
- Without `target`: all neighbours, and allies outside the war that border the player's enemies.
  Control is per province, shown with state names. Sea routes and naval invasions are not covered.

## Armies and fronts

`hoi4_get_army_theatres`: theatres, army groups, armies, commanders, orders, enemies faced. A
theatre that shows `armies_total` above `armies_shown` lists only its largest armies.

- Commanders: each army and army group carries `commander` (omitted when unassigned).
  `hoi4_get_country_details(fields=["army"])` lists the full `commanders` roster
  (`field_marshals`, `generals`, `assigned_to`; `assigned: false` in `in_save` or the roster means
  the officer is in the pool and leads no army). Never guess active army commanders from portrait
  thumbnails in a screenshot.
- Where an army stands is `located_in`. `orders[].target_region` is the order's TARGET, not the
  army's position. Never place an army from its order.
- `power_ratio` is the save's planning figure, not an observed battle. Check `execution_mode`
  (`Careful`, `Balanced`, `Aggressive`) and `combat` (`battles`, `divisions_attacking`,
  `divisions_defending`, `states`, `max_duration_hours`, from ongoing `land_combat` blocks).
- `training` is `true` only when the army is exercising. Never say an army is on Exercise without
  `training: true`.
- A field marshal's army group can hold the order itself. Armies under it then show
  `orders_from_army_group`, and `army_groups` lists the group's orders, facing and power. An army
  without its own `orders` is not idle when it has `orders_from_army_group`.
- `condition` (supply %, low or out-of-supply divisions, organisation, dig-in), `facing` and
  `enemy_fronts` tell which enemies each army faces.
- Naval invasion orders whose sea route crosses a closed strait or canal carry
  `blocked_by_straits` and `strait_warning`.

## Pockets and encirclement

`encirclement` on an army and top-level `enemy_pockets` are indicators from the map and province
control: pockets of the player's troops, or of enemy divisions touching the player's fronts
(including small closed `capital_pocket` rings).

- `enemy_pockets` rows have `enemy_divisions`, `by_country`, `capitals_in_pocket` and
  `port_in_pocket`. A local capital or sea supply may keep a pocket alive until it is taken.
- For the enemy's side call `hoi4_get_army_theatres(tag=<enemy>)`: per-army `encirclement`,
  `condition.all_out_of_supply` and `out_of_supply_divisions`. Compare two saves to see whether a
  pocketed army still exists. Do this before asking for a picture.
- Saved supply lags a new pocket. Do not tell the player to stop an attack on a pocket without
  checking it.

## Supply

"Why does my army lack supply" and "railways or supply hubs, where": `hoi4_get_logistics`.

- Per army (lowest supply first): the nearest hub and port in land-province steps,
  `divisions_over_4_steps`, `rail_link` (is the hub connected by rail to a port or the capital),
  and railways in the area. `armies_truncated` with `armies_total` means more armies exist.
- `states="A, B"` adds rail level, hubs and ports per state.
- The game's own supply calculation is not saved: use the numbers as indicators and say so.
- `condition.avg_supply_gain` is the saved daily supply per division. When an army with a
  connected, nearby hub still lacks supply, say the cause is not in the save (throughput, the
  hub's load from other armies, motorisation) and point to the supply map in game.

## Use the save before asking for a picture

The save holds more than a map screenshot suggests: supply, organisation and dig-in per army, the
enemies each army faces, air balance per region, state names with factories, resistance and
compliance, and who borders whom. What it cannot show is listed in the skill under "What the save
cannot show".
