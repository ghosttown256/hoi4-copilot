# Audit of 1.0.0: Requirements, available actions, peace conferences and estimates

Part of the [audit of version 1.0.0](../AUDIT-1.0.0.md). 94 findings on this page: 80 fixed, 14 open until someone checks them in the real game, 0 not changed or not confirmed.

Each entry gives the finding's number, its severity and the line in the file as it was in
version 1.0.0 (commit `7a7f226`), then the finding in one sentence, then what was done and the
test that now guards it. Tests are named as `file::function`; run one with
`python -m pytest "<that text>"`.

On this page:

- [`src/hoi4_copilot/actions.py`](#srchoi4_copilotactionspy) (29)
- [`src/hoi4_copilot/ingredients.py`](#srchoi4_copilotingredientspy) (13)
- [`src/hoi4_copilot/peace.py`](#srchoi4_copilotpeacepy) (21)
- [`src/hoi4_copilot/triggers.py`](#srchoi4_copilottriggerspy) (31)

## `src/hoi4_copilot/actions.py`

- **actions-18** · medium · line 143<br>
  Unverified save shapes behind active, cooldown and taken-once status; state=completed is read two ways in one answer<br>
  **Open: needs the game.** Save layout unverified. Provable half fixed: only state=active (or `decision_to_remove`) is "active", as `has_decision` reads it; any other saved state is passed on and the row is unknown.<br>
  Test: `tests/regression/test_actions_decisions.py::test_saved_state_completed_is_not_read_as_active_in_one_place_only`
- **actions-11** · medium · line 147<br>
  A 0-day cooldown marker is expired in `decision_to_re_enable` but 'on cooldown' in `active_timed_decision`<br>
  **Fixed.** `active_timed_decision` in `re_enable_cooldown` counted as cooldown whatever its days. A cooldown now needs days &gt; 0 in both lists.<br>
  Test: `tests/regression/test_actions_decisions.py::test_zero_day_cooldown_marker_is_expired_in_both_lists`
- **actions-08** · medium · line 238<br>
  A decision category's own `available` is not evaluated: its decisions are ready "yes" and the category sorts first<br>
  **Fixed.** Category `available` was only labelled. It is evaluated once and added to every decision ("category: ..."); the category carries available yes/no/unknown instead of `not_evaluated`.<br>
  Test: `tests/regression/test_actions_decisions.py::test_category_available_rule_gates_every_decision_in_it`
- **regress2-18** · low · line 250<br>
  `fire_only_once` decision with a 0-day re-enable marker is left out of the answer; the save layout behind it is unverified<br>
  **Open: needs the game.** Whether a 0-day re-enable marker means "taken for good" needs a real save. Behaviour kept; the category now counts such rows in `taken_once_omitted`.<br>
  Test: `tests/regression/test_actions_decisions.py::test_one_shot_decision_already_taken_is_counted`
- **actions-24** · low · line 270<br>
  Decisions with `target_non_existing` = yes get `targets_ready` 0 and a confident ready no; generic ones vanish<br>
  **Fixed.** `target_non_existing` was not read. Listed targets that do not exist are now evaluated; without a list "none ready" becomes unknown and the key is named in `not_evaluated`.<br>
  Test: `tests/regression/test_actions_decisions.py::test_target_non_existing_decision_can_target_a_country_that_does_not_exist`
- **regress2-10** · low · line 270<br>
  Save without a states block: a listed country target is counted ready although its existence is unknown<br>
  **Fixed.** With no states block (existence unknown) a passing listed target was counted ready. It is now an unknown target, never a ready one.<br>
  Test: `tests/regression/test_actions_decisions.py::test_without_a_states_block_a_listed_country_target_is_not_ready`
- **actions-06** · medium · line 289<br>
  A running decision or mission is dropped when its visibility is false or unknown, or its category is hidden or unknown<br>
  **Fixed.** Visibility filters ran before the saved status was read. A decision the save marks as running is always listed (visible no/unknown on the row), and its category with it.<br>
  Test: `tests/regression/test_actions_decisions.py::test_running_decision_is_listed_whatever_its_visibility`
- **actions-23** · low · line 292<br>
  A decision cost that is not a bare number (script constant, variable) is dropped: no cost, ready yes<br>
  **Fixed.** A cost written as @constant or variable was dropped. The row now shows `cost_text`, has an unknown requirement and no `max_now`. Resolving the constant belongs to the index.<br>
  Test: `tests/regression/test_actions_decisions.py::test_cost_that_is_not_a_number_is_an_unknown_price`
- **performance-11** · low · line 385<br>
  `hoi4_get_available_actions` re-checks every state-targeted decision against every state on each call<br>
  **Fixed.** Every call re-evaluated all decisions. The evaluated list is kept per save context, country and category filter (max 8); limit is applied to a deep copy.<br>
  Test: `tests/regression/test_actions_decisions.py::test_state_targets_are_evaluated_once_per_save_and_country`
- **actions-03** · medium · line 396<br>
  State-targeted decisions never consult the saved per-target active/cooldown status; country-targeted ones do<br>
  **Fixed.** The state loop never looked up the saved per-target status. It now does, like the country loop: such a state is not ready, with "already active" / "on cooldown".<br>
  Test: `tests/regression/test_actions_decisions.py::test_state_target_running_or_cooling_down_is_not_ready`
- **regress2-11** · low · line 401<br>
  Available actions: per-target failed reasons cut to 2, focus excludes to 3, description at 200 chars, none flagged<br>
  **Fixed with the finding it names.** Same root cause as actions-22. Test corrected: two of its four rules now evaluate unknown, so four decided rules are used.<br>
  Test: `tests/regression/test_actions_decisions.py::test_failed_rules_of_a_target_that_is_not_ready_carry_a_count`
- **actions-05** · medium · line 426<br>
  Generic decisions that are not ready or of unknown visibility are dropped from the default answer with no count<br>
  **Fixed.** Generic rows were dropped unseen. Now counted: `not_ready_omitted`, `visibility_unknown_omitted` (in hidden and `decisions_total`), `visibility_unknown_categories` and `omitted_note`.<br>
  Test: `tests/regression/test_actions_decisions.py::test_default_answer_counts_every_generic_decision_it_leaves_out`
- **claims1-10** · medium · line 426<br>
  Generic decisions that are not ready are left out of `hoi4_get_available_actions` and of `decisions_total` without any sign<br>
  **Fixed with the finding it names.** Same root cause as actions-05. `decisions_total` and the category hidden count now include the omitted rows, so they agree with a call that names the category.<br>
  Test: `tests/regression/test_actions_decisions.py::test_decisions_total_is_the_same_with_and_without_the_category_filter`
- **actions-01** · medium · line 434<br>
  `custom_cost_trigger` and inactive missions are only labelled: row stays ready yes with `max_now`<br>
  **Fixed.** `custom_cost_trigger` is evaluated ("custom cost: ...") and gives no `max_now`. A mission that is not running is ready no (unknown without `decision_status`) and never counted ready.<br>
  Test: `tests/regression/test_actions_decisions.py::test_custom_cost_is_evaluated_and_a_mission_is_never_ready_yes`
- **skill-10** · low · line 442<br>
  `hoi4_get_available_actions` omits `max_now` when it is 1, while `core_decisions` writes 1 and 0 and omits only unknown<br>
  **Fixed.** `max_now` was left out when it was 1. It is written whenever a number is known; absent now means unknown.<br>
  Test: `tests/regression/test_actions_decisions.py::test_max_now_is_written_when_it_is_one`
- **actions-13** · medium · line 460<br>
  The row limit is spent on not-ready rows of the first category while ready rows of later categories are cut<br>
  **Fixed.** The limit was spent category by category. Rows are now picked by readiness across all categories (yes, unknown, no); grouping and hidden counts stay.<br>
  Test: `tests/regression/test_actions_decisions.py::test_row_limit_keeps_ready_rows_of_every_category`
- **actions-02** · medium · line 467<br>
  Category asked for by name with only hidden decisions is dropped; answer says "no decision category matched"<br>
  **Fixed.** The final filter dropped a category that had only `not_visible_yet`. It is kept; `categories_matched` added; the service match note is built from the categories, not `decisions_total`.<br>
  Test: `tests/regression/test_actions_decisions.py::test_category_asked_by_name_with_only_hidden_decisions_is_returned`
- **actions-09** · medium · line 485<br>
  Joint focuses are never offered although the index and the lookup tool assign them to the tree<br>
  **Fixed.** Tree membership is built from the index (`tree` or `trees`); the second parser is gone.<br>
  Test: `tests/regression/test_actions_focuses.py::test_joint_focus_the_tree_pulls_in_is_offered`
- **actions-17** · medium · line 503<br>
  Unverified: which key names the focus tree in a real save; without one, focuses are unknown unless a non-shared focus is running<br>
  **Open: needs the game.** Which save key names the tree is unverified. Added a labelled fallback: the tree is inferred when the current or completed focuses point to exactly one tree, otherwise unknown.<br>
  Test: `tests/regression/test_actions_focuses.py::test_tree_is_inferred_only_when_the_saved_focuses_point_to_exactly_one`
- **actions-16** · low · line 507<br>
  No tree key in the save and a joint focus in progress: the tree is reported as 'joint' and every joint focus is offered<br>
  **Fixed.** The pseudo-tree "joint" was taken for a tree. shared and joint are both excluded; a shared or joint focus in progress names the one tree that pulls it in, else unknown.<br>
  Test: `tests/regression/test_actions_focuses.py::test_joint_focus_in_progress_names_the_tree_that_pulls_it_in`
- **regress2-14** · low · line 507<br>
  A joint focus in progress names a tree 'joint' and lists every joint focus as the country's focus tree<br>
  **Fixed with the finding it names.** Same root cause as actions-16. Test corrected: absent values are dropped from the answer, so it reads them with .get / key absence.<br>
  Test: `tests/regression/test_actions_focuses.py::test_joint_focus_no_tree_pulls_in_identifies_no_tree`
- **actions-14** · medium · line 528<br>
  Focuses of a capitulated country are ready 'yes'; `available_if_capitulated` is read nowhere<br>
  **Fixed.** focuses() ignored capitulation. For a capitulated country a focus without `available_if_capitulated` = yes is ready no with the reason; the focus in progress is left alone.<br>
  Test: `tests/regression/test_actions_focuses.py::test_capitulated_country_can_start_only_focuses_that_allow_it`
- **actions-15** · low · line 533<br>
  Focus days are hard-coded as cost x 7, and the focus in progress shows only its full length<br>
  **Fixed.** Days were cost x 7. They now use `focus_point_days`() like the lookup and the focus section; the row in progress gets `days_left` from the saved progress.<br>
  Test: `tests/regression/test_actions_focuses.py::test_focus_days_follow_the_installed_define_and_the_row_in_progress_tells_days_left`
- **claims1-19** · low · line 533<br>
  Focus length is hard-coded as cost x 7 in `hoi4_get_available_actions`; lookup and briefing read the define<br>
  **Fixed with the finding it names.** Same root cause as actions-15 (literal 7 instead of the define).<br>
  Test: `tests/regression/test_actions_focuses.py::test_focus_days_follow_the_installed_define_and_the_row_in_progress_tells_days_left`
- **invariants-15** · low · line 533<br>
  Focus length is cost x fixed 7 in `hoi4_get_available_actions` but cost x the game define in two other tools<br>
  **Fixed with the finding it names.** Same root cause as actions-15 (literal 7 instead of the define).<br>
  Test: `tests/regression/test_actions_focuses.py::test_focus_days_follow_the_installed_define_and_the_row_in_progress_tells_days_left`
- **regress2-15** · low · line 533<br>
  Focus days: available actions hard-codes 7 days per point while the lookup reads `NFocus.FOCUS_POINT_DAYS`<br>
  **Fixed with the finding it names.** Same root cause as actions-15 (literal 7 instead of the define).<br>
  Test: `tests/regression/test_actions_focuses.py::test_focus_days_follow_the_installed_define_and_the_row_in_progress_tells_days_left`
- **actions-07** · medium · line 543<br>
  `allow_branch` is never evaluated: closed branches and both DLC variants of a branch are listed ready "yes"<br>
  **Fixed.** Stable `allow_branch` gates are evaluated, and `has_dlc` follows the dlcs list of the save.<br>
  Test: `tests/regression/test_actions_focuses.py::test_closed_branch_is_left_out_and_one_dlc_variant_is_ready`
- **actions-22** · low · line 546<br>
  Focus excludes, focus description and per-target failed reasons are cut without any marker<br>
  **Fixed.** Bare slices replaced by the module helpers: `excludes_total`, `failed_total` per target, and description cut at a word with `description_truncated`.<br>
  Test: `tests/regression/test_actions_focuses.py::test_cut_excludes_and_description_say_they_were_cut`
- **actions-12** · medium · line 548<br>
  `leads_to` advertises focuses that a completed mutually exclusive focus has locked out<br>
  **Fixed.** `leads_to` kept successors a completed focus excludes or whose other prerequisite is excluded. They are dropped; open extra prerequisites are named ("also needs ...").<br>
  Test: `tests/regression/test_actions_focuses.py::test_leads_to_leaves_out_what_a_completed_focus_has_locked_out`

## `src/hoi4_copilot/ingredients.py`

- **ingredients-02** · medium · line 63<br>
  Held sources that cannot be read are dropped silently; `not_counted` stays empty and `sources_read` still lists their carrier<br>
  **Fixed.** Held keys missing from the game files, province landmarks without a map and an unresolvable leader were dropped silently. They are now named in `not_counted` (cut at 12, with a count).<br>
  Test: `tests/regression/test_ingredients_estimates.py::test_held_sources_that_cannot_be_read_are_named_in_not_counted`
- **ingredients-11** · low · line 65<br>
  A held modifier set through a script constant (@name) is neither counted nor named in `not_counted`<br>
  **Fixed.** A modifier set as @name was dropped. The constant is now resolved from its own file (last definition before the use); one the file does not define is named in `not_counted` for that modifier.<br>
  Test: `tests/regression/test_ingredients_estimates.py::test_script_constant_in_a_held_modifier_is_resolved_or_named`
- **ingredients-21** · low · line 94<br>
  A targeted decision present in `decision_to_remove` and in `active_targeted_decision` would be counted twice<br>
  **Open: needs the game.** No change: whether a running targeted decision is saved in `decision_to_remove` as well as in `active_targeted_decision` needs a real save.
- **ingredients-22** · low · line 123<br>
  A landmark saved under the state buildings and under provinces/&lt;id&gt;/buildings would be counted twice<br>
  **Open: needs the game.** No change: whether a landmark is saved under the state buildings, under provinces/&lt;id&gt;/buildings, or both needs a real save.
- **ingredients-01** · medium · line 143<br>
  Dynamic modifiers saved with enabled=no are summed into stability and political power; only the first `dynamic_modifier` block is read<br>
  **Fixed.** Only the first `dynamic_modifier` block was read and enabled=no was ignored. Every block is read and disabled entries are skipped, as the trigger reader does.<br>
  Test: `tests/regression/test_ingredients_estimates.py::test_dynamic_modifier_saved_as_disabled_is_left_out_and_every_block_is_read`
- **ingredients-19** · low · line 196<br>
  Doctrine rewards and milestones: a modifier nested under `modifier = { }` is not read; `mastery` lands in values (harmless)<br>
  **Open: needs the game.** Nested modifier = { } in doctrine rewards and milestones still not read (file shape unknown here). Layout-independent part done: bookkeeping keys such as mastery are no longer read as modifiers.
- **ingredients-25** · low · line 243<br>
  Balance of power with unknown template or value outside every range is dropped with no `not_counted` entry<br>
  **Fixed.** An undefined template or a value outside every range was skipped silently; now named in `not_counted`. The audit test indexed est["lines"], which an answer without lines does not have; corrected.<br>
  Test: `tests/regression/test_ingredients_estimates.py::test_balance_of_power_that_cannot_be_placed_is_named`
- **ingredients-06** · low · line 264<br>
  Ruling leader traits are read from the first character sharing the token/template, not from the ruling character id<br>
  **Fixed.** Leader traits were looked up by token, so characters made from one template were confused. The ruling party's leader is now read by its saved character id.<br>
  Test: `tests/regression/test_ingredients_estimates.py::test_ruling_leader_traits_come_from_the_ruling_character_id_not_a_shared_template`
- **ingredients-10** · low · line 269<br>
  The ruling character's first `country_leader` role is used, whatever the ruling ideology<br>
  **Fixed.** Layout-independent fix: with one saved role nothing changes; with several, the role of the ruling party (or one of its ideology types) is used, otherwise the leader is named in `not_counted`.<br>
  Test: `tests/regression/test_ingredients_estimates.py::test_leader_with_several_roles_gives_the_ruling_partys_role_or_is_named`
- **ingredients-05** · low · line 283<br>
  `lines_for(scale=1`) rounds factors to 2 decimals before they are used: advisor and law prices, popularity factor and overlord share are off<br>
  **Fixed.** `lines_for` rounded to two decimals even with scale=1, where callers multiply with the value. A factor (scale=1) now keeps six decimals; percentages keep two.<br>
  Test: `tests/regression/test_ingredients_estimates.py::test_factor_with_a_third_decimal_reaches_prices_and_shares_unrounded`
- **intel1-07** · low · line 283<br>
  `lines_for`() rounds each value to two decimals; scale=1 callers then multiply with the rounded factor<br>
  **Fixed with the finding it names.** Same root cause and fix as ingredients-05 (two-decimal rounding in `lines_for` with scale=1).<br>
  Test: `tests/regression/test_ingredients_estimates.py::test_cost_factor_is_shown_with_its_third_decimal`
- **hygiene-06** · low · line 308<br>
  The 'carrier audit' that the module says fails on a new modifier source is never run, cannot fail, and sees only allow-listed folders<br>
  **Fixed.** The carrier check was never run and could not fail. Added unhandled() and `python -m hoi4_copilot.ingredients "<game folder>"` (exit 1 on an unlisted carrier); docstring now states its limits.<br>
  Test: `tests/regression/test_ingredients_estimates.py::test_carrier_check_lists_a_carrier_the_estimates_do_not_read_and_fails`
- **ingredients-08** · low · line 308<br>
  The 'carrier audit' the module docstring relies on is never run, cannot see common/modifiers, and labels unread nested keys 'read'<br>
  **Fixed with the finding it names.** Same root cause and fix as hygiene-06. Limits that remain (common/modifiers not covered, deep keys labelled read) are stated in the module docstring; they sit in `gamefiles.modifier_carriers`.<br>
  Test: `tests/regression/test_ingredients_estimates.py::test_carrier_check_lists_a_carrier_the_estimates_do_not_read_and_fails`

## `src/hoi4_copilot/peace.py`

- **peace-14** · medium · line 101<br>
  A bid's turn is the index of its bidding block per country; skipped turns and long-standing demands may be misnumbered<br>
  **Open: needs the game.** Turn numbering by bidding-block index and turns-standing count left as they are; needs a turn-3+ save where a winner skipped a turn.
- **peace-13** · medium · line 127<br>
  State value inputs to confirm against the game: province buildings, extra slots, saved resources, damaged levels<br>
  **Open: needs the game.** Value inputs (province buildings, shared slots, saved resources, damaged levels) not changed; needs the in-game value tooltip of three states.
- **peace-19** · low · line 135<br>
  State value: a missing `manpower_pool` or a building unknown to the game files is priced as 0 with no flag in either tool<br>
  **Fixed.** Missing value inputs were priced as 0 silently. value.note now names missing population and undefined buildings; `hoi4_get_wars` rows and `per_loser` carry `value_unsure`.<br>
  Test: `tests/regression/test_peace_prices.py::test_missing_value_input_is_named_and_flagged`
- **peace-21** · low · line 138<br>
  Peace cost is rounded from a state value already rounded to one decimal: off by one against the module's own definition<br>
  **Fixed.** Cost was rounded from the one-decimal total. The exact value is now kept and multiplied; value.total is the exact total rounded to one decimal.<br>
  Test: `tests/regression/test_peace_prices.py::test_cost_is_the_exact_value_times_the_modifiers_rounded_once`
- **peace-06** · medium · line 284<br>
  Scope word as trigger value (`has_government` = ROOT, `original_tag` = ROOT, tag = root) gives a definite False<br>
  **Fixed.** `tag/original_tag/has_government` compared a scope word as text. Scope words now resolve in any letter case; one that leads nowhere is unknown, not False.<br>
  Test: `tests/regression/test_peace_prices.py::test_scope_word_as_trigger_value_is_resolved_in_any_letter_case`
- **peace-05** · low · line 292<br>
  Absent `major` key is a definite "not a major" in peace prices but unknown in the shared evaluator; only a real save tells which is right<br>
  **Open: needs the game.** `is_major` on an absent `major` key left as a definite no; needs one real save to see whether majors always carry major=yes.
- **peace-03** · medium · line 331<br>
  `exists = yes` is True (and `exists = no` False) for any tag with a country block, also for a country that owns no state<br>
  **Fixed.** `exists` returned the literal for any tag with a country block. Now answered from the state owners (existing()); unknown without a states block.<br>
  Test: `tests/regression/test_peace_prices.py::test_exists_is_answered_from_the_state_owners`
- **peace-04** · medium · line 361<br>
  `is_fully_controlled_by` also requires ownership, so it is a definite no for every loser-owned state a winner holds<br>
  **Fixed.** `is_fully_controlled_by` also required ownership. Now: controller must be the tag, then province control decides; without the map it is unknown (listed, `cost_range`), never a silent no.<br>
  Test: `tests/regression/test_peace_prices.py::test_is_fully_controlled_by_does_not_ask_for_ownership` · `tests/regression/test_triggers_scopes.py::test_full_control_of_a_state_does_not_ask_for_ownership`
- **peace-07** · medium · line 381<br>
  Faction-rule peace modifiers are lost when the save keeps factions inside `factions = { }`<br>
  **Fixed.** `_faction_rules` read only root-level faction blocks. Now also factions = { faction = { } }, as every other faction reader does.<br>
  Test: `tests/regression/test_peace_prices.py::test_faction_rule_modifiers_apply_in_both_faction_layouts`
- **invariants-19** · medium · line 416<br>
  Peace prices contradict the answer's own rule: a rival's standing demand adds no x1.15, a contested one does<br>
  **Fixed with the finding it names.** Same root cause and fix as peace-01 (status filter in `Peace.bid_factor`). Own test ties the factor to the `BID_STATUS` wording.<br>
  Test: `tests/regression/test_peace_prices.py::test_rival_bid_standing_goes_with_the_status_the_module_words_as_standing`
- **peace-01** · high · line 416<br>
  `rival_bid_standing` is taken from rivals' contested bids (status 3); a rival's standing demand (status 2) gets no surcharge<br>
  **Fixed.** `bid_factor` took `rival_bid_standing` from rivals' status-3 bids. Now status 2 (as `BID_STATUS` words it); the player's own open contest (status 3) counts as a re-bid x1.2. Unverified on a real save.<br>
  Test: `tests/regression/test_peace_prices.py::test_rival_standing_demand_costs_more_and_an_open_contest_is_priced_as_a_rebid`
- **peace-09** · low · line 479<br>
  Finished-conference note speaks of states 'you were given' to any country and names no winners or losers<br>
  **Fixed.** Finished note addressed "you" whoever asked. Now reads winners (also `done`) and losers, adds role and words the note by it; a running block beside a finished one is preferred.<br>
  Test: `tests/regression/test_peace_conference.py::test_finished_conference_names_its_sides_and_the_asked_country_role`
- **peace-18** · low · line 502<br>
  Winners with a saved score of 0, a missing score or a negative one are dropped from winners without a count<br>
  **Fixed.** winners dropped score &lt;= 0 and turned a missing score into 0. Every saved winner is now listed (missing score = no score shown) with `winners_total`.<br>
  Test: `tests/regression/test_peace_conference.py::test_winner_without_score_left_is_still_listed`
- **peace-08** · medium · line 528<br>
  A rival's bid on the player's state in a later turn is never reported; the state stays 'yours'<br>
  **Fixed.** Rival bids were joined on (state, turn). Now any rival bid from the player's first bid on the state onwards is listed; such a state moves to `contested_yours` with `rival_bid_since`.<br>
  Test: `tests/regression/test_peace_conference.py::test_rival_bid_in_a_later_turn_on_a_state_the_player_demands_is_reported`
- **peace-10** · medium · line 537<br>
  Demands saved without a state key (puppet?) are missing from the per-loser counts; bid target never shown<br>
  **Open: needs the game.** Layout-independent parts done: bid rows show the puppet/liberate target, unknown codes read "unknown status N", demands without a state are listed per loser. Counting them needs a real save.<br>
  Test: `tests/regression/test_peace_conference.py::test_bid_targets_unknown_status_codes_and_demands_without_a_state_are_shown`
- **peace-02** · medium · line 543<br>
  `demands_by_loser` lists one state as yours and as contested at once; yours + `contested_yours` + `others_demand` + free exceeds states<br>
  **Fixed.** Buckets were built from all turns pooled. Now the newest record per winner and state decides and each state is in exactly one of `yours/contested_yours/others_demand/free`.<br>
  Test: `tests/regression/test_peace_conference.py::test_each_state_of_a_loser_is_in_exactly_one_demand_bucket`
- **peace-15** · low · line 564<br>
  `hoi4_get_wars` and `hoi4_get_states` disagree on states of a puppeted loser and on states already demanded<br>
  **Fixed.** `state_prices` ignored bids and the subject block. Both tools now use Peace.standing(); `hoi4_get_states` adds `already_demanded_by_you`, `your_demand`, `demanded_by`, `owner_puppeted_by` and a note.<br>
  Test: `tests/regression/test_peace_conference.py::test_hoi4_get_states_says_what_hoi4_get_wars_knows_about_a_state`
- **peace-11** · low · line 567<br>
  `per_loser` totals leave out states the player already demands; the skill calls them the cost of 'every state'<br>
  **Fixed.** `per_loser` skipped demanded states before summing. Totals now cover every state the loser owns; `already_demanded_by_you` and `remaining_take_cost` name the split; rules.prices explains it.<br>
  Test: `tests/regression/test_peace_conference.py::test_per_loser_totals_cover_every_state_and_name_what_is_already_demanded`
- **peace-24** · low · line 577<br>
  A rival bid without `negotiator` beside another rival bid on the same state fails the whole `hoi4_get_wars` call<br>
  **Fixed.** sorted() met None for a bid without negotiator. Such a bid is labelled "unknown winner (no negotiator saved)"; layout faults in the peace section now return a note, not a failed call.<br>
  Test: `tests/regression/test_peace_conference.py::test_bid_without_negotiator_does_not_fail_the_war_report`
- **peace-17** · low · line 581<br>
  `cost_unsure` rows of `hoi4_get_wars` (`state_prices`, `per_loser`) carry no `cost_range`, which the skill tells the model to quote<br>
  **Fixed.** Unsure rows had only a boolean. `state_prices` rows now carry `cost_range`; `per_loser` carries `take_all_states_range` and `puppet_range`; evidence text names them.<br>
  Test: `tests/regression/test_peace_prices.py::test_unsure_rows_of_hoi4_get_wars_carry_their_range`
- **peace-16** · low · line 586<br>
  `hoi4_get_wars`: `peace_conference.per_loser` is cut to 6 losers with no total, no marker, and limit has no effect<br>
  **Fixed.** `per_loser` was sliced to 6 with no marker. `per_loser_total` is added whenever rows are cut.<br>
  Test: `tests/regression/test_peace_conference.py::test_per_loser_cut_is_announced`

## `src/hoi4_copilot/triggers.py`

- **triggers-25** · medium · whole file<br>
  No shipped test covers the trigger evaluator<br>
  **Fixed.** The evaluator ships with `tests/regression/test_triggers_*.py`, including an if-chain truth table under AND/OR/NOT and a hide-one-fact monotonicity test. CI runs them.<br>
  Test: `tests/regression/test_triggers_properties.py::test_hiding_a_fact_never_creates_or_flips_a_yes_or_no`
- **triggers-07** · low · line 15<br>
  A bare `=` is read as "at least" for numeric rules, yet called ambiguous for flags and short `check_variable`<br>
  **Open: needs the game.** Meaning of a bare = (at least or equals) per trigger is unchanged: numeric rules read it as at least, flags and short `check_variable` stay cautious.
- **triggers-21** · medium · line 113<br>
  Saved arrays: the x100000 state-scope decoding and the name^index layout are unverified; a miss is a confident "no"<br>
  **Open: needs the game.** Array layout (name^i keys, x100000 state encoding) left as is; a state not found in a saved array is still "no". Needs one real save to confirm.
- **triggers-18** · low · line 172<br>
  A state without a saved owner: `owns_state` / `is_owned_by` answer "no" (NOT: "yes"), while the quantifiers answer unknown<br>
  **Fixed.** A state without a saved owner is unknown for `owns_state`, `is_owned_by` and `is_owned_and_controlled_by`, not "owned by somebody else".<br>
  Test: `tests/regression/test_triggers_scopes.py::test_a_state_without_a_saved_owner_is_not_owned_by_nobody`
- **triggers-02** · high · line 176<br>
  `has_full_control_of_state` / `is_fully_controlled_by` also require ownership: a fully occupied state is a confident "no"<br>
  **Fixed.** Full control no longer asks for ownership: the country must hold every province of the state, whoever owns it. The peace-conference reader uses the same rule (peace-04). This follows how the game rules use the trigger and still has to be confirmed in the game.<br>
  Test: `tests/regression/test_triggers_scopes.py::test_full_control_of_a_state_does_not_ask_for_ownership`
- **triggers-24** · low · line 205<br>
  No memoisation or short-circuit: a country-level state quantifier in `target_trigger` is re-run for every state target<br>
  **Fixed.** State quantifier answers are memoised per rule block and country in the completed context unless the evaluation read FROM, so a `target_trigger` no longer walks all states per candidate.<br>
  Test: `tests/regression/test_triggers_scopes.py::test_a_quantifier_that_does_not_name_the_target_is_walked_once`
- **triggers-04** · low · line 221<br>
  `all_*` state quantifiers answer "no" when no state is a certain member and the body is true<br>
  **Fixed.** `all_*` quantifiers return unknown when no state is a certain member but some state may be one; "no" only when every state is a certain non-member.<br>
  Test: `tests/regression/test_triggers_unknown.py::test_all_controlled_state_is_unknown_when_no_state_is_certainly_held`
- **triggers-06** · low · line 254<br>
  An `if` whose limit is false counts as false inside OR and as unknown inside NOT<br>
  **Fixed.** Chains are evaluated to one value (`_grouped/_chain`); under OR and NOT a chain in which no branch applies counts as true, as under AND. `_entries` still adds nothing for outside callers.<br>
  Test: `tests/regression/test_triggers_chains.py::test_an_if_that_does_not_apply_holds_under_or_and_not_as_it_does_under_and`
- **triggers-09** · low · line 263<br>
  An else / `else_if` with no open if-chain is evaluated as an unconditional requirement<br>
  **Fixed.** An else / `else_if` with no if before it (lone, after another rule, or nested inside an if body) is unknown in `_entries`, `_other_entries` and `actions._expand`, not an unconditional requirement.<br>
  Test: `tests/regression/test_triggers_chains.py::test_an_else_with_no_if_before_it_is_unknown_not_a_requirement`
- **triggers-19** · low · line 413<br>
  The operator is ignored on every equality rule: `tag != SPR` is reported as met for SPR<br>
  **Fixed.** entry() and `_other_entries`() return unknown for a plain-value rule written with any operator but = unless it is one of the numeric rules (COMPARED).<br>
  Test: `tests/regression/test_triggers_unknown.py::test_an_operator_other_than_equals_is_not_read_as_equals`
- **triggers-05** · medium · line 425<br>
  One `state` argument is both the current scope and FROM: owner scopes and nested FROM give a confident "no"<br>
  **Fixed.** FROM is pinned once per outermost call (ctx `_from` / `from_country`); owner, controller and TAG scopes drop the state scope; FROM inside 123 = { } or a quantifier is the target again.<br>
  Test: `tests/regression/test_triggers_scopes.py::test_from_is_the_target_whatever_scope_the_rule_stands_in`
- **triggers-22** · low · line 440<br>
  Event targets: only root `saved_event_target` = { name country\|state } blocks are read; anything else is a confident "no"<br>
  **Open: needs the game.** A target name not found among root `saved_event_target` blocks is still "no"; only the layout of a real save can confirm where global targets are stored.
- **triggers-01** · medium · line 471<br>
  `check_variable` and `is_in_array` inside a state scope read the ROOT country's variables and arrays<br>
  **Fixed.** `check_variable` and unprefixed `is_in_array` in a state scope read that state's own variables block (unknown without one); variables evidence only covers the country's own scope.<br>
  Test: `tests/regression/test_triggers_scopes.py::test_variables_and_arrays_in_a_state_scope_are_the_states_own`
- **triggers-20** · low · line 486<br>
  `is_debug` is assumed off and answered as fact; the assumption is stated nowhere<br>
  **Fixed.** `is_debug` stays "off" (the sensible default) and the `hoi4_get_available_actions` legend now says so; code comment added.<br>
  Test: `tests/regression/test_triggers_unknown.py::test_is_debug_is_taken_as_off_and_the_answer_says_so`
- **triggers-12** · low · line 494<br>
  No flags block: `has_country_flag` is "no" in string form but unknown in block form and for other countries<br>
  **Fixed.** `complete_context` sets flags to None without a flags block; the string form of `has_country_flag` is then unknown like the block form and other countries. Module docstring lists what becomes None.<br>
  Test: `tests/regression/test_triggers_unknown.py::test_has_country_flag_gives_one_answer_in_every_form_without_a_flags_block`
- **gamefiles1-08** · low · line 522<br>
  `has_dlc` answers yes for an installed DLC that the save's own dlcs list does not contain<br>
  **Fixed.** `has_dlc` answers from the save's own dlcs list alone (unknown without one); installed DLC no longer counts as enabled.
- **triggers-13** · low · line 522<br>
  `has_dlc`: an installed DLC counts as enabled even when the save's own dlcs list omits it<br>
  **Fixed.** Same as gamefiles1-08: `has_dlc` no longer ORs the installed DLC set; the legend already says the campaign's enabled list is used.
- **triggers-23** · low · line 531<br>
  `has_country_leader` without `ruling_only` is read as "leader of any party"; the game default is not verified<br>
  **Open: needs the game.** `has_country_leader` without `ruling_only` still means "leader of any party"; the game default has to be read from the trigger documentation.
- **triggers-14** · low · line 532<br>
  `has_government` = ROOT / FROM / TAG is compared with the ideology name and answers "no"<br>
  **Fixed.** `has_government` with ROOT/THIS is true; with a tag or resolvable scope it compares ruling parties (new ctx `country_governments`); an unresolved scope is unknown.<br>
  Test: `tests/regression/test_triggers_unknown.py::test_has_government_with_a_country_compares_ruling_parties`
- **triggers-10** · medium · line 541<br>
  `has_doctrine`: an unknown doctrine list counts as empty, so unknown becomes "no"<br>
  **Fixed.** `has_doctrine` answers "no" only when both the doctrine list and the technology list are known; found in either is yes, otherwise unknown.<br>
  Test: `tests/regression/test_triggers_unknown.py::test_has_doctrine_is_unknown_when_the_save_holds_no_doctrine_data`
- **regress2-06** · low · line 543<br>
  `has_doctrine` answers a confident no (and NOT a confident yes) when the save holds no doctrine data for the country<br>
  **Fixed with the finding it names.** Same root cause and fix as triggers-10.<br>
  Test: `tests/regression/test_triggers_unknown.py::test_has_doctrine_is_unknown_when_the_save_holds_no_doctrine_data`
- **triggers-03** · medium · line 576<br>
  Laws: `has_stability` / `has_war_support` are decided from an incomplete estimate and shown as a plain yes/no<br>
  **Fixed.** A focus or decision gets unknown for `has_stability` / `has_war_support`. A law is checked at every value the estimate can take: unknown where the answers differ, otherwise marked `based_on_estimate` (see intel1-01).<br>
  Test: `tests/regression/test_triggers_unknown.py::test_a_law_rule_on_war_support_or_stability_is_unknown_or_marked_as_an_estimate`
- **claims1-03** · medium · line 577<br>
  Laws are judged ready yes/no from an incomplete war-support/stability estimate without saying so<br>
  **Fixed with the finding it names.** Same root cause as triggers-03. A rule on war support is never answered from one estimated number: a decision or focus gets unknown, a law an answer that is marked as resting on an estimate.<br>
  Test: `tests/regression/test_triggers_unknown.py::test_a_law_rule_on_war_support_or_stability_is_unknown_or_marked_as_an_estimate`
- **regress1-04** · low · line 626<br>
  `is_core_of` = &lt;other country&gt; is a confident 'no' when that country has no saved cores block<br>
  **Fixed with the finding it names.** Same root cause and fix as triggers-11: `is_core_of` = TAG is unknown for a country without a saved cores block (ctx `countries_with_cores`).<br>
  Test: `tests/regression/test_triggers_unknown.py::test_capital_and_cores_are_unknown_for_a_country_that_saves_neither`
- **triggers-08** · low · line 639<br>
  controller = { } scope falls back to the state owner when control is unknown<br>
  **Fixed.** controller = { } returns unknown when the completed context has control None; the owner fallback remains only for a state dict without the control key.<br>
  Test: `tests/regression/test_triggers_scopes.py::test_controller_scope_is_unknown_when_the_holder_of_the_state_is_unknown`
- **triggers-17** · low · line 650<br>
  `any_neighbor_state` silently drops neighbours that are not in the save and answers "no" (NOT of it: "yes")<br>
  **Fixed.** `any_neighbor_state` counts a map neighbour missing from the save as unknown instead of dropping it.<br>
  Test: `tests/regression/test_triggers_scopes.py::test_a_neighbour_the_save_does_not_hold_keeps_any_neighbor_state_unknown`
- **triggers-15** · low · line 693<br>
  `flags_used` never returns "set": a flag saved without a value becomes None and drops off the row<br>
  **Fixed.** `flags_used` reports "set" for a flag saved without a value, so the row keeps its flags evidence.<br>
  Test: `tests/regression/test_triggers_evidence.py::test_a_flag_saved_without_a_value_is_shown_as_set`
- **triggers-16** · low · line 738<br>
  Decision/focus evidence dicts `variables` and `flags` are cut at 12 / 6 with no marker; variables the save lacks are omitted although the legend promises "not set"<br>
  **Fixed.** `variables_used` / `flags_used` accept limit=None; `actions._numbers` adds `variables_total` / `flags_total` when cut; a variable missing from a saved variables block is "not set".<br>
  Test: `tests/regression/test_triggers_evidence.py::test_cut_evidence_says_so_and_a_variable_the_save_lacks_is_not_set`
- **regress2-19** · low · line 810<br>
  Event targets: confident yes/no rests on an unverified save layout; a saved target that is not a country or state is read as absent<br>
  **Fixed.** The part that could be shown is fixed: a saved target that is neither country nor state is recorded, so `has_event_target` is yes and a scope into it unknown. Root layout and self-target rule still need a real save.<br>
  Test: `tests/regression/test_triggers_unknown.py::test_a_saved_event_target_that_is_no_country_or_state_still_exists`
- **triggers-11** · low · line 881<br>
  `is_capital` and `is_core_of` = TAG answer "no" when a country block lacks capital / cores<br>
  **Fixed.** `is_capital` is None unless the owner's capital is saved; `is_core_of` own tag answers like ROOT; other tags are "no" only when that country has a cores block.<br>
  Test: `tests/regression/test_triggers_unknown.py::test_capital_and_cores_are_unknown_for_a_country_that_saves_neither`
- **regress2-07** · low · line 883<br>
  `is_core_of` = &lt;TAG&gt;, `any_core_state`, `all_core_state`: a country without a saved cores block is treated as having no cores<br>
  **Fixed.** `any_core_state` / `all_core_state` treat every state as an unknown member for a country without a saved cores block (same `countries_with_cores` set as triggers-11).<br>
  Test: `tests/regression/test_triggers_unknown.py::test_core_state_quantifiers_are_unknown_for_a_country_without_a_cores_block`
