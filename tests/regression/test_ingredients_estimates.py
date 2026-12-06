"""The held modifier sources behind the stability, war support, political power and price estimates:
what is read, and that what cannot be read is named in not_counted instead of counting as zero."""
import json

from hoi4_copilot import ingredients
from hoi4_copilot.gamefiles import game_data
from hoi4_copilot.ingredients import held_sources, leader_traits
from hoi4_copilot.triggers import dynamic_modifiers

from _builders_ingredients import (ECONOMY, add_strip_map, call, country, estimates, line_values, make_game, make_save,
                                   make_service)

SPIRIT_GAME = {
    'common/ideas/t.txt': 'ideas = { %s country = { spirit_a = { modifier = { stability_factor = 0.05 } } } }\n' % ECONOMY,
    'common/country_leader/traits.txt': ('leader_traits = {\n good_trait = { stability_factor = 0.10 political_power_factor = 0.15 }\n'
                                         ' bad_trait = { stability_factor = -0.20 }\n other_role_trait = { stability_factor = 0.33 }\n}\n'),
    'common/buildings/b.txt': 'buildings = {\n landmark_a = { provincial = yes country_modifiers = { modifiers = { stability_factor = 0.05 } } }\n}\n',
}
RULING = 'fascism={ popularity=50 country_leader={ { character={ id={ id=8 type=67 } } } } }'


def _by_key(estimate):
    return {key: v for (_, key), v in line_values(estimate).items()}


# finding ingredients-01
def test_dynamic_modifier_saved_as_disabled_is_left_out_and_every_block_is_read(tmp_path):
    game = make_game(tmp_path, {
        'common/ideas/t.txt': 'ideas = { %s }\n' % ECONOMY,
        'common/dynamic_modifiers/dm.txt': ('dm_off = { enable = { always = no } stability_factor = 0.25 political_power_gain = 0.5 }\n'
                                            'dm_second = { stability_factor = 0.07 }\n')})
    saved = 'dynamic_modifier={ modifier={ modifier=dm_off enabled=no } } dynamic_modifier={ modifier={ modifier=dm_second } }'
    service = make_service(tmp_path, make_save(spr=saved), game)
    intel, c = country(service)
    held = {s['key'] for s in held_sources(intel, 'SPR', c)[0] if s['source'] == 'dynamic modifier'}
    # The estimates and the has_dynamic_modifier trigger read the same save entries the same way.
    assert held == {name for name, _ in dynamic_modifiers(c)} == {'dm_second'}
    stability, _, power = estimates(service)
    assert _by_key(stability).get('dm_second') == 7.0
    assert 'dm_off' not in _by_key(stability) and 'dm_off' not in _by_key(power)


# finding ingredients-02
def test_held_sources_that_cannot_be_read_are_named_in_not_counted(tmp_path):
    # One character: the ruling leader (good_trait) and a hired advisor whose trait the game files do not define.
    characters = ('character_manager={ database={\n character={ id={ id=8 type=67 } token="SPR_boss" country="SPR" '
                  'country_leaders={ country_leader={ ideology=fascism traits={ good_trait } } } '
                  'advisors={ advisor={ slot=political_advisor idea_token=boss_adv political_power=150 traits={ undefined_trait } } } }\n} }\n')
    hired = 'characters={ appointed_advisors={ { slot=political_advisor character={ id={ id=8 type=67 } } } } }'
    landmark = 'provinces={ 100={ buildings={ landmark_a={ level=1 } } } }'
    other_party = ' democratic={ popularity=10 country_leader={ { character={ id={ id=999 type=67 } } } } }'

    def stability_and_power(root, with_map, parties, ideas):
        game = make_game(root, SPIRIT_GAME)
        if with_map:
            add_strip_map(game)
        save = make_save(spr=hired, spr_politics='parties={ ' + parties + ' }', ideas=ideas, top=characters + landmark)
        stability, _, power = estimates(make_service(root, save, game))
        return stability, power

    # With the map and a consistent party block everything is counted; only the undefined trait is named.
    stability, _ = stability_and_power(tmp_path / 'readable', True, RULING, 'war_economy spirit_a')
    lines = line_values(stability)
    assert lines[('idea', 'spirit_a')] == 5.0 and lines[('country_leader_trait', 'good_trait')] == 10.0 and lines[('building', 'landmark_a')] == 5.0
    assert stability['not_counted'] == ['SPR_boss: undefined_trait (advisor trait: not defined in the game files)']

    # An idea the game files do not define, no map, and another party naming a character the save does not hold.
    stability, power = stability_and_power(tmp_path / 'unreadable', False, RULING + other_party, 'war_economy spirit_a idea_x')
    lines = line_values(stability)
    assert lines[('country_leader_trait', 'good_trait')] == 10.0          # the ruling leader is still read
    assert ('building', 'landmark_a') not in lines
    for estimate in (stability, power):
        named = estimate['not_counted']
        assert 'idea_x (idea: not defined in the game files)' in named
        assert any('undefined_trait' in note and 'advisor trait' in note for note in named)
        assert any(note.startswith('landmark_a (building:') and 'without the game map' in note for note in named)

    # A long list is cut and says so.
    many = ' '.join(f'mod_idea_{i}' for i in range(20))
    stability, _ = stability_and_power(tmp_path / 'many', True, RULING, 'war_economy ' + many)
    assert len(stability['not_counted']) == ingredients.MAX_UNREAD_NOTES + 1
    assert stability['not_counted'][-1] == '9 more held sources could not be read (not listed)'


THREE_DECIMALS = {
    'common/ideas/t.txt': ('ideas = { %s country = { cheap = { modifier = { political_advisor_cost_factor = -0.125 '
                           'party_popularity_stability_factor = 0.005 economy_cost_factor = -0.125 } } } }\n' % ECONOMY),
    'common/autonomous_states/puppet.txt': 'autonomy_state = { id = autonomy_puppet min_freedom_level = 0.0 modifier = { cic_to_overlord_factor = 0.125 } }\n',
}


def _three_decimal_service(tmp_path):
    advisor = ('character_manager={ database={\n character={ id={ id=9 type=67 } token="SPR_adv" country="SPR" '
               'advisors={ advisor={ slot=political_advisor idea_token=spr_adv political_power=150 traits={ } } } }\n} }\n')
    subject = 'cores={ 3 } diplomacy={ autonomy_state={ current_state=autonomy_puppet progress=100 } } politics={ political_power=0 ideas={ war_economy } }'
    save = make_save(spr='characters={ }', spr_politics='parties={ fascism={ popularity=60 } }', ideas='war_economy cheap', top=advisor,
                     por=subject, state2='buildings={ industrial_complex={ level=20 } arms_factory={ level=10 } }')
    return make_service(tmp_path, save, make_game(tmp_path, THREE_DECIMALS))


# finding ingredients-05
def test_factor_with_a_third_decimal_reaches_prices_and_shares_unrounded(tmp_path):
    service = _three_decimal_service(tmp_path)
    sections = call(service, 'hoi4_get_country_details', fields=['politics', 'advisors'])['sections']
    advisor = sections['advisors']['candidates']['political_advisor'][0]
    assert advisor['base_cost'] == 150 and advisor['cost'] == 131          # floor(150 x (1 - 0.125))
    law = next(o for o in sections['politics']['laws_available']['economy']['options'] if o['key'] == 'civilian_economy')
    assert law['cost'] == 131.25                                            # 150 x (1 - 0.125)
    popularity = next(row for row in sections['politics']['stability_estimate']['lines'] if row['source'] == 'ruling_party_popularity')
    assert popularity['pct'] == 9.3                                         # 60 x (0.15 + 0.005)
    panel = call(service, 'hoi4_get_production', tag='POR')['sections']['production']['factory_summary']['construction_panel']
    assert panel['overlord_factor'] == 0.125 and panel['estimate']['given_to_overlord'] == 3


# finding intel1-07
def test_cost_factor_is_shown_with_its_third_decimal(tmp_path):
    sections = call(_three_decimal_service(tmp_path), 'hoi4_get_country_details', fields=['politics', 'advisors'])['sections']
    economy = sections['politics']['laws_available']['economy']
    assert {o['cost_factor'] for o in economy['options'] if 'cost_factor' in o} == {-0.125}
    assert [row['factor'] for row in economy['cost_factor_from']] == [-0.125]
    assert sections['advisors']['candidates']['political_advisor'][0]['cost_factor'] == -0.125
    # A percentage for display keeps its two decimals.
    intel, c = country(_three_decimal_service(tmp_path / 'percent'))
    lines, _ = ingredients.lines_for(intel, 'SPR', c, 'political_advisor_cost_factor')
    assert [row['pct'] for row in lines] == [-12.5]


# finding ingredients-06
def test_ruling_leader_traits_come_from_the_ruling_character_id_not_a_shared_template(tmp_path):
    characters = ('character_manager={ database={\n'
                  ' character={ id={ id=7 type=67 } template="generic_leader" country="POR" country_leaders={ country_leader={ ideology=fascism traits={ bad_trait } } } }\n'
                  ' character={ id={ id=8 type=67 } template="generic_leader" country="SPR" country_leaders={ country_leader={ ideology=fascism traits={ good_trait } } } }\n} }\n')
    save = make_save(spr_politics='parties={ ' + RULING + ' }', ideas='spirit_a', top=characters)
    service = make_service(tmp_path, save, make_game(tmp_path, SPIRIT_GAME))
    intel, c = country(service)
    assert intel.country_leaders(c, 'fascism')['ruling_id'] == 8
    assert [trait for trait, _ in leader_traits(intel, c, intel.politics(c))] == ['good_trait']
    answer = call(service, 'hoi4_get_country_details', fields=['politics'])
    assert line_values(answer['sections']['politics']['stability_estimate'])[('country_leader_trait', 'good_trait')] == 10.0
    assert 'bad_trait' not in json.dumps(answer)


# finding ingredients-10
def test_leader_with_several_roles_gives_the_ruling_partys_role_or_is_named(tmp_path):
    def stability(root, roles, files=None):
        characters = ('character_manager={ database={\n character={ id={ id=8 type=67 } token="SPR_leader" country="SPR"\n'
                      '  country_leaders={ %s } }\n} }\n' % roles)
        save = make_save(spr_politics='parties={ ' + RULING + ' }', ideas='spirit_a', top=characters)
        return estimates(make_service(root, save, make_game(root, {**SPIRIT_GAME, **(files or {})})))[0]

    def leader_lines(estimate):
        return [key for (source, key) in line_values(estimate) if source == 'country_leader_trait']

    # The role that names the ruling party is used, wherever it stands.
    est = stability(tmp_path / 'party', 'country_leader={ ideology=democratic traits={ other_role_trait } } country_leader={ ideology=fascism traits={ good_trait } }')
    assert leader_lines(est) == ['good_trait'] and not est.get('not_counted')
    # A role that names one of the ruling party's ideology types (common/ideologies) is that party's role.
    types = {'common/ideologies/00_ideologies.txt': 'ideologies = { fascism = { types = { falangism = { } } } democratic = { types = { liberalism = { } } } }\n'}
    est = stability(tmp_path / 'type', 'country_leader={ ideology=liberalism traits={ other_role_trait } } country_leader={ ideology=falangism traits={ good_trait } }', types)
    assert leader_lines(est) == ['good_trait'] and not est.get('not_counted')
    # No role can be tied to the ruling party: no trait is asserted and the leader is named.
    est = stability(tmp_path / 'open', 'country_leader={ ideology=liberalism traits={ other_role_trait } } country_leader={ ideology=falangism traits={ good_trait } }')
    assert leader_lines(est) == []
    assert any('country leader trait' in note and '2 country leader roles' in note for note in est['not_counted'])


# finding ingredients-11
def test_script_constant_in_a_held_modifier_is_resolved_or_named(tmp_path):
    game = make_game(tmp_path, {'common/ideas/t.txt': (
        '# @bonus = 0.9\n@bonus = 0.1\nideas = { country = {\n'
        ' spirit_const = { modifier = { stability_factor = @bonus war_support_factor = 0.02 political_power_gain = @bonus } }\n'
        ' spirit_lost = { modifier = { stability_factor = @elsewhere } }\n} }\n')})
    stability, war_support, power = estimates(make_service(tmp_path, make_save(ideas='spirit_const spirit_lost'), game))
    # A constant its file defines is read as its number.
    assert line_values(stability)[('idea', 'spirit_const')] == 10.0
    assert line_values(war_support)[('idea', 'spirit_const')] == 2.0
    assert line_values(power)[('idea', 'spirit_const')] == 0.1
    # One the file does not define is named, for the modifier it sets and nowhere else.
    assert ('idea', 'spirit_lost') not in line_values(stability)
    assert any(note.startswith('spirit_lost (idea: stability_factor') and '@elsewhere' in note for note in stability['not_counted'])
    assert not war_support.get('not_counted') and not power.get('not_counted')


# finding ingredients-25
def test_balance_of_power_that_cannot_be_placed_is_named(tmp_path):
    balance = ('SPR_power_balance = {\n initial_value = 0\n left_side = l\n right_side = r\n decision_category = x\n'
               ' range = { id = mid_range min = -0.1 max = 0.1 modifier = { stability_factor = 0.01 political_power_factor = 0.01 } }\n'
               ' side = { id = l icon = a range = { id = l_low min = -0.5 max = -0.1 modifier = { stability_factor = -0.05 political_power_factor = -0.05 } } }\n'
               ' side = { id = r icon = b range = { id = r_low min = 0.1 max = 0.5 modifier = { stability_factor = 0.05 political_power_factor = 0.05 } } }\n}\n')

    def read(root, template, value):
        game = make_game(root, {**SPIRIT_GAME, 'common/bop/b.txt': balance})
        top = 'power_balance={ power_balances={ { template=%s countries={ SPR } value=%s } } }' % (template, value)
        stability, _, power = estimates(make_service(root, make_save(ideas='spirit_a', top=top), game))
        return stability, power

    stability, power = read(tmp_path / 'inside', 'SPR_power_balance', '0.3')
    assert line_values(stability)[('balance_of_power', 'r_low')] == 5.0 and not stability.get('not_counted')
    for case, template, value, reason in (('outside', 'SPR_power_balance', '0.8', 'the saved value 0.8 is in none of the ranges the game files define'),
                                          ('undefined', 'SPR_mod_balance', '0.3', 'not defined in the game files')):
        for estimate in read(tmp_path / case, template, value):
            assert not [key for key in line_values(estimate) if 'balance' in key[0]]
            assert estimate['not_counted'] == [f'{template} (balance of power: {reason})']


# finding hygiene-06
def test_carrier_check_lists_a_carrier_the_estimates_do_not_read_and_fails(tmp_path, capsys):
    listed = make_game(tmp_path / 'listed', SPIRIT_GAME)
    assert ingredients.unhandled(game_data(listed)) == []
    assert ingredients.main([str(listed)]) == 0
    unlisted = make_game(tmp_path / 'unlisted', {**SPIRIT_GAME, 'common/technologies/t.txt': 'technologies = { tech_a = { stability_factor = 0.01 } }\n'})
    assert ingredients.unhandled(game_data(unlisted)) == [('stability_factor', 'technology', 1, ['tech_a'])]
    capsys.readouterr()
    assert ingredients.main([str(unlisted)]) == 1
    assert 'UNHANDLED stability_factor: technology' in capsys.readouterr().out
    assert ingredients.main([]) == 2
