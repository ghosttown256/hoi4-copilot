# Audit of 1.0.0: Reading saves, the parser and the command line

Part of the [audit of version 1.0.0](../AUDIT-1.0.0.md). 55 findings on this page: 50 fixed, 4 open until someone checks them in the real game, 1 not changed or not confirmed.

Each entry gives the finding's number, its severity and the line in the file as it was in
version 1.0.0 (commit `7a7f226`), then the finding in one sentence, then what was done and the
test that now guards it. Tests are named as `file::function`; run one with
`python -m pytest "<that text>"`.

On this page:

- [`src/hoi4_copilot/clausewitz.py`](#srchoi4_copilotclausewitzpy) (5)
- [`src/hoi4_copilot/cli.py`](#srchoi4_copilotclipy) (8)
- [`src/hoi4_copilot/saves.py`](#srchoi4_copilotsavespy) (42)

## `src/hoi4_copilot/clausewitz.py`

- **reading-13** · low · line 17<br>
  Escapes inside a quoted string cost about 55 bytes of memory each while tokenizing: 80 MB of text needs about 2.5 GB<br>
  **Fixed.** Cause was unquote (one regex callback per escape), not the tokenizer. It now uses plain replace; results are unchanged.<br>
  Test: `tests/regression/test_reading_parser.py::test_string_made_of_escapes_is_read_without_an_object_per_escape`
- **reading-18** · low · line 17<br>
  A string ending in a backslash makes the whole save unreadable, if the game writes backslashes unescaped<br>
  **Open: needs the game.** Whether the game writes a backslash at the end of a quoted string is unknown; no behaviour changed on a guess.
- **docs-07** · low · line 123<br>
  Save cut off right after a root-level 'key=' is read as complete: no countries, 'SPR is absent', no warning<br>
  **Fixed.** A save (HOI4txt header) whose last top-level entry is "key=" with no value is `SAVE_INCOMPLETE`. Game script stays lenient.<br>
  Test: `tests/regression/test_reading_parser.py::test_save_that_ends_right_after_an_operator_is_incomplete`
- **reading-19** · low · line 161<br>
  Repeated key in a block: get() returns the first value, scalars() the last; one answer shows the same modifier with two sizes<br>
  **Fixed.** scalars() now keeps the first value like get(); values() still returns all. Which value the game applies is unverified.<br>
  Test: `tests/regression/test_reading_parser.py::test_repeated_key_gives_one_value_whichever_way_it_is_read`
- **reading-02** · medium · line 184<br>
  A save cut between two top-level sections (or holding only the header) is served as a complete snapshot<br>
  **Fixed.** load() answers `SAVE_INCOMPLETE`, naming the file, when a save has no countries section.<br>
  Test: `tests/regression/test_reading_parser.py::test_save_without_a_countries_section_is_refused_as_incomplete`

## `src/hoi4_copilot/cli.py`

- **reading-24** · low · line 61<br>
  A failed "configure-text-saves --apply" leaves one backup file per attempt and the error does not mention it<br>
  **Fixed.** A failed apply removes its backup and temporary file and raises `SETTINGS_NOT_WRITABLE` saying nothing was changed.<br>
  Test: `tests/regression/test_reading_cli.py::test_refused_settings_replace_leaves_no_backup_and_says_nothing_changed`
- **platforms-16** · low · line 67<br>
  configure-text-saves --apply: a refused replace (locked or Windows read-only settings.txt) leaves backups behind and reports `CLI_ERROR`<br>
  **Fixed.** A read-only or locked settings.txt is refused before anything is written; clean-up also copes with read-only files. Windows rules are imitated.<br>
  Test: `tests/regression/test_reading_cli.py::test_read_only_settings_under_windows_rules_leave_the_folder_as_it_was`
- **reading-09** · low · line 85<br>
  A path starting with an unknown '\~user' (--data-dir, --save-dir, `HOI4_DATA_DIR`, `HOI4_SAVE_DIRS`, `HOI4_GAME_DIR`) ends every CLI command in a raw traceback<br>
  **Fixed.** Folder options and `HOI4_*` variables that cannot be expanded give `INVALID_PATH` naming the option and the value.<br>
  Test: `tests/regression/test_reading_cli.py::test_folder_of_an_unknown_user_is_a_structured_error`
- **reading-14** · low · line 86<br>
  --data-dir "" and --save-dir "" select the working directory<br>
  **Fixed.** Empty or blank --data-dir, --save-dir and `HOI4_*` values count as not given.<br>
  Test: `tests/regression/test_reading_cli.py::test_empty_folder_option_means_not_given`
- **hygiene-19** · low · line 87<br>
  A comment about a removed setting and four definitions that nothing references<br>
  **Fixed.** The comment about the removed setting and the unused definitions are gone; Tool.param is in use.<br>
  Test: `tests/regression/test_reading_cli.py::test_command_line_folders_win_over_the_environment_and_keep_the_game_folder`
- **floors-02** · medium · line 96<br>
  CLI prints non-ASCII JSON to the locale-encoded stdout: fails on Python 3.11-3.14 with a non-UTF-8 stdout (piped output on Windows)<br>
  **Fixed.** The command line prints the JSON as it is where stdout can carry it, and with escaped characters where it cannot.<br>
  Test: `tests/regression/test_reading_cli.py::test_error_with_a_path_outside_the_code_page_is_still_structured`
- **platforms-07** · medium · line 96<br>
  CLI `call` ends in `CLI_ERROR` when stdout is not UTF-8 (piped or redirected on Windows, Python 3.11-3.14)<br>
  **Fixed.** Same cause as floors-02; fixed there, with a regression test of its own.<br>
  Test: `tests/regression/test_reading_cli.py::test_tool_result_with_characters_outside_the_code_page_is_printed`
- **reading-04** · low · line 96<br>
  CLI answers `CLI_ERROR` and prints no result when stdout is not UTF-8 (redirected or piped output on Windows with Python 3.11-3.14)<br>
  **Fixed.** Same cause as floors-02; fixed there, with a regression test of its own.<br>
  Test: `tests/regression/test_reading_cli.py::test_save_name_outside_the_code_page_is_listed`

## `src/hoi4_copilot/saves.py`

- **packaging-25** · low · line 8<br>
  saves.py imports lzma only to name lzma.LZMAError; on a Python built without the lzma module no command or the server starts<br>
  **Fixed.** saves.py no longer imports lzma or zlib; any failure while reading a member is `INVALID_ARCHIVE`.<br>
  Test: `tests/regression/test_reading_archives.py::test_server_modules_load_on_a_python_built_without_lzma`
- **docs-23** · medium · line 22<br>
  Windows default user-data folder is fixed to %USERPROFILE%\Documents; a OneDrive-redirected Documents folder is not followed<br>
  **Fixed with the finding it names.** Same root cause as platforms-02. INSTALL.md and WINDOWS.md describe where the data folder is looked for.<br>
  Test: `tests/regression/test_reading_folders.py::test_windows_default_follows_a_moved_documents_folder`
- **platforms-02** · high · line 22<br>
  Windows: default user-data folder is the literal &lt;home&gt;\Documents; a redirected Documents folder (OneDrive backup) is not found<br>
  **Fixed.** Windows default now asks Windows for the Documents folder (known folder, then registry), then tries the usual places. Simulated only; not run on Windows.<br>
  Test: `tests/regression/test_reading_folders.py::test_windows_default_follows_a_moved_documents_folder`
- **reading-01** · medium · line 22<br>
  Windows default data folder is always &lt;home&gt;\Documents; a redirected Documents folder (OneDrive backup) is never tried: `NO_SAVES` out of the box<br>
  **Fixed.** Same root as platforms-02. Without an answer from Windows: home Documents, %OneDrive\*% Documents, home OneDrive Documents; the first that exists wins.<br>
  Test: `tests/regression/test_reading_folders.py::test_windows_default_without_an_answer_from_windows_tries_the_known_places`
- **platforms-05** · low · line 24<br>
  Linux: only the native Steam layout is detected; Flatpak and Snap Steam give `NO_SAVES` and no game files, and no document says so<br>
  **Fixed.** Linux tries native, Flatpak and Snap Steam folders for user data and game. Paths are from documentation; simulated only.<br>
  Test: `tests/regression/test_reading_folders.py::test_linux_default_finds_steam_from_flatpak_and_snap`
- **platforms-25** · low · line 24<br>
  Linux: whether the game data folder follows `XDG_DATA_HOME` cannot be settled here; the server ignores it<br>
  **Open: needs the game.** Whether the Linux game follows `XDG_DATA_HOME` must be checked on a real installation; no behaviour changed.
- **platforms-21** · low · line 29<br>
  Home folder is looked up at import, so explicit `HOI4_*` overrides cannot rescue a start without a home<br>
  **Fixed.** No home lookup at import. With explicit folders no home is needed; otherwise `NO_HOME_FOLDER` names the settings.<br>
  Test: `tests/regression/test_reading_folders.py::test_explicit_folders_start_the_server_without_a_home_folder`
- **reading-20** · low · line 50<br>
  Save age jumps at unit changes: 89 s -&gt; '2 min', 90 min -&gt; '2 h' one second later; 2.5 h is '2 h' but 3.5 h is '4 h'<br>
  **Fixed.** Units change at 120 s, 120 min and 48 h; halves round up. The shown number never drops when a second passes.<br>
  Test: `tests/regression/test_reading_saves.py::test_shown_age_never_jumps_at_a_unit_change`
- **platforms-06** · low · line 57<br>
  Game folder detection covers default Steam folders only; a second Steam library needs `HOI4_GAME_DIR` (documented)<br>
  **Not confirmed.** Documented: a second Steam library needs `HOI4_GAME_DIR`, and the error message says so.
- **gamefiles1-04** · low · line 60<br>
  On macOS and Linux the Windows default game paths are relative, so the game folder can be taken from the working directory<br>
  **Fixed with the finding it names.** Duplicate of security-03.<br>
  Test: `tests/regression/test_reading_folders.py::test_a_folder_in_the_working_directory_never_becomes_the_game`
- **platforms-03** · low · line 60<br>
  POSIX: the Windows game-folder candidates are relative paths, looked up in the working directory and tried before the Linux Steam folders<br>
  **Fixed.** Same root as security-03: each platform only lists its own, absolute default folders.<br>
  Test: `tests/regression/test_reading_folders.py::test_default_game_folders_are_absolute_paths_of_the_platform`
- **reading-07** · low · line 60<br>
  Windows game-folder guesses ('C:/...', 'D:/...') are relative paths on macOS/Linux: the working directory can supply the game folder<br>
  **Fixed.** Same root as security-03; in addition a relative `HOI4_GAME_DIR` or `HOI4_DATA_DIR` is made absolute at start.<br>
  Test: `tests/regression/test_reading_folders.py::test_relative_game_dir_setting_becomes_an_absolute_path`
- **regress3-12** · low · line 60<br>
  Windows game-folder candidates are relative paths on macOS/Linux: a folder in the working directory is taken as the game, ahead of a real Linux install<br>
  **Fixed.** Same root as security-03; the test runs the Linux folder list in a child process.<br>
  Test: `tests/regression/test_reading_folders.py::test_linux_installation_under_the_home_folder_is_found_from_any_working_directory`
- **security-03** · medium · line 60<br>
  Windows game-folder candidates are relative paths on macOS/Linux: a folder in the working directory becomes the installed game<br>
  **Fixed.** Game-folder candidates are built per platform and only absolute paths are ever looked up.<br>
  Test: `tests/regression/test_reading_folders.py::test_a_folder_in_the_working_directory_never_becomes_the_game`
- **platforms-10** · low · line 84<br>
  `HOI4_GAME_DIR` that is not the game folder is dropped silently; status gives the same "set `HOI4_GAME_DIR`" note as when it is unset<br>
  **Fixed.** Status note names the rejected `HOI4_GAME_DIR`, why it was rejected, and a "Hearts of Iron IV" sub-folder when that one is the game.<br>
  Test: `tests/regression/test_reading_folders.py::test_status_says_why_the_configured_game_folder_was_not_accepted`
- **security-17** · low · line 84<br>
  A rejected `HOI4_GAME_DIR` is reported exactly like an unset one, and the default locations are not tried<br>
  **Fixed.** A `HOI4_GAME_DIR` that is set but wrong is reported and never replaced by a default location.<br>
  Test: `tests/regression/test_reading_folders.py::test_rejected_game_folder_is_not_replaced_by_a_default_one`
- **security-18** · low · line 98<br>
  A save with a modification time in the future is shown as '0 s' old and never gets the stale mark<br>
  **Fixed.** More than 120 s ahead of the clock: age is unknown (null), `list_saves` adds `time_note`, tools add warning `SAVE_TIME_IN_FUTURE`.<br>
  Test: `tests/regression/test_reading_saves.py::test_save_with_a_time_in_the_future_has_no_age_and_carries_a_warning`
- **reading-15** · low · line 127<br>
  Save discovery: an upper-case ".HOI4" extension is invisible; hidden ".`_name.hoi4`" files are listed and can become the newest save<br>
  **Fixed.** The extension is matched in any case; names starting with a dot are not saves.<br>
  Test: `tests/regression/test_reading_saves.py::test_save_files_are_found_by_extension_in_any_case_and_hidden_files_are_not_saves`
- **platforms-19** · low · line 133<br>
  Saves behind a symbolic link inside a save folder are skipped with no signal: `list_saves` total 0, `NO_SAVES` says "save again"<br>
  **Fixed.** Links leaving the save folder and linked folders are still not followed; `list_saves` counts them as `skipped_links` and errors say so.<br>
  Test: `tests/regression/test_reading_saves.py::test_links_that_leave_the_save_folder_are_not_followed_and_are_reported`
- **security-21** · low · line 133<br>
  A save entry that is a symbolic link is dropped silently, also when the link stays inside the save folder<br>
  **Fixed.** A link whose target is inside the same save folder is listed, once, unless the target is listed under its own name.<br>
  Test: `tests/regression/test_reading_saves.py::test_link_that_stays_inside_the_save_folder_is_a_save`
- **regress2-17** · low · line 137<br>
  Save de-duplication by (`st_dev`, `st_ino`) hides every save of a later folder when the volume reports inode 0<br>
  **Fixed.** When the inode number is 0 the resolved path is the identity, so later folders are no longer hidden.<br>
  Test: `tests/regression/test_reading_saves.py::test_saves_of_every_folder_are_listed_on_a_volume_without_inode_numbers`
- **platforms-23** · low · line 139<br>
  Linux: a save with a non-UTF-8 file name is listed with "?" in its id and cannot be selected by that id<br>
  **Fixed.** Names that are not valid UTF-8 are shown with \xNN escapes; the listed id selects the save.<br>
  Test: `tests/regression/test_reading_saves.py::test_save_with_a_name_that_is_not_unicode_can_be_selected_by_its_listed_id`
- **security-15** · low · line 166<br>
  `SAVE_DIR_UNREADABLE` help offers Full Disk Access; INSTALL.md says not to grant it<br>
  **Fixed.** The advice asks for access to the save folder only and no longer mentions Full Disk Access.<br>
  Test: `tests/regression/test_reading_saves.py::test_unreadable_folder_advice_asks_for_the_narrow_permission_only`
- **performance-14** · low · line 178<br>
  Save folders are re-walked on every load: 7 scans in one campaign-history call, 2 in `compare_saves`<br>
  **Fixed.** One request walks the save folders once (`one_scan`, per thread); the next request scans again.<br>
  Test: `tests/regression/test_reading_saves.py::test_one_request_walks_the_save_folders_once`
- **platforms-11** · medium · line 182<br>
  Missing save folder is answered like an empty one: `hoi4_list_saves` success/total 0, `NO_SAVES` says to save again<br>
  **Fixed.** `NO_SAVES` now tells a missing folder from an empty one and from one that holds only skipped links, with a matching next step.<br>
  Test: `tests/regression/test_reading_saves.py::test_missing_save_folder_is_named_and_not_answered_with_save_again`
- **platforms-04** · medium · line 199<br>
  An absolute `save_name` / `before_save` / `previous_save` is resolved on disk before it is refused; on Windows a UNC path would make the server contact the named host<br>
  **Fixed.** An absolute save name is compared as text with the listed saves; nothing outside the save folders is touched.<br>
  Test: `tests/regression/test_reading_saves.py::test_path_outside_the_save_folders_is_refused_without_looking_it_up`
- **security-05** · low · line 199<br>
  An absolute `save_name` is resolved on disk before it is compared with the known saves (UNC paths on Windows)<br>
  **Fixed.** Same change as platforms-04, including UNC-style names. The absolute path of a listed save is still accepted, as documented.<br>
  Test: `tests/regression/test_reading_saves.py::test_absolute_name_is_compared_as_text_with_the_listed_saves`
- **reading-17** · low · line 240<br>
  Messages and docs call the 512 MiB limit and the 10-minute stale threshold 'configured' / 'default', but no setting exists<br>
  **Fixed.** Messages give the fixed numbers (512 MiB, 10 minutes) and no longer call them configured. The saves page says the same.<br>
  Test: `tests/regression/test_reading_saves.py::test_fixed_limits_are_not_called_configured`
- **platforms-13** · low · line 241<br>
  Windows: saves are opened without delete sharing; effect on the game's own save replacement or autosave rotation is unknown<br>
  **Open: needs the game.** How the game replaces a save that another program holds open on Windows is unknown; no behaviour changed.
- **reading-12** · low · line 253<br>
  The 16-member ZIP limit is tested only after every member of the central directory became a Python object<br>
  **Fixed.** Member count and directory size are read from the end record (ZIP64 too) and checked before the archive is opened.<br>
  Test: `tests/regression/test_reading_archives.py::test_member_limit_is_applied_before_the_member_list_is_built`
- **security-12** · low · line 254<br>
  The 16-member ZIP limit is applied only after the whole member list has been built in memory<br>
  **Fixed with the finding it names.** Duplicate of reading-12; the memory side has its own test.<br>
  Test: `tests/regression/test_reading_archives.py::test_refusing_an_archive_of_many_members_costs_no_memory_per_member`
- **protocol-18** · low · line 257<br>
  `UNSUPPORTED_ARCHIVE` and `ARCHIVE_LIMIT` get the generic help "correct the arguments and call the tool again"<br>
  **Fixed.** `UNSUPPORTED_ARCHIVE` and `ARCHIVE_LIMIT` name the file and carry help: list the saves and pass `save_name`, or save again.<br>
  Test: `tests/regression/test_reading_archives.py::test_archive_that_is_not_a_usable_save_names_the_file_and_the_next_step`
- **reading-11** · low · line 257<br>
  `UNSUPPORTED_ARCHIVE` and `ARCHIVE_LIMIT` carry no help: a default call is told to "correct the arguments"<br>
  **Fixed with the finding it names.** Duplicate of protocol-18.<br>
  Test: `tests/regression/test_reading_archives.py::test_archive_that_is_not_a_usable_save_names_the_file_and_the_next_step`
- **service-21** · low · line 257<br>
  `UNSUPPORTED_ARCHIVE` and `ARCHIVE_LIMIT` carry no help; through MCP the model is told to correct arguments it never gave<br>
  **Fixed with the finding it names.** Duplicate of protocol-18; the test reads the help below the presenter.<br>
  Test: `tests/regression/test_reading_archives.py::test_archive_errors_carry_their_help_below_the_presenter_too`
- **surface-23** · low · line 257<br>
  `UNSUPPORTED_ARCHIVE` and `ARCHIVE_LIMIT` fall back to the generic help "correct the arguments and call the tool again"<br>
  **Fixed with the finding it names.** Duplicate of protocol-18.<br>
  Test: `tests/regression/test_reading_archives.py::test_archive_that_is_not_a_usable_save_names_the_file_and_the_next_step`
- **security-02** · low · line 259<br>
  ZIP limits do not bound reading cost: a 37 KB save takes 7 s and 430 MiB, and the lock blocks every other call meanwhile<br>
  **Fixed.** Partial: a block above 1,000,000 entries is refused (`SAVE_BLOCK_LIMIT`), entries are smaller, status no longer waits for the lock. Total memory is not bounded.<br>
  Test: `tests/regression/test_reading_parser.py::test_block_with_more_entries_than_any_save_is_refused_with_a_next_step`
- **reading-03** · low · line 265<br>
  Damaged ZIP saves answer `UNRECOGNIZED_LAYOUT` or `INTERNAL_ERROR` ("a fault in the server") instead of `INVALID_ARCHIVE`<br>
  **Fixed.** Every failure while opening or reading a ZIP member is `INVALID_ARCHIVE`, with the file name and a next step.<br>
  Test: `tests/regression/test_reading_archives.py::test_wrong_directory_offset_is_an_invalid_archive`
- **security-11** · low · line 265<br>
  Damaged ZIP saves escape `INVALID_ARCHIVE`: zstd damage is `INTERNAL_ERROR`, a bad offset `UNRECOGNIZED_LAYOUT`<br>
  **Fixed with the finding it names.** Duplicate of reading-03; tested for every compression method the running Python reads.<br>
  Test: `tests/regression/test_reading_archives.py::test_damaged_member_is_an_invalid_archive_whatever_the_compression`
- **performance-07** · low · line 276<br>
  One character above U+00FF doubles the memory of the whole save text; the cache cap counts characters, not bytes<br>
  **Fixed with the finding it names.** Duplicate of reading-08 for the cache cap. The text itself still takes 2 or 4 bytes per character when it holds wide characters.<br>
  Test: `tests/regression/test_reading_saves.py::test_wide_text_is_measured_at_its_real_width_by_the_cache`
- **reading-25** · low · line 276<br>
  One invalid UTF-8 byte anywhere makes the whole save unreadable (`SAVE_ENCODING`); game files are read with errors="replace"<br>
  **Open: needs the game.** Whether real saves hold bytes that are not UTF-8 is unknown, so the save is still refused; the message now names the byte offset.<br>
  Test: `tests/regression/test_reading_saves.py::test_save_that_is_not_utf8_names_the_first_bad_byte`
- **reading-08** · low · line 299<br>
  Snapshot cache cap counts characters, not bytes: one non-Latin-1 letter doubles, one emoji quadruples the retained save text<br>
  **Fixed.** The cache cap counts the memory the text takes, not its characters. The newest snapshot is always kept.<br>
  Test: `tests/regression/test_reading_saves.py::test_snapshot_cache_cap_counts_the_memory_the_text_takes`
- **protocol-20** · low · line 321<br>
  `hoi4_list_saves`: a missing save folder looks like an empty one, with no next step; format "unknown" is not in the description<br>
  **Fixed.** With no saves, `list_saves` adds `save_dirs` and a note. format "unknown" is folded into "unreadable" with a reason.<br>
  Test: `tests/regression/test_reading_saves.py::test_list_saves_without_saves_says_why_and_what_to_do`
