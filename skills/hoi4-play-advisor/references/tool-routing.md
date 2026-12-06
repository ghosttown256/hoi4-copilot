# Tool routing and response contract

Back to the [skill](../SKILL.md). The routing table is in the skill itself; this
file explains what comes back and how forgiving the tools are.

All tool names are exposed on the `hoi4-copilot` MCP server.

## A successful result

```json
{"success":true,
 "save":{"file":"autosave.hoi4","date":"1941.3.1.12","player":"SPR","age":"4 min"},
 "notes":["limit lowered from 10 to 5 to fit the response budget ..."],
 "data":{ ... }}
```

- `save` comes first: the file, the game date, the player's tag and the age of the
  save. `stale` appears when the save is older than 10 minutes: say it is an older
  snapshot. Tools that read no save (`hoi4_get_server_status`, `hoi4_list_saves`,
  `hoi4_read_logs`) have no `save`.
- `notes` appears when the server repaired or limited something: an argument alias
  was mapped, a limit was clamped, a name was resolved to a tag, rows were cut to
  fit. Read them: they tell you what you actually got.
- `warnings` appears for other conditions, for example `GAME_FILES_NOT_FOUND`
  (names, rules and map data are then unavailable).
- `debug=true` on any tool returns the full provenance (SHA-256, size,
  modification time, game version, campaign id), timing and `schema_version`. It is
  for diagnosis, not for normal play.
- Country sections are under `data.sections.<group>`. `layout_present` says whether
  a section's layout was recognised.
- A missing key means unknown or absent, never zero. Lists carry `total`,
  `returned` and `truncated` when they were cut.

## Defaults and limits

- `hoi4_get_country_details` without `fields` returns a short overview (key numbers
  and `sections_available`). Ask for the sections you need: politics, logistics,
  focus, diplomacy, research, army, templates, navy, air, production, occupation,
  territory, doctrines. `fields=["all"]` returns everything and is large.
- Row limits are low by default (for example 10 production lines, 5 fleets,
  15 decisions) and can be raised with `limit` up to each tool's maximum, which its
  description states. A limit outside the range is clamped and reported.
- One result is at most 36,000 characters. A larger one is retried with a lower row
  limit and says so in `notes`; if that is not possible the answer is
  `RESPONSE_TOO_LARGE` with advice on how to narrow the request.
- Raw inspection (`hoi4_inspect_country_section`) pages are 6,000 characters with
  `next_offset`; searches (`hoi4_search_save`) are literal and case-sensitive and
  always state `match_count`.

## Forgiving arguments

- Omit `tag` for the player's country and `save_name` for the newest save. `null` and `""`
  mean omitted.
- Country arguments take a tag, an in-game name or an everyday name.
- Save arguments take a save id, filename or stem (case-insensitive when unique),
  and `latest` means the newest save. An older save is never used unless asked for.
- Lists (`fields`, `tags`, `include`) may be a list or a comma-separated string. Enum values
  (`kind`, `include`) are matched regardless of case and plural. `hoi4_get_states`
  includes `cores`, `naval_supply_hub` and `naval_headquarters` on coastal port states.
- An argument the tool does not have is an error (`UNKNOWN_ARGUMENT`) that lists
  the valid ones. It is not ignored, so you never get the player's data when you
  meant another country.

## Errors

```json
{"success":false,"error":{"code":"SAVE_NOT_FOUND","message":"No save is named \"x\".","help":"Newest saves: 0:autosave.hoi4 (4 min) ..."}}
```

Every failure has `code`, `message` and `help`; `help` names the next step and may
come with `valid`, `did_you_mean` or `candidates`.

- `BINARY_SAVE`: the newest save cannot be read. Tell the player; it does not
  authorise a settings edit or a silent fallback to an older save.
- `NO_SAVES`: nothing was found; `hoi4_get_server_status` shows the folders.
- `COUNTRY_NOT_FOUND`: the help lists the closest names.
- `GAME_FILES_UNAVAILABLE` / `MAP_UNAVAILABLE`: the game folder is not configured.
  Tell the player what the help says; the tools that read only the save still work.
- `INTERNAL_ERROR`: a fault in the server. Tell the player what went wrong.
- An unknown field or layout is not proof of zero inventory or zero activity.

## Screenshots

There is no screenshot tool. If visual context is needed, use an image the player attaches directly; saves are static snapshots and nothing here can make them live.
