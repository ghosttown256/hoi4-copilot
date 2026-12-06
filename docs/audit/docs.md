# Audit of 1.0.0: Documents and tests

Part of the [audit of version 1.0.0](../AUDIT-1.0.0.md). 70 findings on this page: 68 fixed, 1 open until someone checks them in the real game, 1 not changed or not confirmed.

Each entry gives the finding's number, its severity and the line in the file as it was in
version 1.0.0 (commit `7a7f226`), then the finding in one sentence, then what was done and the
test that now guards it. Tests are named as `file::function`; run one with
`python -m pytest "<that text>"`.

On this page:

- [`CHANGELOG.md`](#changelogmd) (1)
- [`NOTICE.md`](#noticemd) (1)
- [`README.md`](#readmemd) (15)
- [`docs/ARCHITECTURE.md`](#docsarchitecturemd) (22)
- [`docs/INSTALL.md`](#docsinstallmd) (13)
- [`docs/KNOWN-ISSUES.md`](#docsknown-issuesmd) (12)
- [`docs/SAVES-AND-ROSETTA.md`](#docssaves-and-rosettamd) (1)
- [`tests/fixtures/campaign.hoi4`](#testsfixturescampaignhoi4) (5)

## `CHANGELOG.md`

- **hygiene-05** · low · line 9<br>
  Version 1.0.0 has no git tag, no GitHub release and no PyPI package; the ZIP the installer texts point to is published nowhere<br>
  **Fixed.** The guides point at GitHub's source ZIP of the main branch, which always exists. The messages about restoring an original ZIP went with the integrity manifest. Tagging a release is described in CONTRIBUTING and is the maintainer's step.

## `NOTICE.md`

- **hygiene-23** · low · line 3<br>
  NOTICE names one copyright holder (a question for the owner, not a provable defect)<br>
  **Not confirmed.** Nothing in the repository shows the notice to be wrong. Who is named there is for the owner to decide.

## `README.md`

- **docs-13** · medium · line 14<br>
  Save that lists mods is answered from the vanilla game folder with 'ready: yes' and no warning; no doc says mod files are not read<br>
  **Fixed.** A save that lists mods gets the warning `MODS_NOT_READ` on every answer, and README and Known issues say that mod folders are not read. That real saves name their mods under the key mods is still unconfirmed.<br>
  Test: `tests/regression/test_docs_promises.py::test_a_save_that_lists_mods_says_that_mod_files_are_not_read`
- **docs-20** · low · line 15<br>
  Three contradicting descriptions of how an unknown value appears (unknown / null / omitted)<br>
  **Fixed.** One rule in README, ARCHITECTURE and the saves page: a missing key means unknown, an empty list means the save shows none, and "unknown" is the verdict of a requirement that cannot be settled.
- **docs-16** · low · line 16<br>
  README promises country resolution by cosmetic tag; a cosmetic tag is answered `COUNTRY_NOT_FOUND`<br>
  **Fixed.** A cosmetic tag carried by exactly one country is accepted as that country, with a "was read as" note. Two countries with the same cosmetic tag stay `COUNTRY_NOT_FOUND`.<br>
  Test: `tests/regression/test_docs_promises.py::test_a_cosmetic_tag_shown_by_the_country_list_names_that_country`
- **hygiene-02** · low · line 23<br>
  No CI: the Python 3.11+, Windows and Linux claims and four committed generated files are checked by nothing<br>
  **Fixed.** .github/workflows/ci.yml installs as a player does and runs the suite on Windows, macOS and Linux with Python 3.11 and 3.15, and once more with the oldest and the newest MCP SDK. Its first run on GitHub is still to come.
- **packaging-24** · low · line 37<br>
  README gives only `hoi4-copilot configure-text-saves`; installer (Option B) users have no such command and the README does not say so<br>
  **Fixed.** The guides give the command with its place inside the folder (.venv/bin/hoi4-copilot, .venv\Scripts\hoi4-copilot.exe) and the installer prints it.
- **performance-20** · low · line 41<br>
  Performance figures rest on guessed save make-up; five quantities need one real late-game save<br>
  **Open: needs the game.** Needs one real late-game save. The five quantities are listed in Known issues.
- **packaging-20** · low · line 55<br>
  README macOS quick start fails on the stock macOS python3 (3.9.6) with a setup.py error that hides the cause<br>
  **Fixed.** The macOS starter skips Apple's /usr/bin/python3, and scripts/install.py still parses on Python 3.9 and answers with instructions instead of an error.<br>
  Test: `tests/test_installation.py::test_too_old_python_gets_instructions_instead_of_a_traceback` · `tests/test_installation.py::test_installer_can_be_read_by_the_old_python_that_ships_with_macos`
- **docs-19** · low · line 71<br>
  One JSON mcpServers snippet for five named clients; Codex reads TOML, and INSTALL client sections are macOS-installer only<br>
  **Fixed.** docs/CLIENTS.md has a section per app (Claude Desktop, Claude Code, Codex with its TOML form, other apps) for Windows, macOS and Linux, and says that ChatGPT in a browser cannot start a local server. The installer writes or prints the entry.<br>
  Test: `tests/test_installation.py::test_claude_desktop_settings_location_per_system` · `tests/test_installation.py::test_other_assistants_get_the_exact_command_to_paste`
- **hygiene-21** · medium · line 71<br>
  README names OpenAI Codex and ChatGPT as clients, but its only connection recipe (mcpServers JSON) fits neither<br>
  **Fixed.** docs/CLIENTS.md has a section per app (Claude Desktop, Claude Code, Codex with its TOML form, other apps) for Windows, macOS and Linux, and says that ChatGPT in a browser cannot start a local server. The installer writes or prints the entry.<br>
  Test: `tests/test_installation.py::test_claude_desktop_settings_location_per_system` · `tests/test_installation.py::test_other_assistants_get_the_exact_command_to_paste`
- **platforms-17** · medium · line 71<br>
  README names OpenAI Codex and ChatGPT as clients for one JSON mcpServers block; Codex needs TOML and ChatGPT cannot start a stdio server<br>
  **Fixed.** docs/CLIENTS.md has a section per app (Claude Desktop, Claude Code, Codex with its TOML form, other apps) for Windows, macOS and Linux, and says that ChatGPT in a browser cannot start a local server. The installer writes or prints the entry.<br>
  Test: `tests/test_installation.py::test_claude_desktop_settings_location_per_system` · `tests/test_installation.py::test_other_assistants_get_the_exact_command_to_paste`
- **packaging-02** · medium · line 78<br>
  README client entry (python -m `hoi4_copilot.cli` serve) breaks, or runs foreign code, depending on what lies in the client's working directory<br>
  **Fixed.** Assistants start the private environment's Python with -I (isolated mode), which ignores the working folder, PYTHONPATH and the user's site-packages.<br>
  Test: `tests/test_installation.py::test_server_start_command_is_isolated_from_the_assistants_working_folder`
- **platforms-01** · medium · line 78<br>
  README launch config runs python -m without -P: a module in the client's working directory replaces or breaks the server<br>
  **Fixed.** Assistants start the private environment's Python with -I (isolated mode), which ignores the working folder, PYTHONPATH and the user's site-packages.<br>
  Test: `tests/test_installation.py::test_server_start_command_is_isolated_from_the_assistants_working_folder`
- **security-01** · medium · line 78<br>
  Documented start command (python -m `hoi4_copilot.cli` serve) puts the client's working directory first on the import path<br>
  **Fixed.** Assistants start the private environment's Python with -I (isolated mode), which ignores the working folder, PYTHONPATH and the user's site-packages.<br>
  Test: `tests/test_installation.py::test_server_start_command_is_isolated_from_the_assistants_working_folder`
- **floors-03** · low · line 93<br>
  README says install.command needs "Python 3.15.2+", but the installer rejects 3.16 and newer; the 3.15-only gate itself is documented<br>
  **Fixed.** The installer accepts Python 3.11 and every newer version. The floor is written once, in pyproject.toml, and a test keeps the installer equal to it.<br>
  Test: `tests/test_installation.py::test_installer_floor_is_the_one_in_pyproject`
- **hygiene-03** · low · line 143<br>
  No security policy, no private vulnerability reporting and no contact address anywhere<br>
  **Fixed.** SECURITY.md describes private reporting. The maintainer has to switch on private vulnerability reporting in the repository settings.

## `docs/ARCHITECTURE.md`

- **docs-15** · low · line 5<br>
  ARCHITECTURE omits the whole game-file half (8 of 16 modules) and states 'The source is always a saved snapshot'<br>
  **Fixed.** ARCHITECTURE describes every module, including the readers of the game files and the map.
- **reading-21** · medium · line 44<br>
  Repository ships no tests, yet ARCHITECTURE.md cites parser regressions, a catalog test and a "synthetic test suite"<br>
  **Fixed.** The test suite is in the repository: tests/ holds it, tests/regression/ has the tests for the fixed findings, and CI runs all of it on three systems. The documents describe what exists.
- **docs-09** · medium · line 52<br>
  Docs cite a test suite, parser regressions and a catalog test; the repository has no test and no CI<br>
  **Fixed.** The test suite is in the repository: tests/ holds it, tests/regression/ has the tests for the fixed findings, and CI runs all of it on three systems. The documents describe what exists.
- **hygiene-01** · medium · line 52<br>
  No tests are shipped, yet ARCHITECTURE and NOTICE say tests guard the tool catalog and the parser<br>
  **Fixed.** The test suite is in the repository: tests/ holds it, tests/regression/ has the tests for the fixed findings, and CI runs all of it on three systems. The documents describe what exists.
- **regress3-07** · medium · line 52<br>
  ARCHITECTURE.md and NOTICE.md cite a test, parser regressions and a test suite that are not in the repository<br>
  **Fixed.** The test suite is in the repository: tests/ holds it, tests/regression/ has the tests for the fixed findings, and CI runs all of it on three systems. The documents describe what exists.
- **surface-25** · low · line 52<br>
  ARCHITECTURE says the tool catalog is compared with the live server by a test and cites a synthetic test suite; the repository ships no test<br>
  **Fixed.** The test suite is in the repository: tests/ holds it, tests/regression/ has the tests for the fixed findings, and CI runs all of it on three systems. The documents describe what exists.
- **security-07** · medium · line 85<br>
  No test for any read-boundary guarantee is shipped, while the documents refer to a test suite<br>
  **Fixed.** The read boundaries are tested: a path outside the save folders is refused, a link that leaves a save folder is not followed, and an absolute name must be a listed save.<br>
  Test: `tests/regression/test_reading_saves.py::test_path_outside_the_save_folders_is_refused_without_looking_it_up` · `tests/regression/test_reading_saves.py::test_links_that_leave_the_save_folder_are_not_followed_and_are_reported`
- **docs-21** · low · line 88<br>
  ARCHITECTURE read-boundary text is wrong: absolute save paths inside a root are accepted; all symlinked saves are skipped<br>
  **Fixed.** ARCHITECTURE states the real rule: a listed save may be named by its full path, and a link that leads out of a save folder is not followed and is counted.<br>
  Test: `tests/regression/test_reading_saves.py::test_absolute_name_is_compared_as_text_with_the_listed_saves`
- **reading-16** · low · line 88<br>
  ARCHITECTURE.md read boundaries: absolute names are accepted, and every symlinked save or sub-folder is skipped silently<br>
  **Fixed.** ARCHITECTURE states the real rule: a listed save may be named by its full path, and a link that leads out of a save folder is not followed and is counted.<br>
  Test: `tests/regression/test_reading_saves.py::test_absolute_name_is_compared_as_text_with_the_listed_saves`
- **regress3-22** · low · line 88<br>
  ARCHITECTURE.md says absolute save names are rejected; the absolute path of a listed save is accepted<br>
  **Fixed.** ARCHITECTURE states the real rule: a listed save may be named by its full path, and a link that leads out of a save folder is not followed and is counted.<br>
  Test: `tests/regression/test_reading_saves.py::test_absolute_name_is_compared_as_text_with_the_listed_saves`
- **docs-25** · low · line 114<br>
  Leftover text in the documents, the guide and comments describes things this release does not have (a bug inbox, source maintenance, several skills, hot-reload)<br>
  **Fixed.** The leftover sentences are gone from the guide text, the comments, the lock file and the documents. The tool-name repair keeps accepting the earlier server name on purpose (see regress3-04).
- **docs-10** · medium · line 122<br>
  'SDK 1.28.1 pinned, locked with hashes' holds only for the macOS installer; pip path resolves mcp 1.30.0<br>
  **Fixed.** One statement everywhere: pyproject.toml allows mcp&gt;=1.30,&lt;3, requirements.lock pins the tested set with checksums for all three systems, and every installer run uses it.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **floors-06** · medium · line 122<br>
  "SDK 1.28.1 pinned, tested, locked with hashes" is true only for install.command; README Option A (pip install -e .) is unpinned and unhashed<br>
  **Fixed.** One statement everywhere: pyproject.toml allows mcp&gt;=1.30,&lt;3, requirements.lock pins the tested set with checksums for all three systems, and every installer run uses it.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **hygiene-09** · low · line 122<br>
  ARCHITECTURE says the MCP SDK is pinned to 1.28.1 and dependencies are hash-locked; the package and the documented main install accept any mcp 1.10 to 1.x, unlocked<br>
  **Fixed.** One statement everywhere: pyproject.toml allows mcp&gt;=1.30,&lt;3, requirements.lock pins the tested set with checksums for all three systems, and every installer run uses it.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **packaging-04** · low · line 122<br>
  "MCP SDK 1.28.1 is pinned ... dependencies are locked with hashes" is false for the main install path (pip install -e .)<br>
  **Fixed.** One statement everywhere: pyproject.toml allows mcp&gt;=1.30,&lt;3, requirements.lock pins the tested set with checksums for all three systems, and every installer run uses it.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **regress3-21** · low · line 122<br>
  ARCHITECTURE.md says the MCP SDK is "intentionally pinned" to 1.28.1, but pyproject allows mcp&gt;=1.10,&lt;2; manifest `python_target` is a dead hard-coded 3.15.2<br>
  **Fixed.** One statement everywhere: pyproject.toml allows mcp&gt;=1.30,&lt;3, requirements.lock pins the tested set with checksums for all three systems, and every installer run uses it.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **tooling-07** · low · line 122<br>
  "SDK 1.28.1 pinned, hash-locked" is true only for the macOS installer, not for pip install -e . (Option A)<br>
  **Fixed.** One statement everywhere: pyproject.toml allows mcp&gt;=1.30,&lt;3, requirements.lock pins the tested set with checksums for all three systems, and every installer run uses it.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **floors-07** · medium · line 125<br>
  No test, CI job or matrix covers the Python floor, the SDK floor or Windows/Linux, and the cited "synthetic test suite" is not shipped<br>
  **Fixed.** .github/workflows/ci.yml installs as a player does and runs the suite on Windows, macOS and Linux with Python 3.11 and 3.15, and once more with the oldest and the newest MCP SDK. Its first run on GitHub is still to come.
- **platforms-12** · medium · line 125<br>
  No CI and no tests in the repository: the Windows, Linux and Python 3.11 support claims are never executed<br>
  **Fixed.** .github/workflows/ci.yml installs as a player does and runs the suite on Windows, macOS and Linux with Python 3.11 and 3.15, and once more with the oldest and the newest MCP SDK. Its first run on GitHub is still to come.
- **regress1-12** · low · line 125<br>
  The 'synthetic test suite' the docs cite as verification is not in the repository; no test file is shipped at all<br>
  **Fixed.** The test suite is in the repository: tests/ holds it, tests/regression/ has the tests for the fixed findings, and CI runs all of it on three systems. The documents describe what exists.
- **regress2-20** · medium · line 125<br>
  No test ships with the repository although ARCHITECTURE.md cites a test suite<br>
  **Fixed.** The test suite is in the repository: tests/ holds it, tests/regression/ has the tests for the fixed findings, and CI runs all of it on three systems. The documents describe what exists.
- **floors-12** · low · line 127<br>
  "The SDK negotiates MCP revisions 2024-11-05 to 2025-11-25" is true for the locked SDK 1.28.1 only; mcp 1.22 and older in the declared range stop at 2025-06-18<br>
  **Fixed.** ARCHITECTURE no longer names protocol revisions: which ones are offered depends on the installed SDK.

## `docs/INSTALL.md`

- **docs-12** · low · line 19<br>
  Quick-install step 'Verify the server on the included synthetic fixture save' runs doctor, which never opens a save<br>
  **Fixed.** The installer starts the installed server over stdio and reads the sample campaign. doctor is described as what it is: a check of folders and settings.<br>
  Test: `tests/test_installation.py::test_stdio_self_test_passes_on_the_sample_campaign`
- **reading-06** · low · line 19<br>
  INSTALL.md says doctor verifies the server "on the included synthetic fixture save"; doctor never lists or opens a save and exits 0 regardless<br>
  **Fixed.** The installer starts the installed server over stdio and reads the sample campaign. doctor is described as what it is: a check of folders and settings.<br>
  Test: `tests/test_installation.py::test_stdio_self_test_passes_on_the_sample_campaign`
- **packaging-06** · low · line 22<br>
  Documented verification step (doctor) never opens the fixture save and reports success with nothing found<br>
  **Fixed.** The installer starts the installed server over stdio and reads the sample campaign. doctor is described as what it is: a check of folders and settings.<br>
  Test: `tests/test_installation.py::test_stdio_self_test_passes_on_the_sample_campaign`
- **docs-17** · low · line 49<br>
  Docs and installer errors refer to a release archive/ZIP; the repository has no tag, no release and no ZIP<br>
  **Fixed.** The guides point at GitHub's source ZIP of the main branch, which always exists. The messages about restoring an original ZIP went with the integrity manifest. Tagging a release is described in CONTRIBUTING and is the maintainer's step.
- **platforms-08** · medium · line 77<br>
  INSTALL.md client sections work only from the macOS installed release; no Windows or Linux client config location is given<br>
  **Fixed.** docs/CLIENTS.md has a section per app (Claude Desktop, Claude Code, Codex with its TOML form, other apps) for Windows, macOS and Linux, and says that ChatGPT in a browser cannot start a local server. The installer writes or prints the entry.<br>
  Test: `tests/test_installation.py::test_claude_desktop_settings_location_per_system` · `tests/test_installation.py::test_other_assistants_get_the_exact_command_to_paste`
- **docs-14** · low · line 145<br>
  `HOI4_SAVE_DIRS` example joins folders with ':' and no doc names the separator; on Windows it is ';'<br>
  **Fixed.** INSTALL.md names the separator (; on Windows, : on macOS and Linux) and shows a Windows example. The installer option --save-dir writes the variable for the player.
- **hygiene-22** · low · line 145<br>
  `HOI4_SAVE_DIRS` example joins folders with ":"; the code splits on os.pathsep (";" on Windows) and no document names the separator<br>
  **Fixed.** INSTALL.md names the separator (; on Windows, : on macOS and Linux) and shows a Windows example. The installer option --save-dir writes the variable for the player.
- **platforms-09** · low · line 145<br>
  `HOI4_SAVE_DIRS`: the only example joins folders with ":"; on Windows the code splits on ";" and no document names the separator<br>
  **Fixed.** INSTALL.md names the separator (; on Windows, : on macOS and Linux) and shows a Windows example. The installer option --save-dir writes the variable for the player.
- **reading-05** · low · line 145<br>
  `HOI4_SAVE_DIRS`: the only documented form joins folders with ":", which cannot work on Windows, where the code splits on ";"<br>
  **Fixed.** INSTALL.md names the separator (; on Windows, : on macOS and Linux) and shows a Windows example. The installer option --save-dir writes the variable for the player.
- **security-24** · low · line 145<br>
  The only `HOI4_SAVE_DIRS` example joins two folders with ':'; the code splits at os.pathsep, which is ';' on Windows<br>
  **Fixed.** INSTALL.md names the separator (; on Windows, : on macOS and Linux) and shows a Windows example. The installer option --save-dir writes the variable for the player.
- **platforms-20** · low · line 162<br>
  "Paths are expanded in the CLI/environment": only \~ is; %USERPROFILE%\... or $HOME/... silently becomes a folder under the working directory<br>
  **Fixed.** INSTALL.md says what is understood: complete paths and a leading \~. A path that cannot be used is answered with `INVALID_PATH`.
- **docs-11** · low · line 191<br>
  Documented rollback 'install.py --activate from an older release folder' is refused by the installer<br>
  **Fixed.** The versioned installer and its --activate option are gone. Going back means installing the earlier ZIP or commit, as INSTALL.md says.
- **packaging-03** · low · line 191<br>
  Documented rollback (install.py --activate from an older release folder) is refused by the installer<br>
  **Fixed.** The versioned installer and its --activate option are gone. Going back means installing the earlier ZIP or commit, as INSTALL.md says.

## `docs/KNOWN-ISSUES.md`

- **docs-06** · medium · line 6<br>
  KNOWN-ISSUES omits five unverified behaviours the code still has; one contradicts its own opening sentence<br>
  **Fixed.** Known issues has a section for behaviour that still needs a real save, with the check for each point. Several of the five points were also changed in code under their own findings.
- **intel3-11** · medium · line 11<br>
  KNOWN-ISSUES puts the factory Owned/Total error at +-1 ("occupied factory share rounding"); occupied-state factories are not counted at all<br>
  **Fixed.** Known issues states that factories in occupied states are not counted, instead of a rounding error of one.
- **ingredients-24** · low · line 13<br>
  KNOWN-ISSUES: 'event-only modifiers are omitted' matches no code path; the code's own note on it is dead<br>
  **Fixed.** The sentence about event-only modifiers is gone. Known issues describes what the estimates read and that `not_counted` names the rest.
- **docs-03** · medium · line 15<br>
  KNOWN-ISSUES says `mic_to_overlord_factor` and trade-influence export splitting are flagged with notes; neither appears in any output<br>
  **Fixed.** Known issues now says plainly that these two rules are not modelled and that no note marks them.
- **ingredients-09** · low · line 15<br>
  KNOWN-ISSUES: `mic_to_overlord_factor` is 'flagged with notes rather than asserted', but no such note exists anywhere in the code<br>
  **Fixed.** Known issues now says plainly that these two rules are not modelled and that no note marks them.
- **intel3-10** · low · line 15<br>
  KNOWN-ISSUES says `mic_to_overlord_factor` and trade-influence export splitting are "flagged with notes"; no such note exists in the code<br>
  **Fixed.** Known issues now says plainly that these two rules are not modelled and that no note marks them.
- **peace-25** · low · line 19<br>
  KNOWN-ISSUES lists unspent peace score after exit as not knowable; the skill and the tool tell the model it buys nothing<br>
  **Fixed.** Known issues, the skill and the tool now say the same: as far as is known leftover score buys nothing, and the save cannot confirm it.
- **intel6-09** · medium · line 24<br>
  KNOWN-ISSUES says army theatres have "no row limit"; the code cuts about a dozen lists, most without any marker, and the cut armies cannot be fetched<br>
  **Fixed.** Known issues describes the real limit: at most 22 armies per theatre (limit), every cut list says so, and theatre= asks for one theatre.
- **invariants-12** · low · line 24<br>
  KNOWN-ISSUES: theatres 'no row limit, \~24,000 characters'; code caps 22 armies and fails above 36,000<br>
  **Fixed.** Known issues describes the real limit: at most 22 armies per theatre (limit), every cut list says so, and theatre= asks for one theatre.
- **regress1-11** · low · line 24<br>
  KNOWN-ISSUES says `hoi4_get_army_theatres` has 'no row limit'; the code keeps only the 22 largest armies per theatre<br>
  **Fixed.** Known issues describes the real limit: at most 22 armies per theatre (limit), every cut list says so, and theatre= asks for one theatre.
- **docs-02** · low · line 27<br>
  KNOWN-ISSUES lists per-country intel blocks as unread, but fields=["intelligence"] parses and returns them<br>
  **Fixed.** Known issues no longer lists the per-country intel block as unread: fields=["intelligence"] returns it.
- **intel4-17** · low · line 27<br>
  KNOWN-ISSUES says the per-country intel block is not parsed; the intelligence section parses it<br>
  **Fixed.** Known issues no longer lists the per-country intel block as unread: fields=["intelligence"] returns it.

## `docs/SAVES-AND-ROSETTA.md`

- **docs-24** · low · line 26<br>
  Stale threshold is called "default" and "configured", but it is a fixed 600 s that nothing can set<br>
  **Fixed.** The saves page says that the limit is a fixed ten minutes.

## `tests/fixtures/campaign.hoi4`

- **intel5-08** · medium · whole file<br>
  No test covers the war, logistics, resource, border or state projections in the public repository<br>
  **Fixed.** Covered by `tests/regression/test_intel5_wars.py`, `test_intel5_logistics.py` and `test_intel5_economy.py`, and by the state and border tests.
- **invariants-23** · medium · whole file<br>
  The repository ships no tests, although its docs cite a synthetic test suite; no check of limits, cut markers or cross-tool agreement<br>
  **Fixed.** The test suite is in the repository: tests/ holds it, tests/regression/ has the tests for the fixed findings, and CI runs all of it on three systems. The documents describe what exists.
- **peace-12** · medium · whole file<br>
  Nothing shipped executes peace.py: the smoke test never imports it and the only fixture has no conference<br>
  **Fixed.** `tests/regression/test_peace_conference.py` and `test_peace_prices.py` run peace.py on made-up conferences.
- **regress3-06** · medium · whole file<br>
  No test ships with the repository<br>
  **Fixed.** The test suite is in the repository: tests/ holds it, tests/regression/ has the tests for the fixed findings, and CI runs all of it on three systems. The documents describe what exists.
- **service-25** · medium · whole file<br>
  No test is shipped: Service.invoke, name resolution, paging markers and the save cache are unverified, while ARCHITECTURE.md cites a test suite<br>
  **Fixed.** The test suite is in the repository: tests/ holds it, tests/regression/ has the tests for the fixed findings, and CI runs all of it on three systems. The documents describe what exists.
