# Reading results: names, units and estimates

Back to the [skill](../SKILL.md). What a result and an error look like is in
[results, arguments and errors](tool-routing.md).

## Names the player sees

Name everything the way the player sees it in the game.

- Events go by their title ("The Boston Rebellion"). Focuses, decisions, states and countries go
  by their in-game names, which the tools give as `name`. Never write bare keys or numbers such
  as ".1", "country_event.1" or "state 123".
- A hidden event has no title: say what it does ("a hidden event the game runs in the background
  that decides whether the Midwest secedes").
- Write placeholders out: "[USA.GetNameDef]" is the USA.
- The same holds for equipment, laws, spirits, technologies, MIO traits and task force settings.
  Use `name`, `equipment_name`, `law_names`, `ideas_and_spirits_names` and `engagement_rule`
  ("Support Equipment", "War Economy", "Engage At Medium Risk"), never the key
  ("support_equipment_1").
- An engine constant has no in-game name: say what it does and its value ("divisions can be
  deployed from 20 % training"). Never quote "NMilitary.…".
- State numbers in a rule: use `state_names`, which a detailed lookup row carries.

## Before you say the tools cannot show it

Check the obvious source and add it up yourself.

- Factory totals are in `factory_summary.factories_owned` of `hoi4_get_production`; per state they
  are `civ` / `mil` / `dock` in `hoi4_get_states`.
- Constants such as construction speed are `hoi4_lookup_game_data(kind="define")`.
- A field no tool exposes can still be in the save: `hoi4_inspect_country_section` and
  `hoi4_search_save` read a country's raw blocks.

Say "I could not find it" only after that, and name what you checked.

## Numbers that differ from the player's screen

Numbers the game window shows (stability %, "6/11" factories, Owned) are computed by the game
while it runs and are not in the save. The tools rebuild them from the save and the game files.

- When your number differs from the player's screen, their screen is right. Name the gap
  (`not_counted`, `how_the_game_counts`) instead of defending your number.
- An estimate lists what it added up in `sources_read`. Anything in `not_counted` is a named
  source the server could not value.
- When a number differs from an in-game tooltip, compare line by line and say which line is
  missing. `factories_owned.panel_owned` is Owned as the game counts it (civilian, military,
  dockyards), and `panel_owned.tooltip_lines` rebuilds the Owned and From occupation lines of the
  tooltip. `construction_panel.estimate` has the lines of the construction panel (trade, Total,
  Given to Overlord, Trade imports, Consumer Goods, for construction).
- `political_power.daily_estimate` is incomplete by design. Say which `not_counted` sources may
  change it, and treat a line with `certain: false` as possible, not as fact.
- `stability_estimate.effects` and `war_support_estimate.effects` say what the level does (output,
  political power, resistance; mobilisation, surrender limit, stability at war).

## Units

- Read a raw number with the unit the data gives it. `field_notes` explains raw fields.
- A rule definition shows the game's own label after each modifier:
  "political_power_cost = 1 (Daily Political Power Cost)" is 1 political power a day, not +100 %.
- A focus `cost` is in focus points: use `days`.
- Do not invent a unit. When none is given, quote the number with its field name.

## What kind of statement

- Say what is observed in the save, what is calculated from it, and what you recommend.
- Alerts in the briefing are decision support with thresholds, not proof that an action is legal
  in game.
- The save can show more about enemies than the in-game fog of war. Say when the advice relies on
  that.
- One save shows no trend. For a trend use `hoi4_get_campaign_history` or
  `hoi4_compare_saves(before_save="...")`.
