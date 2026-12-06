"""Production lines, design statistics, the field notes sent with them, state manpower and template width."""
from hoi4_copilot import gamefiles
from hoi4_copilot.intelligence import PRODUCTION_FIELD_NOTES, average_efficiency

from _builders_intel1 import call, make_service, minimal_save, section


# finding intel1-12
def test_line_without_a_working_factory_has_no_average_efficiency(tmp_path):
    assert average_efficiency([10, 20, 30], 2) == 15.0        # the first two slots are the working factories
    assert average_efficiency([10, 20, 30], 3) == 20.0
    assert average_efficiency([10, 20, 30]) == 20.0           # count not known: every slot
    assert average_efficiency([10, 20, 30], 0) is None        # no working factory: nothing to average
    save = minimal_save(head='equipments={\n infantry_equipment_1={ id={ id=51 type=70 } name="Infantry equipment" creator="SPR" }\n}',
                        country='stability=0.5 politics={ political_power=100 ruling_party=fascism ideas={ } } production={ military_lines={ '
                                'active_factories=0 requested_factories=5 speed=4 cost=2 equipment_variant_index={ id=51 type=70 } factory_efficiencies={ 10 20 30 } } }')
    line = call(make_service(tmp_path, save), 'hoi4_get_production')['sections']['production']['military_lines']['items'][0]
    assert line['active_factories'] == 0 and 'avg_efficiency_pct' not in line


# finding intel1-13
def test_speed_cost_ratio_note_does_not_promise_units_per_day():
    note = PRODUCTION_FIELD_NOTES['speed_cost_ratio']
    assert 'speed_raw / cost_raw' in note and 'not a verified' in note and not note.startswith('units per day')


# Synthetic rule files the factory code reads: the non-core share and its compliance threshold.
FACTORY_RULES = {
    'localisation/english/x_l_english.yml': 'l_english:\n',
    'common/modifiers/m.txt': 'non_core_controller = { local_factories = -0.75 }\ncompliance_effect = { local_factories = 0.65 }\n',
    'common/resistance_compliance_modifiers/c.txt': 'compliance_40 = { type = compliance threshold = 40 state_modifier = { local_factories = 0.1 } }\n',
    'common/ideas/e.txt': 'ideas = { economy = { war_economy = { modifier = { consumer_goods_expected_value = 0.2 } } } trade_laws = { limited_exports = { modifier = { } } } }\n',
    'common/buildings/b.txt': 'buildings = { arms_factory = { level_cap = { shares_slots = yes } } industrial_complex = { level_cap = { shares_slots = yes } } '
                              'dockyard = { level_cap = { shares_slots = yes } } infrastructure = { } }\n',
}


# finding intel3-09
def test_construction_panel_note_describes_the_tooltip_lines_the_answer_holds(tmp_path):
    # 6 civilian factories in a core state, 3 in an owned non-core state at compliance 70 (2 counted), 3 offsite.
    save = ('HOI4txt\nplayer="SPR"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="x"\nstates={\n'
            ' 1={ owner="SPR" buildings={ industrial_complex={ level=6 } } }\n'
            ' 3={ owner="SPR" resistance={ compliance=70 } buildings={ industrial_complex={ level=3 } } }\n}\ncountries={\n'
            ' SPR={ stability=0.5 politics={ political_power=100 ruling_party=fascism ideas={ war_economy limited_exports } } production={ } '
            'cores={ 1 } buildings={ industrial_complex={ level=3 } } }\n}\n')
    production = call(make_service(tmp_path, save, FACTORY_RULES), 'hoi4_get_production', include=['factory_summary'])['sections']['production']
    owned = production['factory_summary']['factories_owned']['panel_owned']
    assert (owned['in_core_states'], owned['non_core_counted'], owned['offsite'], owned['civilian']) == (6, 2, 3, 11)
    note = production['field_notes']['construction_panel']
    assert 'Owned = in_core_states + non_core_counted, From occupation = offsite' in note
    assert owned['tooltip_lines'] == {'Owned': owned['in_core_states'] + owned['non_core_counted'], 'From occupation': owned['offsite']}


def _design_save(others=20, each=3):
    module = 'modules={ main_armament_slot=tank_gun_1 engine_type_slot=tank_engine_1 }'
    designs = [' light_tank_chassis_1={ id={ id=%d type=70 } name="Panzer %d" creator="SPR" version=%d %s }' % (101 + n, n + 1, n, module) for n in range(2)]
    tags = ['C%02d' % i for i in range(others)]
    for i, tag in enumerate(tags):
        designs += [' light_tank_chassis_1={ id={ id=%d type=70 } name="%s tank %d" creator="%s" version=%d %s }' % (200 + i * each + n, tag, n + 1, tag, n, module)
                    for n in range(each)]
    return ('HOI4txt\nplayer="SPR"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="c"\nstates={ 1={ owner="SPR" } 2={ owner="C00" } }\n'
            'equipments={\n' + '\n'.join(designs) + '\n}\ncountries={\n SPR={ capital=1 cores={ 1 } politics={ political_power=10 ruling_party=fascism } units={ }\n'
            '  production={ military_lines={ active_factories=3 requested_factories=3 speed=4 cost=2 equipment_variant_index={ id=101 type=70 } } } }\n'
            + '\n'.join(' %s={ capital=2 politics={ political_power=0 ruling_party=neutrality } units={ } }' % t for t in tags) + '\n}\n')


DESIGN_RULES = {
    'localisation/english/x_l_english.yml': 'l_english:\n light_tank_chassis_1: "Light tank"\n',
    'common/units/equipment/tanks.txt': 'equipments = {\n'
        ' light_tank_chassis = { is_archetype = yes type = armor build_cost_ic = 5 maximum_speed = 6 armor_value = 10 reliability = 0.8 resources = { steel = 2 } }\n'
        ' light_tank_chassis_1 = { archetype = light_tank_chassis build_cost_ic = 6 armor_value = 15 }\n}\n',
    'common/units/equipment/modules/tank_modules.txt': 'equipment_modules = {\n'
        ' tank_gun_1 = { category = tank_main_armament add_stats = { soft_attack = 8 hard_attack = 4 build_cost_ic = 1 } }\n'
        ' tank_engine_1 = { category = tank_engine_type add_stats = { maximum_speed = 2 build_cost_ic = 0.5 } multiply_stats = { reliability = 0.05 } }\n}\n',
}


# finding performance-08
def test_design_statistics_are_computed_only_for_the_designs_an_answer_shows(tmp_path, monkeypatch):
    computed = []
    original = gamefiles.GameData.equipment_design_stats

    def counting(self, archetype, modules, bonus=None):
        computed.append(archetype)
        return original(self, archetype, modules, bonus)

    monkeypatch.setattr(gamefiles.GameData, 'equipment_design_stats', counting)
    # 2 designs of the player and 60 of twenty other countries.
    svc = make_service(tmp_path, _design_save(), DESIGN_RULES)
    assert 'stats' not in str(call(svc, 'hoi4_get_navy')) and computed == []          # an answer without statistics computes none
    shown = call(svc, 'hoi4_get_production')['sections']['production']['equipment_designs']['items']
    assert len(shown) == 2 and all(d['creator'] == 'SPR' and d['stats']['soft_attack'] == 8 for d in shown)
    assert len(computed) == 2
    call(svc, 'hoi4_get_production')
    assert len(computed) == 2                                                          # and once per design, not once per call


# finding intel1-11
def test_state_manpower_counts_every_held_state_and_is_incomplete_without_a_pool(tmp_path):
    save = '''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic"
states={
 1={ owner="SPR" manpower_pool={ available=1200 locked=200 total=1400 } }
 2={ owner="POR" controller="SPR" manpower_pool={ total=2500 locked=1000 available=1500 } }
 3={ owner="SPR" }
 4={ owner="SPR" }
 5={ owner="POR" }
}
countries={
 SPR={ stability=0.5 politics={ political_power=100 ruling_party=fascism ideas={ } } }
 POR={ stability=0.5 politics={ political_power=0 } }
}
'''
    svc = make_service(tmp_path, save)
    pools = section(svc, 'logistics')['state_manpower']
    assert pools == {'available': 2700, 'locked': 1200, 'total_population': 3900, 'controlled_states': 4,
                     'states_without_manpower_pool': 2, 'complete': False}
    # A country none of whose states has a pool: its manpower is unknown, not 0.
    logistics = section(svc, 'logistics', tag='POR')
    assert 'manpower_free' not in logistics
    assert logistics['state_manpower'] == {'controlled_states': 1, 'states_without_manpower_pool': 1, 'complete': False}


# finding intel1-21
def test_template_combat_width_is_marked_as_the_base_value(tmp_path):
    save = '''HOI4txt
player="GER"
date="1940.8.1.1"
version="1.19.3-test"
division_templates={
 division_template={ id={ id=7 type=52 } name="Infanterie" regiments={ infantry={ x=0 y=0 } infantry={ x=0 y=1 } infantry={ x=0 y=2 } } support={ } }
}
countries={
 GER={ stability=0.5 politics={ political_power=100 ruling_party=fascism ideas={ } }
  technology={ technologies={ mass_charge={ level=1 research_points=0 } } }
  units={ division={ id={ id=1 type=41 } division_template_id={ id=7 type=52 } name="1. Inf" } }
 }
}
'''
    game = {'localisation/english/x_l_english.yml': 'l_english:\n',
            'common/units/infantry.txt': 'sub_units = { infantry = { combat_width = 2 } }\n',
            # A researched doctrine that narrows infantry: not read, so the sum below is the base width only.
            'common/technologies/land_doctrine.txt': 'technologies = { mass_charge = { infantry = { combat_width = -0.4 } } }\n'}
    templates = call(make_service(tmp_path / 'game files', save, game), 'hoi4_get_division_templates')['sections']['templates']
    assert templates['items'][0]['combat_width'] == 6
    assert 'base widths' in templates['combat_width_note'] and 'not applied' in templates['combat_width_note']
    # Without game files there is no width, and no note about one.
    templates = call(make_service(tmp_path / 'no game files', save), 'hoi4_get_division_templates')['sections']['templates']
    assert 'combat_width' not in templates['items'][0] and 'combat_width_note' not in templates
