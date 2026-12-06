"""hoi4_get_logistics, hoi4_get_borders and the other map tools: whose land counts as the player's side,
what is said when no supply hub is in reach, and what stays unknown without province records."""
from _builders_intel5 import army, ask, division, make_game, make_service, puppet, save_text, strip_game, war

THREE_STATES = {1: [1, 2, 3], 2: [4, 5], 3: list(range(6, 41))}
THREE_NAMES = {1: 'Castile', 2: 'Aragon', 3: 'Dakar'}


def one_army_save(location, provinces, capital=2, states='1={ owner="AAA" } 2={ owner="AAA" } 3={ owner="AAA" }', relations=''):
    country = (' AAA={ capital=%d diplomacy={ active_relations={ %s } }\n  units={ %s %s }\n  theatres={ theatre={ %s } } }'
               % (capital, relations, division(1, location), division(2, location), army('1st Army', [1, 2])))
    return save_text(country, states=states, provinces=provinces)


def first_army(tmp_path, save, **arguments):
    game = strip_game(tmp_path / 'game', 40, THREE_STATES, THREE_NAMES)
    data = ask(make_service(tmp_path / 'a', save, game), 'hoi4_get_logistics', **arguments)
    return data, data['armies'][0]


# finding invariants-05
def test_a_subject_outside_the_faction_is_on_the_players_side_on_the_map(tmp_path):
    # Land strip of 12 states with two provinces each: NEU 1-2, AAA 3-5, SUB 6-8, BBB 9-12; one sea province above.
    # AAA is in no faction, SUB is its puppet, both are at war with BBB.
    owner = {s: 'NEU' if s <= 2 else 'AAA' if s <= 5 else 'SUB' if s <= 8 else 'BBB' for s in range(1, 13)}
    land = list(range(1, 25))
    game = make_game(tmp_path / 'game', [[9001] * 24, land], {s: [2 * s - 1, 2 * s] for s in owner},
                     {s: f'State{s:02d}' for s in owner}, sea={9001}, regions={1: [9001], 2: land},
                     texts={'STRATEGICREGION_1': 'North Sea', 'STRATEGICREGION_2': 'Mainland'})
    wing = lambda ident, superiority: (
        'air_wing_pool={ definition=fighter air_base={ id=%d type=65 } air_wings={ id={ id=%d type=69 } name="Wing" count=40 '
        'mission={ active=yes effectiveness=0.9 executing_mission=air_superiority strategic_region=1 '
        'effective_air_superiority=%d effective_planes_count=40 } } }' % (ident, ident, superiority))
    countries = '\n'.join([
        ' AAA={ capital=3 diplomacy={ active_relations={ %s %s } }' % (puppet('AAA', 'SUB'), war('AAA', 'BBB', started_by_first=False)),
        '  units={ ' + division(1000, 6, 1) + ' ' + division(1001, 15, 1) + ' }',
        '  theatres={ theatre={ id={ id=15 type=67 } ' + army('Expeditionary Army', [1001]) + ' ' + army('Home Army', [1000]) + ' } } }',
        ' SUB={ capital=6 diplomacy={ active_relations={ %s } } }' % war('SUB', 'BBB', started_by_first=False),
        ' BBB={ capital=9 }', ' NEU={ capital=1 }'])
    tail = ('strategic_air={ AAA={ %s } SUB={ %s } BBB={ %s } }\n' % (wing(1, 30), wing(2, 33), wing(3, 45))
            + 'region={ 1={ dominance={ values={ { "AAA" { individual_ratio=0.5 current=120 target=200 } } '
              '{ "SUB" { individual_ratio=0.2 current=40 target=50 } } { "BBB" { individual_ratio=0.3 current=60 target=90 } } } } } }')
    hubs = ('5={ buildings={ supply_node={ level=1 } rail_way={ level=1 } } } '      # AAA's hub, in its capital state
            '13={ buildings={ supply_node={ level=1 } rail_way={ level=1 } } }')     # SUB's hub, in State07
    save = save_text(countries, states=' '.join(f'{s}={{ owner="{o}" }}' for s, o in owner.items()), provinces=hubs,
                     date='1942.3.1.1', tail=tail)
    service = make_service(tmp_path / 'a', save, game)

    region = ask(service, 'hoi4_get_sea_control', region='North Sea')['regions'][0]
    sides = {c['tag']: c['side'] for c in region['naval']['countries']}
    assert sides == {'AAA': 'own', 'SUB': 'allied', 'BBB': 'enemy'}
    assert region['air']['friendly_share_pct'] == round((30 + 33) / (30 + 33 + 45) * 100, 1)

    expedition = next(a for a in ask(service, 'hoi4_get_logistics')['armies'] if a['army'] == 'Expeditionary Army')
    hub = expedition['nearest_supply_hub']
    assert (hub['state'], hub['steps'], hub['divisions_over_4_steps']) == ('State07', 2, 0)

    armies = ask(service, 'hoi4_get_army_theatres')['theatres'][0]['armies']
    front = next(a for a in armies if a['name'] == 'Expeditionary Army')
    assert front['located_in'][0]['controlled_by'] == ['SUB']
    assert front['encirclement']['cut_off_divisions'] == 0


# finding intel5-02
def test_logistics_counts_the_hub_and_port_of_a_subject_outside_the_faction(tmp_path):
    game = strip_game(tmp_path / 'game', 6, {1: [1, 2, 3], 2: [4, 5, 6]}, {1: 'Castile', 2: 'Manila'})
    countries = (' AAA={ capital=1 diplomacy={ active_relations={ %s } }\n  units={ %s }\n  theatres={ theatre={ %s } } }\n PUP={ capital=2 units={} }'
                 % (puppet('AAA', 'PUP'), division(1, 6), army('Garrison', [1])))
    provinces = ('4={ buildings={ supply_node={ level=1 } rail_way={ level=1 } } } '
                 '5={ buildings={ naval_base={ level=5 } rail_way={ level=1 } } }')
    save = save_text(countries, states='1={ owner="AAA" } 2={ owner="PUP" }', provinces=provinces)
    data = ask(make_service(tmp_path / 'a', save, game), 'hoi4_get_logistics', states='Manila')
    garrison = data['armies'][0]
    assert garrison['nearest_supply_hub']['steps'] == 2 and garrison['nearest_supply_hub']['holder'] == 'PUP'
    assert garrison['nearest_port']['steps'] == 1
    state = data['states'][0]
    assert state['supply_hubs_count'] == 1 and state['nearest_hub_of_your_side']['steps'] == 0
    assert 'your subjects' in data['evidence']


# finding intel5-03
def test_no_hub_within_the_search_radius_is_said_outright(tmp_path):
    hub_in_2 = '2={ buildings={ supply_node={ level=1 } } }'
    data, near = first_army(tmp_path / 'near', one_army_save(12, hub_in_2))
    assert near['nearest_supply_hub']['steps'] == 10 and near['nearest_supply_hub']['divisions_over_4_steps'] == 2

    data, far = first_army(tmp_path / 'far', one_army_save(25, hub_in_2), states='Dakar')
    assert far['nearest_supply_hub'] == {'found': False, 'searched_steps': 14, 'divisions_over_4_steps': 2}
    assert far['nearest_port'] == {'found': False, 'searched_steps': 14}
    assert 'stops after 14 land steps' in data['evidence']
    # State 3 runs from province 6: its nearest hub is 4 steps away, in Castile.
    assert data['states'][0]['nearest_hub_of_your_side']['steps'] == 4

    # hoi4_get_borders looks 8 steps for a hub behind a border state and says so as well.
    # AAA holds West (1..15) and the border state Middle (16..20) without any hub; BBB holds East with one.
    game = strip_game(tmp_path / 'border' / 'game', 40, {1: list(range(1, 16)), 2: list(range(16, 21)), 3: list(range(21, 41))},
                      {1: 'West', 2: 'Middle', 3: 'East'})
    countries = ' AAA={ capital=1 diplomacy={ active_relations={ %s } } units={} }\n BBB={ capital=3 units={} }' % war('AAA', 'BBB')
    save = save_text(countries, states='1={ owner="AAA" } 2={ owner="AAA" } 3={ owner="BBB" }', provinces='39={ buildings={ supply_node={ level=1 } } }')
    borders = ask(make_service(tmp_path / 'border' / 'a', save, game), 'hoi4_get_borders', target='BBB')
    assert borders['direct']['own_state_supply'][0]['state'] == 'Middle'
    assert borders['direct']['own_state_supply'][0]['nearest_hub'] == {'found': False, 'searched_steps': 8}
    assert borders['direct']['target_state_supply'][0]['supply_hubs_count'] == 1
    assert 'searched up to 8 steps' in borders['note']


# finding claims1-02
def test_an_army_cut_off_from_every_hub_keeps_its_hub_keys(tmp_path):
    # Hub and port in province 1, the army in province 9, an enemy-held province (6) in between.
    provinces = '1={ buildings={ supply_node={ level=1 } naval_base={ level=2 } } } 6={ controller="ENG" }'
    data, cut_off = first_army(tmp_path / 'cut_off', one_army_save(9, provinces, relations=war('AAA', 'ENG')))
    hub = cut_off['nearest_supply_hub']
    assert hub['found'] is False and hub['divisions_over_4_steps'] == 2
    assert cut_off['nearest_port']['found'] is False
    assert 'within that many steps' in data['evidence'] and 'enemy holds' in data['evidence']

    # An island of two land provinces with sea on both sides: the walk runs out of land after one step.
    game = make_game(tmp_path / 'island' / 'game', [[90, 1, 2, 91, 3]], {1: [1, 2], 2: [3]}, {1: 'Island', 2: 'Mainland'}, sea={90, 91})
    countries = (' AAA={ capital=2 units={ %s }\n  theatres={ theatre={ %s } } }' % (division(1, 1), army('Island Guard', [1])))
    save = save_text(countries, states='1={ owner="AAA" } 2={ owner="AAA" }', provinces='3={ buildings={ supply_node={ level=1 } } }')
    guard = ask(make_service(tmp_path / 'island' / 'a', save, game), 'hoi4_get_logistics')['armies'][0]
    assert guard['nearest_supply_hub'] == {'found': False, 'searched_steps': 1, 'whole_area_searched': True, 'divisions_over_4_steps': 1}


# finding intel5-06
def test_a_hub_beside_the_railway_is_not_reported_as_rail_connected(tmp_path):
    def link(tmp, provinces, capital=2):
        _, row = first_army(tmp, one_army_save(5, provinces, capital))
        assert row['nearest_supply_hub']['province'] == 2
        return row['nearest_supply_hub']['rail_link']
    line = '3={ buildings={ rail_way={ level=1 } } } 4={ buildings={ rail_way={ level=1 } } }'
    on_the_line = link(tmp_path / 'on', '2={ buildings={ supply_node={ level=1 } rail_way={ level=1 } } } ' + line)
    assert on_the_line == {'connected': True, 'to': 'capital', 'via_rail_provinces': 2}
    beside = link(tmp_path / 'beside', '2={ buildings={ supply_node={ level=1 } } } ' + line)
    assert beside == {'connected': False, 'rail_in_province': False, 'rail_next_to': 1}
    # The far end follows the same rule: a port beside the line does not count either.
    port_beside = link(tmp_path / 'port', '1={ buildings={ naval_base={ level=5 } } } 2={ buildings={ supply_node={ level=1 } rail_way={ level=1 } } }', capital=3)
    assert port_beside == {'connected': False}

    # A hub that is still in the construction queue may start from the railway beside it, as documented.
    queue = 'production={ general_lines={ building={ building={ template=supply_node location=2 } produced=10 cost=100 priority=1 } } }'
    country = ' AAA={ capital=2 %s\n  units={ %s }\n  theatres={ theatre={ %s } } }' % (queue, division(1, 5), army('1st Army', [1]))
    game = strip_game(tmp_path / 'queued' / 'game', 40, THREE_STATES, THREE_NAMES)
    save = save_text(country, states='1={ owner="AAA" } 2={ owner="AAA" } 3={ owner="AAA" }', provinces=line)
    queued = ask(make_service(tmp_path / 'queued' / 'a', save, game), 'hoi4_get_logistics')['supply_hubs_queued'][0]
    assert queued['rail_in_province'] is False and queued['rail_next_to'] == 1
    assert queued['rail_link'] == {'connected': True, 'to': 'capital', 'via_rail_provinces': 2}


# finding intel5-11
def test_hubs_ports_and_rail_are_unknown_without_province_records_or_for_a_state_off_the_map(tmp_path):
    states = {1: [1, 2, 3], 2: [4, 5], 3: [6, 7, 8, 9, 10]}
    names = {1: 'Castile', 2: 'Aragon', 3: 'Dakar', 9: 'Nowhere'}
    country = ' AAA={ capital=1 units={ %s }\n  theatres={ theatre={ %s } } }' % (division(1, 5, 0.5), army('1st Army', [1]))
    owned = '1={ owner="AAA" } 2={ owner="AAA" } 3={ owner="AAA" } 9={ owner="AAA" }'

    def logistics(tmp, provinces, asked):
        game = strip_game(tmp / 'game', 10, states, names)
        return ask(make_service(tmp / 'a', save_text(country, states=owned, provinces=provinces), game), 'hoi4_get_logistics', states=asked)

    read = logistics(tmp_path / 'read', '2={ buildings={ supply_node={ level=1 } rail_way={ level=2 } } }', 'Castile, Aragon')
    rows = {row['state']: row for row in read['states']}
    assert rows['Castile']['supply_hubs_count'] == 1 and rows['Aragon']['supply_hubs_count'] == 0   # a real zero
    assert rows['Aragon']['ports_count'] == 0 and read['your_supply_hubs']['count'] == 1

    unread = logistics(tmp_path / 'unread', None, 'Castile, Aragon')
    assert unread['province_records'] is False and 'unknown, not zero' in unread['province_records_note']
    for row in unread['states']:
        assert not {'supply_hubs_count', 'ports_count', 'rail', 'nearest_hub_of_your_side'} & set(row), row
    assert unread['your_supply_hubs'] == {'known': False}
    first = unread['armies'][0]
    assert not {'nearest_supply_hub', 'nearest_port', 'rail_in_area'} & set(first), first
    assert first['condition']['avg_supply_pct'] == 50          # what the save does hold is still given

    off_map = logistics(tmp_path / 'off', '2={ buildings={ supply_node={ level=1 } } }', '9')['states'][0]
    assert off_map == {'state': 'Nowhere', 'on_map': False}


# finding regress1-07
def test_logistics_and_states_agree_that_a_save_without_province_records_has_unknown_ports(tmp_path):
    game = make_game(tmp_path / 'game', [[100, 102]], {1: [100], 3: [102]}, {1: 'Castile'})
    countries = ' SPR={ capital=1 units={ division={ id={ id=1 type=51 } location=100 } } }\n POR={ units={} }'
    owned = '1={ owner="SPR" } 3={ owner="POR" }'

    def answers(tmp, provinces):
        service = make_service(tmp, save_text(countries, states=owned, provinces=provinces, player='SPR'), game)
        return ask(service, 'hoi4_get_states', query='1')['states'][0], ask(service, 'hoi4_get_logistics', states='1')['states'][0]

    state, logistics = answers(tmp_path / 'with', '100={ controller="SPR" } 102={ controller="POR" }')
    assert state['naval_base'] == 0 and (logistics['supply_hubs_count'], logistics['ports_count']) == (0, 0)
    state, logistics = answers(tmp_path / 'without', None)
    assert 'naval_base' not in state
    assert 'supply_hubs_count' not in logistics and 'ports_count' not in logistics


# finding invariants-22
def test_state_control_agrees_across_tools_when_the_save_writes_both_controller_fields(tmp_path):
    # State 2 belongs to POR and is wholly held by SPR; the save says so on the state and on its provinces.
    # Which of the two fields a real save writes is still an open question; when it writes both, all tools agree.
    game = make_game(tmp_path / 'game', [[1, 2, 3, 4, 5, 6]], {1: [1, 2], 2: [3, 4], 3: [5, 6]},
                     {1: 'State01', 2: 'State02', 3: 'State03'}, texts={'SPR': 'Spain', 'POR': 'Portugal'}, regions={1: [1, 2, 3, 4, 5, 6]})
    states = ('1={ owner="SPR" manpower_pool={ available=1200 locked=200 total=1400 } buildings={ industrial_complex={ level=2 } } } '
              '2={ owner="POR" controller="SPR" manpower_pool={ available=1500 locked=1000 total=2500 } buildings={ industrial_complex={ level=3 } } } '
              '3={ owner="POR" manpower_pool={ available=700 locked=0 total=700 } }')
    countries = (' SPR={ capital=1 cores={ 1 } politics={ ruling_party=fascism political_power=20 } diplomacy={ active_relations={ %s } } }\n'
                 ' POR={ capital=3 cores={ 2 3 } politics={ ruling_party=democratic political_power=20 } }' % war('SPR', 'POR', started_by_first=True))
    save = save_text(countries, states=states, provinces='3={ controller="SPR" } 4={ controller="SPR" }', player='SPR')
    service = make_service(tmp_path / 'a', save, game)
    assert ask(service, 'hoi4_get_states', query='2')['states'][0]['controller'] == 'SPR'
    assert ask(service, 'hoi4_get_states', controlled_by='SPR')['controlled_foreign_state_count'] == 1
    section = ask(service, 'hoi4_get_country_details', fields=['logistics'])['sections']['logistics']
    assert section['state_manpower']['controlled_states'] == 2 and section['manpower_free'] == 2700
    owned = ask(service, 'hoi4_get_production')['sections']['production']['factory_summary']['factories_owned']
    assert owned['in_occupied_states']['civilian'] == 3


# finding invariants-21
def test_armies_are_unknown_not_none_when_the_save_holds_no_unit_data(tmp_path):
    game = strip_game(tmp_path / 'game', 10, {1: [1, 2, 3], 2: [4, 5]}, {1: 'Castile', 2: 'Aragon'})
    save = save_text(' AAA={ capital=1 }', states='1={ owner="AAA" } 2={ owner="AAA" }', provinces='2={ controller="AAA" }')
    data = ask(make_service(tmp_path / 'a', save, game), 'hoi4_get_logistics')
    assert 'armies' not in data and 'armies_total' not in data and 'unknown, not none' in data['armies_note']
    with_units = save_text(' AAA={ capital=1 units={ } theatres={ } }', states='1={ owner="AAA" } 2={ owner="AAA" }', provinces='2={ controller="AAA" }')
    data = ask(make_service(tmp_path / 'b', with_units, game), 'hoi4_get_logistics')
    assert data['armies'] == [] and data['armies_total'] == 0 and 'armies_note' not in data
