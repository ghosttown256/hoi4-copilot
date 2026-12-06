"""Server status, logs and settings; the service lock; fresh game files; errors on the direct-call path."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from hoi4_copilot import cli, service as service_module
from hoi4_copilot.cli import text_save_settings
from hoi4_copilot.errors import CopilotError
from hoi4_copilot.gamefiles import game_data, state_names
from hoi4_copilot.saves import Config
from hoi4_copilot.service import BUG_HELP, LAYOUT_HELP, Service, show_path

from _builders_service import ADJACENCY_HEADER, failed, game_folder, later, map_files, ok, presenter, save_text, service, write

PLAIN = save_text({'SPR': 'stability=0.35 politics={ political_power=180 ruling_party=fascism } units={ division={ id={ id=1 type=51 } location=100 } }',
                   'POR': 'politics={ political_power=10 ruling_party=democratic } units={}'}, {1: 'SPR', 2: 'POR'})
posix_user = pytest.mark.skipif(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0), reason='needs POSIX permissions and a non-root user')


def link(target, name):
    try:
        os.symlink(target, name)
    except (OSError, NotImplementedError):
        pytest.skip('symbolic links are not available here')


def from_environment(tmp_path, monkeypatch, game_dir):
    data = tmp_path / 'data'
    write(data / 'save games' / 'current.hoi4', PLAIN)
    monkeypatch.setenv('HOI4_DATA_DIR', str(data))
    monkeypatch.delenv('HOI4_SAVE_DIRS', raising=False)
    monkeypatch.setenv('HOI4_GAME_DIR', str(game_dir))
    return Service(Config.from_env())


def binary_setting(tmp_path, body):
    svc = service(tmp_path)
    (svc.config.data_dir / 'settings.txt').write_bytes(body if isinstance(body, bytes) else body.encode('utf-8'))
    return svc.config.data_dir / 'settings.txt', ok(svc, 'hoi4_get_server_status')['data'].get('save_as_binary')


# finding claims2-15
# finding service-05
def test_status_shows_a_rejected_game_folder_and_what_an_accepted_one_holds(tmp_path, monkeypatch):
    missing = tmp_path / 'Hearts of Iron IV typo'
    status = ok(from_environment(tmp_path / 'a', monkeypatch, missing), 'hoi4_get_server_status')['data']
    assert 'game_dir' not in status and status['game_files']['found'] is False
    assert status['game_files']['rejected'] == dict(HOI4_GAME_DIR=show_path(missing), reason='that folder does not exist')
    assert 'Not found' in status['game_files']['note'] and show_path(missing) in status['game_files']['note']
    too_deep = tmp_path / 'game' / 'common'                       # exists, but is one level too deep
    too_deep.mkdir(parents=True)
    status = ok(from_environment(tmp_path / 'b', monkeypatch, too_deep), 'hoi4_get_server_status')['data']
    assert 'no localisation/ folder' in status['game_files']['rejected']['reason']
    partial = tmp_path / 'partial'                                # accepted: it has localisation/, and nothing else
    (partial / 'localisation').mkdir(parents=True)
    svc = from_environment(tmp_path / 'c', monkeypatch, partial)
    files = ok(svc, 'hoi4_get_server_status')['data']['game_files']
    assert files['found'] is True and files['folders'] == dict(common=False, localisation=True, map=False, history=False)
    assert 'common/' in files['note'] and files['definitions_indexed'] == 0
    decisions = ok(svc, 'hoi4_get_available_actions', include='decisions')['data']['decisions']
    assert 'unknown, not zero' in decisions['note']               # not a silent "no decisions"
    monkeypatch.setenv('HOI4_TOOLS', 'hoi4_get_server_status,hoi4_nope')
    assert ok(svc, 'hoi4_get_server_status')['data']['tools']['configured'] == {'HOI4_TOOLS': 'hoi4_get_server_status,hoi4_nope'}


# finding hygiene-10
def test_status_writes_the_home_folder_as_a_tilde(tmp_path, monkeypatch):
    home = tmp_path / 'Users' / 'account.name'                    # stands in for the account's home folder
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('USERPROFILE', str(home))
    data = home / 'Documents' / 'Paradox Interactive' / 'Hearts of Iron IV'
    write(data / 'save games' / 'current.hoi4', PLAIN)
    game = game_folder(home / 'Library' / 'Steam' / 'steamapps' / 'common' / 'Hearts of Iron IV')
    svc = Service(Config(data, (data / 'save games',), game_dir=game))
    wire, text, is_error = presenter(svc).call('hoi4_get_server_status', {})
    assert not is_error and 'account.name' not in text
    assert wire['data']['data_dir'] == '~/Documents/Paradox Interactive/Hearts of Iron IV'
    assert wire['data']['game_dir'] == '~/Library/Steam/steamapps/common/Hearts of Iron IV'
    assert wire['data']['save_dirs'][0]['path'].startswith('~/') and wire['data']['python_executable']
    # The keys stay; a maintainer gets the full paths with debug=true or a direct status() call.
    assert svc.invoke('hoi4_get_server_status', {'debug': True})['data']['game_dir'] == str(game)
    assert svc.status()['data_dir'] == str(data)
    elsewhere = service(tmp_path / 'elsewhere', PLAIN)            # a path outside the home folder is shown as it is
    assert ok(elsewhere, 'hoi4_get_server_status')['data']['data_dir'] == str(elsewhere.config.data_dir)


# finding claims2-14
# finding reading-10
@pytest.mark.parametrize('body,shown', [
    ('save_as_binary="no"\n', 'no'), ('SAVE_AS_BINARY=no\n', 'no'), ('gameplay={ save_as_binary=no }\n', 'no'), ('a=1 save_as_binary=yes b=2\n', 'yes'),
    ('# save_as_binary=yes\nlanguage="l_english"\n', 'not explicitly set'), ('save_as_binary=yes\nsave_as_binary=no\n', 'ambiguous'),
])
def test_status_reads_save_as_binary_as_the_settings_command_does(tmp_path, body, shown):
    path, seen = binary_setting(tmp_path, body)
    assert seen == shown
    if shown in ('yes', 'no'):
        assert text_save_settings(path)['would_change'] is (shown == 'yes')
    elif shown == 'ambiguous':
        with pytest.raises(CopilotError) as refused:
            text_save_settings(path)
        assert refused.value.code == 'AMBIGUOUS_SETTINGS'


# finding security-10
def test_status_is_fast_on_a_settings_file_of_blank_lines(tmp_path):
    start = time.perf_counter()
    _, seen = binary_setting(tmp_path, b'\n' * 64_000)
    assert seen == 'not explicitly set' and time.perf_counter() - start < 1.0


# finding security-13
# finding service-20
def test_links_out_of_the_data_folder_are_not_followed(tmp_path):
    svc = service(tmp_path, PLAIN)
    data = svc.config.data_dir
    outside = write(tmp_path / 'elsewhere' / 'private.txt', 'PRIVATE-LINE-outside-the-data-folder\nsave_as_binary=yes\n')
    write(data / 'logs' / 'system.log', '[12:00:00] ordinary log line\n')
    link(outside, data / 'logs' / 'game.log')
    link(outside, data / 'settings.txt')
    logs = ok(svc, 'hoi4_read_logs')
    assert 'PRIVATE-LINE' not in json.dumps(logs)
    assert logs['data']['game.log']['available'] is False and 'outside the HOI4 data folder' in logs['data']['game.log']['not_read']
    assert logs['data']['system.log']['tail'] == ['[12:00:00] ordinary log line']
    assert logs['data']['error.log'] == {'available': False}
    assert ok(svc, 'hoi4_get_server_status')['data']['save_as_binary'].startswith('not read')
    # A link that stays inside the data folder is the game's own file under another name.
    inside = service(tmp_path / 'inside', PLAIN)
    write(inside.config.data_dir / 'real-settings.txt', 'save_as_binary=no\n')
    link(inside.config.data_dir / 'real-settings.txt', inside.config.data_dir / 'settings.txt')
    assert ok(inside, 'hoi4_get_server_status')['data']['save_as_binary'] == 'no'


# finding service-19
# finding security-06
# finding reading-22
@posix_user
def test_an_unreadable_file_gives_the_reason_without_the_absolute_path(tmp_path):
    svc = service(tmp_path / 'Users' / 'account.name', PLAIN)
    data = svc.config.data_dir
    log = write(data / 'logs' / 'game.log', 'line\n')
    assert ok(svc, 'hoi4_read_logs')['data']['system.log'] == {'available': False}      # a log the game never wrote
    try:
        log.chmod(0)
        one = ok(svc, 'hoi4_read_logs')
        (data / 'logs').chmod(0)
        folder = ok(svc, 'hoi4_read_logs')
    finally:
        (data / 'logs').chmod(0o755)
        log.chmod(0o644)
    assert one['data']['game.log'] == dict(available=False, error='Permission denied (logs/game.log)')
    assert folder['data']['system.log']['error'].startswith('Permission denied')         # not "no log"
    save = data / 'save games' / 'current.hoi4'
    try:
        save.chmod(0)
        error = failed(svc, 'hoi4_get_campaign_briefing')
    finally:
        save.chmod(0o644)
    assert error['code'] == 'SAVE_READ_FAILED' and error['message'] == 'current.hoi4 could not be read: Permission denied.'
    assert 'account.name' not in json.dumps([one, folder, error])


# finding protocol-11
@pytest.mark.parametrize('name', ['hoi4_get_server_status', 'hoi4_list_saves', 'hoi4_read_logs'])
def test_a_diagnostic_tool_answers_while_a_save_is_parsed(tmp_path, name):
    svc = service(tmp_path, PLAIN)
    entered, release = threading.Event(), threading.Event()
    real_load = svc.repository.load

    def slow_load(save_name=None):          # stands in for reading and parsing a large save
        entered.set()
        release.wait(30)
        return real_load(save_name)

    svc.repository.load = slow_load
    worker = threading.Thread(target=svc.invoke, args=('hoi4_get_wars', {}), daemon=True)
    worker.start()
    try:
        assert entered.wait(5)
        box = {}
        probe = threading.Thread(target=lambda: box.update(result=svc.invoke(name)), daemon=True)
        probe.start()
        probe.join(5)
        assert not probe.is_alive() and box['result']['success']
    finally:
        release.set()
        worker.join(10)


# finding ingredients-14
# finding regress2-08
# finding service-12
def test_changed_game_files_reach_the_save_tools_without_a_new_save(tmp_path):
    focus = 'focus_tree = { id = spanish_focus country = { factor = 0 modifier = { add = 10 tag = SPR } } focus = { id = SPA_stamp_out cost = %d x = 3 y = 4 } }\n'
    game = game_folder(tmp_path / 'game', {'STATE_1': 'Castile', 'STATE_2': 'Lisbon', 'SPR': 'Spain', 'POR': 'Portugal'}, {
        'common/national_focus/spain.txt': focus % 10,
        'common/decisions/categories/cats.txt': 'SPR_cat = { }\n',
        'common/decisions/d.txt': 'SPR_cat = { SPR_x = { cost = 40 } }\n'})
    map_files(game, {1: [100], 2: [101]})
    svc = service(tmp_path, PLAIN.replace('stability=0.35', 'focus_tree="spanish_focus" stability=0.35'), game=game)
    cost = lambda: {d['key']: d for c in ok(svc, 'hoi4_get_available_actions')['data']['decisions']['categories'] for d in c['decisions']}['SPR_x']['cost']
    border = lambda: ok(svc, 'hoi4_get_borders', target='POR')['data']['direct_border']
    name = lambda: ok(svc, 'hoi4_get_states', query='1')['data']['states'][0]['name']
    assert (cost(), border(), name()) == (40, 'yes', 'Castile')
    assert svc.intel().game is game_data(game)
    later(write(game / 'common' / 'decisions' / 'd.txt', 'SPR_cat = { SPR_x = { cost = 75 } }\n'))
    later(write(game / 'map' / 'adjacencies.csv', ADJACENCY_HEADER + '100;101;impassable;-1;-1;-1;-1;-1;;wall\n'))
    later(write(game / 'localisation' / 'english' / 'state_names_l_english.yml', 'l_english:\n STATE_1: "New Castile"\n STATE_2: "Lisbon"\n'))
    assert state_names(game)[1] == 'New Castile'                  # the loaders notice the change themselves ...
    assert (cost(), border(), name()) == (75, 'no', 'New Castile')   # ... and so does the running server
    assert svc.intel().game is game_data(game)
    assert svc.repository.loads == 1                              # the save itself was not read again


# finding ingredients-14
def test_a_map_that_was_unreadable_is_read_again_after_it_is_repaired(tmp_path):
    game = map_files(game_folder(tmp_path / 'game', {'SPR': 'Spain', 'POR': 'Portugal'}), {1: [100], 2: [101]})
    originals = {path: path.read_text(encoding='utf-8') for path in (game / 'history' / 'states').glob('*.txt')}
    for path in originals:
        path.write_text('', encoding='utf-8')                     # same file names, no content yet
    svc = service(tmp_path, PLAIN, game=game)
    assert failed(svc, 'hoi4_get_borders')['code'] == 'MAP_UNAVAILABLE'
    for path, text in originals.items():
        path.write_text(text, encoding='utf-8')
    assert ok(svc, 'hoi4_get_borders')


# finding service-09
# finding service-22
def test_a_wrong_argument_on_a_direct_call_is_an_argument_error(tmp_path):
    svc = service(tmp_path, PLAIN)
    for tool, args in (('hoi4_get_states', {'controlled_by': 5}), ('hoi4_get_borders', {'target': 5}), ('hoi4_get_subjects', {'subject': ['POR']})):
        assert failed(svc, tool, **args)['code'] == 'INVALID_ARGUMENTS', tool
    assert failed(svc, 'hoi4_get_production', include=5)['code'] == 'INVALID_INCLUDE'
    unknown = failed(svc, 'hoi4_get_wars', country='POR', bogus=1)
    assert unknown['code'] == 'UNKNOWN_ARGUMENT' and "'country'" in unknown['message'] and 'tag' in unknown['valid']
    # One name where a list is expected is that name, never its letters.
    assert ok(svc, 'hoi4_get_production', include='stockpile')
    assert ok(svc, 'hoi4_get_country_details', fields='politics')['data']['sections'].keys() == {'politics'}
    assert ok(svc, 'hoi4_compare_countries', tags='SPR, POR')['data']['comparison'][1]['tag'] == 'POR'


# finding service-09
def test_a_fault_while_shaping_the_answer_is_an_internal_error(tmp_path, monkeypatch):
    svc = service(tmp_path, PLAIN)
    for fault in (KeyError('returned'), TypeError('not subscriptable'), AttributeError('no attribute'), ValueError('bad'), IndexError('out of range')):
        def broken(data, *args, _fault=fault, **kwargs):
            raise _fault
        monkeypatch.setattr(service_module, 'cut_lists', broken)
        error = failed(svc, 'hoi4_get_wars')
        assert error['code'] == 'INTERNAL_ERROR' and type(fault).__name__ in error['message']
    monkeypatch.undo()
    # A fault while reading the save is still a layout problem, with the kind of fault named.
    monkeypatch.setattr(service_module.Intelligence, 'wars', lambda self, tag='': {}['missing'])
    error = failed(svc, 'hoi4_get_wars')
    assert error['code'] == 'UNRECOGNIZED_LAYOUT' and error['message'].startswith('KeyError')


# finding reading-23
# finding service-22
def test_an_unknown_tool_is_reported_before_any_save_is_read(tmp_path, monkeypatch, capsys):
    svc = service(tmp_path / 'with-save', PLAIN)
    assert failed(svc, 'hoi4_nope')['code'] == 'UNKNOWN_TOOL' and svc.repository.loads == 0
    assert failed(service(tmp_path / 'no-save'), 'nonsense')['code'] == 'UNKNOWN_TOOL'
    data = tmp_path / 'cli'
    (data / 'save games').mkdir(parents=True)
    monkeypatch.setenv('HOI4_GAME_DIR', str(tmp_path / 'no-game'))
    for name in ('HOI4_DATA_DIR', 'HOI4_SAVE_DIRS'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, 'argv', ['hoi4-copilot', '--data-dir', str(data), 'call', 'nonsense'])
    with pytest.raises(SystemExit):
        cli.main()
    assert json.loads(capsys.readouterr().out)['error']['code'] == 'UNKNOWN_TOOL'


# finding tolerance-21
def test_an_error_echoes_at_most_a_short_piece_of_the_callers_text(tmp_path):
    svc = service(tmp_path, PLAIN)
    error = failed(svc, 'hoi4_inspect_country_section', section='A' * 100000)
    assert error['code'] == 'SECTION_NOT_FOUND' and len(json.dumps(error)) < 2000
    assert error['message'].startswith('A' * 60 + '…')
    assert len(json.dumps(failed(svc, 'x' * 100000))) < 400


# finding hygiene-07
def test_fault_messages_say_where_to_report_them():
    assert 'issue tracker' in BUG_HELP and 'issue tracker' in LAYOUT_HELP
    assert 'README' in BUG_HELP
    repository = Path(__file__).resolve().parents[2]
    assert (repository / 'README.md').is_file()
