"""The installer, the release checker, the player ZIP check and the stdio self-test.

Nothing here needs the network: downloading and installing packages is exercised by CI,
which runs scripts/install.py for real on Windows, macOS and Linux.
"""
import ast
import base64
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import tomllib
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

import check_player_zip   # scripts/ is on the path: see [tool.pytest.ini_options] in pyproject.toml
import install
import release
import smoke_test

ROOT = Path(__file__).resolve().parents[1]


# --- Python ------------------------------------------------------------------------------

def test_installer_floor_is_the_one_in_pyproject():
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    assert project['requires-python'] == '>=%d.%d' % install.MINIMUM


def test_too_old_python_gets_instructions_instead_of_a_traceback():
    with pytest.raises(install.Stop) as stop:
        install.check_python((3, 9, 6))
    assert '3.9.6' in str(stop.value) and 'python.org' in str(stop.value)
    assert install.check_python((3, 15, 2)) == '3.15.2'


def test_installer_can_be_read_by_the_old_python_that_ships_with_macos():
    # Otherwise the system Python stops with a SyntaxError before the message above is printed.
    ast.parse((ROOT / 'scripts' / 'install.py').read_text(encoding='utf-8'), feature_version=(3, 8))


# --- the private environment ---------------------------------------------------------------

class FakeVenv:
    """Stands in for "python -m venv": records the command and creates the folder."""

    def __init__(self, code=0):
        self.code, self.calls = code, []

    def __call__(self, command, **options):
        self.calls.append([str(part) for part in command])
        Path(command[-1]).mkdir()
        (Path(command[-1]) / 'pyvenv.cfg').write_text('made by the installer\n', encoding='utf-8')
        return subprocess.CompletedProcess(command, self.code)


def test_an_environment_that_cannot_be_used_is_renamed_and_nothing_in_it_is_deleted(tmp_path, monkeypatch, capsys):
    venv = tmp_path / '.venv'
    (venv / 'my notes').mkdir(parents=True)
    (venv / 'my notes' / 'keep.txt').write_text('not a file of the installer\n', encoding='utf-8')
    create = FakeVenv()
    monkeypatch.setattr(install, 'VENV', venv)
    monkeypatch.setattr(install, 'run', create)
    monkeypatch.setattr(install, 'usable', lambda python: bool(create.calls))   # not usable until a new one is made

    assert install.ensure_environment() == install.venv_python(venv)

    kept, = tmp_path.glob('.venv-old-*')
    assert (kept / 'my notes' / 'keep.txt').read_text(encoding='utf-8') == 'not a file of the installer\n'
    assert create.calls == [[sys.executable, '-m', 'venv', str(venv)]]            # created anew, and never with --clear
    assert (venv / 'pyvenv.cfg').is_file() and not (venv / 'my notes').exists()
    assert kept.name in capsys.readouterr().out                                   # the player is told where it went


def test_environments_set_aside_in_the_same_second_are_all_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(install.time, 'strftime', lambda *arguments: '20261206-120000')
    names = []
    for content in ('first', 'second', 'third'):
        venv = tmp_path / '.venv'
        venv.mkdir()
        (venv / 'file.txt').write_text(content, encoding='utf-8')
        names.append(install.set_aside(venv).name)
    assert names == ['.venv-old-20261206-120000', '.venv-old-20261206-120000-2', '.venv-old-20261206-120000-3']
    assert [(tmp_path / name / 'file.txt').read_text(encoding='utf-8') for name in names] == ['first', 'second', 'third']


def test_an_environment_that_is_in_use_stops_the_installer_and_stays_as_it_is(tmp_path, monkeypatch):
    venv = tmp_path / '.venv'
    venv.mkdir()
    (venv / 'keep.txt').write_text('kept', encoding='utf-8')
    create = FakeVenv()
    monkeypatch.setattr(install, 'VENV', venv)
    monkeypatch.setattr(install, 'run', create)
    monkeypatch.setattr(install, 'usable', lambda python: False)

    def refuse(source, target):
        raise PermissionError(13, 'The process cannot access the file because it is being used by another process')
    monkeypatch.setattr(install.os, 'rename', refuse)

    with pytest.raises(install.Stop) as stop:
        install.ensure_environment()
    assert 'quit that app' in str(stop.value) and 'being used by another process' in str(stop.value)
    assert create.calls == [] and (venv / 'keep.txt').read_text(encoding='utf-8') == 'kept'
    assert not list(tmp_path.glob('.venv-old-*'))


def test_a_failed_creation_leaves_no_half_made_environment(tmp_path, monkeypatch):
    venv = tmp_path / '.venv'
    create = FakeVenv(code=1)
    monkeypatch.setattr(install, 'VENV', venv)
    monkeypatch.setattr(install, 'run', create)
    monkeypatch.setattr(install, 'usable', lambda python: False)
    with pytest.raises(install.Stop) as stop:
        install.ensure_environment()
    # Only the folder this run made is removed, so the next run starts clean instead of setting it aside.
    assert 'could not be created' in str(stop.value) and len(create.calls) == 1 and not venv.exists()


def test_a_usable_environment_is_used_as_it_is(tmp_path, monkeypatch):
    venv = tmp_path / '.venv'
    (venv / 'bin').mkdir(parents=True)
    create = FakeVenv()
    monkeypatch.setattr(install, 'VENV', venv)
    monkeypatch.setattr(install, 'run', create)
    monkeypatch.setattr(install, 'usable', lambda python: True)
    assert install.ensure_environment() == install.venv_python(venv)
    assert create.calls == [] and not list(tmp_path.glob('.venv-old-*'))


# --- paths on both systems ----------------------------------------------------------------

def test_environment_and_command_paths_for_windows_and_posix(tmp_path):
    assert install.venv_python(tmp_path, windows=True) == tmp_path / 'Scripts' / 'python.exe'
    assert install.venv_python(tmp_path, windows=False) == tmp_path / 'bin' / 'python'
    assert install.cli_path(windows=True) == '.\\.venv\\Scripts\\hoi4-copilot.exe'
    assert install.cli_path(windows=False) == '.venv/bin/hoi4-copilot'


def test_server_start_command_is_isolated_from_the_assistants_working_folder():
    entry = install.server_entry(Path('python'))
    # -I: no current directory, PYTHONPATH or user site-packages on the import path.
    assert entry['args'][0] == '-I' and entry['args'][-3:] == ['-m', 'hoi4_copilot.cli', 'serve']


def test_claude_desktop_settings_location_per_system(tmp_path):
    name = 'claude_desktop_config.json'
    assert install.claude_desktop_config('Darwin', tmp_path, {}) == tmp_path / 'Library' / 'Application Support' / 'Claude' / name
    assert install.claude_desktop_config('Linux', tmp_path, {}) == tmp_path / '.config' / 'Claude' / name
    assert install.claude_desktop_config('Linux', tmp_path, {'XDG_CONFIG_HOME': str(tmp_path / 'xdg')}) == tmp_path / 'xdg' / 'Claude' / name
    roaming, local = tmp_path / 'AppData' / 'Roaming', tmp_path / 'AppData' / 'Local'
    environ = {'APPDATA': str(roaming), 'LOCALAPPDATA': str(local)}
    assert install.claude_desktop_config('Windows', tmp_path, environ) == roaming / 'Claude' / name
    assert install.claude_desktop_config('Windows', tmp_path, {}) == roaming / 'Claude' / name
    # The Windows app-package build of Claude Desktop reads its own copy of the Roaming folder.
    packaged = local / 'Packages' / 'Claude_abc123' / 'LocalCache' / 'Roaming' / 'Claude'
    packaged.mkdir(parents=True)
    (roaming / 'Claude').mkdir(parents=True)
    assert install.claude_desktop_config('Windows', tmp_path, environ) == packaged / name


# --- connecting an assistant ---------------------------------------------------------------

def test_connecting_keeps_other_servers_and_the_players_own_settings(tmp_path, capsys):
    config = tmp_path / 'claude_desktop_config.json'
    original = {'theme': 'dark', 'mcpServers': {
        'other': {'command': '/other'},
        'hoi4-copilot': {'command': '/old/launcher', 'args': ['serve'], 'timeout': 90,
                         'env': {'HOI4_GAME_DIR': '/games/Hearts of Iron IV', 'EXAMPLE_TOKEN': 'test-secret'}}}}
    config.write_bytes(b'\xef\xbb\xbf' + json.dumps(original).encode('utf-8'))   # a byte-order mark is accepted
    if os.name == 'posix':
        config.chmod(0o640)

    assert install.connect('claude-desktop', Path('/new/python'), assume_yes=True, config=config) is True

    written = json.loads(config.read_text(encoding='utf-8'))
    assert written['theme'] == 'dark' and written['mcpServers']['other'] == {'command': '/other'}
    entry = written['mcpServers']['hoi4-copilot']
    assert entry['command'] == str(Path('/new/python')) and entry['args'] == install.SERVER_ARGS
    assert entry['env'] == original['mcpServers']['hoi4-copilot']['env'] and entry['timeout'] == 90
    backup, = tmp_path.glob('claude_desktop_config.backup-*.json')
    assert json.loads(backup.read_text(encoding='utf-8-sig')) == original
    if os.name == 'posix':
        assert config.stat().st_mode & 0o777 == 0o640
    printed = capsys.readouterr().out
    assert 'env, timeout' in printed and 'test-secret' not in printed   # names of kept settings, never their values
    assert not [path for path in tmp_path.iterdir() if path.name.startswith('.')]   # no temporary file left behind


def test_connecting_twice_changes_nothing(tmp_path):
    config = tmp_path / 'settings.json'
    assert install.connect('other', Path('python'), assume_yes=True, config=config) is True
    first = config.read_bytes()
    assert install.connect('other', Path('python'), assume_yes=True, config=config) is False
    assert config.read_bytes() == first and not list(tmp_path.glob('*.backup-*'))


def test_declining_the_question_writes_nothing(tmp_path, monkeypatch):
    config = tmp_path / 'settings.json'
    monkeypatch.setattr('builtins.input', lambda prompt='': 'n')
    assert install.connect('other', Path('python'), assume_yes=False, config=config) is False
    assert not config.exists()


@pytest.mark.parametrize('content', ['{"mcpServers": {,}}', '[1, 2]', '{"mcpServers": []}'])
def test_unusable_settings_file_is_left_exactly_as_it_was(tmp_path, content):
    config = tmp_path / 'settings.json'
    config.write_text(content, encoding='utf-8')
    with pytest.raises(install.Stop) as stop:
        install.connect('other', Path('python'), assume_yes=True, config=config)
    assert 'Nothing was changed' in str(stop.value)
    assert config.read_text(encoding='utf-8') == content and list(tmp_path.iterdir()) == [config]


def test_settings_folder_of_an_app_that_is_not_installed_is_not_created(tmp_path):
    with pytest.raises(install.Stop):
        install.connect('claude-desktop', Path('python'), assume_yes=True, config=tmp_path / 'Claude' / 'claude_desktop_config.json')
    assert not (tmp_path / 'Claude').exists()


@pytest.mark.parametrize('client, expected', [('claude-code', 'claude mcp add --scope user hoi4-copilot -- %s -I -X utf8 -m hoi4_copilot.cli serve'),
                                               ('codex', 'codex mcp add hoi4-copilot -- %s -I -X utf8 -m hoi4_copilot.cli serve'),
                                               ('other', '"hoi4-copilot": {%s')])
def test_other_assistants_get_the_exact_command_to_paste(client, expected, capsys):
    python = Path('folder with space') / 'python'
    assert install.connect(client, python) is False
    assert expected % ('' if client == 'other' else install.quoted(python)) in capsys.readouterr().out


def test_settings_backups_never_replace_one_another(tmp_path, monkeypatch):
    monkeypatch.setattr(install.time, 'strftime', lambda *arguments: '20261206-120000')   # several writes within one second
    config = tmp_path / 'settings.json'
    config.write_text('{"version": 1}', encoding='utf-8')
    if os.name == 'posix':
        config.chmod(0o600)
    first = install.write_json_config(config, {'version': 2})
    second = install.write_json_config(config, {'version': 3})
    assert (first.name, second.name) == ('settings.backup-20261206-120000.json', 'settings.backup-20261206-120000-2.json')
    assert json.loads(first.read_text(encoding='utf-8')) == {'version': 1}
    assert json.loads(second.read_text(encoding='utf-8')) == {'version': 2}
    # A file that already has the next name is somebody's: it is not written over either.
    taken = tmp_path / 'settings.backup-20261206-120000-3.json'
    taken.write_text('not a backup of this installer', encoding='utf-8')
    third = install.write_json_config(config, {'version': 4})
    assert third.name == 'settings.backup-20261206-120000-4.json' and json.loads(third.read_text(encoding='utf-8')) == {'version': 3}
    assert taken.read_text(encoding='utf-8') == 'not a backup of this installer'
    assert json.loads(config.read_text(encoding='utf-8')) == {'version': 4}
    if os.name == 'posix':   # a backup is as private as the file it copies
        assert {path.stat().st_mode & 0o777 for path in (config, first, second, third)} == {0o600}


def test_a_settings_file_that_cannot_be_written_stays_as_it_was(tmp_path, monkeypatch):
    config = tmp_path / 'settings.json'
    config.write_text('{"mcpServers": {}}', encoding='utf-8')

    def refuse(*arguments, **options):
        raise PermissionError(13, 'Permission denied')
    monkeypatch.setattr(install.tempfile, 'mkstemp', refuse)

    with pytest.raises(install.Stop) as stop:
        install.connect('other', Path('python'), assume_yes=True, config=config)
    assert 'Permission denied' in str(stop.value) and 'unchanged' in str(stop.value)
    assert config.read_text(encoding='utf-8') == '{"mcpServers": {}}'
    assert [path.name for path in tmp_path.iterdir()] == ['settings.json']   # no backup of a file that did not change


def test_text_that_cannot_be_stored_leaves_the_settings_file_and_its_folder_as_they_were(tmp_path):
    config = tmp_path / 'settings.json'
    original = '{"mcpServers": {}, "note": "\\ud800"}'           # half a character: JSON readers accept it, UTF-8 cannot hold it
    config.write_text(original, encoding='utf-8')
    with pytest.raises(install.Stop) as stop:
        install.connect('other', Path('python'), assume_yes=True, config=config)
    assert 'unchanged' in str(stop.value) and config.read_text(encoding='utf-8') == original
    assert [path.name for path in tmp_path.iterdir()] == ['settings.json']


def test_a_settings_file_the_system_will_not_let_go_of_is_reported_before_anything_is_written(tmp_path, monkeypatch):
    config = tmp_path / 'settings.json'
    config.write_text('{"mcpServers": {}}', encoding='utf-8')

    def refused():
        with pytest.raises(install.Stop) as stop:
            install.connect('other', Path('python'), assume_yes=True, config=config)
        assert config.read_text(encoding='utf-8') == '{"mcpServers": {}}'
        assert [path.name for path in tmp_path.iterdir()] == ['settings.json']   # no backup and no temporary file
        return str(stop.value)

    # A real lock where the system has one: the "Locked" box of Finder, the "Read-only" box of Windows.
    lock = unlock = None
    if os.name == 'nt':
        lock, unlock = (lambda path: path.chmod(stat.S_IREAD)), (lambda path: path.chmod(stat.S_IREAD | stat.S_IWRITE))
    elif hasattr(os, 'chflags'):
        lock, unlock = (lambda path: os.chflags(path, stat.UF_IMMUTABLE)), (lambda path: os.chflags(path, 0))
    try:
        if lock:
            lock(config)
    except OSError:
        lock = None   # this file system keeps no such mark
    if lock:
        try:
            message = refused()
        finally:
            for path in tmp_path.iterdir():   # also a copy that a faulty installer left behind, or it could never be deleted
                unlock(path)
        assert 'cannot be changed: it is ' in message and ('locked' in message or 'read-only' in message)
    # On every system: whatever the reason, the installer stops before it creates anything.
    monkeypatch.setattr(install, 'locked', lambda path: ('it is locked', 'Unlock it'))
    assert 'cannot be changed: it is locked.' in refused()


def test_a_settings_file_that_is_a_link_keeps_its_link(tmp_path, capsys):
    (tmp_path / 'app').mkdir()
    (tmp_path / 'dotfiles').mkdir()
    real = tmp_path / 'dotfiles' / 'claude.json'
    real.write_text('{"theme": "dark"}', encoding='utf-8')
    link = tmp_path / 'app' / 'settings.json'
    try:
        link.symlink_to(real)
    except (OSError, NotImplementedError):
        pytest.skip('this account may not create links')

    assert install.connect('other', Path('python'), assume_yes=True, config=link) is True

    assert link.is_symlink() and [path.name for path in (tmp_path / 'app').iterdir()] == ['settings.json']
    written = json.loads(real.read_text(encoding='utf-8'))             # the file behind the link was changed ...
    assert written['theme'] == 'dark' and 'hoi4-copilot' in written['mcpServers']
    backup, = (tmp_path / 'dotfiles').glob('claude.backup-*.json')     # ... and copied next to itself first
    assert backup.read_text(encoding='utf-8') == '{"theme": "dark"}'
    assert 'It is a link to %s' % real.resolve() in capsys.readouterr().out


# --- the player's folders ------------------------------------------------------------------

def test_folder_settings_are_added_without_dropping_the_players_other_settings(tmp_path):
    data = {'mcpServers': {'hoi4-copilot': {'command': 'old', 'env': {'HOI4_TOOLS': 'core', 'HOI4_GAME_DIR': 'old game'}}}}
    merged = install.merged_config(data, install.server_entry(Path('python'), {'HOI4_GAME_DIR': 'new game'}))
    assert merged['mcpServers']['hoi4-copilot']['env'] == {'HOI4_TOOLS': 'core', 'HOI4_GAME_DIR': 'new game'}
    assert 'env' not in install.merged_config({}, install.server_entry(Path('python')))['mcpServers']['hoi4-copilot']


def test_game_folder_is_checked_before_anything_is_written(tmp_path):
    game = tmp_path / 'Hearts of Iron IV'
    (game / 'localisation').mkdir(parents=True)
    options = install.parse(['--game-dir', str(game), '--data-dir', str(tmp_path), '--save-dir', str(tmp_path), '--save-dir', str(game)])
    assert install.folder_environment(options) == {
        'HOI4_GAME_DIR': str(game.resolve()), 'HOI4_DATA_DIR': str(tmp_path.resolve()),
        'HOI4_SAVE_DIRS': os.pathsep.join([str(tmp_path.resolve()), str(game.resolve())])}
    with pytest.raises(install.Stop) as stop:
        install.folder_environment(install.parse(['--game-dir', str(tmp_path)]))
    assert 'Browse local files' in str(stop.value)
    with pytest.raises(install.Stop):
        install.folder_environment(install.parse(['--save-dir', str(tmp_path / 'missing')]))


def test_pasted_and_dragged_folders_are_understood_on_both_systems():
    assert install.pasted_path('"D:\\Steam Library\\Hearts of Iron IV" ', windows=True) == Path('D:\\Steam Library\\Hearts of Iron IV')
    assert install.pasted_path('/Volumes/My\\ Disk/Hearts\\ of\\ Iron\\ IV', windows=False) == Path('/Volumes/My Disk/Hearts of Iron IV')
    assert install.pasted_path("'/Volumes/My Disk/Hearts of Iron IV'", windows=False) == Path('/Volumes/My Disk/Hearts of Iron IV')
    assert install.pasted_path('   ') is None


def test_installer_reports_what_the_server_found(capsys):
    status = {'save_dirs': [{'path': 'saves', 'exists': True}], 'game_files': {'found': False}, 'game_dir': None, 'save_as_binary': 'yes'}
    assert install.report_folders(status) == (True, False)
    printed = capsys.readouterr().out
    assert 'Save folder: found' in printed and 'Game files:  NOT FOUND' in printed and 'cannot read' in printed
    assert install.report_folders({'save_dirs': [], 'game_files': {'found': True}, 'game_dir': 'game', 'save_as_binary': 'no'}) == (False, True)


def test_folders_given_earlier_are_remembered_from_the_assistants_entry(tmp_path):
    config = tmp_path / 'claude_desktop_config.json'
    env = {'HOI4_GAME_DIR': 'D:/Games/Hearts of Iron IV', 'HOI4_TOOLS': 'core'}
    config.write_text(json.dumps({'mcpServers': {'hoi4-copilot': {'command': 'python', 'env': env}}}), encoding='utf-8')
    assert install.remembered_environment(config) == {'HOI4_GAME_DIR': 'D:/Games/Hearts of Iron IV'}
    assert install.remembered_environment(tmp_path / 'missing.json') == {}
    config.write_text('not json', encoding='utf-8')
    assert install.remembered_environment(config) == {}


def test_printed_commands_carry_the_folder_settings(capsys):
    setting = 'HOI4_GAME_DIR=D:\\Games\\Hearts of Iron IV'
    install.connect('claude-code', Path('python'), env={'HOI4_GAME_DIR': 'D:\\Games\\Hearts of Iron IV'})
    install.connect('codex', Path('python'), env={'HOI4_GAME_DIR': 'D:\\Games\\Hearts of Iron IV'})
    printed = capsys.readouterr().out
    assert 'claude mcp add --scope user --env %s hoi4-copilot -- ' % install.quoted(setting) in printed
    assert 'codex mcp add hoi4-copilot --env %s -- ' % install.quoted(setting) in printed


def test_text_in_a_pasted_command_is_quoted_for_the_shell_of_each_system():
    assert install.quoted('D:\\Games\\Hearts of Iron IV', shell='cmd') == '"D:\\Games\\Hearts of Iron IV"'
    # Backslashes right before the closing quote would swallow it: each of them is doubled.
    assert install.quoted('D:\\', shell='cmd') == '"D:\\\\"'
    assert install.quoted('\\\\server\\share\\\\', shell='cmd') == '"\\\\server\\share\\\\\\\\"'
    assert install.quoted('/Volumes/My Disk/HOI4', shell='posix') == "'/Volumes/My Disk/HOI4'"
    assert install.quoted("/Users/you/it's here", shell='posix') == "'/Users/you/it'\\''s here'"


@pytest.mark.skipif(os.name != 'posix', reason='asks a POSIX shell')
@pytest.mark.parametrize('folder', ['/Volumes/My Disk/Hearts of Iron IV', '/tmp/it\'s $HOME `id` "quoted" \\ end',
                                    '/tmp/a;b&c|d*e?f(g)<h>~', '-starts with a dash'])
def test_a_quoted_folder_reaches_the_command_exactly_as_it_is(folder):
    command = 'printf %%s %s' % install.quoted(folder, shell='posix')   # printf prints its argument untouched
    assert subprocess.run(['sh', '-c', command], capture_output=True, text=True).stdout == folder


def test_commands_the_player_types_name_the_folders_in_use():
    windows = {'HOI4_DATA_DIR': 'D:\\One Drive\\Hearts of Iron IV', 'HOI4_SAVE_DIRS': 'D:\\saves;E:\\cloud saves',
               'HOI4_GAME_DIR': 'D:\\Steam\\Hearts of Iron IV'}
    # The folder options go before the command name; the settings command needs the user folder only.
    assert install.cli_command('configure-text-saves --apply', windows, shell='cmd') == (
        '.\\.venv\\Scripts\\hoi4-copilot.exe --data-dir "D:\\One Drive\\Hearts of Iron IV" configure-text-saves --apply')
    assert install.cli_command('doctor', windows, shell='cmd', saves=True) == (
        '.\\.venv\\Scripts\\hoi4-copilot.exe --data-dir "D:\\One Drive\\Hearts of Iron IV" '
        '--save-dir "D:\\saves" --save-dir "E:\\cloud saves" doctor')
    posix = {'HOI4_SAVE_DIRS': '/Volumes/Cloud/saves:/Users/you/more saves'}
    assert install.cli_command('doctor', posix, shell='posix', saves=True) == (
        ".venv/bin/hoi4-copilot --save-dir '/Volumes/Cloud/saves' --save-dir '/Users/you/more saves' doctor")
    assert install.cli_command('configure-text-saves --apply', posix, shell='posix') == '.venv/bin/hoi4-copilot configure-text-saves --apply'
    assert install.cli_command('configure-text-saves --apply', None, shell='posix') == '.venv/bin/hoi4-copilot configure-text-saves --apply'


def test_each_windows_shell_gets_its_own_literal_arguments(monkeypatch, capsys):
    folder = "D:\\My $Campaigns\\O'Brien`s saves\\"
    monkeypatch.setattr(install, 'os', SimpleNamespace(name='nt'))
    install.print_commands(lambda shell: install.cli_command(
        'configure-text-saves --apply', {'HOI4_DATA_DIR': folder}, shell=shell), '       ')
    lines = [line.strip() for line in capsys.readouterr().out.splitlines()]
    executable = r'.\.venv\Scripts\hoi4-copilot.exe'
    assert lines == [
        'PowerShell:',
        executable + " --data-dir 'D:\\My $Campaigns\\O''Brien`s saves' configure-text-saves --apply",
        'Command Prompt:',
        executable + ' --data-dir "D:\\My $Campaigns\\O\'Brien`s saves" configure-text-saves --apply',
    ]
    # Drive roots keep their trailing backslash (no spaces, so Windows PowerShell 5.1 does not quote them).
    assert install.cli_command('doctor', {'HOI4_DATA_DIR': 'D:\\'}, shell='powershell') == executable + " --data-dir 'D:\\' doctor"
    assert install.cli_command('doctor', {'HOI4_DATA_DIR': 'D:\\'}, shell='cmd') == executable + ' --data-dir "D:\\\\" doctor'


@pytest.mark.parametrize('name', ['pwsh', 'powershell'])
def test_powershell_passes_exact_arguments_to_a_native_program(name, tmp_path, monkeypatch, capsys):
    powershell = shutil.which(name)
    if not powershell:
        pytest.skip(f'{name} is unavailable')
    root = "D:\\My $Campaigns\\O'Brien`s campaign\\"
    saves = "D:\\Ali’s saves\\"
    game = "D:\\"
    expected_root = root.rstrip('\\')
    expected_saves = saves.rstrip('\\')
    folders = {'HOI4_DATA_DIR': root, 'HOI4_SAVE_DIRS': saves, 'HOI4_GAME_DIR': game}
    python = "D:\\My $Campaigns\\O'Brien`s Co-Pilot\\.venv\\Scripts\\python.exe"
    with monkeypatch.context() as patch:
        patch.setattr(install, 'os', SimpleNamespace(name='nt'))
        install.print_commands(lambda shell: install.cli_command('doctor', folders, shell=shell, saves=True), '    ')
        install.show_claude_code(python, folders)
        install.show_codex(python, folders)
    lines = [line.strip() for line in capsys.readouterr().out.splitlines()]
    commands = [lines[index + 1] for index, line in enumerate(lines) if line == 'PowerShell:']
    assert lines.count('Command Prompt:') == len(commands) == 3

    # Replace only the executable with a recorder; PowerShell parses and forwards every printed argument.
    recorder = tmp_path / 'record args.py'
    recorder.write_text('import sys, json\nprint(json.dumps(sys.argv[1:]))\n', encoding='utf-8')
    invocation = f"& {install.quoted(sys.executable, 'powershell')} {install.quoted(recorder, 'powershell')}"
    script = '\n'.join(invocation + ' ' + command.split(' ', 1)[1] for command in commands)
    encoded = base64.b64encode(script.encode('utf-16-le')).decode('ascii')  # also accepted by Windows PowerShell 5.1
    result = subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                            capture_output=True, text=True, check=True, timeout=30)
    flags = ['--env', 'HOI4_DATA_DIR=' + expected_root, '--env', 'HOI4_GAME_DIR=' + game, '--env', 'HOI4_SAVE_DIRS=' + expected_saves]
    launch = ['--', python, *install.SERVER_ARGS]
    assert [json.loads(line) for line in result.stdout.splitlines()] == [
        ['--data-dir', expected_root, '--save-dir', expected_saves, 'doctor'],
        ['mcp', 'add', '--scope', 'user', *flags, 'hoi4-copilot', *launch],
        ['mcp', 'add', 'hoi4-copilot', *flags, *launch],
    ]


def finished_installation(monkeypatch, status=None):
    """Replace the slow steps of main(): the environment, the packages and the self-test count as done."""
    asked = {}
    for name in install.FOLDER_OPTIONS:   # the folder variables of whoever runs the tests stay out of it
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(install, 'ensure_environment', lambda: Path('python'))
    monkeypatch.setattr(install, 'install_packages', lambda python, latest=False: 'the tested set from requirements.lock')
    monkeypatch.setattr(install, 'smoke_test', lambda python: {'fixture_player': 'SPR', 'fixture_date': '1940.8.1.1', 'tools': 27, 'version': 'test'})
    monkeypatch.setattr(install, 'build_skill_zips', lambda: [])
    monkeypatch.setattr(install, 'diagnose', lambda python, env: asked.update(env) or status)
    return asked


def test_the_next_step_names_the_user_folder_given_to_the_installer(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "Paradox user folder"
    folder.mkdir()
    status = {'data_dir': str(folder.resolve()), 'save_dirs': [], 'game_files': {'found': True}, 'game_dir': 'game', 'save_as_binary': 'yes'}
    asked = finished_installation(monkeypatch, status)
    assert install.main(['--connect', 'none', '--data-dir', str(folder), '--config', str(tmp_path / 'no settings.json')]) == 0
    printed = capsys.readouterr().out
    assert asked == {'HOI4_DATA_DIR': str(folder.resolve())}
    assert '%s --data-dir %s configure-text-saves --apply' % (install.cli_path(), install.quoted(folder.resolve())) in printed
    assert '%s configure-text-saves' % install.cli_path() not in printed           # never the command without the folder
    assert str(folder.resolve() / 'settings.txt') in printed                         # and the file it will change is named


def test_folders_remembered_from_the_assistants_entry_reach_every_printed_command(tmp_path, monkeypatch, capsys):
    folder = tmp_path / 'user folder'
    config = tmp_path / 'claude_desktop_config.json'
    env = {'HOI4_DATA_DIR': str(folder), 'HOI4_SAVE_DIRS': str(tmp_path / 'cloud saves')}
    config.write_text(json.dumps({'mcpServers': {'hoi4-copilot': {'command': 'python', 'env': env}}}), encoding='utf-8')
    finished_installation(monkeypatch)                                               # the folders could not be checked
    monkeypatch.setattr(install, 'claude_desktop_config', lambda: config)
    assert install.main(['--connect', 'claude-code']) == 0
    printed = capsys.readouterr().out
    assert '%s --data-dir %s configure-text-saves --apply' % (install.cli_path(), install.quoted(folder)) in printed
    assert '%s --data-dir %s --save-dir %s doctor' % (install.cli_path(), install.quoted(folder), install.quoted(tmp_path / 'cloud saves')) in printed
    assert '--env %s --env %s hoi4-copilot -- ' % (install.quoted('HOI4_DATA_DIR=%s' % folder), install.quoted('HOI4_SAVE_DIRS=%s' % (tmp_path / 'cloud saves'))) in printed
    assert json.loads(config.read_text(encoding='utf-8'))['mcpServers']['hoi4-copilot']['env'] == env   # reading it changed nothing


def test_without_folder_options_the_next_step_is_the_plain_command(tmp_path, monkeypatch, capsys):
    status = {'data_dir': str(tmp_path), 'save_dirs': [], 'game_files': {'found': True}, 'game_dir': 'game', 'save_as_binary': 'no'}
    asked = finished_installation(monkeypatch, status)
    assert install.main(['--connect', 'none', '--config', str(tmp_path / 'no settings.json')]) == 0
    printed = capsys.readouterr().out
    assert asked == {}
    assert '       %s configure-text-saves --apply\n' % install.cli_path() in printed and '--data-dir' not in printed
    assert str(tmp_path / 'settings.txt') in printed and 'Note:' not in printed


def test_a_folder_variable_of_the_terminal_is_named_in_the_command_and_to_the_player(tmp_path, monkeypatch, capsys):
    # The check sees the variable. The assistant's entry does not hold it, and another terminal would not have it.
    folder = tmp_path / 'user folder B'
    status = {'data_dir': str(folder), 'save_dirs': [], 'game_files': {'found': True}, 'game_dir': 'game', 'save_as_binary': 'yes'}
    asked = finished_installation(monkeypatch, status)
    monkeypatch.setenv('HOI4_DATA_DIR', str(folder))
    assert install.main(['--connect', 'claude-code', '--config', str(tmp_path / 'no settings.json')]) == 0
    printed = capsys.readouterr().out
    assert '%s --data-dir %s configure-text-saves --apply' % (install.cli_path(), install.quoted(folder)) in printed
    assert '%s configure-text-saves' % install.cli_path() not in printed            # never the command without the folder
    assert str(folder / 'settings.txt') in printed
    assert 'this check used HOI4_DATA_DIR' in printed and 'with --data-dir to store the folder for your assistant' in printed
    assert asked == {} and 'claude mcp add --scope user hoi4-copilot -- ' in printed   # named, but never stored unasked


# --- packages ------------------------------------------------------------------------------

class FakePip:
    """Stands in for pip: answers each call from a list and records what was asked."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, command, **options):
        self.calls.append([str(part) for part in command])
        code, stderr = self.answers.pop(0) if self.answers else (0, '')
        return subprocess.CompletedProcess(command, code, stdout='', stderr=stderr)


def test_tested_package_set_is_installed_with_checksums(monkeypatch):
    pip = FakePip()
    monkeypatch.setattr(install, 'run', pip)
    assert 'requirements.lock' in install.install_packages(Path('python'))
    assert '--require-hashes' in pip.calls[0] and '--only-binary' in pip.calls[0]
    assert '--no-deps' in pip.calls[1] and pip.calls[2][-1] == 'check'


def test_checksum_mismatch_stops_the_installer(monkeypatch):
    pip = FakePip((1, 'ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE.'))
    monkeypatch.setattr(install, 'run', pip)
    with pytest.raises(install.Stop) as stop:
        install.install_packages(Path('python'))
    assert 'checksum' in str(stop.value) and len(pip.calls) == 1   # nothing else was tried


def test_missing_build_for_this_computer_falls_back_to_newest_compatible(monkeypatch):
    pip = FakePip((1, 'ERROR: No matching distribution found for cryptography==51.0.1'))
    monkeypatch.setattr(install, 'run', pip)
    assert 'newest compatible' in install.install_packages(Path('python'))
    assert '--prefer-binary' in pip.calls[1] and '--require-hashes' not in pip.calls[1]


def test_any_other_pip_failure_stops_with_advice(monkeypatch):
    pip = FakePip((1, 'ERROR: Could not install packages due to an OSError: [WinError 5] Access is denied'))
    monkeypatch.setattr(install, 'run', pip)
    with pytest.raises(install.Stop) as stop:
        install.install_packages(Path('python'))
    assert 'quit that app' in str(stop.value) and len(pip.calls) == 1


def test_latest_option_skips_the_lock(monkeypatch):
    pip = FakePip()
    monkeypatch.setattr(install, 'run', pip)
    assert 'newest compatible' in install.install_packages(Path('python'), latest=True)
    assert not any('--require-hashes' in call for call in pip.calls)


def test_lock_covers_windows_and_pins_the_sdk_inside_the_declared_range():
    lock = (ROOT / 'requirements.lock').read_text(encoding='utf-8')
    assert "pywin32==" in lock and "sys_platform == 'win32'" in lock   # the SDK's Windows-only dependency
    assert '--hash=sha256:' in lock and '/tmp/' not in lock and '/Users/' not in lock
    assert release.dependency_problems() == []


# --- skill ZIP -----------------------------------------------------------------------------

def test_skill_zip_holds_the_whole_skill_and_is_repeatable(tmp_path):
    skill = tmp_path / 'skills' / 'advisor'
    (skill / 'references').mkdir(parents=True)
    (skill / 'SKILL.md').write_text('---\nname: advisor\n---\n', encoding='utf-8')
    (skill / 'references' / 'rules.md').write_text('rules\n', encoding='utf-8')
    (skill / '.DS_Store').write_bytes(b'junk')
    archive, = install.build_skill_zips(tmp_path)
    first = archive.read_bytes()
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.namelist() == ['advisor/SKILL.md', 'advisor/references/rules.md']
    install.build_skill_zips(tmp_path)
    assert archive.read_bytes() == first
    # Handed out on its own, the ZIP carries the licence and the version of the server it describes.
    (tmp_path / 'LICENSE').write_text('licence text\n', encoding='utf-8')
    (tmp_path / 'src' / 'hoi4_copilot').mkdir(parents=True)
    (tmp_path / 'src' / 'hoi4_copilot' / '__init__.py').write_text('__version__ = "9.8.7"\n', encoding='utf-8')
    archive, = install.build_skill_zips(tmp_path)
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.namelist() == ['advisor/SKILL.md', 'advisor/references/rules.md', 'advisor/LICENSE', 'advisor/VERSION']
        assert bundle.read('advisor/VERSION') == b'advisor for HOI4 Co-Pilot 9.8.7\n'


def test_shipped_skill_has_the_front_matter_assistants_require():
    for skill in (ROOT / 'skills').glob('*/SKILL.md'):
        text = skill.read_text(encoding='utf-8')
        assert text.startswith('---\n') and '\nname: %s\n' % skill.parent.name in text and '\ndescription: ' in text


# --- the two starters ----------------------------------------------------------------------

def test_windows_starter_is_a_plain_crlf_batch_file():
    data = (ROOT / 'install-windows.bat').read_bytes()
    assert data.isascii() and b'\n' not in data.replace(b'\r\n', b'')
    text = data.decode('ascii')
    assert 'scripts\\install.py' in text
    # A double-click waits for a key at the end; a program that runs the installer must not be kept waiting.
    assert [line for line in text.splitlines() if 'pause' in line.lower().split()] == ['if not defined HOI4_COPILOT_NO_PAUSE pause']
    # No parenthesised blocks: a folder name such as "hoi4-copilot (1)" would end one early.
    assert not any(line.strip().endswith('(') or line.strip() == ')' for line in text.splitlines())


def test_macos_starter_is_an_executable_posix_shell_script():
    path = ROOT / 'install-macos.command'
    data = path.read_bytes()
    assert data.startswith(b'#!/bin/sh\n') and b'\r' not in data and b'scripts/install.py' in data
    if os.name == 'posix':
        assert os.access(path, os.X_OK)
        assert subprocess.run(['sh', '-n', str(path)]).returncode == 0


# --- release checker -----------------------------------------------------------------------

def test_release_check_finds_private_data_and_files_that_break_on_the_other_system(tmp_path, monkeypatch):
    monkeypatch.setattr(release, 'ROOT', tmp_path)
    monkeypatch.setattr(release, 'git', lambda *arguments: None)
    home = '/Users/' + 'realperson' + '/Documents/Paradox Interactive'
    files = {'docs/ok.md': 'Saves are in /Users/you/Documents and C:\\Users\\you\\Documents.\n',
             'docs/home.md': 'My saves are in %s.\n' % home,
             'docs/mail.md': 'Write to someone' + '@' + 'company.dk.\n',
             'start.bat': '@echo off\npause\n',
             'notes.md': 'line one\r\nline two\r\n',
             'saves/campaign.hoi4': 'player="GER"\n',
             'tests/fixtures/campaign.hoi4': 'player="SPR"\n'}
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode('utf-8'))
    problems = release.content_problems(release.tracked_files())
    flagged = sorted({problem.split(':')[0] for problem in problems})
    assert flagged == ['docs/home.md', 'docs/mail.md', 'notes.md', 'saves/campaign.hoi4', 'start.bat']


def test_release_check_requires_a_changelog_section_for_the_version():
    assert release.version_problems('99.0.0') == ['CHANGELOG.md has no section "## [99.0.0]".']
    assert any('1.2.3' in problem for problem in release.version_problems('1.2'))


def test_this_repository_is_ready_to_release():
    # Version, changelog, generated catalog, README table, lock file, line endings, nothing private.
    version, problems = release.check()
    assert problems == [], '\n'.join(problems)


# --- the player ZIP check ------------------------------------------------------------------
# The check itself needs the network and minutes, so CI runs it (scripts/check_player_zip.py).
# These tests cover the parts of it that decide between "passed" and "failed".

def player_zip(folder, members, checksum=None):
    archive = folder / 'HOI4-Copilot-9.9.9.zip'
    with zipfile.ZipFile(archive, 'w') as bundle:
        for name, (data, mode) in members.items():
            info = zipfile.ZipInfo('hoi4-copilot-9.9.9/' + name)
            info.create_system, info.external_attr = 3, mode << 16
            bundle.writestr(info, data)
    digest = checksum or hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name + '.sha256').write_text('%s  %s\n' % (digest, archive.name), encoding='utf-8', newline='\n')
    return archive


def test_player_zip_check_accepts_the_committed_files_and_nothing_else(tmp_path):
    members = {'README.md': (b'text\n', 0o100644), 'install-macos.command': (b'#!/bin/sh\n', 0o100755),
               'install-windows.bat': (b'@echo off\r\npause\r\n', 0o100644)}
    assert check_player_zip.archive_problems(player_zip(tmp_path, members), '9.9.9', list(members)) == []

    damaged = {'README.md': members['README.md'], 'my save.hoi4': (b'player="GER"\n', 0o100644),
               'install-macos.command': (b'#!/bin/sh\r\n', 0o100644), 'install-windows.bat': (b'@echo off\npause\n', 0o100644)}
    problems = check_player_zip.archive_problems(player_zip(tmp_path, damaged, checksum='0' * 64), '9.9.9', list(members) + ['LICENSE'])
    assert len(problems) == 5 and 'checksum' in problems[0]
    assert 'missing: LICENSE; extra: my save.hoi4' in problems[1]
    assert 'Windows line endings' in problems[2] and 'not marked executable' in problems[3] and 'install-windows.bat' in problems[4]


def test_player_zip_check_finds_the_command_the_installer_prints(tmp_path, monkeypatch, capsys):
    folder = tmp_path / 'My $Campaigns'
    folder.mkdir()
    finished_installation(monkeypatch)
    assert install.main(['--connect', 'none', '--data-dir', str(folder), '--config', str(tmp_path / 'no settings.json')]) == 0
    output = capsys.readouterr().out
    shells = [('PowerShell', 'powershell'), ('Command Prompt', 'cmd')] if os.name == 'nt' else [('sh', 'posix')]
    for label, style in shells:
        expected = install.cli_command('configure-text-saves --apply', {'HOI4_DATA_DIR': str(folder.resolve())}, shell=style)
        assert check_player_zip.printed_command(output, label) == expected
        with pytest.raises(check_player_zip.Failed):
            check_player_zip.printed_command('Next steps:\n  no command here\n', label)


def test_player_zip_check_refuses_to_run_a_command_that_does_not_name_the_user_folder(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(check_player_zip, 'run', lambda *args, **kwargs: ran.append(args) or (0, ''))
    line = '  .venv/bin/hoi4-copilot configure-text-saves --apply'
    output = 'PowerShell:\n%s\nCommand Prompt:\n%s' % (line, line) if os.name == 'nt' else line
    with pytest.raises(check_player_zip.Failed, match='does not name the user folder'):
        check_player_zip.check_printed_command(tmp_path, output, tmp_path / 'My $Campaigns')
    assert not ran


def test_player_zip_check_uses_each_windows_shells_own_line(tmp_path, monkeypatch):
    user = tmp_path / 'My $Campaigns'
    user.mkdir()
    ps = ".\\.venv\\Scripts\\hoi4-copilot.exe --data-dir '%s' configure-text-saves --apply" % user
    cmd = '.\\.venv\\Scripts\\hoi4-copilot.exe --data-dir "%s" configure-text-saves --apply' % user
    output = 'PowerShell:\n  other command\nPowerShell:\n  %s\nCommand Prompt:\n  %s\n' % (ps, cmd)
    seen = []
    def execute(command, folder, shell, extra_env):
        if shell:
            assert command == cmd
            seen.append('cmd')
        else:
            assert ps in command[-1].splitlines()
            assert command[-2] == '-Command'
            seen.append(command[0])
        assert extra_env['Campaigns'] == 'Expanded' and Path(extra_env['HOI4_DATA_DIR']).parent == tmp_path
        settings = user / 'settings.txt'
        (user / ('settings.txt.backup-%d' % len(seen))).write_bytes(settings.read_bytes())
        settings.write_bytes(settings.read_bytes().replace(b'=yes', b'=no'))
        return 0, ''
    monkeypatch.setattr(check_player_zip, 'WINDOWS', True)
    monkeypatch.setattr(check_player_zip.shutil, 'which', lambda name: name)
    monkeypatch.setattr(check_player_zip, 'run', execute)
    check_player_zip.check_printed_command(tmp_path, output, user)
    assert seen == ['cmd', 'powershell', 'pwsh']


@pytest.mark.skipif(os.name == 'nt', reason='Exercises the POSIX shell directly')
@pytest.mark.parametrize('expand', [False, True])
def test_player_zip_check_detects_changes_to_expanded_folder(tmp_path, expand):
    import shlex
    user = tmp_path / 'My $Campaigns'
    user.mkdir()
    # Invoke the actual settings command with an explicit interpreter and no installed
    # package dependency. The checker supplies an isolated default and a decoy.
    helper = tmp_path / 'configure.py'
    helper.write_text('import sys\nsys.path.insert(0, %r)\nfrom hoi4_copilot.cli import main\nmain()\n'
                      % str(ROOT / 'src'), encoding='utf-8')
    path = '"%s"' % user if expand else shlex.quote(str(user))
    line = '%s configure.py --data-dir %s configure-text-saves --apply' % (shlex.quote(sys.executable), path)
    if expand:
        with pytest.raises(check_player_zip.Failed, match='changed the expanded folder'):
            check_player_zip.check_printed_command(tmp_path, line, user)
    else:
        check_player_zip.check_printed_command(tmp_path, line, user)


def test_player_zip_check_runs_a_step_without_the_folder_settings_of_whoever_runs_it(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('HOI4_DATA_DIR', str(tmp_path))
    step = 'import os, sys; print(os.environ.get("HOI4_DATA_DIR"), os.environ.get("HOI4_COPILOT_NO_PAUSE")); sys.exit(3)'
    assert check_player_zip.run([sys.executable, '-c', step], tmp_path, show=True) == (3, 'None 1\n')
    assert 'None 1' in capsys.readouterr().out   # shown while it runs, so a log says how far a step came


def test_player_zip_check_ends_a_step_that_hangs_with_everything_it_started(tmp_path, monkeypatch):
    # The step starts a program of its own that keeps the output open, as an installer does. Ending
    # only the step would leave the check waiting for that program.
    monkeypatch.setattr(check_player_zip, 'SLOW', 5)
    left_behind = 'import time; time.sleep(90)'
    step = ('import subprocess, sys, time; print("started", flush=True); '
            'subprocess.Popen([sys.executable, "-c", %r], stdout=sys.stdout); time.sleep(90)' % left_behind)
    began = time.monotonic()
    with pytest.raises(check_player_zip.Failed) as failed:
        check_player_zip.run([sys.executable, '-c', step], tmp_path)
    assert time.monotonic() - began < 60
    assert 'did not finish within 5 seconds' in str(failed.value) and 'started' in str(failed.value)


# --- stdio self-test -----------------------------------------------------------------------

def test_self_test_server_sees_only_the_sample_campaign(tmp_path, monkeypatch):
    monkeypatch.setenv('HOI4_GAME_DIR', '/a/real/game/folder')
    monkeypatch.setenv('HOI4_TOOLS', 'core')
    parameters = smoke_test.server_environment(True, tmp_path)
    assert parameters.env['HOI4_DATA_DIR'] == str(tmp_path) and 'HOI4_TOOLS' not in parameters.env
    game = Path(parameters.env['HOI4_GAME_DIR'])
    assert tmp_path in game.parents and game.is_dir() and not list(game.iterdir())
    assert [path.name for path in Path(parameters.env['HOI4_SAVE_DIRS']).iterdir()] == ['test.hoi4']


def test_self_test_checks_do_not_depend_on_assert_statements():
    with pytest.raises(smoke_test.Failed):
        smoke_test.check(False, 'reported')
    source = (ROOT / 'scripts' / 'smoke_test.py').read_text(encoding='utf-8')
    assert not any(isinstance(node, ast.Assert) for node in ast.walk(ast.parse(source)))   # python -O removes asserts


def test_self_test_reports_the_cause_without_the_wrapping_task_groups():
    nested = ExceptionGroup('outer', [ExceptionGroup('inner', [ConnectionError('Connection closed')]), ValueError('second')])
    assert smoke_test.reasons(nested) == ['ConnectionError: Connection closed', 'ValueError: second']


def test_stdio_self_test_passes_on_the_sample_campaign():
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT / 'src'), os.environ.get('PYTHONPATH')])))
    result = subprocess.run([sys.executable, '-X', 'utf8', str(ROOT / 'scripts' / 'smoke_test.py'), '--synthetic'],
                            capture_output=True, text=True, encoding='utf-8', env=environment, timeout=300)
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout.strip().splitlines()[-1])
    assert summary['success'] and summary['fixture_player'] == 'SPR' and summary['fixture_date'] == '1940.8.1.1'
    assert summary['tools'] >= 27 and summary['resources'] == 2 and summary['prompts'] == 2
