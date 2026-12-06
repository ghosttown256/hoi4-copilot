"""The saved peace conference as hoi4_get_wars and hoi4_get_states report it: who demands what, the lists and
their totals, and a conference that is over."""
import pytest

from _builders_peace import (GER, active_peace, bid, bidding, call, conference, make_game, make_service, state,
                             state_answer)


def service_for(tmp_path, states, tags, peace):
    return make_service(tmp_path, make_game(tmp_path), state(1, 'GER') + state(2, 'ITA') + states, ['GER', 'ITA'] + tags, peace)


def french(*ids):
    return ''.join(state(i, 'FRA') for i in ids)


# finding peace-02
def test_each_state_of_a_loser_is_in_exactly_one_demand_bucket(tmp_path):
    # Turn 1: both demand state 100 (contested); Germany's demand on 101 stands. Turn 2: Germany re-bids on 100
    # and it stands. The newest record decides, so state 100 is Germany's and no longer contested.
    history = {'GER': [bidding(bid('GER', 100, 3), bid('GER', 101, 2)), bidding(bid('GER', 100, 2, cost=31))],
               'ITA': [bidding(bid('ITA', 100, 3)), bidding()]}
    pc = conference(service_for(tmp_path, french(100, 101, 102, 103), ['FRA'], active_peace(history=history)))
    assert pc['turn'] == 3
    row = pc['demands_by_loser'][0]
    assert (row['states'], row['yours'], row['contested_yours'], row['others_demand'], row['free']) == (4, 2, 0, 0, 2)
    assert row['your_states'] == ['State100', 'State101'] and 'contested_states' not in row


# finding peace-08
def test_rival_bid_in_a_later_turn_on_a_state_the_player_demands_is_reported(tmp_path):
    # Germany's demand on state 10 stands from turn 1; Italy bids on it in turn 2.
    history = {'GER': [bidding(bid('GER', 10, 2)), bidding()],
               'ITA': [bidding(), bidding(bid('ITA', 10, 3, cost=30))]}
    service = service_for(tmp_path, french(10, 11), ['FRA'], active_peace(history=history))
    pc = conference(service)
    assert [(r['state'], r['turn'], r['by']) for r in pc['rival_bids_on_your_states']] == [('State10', 2, 'Italy')]
    row = pc['demands_by_loser'][0]
    assert (row['yours'], row['contested_yours'], row['free']) == (0, 1, 1)
    assert row['contested_states'] == row['rival_bid_since'] == ['State10']
    one = state_answer(service, 10)
    assert one['rival_bid_since'] is True and one['demanded_by'] == ['Italy']


# finding peace-09
@pytest.mark.parametrize('asked, role', [('GER', 'not involved'), ('ITA', 'winner'), ('POL', 'loser')])
def test_finished_conference_names_its_sides_and_the_asked_country_role(tmp_path, asked, role):
    done = 'active_peace={ completed=yes peace_conference_name_state_id=30 done={ ITA } winners={ ITA={ score=0 } } losers={ POL={ } } }'
    service = service_for(tmp_path, french(10) + state(30, 'POL'), ['FRA', 'POL'], done)
    pc = conference(service, tag=asked)
    assert pc['finished'] is True and pc['role'] == role
    assert pc['winners'] == [{'tag': 'ITA', 'name': 'Italy'}] and pc['losers'] == [{'tag': 'POL', 'name': 'Poland'}]
    assert ('was given' in pc['note']) == (role == 'winner')
    # A running conference saved beside a finished one is the one reported.
    both = make_service(tmp_path / 'second', make_game(tmp_path / 'second'), state(1, 'GER') + french(10), ['GER', 'FRA'],
                        done + '\n' + active_peace(winners=GER))
    assert conference(both)['active'] is True


# finding peace-10
def test_bid_targets_unknown_status_codes_and_demands_without_a_state_are_shown(tmp_path):
    # Whether the game saves a demand without a state key is not known; if it does, it is reported per loser.
    history = {'GER': [bidding(bid('GER', 10, 2, cost=5, kind='liberate', extra='liberate="BRI"'),
                               bid('GER', 11, 7),
                               bid('GER', giver='POL', kind='puppet', extra='puppet="POL"'))],
               'ITA': [bidding(bid('ITA', cost=78, kind='puppet', extra='puppet="FRA"'))]}
    pc = conference(service_for(tmp_path, french(10, 11, 12) + state(30, 'POL'), ['FRA', 'POL'],
                                active_peace(losers=('FRA', 'POL'), history=history)))
    rows = pc['your_bids_last_turn']['bids']
    assert rows[0]['liberate'] == 'BRI' and rows[1]['status'] == 'unknown status 7' and rows[2]['puppet'] == 'Poland'
    by_tag = {r['tag']: r for r in pc['demands_by_loser']}
    assert by_tag['FRA']['demands_without_state'] == [{'action': 'puppet', 'by': 'Italy', 'status': 'standing (uncontested)'}]
    assert by_tag['POL']['demands_without_state'][0]['by'] == 'Germany'
    poland = next(r for r in pc['per_loser'] if r['tag'] == 'POL')
    assert poland['your_demands_without_state'] == ['puppet']


# finding peace-11
def test_per_loser_totals_cover_every_state_and_name_what_is_already_demanded(tmp_path):
    # France owns four states worth 26 each, Poland one. Germany demands two French states and Poland's only one.
    history = {'GER': [bidding(bid('GER', 10), bid('GER', 11), bid('GER', 30, giver='POL'))], 'ITA': [bidding()]}
    pc = conference(service_for(tmp_path, french(10, 11, 12, 13) + state(30, 'POL'), ['FRA', 'POL'],
                                active_peace(losers=('FRA', 'POL'), history=history)))
    assert {r['id']: r['take_cost'] for r in pc['state_prices']} == {12: 26, 13: 26}
    rows = {r['tag']: r for r in pc['per_loser']}
    assert rows['FRA'] == {'tag': 'FRA', 'name': 'France', 'take_all_states': 104, 'puppet': 104,
                           'already_demanded_by_you': 2, 'remaining_take_cost': 52}
    assert rows['POL']['already_demanded_by_you'] == 1 and rows['POL']['remaining_take_cost'] == 0
    assert 'per_loser' in pc['rules']['prices']


# finding peace-15
def test_hoi4_get_states_says_what_hoi4_get_wars_knows_about_a_state(tmp_path):
    history = {'GER': [bidding(bid('GER', 10))], 'ITA': [bidding()]}
    peace = active_peace(losers=('FRA', 'POL'), history=history, extra='subject={ POL={ overlord="ITA" } }')
    service = service_for(tmp_path, french(10, 11) + state(30, 'POL'), ['FRA', 'POL'], peace)
    pc = conference(service)
    # hoi4_get_wars leaves a loser made a subject in this conference out of its lists ...
    assert [r['tag'] for r in pc['demands_by_loser']] == ['FRA'] and 30 not in [r['id'] for r in pc['state_prices']]
    # ... and hoi4_get_states says so next to the price.
    polish = state_answer(service, 30)
    assert polish['owner_puppeted_by'] == 'Italy' and 'subject' in polish['note']
    # A state the player already demands is left out of state_prices; hoi4_get_states says why.
    assert 10 not in [r['id'] for r in pc['state_prices']]
    demanded = state_answer(service, 10)
    assert demanded['already_demanded_by_you'] is True and demanded['your_demand'] == 'standing (uncontested)'
    assert 'already_demanded_by_you' not in state_answer(service, 11)


# finding peace-16
def test_per_loser_cut_is_announced(tmp_path):
    losers = ['FRA', 'POL', 'BEL', 'HOL', 'DEN', 'NOR', 'LUX', 'YUG', 'GRE']
    states = ''.join(state(100 + 2 * i, t) + state(101 + 2 * i, t) for i, t in enumerate(losers))
    pc = conference(service_for(tmp_path, states, losers, active_peace(losers=losers)))
    assert pc['state_prices_total'] == 18
    assert len(pc['per_loser']) == 6 and pc['per_loser_total'] == 9


# finding peace-18
def test_winner_without_score_left_is_still_listed(tmp_path):
    # Italy has spent its whole score on a standing demand; Japan is saved without a score key.
    winners = GER + ' ITA={ score=0 original_score=400 } JAP={ original_score=50 }'
    history = {'GER': [bidding(bid('GER', 11))], 'ITA': [bidding(bid('ITA', 10))]}
    pc = conference(service_for(tmp_path, state(3, 'JAP') + french(10, 11, 12), ['JAP', 'FRA'],
                                active_peace(winners=winners, history=history)))
    assert pc['winners'] == [{'tag': 'GER', 'name': 'Germany', 'score': 1500, 'share_of_score_pct': 100.0},
                             {'tag': 'ITA', 'name': 'Italy', 'score': 0, 'share_of_score_pct': 0.0},
                             {'tag': 'JAP'}]          # no score key: the score is unknown, not 0
    assert pc['winners_total'] == 3
    assert next(r for r in pc['state_prices'] if r['id'] == 10)['demanded_by'] == ['Italy']


# finding peace-24
def test_bid_without_negotiator_does_not_fail_the_war_report(tmp_path):
    history = {'ITA': [bidding(bid(None, 16), bid('ITA', 16, cost=10))]}
    service = service_for(tmp_path, state(16, 'FRA'), ['FRA'], active_peace(history=history))
    data = call(service, 'hoi4_get_wars')
    assert 'at_war' in data
    row = data['peace_conference']['state_prices'][0]
    assert row['demanded_by'] == ['Italy', 'unknown winner (no negotiator saved)']
