"""Stability, war support and political power estimates, and the law rows that rest on them."""
from _builders_intel1 import (ATTACKER, DEFENDER, ROLE_NOT_SAVED, WAR_WITH_ENG, WAR_WITH_FRA, advisor_campaign, call, law,
                              make_service, section, war_campaign)

RULE = 'has_war_support > 0.8'
ROLE_NOTE = 'offensive or defensive war: the save does not record who started the war (+/-20 %)'
DECISION_WITH_THE_RULE = {'common/decisions/SPR.txt': 'SPR_cat = { SPR_x = { available = { %s } } }\n' % RULE,
                          'common/decisions/categories/c.txt': 'SPR_cat = { }\n'}


# finding intel1-01
def test_law_on_war_support_is_unknown_while_the_unsaved_war_role_could_change_the_answer(tmp_path):
    svc = war_campaign(tmp_path / 'open', game=DECISION_WITH_THE_RULE)
    est = section(svc, 'politics')['war_support_estimate']
    # 60 base + 40 % world tension x 0.4 = 76. Who started the war is not in the save: -20 or +20 on top.
    assert est['estimated_pct'] == 76.0 and est['complete'] is False
    assert est['not_counted'] == [ROLE_NOTE] and est['range_pct'] == [56.0, 96.0]
    data = call(svc, 'hoi4_get_available_actions')
    row = law(data, 'economy', 'tot_economic_mobilisation')
    assert row['ready'] == 'unknown' and row['unknown'] == [RULE] and 'failed' not in row
    assert row['based_on_estimate'] == {'war_support_pct': 76.0, 'war_support_range_pct': [56.0, 96.0]}
    assert data['decisions']['categories'][0]['decisions'][0]['ready'] == 'unknown'   # the same rule on a decision
    # The one term the estimate could not count, now in the save (SPR was attacked): 96 %, and the law is open.
    settled = war_campaign(tmp_path / 'settled', relations=WAR_WITH_ENG.replace('@ROLE@', DEFENDER))
    row = law(call(settled, 'hoi4_get_available_actions'), 'economy', 'tot_economic_mobilisation')
    assert row['ready'] == 'yes' and row['based_on_estimate'] == {'war_support_pct': 96.0}


# finding actions-10
def test_law_row_decided_on_an_estimate_says_so_on_the_row_and_the_slot(tmp_path):
    ideas = '''ideas = { economy = { law = yes
  civilian_economy = { cost = 150 }
  war_economy = { cost = 150 }
  partial_economic_mobilisation = { cost = 150 available = { has_war_support > 0.5 } }
  tot_economic_mobilisation = { cost = 150 available = { has_war_support > 0.8 } }
 } trade_laws = { law = yes limited_exports = { cost = 150 } }
 country = { spirit_a = { modifier = { @SPIRIT@ } } } }
'''
    # Every idea the country holds is defined here: one the game files do not define would itself be an open term.
    economy = call(war_campaign(tmp_path, ideas_file=ideas), 'hoi4_get_available_actions', include='laws')['laws']['economy']
    rows = {row['key']: row for row in economy['options']}
    # 56 to 96 % is above 50 % whichever way the war role falls: a yes, marked as resting on the estimate.
    assert rows['partial_economic_mobilisation']['ready'] == 'yes'
    assert rows['partial_economic_mobilisation']['based_on_estimate'] == {'war_support_pct': 76.0, 'war_support_range_pct': [56.0, 96.0]}
    # 80 % lies inside 56 to 96 %: not a confident no.
    assert rows['tot_economic_mobilisation']['ready'] == 'unknown'
    # A law without such a rule is not marked.
    assert rows['civilian_economy']['ready'] == 'yes' and 'based_on_estimate' not in rows['civilian_economy']
    assert 'estimates' in economy['estimate_note'] and 'complete: false' in economy['estimate_note']


# finding regress2-05
def test_law_on_war_support_is_unknown_when_the_estimate_leaves_out_a_term_without_a_number(tmp_path):
    save = '''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic"
states={
 1={ owner="SPR" }
 2={ owner="ENG" }
}
countries={
 SPR={
  stability=0.5 war_support=0.7 focus_tree=spanish_focus
  politics={ political_power=500 ruling_party=fascism ideas={ war_economy } }
  diplomacy={ active_relations={ ENG={ war_relation={ first="SPR" second="ENG" } } } }
 }
 ENG={ stability=0.5 war_support=0.5 politics={ political_power=0 ruling_party=democratic } }
}
'''
    game = {
        'localisation/english/x_l_english.yml': 'l_english:\n',
        'common/decisions/categories/cats.txt': 'SPR_cat = { }\n',
        'common/decisions/d.txt': 'SPR_cat = {\n SPR_x = { available = { %s } }\n}\n' % RULE,
        'common/national_focus/f.txt': 'focus_tree = { id = spanish_focus focus = { id = SPA_a cost = 1 available = { %s } } }\n' % RULE,
        'common/ideas/laws.txt': 'ideas = { economy = { war_economy = { cost = 150 modifier = { x = 1 } } '
                                 'tot_economic_mobilisation = { cost = 150 available = { %s } modifier = { y = 1 } } } }\n' % RULE,
    }
    svc = make_service(tmp_path, save, game)
    est = section(svc, 'politics')['war_support_estimate']
    # No threat block in this save: world tension is unknown, and so is who started the war.
    assert est['estimated_pct'] == 70.0 and est['complete'] is False
    assert est['not_counted'] == ['world tension: the save holds no readable value', ROLE_NOTE]
    data = call(svc, 'hoi4_get_available_actions')
    row = law(data, 'economy', 'tot_economic_mobilisation')
    assert row['ready'] == 'unknown' and row['unknown'] == [RULE]
    assert row['based_on_estimate'] == {'war_support_pct': 70.0, 'war_support_range_pct': [50.0, 90.0], 'war_support_not_counted': 2}
    # The same rule on a decision and on a focus was already unknown.
    assert data['decisions']['categories'][0]['decisions'][0]['ready'] == 'unknown'
    assert data['focuses']['available'][0]['ready'] == 'unknown'


# A national spirit that helps stability in a defensive war and hurts it in an offensive one.
ROLE_SPIRIT = 'defensive_war_stability_factor = 0.2 offensive_war_stability_factor = -0.1'


def _role_lines(estimate):
    return sorted((line['name'], line['pct']) for line in estimate['lines'] if 'war_stability_factor' in line['name'])


# finding intel1-02
def test_war_role_terms_count_only_for_roles_the_save_settles_and_the_rest_is_named(tmp_path):
    def politics(name, relations, defensive='0.2'):
        return section(war_campaign(tmp_path / name, spirit=ROLE_SPIRIT, relations=relations, defensive=defensive), 'politics')
    # Role not saved: neither stability factor is applied as fact, both are named with their values.
    p = politics('open', ROLE_NOT_SAVED)
    assert _role_lines(p['stability_estimate']) == []
    assert p['stability_estimate']['not_counted'] == [
        'offensive_war_stability_factor or defensive_war_stability_factor (spirit_a): the save does not record who started the war (-10 % or +20 %)']
    # 35 base + 60 % popularity x 0.15 - 30 at war = 14; with the offensive factor 4, with the defensive one 34.
    assert p['stability_estimate']['estimated_pct'] == 14.0 and p['stability_estimate']['range_pct'] == [4.0, 34.0]
    # Attacker in one war, attacked in another: both roles count, in both estimates.
    p = politics('both', WAR_WITH_ENG.replace('@ROLE@', ATTACKER) + ' ' + WAR_WITH_FRA.replace('@ROLE@', DEFENDER))
    assert {l['key'] for l in p['war_support_estimate']['lines'] if l['source'] == 'at_war'} == {'WAR_SUPPORT_OFFNSIVE_WAR', 'WAR_SUPPORT_DEFENSIVE_WAR'}
    assert _role_lines(p['stability_estimate']) == [('spirit_a (defensive_war_stability_factor)', 20.0), ('spirit_a (offensive_war_stability_factor)', -10.0)]
    # Nothing is left open (an empty list is not sent).
    assert 'not_counted' not in p['war_support_estimate'] and 'not_counted' not in p['stability_estimate']
    # One war settled (attacker), one not: the offensive term counts, the defensive one is named with the opponent.
    p = politics('mixed', WAR_WITH_ENG.replace('@ROLE@', ATTACKER) + ' ' + WAR_WITH_FRA.replace('@ROLE@', ''))
    assert [l['key'] for l in p['war_support_estimate']['lines'] if l['source'] == 'at_war'] == ['WAR_SUPPORT_OFFNSIVE_WAR']
    assert p['war_support_estimate']['not_counted'] == ['defensive war: the save does not record who started the war with FRA (+20 % if it applies)']
    assert p['war_support_estimate']['estimated_pct'] == 56.0 and p['war_support_estimate']['range_pct'] == [56.0, 76.0]
    # The note carries the values of the defines, not a fixed +/-20 %.
    p = politics('define', ROLE_NOT_SAVED, defensive='0.3')
    assert p['war_support_estimate']['not_counted'] == ['offensive or defensive war: the save does not record who started the war (-20 % or +30 %)']
    assert p['war_support_estimate']['range_pct'] == [56.0, 100.0]


# finding ingredients-04
def test_stability_reads_the_war_direction_the_same_way_war_support_does(tmp_path):
    def stability(name, role):
        svc = war_campaign(tmp_path / name, relations=WAR_WITH_ENG.replace('@ROLE@', role),
                           spirit='offensive_war_stability_factor = 0.10 defensive_war_stability_factor = 0.30')
        return section(svc, 'politics')['stability_estimate']
    assert _role_lines(stability('attacker', ATTACKER)) == [('spirit_a (offensive_war_stability_factor)', 10.0)]
    assert _role_lines(stability('defender', DEFENDER)) == [('spirit_a (defensive_war_stability_factor)', 30.0)]
    unknown = stability('unknown', '')
    assert _role_lines(unknown) == []
    assert any('offensive_war_stability_factor or defensive_war_stability_factor' in note and '+10 % or +30 %' in note for note in unknown['not_counted'])


# finding ingredients-23
def test_estimate_sections_label_a_source_once_and_name_every_source_they_read(tmp_path):
    save = '''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic"
states={
 1={ owner="SPR" }
 2={ owner="POR" }
}
countries={
 SPR={
  stability=0.35 war_support=0.6 dynamic_modifier={ modifier={ modifier=dm_var } }
  politics={ political_power=180 ruling_party=fascism parties={ fascism={ popularity=50 country_leader={ { character={ id={ id=8 type=67 } } } } } } ideas={ spirit_a } }
  diplomacy={ active_relations={ POR={ puppet={ first="SPR" second="POR" autonomy_state="autonomy_puppet" freedom_level=0 } } } }
  units={ }
 }
 POR={ stability=0.5 war_support=0.5 politics={ political_power=0 ruling_party=fascism ideas={ spirit_a } }
  diplomacy={ autonomy_state={ current_state=autonomy_puppet progress=10 } active_relations={ SPR={ puppet={ first="SPR" second="POR" autonomy_state="autonomy_puppet" freedom_level=0 } } } }
  units={ } }
}
threat={threat=0.4}
character_manager={ database={
 character={ id={ id=8 type=67 } token="SPR_boss" country="SPR" country_leaders={ country_leader={ ideology=fascism traits={ good_trait } } } }
} }
'''
    game = {
        'localisation/english/x_l_english.yml': 'l_english:\n SPR: "Spain"\n POR: "Portugal"\n spirit_a: "Spirit A"\n',
        'common/defines/00_defines.lua': 'NDefines = {\n\nNPolitics = {\n\tBASE_POLITICAL_POWER_INCREASE = 2,\n},\n\nNCountry = {\n'
                                         '\tBASE_STABILITY_PARTY_POPULARITY_FACTOR = 0.15,\n\tWAR_SUPPORT_TENSION_IMPACT = 0.4,\n},\n}\n',
        'common/country_leader/traits.txt': 'leader_traits = {\n good_trait = { stability_factor = 0.10 political_power_factor = 0.15 }\n}\n',
        'common/ideas/t.txt': 'ideas = { country = { spirit_a = { modifier = { stability_factor = 0.05 } } } }\n',
        # A dynamic modifier whose two political power values are variables the save does not hold.
        'common/dynamic_modifiers/dm.txt': 'dm_var = { political_power_gain = a_var political_power_factor = b_var }\n',
        'common/autonomous_states/a.txt': 'autonomy_state = { id = autonomy_puppet min_freedom_level = 0 modifier = { stability_factor = -0.07 political_power_factor = -0.2 } }\n',
    }
    svc = make_service(tmp_path, save, game)
    sections = call(svc, 'hoi4_get_country_details', fields=['politics', 'political_power'])['sections']
    # The ruling leader's trait carries the same source label in both sections.
    stability = {l['source'] for l in sections['politics']['stability_estimate']['lines'] if l['key'] == 'good_trait'}
    power = {l['source'] for l in sections['political_power']['lines'] if l['key'] == 'good_trait'}
    assert stability == power == {'country_leader_trait'}
    # One dynamic modifier with two unread values is named once.
    assert sections['political_power']['not_counted'] == ['dm_var (dynamic modifier: value not in the save)']
    # The subject's autonomy level is summed into its estimate, and sources_read says so.
    subject = section(svc, 'politics', tag='POR')['stability_estimate']
    assert [l['pct'] for l in subject['lines'] if l['key'] == 'autonomy_puppet'] == [-7.0]
    assert any('autonomy level' in source for source in subject['sources_read'])


# finding intel1-23
def test_estimates_match_values_computed_by_hand(tmp_path):
    # At peace, world tension 40 %, ruling party at 60 %; one hired advisor with +15 % political power; a focus running.
    svc = advisor_campaign(tmp_path)
    sections = call(svc, 'hoi4_get_country_details', fields=['politics', 'political_power', 'advisors'])['sections']
    politics = sections['politics']
    # Stability: 35 base + 60 x 0.15 = 44.
    assert politics['stability_estimate']['estimated_pct'] == 44.0
    assert [(l['source'], l['pct']) for l in politics['stability_estimate']['lines']] == [('base', 35.0), ('ruling_party_popularity', 9.0)]
    # War support: 60 base + 40 x 0.4 (the default tension impact) = 76; at peace nothing is left open.
    assert politics['war_support_estimate']['estimated_pct'] == 76.0
    assert 'not_counted' not in politics['war_support_estimate'] and 'range_pct' not in politics['war_support_estimate']
    # Political power a day: (2 base - 1 for the running focus) x (1 + 0.15 advisor) = 1.15.
    power = sections['political_power']
    assert power['base'] == 2 and power['daily_estimate'] == 1.15 and power['complete'] is False
    assert sorted((l['source'], l['modifier'], l['value']) for l in power['lines']) == [
        ('advisor_trait', 'political_power_factor', 0.15), ('focus in progress', 'political_power_gain', -1)]
    # Laws: the held ones are found, the others cost 150 of the 180 political power.
    economy = politics['laws_available']['economy']
    assert politics['laws'] == {'economy': 'war_economy', 'trade': 'limited_exports'}
    assert economy['current'] == 'war_economy' and [(o['key'], o['ready'], o['cost']) for o in economy['options']] == [('civilian_economy', 'yes', 150)]
    # Advisors: the hired one is listed as hired, nobody else was recruited.
    assert [(a['key'], a['slot'], a['cost']) for a in sections['advisors']['hired']] == [('SPR_adv', 'political_advisor', 150)]
    assert 'candidates' not in sections['advisors']
