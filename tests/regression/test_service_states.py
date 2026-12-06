"""State arguments of hoi4_get_states and hoi4_get_logistics: names, IDs, typos and what is left out."""
from __future__ import annotations

import json

from hoi4_copilot.catalog import BY_NAME
from hoi4_copilot.service import MAX_STATE_TERMS, name_similarity, resolve_states

from _builders_service import game_folder, map_files, ok, presenter, save_text, service

ZONES = list(range(10, 40))   # thirty states "North Zone 10" .. "North Zone 39"


def places(tmp_path, names, with_map=False):
    """States 1..n with the given names; SPR owns the first, POR the rest."""
    owners = {sid: ('SPR' if i == 0 else 'POR') for i, sid in enumerate(names)}
    save = save_text({'SPR': None, 'POR': None}, owners)
    loc = {'STATE_%d' % sid: name for sid, name in names.items()}
    loc.update(SPR='Spain', POR='Portugal')
    game = game_folder(tmp_path / 'game', loc)
    if with_map:
        map_files(game, {sid: [100 + sid] for sid in names})
    return service(tmp_path, save, game=game)


def zones(tmp_path, with_map=False):
    return places(tmp_path, {sid: 'North Zone %d' % sid for sid in ZONES}, with_map)


def state_names(result):
    return [row.get('name') for row in result['data'].get('states') or []]


# finding service-11
def test_a_state_typo_is_announced_and_a_tie_is_not_answered(tmp_path):
    assert name_similarity('Bern', 'Berlin') == name_similarity('Bern', 'Bergen')   # two equally close names
    tied = places(tmp_path / 'tied', {1: 'Berlin', 2: 'Bergen'}, with_map=True)
    answer = ok(tied, 'hoi4_get_states', query='Bern')
    assert state_names(answer) == [] and answer['data']['not_found'] == ['Bern']
    assert ok(tied, 'hoi4_get_logistics', states='Bern')['data']['not_found'] == ['Bern']
    clear = places(tmp_path / 'clear', {1: 'Berlin', 2: 'Lisbon'}, with_map=True)
    answer = ok(clear, 'hoi4_get_states', query='Berlyn')
    assert state_names(answer) == ['Berlin']
    assert '"Berlyn" was read as state Berlin (1)' in answer['notes']
    assert answer['data']['read_as'] == [dict(asked='Berlyn', state='Berlin', id=1)]
    country = ok(clear, 'hoi4_get_states', controlled_by='Portugl')
    assert any('"Portugl" was read as POR' in note for note in country['notes'])


# finding tolerance-04
def test_a_state_with_the_opposite_direction_is_not_substituted(tmp_path):
    svc = places(tmp_path, {1: 'Castile', 2: 'North Holland', 3: 'Northern Ireland', 4: 'Northern Territory', 5: 'North Rhine', 6: 'Gibraltar'})
    sane = ok(svc, 'hoi4_get_states', query='North Holland, Gibraltar, Atlantis')
    assert state_names(sane) == ['North Holland', 'Gibraltar'] and sane['data']['not_found'] == ['Atlantis']
    for asked in ('South Holland', 'Southern Ireland', 'Southern Territory', 'South Rhine'):
        answer = ok(svc, 'hoi4_get_states', query=asked)
        assert state_names(answer) == [] and answer['data']['not_found'] == [asked]
        ids, missing, left = resolve_states(svc.intel(), [asked])
        assert ids == [] and missing == [asked]


# finding service-17
def test_states_left_out_are_counted_once_and_named(tmp_path):
    svc = zones(tmp_path, with_map=True)
    many = ok(svc, 'hoi4_get_states', query='North Zone 1, North Zone 2, North Zone 3, zone')['data']
    shown = {row['id'] for row in many['states']}
    assert len(shown) == MAX_STATE_TERMS
    assert many['more_matches'] == len(ZONES) - len(shown) == 18      # each left-out state once, not once per term
    first = ok(svc, 'hoi4_get_states', query='North Zone')['data']
    assert len(first['states']) == 4 and first['more_matches'] == 26
    assert 'ask again for the rest' in first['query_note']
    assert first['more_matches_states'][0] == 'North Zone 14 (14)'     # the note can be followed: the rest is named
    logistics = ok(svc, 'hoi4_get_logistics', states='North Zone 1, North Zone 2, North Zone 3, 14, 15, 16, 17')['data']
    assert len(logistics['states']) == 16                              # this tool does not stop at twelve states
    assert 'at most 12' not in logistics['query_note'].lower()


# finding surface-19
def test_twelve_state_names_are_not_refused_for_their_length(tmp_path):
    svc = zones(tmp_path)
    assert '(at most 12)' in BY_NAME['hoi4_get_states'].param('query').description
    twelve = ['North Zone %d' % sid for sid in ZONES[:12]]                # 12 names, 179 characters joined
    longer = ['North Zone %d of the synthetic map' % sid for sid in ZONES[:12]]   # 12 terms, over 400 characters
    wire, text, is_error = presenter(svc).call('hoi4_get_states', {'query': twelve})
    assert not is_error and len(wire['data']['states']) == 12, text
    wire, text, is_error = presenter(svc).call('hoi4_get_states', {'query': longer})
    assert not is_error and len(wire['data']['not_found']) == 12, text
    error = svc.invoke('hoi4_get_logistics', {'states': ', '.join(['North Zone'] * 120)})['error']
    assert error['code'] == 'INVALID_QUERY'
    assert 'too long' in error['message'] and 'fewer' in error['help'].lower()   # the real reason, and what to do


# finding service-09
def test_a_digit_that_is_not_a_number_is_a_state_that_was_not_found(tmp_path):
    svc = places(tmp_path, {1: 'Castile', 2: 'Lisbon'}, with_map=True)
    for tool, args in (('hoi4_get_states', {'query': '²'}), ('hoi4_get_states', {'query': 'Castile, ①'}), ('hoi4_get_logistics', {'states': '1²'})):
        data = ok(svc, tool, **args)['data']
        assert data['not_found'] == [args.get('query', args.get('states')).split(', ')[-1]], (tool, data.get('not_found'))
    assert json.dumps(ok(svc, 'hoi4_get_states', query='1')['data']['states'][0]['id']) == '1'
