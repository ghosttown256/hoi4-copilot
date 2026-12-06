"""hoi4_lookup_game_data: doctrine text search, offset, whose progress the hits carry, and no installation path."""
from __future__ import annotations

import json

import pytest

from _builders_service import game_folder, ok, presenter, save_text, service

DOCTRINE_KINDS = {'grand_doctrine', 'subdoctrine', 'doctrine_track'}
RULES = {
    'common/doctrines/grand_doctrines/sea.txt': 'fleet = { folder = naval name = GD_FLEET xp_cost = 100 xp_type = navy tracks = { capital_ships } milestones = { { naval_speed_factor = 0.05 } } }\n',
    'common/doctrines/tracks/t.txt': 'capital_ships = { name = TRACK_CAPITAL mastery = { multiplier = 1.0 } }\n',
    'common/doctrines/subdoctrines/sea/cap.txt': 'naval_gunfire_support = { track = capital_ships name = SUB_NGS xp_cost = 100 shore_bombardment_bonus = 0.25 rewards = { lane = { naval_speed_factor = 0.1 } } }\n'
                                                 'long_doctrine = { track = capital_ships name = SUB_LONG ' + ' '.join('modifier_%d = 0.%d' % (i, i % 9 + 1) for i in range(600)) + ' }\n',
    # Twelve decisions use the same modifier: more hits than the default limit, all of another kind.
    'common/decisions/d.txt': 'speed_cat = {\n' + ''.join(' speed_decision_%02d = { cost = 5 modifier = { naval_speed_factor = 0.2 } }\n' % i for i in range(12)) + '}\n'
                              'long_cat = { long_decision = { cost = 1 complete_effect = { ' + ' '.join('add_to_variable = { var_%d = %d }' % (i, i) for i in range(400)) + ' } } }\n',
    'common/national_focus/f.txt': 'focus_tree = { id = alpha_tree\n focus = { id = AAA_focus_0 cost = 10 x = 0 y = 0 }\n focus = { id = AAA_focus_1 cost = 10 x = 0 y = 1 prerequisite = { focus = AAA_focus_0 } }\n}\n',
    'common/technologies/t.txt': 'technologies = {\n tech_1 = { start_year = 1936 research_cost = 1 }\n tech_2 = { start_year = 1936 research_cost = 1 }\n}\n',
    'common/doctrines/grand_doctrines/land.txt': 'mobile_warfare = { folder = land name = mobile_warfare xp_cost = 100 xp_type = army tracks = { armor_track } }\n',
    'common/doctrines/tracks/land.txt': 'armor_track = { name = armor_track }\n',
    'common/doctrines/subdoctrines/land/s.txt': 'blitz = { track = armor_track name = blitz xp_cost = 100 xp_type = army rewards = { r1 = { mastery = 100 } } }\n',
}
NAMES = {'AAA': 'Alphaland', 'BBB': 'Betaland', 'EMP': 'Emptyland', 'AAA_focus_0': 'First Focus', 'blitz': 'Blitzkrieg',
         'GD_FLEET': 'Fleet in Being', 'TRACK_CAPITAL': 'Capital Ships', 'SUB_NGS': 'Naval Gunfire Support', 'SUB_LONG': 'Long Doctrine'}
COUNTRIES = {
    'AAA': 'capital=1 stability=0.5 war_support=0.5 politics={ ruling_party=democratic political_power=100 } '
           'focus={ current="AAA_focus_1" progress=3 completed="AAA_focus_0" } technology={ technologies={ tech_1={ level=1 } } }',
    'BBB': 'capital=2 stability=0.5 war_support=0.5 politics={ ruling_party=fascism political_power=10 } '
           'focus={ completed="BBB_focus_0" } technology={ technologies={ tech_2={ level=1 } } }',
    'EMP': '',
}
DOCTRINES = 'doctrine={ countries={ { country="AAA" folder={ { folder=land grand_doctrine=mobile_warfare tracks={ { sub_doctrine=blitz rewards=1 mastery=120 } } } } } } }\n'


def rules(tmp_path, player='AAA', with_save=True, home='game'):
    game = game_folder(tmp_path / home, NAMES, RULES)
    save = save_text(COUNTRIES, {1: 'AAA', 2: 'BBB', 3: 'EMP'}, player=player, extra=DOCTRINES) if with_save else None
    return service(tmp_path, save, game=game)


def lookup(svc, **args):
    return ok(svc, 'hoi4_lookup_game_data', **args)


def kinds(result):
    return [(row['kind'], row['key']) for row in result['data']['items']]


# finding gamefiles2-05
# finding regress3-02
# finding service-15
# finding tolerance-06
# finding claims1-18
def test_a_text_search_for_doctrines_returns_doctrines_only(tmp_path):
    svc = rules(tmp_path)
    by_name = lookup(svc, query='naval', kind='doctrine')
    assert kinds(by_name) and {kind for kind, _ in kinds(by_name)} <= DOCTRINE_KINDS
    one_kind = lookup(svc, query='shore_bombardment_bonus', kind='subdoctrine', match='text')
    assert kinds(one_kind) == [('subdoctrine', 'naval_gunfire_support')]
    # Fourteen definitions mention the modifier; twelve are decisions. Asked for doctrines, the two doctrines are the answer.
    found = lookup(svc, query='naval_speed_factor', kind='doctrine', match='text')
    assert set(kinds(found)) == {('grand_doctrine', 'fleet'), ('subdoctrine', 'naval_gunfire_support')}
    assert found['data']['total'] == 2 and found['data']['kind'] == 'doctrine' and found['data']['match'] == 'text'
    small = lookup(svc, query='naval_speed_factor', kind='doctrine', match='text', limit=1)
    assert kinds(small) == [('subdoctrine', 'naval_gunfire_support')] and small['data']['truncated'] is True
    everything = lookup(svc, query='naval_speed_factor', match='text', limit=200)
    assert everything['data']['total'] == 14


# finding regress3-09
# finding tolerance-07
def test_an_offset_that_cannot_be_used_is_said_so(tmp_path):
    svc = rules(tmp_path)
    notes = lambda result: ' '.join(result.get('notes') or [])
    first = lookup(svc, query='naval_speed_factor', match='text', limit=5)
    paged = lookup(svc, query='naval_speed_factor', match='text', limit=5, offset=5)
    assert first['data']['truncated'] and kinds(paged) == kinds(first)       # offset does not page hits ...
    assert 'offset=5 was not used' in notes(paged)                           # ... and the answer says so
    assert 'offset' not in notes(first)
    names_only = lookup(svc, query='speed_decision', offset=10)
    assert 'offset=10 was not used' in notes(names_only)
    doctrine = lookup(svc, query='long_doctrine', kind='doctrine', offset=3000)
    assert doctrine['data']['items'][0].get('effects_truncated') is True and 'was not used' in notes(doctrine)
    # An ordinary long definition does continue at the offset, without any note.
    start = lookup(svc, query='long_decision')['data']['items'][0]
    more = lookup(svc, query='long_decision', offset=start['definition_next_offset'])
    assert more['data']['items'][0]['definition'] != start['definition'] and 'offset' not in notes(more)
    past = lookup(svc, query='long_decision', offset=10 ** 6)
    assert not past['data']['items'][0].get('definition') and 'at or past the end' in notes(past)


# finding invariants-07
# finding claims1-14
# finding service-14
def test_progress_of_another_country_is_not_labelled_as_the_players(tmp_path):
    svc = rules(tmp_path)
    hit = lambda key, **args: next(row for row in lookup(svc, query=key, **args)['data']['items'] if row['key'] == key)
    assert hit('AAA_focus_0')['completed_by_player'] is True
    assert hit('tech_1', kind='technology')['researched_by_player'] is True
    assert hit('blitz')['active_for_player'] is True
    assert lookup(svc, query='tech_1')['data']['progress_of'] == dict(tag='AAA', name='Alphaland', is_player=True)
    other = lookup(svc, query='AAA_focus_0', tag='BBB')
    assert other['save']['player'] == 'AAA'
    assert other['data']['progress_of'] == dict(tag='BBB', name='Betaland', is_player=False)
    row = other['data']['items'][0]
    assert row['completed_by_country'] is False and not [key for key in row if key.endswith('_player')]
    tech = hit('tech_1', kind='technology', tag='BBB')
    assert tech['researched_by_country'] is False and 'researched_by_player' not in tech
    # The save holds a doctrine record for AAA only: for BBB the doctrine is unknown, not "not active".
    other_doctrine = hit('blitz', tag='BBB')
    assert 'active_for_country' not in other_doctrine and 'active_for_player' not in other_doctrine
    assert other_doctrine['active_for_country_note'].startswith('unknown')
    # No focus block was saved for the third country: its focuses are unknown, not "not completed".
    unknown = hit('AAA_focus_0', tag='EMP')
    assert not [key for key in unknown if key.startswith('completed_by')]


# finding service-14
def test_wars_states_and_borders_keep_player_for_the_saved_player(tmp_path):
    svc = rules(tmp_path)
    own = ok(svc, 'hoi4_get_wars')['data']
    assert own['player'] == 'AAA' and own['country'] == 'AAA'
    other = ok(svc, 'hoi4_get_wars', tag='BBB')
    assert other['save']['player'] == 'AAA'
    assert other['data']['player'] == 'AAA' and other['data']['country'] == 'BBB'


# finding invariants-16
# finding service-18
@pytest.mark.parametrize('player', [None, '---'], ids=['no-player-line', 'player-dashes'])
def test_a_save_without_a_player_still_answers_rule_lookups_and_asks_for_a_tag(tmp_path, player):
    svc = rules(tmp_path, player=player)
    found = lookup(svc, query='AAA_focus_0')
    assert found['data']['total'] >= 1 and 'progress_of' not in found['data']
    assert any('names no player country' in note for note in found['notes'])
    assert ok(svc, 'hoi4_get_world_overview') and ok(svc, 'hoi4_list_countries')
    for tool in ('hoi4_get_campaign_briefing', 'hoi4_get_wars', 'hoi4_get_country_details'):
        error = svc.invoke(tool, {})['error']
        assert error['code'] == 'NO_PLAYER_IN_SAVE', (tool, error)
        assert 'omit' not in (error['message'] + error['help']).lower() and 'Pass tag' in error['help']
    assert ok(svc, 'hoi4_get_campaign_briefing', tag='AAA')['data']['tag'] == 'AAA'
    named = lookup(svc, query='AAA_focus_0', tag='AAA')['data']
    assert next(row for row in named['items'] if row['key'] == 'AAA_focus_0')['completed_by_country'] is True


# finding docs-08
# finding claims1-20
# finding gamefiles1-12
# finding gamefiles2-18
# finding invariants-17
# finding platforms-24
# finding protocol-04
# finding regress3-13
# finding service-13
# finding surface-13
# finding reading-22
# finding security-06
@pytest.mark.parametrize('args', [{'query': 'AAA_focus_0'}, {'query': 'focus'}, {'query': 'nothing_matches_this'}, {'query': 'cost', 'match': 'text'}],
                         ids=['exact-key', 'name-fragment', 'nothing-matched', 'text-search'])
def test_a_rule_lookup_does_not_return_the_installation_path(tmp_path, args):
    svc = rules(tmp_path, home='Users/account.name/Steam/Hearts of Iron IV')   # stands in for a folder below a home folder
    wire, text, is_error = presenter(svc).call('hoi4_lookup_game_data', args)
    assert not is_error, text
    assert 'game_dir' not in wire['data'] and 'account.name' not in text and str(tmp_path) not in text
    # A maintainer who asks for debug output does get the folder.
    debug = svc.invoke('hoi4_lookup_game_data', dict(args, debug=True))
    assert debug['data']['game_dir'] == str(svc.config.game_dir)
    assert json.dumps(wire['data'])                                             # an ordinary, serialisable answer
