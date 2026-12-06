"""Synthetic game folder and save for the skill regression tests. No real game data.

One country (SPR) with enough rows to make the row-limited lists cut: 30 decisions, 16 foreign
opinions, 14 generals, 15 sea regions, and optional edits for a peace conference and 25 armies.
"""
import struct

from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service


def bmp(path, rows):
    width = len(rows[0]); pad = (-width * 3) % 4
    body = b''.join(b''.join(bytes((b, g, r)) for r, g, b in row) + b'\0' * pad for row in reversed(rows))
    path.write_bytes(b'BM' + struct.pack('<IHHI', 54 + len(body), 0, 0, 54) + struct.pack('<IiiHHIIiiII', 40, width, len(rows), 1, 24, 0, len(body), 2835, 2835, 0, 0) + body)

def game(g):
    for sub in ('localisation/english', 'common/decisions/categories', 'common/national_focus', 'common/buildings', 'common/state_category',
                'common/technologies', 'common/defines', 'common/ideas', 'map', 'history/states', 'common/resources', 'common/occupation_laws',
                'common/resistance_compliance_modifiers', 'common/scripted_triggers'):
        (g / sub).mkdir(parents=True, exist_ok=True)
    loc = ['l_english:', ' STATE_1: "Castile"', ' STATE_2: "Lisbon"', ' STATE_3: "Bissau"', ' STATE_4: "Dakar"', ' STATE_5: "Andalusia"',
           ' SPR: "Spain"', ' POR: "Portugal"', ' ENG: "United Kingdom"', ' FRA: "France"',
           ' infrastructure: "Infrastructure"', ' supply_node: "Supply Hub"', ' industrial_complex: "Civilian Factory"', ' arms_factory: "Military Factory"',
           ' SPR_cat: "Spanish decisions"', ' SPR_core_cat: "Integration"', ' SPR_integrate_state: "Integrate [From.GetName]"']
    for i in range(1, 31):
        loc.append(f' SPR_dec_{i:02d}: "Decision number {i}"')
    for i in range(10, 26):
        loc.append(f' C{i}: "Country {i}"')
    for i in range(60, 75):
        loc.append(f' STRATEGICREGION_{i}: "Sea Region {i}"')
    (g / 'localisation/english/state_names_x_l_english.yml').write_text('\n'.join(loc) + '\n', encoding='utf-8-sig')
    (g / 'common/decisions/categories/cats.txt').write_text('SPR_cat = { allowed = { original_tag = SPR } }\nSPR_core_cat = { allowed = { original_tag = SPR } }\n', encoding='utf-8')
    decs = ['SPR_cat = {']
    for i in range(1, 31):
        decs.append(f' SPR_dec_{i:02d} = {{ cost = 5 available = {{ has_political_power > 1 }} complete_effect = {{ add_stability = 0.01 }} }}')
    decs.append('}')
    # A coring decision the way the game writes dynamic targets: state_target = yes, no targets list.
    decs.append('SPR_core_cat = {\n SPR_integrate_state = { state_target = yes target_trigger = { FROM = { is_owned_by = ROOT NOT = { is_core_of = ROOT } } } available = { FROM = { compliance > 30 } } cost = 50 days_remove = 60 remove_effect = { FROM = { add_core_of = ROOT } } }\n}')
    (g / 'common/decisions/SPR.txt').write_text('\n'.join(decs) + '\n', encoding='utf-8')
    (g / 'common/national_focus/spain.txt').write_text('focus_tree = { id = spanish_focus focus = { id = SPA_a cost = 10 x = 1 y = 1 } focus = { id = SPA_b cost = 5 x = 2 y = 1 } }\n', encoding='utf-8')
    (g / 'common/buildings/00_buildings.txt').write_text('buildings = { infrastructure = { allied_build = yes base_cost = 6000 level_cap = { state_max = 5 } } industrial_complex = { base_cost = 10800 level_cap = { shares_slots = yes } } arms_factory = { base_cost = 7200 level_cap = { shares_slots = yes } } dockyard = { base_cost = 6400 level_cap = { shares_slots = yes } } supply_node = { allied_build = yes base_cost = 20000 level_cap = { province_max = 1 } } naval_base = { allied_build = yes level_cap = { province_max = 10 } } rail_way = { base_cost = 170 level_cap = { province_max = 5 } } }\n', encoding='utf-8')
    (g / 'common/state_category/c.txt').write_text('state_categories = { town = { local_building_slots = 4 } city = { local_building_slots = 8 } }\n', encoding='utf-8')
    (g / 'common/technologies/t.txt').write_text('technologies = { tech_a = { start_year = 1936 path = { leads_to_tech = tech_c } } tech_b = { start_year = 1936 path = { leads_to_tech = tech_c } } tech_c = { start_year = 1945 research_cost = 2 } }\n', encoding='utf-8')
    (g / 'common/defines/00_defines.lua').write_text('NDefines = {\n\nNProduction = {\n\tINFRA_MAX_CONSTRUCTION_COST_EFFECT = 1,\t-- max effect\n},\n\nNFocus = {\n\tFOCUS_POINT_DAYS = 7,\n\tMAX_SAVED_FOCUS_PROGRESS = 10,\n},\n}\n', encoding='utf-8')
    (g / 'common/ideas/laws.txt').write_text('ideas = { economy = { law = yes war_economy = { cost = 150 modifier = { consumer_goods_expected_value = 0.2 } } civilian_economy = { cost = 150 modifier = { consumer_goods_expected_value = 0.35 } } } trade_laws = { law = yes limited_exports = { cost = 150 modifier = { min_export = 0.25 } } } }\n', encoding='utf-8')
    (g / 'common/scripted_triggers/t.txt').write_text('SPR_has_quorum = { check_variable = { senators_support > 57 } }\n', encoding='utf-8')
    (g / 'common/resources/00_resources.txt').write_text('resources = { steel = { icon_frame = 1 cic = 0.125 convoys = 0.1 } }\n', encoding='utf-8')
    # Map: one strip of land provinces. SPR: state 1 (100), state 5 (104); POR: state 2 (101), 3 (102); ENG: state 4 (103)
    provinces = [(100, 'land'), (101, 'land'), (102, 'land'), (103, 'land'), (104, 'land')]
    colour = lambda i: (i % 250 + 1, (i * 7) % 250 + 1, (i * 13) % 250 + 1)
    (g / 'map/definition.csv').write_text('0;0;0;0;land;false;unknown;0\n' + ''.join(f'{i};{colour(i)[0]};{colour(i)[1]};{colour(i)[2]};{kind};false;plains;1\n' for i, kind in provinces), encoding='utf-8')
    row = [colour(i) for i, _ in provinces for _ in range(2)]
    bmp(g / 'map/provinces.bmp', [row, row, row])
    (g / 'map/adjacencies.csv').write_text('From;To;Type;Through;start_x;start_y;stop_x;stop_y;adjacency_rule_name;Comment\n', encoding='utf-8')
    for sid, provs in {1: [100], 2: [101], 3: [102], 4: [103], 5: [104]}.items():
        (g / f'history/states/{sid}-x.txt').write_text('state={\n id=' + str(sid) + '\n provinces={ ' + ' '.join(map(str, provs)) + ' }\n}\n', encoding='utf-8')

def save(path):
    others = [f'C{i}' for i in range(10, 26)]   # 16 further countries
    rel = ' '.join(f'{t}={{ cached_sum={i * 3 - 20} }}' for i, t in enumerate(others))
    theirs = lambda i: f'diplomacy={{ active_relations={{ SPR={{ cached_sum={10 + i} }} }} }}'
    generals = []
    for i in range(1, 15):   # 14 generals, 2 field marshals
        generals.append(f'  character={{ id={{ id={1000 + i} type=59 }} token="SPR_general_{i:02d}" name="General {i:02d}" country="SPR" corps_commander={{ id={{ id={2000 + i} type=68 }} skill={i % 5 + 1} attack_skill=1 defense_skill=1 planning_skill=1 logistics_skill=1 }} }}')
    regions = ' '.join(f'{r}={{ dominance={{ countries={{ ENG SPR }} values={{ {{ "ENG" {{ current={300 + r} target=900 individual_ratio=0.6 }} }} {{ "SPR" {{ current=100 target=100 individual_ratio=0.4 }} }} }} }} }}' for r in range(60, 75))
    text = f'''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic-campaign"
states={{
 1={{ owner="SPR" state_category=town buildings={{ industrial_complex={{ level=3 }} arms_factory={{ level=2 }} infrastructure={{ level=3 }} }} manpower_pool={{ available=1200 locked=200 total=1400 }} }}
 5={{ owner="SPR" state_category=city resistance={{ resistance=5 compliance=45 }} buildings={{ industrial_complex={{ level=4 }} infrastructure={{ level=2 }} }} manpower_pool={{ available=900 locked=0 total=900 }} }}
 2={{ owner="POR" controller="SPR" state_category=town manpower_pool={{ total=2500 locked=1000 available=1500 }} }}
 3={{ owner="POR" state_category=town manpower_pool={{ total=100 locked=0 available=100 }} }}
 4={{ owner="ENG" state_category=town manpower_pool={{ total=100 locked=0 available=100 }} }}
}}
provinces={{ 101={{ controller="SPR" }} }}
equipments={{
 infantry_equipment_1={{ id={{ id=51 type=70 }} name="Infantry equipment" creator="SPR" }}
}}
division_templates={{
 division_template={{ id={{ id=10 type=52 }} name="Infantry" regiments={{ infantry={{ x=0 y=0 }} }} }}
}}
character_manager={{
 database={{
{chr(10).join(generals)}
 }}
}}
countries={{
 SPR={{
  capital=1 stability=0.55 war_support=0.6 command_power=25 research_slot=2 focus_tree="spanish_focus"
  cores={{ 1 }}
  variables={{ senators_support=60 }}
  buildings={{ industrial_complex={{ level=2 }} }}
  politics={{ political_power=180 ruling_party=fascism ideas={{ war_economy limited_exports }} }}
  focus={{ progress=3 completed="SPA_x" }}
  technology={{ technologies={{ tech_a={{level=1}} }} slots={{ }} }}
  experience_status={{ army_experience=40 }}
  diplomacy={{
   timed_wargoal={{ target="FRA" type=annex_everything days=35 }}
   active_relations={{
    POR={{ puppet={{first="SPR" second="POR" autonomy_state="autonomy_puppet" freedom_level=0}} cached_sum=50 }}
    ENG={{ war_relation={{ first="SPR" second="ENG" first_casualties=10 second_casualties=20 start_date="1940.1.1.1" }} cached_sum=-100 }}
    {rel}
   }}
  }}
  units={{
   division={{id={{id=1 type=51}} division_template_id={{id=10 type=52}} location=100 strength=85 organisation=40}}
  }}
  resources={{ produced={{ steel=100 }} to_export={{ steel=25 }} exported={{ steel=24 }} imported={{ }} to_use={{ {{ steel=75 }} {{ steel=-5 }} {{ steel=-80 }} }}
   origin={{ country="SPR" state=1 efficiency=1 resources={{ steel=60 }} }}
   export={{ receiver="C10" resource=steel delivered=16 required_cic=2 efficiency=1 start_date="1940.2.1.1" }}
   export={{ receiver="C11" resource=steel delivered=8 required_cic=1 efficiency=1 start_date="1940.3.1.1" }}
  }}
  production={{
   military_lines={{active_factories=2 requested_factories=2 speed=4 cost=2 equipment_variant_index={{id=51 type=70}} }}
   equipments={{equipment={{id={{id=51 type=70}} amount=120}}}}
  }}
 }}
 POR={{ capital=2 stability=0.5 politics={{political_power=0 ruling_party=fascism}} units={{}} diplomacy={{ active_relations={{ SPR={{ cached_sum=77 }} }} }} }}
 ENG={{ capital=4 politics={{ ruling_party=democratic }} units={{}} diplomacy={{ active_relations={{ SPR={{ cached_sum=-90 }} }} }} }}
 FRA={{ politics={{ ruling_party=democratic }} units={{}} }}
{chr(10).join(f' {t}={{ politics={{ ruling_party=neutrality }} units={{}} {theirs(i)} }}' for i, t in enumerate(others))}
}}
faction={{name="Synthetic Axis" members={{"SPR" "POR"}}}}
region={{ {regions} }}
threat={{threat=0.4}}
'''
    path.write_text(text, encoding='utf-8')
    return text


def build(root, edit_save=None):
    (root / 'data' / 'save games').mkdir(parents=True)
    game(root / 'game')
    path = root / 'data' / 'save games' / 'current.hoi4'
    text = save(path)
    if edit_save:
        path.write_text(edit_save(text), encoding='utf-8')
    return Presenter(Service(Config(root / 'data', (root / 'data' / 'save games',), stale_seconds=600, game_dir=root / 'game')),
                     budget=36000, structured=False, tools='all')


def peace(text):
    extra = ''.join(f' {i}={{ owner="ENG" state_category=town buildings={{ industrial_complex={{ level={i % 5} }} }} manpower_pool={{ total={i * 10000} locked=0 available=0 }} }}\n' for i in range(10, 24))
    text = text.replace(' 4={ owner="ENG"', extra + ' 4={ owner="ENG"')
    return text.replace('threat={threat=0.4}', 'threat={threat=0.4}\npeace_conference={ active_peace={ winners={ SPR={ score=1000 score_distribution={ 200 200 200 200 200 } } } losers={ ENG={ } } history={ } } }')


def army(text):
    divs = ''.join(f'   division={{id={{id={100 + i} type=51}} division_template_id={{id=10 type=52}} location=100 strength=85 organisation=40 max_supply=100 army_current_supply_ratio={30 + i} out_of_supply_days=0 }}\n' for i in range(25))
    text = text.replace('   division={id={id=1 type=51}', divs + '   division={id={id=1 type=51}')
    armies = ''.join(f' orders_group={{ id={{id={500 + i} type=53}} name="Army {i + 1}" our_power=100 enemy_power=50 execution_type=2 leader={{ id={2001 + i} type=68 }} order_instance={{ type=2 unique="Region {i}" postfix="o_strat_offensive_default" root_front={{ id=7 type=66 }} }} member={{ unit={{ id={100 + i} type=51 }} }} }}' for i in range(25))
    theatres = f'  theatres={{ theatre={{ id={{id=15 type=67}} {armies} front={{ id={{id=7 type=66}} provinces={{ 103 }} enemies={{ "ENG" }} }} theater_group={{ name="Spanish Theater 1" }} }} }}\n'
    return text.replace('  resources={ produced', theatres + '  resources={ produced')
