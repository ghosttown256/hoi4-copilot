"""Trigger evaluator: what the save does not hold is unknown, never a confident yes or no."""
import pytest

from _builders_triggers import actions, context, decision_rows, ev, make_game, make_save, make_service, ready

LAWS = '''ideas = {
 economy = { law = yes
  civilian_economy = { cost = 150 }
  war_economy = { cost = 150 available = { has_war_support > 0.5 } }
  low_stability_law = { cost = 150 available = { has_stability < 0.34 } }
 }
}
'''


# finding triggers-03, claims1-03
@pytest.mark.parametrize('war_support', ['0.45', '0.6'])
def test_a_law_rule_on_war_support_or_stability_is_unknown_or_marked_as_an_estimate(tmp_path, war_support):
    save = make_save(politics='political_power=180 ruling_party=fascism ideas={ civilian_economy }')
    save = save.replace('war_support=0.6', 'war_support=' + war_support)
    game = make_game(tmp_path, ' d_same_rule = { available = { has_war_support > 0.5 } }', laws=LAWS)
    service = make_service(tmp_path, save, game)
    politics = service.invoke('hoi4_get_country_details', {'fields': ['politics']})['data']['sections']['politics']
    assert politics['war_support_estimate']['complete'] is False
    laws = {row['key']: row for row in actions(service, include='laws')['laws']['economy']['options']}
    # A decision never reads the estimate. A law does, for every value the estimate could take, and its row says so:
    # this save holds no world tension, so the war support estimate has an open term and the rule stays unknown.
    assert decision_rows(service)['d_same_rule']['ready'] == 'unknown'
    assert laws['war_economy']['ready'] == 'unknown' and laws['war_economy']['unknown'] == ['has_war_support > 0.5']
    assert laws['war_economy']['based_on_estimate']['war_support_not_counted'] >= 1
    # Never a bare yes or no: a stability rule answered from the estimate carries the estimate on the row.
    low = laws['low_stability_law']
    assert low['ready'] == 'unknown' or 'stability_pct' in low['based_on_estimate']
    assert 'estimate_note' in actions(service, include='laws')['laws']['economy']


# finding triggers-04
def test_all_controlled_state_is_unknown_when_no_state_is_certainly_held(tmp_path):
    # SPR's only state has two provinces and ENG holds one of them: whether SPR "controls" it is not settled.
    save = make_save(root='provinces={ 101={ controller="ENG" } }')
    game = make_game(tmp_path, '''
 d_controls = { available = { controls_state = 1 } }
 d_all_true = { available = { all_controlled_state = { is_owned_by = ROOT } } }
 d_all_true_not = { available = { NOT = { all_controlled_state = { is_owned_by = ROOT } } } }
 d_all_false = { available = { all_controlled_state = { always = no } } }''', world=([100, 101, 102], {1: [100, 101], 2: [102]}))
    service = make_service(tmp_path, save, game)
    assert context(service)['states'][1]['control'] == {'SPR', 'ENG'}
    assert set(ready(service).values()) == {'unknown'}
    # Hand-built: three states whose holders and cores are not known.
    ctx = dict(tag='GER', states_known=True, states={i: dict(id=i, owner='GER', control=None, cores=None) for i in (1, 2, 3)})
    assert ev('all_controlled_state = { always = yes }', ctx) is None
    assert ev('NOT = { all_controlled_state = { always = yes } }', ctx) is None
    assert ev('all_core_state = { always = yes }', ctx) is None


# finding triggers-10, regress2-06
def test_has_doctrine_is_unknown_when_the_save_holds_no_doctrine_data(tmp_path):
    save = make_save(spr='technology={ technologies={ tech_a={ level=1 } } }')
    game = make_game(tmp_path, '''
 d_has = { available = { has_doctrine = mobile_warfare } }
 d_not = { available = { NOT = { has_doctrine = mobile_warfare } } }
 d_sub = { available = { has_subdoctrine = mobile_infantry } }
 d_tech = { available = { has_doctrine = tech_a } }''')
    service = make_service(tmp_path, save, game)
    ctx = context(service)
    assert ctx['doctrines'] is None and ctx['techs'] == {'tech_a'}
    assert ready(service) == {'d_has': 'unknown', 'd_not': 'unknown', 'd_sub': 'unknown', 'd_tech': 'yes'}
    # With both lists known, a doctrine in neither is a "no".
    assert ev('has_doctrine = mobile_warfare', dict(ctx, doctrines={'other'})) is False
    assert ev('has_doctrine = mobile_warfare', dict(ctx, doctrines={'other'}, techs=None)) is None


# finding triggers-11, regress1-04
def test_capital_and_cores_are_unknown_for_a_country_that_saves_neither(tmp_path):
    # SPR saves a capital and cores; POR, owner of states 2 and 3, saves neither.
    save = make_save(' 1={ owner="SPR" }\n 2={ owner="POR" }\n 3={ owner="POR" }', spr='capital=1 cores={ 1 }')
    game = make_game(tmp_path, '''
 d_capital = { available = { 1 = { is_capital = yes } } }
 d_core = { available = { 1 = { is_core_of = SPR } } }
 d_not_capital = { available = { NOT = { 2 = { is_capital = yes } } } }
 d_core_of_por = { available = { 2 = { is_core_of = POR } } }
 d_not_core_of_por = { available = { 2 = { NOT = { is_core_of = POR } } } }
 d_not_core_of_spr = { available = { 2 = { NOT = { is_core_of = ROOT } } } }''')
    service = make_service(tmp_path, save, game)
    ctx = context(service)
    assert ctx['states'][1]['is_capital'] is True and ctx['states'][2]['is_capital'] is None and ctx['states'][3]['is_capital'] is None
    assert ready(service) == {'d_capital': 'yes', 'd_core': 'yes', 'd_not_capital': 'unknown', 'd_core_of_por': 'unknown',
                              'd_not_core_of_por': 'unknown', 'd_not_core_of_spr': 'yes'}
    # Asked as POR, which has no cores block: ROOT and its own tag give the same answer.
    por = context(service, 'POR')
    assert ev('2 = { is_core_of = ROOT }', por) is None and ev('2 = { is_core_of = POR }', por) is None
    assert ev('1 = { is_core_of = SPR }', por) is True and ev('2 = { is_core_of = SPR }', por) is False


# finding regress2-07
def test_core_state_quantifiers_are_unknown_for_a_country_without_a_cores_block(tmp_path):
    rules = '''
 d_all = { available = { all_core_state = { is_owned_by = ROOT } } }
 d_any = { available = { any_core_state = { is_owned_by = ROOT } } }
 d_target_root = { state_target = yes targets = { 1 2 } target_trigger = { FROM = { is_core_of = ROOT } } }
 d_target_tag = { state_target = yes targets = { 1 2 } target_trigger = { FROM = { is_core_of = SPR } } }'''
    # Only POR saves a cores block: SPR's cores are as unknown as when no country saves one.
    rows = decision_rows(make_service(tmp_path / 'a', make_save(por='cores={ 2 }'), make_game(tmp_path / 'a', rules)))
    assert {key: row['ready'] for key, row in rows.items()} == dict.fromkeys(rows, 'unknown')
    assert rows['d_target_root']['targets_unknown'] == 2 and rows['d_target_tag']['targets_unknown'] == 2
    # With SPR's own block the same rules are settled.
    got = ready(make_service(tmp_path / 'b', make_save(spr='cores={ 1 }', por='cores={ 2 }'), make_game(tmp_path / 'b', rules)))
    assert got == {'d_all': 'yes', 'd_any': 'yes', 'd_target_root': 'yes', 'd_target_tag': 'yes'}


# finding triggers-12
def test_has_country_flag_gives_one_answer_in_every_form_without_a_flags_block(tmp_path):
    rules = '''
 d_string = { available = { NOT = { has_country_flag = x } } }
 d_block = { available = { NOT = { has_country_flag = { flag = x } } } }
 d_other = { available = { NOT = { POR = { has_country_flag = x } } } }'''
    service = make_service(tmp_path / 'a', make_save(), make_game(tmp_path / 'a', rules))
    ctx = context(service)
    assert ctx['flags'] is None and ctx['flag_records'] is None
    assert ready(service) == {'d_string': 'unknown', 'd_block': 'unknown', 'd_other': 'unknown'}
    # A saved flags block that does not hold the flag settles all three.
    save = make_save(spr='flags={ y=yes }', por='flags={ y=yes }')
    assert ready(make_service(tmp_path / 'b', save, make_game(tmp_path / 'b', rules))) == {
        'd_string': 'yes', 'd_block': 'yes', 'd_other': 'yes'}


# finding triggers-14
def test_has_government_with_a_country_compares_ruling_parties(tmp_path):
    # SPR and POR are both ruled by fascism, ENG by democratic.
    service = make_service(tmp_path, make_save(), make_game(tmp_path, '''
 d_root = { available = { has_government = ROOT } }
 d_same = { available = { has_government = POR } }
 d_other = { available = { has_government = ENG } }
 d_ideology = { available = { has_government = fascism } }'''))
    assert ready(service) == {'d_root': 'yes', 'd_same': 'yes', 'd_other': 'no', 'd_ideology': 'yes'}
    ctx = context(service)
    assert ev('has_government = democratic', ctx) is False
    assert ev('1 = { owner = { has_government = ROOT } }', ctx) is True
    # A scope the save cannot resolve is unknown, as for `tag = PREV`.
    assert ev('has_government = PREV', ctx) is None and ev('has_government = FROM', ctx) is None


# finding triggers-19
@pytest.mark.parametrize('rule', ['tag != SPR', 'has_war != no', 'has_completed_focus != done_focus', 'has_country_flag != my_flag',
                                  'has_idea != my_idea', 'has_tech != my_tech', 'has_government != fascism', 'always != yes',
                                  'tag < SPR', 'has_war > no', 'POR = { tag != POR }'])
def test_an_operator_other_than_equals_is_not_read_as_equals(rule):
    ctx = dict(tag='SPR', original_tag='SPR', focuses={'done_focus'}, flags={'my_flag'}, global_flags=set(), enemies=set(),
               at_war=False, at_war_non_exiled=False, in_faction=False, existing={'SPR'}, states={}, states_known=True,
               government='fascism', ideas={'my_idea'}, techs={'my_tech'}, scripted_triggers={})
    assert ev(rule.replace('!=', '=').replace('<', '=').replace('>', '='), ctx) is True
    assert ev(rule, ctx) is None
    # The numeric rules keep their operators.
    assert ev('has_political_power > 50', dict(ctx, has_political_power=100)) is True


# finding triggers-20
def test_is_debug_is_taken_as_off_and_the_answer_says_so(tmp_path):
    game = make_game(tmp_path, '''
 d_normal = { available = { is_debug = no } }
 d_debug_only = { visible = { is_debug = yes } }''')
    data = actions(make_service(tmp_path, make_save(), game), include='decisions')
    rows = {d['key']: d for cat in data['decisions']['categories'] for d in cat['decisions']}
    assert rows['d_normal']['ready'] == 'yes' and 'd_debug_only' not in rows
    # The save does not record the launch option, so the assumption is stated where the model reads it.
    assert 'is_debug is taken as off' in data['legend']


# finding regress2-19
def test_a_saved_event_target_that_is_no_country_or_state_still_exists(tmp_path):
    rules = '''
 d_has = { available = { has_event_target = foo } }
 d_not = { available = { NOT = { has_event_target = foo } } }
 d_scope = { available = { event_target:foo = { tag = POR } } }'''
    save = make_save(root='saved_event_target={ character=12 name="foo" }')
    assert ready(make_service(tmp_path / 'a', save, make_game(tmp_path / 'a', rules))) == {
        'd_has': 'yes', 'd_not': 'no', 'd_scope': 'unknown'}
    save = make_save(root='saved_event_target={ country="POR" name="foo" }')
    assert ready(make_service(tmp_path / 'b', save, make_game(tmp_path / 'b', rules))) == {
        'd_has': 'yes', 'd_not': 'no', 'd_scope': 'yes'}
