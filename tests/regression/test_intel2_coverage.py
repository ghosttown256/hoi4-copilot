"""First tests for methods that had none: strait status, military access, the invasion route check,
guarantees, factions, organisation names, engagement rules, the ship index and running special projects."""
from _builders_intel2 import WAR_WITH_ENG, country, dominance, game, game_map, ok, save, section, service

STRAIT = '''adjacency_rule = {
 name = "TEST_STRAIT"
 contested = { army = no navy = no submarine = no trade = no }
 enemy = { army = no navy = no submarine = no trade = no }
 friend = { army = yes navy = yes submarine = yes trade = yes }
 neutral = { army = no navy = no submarine = yes trade = yes }
 required_provinces = { 100 101 }
 %s
}
'''
NAMES = {'TEST_STRAIT': 'Test Strait', 'STRATEGICREGION_50': 'West Sea', 'STRATEGICREGION_51': 'East Sea',
         'SPR': 'Spain', 'NEU': 'Neutralia', 'ENG': 'Britain', 'GER': 'Germany'}


def strait_world(tmp_path, states, body='', others='', root='', rule_extra=''):
    """Land 102, 100 (state 1) - sea 200 (region 50) - sea 201 (region 51) - land 101 (state 2).

    The strait rule lies on the sea border 200-201 and needs the land provinces 100 and 101.
    Province 102 gives the map one land border: a picture without any is not accepted as a map."""
    g = game(tmp_path, names=NAMES, files={'map/adjacency_rules.txt': STRAIT % rule_extra})
    game_map(g, [(102, 'land'), (100, 'land'), (200, 'sea'), (201, 'sea'), (101, 'land')], {1: [100, 102], 2: [101]}, {50: [200], 51: [201]},
             adjacencies=['200;201;sea;-1;-1;-1;-1;-1;TEST_STRAIT;x'])
    return service(tmp_path, save(country(body=body) + others, states=states, root=root), g)


def strait(svc, tag='SPR'):
    rows = svc.intel().strait_statuses(tag)
    assert len(rows) == 1
    return rows[0]


AT_WAR = f'diplomacy={{ active_relations={{ {WAR_WITH_ENG} }} }}'


# finding intel2-24
def test_strait_status_follows_who_holds_the_required_provinces(tmp_path):
    own = strait(strait_world(tmp_path / 'own', '1={ owner="SPR" }\n 2={ owner="SPR" }'))
    assert (own['status'], own['navy'], own['army']) == ('friend', 'yes', 'yes')
    assert own['controllers'] == [dict(tag='SPR', name='Spain', relation='self')] and own['sea_regions'] == [50, 51]
    enemy = strait(strait_world(tmp_path / 'enemy', '1={ owner="ENG" }\n 2={ owner="ENG" }', body=AT_WAR, others=country('ENG')))
    assert (enemy['status'], enemy['navy'], enemy['submarine'], enemy['trade']) == ('enemy', 'no', 'no', 'no')
    neutral = strait(strait_world(tmp_path / 'neutral', '1={ owner="NEU" }\n 2={ owner="NEU" }', others=country('NEU')))
    assert (neutral['status'], neutral['navy'], neutral['submarine']) == ('neutral', 'no', 'yes')
    # Two holders at war with each other make the strait contested for a third country.
    fighting = country('ENG', 'diplomacy={ active_relations={ GER={ war_relation={ first="ENG" second="GER" } } } }') + country('GER')
    contested = strait(strait_world(tmp_path / 'contested', '1={ owner="ENG" }\n 2={ owner="GER" }', others=fighting))
    assert (contested['status'], contested['navy']) == ('contested', 'no')
    # A rule the game files switch off is closed to everyone, whoever holds it.
    disabled = strait(strait_world(tmp_path / 'disabled', '1={ owner="SPR" }\n 2={ owner="SPR" }', rule_extra='is_disabled = { always = yes }'))
    assert (disabled['status'], disabled['navy'], disabled['army']) == ('disabled', 'no', 'no')


# finding intel2-24
def test_strait_status_is_empty_without_a_game_map(tmp_path):
    svc = service(tmp_path, save(country()))
    assert svc.intel().strait_statuses('SPR') == []


# finding intel2-24
def test_military_access_record_is_read_as_first_has_access_to_second(tmp_path):
    # This pins the reading the code documents as an assumption (first = the country that has access);
    # it has not been checked against a real save with one-sided access.
    access = 'diplomacy={ active_relations={ NEU={ military_access={ first="SPR" second="NEU" } } } }'
    svc = strait_world(tmp_path, '1={ owner="NEU" }\n 2={ owner="NEU" }', body=access, others=country('NEU'))
    intel = svc.intel()
    assert intel.military_access_from('SPR') == {'NEU'} and intel.military_access_from('NEU') == set()
    assert strait(svc)['status'] == 'friend'
    assert strait(svc, 'NEU')['controllers'][0]['relation'] == 'self'


# finding intel2-24
def test_a_closed_strait_shows_in_sea_control_and_blocks_the_invasion_route(tmp_path):
    regions = f'region={{ 50={{ {dominance(("SPR", 10, 0.5))} }} 51={{ {dominance(("ENG", 10, 0.5))} }} }}'
    svc = strait_world(tmp_path, '1={ owner="ENG" }\n 2={ owner="ENG" }', body=AT_WAR, others=country('ENG'), root=regions)
    data = ok(svc, 'hoi4_get_sea_control')['data']
    closed = data['closed_straits']
    assert [(s['key'], s['status'], s['navy']) for s in closed] == [('TEST_STRAIT', 'enemy', 'no')]
    assert closed[0]['controllers'] == ['Britain (ENG, enemy)']
    assert all(r['straits'][0]['key'] == 'TEST_STRAIT' for r in data['regions'])
    intel = svc.intel()
    rule = {'TEST_STRAIT': dict(key='TEST_STRAIT')}
    # From province 100 the only sea way to 101 crosses the closed border 200-201.
    assert intel._invasion_blocked_straits(100, [101], {(200, 201): 'TEST_STRAIT'}, rule) == ([101], [dict(key='TEST_STRAIT')])
    assert intel._invasion_blocked_straits(100, [101], {}, rule) == ([], [])
    assert intel._invasion_blocked_straits(999, [101], {(200, 201): 'TEST_STRAIT'}, rule) == ([], [])


# finding intel2-24
def test_guarantees_and_faction_are_read_from_both_sides(tmp_path):
    gives = 'diplomacy={ active_relations={ POR={ guarantee={ first="SPR" second="POR" start_date="1939.1.1.1" } } } }'
    takes = 'diplomacy={ active_relations={ SPR={ guarantee={ first="ENG" second="SPR" start_date="1938.5.1.1" } } } }'
    text = save(country(body=gives) + country('POR') + country('ENG', takes, party='democratic') + country('SWE'),
                root='faction={ name="Synthetic Axis" ideology=fascism members={ "POR" "SPR" } }')
    svc = service(tmp_path, text, game(tmp_path, names={'POR': 'Portugal', 'ENG': 'Britain', 'SPR': 'Spain'}))
    dip = section(svc, 'diplomacy')
    assert dip['guarantees'] == dict(given=[dict(tag='POR', since='1939.1.1.1', name='Portugal')],
                                     received=[dict(tag='ENG', since='1938.5.1.1', name='Britain')], given_count=1, received_count=1)
    faction = dip['faction']
    assert (faction['name'], faction['leader'], faction['leader_name'], faction['leader_basis']) == ('Synthetic Axis', 'POR', 'Portugal', 'first saved member')
    assert faction['members'] == [dict(tag='POR', name='Portugal'), dict(tag='SPR', name='Spain')] and dip['in_faction'] is True
    assert svc.intel().faction_of('SWE') is None


# finding intel2-24
def test_organisation_engagement_rule_and_ship_names(tmp_path):
    names = {'alpha_works': 'Alpha Works', 'beta_yard': 'Beta $alpha_works$ Yard', 'gamma': 'Gamma Arsenal',
             'SHIP_ENGAGEMENT_BUTTON_AGGRESSIVENESS_1': 'Do Not Engage', 'SHIP_ENGAGEMENT_BUTTON_AGGRESSIVENESS_5': 'Always Engage'}
    units = ('units={ fleet={ name="Home Fleet" task_force={ name="TF1" location=200 mission={ mission=0 navy_engagement_rule=0 } '
             'ship={ id={ id=61 type=51 } definition=carrier ship_name={ override="Dedalo" } equipment={ equipment={ id={ id=70 type=70 } amount=1 } } } '
             'ship={ id={ id=62 type=51 } definition=destroyer equipment={ equipment={ id={ id=70 type=70 } amount=1 } } } } } }')
    root = 'equipments={ ship_hull_1={ id={ id=70 type=70 } name="Churruca Class" creator="SPR" } }'
    svc = service(tmp_path, save(country(body=units), root=root), game(tmp_path, names=names))
    intel = svc.intel()
    assert intel.mio_name('alpha_works') == 'Alpha Works'
    assert intel.mio_name('beta_yard') == 'Beta Alpha Works Yard'            # a $key$ reference is filled in
    assert intel.mio_name('gamma_organization') == 'Gamma Arsenal'           # the key without _organization
    assert intel.mio_name('no_text_for_this') == 'no_text_for_this'
    assert (intel.engagement_rule_name(0), intel.engagement_rule_name(4), intel.engagement_rule_name(5)) == ('Do Not Engage', 'Always Engage', None)
    ships = intel.ship_index()
    assert ships[61] == dict(name='Dedalo', ship_class='Churruca Class', definition='carrier', task_force='TF1', fleet='Home Fleet', owner='SPR')
    assert ships[62]['name'] is None and ships[62]['ship_class'] == 'Churruca Class'
    task = section(svc, 'navy')['fleets']['items'][0]['task_forces']['items'][0]
    assert (task['engagement_rule'], task['engagement_rule_code'], task['capitals'], task['screens']) == ('Do Not Engage', 0, 1, 1)


# finding intel2-24
def test_running_special_project_row_shows_progress_and_facility(tmp_path):
    status = ('program_status={ project_pool={ project={ sp_a={ completed=yes } '
              'sp_b={ start=yes progress={ prototype_state={ project_progress=0.42 iterations=3 } } } sp_c={ } } resources={ steel=4 } } '
              'program={ building=land_facility province=100 project=sp_b } program={ building=air_facility province=101 } '
              'breakthrough={ specialization_land=25000 } }')
    projects = section(service(tmp_path, save(country(body=status))), 'special_projects', limit=50)
    assert projects['counts'] == dict(in_progress=1, not_started=1, completed=1)
    running = projects['projects']['items'][0]
    # progress_pct is the saved number, passed on as saved.
    assert running == dict(key='sp_b', name='sp_b', status='in_progress', progress_pct=0.42, iterations=3, facility='land_facility', province=100)
    assert projects['idle_facilities'] == [dict(facility='air_facility', province=101)]
    assert projects['breakthrough_points'] == {'specialization_land': 2.5} and projects['project_resources'] == {'steel': 4}


# finding claims1-22
def test_no_closed_strait_is_an_empty_list_and_an_unjudged_strait_leaves_it_out(tmp_path):
    regions = f'region={{ 50={{ {dominance(("SPR", 10, 0.5))} }} }}'
    own = strait_world(tmp_path / 'own', '1={ owner="SPR" }\n 2={ owner="SPR" }', root=regions)
    assert strait(own)['navy'] == 'yes'
    assert ok(own, 'hoi4_get_sea_control')['data']['closed_straits'] == []
    # A rule the server cannot check decides whether the strait is switched off: its passage is unknown.
    unjudged = strait_world(tmp_path / 'unjudged', '1={ owner="SPR" }\n 2={ owner="SPR" }', root=regions,
                            rule_extra='is_disabled = { strait_is_mined = yes }')
    assert strait(unjudged)['navy'] == 'unknown'
    assert 'closed_straits' not in ok(unjudged, 'hoi4_get_sea_control')['data']
