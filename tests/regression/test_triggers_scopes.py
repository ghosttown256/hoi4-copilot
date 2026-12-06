"""Trigger evaluator: which country or state a rule is checked against, and what FROM is."""
from hoi4_copilot import triggers as T

from _builders_triggers import context, decision_rows, make_game, make_save, make_service, ready


# finding triggers-01
def test_variables_and_arrays_in_a_state_scope_are_the_states_own(tmp_path):
    # The country's unrest is 5; state 2 saves unrest=1 and an array `tagged` holding 7; state 1 saves no variables.
    save = make_save(' 1={ owner="SPR" }\n 2={ owner="POR" controller="SPR" variables={ unrest=1 tagged^0=7 } }',
                     spr='variables={ unrest=5 }')
    game = make_game(tmp_path, '''
 d_country = { available = { check_variable = { unrest > 3 } } }
 d_state = { available = { 2 = { check_variable = { unrest > 3 } } } }
 d_state_long = { available = { 2 = { check_variable = { var = unrest value = 3 compare = greater_than } } } }
 d_state_bare = { available = { 1 = { check_variable = { unrest > 3 } } } }
 d_target = { state_target = yes targets = { 2 } target_trigger = { FROM = { check_variable = { unrest > 3 } } } }
 d_array = { available = { 2 = { is_in_array = { array = tagged value = 7 } } } }
 d_array_not = { available = { NOT = { 2 = { is_in_array = { array = tagged value = 7 } } } } }
 d_array_bare = { available = { 1 = { is_in_array = { array = tagged value = 7 } } } }''')
    rows = decision_rows(make_service(tmp_path, save, game))
    assert rows['d_country']['ready'] == 'yes' and rows['d_country']['variables'] == {'unrest': 5}
    # State 2's own unrest is 1, so "unrest > 3" fails there whatever the country's number is.
    assert rows['d_state']['ready'] == 'no' and rows['d_state_long']['ready'] == 'no'
    assert rows['d_target']['ready'] == 'no' and not rows['d_target'].get('ready_targets')
    # A state without a variables block: not known, and never the country's value.
    assert rows['d_state_bare']['ready'] == 'unknown'
    # The row's evidence is for the country's own scope only.
    assert 'variables' not in rows['d_state'] and 'variables' not in rows['d_state_bare']
    assert rows['d_array']['ready'] == 'yes' and rows['d_array_not']['ready'] == 'no'
    assert rows['d_array_bare']['ready'] == 'unknown'


# finding triggers-05
def test_from_is_the_target_whatever_scope_the_rule_stands_in(tmp_path):
    # SPR owns state 1 and carries dynamic modifier dm1; POR owns state 2.
    save = make_save(' 1={ owner="SPR" }\n 2={ owner="POR" controller="SPR" }',
                     spr='dynamic_modifier={ modifier={ modifier=dm1 } }')
    game = make_game(tmp_path, '''
 d_owner_dm = { available = { 1 = { owner = { has_dynamic_modifier = { modifier = dm1 } } } } }
 d_target_owner_dm = { state_target = yes targets = { 1 } target_trigger = { FROM = { owner = { has_dynamic_modifier = { modifier = dm1 } } } } }
 d_state_in_quantifier = { state_target = yes targets = { 1 2 } target_trigger = { any_owned_state = { FROM = { is_owned_by = POR } } } }
 d_state_in_number = { state_target = yes targets = { 1 2 } target_trigger = { 1 = { FROM = { is_owned_by = POR } } } }
 d_country_in_state = { targets = { POR } target_trigger = { 1 = { FROM = { tag = POR } } } }
 d_country_in_quantifier = { targets = { POR } target_trigger = { any_owned_state = { FROM = { tag = POR } } } }''')
    rows = decision_rows(make_service(tmp_path, save, game))
    # owner = { } is a country scope: the modifier asked for is the owner's, not the state's.
    assert rows['d_owner_dm']['ready'] == 'yes' and rows['d_target_owner_dm']['ready'] == 'yes'
    # FROM stays the target state inside another state scope: only state 2 is POR's.
    for key in ('d_state_in_quantifier', 'd_state_in_number'):
        assert (rows[key]['ready'], rows[key]['targets_ready']) == ('yes', 1), rows[key]
        assert rows[key]['ready_targets'] == [2], rows[key]
    # FROM stays the target country inside a state scope.
    assert rows['d_country_in_state']['ready'] == 'yes' and rows['d_country_in_quantifier']['ready'] == 'yes'


# finding triggers-08
def test_controller_scope_is_unknown_when_the_holder_of_the_state_is_unknown(tmp_path):
    # No game map and one province held by somebody else: who holds state 1 cannot be told.
    save = make_save(root='provinces={ 100={ controller="ENG" } }')
    game = make_game(tmp_path, '''
 d_rule = { available = { 1 = { is_controlled_by = ROOT } } }
 d_scope = { available = { 1 = { controller = { tag = SPR } } } }
 d_scope_not = { available = { 1 = { NOT = { controller = { tag = SPR } } } } }''')
    service = make_service(tmp_path, save, game)
    assert context(service)['states'][1]['control'] is None
    assert ready(service) == {'d_rule': 'unknown', 'd_scope': 'unknown', 'd_scope_not': 'unknown'}


# finding triggers-17
def test_a_neighbour_the_save_does_not_hold_keeps_any_neighbor_state_unknown(tmp_path):
    rules = '''
 d_neighbour = { available = { 1 = { any_neighbor_state = { is_owned_by = POR } } } }
 d_neighbour_not = { available = { NOT = { 1 = { any_neighbor_state = { is_owned_by = POR } } } } }'''
    # One strip 102 | 101 | 103: state 1 touches states 2 and 3.
    world = ([102, 101, 103], {1: [101], 2: [102], 3: [103]})
    full = make_save(' 1={ owner="SPR" }\n 2={ owner="ENG" }\n 3={ owner="POR" }')
    assert ready(make_service(tmp_path / 'full', full, make_game(tmp_path / 'full', rules, world=world))) == {
        'd_neighbour': 'yes', 'd_neighbour_not': 'no'}
    # State 3, the neighbour that would pass, is not in this save.
    partial = make_save(' 1={ owner="SPR" }\n 2={ owner="ENG" }')
    assert ready(make_service(tmp_path / 'partial', partial, make_game(tmp_path / 'partial', rules, world=world))) == {
        'd_neighbour': 'unknown', 'd_neighbour_not': 'unknown'}


# finding triggers-18
def test_a_state_without_a_saved_owner_is_not_owned_by_nobody(tmp_path):
    save = make_save(' 1={ owner="SPR" }\n 2={ manpower=5 }')
    game = make_game(tmp_path, '''
 d_owns = { available = { owns_state = 2 } }
 d_owned_by = { available = { 2 = { is_owned_by = SPR } } }
 d_not = { available = { NOT = { owns_state = 2 } } }
 d_full = { available = { has_full_control_of_state = 2 } }
 d_owns_1 = { available = { owns_state = 1 } }''')
    got = ready(make_service(tmp_path, save, game))
    assert got == {'d_owns': 'unknown', 'd_owned_by': 'unknown', 'd_not': 'unknown', 'd_full': 'unknown', 'd_owns_1': 'yes'}


# finding triggers-24
def test_a_quantifier_that_does_not_name_the_target_is_walked_once(tmp_path, monkeypatch):
    states = '\n'.join(' %d={ owner="%s" }' % (i, 'SPR' if i <= 20 else 'POR') for i in range(1, 121))
    rule = 'NOT = { any_owned_state = { has_state_flag = done } }'
    game = make_game(tmp_path, ' d_all = { state_target = yes target_trigger = { FROM = { is_owned_by = ROOT } %s } }' % rule)
    service = make_service(tmp_path, make_save(states), game)
    walks = []
    original = T._quantified_states

    def counting(kind, block, tag, ctx):
        walks.append(kind)
        return original(kind, block, tag, ctx)

    monkeypatch.setattr(T, '_quantified_states', counting)
    row = decision_rows(service)['d_all']
    # No state saves a flags block, so the rule itself is unknown for each of the 20 owned candidates.
    assert row['ready'] == 'unknown' and row['targets_unknown'] == 20, row
    assert walks == ['any_owned_state'], f'state table walked {len(walks)} times for 120 candidate states'


# finding peace-04 (the same rule in the requirement evaluator)
def test_full_control_of_a_state_does_not_ask_for_ownership():
    occupied = {'owner': 'POR', 'control': {'SPR'}}
    assert T._state_rule('is_fully_controlled_by', occupied, 'SPR') is True
    assert T._state_rule('has_full_control_of_state', occupied, 'SPR') is True
    assert T._state_rule('is_owned_by', occupied, 'SPR') is False
    assert T._state_rule('is_fully_controlled_by', {'owner': 'SPR', 'control': {'SPR', 'POR'}}, 'SPR') is False
    assert T._state_rule('is_fully_controlled_by', {'owner': 'SPR', 'control': None}, 'SPR') is None
