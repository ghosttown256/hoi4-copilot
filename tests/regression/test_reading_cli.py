"""The command line (cli.py): what it prints, which folders it takes, and the one command that writes."""
import json
import os
from pathlib import Path
import stat
import sys

import pytest

from hoi4_copilot import cli
from hoi4_copilot.errors import CopilotError

from _builders_reading import SAVE, child_env, make_service, run_cli, save_text, write_save

SETTINGS = 'language=l_english\nsave_as_binary=yes\n'


def legacy_stdout(encoding):
    """A piped stdout as Windows gives it before Python 3.15: the ANSI code page, not UTF-8."""
    return child_env(PYTHONIOENCODING=encoding)


def parsed(raw):
    for codec in ('utf-8', 'cp1252'):
        try:
            return json.loads(raw.decode(codec))
        except (UnicodeDecodeError, ValueError):
            continue
    raise AssertionError(f'not JSON: {raw[:300]!r}')


# finding floors-02
def test_error_with_a_path_outside_the_code_page_is_still_structured(tmp_path):
    data = tmp_path / 'Игра'                                     # a folder name cp1252 cannot write; no settings.txt inside
    data.mkdir()
    done = run_cli(['--data-dir', data, 'configure-text-saves'], legacy_stdout('cp1252'), text=False)
    assert b'Traceback' not in done.stderr
    assert done.returncode == 1 and parsed(done.stdout)['error']['code'] == 'SETTINGS_NOT_FOUND'


# finding platforms-07
def test_tool_result_with_characters_outside_the_code_page_is_printed(tmp_path):
    resources = 'resources={ produced={ steel=10 } to_use={ { steel=-4 } } }'
    _, folder = make_service(tmp_path, {'current.hoi4': save_text(country=resources)})
    args = ['--data-dir', folder.parent, 'call', 'hoi4_get_resources']
    control = run_cli(args, legacy_stdout('utf-8'), text=False)
    assert control.returncode == 0 and '−' in control.stdout.decode('utf-8')    # the minus sign cp1252 lacks
    done = run_cli(args, legacy_stdout('cp1252'), text=False)
    assert done.returncode == 0 and parsed(done.stdout)['success'] is True
    assert parsed(done.stdout)['data'] == parsed(control.stdout)['data']      # the same answer, whatever the stream can print


# finding reading-04
def test_save_name_outside_the_code_page_is_listed(tmp_path):
    _, folder = make_service(tmp_path, {'Tōkyō 1940.hoi4': SAVE})
    done = run_cli(['--data-dir', folder.parent, 'call', 'hoi4_list_saves'], legacy_stdout('cp1252'), text=False)
    result = parsed(done.stdout)
    assert done.returncode == 0 and result['success'] is True
    assert result['data']['items'][0]['filename'] == 'Tōkyō 1940.hoi4'


# finding reading-09
@pytest.mark.parametrize('args, variable', [(['--data-dir', '~{user}/x', 'doctor'], None), (['--save-dir', '~{user}/x', 'doctor'], None),
                                            (['doctor'], 'HOI4_DATA_DIR'), (['doctor'], 'HOI4_SAVE_DIRS'), (['doctor'], 'HOI4_GAME_DIR')],
                         ids=['--data-dir', '--save-dir', 'HOI4_DATA_DIR', 'HOI4_SAVE_DIRS', 'HOI4_GAME_DIR'])
def test_folder_of_an_unknown_user_is_a_structured_error(tmp_path, args, variable):
    if os.name == 'nt':
        pytest.skip('Windows expands "~name" for any name')
    user = 'hoi4-no-such-user-for-test'
    env = child_env(home=tmp_path, HOI4_DATA_DIR=tmp_path)
    if variable:
        env[variable] = f'~{user}/x'
    done = run_cli([a.format(user=user) for a in args], env)
    assert 'Traceback' not in done.stderr, done.stderr[-400:]
    error = json.loads(done.stdout)['error']
    assert done.returncode == 1 and error['code'] == 'INVALID_PATH'
    assert (variable or args[0]) in error['message'] and user in error['message']
    # The server start reports the same on stderr, where an MCP client shows it.
    if variable:
        served = run_cli(['serve'], env)
        assert served.returncode == 1 and 'Traceback' not in served.stderr
        assert json.loads(served.stderr)['error']['code'] == 'INVALID_PATH'


# finding reading-14
def test_empty_folder_option_means_not_given(tmp_path):
    home, cwd = tmp_path / 'home', tmp_path / 'somewhere'
    (cwd / 'deep').mkdir(parents=True)
    write_save(cwd / 'deep', 'private.hoi4')
    home.mkdir()
    env = child_env(home=home)
    for option in ('--data-dir', '--save-dir'):
        for value in ('', '   '):
            status = json.loads(run_cli([option, value, 'doctor'], env, cwd).stdout)
            assert status['success'] is True
            assert str(cwd.resolve()) not in json.dumps(status['data']['save_dirs']) and status['data']['data_dir'] != str(cwd.resolve())
            listing = json.loads(run_cli([option, value, 'call', 'hoi4_list_saves'], env, cwd).stdout)
            assert listing['success'] is True and listing['data']['total'] == 0, f'{option} {value!r} walked the working directory'
    given = json.loads(run_cli(['--save-dir', '', '--save-dir', cwd / 'deep', 'call', 'hoi4_list_saves'], env, cwd).stdout)
    assert [row['filename'] for row in given['data']['items']] == ['private.hoi4']


def settings_folder(tmp_path):
    folder = tmp_path / 'Hearts of Iron IV'
    folder.mkdir()
    settings = folder / 'settings.txt'
    settings.write_text(SETTINGS, encoding='utf-8')
    return folder, settings


def left_over(folder):
    return sorted(p.name for p in folder.iterdir() if p.name != 'settings.txt')


# finding reading-24
def test_refused_settings_replace_leaves_no_backup_and_says_nothing_changed(tmp_path, monkeypatch):
    folder, settings = settings_folder(tmp_path)

    def refuse(src, dst, **kwargs):
        raise PermissionError(13, 'Access is denied', str(dst))    # e.g. the file is held open by another program
    monkeypatch.setattr(cli.os, 'replace', refuse)
    for _ in range(2):
        with pytest.raises(CopilotError) as caught:
            cli.text_save_settings(settings, apply=True)
        assert caught.value.code == 'SETTINGS_NOT_WRITABLE' and 'Nothing was changed' in caught.value.message
        assert 'Access is denied' in caught.value.message and 'settings.txt' in caught.value.help
    monkeypatch.undo()
    assert settings.read_text(encoding='utf-8') == SETTINGS and left_over(folder) == []
    # Control: with nothing in the way the same call changes the file and keeps one backup of the old text.
    result = cli.text_save_settings(settings, apply=True)
    assert result['changed'] is True and settings.read_text(encoding='utf-8') == SETTINGS.replace('=yes', '=no')
    assert left_over(folder) == [Path(result['backup']).name] and Path(result['backup']).read_text(encoding='utf-8') == SETTINGS


# finding platforms-16
def test_read_only_settings_under_windows_rules_leave_the_folder_as_it_was(tmp_path, monkeypatch):
    """Two Windows rules, imitated: a read-only file is neither replaced nor deleted."""
    folder, settings = settings_folder(tmp_path)
    settings.chmod(0o444)
    real_replace, real_unlink = os.replace, Path.unlink

    def replace(src, dst, **kwargs):
        if not os.stat(dst).st_mode & stat.S_IWUSR:
            raise PermissionError(13, 'Access is denied', str(src), 5, str(dst))
        return real_replace(src, dst, **kwargs)

    def unlink(self, *args, **kwargs):
        if not self.stat().st_mode & stat.S_IWUSR:
            raise PermissionError(13, 'Access is denied', str(self))
        return real_unlink(self, *args, **kwargs)
    monkeypatch.setattr(os, 'replace', replace)
    monkeypatch.setattr(Path, 'unlink', unlink)
    with pytest.raises(CopilotError) as caught:
        cli.text_save_settings(settings, apply=True)
    monkeypatch.undo()
    settings.chmod(0o644)
    assert caught.value.code == 'SETTINGS_NOT_WRITABLE'
    assert settings.read_text(encoding='utf-8') == SETTINGS and left_over(folder) == []


# finding platforms-16
@pytest.mark.skipif(sys.platform != 'darwin' or not hasattr(os, 'chflags'), reason='needs the macOS "Locked" file flag')
def test_locked_settings_are_refused_before_anything_is_written(tmp_path):
    folder, settings = settings_folder(tmp_path)
    os.chflags(settings, stat.UF_IMMUTABLE)                       # Finder > Get Info > Locked
    try:
        with pytest.raises(CopilotError) as caught:
            cli.text_save_settings(settings, apply=True)
        assert cli.text_save_settings(settings, apply=False)['would_change'] is True     # the preview still works
    finally:
        os.chflags(settings, 0)
    assert caught.value.code == 'SETTINGS_NOT_WRITABLE' and 'locked' in caught.value.message
    assert settings.read_text(encoding='utf-8') == SETTINGS and left_over(folder) == []


# finding hygiene-19
def test_command_line_folders_win_over_the_environment_and_keep_the_game_folder(tmp_path):
    from_env, from_cli, game = tmp_path / 'env-data', tmp_path / 'cli-data', tmp_path / 'game'
    for folder in (from_env / 'save games', from_cli / 'save games', game / 'localisation'):
        folder.mkdir(parents=True)
    env = child_env(home=tmp_path, HOI4_DATA_DIR=from_env, HOI4_SAVE_DIRS=from_env / 'save games', HOI4_GAME_DIR=game)
    status = json.loads(run_cli(['--data-dir', from_cli, 'doctor'], env).stdout)['data']
    assert status['data_dir'] == str(from_cli.resolve())
    assert [row['path'] for row in status['save_dirs']] == [str((from_cli / 'save games').resolve())]
    assert status['game_dir'] == str(game.resolve())              # the one setting that still comes from the environment
    status = json.loads(run_cli(['doctor'], env).stdout)['data']
    assert status['data_dir'] == str(from_env.resolve())
