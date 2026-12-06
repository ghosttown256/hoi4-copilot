# Results, arguments and errors

Back to the [skill](../SKILL.md). The routing table is in the skill itself. This file explains what
comes back, how to see that a list was cut, and how forgiving the tools are.

Contents: a successful result, cut lists and left-out sections, sections of a country, limits,
arguments, errors, the reduced tool set.

## A successful result

```json
{"success":true,
 "save":{"file":"autosave.hoi4","date":"1941.3.1.12","player":"SPR","age":"4 min"},
 "notes":["limit lowered from 10 to 5 to fit the response budget ..."],
 "data":{ ... }}
```

- `save` follows `success` in every result that reads a save: the file, the game date, the player's
  tag and the age of the save. `stale` appears when the save is older than the freshness threshold
  (10 minutes unless configured otherwise). Tools that read no save (`hoi4_get_server_status`,
  `hoi4_list_saves`, `hoi4_read_logs`), a rule lookup made while no save can be read, and every
  error have no `save`.
- `notes` appears when the server repaired or limited something: an argument alias was mapped, a
  limit was clamped, a name was resolved to a tag, rows were cut to fit. Read them: they tell you
  what you actually got.
- `warnings` appears for other conditions, for example `GAME_FILES_NOT_FOUND` (names, rules and map
  data are then unavailable).
- `debug=true` on any tool returns the full provenance (SHA-256, size, modification time, game
  version, campaign id), timing and `schema_version`. It is for diagnosis, not for normal play.
- A missing key means unknown or absent, never zero. An unknown field or layout is not proof of
  zero inventory or zero activity.

## Cut lists and left-out sections

A list is cut when any one of these is present. Check them before you say "all", "none" or "only".

| Sign | Where it appears |
|---|---|
| `truncated: true` with `total` and `returned` | on the list object; its rows are under `items` |
| `data.lists_cut` (`path`, `returned`, `total`) and a line in `notes` | lists the server cut itself |
| `total` beside the rows, larger than the rows shown | `opinions`, sea-control `regions` |
| `..._total`, sometimes with `..._shown` | `decisions_total` / `decisions_shown`, `armies_total` / `armies_shown`, `generals_total`, `state_prices_total` |
| `..._truncated: true` | `generals_truncated`, `armies_truncated` |
| `..._count` larger than the rows shown | `imported_from_count`, `exported_to_count`, `producing_states_count`, `through_allies_count` |
| `hidden` on a decision category | decisions of that category that are not in the rows |
| `states_cut`, `more`, a last row "+N more" or "... N more" | free-slot states, bids, long name lists |
| `not_processed`, `more_matches` | a `hoi4_get_states` query with more than 12 terms or matches |

Rule of thumb: when a number beside a list is larger than the rows you can count, the list is cut.
Fetch the rest with a higher `limit` or a narrower call (one category, one region, one resource), or
say how many of how many you saw. A few short lists inside a row have a fixed cap and no limit
argument (for example the orders of one army): when the answer depends on such a list being
complete, say that you list what the tool returned.

Sections named in `data.sections_omitted` were left out to fit the response size. They are not
empty: ask for them again with `fields=[...]`.

## Sections of a country

`hoi4_get_country_details` without `fields` returns a short overview (key numbers and
`sections_available`). Ask only for the sections you need. Results are under
`data.sections.<group>`, and `layout_present` says whether a section's layout was recognised.

The sections are: `politics`, `logistics`, `focus`, `diplomacy`, `research`, `army`, `templates`,
`navy`, `air`, `production`, `occupation`, `territory`, `doctrines`, `advisors`, `political_power`,
`special_projects`, `intelligence`, `variables`. `fields=["spirits"]` adds every Officer Corps
spirit in full, and `fields=["all"]` returns everything and is large.

## Limits

- Row limits are low by default (for example 10 production lines, 5 fleets, 15 decisions) and can
  be raised with `limit` up to each tool's maximum, which its description states. A limit outside
  the range is clamped and reported in `notes`.
- One result has a size budget (36,000 characters unless the player configured another). A larger
  result is retried with a lower row limit, and for `hoi4_get_country_details` with fewer sections;
  `notes` and `data.sections_omitted` say what happened. If that is not enough the answer is
  `RESPONSE_TOO_LARGE` with advice on how to narrow the request.
- Raw inspection (`hoi4_inspect_country_section`) pages are 6,000 characters with `next_offset`.
  Searches (`hoi4_search_save`) are literal and case-sensitive and always state `match_count`.

## Arguments

- Omit `tag` for the player's country and `save_name` for the newest save. `null` and `""` mean
  omitted.
- Country arguments (`tag`, `tags`, `overlord_tag`, `target`, `controlled_by`, `subject`) take a
  tag, an in-game name with typos, or an everyday name ("Britain", "United Kingdom"). A non-exact
  match is reported in `notes`.
- Save arguments take a save id, a filename or its stem (case-insensitive when unique), and
  `latest` means the newest save. An older save is never used unless asked for.
- Lists (`fields`, `tags`, `include` of `hoi4_get_production`) may be a list or a comma-separated
  string. Write the values of a list as the tool description spells them.
- The single-value choices `kind` (`hoi4_lookup_game_data`) and `include`
  (`hoi4_get_available_actions`) match regardless of letter case and of a simple plural
  ("Focuses", "decision").
- An argument the tool does not have is an error (`UNKNOWN_ARGUMENT`) that lists the valid ones. It
  is not ignored, so you never get the player's data when you meant another country.

## Errors

```json
{"success":false,"error":{"code":"SAVE_NOT_FOUND","message":"No save is named \"x\".","help":"Newest saves: 0:autosave.hoi4 (4 min) ..."}}
```

Every failure has `code`, `message` and `help`. `help` names the next step and may come with
`valid`, `did_you_mean` or `candidates`.

- `BINARY_SAVE`: the newest save cannot be read. Tell the player. `hoi4_list_saves` shows which
  saves are text: offer the newest text save and read it with `save_name` only when the player
  agrees, and then say which save and date the answer comes from. The error does not authorise a
  settings edit.
- `NO_SAVES`: nothing was found. `hoi4_get_server_status` shows the folders.
- `COUNTRY_NOT_FOUND`: the help lists the closest names.
- `GAME_FILES_UNAVAILABLE` / `MAP_UNAVAILABLE`: the game folder is not configured. Tell the player
  what the help says. The tools that read only the save still work.
- `TOOL_NOT_ENABLED`: the server runs a reduced tool set (next section).
- `INTERNAL_ERROR`: a fault in the server. Tell the player what went wrong.

## The reduced tool set

The player can start the server with fewer tools (`HOI4_TOOLS=core` or a list of names). The core
set has 14 tools: `hoi4_get_campaign_briefing`, `hoi4_get_country_details`, `hoi4_get_wars`,
`hoi4_get_army_theatres`, `hoi4_get_available_actions`, `hoi4_lookup_game_data`,
`hoi4_get_states`, `hoi4_get_borders`, `hoi4_get_subjects`, `hoi4_get_logistics`,
`hoi4_get_resources`, `hoi4_list_countries`, `hoi4_list_saves` and `hoi4_get_server_status`.

- Production, navy, air, research and templates are then sections of `hoi4_get_country_details`
  (`fields=["production"]`, `["navy"]`, `["air"]`, `["research"]`, `["templates"]`).
- The other tools (`hoi4_get_sea_control`, `hoi4_get_world_overview`, `hoi4_compare_countries`,
  `hoi4_compare_saves`, `hoi4_get_campaign_history`, `hoi4_inspect_country_section`,
  `hoi4_search_save`, `hoi4_read_logs`) have no substitute: say that the tool is not enabled and that the player can set
  `HOI4_TOOLS=all` in the MCP client configuration. Do not answer from memory instead.
