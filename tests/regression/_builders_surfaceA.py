"""Synthetic saves and game folders for the presentation-layer regression tests.

Everything is written below the directory a test passes in (its tmp_path); no real save or game is used.
"""
import itertools
import string

from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

HEAD = 'HOI4txt\nplayer="SPR"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="synthetic-campaign"\n'

# Two countries with nothing but the blocks every tool needs.
TINY = HEAD + '''states={ 1={ owner="SPR" } 2={ owner="POR" } }
countries={
 SPR={ stability=0.35 war_support=0.6 politics={ political_power=180 ruling_party=fascism } units={ } }
 POR={ stability=0.5 politics={ political_power=0 ruling_party=democratic } units={ } }
}
'''

# One small country with every section filled, a puppet and one war.
CAMPAIGN = HEAD + r'''dlcs={ "example DLC" }
states={
 1={ owner="SPR" manpower_pool={ available=1200 locked=200 total=1400 } }
 2={ owner="POR" controller="SPR" manpower_pool={ total=2500 locked=1000 available=1500 } }
}
equipments={
 infantry_equipment_1={ id={ id=51 type=70 } name="Infantry equipment" creator="SPR" }
 ship_hull_light_1={ id={ id=70 type=70 } name="Destroyer class" creator="SPR" modules={ engine=engine_1 } }
 small_plane_airframe_1={ id={ id=80 type=70 } name="Test fighter" creator="SPR" }
}
division_templates={
 division_template={ id={ id=10 type=52 } name="Infantry" regiments={ infantry={ x=0 y=0 } infantry={x=0 y=1} infantry={x=0 y=2} } support={ engineer={x=0 y=0} } }
}
countries={
 SPR={
  stability=0.35 war_support=0.6 command_power=25 research_slot=2
  politics={ political_power=180 ruling_party=fascism ideas={ war_economy limited_exports } }
  fuel_status={ fuel=100 max_fuel=1000 }
  convoys={ equipment={ equipment={ id={id=70 type=70} amount=31 } } }
  manpower={ratio=50000}
  focus={ current="test_focus" progress=12 completed="test_completed" }
  technology={ technologies={ tech_a={level=1} tech_b={level=2} } slots={ tech_c={points_factor=1.2} } }
  diplomacy={ active_relations={ POR={ puppet={first="SPR" second="POR" autonomy_state="autonomy_puppet" freedom_level=0} } ENG={war_relation={ first="SPR" second="ENG" first_casualties=10 second_casualties=20 }} } }
  units={
   division={id={id=1 type=51} division_template_id={id=10 type=52} location=100 strength=85 organisation=40}
   division={id={id=2 type=51} location=101}
   fleet={ name="Fleet" task_force={ name="Task" mission={ mission=0 navy_engagement_rule=0 accessible_regions_range=2500 accessible_regions={1 2} accessible_regions_in_fleet={yes no} } ship={ id={id=51 type=51} definition=destroyer equipment={equipment={id={id=70 type=70} amount=1}} } } }
  }
  occupation_status={default_law=civilian_oversight occupation={FRA={states={1 2} compliance=20 resistance=30 strength_ratio=0}}}
  production={
   military_lines={active_factories=3 requested_factories=5 speed=4 cost=2 equipment_variant_index={id=51 type=70} factory_efficiencies={10 20 30} resources={ {resource=steel amount=4 need=2} } }
   naval_lines={active_factories=2 requested_factories=2 equipment_variant_index={id=70 type=70}}
   general_lines={building={active_factories=5 produced=20 cost=100 building={template=arms_factory location=1}}}
   equipments={equipment={id={id=51 type=70} amount=120}}
   industrial_organisations={example_mio={id={id=2 type=79} size=3 funds=50 trait="test_trait"}}
  }
 }
 POR={stability=0.5 politics={political_power=0} fuel_status={fuel=0 max_fuel=500} units={} }
 ENG={stability=0.5 politics={political_power=0} units={} }
}
faction={name="Synthetic Axis" members={"SPR" "POR"}}
strategic_air={SPR={air_wing_pool={definition=fighter air_base={id=1 type=65} air_wings={id={id=5 type=69} name="Wing" count=20 mission={active=yes effectiveness=0.5 executing_mission=air_superiority} equipment={equipment={id={id=80 type=70} amount=20}}}}}}
'''

ONE_FLEET = '   fleet={ name="Fleet" task_force='
PARTS = ('decisions', 'focuses', 'laws')


def make_service(root, text=TINY, game_dir=None, name='current.hoi4'):
    """A Service over one save written into <root>/data/save games."""
    saves = root / 'data' / 'save games'
    saves.mkdir(parents=True, exist_ok=True)
    (saves / name).write_text(text, encoding='utf-8')
    return Service(Config(root / 'data', (saves,), stale_seconds=10 ** 9, game_dir=game_dir))


def make_presenter(root, text=TINY, budget=None, game_dir=None, tools='all'):
    return Presenter(make_service(root, text, game_dir), budget=budget, structured=False, tools=tools)


def record_calls(service):
    """The arguments of every Service.invoke call from now on."""
    seen, original = [], service.invoke

    def invoke(name, args=None):
        seen.append(dict(args or {}))
        return original(name, args)
    service.invoke = invoke
    return seen


def other_tags(count, skip=('SPR', 'POR', 'ENG')):
    tags = (a + b + c for a, b, c in itertools.product(string.ascii_uppercase, repeat=3))
    return list(itertools.islice((tag for tag in tags if tag not in skip), count))


def many_fleets(count):
    """CAMPAIGN with `count` more fleets, so that the navy section is the bulky one."""
    fleet = ('   fleet={ name="Fleet %d" task_force={ name="Task" mission={ mission=0 navy_engagement_rule=0 accessible_regions_range=2500 '
             'accessible_regions={1 2} accessible_regions_in_fleet={yes no} } ship={ id={id=51 type=51} definition=destroyer '
             'equipment={equipment={id={id=70 type=70} amount=1}} } } }\n')
    assert ONE_FLEET in CAMPAIGN
    return CAMPAIGN.replace(ONE_FLEET, ''.join(fleet % i for i in range(count)) + ONE_FLEET)


def navy_save(fleets=12, task_forces=10):
    rows, ship = [], 500
    for f in range(fleets):
        forces = []
        for t in range(task_forces):
            ship += 1
            forces.append(f'task_force={{ id={{ id={900 + f * 50 + t} type=53 }} name="TF {f + 1}-{t + 1}" location={17 if t % 2 == 0 else 102} repair_split=yes repair_mode=2 '
                          f'mission={{ mission={t % 4} navy_engagement_rule=2 accessible_regions_range=2500 accessible_regions={{ 10 11 }} accessible_regions_in_fleet={{ yes no }} }} '
                          f'ship={{ id={{ id={ship} type=51 }} definition=destroyer equipment={{ equipment={{ id={{ id=70 type=70 }} amount=1 }} }} }} }}')
        rows.append(f'fleet={{ name="Fleet {f + 1}" ' + ' '.join(forces) + ' }')
    return (HEAD + 'states={\n 1={ owner="SPR" }\n}\nequipments={\n ship_hull_light_1={ id={ id=70 type=70 } name="Destroyer class" creator="SPR" }\n}\n'
            'countries={\n SPR={\n  stability=0.35 war_support=0.6\n  politics={ political_power=180 ruling_party=fascism }\n'
            '  units={\n   ' + '\n   '.join(rows) + '\n  }\n }\n}\n')


def army_save(theatres, armies, divisions=24):
    """`theatres` theatres of `armies` armies each; an army row is about 490 characters in the answer."""
    templates = ['Infantry Division', 'Armoured Division', 'Motorised Division', 'Mountain Division', 'Garrison Division']
    lines = [f' division_template={{ id={{ id={10 + i} type=52 }} name="{n}" regiments={{ infantry={{ x=0 y=0 }} }} }}' for i, n in enumerate(templates)]
    units, blocks, unit, group = [], [], 1000, 5000
    for t in range(theatres):
        groups, refs = [], []
        for a in range(armies):
            group += 1
            members = []
            for d in range(divisions):
                unit += 1
                units.append(f'   division={{id={{id={unit} type=51}} division_template_id={{id={10 + d % len(templates)} type=52}} location={unit} strength=0.85 organisation=40 supply=0.89}}')
                members.append(f'member={{ unit={{ id={unit} type=51 }} }}')
            groups.append(f'   orders_group={{ id={{id={group} type=53}} name="Army {group - 5000}" execution_type=1 our_power=912.4 enemy_power=803.1 '
                          f'order_instance={{ type=1 unique="Front line {t + 1}-{a + 1}" postfix="o_frontline_default" root_front={{ id={70 + t} type=66 }} }} '
                          f'order_instance={{ type=2 unique="Offensive {t + 1}-{a + 1}" postfix="o_strat_offensive_default" root_front={{ id={70 + t} type=66 }} }} '
                          + ' '.join(members) + ' }')
            refs.append(f'orders_group={{ id={group} type=53 }}')
        blocks.append(f'   theatre={{ id={{id={15 + t} type=67}} theater_group={{ name="Theatre {t + 1}" }} front={{ id={{id={70 + t} type=66}} enemies={{ ENG }} provinces={{ 1 2 3 }} }}\n'
                      f'   field_marshal_group={{ id={{id={900 + t} type=53}} name="Army Group {t + 1}" ' + ' '.join(refs) + ' }\n' + '\n'.join(groups) + '\n   }')
    return HEAD + '\n'.join([
        'division_templates={', *lines, '}',
        'countries={', ' SPR={', '  stability=0.5 war_support=0.5', '  politics={ political_power=10 ruling_party=fascism }',
        '  diplomacy={ active_relations={ ENG={ war_relation={ first="SPR" second="ENG" first_casualties=10 second_casualties=20 } } } }',
        '  units={', *units, '  }', '  theatres={', *blocks, '  }',
        ' }', ' ENG={ stability=0.5 politics={ political_power=0 } units={} }', '}', ''])


def raw_blocks_save():
    """Three long direct blocks of SPR: plain words, quoted text that needs escaping, and tab-indented lines."""
    plain = ' '.join(f'k{i}=1' for i in range(2200))
    quoted = '\n'.join('name="a\\"b"' for _ in range(1200))
    tabbed = ''.join(f'\t\t\tentry={{\n\t\t\t\tname="{i}. Division"\n\t\t\t\tlocation={i}\n\t\t\t}}\n' for i in range(300))
    return (HEAD + 'states={\n 1={ owner="SPR" }\n}\ncountries={\n SPR={\n  stability=0.35\n  politics={ political_power=180 ruling_party=fascism }\n'
            f'  plain={{ {plain} }}\n  quoted={{ {quoted} }}\n  tabbed={{\n{tabbed}\t\t}}\n }}\n}}\n')


def briefing_save():
    """A very small campaign: the fixed texts of the briefing are most of its answer. Low stability and
    low fuel raise two alerts, so the answer does not fit the smallest response budget with its explanations."""
    return HEAD + '''states={
 1={ owner="SPR" manpower_pool={ available=1200 locked=200 total=1400 } buildings={ industrial_complex={ level=4 } arms_factory={ level=3 } dockyard={ level=1 } } }
 2={ owner="SPR" manpower_pool={ available=900 total=900 } buildings={ industrial_complex={ level=2 } arms_factory={ level=1 } } }
 3={ owner="POR" buildings={ industrial_complex={ level=2 } } }
}
equipments={
 infantry_equipment_1={ id={ id=51 type=70 } name="Infantry equipment" creator="SPR" }
}
division_templates={
 division_template={ id={ id=10 type=52 } name="Infantry" regiments={ infantry={ x=0 y=0 } infantry={ x=0 y=1 } } }
}
countries={
 SPR={
  capital=1 cores={ 1 2 } stability=0.35 war_support=0.6 command_power=25 research_slot=2
  politics={ political_power=180 ruling_party=fascism }
  fuel_status={ fuel=100 max_fuel=1000 }
  manpower={ ratio=50000 }
  focus={ current="test_focus" progress=12 completed="test_completed" }
  technology={ technologies={ tech_a={ level=1 } tech_b={ level=1 } } }
  units={
   division={ id={ id=1 type=51 } division_template_id={ id=10 type=52 } location=100 strength=85 organisation=40 }
   division={ id={ id=2 type=51 } division_template_id={ id=10 type=52 } location=101 strength=90 organisation=45 }
  }
  production={
   military_lines={ active_factories=3 requested_factories=3 speed=4 cost=2 equipment_variant_index={ id=51 type=70 } }
   general_lines={ building={ active_factories=5 produced=20 cost=100 building={ template=arms_factory location=1 } } }
   equipments={ equipment={ id={ id=51 type=70 } amount=120 } }
  }
 }
 POR={ capital=3 cores={ 3 } stability=0.5 politics={ political_power=0 ruling_party=neutrality } units={ } }
}
'''


def wars_save(enemies):
    """SPR at war with `enemies` generated countries."""
    tags = other_tags(enemies)
    relations = ' '.join(f'{t}={{war_relation={{ first="SPR" second="{t}" first_casualties={i * 10 + 5} second_casualties={i * 7 + 3} }}}}' for i, t in enumerate(tags))
    others = '\n'.join(f' {t}={{stability=0.5 politics={{political_power=1}} units={{ division={{id={{id={1000 + i} type=51}} location={200 + i}}} }} }}' for i, t in enumerate(tags))
    return (HEAD + 'states={\n 1={ owner="SPR" }\n 2={ owner="POR" }\n}\ncountries={\n SPR={\n  stability=0.35 war_support=0.6\n'
            '  politics={ political_power=180 ruling_party=fascism }\n  diplomacy={ active_relations={ ' + relations + ' } }\n'
            '  units={ division={id={id=1 type=51} location=100} }\n }\n POR={ stability=0.5 politics={ political_power=0 } }\n' + others + '\n}\n')


def crowded_save(countries=250):
    """250 further countries with one state each, and a block of SPR in which the word `needle` occurs 400 times."""
    tags = other_tags(countries, skip=('SPR',))
    others = '\n'.join(f' {t}={{ stability=0.5 politics={{ political_power=1 }} }}' for t in tags)
    needles = ' '.join(f'needle={i}' for i in range(400))
    # The world overview lists the countries that own a state.
    states = ''.join(f' {i}={{ owner="{t}" }}\n' for i, t in enumerate(tags, 2))
    return (HEAD + 'states={\n 1={ owner="SPR" }\n' + states + '}\ncountries={\n SPR={\n  stability=0.35\n  politics={ political_power=180 ruling_party=fascism }\n'
            f'  haystack={{ {needles} }}\n }}\n{others}\n}}\n')


def stockpile_save():
    """A country whose production, navy and air sections are each far larger than a small response budget."""
    kinds = 12
    equipments = ''.join(f' infantry_equipment_{i}={{ id={{ id={2000 + i} type=70 }} name="Rifle {i}" creator="SPR" }}\n' for i in range(kinds))
    equipments += ' ship_hull_light_1={ id={ id=70 type=70 } name="Destroyer A" creator="SPR" }\n small_plane_airframe_1={ id={ id=80 type=70 } name="Fighter A" creator="SPR" }\n'
    fleets = ''.join(f'   fleet={{ name="Fleet {i}" task_force={{ name="TF {i}a" location={1001 + i} mission={{ mission=0 }} ship={{ id={{id={5000 + i} type=51}} definition=destroyer '
                     'equipment={equipment={id={id=70 type=70} amount=1}} } } }\n' for i in range(40))
    military = ''.join(f' military_lines={{active_factories={1 + i % 5} requested_factories=5 speed=4 cost=2 equipment_variant_index={{id={2000 + i % kinds} type=70}} '
                       'factory_efficiencies={10 20 30} resources={ {resource=steel amount=4 need=2} } }' for i in range(40))
    naval = ' naval_lines={active_factories=2 requested_factories=2 equipment_variant_index={id=70 type=70}}' * 30
    building = ''.join(f' general_lines={{building={{active_factories=5 produced=20 cost=100 building={{template=arms_factory location={1 + i}}}}}}}' for i in range(40))
    stock = ''.join(f'equipment={{id={{id={2000 + i} type=70}} amount={100 + i}}} ' for i in range(kinds))
    wings = ''.join(f'air_wings={{id={{id={6000 + i} type=69}} name="Wing {i}" count=20 mission={{active=yes effectiveness=0.5 executing_mission=air_superiority strategic_region={1 + i % 40}}} '
                    'equipment={equipment={id={id=80 type=70} amount=20}}} ' for i in range(80))
    return (HEAD + 'states={\n 1={ owner="SPR" manpower_pool={ available=1200 locked=200 total=1400 } }\n}\nequipments={\n' + equipments + '}\n'
            'countries={\n SPR={\n  stability=0.35 war_support=0.6 capital=1\n  politics={ political_power=180 ruling_party=fascism }\n'
            '  units={\n' + fleets + '  }\n  production={\n' + military + '\n' + naval + '\n' + building + '\n   equipments={ ' + stock + '}\n  }\n }\n}\n'
            'strategic_air={SPR={air_wing_pool={definition=fighter air_base={id=1 type=65} ' + wings + '}}}\n')


def heavy_save():
    """Thousands of divisions and a long production block: the country overview needs sections left out at a small budget."""
    divisions = '\n'.join(f'   division={{id={{id={1000 + i} type=51}} division_template_id={{id=10 type=52}} location={100 + i % 500} strength=85 organisation=40 name="Division {i}"}}'
                          for i in range(3000))
    lines = '\n'.join('   military_lines={active_factories=3 requested_factories=5 speed=4 cost=2 equipment_variant_index={id=51 type=70} '
                      'factory_efficiencies={10 20 30} resources={ {resource=steel amount=4 need=2} } }' for _ in range(150))
    return CAMPAIGN.replace('   division={id={id=2 type=51} location=101}', divisions).replace(
        '   naval_lines={active_factories=2', lines + '\n   naval_lines={active_factories=2')


def actions_game(root, focuses=20):
    """A game folder with one decision, `focuses` startable focuses and one economy law to switch to."""
    game = root / 'game'
    for sub in ('localisation/english', 'common/decisions/categories', 'common/national_focus', 'common/ideas'):
        (game / sub).mkdir(parents=True)
    (game / 'localisation/english/x_l_english.yml').write_text('l_english:\n SPR_plain: "Plain decision"\n', encoding='utf-8')
    (game / 'common/decisions/categories/c.txt').write_text('SPR_cat = { }\n', encoding='utf-8')
    (game / 'common/decisions/d.txt').write_text('SPR_cat = { SPR_plain = { cost = 10 } }\n', encoding='utf-8')
    rows = ' '.join(f'focus = {{ id = SPA_focus_{i:02d} cost = 10 x = {i} y = 1 prerequisite = {{ focus = test_completed }} }}' for i in range(focuses))
    (game / 'common/national_focus/f.txt').write_text(
        'focus_tree = { id = t country = { factor = 0 modifier = { add = 10 tag = SPR } } focus = { id = test_completed cost = 1 x = 0 y = 0 } ' + rows + ' }\n', encoding='utf-8')
    (game / 'common/ideas/l.txt').write_text('ideas = { economy = { law = yes war_economy = { cost = 150 } civilian_economy = { cost = 150 } } }\n', encoding='utf-8')
    return game


ACTIONS = HEAD + '''states={
 1={ owner="SPR" }
}
countries={
 SPR={ stability=0.35 war_support=0.6
  politics={ political_power=180 ruling_party=fascism ideas={ war_economy } }
  focus={ tree="t" completed="test_completed" }
 }
}
'''


def actions_presenter(root, focuses=20):
    return make_presenter(root, ACTIONS, game_dir=actions_game(root, focuses))


def big_decisions_game(root, keys):
    """A decision file in which every key has a definition of about 3,000 characters."""
    game = root / 'game'
    (game / 'localisation' / 'english').mkdir(parents=True)
    (game / 'common' / 'decisions' / 'categories').mkdir(parents=True)
    (game / 'localisation' / 'english' / 'x_l_english.yml').write_text('l_english:\n STATE_1: "Castile"\n', encoding='utf-8')
    effect = ' '.join(f'add_political_power = {i}' for i in range(1, 140))
    rows = '\n'.join(f' {key} = {{ cost = {i + 1} available = {{ has_political_power > {i} }} complete_effect = {{ {effect} }} }}' for i, key in enumerate(keys))
    (game / 'common' / 'decisions' / 'BIG.txt').write_text('BIG_category = {\n' + rows + '\n}\n', encoding='utf-8')
    return game
