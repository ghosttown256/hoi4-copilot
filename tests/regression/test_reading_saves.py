"""Finding, choosing and caching save files (saves.py: SaveRepository)."""
import os
import pathlib
from pathlib import Path
import sys
import time

import pytest

import hoi4_copilot.saves as saves
from hoi4_copilot.catalog import BY_NAME
from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config, SaveRepository, human_age
from hoi4_copilot.service import Service

from _builders_reading import SAVE, make_service, save_text, write_save

needs_symlinks = pytest.mark.skipif(os.name == 'nt', reason='creating a symbolic link needs a privilege on Windows')


def call(service, tool, args=None):
    wire, text, is_error = Presenter(service).call(tool, args or {})
    return wire, text, is_error


# finding platforms-11
def test_missing_save_folder_is_named_and_not_answered_with_save_again(tmp_path):
    folder = tmp_path / 'Documents' / 'Paradox Interactive' / 'Hearts of Iron IV' / 'save games'
    missing = Service(Config(folder.parent, (folder,)))
    empty, _ = make_service(tmp_path / 'empty')
    wire, text, is_error = call(missing, 'hoi4_get_campaign_briefing')
    assert is_error and wire['error']['code'] == 'NO_SAVES'
    assert str(folder) in wire['error']['message'] and 'does not exist' in wire['error']['message']
    assert 'HOI4_DATA_DIR' in wire['error']['help'] and 'hoi4_get_server_status' in wire['error']['help']
    assert not wire['error']['help'].startswith('Ask the player to save')      # saving again cannot help here
    # An empty folder that exists keeps the advice that fits it.
    wire_empty, text_empty, _ = call(empty, 'hoi4_get_campaign_briefing')
    assert wire_empty['error']['code'] == 'NO_SAVES' and wire_empty['error']['help'].startswith('Ask the player to save')
    assert text != text_empty


# finding protocol-20
def test_list_saves_without_saves_says_why_and_what_to_do(tmp_path):
    folder = tmp_path / 'typo in path'
    wire, text, is_error = call(Service(Config(tmp_path, (folder,))), 'hoi4_list_saves')
    assert not is_error and wire['data']['total'] == 0
    assert wire['data']['save_dirs'] == [dict(path=str(folder), exists=False, readable=False)]
    assert 'does not exist' in wire['data']['note'] and 'hoi4_get_server_status' in wire['data']['note']
    empty, _ = make_service(tmp_path / 'empty')
    wire_empty, text_empty, _ = call(empty, 'hoi4_list_saves')
    assert wire_empty['data']['save_dirs'][0]['exists'] is True and 'hoi4_get_server_status' in wire_empty['data']['note']
    assert text != text_empty


# finding protocol-20
def test_list_saves_uses_only_the_documented_format_values(tmp_path):
    service, folder = make_service(tmp_path, {'empty.hoi4': b'', 'notes.hoi4': b'this is not a save\n', 'text.hoi4': SAVE, 'binary.hoi4': b'HOI4bin\x01', 'zip.hoi4': b'PK\x03\x04'})
    wire, _, is_error = call(service, 'hoi4_list_saves')
    assert not is_error
    formats = {row['filename']: row['format'] for row in wire['data']['items']}
    assert formats == {'empty.hoi4': 'unreadable', 'notes.hoi4': 'unreadable', 'text.hoi4': 'text', 'binary.hoi4': 'binary', 'zip.hoi4': 'zip'}
    description = BY_NAME['hoi4_list_saves'].description
    assert all(value in description for value in formats.values())
    # Why a file is unreadable is said next to it.
    assert 'not a HOI4 save' in next(row for row in wire['data']['items'] if row['filename'] == 'notes.hoi4')['reason']


# finding platforms-04
@pytest.mark.parametrize('tool, argument', [('hoi4_get_wars', 'save_name'), ('hoi4_compare_saves', 'before_save'), ('hoi4_get_campaign_briefing', 'previous_save')])
def test_path_outside_the_save_folders_is_refused_without_looking_it_up(tmp_path, monkeypatch, tool, argument):
    service, _ = make_service(tmp_path, {'current.hoi4': SAVE})
    outside = str(tmp_path / 'outside-host' / 'share')          # stands for \\host\share on Windows
    touched = []
    for name in ('lstat', 'stat', 'readlink', 'scandir', 'open', 'listdir', 'access'):
        def spy(path, *args, _real=getattr(os, name), _name=name, **kwargs):
            try:
                text = os.fsdecode(path)
            except TypeError:
                text = ''
            if text.startswith(outside):
                touched.append(_name)
            return _real(path, *args, **kwargs)
        monkeypatch.setattr(os, name, spy)
    wire, _, is_error = call(service, tool, {argument: outside + '/x.hoi4'})
    monkeypatch.undo()
    assert is_error and wire['error']['code'] == 'INVALID_SAVE'
    assert touched == [], f'file-system calls on the supplied path: {touched}'


# finding security-05
def test_absolute_name_is_compared_as_text_with_the_listed_saves(tmp_path, monkeypatch):
    service, folder = make_service(tmp_path, {'a.hoi4': SAVE})
    foreign = tmp_path.resolve() / 'elsewhere'
    resolved = []
    real_resolve = Path.resolve

    def resolve(self, *args, **kwargs):
        if str(self).startswith(str(foreign)):
            resolved.append(str(self))
        return real_resolve(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'resolve', resolve)
    refused = service.invoke('hoi4_get_world_overview', {'save_name': str(foreign / 'NoSuchShare' / 'x.hoi4')})
    monkeypatch.undo()
    assert refused['error']['code'] == 'INVALID_SAVE' and resolved == []
    # A NUL byte is a bad name, not a problem with the layout of a save.
    assert service.invoke('hoi4_get_world_overview', {'save_name': '/tmp/\x00x'})['error']['code'] == 'INVALID_SAVE'
    assert service.invoke('hoi4_get_world_overview', {'save_name': 'a\x00.hoi4'})['error']['code'] == 'INVALID_SAVE'
    # The full path of a listed save is accepted, written as the folder is configured or as it resolves.
    for spelling in (folder / 'a.hoi4', (folder / 'a.hoi4').resolve(), folder / 'sub' / '..' / 'a.hoi4'):
        accepted = service.invoke('hoi4_get_world_overview', {'save_name': str(spelling)})
        assert accepted['success'] is True, (spelling, accepted)


# finding reading-15
def test_save_files_are_found_by_extension_in_any_case_and_hidden_files_are_not_saves(tmp_path):
    service, folder = make_service(tmp_path)
    write_save(folder, 'CAMPAIGN.HOI4', SAVE, mtime=time.time() - 60)
    # What macOS writes next to a file on a volume without extended attributes; newer than the save itself.
    write_save(folder, '._CAMPAIGN.HOI4', b'\x00\x05\x16\x07\x00\x02\x00\x00Mac OS X        ' + bytes(60))
    write_save(folder, '.hoi4', b'')
    repo = service.repository
    assert [sid for sid, _, _ in repo.scan()[0]] == ['0:CAMPAIGN.HOI4']
    assert repo.load(None).metadata['player'] == 'SPR'
    assert repo.resolve('campaign')[0] == '0:CAMPAIGN.HOI4'


# finding platforms-19
@needs_symlinks
def test_links_that_leave_the_save_folder_are_not_followed_and_are_reported(tmp_path):
    service, folder = make_service(tmp_path)
    cloud = tmp_path / 'remote' / 'save games'
    cloud.mkdir(parents=True)
    write_save(cloud, 'cloud_campaign.hoi4')
    (folder / 'alias.hoi4').symlink_to(cloud / 'cloud_campaign.hoi4')
    (folder / 'cloud').symlink_to(cloud, target_is_directory=True)
    listing = service.invoke('hoi4_list_saves')
    assert listing['success'] and listing['data']['total'] == 0 and listing['data']['skipped_links'] == 2
    assert 'not followed' in listing['data']['note'] and 'HOI4_SAVE_DIRS' in listing['data']['note']
    error = service.invoke('hoi4_get_campaign_briefing')['error']
    assert error['code'] == 'NO_SAVES' and '2 linked entries' in error['message'] and 'HOI4_SAVE_DIRS' in error['help']
    # With a real save next to them the links are still counted, and asking for one by name says what it is.
    write_save(folder, 'real.hoi4')
    assert service.invoke('hoi4_list_saves')['data']['skipped_links'] == 2
    named = service.invoke('hoi4_get_world_overview', {'save_name': 'alias.hoi4'})['error']
    assert named['code'] == 'SAVE_NOT_FOUND' and 'link' in named['message']


# finding security-21
@needs_symlinks
def test_link_that_stays_inside_the_save_folder_is_a_save(tmp_path):
    service, folder = make_service(tmp_path)
    write_save(folder, 'old.hoi4', save_text(date='1936.1.1.12'), mtime=time.time() - 5000)
    (folder / 'store').mkdir()
    write_save(folder / 'store', 'real.sav', save_text(date='1939.9.1.12'))
    (folder / 'newest_link.hoi4').symlink_to(folder / 'store' / 'real.sav')
    write_save(folder, 'twice.hoi4', save_text(date='1938.1.1.12'), mtime=time.time() - 9000)
    (folder / 'second_name.hoi4').symlink_to(folder / 'twice.hoi4')
    listing = service.invoke('hoi4_list_saves')['data']
    # A link to a file that is listed under its own name is not a second save.
    assert [row['save_id'] for row in listing['items']] == ['0:newest_link.hoi4', '0:old.hoi4', '0:twice.hoi4']
    assert 'skipped_links' not in listing
    wire, _, is_error = call(service, 'hoi4_get_world_overview', {'save_name': 'newest_link.hoi4'})
    assert not is_error and wire['save']['date'] == '1939.9.1.12'


# finding regress2-17
def test_saves_of_every_folder_are_listed_on_a_volume_without_inode_numbers(tmp_path, monkeypatch):
    first, second = tmp_path / 'save games', tmp_path / 'cloud saves'
    for folder, name in ((first, 'one'), (first, 'two'), (second, 'three'), (second, 'four')):
        folder.mkdir(exist_ok=True)
        write_save(folder, name + '.hoi4', save_text(campaign=name))
    service = Service(Config(tmp_path, (first, second, first), stale_seconds=10 ** 9))

    class NoInode:
        def __init__(self, real):
            self._real = real

        def __getattr__(self, name):
            return 0 if name == 'st_ino' else getattr(self._real, name)
    real_stat = pathlib.Path.stat
    monkeypatch.setattr(pathlib.Path, 'stat', lambda self, **kw: NoInode(real_stat(self, **kw)))
    # The folder that is configured twice still counts once.
    assert sorted(sid for sid, _, _ in service.repository.files()) == ['0:one.hoi4', '0:two.hoi4', '1:four.hoi4', '1:three.hoi4']
    assert service.invoke('hoi4_get_world_overview', {'save_name': 'three.hoi4'})['success'] is True


# finding platforms-23
def test_save_with_a_name_that_is_not_unicode_can_be_selected_by_its_listed_id(tmp_path, monkeypatch):
    """Linux hands Python b'Espa\\xf1a 1941.hoi4' as 'Espa\\udcf1a 1941.hoi4'. Other systems cannot create
    such a name, so only the directory listing is imitated; file access goes to a stand-in file."""
    odd, on_disk = 'Espa\udcf1a 1941.hoi4', 'Espana 1941.hoi4'
    service, folder = make_service(tmp_path.resolve())
    write_save(folder, on_disk, save_text(date='1941.6.22.1'), mtime=1_700_000_000)
    write_save(folder, 'autosave.hoi4', save_text(date='1942.1.1.1'), mtime=1_700_090_000)

    class OddPath(type(Path())):
        def _real(self):
            return Path(str(self.with_name(on_disk))) if self.name == odd else Path(str(self))

        def is_file(self, **kw): return self._real().is_file()
        def is_symlink(self): return self._real().is_symlink()
        def stat(self, **kw): return self._real().stat()
        def open(self, *a, **kw): return self._real().open(*a, **kw)
        def resolve(self, strict=False): return Path(str(self)) if self.name == odd else Path(str(self)).resolve()
    real_walk = os.walk

    def walk(root, **kw):
        for where, dirs, names in real_walk(root, **kw):
            yield where, dirs, [odd if n == on_disk else n for n in names]
    monkeypatch.setattr(saves.os, 'walk', walk)
    monkeypatch.setattr(saves, 'Path', OddPath)
    wire, text, is_error = call(service, 'hoi4_list_saves')
    text.encode('utf-8')                                            # what goes over the wire is valid UTF-8
    row = next(r for r in wire['data']['items'] if r['filename'].startswith('Espa'))
    assert row['format'] == 'text' and '?' not in row['save_id']
    answer, _, is_error = call(service, 'hoi4_get_campaign_briefing', {'save_name': row['save_id']})
    assert not is_error and answer['save']['date'] == '1941.6.22.1' and answer['save']['file'] == row['filename']


# finding performance-14
@pytest.mark.parametrize('tool, args', [('hoi4_get_campaign_history', {'limit': 5}), ('hoi4_compare_saves', {'before_save': 'autosave_0.hoi4'})])
def test_one_request_walks_the_save_folders_once(tmp_path, monkeypatch, tool, args):
    service, folder = make_service(tmp_path)
    for i in range(6):
        write_save(folder, f'autosave_{i}.hoi4', save_text(date=f'1940.{i + 1}.1.1', campaign='same-campaign'), mtime=1_800_000_000 + i * 60)
    walks = []
    real_scan = service.repository.scan
    monkeypatch.setattr(service.repository, 'scan', lambda: walks.append(1) or real_scan())
    assert service.invoke(tool, args)['success'] is True
    assert len(walks) == 1
    # The next request looks again, so a new save is noticed at once.
    write_save(folder, 'new.hoi4', save_text(date='1941.1.1.1'), mtime=1_900_000_000)
    assert service.invoke('hoi4_get_world_overview', {})['save']['filename'] == 'new.hoi4'
    assert len(walks) == 2


# finding security-18
def test_save_with_a_time_in_the_future_has_no_age_and_carries_a_warning(tmp_path):
    service, folder = make_service(tmp_path, stale_seconds=600)
    write_save(folder, 'today.hoi4', save_text(date='1942.3.1.1'))
    ahead = time.time() + 400 * 86400
    write_save(folder, 'old_copy.hoi4', save_text(date='1940.8.1.1'), mtime=ahead)
    wire, text, is_error = call(service, 'hoi4_get_world_overview')
    assert not is_error and wire['save']['file'] == 'old_copy.hoi4'      # documented: newest by file time
    assert 'age' not in wire['save']                                    # unknown, not "0 s"
    warning = next(w for w in wire['warnings'] if w['code'] == 'SAVE_TIME_IN_FUTURE')
    assert warning['ahead_seconds'] > 399 * 86400
    row = service.invoke('hoi4_list_saves', {})['data']['items'][0]
    assert row['filename'] == 'old_copy.hoi4' and 'age_seconds' not in row
    assert 'clock' in row['time_note'] and '400 days' in row['time_note']
    # A few seconds ahead is ordinary (coarse file times): still "just saved". An old save is still stale.
    assert saves.file_age(time.time() + 5) == 0 and saves.file_age(time.time() + 3600) is None
    past = time.time() - 3 * 3600
    os.utime(folder / 'old_copy.hoi4', (past, past))
    os.utime(folder / 'today.hoi4', (past - 60, past - 60))
    wire, _, _ = call(service, 'hoi4_get_world_overview')
    assert wire['save']['age'] == '3 h' and 'stale' in wire['save']


# finding reading-20
def test_shown_age_never_jumps_at_a_unit_change():
    assert [human_age(s) for s in (0, 40, 89, 90, 119, 120, 5399, 5400, 5460, 7199, 7200)] == [
        '0 s', '40 s', '89 s', '90 s', '119 s', '2 min', '90 min', '90 min', '91 min', '120 min', '2 h']
    # Halves round the same way everywhere.
    assert [human_age(s) for s in (150, 210, 9000, 12600, 2.5 * 86400, 3.5 * 86400)] == ['3 min', '4 min', '3 h', '4 h', '3 days', '4 days']
    assert human_age(47.9 * 3600) == '48 h' and human_age(48 * 3600) == '2 days'
    assert human_age(None) is None and human_age(-5) == '0 s'
    unit = {'s': 1, 'min': 60, 'h': 3600, 'days': 86400}
    for seconds in range(1, 400_000, 7):
        number, name = human_age(seconds).split(' ')
        assert abs(int(number) * unit[name] - seconds) <= 0.25 * seconds, (seconds, human_age(seconds))


def _two_loaded(tmp_path, extra, cap):
    folder = tmp_path / 'save games'
    folder.mkdir(parents=True)
    for index, name in enumerate(('a.hoi4', 'b.hoi4')):
        write_save(folder, name, save_text(top=f'note="{extra}"\n' + 'x=1\n' * 3000), mtime=1_700_000_000 + index)
    repo = SaveRepository(Config(tmp_path, (folder,), max_save_bytes=cap))
    repo.load('a.hoi4')
    repo.load('b.hoi4')
    return [snapshot.root.text for snapshot in repo._cache.values()], sum(p.stat().st_size for p in folder.iterdir())


# finding reading-08
@pytest.mark.parametrize('extra, width', [('Tokyo', 1), ('T\u014dky\u014d', 2), ('\U0001F600', 4)], ids=['ascii', 'one letter outside Latin-1', 'one emoji'])
def test_snapshot_cache_cap_counts_the_memory_the_text_takes(tmp_path, extra, width):
    cap = 40_000
    texts, on_disk = _two_loaded(tmp_path, extra, cap)
    assert on_disk < cap                                         # by file size both saves fit
    held = sum(sys.getsizeof(text) for text in texts)
    if width == 1:
        assert len(texts) == 2 and held <= cap
    else:
        # Python stores the whole text 2 or 4 bytes wide; two of them no longer fit, so only
        # the newest stays. (One snapshot always stays: it is the one being answered from.)
        assert len(texts) == 1 and sys.getsizeof(texts[0]) > width * len(texts[0])


# finding performance-07
def test_wide_text_is_measured_at_its_real_width_by_the_cache(tmp_path):
    cap = 1_000_000
    texts, on_disk = _two_loaded(tmp_path, 'Pi\u0142sudski', cap)
    assert len(texts) == 2                                       # 2 x 2 bytes per character still fits here
    assert sum(sys.getsizeof(text) for text in texts) <= cap
    assert sum(sys.getsizeof(text) for text in texts) > 1.9 * on_disk    # the known cost of one wide character


# finding reading-17
def test_fixed_limits_are_not_called_configured(tmp_path):
    service, folder = make_service(tmp_path, {'big.hoi4': SAVE}, max_save_bytes=20, stale_seconds=600)
    too_large = service.invoke('hoi4_get_world_overview', {})['error']
    assert too_large['code'] == 'SAVE_TOO_LARGE' and 'configured' not in too_large['message'] and 'fixed' in too_large['message']
    service, folder = make_service(tmp_path / 'stale', stale_seconds=600)
    write_save(folder, 'old.hoi4', SAVE, mtime=time.time() - 7200)
    stale = next(w for w in service.invoke('hoi4_get_world_overview', {'debug': True})['warnings'] if w['code'] == 'STALE_SAVE')
    assert 'configured' not in stale['message'] and '10 minutes' in stale['message']


# finding security-15
def test_unreadable_folder_advice_asks_for_the_narrow_permission_only(tmp_path):
    repo = SaveRepository(Config(tmp_path, (tmp_path / 'save games',)))
    error = repo._unreadable([(str(tmp_path / 'save games'), 'Operation not permitted')])
    assert error.code == 'SAVE_DIR_UNREADABLE' and 'Files and Folders' in error.help
    assert 'Full Disk Access' not in error.help


# finding reading-25
def test_save_that_is_not_utf8_names_the_first_bad_byte(tmp_path):
    service, _ = make_service(tmp_path, {'latin.hoi4': SAVE.encode('utf-8').replace(b'fascism', b'fa\xe7ism')})
    error = service.invoke('hoi4_get_world_overview', {})['error']
    # Strict reading is kept (the documented format is UTF-8); the message now says where it stopped.
    assert error['code'] == 'SAVE_ENCODING' and f"offset {SAVE.encode('utf-8').index(b'fascism') + 2}" in error['message']
