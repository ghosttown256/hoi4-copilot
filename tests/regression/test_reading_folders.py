"""Where the server looks for the game's user data and for the game itself (saves.py: Config.from_env).

Windows and Linux cannot be run where these tests were written. Their folder layouts are
simulated: the platform name, the home folder and the answer of Windows about its Documents
folder are replaced, and every path lives under tmp_path.
"""
import json
import os
from pathlib import Path

import pytest

from hoi4_copilot import saves
from hoi4_copilot.errors import CopilotError
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service, show_path

from _builders_reading import SAVE, STEAM_GAME, WINDOWS_GUESS, child_env, game_folder, run_python, write_save

USER_DATA = ('Paradox Interactive', 'Hearts of Iron IV')
posix_only = pytest.mark.skipif(os.name == 'nt', reason='a drive path is absolute on Windows')


@pytest.fixture
def clean_env(monkeypatch):
    for name in ('HOI4_DATA_DIR', 'HOI4_SAVE_DIRS', 'HOI4_GAME_DIR'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(saves, 'GAME_DIR_CANDIDATES', ())      # no installed game, whatever the machine holds
    return monkeypatch


def pretend(monkeypatch, platform, home, documents=None):
    """Make saves.py see another system: its name, its home folder and, for Windows, its Documents folder."""
    monkeypatch.setattr(saves.sys, 'platform', platform)
    monkeypatch.setattr(saves, '_home', lambda: home)
    monkeypatch.setattr(saves, '_windows_documents', lambda: documents)


# finding platforms-02
def test_windows_default_follows_a_moved_documents_folder(tmp_path, clean_env):
    home = tmp_path / 'home'
    moved = home / 'OneDrive' / 'Documents'                      # where OneDrive backup puts Documents
    (moved.joinpath(*USER_DATA) / 'save games').mkdir(parents=True)
    write_save(moved.joinpath(*USER_DATA) / 'save games', 'current.hoi4')
    (home / 'Documents').joinpath(*USER_DATA, 'save games').mkdir(parents=True)   # an old tree left behind
    pretend(clean_env, 'win32', home, documents=moved)
    config = Config.from_env()
    assert config.data_dir == moved.joinpath(*USER_DATA).resolve()
    assert config.save_dirs == (config.data_dir / 'save games',)
    assert Service(config).invoke('hoi4_list_saves')['data']['items'][0]['filename'] == 'current.hoi4'


# finding reading-01
def test_windows_default_without_an_answer_from_windows_tries_the_known_places(tmp_path, clean_env):
    home = tmp_path / 'home'
    pretend(clean_env, 'win32', home, documents=None)
    classic = (home / 'Documents').joinpath(*USER_DATA)
    onedrive = (tmp_path / 'drive' / 'Documents').joinpath(*USER_DATA)
    clean_env.setenv('OneDrive', str(tmp_path / 'drive'))
    assert saves.data_dir_candidates() == [classic, onedrive, (home / 'OneDrive' / 'Documents').joinpath(*USER_DATA)]
    assert Config.from_env().data_dir == classic.resolve()       # nothing exists: the classic place is named
    onedrive.mkdir(parents=True)
    assert Config.from_env().data_dir == onedrive.resolve()      # the one that exists is used


# finding platforms-05
def test_linux_default_finds_steam_from_flatpak_and_snap(tmp_path, clean_env):
    home = tmp_path / 'home'
    pretend(clean_env, 'linux', home)
    native = home.joinpath('.local', 'share', *USER_DATA)
    flatpak = home.joinpath('.var', 'app', 'com.valvesoftware.Steam', '.local', 'share')
    snap = home.joinpath('snap', 'steam', 'common', '.local', 'share')
    assert Config.from_env().data_dir == native.resolve()        # nothing exists: the native layout is named
    snap.joinpath(*USER_DATA).mkdir(parents=True)
    assert Config.from_env().data_dir == snap.joinpath(*USER_DATA).resolve()
    flatpak.joinpath(*USER_DATA).mkdir(parents=True)
    assert Config.from_env().data_dir == flatpak.joinpath(*USER_DATA).resolve()
    native.mkdir(parents=True)
    assert Config.from_env().data_dir == native.resolve()
    games = saves.game_dir_candidates()
    assert flatpak.joinpath('Steam', *STEAM_GAME) in games and snap.joinpath('Steam', *STEAM_GAME) in games
    assert games[0] == home.joinpath('.local', 'share', 'Steam', *STEAM_GAME)


# finding platforms-21
def test_explicit_folders_start_the_server_without_a_home_folder(tmp_path, clean_env):
    data, game = tmp_path / 'data', game_folder(tmp_path / 'game')
    (data / 'save games').mkdir(parents=True)
    pretend(clean_env, 'linux', None)                            # e.g. a container user without an account entry
    assert saves.game_dir_candidates(platform='linux') == () and saves.data_dir_candidates(platform='linux') == []
    with pytest.raises(CopilotError) as caught:                  # no default can be named: a clear error, not a traceback
        Config.from_env()
    assert caught.value.code == 'NO_HOME_FOLDER' and 'HOI4_DATA_DIR' in caught.value.help
    clean_env.setenv('HOI4_DATA_DIR', str(data))
    clean_env.setenv('HOI4_SAVE_DIRS', str(data / 'save games'))
    clean_env.setenv('HOI4_GAME_DIR', str(game))
    config = Config.from_env()
    assert (config.data_dir, config.save_dirs, config.game_dir) == (data.resolve(), ((data / 'save games').resolve(),), game.resolve())


# finding platforms-21
@pytest.mark.skipif(os.name == 'nt', reason='imitates a POSIX user without an account entry')
def test_import_does_not_need_a_home_folder(tmp_path):
    data, game = tmp_path / 'data', game_folder(tmp_path / 'game')
    (data / 'save games').mkdir(parents=True)
    env = {k: v for k, v in child_env(HOI4_DATA_DIR=data, HOI4_GAME_DIR=game).items() if k not in ('HOME', 'USERPROFILE', 'HOMEDRIVE', 'HOMEPATH')}
    code = ('import pwd\n'
            'def unknown(uid):\n    raise KeyError(uid)\n'
            'pwd.getpwuid = unknown\n'
            'from hoi4_copilot.saves import Config\n'
            'config = Config.from_env()\n'
            'print(config.data_dir); print(config.game_dir)\n')
    done = run_python(code, env, tmp_path)
    assert done.returncode == 0, done.stderr[-600:]
    assert done.stdout.split('\n')[:2] == [str(data.resolve()), str(game.resolve())]


# finding security-03
@posix_only
def test_a_folder_in_the_working_directory_never_becomes_the_game(tmp_path, clean_env):
    project = tmp_path / 'project'
    game_folder(project / WINDOWS_GUESS, state_name='PLANTED NAME')
    data = tmp_path / 'data'
    (data / 'save games').mkdir(parents=True)
    write_save(data / 'save games', 'a.hoi4', SAVE)
    clean_env.setenv('HOI4_DATA_DIR', str(data))
    clean_env.chdir(project)
    # Even if a path without a root is listed again some day, it is not looked up.
    clean_env.setattr(saves, 'GAME_DIR_CANDIDATES', (Path(WINDOWS_GUESS),))
    config = Config.from_env()
    assert config.game_dir is None
    service = Service(config)
    assert service.invoke('hoi4_get_server_status')['data']['game_files']['found'] is False
    assert 'PLANTED NAME' not in json.dumps(service.invoke('hoi4_get_states', {'query': '1'}))


# finding platforms-03
def test_default_game_folders_are_absolute_paths_of_the_platform(tmp_path):
    home = tmp_path / 'home'
    assert all(path.is_absolute() for path in saves.GAME_DIR_CANDIDATES)
    for platform in ('linux', 'darwin', 'win32'):
        games = saves.game_dir_candidates(platform, home, {'ProgramFiles(x86)': 'C:\\Program Files (x86)', 'ProgramFiles': 'C:\\Program Files'})
        assert all(path.is_absolute() for path in games), (platform, games)
        assert all(path.is_absolute() for path in saves.data_dir_candidates(platform, home, {})), platform
        if os.name != 'nt':
            # A Windows drive path has no root here, so no list may hold one.
            assert not [path for path in games if str(path)[1:2] == ':'], (platform, games)
    assert saves.game_dir_candidates('linux', home, {})[0] == home.joinpath('.local', 'share', 'Steam', *STEAM_GAME)
    assert Path('/Applications/hoi4.app/Contents/Game') not in saves.game_dir_candidates('linux', home, {})


# finding regress3-12
@posix_only
def test_linux_installation_under_the_home_folder_is_found_from_any_working_directory(tmp_path):
    home = tmp_path / 'home'
    real = game_folder(home.joinpath('.local', 'share', 'Steam', *STEAM_GAME))
    project = tmp_path / 'project'
    game_folder(project / WINDOWS_GUESS)
    code = ('import sys\n'
            'sys.platform = "linux"\n'                            # the Linux folder list, also when this runs on macOS
            'from hoi4_copilot.saves import Config\n'
            'print(Config.from_env().game_dir)\n')
    done = run_python(code, child_env(home=home), project)
    assert done.returncode == 0, done.stderr[-600:]
    assert done.stdout.strip() == str(real.resolve())
    empty_home = tmp_path / 'empty-home'
    empty_home.mkdir()
    done = run_python(code, child_env(home=empty_home), project)
    assert done.stdout.strip() == 'None', done.stdout + done.stderr[-600:]


# finding reading-07
def test_relative_game_dir_setting_becomes_an_absolute_path(tmp_path, clean_env):
    game_folder(tmp_path / 'cwd' / 'game')
    clean_env.chdir(tmp_path / 'cwd')
    clean_env.setenv('HOI4_GAME_DIR', 'game')
    clean_env.setenv('HOI4_DATA_DIR', 'data')
    config = Config.from_env()
    assert config.data_dir == (tmp_path / 'cwd' / 'data').resolve()
    assert config.game_dir == (tmp_path / 'cwd' / 'game').resolve()


# finding platforms-10
def test_status_says_why_the_configured_game_folder_was_not_accepted(tmp_path, clean_env):
    common = tmp_path / 'Steam' / 'steamapps' / 'common'       # one level too high
    game_folder(common / 'Hearts of Iron IV')
    data = tmp_path / 'data'
    (data / 'save games').mkdir(parents=True)
    clean_env.setenv('HOI4_DATA_DIR', str(data))
    unset = Service(Config.from_env()).invoke('hoi4_get_server_status')['data']['game_files']
    clean_env.setenv('HOI4_GAME_DIR', str(common))
    config = Config.from_env()
    assert config.game_dir is None and config.game_dir_setting == common.resolve()
    rejected = Service(config).invoke('hoi4_get_server_status')['data']['game_files']
    assert rejected['found'] is False and rejected['note'] != unset['note']
    assert show_path(common.resolve()) in rejected['note'] and 'localisation' in rejected['note']
    # The folder one level down is the game: the note names it.
    assert show_path(common.resolve() / 'Hearts of Iron IV') in rejected['note']


# finding security-17
def test_rejected_game_folder_is_not_replaced_by_a_default_one(tmp_path, clean_env):
    installed = game_folder(tmp_path / 'installed')
    clean_env.setattr(saves, 'GAME_DIR_CANDIDATES', (installed,))
    data = tmp_path / 'data'
    (data / 'save games').mkdir(parents=True)
    clean_env.setenv('HOI4_DATA_DIR', str(data))
    assert Config.from_env().game_dir == installed.resolve()     # not set: the default is used
    clean_env.setenv('HOI4_GAME_DIR', str(tmp_path / 'no such folder'))
    config = Config.from_env()
    assert config.game_dir is None                               # set but wrong: reported, never substituted
    note = Service(config).invoke('hoi4_get_server_status')['data']['game_files']['note']
    assert 'no such folder' in note and 'does not exist' in note
    clean_env.setenv('HOI4_GAME_DIR', str(installed))
    accepted = Config.from_env()
    assert accepted.game_dir == installed.resolve() and accepted.game_dir_problem() is None
