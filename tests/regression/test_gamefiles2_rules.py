"""Rules read straight from the game folder: engine constants, definitions outside the shared index,
the peace-conference numbers, the technology tree, and files no real game would hold."""
import re
import time

from hoi4_copilot.gamefiles import GameData

from _builders_gamefiles2 import PEACE_DEFINES, ask, data_of, lookup, make_game, make_service, peace_service, service_of

DEFINES = '''NDefines = {
NMilitary = {
	MAX_DIVISION_BRIGADE_WIDTH = 5, -- was 4 until 1.5
	REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS = {  -- battalions needed in a column
		4, -- was 3 before 1.19
	},
	SPEED_LIST = {  -- per terrain
		1.0, -- plains, up from 0.8 in 1.12
		0.5, -- hills (was 2)
	},
},
NNavy = {
	SMALL = 1e-5,
	BIG = 2.5e+3,
	PLAIN = 0.25, -- control
	WORDS = "none", -- 7 is in the comment only
},
}
'''


# finding gamefiles2-22
def test_engine_constants_are_read_without_their_comments_and_with_exponents(tmp_path):
    gd = data_of(tmp_path, {'common/defines/00_defines.lua': DEFINES})
    assert gd.define_numbers('NMilitary.MAX_DIVISION_BRIGADE_WIDTH') == [5]
    assert gd.define_numbers('NMilitary.SPEED_LIST') == [1.0, 0.5]
    limits = gd.template_designer_limits()
    assert limits['battalion_columns'] == 5 and limits['regimental_support_needs_battalions_in_column'] == 4
    assert (gd.define_number('NNavy.PLAIN'), gd.define_number('NNavy.SMALL'), gd.define_number('NNavy.BIG')) == (0.25, 1e-5, 2500.0)
    assert gd.define_number('NNavy.WORDS', 'absent') == 'absent' and gd.define_numbers('NNavy.MISSING') == []
    # The comment is still shown to the reader of the constant.
    assert 'was 3 before 1.19' in gd.lookup('define', 'REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS')['items'][0]['definition']


# finding gamefiles2-02
def test_a_typo_in_a_directly_read_definition_is_skipped_and_reported_not_blamed_on_the_save(tmp_path):
    files = {
        'common/modifiers/00_static_modifiers.txt': 'non_core_controller = { local_factories = -0.75 }\n',
        'common/resistance_compliance_modifiers/m.txt':
            'compliance_40 = { type = core_compliance_modifier threshold = = 40 state_modifier = { local_factories = 0.1 } }\n'
            'compliance_60 = { type = core_compliance_modifier threshold = 60 state_modifier = { local_factories = 0.1 } }\n',
        'common/autonomous_states/a.txt': 'autonomy_state = { id = autonomy_dominion min_freedom_level = 0.6 }\n'
                                          'autonomy_state = { id = autonomy_puppet is_puppet = = yes min_freedom_level = 0.2 }\n',
        'common/peace_conference/cost_modifiers/c.txt': 'peace_action_modifiers = { pm_good = { peace_action_type = take_states cost_multiplier = 0.5 } '
                                                        'pm_bad = { peace_action_type = = take_states cost_multiplier = 0.5 } }\n',
        'common/bop/b.txt': 'bop_good = { side = { id = left stability_factor = 0.1 } }\nbop_bad = { side = { id = = left } }\n',
    }
    game = make_game(tmp_path, files)
    relation = 'diplomacy={ active_relations={ POR={ puppet={ first="SPR" second="POR" autonomy_state="autonomy_puppet" freedom_level=0 } } } }'
    svc = make_service(tmp_path, game, country=relation)
    # The save is complete and valid: no tool may fail over a typo in a game file.
    for tool, args in (('hoi4_get_campaign_briefing', {}), ('hoi4_get_production', {}), ('hoi4_get_country_details', {}),
                       ('hoi4_compare_countries', {'tags': ['SPR']})):
        ask(svc, tool, **args)
    gd = GameData(game)
    assert list(gd.direct_definitions('resistance_compliance_modifiers')) == ['compliance_60']
    assert list(gd.autonomy_levels()) == ['autonomy_dominion']
    assert [m['key'] for m in gd.peace_cost_modifiers()] == ['pm_good']
    assert gd.modifier_carriers('stability_factor')['gd:bop'] == ['bop_good']
    reported = {(row['file'].replace('\\', '/'), row.get('key')) for row in gd.skipped}
    assert {('common/resistance_compliance_modifiers/m.txt', 'compliance_40'), ('common/autonomous_states/a.txt', 'autonomy_state'),
            ('common/peace_conference/cost_modifiers/c.txt', 'pm_bad'), ('common/bop/b.txt', 'bop_bad')} <= reported


# finding peace-23
def test_state_resources_come_from_the_script_not_from_a_commented_out_line(tmp_path):
    history = {20: 'state = {\n id = 20\n # resources = { steel = 500 }   old value, commented out\n resources = { steel = 5 oil = 1.2.3 }\n}\n',
               21: 'state = {\n id = 22\n resources = { chromium = 3 }\n}\n'}
    svc = peace_service(tmp_path, [(1, 'GER'), (20, 'FRA')], history=history)
    rules = svc.intel(None).game.state_value_rules()
    # A value that is not a number is left out instead of failing every price; `id =` wins over the file name.
    assert rules['resources'] == {20: {'steel': 5.0}, 22: {'chromium': 3.0}}
    pc = ask(svc, 'hoi4_get_states', query='20')['states'][0]['peace_conference']
    assert pc['value']['resources'] == 5.0 and pc['value']['total'] == 32.0 and pc['take_state']['cost'] == 32


def bid(negotiator, state_id, status):
    return f'take_states={{ negotiator="{negotiator}" taker="{negotiator}" giver="FRA" state={state_id} cost=26 status={status} }}'


# Turn 1: the player's demand on 16 was contested and dropped (status 4); Italy's demand on 18 stands (status 2).
HISTORY = ('history={ GER={ bidding={ actions={ %s } } bidding={ actions={ } } } ITA={ bidding={ actions={ %s } } bidding={ actions={ } } } }'
           % (bid('GER', 16, 4), bid('ITA', 18, 2)))
CONFERENCE = [(1, 'GER', 100000), (2, 'ITA', 100000), (16, 'FRA', 0), (18, 'FRA', 0)]


# finding peace-20
def test_peace_rule_text_follows_the_installed_factors_and_missing_constants_are_named(tmp_path):
    defines = (PEACE_DEFINES.replace('CONTESTED_BID = 1.2', 'CONTESTED_BID = 1.5').replace('BID_MIN = 1.15', 'BID_MIN = 1.4')
               .replace('BID_STEP = 0.15', 'BID_STEP = 0.3'))
    svc = peace_service(tmp_path / 'modded', CONFERENCE, defines=defines, conference=HISTORY)
    s16, s18 = (s['peace_conference']['take_state'] for s in ask(svc, 'hoi4_get_states', query='16,18')['states'])
    assert s16['by_category'] == {'contested_before': 1.5} and s18['by_category'] == {'rival_bid_standing': 1.4}
    text = ask(svc, 'hoi4_get_wars')['peace_conference']['rules']['contested']
    assert set(re.findall(r'x(\d+(?:\.\d+)?)', text)) == {'1.5', '1.4', '1.6'} and '+0.3 a turn' in text
    # With the game's own numbers the text reads as before.
    plain = ask(peace_service(tmp_path / 'plain', CONFERENCE, conference=HISTORY), 'hoi4_get_wars')['peace_conference']
    assert 'x1.2 each time' in plain['rules']['contested'] and 'x1.15 more, +0.15 a turn' in plain['rules']['contested']
    assert 'default' not in plain['evidence']
    # No defines file: the built-in numbers are used, and the answer says for which constants.
    svc = peace_service(tmp_path / 'bare', CONFERENCE, defines=None, conference=HISTORY)
    game = svc.intel(None).game
    assert game.state_value_rules()['defaults_used'] == ['NCountry.STATE_VALUE_BASE', 'NCountry.STATE_VALUE_BUILDING_SLOTS_MULT', 'NCountry.STATE_VALUE_MANPOWER_FACTOR']
    assert len(game.peace_bid_factors()['defaults_used']) == 4 and game.peace_bid_factors()['contested'] == 1.2
    pc = ask(svc, 'hoi4_get_states', query='16')['states'][0]['peace_conference']
    assert pc['value']['base'] == 10.0 and pc['value']['total'] == 26.0
    assert 'built-in default numbers' in pc['note'] and 'NCountry.STATE_VALUE_BASE' in pc['note']
    assert 'NDiplomacy.PEACE_COST_FACTOR_CONTESTED_BID' in ask(svc, 'hoi4_get_wars')['peace_conference']['evidence']


# finding peace-22
def test_a_peace_cost_multiplier_given_as_a_script_constant_is_applied_or_reported(tmp_path):
    mods = ('@big = 4\npeace_action_modifiers = {\n'
            ' m_const = { category = c_const peace_action_type = take_states enable = { always = yes } cost_multiplier = @big }\n'
            ' m_lost = { category = c_lost peace_action_type = take_states enable = { always = yes } cost_multiplier = @nowhere }\n}\n')
    svc = peace_service(tmp_path, [(1, 'GER', 100000), (16, 'FRA', 100000)], modifiers=mods)
    game = svc.intel(None).game
    assert [(m['key'], m['multiplier']) for m in game.peace_cost_modifiers()] == [('m_const', 4)]
    take = ask(svc, 'hoi4_get_states', query='16')['states'][0]['peace_conference']['take_state']
    assert take['multiplied_by'] == 4.0 and take['cost'] == 108
    assert ask(svc, 'hoi4_get_wars')['peace_conference']['state_prices'][0]['take_cost'] == 108
    # A constant the file does not define cannot be applied; the modifier is listed as unread, not dropped in silence.
    assert [row['key'] for row in game.skipped if 'cost_multiplier' in row['reason']] == ['m_lost']


# finding security-14
def test_unusual_wiki_pages_and_deep_nesting_cost_time_in_proportion_to_their_size(tmp_path):
    files = {
        'wiki/Brackets.html': '<title>Brackets</title>' + '<' * 200_000,
        'wiki/Scripts.html': '<title>Scripts</title>' + '<script' * 40_000,
        'wiki/Page.html': '<title>Page - Hearts of Iron 4 Wiki</title><div id="mw-content-text" class="x"><script>var a = "<p>";</script>'
                          '<style>p { }</style><p>Infantry is <b>cheap</b>.</p></div>',
        'common/ideas/x.txt': 'ideas = { country = { deep_idea = { modifier = ' + '{ a = ' * 2000 + '1' + ' }' * 2000 + ' } } } }\n',
    }
    svc = service_of(tmp_path, files)
    start = time.perf_counter()
    assert lookup(svc, kind='wiki', query='Page')['items'][0]['text'] == 'Infantry is cheap .'
    assert lookup(svc, kind='wiki', query='Brackets')['total'] == 1 and lookup(svc, kind='wiki', query='Scripts')['total'] == 1
    # Seconds would mean the quadratic readers are back (they needed more than ten here); this takes milliseconds.
    assert time.perf_counter() - start < 3.0
    # A definition nested deeper than the interpreter's stack is cut with a marker, not an internal error.
    row = lookup(svc, kind='idea', query='deep_idea')['items'][0]
    assert 'nested deeper than 64 levels: not shown' in row['definition']


TECHS = ('technologies = {\n basic_tank = { research_cost = 1 sub_technologies = { tank_destroyer } path = { leads_to_tech = improved_tank } }\n'
         ' alt_tank = { research_cost = 1 path = { leads_to_tech = improved_tank } }\n improved_tank = { research_cost = 1 }\n'
         ' tank_destroyer = { research_cost = 1 }\n first_tech = { research_cost = 1 path = { leads_to_tech = second_tech } }\n second_tech = { research_cost = 1 }\n}\n')


# finding gamefiles2-24
def test_several_prerequisite_technologies_are_not_presented_as_all_required(tmp_path):
    gd = data_of(tmp_path, {'common/technologies/t.txt': TECHS})
    row = gd.lookup('technology', 'improved_tank')['items'][0]
    assert row['prerequisite_techs'] == ['basic_tank', 'alt_tank'] and 'all of them or only one' in row['prerequisite_techs_note']
    assert 'prerequisite_techs_note' not in gd.lookup('technology', 'second_tech')['items'][0]


# finding gamefiles2-15
def test_a_sub_technology_is_not_told_that_nothing_comes_before_it(tmp_path):
    gd = data_of(tmp_path, {'common/technologies/t.txt': TECHS})
    note = gd.lookup('technology', 'tank_destroyer')['items'][0]['prerequisite_techs_note']
    assert 'sub-technology of basic_tank' in note and 'nothing has to be researched' not in note
    assert 'nothing has to be researched before it' in gd.lookup('technology', 'first_tech')['items'][0]['prerequisite_techs_note']
