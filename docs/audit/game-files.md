# Audit of 1.0.0: Game files and the map

Part of the [audit of version 1.0.0](../AUDIT-1.0.0.md). 75 findings on this page: 68 fixed, 7 open until someone checks them in the real game, 0 not changed or not confirmed.

Each entry gives the finding's number, its severity and the line in the file as it was in
version 1.0.0 (commit `7a7f226`), then the finding in one sentence, then what was done and the
test that now guards it. Tests are named as `file::function`; run one with
`python -m pytest "<that text>"`.

On this page:

- [`src/hoi4_copilot/gamefiles.py`](#srchoi4_copilotgamefilespy) (69)
- [`src/hoi4_copilot/geography.py`](#srchoi4_copilotgeographypy) (6)

## `src/hoi4_copilot/gamefiles.py`

- **gamefiles1-09** · medium · whole file<br>
  Nothing in the repository exercises game-file reading: gamefiles.py (2,047 lines) has no test and no smoke coverage<br>
  **Fixed.** The regression suite builds synthetic game folders and reads them through the tools.<br>
  Test: `tests/regression/test_gamefiles1_index.py::test_a_small_game_folder_is_read_end_to_end_through_the_tools`
- **gamefiles2-25** · medium · whole file<br>
  Nothing tests that the pages of a long definition add up to the definition, nor the lookup thresholds (batch limit, &gt;3 exact matches, kind + text search)<br>
  **Fixed.** Pages overlapped or lost text at small page sizes. `_page` now continues exactly where the page ended, skipping only white space.<br>
  Test: `tests/regression/test_gamefiles2_paging.py::test_pages_join_to_the_definition_at_any_page_size`
- **gamefiles1-19** · low · line 21<br>
  Localisation: KEY:0"text" without a space is dropped silently; clean() leaves colour codes with a digit in names<br>
  **Fixed.** `LOC_STRICT/LOC_LINE` required a blank before the quote; clean() removed only letter colour codes. The blank is optional and clean() strips every colour code, like `modifier_labels`().<br>
  Test: `tests/regression/test_gamefiles1_files.py::test_a_localisation_line_without_a_blank_is_read_and_every_colour_code_is_removed`
- **gamefiles1-07** · medium · line 48<br>
  Continuous focuses are indexed by child key: only the first, under the name "focus"; none can be found by id<br>
  **Fixed.** Children of `continuous_focus_palette` were keyed by child key ("focus"). Each focus block is now keyed by its id, with tree = the palette id.<br>
  Test: `tests/regression/test_gamefiles1_generic.py::test_every_continuous_focus_of_a_palette_is_indexed_under_its_id`
- **gamefiles1-23** · low · line 54<br>
  `DEFINE_LINE` backtracks quadratically: one long line with runs of blanks in `00_defines.lua` stalls index()<br>
  **Fixed.** `DEFINE_LINE` ended in (.\*?)\s\*$ and retried from every blank. It ends in (.\*) now and the value is rstripped. The test uses one absolute time bound, no timing ratio.<br>
  Test: `tests/regression/test_gamefiles1_files.py::test_a_very_long_line_of_blanks_in_the_engine_constants_is_read_in_linear_time`
- **gamefiles1-20** · low · line 80<br>
  A rejected `HOI4_GAME_DIR` is reported exactly like an unset one; a folder with only localisation/ counts as found<br>
  **Fixed.** Part (b) fixed: a folder without common/ gets a skip row that status and lookups show. Part (a), the rejected `HOI4_GAME_DIR`, is platforms-10/security-17/service-05 in saves.py and service.py.<br>
  Test: `tests/regression/test_gamefiles1_files.py::test_a_game_folder_without_common_says_that_no_rules_can_be_read`
- **performance-15** · low · line 128<br>
  Game-file cache stamp stats every source file on each lookup, and twice on each status call<br>
  **Fixed.** Status called `game_data`() twice; now once. The per-lookup stat stays on purpose: a reuse window would hide an edit from the next call, which gamefiles1-11 and regress2-09 require to be seen.<br>
  Test: `tests/regression/test_gamefiles1_files.py::test_one_status_call_checks_the_game_files_for_changes_once`
- **gamefiles1-10** · low · line 178<br>
  A game file repaired by `lenient_parse`() can lose definitions and index a category as a decision, with no record anywhere<br>
  **Fixed.** `lenient_parse`() repaired silently. It now lists its repairs; the file gets a "damaged and repaired" row in skipped, with `repaired_count` in the report.<br>
  Test: `tests/regression/test_gamefiles1_index.py::test_a_repaired_game_file_is_named_in_lookups_and_in_the_status`
- **gamefiles1-11** · low · line 292<br>
  Cache stamp omits history/general, history/states and wiki, which GameData reads<br>
  **Fixed.** `_game_sources`() left out history/general, history/states and wiki pages. They are stamped now, so an edit gives fresh data on the next call.<br>
  Test: `tests/regression/test_gamefiles1_files.py::test_every_file_the_index_reads_is_in_the_cache_stamp_and_an_edit_gives_new_data`
- **regress2-09** · low · line 292<br>
  history/general, history/states and wiki files are read but not in the cache stamp: an edited file is never seen<br>
  **Fixed with the finding it names.** Same root cause as gamefiles1-11; the test edits the files and looks them up through the tool.<br>
  Test: `tests/regression/test_gamefiles1_files.py::test_a_lookup_sees_an_edited_character_template_wiki_page_or_decision_on_the_next_call`
- **gamefiles1-16** · low · line 411<br>
  `enables_equipment` of a technology is cut to 12 rows with no total and no truncated flag<br>
  **Fixed.** `equipment_costs`() ended with out[:12]. It returns every row now. If the lookup owner caps the list again, it has to add `enables_equipment_total` (the test accepts either).<br>
  Test: `tests/regression/test_gamefiles1_readers.py::test_a_technology_lists_every_equipment_type_it_enables`
- **performance-19** · medium · line 418<br>
  First-call time and memory on the real game folder are unknown: full index built eagerly under the lock<br>
  **Open: needs the game.** Not changed: first-call time and memory of index() on a real installation are unknown here. See `real_game_checks`.
- **gamefiles1-05** · low · line 430<br>
  Screening result is cached under id(text); a reused id lets a broken definition into the index without a skip record<br>
  **Fixed.** The screening cache was keyed by id(text) alone, and a freed text's id could be reused. The cache entry now holds the text itself, so its id cannot be reused.<br>
  Test: `tests/regression/test_gamefiles1_index.py::test_a_broken_definition_is_reported_whatever_file_was_read_and_dropped_before_it`
- **regress2-04** · low · line 430<br>
  Soundness screen is cached under id(text): after a file's text is freed, a later file inherits 'clean' and its typo is indexed<br>
  **Fixed with the finding it names.** Same root cause as gamefiles1-05; the test covers 300 files with shared sizes and the available-actions tool.<br>
  Test: `tests/regression/test_gamefiles1_index.py::test_every_malformed_definition_is_skipped_among_hundreds_of_files`
- **security-04** · low · line 430<br>
  Screening of malformed game definitions is keyed by id() of a freed text: a later file inherits "nothing suspicious"<br>
  **Fixed with the finding it names.** Same root cause as gamefiles1-05; the test looks the broken decision up through the tool and expects the skip report, not an error.<br>
  Test: `tests/regression/test_gamefiles1_index.py::test_looking_up_a_skipped_definition_answers_with_the_skip_report`
- **gamefiles2-19** · low · line 456<br>
  `game_definition` is one key namespace over 39 common/ folders: a second definition with the same key is dropped silently<br>
  **Fixed.** add() dropped a second `game_definition` with a known key. The index keeps every one (Definitions.more); items() yields them all, and `_plain` is cached per record.<br>
  Test: `tests/regression/test_gamefiles1_generic.py::test_two_definitions_with_one_key_in_different_folders_are_both_found`
- **gamefiles2-21** · low · line 456<br>
  @constants in game files are never resolved: value missing from lookups, and a decision priced through one is "ready: yes" without a cost<br>
  **Fixed.** `resolve_constants`() replaces @name by the value its file defines, before parsing. Audit test corrected: "@pp" itself is no longer in the text, the value 75 is what is searched.<br>
  Test: `tests/regression/test_gamefiles1_generic.py::test_a_constant_of_the_file_is_replaced_by_its_value`
- **gamefiles1-22** · low · line 458<br>
  On Windows `file` has backslashes, `folder` slashes: a category filter containing "/" matches nothing<br>
  **Fixed.** file values came from str(relative path). `GameData._rel`() gives the posix form for index records, skip rows, `also_in`, documentation and defines.<br>
  Test: `tests/regression/test_gamefiles1_files.py::test_file_paths_in_answers_use_forward_slashes_on_windows`
- **platforms-15** · low · line 458<br>
  Lookup `file` field and `category` filter use the OS separator: slash filters match nothing on Windows<br>
  **Fixed with the finding it names.** Same root cause as gamefiles1-22; the test runs slash filters against a stand-in for Windows paths (checked against PureWindowsPath).<br>
  Test: `tests/regression/test_gamefiles1_files.py::test_a_category_filter_with_a_slash_matches_on_windows`
- **gamefiles1-06** · medium · line 468<br>
  Game-file syntax errors reach the model as `SAVE_*` errors and "Save contains ..." skip reasons that tell the player to save again<br>
  **Fixed.** Skip reasons copied the save parser's text. `parse_problem`() rewords it; files are parsed through `GameData._parse`, so no `SAVE_*` text reaches a game-file message.<br>
  Test: `tests/regression/test_gamefiles1_index.py::test_a_problem_in_a_game_file_is_never_worded_as_a_problem_with_the_save`
- **gamefiles1-18** · low · line 509<br>
  Only the first `ideas/characters/technologies/buildings/state_categories` block of a file is indexed; a second one vanishes unreported<br>
  **Fixed.** Only the first `ideas/characters/technologies/buildings/state_categories` block of a file was read (root.block). Every block of that name is read now.<br>
  Test: `tests/regression/test_gamefiles1_index.py::test_a_second_wrapper_block_in_one_file_is_indexed_like_the_first`
- **gamefiles1-01** · medium · line 549<br>
  One typo in an event, character, special project or history/general block makes index() fail for every tool, status included<br>
  **Fixed.** Events, characters, character templates and special projects were read before the typo screen. They now pass usable() first; a bad one is skipped and reported.<br>
  Test: `tests/regression/test_gamefiles1_index.py::test_one_malformed_definition_is_left_out_and_reported_and_its_neighbours_are_indexed`
- **regress2-01** · medium · line 549<br>
  A typo in one event, character or special-project definition aborts index(): status and most tools fail, blaming the save<br>
  **Fixed with the finding it names.** Same root cause as gamefiles1-01. The test calls status, lookup, briefing and available actions beside one malformed definition of each kind.<br>
  Test: `tests/regression/test_gamefiles1_index.py::test_status_and_unrelated_tools_answer_beside_one_malformed_definition`
- **gamefiles1-25** · medium · line 560<br>
  Technology prerequisites: `sub_technologies` ignored; "any of" paths and "all of" dependencies in one list<br>
  **Open: needs the game.** Not changed: whether `sub_technologies` exist without an incoming path, and whether one of several paths suffices, needs the game. See `real_game_checks`.
- **gamefiles1-02** · medium · line 648<br>
  Generic common/ files with one or two definitions are flattened: the definition vanishes and its child blocks are indexed instead<br>
  **Fixed.** The "&lt;= 2 top blocks" probe took a lone definition for a wrapper. A wrapper is now a known container, or a key that is alone in its file or tops 2+ files and holds only named non-rule blocks.<br>
  Test: `tests/regression/test_gamefiles1_generic.py::test_a_lone_definition_made_of_blocks_is_indexed_as_itself`
- **gamefiles2-13** · medium · line 648<br>
  Autonomy levels cannot be looked up: each file is indexed as its inner rule/modifier blocks, first file wins<br>
  **Fixed.** `autonomy_state` blocks are now keyed by their id (`ID_NAMED`), like technology sharing groups, instead of being flattened into rule/modifier blocks.<br>
  Test: `tests/regression/test_gamefiles1_generic.py::test_an_autonomy_level_is_found_by_its_id_its_name_its_folder_and_its_text`
- **invariants-08** · medium · line 648<br>
  Game index: a common/ file with one or two definitions is indexed by its child blocks, the definition key is lost<br>
  **Fixed with the finding it names.** Same root cause as gamefiles1-02; the test covers industrial-organisation files with one, two and three organisations.<br>
  Test: `tests/regression/test_gamefiles1_generic.py::test_one_two_or_three_organisations_in_a_file_are_indexed_by_name`
- **actions-25** · low · line 659<br>
  Continuous focuses are all indexed under the key 'focus' (one survives); a finished tree answers a bare 0<br>
  **Fixed.** Indexing part: same fix as gamefiles1-07. Zero part: focuses() adds a note that continuous focuses are not evaluated and how to look them up.<br>
  Test: `tests/regression/test_gamefiles1_generic.py::test_a_finished_focus_tree_says_that_continuous_focuses_are_not_evaluated`
- **gamefiles1-13** · low · line 664<br>
  `on_action` blocks merged from later files skip the typo screening; the row names only the first file<br>
  **Fixed.** A later file's `on_action` was merged unscreened and unnamed. It passes usable() first; the merged record's file lists every file (`also_in` is kept as well).<br>
  Test: `tests/regression/test_gamefiles1_generic.py::test_an_on_action_merged_from_several_files_is_screened_and_names_every_file`
- **gamefiles1-17** · low · line 720<br>
  Defines reader departs from Lua: exponent dropped, block comments read as values, first duplicate wins, indented table header missed<br>
  **Fixed.** Index: --[[ ]] comments skipped, last assignment wins, indented table headers start a table, number-only expressions are worked out. Exponent in `define_number`: gamefiles2-22.<br>
  Test: `tests/regression/test_gamefiles1_files.py::test_engine_constants_follow_lua_for_block_comments_repeats_expressions_and_indented_tables`
- **gamefiles1-03** · medium · line 776<br>
  A nested typo in common/units, `country_leader`, `idea_tags`, modifiers or equipment files raises out of the briefing and country tools<br>
  **Fixed.** `unit_widths`, `_named_blocks` and `_equipment_rules` handed out lazily parsed blocks unchecked. They use `_parse` + `_sound_children`: a bad block is skipped and reported.<br>
  Test: `tests/regression/test_gamefiles1_readers.py::test_readers_outside_the_index_leave_out_a_definition_with_a_typo`
- **regress2-02** · medium · line 777<br>
  Readers outside the index (units, static modifiers, `idea_tags`, MIO, equipment, `on_actions` merge) raise on a typo the index already skipped<br>
  **Fixed with the finding it names.** Same root cause as gamefiles1-03 (and gamefiles1-13 for the `on_actions` merge); the test runs six tools, each over a folder with one typo.<br>
  Test: `tests/regression/test_gamefiles1_readers.py::test_a_tool_answers_when_the_folder_it_reads_holds_a_definition_with_a_typo`
- **gamefiles1-14** · low · line 868<br>
  `mio_traits`() lists inherited traits the organisation removed; `mio_org_modifiers`() honours the removal<br>
  **Fixed.** `mio_traits`() ignored `remove_trait` and `delete_included_values`. Both readers now share `_mio_chain`(); removed traits and deleted inherited values are dropped.<br>
  Test: `tests/regression/test_gamefiles1_readers.py::test_the_trait_list_of_an_organisation_follows_what_it_removes_from_the_one_it_includes`
- **gamefiles1-15** · low · line 883<br>
  MIO trait bonus text is cut at 260 characters without a truncation flag<br>
  **Fixed.** The trait bonus was cut with cut()[0], dropping the flag. It goes through put(): a shortened bonus carries `bonus_truncated` = true.<br>
  Test: `tests/regression/test_gamefiles1_readers.py::test_a_shortened_trait_bonus_is_marked_as_cut`
- **regress2-13** · low · line 883<br>
  MIO trait bonus text is cut at 260 characters and the truncation flag is discarded<br>
  **Fixed with the finding it names.** Same root cause as gamefiles1-15; the test checks the flag in the lookup row and in `traits_unlocked` of `hoi4_get_production`.<br>
  Test: `tests/regression/test_gamefiles1_readers.py::test_a_shortened_bonus_of_a_bought_trait_is_marked_in_the_production_answer`
- **gamefiles1-24** · medium · line 995<br>
  Design stats inherit through `parent` and merge resources key by key: does the game do that?<br>
  **Open: needs the game.** Inheritance through parent and the merge of resources are left as they were. Only the silent skip of unknown modules was fixed (gamefiles2-23). See `real_game_checks`.
- **gamefiles2-23** · low · line 1016<br>
  Computed design stats silently leave out a module the installed files do not define<br>
  **Fixed.** An undefined module was skipped silently. `equipment_design_stats`() now returns `stats_partial`, `modules_not_found` and `stats_note`; production rows pass them on.<br>
  Test: `tests/regression/test_gamefiles1_readers.py::test_design_stats_name_a_module_the_game_files_do_not_define`
- **gamefiles2-14** · low · line 1101<br>
  Focus "gives" labels ignore scope and chance: a slot for another country or a wargoal against the player is listed as given<br>
  **Fixed.** gives listed effects aimed at other countries and chance-only effects as certain. Foreign scopes are skipped; chance effects read "chance of".<br>
  Test: `tests/regression/test_gamefiles2_events.py::test_a_focus_gives_only_what_the_country_taking_it_gets`
- **gamefiles2-22** · low · line 1147<br>
  `define_numbers` takes numbers out of list comments; `define_number` cuts a Lua exponent off<br>
  **Fixed.** `define_number` read numbers out of Lua comments and cut exponent notation. Comments are stripped and exponents parsed.<br>
  Test: `tests/regression/test_gamefiles2_rules.py::test_engine_constants_are_read_without_their_comments_and_with_exponents`
- **gamefiles2-02** · low · line 1151<br>
  Typo in a directly-read game file fails briefing, production and details as `SAVE_INCOMPLETE` "save again"<br>
  **Fixed.** A typo in a directly read game file raised a save error. Child blocks are screened and skipped with a report; static modifiers wait for gamefiles1-03.<br>
  Test: `tests/regression/test_gamefiles2_rules.py::test_a_typo_in_a_directly_read_definition_is_skipped_and_reported_not_blamed_on_the_save`
- **peace-23** · low · line 1245<br>
  History resources: the first `resources = { }` in the raw file text wins, also when it is inside a # comment<br>
  **Fixed.** State history was read with a regex that matched commented-out lines. Files are parsed; id = wins over the file name.<br>
  Test: `tests/regression/test_gamefiles2_rules.py::test_state_resources_come_from_the_script_not_from_a_commented_out_line`
- **peace-20** · low · line 1249<br>
  Peace factors: rule text states x1.2 / x1.15 +0.15 as fixed while the factors come from defines; absent defines fall back silently<br>
  **Fixed.** Rule text had fixed x1.2 / x1.15 and silent defaults. New `peace_bid_factors`(); texts follow the defines and name defaults used.<br>
  Test: `tests/regression/test_gamefiles2_rules.py::test_peace_rule_text_follows_the_installed_factors_and_missing_constants_are_named`
- **peace-22** · low · line 1277<br>
  A peace cost modifier whose `cost_multiplier` is a script constant (@name) is dropped silently, neither applied nor listed as unknown<br>
  **Fixed.** A `cost_multiplier` written as an @constant was dropped silently. File-level constants are resolved; unresolved ones are reported as skipped.<br>
  Test: `tests/regression/test_gamefiles2_rules.py::test_a_peace_cost_multiplier_given_as_a_script_constant_is_applied_or_reported`
- **gamefiles2-07** · medium · line 1560<br>
  Event chain: `sent_to` names a `random_list` weight or an effect block (`timeout_effect`) as the receiving scope<br>
  **Fixed.** Events under `random_list` weights or effect blocks were reported as sent to a scope named after the block. Only real scope keys change the target.<br>
  Test: `tests/regression/test_gamefiles2_events.py::test_an_event_sent_from_a_chance_branch_or_an_effect_block_goes_to_the_country_itself`
- **gamefiles2-08** · medium · line 1562<br>
  `sent_by` omits senders in ideas, technologies and `on_action` `random_events`, without a marker<br>
  **Fixed.** The sender index ignored ideas, technologies, characters, special projects and `on_action` `random_events` lists. They are indexed now.<br>
  Test: `tests/regression/test_gamefiles2_events.py::test_senders_in_ideas_technologies_and_on_action_lists_are_found`
- **gamefiles1-21** · low · line 1565<br>
  Measured: first detailed lookup walks every definition (3.5 s, +370 MB); session peaks at 880 MB<br>
  **Fixed.** The sender index kept parse trees of every definition. It walks throw-away copies; the status-builds-index part belongs to service-24.<br>
  Test: `tests/regression/test_gamefiles2_events.py::test_the_sender_index_of_an_event_lookup_keeps_no_parse_trees`
- **gamefiles2-09** · low · line 1565<br>
  First detailed lookup of a focus, decision, scripted effect or event parses and retains every definition<br>
  **Fixed.** Looking up one decision built and kept the whole event-send index. `event_sends` walks only the requested definition.<br>
  Test: `tests/regression/test_gamefiles2_events.py::test_looking_up_one_small_decision_does_not_read_or_keep_the_whole_game`
- **gamefiles2-06** · medium · line 1589<br>
  `state_names` labels `random_list` weights (any "&lt;number&gt; = {") as states<br>
  **Fixed.** Weights of a `random_list` were read as state ids and given state names. Numeric keys directly under `random_list` are skipped.<br>
  Test: `tests/regression/test_gamefiles2_events.py::test_random_list_weights_are_not_named_as_states`
- **performance-12** · low · line 1633<br>
  First match="text" search keeps two extra copies of every definition until the game files change<br>
  **Fixed.** Text search cached a plain copy of every definition for good. The cache is gone; one file at a time is pre-filtered.<br>
  Test: `tests/regression/test_gamefiles2_events.py::test_a_text_search_keeps_no_copy_of_the_definitions_it_read`
- **security-14** · low · line 1690<br>
  Game-folder readers are quadratic or unbounded on unusual files (wiki HTML, defines, nesting, bitmap)<br>
  **Fixed.** Wiki tag stripping was quadratic and render recursed without bound. Linear stripping and a depth cap of 64; `DEFINE_LINE` and colour pairs lie elsewhere.<br>
  Test: `tests/regression/test_gamefiles2_rules.py::test_unusual_wiki_pages_and_deep_nesting_cost_time_in_proportion_to_their_size`
- **tolerance-22** · low · line 1704<br>
  `hoi4_lookup_game_data` with several keys: keys that match nothing are dropped without `not_found` or a note<br>
  **Fixed with the finding it names.** Same root cause as gamefiles2-11; `not_found` passes through the presenter.<br>
  Test: `tests/regression/test_gamefiles2_lookup.py::test_missing_batch_keys_reach_the_model_through_the_presenter`
- **gamefiles2-11** · medium · line 1725<br>
  A batch key that matches nothing is not reported by `hoi4_lookup_game_data`<br>
  **Fixed.** Keys of a batch that matched nothing vanished silently. New key `not_found` lists them and the skipped-files report is attached.<br>
  Test: `tests/regression/test_gamefiles2_lookup.py::test_a_batch_names_the_keys_that_matched_nothing`
- **claims1-15** · low · line 1737<br>
  `hoi4_lookup_game_data`: "batch keys: full text" fails above limit (default 10) and above 12 keys; complete exact-key answers are flagged as cut<br>
  **Fixed.** More than 12 exact keys fell back to names only and a complete answer was flagged cut. Exact-key rows are always detailed.<br>
  Test: `tests/regression/test_gamefiles2_lookup.py::test_more_than_twelve_exact_keys_are_detailed_and_a_complete_answer_is_not_flagged_cut`
- **gamefiles2-03** · medium · line 1737<br>
  Batch of exact keys returns names only when limit is below the key count; the response budget causes that<br>
  **Fixed.** A batch of exact keys lost its definitions when limit or the size budget cut rows. Detail is decided per query part by match rank.<br>
  Test: `tests/regression/test_gamefiles2_lookup.py::test_a_batch_keeps_its_definitions_when_limit_or_the_budget_cuts_rows`
- **gamefiles2-04** · medium · line 1740<br>
  Exact key gets no definition when three or more other definitions share its display name<br>
  **Fixed.** An exact key lost its definition when word matches of other definitions pushed the count over the threshold. Word matches are ignored for exact hits.<br>
  Test: `tests/regression/test_gamefiles2_lookup.py::test_the_exact_key_keeps_its_definition_among_namesakes`
- **gamefiles2-24** · medium · line 1782<br>
  `prerequisite_techs` merges every path parent with dependencies in one list documented as "what must be researched first"<br>
  **Open: needs the game.** Whether several prerequisite technologies are any-of or all-of is not settled without the game. Only a neutral `prerequisite_techs_note` was added.<br>
  Test: `tests/regression/test_gamefiles2_rules.py::test_several_prerequisite_technologies_are_not_presented_as_all_required`
- **gamefiles2-15** · low · line 1784<br>
  A technology listed only in `sub_technologies` is told "nothing has to be researched before it"<br>
  **Open: needs the game.** How a sub-technology unlocks is unverified. The confident "nothing before it" sentence is replaced by a neutral note for sub-technologies.<br>
  Test: `tests/regression/test_gamefiles2_rules.py::test_a_sub_technology_is_not_told_that_nothing_comes_before_it`
- **gamefiles2-16** · low · line 1809<br>
  offset continues only event, generic and documentation rows: a cut define cannot be continued, elsewhere offset is ignored silently<br>
  **Fixed.** Cut engine constants had no next offset and an offset that paged nothing was ignored silently. Defines page now; `offset_note` names an unused offset.<br>
  Test: `tests/regression/test_gamefiles2_paging.py::test_a_cut_engine_constant_continues_and_an_unused_offset_is_named`
- **gamefiles2-17** · low · line 1819<br>
  Lists inside a lookup row are cut without a marker (sends, `sends_events`, `state_names`, `custom_tooltips`, `enables_equipment`, `or_instead`, MIO bonus)<br>
  **Fixed.** Lists cut inside a row (state names, tooltips, placeholders, enabled equipment, sends) gave no total. Each cut list has `<field>_total`.<br>
  Test: `tests/regression/test_gamefiles2_lookup.py::test_a_list_cut_inside_a_row_carries_its_total`
- **regress2-12** · low · line 1819<br>
  Lookup rows cut sends, `sends_events`, `enables_equipment`, `also_needs` and `or_instead` without a total<br>
  **Fixed with the finding it names.** Same root cause as gamefiles2-17; `also_needs_total` and `or_instead_total` added in `focus_leads_to`.<br>
  Test: `tests/regression/test_gamefiles2_lookup.py::test_alternatives_and_other_prerequisites_of_a_next_focus_carry_their_total`
- **gamefiles2-12** · medium · line 1831<br>
  An event's description is not read from its desc field; option names stay raw localisation keys<br>
  **Fixed.** Event rows guessed description and option texts from key patterns. They are read from desc and option name fields; `description_note` when absent.<br>
  Test: `tests/regression/test_gamefiles2_events.py::test_an_event_row_reads_its_description_and_option_texts_from_its_own_fields`
- **protocol-21** · low · line 1878<br>
  `hoi4_lookup_game_data`: an offset past the end returns "" under "full definitions" with no signal<br>
  **Fixed.** An offset past the end returned an empty text that looked complete. The row now carries `<field>_offset_note`, `<field>_chars` and `<field>_offset`.<br>
  Test: `tests/regression/test_gamefiles2_paging.py::test_an_offset_past_the_end_says_so_instead_of_an_empty_full_definition`
- **claims1-05** · medium · line 1882<br>
  Lookup paging drops the text between the trimmed page end and the next offset: 0.25 is read as 25<br>
  **Fixed with the finding it names.** Same root cause as gamefiles2-01 (next offset not where the page ended).<br>
  Test: `tests/regression/test_gamefiles2_paging.py::test_a_number_at_the_page_boundary_is_not_cut_in_half`
- **gamefiles2-01** · medium · line 1882<br>
  Paging a long definition drops the characters between the page cut and `definition_next_offset`<br>
  **Fixed.** `next_offset` was computed from the uncut length, so characters between pages were dropped. It is now offset + length of the page returned.<br>
  Test: `tests/regression/test_gamefiles2_paging.py::test_pages_of_a_long_definition_join_to_the_whole_definition`
- **regress2-03** · medium · line 1882<br>
  Paging a long definition or documentation text drops the characters between the token cut and `offset+max_chars`<br>
  **Fixed with the finding it names.** Same root cause as gamefiles2-01; documentation and wiki text use the same paging helper.<br>
  Test: `tests/regression/test_gamefiles2_paging.py::test_pages_of_documentation_and_wiki_text_keep_every_word`
- **tolerance-01** · medium · line 1882<br>
  `hoi4_lookup_game_data`: following `definition_next_offset` loses text at every page boundary<br>
  **Fixed with the finding it names.** Same root cause as gamefiles2-01.<br>
  Test: `tests/regression/test_gamefiles2_paging.py::test_next_offset_is_where_the_page_ended_and_no_page_starts_inside_a_token`
- **gamefiles2-20** · low · line 1890<br>
  "no match (engine constants were searched as well)" is stated when a category filter kept them from being searched<br>
  **Fixed.** The no-match text claimed engine constants were searched when a category or file filter left them out. The text follows what was searched.<br>
  Test: `tests/regression/test_gamefiles2_lookup.py::test_engine_constants_are_said_to_be_searched_only_when_they_were`
- **regress2-16** · low · line 1890<br>
  Zero-hit lookup with a category filter claims "engine constants were searched as well"; they were not<br>
  **Fixed with the finding it names.** Same root cause as gamefiles2-20.<br>
  Test: `tests/regression/test_gamefiles2_lookup.py::test_a_filter_that_names_the_defines_file_does_not_claim_a_search_of_constants`
- **gamefiles2-10** · low · line 1904<br>
  A skipped definition is mentioned only when a lookup has no hit at all; match="text" never mentions it<br>
  **Fixed.** Hits hid the fact that a file of the same kind was skipped as unreadable. Lookups add `skipped_game_files` for files near the query.<br>
  Test: `tests/regression/test_gamefiles2_lookup.py::test_a_skipped_definition_is_mentioned_when_the_query_concerns_it`

## `src/hoi4_copilot/geography.py`

- **ingredients-16** · low · line 59<br>
  The 256 MiB provinces.bmp limit does not bound memory: a many-colour bitmap needs about 110 times its file size<br>
  **Fixed.** The scan kept every colour pair of the picture. It now keeps only pairs of known provinces, counts the rest and stops after 1,000,000 unknown border pixels. Same speed and result on a valid map.<br>
  Test: `tests/regression/test_ingredients_map.py::test_bitmap_of_unknown_colours_is_refused_within_bounded_memory`
- **ingredients-18** · low · line 66<br>
  No adjacency across the east-west map seam, now also for sea links; not listed in KNOWN-ISSUES.md<br>
  **Open: needs the game.** No change: whether provinces at the left and right map edge are adjacent in the game cannot be told without the real map.
- **ingredients-15** · low · line 157<br>
  One bad definition.csv row or a missing map file disables all map tools with 'map files unreadable: &lt;exception class&gt;'<br>
  **Fixed.** One bad colour field or a missing file gave "map files unreadable: &lt;class&gt;" and was flagged transient. Bad rows are skipped and counted; a missing file is named; only read errors are transient.<br>
  Test: `tests/regression/test_ingredients_map.py::test_damaged_definition_row_is_skipped_and_a_missing_map_file_is_named`
- **ingredients-13** · low · line 216<br>
  A provinces.bmp that yields zero links is accepted as a usable map; borders then state 'no border'<br>
  **Fixed.** A bitmap giving no land link (one colour, zero rows, sea only) was accepted and borders answered "no border". The map is now refused with a reason, so tools answer `MAP_UNAVAILABLE`.<br>
  Test: `tests/regression/test_ingredients_map.py::test_map_without_any_land_link_is_refused_instead_of_answering_no_border`
- **ingredients-20** · low · line 247<br>
  adjacencies.csv: a sea-sea row without a rule name, a blank type, or another letter case is dropped without a count<br>
  **Open: needs the game.** No change: which adjacencies.csv row kinds the installed file really holds (blank type, sea rows without a rule name, other letter case) must be seen first.
- **ingredients-12** · low · line 253<br>
  MapData.notes (adjacencies.csv missing) is written but no tool or status ever shows it<br>
  **Fixed.** MapData.notes was never shown. `hoi4_get_borders` now returns `map_notes` when the map has notes, and `hoi4_get_server_status` has a map block (read, available, reason, notes) that reads nothing.<br>
  Test: `tests/regression/test_ingredients_map.py::test_missing_adjacencies_file_is_said_in_the_border_answers_and_the_server_status`
