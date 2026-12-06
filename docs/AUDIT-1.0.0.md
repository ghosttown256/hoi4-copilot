# Audit of version 1.0.0

Version 1.0.0 (commit `7a7f226`) was reviewed file by file: the parser, the readers of
the game files, every tool, the installer, the packaging and the documents. This is the
record of that review: every finding, what was done about it, and the test that now
guards it. The changes themselves are described in the [changelog](../CHANGELOG.md), and
what remains uncertain is listed for players in [Known issues](KNOWN-ISSUES.md).

A finding was only counted when it could be shown: with a small made-up save or game
file that produced the wrong answer, with a command that failed, or with a sentence in a
document that the code contradicts. No real campaign was available for the review, so a
finding that only the game itself can settle is marked as open instead of guessed.

## Numbers

| | Findings |
|---|---|
| Shown to be wrong in 1.0.0 | 684 |
| Plausible, but only the real game can settle it | 65 |
| **Total** | **749** |
| Reported during the review and dropped (12 could not be shown, 1 was counted twice) | 13 |

By severity: 8 high (a wrong answer a player would act on, or a risk to files on the
computer), 218 medium, 523 low (wording, an untidy edge, a missing test).

What was done:

| Outcome | Findings | Meaning |
|---|---|---|
| Fixed | 570 | Changed in code or documents, with a regression test where code changed |
| Fixed with another finding | 114 | The same cause was found more than once; the entry names the finding that carries the fix |
| Open: needs the game | 58 | Nothing was guessed; [Checks that need the real game](REAL-GAME-CHECKS.md) says what to look at |
| Changed or not changed, on purpose | 7 | Listed [below](#decided-differently) with the reason |

58 of the fixed findings rest on how a real save is laid out or on how the game
applies a rule, which the review could only assume. They are fixed as far as the made-up
saves go, and [Checks that need the real game](REAL-GAME-CHECKS.md) lists the check for
each of them as well.

## The findings

| Area | Findings | Fixed | Open | Other |
|---|---|---|---|---|
| [Reading saves, the parser and the command line](audit/saves.md) | 55 | 50 | 4 | 1 |
| [Game files and the map](audit/game-files.md) | 75 | 68 | 7 | 0 |
| [Requirements, available actions, peace conferences and estimates](audit/rules.md) | 94 | 80 | 14 | 0 |
| [Campaign answers](audit/campaign.md) | 198 | 166 | 27 | 5 |
| [Routing, countries, save selection and status](audit/service.md) | 91 | 87 | 2 | 2 |
| [What the assistant sees: tools, arguments, size limit and protocol](audit/interface.md) | 74 | 73 | 0 | 1 |
| [The advisor skill](audit/skill.md) | 26 | 22 | 3 | 1 |
| [Installing, packaging, dependencies and releases](audit/install.md) | 79 | 70 | 0 | 9 |
| [Documents and tests](audit/docs.md) | 70 | 68 | 1 | 1 |

Each entry gives the finding's number, its severity and the line in the file as it was in
version 1.0.0 (commit `7a7f226`), then the finding in one sentence, then what was done and the
test that now guards it. Tests are named as `file::function`; run one with
`python -m pytest "<that text>"`.

## The most serious findings

- **intel1-01** · high · line 384<br>
  Law readiness is a definite yes/no computed from a war-support/stability estimate the tool itself marks incomplete<br>
  **Fixed.** Laws were judged yes/no on a point estimate. Now checked at every value the estimate can take; differing answers or an unnumbered gap give unknown; rows carry `based_on_estimate`.<br>
  Test: `tests/regression/test_intel1_estimates.py::test_law_on_war_support_is_unknown_while_the_unsaved_war_role_could_change_the_answer`
- **intel3-01** · high · line 1455<br>
  Factories in an owned state that another country controls are counted in full as the owner's Owned<br>
  **Fixed.** `factories_owned` counted owned states that another country controls. They are now left out of the totals and reported as `in_owned_states_held_by_others`.<br>
  Test: `tests/regression/test_intel3_factories.py::test_factories_in_an_owned_state_that_another_country_holds_are_not_owned`
- **intel6-01** · high · line 3778<br>
  encirclement marks any land without a friendly capital as a cut-off pocket, even at peace with no enemy<br>
  **Fixed.** Land with no route to the capital was always a pocket. Now cut off only when hostile land (and no neutral land) rings it; otherwise `cut_off` false with a reason.<br>
  Test: `tests/regression/test_intel6_pockets.py::test_island_garrison_is_no_pocket_without_hostile_land_around_it`
- **invariants-02** · high · line 3778<br>
  Encirclement reports a 'pocket' for any division not land-connected to the capital, even at peace<br>
  **Fixed with the finding it names.** Same root cause as intel6-01; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_pockets.py::test_island_garrison_is_no_pocket_without_hostile_land_around_it`
- **peace-01** · high · line 416<br>
  `rival_bid_standing` is taken from rivals' contested bids (status 3); a rival's standing demand (status 2) gets no surcharge<br>
  **Fixed.** `bid_factor` took `rival_bid_standing` from rivals' status-3 bids. Now status 2 (as `BID_STATUS` words it); the player's own open contest (status 3) counts as a re-bid x1.2. Unverified on a real save.<br>
  Test: `tests/regression/test_peace_prices.py::test_rival_standing_demand_costs_more_and_an_open_contest_is_priced_as_a_rebid`
- **platforms-02** · high · line 22<br>
  Windows: default user-data folder is the literal &lt;home&gt;\Documents; a redirected Documents folder (OneDrive backup) is not found<br>
  **Fixed.** Windows default now asks Windows for the Documents folder (known folder, then registry), then tries the usual places. Simulated only; not run on Windows.<br>
  Test: `tests/regression/test_reading_folders.py::test_windows_default_follows_a_moved_documents_folder`
- **regress1-02** · high · line 3778<br>
  encirclement reports an island or overseas garrison as a cut-off 'pocket', even at peace<br>
  **Fixed with the finding it names.** Same root cause as intel6-01; fixed there and covered by the same test.<br>
  Test: `tests/regression/test_intel6_pockets.py::test_island_garrison_is_no_pocket_without_hostile_land_around_it`
- **triggers-02** · high · line 176<br>
  `has_full_control_of_state` / `is_fully_controlled_by` also require ownership: a fully occupied state is a confident "no"<br>
  **Fixed.** Full control no longer asks for ownership: the country must hold every province of the state, whoever owns it. The peace-conference reader uses the same rule (peace-04). This follows how the game rules use the trigger and still has to be confirmed in the game.<br>
  Test: `tests/regression/test_triggers_scopes.py::test_full_control_of_a_state_does_not_ask_for_ownership`

## Decided differently

Two findings were settled in another way than the finding proposed, and one question
(five findings) is left to the copyright holder.

- **docs-18** · low · line 9<br>
  Licence grant differs: metadata says AGPL-3.0-or-later, all prose says AGPL v3.0 with no "or later"<br>
  **Resolved by copyright holder.** `pyproject.toml` was updated to `AGPL-3.0-only` so package metadata matches the README, notices and source file headers (`AGPL-3.0`, without "or later").
- **floors-15** · low · line 9<br>
  Licence is "AGPL-3.0-or-later" in pyproject.toml but "AGPL-3.0" with no or-later wording in README, NOTICE, CHANGELOG and the source header<br>
  **Resolved with docs-18.** `pyproject.toml` now specifies `AGPL-3.0-only`.
- **hygiene-04** · low · line 9<br>
  pyproject says AGPL-3.0-or-later; README, NOTICE, CHANGELOG and the source header say plain "v3.0 (AGPL-3.0)"<br>
  **Resolved with docs-18.** `pyproject.toml` now specifies `AGPL-3.0-only`.
- **hygiene-25** · low · line 1<br>
  No signed commit, tag, release or published checksum: the hash manifest proves internal consistency only<br>
  **Changed.** The hash manifest is gone. scripts/release.py writes a SHA-256 file next to the ZIP it builds. Signing commits, tags or releases is left to the maintainer.
- **packaging-07** · low · line 9<br>
  Package metadata says AGPL-3.0-or-later; README, NOTICE, CHANGELOG and source notice say plain "AGPL v3.0 (AGPL-3.0)"<br>
  **Resolved with docs-18.** `pyproject.toml` now specifies `AGPL-3.0-only`.
- **packaging-15** · low · line 17<br>
  A source distribution built from the tree omits docs, scripts, skills, the fixture, the lock and the changelog<br>
  **Not changed.** The project is handed out as the repository ZIP, not as a source distribution. CONTRIBUTING says so, and that a MANIFEST.in would be needed before publishing one.
- **tooling-12** · low · line 9<br>
  License is AGPL-3.0-or-later in package metadata but plain "AGPL v3.0 (AGPL-3.0)" in every human-readable place<br>
  **Resolved with docs-18.** `pyproject.toml` now specifies `AGPL-3.0-only`.

## Reported and dropped

These were raised during the review and dropped: they could not be shown, or they
describe intended and documented behaviour. They are kept so that nobody has to look
into them again.

- **docs-22** · low · line 35<br>
  `antigravity/alwaysLoad` `_meta` key is undocumented by the vendor, but not shown to be inert<br>
  **Not confirmed.** It could not be shown to be without effect: the key is valid MCP metadata and a report in the vendor's forum says the app honours it.
- **hygiene-08** · low · line 27<br>
  release.py stops when a top-level file or tests/\*.py outside its allow-lists exists (intended, documented allow-list behaviour)<br>
  **Not confirmed.** Intended behaviour of the old release script. That script was replaced; the new one builds from tracked files.
- **hygiene-23** · low · line 3<br>
  NOTICE names one copyright holder (a question for the owner, not a provable defect)<br>
  **Not confirmed.** Nothing in the repository shows the notice to be wrong. Who is named there is for the owner to decide.
- **intel1-19** · low · line 475<br>
  focus.completed: a block with exactly two entries is read as (country, focus)<br>
  **Not confirmed.** Intended: a block with two entries is how the save records a shared focus (country, focus).
- **intel4-23** · low · line 2231<br>
  Commander traits in `hoi4_get_army_theatres` are cut to three; the result says so in its evidence line<br>
  **Not confirmed.** The evidence line of the answer says that the top traits are shown and where the full list is.
- **intel5-20** · low · line 3607<br>
  State row shows `naval_base` 0 and `victory_points` 0 when the save has a provinces block but no record for that state<br>
  **Not confirmed.** Documented behaviour for sparse province records; the note in the answer says when the values are absent.
- **intel6-18** · low · line 4124<br>
  Briefing thresholds sentence about requested factories is clumsy but can be read as the rule the code applies<br>
  **Not confirmed.** The sentence can be read as the rule the code applies.
- **invariants-20** · low · line 301<br>
  Briefing with a `previous_save` that cannot be compared returns an error instead of the briefing<br>
  **Not confirmed.** The errors are the documented behaviour: an older save is never substituted.
- **platforms-06** · low · line 57<br>
  Game folder detection covers default Steam folders only; a second Steam library needs `HOI4_GAME_DIR` (documented)<br>
  **Not confirmed.** Documented: a second Steam library needs `HOI4_GAME_DIR`, and the error message says so.
- **regress3-08** · low · line 27<br>
  scripts/release.py stops when a tests/\*.py file exists: reproduced, but documented allow-list behaviour<br>
  **Not confirmed.** Intended behaviour of the old release script. That script was replaced; the new one builds from tracked files.
- **regress3-18** · low · line 2439<br>
  fields=["spirits"] returns Officer Corps spirits, not national spirits: documented behaviour<br>
  **Not confirmed.** Documented behaviour: the tool description and the skill say which spirits this section returns.
- **regress3-19** · low · line 386<br>
  `hoi4_list_countries` rows carry an exists flag (owns a state) that the description does not list<br>
  **Not confirmed.** No document contradicts the flag.
- **skill-04** · low · line 45<br>
  Peace conference: `state_prices` is capped at 10 (same root cause as skill-01)<br>
  **Not confirmed.** Counted with skill-01, which has the same cause.

## Checking the record

Every fixed finding names a test. The whole suite runs with:

```sh
python -m pytest
```

It needs no game, no saves and no network. [CONTRIBUTING.md](../CONTRIBUTING.md) has the
other checks.
