"""Peace conference prices: the conference's own factors, the state value and the cost-modifier triggers."""
import pytest

from hoi4_copilot import peace as P

from _builders_peace import (FACTORIES, GER, active_peace, bid, bidding, conference, make_game, make_service, state,
                             state_answer)

ONE_WINNER = dict(winners=GER)


def modifier(key, enable, multiplier, types='take_states', extra=''):
    return (f' {key} = {{ category = c_{key} peace_action_type = {types} {extra} '
            f'enable = {{ {enable} }} cost_multiplier = {multiplier} }}\n')


def verdicts(service, sid=16, giver='FRA'):
    """(active keys, unknown keys) of the cost modifiers for GER taking one state."""
    active, unknown = P.Peace(service.intel(None)).modifiers('take_states', 'GER', 'GER', giver, sid)
    return {m['key'] for m in active}, {m['key'] for m in unknown}


# finding peace-01
def test_rival_standing_demand_costs_more_and_an_open_contest_is_priced_as_a_rebid(tmp_path):
    states = state(1, 'GER') + state(2, 'ITA') + ''.join(state(i, 'FRA', buildings=FACTORIES) for i in (10, 11, 12))
    # Turn 1: Italy's demand on state 10 stands (status 2); Germany and Italy contest state 12 (status 3 each).
    history = {'GER': [bidding(bid('GER', 12, 3, cost=76))],
               'ITA': [bidding(bid('ITA', 10, 2, cost=76), bid('ITA', 12, 3, cost=76))]}
    service = make_service(tmp_path, make_game(tmp_path), states, ['GER', 'ITA', 'FRA'], active_peace(history=history))
    pc = conference(service)
    assert pc['turn'] == 2
    rows = {r['id']: r for r in pc['state_prices']}

    untouched = state_answer(service, 11)['take_state']
    assert untouched == {'cost': 76, 'multiplied_by': 1.0}

    standing = state_answer(service, 10)['take_state']
    assert rows[10]['demanded_by'] == ['Italy']
    assert standing['by_category'] == {'rival_bid_standing': 1.15}
    assert standing['cost'] == rows[10]['take_cost'] == 87          # 76 x 1.15 = 87.4

    contest = state_answer(service, 12)['take_state']
    assert pc['demands_by_loser'][0]['contested_states'] == ['State12']
    assert contest['by_category'] == {'contested_before': 1.2}      # the re-bid, not a rival's standing demand
    assert contest['cost'] == rows[12]['take_cost'] == 91           # 76 x 1.2 = 91.2


# finding invariants-19
@pytest.mark.parametrize('rival_status', [2, 3])
def test_rival_bid_standing_goes_with_the_status_the_module_words_as_standing(tmp_path, rival_status):
    states = state(1, 'GER') + state(2, 'ITA') + state(10, 'FRA') + state(11, 'FRA')
    history = {'GER': [bidding()], 'ITA': [bidding(bid('ITA', 10, rival_status))]}
    service = make_service(tmp_path, make_game(tmp_path), states, ['GER', 'ITA', 'FRA'], active_peace(history=history))
    pz = P.Peace(service.intel(None))
    worded_as_standing = P.BID_STATUS[rival_status].startswith('standing')
    assert ('rival_bid_standing' in pz.bid_factor('GER', 10, pz.turn())) == worded_as_standing
    # The rule text of the same answer and the price agree.
    pc = conference(service)
    assert 'demanded in an earlier turn costs you x1.15 more' in pc['rules']['contested']
    rows = {r['id']: r for r in pc['state_prices']}
    assert rows[10]['take_cost'] == (30 if worded_as_standing else 26) and rows[11]['take_cost'] == 26   # 26 x 1.15 = 29.9


# finding peace-03
def test_exists_is_answered_from_the_state_owners(tmp_path):
    mods = (modifier('gone_exists', 'AUS = { exists = yes }', 2)
            + modifier('gone_not_exists', 'AUS = { exists = no }', 0.5)
            + modifier('giver_exists', 'FROM.FROM = { exists = yes }', 3))
    # AUS has a country block, as every tag has in a save, and owns no state.
    service = make_service(tmp_path, make_game(tmp_path, mods), state(1, 'GER') + state(16, 'FRA'), ['GER', 'FRA', 'AUS'],
                           active_peace(**ONE_WINNER))
    active, unknown = verdicts(service)
    assert active == {'gone_not_exists', 'giver_exists'} and not unknown
    assert state_answer(service, 16)['take_state']['cost'] == 39   # 26 x 3 x 0.5


# finding peace-04
def test_is_fully_controlled_by_does_not_ask_for_ownership(tmp_path, monkeypatch):
    mods = (modifier('held', 'FROM.FROM.FROM = { is_controlled_by = ROOT.FROM }', 0.8)
            + modifier('held_full', 'FROM.FROM.FROM = { is_fully_controlled_by = ROOT.FROM }', 0.5))
    states = (state(1, 'GER') + state(16, 'FRA', controller='GER', buildings=FACTORIES)
              + state(17, 'FRA', buildings=FACTORIES))
    service = make_service(tmp_path, make_game(tmp_path, mods), states, ['GER', 'FRA'], active_peace(**ONE_WINNER))
    # A state its owner holds is a definite no for both.
    assert verdicts(service, 17) == (set(), set())
    # The loser's state the taker holds: this game folder has no map, so control per province is not known
    # and the modifier is listed as unknown. It is never dropped.
    assert verdicts(service, 16) == ({'held'}, {'held_full'})
    take = state_answer(service, 16)['take_state']
    assert take['cost'] == 61 and take['cost_range'] == [30, 61]   # 76 x 0.8 = 60.8; with x0.5: 30.4
    # With control per province known, the answer is settled either way.
    intel = service.intel(None)
    monkeypatch.setattr(intel, 'state_control', lambda sid: {'GER': 4})
    assert verdicts(service, 16) == ({'held', 'held_full'}, set())
    monkeypatch.setattr(intel, 'state_control', lambda sid: {'GER': 3, 'FRA': 1})
    assert verdicts(service, 16) == ({'held'}, set())


# finding peace-06
def test_scope_word_as_trigger_value_is_resolved_in_any_letter_case(tmp_path):
    mods = (modifier('same_gov', 'FROM.FROM = { has_government = ROOT }', 0.9)
            + modifier('orig_tag', 'FROM = { original_tag = ROOT }', 0.7)
            + modifier('lower_tag', 'FROM = { tag = root }', 0.6)
            + modifier('upper_tag', 'FROM = { tag = ROOT }', 0.5)
            + modifier('not_same_gov', 'FROM.FROM = { NOT = { has_government = ROOT } }', 2)
            + modifier('no_such_scope', 'FROM = { tag = PREV.PREV }', 4))
    # Both countries are saved with the same ruling party; negotiator and taker are both GER.
    service = make_service(tmp_path, make_game(tmp_path, mods), state(1, 'GER') + state(16, 'FRA'), ['GER', 'FRA'],
                           active_peace(**ONE_WINNER))
    active, unknown = verdicts(service)
    assert active == {'same_gov', 'orig_tag', 'lower_tag', 'upper_tag'}
    # A scope word that leads nowhere is unknown, not a tag that does not match.
    assert unknown == {'no_such_scope'}


# finding peace-07
@pytest.mark.parametrize('layout', ['%s', 'factions={ %s }'], ids=['root', 'container'])
def test_faction_rule_modifiers_apply_in_both_faction_layouts(tmp_path, layout):
    mods = (modifier('fac_discount', 'always = yes', 0.5, extra='faction_modifier = yes')
            + modifier('same_faction', 'is_in_faction_with = ITA', 3))
    # Three rules: the definition index reads a file with fewer top-level entries differently.
    rules = ''.join(f'rule_{x} = {{ peace_action_modifiers = {{ {m} }} }}\n'
                    for x, m in (('a', 'fac_discount'), ('b', 'other'), ('c', 'third')))
    faction = 'faction={ name="Axis" members={ "GER" "ITA" } rule_status={ rules={ rule_a rule_b } } }'
    service = make_service(tmp_path, make_game(tmp_path, mods, faction_rules=rules),
                           state(1, 'GER') + state(2, 'ITA') + state(16, 'FRA'), ['GER', 'ITA', 'FRA'],
                           active_peace(), extra_root=layout % faction)
    assert P.Peace(service.intel(None)).faction_rules('GER') == ['rule_a', 'rule_b']
    take = state_answer(service, 16)['take_state']
    assert take['cost'] == 39 and take['by_category'] == {'c_fac_discount': 0.5, 'c_same_faction': 3.0}   # 26 x 0.5 x 3


# finding peace-17
def test_unsure_rows_of_hoi4_get_wars_carry_their_range(tmp_path):
    # A trigger the evaluator does not know leaves the x2 modifier unknown for both actions.
    mods = modifier('unk', 'some_engine_only_trigger = yes', 2, types='{ take_states puppet }')
    service = make_service(tmp_path, make_game(tmp_path, mods), state(1, 'GER') + state(11, 'FRA') + state(12, 'FRA'),
                           ['GER', 'FRA'], active_peace(**ONE_WINNER))
    assert state_answer(service, 11)['take_state']['cost_range'] == [26, 52]
    pc = conference(service)
    row = next(r for r in pc['state_prices'] if r['id'] == 11)
    assert (row['take_cost'], row['cost_unsure'], row['cost_range']) == (26, True, [26, 52])
    loser = pc['per_loser'][0]
    assert (loser['take_all_states'], loser['cost_unsure']) == (52, True)
    assert loser['take_all_states_range'] == [52, 104] and loser['puppet_range'] == [52, 104]
    assert 'cost_range' in pc['evidence']


# finding peace-19
def test_missing_value_input_is_named_and_flagged(tmp_path):
    states = (state(1, 'GER')
              + state(16, 'FRA', pop=500000)        # complete: 10 + 16 + 5.0 = 31
              + state(17, 'FRA', pop=None)          # no manpower_pool block
              + state(19, 'FRA', buildings='mystery_building={ level=9 } arms_factory={ level=2 }'))
    service = make_service(tmp_path, make_game(tmp_path), states, ['GER', 'FRA'], active_peace(**ONE_WINNER))
    complete, no_pool, odd = (state_answer(service, sid)['value'] for sid in (16, 17, 19))
    assert complete == {'base': 10.0, 'buildings': 16.0, 'resources': 0, 'manpower': 5.0, 'total': 31.0}
    assert 'manpower' not in no_pool and no_pool['total'] == 26.0 and 'population' in no_pool['note']
    assert odd['total'] == 36.0 and 'mystery_building' in odd['note']   # 10 + 2 x 5 + 16; the nine levels count 0
    pc = conference(service)
    flagged = {r['id']: r.get('value_unsure') for r in pc['state_prices']}
    assert flagged == {16: None, 17: True, 19: True}
    assert pc['per_loser'][0]['value_unsure'] is True
    assert 'value_unsure' in pc['evidence']


# finding peace-21
def test_cost_is_the_exact_value_times_the_modifiers_rounded_once(tmp_path):
    mods = modifier('x3', 'always = yes', 3, types='puppet')
    states = state(1, 'GER') + state(16, 'FRA', pop=46000) + state(17, 'FRA', pop=16400)
    service = make_service(tmp_path, make_game(tmp_path, mods), states, ['GER', 'FRA'], active_peace(**ONE_WINNER))
    a, b = state_answer(service, 16), state_answer(service, 17)
    # 26.46 -> 26 (the shown 26.5 would give 27); 26.164 x 3 = 78.49 -> 78 (the shown 26.2 x 3 would give 79).
    assert a['value']['total'] == 26.5 and a['take_state']['cost'] == 26 and a['puppet_this_state']['cost'] == 79
    assert b['value']['total'] == 26.2 and b['take_state']['cost'] == 26 and b['puppet_this_state']['cost'] == 78
    loser = conference(service)['per_loser'][0]
    assert (loser['take_all_states'], loser['puppet']) == (52, 157)
