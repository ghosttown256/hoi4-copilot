"""The readers that parse a game folder themselves (battalion widths, traits, idea categories,
equipment, industrial organisations, design stats): they skip what the index skips, and what
they shorten or leave out is marked."""
import json

import pytest

from _builders_gamefiles1 import call, game_data_of, service_of

UNITS = {'common/units/infantry.txt': 'sub_units = {\n infantry = { combat_width = 2 }\n cavalry = { combat_width = = 2 }\n}\n'}


# finding gamefiles1-03
def test_readers_outside_the_index_leave_out_a_definition_with_a_typo(tmp_path):
    gd = game_data_of(tmp_path, {
        **UNITS,
        'common/country_leader/00_traits.txt': 'leader_traits = {\n good = { political_power_factor = 0.1 }\n bad = { stability_factor = = 0.1 }\n}\n',
        'common/idea_tags/00_idea.txt': 'idea_categories = {\n economy = { slot = economy cost = 150 }\n trade = { slot = trade_laws cost = = 150 }\n}\n',
    })
    assert gd.unit_widths() == {'infantry': 2}
    assert gd.idea_slot_costs().get('economy') == 150
    traits = gd.leader_traits()
    assert 'good' in traits and 'bad' not in traits
    for block in traits.values():
        block.entries()
    assert {'cavalry', 'bad', 'trade'} <= {row.get('key') for row in gd.skipped}, gd.skipped
    country = 'units={ division={ id={ id=1 type=51 } division_template_id={ id=10 type=52 } location=100 strength=85 organisation=40 } }'
    top = 'division_templates={\n division_template={ id={ id=10 type=52 } name="Infantry" regiments={ infantry={ x=0 y=0 } infantry={ x=0 y=1 } } }\n}\n'
    call(service_of(tmp_path / 'service', UNITS, country=country, top=top), 'hoi4_get_campaign_briefing')


# A save with a division, a fleet, production lines and an industrial organisation, so that each tool below reads its folder.
RICH_SAVE = '''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic-campaign"
states={
 1={ owner="SPR" manpower_pool={ available=1200 locked=200 total=1400 } }
 2={ owner="POR" controller="SPR" manpower_pool={ total=2500 locked=1000 available=1500 } }
}
equipments={
 infantry_equipment_1={ id={ id=51 type=70 } name="Infantry equipment" creator="SPR" }
 ship_hull_light_1={ id={ id=70 type=70 } name="Destroyer class" creator="SPR" modules={ engine=engine_1 } }
}
division_templates={
 division_template={ id={ id=10 type=52 } name="Infantry" regiments={ infantry={ x=0 y=0 } infantry={x=0 y=1} } support={ engineer={x=0 y=0} } }
}
countries={
 SPR={
  stability=0.35 war_support=0.6 command_power=25 research_slot=2
  politics={ political_power=180 ruling_party=fascism ideas={ war_economy limited_exports } }
  diplomacy={ active_relations={ ENG={war_relation={ first="SPR" second="ENG" first_casualties=10 second_casualties=20 }} } }
  units={
   division={id={id=1 type=51} division_template_id={id=10 type=52} location=100 strength=85 organisation=40}
   fleet={ name="Fleet" task_force={ name="Task" ship={ id={id=51 type=51} definition=destroyer equipment={equipment={id={id=70 type=70} amount=1}} } } }
  }
  production={
   military_lines={active_factories=3 requested_factories=5 speed=4 cost=2 equipment_variant_index={id=51 type=70} factory_efficiencies={10 20 30} }
   naval_lines={active_factories=2 requested_factories=2 equipment_variant_index={id=70 type=70}}
   equipments={equipment={id={id=51 type=70} amount=120}}
   industrial_organisations={example_mio={id={id=2 type=79} size=3 funds=50 trait="test_trait"}}
  }
 }
 POR={stability=0.5 politics={political_power=0} units={} }
 ENG={stability=0.5 politics={political_power=0} units={} }
}
'''
BASE = {
    'common/decisions/categories/cats.txt': 'SPR_cat = { }\n',
    'common/decisions/d.txt': 'SPR_cat = {\n SPR_fine = { cost = 40 }\n}\n',
    'common/ideas/base.txt': 'ideas = { economy = { war_economy = { cost = 150 modifier = { stability_factor = -0.05 } } civilian_economy = { cost = 150 modifier = { x = 1 } } }'
                             ' trade_laws = { limited_exports = { modifier = { y = 1 } } } }\n',
}
# folder: (files with the typo `= =`, the tool that reads the folder, its arguments)
LAZY_FOLDERS = {
    'units': ({'common/units/infantry.txt': 'sub_units = { infantry = { combat_width = 2 priority = = 600 } cavalry = { combat_width = 2 } }\n'},
              'hoi4_get_division_templates', {}),
    'static_modifiers': ({'common/modifiers/00_static.txt': 'war_support_good_modifier = { mobilization_speed = 0.3 typo = = 1 }\nwar_support_during_war = { stability_factor = -0.3 }\n'},
                         'hoi4_get_country_details', {'fields': ['all']}),
    'idea_tags': ({'common/idea_tags/00_idea.txt': 'idea_categories = { economy = { cost = 150 slot = economy typo = = 1 } trade_laws = { cost = 150 slot = trade_laws } }\n'},
                  'hoi4_get_available_actions', {}),
    'organisations': ({'common/military_industrial_organization/organizations/00_generic.txt':
                       'example_mio = { initial_trait = { name = x typo = = 1 } trait = { token = test_trait name = y } }\nother_mio = { include = example_mio }\n'},
                      'hoi4_get_production', {}),
    'equipment': ({'common/units/equipment/ship.txt': 'equipments = { ship_hull_light = { is_archetype = yes build_cost_ic = 500 typo = = 1 }'
                                                     ' ship_hull_light_1 = { archetype = ship_hull_light parent = ship_hull_light } }\n',
                   'common/units/equipment/modules/00_mod.txt': 'equipment_modules = { engine_1 = { add_stats = { naval_speed = 1 } } }\n'},
                  'hoi4_get_navy', {}),
    'on_actions': ({'common/on_actions/00_on_actions.txt': 'on_actions = { on_startup = { effect = { set_global_flag = a } } on_daily = { effect = { x = y } } }\n',
                    'common/on_actions/01_on_actions.txt': 'on_actions = { on_startup = { effect = { typo = = 1 } } on_weekly = { effect = { x = y } } }\n'},
                   'hoi4_lookup_game_data', {'query': 'on_startup'}),
}


# finding regress2-02
@pytest.mark.parametrize('folder', list(LAZY_FOLDERS))
def test_a_tool_answers_when_the_folder_it_reads_holds_a_definition_with_a_typo(tmp_path, folder):
    files, tool, args = LAZY_FOLDERS[folder]
    # With the typo removed the same call works, so a failure of the second call is the typo's alone.
    clean = {rel: body.replace('= =', '=') for rel, body in files.items()}
    call(service_of(tmp_path / 'clean', {**BASE, **clean}, save=RICH_SAVE), tool, **args)
    call(service_of(tmp_path / 'typo', {**BASE, **files}, save=RICH_SAVE), tool, **args)


INHERITING_ORGS = {'common/military_industrial_organization/organizations/00_generic.txt': (
    'generic_org = {\n'
    ' initial_trait = { name = gen_init organization_modifier = { military_industrial_organization_design_team_assign_cost = -0.1 } }\n'
    ' trait = { token = gen_t1 name = gen_t1 organization_modifier = { military_industrial_organization_research_bonus = 0.05 } }\n'
    ' trait = { token = gen_t2 name = gen_t2 equipment_bonus = { same_as_mio = { soft_attack = 0.1 } } organization_modifier = { military_industrial_organization_research_bonus = 0.07 } }\n'
    ' trait = { token = gen_t3 name = gen_t3 }\n'
    '}\n'
    'child_org = {\n include = generic_org\n remove_trait = { gen_t2 }\n trait = { token = own_t name = own_t }\n}\n'
    'override_org = {\n include = generic_org\n override_trait = { token = gen_t2 delete_included_values = { organization_modifier } }\n trait = { token = own_u name = own_u }\n}\n'
    'fresh_start_org = {\n include = generic_org\n delete_included_values = { initial_trait }\n trait = { token = own_v name = own_v }\n}\n')}


# finding gamefiles1-14
def test_the_trait_list_of_an_organisation_follows_what_it_removes_from_the_one_it_includes(tmp_path):
    gd = game_data_of(tmp_path, INHERITING_ORGS)
    child = gd.mio_traits('child_org')
    assert {'gen_init', 'gen_t1', 'gen_t3', 'own_t'} <= set(child) and 'gen_t2' not in child
    assert 'gen_t2' not in gd.mio_org_modifiers('child_org')['traits']       # the sibling reader agrees
    row = gd.lookup('game_definition', 'child_org')['items'][0]
    assert 'gen_t2' not in [trait['key'] for trait in row['traits']]
    bonus = gd.mio_traits('override_org')['gen_t2']['bonus'] or ''
    assert 'soft_attack' in bonus and 'organization_modifier' not in bonus  # the inherited equipment bonus stays
    fresh = gd.mio_traits('fresh_start_org')
    assert 'gen_init' not in fresh and {'gen_t1', 'gen_t2', 'gen_t3', 'own_v'} <= set(fresh)
    assert 'gen_t2' in gd.mio_traits('generic_org')


LONG_BONUS = ('generic_org = {\n'
              ' trait = { token = gen_t1 name = gen_t1'
              ' equipment_bonus = { same_as_mio = { soft_attack = 0.05 hard_attack = 0.05 defense = 0.05 breakthrough = 0.05 armor_value = 0.05 ap_attack = 0.05 reliability = 0.05 maximum_speed = 0.05 } }'
              ' production_bonus = { same_as_mio = { production_capacity_factor = 0.05 production_efficiency_gain_factor = 0.05 production_cost_factor = -0.05 } }'
              ' organization_modifier = { military_industrial_organization_design_team_assign_cost = -0.25 military_industrial_organization_research_bonus = 0.05 } }\n'
              ' trait = { token = gen_t2 name = gen_t2 equipment_bonus = { same_as_mio = { soft_attack = 0.1 } } }\n'
              '}\n'
              'child_org = {\n include = generic_org\n trait = { token = own_t name = own_t }\n}\n')


# finding gamefiles1-15
def test_a_shortened_trait_bonus_is_marked_as_cut(tmp_path):
    gd = game_data_of(tmp_path, {'common/military_industrial_organization/organizations/00_generic.txt': LONG_BONUS})
    traits = gd.mio_traits('child_org')
    assert traits['gen_t2']['bonus'] == 'equipment_bonus = { same_as_mio = { soft_attack = 0.1 } }' and 'bonus_truncated' not in traits['gen_t2']
    assert 'military_industrial_organization_research_bonus' not in traits['gen_t1']['bonus']   # too long to show whole
    assert traits['gen_t1']['bonus_truncated'] is True
    row = gd.lookup('game_definition', 'child_org')['items'][0]
    assert next(trait for trait in row['traits'] if trait['key'] == 'gen_t1')['bonus_truncated'] is True


def _find(node, key):
    if isinstance(node, dict):
        if key in node:
            yield node[key]
        for value in node.values():
            yield from _find(value, key)
    elif isinstance(node, list):
        for value in node:
            yield from _find(value, key)


# finding regress2-13
def test_a_shortened_bonus_of_a_bought_trait_is_marked_in_the_production_answer(tmp_path):
    bonus = ' '.join('category_number_%02d = { soft_attack = 0.%02d }' % (i, i) for i in range(1, 30))
    files = {'common/military_industrial_organization/organizations/o.txt': 'big_mio = { trait = { token = t1 name = t1 equipment_bonus = { ' + bonus + ' } } }\n'}
    svc = service_of(tmp_path, files, country='production={ industrial_organisations={ big_mio={ id={ id=2 type=79 } size=3 funds=50 unlocked={ trait=t1 } } } }')
    looked_up = call(svc, 'hoi4_lookup_game_data', query='big_mio')['items'][0]['traits'][0]
    assert 'category_number_29' not in looked_up['bonus'] and looked_up['bonus_truncated'] is True
    unlocked = [trait for traits in _find(call(svc, 'hoi4_get_production', limit=50), 'traits_unlocked') for trait in traits]
    assert unlocked and unlocked[0]['key'] == 't1'
    assert 'category_number_29' not in unlocked[0]['bonus'] and unlocked[0]['bonus_truncated'] is True


# finding gamefiles1-16
def test_a_technology_lists_every_equipment_type_it_enables(tmp_path):
    count = 15
    gd = game_data_of(tmp_path, {
        'common/units/equipment/eq.txt': 'equipments = {\n' + ''.join(f' eq_{i} = {{ build_cost_ic = {i} }}\n' for i in range(1, count + 1)) + '}\n',
        'common/technologies/t.txt': 'technologies = {\n big_tech = { enable_equipments = { ' + ' '.join(f'eq_{i}' for i in range(1, count + 1))
                                     + ' } research_cost = 1 start_year = 1936 folder = { name = x } }\n}\n'})
    row = gd.lookup('technology', 'big_tech')['items'][0]
    listed = [entry['key'] for entry in row['enables_equipment']]
    # Every one of them, or a key that says how many there are.
    assert listed == [f'eq_{i}' for i in range(1, count + 1)] or row.get('enables_equipment_total') == count, sorted(row)


DESIGNS = {
    'common/units/equipment/tank.txt': 'equipments = {\n light_tank_chassis = { is_archetype = yes build_cost_ic = 2 armor_value = 5 hardness = 0.8 }\n'
                                       ' light_tank_chassis_2 = { archetype = light_tank_chassis build_cost_ic = 4 armor_value = 20 }\n}\n',
    'common/units/equipment/modules/m.txt': 'equipment_modules = {\n gun_a = { add_stats = { soft_attack = 10 build_cost_ic = 1 } }\n'
                                            ' engine_a = { add_stats = { maximum_speed = 8 } multiply_stats = { armor_value = 0.1 } }\n}\n',
}
SAVED_DESIGNS = ('equipments={\n'
                 ' light_tank_chassis_2={ id={ id=7 type=70 } creator="SPR" name="Known" modules={ main_armament_slot=gun_a engine_type_slot=engine_a } }\n'
                 ' light_tank_chassis_2={ id={ id=8 type=70 } creator="SPR" name="Unknown" modules={ main_armament_slot=dlc_gun_x engine_type_slot=engine_a } }\n'
                 '}\n')


# finding gamefiles2-23
def test_design_stats_name_a_module_the_game_files_do_not_define(tmp_path):
    gd = game_data_of(tmp_path, DESIGNS)
    full = gd.equipment_design_stats('light_tank_chassis_2', {'main_armament_slot': 'gun_a', 'engine_type_slot': 'engine_a'})
    assert full['stats']['soft_attack'] == 10.0 and full['stats']['build_cost_ic'] == 5.0
    assert 'stats_partial' not in full and 'modules_not_found' not in full
    part = gd.equipment_design_stats('light_tank_chassis_2', {'main_armament_slot': 'dlc_gun_x', 'engine_type_slot': 'engine_a'})
    assert part['stats_partial'] is True and part['modules_not_found'] == ['dlc_gun_x'] and part['stats_note']
    assert 'soft_attack' not in part['stats'] and part['stats']['build_cost_ic'] == 4.0   # the sums hold only what was found
    designs = call(service_of(tmp_path / 'service', DESIGNS, top=SAVED_DESIGNS), 'hoi4_get_production')['sections']['production']['equipment_designs']['items']
    rows = {row['name']: row for row in designs}
    assert 'stats_partial' not in rows['Known'] and rows['Known']['stats']['build_cost_ic'] == 5.0
    assert rows['Unknown']['stats_partial'] is True and rows['Unknown']['modules_not_found'] == ['dlc_gun_x']
    json.dumps(designs, allow_nan=False)
