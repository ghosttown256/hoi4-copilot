"""Arguments: what is understood is used as given, what is repaired is noted, and what is not understood is refused."""
import os
import time

import pytest

from _builders_surfaceA import CAMPAIGN, PARTS, TINY, actions_presenter, make_presenter, make_service
from hoi4_copilot.catalog import BY_NAME, TOOLS
from hoi4_copilot.errors import CopilotError
from hoi4_copilot.present import Presenter, normalize
from hoi4_copilot.server import wire_tool


def ok(presenter, name, args=None):
    wire, _text, is_error = presenter.call(name, args or {})
    assert not is_error, wire.get('error')
    return wire


def refused(presenter, name, args, code='INVALID_ARGUMENTS'):
    wire, _text, is_error = presenter.call(name, args)
    assert is_error and wire['error']['code'] == code, wire
    return wire['error']


def parts(presenter, include, **more):
    wire = ok(presenter, 'hoi4_get_available_actions', dict(include=include, **more))
    # The only note a correct call gets here: the focus list was cut to its cap (data.lists_cut).
    assert all('lists were cut' in note for note in wire.get('notes', [])), wire['notes']
    return {part for part in PARTS if part in wire['data']}, wire['data']


@pytest.fixture
def campaign(tmp_path):
    return make_presenter(tmp_path, CAMPAIGN)


# finding surface-14
def test_save_named_like_an_empty_value_can_still_be_selected(tmp_path):
    service = make_service(tmp_path, TINY)
    saves = tmp_path / 'data' / 'save games'
    words = ['none', 'null', 'nil', 'undefined']
    for age, word in enumerate(words, 1):
        older = saves / f'{word}.hoi4'
        older.write_text(TINY.replace('1940.8.1.1', '1939.1.1.1'), encoding='utf-8')
        stamp = time.time() - 3600 * age
        os.utime(older, (stamp, stamp))
    presenter = Presenter(service, tools='all')
    for word in words:
        wire = ok(presenter, 'hoi4_get_wars', {'save_name': word})
        # The bare word still means "not given", but the answer says so and says how to name that save.
        assert wire['save']['file'] == 'current.hoi4'
        assert wire['notes'] == [f"save_name '{word}' was read as omitted; a save with that name is selected by its filename ({word}.hoi4)"]
        named = ok(presenter, 'hoi4_get_wars', {'save_name': f'{word}.hoi4'})
        assert named['save']['file'] == f'{word}.hoi4' and named['save']['date'] == '1939.1.1.1' and 'notes' not in named
    listed = ok(presenter, 'hoi4_compare_countries', {'tags': ['SPR', 'none', 'POR']})
    assert [row['tag'] for row in listed['data']['comparison']] == ['SPR', 'POR']
    assert listed['notes'] == ["tags: the entry 'none' was read as empty and left out"]
    assert 'notes' not in ok(presenter, 'hoi4_get_wars', {'save_name': None})


# finding claims1-06
@pytest.mark.parametrize('include, asked', [('decisions,laws', {'decisions', 'laws'}), (['decisions', 'focuses'], {'decisions', 'focuses'}),
                                            ('focuses, laws', {'focuses', 'laws'}), (['laws', 'decisions'], {'decisions', 'laws'})])
def test_two_parts_of_include_return_those_two_parts(tmp_path, include, asked):
    presenter = actions_presenter(tmp_path)
    assert parts(presenter, 'all')[0] == set(PARTS)
    assert parts(presenter, include)[0] == asked


# finding invariants-14
def test_focus_cap_of_a_request_without_decisions_is_the_focus_cap(tmp_path):
    presenter = actions_presenter(tmp_path, focuses=20)
    alone = parts(presenter, 'focuses', limit=30)[1]['focuses']['available']
    paired = parts(presenter, ['focuses', 'laws'], limit=30)[1]['focuses']['available']
    assert len(alone) == len(paired) == 20
    # Next to the decisions both lists share one answer, so the focuses keep their smaller cap.
    assert len(parts(presenter, 'all', limit=30)[1]['focuses']['available']) == 12
    assert len(parts(presenter, 'decisions,focuses', limit=30)[1]['focuses']['available']) == 12


# finding protocol-10
def test_published_schema_admits_the_comma_list_it_describes():
    # Read by the wire name: the Python attribute is inputSchema in MCP SDK 1.x and input_schema in 2.x.
    include = wire_tool(BY_NAME['hoi4_get_available_actions']).model_dump(by_alias=True)['inputSchema']['properties']['include']
    assert include['type'] == 'string' and 'enum' not in include
    assert 'comma list' in include['description'] and '"decisions,laws"' in include['description']
    # An argument that takes one value of a closed set still publishes the set.
    closed = [p for tool in TOOLS for p in tool.params if p.enum and not p.joins]
    assert closed and all((p.schema()['items'] if p.kind == 'list' else p.schema())['enum'] == list(p.enum) for p in closed)


# finding regress3-16
def test_normalize_keeps_the_parts_that_were_named():
    tool = BY_NAME['hoi4_get_available_actions']
    for given, read in (('decisions,laws', 'decisions,laws'), (['laws', 'decisions'], 'decisions,laws'), ('focuses, laws', 'focuses,laws'), ('laws', 'laws')):
        notes = []
        args, _debug = normalize(tool, {'include': given}, notes)
        assert args['include'] == read and notes == []


# finding surface-15
@pytest.mark.parametrize('include', ['decisions and laws', 'Decisions, Laws', ['decision', 'law']])
def test_spoken_forms_of_two_parts_are_read_as_those_parts(tmp_path, include):
    assert parts(actions_presenter(tmp_path), include)[0] == {'decisions', 'laws'}


# finding tolerance-12
def test_all_three_parts_mean_all_and_an_unknown_part_is_refused(tmp_path):
    presenter = actions_presenter(tmp_path)
    tool = BY_NAME['hoi4_get_available_actions']
    for given in ('decisions,focuses,laws', ['all', 'laws'], 'all'):
        assert normalize(tool, {'include': given}, [])[0]['include'] == 'all'
    assert parts(presenter, 'decisions,focuses,laws')[0] == set(PARTS)
    error = refused(presenter, 'hoi4_get_available_actions', {'include': 'decisions,bogus'})
    assert error['valid'] == ['all', 'decisions', 'focuses', 'laws']


# finding security-23
def test_very_long_digit_string_is_clamped_like_any_large_number(campaign):
    for digits in (30, 308, 309, 400):
        wire = ok(campaign, 'hoi4_list_countries', {'limit': '9' * digits})
        clamp = [note for note in wire['notes'] if 'is outside 1-200; used 200' in note]
        assert clamp and len(clamp[0]) < 120                 # the echo of the value is cut


# finding surface-16
@pytest.mark.parametrize('value', [float('nan'), float('inf'), float('-inf'), 'abc', 2.5])
def test_number_that_is_no_whole_number_is_the_callers_mistake(campaign, value):
    error = refused(campaign, 'hoi4_list_countries', {'limit': value})
    assert error['message'].startswith('limit must be a whole number') and 'fault in the server' not in error['help']
    assert ok(campaign, 'hoi4_list_countries', {'limit': 2.0})['data']['returned'] == 2


# finding tolerance-15
@pytest.mark.parametrize('value', [float('nan'), float('inf')])
def test_number_that_is_no_text_is_the_callers_mistake(campaign, value):
    error = refused(campaign, 'hoi4_get_wars', {'tag': value})
    assert 'must be text' in error['message'] and 'fault in the server' not in error['help']


# finding regress3-23
def test_every_argument_refuses_a_value_of_the_wrong_kind_itself():
    # Each argument kind in the catalog has one live path through the presenter: a wrong value is refused there,
    # never by an exception from a branch nothing reaches any more.
    for tool in TOOLS:
        for p in tool.params:
            for value in ({'x': 1}, float('nan'), [[1]], '9' * 400, 'maybe'):
                try:
                    normalize(tool, {p.name: value}, [])
                except CopilotError as error:
                    assert error.code in ('INVALID_ARGUMENTS', 'INVALID_FIELDS', 'MISSING_ARGUMENT'), (tool.name, p.name, error.code)
            assert not hasattr(p, 'strict')                  # one rule for every boolean
            if p.kind == 'boolean':
                with pytest.raises(CopilotError, match='must be true or false'):
                    normalize(tool, {p.name: 'maybe'}, [])


# finding claims2-20
def test_trailing_blank_is_part_of_the_literal_query(campaign):
    block = ok(campaign, 'hoi4_inspect_country_section', {'section': 'production'})['data']['content']
    assert block.count('id=5 ') == 0 and block.count('id=51 ') == 2
    assert ok(campaign, 'hoi4_search_save', {'section': 'production', 'query': 'id=5 '})['data']['match_count'] == 0
    assert ok(campaign, 'hoi4_search_save', {'section': 'production', 'query': 'id=51 '})['data']['match_count'] == 2
    assert ok(campaign, 'hoi4_search_save', {'section': ' production ', 'query': 'id=51'})['data']['match_count'] == 2   # other text is still trimmed


# finding tolerance-16
def test_leading_blank_and_a_query_of_blanks_are_searched_as_given(campaign):
    assert ok(campaign, 'hoi4_search_save', {'section': 'fuel_status', 'query': 'fuel='})['data']['match_count'] == 2
    spaced = ok(campaign, 'hoi4_search_save', {'section': 'fuel_status', 'query': ' fuel='})['data']
    assert spaced['match_count'] == 1 and spaced['matches'][0]['offset'] == 0
    assert ok(campaign, 'hoi4_search_save', {'section': 'production', 'query': '   '})['data']['match_count'] > 0
    assert refused(campaign, 'hoi4_search_save', {'section': 'production', 'query': ''}, 'MISSING_ARGUMENT')


# finding surface-17
@pytest.mark.parametrize('value', ['maybe', 'yes please', [1], 2, 1.5, {'on': True}], ids=repr)
def test_debug_value_that_is_not_understood_is_refused(campaign, value):
    error = refused(campaign, 'hoi4_get_wars', {'debug': value})
    assert error['message'].startswith('debug must be true or false')


# finding tolerance-19
def test_debug_reads_the_same_words_as_every_other_boolean(campaign):
    for value in (True, 'true', 'yes', 1, 'on'):
        assert 'elapsed_ms' in ok(campaign, 'hoi4_get_wars', {'debug': value})
    for value in (False, 'false', 'no', 0, None, ''):
        wire = ok(campaign, 'hoi4_get_wars', {'debug': value})
        assert 'elapsed_ms' not in wire and 'notes' not in wire
    assert refused(campaign, 'hoi4_get_states', {'free_slots': 'maybe'})['message'].startswith('free_slots must be true or false')


# finding claims2-23
def test_conflict_between_alias_and_argument_names_both_keys_sent(campaign):
    for args in ({'tag': 'SPR', 'tags': ['POR']}, {'tags': ['POR'], 'tag': 'SPR'}):
        assert refused(campaign, 'hoi4_compare_countries', args)['message'] == "'tag' and 'tags' were both given with different values."
    error = refused(campaign, 'hoi4_compare_saves', {'before': 'A_1', 'previous': 'A_2'})
    assert "'before' and 'previous'" in error['message'] and 'before_save' in error['help']


# finding protocol-17
def test_conflict_message_is_the_same_whichever_key_came_first(campaign):
    first = refused(campaign, 'hoi4_get_subjects', {'tag': 'POR', 'overlord_tag': 'SPR'})['message']
    second = refused(campaign, 'hoi4_get_subjects', {'overlord_tag': 'SPR', 'tag': 'POR'})['message']
    assert first == second and first.count("'overlord_tag'") == 1 and "'tag'" in first
    # Two aliases: the two keys that were sent, not the argument they both stand for.
    assert "'overlord' and 'tag'" in refused(campaign, 'hoi4_get_subjects', {'overlord': 'POR', 'tag': 'SPR'})['message']


# finding surface-22
def test_same_value_given_twice_is_no_conflict(campaign):
    assert ok(campaign, 'hoi4_get_country_details', {'tag': 'SPR', 'country': 'spr'})['data']['tag'] == 'SPR'
    assert ok(campaign, 'hoi4_get_subjects', {'tag': 'SPR', 'overlord_tag': 'SPR'})['data']['overlord'] == 'SPR'
    for args in ({'limit': 3, 'lines': 4}, {'lines': 4, 'limit': 3}):
        assert refused(campaign, 'hoi4_read_logs', args)['message'] == "'limit' and 'lines' were both given with different values."
    assert ok(campaign, 'hoi4_read_logs', {'limit': 3, 'lines': 3})


# finding tolerance-13
def test_unknown_field_beside_a_known_one_is_named_with_the_valid_choices(campaign):
    wire = ok(campaign, 'hoi4_get_country_details', {'fields': ['Army', 'Air Force']})
    assert list(wire['data']['sections']) == ['army']
    note = wire['notes'][0]
    assert note.startswith('ignored unknown fields: air_force (did you mean air?); valid: ') and 'territory' in note
    everything = ok(campaign, 'hoi4_get_country_details', {'fields': ['all', 'bogus']})
    assert everything['notes'][0].startswith('ignored unknown fields: bogus; valid: ') and len(everything['data']['sections']) > 5
    alone = refused(campaign, 'hoi4_get_country_details', {'fields': ['Air Force']}, 'INVALID_FIELDS')
    assert alone['did_you_mean'] == ['air'] and 'army' in alone['valid']
