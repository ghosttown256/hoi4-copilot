"""The map reader: what it refuses, what it skips, and where its notes are shown."""
import json
import random
import struct
import tracemalloc

import pytest

from hoi4_copilot import geography
from hoi4_copilot.geography import MapData

from _builders_ingredients import COLOUR, add_strip_map, make_game, make_save, make_service, write_bmp


def _one_colour_no_province(game):
    write_bmp(game / 'map/provinces.bmp', [[(0, 0, 0)] * 6] * 3)


def _one_colour_one_province(game):
    write_bmp(game / 'map/provinces.bmp', [[COLOUR[100]] * 6] * 3)


def _header_without_rows(game):
    row = [COLOUR[pid] for pid in (100, 102, 103) for _ in range(2)]
    write_bmp(game / 'map/provinces.bmp', [row, row, row], height=0)


# finding ingredients-12
def test_missing_adjacencies_file_is_said_in_the_border_answers_and_the_server_status(tmp_path):
    game = add_strip_map(make_game(tmp_path))
    (game / 'map' / 'adjacencies.csv').unlink()
    service = make_service(tmp_path, make_save(), game)
    # Before any map question the status says the map was not read, without reading it itself.
    assert service.invoke('hoi4_get_server_status', {})['data']['map'] == dict(read=False, note='The map is read together with the first save.')
    overview = service.invoke('hoi4_get_borders', {})
    target = service.invoke('hoi4_get_borders', {'target': 'POR'})
    assert overview['success'] and target['success']
    for answer in (overview, target):
        assert any('adjacencies.csv is missing' in note for note in answer['data']['map_notes'])
    status = service.invoke('hoi4_get_server_status', {})['data']['map']
    assert status['read'] and status['available']
    assert any('adjacencies.csv is missing' in note for note in status['notes'])
    # A complete map adds nothing to the answer.
    complete = make_service(tmp_path / 'complete', make_save(), add_strip_map(make_game(tmp_path / 'complete')))
    assert 'map_notes' not in complete.invoke('hoi4_get_borders', {})['data']


# finding ingredients-13
@pytest.mark.parametrize('damage', [_one_colour_no_province, _one_colour_one_province, _header_without_rows])
def test_map_without_any_land_link_is_refused_instead_of_answering_no_border(tmp_path, damage):
    game = add_strip_map(make_game(tmp_path))
    damage(game)
    m = MapData(game)
    assert not m.available and m.reason and not m.links and not m.neighbours
    assert not m.transient                    # the files were read: a content problem, kept until they change
    answer = make_service(tmp_path, make_save(), game).invoke('hoi4_get_borders', {'target': 'POR'})
    assert not answer['success'] and answer['error']['code'] == 'MAP_UNAVAILABLE'
    assert m.reason in answer['error']['message']


# finding ingredients-15
def test_damaged_definition_row_is_skipped_and_a_missing_map_file_is_named(tmp_path):
    for i, row in enumerate(['5;256;1;1;land;false;plains;1', '5;x;1;1;land;false;plains;1', '7;;;;land;false;plains;1']):
        game = add_strip_map(make_game(tmp_path / f'row{i}'))
        with (game / 'map' / 'definition.csv').open('a', encoding='utf-8') as handle:
            handle.write(row + '\n')
        m = MapData(game)
        # One damaged row costs that row, not the map.
        assert m.available and not m.transient
        assert m.neighbours == {1: {3: 'land'}, 3: {1: 'land', 4: 'land'}, 4: {3: 'land'}}
        assert any('definition.csv' in note and '1 province row' in note for note in m.notes)
        assert make_service(tmp_path / f'row{i}', make_save(), game).invoke('hoi4_get_borders', {})['success']
    for name in ('provinces.bmp', 'definition.csv'):
        game = add_strip_map(make_game(tmp_path / name))
        (game / 'map' / name).unlink()
        m = MapData(game)
        # Named, and a content problem (kept until the files change), not a read error.
        assert not m.available and m.reason == f'map/{name} is missing' and not m.transient
        answer = make_service(tmp_path / name, make_save(), game).invoke('hoi4_get_borders', {})
        assert not answer['success'] and answer['error']['code'] == 'MAP_UNAVAILABLE'
        assert name in answer['error']['message']
        # The folder's own location is not part of the answer.
        assert str(tmp_path) not in json.dumps(answer)


# finding ingredients-16
def test_bitmap_of_unknown_colours_is_refused_within_bounded_memory(tmp_path, monkeypatch):
    game = add_strip_map(make_game(tmp_path))
    width, height = 256, 128
    rng = random.Random(1)
    stride = (width * 3 + 3) & ~3
    body = b''.join(rng.randbytes(width * 3) + b'\0' * (stride - width * 3) for _ in range(height))
    bitmap = game / 'map' / 'provinces.bmp'
    bitmap.write_bytes(b'BM' + struct.pack('<IHHI', 54 + len(body), 0, 0, 54)
                       + struct.pack('<IiiHHIIiiII', 40, width, height, 1, 24, 0, len(body), 2835, 2835, 0, 0) + body)
    size = bitmap.stat().st_size
    tracemalloc.start()
    try:
        m = MapData(game)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert not m.available and m.reason == 'the colours in provinces.bmp match no province in definition.csv'
    assert peak <= 16 * size, f'reading a {size} byte bitmap peaked at {peak} bytes'
    # Past the limit of border pixels in colours that are no province the scan stops with its own reason.
    monkeypatch.setattr(geography, 'MAX_UNKNOWN_BORDER_PIXELS', 1000)
    m = MapData(game)
    assert not m.available and 'is not the province map of definition.csv' in m.reason and not m.transient
    # In a usable map a stray colour is left out and counted in the notes.
    game = add_strip_map(make_game(tmp_path / 'stray'))
    row = [COLOUR[pid] for pid in (100, 102, 103) for _ in range(2)]
    stray = [(200, 200, 200)] + row[1:]
    write_bmp(game / 'map/provinces.bmp', [row, stray, row])
    m = MapData(game)
    assert m.available and m.neighbours[1] == {3: 'land'}
    assert any('provinces.bmp' in note and 'no province' in note for note in m.notes)
