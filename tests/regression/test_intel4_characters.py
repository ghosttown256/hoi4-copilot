"""Saved characters: who holds a character, which army or fleet a commander leads, and the country leader."""
from hoi4_copilot.ingredients import leader_traits

from _builders_intel4 import LOC, call, decision_rows, make_service, save

CHARACTER_FILE = {'localisation/english/x_l_english.yml': LOC,
                  'common/characters/SPR.txt': 'characters = {\n SPR_franco = { name = "Francisco Franco" field_marshal = { skill = 4 } }\n}\n'}

# Franco and Mola are land leaders of type 60; the admiral has the SAME id as Franco with type 61.
OFFICERS = ('character_manager={ database={\n'
            ' character={ id={ id=1 type=90 } token="SPR_franco" name="Franco" country="SPR" field_marshal={ id={ id=7 type=60 } skill=4 attack_skill=3 defense_skill=2 planning_skill=5 logistics_skill=1 } }\n'
            ' character={ id={ id=2 type=90 } token="SPR_mola" name="Mola" country="SPR" corps_commander={ id={ id=8 type=60 } skill=2 } }\n'
            ' character={ id={ id=4 type=90 } token="SPR_admiral" name="Admiral" country="SPR" navy_leader={ id={ id=7 type=61 } skill=1 maneuvering_skill=4 coordination_skill=2 } }\n'
            '} }\n')
FLEET = 'units={ division={ id={ id=1 type=51 } location=100 } fleet={ name="Home Fleet" leader={ id=7 type=61 } } }'


def army_led_by(leader):
    return ('theatres={ theatre={ name="West" orders_group={ name="2nd Army" leader={ %s } } } } ' % leader) + FLEET


def lookup(service, token='SPR_franco'):
    data = call(service, 'hoi4_lookup_game_data', query=token, kind='character')
    return next(x for x in data['items'] if x['key'] == token)


# finding intel4-10
def test_save_without_character_manager_does_not_say_that_nobody_recruited_the_character(tmp_path):
    held = 'character_manager={ database={ character={ id={ id=5 type=74 } token="SPR_franco" country="SPR" field_marshal={ id={ id=7 type=60 } skill=4 } } } }\n'
    other = 'character_manager={ database={ character={ id={ id=6 type=74 } token="SPR_other" country="SPR" } } }\n'

    row = lookup(make_service(tmp_path / 'held', save(tail=held), CHARACTER_FILE))
    assert row['in_save']['held_by'] == 'SPR' and 'in_save_note' not in row

    row = lookup(make_service(tmp_path / 'absent', save(tail=other), CHARACTER_FILE))
    assert row['in_save_note'] == 'Not in this save: no country has recruited this character.'

    row = lookup(make_service(tmp_path / 'unrecorded', save(), CHARACTER_FILE))
    assert 'in_save' not in row
    assert row['in_save_note'] == 'This save has no character_manager block, so who holds this character is unknown.'


# finding intel4-13
def test_commander_is_joined_to_an_army_or_fleet_by_the_saved_id_and_type(tmp_path):
    def roster(name, spr):
        service = make_service(tmp_path / name, save(spr, tail=OFFICERS))
        intel = service.intel()
        tag, c = intel.country('')
        return service, intel.unit_leaders(tag, c)['by_token']

    # The only command is the fleet, led by { id=7 type=61 }: the admiral's pair, not Franco's { id=7 type=60 }.
    service, by_token = roster('fleet', FLEET)
    assert (by_token['SPR_admiral']['assigned_to'], by_token['SPR_admiral']['assigned_kind']) == ('Home Fleet', 'fleet')
    assert by_token['SPR_franco']['assigned'] is False and by_token['SPR_franco']['assigned_to'] is None
    marshal = call(service, 'hoi4_get_country_details', fields=['army'])['sections']['army']['commanders']['field_marshals'][0]
    assert marshal['key'] == 'SPR_franco' and marshal['assigned'] is False and 'assigned_to' not in marshal

    # An army led by { id=8 type=77 }: nobody in the roster has that pair (Mola is { id=8 type=60 }).
    service, by_token = roster('other_type', army_led_by('id=8 type=77'))
    assert by_token['SPR_mola']['assigned'] is False
    text = str(call(service, 'hoi4_get_army_theatres'))
    assert "'name': 'Mola'" not in text
    assert 'leader id present in save, but character_manager did not resolve it' in text

    # The pair matches: Mola leads the army, and the army names him.
    service, by_token = roster('pair', army_led_by('id=8 type=60'))
    assert by_token['SPR_mola']['assigned_to'] == '2nd Army'
    assert "'commander': {'name': 'Mola', 'role': 'corps_commander'" in str(call(service, 'hoi4_get_army_theatres'))

    # A reference saved without a type can only be matched by its id.
    service, by_token = roster('untyped', army_led_by('id=8'))
    assert by_token['SPR_mola']['assigned_to'] == '2nd Army'
    assert "'commander': {'name': 'Mola', 'role': 'corps_commander'" in str(call(service, 'hoi4_get_army_theatres'))


# finding intel4-14
def test_every_reader_sees_the_country_leader_role_in_either_saved_form(tmp_path):
    politics = 'parties={ fascism={ popularity=60 country_leader={ { character={ id=1 type=90 } } } } } political_power=100 ruling_party=fascism'
    forms = dict(container='country_leaders={ country_leader={ ideology=falangism traits={ dictator } } }',
                 bare_block='country_leader={ ideology=falangism traits={ dictator } }')
    for name, leader_role in forms.items():
        people = ('character_manager={ database={ character={ id={ id=1 type=90 } token="SPR_franco" name="Franco" country="SPR" '
                  '%s advisors={ advisor={ slot=political_advisor idea_token=franco_adv } } } } }\n') % leader_role
        intel = make_service(tmp_path / name, save(politics=politics, tail=people)).intel()
        _tag, c = intel.country('')
        assert intel.country_leaders(c, 'fascism')['ruling'] == 'SPR_franco', name
        assert intel.character_whereabouts('SPR_franco')[0]['roles'] == ['country_leader', 'advisors'], name
        assert leader_traits(intel, c, intel.politics(c)) == [('dictator', 'SPR_franco')], name


# finding intel4-19
def test_ruling_leader_is_kept_when_another_party_leader_is_not_resolved(tmp_path):
    game = {'localisation/english/x_l_english.yml': LOC + ' SPR_franco: "Francisco Franco"\n dictator: "Dictator"\n',
            'common/ideas/e.txt': 'ideas = { economy = { war_economy = { modifier = { consumer_goods_expected_value = 0.2 } } } }\n',
            'common/country_leader/t.txt': 'leader_traits = {\n dictator = { stability_factor = 0.10 }\n}\n',
            'common/decisions/categories/c.txt': 'SPR_cat = { }\n',
            'common/decisions/d.txt': ('SPR_cat = {\n'
                                       ' SPR_ruling = { available = { has_country_leader = { character = SPR_franco ruling_only = yes } } cost = 10 }\n'
                                       ' SPR_any_franco = { available = { has_country_leader = { character = SPR_franco } } cost = 10 }\n'
                                       ' SPR_any_other = { available = { has_country_leader = { character = SPR_other } } cost = 10 }\n}\n')}
    people = ('character_manager={ database={ character={ id={ id=1 type=90 } token="SPR_franco" name="x" country="SPR" '
              'country_leaders={ country_leader={ ideology=falangism traits={ dictator } } } } } }\n')

    def answers(name, other_party):
        politics = ('political_power=100 ruling_party=fascism ideas={ war_economy } parties={ fascism={ popularity=60 '
                    'country_leader={ { character={ id=1 type=90 } } } } %s }') % other_party
        service = make_service(tmp_path / name, save(politics=politics, tail=people), game)
        section = call(service, 'hoi4_get_country_details', fields=['politics'])['sections']['politics']
        return section, {k: r['ready'] for k, r in decision_rows(service).items()}

    resolved, ready = answers('resolved', '')
    assert resolved['country_leader'] == {'token': 'SPR_franco', 'name': 'Francisco Franco'}
    assert ready == dict(SPR_ruling='yes', SPR_any_franco='yes', SPR_any_other='no')

    # The democratic party's leader id 77 is not in character_manager; the ruling leader id 1 is.
    partly, ready = answers('partly', 'democratic={ popularity=40 country_leader={ { character={ id=77 type=90 } } } }')
    assert partly['country_leader'] == resolved['country_leader']
    # 69 % with the ruling leader's trait line (+10 points), 59 % when the leader is lost.
    assert partly['stability_estimate']['estimated_pct'] == resolved['stability_estimate']['estimated_pct'] == 69.0
    assert any(line['source'] == 'country_leader_trait' for line in partly['stability_estimate']['lines'])
    # Franco is known to lead a party; whether the unresolved leader is SPR_other cannot be said.
    assert ready == dict(SPR_ruling='yes', SPR_any_franco='yes', SPR_any_other='unknown')


# finding intel4-25
def test_admiral_skills_keep_their_own_names_and_the_diplomacy_field_still_answers(tmp_path):
    service = make_service(tmp_path, save(FLEET, tail=OFFICERS))
    intel = service.intel()
    tag, c = intel.country('')
    by_token = intel.unit_leaders(tag, c)['by_token']
    admiral, marshal = by_token['SPR_admiral'], by_token['SPR_franco']
    assert (admiral['maneuvering'], admiral['coordination'], admiral['planning'], admiral['logistics']) == (4, 2, None, None)
    assert (marshal['planning'], marshal['logistics'], marshal['maneuvering'], marshal['coordination']) == (5, 1, None, None)
    sections = call(service, 'hoi4_get_country_details', fields=['diplomacy', 'logistics'])['sections']
    assert set(sections) == {'diplomacy', 'logistics'}
