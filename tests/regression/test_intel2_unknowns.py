"""What the save or the game files do not hold stays unknown: no confident zero for task-force
placement, carrier planes, special projects, the extra battalion row, occupation sums or templates."""
import json

from _builders_intel2 import country, game, game_map, ok, save, section, service, wire

TASK = 'task_force={{ name="{0}" location={1} mission={{ mission=0 }} ship={{ id={{ id={2} type=51 }} definition=destroyer }} }}'


def navy(tmp_path, forces, game_dir):
    fleet = ' '.join(TASK.format(name, province, 50 + i) for i, (name, province) in enumerate(forces))
    svc = service(tmp_path, save(country(body=f'units={{ fleet={{ name="Fleet" {fleet} }} }}')), game_dir)
    return section(svc, 'navy')


def placement(section_):
    return {k: v for k, v in section_.items() if k.startswith('task_forces_') and k not in ('task_forces_total', 'task_forces_by_mission')}


# finding intel2-03
def test_navy_without_game_files_gives_no_port_or_sea_count(tmp_path):
    result = navy(tmp_path, [('A', 200), ('B', 201), ('C', 202)], None)
    assert result['task_forces_total'] == 3
    # Nothing could be placed: the two counts are absent (unknown), and all three are counted as unknown.
    assert placement(result) == {'task_forces_location_unknown': 3}
    assert [t['location'] for t in result['fleets']['items'][0]['task_forces']['items']] == [200, 201, 202]


# finding claims1-12
def test_navy_with_a_game_folder_that_has_no_map_says_so(tmp_path):
    result = navy(tmp_path, [('A', 17), ('B', 102)], game(tmp_path, names={'STATE_1': 'Castile'}))
    assert 'task_forces_in_port' not in result and 'task_forces_at_sea' not in result
    assert result['task_forces_location_unknown'] == 2
    assert 'map was not read' in result['location_note']


# finding regress1-06
def test_navy_placement_counts_add_up_to_the_total_with_a_map(tmp_path):
    # Province 100 is land in state 1 (a port), 200 is sea in region 50, 201 is sea in no region.
    # Province 101 gives the map one land border: a picture without any is not accepted as a map.
    g = game_map(game(tmp_path, names={'STATE_1': 'Castile'}), [(101, 'land'), (100, 'land'), (200, 'sea'), (201, 'sea')], {1: [100, 101]}, {50: [200]})
    result = navy(tmp_path, [('Port', 100), ('Sea', 200), ('Lost', 201)], g)
    assert placement(result) == {'task_forces_in_port': 1, 'task_forces_at_sea': 1, 'task_forces_location_unknown': 1}
    assert sum(placement(result).values()) == result['task_forces_total'] == 3
    assert 'location_note' not in result
    # With the map and every task force placed, zero is a known zero.
    placed = navy(tmp_path / 'second', [('Port', 100)], g)
    assert placement(placed) == {'task_forces_in_port': 1, 'task_forces_at_sea': 0}


def carriers(tmp_path, second_wing):
    units = ('units={ fleet={ name="Home Fleet" task_force={ name="TF1" location=200 mission={ mission=1 } '
             'ship={ id={ id=61 type=51 } definition=carrier } ship={ id={ id=62 type=51 } definition=carrier } '
             'ship={ id={ id=64 type=51 } definition=destroyer } } } }')
    air = ('strategic_air={\n air_base={ id={ id=2 type=65 } carrier={ id=61 type=51 } capacity=60 }\n'
           ' air_base={ id={ id=3 type=65 } carrier={ id=62 type=51 } capacity=60 }\n SPR={\n'
           '  air_wing_pool={ definition=cv_fighter air_base={ id=2 type=65 } air_wings={ id={ id=5 type=69 } name="W1" count=20 } '
           f'air_wings={{ id={{ id=6 type=69 }} name="W2" {second_wing} }} }}\n'
           '  air_wing_pool={ definition=cv_cas air_base={ id=3 type=65 } air_wings={ id={ id=7 type=69 } name="W3" count=30 } }\n }\n}')
    return section(service(tmp_path, save(country(body=units), root=air)), 'navy', limit=5)


# finding intel2-12
def test_carrier_summary_does_not_pass_a_partial_plane_total_as_complete(tmp_path):
    full = carriers(tmp_path / 'full', 'count=12')['carrier_summary']
    assert (full['carriers'], full['hangar_capacity'], full['planes_aboard']) == (2, 120, 62)
    assert 'planes_aboard_observed' not in full and 'carriers_with_unknown_planes' not in full
    # One wing has no saved count: the total is unknown, the 50 known planes are given as observed.
    part = carriers(tmp_path / 'part', '')
    summary = part['carrier_summary']
    assert 'planes_aboard' not in summary
    assert (summary['planes_aboard_observed'], summary['carriers_with_unknown_planes'], summary['hangar_capacity']) == (50, 1, 120)
    rows = part['fleets']['items'][0]['task_forces']['items'][0]['carriers']
    assert 'planes_aboard' not in rows[0] and (rows[0]['planes_aboard_observed'], rows[0]['wings_without_count']) == (20, 1)
    assert rows[1]['planes_aboard'] == 30


POOL = ('program_status={ project_pool={ project={ sp_a={ completed=yes } '
        'sp_b={ start=yes progress={ prototype_state={ project_progress=0.42 iterations=3 } } } sp_c={ } sp_d={ } sp_x={ } } } '
        'program={ building=land_facility province=100 project=sp_b } breakthrough={ specialization_land=25000 } }')
PROJECTS = ('sp_a = { specialization = specialization_land }\n'
            'sp_b = { specialization = specialization_land special_project_parent = { sp_a } }\n'
            'sp_c = { specialization = specialization_land special_project_parent = { sp_a } allowed = { always = yes } }\n'
            'sp_d = { specialization = specialization_land allowed = { always = yes } }\n'
            'sp_e = { specialization = specialization_air }\n')


def projects(tmp_path, status=POOL, with_game=True):
    g = game(tmp_path, files={'common/special_projects/projects/p.txt': PROJECTS}) if with_game else None
    return section(service(tmp_path, save(country(body=status)), g), 'special_projects', limit=50)


# finding intel2-08
def test_special_projects_count_can_start_only_where_it_was_judged(tmp_path):
    judged = projects(tmp_path / 'game')
    land = judged['by_specialization']['specialization_land']
    assert (land['not_started'], land['can_start_now']) == (2, 2)
    # sp_x is in the pool but not in the game files: it was not judged, so the count for its group is left out.
    assert 'can_start_now' not in judged['by_specialization']['unknown']
    assert 'can_start checks' in judged['evidence']
    blind = projects(tmp_path / 'none', with_game=False)
    assert not any('can_start' in row for row in blind['projects']['items'])
    assert all('can_start_now' not in group for group in blind['by_specialization'].values())
    assert 'can_start checks' not in blind['evidence'] and 'unknown, not zero' in blind['evidence']
    # program_status without a project pool: which projects exist is unknown, so no counts and no "not in pool" list.
    bare = projects(tmp_path / 'bare', status='program_status={ breakthrough={ specialization_land=25000 } }')
    assert 'counts' not in bare and 'not_in_pool' not in bare and 'unknown here' in bare['note']
    assert bare['breakthrough_points'] == {'specialization_land': 2.5}


DOCTRINE_RECORD = ('doctrine={ countries={ { folder={ { grand_doctrine="superior_firepower" folder="land" tracks={ '
                   '{ sub_doctrine="sub_i" rewards=1 mastery=100 } { sub_doctrine="sub_a" rewards=2 mastery=300 } } } } country="SPR" } } }')


def battalion_row(tmp_path, root):
    g = game(tmp_path, names={'GD_SF': 'Superior Firepower', 'TRACK_ART': 'Artillery & Combat Support', 'TRACK_INF': 'Infantry'}, files={
        'common/defines/00_defines.lua': 'NDefines = {\n\nNMilitary = {\n\tMAX_DIVISION_BRIGADE_WIDTH = 5,\n\tMIN_DIVISION_BRIGADE_HEIGHT = 4,\n\tMAX_DIVISION_BRIGADE_HEIGHT = 5,\n},\n}\n',
        'common/doctrines/grand_doctrines/land.txt': 'superior_firepower = { folder = land name = GD_SF xp_cost = 100 xp_type = army tracks = { infantry_track artillery_track } '
                                                     'milestones = { { max_organisation = 5 } { additional_brigade_column_size = 1 } } }\n',
        'common/doctrines/tracks/t.txt': 'infantry_track = { name = TRACK_INF }\nartillery_track = { name = TRACK_ART }\n',
        'common/doctrines/subdoctrines/land/a.txt': 'sub_a = { track = artillery_track rewards = { r1 = { } r2 = { } } }\nsub_i = { track = infantry_track rewards = { r1 = { } } }\n'})
    text = save(country(body='units={ division={ id={ id=1 type=51 } division_template_id={ id=10 type=52 } location=100 } }'),
                root='division_templates={ division_template={ id={ id=10 type=52 } name="Infantry" regiments={ infantry={ x=0 y=0 } } } }\n' + root)
    svc = service(tmp_path, text, g)
    return svc, ok(svc, 'hoi4_get_division_templates')['data']['sections']['templates']['designer_limits']['extra_battalion_row']


# finding intel2-09
def test_extra_battalion_row_is_unknown_without_a_doctrine_record(tmp_path):
    _, read = battalion_row(tmp_path / 'record', DOCTRINE_RECORD)
    assert read['reached'] is True
    svc, row = battalion_row(tmp_path / 'none', '')
    assert section(svc, 'doctrines')['layout_present'] is False
    assert 'reached' not in row and 'no doctrine record' in row['note']


BUILT = '1={ owner="SPR" buildings={ arms_factory={ level=3 } industrial_complex={ level=2 } } }\n 2={ owner="POR" controller="SPR" buildings={ infrastructure={ level=1 } } }'
NEED_1 = '1={ army_manpower_need=500 manpower_pool={ value={ value=300 } value={ value=100.9 } } }'


def occupied(tmp_path, listed, garrison, states=BUILT):
    status = f'occupation_status={{ default_law=civilian_oversight occupation={{ FRA={{ states={{ {listed} }} compliance=20 resistance=30 state_garrison_data={{ {garrison} }} }} }} }}'
    occupation = section(service(tmp_path, save(country(body=status) + country('POR'), states=states)), 'occupation')
    return occupation, occupation['territories']['items'][0]


# finding intel2-13
def test_occupation_does_not_sum_a_missing_need_pool_or_state_record_as_zero(tmp_path):
    # Control: every record is there, so the sums are plain sums (state 2 has a buildings block without factories).
    whole, t = occupied(tmp_path / 'whole', '1 2', NEED_1 + ' 2={ army_manpower_need=250 manpower_pool={ value={ value=50.9 } } }')
    assert t['garrison_manpower'] == {'in_garrison': 451, 'needed': 750}
    assert t['factories_in_states'] == {'mil': 3, 'civ': 2, 'dock': 0}
    assert whole['garrison_manpower_total'] == {'in_garrison': 451, 'needed': 750, 'territories': 1}
    # State 2 has a garrison but no saved need: the need is unknown, the 500 of state 1 is what was observed.
    part, t = occupied(tmp_path / 'need', '1 2', NEED_1 + ' 2={ manpower_pool={ value={ value=50.9 } } }')
    assert t['garrison_manpower'] == {'in_garrison': 451, 'needed_observed': 500, 'states_without_need': 1}
    assert part['garrison_manpower_total'] == {'in_garrison': 451, 'territories': 1, 'in_garrison_observed': 451, 'needed_observed': 500, 'territories_with_unknown_values': 1}
    # State 1 has a need but no pool block: what the garrison holds is unknown.
    _, t = occupied(tmp_path / 'pool', '1', '1={ army_manpower_need=500 }')
    assert t['garrison_manpower'] == {'needed': 500, 'in_garrison_observed': 0, 'states_without_pool': 1}
    # State 77 is listed as occupied but has no record under states: its factories are unknown.
    _, t = occupied(tmp_path / 'record', '1 2 77', NEED_1)
    assert 'factories_in_states' not in t
    assert (t['factories_in_states_observed'], t['states_without_factory_data']) == ({'mil': 3, 'civ': 2, 'dock': 0}, 1)


def variables(tmp_path, block, **args):
    svc = service(tmp_path, save(country(body=f'variables={{ {block} }}')))
    return svc, section(svc, 'variables', **args)


# finding intel2-16
def test_variables_say_what_was_left_out_and_name_a_route_to_the_rest(tmp_path):
    mixed = ' '.join(f'v{i:02d}={i}' for i in range(15)) + ' arr^0=4 arr^1=5 name="x" flagvar=yes'
    _, shown = variables(tmp_path / 'mixed', mixed, limit=200)
    assert shown['total'] == 15 and shown['items']['v03'] == 3
    assert (shown['array_elements_omitted'], shown['non_numeric_omitted']) == (2, 2)
    assert 'array elements' in shown['evidence'] and 'non-numeric' in shown['evidence']
    assert 'hoi4_search_save' in shown['more']
    # 250 variables at the highest limit: the cut names the raw-block tools, since limit cannot go higher.
    svc, _ = variables(tmp_path / 'many', ' '.join(f'v{i:03d}={i}' for i in range(250)))
    cut = wire(svc, 'hoi4_get_country_details', fields=['variables'], limit=200)['data']['sections']['variables']
    assert cut['truncated'] is True and cut['total'] == 250 and 'v249' not in cut['items']
    assert 'hoi4_search_save' in cut['more'] and 'hoi4_inspect_country_section' in cut['more']
    # Nothing left out: no extra keys.
    _, plain = variables(tmp_path / 'plain', 'a=1 b=2', limit=10)
    assert not {'more', 'array_elements_omitted', 'non_numeric_omitted'} & set(plain)


def army_service(tmp_path):
    divisions = (''.join(f' division={{ id={{ id={i} type=51 }} division_template_id={{ id=10 type=52 }} location={100 + i} }}\n' for i in range(1, 17))
                 + ''.join(f' division={{ id={{ id={i} type=51 }} division_template_id={{ id=11 type=52 }} location={100 + i} }}\n' for i in range(17, 32))
                 + ' division={ id={ id=40 type=51 } division_template_id={ id=99 type=52 } location=199 }\n'
                 + ' division={ id={ id=41 type=51 } location=200 }\n')
    templates = ('division_templates={\n division_template={ id={ id=10 type=52 } name="Infanteria Linea" regiments={ infantry={ x=0 y=0 } infantry={ x=0 y=1 } } }\n'
                 ' division_template={ id={ id=11 type=52 } name="Brigada Montana" regiments={ mountaineers={ x=0 y=0 } } }\n}\n')
    return service(tmp_path, save(country(body=f'units={{\n{divisions} }}') + country('POR', party='democratic'), root=templates))


# finding intel2-10
def test_briefing_counts_divisions_by_template_name(tmp_path):
    out = wire(army_service(tmp_path), 'hoi4_get_campaign_briefing')
    spread = out['data']['summary']['division_template_distribution']
    assert spread['Infanteria Linea'] == 16 and spread['Brigada Montana'] == 15
    assert spread['no template reference'] == 1 and sum(spread.values()) == 33
    assert 'None' not in json.dumps(spread)


# finding protocol-25
def test_division_without_template_reference_is_counted_apart_not_as_template_none(tmp_path):
    army = section(army_service(tmp_path), 'army', limit=5)
    assert army['total_fielded_divisions'] == 33
    assert army['fielded_by_template_id'] == {'10': 16, '11': 15, '99': 1}
    assert army['divisions_without_template'] == 1
    assert army['unresolved_template_ids'] == ['99']
    assert sum(army['fielded_by_template_name'].values()) == 33


FACTORY_STATES = ('1={ owner="SPR" buildings={ arms_factory={ level=2 } industrial_complex={ level=4 } dockyard={ level=1 } infrastructure={ level=3 } } }\n'
                  ' 12={ owner="PAR" buildings={ industrial_complex={ level=3 } infrastructure={ level=2 } } }\n'
                  ' 24={ owner="BBB" controller="SPR" buildings={ infrastructure={ level=1 } } }\n'
                  ' 30={ owner="BBB" controller="SPR" }')


def factory_service(tmp_path):
    relations = ('PAR={ puppet={ first="SPR" second="PAR" autonomy_state="autonomy_puppet" freedom_level=0.3 start_date="1938.1.1.1" } } '
                 'BBB={ war_relation={ first="SPR" second="BBB" start_date="1939.9.1.1" } }')
    body = (f'diplomacy={{ active_relations={{ {relations} }} }} '
            'occupation_status={ default_law=civilian_oversight occupation={ BBB={ states={ 24 } compliance=20 resistance=30 } } }')
    return service(tmp_path, save(country(body=body) + country('PAR', party='democratic') + country('BBB'), states=FACTORY_STATES))


# finding invariants-06
def test_factory_totals_agree_with_the_state_rows_they_are_summed_from(tmp_path):
    svc = factory_service(tmp_path)
    row = ok(svc, 'hoi4_get_states', query='12')['data']['states'][0]
    subject = next(s for s in ok(svc, 'hoi4_get_subjects')['data']['subjects']['items'] if s['subject'] == 'PAR')
    assert subject['state_count'] == 1
    assert {k: row[k] for k in ('mil', 'civ', 'dock')} == subject['factories_in_states'] == {'mil': 0, 'civ': 3, 'dock': 0}
    territory = section(svc, 'occupation')['territories']['items'][0]
    assert territory['factories_in_states'] == {'mil': 0, 'civ': 0, 'dock': 0}
    assert all(territory['states']['items'][0][k] == 0 for k in ('mil', 'civ', 'dock'))


# finding skill-07
def test_state_row_gives_zero_for_a_building_missing_from_a_read_buildings_block(tmp_path):
    rows = {r['id']: r for r in ok(factory_service(tmp_path), 'hoi4_get_states', query='1, 24, 30')['data']['states']}
    assert (rows[1]['mil'], rows[1]['civ'], rows[1]['dock'], rows[1]['infra']) == (2, 4, 1, 3)
    # The buildings block of state 24 was read and lists no factory: level 0, a known value.
    assert (rows[24]['mil'], rows[24]['civ'], rows[24]['dock'], rows[24]['infra']) == (0, 0, 0, 1)
    # State 30 has no buildings block at all: its buildings are unknown, so the keys are absent.
    assert not {'mil', 'civ', 'dock', 'infra'} & set(rows[30])
