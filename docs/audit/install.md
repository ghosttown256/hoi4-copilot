# Audit of 1.0.0: Installing, packaging, dependencies and releases

Part of the [audit of version 1.0.0](../AUDIT-1.0.0.md). 79 findings on this page: 70 fixed, 0 open until someone checks them in the real game, 9 not changed or not confirmed.

Each entry gives the finding's number, its severity and the line in the file as it was in
version 1.0.0 (commit `7a7f226`), then the finding in one sentence, then what was done and the
test that now guards it. Tests are named as `file::function`; run one with
`python -m pytest "<that text>"`.

On this page:

- [`.gitignore`](#gitignore) (2)
- [`launch.command`](#launchcommand) (4)
- [`pyproject.toml`](#pyprojecttoml) (20)
- [`release-manifest.json`](#release-manifestjson) (5)
- [`requirements.lock`](#requirementslock) (11)
- [`scripts/configure_clients.py`](#scriptsconfigure_clientspy) (7)
- [`scripts/generate_catalog.py`](#scriptsgenerate_catalogpy) (1)
- [`scripts/install.py`](#scriptsinstallpy) (9)
- [`scripts/release.py`](#scriptsreleasepy) (10)
- [`scripts/smoke_test.py`](#scriptssmoke_testpy) (7)
- [`scripts/verify_integrity.py`](#scriptsverify_integritypy) (3)

## `.gitignore`

- **hygiene-12** · low · line 1<br>
  .gitignore lacks the entries release.py passes over as known leftovers (.env, .coverage, IDE and cache folders), so `git add -A` stages them<br>
  **Fixed.** .gitignore lists .env, saves, settings backups, editor and cache folders. The release check reads tracked files only, so a stray file cannot get into a release.<br>
  Test: `tests/test_installation.py::test_release_check_finds_private_data_and_files_that_break_on_the_other_system`
- **tooling-23** · low · line 1<br>
  .gitignore does not cover what release.py and `verify_integrity.py` treat as private leftovers (.env, backups, editor and cache folders)<br>
  **Fixed.** .gitignore lists .env, saves, settings backups, editor and cache folders. The release check reads tracked files only, so a stray file cannot get into a release.<br>
  Test: `tests/test_installation.py::test_release_check_finds_private_data_and_files_that_break_on_the_other_system`

## `launch.command`

- **tooling-11** · low · line 1<br>
  launch.command runs zsh without -f: output of the user's \~/.zshenv lands in the MCP stdout stream<br>
  **Fixed.** launch.command is gone. The assistant starts the private environment's Python directly with -I, so PYTHONPATH, the working folder and shell start-up files play no part.<br>
  Test: `tests/test_installation.py::test_server_start_command_is_isolated_from_the_assistants_working_folder`
- **security-08** · low · line 12<br>
  launch.command: PYTHONPATH decides what runs after the integrity check; the comment claims otherwise<br>
  **Fixed.** launch.command is gone. The assistant starts the private environment's Python directly with -I, so PYTHONPATH, the working folder and shell start-up files play no part.<br>
  Test: `tests/test_installation.py::test_server_start_command_is_isolated_from_the_assistants_working_folder`
- **packaging-05** · low · line 13<br>
  launch.command verifies the release and then lets PYTHONPATH replace it: the server is started with -P only<br>
  **Fixed.** launch.command is gone. The assistant starts the private environment's Python directly with -I, so PYTHONPATH, the working folder and shell start-up files play no part.<br>
  Test: `tests/test_installation.py::test_server_start_command_is_isolated_from_the_assistants_working_folder`
- **tooling-01** · low · line 13<br>
  Launcher verifies $ROOT, then imports `hoi4_copilot` from PYTHONPATH or from the absolute path written at install time<br>
  **Fixed.** launch.command is gone. The assistant starts the private environment's Python directly with -I, so PYTHONPATH, the working folder and shell start-up files play no part.<br>
  Test: `tests/test_installation.py::test_server_start_command_is_isolated_from_the_assistants_working_folder`

## `pyproject.toml`

- **floors-11** · low · line 2<br>
  build-system floor setuptools&gt;=75 is too low: 75.0.0 and 76.1.0 reject the SPDX licence string on line 9<br>
  **Fixed.** The build requirement is setuptools&gt;=77.0.3.
- **hygiene-15** · low · line 2<br>
  build-system accepts setuptools 75 and 76, which reject the SPDX licence string in the same pyproject.toml<br>
  **Fixed.** The build requirement is setuptools&gt;=77.0.3.
- **packaging-10** · low · line 2<br>
  build-system requires setuptools&gt;=75, but setuptools 75 and 76 cannot build this pyproject (SPDX license string needs 77)<br>
  **Fixed.** The build requirement is setuptools&gt;=77.0.3.
- **tooling-13** · low · line 2<br>
  Build requirement setuptools&gt;=75 admits 75.x and 76.x, which reject the SPDX license string and cannot build the project<br>
  **Fixed.** The build requirement is setuptools&gt;=77.0.3.
- **hygiene-17** · low · line 5<br>
  Package metadata is bare: the built wheel has no long description, project URL, classifiers or keywords; only clone + editable install is documented<br>
  **Fixed.** pyproject.toml has a readme, project URLs, classifiers and keywords.
- **packaging-14** · low · line 5<br>
  Package metadata is nearly empty: no readme, project URLs, classifiers or keywords<br>
  **Fixed.** pyproject.toml has a readme, project URLs, classifiers and keywords.
- **floors-13** · low · line 7<br>
  Version lives in `__init__.py` and pyproject.toml; release.py checks neither pyproject, catalog nor README, so a release can ship with mixed versions<br>
  **Fixed.** The version is written once, in `src/hoi4_copilot/__init__.py`. pyproject.toml reads it, and the release check compares the changelog and the generated catalog with it.<br>
  Test: `tests/test_installation.py::test_release_check_requires_a_changelog_section_for_the_version`
- **hygiene-14** · low · line 7<br>
  Version is not single-sourced although release.py says so: pyproject, README, INSTALL and the committed tool catalog hold their own copy<br>
  **Fixed.** The version is written once, in `src/hoi4_copilot/__init__.py`. pyproject.toml reads it, and the release check compares the changelog and the generated catalog with it.<br>
  Test: `tests/test_installation.py::test_release_check_requires_a_changelog_section_for_the_version`
- **docs-18** · low · line 9<br>
  Licence grant differs: metadata says AGPL-3.0-or-later, all prose says AGPL v3.0 with no "or later"<br>
  **Resolved by copyright holder.** `pyproject.toml` was updated to `AGPL-3.0-only` so package metadata matches the README, notices and source file headers (`AGPL-3.0`, without "or later").
- **floors-15** · low · line 9<br>
  Licence is "AGPL-3.0-or-later" in pyproject.toml but "AGPL-3.0" with no or-later wording in README, NOTICE, CHANGELOG and the source header<br>
  **Resolved with docs-18.** `pyproject.toml` now specifies `AGPL-3.0-only`.
- **hygiene-04** · low · line 9<br>
  pyproject says AGPL-3.0-or-later; README, NOTICE, CHANGELOG and the source header say plain "v3.0 (AGPL-3.0)"<br>
  **Resolved with docs-18.** `pyproject.toml` now specifies `AGPL-3.0-only`.
- **packaging-07** · low · line 9<br>
  Package metadata says AGPL-3.0-or-later; README, NOTICE, CHANGELOG and source notice say plain "AGPL v3.0 (AGPL-3.0)"<br>
  **Resolved with docs-18.** `pyproject.toml` now specifies `AGPL-3.0-only`.
- **tooling-12** · low · line 9<br>
  License is AGPL-3.0-or-later in package metadata but plain "AGPL v3.0 (AGPL-3.0)" in every human-readable place<br>
  **Resolved with docs-18.** `pyproject.toml` now specifies `AGPL-3.0-only`.
- **floors-10** · low · line 11<br>
  requires-python &gt;=3.11 admits 3.11.0-3.11.4, whose regex engine makes the save tokenizer read `key!=value` as two bare values<br>
  **Fixed.** The tokenizer tests itself when it is loaded and uses a pattern without possessive repeats on the affected Python releases. Checked on the regex engine of CPython 3.11.4.<br>
  Test: `tests/regression/test_docs_promises.py::test_the_tokenizer_for_old_python_3_11_reads_every_case_like_the_normal_one`
- **docs-01** · medium · line 12<br>
  Stated SDK range mcp&gt;=1.10,&lt;2 is false: with mcp 1.10.0 to 1.18.0 every tool call fails; the real floor is 1.19.0<br>
  **Fixed.** The floor is mcp&gt;=1.30, and CI runs the suite and the stdio self-test with exactly 1.30.0.
- **floors-01** · medium · line 12<br>
  Declared floor mcp&gt;=1.10 is false: every tool call fails on mcp 1.10-1.18; below 1.21.1 the server cannot import on Python 3.15<br>
  **Fixed.** The floor is mcp&gt;=1.30, and CI runs the suite and the stdio self-test with exactly 1.30.0.
- **packaging-01** · medium · line 12<br>
  Declared floor mcp&gt;=1.10 is false: with mcp 1.10-1.18 every tool call fails; the first working release is 1.19 (1.21.2 with current pydantic)<br>
  **Fixed.** The floor is mcp&gt;=1.30, and CI runs the suite and the stdio self-test with exactly 1.30.0.
- **surface-05** · medium · line 12<br>
  Declared floor mcp&gt;=1.10 is false: every tool call fails on mcp 1.10.0-1.18.0; 1.19.0 is the first version that works<br>
  **Fixed.** The floor is mcp&gt;=1.30, and CI runs the suite and the stdio self-test with exactly 1.30.0.
- **tooling-06** · medium · line 12<br>
  Declared floor mcp&gt;=1.10 is false: with mcp 1.10.0-1.18.0 every tool call fails; first working SDK is 1.19.0<br>
  **Fixed.** The floor is mcp&gt;=1.30, and CI runs the suite and the stdio self-test with exactly 1.30.0.
- **packaging-15** · low · line 17<br>
  A source distribution built from the tree omits docs, scripts, skills, the fixture, the lock and the changelog<br>
  **Not changed.** The project is handed out as the repository ZIP, not as a source distribution. CONTRIBUTING says so, and that a MANIFEST.in would be needed before publishing one.

## `release-manifest.json`

- **packaging-08** · medium · whole file<br>
  No CI and no tests: nothing checks the committed release manifest, so any commit without release.py breaks install.command<br>
  **Fixed.** The committed hash manifest is gone, so an ordinary edit can no longer break the installer. CI runs the release check on every push.
- **platforms-14** · low · whole file<br>
  No .gitattributes: a CRLF checkout (Git for Windows default) fails `verify_integrity` for 44 of 45 manifest files<br>
  **Fixed.** .gitattributes keeps LF line endings everywhere and CRLF for the .bat file. The hash manifest that a CRLF checkout broke is gone.<br>
  Test: `tests/test_installation.py::test_windows_starter_is_a_plain_crlf_batch_file` · `tests/test_installation.py::test_macos_starter_is_an_executable_posix_shell_script`
- **hygiene-11** · low · line 1<br>
  No .gitattributes: a checkout with core.autocrlf=true (Git for Windows default) fails the integrity manifest for 44 of 45 files<br>
  **Fixed.** .gitattributes keeps LF line endings everywhere and CRLF for the .bat file. The hash manifest that a CRLF checkout broke is gone.<br>
  Test: `tests/test_installation.py::test_windows_starter_is_a_plain_crlf_batch_file` · `tests/test_installation.py::test_macos_starter_is_an_executable_posix_shell_script`
- **hygiene-25** · low · line 1<br>
  No signed commit, tag, release or published checksum: the hash manifest proves internal consistency only<br>
  **Changed.** The hash manifest is gone. scripts/release.py writes a SHA-256 file next to the ZIP it builds. Signing commits, tags or releases is left to the maintainer.
- **tooling-05** · medium · line 4<br>
  The tracked manifest hashes every other tracked file and nothing keeps it current: one README edit breaks install.command for every clone<br>
  **Fixed.** The committed hash manifest is gone, so an ordinary edit can no longer break the installer. CI runs the release check on every push.

## `requirements.lock`

- **floors-05** · low · line 2<br>
  requirements.lock was compiled from mcp==1.28.1, not from the published pyproject.toml as its header says<br>
  **Fixed.** requirements.lock is compiled from this pyproject.toml for all systems. Its header holds the command and no local path.
- **hygiene-16** · low · line 2<br>
  requirements.lock is a single-platform lock (no pywin32, so a hash-checked install fails on Windows) and its header records a local temp path<br>
  **Fixed.** requirements.lock is compiled from this pyproject.toml for all systems. Its header holds the command and no local path.
- **packaging-12** · low · line 2<br>
  requirements.lock is a single-platform resolution: no pywin32 pin, so it cannot install with hashes on Windows<br>
  **Fixed.** The lock is one file with markers for Windows, macOS and Linux, pywin32 included.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **platforms-18** · low · line 2<br>
  "Pinned and tested" MCP SDK 1.28.1 applies to the macOS installer only; Option A installs unpinned, and the lock fails on Windows<br>
  **Fixed.** One statement everywhere: pyproject.toml allows mcp&gt;=1.30,&lt;3, requirements.lock pins the tested set with checksums for all three systems, and every installer run uses it.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **tooling-04** · low · line 2<br>
  requirements.lock is a lock for one interpreter (macOS, CPython 3.15): no pywin32, so an install with checksums cannot complete on Windows<br>
  **Fixed.** The lock is one file with markers for Windows, macOS and Linux, pywin32 included.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **floors-09** · low · line 133<br>
  Locked cryptography 50.0.2 has no macOS `x86_64` wheel: on an Intel Mac install.command falls into an unhashed source build that downloads a Rust toolchain<br>
  **Fixed.** Only ready-made builds are installed. When the tested set has none for the computer, the installer says so and installs the newest compatible versions.<br>
  Test: `tests/test_installation.py::test_missing_build_for_this_computer_falls_back_to_newest_compatible`
- **floors-04** · low · line 226<br>
  Lock pins mcp 1.28.1, which carries five published advisories fixed in 1.30.0 (none reachable over stdio) and warns on stderr at every start<br>
  **Fixed.** The lock pins MCP SDK 2.3.0. CONTRIBUTING has the one command that refreshes it.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **floors-08** · low · line 226<br>
  requirements.lock is single-platform: hash-checked install cannot work on Windows because pywin32 (required by mcp there) is not in it<br>
  **Fixed.** The lock is one file with markers for Windows, macOS and Linux, pywin32 included.<br>
  Test: `tests/test_installation.py::test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range`
- **tooling-24** · low · line 226<br>
  Locked set (mcp 1.28.1 + pydantic-settings 2.16.2) prints IncompleteFieldDefinitionWarning on every server start<br>
  **Fixed.** With the set the lock pins now the server starts without writing anything to stderr.
- **packaging-13** · low · line 382<br>
  The hash-pinned dependency set prints an IncompleteFieldDefinitionWarning to stderr on every server start<br>
  **Fixed.** With the set the lock pins now the server starts without writing anything to stderr.
- **protocol-15** · low · line 382<br>
  The hash-pinned dependency set prints a pydantic-settings warning on every server start<br>
  **Fixed.** With the set the lock pins now the server starts without writing anything to stderr.

## `scripts/configure_clients.py`

- **tooling-19** · low · line 19<br>
  Client config re-serialised: \u escapes, mode 0600, and "`unrelated_entries_preserved`": true is a constant<br>
  **Fixed.** The installer writes UTF-8 without \u escapes, keeps the mode of the file and a dated backup that never replaces an earlier one, and reports what it wrote. A file with a repeated "mcpServers" key is still read the way every JSON reader reads it.<br>
  Test: `tests/test_installation.py::test_connecting_keeps_other_servers_and_the_players_own_settings`
- **packaging-21** · low · line 44<br>
  Skill install leaves hidden duplicate skill folders after a kill or Ctrl-C, never cleans them, and Ctrl-C mid-replace removes the skill<br>
  **Fixed.** `configure_clients.py` is gone. The skill is handed over as a ZIP built from the tracked skill files; nothing is linked or copied into an assistant's folders.<br>
  Test: `tests/test_installation.py::test_skill_zip_holds_the_whole_skill_and_is_repeatable`
- **tooling-17** · low · line 44<br>
  Skill install copies the whole folder, including unlisted files the integrity check skips (.`DS_Store`, .env)<br>
  **Fixed.** `configure_clients.py` is gone. The skill is handed over as a ZIP built from the tracked skill files; nothing is linked or copied into an assistant's folders.<br>
  Test: `tests/test_installation.py::test_skill_zip_holds_the_whole_skill_and_is_repeatable`
- **packaging-09** · low · line 46<br>
  `configure_clients` --replace --apply cannot replace its own skill link once the link dangles<br>
  **Fixed.** `configure_clients.py` is gone. The skill is handed over as a ZIP built from the tracked skill files; nothing is linked or copied into an assistant's folders.<br>
  Test: `tests/test_installation.py::test_skill_zip_holds_the_whole_skill_and_is_repeatable`
- **tooling-18** · low · line 50<br>
  Skill replacement rolls back only on OSError: Ctrl-C leaves hidden duplicate skill folders or no skill<br>
  **Fixed.** `configure_clients.py` is gone. The skill is handed over as a ZIP built from the tracked skill files; nothing is linked or copied into an assistant's folders.<br>
  Test: `tests/test_installation.py::test_skill_zip_holds_the_whole_skill_and_is_repeatable`
- **tooling-15** · low · line 95<br>
  Client setup covers macOS only: helper refuses a plain clone and docs give no Windows/Linux Claude Desktop config path<br>
  **Fixed.** docs/CLIENTS.md has a section per app (Claude Desktop, Claude Code, Codex with its TOML form, other apps) for Windows, macOS and Linux, and says that ChatGPT in a browser cannot start a local server. The installer writes or prints the entry.<br>
  Test: `tests/test_installation.py::test_claude_desktop_settings_location_per_system` · `tests/test_installation.py::test_other_assistants_get_the_exact_command_to_paste`
- **tooling-02** · medium · line 131<br>
  --replace overwrites the whole client entry: the documented switch to "current" silently drops the env values the guide told the user to add<br>
  **Fixed.** Connecting again keeps the environment values and the other options of the existing entry, and every other server in the file.<br>
  Test: `tests/test_installation.py::test_connecting_keeps_other_servers_and_the_players_own_settings`

## `scripts/generate_catalog.py`

- **claims1-25** · medium · whole file<br>
  No shipped test checks the catalog's limits, enums and truncation signals; ARCHITECTURE.md cites a test suite that is not in the repository<br>
  **Fixed.** `tests/regression/test_surfaceB_catalog.py` checks the published limits, choices and cut markers against the code.

## `scripts/install.py`

- **packaging-19** · low · line 45<br>
  1.0.0 has no git tag or release archive, yet installer and checker tell users to restore "the original ZIP"<br>
  **Fixed.** The guides point at GitHub's source ZIP of the main branch, which always exists. The messages about restoring an original ZIP went with the integrity manifest. Tagging a release is described in CONTRIBUTING and is the maintainer's step.
- **tooling-14** · low · line 45<br>
  Integrity-failure messages tell the user to restore "the original ZIP"; the project is delivered by git clone and has no tag or release<br>
  **Fixed.** The guides point at GitHub's source ZIP of the main branch, which always exists. The messages about restoring an original ZIP went with the integrity manifest. Tagging a release is described in CONTRIBUTING and is the maintainer's step.
- **tooling-16** · low · line 50<br>
  install.py (macOS installer) has no platform check: macOS layout on Linux, "needs the network" on Windows<br>
  **Fixed.** One installer for Windows, macOS and Linux, with the paths of each system covered by a test.<br>
  Test: `tests/test_installation.py::test_environment_and_command_paths_for_windows_and_posix`
- **tooling-03** · medium · line 51<br>
  Documented rollback (install.py --activate from an older installed release folder) exits 2 with a usage error<br>
  **Fixed.** The versioned installer and its --activate option are gone. Going back means installing the earlier ZIP or commit, as INSTALL.md says.
- **security-09** · low · line 63<br>
  install.py --destination X removes an existing folder X.partial without checking who made it<br>
  **Fixed.** No staging folder is used any more. The installer works inside the Co-Pilot folder only (.venv and skill-zips).
- **packaging-16** · low · line 75<br>
  An install interrupted during venv creation cannot be completed: every re-run fails with "No module named pip"<br>
  **Fixed.** An incomplete .venv is no longer reused. The installer renames it, deletes nothing in it and builds a new one.<br>
  Test: `tests/test_installation.py::test_an_environment_that_cannot_be_used_is_renamed_and_nothing_in_it_is_deleted`
- **tooling-10** · low · line 75<br>
  Half-finished install: rerunning install.command never repairs a pip-less venv; launch.command accepts it<br>
  **Fixed.** An incomplete .venv is no longer reused. The installer renames it, deletes nothing in it and builds a new one.<br>
  Test: `tests/test_installation.py::test_an_environment_that_cannot_be_used_is_renamed_and_nothing_in_it_is_deleted`
- **packaging-17** · low · line 83<br>
  Installer smoke test leaves `__pycache__` in the read-only release; the launcher runs that unverified bytecode<br>
  **Fixed.** The read-only release folder and its integrity check are gone. The program is installed into .venv like any package.
- **packaging-23** · low · line 91<br>
  install.py writes claude-code-current.txt without --activate; its ready-to-paste command names a launcher that does not exist<br>
  **Fixed.** The installer writes no fragment files. It prints the command for the Python it installed.<br>
  Test: `tests/test_installation.py::test_other_assistants_get_the_exact_command_to_paste`

## `scripts/release.py`

- **packaging-11** · low · line 20<br>
  Version is kept in two places with no cross-check; release.py calls `__version__` "the single source"<br>
  **Fixed.** The version is written once, in `src/hoi4_copilot/__init__.py`. pyproject.toml reads it, and the release check compares the changelog and the generated catalog with it.<br>
  Test: `tests/test_installation.py::test_release_check_requires_a_changelog_section_for_the_version`
- **tooling-09** · low · line 20<br>
  release.py does not cross-check versions: a ZIP built under a new version number still ships pyproject, catalog and docs that say 1.0.0<br>
  **Fixed.** The version is written once, in `src/hoi4_copilot/__init__.py`. pyproject.toml reads it, and the release check compares the changelog and the generated catalog with it.<br>
  Test: `tests/test_installation.py::test_release_check_requires_a_changelog_section_for_the_version`
- **hygiene-08** · low · line 27<br>
  release.py stops when a top-level file or tests/\*.py outside its allow-lists exists (intended, documented allow-list behaviour)<br>
  **Not confirmed.** Intended behaviour of the old release script. That script was replaced; the new one builds from tracked files.
- **regress3-08** · low · line 27<br>
  scripts/release.py stops when a tests/\*.py file exists: reproduced, but documented allow-list behaviour<br>
  **Not confirmed.** Intended behaviour of the old release script. That script was replaced; the new one builds from tracked files.
- **security-20** · low · line 27<br>
  release.py bundles any stray .md, .json or .py in the listed folders, contradicting its own docstring<br>
  **Fixed.** The ZIP is git archive of the commit: tracked files and nothing else.
- **packaging-22** · low · line 49<br>
  release.py ships any untracked or uncommitted file that matches a folder/ending pattern; "a private file is never bundled" is false<br>
  **Fixed.** The ZIP is git archive of the commit: tracked files and nothing else.
- **floors-14** · low · line 99<br>
  Manifest field `python_target` is a hard-coded "3.15.2" that no code reads; the real gate is two more literals in install.command and install.py<br>
  **Fixed.** The manifest and its `python_target` field are gone. The Python floor is read from pyproject.toml and compared with the installer by a test.<br>
  Test: `tests/test_installation.py::test_installer_floor_is_the_one_in_pyproject`
- **platforms-22** · low · line 99<br>
  release.py on Windows writes backslash manifest keys and then fails its own ZIP check<br>
  **Fixed.** No manifest is written. The ZIP comes from git archive and is the same on every system.
- **tooling-25** · low · line 99<br>
  Manifest field `python_target` is a fixed literal that nothing reads; the installer hard-codes its own Python bounds twice<br>
  **Fixed.** The manifest and its `python_target` field are gone. The Python floor is read from pyproject.toml and compared with the installer by a test.<br>
  Test: `tests/test_installation.py::test_installer_floor_is_the_one_in_pyproject`
- **hygiene-20** · low · line 101<br>
  release.py writes its ZIP and checksum into the parent folder of the checkout and silently replaces an existing file of that name<br>
  **Fixed.** The ZIP and its checksum are written to dist/ inside the checkout, which git ignores, and only from a clean commit.

## `scripts/smoke_test.py`

- **tooling-21** · low · line 33<br>
  "Synthetic" smoke test parses the machine's game installation: `HOI4_GAME_DIR` and the default Steam paths stay active<br>
  **Fixed.** With --synthetic the server is started with only the sample campaign: no game folder, no saves of the player.<br>
  Test: `tests/test_installation.py::test_self_test_server_sees_only_the_sample_campaign`
- **performance-21** · low · line 36<br>
  No shipped check exercises the response budget, tool re-runs, time or memory; the only fixture is 3,464 bytes<br>
  **Fixed.** `tests/regression/test_surfaceA_budget.py` runs the response budget: lowered limits, left-out sections and `RESPONSE_TOO_LARGE`. Time and memory are not measured by a test.
- **hygiene-18** · low · line 38<br>
  `smoke_test.py` from a bare checkout ends in a nested ExceptionGroup traceback: the child server does not get src/ on its path<br>
  **Fixed.** The self-test works from a bare checkout and reports the cause of a failure in plain words.<br>
  Test: `tests/test_installation.py::test_self_test_reports_the_cause_without_the_wrapping_task_groups`
- **tooling-22** · low · line 42<br>
  Every smoke-test check is an assert: with PYTHONOPTIMIZE set the installer's test reports success for a wrong server<br>
  **Fixed.** The checks are explicit and also run under python -O.<br>
  Test: `tests/test_installation.py::test_self_test_checks_do_not_depend_on_assert_statements`
- **claims2-25** · medium · line 49<br>
  The only shipped check never calls 12 of the last 13 tools, reads no resource and renders no prompt<br>
  **Fixed.** The self-test compares every tool, resource and prompt with the published catalog and checks error answers. The suite calls all 27 tools, reads both resources and renders both prompts.<br>
  Test: `tests/regression/test_surfaceB_server.py::test_unknown_resource_prompt_and_prompt_argument_get_the_specified_error_codes`
- **protocol-24** · low · line 49<br>
  The only shipped check exercises 4 of 27 tools; the catalog test ARCHITECTURE.md names does not exist<br>
  **Fixed.** The self-test compares every tool, resource and prompt with the published catalog and checks error answers. The suite calls all 27 tools, reads both resources and renders both prompts.<br>
  Test: `tests/regression/test_surfaceB_server.py::test_unknown_resource_prompt_and_prompt_argument_get_the_specified_error_codes`
- **tolerance-25** · medium · line 56<br>
  Test gap: no shipped check of argument repair, name resolution or paging beyond one call in `smoke_test.py`<br>
  **Fixed.** `tests/regression/test_surfaceA_arguments.py`, `test_surfaceA_names.py` and `test_gamefiles2_paging.py` cover argument repair, name resolution and paging.

## `scripts/verify_integrity.py`

- **tooling-20** · low · line 18<br>
  Integrity check passes unlisted files in skill-zips/ and leftover-named files inside skills/ and src/<br>
  **Fixed.** The integrity check is gone. The release check and the skill ZIP work from tracked files only.
- **packaging-18** · low · line 59<br>
  No .gitattributes: an autocrlf checkout (Git for Windows default) fails the integrity check for 44 files<br>
  **Fixed.** .gitattributes keeps LF line endings everywhere and CRLF for the .bat file. The hash manifest that a CRLF checkout broke is gone.<br>
  Test: `tests/test_installation.py::test_windows_starter_is_a_plain_crlf_batch_file` · `tests/test_installation.py::test_macos_starter_is_an_executable_posix_shell_script`
- **tooling-08** · low · line 59<br>
  No .gitattributes: an autocrlf checkout fails the integrity check on 44 of 45 files and breaks \*.command<br>
  **Fixed.** .gitattributes keeps LF line endings everywhere and CRLF for the .bat file. The hash manifest that a CRLF checkout broke is gone.<br>
  Test: `tests/test_installation.py::test_windows_starter_is_a_plain_crlf_batch_file` · `tests/test_installation.py::test_macos_starter_is_an_executable_posix_shell_script`
