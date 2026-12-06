"""The other common/ folders (kind "game_definition"): a definition is indexed under its own key
however few definitions its file holds, and no definition is lost to a shared key."""
import json

from _builders_gamefiles1 import blames_the_save, call, game_data_of, service_of

ORG = ('{name} = {{\n icon = x\n allowed = {{ original_tag = AAA }}\n equipment_type = {{ armor }}\n research_categories = {{ armor }}\n'
       ' initial_trait = {{ name = {name}_t0 equipment_bonus = {{ armor_value = 0.05 }} }}\n'
       ' trait = {{ token = {name}_t1 }}\n trait = {{ token = {name}_t2 }}\n}}\n')
ORG_FOLDER = 'common/military_industrial_organization/organizations/'
# Blocks inside a definition, which the 1.0.0 index took for definitions.
PARTS = {'rule', 'modifier', 'allowed', 'ai_subject_wants_higher', 'equipment_type', 'research_categories', 'initial_trait', 'trait',
         'enable', 'remove_trigger', 'position', 'country', 'focus'}


def keys(gd):
    return set(gd.index()['game_definition'])


# finding gamefiles1-02
def test_a_lone_definition_made_of_blocks_is_indexed_as_itself(tmp_path):
    gd = game_data_of(tmp_path, {
        'common/dynamic_modifiers/one.txt':
            'my_dynamic_modifier = {\n enable = { always = yes }\n remove_trigger = { has_war = no }\n icon = GFX_x\n political_power_factor = 0.1\n}\n',
        # Nothing but rule blocks inside: still one definition, not a wrapper around two.
        'common/dynamic_modifiers/only_blocks.txt': 'only_blocks_modifier = {\n enable = { always = yes }\n remove_trigger = { has_war = no }\n}\n',
        'common/dynamic_modifiers/three.txt':
            'dm_a = { enable = { always = yes } remove_trigger = { always = no } stability_factor = 0.05 }\n'
            'dm_b = { enable = { always = yes } remove_trigger = { always = no } }\ndm_c = { y = 1 }\n',
    })
    assert keys(gd) == {'my_dynamic_modifier', 'only_blocks_modifier', 'dm_a', 'dm_b', 'dm_c'}
    assert gd.dynamic_modifier_values('my_dynamic_modifier') == {'political_power_factor': 0.1}
    assert gd.dynamic_modifier_values('dm_a') == {'stability_factor': 0.05}
    assert gd.skipped == []


# finding invariants-08
def test_one_two_or_three_organisations_in_a_file_are_indexed_by_name(tmp_path):
    for count in (1, 2, 3):
        names = ['AAA_tank_works', 'AAA_shipyard', 'AAA_aircraft_plant'][:count]
        gd = game_data_of(tmp_path / str(count), {ORG_FOLDER + 'AAA.txt': ''.join(ORG.format(name=name) for name in names)},
                          ' AAA_tank_works:0 "Alpha Tank Works"\n')
        assert keys(gd) == set(names), count
        assert [row['key'] for row in gd.lookup('any', names[-1], 5)['items']] == [names[-1]]
        assert [row['key'] for row in gd.lookup('any', 'Alpha Tank Works', 5)['items']] == ['AAA_tank_works']
        assert list(gd.mio_traits(names[-1])) == [names[-1] + '_t0', names[-1] + '_t1', names[-1] + '_t2']


AUTONOMY = {
    'common/autonomous_states/dominion.txt':
        'autonomy_state = {\n id = autonomy_dominion\n default = yes\n min_freedom_level = 0.8\n manpower_influence = 0.3\n'
        ' rule = { can_not_declare_war = no can_decline_call_to_war = yes }\n'
        ' modifier = { cic_to_overlord_factor = 0.1 }\n ai_subject_wants_higher = { factor = 1 }\n allowed = { always = yes }\n}\n',
    'common/autonomous_states/puppet.txt':
        'autonomy_state = {\n id = autonomy_puppet\n is_puppet = yes\n min_freedom_level = 0.4\n manpower_influence = 0.9\n'
        ' rule = { can_not_declare_war = yes can_decline_call_to_war = no }\n'
        ' modifier = { cic_to_overlord_factor = 0.75 }\n ai_subject_wants_higher = { factor = 1 }\n allowed = { always = yes }\n}\n',
}


# finding gamefiles2-13
def test_an_autonomy_level_is_found_by_its_id_its_name_its_folder_and_its_text(tmp_path):
    svc = service_of(tmp_path, AUTONOMY, ' autonomy_dominion:0 "Dominion"\n autonomy_puppet:0 "Puppet"\n')
    for level, share in (('autonomy_puppet', '0.75'), ('autonomy_dominion', '0.1')):
        row = call(svc, 'hoi4_lookup_game_data', query=level)['items'][0]
        assert row['key'] == level and f'cic_to_overlord_factor = {share}' in row['definition']
    by_name = call(svc, 'hoi4_lookup_game_data', query='Puppet', kind='game_definition')
    assert [row['key'] for row in by_name['items']] == ['autonomy_puppet']
    listing = call(svc, 'hoi4_lookup_game_data', query='*', category='autonomous_states')
    assert sorted(row['key'] for row in listing['items']) == ['autonomy_dominion', 'autonomy_puppet']
    by_text = call(svc, 'hoi4_lookup_game_data', query='cic_to_overlord_factor = 0.75', match='text')
    assert [row['key'] for row in by_text['items']] == ['autonomy_puppet']
    gd = game_data_of(tmp_path / 'direct', AUTONOMY)
    assert not keys(gd) & PARTS
    assert set(gd.autonomy_levels()) == {'autonomy_dominion', 'autonomy_puppet'}


PALETTE = '''continuous_focus_palette = {
	id = generic_focus

	country = {
		factor = 1
	}

	default = yes
	reset_on_civilwar = no

	position = { x = 50 y = 1150 }

	focus = {
		id = generic_naval_production
		icon = GFX_goal_continuous_naval_production
		daily_cost = 1
		available_if_capitulated = no
		modifier = { industrial_capacity_dockyard = 0.1 }
	}
	focus = {
		id = generic_construction_engineering
		icon = GFX_goal_continuous_def_building
		daily_cost = 1
		available_if_capitulated = no
		modifier = { production_speed_buildings_factor = 0.1 }
	}
	focus = {
		id = generic_army_training
		icon = GFX_goal_continuous_army_training
		daily_cost = 1
		available_if_capitulated = no
		modifier = { army_training_time_factor = -0.1 }
	}
}
'''
CONTINUOUS = ('generic_naval_production', 'generic_construction_engineering', 'generic_army_training')


# finding gamefiles1-07
def test_every_continuous_focus_of_a_palette_is_indexed_under_its_id(tmp_path):
    files = {'common/continuous_focus/generic.txt': PALETTE}
    gd = game_data_of(tmp_path, files)
    assert keys(gd) == set(CONTINUOUS)
    assert gd.skipped == []
    assert {gd.index()['game_definition'][key]['tree'] for key in CONTINUOUS} == {'generic_focus'}
    svc = service_of(tmp_path / 'service', files, ' generic_army_training:0 "Army Training"\n')
    for key in CONTINUOUS:
        assert [row['key'] for row in call(svc, 'hoi4_lookup_game_data', query=key)['items']] == [key]
    by_text = call(svc, 'hoi4_lookup_game_data', query='production_speed_buildings_factor', match='text')
    assert [row['key'] for row in by_text['items']] == ['generic_construction_engineering']
    by_name = call(svc, 'hoi4_lookup_game_data', query='Army Training')
    assert [row['key'] for row in by_name['items']] == ['generic_army_training']


# finding actions-25
def test_a_finished_focus_tree_says_that_continuous_focuses_are_not_evaluated(tmp_path):
    files = {'common/national_focus/f.txt': 'focus_tree = { id = spanish_focus continuous_focus_position = { x = 50 y = 1000 } focus = { id = SPA_a cost = 10 } }\n',
             'common/continuous_focus/generic.txt': PALETTE}
    svc = service_of(tmp_path, files, country='focus_tree=spanish_focus focus={ progress=4 completed="SPA_a" }')
    focuses = call(svc, 'hoi4_get_available_actions', include='focuses')['focuses']
    assert focuses['available_total'] == 0 and focuses['tree'] == 'spanish_focus'
    assert 'continuous' in focuses['note'].lower() and 'continuous_focus' in focuses['note']
    # The lookup that note points to lists them.
    listing = call(svc, 'hoi4_lookup_game_data', query='*', category='continuous_focus')
    assert sorted(row['key'] for row in listing['items']) == sorted(CONTINUOUS)


PEACE = {
    'common/peace_conference/categories/c.txt':
        'peace_action_categories = { belonged_to_someone_else = { name = CAT_NAME color = { 1 2 3 } } other_cat = { name = X } }\n',
    'common/peace_conference/cost_modifiers/m.txt':
        'peace_action_modifiers = { belonged_to_someone_else = { category = belonged_to_someone_else peace_action_type = take_states cost_multiplier = 0.5 }'
        ' another = { peace_action_type = puppet cost_multiplier = 2 } }\n',
}


# finding gamefiles2-19
def test_two_definitions_with_one_key_in_different_folders_are_both_found(tmp_path):
    svc = service_of(tmp_path, PEACE)
    by_key = call(svc, 'hoi4_lookup_game_data', query='belonged_to_someone_else', kind='game_definition')
    assert sorted(row['folder'] for row in by_key['items']) == ['peace_conference/categories', 'peace_conference/cost_modifiers']
    assert 'cost_multiplier = 0.5' in ' | '.join(row['definition'] for row in by_key['items'])
    listing = call(svc, 'hoi4_lookup_game_data', query='*', category='peace_conference/cost_modifiers')
    assert sorted(row['key'] for row in listing['items']) == ['another', 'belonged_to_someone_else']
    by_text = call(svc, 'hoi4_lookup_game_data', query='cost_multiplier = 0.5', match='text')
    assert [(row['key'], row['folder']) for row in by_text['items']] == [('belonged_to_someone_else', 'peace_conference/cost_modifiers')]


ON_ACTIONS = 'common/on_actions/'
FIRST = 'on_actions = {\n on_startup = { effect = { set_global_flag = a } }\n on_first = { effect = { set_global_flag = c } }\n}\n'
SECOND = 'on_actions = {\n on_startup = { effect = { set_global_flag = b } }\n on_other = { effect = { set_global_flag = d } }\n}\n'


# finding gamefiles1-13
def test_an_on_action_merged_from_several_files_is_screened_and_names_every_file(tmp_path):
    gd = game_data_of(tmp_path / 'sound', {ON_ACTIONS + '00_on_actions.txt': FIRST, ON_ACTIONS + '01_on_actions.txt': SECOND})
    row = gd.lookup('game_definition', 'on_startup')['items'][0]
    assert 'set_global_flag = a' in row['definition'] and 'set_global_flag = b' in row['definition']
    assert '00_on_actions.txt' in row['file'] and '01_on_actions.txt' in row['file']
    # A typo in the later file: that part is left out and reported, the first part and the neighbours stay.
    files = {ON_ACTIONS + '00_on_actions.txt': FIRST, ON_ACTIONS + '01_on_actions.txt': SECOND.replace('set_global_flag = b', 'set_global_flag = = b')}
    gd = game_data_of(tmp_path / 'typo', files)
    hit = gd.lookup('any', 'on_startup')
    assert hit['total'] == 1 and 'set_global_flag = a' in hit['items'][0]['definition']
    assert gd.lookup('any', 'on_other')['total'] == 1
    assert [(r['file'], r.get('key')) for r in gd.skipped] == [('common/on_actions/01_on_actions.txt', 'on_startup')]
    data = call(service_of(tmp_path / 'service', files), 'hoi4_lookup_game_data', query='on_startup')
    assert data['total'] == 1 and not blames_the_save(data)


CONSTANTS = {
    'common/decisions/categories/cats.txt': 'SPR_cat = { }\n',
    # The same price twice: once through a constant of the file, once written out.
    'common/decisions/d.txt': '@pp = 75\nSPR_cat = {\n SPR_priced_dec = { cost = @pp days_remove = 30 }\n SPR_plain_dec = { cost = 75 days_remove = 30 }\n}\n',
    'common/technologies/t.txt':
        '@COST_BASIC = 1.5\ntechnologies = {\n'
        ' basic_tank = { research_cost = @COST_BASIC start_year = 1936 folder = { name = armor_folder position = { x = 0 y = 0 } } }\n'
        ' plain_tank = { research_cost = 1.5 start_year = 1936 folder = { name = armor_folder position = { x = 2 y = 0 } } }\n}\n',
    # A constant that no line of its file defines stays as written.
    'common/ideas/i.txt': 'ideas = { country = { odd_spirit = { cost = @not_defined_here } } }\n',
}


# finding gamefiles2-21
def test_a_constant_of_the_file_is_replaced_by_its_value(tmp_path):
    svc = service_of(tmp_path, CONSTANTS, power=10)
    priced = call(svc, 'hoi4_lookup_game_data', query='SPR_priced_dec')['items'][0]
    assert 'cost = 75' in priced['definition'] and '@pp' not in json.dumps(priced)
    # The value is what a text search finds now: both decisions, the constant one included.
    by_value = call(svc, 'hoi4_lookup_game_data', query='cost = 75', match='text')
    assert sorted(row['key'] for row in by_value['items']) == ['SPR_plain_dec', 'SPR_priced_dec']
    tank = call(svc, 'hoi4_lookup_game_data', query='basic_tank', kind='technology')['items'][0]
    assert tank['research_cost'] == 1.5
    rows = {x['key']: x for c in call(svc, 'hoi4_get_available_actions')['decisions']['categories'] for x in c['decisions']}
    assert rows['SPR_priced_dec']['ready'] == rows['SPR_plain_dec']['ready'] == 'no'   # 10 political power, both cost 75
    odd = call(svc, 'hoi4_lookup_game_data', query='odd_spirit')['items'][0]
    assert '@not_defined_here' in odd['definition']
