"""The save parser (clausewitz.py) and what the server makes of a file that is cut off or oversized."""
import threading
import tracemalloc

import pytest

from hoi4_copilot import clausewitz
from hoi4_copilot.clausewitz import parse, unquote
from hoi4_copilot.errors import CopilotError
from hoi4_copilot.present import Presenter

from _builders_reading import SAVE, game_folder, make_service, save_text, zip_bytes


# finding reading-02
@pytest.mark.parametrize('text', ['HOI4txt\n', SAVE[:SAVE.index('countries={')]], ids=['header only', 'cut before countries'])
@pytest.mark.parametrize('tool', ['hoi4_get_campaign_briefing', 'hoi4_get_wars', 'hoi4_list_countries', 'hoi4_get_world_overview'])
def test_save_without_a_countries_section_is_refused_as_incomplete(tmp_path, text, tool):
    service, _ = make_service(tmp_path, {'cut.hoi4': text})
    result = service.invoke(tool, {})
    # Not an empty success and not a complaint about the country argument: the file is the problem.
    assert result['success'] is False and result['error']['code'] == 'SAVE_INCOMPLETE', result
    assert 'cut.hoi4' in result['error']['message']
    complete, _ = make_service(tmp_path / 'control', {'whole.hoi4': SAVE})
    assert complete.invoke('hoi4_list_countries', {})['success'] is True


# finding docs-07
def test_save_that_ends_right_after_an_operator_is_incomplete(tmp_path):
    cut = SAVE[:SAVE.index('countries={')] + 'countries='
    with pytest.raises(CopilotError) as caught:
        parse(cut)
    assert caught.value.code == 'SAVE_INCOMPLETE' and 'countries' in caught.value.message
    service, _ = make_service(tmp_path, {'cut.hoi4': cut})
    wire, _, is_error = Presenter(service).call('hoi4_get_campaign_briefing', {})
    assert is_error and wire['error']['code'] == 'SAVE_INCOMPLETE'
    # Inside a block an empty value is what the game writes, and game script (no save header) keeps the lenient reading.
    assert parse('HOI4txt\nleader={ role=\n }\ncountries={ }\n').block('leader').entries()[0].value is None
    assert parse('a=1\nb=').entries()[-1].value is None


# finding reading-19
def test_repeated_key_gives_one_value_whichever_way_it_is_read(tmp_path):
    block = parse('m={ stability_factor=0.05 stability_factor=0.10 other=1 }').block('m')
    assert block.values('stability_factor') == [0.05, 0.10]      # both are kept
    assert block.get('stability_factor') == block.scalars()['stability_factor'] == 0.05
    assert list(block.scalars()) == ['stability_factor', 'other']

    # The same static modifier feeds the stability estimate and the war-support effects of one answer.
    game = game_folder(tmp_path / 'game')
    (game / 'common' / 'ideas').mkdir()
    (game / 'common' / 'ideas' / 'x.txt').write_text('ideas = { economy = { law = yes war_economy = { modifier = { consumer_goods_expected_value = 0.2 } } } }\n', encoding='utf-8')
    (game / 'common' / 'modifiers').mkdir()
    (game / 'common' / 'modifiers' / '00_static_modifiers.txt').write_text('war_support_during_war = { stability_factor = -0.3 stability_factor = -0.1 }\n', encoding='utf-8')
    war = 'diplomacy={ active_relations={ ENG={war_relation={ first="SPR" second="ENG" first_casualties=10 second_casualties=20 }} } }'
    text = save_text(country=war).replace('countries={\n', 'countries={\n ENG={ stability=0.5 politics={ political_power=0 } }\n')
    service, _ = make_service(tmp_path, {'current.hoi4': text}, game_dir=game)
    result = service.invoke('hoi4_get_country_details', {'fields': ['politics']})
    assert result['success'], result
    politics = result['data']['sections']['politics']
    effect = next(e for e in politics['war_support_estimate']['effects'] if e['modifier'] == 'stability_factor' and e.get('while_at_war'))
    line = next(row for row in politics['stability_estimate']['lines'] if row['source'] == 'war_support_during_war')
    assert effect['pct'] == line['pct']


# finding reading-13
def test_string_made_of_escapes_is_read_without_an_object_per_escape():
    size = 2_000_000

    def peak(body):
        text = 'HOI4txt\na="' + body + '"\n'
        tracemalloc.start()
        try:
            value = parse(text).get('a')
            return tracemalloc.get_traced_memory()[1], value
        finally:
            tracemalloc.stop()
    plain, _ = peak('x' * size)
    escaped, value = peak('\\\\' * (size // 2))
    assert value == '\\' * (size // 2)
    assert escaped < plain + 4 * size, f'{(escaped - plain) / (size // 2):.0f} bytes per escape'
    # One rule for every string: \" and \\ lose their backslash, any other backslash stays.
    for token, text in ((r'"a\"b"', 'a"b'), (r'"a\\"', 'a\\'), (r'"\\\"x"', '\\"x'), (r'"C:\dir\\n"', 'C:\\dir\\n'), ('"\\\x00\\\\"', '\\\x00\\')):
        assert unquote(token) == text, token


# finding security-02
def test_block_with_more_entries_than_any_save_is_refused_with_a_next_step(tmp_path, monkeypatch):
    monkeypatch.setattr(clausewitz, 'MAX_BLOCK_ENTRIES', 1000)
    assert len(parse('HOI4txt\n' + 'a=1\n' * 1000).entries()) == 1000        # at the bound: read
    # A few kilobytes on disk, megabytes of one-character entries once decompressed.
    archive = zip_bytes([('gamestate', 'HOI4txt\nplayer="SPR"\n' + 'a=1\n' * 5000 + 'countries={ }\n')])
    service, _ = make_service(tmp_path, {'small.hoi4': archive})
    result = service.invoke('hoi4_get_world_overview', {})
    assert result['success'] is False and result['error']['code'] == 'SAVE_BLOCK_LIMIT', result
    assert 'hoi4_list_saves' in result['error']['help']
    # The bound holds for nested blocks too, when a tool opens them.
    with pytest.raises(CopilotError) as caught:
        parse('HOI4txt\nbig={ ' + '1 ' * 1001 + '}\n').block('big').entries()
    assert caught.value.code == 'SAVE_BLOCK_LIMIT'


# finding security-02
def test_status_is_answered_while_another_request_is_reading_a_save(tmp_path):
    service, _ = make_service(tmp_path, {'a.hoi4': SAVE})
    held, release, answer = threading.Event(), threading.Event(), {}

    def long_read():
        with service._lock:           # what a request holds for as long as it parses a save
            held.set()
            release.wait(30)
    reader = threading.Thread(target=long_read, daemon=True)
    reader.start()
    assert held.wait(10)
    status = threading.Thread(target=lambda: answer.update(service.invoke('hoi4_get_server_status')), daemon=True)
    status.start()
    status.join(10)
    release.set()
    reader.join(10)
    assert answer.get('success') is True, 'the status tool waited for the lock of a request that reads a save'
