"""Pockets in hoi4_get_army_theatres: which land counts as friendly, when divisions are cut off,
and how pockets are listed. Synthetic maps: one row of provinces, west to east."""
from _builders_intel6 import armies_of, army, call, divisions, make_game, make_service, relations, save_text, theatre, war

HOME = list(range(1001, 1031))   # 30 provinces: larger than the 25-province capital-pocket rule


def _player(units, armies, relation_entries=(), extra=''):
    return (f'capital=1 stability=0.5 war_support=0.5 {relations(*relation_entries)} '
            f'units={{ {units} }} theatres={{ {theatre(*armies)} }} {extra}')


def _island_world(root, at_war):
    """Home | sea | the player's island | sea | another country's land."""
    game = make_game(root, [HOME + [2000, 3001, 3002, 2001, 4001, 4002]], {1: HOME, 2: [3001, 3002], 3: [4001, 4002]},
                     sea={2000, 2001}, names={1: 'Castile', 2: 'Balearics', 3: 'Kent'})
    player = _player(divisions([3001, 1005]), [army(581, 'Island Garrison', [1]), army(582, 'Home Army', [2])],
                     [war('SPR', 'ENG')] if at_war else [])
    save = save_text({1: 'owner="SPR"', 2: 'owner="SPR"', 3: 'owner="ENG"'}, {'SPR': player, 'ENG': 'capital=3 units={}'})
    svc = make_service(root, save, game)
    assert call(svc, 'hoi4_get_wars')['at_war'] is at_war
    return armies_of(call(svc, 'hoi4_get_army_theatres'))


# finding intel6-01, invariants-02, regress1-02
def test_island_garrison_is_no_pocket_without_hostile_land_around_it(tmp_path):
    for at_war in (False, True):
        armies = _island_world(tmp_path / str(at_war), at_war)
        island = armies['Island Garrison']
        assert island['located_in'][0]['state'] == 'Balearics'
        assert armies['Home Army']['encirclement']['cut_off_divisions'] == 0
        # Only sea separates the island from the capital and no enemy holds land next to it.
        assert island['encirclement']['cut_off_divisions'] == 0, island['encirclement']
        assert not [p for p in island['encirclement'].get('pockets', []) if p.get('cut_off')]


THIRD, ENEMY = [1101, 1102], [1201, 1202]


def _third_country_world(root, grid, third, link, division_at, enemy_capital=4, enemy_divisions=''):
    entries = [war('SPR', 'ENG')]
    if link == 'puppet':
        entries.append(f'{third}={{ puppet={{ first="SPR" second="{third}" autonomy_state="autonomy_puppet" freedom_level=0 }} }}')
    if link == 'access':
        entries.append(f'{third}={{ military_access={{ first="SPR" second="{third}" }} }}')
    faction = f'faction={{ name="Synthetic Pact" members={{ "SPR" "{third}" }} }}' if link == 'faction' else ''
    player = _player(divisions([division_at, division_at]), [army(583, 'Expeditionary Army', [1, 2])], entries)
    save = save_text({1: 'owner="SPR"', 3: f'owner="{third}"', 4: 'owner="ENG"', 5: 'owner="ENG"'},
                     {'SPR': player, third: 'capital=3 units={}', 'ENG': f'capital={enemy_capital} units={{ {enemy_divisions} }}'},
                     root=faction)
    game = make_game(root, [grid], {1: HOME, 3: THIRD, 4: ENEMY[:1], 5: ENEMY[1:]}, names={1: 'Castile', 3: 'Bissau', 4: 'Dakar', 5: 'Thies'})
    return call(make_service(root, save, game), 'hoi4_get_army_theatres')


# finding intel6-04
def test_land_of_a_subject_or_of_a_country_granting_access_is_friendly_in_pocket_checks(tmp_path):
    # Home | the third country | the enemy: the player's divisions stand on the third country's land,
    # which joins the home area and the capital behind them.
    for third, link in (('POR', 'faction'), ('POR', 'puppet'), ('FRA', 'access')):
        data = _third_country_world(tmp_path / link, HOME + THIRD + ENEMY, third, link, 1102)
        enc = data['theatres'][0]['armies'][0]['encirclement']
        assert enc == {'cut_off_divisions': 0, 'divisions_on_land': 2}, (link, enc)
    # Home | the enemy with its capital and two divisions | the player's subject: the enemy is closed in.
    enemy_divisions = divisions([1201, 1202], first_id=900)
    data = _third_country_world(tmp_path / 'closed', HOME + ENEMY + THIRD, 'POR', 'puppet', 1030, enemy_divisions=enemy_divisions)
    assert [(p['kind'], p['enemy_divisions']) for p in data['enemy_pockets']] == [('capital_pocket', 2)]
    data = _third_country_world(tmp_path / 'no-capital', HOME + ENEMY + THIRD, 'POR', 'puppet', 1030, enemy_capital=99,
                                enemy_divisions=enemy_divisions)
    assert data['enemy_pockets'] and all('POR' not in p.get('neutral_border', []) for p in data['enemy_pockets'])


def _held_behind_the_enemy(root, names):
    """Home (state 1) | enemy state 4 | player-held states 5 and 6 behind it, one division in each."""
    game = make_game(root, [[100, 101, 103, 104, 105]], {1: [100, 101], 4: [103], 5: [104], 6: [105]}, names=names)
    player = _player(divisions([104, 105]), [army(583, 'Pocket Army', [1, 2])], [war('SPR', 'ENG')])
    save = save_text({1: 'owner="SPR"', 4: 'owner="ENG"', 5: 'owner="SPR"', 6: 'owner="SPR"'}, {'SPR': player, 'ENG': 'capital=4 units={}'})
    return call(make_service(root, save, game), 'hoi4_get_army_theatres')['theatres'][0]['armies'][0]['encirclement']


# finding intel6-07, regress1-01
def test_pocket_over_a_named_and_an_unnamed_state_is_answered(tmp_path):
    named = _held_behind_the_enemy(tmp_path / 'named', {1: 'Castile', 4: 'Dakar', 5: 'Pocketland', 6: 'Sixland'})
    assert named['cut_off_divisions'] == 2 and [p['pocket_states'] for p in named['pockets']] == [['Pocketland', 'Sixland']]
    # Without a name the state appears by its id; sorting a name next to a number must not fail the tool.
    mixed = _held_behind_the_enemy(tmp_path / 'mixed', {1: 'Castile', 4: 'Dakar', 5: 'Pocketland'})
    assert len(mixed['pockets']) == 1 and {str(s) for s in mixed['pockets'][0]['pocket_states']} == {'Pocketland', '6'}
    assert mixed['pockets'][0]['ring_held_by'] == ['ENG'] and mixed['pockets'][0]['cut_off'] is True


# finding intel6-12
def test_two_separate_pockets_in_one_state_stay_two_rows(tmp_path):
    # 100 101 | 103 | 104 | 106 | 105 | 107: provinces 104 (with a naval base) and 105 are two
    # one-province pockets of the same state, separated by enemy-held 106.
    game = make_game(tmp_path, [[100, 101, 103, 104, 106, 105, 107]], {1: [100, 101], 4: [103, 107], 5: [104, 105, 106]},
                     names={1: 'Castile', 4: 'Dakar', 5: 'Big State'})
    player = _player(divisions([104, 105]), [army(583, 'Pocket Army', [1, 2])], [war('SPR', 'ENG')])
    save = save_text({1: 'owner="SPR"', 4: 'owner="ENG"', 5: 'owner="SPR"'}, {'SPR': player, 'ENG': 'capital=4 units={}'},
                     provinces='106={ controller="ENG" } 104={ buildings={ naval_base={ level=5 } } }')
    enc = armies_of(call(make_service(tmp_path, save, game), 'hoi4_get_army_theatres'))['Pocket Army']['encirclement']
    assert enc['cut_off_divisions'] == 2
    assert [p['divisions'] for p in enc['pockets']] == [1, 1], enc['pockets']
    assert sum('port_in_pocket' in p for p in enc['pockets']) == 1
    # Only the division in the pocket with the naval base is told that supply may come by sea.
    assert sum(p['divisions'] for p in enc['pockets'] if 'by sea' in p.get('note', '')) == 1
