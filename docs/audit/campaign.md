# Audit of 1.0.0: Campaign answers

Part of the [audit of version 1.0.0](../AUDIT-1.0.0.md). 198 findings on this page: 166 fixed, 27 open until someone checks them in the real game, 5 not changed or not confirmed.

Each entry gives the finding's number, its severity and the line in the file as it was in
version 1.0.0 (commit `7a7f226`), then the finding in one sentence, then what was done and the
test that now guards it. Tests are named as `file::function`; run one with
`python -m pytest "<that text>"`.

## `src/hoi4_copilot/intelligence.py`

- **intel1-12** · low · line 129<br>
  `average_efficiency` gives the mean of all saved slots for a line with 0 working factories<br>
  **Fixed.** `average_efficiency` averaged every slot for a line with 0 working factories. A known count of 0 or less now gives None (no `avg_efficiency_pct` on the line).<br>
  Test: `tests/regression/test_intel1_production.py::test_line_without_a_working_factory_has_no_average_efficiency`
- **intel1-20** · low · line 141<br>
  `order_kind` labels an order from its postfix text before its numeric type: a type-2 order is reported as offensive or `area_defense`<br>
  **Open: needs the game.** `order_kind` unchanged: the postfix text still wins over the numeric order type.
- **intel1-13** · low · line 166<br>
  `PRODUCTION_FIELD_NOTES` contradicts the data it is sent with (Owned / From occupation; `speed_cost_ratio`)<br>
  **Fixed.** `field_notes.speed_cost_ratio` promised units per day against the evidence text; reworded. The `construction_panel` sentence now matches `tooltip_lines` (see intel3-09).<br>
  Test: `tests/regression/test_intel1_production.py::test_speed_cost_ratio_note_does_not_promise_units_per_day`
- **intel3-09** · low · line 166<br>
  `field_notes.construction_panel` and `panel_owned.tooltip_lines` give opposite meanings for the game's Owned / From occupation lines<br>
  **Fixed.** The field note gave the opposite Owned / From occupation split to `tooltip_lines` and SKILL.md. Note rewritten to the code's split. Audit test asserted the old sentence; replaced.<br>
  Test: `tests/regression/test_intel1_production.py::test_construction_panel_note_describes_the_tooltip_lines_the_answer_holds`
- **performance-08** · low · line 208<br>
  Design statistics are computed for every modular design of every country on first use of each save<br>
  **Fixed.** equipment() computed statistics for every modular design in the save. It now keeps the index only; production() computes them for the rows it returns, cached per design.<br>
  Test: `tests/regression/test_intel1_production.py::test_design_statistics_are_computed_only_for_the_designs_an_answer_shows`
- **intel1-21** · low · line 229<br>
  `combat_width` is the plain sum of base battalion widths from common/units; no modifier is read and no note says so<br>
  **Fixed.** `combat_width` was an unmarked base sum. The templates section now carries `combat_width_note` (base widths; technology and doctrine changes not applied). Key not renamed.<br>
  Test: `tests/regression/test_intel1_production.py::test_template_combat_width_is_marked_as_the_base_value`
- **intel1-16** · medium · line 239<br>
  manpower() assigns a state's pool by a state-level controller key; `hoi4_get_states` decides control from provinces, so the two disagree<br>
  **Open: needs the game.** manpower() still assigns a pool by the state-level controller key, else the owner. No behaviour change; the logistics evidence now states that rule.
- **intel1-11** · low · line 240<br>
  `state_manpower.controlled_states` counts only held states with a `manpower_pool`; complete stays true without one<br>
  **Fixed.** A held state without `manpower_pool` was skipped before counting. It is now counted, adds `states_without_manpower_pool` and sets complete false; no pool at all gives null sums.<br>
  Test: `tests/regression/test_intel1_production.py::test_state_manpower_counts_every_held_state_and_is_incomplete_without_a_pool`
- **intel1-04** · medium · line 257<br>
  Current laws come from hard-coded name lists; a held law outside them is offered as a law to switch to<br>
  **Fixed.** Current laws came only from three literal name lists. With game files the held law of a slot is the held idea whose category is that slot; the lists remain the fallback.<br>
  Test: `tests/regression/test_intel1_laws.py::test_held_law_is_found_through_the_game_files_whatever_it_is_called`
- **intel1-23** · medium · line 285<br>
  No test covers the stability, war-support, law, advisor and political-power estimates<br>
  **Fixed.** No test covered the estimates. `tests/regression/test_intel1_*.py` now cover stability, war support, political power, laws, advisors and world tension with hand-computed values.<br>
  Test: `tests/regression/test_intel1_estimates.py::test_estimates_match_values_computed_by_hand`
- **intel1-24** · low · line 291<br>
  Dead assignments in `support_estimates` and `political_power`, a duplicate math import, late imports and a duplicated focus field<br>
  **Fixed.** Dead assignments in `support_estimates` / `political_power` and an inner import removed. `progress_raw` stays: it is a public key.
- **ingredients-17** · medium · line 324<br>
  Saved `*_war_support_penalty` and `*_stability_penalty` values are added with their saved sign; the sign was never checked<br>
  **Open: needs the game.** Saved `*_war_support_penalty` / `*_stability_penalty` values are still added with their saved sign; `sources_read` now says so. Sign not changed without a real save.
- **ingredients-04** · medium · line 357<br>
  Stability adds `offensive_war_stability_factor` as fact when the war's direction is unknown or mixed<br>
  **Fixed with the finding it names.** Same root cause and fix as intel1-02 (stability took the offensive factor when the war role was unknown or mixed).<br>
  Test: `tests/regression/test_intel1_estimates.py::test_stability_reads_the_war_direction_the_same_way_war_support_does`
- **intel1-02** · medium · line 357<br>
  Stability estimate applies the offensive-war modifier when the war role is unknown or mixed, with no note; the +/-20 % note is hard-coded<br>
  **Fixed.** Stability applied the offensive-war factor when the role was unknown or mixed. War-role terms now count only for settled roles (both when mixed); open ones are named with define values.<br>
  Test: `tests/regression/test_intel1_estimates.py::test_war_role_terms_count_only_for_roles_the_save_settles_and_the_rest_is_named`
- **actions-10** · medium · line 384<br>
  Laws are judged yes/no on an estimate the server marks incomplete, unmarked; decisions call the same rule unknown<br>
  **Fixed with the finding it names.** Same root cause as intel1-01. Rows resting on an estimate carry `based_on_estimate`, the slot an `estimate_note`, and the legend explains both.<br>
  Test: `tests/regression/test_intel1_estimates.py::test_law_row_decided_on_an_estimate_says_so_on_the_row_and_the_slot` · `tests/regression/test_service_answers.py::test_the_legend_explains_only_the_parts_that_were_asked_for`
- **intel1-01** · high · line 384<br>
  Law readiness is a definite yes/no computed from a war-support/stability estimate the tool itself marks incomplete<br>
  **Fixed.** Laws were judged yes/no on a point estimate. Now checked at every value the estimate can take; differing answers or an unnumbered gap give unknown; rows carry `based_on_estimate`.<br>
  Test: `tests/regression/test_intel1_estimates.py::test_law_on_war_support_is_unknown_while_the_unsaved_war_role_could_change_the_answer`
- **regress2-05** · medium · line 384<br>
  Law readiness decides `has_war_support` / `has_stability` from an estimate marked complete: false, without saying so<br>
  **Fixed with the finding it names.** Same root cause as intel1-01. Also covers a save without world tension: the term is named in `not_counted` and the law rule is unknown.<br>
  Test: `tests/regression/test_intel1_estimates.py::test_law_on_war_support_is_unknown_when_the_estimate_leaves_out_a_term_without_a_number`
- **actions-19** · medium · line 402<br>
  Laws with `removal_cost` = -1 and no available block are left out of the law options without a count<br>
  **Open: needs the game.** Filter kept (`removal_cost` = -1 and no available block). Skipped laws are no longer silent: each slot lists them under `not_listed` with `not_listed_reason`.<br>
  Test: `tests/regression/test_intel1_laws.py::test_laws_left_out_of_the_options_are_named_with_the_reason`
- **claims1-04** · medium · line 402<br>
  Laws without an `available` block are never listed as options (needs the real common/ideas to judge the reach)<br>
  **Open: needs the game.** Same filter as actions-19, kept until the installed common/ideas is read. A slot whose other laws are all skipped is now still reported, with `not_listed`. Audit test replaced.<br>
  Test: `tests/regression/test_intel1_laws.py::test_a_law_slot_whose_other_laws_are_all_left_out_is_still_reported`
- **intel1-22** · low · line 409<br>
  ready "unknown" carries no reason when political power cannot be read; politics.evidence names keys absent without game files<br>
  **Fixed.** ready unknown from unreadable political power had no reason; laws and advisors now add one to unknown. politics.evidence names the `*_names` keys only when they are sent.<br>
  Test: `tests/regression/test_intel1_laws.py::test_unknown_because_of_unreadable_political_power_says_so`
- **intel1-25** · low · line 437<br>
  `world_tension` docstring and the key `world_tension_raw` describe behaviour the code does not have<br>
  **Fixed.** Docstring rewritten to the three layouts. `world_tension_raw` is the saved number (scalar or sum), not pct/100. Audit test demanding None without a threat block replaced: fallback kept.<br>
  Test: `tests/regression/test_intel1_world_tension.py::test_world_tension_raw_is_the_number_the_save_holds`
- **regress3-20** · low · line 444<br>
  World tension: three save layouts read with three unit rules; scalar forms are guessed (threat=1 -&gt; 100 %, threat=1.01 -&gt; 1.01 %)<br>
  **Open: needs the game.** Same question as intel1-05 (which layouts and units a real save uses). Same change: saved and evidence on every result, no unit convention changed.
- **intel1-05** · medium · line 446<br>
  World tension is read with three unit conventions: the same saved number is 90 % or 0.9 % depending on the layout<br>
  **Open: needs the game.** Units per layout not changed. Each `world_tension` result now carries saved (the number read) and evidence naming the layout and how it was read. Audit test replaced.<br>
  Test: `tests/regression/test_intel1_world_tension.py::test_each_layout_states_how_its_number_was_read`
- **regress1-08** · low · line 446<br>
  threat={threat=-1e308}: Service.invoke succeeds with -inf (not JSON); the CLI call fails, MCP gets null<br>
  **Fixed.** `world_tension`() had no finite check, so -1e308 x 100 reached the answer as -inf. Every path now goes through finite(); an uncomputable value gives no percentage.<br>
  Test: `tests/regression/test_intel1_world_tension.py::test_number_too_large_to_compute_with_is_unknown_and_the_answer_stays_valid_json`
- **regress1-14** · low · line 446<br>
  Scalar world tension flips from fraction to percent at 1.0, and `world_tension_raw` is a derived, capped value, not the saved one<br>
  **Fixed.** A scalar flipped from fraction to percent at 1. It is now read as a 0-1 fraction only; above 1 no percentage is given, with the reason. Audit test compared None; rewritten.<br>
  Test: `tests/regression/test_intel1_world_tension.py::test_larger_saved_scalar_never_reports_less_tension`
- **intel1-09** · low · line 448<br>
  `world_tension`(): entries without a readable number count as 0 %, and a negative sum is returned as a negative percentage<br>
  **Fixed.** Entries without a number counted as 0 and a negative sum gave a negative percentage. Unreadable entries now make pct unknown; the sum is kept within 0-100.<br>
  Test: `tests/regression/test_intel1_world_tension.py::test_unreadable_entries_are_unknown_and_a_negative_sum_is_not_a_negative_percentage`
- **intel1-19** · low · line 475<br>
  focus.completed: a block with exactly two entries is read as (country, focus)<br>
  **Not confirmed.** Intended: a block with two entries is how the save records a shared focus (country, focus).
- **intel1-10** · low · line 479<br>
  'No focus selected' is decided three ways; one briefing answer can contradict itself<br>
  **Fixed.** Three different tests for "no focus selected". One helper `no_focus`() is now used by focus(), `political_power`() and briefing(); the alert reads the saved days from the focus section.<br>
  Test: `tests/regression/test_intel1_focus.py::test_every_spelling_of_no_focus_is_read_the_same_way_in_all_three_places`
- **regress1-05** · low · line 482<br>
  'No focus selected': missing progress shown as '0 of 10 days saved'; current="none" ignores saved progress<br>
  **Fixed.** Missing progress became "0 of 10 days saved". `saved_progress_days` is now set only when the save holds progress; without it the alert is medium and has no "(N now)".<br>
  Test: `tests/regression/test_intel1_focus.py::test_saved_focus_days_are_the_days_the_save_holds_or_absent`
- **intel1-17** · low · line 544<br>
  Advisor prices are scaled for four slots by one modifier each; `high_command`, theorist and the per-slot chief factors are never read<br>
  **Open: needs the game.** Advisor cost modifiers unchanged (four slots, one key each). The advisors evidence now states which modifiers are applied and that other slots are not scaled.
- **intel1-18** · low · line 577<br>
  A character hired in one advisor slot is still offered as a ready candidate for its other advisor role<br>
  **Open: needs the game.** A character hired in one role is still listed as a candidate for another. No behaviour change; the advisors evidence now says this is not checked.
- **intel1-08** · low · line 580<br>
  Advisor candidate with two roles in one slot: both rows are judged by the first definition and look identical<br>
  **Fixed.** A saved advisor role was joined to its definition by slot only. It is now matched on slot and `idea_token` (slot as fallback); rows of one character in one slot carry `idea_token`.<br>
  Test: `tests/regression/test_intel1_advisors.py::test_two_roles_of_one_character_in_one_slot_are_each_judged_by_their_own_definition`
- **intel1-03** · medium · line 584<br>
  Advisor candidates ignore the definition's visible rule and are listed as ready yes<br>
  **Fixed.** advisors() never read the advisor block's visible rule. A false one now leaves the candidate out, an unsettled one adds visible: unknown; evidence names visible.<br>
  Test: `tests/regression/test_intel1_advisors.py::test_advisor_whose_visible_rule_fails_is_left_out_like_a_decision`
- **intel1-14** · low · line 599<br>
  Advisor candidates and traits are cut without the standard truncation signal<br>
  **Fixed.** Cut candidates had no standard signal. candidates stays a list; `candidates_cut.<slot>` = {total, returned, truncated} feeds `lists_cut` and the note. Cut traits add `traits_total`.<br>
  Test: `tests/regression/test_intel1_advisors.py::test_cut_candidates_and_cut_traits_are_reported`
- **ingredients-23** · low · line 694<br>
  Estimates: one source labelled two ways, duplicate `not_counted` entries, `sources_read` omits the autonomy level<br>
  **Fixed.** `political_power` lines now use the same source label as the estimates (underscores); `not_counted` is de-duplicated; `SOURCES_READ` names the autonomy level.<br>
  Test: `tests/regression/test_intel1_estimates.py::test_estimate_sections_label_a_source_once_and_name_every_source_they_read`
- **intel1-15** · medium · line 706<br>
  Running focus cost may be scaled by the political power factor; depends on the real `gain_focus` block<br>
  **Open: needs the game.** Not changed: whether the focus cost is scaled by the political power factor depends on the real `gain_focus` block. `political_power` is outside my methods.
- **ingredients-07** · low · line 737<br>
  `political_power.lines` is cut at max(limit, 20) rows with no marker; `daily_estimate` still uses all rows<br>
  **Fixed with the finding it names.** Same root cause as intel2-06 (lines sliced by hand); the test checks `data.lists_cut` and the cut note through the MCP layer.<br>
  Test: `tests/regression/test_intel2_cuts.py::test_political_power_cut_reaches_lists_cut_and_the_note`
- **intel1-06** · low · line 737<br>
  `political_power.lines` is silently cut at max(limit,20) rows; the lines shown no longer add up to `daily_estimate`<br>
  **Fixed with the finding it names.** Same root cause as intel2-06; `lines_not_shown` sums the rows left out per modifier, so the rows shown plus it give `daily_estimate`.<br>
  Test: `tests/regression/test_intel2_cuts.py::test_political_power_shown_lines_plus_the_rest_give_the_daily_estimate`
- **intel2-06** · low · line 737<br>
  `political_power.lines` is cut at max(limit,20) with no marker; the shown lines no longer give `daily_estimate`<br>
  **Fixed.** `political_power` cut lines at max(limit,20) unmarked. Now keeps the largest lines, adds `lines_total/_returned/_truncated` and `lines_not_shown`. The edit is outside my methods.<br>
  Test: `tests/regression/test_intel2_cuts.py::test_political_power_lines_that_are_cut_carry_total_and_flag`
- **invariants-10** · low · line 737<br>
  `political_power`: at most max(limit,20) lines are listed without a marker while `daily_estimate` counts all lines<br>
  **Fixed with the finding it names.** Same root cause as intel2-06; the test checks the formula at several limits and that an uncut list has no marker.<br>
  Test: `tests/regression/test_intel2_cuts.py::test_political_power_lines_reproduce_the_daily_estimate_at_every_limit`
- **intel2-18** · low · line 767<br>
  Dead code: unused idx, st/proto and tag, always-true isinstance guards, `faction_of` called twice<br>
  **Fixed.** Removed unused st/proto, two always-true isinstance guards, the second `faction_of` call. Left: idx in `political_power` (intel1-24) and variables(tag), passed by details().
- **intel2-19** · medium · line 779<br>
  `special_projects.progress_pct` is the raw saved `project_progress`; if the save holds a 0-1 fraction it is off by x100<br>
  **Open: needs the game.** `progress_pct` still passes the saved `project_progress` on unchanged; the evidence text now says the scale (0-1 or 0-100) is not verified.
- **intel2-08** · low · line 805<br>
  `special_projects`: `by_specialization.can_start_now` is 0 when `can_start` was never evaluated (no game files)<br>
  **Fixed.** `can_start_now` was 0 where nothing was judged. Now left out there; `can_start_not_evaluated` added; evidence follows; no counts or `not_in_pool` when `project_pool` is absent.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_special_projects_count_can_start_only_where_it_was_judged`
- **intel2-16** · low · line 834<br>
  variables section drops array elements and non-numeric values unannounced; beyond 200 rows the cut note points to a dead end<br>
  **Fixed.** variables dropped arrays and non-numeric values silently. Added `array_elements_omitted`, `non_numeric_omitted`, evidence wording and a "more" pointer to the raw-block tools.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_variables_say_what_was_left_out_and_name_a_route_to_the_rest`
- **intel2-07** · low · line 868<br>
  diplomacy.subjects ignores limit and repeats the constant autonomy notes per subject; 32 subjects -&gt; `RESPONSE_TOO_LARGE`<br>
  **Fixed.** diplomacy() takes limit: section subjects/overlords are cut with `subjects_total/_returned/_truncated`; autonomy legends moved from each row to `autonomy_note/autonomy_effects_note`.<br>
  Test: `tests/regression/test_intel2_cuts.py::test_diplomacy_subjects_follow_limit_and_state_the_autonomy_legend_once`
- **intel2-23** · low · line 907<br>
  faction.leader is the first saved member, returned as fact with no marker that it is inferred<br>
  **Open: needs the game.** leader is still the first saved member; added `leader_basis="first` saved member" and wording in docstring and evidence. No leader key is read.
- **intel2-01** · medium · line 946<br>
  diplomacy.opinions is cut to limit with only `total` (no truncated, `lists_cut` or note); `their_modifiers` cut to 5 with no count<br>
  **Fixed.** opinions() built its own items/total dict and kept the first 5 saved modifiers. Now bounded() shape; `their_modifiers` = 5 largest, with `their_modifiers_total/_truncated`.<br>
  Test: `tests/regression/test_intel2_cuts.py::test_opinions_cut_is_flagged_and_modifiers_are_the_largest_with_a_count`
- **claims2-24** · low · line 955<br>
  Research: 'the project in each research slot with its saved progress' is not established by the code<br>
  **Open: needs the game.** Not changed: research() passes the scalars of a slot through; which of them is the progress needs a real save.
- **intel2-10** · low · line 965<br>
  Briefing `division_template_distribution` is keyed by raw template ids (and "None") with no template names<br>
  **Fixed.** Briefing distribution was keyed by raw ids. army() adds `fielded_by_template_name` and `divisions_without_template`; the briefing line in service.py now uses the names.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_briefing_counts_divisions_by_template_name`
- **protocol-25** · low · line 965<br>
  A division without a template reference is counted under the JSON key "None"<br>
  **Fixed with the finding it names.** Same lines as intel2-10: str(None) made a "None" id. Untemplated divisions are out of `fielded_by_template_id` and `unresolved_template_ids`, counted apart.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_division_without_template_reference_is_counted_apart_not_as_template_none`
- **intel2-15** · low · line 990<br>
  army.commanders and diplomacy.faction.members are cut with ad-hoc markers that `lists_cut` does not see<br>
  **Fixed.** `field_marshals`, generals and faction members carry `<name>_total/_returned/_truncated`; `cut_lists` reports such siblings. Members follow limit above 15 (was a fixed 15).<br>
  Test: `tests/regression/test_intel2_cuts.py::test_commanders_and_faction_members_cut_reach_lists_cut`
- **intel2-17** · low · line 1023<br>
  `extra_battalion_row` docstring says the save's `<track>_milestone_var` is shown as evidence; no code reads it<br>
  **Fixed.** Docstring of `extra_battalion_row` claimed a `<track>_milestone_var` cross-check that does not exist; sentence replaced.
- **intel2-09** · low · line 1027<br>
  `extra_battalion_row` says reached false, "No land grand doctrine is chosen", when the save has no doctrine record<br>
  **Fixed.** `extra_battalion_row` ignored `doctrines().layout_present`. Without a doctrine record it now returns no reached key and a note that the row is unknown.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_extra_battalion_row_is_unknown_without_a_doctrine_record`
- **intel2-12** · low · line 1111<br>
  `carrier_summary.planes_aboard` leaves out a whole carrier when one of its wings has no saved count<br>
  **Fixed.** A wing without count dropped its carrier from `planes_aboard`. The summary now omits `planes_aboard` then and gives `planes_aboard_observed` and `carriers_with_unknown_planes`.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_carrier_summary_does_not_pass_a_partial_plane_total_as_complete`
- **intel2-20** · low · line 1118<br>
  Task-force screens/capitals use hard-coded type lists; any other saved ship definition counts as neither<br>
  **Open: needs the game.** Capital/screen type lists unchanged; the evidence text now names both lists and says any other definition counts as neither.
- **claims1-12** · low · line 1142<br>
  `hoi4_get_navy` reports `task_forces_in_port` 0 and `task_forces_at_sea` 0 when no location could be classified (no game map)<br>
  **Fixed with the finding it names.** Same root cause as intel2-03; the test covers a game folder without map files and the `location_note`.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_navy_with_a_game_folder_that_has_no_map_says_so`
- **intel2-03** · medium · line 1142<br>
  `hoi4_get_navy` reports `task_forces_in_port` 0 and `task_forces_at_sea` 0 when the placement is unknown<br>
  **Fixed.** navy() printed port/sea counts of 0 when no map could place a task force. Both are left out then; `task_forces_location_unknown` and `location_note` added.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_navy_without_game_files_gives_no_port_or_sea_count`
- **regress1-06** · low · line 1142<br>
  `navy.task_forces_in_port` / `task_forces_at_sea` are 0 when no place is known and never add up to the total<br>
  **Fixed with the finding it names.** Same root cause as intel2-03; the test checks port + sea + unknown = total with a synthetic map.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_navy_placement_counts_add_up_to_the_total_with_a_map`
- **intel2-11** · low · line 1153<br>
  `hoi4_get_sea_control` drops unmatched terms of a comma list silently (no `not_found`)<br>
  **Fixed with the finding it names.** Same root cause as claims1-08; a comma list answers what matched and lists the rest in `not_found`.<br>
  Test: `tests/regression/test_intel2_sea_regions.py::test_a_comma_list_answers_what_matched_and_lists_the_rest`
- **claims1-08** · medium · line 1161<br>
  `hoi4_get_sea_control` answers the closest-named region for an unmatched name and drops unmatched names of a comma list<br>
  **Fixed.** `region_ids` silently took the closest-named saved region (ratio 0.6). New `region_matches`(): no substitution; `sea_control` returns `not_found`, `closest_saved_regions`, `read_as`.<br>
  Test: `tests/regression/test_intel2_sea_regions.py::test_a_different_sea_is_never_answered_in_place_of_the_one_asked`
- **tolerance-05** · medium · line 1161<br>
  `hoi4_get_sea_control(region=`): unmatched terms vanish silently and one fuzzy best is taken at 0.6<br>
  **Fixed with the finding it names.** Same root cause as claims1-08 (`region_ids` returned ids only, fuzzy pick at 0.6); unmatched ids and names now reach `data.not_found`.<br>
  Test: `tests/regression/test_intel2_sea_regions.py::test_unmatched_names_and_ids_of_a_list_are_reported_as_not_found`
- **intel2-21** · low · line 1177<br>
  `military_access_from` reads `first` as the country that receives access; the direction is verified nowhere<br>
  **Open: needs the game.** Direction unchanged; the docstring states the assumption (first has access to second) and a test pins the current reading, marked as unverified.<br>
  Test: `tests/regression/test_intel2_coverage.py::test_military_access_record_is_read_as_first_has_access_to_second`
- **intel2-24** · medium · line 1183<br>
  15 methods in intelligence.py 671-1411 (straits, military access, opinions, carriers, special projects) have never had a test<br>
  **Fixed.** First tests for the 15 untested methods (straits, military access, invasion route, guarantees, faction, MIO names, engagement rule, ship index, projects).<br>
  Test: `tests/regression/test_intel2_coverage.py::test_strait_status_follows_who_holds_the_required_provinces`
- **intel2-22** · low · line 1224<br>
  `strait_statuses` reports "friend" (open) when one required province is friendly and the others are held by an unrelated neutral<br>
  **Open: needs the game.** Not changed: how the game classifies a strait split between a friend and an unrelated neutral is engine behaviour; no test pins the split case.
- **claims1-07** · medium · line 1343<br>
  Sea-control regions, next focuses and diplomacy opinions are cut by limit with no truncated flag, `lists_cut` or note<br>
  **Fixed.** Three hand-sliced lists: sea regions get returned/truncated, opinions the bounded shape, focuses `available_returned/_truncated`; `cut_lists` also sees `<name>_total/_truncated`.<br>
  Test: `tests/regression/test_intel2_cuts.py::test_focus_list_cut_is_flagged_like_every_other_cut_list`
- **intel2-02** · medium · line 1343<br>
  `hoi4_get_sea_control` cuts regions to limit (default 8) with only `total`; no truncated flag, `lists_cut` or note<br>
  **Fixed.** `sea_control` returned regions[:limit] with a bare total. Added returned/truncated beside total (`lists_cut` path ".") and the ordering in the evidence text.<br>
  Test: `tests/regression/test_intel2_cuts.py::test_sea_control_default_call_says_regions_were_cut_and_how_they_are_ordered`
- **tolerance-11** · medium · line 1343<br>
  `hoi4_get_sea_control` cuts regions to limit (default 8) with no truncated flag, no `lists_cut` and no note<br>
  **Fixed with the finding it names.** Same root cause as intel2-02; the test covers an explicit limit and the uncut answer.<br>
  Test: `tests/regression/test_intel2_cuts.py::test_sea_control_explicit_limit_is_flagged_and_an_uncut_answer_is_not`
- **invariants-06** · medium · line 1381<br>
  A factory count missing from a read buildings block is "unknown" in the state row and 0 in subject and occupation totals<br>
  **Fixed.** A building absent from a read buildings block counts 0, and sums use `numbers_sum`.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_factory_totals_agree_with_the_state_rows_they_are_summed_from`
- **skill-07** · medium · line 1381<br>
  `hoi4_get_states` leaves out civ/mil/dock when the level is zero, against "a missing key means unknown, never zero"<br>
  **Fixed.** state() reads it through level(); the test also pins that a state without a buildings block keeps the keys absent.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_state_row_gives_zero_for_a_building_missing_from_a_read_buildings_block`
- **intel2-13** · low · line 1400<br>
  occupation sums a missing `army_manpower_need`, garrison value or state record as 0<br>
  **Fixed.** occupation summed a missing need, pool or state record as 0. Such sums are now left out, with `*_observed` sums and `states_without_*` counts. Audit control test corrected.<br>
  Test: `tests/regression/test_intel2_unknowns.py::test_occupation_does_not_sum_a_missing_need_pool_or_state_record_as_zero`
- **intel2-04** · medium · line 1403<br>
  occupation: every state listed per territory, so the response budget drops whole territories and a higher limit returns fewer<br>
  **Fixed with the finding it names.** Same root as intel3-18 (every state listed per territory); fixed there. Its own test checks that no territory is dropped.<br>
  Test: `tests/regression/test_intel3_territory.py::test_every_occupied_territory_is_reachable_within_the_response_budget`
- **intel3-18** · medium · line 1403<br>
  `limit` does not bound the states list inside an occupation territory; the budget then cuts whole territories or fails<br>
  **Fixed.** occupation() listed every state of a territory. states is now bounded by limit: {items,total,returned,truncated}, so the budget no longer drops whole territories.<br>
  Test: `tests/regression/test_intel3_territory.py::test_limit_bounds_the_states_listed_inside_an_occupied_territory`
- **intel2-14** · low · line 1410<br>
  occupation says "the game uses its default garrison" for a country with no `occupation_status` at all<br>
  **Fixed.** occupation() said the game uses its default garrison when the save has no occupation block. The note is now given only when the block exists without a template id.<br>
  Test: `tests/regression/test_intel3_territory.py::test_no_garrison_statement_for_a_country_without_an_occupation_block`
- **intel3-03** · medium · line 1428<br>
  Without the game folder a queued province building shows its province id under the key `state`<br>
  **Fixed.** Without building rules `queue_location` put a province id under state. Known province buildings now give province + `state_note`; unknown kinds keep state with a warning note.<br>
  Test: `tests/regression/test_intel3_factories.py::test_queued_province_building_is_not_given_a_state_it_does_not_lie_in`
- **intel3-13** · medium · line 1438<br>
  The rebuilt factory / trade / consumer-goods / construction-panel numbers (1413-1632) and `officer_corps_spirits` (1931-1984) were never under a test<br>
  **Fixed.** The factory, trade, consumer goods, panel and spirit numbers had no tests. Table tests added here and under intel3-01/-02/-04/-06/-07/-08/-12; no source change for this item.<br>
  Test: `tests/regression/test_intel3_factories.py::test_owned_follows_the_non_core_rule_and_the_panel_follows_owned`
- **intel3-12** · medium · line 1451<br>
  Without the non-core factory rule the share is invented as compliance/100 and still published as `panel_owned`, estimate and "Owned 5 or 6"<br>
  **Fixed.** Without the non-core rule the share was invented as compliance/100. Now `panel_owned` and the non-core counts are absent, `owned_between` gives [low, high], the panel gives two rows.<br>
  Test: `tests/regression/test_intel3_factories.py::test_without_the_non_core_rule_owned_is_a_range_not_a_number`
- **intel3-01** · high · line 1455<br>
  Factories in an owned state that another country controls are counted in full as the owner's Owned<br>
  **Fixed.** `factories_owned` counted owned states that another country controls. They are now left out of the totals and reported as `in_owned_states_held_by_others`.<br>
  Test: `tests/regression/test_intel3_factories.py::test_factories_in_an_owned_state_that_another_country_holds_are_not_owned`
- **skill-05** · medium · line 1495<br>
  `tooltip_lines` and `field_notes` split Owned / From occupation in opposite ways in the same answer<br>
  **Fixed.** `tooltip_lines` kept and `tooltip_lines_note` added (Owned = core + counted non-core, From occupation = offsite, unverified). The field note and the skill reference say the same.<br>
  Test: `tests/regression/test_intel3_factories.py::test_tooltip_lines_say_how_the_civilian_count_is_split`
- **intel3-06** · low · line 1497<br>
  `on_rounding_edge` offers Owned "n-1" when the non-core part is exactly 0: "Owned 5 or 6" below the core factories, "-1 or 0" and negative panel rows<br>
  **Fixed.** `on_rounding_edge` offered Owned n-1 when the non-core part was 0 or the rule was missing. It now needs a known rule, a counted part of at least 1 and a fraction under 0.05.<br>
  Test: `tests/regression/test_intel3_factories.py::test_rounding_edge_never_offers_owned_below_the_core_factories`
- **regress1-09** · low · line 1545<br>
  A 400-digit saved integer fails whole tools with OverflowError at four unguarded computations<br>
  **Fixed.** A 400-digit saved number raised OverflowError in trade, stability, supply gain and tension. Guards added (divided(), try/except, clamp); such values are skipped and named.<br>
  Test: `tests/regression/test_intel3_robustness.py::test_a_number_beyond_float_range_does_not_fail_a_whole_tool`
- **intel3-07** · medium · line 1548<br>
  One trade deal counts as 9 civilian factories for the exporter and 8 for the importer and in `hoi4_get_resources`<br>
  **Fixed.** Exports used floor(units x cic), imports the deal's `required_cic`. Both sides now use the deal record; unpriced deals give no number plus `*_unknown_deals`; fallback only without deals.<br>
  Test: `tests/regression/test_intel3_factories.py::test_one_trade_deal_is_worth_the_same_factories_for_seller_buyer_and_resources`
- **intel3-24** · low · line 1563<br>
  Three docstrings state a different formula than the code under them; `speed_cost_ratio` is "units per day" in `field_notes` and "not a verified per-day output prediction" in evidence<br>
  **Fixed.** Docstrings of `construction_panel`, `trade_factories` and `consumer_goods_share` rewritten from the code.
- **intel3-08** · medium · line 1580<br>
  `construction_panel` reports negative `for_construction/unused` and `in_use` above Total when consumer goods exceed the civilian factories<br>
  **Fixed.** The panel could show negative `unused/for_construction` and `in_use` above Total. Consumer goods are capped at the factories left (`consumer_goods_wanted`, note); values clamp at 0.<br>
  Test: `tests/regression/test_intel3_factories.py::test_consumer_goods_never_take_more_factories_than_exist`
- **intel3-02** · medium · line 1583<br>
  `construction_panel.estimate` leaves out all occupied-state factories with no caveat; KNOWN-ISSUES calls it +-1<br>
  **Fixed.** `construction_panel` left out occupied-state factories silently. It now copies `not_counted` / `not_counted_occupied` from the factory summary and adds `not_counted_note`.<br>
  Test: `tests/regression/test_intel3_factories.py::test_construction_panel_names_the_occupied_factories_it_leaves_out`
- **intel3-25** · low · line 1599<br>
  Dead code: unreachable Owned-range branch in `construction_panel`; parameters doctrines(limit) and `core_options(cores`) are never read<br>
  **Fixed.** Inner import math removed; unused cores parameter dropped; doctrines(limit) now bounds alternatives; the Owned-range branch is reachable since intel3-12 and is tested there.
- **ingredients-03** · medium · line 1614<br>
  Unread modifier values are discarded for overlord share, consumer goods, advisor cost and the popularity factor: shown as a confident 0<br>
  **Fixed.** `lines_for`() unsettled names were discarded. Now kept: `overlord_factor_not_counted`, `consumer_goods.not_counted`, `advisors.cost_factor_not_counted`, and the party-popularity stability factor.<br>
  Test: `tests/regression/test_intel3_factories.py::test_held_modifiers_the_save_holds_no_value_for_are_named_not_taken_as_zero`
- **regress1-10** · low · line 1691<br>
  A design with a non-numeric version, or a number among politics/ideas, fails whole tools with TypeError<br>
  **Fixed.** A non-numeric design version or a number among the ideas raised TypeError in sorts. The version sort uses number(); advisors() sorts strings only.<br>
  Test: `tests/regression/test_intel3_robustness.py::test_a_scalar_of_an_unexpected_kind_does_not_fail_the_tools`
- **intel3-22** · low · line 1720<br>
  `aircraft_total` / `aircraft_by_type` sum the saved wing `count`, not the aircraft in the wing's equipment block<br>
  **Open: needs the game.** Not changed: whether a wing's count is the aircraft present or the ordered size cannot be told without a real save with a reinforcing wing.
- **intel3-20** · low · line 1722<br>
  Absent layouts still give a confident zero or statement (air `active_mission_wings`, occupation garrison note, factory totals)<br>
  **Fixed.** `active_mission_wings` is absent when the save has no wing layout, the garrison note needs the occupation block, and the factory total is corrected.<br>
  Test: `tests/regression/test_intel3_air_doctrines.py::test_a_layout_the_save_does_not_hold_gives_no_zero_and_no_statement`
- **intel3-17** · low · line 1731<br>
  Air `region_balance` drops the player's subjects outside a faction; `friendly_share_pct` ignores them<br>
  **Fixed.** `air_balance` counted only faction members as allied. Subjects and the overlord are added unless at war with the player; the evidence text says who counts.<br>
  Test: `tests/regression/test_intel3_air_doctrines.py::test_a_subject_outside_any_faction_flies_on_the_players_side`
- **claims2-12** · low · line 1740<br>
  `hoi4_get_air_force` `region_balance` shows an unsaved superiority as 0.0 and covers less than described<br>
  **Fixed.** A wing without a saved superiority counted as 0.0. Sides now carry superiority only when valued plus `superiority_unknown_wings`; `friendly_share_pct` is absent with a note.<br>
  Test: `tests/regression/test_intel3_air_doctrines.py::test_air_superiority_the_save_does_not_hold_is_unknown_not_zero`
- **intel3-16** · low · line 1774<br>
  `hoi4_lookup_game_data` says `active_for_player`: false from the `unit_modifiers` fallback its own doctrines section calls incomplete<br>
  **Fixed.** lookup said `active_for_player`: false from the unit-modifier fallback. `doctrine_state`() now reports its source; without a doctrine record a miss gives `active_for_player_note`.<br>
  Test: `tests/regression/test_intel3_air_doctrines.py::test_lookup_never_calls_a_doctrine_inactive_from_the_incomplete_fallback`
- **intel3-15** · low · line 1834<br>
  `next_reward.effects` is cut at 200 characters inside a value with no truncation flag; alternatives[:8] and MIO trait raw(300) likewise<br>
  **Fixed.** Effects were cut mid-value at 200 chars, alternatives and MIO trait blocks cut unmarked. Now whole effects with `effects_truncated/effects_total`, `alternatives_total`, `traits_truncated`.<br>
  Test: `tests/regression/test_intel3_air_doctrines.py::test_cut_reward_effects_alternatives_and_trait_blocks_are_flagged`
- **intel3-14** · low · line 1854<br>
  Saved doctrine tracks are paired with the game tracks by position only; the subdoctrine's own track is never compared<br>
  **Fixed.** Saved tracks were paired with game tracks by position only. Each is now placed by its subdoctrine's own track; a mismatch sets `track_mismatch` and skips milestone flags.<br>
  Test: `tests/regression/test_intel3_air_doctrines.py::test_a_saved_doctrine_track_is_shown_under_its_own_track`
- **intel3-23** · low · line 1905<br>
  Six save-layout readings have no fixture or real-save backing: `cost_reduction`, garrison data, mastery, fallback rewards, need, offsite<br>
  **Open: needs the game.** Not changed: six save-layout readings (`cost_reduction`, garrison data, mastery, fallback rewards, need, offsite) can only be settled on a real save.
- **intel3-04** · medium · line 1971<br>
  Officer Corps spirit is ready: yes when the branch experience is not in the save (XP cost check dropped)<br>
  **Fixed.** A spirit with an XP cost was ready: yes when the branch experience was absent. It is now "unknown" with the reason "&lt;branch&gt; experience is not in the save (cost N)".<br>
  Test: `tests/regression/test_intel3_air_doctrines.py::test_a_spirit_is_not_ready_when_its_experience_is_not_in_the_save`
- **intel3-19** · low · line 1971<br>
  Officer Corps spirit readiness compares the cost with experience already rounded to one decimal<br>
  **Fixed.** Spirit readiness compared the cost with experience rounded to one decimal (9.96 passed a cost of 10). The saved value is compared; shown values are floored.<br>
  Test: `tests/regression/test_intel3_air_doctrines.py::test_spirit_cost_is_compared_with_the_saved_experience_not_a_rounded_one`
- **intel3-21** · low · line 2016<br>
  Territory lists cut to limit (`core_owned`, `cores_not_owned`, claims) never reach `data.lists_cut` or the "lists were cut" note<br>
  **Fixed.** Territory lists named in `truncated_lists` never reached `data.lists_cut`. `cut_lists`() now adds each such list with its `<key>_count`, so the cut note names them.<br>
  Test: `tests/regression/test_intel3_territory.py::test_cut_territory_lists_reach_lists_cut_and_the_note`
- **intel3-05** · medium · line 2089<br>
  `territory.core_decisions` is cut to 6 with no marker, and the cut strips `core_via` from the affected states<br>
  **Fixed.** `core_decisions` was cut to 6 unmarked and `core_via` lost states. Now cut to limit with `core_decisions_count` and a `truncated_lists` entry; `core_via` is built from all options.<br>
  Test: `tests/regression/test_intel3_territory.py::test_cut_core_decisions_are_marked_and_core_via_keeps_every_state`
- **intel4-14** · low · line 2136<br>
  Two readers of a saved character disagree on the country-leader block; one loses the role or the traits<br>
  **Fixed.** New `Intelligence.leader_role_block` reads `country_leaders/country_leader` or a bare `country_leader` block; `character_whereabouts` and `ingredients.leader_traits` both use it.<br>
  Test: `tests/regression/test_intel4_characters.py::test_every_reader_sees_the_country_leader_role_in_either_saved_form`
- **intel4-21** · low · line 2171<br>
  A `character_status` entry without a `unit_leader` key counts the officer as hidden; needs a real save to judge<br>
  **Open: needs the game.** Unchanged. In a real save check `country/characters/character_status` of selectable officers: is `unit_leader=yes` always written, and is the key absent or =no for the others?
- **intel4-13** · low · line 2195<br>
  A commander is joined to an army or fleet by bare id when the saved (id, type) pair does not match<br>
  **Fixed.** Assignments and `by_leader_key` are keyed by (id, type); the bare id only decides when one side was saved without a type. `resolve_cmd` is unchanged: its bare-id fallback now finds untyped leaders only.<br>
  Test: `tests/regression/test_intel4_characters.py::test_commander_is_joined_to_an_army_or_fleet_by_the_saved_id_and_type`
- **intel4-23** · low · line 2231<br>
  Commander traits in `hoi4_get_army_theatres` are cut to three; the result says so in its evidence line<br>
  **Not confirmed.** The evidence line of the answer says that the top traits are shown and where the full list is.
- **intel4-10** · low · line 2246<br>
  "Not in this save: no country has recruited this character" is stated when the save has no `character_manager`<br>
  **Fixed.** Lookup now says the save has no `character_manager` block (holder unknown) instead of stating that nobody recruited the character; docstring of `character_whereabouts` names both cases.<br>
  Test: `tests/regression/test_intel4_characters.py::test_save_without_character_manager_does_not_say_that_nobody_recruited_the_character`
- **intel4-19** · low · line 2282<br>
  `country_leaders`: one unresolved leader in any party drops the resolved ruling leader and its traits from the estimates<br>
  **Fixed.** `country_leaders` keeps the resolved ruling leader and adds `all_known`; `has_country_leader` without `ruling_only` is unknown only when the token is not among the resolved leaders and one is unresolved.<br>
  Test: `tests/regression/test_intel4_characters.py::test_ruling_leader_is_kept_when_another_party_leader_is_not_resolved`
- **intel4-15** · low · line 2296<br>
  Trigger-context stockpile drops equipment with an unresolved id, so `has_equipment` is a definite "no"<br>
  **Fixed.** `trigger_context` keeps stock with an unresolved id as `stockpile_unclassified`; `has_equipment` returns unknown when counting that amount in would change the result.<br>
  Test: `tests/regression/test_intel4_decisions.py::test_unclassified_stock_makes_a_has_equipment_rule_unknown_instead_of_no`
- **actions-04** · medium · line 2392<br>
  `max_now` is too high: only PP/cost, equipment and top-level army XP are modelled<br>
  **Fixed.** `repeatable_now` now models PP gate and extra PP spend, command power, navy/air XP, walks `hidden_effect`, and returns None when a resource is spent where it is not followed. Cap 100 stays a number.<br>
  Test: `tests/regression/test_intel4_decisions.py::test_max_now_follows_political_power_gates_and_every_gated_resource`
- **intel4-09** · medium · line 2415<br>
  `max_now` over-counts: gated costs inside `hidden_effect`, and command power or navy/air XP costs, are not followed<br>
  **Fixed with the finding it names.** Same root cause and fix as actions-04 (`repeatable_now` followed two top-level resources only). Own test covers `hidden_effect` nesting and a cost in another scope.<br>
  Test: `tests/regression/test_intel4_decisions.py::test_gated_cost_inside_hidden_effect_limits_max_now`
- **intel4-08** · low · line 2422<br>
  `max_now` is 0 on a decision that is ready "yes": an ungated army XP spend is limited by an invented gate XP &gt; 0<br>
  **Fixed.** The invented army XP &gt; 0 gate is gone: experience, command power and equipment limit `max_now` only when `available` gates them, so a ready row cannot get `max_now` 0 from it.<br>
  Test: `tests/regression/test_intel4_decisions.py::test_resource_spent_without_a_gate_does_not_limit_max_now`
- **regress3-18** · low · line 2439<br>
  fields=["spirits"] returns Officer Corps spirits, not national spirits: documented behaviour<br>
  **Not confirmed.** Documented behaviour: the tool description and the skill say which spirits this section returns.
- **tolerance-18** · low · line 2439<br>
  `hoi4_get_country_details`: `fields=["equipment_designs`"] is refused; the six other production parts work<br>
  **Fixed.** ALIASES now takes every `PRODUCTION_PARTS` name, so `equipment_designs` is accepted as a field and the two tables cannot drift.<br>
  Test: `tests/regression/test_intel4_decisions.py::test_every_production_part_is_a_field_of_country_details`
- **intel4-22** · low · line 2518<br>
  Cryptology: `crypto_strength` and `decryption_power` are cut with int() per upgrade level before summing<br>
  **Fixed.** `crypto_strength` and `decryption_power` are summed as parsed and tidied once (whole numbers stay ints); defines are no longer cut with int() either.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_fractional_upgrade_values_are_summed_not_cut_per_level`
- **intel4-05** · medium · line 2519<br>
  Without game files, or for an unknown upgrade key, crypto strength and decryption power are 0 and ciphers need 12,000 points<br>
  **Fixed.** New `_crypto_numbers`: strength, power and points are None when a completed upgrade has no definition (no game files or unknown key); progress figures are omitted and cryptology.note says why.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_cipher_figures_are_unknown_when_a_completed_upgrade_cannot_be_read`
- **intel4-11** · medium · line 2523<br>
  No fixture, self-test step or test executes the intelligence, commander and character readers<br>
  **Fixed.** A regression test runs intelligence, crypto, unit leaders, army commanders, theatre commanders and a character lookup on one synthetic save.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_intelligence_commander_and_character_readers_run_on_one_save`
- **intel4-07** · low · line 2531<br>
  No `intelligence_agency` block: saved intel on countries, operation tokens and operations are dropped with it<br>
  **Fixed.** Without an agency block the section still reports networks, tokens, operations and intel with a note; `layout_present` is false only when none of those blocks exist.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_intel_tokens_and_operations_are_reported_without_an_agency_block`
- **intel4-12** · medium · line 2535<br>
  Intelligence and character readers rest on guessed save layouts; another layout gives a confident wrong figure<br>
  **Open: needs the game.** Layout guesses left as they are. In a real save with an agency check the upgrades block, `upgrade/upgrade_progress` keys, where cryptology sits, network strength keys and the popularity scale.
- **intel4-03** · medium · line 2559<br>
  Agency upgrades are ready "yes" while the agency is not created or an upgrade is in progress; the running upgrade is listed too<br>
  **Fixed.** The running upgrade is no longer listed; other upgrades are ready no while one runs or `is_created=no` (reason in failed), unknown when `is_created` is not saved. Rows gained an unknown list.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_no_upgrade_is_ready_without_an_agency_or_while_another_upgrade_runs`
- **intel4-04** · medium · line 2573<br>
  Intelligence section cuts three lists with no marker: upgrades at max(limit,15), targets at 6, operations per target at limit<br>
  **Fixed.** limit now governs upgrades, operation targets and rows per target. Lists stay plain lists; `*_cut` entries (total, returned, truncated) sit beside them and feed `data.lists_cut`.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_upgrade_and_operation_lists_follow_limit_and_say_when_they_are_cut`
- **intel4-06** · low · line 2605<br>
  Operative mission saved as a block is never read: Block.get() skips blocks, so the block branch is dead code<br>
  **Fixed.** The mission is read with block() first (kind = first child, target inside it), then as a scalar; the dead Block branch is gone.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_operative_mission_saved_as_a_block_is_read`
- **intel4-01** · low · line 2629<br>
  Intel networks: +1 index fallback taken only in saves of 5 countries or fewer; the index base itself is unverified<br>
  **Fixed.** Removed the +1 fallback that only fired in saves of 5 countries or fewer; networks are read at the 0-based country position only and the evidence says so. The base itself needs a real save.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_networks_belong_to_the_country_at_that_position_whatever_the_number_of_countries`
- **intel4-20** · low · line 2642<br>
  Intelligence section: an unsaved network strength becomes 0.0, a non-numeric finished count becomes 1, unpaired entries vanish<br>
  **Fixed.** Unsaved network strength is None (operation unknown, not failed on 0.0); finished operations: a row per target, a count only for a number, else `saved_value`; unsaved decryption progress is None.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_unsaved_network_strength_and_operation_counts_stay_unknown`
- **intel4-02** · medium · line 2699<br>
  Operations are ready "yes" although the available trigger is never evaluated and captured or busy operatives count as free<br>
  **Fixed.** Operations evaluate allowed/visible/available with FROM = target, count only operatives not captured and not on an operation, give ready yes/no/unknown with failed/unknown, and name unchecked keys.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_operation_is_ready_only_when_its_available_rule_holds_and_enough_operatives_are_free`
- **intel4-18** · low · line 2740<br>
  The intelligence evidence line states 12000 and 4250 as the define values whatever the installed defines are<br>
  **Fixed.** The evidence line is built from the values used and marks each define that was not read as a built-in default.<br>
  Test: `tests/regression/test_intel4_intelligence.py::test_evidence_states_the_crypto_defines_that_were_used`
- **intel4-24** · low · line 2756<br>
  `war_relations` keys edges by ordered (first, second, start): a mirrored record would double the casualties<br>
  **Open: needs the game.** Unchanged. In a real save at war compare `diplomacy/active_relations/<other>/war_relation` in both countries of one pair: saved once or twice, and with which first/second?
- **intel4-25** · low · line 2758<br>
  Unused field and unreachable branch: `first_instigator`, the second diplomacy dispatch, admirals' skill fields<br>
  **Fixed.** Removed the unreachable diplomacy case in details(); admirals keep maneuvering/coordination under their own names. `first_instigator` is read by `war_instigator`, so it stays.<br>
  Test: `tests/regression/test_intel4_characters.py::test_admiral_skills_keep_their_own_names_and_the_diplomacy_field_still_answers`
- **intel4-16** · low · line 2781<br>
  `country_name` ignores `original_tag`: a dynamic civil-war tag (D01) has no name and cannot be found by name<br>
  **Fixed.** `country_name` tries `original_tag` after the cosmetic tag and the tag itself, with the country's own ruling ideology, so a dynamic tag gets a name and is found by it.<br>
  Test: `tests/regression/test_intel4_decisions.py::test_dynamic_country_is_named_after_the_tag_it_split_from`
- **intel5-24** · low · line 2840<br>
  Dead fallback, unread fields and a swallow-all except in the supply, war and resource projections<br>
  **Fixed.** Removed the dead adjacency fallback in `province_links` and three unread building names; narrowed the swallow-all except in resources() to CopilotError. `first_instigator` is read, so it stays.
- **intel5-02** · medium · line 2852<br>
  `hoi4_get_logistics` does not count a subject's or overlord's hubs, ports and rail as 'your side' unless both share a faction<br>
  **Fixed with the finding it names.** Same root cause as invariants-05 (side built from faction members only). `supply_network` and `_border_state_supply` now use `own_side`(): faction, subjects, overlord.<br>
  Test: `tests/regression/test_intel5_logistics.py::test_logistics_counts_the_hub_and_port_of_a_subject_outside_the_faction`
- **claims1-02** · medium · line 2862<br>
  `hoi4_get_logistics` drops every hub/port key for armies with no friendly hub within 14 steps or cut off from it<br>
  **Fixed with the finding it names.** Same root cause as intel5-03: nearest() returned None. Rows now carry found false, `searched_steps` and `divisions_over_4_steps`; `whole_area_searched` marks an island or pocket.<br>
  Test: `tests/regression/test_intel5_logistics.py::test_an_army_cut_off_from_every_hub_keeps_its_hub_keys`
- **intel5-03** · medium · line 2862<br>
  `hoi4_get_logistics` gives no signal when no hub or port is reachable within its search radius, and never names the 14-step (borders: 8-step) radius<br>
  **Fixed.** No hub/port within 14 steps (borders: 8) gave no key at all. Now {found:false, `searched_steps}`; both limits are named in the evidence text and `BORDER_NOTE`.<br>
  Test: `tests/regression/test_intel5_logistics.py::test_no_hub_within_the_search_radius_is_said_outright`
- **intel5-06** · medium · line 2881<br>
  `rail_link` reports a supply hub as connected when no railway runs in the hub's own province<br>
  **Fixed.** `rail_link` started its walk at a built hub without railway in its own province. Now connected false with `rail_in_province` false and `rail_next_to`; queued hubs keep the documented looser rule.<br>
  Test: `tests/regression/test_intel5_logistics.py::test_a_hub_beside_the_railway_is_not_reported_as_rail_connected`
- **intel5-11** · low · line 2953<br>
  `hoi4_get_logistics` reports 0 hubs/ports/rail ('0 = none built') when the save has no province records or the map lacks the state<br>
  **Fixed.** `supply_network` had no "was it read" guard. Without a provinces block, or for a state the map lacks, counts, rail and hub distances are left out; `province_records` false / `on_map` false say why.<br>
  Test: `tests/regression/test_intel5_logistics.py::test_hubs_ports_and_rail_are_unknown_without_province_records_or_for_a_state_off_the_map`
- **regress1-07** · low · line 2953<br>
  `hoi4_get_logistics`: `supply_hubs_count` 0 / `ports_count` 0 ("none built") without province records in the save<br>
  **Fixed with the finding it names.** Same root cause and fix as intel5-11; `hoi4_get_logistics` now agrees with `hoi4_get_states` that a save without province records leaves hubs and ports unknown.<br>
  Test: `tests/regression/test_intel5_logistics.py::test_logistics_and_states_agree_that_a_save_without_province_records_has_unknown_ports`
- **intel5-10** · low · line 2996<br>
  Resource ledger multiplies subject contributions by efficiency but not own-state amounts, and leaves `top_states` amounts unrounded<br>
  **Fixed.** Efficiency was applied to subject origins but not to own states. Both lists now show saved amount x saved efficiency, add `amount_before_efficiency` where they differ, and round to 1 decimal.<br>
  Test: `tests/regression/test_intel5_economy.py::test_own_states_and_subjects_show_the_same_figure_for_the_same_origin_record`
- **intel5-22** · low · line 3005<br>
  `production_lines_need` in `hoi4_get_resources` is the sum of the lines' saved 'amount'; `hoi4_get_production` reads the same records' saved 'need' as the deficit<br>
  **Fixed.** `production_lines_need` carried the lines' saved amount. Key kept, value is now the sum of the saved need (as in `hoi4_get_production`); the saved amount moved to new `production_lines_use`.<br>
  Test: `tests/regression/test_intel5_economy.py::test_need_is_the_saved_need_in_resources_as_in_production`
- **intel5-19** · low · line 3062<br>
  Pending wargoals: no de-duplication across country blocks, and an expired record is still listed<br>
  **Open: needs the game.** No change: whether a wargoal is saved under both countries, or kept after it expired, is only shown on synthetic input. See `real_game_checks`.
- **intel5-05** · low · line 3095<br>
  Autonomy effects lose their description when the installed game has no localisation text for the saved key<br>
  **Fixed.** An effect key without localisation text lost its desc when game files were loaded. It now falls back to the saved key, like the level names.<br>
  Test: `tests/regression/test_intel5_economy.py::test_an_autonomy_effect_without_game_text_keeps_its_saved_key`
- **intel5-09** · low · line 3098<br>
  Autonomy effects list is cut to the first 8 without a marker while `effects_total` sums all of them<br>
  **Fixed.** effects was a bare [:8] slice in save order. With more than 8, the 8 largest by absolute value are kept and `effects_count` gives the full number; `effects_note` explains it.<br>
  Test: `tests/regression/test_intel5_economy.py::test_more_than_eight_autonomy_effects_keep_the_largest_and_say_how_many_there_are`
- **performance-09** · low · line 3121<br>
  Identical explanatory notes are repeated in every subject row and every compared country<br>
  **Fixed.** Row-independent notes are sent once per answer: autonomy `note/effects_note` -&gt; `autonomy_notes`; `how_the_game_counts` -&gt; `factories_owned_note`. The changelog lists the moved keys.<br>
  Test: `tests/regression/test_intel5_economy.py::test_explanations_that_are_the_same_in_every_row_are_given_once`
- **intel5-01** · medium · line 3165<br>
  Three-way war: a side's `casualties_suffered` takes the opposing side's internal-war losses and drops part of its own<br>
  **Fixed.** In a war graph without two clean sides a side was charged with the other side's internal losses. Each end of a bilateral war now counts for its own side; the note says so.<br>
  Test: `tests/regression/test_intel5_wars.py::test_three_way_war_counts_each_loss_for_the_side_that_suffered_it`
- **intel5-13** · low · line 3179<br>
  `hoi4_get_wars`: attackers/defenders decided by majority count of bilateral instigators, reported as `roles_known` true on a split vote<br>
  **Fixed.** Roles were a majority vote of instigators. Now: the only side that started wars attacks; if both did, the earliest-dated wars decide; a tie leaves `roles_known` false. Evidence text updated.<br>
  Test: `tests/regression/test_intel5_wars.py::test_the_side_that_opened_the_conflict_is_the_attacker_not_the_one_with_more_declarations`
- **intel5-12** · low · line 3192<br>
  `hoi4_get_wars`: `player_started` is false when the save does not record who started that bilateral war<br>
  **Fixed.** `player_started` is left out when no instigator is saved, and the evidence text says what a row without it means.<br>
  Test: `tests/regression/test_intel5_wars.py::test_player_started_is_left_out_when_the_save_names_no_instigator`
- **intel5-17** · low · line 3197<br>
  An enemy without recorded casualties loses `war_start`, `started_by` and `player_started` in `hoi4_get_wars`<br>
  **Fixed.** An enemy with 0/0 losses was reduced to its tag. `enemies_without_casualties` keeps the tags (the briefing reads them); new `enemies_without_casualties_facts` has `war_start` and who started it.<br>
  Test: `tests/regression/test_intel5_wars.py::test_an_enemy_without_losses_keeps_the_start_and_the_instigator_of_its_war`
- **intel5-16** · low · line 3214<br>
  `hoi4_get_wars` drops a pending wargoal held by a faction member against the player or another member<br>
  **Fixed.** `wargoals_within_your_side` required the player as holder. It now lists every pending wargoal with holder and target both in the faction; the note is reworded.<br>
  Test: `tests/regression/test_intel5_wars.py::test_wargoals_between_faction_members_are_listed_whoever_holds_them`
- **performance-17** · low · line 3239<br>
  `enemies_of` rescans all war relations once per ally and subject; under 1 ms in a normal war<br>
  **Fixed.** `enemies_of` filtered all war relations on every call. It now builds one tag -&gt; enemies table per war-relation list and returns a copy of the entry.<br>
  Test: `tests/regression/test_intel5_wars.py::test_enemies_of_reads_the_war_relations_once_however_large_the_faction`
- **invariants-05** · medium · line 3242<br>
  A subject outside the overlord's faction is 'your side' in wars but neutral for sea, air, logistics, pockets<br>
  **Fixed.** New `Intelligence.own_side`() = faction + subjects + overlord (minus enemies), used by `supply_network`, border supply and, as one-token edits, `sea_control`, `air_balance`, `_pocket`, `enemy_pockets`.<br>
  Test: `tests/regression/test_intel5_logistics.py::test_a_subject_outside_the_faction_is_on_the_players_side_on_the_map`
- **invariants-22** · medium · line 3276<br>
  State control is read from two save fields (state-level and province-level controller); tools disagree when a save has only one<br>
  **Open: needs the game.** No behaviour changed: which of states/&lt;id&gt;/controller and provinces/&lt;id&gt;/controller a real save writes decides which readers are wrong. A control test pins the case where both are written.<br>
  Test: `tests/regression/test_intel5_logistics.py::test_state_control_agrees_across_tools_when_the_save_writes_both_controller_fields`
- **intel5-04** · medium · line 3286<br>
  A saved state-level controller is ignored once the game map is loaded (state owner used instead)<br>
  **Open: needs the game.** Same open question as invariants-22: `province_controllers`() never reads the state-level controller. Left as is until a real save shows the layout; see `real_game_checks`.
- **intel5-25** · low · line 3509<br>
  Building-slot total adds the saved extra slots after the factor and reads no state-level slot modifiers; only the game can say whether that is right<br>
  **Open: needs the game.** Building-slot total keeps its stated formula; whether extra slots are multiplied and whether state-level slot modifiers apply needs the in-game tooltip.
- **intel6-22** · low · line 3519<br>
  Dead code: unreachable `GAME_FILES_UNAVAILABLE` in `free_slot_states`, unused parameters, a redundant sort and a dead else<br>
  **Fixed.** `GAME_FILES_UNAVAILABLE` was unreachable behind `require_map`(); unused parameters in `_group_extra` and `enemy_pockets`, a redundant sort and a dead branch are removed.<br>
  Test: `tests/regression/test_intel6_states.py::test_building_slots_without_game_files_name_the_game_files_and_no_parameter_is_unused`
- **intel5-15** · low · line 3527<br>
  `hoi4_get_states(free_slots=true`) labels every owned state 'owned non-core' when the country has no saved cores block<br>
  **Fixed with the finding it names.** Same root cause as intel6-15; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_states.py::test_free_slot_states_are_not_called_non_core_when_the_save_has_no_cores_block`
- **intel6-15** · low · line 3527<br>
  `free_slots` labels every owned state "owned non-core" when the country has no saved cores block<br>
  **Fixed.** Without a saved cores block every owned state was labelled owned non-core. Status is now "owned" and the note says the core split is unknown.<br>
  Test: `tests/regression/test_intel6_states.py::test_free_slot_states_are_not_called_non_core_when_the_save_has_no_cores_block`
- **claims1-17** · low · line 3543<br>
  `hoi4_get_states(free_slots=true`): limit is not the maximum; limit=1 returns 7-9 states, limit=80 still cuts<br>
  **Fixed with the finding it names.** Same root cause as intel6-11; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_states.py::test_free_slots_limit_is_the_number_of_states_returned`
- **intel5-18** · low · line 3543<br>
  `hoi4_get_states(free_slots=true`) ignores limit below 9: three rows per status are always returned<br>
  **Fixed with the finding it names.** Same root cause as intel6-11; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_states.py::test_free_slots_limit_is_the_number_of_states_returned`
- **intel6-11** · low · line 3543<br>
  `free_slots`: limit is not the number of states returned, and the "higher limit" hint is a dead end at the maximum of 80<br>
  **Fixed.** limit was applied per status with a floor of three. It is now the true maximum, shared round-robin; the cut text counts what is left and gives a usable hint.<br>
  Test: `tests/regression/test_intel6_states.py::test_free_slots_limit_is_the_number_of_states_returned`
- **invariants-11** · low · line 3543<br>
  `hoi4_get_states(free_slots=true`): limit=1 returns 7 rows, and the maximum 80 still cuts 35 states to 31<br>
  **Fixed with the finding it names.** Same root cause as intel6-11; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_states.py::test_free_slots_limit_is_the_number_of_states_returned`
- **intel6-19** · low · line 3565<br>
  `build_costs` note states fixed multipliers (x1.6 at level 3, x2.0 at level 5) whatever rule was read from the game files<br>
  **Fixed.** The note quoted x1.6 and x2.0 whatever rule the files held. The example multipliers are now computed from the rule that was read.<br>
  Test: `tests/regression/test_intel6_states.py::test_build_cost_note_gives_the_multipliers_of_the_rule_read_from_the_game_files`
- **intel5-20** · low · line 3607<br>
  State row shows `naval_base` 0 and `victory_points` 0 when the save has a provinces block but no record for that state<br>
  **Not confirmed.** Documented behaviour for sparse province records; the note in the answer says when the values are absent.
- **intel6-23** · medium · line 3618<br>
  `victory_points` is summed only from the save's province records and reads 0 when they carry no such key<br>
  **Open: needs the game.** `state_row` sums `victory_points` from the save province records only; behaviour unchanged until a real save shows whether those records carry the key.
- **intel2-25** · low · line 3628<br>
  `hoi4_get_states` fails with IndexError for a state whose provinces a later state file took over<br>
  **Fixed with the finding it names.** Same root cause as intel6-16; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_states.py::test_state_left_without_provinces_on_the_map_is_still_answered`
- **intel5-14** · low · line 3628<br>
  `hoi4_get_states` fails with IndexError for a state whose province list on the map is empty<br>
  **Fixed with the finding it names.** Same root cause as intel6-16; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_states.py::test_state_left_without_provinces_on_the_map_is_still_answered`
- **intel6-16** · low · line 3628<br>
  `hoi4_get_states` fails with IndexError for a state left without provinces by a doubly listed province<br>
  **Fixed.** `state_row` indexed the first province of an empty list. A state without provinces on the map is answered without a region.<br>
  Test: `tests/regression/test_intel6_states.py::test_state_left_without_provinces_on_the_map_is_still_answered`
- **intel6-21** · low · line 3682<br>
  `controlled_by`: own and foreign state lists stop at 30 (partly held: 8) with a "+N more" pseudo-row that no argument can lift<br>
  **Fixed.** Lists stopped at 30/8 with a "+N more" pseudo-row. limit now raises the caps, the pseudo-row is gone and `<list>_cut` carries total/returned/truncated.<br>
  Test: `tests/regression/test_intel6_states.py::test_controlled_by_lists_every_state_the_limit_allows_and_counts_the_rest`
- **intel6-25** · medium · line 3733<br>
  No test anywhere covers pockets, encirclement, enemy fronts, land combat, build costs or the newer state fields<br>
  **Fixed.** No test covered these projections. The regression suite now builds synthetic maps for pockets, fronts, land battles, building slots, build costs and split states.<br>
  Test: `tests/regression/test_intel6_theatres.py::test_land_battles_army_group_orders_and_split_states_are_read`
- **intel6-04** · medium · line 3740<br>
  Pocket detection counts only faction members as friendly; a subject's or access-giver's land is a wall<br>
  **Fixed.** Only faction members counted as friendly land. New `_land_sides` adds subjects, overlords and countries granting military access, minus enemies, for own and enemy pockets.<br>
  Test: `tests/regression/test_intel6_pockets.py::test_land_of_a_subject_or_of_a_country_granting_access_is_friendly_in_pocket_checks`
- **regress1-01** · low · line 3768<br>
  `hoi4_get_army_theatres` fails outright when a pocket spans a named and an unnamed state<br>
  **Fixed with the finding it names.** Same root cause as intel6-07; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_pockets.py::test_pocket_over_a_named_and_an_unnamed_state_is_answered`
- **intel6-01** · high · line 3778<br>
  encirclement marks any land without a friendly capital as a cut-off pocket, even at peace with no enemy<br>
  **Fixed.** Land with no route to the capital was always a pocket. Now cut off only when hostile land (and no neutral land) rings it; otherwise `cut_off` false with a reason.<br>
  Test: `tests/regression/test_intel6_pockets.py::test_island_garrison_is_no_pocket_without_hostile_land_around_it`
- **intel6-07** · medium · line 3778<br>
  `hoi4_get_army_theatres` fails with `UNRECOGNIZED_LAYOUT` when a pocket spans a named and an unnamed state (sorted() over str and int)<br>
  **Fixed.** sorted() over state names failed when a pocket held a named and an unnamed state. Pocket state lists are now sorted as text.<br>
  Test: `tests/regression/test_intel6_pockets.py::test_pocket_over_a_named_and_an_unnamed_state_is_answered`
- **invariants-02** · high · line 3778<br>
  Encirclement reports a 'pocket' for any division not land-connected to the capital, even at peace<br>
  **Fixed with the finding it names.** Same root cause as intel6-01; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_pockets.py::test_island_garrison_is_no_pocket_without_hostile_land_around_it`
- **regress1-02** · high · line 3778<br>
  encirclement reports an island or overseas garrison as a cut-off 'pocket', even at peace<br>
  **Fixed with the finding it names.** Same root cause as intel6-01; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_pockets.py::test_island_garrison_is_no_pocket_without_hostile_land_around_it`
- **intel6-12** · low · line 3865<br>
  Army encirclement: two separate pockets in one state are merged into one row and share the first pocket's port note<br>
  **Fixed.** Pockets were grouped by state names, merging separate pockets and their port note. They are now grouped per pocket.<br>
  Test: `tests/regression/test_intel6_pockets.py::test_two_separate_pockets_in_one_state_stay_two_rows`
- **intel6-24** · low · line 3929<br>
  `virtual_creator` is tested with Block.get, which never returns a block value<br>
  **Open: needs the game.** `virtual_creator` is still read as a scalar; a real save must show whether it is written as a scalar or as an { id type } block.
- **regress1-03** · medium · line 3957<br>
  Army theatres cut orders to 6, enemy fronts to 10 and own pockets to 3 with no count or flag<br>
  **Fixed.** Orders, enemy fronts and pockets were shortened silently. Each now has a sibling `<list>_cut` with total/returned/truncated, reported under `data.lists_cut`.<br>
  Test: `tests/regression/test_intel6_theatres.py::test_orders_enemy_fronts_and_pockets_that_are_shortened_carry_a_count`
- **claims1-09** · low · line 4004<br>
  `hoi4_get_army_theatres` keeps 22 armies per theatre with no standard cut signal and no way to reach the rest; KNOWN-ISSUES says "no row limit"<br>
  **Fixed with the finding it names.** Same root cause as regress3-01; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_theatres.py::test_armies_left_out_of_a_theatre_are_counted_and_can_be_asked_for`
- **docs-04** · low · line 4004<br>
  `hoi4_get_army_theatres` is documented as "no row limit" but keeps the 22 largest armies per theatre, marked only by ad-hoc keys<br>
  **Fixed with the finding it names.** Same root cause as regress3-01; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_theatres.py::test_armies_left_out_of_a_theatre_are_counted_and_can_be_asked_for`
- **regress3-01** · medium · line 4005<br>
  `hoi4_get_army_theatres` cuts armies to 22 (unfetchable) and silently cuts orders to 6 and enemy fronts to 10<br>
  **Fixed.** `armies_cut` marks the 22-army cut, and `hoi4_get_army_theatres` takes limit and theatre.<br>
  Test: `tests/regression/test_intel6_theatres.py::test_armies_left_out_of_a_theatre_are_counted_and_can_be_asked_for`
- **intel6-06** · medium · line 4038<br>
  `enemy_fronts` `enemy_states` and `enemy_ports` are an arbitrary pick from a 120-province flood, cut at 8 and 6 without a marker<br>
  **Fixed.** Enemy states and ports behind a front came in set or id order. Now breadth-first from the front, nearest first (ports: nearest, then largest), with cut markers.<br>
  Test: `tests/regression/test_intel6_theatres.py::test_enemy_states_and_ports_behind_a_front_are_listed_nearest_first`
- **claims1-24** · low · line 4046<br>
  Fixed explanatory text (0.9-2.6 KB per call) is sent with every answer, even one with no rows to explain<br>
  **Fixed.** The legend names only fields present and is short when there are no rows (army theatres, states), and the legend of available actions explains only the parts asked for. The fixed texts of the borders and supply answers are unchanged.<br>
  Test: `tests/regression/test_intel6_theatres.py::test_the_legend_explains_only_what_the_answer_holds` · `tests/regression/test_service_answers.py::test_the_legend_explains_only_the_parts_that_were_asked_for`
- **protocol-23** · low · line 4046<br>
  Fixed legend text is sent with empty results: 93% of an empty `hoi4_get_army_theatres` answer<br>
  **Fixed.** An answer with no theatres or no matching state was mostly fixed legend. Both are now a short sentence.<br>
  Test: `tests/regression/test_intel6_theatres.py::test_the_legend_explains_only_what_the_answer_holds`
- **claims2-10** · low · line 4078<br>
  `hoi4_get_world_overview` 'country tags present' lists tags that own nothing, in save order, and cannot be read past 200<br>
  **Fixed with the finding it names.** Same root cause as intel6-20; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_numbers.py::test_world_overview_lists_the_countries_that_hold_states_and_the_tension_as_saved`
- **intel6-20** · low · line 4078<br>
  World overview lists tags that own no state as "country tags present"; `world_tension_raw` is the capped percentage / 100<br>
  **Fixed.** `country_tags` listed tags without land and `world_tension_raw` was pct/100. Tags now own a state (player first); raw is the saved value; `world_tension_pct` added.<br>
  Test: `tests/regression/test_intel6_numbers.py::test_world_overview_lists_the_countries_that_hold_states_and_the_tension_as_saved`
- **performance-18** · low · line 4082<br>
  Briefing builds production, army, air and diplomacy twice per call (about 2.5 ms of a 6.8 ms warm call)<br>
  **Fixed.** Briefing built production, army and air twice; metrics() now reuses the sections. The wars answer still reads diplomacy and guarantees twice.<br>
  Test: `tests/regression/test_intel6_numbers.py::test_briefing_builds_production_army_and_air_once`
- **claims1-16** · low · line 4085<br>
  Key-number rows carry the whole construction panel; the briefing sends the same factory summary twice<br>
  **Fixed with the finding it names.** Same root cause as intel6-03; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_numbers.py::test_key_number_rows_hold_numbers_and_twelve_countries_fit_the_default_budget`
- **intel6-03** · medium · line 4085<br>
  metrics() splats the whole factory summary: `hoi4_compare_countries` can fail at its documented 12 countries<br>
  **Fixed.** metrics() spread the whole factory panel into every row. Rows now hold numbers only: scalar counts, `resource_deficits` and `factories_owned` as civilian/military/dockyards.<br>
  Test: `tests/regression/test_intel6_numbers.py::test_key_number_rows_hold_numbers_and_twelve_countries_fit_the_default_budget`
- **invariants-03** · low · line 4085<br>
  `hoi4_compare_countries`: 12 countries with 8 non-core factory states each exceed the budget (panel per row)<br>
  **Fixed with the finding it names.** Same root cause as intel6-03; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_numbers.py::test_key_number_rows_hold_numbers_and_twelve_countries_fit_the_default_budget`
- **regress1-13** · medium · line 4085<br>
  metrics() spreads the whole factory summary into every row: explanation repeated per country/save, 12 countries overflow the budget<br>
  **Fixed with the finding it names.** Same root cause as intel6-03; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_numbers.py::test_key_number_rows_hold_numbers_and_twelve_countries_fit_the_default_budget`
- **intel6-14** · low · line 4100<br>
  `FOCUS_SLOT_CHECK` accepts current "", none and 0 as "no focus" but then reports 0 saved days<br>
  **Fixed.** Saved focus days were computed only when the current key was absent. Every no-focus spelling now reads the saved progress; unknown is said, not shown as 0.<br>
  Test: `tests/regression/test_intel6_briefing.py::test_every_spelling_of_no_focus_reports_the_saved_focus_days`
- **intel6-17** · low · line 4111<br>
  Briefing factory request-gap fallback runs only when the active count is missing, not the requested count<br>
  **Fixed.** The request-gap fallback ran only when the active total was missing. It now also runs when the requested total is missing.<br>
  Test: `tests/regression/test_intel6_briefing.py::test_factory_request_gap_is_reported_from_the_complete_lines_when_one_line_lacks_a_count`
- **intel6-13** · low · line 4116<br>
  `AIR_MISSION_EFFECTIVENESS_LOW` looks at the first 200 wings only, and its evidence ignores limit<br>
  **Fixed.** The air alert read the first 200 wings and listed all low wings. It reads every wing; evidence has `low_wings`, at most limit rows and `wings_cut`.<br>
  Test: `tests/regression/test_intel6_briefing.py::test_air_alert_looks_at_every_wing_and_its_evidence_keeps_to_the_limit`
- **invariants-21** · low · line 4123<br>
  A country block without data gets alerts 'none: true', `armies_total` 0 and `active_mission_wings` 0 instead of unknown<br>
  **Fixed.** alerts.none only when a check had data; `alerts.not_checked` names missing inputs. Air wings without a wing layout and armies without unit data are left out instead of 0.<br>
  Test: `tests/regression/test_intel6_briefing.py::test_briefing_of_a_country_without_saved_values_does_not_claim_there_are_no_alerts` · `tests/regression/test_intel5_logistics.py::test_armies_are_unknown_not_none_when_the_save_holds_no_unit_data`
- **intel6-10** · low · line 4124<br>
  The campaign briefing carries the factory summary twice, value for value, and computes production and air twice<br>
  **Fixed.** Briefing metrics no longer repeat `consumer_goods`, `construction_panel` or the long `factories_owned` block; the plain counts stay for comparisons.<br>
  Test: `tests/regression/test_intel6_numbers.py::test_briefing_metrics_do_not_repeat_the_factory_panel`
- **intel6-18** · low · line 4124<br>
  Briefing thresholds sentence about requested factories is clumsy but can be read as the rule the code applies<br>
  **Not confirmed.** The sentence can be read as the rule the code applies.
- **claims2-11** · low · line 4143<br>
  `hoi4_compare_saves` and `hoi4_get_campaign_history` disagree on "same campaign" (DLC/mod list, missing id)<br>
  **Fixed with the finding it names.** Same root cause as intel6-08; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_compare.py::test_saves_of_one_campaign_compare_when_the_dlc_or_mod_list_changed`
- **intel6-08** · medium · line 4145<br>
  Save comparison answers `CAMPAIGN_MISMATCH` for one campaign (same `game_unique_id`) when its mod or DLC list changed or was only reordered<br>
  **Fixed.** Mod/DLC lists were compared as ordered lists and any difference refused. With a shared campaign id a changed list is a warning; order never matters.<br>
  Test: `tests/regression/test_intel6_compare.py::test_saves_of_one_campaign_compare_when_the_dlc_or_mod_list_changed`
- **claims2-02** · medium · line 4164<br>
  `hoi4_compare_saves` (and briefing `change_since_previous`) omit owned factories, resource deficits and all other nested metrics<br>
  **Fixed with the finding it names.** Same root cause as intel6-05; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_compare.py::test_compare_saves_shows_owned_factories_and_resource_deficits_and_no_empty_row`
- **claims2-22** · low · line 4164<br>
  `hoi4_compare_saves` and `hoi4_get_campaign_history` return the full save provenance without debug<br>
  **Fixed.** `compare_snapshots` sends compact before/after unless debug is set, and the save records of comparisons and history rows drop their provenance fields unless debug.<br>
  Test: `tests/regression/test_intel6_compare.py::test_compare_saves_sends_the_full_provenance_only_for_debug`
- **intel6-05** · medium · line 4164<br>
  `hoi4_compare_saves` drops every dict-valued metric: factories owned and resource deficits never appear<br>
  **Fixed.** Dict-valued metrics were dropped. Rows are now flattened (`factories_owned.civilian`, `resource_deficits.steel`); rows unknown in both saves are omitted.<br>
  Test: `tests/regression/test_intel6_compare.py::test_compare_saves_shows_owned_factories_and_resource_deficits_and_no_empty_row`
- **invariants-25** · low · line 4164<br>
  `hoi4_compare_saves` omits the owned-factory totals and emits metric rows that hold only a name<br>
  **Fixed with the finding it names.** Same root cause as intel6-05; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_compare.py::test_compare_saves_shows_owned_factories_and_resource_deficits_and_no_empty_row`
