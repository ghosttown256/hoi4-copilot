# Navy, air and subjects

Back to the [skill](../SKILL.md). Land war is in [war and fronts](war-and-fronts.md); strait
rules are looked up as in [game rules](game-rules.md).

## Fleets and task forces

`hoi4_get_navy(tag=...)` works for any country. Use it for "where is their fleet".

- `location` is "port: <state>" or "sea: <region>". `ships_by_region` counts ships per sea region.
- `mission` is hold, patrol, strike_force, convoy_raiding and so on, read from the game's defines.
- `engagement_rule` is the game's name for the setting ("Engage At Medium Risk").
- `automatic_split_off` and `detached_activity` (repairing, refitting, reinforcing) explain a
  "- (Detached)" task force.
- `repair_priority_code` is a raw number: do not name it.

## Carriers

- `carrier_summary` and each task force's `carriers` show hangar space and planes aboard per
  carrier.
- `empty: true` is a deck without planes. Wings with 0 planes on a deck are an empty carrier.
- `air_group_in_save: false` means unknown, not empty.
- `hoi4_get_air_force` names each wing's `base`: a carrier or a state with an airfield.

## Sea control

`hoi4_get_sea_control(region="X")` gives per country `control_ratio_pct` (the "control ratio" in
the game's tooltip), dominance points and `side` (own, allied, enemy, neutral), plus the air
balance in the same region.

- Without `region`: the regions where the player, allies or enemies have dominance. When `total`
  is larger than the regions listed, raise `limit` or name the region.
- `straits` and top-level `closed_straits` appear when an adjacency-rule strait or canal is closed
  to navy or trade.
- Red areas on the map do not mean war: check `side`.
- Naval superiority cannot be derived safely from one raw value. Say what the save shows.

## Straits and canals

- "Why can X sail through Gibraltar / Suez / the Bosporus":
  `hoi4_lookup_game_data(query="gibraltar", kind="adjacency_rule")` gives who may pass (friend,
  neutral, contested, enemy; army, navy, submarine, trade), `controlled_now` for the provinces
  that control the strait, and `status_for_player` evaluated from the save. Neutrals may typically
  pass, enemies may not (submarines are often an exception).
- `hoi4_get_borders(target="X")` returns `relevant_straits` and adds a warning line to `summary`
  for each strait or canal that is closed to the player's navy.
- `hoi4_get_army_theatres` flags naval invasion orders whose sea route crosses a closed strait or
  canal (`blocked_by_straits`, `strait_warning`).

## Air

- `hoi4_get_air_force` → `region_balance`: own, allied and enemy effective air superiority summed
  per strategic region.
- The game's own air superiority percentage is not in the save.

## Subjects and autonomy

- `hoi4_get_subjects` gives short rows (states, divisions, factories, neighbours) and
  `war.in_overlord_war` per subject (yes, partial or no). A subject is not automatically in the
  player's war.
- Ask for one subject in full with `subject="name"` only when the question needs its politics,
  focus or army.
- Autonomy: each subject row has `autonomy` from the subject's own record. `current_name` and
  `next_name` are the levels, `path` the ladder, and `progress` the saved autonomy score.
- Give the exact points: `points_in_level` of `points_needed_for_next` is the "x/1000 points
  until ..." line of the in-game tooltip, and `points_to_next` is what is still missing.
  `current_min_freedom_level` and `next_min_freedom_level` are the thresholds of the two levels
  from the game files.
- `within_change_window_of_next` and `within_change_window_of_previous` say whether the level can
  be changed by diplomacy now (`change_window_points` is the width of that window).
- Do not turn the points into a date: how fast the score moves is not in the save.
