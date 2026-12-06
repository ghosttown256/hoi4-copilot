# Audit of 1.0.0: Routing, countries, save selection and status

Part of the [audit of version 1.0.0](../AUDIT-1.0.0.md). 91 findings on this page: 87 fixed, 2 open until someone checks them in the real game, 2 not changed or not confirmed.

Each entry gives the finding's number, its severity and the line in the file as it was in
version 1.0.0 (commit `7a7f226`), then the finding in one sentence, then what was done and the
test that now guards it. Tests are named as `file::function`; run one with
`python -m pytest "<that text>"`.

On this page:

- [`src/hoi4_copilot/__init__.py`](#srchoi4_copilot__init__py) (1)
- [`src/hoi4_copilot/serialize.py`](#srchoi4_copilotserializepy) (2)
- [`src/hoi4_copilot/service.py`](#srchoi4_copilotservicepy) (88)

## `src/hoi4_copilot/__init__.py`

- **hygiene-13** · low · line 1<br>
  Only 1 of 25 code files carries a copyright/licence line, and the separately imported skill ZIP has no licence or copyright text at all<br>
  **Fixed.** Every module in src/ and scripts/ and both installer starters carry the two-line licence notice.

## `src/hoi4_copilot/serialize.py`

- **surface-04** · medium · line 20<br>
  Known-empty lists are dropped while the model is told that a missing key means unknown, never zero<br>
  **Fixed.** compact() dropped every empty list. Empty lists are now kept; only None and empty objects are dropped. A country without a diplomacy block is marked `layout_present` false and reports no justification list.<br>
  Test: `tests/regression/test_surfaceA_budget.py::test_lists_the_save_shows_to_be_empty_are_sent` · `tests/regression/test_service_answers.py::test_a_country_without_a_diplomacy_block_does_not_report_that_it_justifies_nothing`
- **claims1-22** · low · line 21<br>
  Empty lists are dropped, so "none" reads as "unknown" under the instruction "A missing key means unknown"<br>
  **Fixed with the finding it names.** Same root cause as surface-04. The lists their builders dropped are sent empty when the save shows none: split states, closed straits; an answer without law options carries `laws_note`.<br>
  Test: `tests/regression/test_surfaceA_budget.py::test_an_empty_list_is_kept_and_an_unknown_value_is_dropped` · `tests/regression/test_intel2_coverage.py::test_no_closed_strait_is_an_empty_list_and_an_unjudged_strait_leaves_it_out` · `tests/regression/test_intel6_theatres.py::test_no_split_state_is_an_empty_list_when_province_control_is_saved`

## `src/hoi4_copilot/service.py`

- **service-17** · low · line 39<br>
  `more_matches` counts states twice, and `query_note` says "ask again for the rest" without naming them<br>
  **Fixed.** `more_matches` counted states twice and the note named nothing. States are counted once, `more_matches_states` names them, the note says how to ask for them.<br>
  Test: `tests/regression/test_service_states.py::test_states_left_out_are_counted_once_and_named`
- **service-11** · medium · line 41<br>
  A fuzzy state guess is answered as fact: no note, no lead over the runner-up, ties go to the higher state id<br>
  **Fixed.** A fuzzy state guess was returned as fact. A guess is named in a note (`read_as`), needs a clear lead over the runner-up, and a tie is reported as not found.<br>
  Test: `tests/regression/test_service_states.py::test_a_state_typo_is_announced_and_a_tie_is_not_answered`
- **tolerance-04** · medium · line 41<br>
  State names: a fuzzy match replaces the state asked for, with no note and no `not_found`<br>
  **Fixed.** A fuzzy match could replace the state asked for with its opposite (North for South). Opposite direction words score zero and the term is reported as not found.<br>
  Test: `tests/regression/test_service_states.py::test_a_state_with_the_opposite_direction_is_not_substituted`
- **hygiene-07** · low · line 56<br>
  No CONTRIBUTING, security policy, code of conduct or issue/PR templates; no document or error text says where to report a fault<br>
  **Fixed.** Fault messages say where to report a bug. SECURITY.md, an issue template and the project URLs in pyproject.toml were added. A code of conduct is left to the maintainer.<br>
  Test: `tests/regression/test_service_status.py::test_fault_messages_say_where_to_report_them`
- **invariants-09** · medium · line 75<br>
  Cut lists: several carry no marker, others only a bare total; `lists_cut` and its note cover one shape only<br>
  **Fixed.** `cut_lists` now reports every list shorter than its total, opinions and sea regions included. The army-theatre orders list is marked in intelligence.py under finding regress1-03.<br>
  Test: `tests/regression/test_service_answers.py::test_a_list_shorter_than_its_total_is_reported_as_cut`
- **tolerance-03** · medium · line 93<br>
  Country names: one shared word carries the fuzzy match, so a qualifier or demonym selects another country<br>
  **Fixed.** Same matcher: a qualifier or demonym no longer selects another country. Common demonyms (British, French, German and others) were added to the everyday names.<br>
  Test: `tests/regression/test_service_countries.py::test_a_shared_adjective_or_demonym_never_selects_another_country`
- **ingredients-14** · low · line 117<br>
  A loaded save keeps its first MapData: changed map files are ignored until the save file changes<br>
  **Fixed.** A cached save kept its first map data. Each call compares the game, name and map sources and rebuilds the view when one changed, also after a broken map is repaired.<br>
  Test: `tests/regression/test_service_status.py::test_changed_game_files_reach_the_save_tools_without_a_new_save`
- **regress2-08** · low · line 117<br>
  A changed game file reaches `hoi4_lookup_game_data` but not the save tools until the save file changes<br>
  **Fixed.** A changed game file reached lookups but not the save tools. Both now read the same current data.<br>
  Test: `tests/regression/test_service_status.py::test_changed_game_files_reach_the_save_tools_without_a_new_save`
- **service-12** · low · line 117<br>
  Game rules and state names are frozen per cached save: after a game file changes, lookup and the save tools disagree<br>
  **Fixed.** Game rules and state names were frozen per cached save, so lookup and save tools could disagree. The cached view is rebuilt when its sources change.<br>
  Test: `tests/regression/test_service_status.py::test_changed_game_files_reach_the_save_tools_without_a_new_save`
- **service-04** · medium · line 138<br>
  Name resolution treats every tag in the save as an existing country: "Spain" and "Russia" resolve to landless tags<br>
  **Fixed.** A name could resolve to a landless tag that shares it. A name now prefers the country that owns a state; a landless choice is said in a note.<br>
  Test: `tests/regression/test_service_countries.py::test_a_name_prefers_the_country_that_owns_a_state`
- **service-01** · medium · line 142<br>
  Fuzzy country match answers with another country that shares an adjective (Nationalist China -&gt; Nationalist Spain)<br>
  **Fixed.** One shared word decided the fuzzy match. The worst query word now decides, so Nationalist China no longer resolves to Nationalist Spain; no match gives `COUNTRY_NOT_FOUND`.<br>
  Test: `tests/regression/test_service_countries.py::test_a_shared_adjective_or_demonym_never_selects_another_country`
- **tolerance-24** · low · line 143<br>
  `COUNTRY_NOT_FOUND`: "The UK", "the US", "U.S.A." get no candidate; "enemy", "allies" get unrelated ones<br>
  **Fixed.** Everyday names are normalised (article, dots, case), so The UK, the US and U.S.A. resolve. Candidates need a score of 0.6, so words like enemy get none.<br>
  Test: `tests/regression/test_service_countries.py::test_everyday_names_with_an_article_or_dots_resolve_and_plain_words_get_no_candidates`
- **tolerance-07** · low · line 174<br>
  `hoi4_lookup_game_data`: offset is silently ignored on cut lists and text search; past the end it returns an empty definition<br>
  **Fixed with the finding it names.** Same root cause as regress3-09 (offset ignored without a word); fixed there.<br>
  Test: `tests/regression/test_service_lookup.py::test_an_offset_that_cannot_be_used_is_said_so`
- **claims1-18** · low · line 182<br>
  kind="doctrine" with match="text" searches every kind; other kinds can push the doctrine out of the answer<br>
  **Fixed with the finding it names.** Same root cause as gamefiles2-05; fixed there.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_text_search_for_doctrines_returns_doctrines_only`
- **gamefiles2-05** · medium · line 182<br>
  kind="doctrine" with match="text" searches every kind instead of the doctrine kinds<br>
  **Fixed.** kind=doctrine with match=text dropped the kind filter and searched every kind. Text search now covers the three doctrine kinds only.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_text_search_for_doctrines_returns_doctrines_only`
- **regress3-02** · medium · line 182<br>
  `hoi4_lookup_game_data(kind="doctrine`", match="text") searches every kind and can return no doctrine at all<br>
  **Fixed with the finding it names.** Same root cause as gamefiles2-05 (kind filter dropped on text search); fixed there.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_text_search_for_doctrines_returns_doctrines_only`
- **regress3-09** · low · line 182<br>
  `hoi4_lookup_game_data` accepts offset and silently ignores it for match="text" and for doctrine rows<br>
  **Fixed.** offset was ignored silently on text search and on cut doctrine rows. A note now says when offset was not used, or that it is at or past the end.<br>
  Test: `tests/regression/test_service_lookup.py::test_an_offset_that_cannot_be_used_is_said_so`
- **service-15** · medium · line 182<br>
  `hoi4_lookup_game_data`: kind="doctrine" with match="text" searches every kind, and other kinds push the doctrines out of the answer<br>
  **Fixed with the finding it names.** Same root cause as gamefiles2-05; fixed there.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_text_search_for_doctrines_returns_doctrines_only`
- **tolerance-06** · medium · line 182<br>
  `hoi4_lookup_game_data`: kind="doctrine" with match="text" drops the kind filter and searches every kind<br>
  **Fixed with the finding it names.** Same root cause as gamefiles2-05; fixed there.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_text_search_for_doctrines_returns_doctrines_only`
- **invariants-16** · low · line 190<br>
  Save without a usable player: error advises omitting the tag that was omitted, and rule lookups fail<br>
  **Fixed.** A save without a usable player told the caller to omit the tag it had omitted, and rule lookups failed. The error is `NO_PLAYER_IN_SAVE`; lookups work without a player.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_save_without_a_player_still_answers_rule_lookups_and_asks_for_a_tag`
- **service-18** · low · line 190<br>
  Save without a usable player: default calls are told to "omit it", and the rules lookup fails too<br>
  **Fixed with the finding it names.** Same root cause as invariants-16 (save without a usable player); fixed there.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_save_without_a_player_still_answers_rule_lookups_and_asks_for_a_tag`
- **claims1-14** · low · line 193<br>
  `hoi4_lookup_game_data(tag=X`) labels country X's progress `completed_by_player` / `researched_by_player` and never names X<br>
  **Fixed with the finding it names.** Same root cause as invariants-07 (progress labelled as the player's); fixed there.<br>
  Test: `tests/regression/test_service_lookup.py::test_progress_of_another_country_is_not_labelled_as_the_players`
- **invariants-07** · medium · line 193<br>
  `hoi4_lookup_game_data(tag=X`) reports X's progress under "...`_by_player`" keys and never names X<br>
  **Fixed.** Another country's progress was labelled `*_by_player`. `progress_of` names the country; `*_player` keys are used for the saved player only, `*_by_country` keys otherwise.<br>
  Test: `tests/regression/test_service_lookup.py::test_progress_of_another_country_is_not_labelled_as_the_players`
- **service-14** · low · line 193<br>
  Lookup keys ...`_by_player` hold the tag country's progress and the answer never names that country; data.player differs from save.player<br>
  **Fixed.** Same fix; wars, states and borders answers also gain a country key and data.player is always the saved player.<br>
  Test: `tests/regression/test_service_lookup.py::test_progress_of_another_country_is_not_labelled_as_the_players`
- **claims1-20** · low · line 219<br>
  Every `hoi4_lookup_game_data` answer carries the absolute game folder path (home folder name on macOS/Linux)<br>
  **Fixed.** `game_dir` is sent with debug only; a regression test guards it.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **docs-08** · medium · line 219<br>
  `hoi4_lookup_game_data` returns the absolute game folder; ARCHITECTURE says reports omit install paths<br>
  **Fixed.** `game_dir` is sent with debug only.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **gamefiles1-12** · low · line 219<br>
  Every lookup result carries the absolute game folder path, against the documented data contract<br>
  **Fixed.** `game_dir` is sent with debug only.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **gamefiles2-18** · low · line 219<br>
  Every `hoi4_lookup_game_data` answer carries the absolute installation path (`game_dir`), against the documented data contract<br>
  **Fixed.** `game_dir` is sent with debug only.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **invariants-17** · low · line 219<br>
  Every rule lookup returns the absolute game folder path; ARCHITECTURE.md says reports omit installation paths<br>
  **Fixed.** `game_dir` is sent with debug only.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **platforms-24** · low · line 219<br>
  Every `hoi4_lookup_game_data` result carries the absolute game folder path, including the OS login name<br>
  **Fixed.** `game_dir` is sent with debug only.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **protocol-04** · low · line 219<br>
  Every `hoi4_lookup_game_data` result carries the absolute game folder path; docs say reports omit it<br>
  **Fixed.** `game_dir` is sent with debug only.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **reading-22** · low · line 219<br>
  Tool results and errors carry absolute local paths; ARCHITECTURE.md says installation-path fields are omitted<br>
  **Fixed.** Lookup results already sent `game_dir` with debug only; errors and log results now also leave out absolute paths.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **regress3-13** · low · line 219<br>
  Every `hoi4_lookup_game_data` answer carries the absolute game folder path (home folder, account name), against ARCHITECTURE.md<br>
  **Fixed.** `game_dir` is sent with debug only.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **security-06** · medium · line 219<br>
  Lookup results and error texts carry absolute home paths (OS account name), against ARCHITECTURE.md<br>
  **Fixed.** Error texts carried absolute home paths. `SAVE_READ_FAILED` and log errors now name the file only, with the system reason.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **service-13** · low · line 219<br>
  `hoi4_lookup_game_data` sends the absolute game folder in every answer; ARCHITECTURE.md says installation paths are omitted<br>
  **Fixed.** `game_dir` is sent with debug only.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **surface-13** · low · line 219<br>
  Every `hoi4_lookup_game_data` answer carries the absolute game folder; the data contract says reports omit installation paths<br>
  **Fixed.** `game_dir` is sent with debug only.<br>
  Test: `tests/regression/test_service_lookup.py::test_a_rule_lookup_does_not_return_the_installation_path`
- **claims2-14** · low · line 230<br>
  `hoi4_get_server_status` reads `save_as_binary` more strictly than the configure-text-saves command<br>
  **Fixed.** Status already reads `save_as_binary` through the settings reader the configure command uses; a regression test guards it.<br>
  Test: `tests/regression/test_service_status.py::test_status_reads_save_as_binary_as_the_settings_command_does`
- **reading-10** · low · line 230<br>
  `hoi4_get_server_status` reads `save_as_binary` with a narrower pattern than configure-text-saves: quoted, upper-case or mid-line values show as 'not explicitly set', also after --apply<br>
  **Fixed.** Status already accepts quoted and upper-case values through the shared settings reader.<br>
  Test: `tests/regression/test_service_status.py::test_status_reads_save_as_binary_as_the_settings_command_does`
- **security-10** · low · line 230<br>
  `hoi4_get_server_status` needs 72 s on a 256 KiB settings.txt of line breaks (quadratic regex)<br>
  **Fixed.** The settings reader is linear; a regression test reads 256 KiB of blank lines with a time bound.<br>
  Test: `tests/regression/test_service_status.py::test_status_is_fast_on_a_settings_file_of_blank_lines`
- **claims2-15** · low · line 233<br>
  `hoi4_get_server_status` hides the config in effect: rejected `HOI4_GAME_DIR`, ignored tool names, budget<br>
  **Fixed.** Status now shows a rejected `HOI4_GAME_DIR` and tools.configured. Ignored tool names and the budget in force come from present.py (findings surface-20, security-16).<br>
  Test: `tests/regression/test_service_status.py::test_status_shows_a_rejected_game_folder_and_what_an_accepted_one_holds`
- **hygiene-10** · low · line 233<br>
  Server status returns absolute local paths (containing the OS account name) to the model although ARCHITECTURE says installation-path fields are omitted<br>
  **Fixed.** Status paths under the home folder are written as \~/... unless debug is asked for.<br>
  Test: `tests/regression/test_service_status.py::test_status_writes_the_home_folder_as_a_tilde`
- **service-05** · low · line 233<br>
  `hoi4_get_server_status` reports `game_files` found:true for an unusable game folder and hides a rejected `HOI4_GAME_DIR`<br>
  **Fixed.** Status said game files were found for an unusable folder. It shows the rejected `HOI4_GAME_DIR` with the reason, the folders present and the definitions indexed.<br>
  Test: `tests/regression/test_service_answers.py::test_rules_missing_from_the_game_folder_are_unknown_not_zero`
- **service-24** · low · line 233<br>
  First `hoi4_get_server_status` / hoi4://status / doctor builds the whole game index under the service lock; real cost unknown<br>
  **Open: needs the game.** Status no longer holds the service lock and skips the index when it is busy; the cold start time on a real installation is still unmeasured.
- **security-13** · low · line 238<br>
  Log and settings reading follows symbolic links out of the data folder; save reading refuses links<br>
  **Fixed.** Settings and log reading followed links out of the data folder. A link that resolves outside it is refused and listed under `not_read`.<br>
  Test: `tests/regression/test_service_status.py::test_links_out_of_the_data_folder_are_not_followed`
- **service-19** · low · line 240<br>
  `hoi4_read_logs` reports an unreadable logs folder as "no log files" (Python 3.14 and later)<br>
  **Fixed.** An unreadable logs folder was reported as no log files. available:false is kept for a missing file only; other failures give the system reason.<br>
  Test: `tests/regression/test_service_status.py::test_an_unreadable_file_gives_the_reason_without_the_absolute_path`
- **service-20** · low · line 243<br>
  `hoi4_read_logs` follows a symlink out of the HOI4 data folder and returns the target file's tail<br>
  **Fixed.** `hoi4_read_logs` returned the tail of a file reached through a link out of the data folder. Such links are refused.<br>
  Test: `tests/regression/test_service_status.py::test_links_out_of_the_data_folder_are_not_followed`
- **security-25** · low · line 251<br>
  What real game.log / system.log / error.log tails hand to the model (home paths, account or player names) is unchecked<br>
  **Open: needs the game.** Not changed: log tails are sent as the game wrote them. Whether they hold home paths or account names needs real log files.
- **protocol-11** · low · line 261<br>
  Status, save listing and log tails cannot answer while another call parses a save<br>
  **Fixed.** Status, save list and log tails waited for the service lock while a save was parsed. Diagnostic tools now run outside the lock.<br>
  Test: `tests/regression/test_service_status.py::test_a_diagnostic_tool_answers_while_a_save_is_parsed`
- **reading-23** · low · line 273<br>
  Service.invoke / CLI "call" with an unknown tool name answers `NO_SAVES` (or another save error) instead of `UNKNOWN_TOOL`<br>
  **Fixed.** An unknown tool name answered `NO_SAVES`. invoke checks the name before any save is read and answers `UNKNOWN_TOOL`.<br>
  Test: `tests/regression/test_service_status.py::test_an_unknown_tool_is_reported_before_any_save_is_read`
- **service-22** · low · line 273<br>
  CLI "call" bypasses name and argument checks: unknown tool answers `NO_SAVES`, mistyped arguments are ignored, a string for a list is read per letter<br>
  **Fixed.** Direct calls skipped name and argument checks. invoke rejects unknown tools, unknown arguments and wrong types before loading anything.<br>
  Test: `tests/regression/test_service_status.py::test_a_wrong_argument_on_a_direct_call_is_an_argument_error`
- **claims1-21** · low · line 292<br>
  Briefing is flagged "Some lists were cut" for the researched-technology list; at limit 20 it still says to raise the limit<br>
  **Fixed.** The researched-technology sample tripped the cut note. It is marked as a sample (`more_in`), and the note advises a higher limit only when one is possible.<br>
  Test: `tests/regression/test_service_answers.py::test_the_cut_note_offers_a_higher_limit_only_when_one_is_possible`
- **invariants-13** · low · line 292<br>
  Every briefing carries the complete factory summary twice: in metrics and again in `summary.factory_summary`<br>
  **Fixed.** The briefing sent the factory summary twice. It is sent once under `summary.factory_summary` and `metrics.factories_in` points to it.<br>
  Test: `tests/regression/test_service_answers.py::test_the_briefing_carries_the_factory_summary_once`
- **invariants-24** · low · line 292<br>
  Briefing gives the division mix keyed by raw save template ids; the template names are nowhere in the answer<br>
  **Fixed.** The division mix was keyed by raw template ids. The briefing now gives the template names with their counts.<br>
  Test: `tests/regression/test_service_answers.py::test_the_briefing_names_the_templates_of_the_division_mix`
- **performance-10** · low · line 292<br>
  `hoi4_get_campaign_briefing` sends the whole factory summary twice (metrics and `summary.factory_summary`)<br>
  **Fixed with the finding it names.** Same root cause as invariants-13 (factory summary sent twice); fixed there.<br>
  Test: `tests/regression/test_service_answers.py::test_the_briefing_carries_the_factory_summary_once`
- **invariants-20** · low · line 301<br>
  Briefing with a `previous_save` that cannot be compared returns an error instead of the briefing<br>
  **Not confirmed.** The errors are the documented behaviour: an older save is never substituted.
- **surface-19** · low · line 309<br>
  State lists are refused above 200 characters, which neither description states; the logistics error does not say why<br>
  **Fixed.** State lists were refused above 200 characters. The limit is 1,000 characters and 12 terms; terms beyond that are listed under `not_processed` and the error states the limit.<br>
  Test: `tests/regression/test_service_states.py::test_twelve_state_names_are_not_refused_for_their_length`
- **intel5-21** · low · line 318<br>
  `hoi4_get_resources` blames the resource name ('no resource named X ... omit resource to list them all') when the country has no resource ledger at all<br>
  **Fixed.** With no resource ledger in the save the answer blamed the resource name. It now says the save holds no ledger for that country.<br>
  Test: `tests/regression/test_service_answers.py::test_a_missing_resource_ledger_is_not_a_wrong_resource_name`
- **service-16** · low · line 318<br>
  `hoi4_get_resources` says "no resource named X" when the save holds no resource ledger at all<br>
  **Fixed with the finding it names.** Same root cause as intel5-21 (missing resource ledger blamed on the name); fixed there.<br>
  Test: `tests/regression/test_service_answers.py::test_a_missing_resource_ledger_is_not_a_wrong_resource_name`
- **service-10** · medium · line 322<br>
  `hoi4_get_sea_control` cuts regions with only a bare total and silently drops region terms that match nothing<br>
  **Fixed.** Sea regions were cut with a bare total and unmatched region terms vanished. The answer carries returned, truncated and `not_found`.<br>
  Test: `tests/regression/test_service_answers.py::test_a_list_shorter_than_its_total_is_reported_as_cut`
- **actions-21** · low · line 351<br>
  'no decision category matched' is returned when the category matched but is not visible at the saved date<br>
  **Fixed.** The match note was derived from the number of shown decisions. It is now derived from the categories that matched the name.<br>
  Test: `tests/regression/test_service_answers.py::test_an_existing_category_is_not_answered_as_no_category_matched`
- **claims1-13** · low · line 351<br>
  A decision category that exists but is closed to the country is answered with "no decision category matched"<br>
  **Fixed.** A category closed to the country got the wrong-name message. It now gets the matched-but-hidden text; `not_visible_yet` names the failing rule when present.<br>
  Test: `tests/regression/test_service_answers.py::test_an_existing_category_is_not_answered_as_no_category_matched`
- **service-02** · medium · line 351<br>
  `hoi4_get_available_actions` says "no decision category matched" for a category that matched but shows no decision yet<br>
  **Fixed.** A category that matched but shows no decision was answered as no category matched. The answer lists `matched_categories` and says why nothing is shown.<br>
  Test: `tests/regression/test_service_answers.py::test_an_existing_category_is_not_answered_as_no_category_matched`
- **regress3-17** · low · line 356<br>
  include="laws" returns only the tag and the legend when laws cannot be evaluated: no laws key, no reason<br>
  **Fixed.** include=laws returned only tag and legend when laws could not be evaluated. `laws_note` now gives the reason and decisions.note says unknown, not zero.<br>
  Test: `tests/regression/test_service_answers.py::test_rules_missing_from_the_game_folder_are_unknown_not_zero`
- **actions-20** · low · line 357<br>
  Legend misdescribes `failed_total` / `unknown_total`, and the per-category truncation marker `hidden` is never defined<br>
  **Fixed.** Legend rewritten: `failed_total` and `unknown_total` are the full counts when the list is cut, and hidden on a category is defined.<br>
  Test: `tests/regression/test_service_answers.py::test_the_legend_defines_failed_total_and_hidden`
- **tolerance-17** · low · line 367<br>
  `hoi4_compare_countries`: several spellings of one country give repeated rows and use up the limit of 12<br>
  **Fixed.** Several spellings of one country gave repeated rows and used up the limit of 12. Tags are de-duplicated after resolving, with a note.<br>
  Test: `tests/regression/test_service_countries.py::test_spellings_of_one_country_are_compared_once`
- **regress3-19** · low · line 386<br>
  `hoi4_list_countries` rows carry an exists flag (owns a state) that the description does not list<br>
  **Not confirmed.** No document contradicts the flag.
- **claims2-19** · low · line 391<br>
  `hoi4_list_countries` silently drops comma terms after the 50th and can say "no exact or close match"<br>
  **Fixed.** Comma terms after the 50th were dropped silently. Every term is searched and terms that match nothing are listed under `not_found`.<br>
  Test: `tests/regression/test_service_countries.py::test_a_comma_list_searches_every_term_and_tolerates_a_typo`
- **regress3-11** · low · line 391<br>
  `hoi4_list_countries` silently drops comma-list terms beyond 50: asked tags vanish or the answer is "no exact or close match"<br>
  **Fixed.** Same cut: asked tags beyond the 50th term vanished or the answer said no match. All terms are processed; the row limit alone cuts, with a marker.<br>
  Test: `tests/regression/test_service_countries.py::test_a_comma_list_searches_every_term_and_tolerates_a_typo`
- **service-23** · low · line 391<br>
  `hoi4_list_countries`: comma terms beyond the 50th vanish without a marker, and comma lists get no typo tolerance despite "no exact or close match"<br>
  **Fixed.** Comma lists had no typo tolerance and no marker for dropped terms. Each term now goes through the same resolver as a single query.<br>
  Test: `tests/regression/test_service_countries.py::test_a_comma_list_searches_every_term_and_tolerates_a_typo`
- **claims2-08** · low · line 403<br>
  `hoi4_list_countries` does not put an exact tag first: query 'GER' lists Algeria and Niger before GER; limit 1 returns Algeria<br>
  **Fixed.** An exact tag was sorted among fuzzy name matches. The exact tag is now the first row, so limit 1 returns it.<br>
  Test: `tests/regression/test_service_countries.py::test_an_exact_tag_is_the_first_row_of_the_country_list`
- **service-03** · low · line 403<br>
  `hoi4_list_countries` does not know the everyday names all other tools resolve, yet error help sends the model to it<br>
  **Fixed.** List tool and country arguments now share one resolver, so the error help that points to `hoi4_list_countries` leads to an answer.<br>
  Test: `tests/regression/test_service_countries.py::test_the_country_list_finds_every_name_the_country_arguments_accept`
- **tolerance-02** · medium · line 403<br>
  `hoi4_list_countries` misses the everyday names all other tools accept, though country errors point to it<br>
  **Fixed.** `hoi4_list_countries` searched tags and saved names only. It now resolves each term the way every country argument does, so everyday names are found.<br>
  Test: `tests/regression/test_service_countries.py::test_the_country_list_finds_every_name_the_country_arguments_accept`
- **claims2-09** · low · line 407<br>
  `hoi4_list_countries` does not know the everyday names other tools accept and offers Poland for 'England'<br>
  **Fixed.** England was answered with Poland by letter similarity. The shared resolver answers ENG and weak look-alikes are no longer offered.<br>
  Test: `tests/regression/test_service_countries.py::test_the_country_list_finds_every_name_the_country_arguments_accept`
- **claims2-01** · medium · line 452<br>
  `hoi4_get_campaign_history`: limit counts files examined, so saves of other campaigns crowd out the campaign<br>
  **Fixed.** limit counted files examined. It now counts saves of the selected campaign; up to 16 files are scanned and `other_campaign_files` says how many were passed over.<br>
  Test: `tests/regression/test_service_history.py::test_limit_counts_saves_of_the_campaign_not_files`
- **invariants-04** · medium · line 452<br>
  `hoi4_get_campaign_history`: skipped files use up the limit, the selected save can be missing, no "more" marker<br>
  **Fixed.** Skipped files used up the limit and the selected save could be missing. The selected save is always a row; truncated and `not_examined` mark a cut history.<br>
  Test: `tests/regression/test_service_history.py::test_limit_counts_saves_of_the_campaign_not_files`
- **protocol-02** · medium · line 452<br>
  `hoi4_get_campaign_history` evicts the newest save from the cache; re-parsing inflates resident memory \~9x<br>
  **Fixed.** History evicted the newest save from the two-save cache, so it was parsed again. The selected save stays cached; an older file's identity is remembered per fingerprint.<br>
  Test: `tests/regression/test_service_history.py::test_history_keeps_the_selected_save_cached_and_two_saves_at_most`
- **protocol-07** · low · line 452<br>
  `hoi4_get_campaign_history`: limit counts files examined, not campaign saves, and nothing says older saves exist<br>
  **Fixed.** Nothing said that older saves exist. `not_examined` and a note now say how many files were not looked at.<br>
  Test: `tests/regression/test_service_history.py::test_limit_counts_saves_of_the_campaign_not_files`
- **protocol-08** · low · line 452<br>
  `hoi4_get_campaign_history(save_name=`...): the save header names a file that is not among the rows<br>
  **Fixed.** The selected save is a row of its own history.<br>
  Test: `tests/regression/test_service_history.py::test_the_selected_save_is_a_row_of_its_own_history`
- **service-06** · medium · line 452<br>
  `hoi4_get_campaign_history`: limit counts newest files, not saves of this campaign; nothing says more exist<br>
  **Fixed.** Covered by its test; the remaining limit behaviour was changed under claims2-01.<br>
  Test: `tests/regression/test_service_history.py::test_limit_counts_saves_of_the_campaign_not_files`
- **claims2-21** · low · line 454<br>
  `hoi4_get_campaign_history` evicts the selected (newest) save from the cache, so the next ordinary call parses it again<br>
  **Fixed with the finding it names.** Same root cause as protocol-02 (history evicted the selected save from the cache); fixed there.<br>
  Test: `tests/regression/test_service_history.py::test_history_keeps_the_selected_save_cached_and_two_saves_at_most`
- **service-07** · low · line 454<br>
  `hoi4_get_campaign_history` evicts the selected save from the cache; the next call parses it again<br>
  **Fixed with the finding it names.** Same root cause as protocol-02; fixed there.<br>
  Test: `tests/regression/test_service_history.py::test_history_keeps_the_selected_save_cached_and_two_saves_at_most`
- **regress3-15** · low · line 455<br>
  `hoi4_get_campaign_history` trends a pair of saves that `hoi4_compare_saves` rejects as `CAMPAIGN_MISMATCH` (mods/DLC lists)<br>
  **Fixed.** History trended pairs of saves that `hoi4_compare_saves` rejects. History now asks the comparison rule itself, so both tools agree on what one campaign is.<br>
  Test: `tests/regression/test_service_history.py::test_history_and_comparison_agree_on_what_one_campaign_is`
- **protocol-22** · low · line 457<br>
  Compare and history results carry the full provenance record (SHA-256 included) without debug<br>
  **Fixed.** Compare and history rows carried sha256, mtime and storage fields without debug. Those provenance-only fields are sent with debug only; a readable age is added.<br>
  Test: `tests/regression/test_service_history.py::test_rows_that_name_a_save_carry_no_file_fingerprint`
- **claims2-13** · low · line 472<br>
  Raw block tools read only the first of several same-named country blocks and do not say so<br>
  **Fixed.** Raw block tools read the first of several same-named blocks silently. The answer gives `blocks_with_this_name` and a note; section="name#2" reads the others.<br>
  Test: `tests/regression/test_service_answers.py::test_a_repeated_block_name_is_announced_and_every_block_can_be_read`
- **tolerance-21** · low · line 477<br>
  Errors bypass the response budget: `SECTION_NOT_FOUND` and `INVALID_FIELDS` echo the input in full<br>
  **Fixed.** `SECTION_NOT_FOUND` echoed the caller's text in full; it is cut to 60 characters. `INVALID_FIELDS` is capped in present.py under finding surface-18.<br>
  Test: `tests/regression/test_service_status.py::test_an_error_echoes_at_most_a_short_piece_of_the_callers_text`
- **service-08** · low · line 482<br>
  `hoi4_inspect_country_section` cannot return a page when `HOI4_MAX_RESPONSE_CHARS` is below about 8,700<br>
  **Fixed with the finding it names.** Root cause is the fixed page size in present.py, fixed there under surface-07. The service accepts `page_chars` from 200 to 8,000, so a smaller page can be asked for.<br>
  Test: `tests/regression/test_service_answers.py::test_a_raw_page_can_be_made_smaller`
- **regress3-10** · low · line 503<br>
  "Some lists were cut ... ask again with a higher limit" is said when a higher limit cannot help<br>
  **Fixed.** The cut note advised a higher limit at the maximum or when the budget did the cutting. The note follows the tool's range; present.py flags budget cuts (one line).<br>
  Test: `tests/regression/test_service_answers.py::test_the_cut_note_offers_a_higher_limit_only_when_one_is_possible`
- **service-09** · low · line 514<br>
  Bad arguments and server faults are reported as `UNRECOGNIZED_LAYOUT`, a problem with the save<br>
  **Fixed.** Bad arguments and server faults were reported as `UNRECOGNIZED_LAYOUT`. Only save reading maps to layout or IO errors; argument faults are `INVALID_ARGUMENTS`, shaping faults `INTERNAL_ERROR`.<br>
  Test: `tests/regression/test_service_states.py::test_a_digit_that_is_not_a_number_is_a_state_that_was_not_found`
