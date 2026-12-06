# Decisions, focuses and events

Back to the [skill](../SKILL.md). How to look a rule up is in [game rules](game-rules.md).

## What the player can do now

`hoi4_get_available_actions` returns the decisions in the categories the country can see, the
focuses that can be started next, and with `include="laws"` the laws it can switch to. Combine it
with the wars and the briefing alerts.

- Each row has `ready` (yes / no / unknown), `failed`, `unknown`, cost and days.
- `max_now` is how many the player can afford in a row. For a ready row without `max_now`, say it
  can be taken now and do not state how many times.
- `unknown` means the server cannot check a rule, for example modified stability or war support,
  which the save does not store. Name the rule and ask the player to check it in game.
- A row's `variables` holds the saved numbers a rule compares. Quote them ("64 senators of the 58
  needed") instead of the raw rule.
- Completed non-targeted `fire_only_once` decisions are omitted.
- A row whose `not_evaluated` lists `activation` or `days_mission_timeout`, without
  `status: "active"`, is an inactive mission triggered by events or script, not a clickable
  decision.
- A category shows `hidden` when it has decisions that are not in the rows, and
  `decisions_total` / `decisions_shown` count all of them: raise `limit` or pass `category`.

## Decision chains and crisis decisions

- For one chain, call `hoi4_get_available_actions` with `category`. It adds `not_visible_yet`: the
  decisions the game hides for now, each with the rule that fails and `flags` (the saved value of
  the flag it needs). `hoi4_lookup_game_data(query="<flag>", match="text")` shows which decisions
  raise that flag.
- After a war or a civil war starts, look for crisis decisions and their `days_left`.

## Choosing between focuses, decisions or event options

- Before recommending one of several, list the candidates and check what reads each one:
  `hoi4_lookup_game_data(query="<key or the flag it sets>", match="text")` shows the events and
  decisions that check it. When two cannot both be taken, say which one and why.
- `effect_tooltip` only shows text. For what really happens, search the variable or flag it names
  with `match="text"`.
- Judge a focus by what it opens too: `leads_to` names the focuses behind it and what they give
  ("American Institute of Sciences (research slot)"). A focus whose own reward is already spent
  can be the only way there.
- A focus `cost` is in focus points: use `days`.
- No focus selected is not lost time at first: the game saves up to `saved_progress_max_days`
  days for the next focus. Warn only when `saved_progress_days` has reached it.

## Events

Look an event up with `hoi4_lookup_game_data(kind="event")`.

- `sent_by` and `sends` give the chain: `conditional` means only in some branch, `delay` says
  when.
- `fires_by_itself` means the game fires it on its own. `hidden` means it is never shown to the
  player.
- Use `state_names` for state numbers. `placeholders` are filled in by the game.
- For who FROM is, the in-game tooltip wins.

## Laws, advisors and political power

- Laws the player can switch to: `laws_available` in
  `hoi4_get_country_details(fields=["politics"])`, or
  `hoi4_get_available_actions(include="laws")`.
- Advisors: `hoi4_get_country_details(fields=["advisors"])` has `hired`, `candidates.<slot>` with
  the price, and `ready`.
- Daily political power: `fields=["political_power"]` has `lines`, `daily_estimate` and
  `not_counted`. The estimate is incomplete by design (see
  [reading results](reading-results.md)).

## Special projects and country variables

- `hoi4_get_country_details(fields=["special_projects"])` has each project's `status`, `can_start`
  and `failed`. The rule of one project is `hoi4_lookup_game_data(kind="special_project")`.
- `special_projects.project_resources` is what the running projects use, not the player's stock.
  Breakthrough costs are in `breakthrough_points`.
- `hoi4_get_country_details(fields=["variables"])` lists the country's saved script variables under
  `items` (Congress seats and other country mechanics). What reads a variable:
  `hoi4_lookup_game_data(query="<variable>", match="text")`.
