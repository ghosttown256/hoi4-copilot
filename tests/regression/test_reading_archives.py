"""ZIP saves (saves.py: SaveRepository._decode): limits, damage and what the error tells the model."""
import struct
import tracemalloc
import zipfile

import pytest

from hoi4_copilot.errors import CopilotError
from hoi4_copilot.present import GENERIC_HELP, Presenter
from hoi4_copilot.saves import Config, SaveRepository

from _builders_reading import SAVE, SRC, child_env, make_service, run_python, write_save, zip_bytes

BODY = SAVE.encode('utf-8')


def directory_only(members, stated=None, zip64=False):
    """A ZIP that is nothing but a central directory of empty members and an end record.
    `stated` is the member count the end record claims; zip64 adds the second pair of end records."""
    records = b''.join(struct.pack('<4s4B4HL2L5H2L', b'PK\x01\x02', 20, 3, 20, 0, 0, 0, 0, 0x21, 0, 0, 0, 7, 0, 0, 0, 0, 0, 0) + b'%07d' % i
                       for i in range(members))
    head = b'PK\x03\x04'
    count = min(members if stated is None else stated, 0xFFFF)
    tail = b''
    if zip64:
        at = len(head) + len(records)
        tail = struct.pack('<4sQ2H2L4Q', b'PK\x06\x06', 44, 45, 45, 0, 0, members, members, len(records), len(head))
        tail += struct.pack('<4sLQL', b'PK\x06\x07', 0, at, 1)
    return head + records + tail + struct.pack('<4s4H2LH', b'PK\x05\x06', 0, 0, count, count, len(records) if not zip64 else 0, len(head), 0)


def refused(raw, tmp_path):
    with pytest.raises(CopilotError) as caught:
        SaveRepository(Config(tmp_path, (tmp_path,)))._decode(raw, 'autosave.hoi4')
    return caught.value


def newest_is(tmp_path, raw):
    """A service whose newest save is `raw`, with an older readable text save next to it."""
    service, folder = make_service(tmp_path)
    write_save(folder, 'older_text.hoi4', SAVE, mtime=1_700_000_000)
    write_save(folder, 'autosave.hoi4', raw)
    return service


def test_control_a_sound_archive_is_read(tmp_path):
    text, storage = SaveRepository(Config(tmp_path, (tmp_path,)))._decode(zip_bytes([('gamestate', BODY), ('meta', b'x')]), 'ok.hoi4')
    assert storage == 'zip-text' and text == SAVE


# finding reading-03
def test_wrong_directory_offset_is_an_invalid_archive(tmp_path):
    raw = bytearray(zip_bytes([('gamestate', BODY)]))
    end = raw.rfind(b'PK\x05\x06')
    struct.pack_into('<L', raw, end + 16, struct.unpack_from('<L', raw, end + 16)[0] + 5000)
    assert refused(bytes(raw), tmp_path).code == 'INVALID_ARCHIVE'       # zipfile raises a plain ValueError here
    error = newest_is(tmp_path, bytes(raw)).invoke('hoi4_get_world_overview', {})['error']
    assert error['code'] == 'INVALID_ARCHIVE' and 'autosave.hoi4' in error['message'] and 'hoi4_list_saves' in error['help']


# finding security-11
@pytest.mark.parametrize('method', ['ZIP_STORED', 'ZIP_DEFLATED', 'ZIP_BZIP2', 'ZIP_LZMA', 'ZIP_ZSTANDARD'])
def test_damaged_member_is_an_invalid_archive_whatever_the_compression(tmp_path, method):
    if not hasattr(zipfile, method):
        pytest.skip('this Python does not read that compression method')
    try:
        raw = bytearray(zip_bytes([('gamestate', BODY)], getattr(zipfile, method)))
    except (RuntimeError, NotImplementedError):
        pytest.skip('this Python is built without that compression module')
    start = 30 + len('gamestate')
    for i in range(start, start + 21):
        raw[i] ^= 0xFF
    result = newest_is(tmp_path, bytes(raw)).invoke('hoi4_get_world_overview', {})
    assert result['success'] is False and result['error']['code'] == 'INVALID_ARCHIVE', result


# finding reading-12
def test_member_limit_is_applied_before_the_member_list_is_built(tmp_path, monkeypatch):
    built = [0]
    real_init = zipfile.ZipInfo.__init__

    def counting(self, *args, **kwargs):
        built[0] += 1
        real_init(self, *args, **kwargs)
    monkeypatch.setattr(zipfile.ZipInfo, '__init__', counting)
    assert refused(directory_only(17), tmp_path).code == 'UNSUPPORTED_ARCHIVE'
    assert refused(directory_only(200_000), tmp_path).code == 'UNSUPPORTED_ARCHIVE'
    # An end record that understates the count, and the ZIP64 record zipfile would trust instead.
    assert refused(directory_only(200_000, stated=1), tmp_path).code == 'UNSUPPORTED_ARCHIVE'
    assert refused(directory_only(200_000, stated=1, zip64=True), tmp_path).code == 'UNSUPPORTED_ARCHIVE'
    assert built[0] == 0, f'{built[0]:,} member records were built for archives that are refused on their end record'


# finding security-12
def test_refusing_an_archive_of_many_members_costs_no_memory_per_member(tmp_path):
    raw = directory_only(100_000)
    tracemalloc.start()
    try:
        error = refused(raw, tmp_path)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert error.code == 'UNSUPPORTED_ARCHIVE'
    assert peak < 256 * 1024, f'refusing a {len(raw) / 2 ** 20:.1f} MiB archive allocated {peak / 2 ** 20:.1f} MiB'


CASES = {
    'no gamestate member': ('UNSUPPORTED_ARCHIVE', zip_bytes([('meta', b'x'), ('notgamestate', b'y')])),
    'seventeen members': ('UNSUPPORTED_ARCHIVE', zip_bytes([('gamestate', BODY)] + [(f'extra{i}', b'x') for i in range(16)])),
    'ratio above 500 to 1': ('ARCHIVE_LIMIT', zip_bytes([('gamestate', b'HOI4txt\n' + b'a=1\n' * 300_000)])),
}


# finding protocol-18
@pytest.mark.parametrize('case', sorted(CASES))
def test_archive_that_is_not_a_usable_save_names_the_file_and_the_next_step(tmp_path, case):
    code, raw = CASES[case]
    wire, _, is_error = Presenter(newest_is(tmp_path, raw)).call('hoi4_get_campaign_briefing', {})   # a call without arguments
    assert is_error and wire['error']['code'] == code, wire
    help_text = wire['error']['help']
    assert help_text != GENERIC_HELP and 'correct the arguments' not in help_text
    assert 'hoi4_list_saves' in help_text and 'save_name' in help_text
    assert 'autosave.hoi4' in wire['error']['message']


# finding service-21
def test_archive_errors_carry_their_help_below_the_presenter_too(tmp_path):
    # The command line prints what Service.invoke returns, without the presenter's fallback help.
    for case, (code, raw) in CASES.items():
        error = newest_is(tmp_path / case.replace(' ', '_'), raw).invoke('hoi4_get_campaign_briefing', {})['error']
        assert error['code'] == code and 'hoi4_list_saves' in error['help'], case
    too_large = SaveRepository(Config(tmp_path, (tmp_path,), max_save_bytes=1000))
    with pytest.raises(CopilotError) as caught:
        too_large._decode(zip_bytes([('gamestate', BODY + b'#' * 2000)], zipfile.ZIP_STORED), 'autosave.hoi4')
    assert caught.value.code == 'ARCHIVE_LIMIT' and caught.value.help


# finding packaging-25
def test_server_modules_load_on_a_python_built_without_lzma(tmp_path):
    code = ('import sys\n'
            'sys.modules["lzma"] = None\n'                          # what "import lzma" meets on such a build
            'import hoi4_copilot.cli\n'
            'from hoi4_copilot.saves import Config, SaveRepository\n'
            'print("loaded", "lzma" in vars(sys.modules["hoi4_copilot.saves"]))\n')
    done = run_python(code, child_env(home=tmp_path), tmp_path)
    assert done.returncode == 0, done.stderr[-600:]
    assert done.stdout.strip() == 'loaded False'
    assert SRC.joinpath('hoi4_copilot', 'saves.py').is_file()
