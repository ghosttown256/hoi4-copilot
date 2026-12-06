# Audit of 1.0.0: The advisor skill

Part of the [audit of version 1.0.0](../AUDIT-1.0.0.md). 26 findings on this page: 22 fixed, 3 open until someone checks them in the real game, 1 not changed or not confirmed.

Each entry gives the finding's number, its severity and the line in the file as it was in
version 1.0.0 (commit `7a7f226`), then the finding in one sentence, then what was done and the
test that now guards it. Tests are named as `file::function`; run one with
`python -m pytest "<that text>"`.

On this page:

- [`skill-zips/hoi4-play-advisor.zip`](#skill-zipshoi4-play-advisorzip) (1)
- [`skills/hoi4-play-advisor/SKILL.md`](#skillshoi4-play-advisorskillmd) (8)
- [`skills/hoi4-play-advisor/references/game-rules.md`](#skillshoi4-play-advisorreferencesgame-rulesmd) (1)
- [`skills/hoi4-play-advisor/references/peace-conference.md`](#skillshoi4-play-advisorreferencespeace-conferencemd) (5)
- [`skills/hoi4-play-advisor/references/territory-and-building.md`](#skillshoi4-play-advisorreferencesterritory-and-buildingmd) (3)
- [`skills/hoi4-play-advisor/references/tool-routing.md`](#skillshoi4-play-advisorreferencestool-routingmd) (3)
- [`skills/hoi4-play-advisor/references/war-and-fronts.md`](#skillshoi4-play-advisorreferenceswar-and-frontsmd) (5)

## `skill-zips/hoi4-play-advisor.zip`

- **skill-19** · low · whole file<br>
  Skill ZIP and front matter carry no licence and no version of the server they describe<br>
  **Fixed.** Front matter stays name + description by project rule. SKILL.md names the licence file and how to read the server version, and the skill ZIP carries LICENSE and VERSION.<br>
  Test: `tests/regression/test_skill.py::test_front_matter_has_exactly_name_and_description`

## `skills/hoi4-play-advisor/SKILL.md`

- **skill-20** · medium · whole file<br>
  Nothing checks the skill text against catalog.py; a mechanical check finds 5 sections and 6 kinds missing<br>
  **Fixed.** Nothing tied the skill to the catalog. New tests check tool names, arguments, choices, sections, lookup kinds, core set, links and size against docs/tool-catalog.json.<br>
  Test: `tests/regression/test_skill.py::test_every_tool_name_in_the_skill_exists`
- **skill-24** · low · line 48<br>
  "Every result starts with save" is false for three tools, saveless rule lookups and every error<br>
  **Fixed.** Ground rule 1 claimed every result starts with save. It now says save follows success in save-backed results and names the results that have none.<br>
  Test: `tests/regression/test_skill.py::test_the_corrected_statements_are_present`
- **skill-01** · medium · line 52<br>
  Cut-list contract is false: eight lists are cut without truncated, `data.lists_cut` or a note<br>
  **Fixed.** Skill promised one cut-list signal. Ground rule 2 and a table in tool-routing.md now name every real sign (total, `*_total`, `*_count`, `*_truncated`, hidden, `states_cut`). The server reports the cuts it knows of under `data.lists_cut`.<br>
  Test: `tests/regression/test_skill_results.py::test_a_cut_list_shows_a_sign_the_skill_names`
- **skill-14** · low · line 76<br>
  Ground rule 4 forbids any older save, while the `BINARY_SAVE` help it tells the model to follow offers one<br>
  **Fixed.** Ground rule forbade any older save while `BINARY_SAVE` help offers one. Now: never silently; offer the older text save and use it only when the player agrees.<br>
  Test: `tests/regression/test_skill.py::test_the_corrected_statements_are_present`
- **skill-17** · low · line 85<br>
  Skill demands a briefing before every first answer, against server routing; 59-67 KB read before a narrow one<br>
  **Fixed.** SKILL.md cut from 256 to 150 lines (20.3 to 16.2 KB); briefing only for broad questions; rules that stood two or three times now live in one place.<br>
  Test: `tests/regression/test_skill.py::test_the_skill_is_a_short_core_with_bounded_references`
- **skill-09** · low · line 101<br>
  Skill routing table assumes all 27 tools: with `HOI4_TOOLS=core` 15 routed tools are not served and no fallback is named<br>
  **Fixed.** Routing assumed all 27 tools. The skill now names the `country_details` sections that replace the five single-section tools and says what to do for the other ten.<br>
  Test: `tests/regression/test_skill.py::test_reduced_tool_set_matches_the_catalog`
- **skill-06** · medium · line 128<br>
  "What reads a variable: `kind=scripted_trigger`" finds nothing: the lookup matches names unless match="text" is given<br>
  **Fixed.** Routing row and the variables evidence sent the model to a name search that finds nothing. Both now say query=&lt;variable&gt;, match="text"; kind only narrows.<br>
  Test: `tests/regression/test_skill_results.py::test_the_documented_search_finds_what_reads_a_variable`
- **skill-12** · medium · line 183<br>
  `prerequisite_techs` merges incoming path links with dependencies and the skill calls all of it "what must be researched first"<br>
  **Open: needs the game.** Code unchanged. The skill no longer says the whole list must be researched first: it says the data does not tell any-of from all-of and points to the research tree.<br>
  Test: `tests/regression/test_skill.py::test_a_corrected_sentence_stays_out`

## `skills/hoi4-play-advisor/references/game-rules.md`

- **skill-15** · low · line 24<br>
  The lookup kinds table has 18 of 24 kinds and says "any" leaves out only define; it leaves out wiki too<br>
  **Fixed.** Kinds table had 18 of 24 and a wrong "any" row. All 24 kinds are listed, any excludes define and wiki, and `text_next_offset` is named.<br>
  Test: `tests/regression/test_skill.py::test_lookup_kinds_table_matches_the_catalog`

## `skills/hoi4-play-advisor/references/peace-conference.md`

- **skill-25** · low · line 8<br>
  "Ask the player to save (F5) inside the conference window": F5 is probably a map-mode key, not a save key<br>
  **Open: needs the game.** The unverified F5 key is removed; the text now only asks the player to save while the conference window is open.<br>
  Test: `tests/regression/test_skill.py::test_a_corrected_sentence_stays_out`
- **skill-11** · low · line 33<br>
  "Score left at Confirm and Exit buys nothing" is stated as a rule, while KNOWN-ISSUES lists the same question as not known<br>
  **Fixed.** Leftover score "buys nothing" was stated as fact. The skill now presents it as experience the save cannot confirm. peace.py rules text and KNOWN-ISSUES still need aligning.<br>
  Test: `tests/regression/test_skill.py::test_a_corrected_sentence_stays_out`
- **hygiene-24** · low · line 36<br>
  Ambiguous sentence in the skill's peace-conference reference: "Their demands compete with theirs."<br>
  **Fixed.** "Their demands compete with theirs" now reads "compete with the player's".<br>
  Test: `tests/regression/test_skill.py::test_the_corrected_statements_are_present`
- **skill-04** · low · line 45<br>
  Peace conference: `state_prices` is capped at 10 (same root cause as skill-01)<br>
  **Not confirmed.** Counted with skill-01, which has the same cause.
- **skill-13** · low · line 60<br>
  Two peace price multipliers and the key `core_of_ally` are fixed in the skill; the tool takes them from the installed files<br>
  **Open: needs the game.** Hard-coded 20 % discount, x3 and the key `core_of_ally` are removed; the skill tells the model to read `by_category`, `multiplied_by` and `controlled_by_you`.<br>
  Test: `tests/regression/test_skill.py::test_a_corrected_sentence_stays_out`

## `skills/hoi4-play-advisor/references/territory-and-building.md`

- **skill-03** · medium · line 15<br>
  "No `core_via` = no known core decision" hides coring decisions that use `state_target` = yes<br>
  **Fixed.** No `core_via` was read as "no core path". The reference now sends the model to `hoi4_get_available_actions(include="decisions`") and a text search for `add_core_of` first.<br>
  Test: `tests/regression/test_skill.py::test_the_corrected_statements_are_present`
- **intel5-07** · medium · line 85<br>
  Skill reference says exports per buyer are not saved, but `hoi4_get_resources` returns `exported_to` per buyer<br>
  **Fixed with the finding it names.** Same sentence and fix as skill-02.<br>
  Test: `tests/regression/test_skill.py::test_a_corrected_sentence_stays_out`
- **skill-02** · medium · line 85<br>
  Reference says the save has no exports per buyer; `hoi4_get_resources` returns `exported_to` per buyer<br>
  **Fixed.** Reference denied per-buyer exports the tool returns. Replaced by `imported_from` / `exported_to` (tag, name, amount, factories, `convoy_efficiency`), the 8-row cap and `*_count`.<br>
  Test: `tests/regression/test_skill.py::test_the_corrected_statements_are_present`

## `skills/hoi4-play-advisor/references/tool-routing.md`

- **regress3-14** · low · line 37<br>
  Skill reference lists 13 country sections; the server has 18, and its budget sentence omits `sections_omitted`<br>
  **Fixed.** Section list had 13 of 18 and the budget text omitted `sections_omitted`. All 18 sections plus spirits and all are listed; `sections_omitted` is explained.<br>
  Test: `tests/regression/test_skill.py::test_section_list_matches_the_catalog`
- **skill-16** · low · line 37<br>
  Section list for `hoi4_get_country_details` in tool-routing.md names 13 of the 18 sections<br>
  **Fixed with the finding it names.** Same section list and fix as regress3-14.<br>
  Test: `tests/regression/test_skill.py::test_section_list_matches_the_catalog`
- **tolerance-20** · low · line 57<br>
  Skill text "enum values (kind, include) match regardless of case and plural" is false for `hoi4_get_production`<br>
  **Fixed.** Sentence narrowed to the two single-value choices (kind, include of `available_actions`); list values are to be written as the description spells them. Code not changed here.<br>
  Test: `tests/regression/test_skill.py::test_a_corrected_sentence_stays_out`

## `skills/hoi4-play-advisor/references/war-and-fronts.md`

- **skill-18** · low · line 1<br>
  Two reference files over 100 lines have no contents list, and SKILL.md calls every file short<br>
  **Fixed.** war-and-fronts.md split (navy, air, subjects moved out); every reference over 100 lines opens with a contents line; "each file is short" removed.<br>
  Test: `tests/regression/test_skill.py::test_the_skill_is_a_short_core_with_bounded_references`
- **skill-21** · low · line 21<br>
  `hoi4_get_wars` promises a kill ratio per enemy; it returns one total `kill_ratio` only<br>
  **Fixed.** Reference promised a kill ratio per enemy. It now names `enemy_losses` / `player_losses` per enemy and the one total `kill_ratio`.<br>
  Test: `tests/regression/test_skill_results.py::test_war_result_has_the_loss_fields_the_skill_names`
- **skill-08** · low · line 43<br>
  "Wargoal justifications in progress are not parsed" although diplomacy() reads `timed_wargoal` into an undocumented `active_justifications`<br>
  **Fixed.** Skill denied a field the tool returns. It now names `active_justifications` and says the record name is unconfirmed, so an absent list is not "none running".<br>
  Test: `tests/regression/test_skill.py::test_the_corrected_statements_are_present`
- **skill-23** · low · line 123<br>
  Two garbled sentences in the skill references (closed-strait warning; rival winners' demands)<br>
  **Fixed.** Two garbled sentences rewritten: borders add a warning line to summary per closed strait; rival demands compete with the player's.<br>
  Test: `tests/regression/test_skill.py::test_the_corrected_statements_are_present`
- **skill-22** · low · line 140<br>
  Autonomy paragraph of the skill contradicts the tool: exact points to the next level are returned<br>
  **Fixed.** Autonomy paragraph rewritten around `points_in_level`, `points_needed_for_next`, `points_to_next`, the change window and the two prefixed threshold keys; "not a date" kept.<br>
  Test: `tests/regression/test_skill.py::test_the_corrected_statements_are_present`
