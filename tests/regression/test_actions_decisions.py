"""Decisions in hoi4_get_available_actions: readiness, saved status, targets and what the list leaves out."""
import hoi4_copilot.actions as actions_module
from hoi4_copilot.present import Presenter

from _builders_actions import call, categories, decision_rows, decisions, make_service, status


# finding actions-01
def test_custom_cost_is_evaluated_and_a_mission_is_never_ready_yes(tmp_path):
    rules = '''SPR_cat = {
 SPR_plain = { cost = 10 }
 SPR_cc_false = { cost = 10 custom_cost_trigger = { always = no } }
 SPR_cc_pp = { cost = 10 custom_cost_trigger = { has_political_power > 5000 } }
 SPR_cc_met = { cost = 10 custom_cost_trigger = { has_political_power > 50 } }
 SPR_mission = { cost = 5 activation = { always = no } days_mission_timeout = 90 }
}
'''
    # An empty decision_status: the save says no mission is running.
    block = decisions(make_service(tmp_path, rules, country=status()))
    rows = {row['key']: row for row in block['categories'][0]['decisions']}
    assert rows['SPR_plain']['ready'] == 'yes' and rows['SPR_plain']['max_now'] == 18
    assert rows['SPR_cc_false']['ready'] == 'no' and rows['SPR_cc_false']['failed'] == ['custom cost: always = no']
    assert rows['SPR_cc_pp']['ready'] == 'no'
    # A custom cost that is met: ready, but how often it can be paid is not known.
    assert rows['SPR_cc_met']['ready'] == 'yes' and 'max_now' not in rows['SPR_cc_met']
    mission = rows['SPR_mission']
    assert mission['ready'] == 'no' and mission['failed'][0].startswith('mission not running')
    assert mission['not_evaluated'] == ['activation', 'days_mission_timeout'] and 'max_now' not in mission
    assert block['categories'][0]['ready'] == 2

    # Without a decision_status block the save does not say whether the mission runs.
    unknown = decision_rows(make_service(tmp_path / 'no_status', rules))['SPR_mission']
    assert unknown['ready'] == 'unknown' and 'max_now' not in unknown


# finding actions-02
def test_category_asked_by_name_with_only_hidden_decisions_is_returned(tmp_path):
    rules = '''SPR_chain = {
 SPR_step2 = { cost = 10 visible = { has_country_flag = step1_done } }
 SPR_step3 = { cost = 10 visible = { has_country_flag = step2_done } }
}
SPR_gone = { SPR_never = { cost = 10 } }
'''
    cats = 'SPR_chain = { }\nSPR_gone = { visible = { always = no } }\n'
    svc = make_service(tmp_path, rules, cats)
    data = call(svc, 'hoi4_get_available_actions', include='decisions', category='SPR_chain')
    assert 'match' not in data
    chain = categories(data['decisions'])['SPR_chain']
    assert [row['key'] for row in chain['not_visible_yet']] == ['SPR_step2', 'SPR_step3']
    assert data['decisions']['categories_matched'] == 1

    # A category that matched but is not shown to the country is not reported as "no match".
    gone = call(svc, 'hoi4_get_available_actions', include='decisions', category='SPR_gone')
    assert gone['match'].startswith('decision categories matching "SPR_gone": 1')
    nothing = call(svc, 'hoi4_get_available_actions', include='decisions', category='zzz')
    assert nothing['match'].startswith('no decision category matched')


# finding actions-03
def test_state_target_running_or_cooling_down_is_not_ready(tmp_path):
    rules = '''SPR_cat = {
 SPR_on_state = { cost = 10 days_remove = 30 state_target = yes targets = { 1 } }
 SPR_on_state2 = { cost = 10 days_re_enable = 60 state_target = yes targets = { 1 } }
 SPR_on_country = { cost = 10 days_remove = 30 targets = { POR } target_trigger = { FROM = { exists = yes } } }
}
'''
    saved = status('active_targeted_decision={ decision=SPR_on_state target=1 state=active days=20 }',
                   'targeted_decision_to_re_enable={ decision=SPR_on_state2 target=1 days=50 }',
                   'active_targeted_decision={ decision=SPR_on_country target=POR state=active days=20 }')
    free = decision_rows(make_service(tmp_path / 'free', rules))
    assert {key: (row['ready'], row['targets_ready']) for key, row in free.items()} == {key: ('yes', 1) for key in free}
    rows = decision_rows(make_service(tmp_path / 'busy', rules, country=saved))
    for key, reason in (('SPR_on_state', 'already active'), ('SPR_on_state2', 'on cooldown'), ('SPR_on_country', 'already active')):
        assert (rows[key]['ready'], rows[key]['targets_ready']) == ('no', 0), rows[key]
        assert rows[key]['visible_not_ready'][0]['failed'] == [reason], rows[key]


GENERIC = '''political_actions = {
 generic_ok = { cost = 10 }
 generic_poor = { cost = 500 }
 generic_closed = { cost = 10 available = { always = no } }
 generic_vis_unknown = { cost = 10 visible = { num_of_factories > 10 } }
}
generic_maybe = { generic_in_maybe = { cost = 10 } }
SPR_cat = { SPR_poor = { cost = 500 } }
'''
GENERIC_CATS = 'political_actions = { }\ngeneric_maybe = { visible = { num_of_factories > 10 } }\nSPR_cat = { }\n'


# finding actions-05
def test_default_answer_counts_every_generic_decision_it_leaves_out(tmp_path):
    block = decisions(make_service(tmp_path, GENERIC, GENERIC_CATS))
    cats = categories(block)
    political = cats['political_actions']
    assert [row['key'] for row in political['decisions']] == ['generic_ok']
    assert (political['not_ready_omitted'], political['visibility_unknown_omitted'], political['hidden']) == (2, 1, 3)
    # The country's own decision that is not ready is still listed with its failed rule.
    assert cats['SPR_cat']['decisions'][0]['failed'] == ['political power >= 500']
    # The category of unknown visibility is named, and its decision counted, without a line of its own.
    assert 'generic_maybe' not in cats and block['visibility_unknown_categories'] == ['generic_maybe']
    assert (block['not_ready_omitted'], block['visibility_unknown_omitted']) == (2, 2)
    assert 'category=' in block['omitted_note']
    assert block['decisions_total'] == block['decisions_shown'] + sum(cat.get('hidden', 0) for cat in block['categories']) == 5


# finding claims1-10
def test_decisions_total_is_the_same_with_and_without_the_category_filter(tmp_path):
    svc = make_service(tmp_path, GENERIC, GENERIC_CATS)
    political = categories(decisions(svc, limit=80))['political_actions']
    named = decisions(svc, limit=80, category='political_actions')
    assert sorted(row['key'] for row in named['categories'][0]['decisions']) == ['generic_closed', 'generic_ok', 'generic_poor', 'generic_vis_unknown']
    assert len(political['decisions']) + political['hidden'] == named['decisions_total'] == 4
    assert 'not_ready_omitted' not in named and 'hidden' not in named['categories'][0]


# finding actions-06
def test_running_decision_is_listed_whatever_its_visibility(tmp_path):
    running = ('SPR_hidden', 'generic_unknown', 'generic_failing', 'SPR_in_hidden_cat', 'generic_in_unknown_cat')
    mission = '{ days_mission_timeout = 60 %s available = { always = no } }'
    rules = ('SPR_cat = { SPR_hidden = ' + mission % 'visible = { has_country_flag = crisis }' + ' }\n'
             'generic_cat = { generic_unknown = ' + mission % 'visible = { some_unreadable_trigger = yes }'
             + ' generic_failing = ' + mission % '' + ' generic_idle = ' + mission % '' + ' }\n'
             'SPR_gone_cat = { SPR_in_hidden_cat = ' + mission % '' + ' }\n'
             'unknown_cat = { generic_in_unknown_cat = ' + mission % '' + ' }\n')
    cats = ('SPR_cat = { }\ngeneric_cat = { }\nSPR_gone_cat = { visible = { has_country_flag = x } }\n'
            'unknown_cat = { visible = { some_unreadable_trigger = yes } }\n')
    saved = status(*('active_timed_decision={ decision=%s state=active days=12 }' % key for key in running))
    block = decisions(make_service(tmp_path, rules, cats, country=saved), limit=40)
    rows = {row['key']: row for cat in block['categories'] for row in cat['decisions']}
    assert sorted(rows) == sorted(running)
    for key in running:
        assert (rows[key]['status'], rows[key]['days_left'], rows[key]['ready']) == ('active', 12, 'no'), rows[key]
    assert rows['SPR_hidden']['visible'] == 'no' and rows['generic_unknown']['visible'] == 'unknown'
    shown = categories(block)
    assert shown['SPR_gone_cat']['visible'] == 'no' and shown['unknown_cat']['visible'] == 'unknown'
    # The mission that is not running stays out, and is counted.
    assert shown['generic_cat']['not_ready_omitted'] == 1


# finding actions-08
def test_category_available_rule_gates_every_decision_in_it(tmp_path):
    rules = 'SPR_cat = { SPR_a = { cost = 10 } }\nSPR_locked = { SPR_b = { cost = 10 } SPR_c = { cost = 10 } }\n'
    cats = 'SPR_cat = { }\nSPR_locked = { available = { always = no } }\n'
    block = decisions(make_service(tmp_path, rules, cats), limit=40)
    assert [cat['key'] for cat in block['categories']] == ['SPR_cat', 'SPR_locked']
    locked = block['categories'][1]
    assert locked['available'] == 'no' and locked['ready'] == 0
    for row in locked['decisions']:
        assert row['ready'] == 'no' and row['failed'] == ['category: always = no'] and 'max_now' not in row, row
    assert block['categories'][0]['decisions'][0]['ready'] == 'yes'


# finding actions-11
def test_zero_day_cooldown_marker_is_expired_in_both_lists(tmp_path):
    rules = '''SPR_cat = {
 SPR_a = { cost = 10 days_re_enable = 30 }
 SPR_b = { cost = 10 days_re_enable = 30 }
 SPR_c = { cost = 10 days_re_enable = 30 }
}
'''
    saved = status('active_timed_decision={ decision=SPR_a state=re_enable_cooldown days=0 }',
                   'decision_to_re_enable={ decision=SPR_b days=0 }',
                   'active_timed_decision={ decision=SPR_c state=re_enable_cooldown days=12 }')
    rows = decision_rows(make_service(tmp_path, rules, country=saved))
    assert rows['SPR_c']['ready'] == 'no' and rows['SPR_c']['status'] == 'cooldown' and rows['SPR_c']['failed'] == ['on cooldown']
    for key in ('SPR_a', 'SPR_b'):
        assert rows[key]['ready'] == 'yes' and 'status' not in rows[key], rows[key]


# finding actions-13
def test_row_limit_keeps_ready_rows_of_every_category(tmp_path):
    many = ' '.join(f'SPR_no{i:02d} = {{ cost = 5000 }}' for i in range(20))
    rules = (f'SPR_a_cat = {{ SPR_yes1 = {{ cost = 10 }} SPR_yes2 = {{ cost = 10 }} {many} }}\n'
             'SPR_b_cat = { SPR_ready_b = { cost = 10 } }\nSPR_c_cat = { SPR_ready_c = { cost = 10 } }\n')
    block = decisions(make_service(tmp_path, rules, 'SPR_a_cat = { }\nSPR_b_cat = { }\nSPR_c_cat = { }\n'), limit=15)
    shown = [row for cat in block['categories'] for row in cat['decisions']]
    assert (block['decisions_total'], block['decisions_shown'], len(shown)) == (24, 15, 15)
    assert sorted(row['key'] for row in shown if row['ready'] == 'yes') == ['SPR_ready_b', 'SPR_ready_c', 'SPR_yes1', 'SPR_yes2']
    assert categories(block)['SPR_a_cat']['hidden'] == 9
    # A limit below the number of ready rows still shows only ready rows.
    few = decisions(make_service(tmp_path / 'few', rules, 'SPR_a_cat = { }\nSPR_b_cat = { }\nSPR_c_cat = { }\n'), limit=3)
    assert [row['ready'] for cat in few['categories'] for row in cat.get('decisions', [])] == ['yes'] * 3


# finding actions-18
def test_saved_state_completed_is_not_read_as_active_in_one_place_only(tmp_path):
    rules = '''SPR_cat = {
 SPR_f = { cost = 10 days_remove = 60 }
 SPR_needs_f = { cost = 10 available = { has_decision = SPR_f } }
 SPR_g = { cost = 10 days_remove = 60 }
 SPR_needs_g = { cost = 10 available = { has_decision = SPR_g } }
}
'''
    saved = status('active_timed_decision={ decision=SPR_f state=completed days=45 }',
                   'active_timed_decision={ decision=SPR_g state=active days=45 }')
    rows = decision_rows(make_service(tmp_path, rules, country=saved))
    # What `completed` means on a timed decision is not confirmed: the row passes the saved state on
    # and is unknown, in step with has_decision, which does not count it as running.
    assert rows['SPR_f']['status'] == 'completed' and rows['SPR_f']['ready'] == 'unknown' and 'days_left' not in rows['SPR_f']
    assert 'not understood' in rows['SPR_f']['unknown'][0]
    assert rows['SPR_needs_f']['failed'] == ['has_decision = SPR_f']
    assert rows['SPR_g']['status'] == 'active' and rows['SPR_g']['days_left'] == 45 and rows['SPR_g']['failed'] == ['already active']
    assert rows['SPR_needs_g']['ready'] == 'yes'


# finding regress2-18
def test_one_shot_decision_already_taken_is_counted(tmp_path):
    rules = 'SPR_cat = { SPR_once = { cost = 10 fire_only_once = yes } SPR_again = { cost = 10 } }\n'
    saved = status('decision_to_re_enable={ decision=SPR_once days=0 }')
    cat = decisions(make_service(tmp_path, rules, country=saved))['categories'][0]
    assert [row['key'] for row in cat['decisions']] == ['SPR_again']
    assert cat['taken_once_omitted'] == 1


# finding actions-23
def test_cost_that_is_not_a_number_is_an_unknown_price(tmp_path):
    rules = ('@big_cost = 500\nSPR_cat = {\n SPR_const_cost = { cost = @big_cost }\n SPR_lost_const = { cost = @no_such_cost }\n'
             ' SPR_var_cost = { cost = SPR_cost_var }\n SPR_plain = { cost = 500 }\n}\n')
    rows = decision_rows(make_service(tmp_path, rules))
    assert rows['SPR_plain']['ready'] == 'no' and rows['SPR_plain']['failed'] == ['political power >= 500']
    # A constant the file defines is its number (finding gamefiles1-12); one it does not define stays an unknown price.
    assert rows['SPR_const_cost']['cost'] == 500 and rows['SPR_const_cost']['failed'] == ['political power >= 500']
    for key, text in (('SPR_lost_const', '@no_such_cost'), ('SPR_var_cost', 'SPR_cost_var')):
        row = rows[key]
        assert row['ready'] == 'unknown' and row['cost_text'] == text and 'cost' not in row and 'max_now' not in row, row
        assert row['unknown'][0].startswith(f'cost = {text}'), row


# finding actions-24
def test_target_non_existing_decision_can_target_a_country_that_does_not_exist(tmp_path):
    body = 'cost = 10 targets = { CAT } %s target_trigger = { FROM = { exists = no } }'
    rules = ('SPR_cat = {\n SPR_release = { ' + body % 'target_non_existing = yes' + ' }\n SPR_plain = { ' + body % '' + ' }\n'
             ' SPR_any = { cost = 10 target_non_existing = yes target_trigger = { FROM = { tag = CAT } } }\n}\n'
             'generic_cat = {\n generic_release = { ' + body % 'target_non_existing = yes' + ' }\n}\n')
    rows = decision_rows(make_service(tmp_path, rules, 'SPR_cat = { }\ngeneric_cat = { }\n'))
    # Without the key a country that does not exist is no target.
    assert rows['SPR_plain']['targets_ready'] == 0 and rows['SPR_plain']['ready'] == 'no'
    for key in ('SPR_release', 'generic_release'):
        assert rows[key]['ready'] == 'yes' and rows[key]['example_targets'] == ['CAT'], rows[key]
    # No targets list: only existing countries can be checked, so "none ready" is not a confident no.
    assert rows['SPR_any']['ready'] == 'unknown' and rows['SPR_any']['not_evaluated'] == ['target_non_existing']
    assert 'not evaluated' in rows['SPR_any']['targets']


# finding regress2-10
def test_without_a_states_block_a_listed_country_target_is_not_ready(tmp_path):
    rules = '''SPR_cat = {
 SPR_war_target = { targets = { ENG POR } target_trigger = { FROM = { has_war_with = ROOT } } }
 SPR_peace_target = { targets = { ZZZ } target_trigger = { FROM = { NOT = { has_war_with = ROOT } } } }
}
'''
    war = 'active_relations={ ENG={ war_relation={ first="SPR" second="ENG" } } }'
    with_states = decision_rows(make_service(tmp_path / 'states', rules, diplo=war))
    # ENG and ZZZ own no state: they do not exist and are no targets.
    assert {key: (row['ready'], row['targets_ready']) for key, row in with_states.items()} == {
        'SPR_war_target': ('no', 0), 'SPR_peace_target': ('no', 0)}
    rows = decision_rows(make_service(tmp_path / 'none', rules, diplo=war, states=''))
    for key in ('SPR_war_target', 'SPR_peace_target'):
        # Whether the target exists is not in the save: unknown, never a ready target.
        assert rows[key]['ready'] == 'unknown' and rows[key]['targets_ready'] == 0 and rows[key]['targets_unknown'] == 1, rows[key]
        assert 'example_targets' not in rows[key]


# finding regress2-11
def test_failed_rules_of_a_target_that_is_not_ready_carry_a_count(tmp_path):
    rules = '''SPR_cat = {
 SPR_st = { cost = 10 state_target = yes targets = { 2 }
  available = { FROM = { is_owned_by = ROOT } FROM = { is_controlled_by = ENG } FROM = { state = 99 } FROM = { is_owned_by = ENG } } }
 SPR_ct = { cost = 10 targets = { POR } target_trigger = { FROM = { exists = yes } }
  available = { FROM = { tag = SPR } FROM = { has_war_with = ROOT } FROM = { is_subject_of = ROOT } FROM = { tag = ENG } } }
}
'''
    rows = decision_rows(make_service(tmp_path, rules), category='SPR_cat')
    for key in ('SPR_st', 'SPR_ct'):
        target = rows[key]['visible_not_ready'][0]
        assert rows[key]['ready'] == 'no' and len(target['failed']) == 2 and target['failed_total'] == 4, rows[key]


# finding skill-10
def test_max_now_is_written_when_it_is_one(tmp_path):
    rules = '''SPR_cat = {
 SPR_cheap = { cost = 5 }
 SPR_dear = { cost = 100 }
 SPR_state = { cost = 50 state_target = yes targets = { 1 } }
}
'''
    rows = decision_rows(make_service(tmp_path, rules))
    assert {key: (row['ready'], row['max_now']) for key, row in rows.items()} == {
        'SPR_cheap': ('yes', 36), 'SPR_dear': ('yes', 1), 'SPR_state': ('yes', 1)}


# finding performance-11
def test_state_targets_are_evaluated_once_per_save_and_country(tmp_path, monkeypatch):
    n_states, n_decisions = 120, 12
    states = 'states={\n' + '\n'.join(f' {i}={{ owner="{"SPR" if i % 3 else "POR"}" }}' for i in range(1, n_states + 1)) + '\n}\n'
    rules = 'SPR_cat = {\n' + '\n'.join(
        f' SPR_build_{i:02d} = {{ cost = 10 state_target = yes target_trigger = {{ FROM = {{ is_owned_by = ROOT }} }}'
        ' available = { FROM = { is_controlled_by = ROOT } } }' for i in range(n_decisions)) + '\n}\n'
    svc = make_service(tmp_path, rules, states=states, political_power=500)
    per_state = []
    real = actions_module.evaluate

    def counted(block, ctx, state=None):
        if state is not None:
            per_state.append(1)
        return real(block, ctx, state)
    monkeypatch.setattr(actions_module, 'evaluate', counted)

    first = decisions(svc, limit=80)
    one_run = len(per_state)
    assert one_run >= n_states * n_decisions and first['decisions_total'] == n_decisions
    assert all(row['targets_ready'] == 80 for row in first['categories'][0]['decisions'])
    # The same call again, another limit, and the presenter's budget loop reuse the evaluated list.
    assert decisions(svc, limit=80) == first
    assert decisions(svc, limit=3)['decisions_shown'] == 3
    wire, _, is_error = Presenter(svc, budget=4000, structured=False, tools='all').call(
        'hoi4_get_available_actions', {'include': 'decisions', 'limit': 80})
    assert not is_error and len(per_state) == one_run
    # A caller that changes its answer does not change the kept rows.
    first['categories'][0]['decisions'][0]['name'] = 'changed'
    assert decisions(svc, limit=80)['categories'][0]['decisions'][0]['name'] != 'changed'
