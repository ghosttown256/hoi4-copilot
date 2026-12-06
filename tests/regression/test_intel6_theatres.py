"""hoi4_get_army_theatres: every shortened list says so, a cut army can be asked for by name,
enemy states and ports behind a front come nearest first, and the legend fits the answer."""
import re

from _builders_intel6 import answer, armies_of, army, call, divisions, make_game, make_service, relations, save_text, theatre, war

ENEMIES = [f'E{i:02d}' for i in range(1, 13)]


def _cut_paths(wire):
    return {row['path']: (row['returned'], row['total']) for row in wire['data'].get('lists_cut') or []}


# finding regress1-03
def test_orders_enemy_fronts_and_pockets_that_are_shortened_carry_a_count(tmp_path):
    # Eight orders in one army and twelve front segments, each against another country at war.
    orders = ' '.join(f'order_instance={{ type=1 unique="Region {i}" postfix="o_offensive_{i}" states={{ {i} }} }}' for i in range(1, 9))
    fronts = [f'front={{ id={{ id={900 + i} type=60 }} enemies={{ "{tag}" }} provinces={{ {300 + i} {400 + i} }} }}' for i, tag in enumerate(ENEMIES)]
    player = (f'capital=1 {relations(*(war("SPR", tag) for tag in ENEMIES))} units={{ {divisions([100])} }} '
              f'theatres={{ {theatre(*fronts, army(584, "Army X", [1], orders))} }}')
    save = save_text({1: 'owner="SPR"'}, {'SPR': player, **{tag: 'units={}' for tag in ENEMIES}})
    wire, _ = answer(make_service(tmp_path / 'lists', save), 'hoi4_get_army_theatres')
    row = wire['data']['theatres'][0]
    assert len(row['armies'][0]['orders']) == 6 and row['armies'][0]['orders_cut'] == {'total': 8, 'returned': 6, 'truncated': True}
    assert len(row['enemy_fronts']) == 10 and row['enemy_fronts_cut'] == {'total': 12, 'returned': 10, 'truncated': True}
    paths = _cut_paths(wire)
    # data.lists_cut names the list that was cut, once.
    assert paths['theatres[*].armies[*].orders'] == (6, 8) and paths['theatres[*].enemy_fronts'] == (10, 12)
    assert not [path for path in paths if path.endswith('_cut')]
    assert any('data.lists_cut' in note for note in wire['notes'])

    # 100 home | 101 enemy | 102 own | 103 enemy | ... | 108 own: four one-province pockets of one army.
    strip = list(range(100, 109))
    game = make_game(tmp_path / 'pockets', [strip], {1: [100], **{10 + i: [100 + i] for i in range(1, 9)}}, names={1: 'Castile'})
    player = (f'capital=1 {relations(war("SPR", "ENG"))} units={{ {divisions([102, 104, 106, 108], first_id=21)} }} '
              f'theatres={{ {theatre(army(584, "Army X", [21, 22, 23, 24]))} }}')
    states = {1: 'owner="SPR"', **{10 + i: f'owner="{"ENG" if i % 2 else "SPR"}"' for i in range(1, 9)}}
    save = save_text(states, {'SPR': player, 'ENG': 'capital=11 units={}'})
    wire, _ = answer(make_service(tmp_path / 'pockets', save, game), 'hoi4_get_army_theatres')
    enc = wire['data']['theatres'][0]['armies'][0]['encirclement']
    assert enc['cut_off_divisions'] == 4 and len(enc['pockets']) == 3
    assert enc['pockets_cut'] == {'total': 4, 'returned': 3, 'truncated': True}
    assert _cut_paths(wire)['theatres[*].armies[*].encirclement.pockets'] == (3, 4)


def _thirty_armies(root):
    """One theatre with 30 armies; the last eight are the smallest, so the usual 22 leave them out."""
    units, armies, next_id = [], [], 1
    for number in range(30):
        ids = list(range(next_id, next_id + (3 if number < 22 else 2)))
        next_id += len(ids)
        units.append(divisions([1] * len(ids), first_id=ids[0]))
        armies.append(army(300 + number, f'{number + 1}. Army', ids))
    player = f'capital=1 units={{ {" ".join(units)} }} theatres={{ {theatre(*armies, name="Western Theatre")} }}'
    return make_service(root, save_text({1: 'owner="SPR"'}, {'SPR': player}))


# finding regress3-01, claims1-09, docs-04
def test_armies_left_out_of_a_theatre_are_counted_and_can_be_asked_for(tmp_path):
    svc = _thirty_armies(tmp_path)
    wire, text = answer(svc, 'hoi4_get_army_theatres')
    row = wire['data']['theatres'][0]
    assert len(text) < 36000 and len(row['armies']) == 22 and '30. Army' not in armies_of(wire['data'])
    assert row['armies_total'] == 30 and row['armies_shown'] == 22            # the keys of earlier releases stay
    assert row['armies_cut'] == {'total': 30, 'returned': 22, 'truncated': True}
    assert _cut_paths(wire)['theatres[*].armies'] == (22, 30)
    intel = svc.intel()
    # A higher limit, or the army's name, reaches the armies that were left out.
    everything = intel.army_theatres('SPR', limit=30)['theatres'][0]
    assert len(everything['armies']) == 30 and 'armies_cut' not in everything
    named = intel.army_theatres('SPR', army='30. army')
    assert [a['name'] for a in named['theatres'][0]['armies']] == ['30. Army'] and named['army_filter'] == '30. army'
    several = intel.army_theatres('SPR', army='23. Army, 24. Army')
    assert sorted(armies_of(several)) == ['23. Army', '24. Army']
    assert intel.army_theatres('SPR', theatre='western')['theatres_shown'] == 1
    nothing = intel.army_theatres('SPR', theatre='eastern')
    assert not nothing['theatres'] and nothing['theatres_total'] == 1 and 'Western Theatre' in nothing['match']


WIDTH, HEIGHT = 14, 10
GRID = [[1000 + row * WIDTH + column for column in range(WIDTH)] for row in range(HEIGHT)]


# finding intel6-06
def test_enemy_states_and_ports_behind_a_front_are_listed_nearest_first(tmp_path):
    # Columns 0-1 are the player's state 1; every further column is one enemy state. The far
    # columns get the low state ids, so neither id order nor set order is "nearest first".
    states, names = {1: [GRID[r][c] for r in range(HEIGHT) for c in (0, 1)]}, {1: 'Castile'}
    for state_id, column in enumerate(range(WIDTH - 1, 1, -1), start=2):
        states[state_id] = [GRID[r][column] for r in range(HEIGHT)]
        names[state_id] = f'Enemy column {column} (distance {column - 1})'
    # Six small ports far behind the front and one large port in the column that touches it.
    ports = [(0, 13, 1), (1, 12, 1), (2, 11, 1), (3, 10, 1), (0, 9, 1), (0, 8, 1), (9, 2, 10)]
    front = ' '.join(str(GRID[r][1]) for r in range(HEIGHT))
    order = 'order_instance={ type=2 unique="X" postfix="o_strat_offensive_default" root_front={ id=7 type=66 } }'
    player = (f'capital=1 {relations(war("SPR", "ENG"))} units={{ {divisions([GRID[0][1]])} }} theatres={{ '
              + theatre(army(583, 'Army', [1], order), f'front={{ id={{ id=7 type=66 }} provinces={{ {front} }} enemies={{ "ENG" }} }}') + ' }')
    save = save_text({s: f'owner="{"SPR" if s == 1 else "ENG"}"' for s in states}, {'SPR': player, 'ENG': 'capital=2 units={}'},
                     provinces=' '.join(f'{GRID[r][c]}={{ buildings={{ naval_base={{ level={level} }} }} }}' for r, c, level in ports))
    data = call(make_service(tmp_path, save, make_game(tmp_path, GRID, states, names=names)), 'hoi4_get_army_theatres')
    (row,) = data['theatres'][0]['enemy_fronts']
    assert row['enemies'] == 'ENG' and row['front_provinces'] == HEIGHT and row['states'] == ['Castile']
    distances = [int(re.search(r'distance (\d+)', name).group(1)) for name in row['enemy_states']]
    assert distances == list(range(1, 9)), row['enemy_states']
    assert row['enemy_states_cut'] == {'total': 12, 'returned': 8, 'truncated': True}
    assert row['enemy_ports'][0]['province'] == GRID[9][2] and row['enemy_ports'][0]['level'] == 10
    assert len(row['enemy_ports']) == 6 and row['enemy_ports_cut'] == {'total': 7, 'returned': 6, 'truncated': True}


def _explaining_characters(value, key=None):
    """Characters of the strings stored under evidence, note, legend and hint keys, at any depth."""
    if isinstance(value, dict):
        return sum(_explaining_characters(v, k) for k, v in value.items())
    if isinstance(value, list):
        return sum(_explaining_characters(v, key) for v in value)
    if isinstance(value, str) and key and (key in ('evidence', 'note', 'legend', 'hint') or key.endswith(('_note', '_notes'))):
        return len(value)
    return 0


# finding claims1-24, protocol-23
def test_the_legend_explains_only_what_the_answer_holds(tmp_path):
    empty = make_service(tmp_path / 'empty', save_text({1: 'owner="SPR"'}, {'SPR': 'stability=0.35 war_support=0.6 units={ } production={ }'}))
    wire, text = answer(empty, 'hoi4_get_army_theatres')
    assert wire['data']['layout_present'] is False and set(wire['data']) == {'tag', 'layout_present', 'evidence'}
    assert _explaining_characters(wire['data']) <= len(text) / 2, wire['data']['evidence']
    wire, text = answer(empty, 'hoi4_get_states', query='Atlantis')
    assert wire['data']['not_found'] == ['Atlantis'] and _explaining_characters(wire['data']) <= len(text) / 2, wire['data']

    player = f'capital=1 units={{ {divisions([1, 1])} }} theatres={{ {theatre(army(300, "1. Army", [1, 2]))} }}'
    plain = call(make_service(tmp_path / 'plain', save_text({1: 'owner="SPR"'}, {'SPR': player})), 'hoi4_get_army_theatres')
    assert plain['theatres'][0]['armies'][0]['divisions_count'] == 2
    # No front, port, pocket or army group is in this answer, so none of them is explained.
    for field in ('enemy_fronts', 'enemy_ports', 'enemy_pockets', 'army_group', 'encirclement'):
        assert field not in plain['evidence'], field


# finding intel6-25
def test_land_battles_army_group_orders_and_split_states_are_read(tmp_path):
    # Home state 1 (30 provinces) | state 2 whose two provinces are held by different countries | enemy state 3.
    home = list(range(1001, 1031))
    game = make_game(tmp_path, [home + [102, 103, 104]], {1: home, 2: [102, 103], 3: [104]}, names={1: 'Castile', 2: 'Border', 3: 'Kent'})
    battle = ('combat={ land_combat={ location=102 duration=36 attacker={ unit={ id=900 type=51 } } '
              'defender={ unit={ id=1 type=51 } } } }')
    group_order = 'order_instance={ type=1 unique="Hold" postfix="o_defensive_line" states={ 2 } }'
    player = (f'capital=1 {relations(war("SPR", "ENG"))} units={{ {divisions([102, 1001])} }} theatres={{ '
              + theatre(army(583, 'Border Army', [1, 2]),
                        f'field_marshal_group={{ id={{ id=400 type=59 }} name="Army Group West" orders_group={{ id=583 type=53 }} {group_order} }}') + ' }')
    save = save_text({1: 'owner="SPR"', 2: 'owner="SPR"', 3: 'owner="ENG"'},
                     {'SPR': player, 'ENG': f'capital=3 units={{ {divisions([103], first_id=900)} }}'},
                     root=battle, provinces='103={ controller="ENG" }')
    svc = make_service(tmp_path, save, game)
    data = call(svc, 'hoi4_get_army_theatres')
    row = armies_of(data)['Border Army']
    assert row['army_group'] == 'Army Group West' and row['orders_from_army_group'][0]['states'] == ['Border (2)']
    assert row['encirclement'] == {'cut_off_divisions': 0, 'divisions_on_land': 2}
    assert row['combat'] == {'battles': 1, 'divisions_attacking': 0, 'divisions_defending': 1, 'states': ['Border'], 'max_duration_hours': 36}
    # The enemy's two provinces with its capital are closed in by the player's land.
    assert [(p['kind'], p['enemy_divisions'], p['ring_held_by']) for p in data['enemy_pockets']] == [('capital_pocket', 1, ['SPR'])]
    states = call(svc, 'hoi4_get_states', controlled_by='SPR')
    assert states['controlled_own'] == ['Castile'] and states['controlled_own_partly_held'] == ['Border']
    assert [(s['state'], s['province_control']) for s in states['controlled_split']] == [('Border', {'SPR': 1, 'ENG': 1})]


# finding claims1-22
def test_no_split_state_is_an_empty_list_when_province_control_is_saved(tmp_path):
    game = make_game(tmp_path, [[101, 102, 103]], {1: [101, 102], 2: [103]}, names={1: 'Castile', 2: 'Kent'})
    countries = {'SPR': 'capital=1', 'ENG': 'capital=2'}
    saved = make_service(tmp_path / 'saved', save_text({1: 'owner="SPR"', 2: 'owner="ENG"'}, countries, provinces='103={ controller="ENG" }'), game)
    assert call(saved, 'hoi4_get_states', controlled_by='SPR')['controlled_split'] == []
