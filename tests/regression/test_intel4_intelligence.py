"""The intelligence section of hoi4_get_country_details: agency, upgrades, cryptology, operatives, networks,
operations. Unknown stays unknown, and a list that is cut says so."""
import math
import re

from _builders_intel4 import (DEFINES, call, countries, game_files, intelligence, make_service, save, wire)

AGENCY = 'intelligence_agency={ is_created=yes }'
ONE_OPERATIVE = 'intelligence_agency={ is_created=yes operative={ id={ id=900 type=99 } name="A" } }'
TWO_OPERATIVES = ('intelligence_agency={ is_created=yes operative={ id={ id=900 type=99 } name="A" } '
                  'operative={ id={ id=901 type=99 } name="B" } }')


def strategic(index, *networks):
    return 'strategic_operatives={ strategic_operative={ %d={ %s } } }\n' % (
        index, ' '.join('intel_network={ %s }' % n for n in networks))


def networks(service, **args):
    return [(n['target'], n.get('strength')) for n in intelligence(service, **args).get('networks') or []]


# finding intel4-01
def test_networks_belong_to_the_country_at_that_position_whatever_the_number_of_countries(tmp_path):
    # Spain is the first country (position 0). A block saved under key 1 is the second country's.
    second = strategic(1, 'target="POR" strength=42')
    for n in (2, 4, 5):
        others = countries(*['ENG', 'POR', 'AAA', 'BBB', 'CCC'][:n], body='stability=0.7 ' + AGENCY)
        service = make_service(tmp_path / str(n), save(AGENCY, others, second), game_files())
        assert networks(service) == [], n
        assert networks(service, tag='ENG') == [('POR', 42)], n
    own = make_service(tmp_path / 'own', save(AGENCY, countries('ENG', 'POR', body=AGENCY),
                                               strategic(0, 'target="POR" strength=42')), game_files())
    assert networks(own) == [('POR', 42)] and networks(own, tag='ENG') == []


# finding intel4-02
def test_operation_is_ready_only_when_its_available_rule_holds_and_enough_operatives_are_free(tmp_path):
    net = strategic(0, 'target="ENG" strength=42')
    others = countries('ENG', 'POR')
    rows = {r['key']: r for r in intelligence(make_service(tmp_path / 'a', save(TWO_OPERATIVES, others, net), game_files()))
            ['operations']['available_by_target']['ENG']}
    assert rows['operation_easy']['ready'] == 'yes' and 'not_evaluated' not in rows['operation_easy']
    assert rows['operation_steal_tech']['ready'] == 'yes'
    # available = { always = no }
    assert rows['operation_blocked']['ready'] == 'no' and rows['operation_blocked']['failed'] == ['always = no']
    # The equipment an operation costs is not checked, and the row says so.
    assert rows['operation_costly']['not_evaluated'] == ['equipment']

    # One operative is captured, the other is on the running operation 7: nobody is free.
    agency = ('intelligence_agency={ is_created=yes operative={ id={ id=900 type=99 } name="A" state=captured } '
              'operative={ id={ id=901 type=99 } name="B" operation={ id=7 type=5 } } }')
    running = ('operations={ running={ { id={ id=7 type=5 } type=operation_easy target="ENG" progress=0.5 '
               'operatives={ id={ id=901 type=99 } } } } }')
    section = intelligence(make_service(tmp_path / 'b', save(agency + ' ' + running, others, net), game_files()))
    rows = {r['key']: r for r in section['operations']['available_by_target']['ENG']}
    assert rows['operation_steal_tech']['ready'] == 'no'
    assert rows['operation_steal_tech']['failed'] == ['free operatives 0 < 2 (2 captured or on an operation)']
    assert rows['operation_easy']['ready'] == 'no'


# finding intel4-03
def test_no_upgrade_is_ready_without_an_agency_or_while_another_upgrade_runs(tmp_path):
    def agency(name, block):
        service = make_service(tmp_path / name, save(block, countries('ENG', 'POR')), game_files())
        return intelligence(service, limit=200)['agency']

    idle = agency('idle', 'intelligence_agency={ is_created=yes upgrades={ upgrade_form_department=1 } }')
    assert {r['key']: r['ready'] for r in idle['available_upgrades']}['upgrade_crypto_a'] == 'yes'

    busy = agency('busy', 'intelligence_agency={ is_created=yes upgrades={ upgrade_form_department=1 upgrade_crypto_a=2 } '
                          'upgrade=upgrade_crypto_a upgrade_progress=12.5 }')
    assert busy['upgrade_in_progress']['key'] == 'upgrade_crypto_a'
    rows = {r['key']: r for r in busy['available_upgrades']}
    assert 'upgrade_crypto_a' not in rows
    assert {r['ready'] for r in rows.values()} == {'no'}
    assert rows['upgrade_u01']['failed'] == ['another upgrade is in progress (upgrade_crypto_a)']

    absent = agency('absent', 'intelligence_agency={ is_created=no }')
    assert absent['is_created'] is False
    assert {r['ready'] for r in absent['available_upgrades']} == {'no'}
    assert absent['available_upgrades'][0]['failed'][0] == 'the agency is not created'

    # Whether the agency exists is not saved: the upgrades are unknown, not ready.
    unsaved = agency('unsaved', 'intelligence_agency={ name="Agency" }')
    row = next(r for r in unsaved['available_upgrades'] if r['key'] == 'upgrade_u01')
    assert row['ready'] == 'unknown' and row['unknown'] == ['is_created is not saved for this agency']


# finding intel4-04
def test_upgrade_and_operation_lists_follow_limit_and_say_when_they_are_cut(tmp_path):
    tags = ['ENG', 'POR', 'AAA', 'BBB', 'CCC', 'DDD', 'EEE', 'FFF']
    nets = strategic(0, *['target="%s" strength=%d' % (t, 40 + i) for i, t in enumerate(tags)])
    service = make_service(tmp_path, save(ONE_OPERATIVE, countries(*tags), nets), game_files())

    def answer(**args):
        full = wire(service, 'hoi4_get_country_details', fields=['intelligence'], **args)
        section = full['data']['sections']['intelligence']
        cut = {x['path'].split('intelligence.')[1]: (x['returned'], x['total']) for x in full['data'].get('lists_cut', [])}
        return section, cut

    section, cut = answer()                                    # default limit 10: 25 upgrades, 8 targets
    assert len(section['agency']['available_upgrades']) == 10
    assert section['agency']['available_upgrades_cut'] == dict(total=25, returned=10, truncated=True)
    assert cut['agency.available_upgrades'] == (10, 25)          # named by the list that was cut
    assert list(section['operations']['available_by_target']) == tags

    section, cut = answer(limit=200)
    assert len(section['agency']['available_upgrades']) == 25 and 'available_upgrades_cut' not in section['agency']
    assert list(section['operations']['available_by_target']) == tags and not cut

    section, cut = answer(limit=1)
    assert len(section['agency']['available_upgrades']) == 1
    assert list(section['operations']['available_by_target']) == ['ENG']
    assert len(section['operations']['available_by_target']['ENG']) == 1
    assert cut['operations.available_by_target_cut'] == (1, 8)
    assert cut['operations.available_by_target_rows_cut.ENG'][0] == 1
    assert cut['operations.available_by_target_rows_cut.ENG'][1] > 1


# finding intel4-05
def test_cipher_figures_are_unknown_when_a_completed_upgrade_cannot_be_read(tmp_path):
    spr = ('intelligence_agency={ is_created=yes upgrades={ upgrade_form_department=1 upgrade_crypto_a=2 } '
           'cryptology={ targets={ target={ target="ENG" amount=6000 decryption=yes } } } }')
    eng = ' ENG={ stability=0.7 intelligence_agency={ is_created=yes upgrades={ %s=2 } } }\n POR={ stability=0.6 }\n'

    # With the definitions: strength 1 + 1 + 1, power 50 + 25, 20000 + 3 x 1000 points; ENG 2 and 22000.
    crypto = intelligence(make_service(tmp_path / 'read', save(spr, eng % 'upgrade_crypto_a'), game_files()))['cryptology']
    target = crypto['targets'][0]
    assert (crypto['crypto_strength'], crypto['crypto_points'], crypto['decryption_power']) == (3, 23000, 75)
    assert (target['target_crypto_strength'], target['target_crypto_points'], target['progress_pct']) == (2, 22000, 27.3)
    assert 'note' not in crypto

    # Without game files nothing says what the completed upgrades give.
    section = intelligence(make_service(tmp_path / 'nogame', save(spr, eng % 'upgrade_crypto_a'), None))
    crypto, target = section['cryptology'], section['cryptology']['targets'][0]
    assert crypto['crypto_department_formed'] is True          # the saved key itself names the department
    assert not {'crypto_strength', 'crypto_points', 'decryption_power'} & set(crypto)
    assert target['progress_points'] == 6000
    assert not {'target_crypto_strength', 'target_crypto_points', 'progress_pct', 'estimated_days_left'} & set(target)
    assert 'game files were not read' in crypto['note'] and 'summed from completed upgrades' not in section['evidence']

    # With game files, but the target completed an upgrade they do not define: its figures are unknown.
    crypto = intelligence(make_service(tmp_path / 'mod', save(spr, eng % 'upgrade_from_a_mod'), game_files()))['cryptology']
    target = crypto['targets'][0]
    assert crypto['crypto_points'] == 23000
    assert not {'target_crypto_strength', 'target_crypto_points', 'progress_pct'} & set(target)
    assert 'upgrade_from_a_mod' in crypto['note']


# finding intel4-06
def test_operative_mission_saved_as_a_block_is_read(tmp_path):
    agency = ('intelligence_agency={ is_created=yes '
              'operative={ id={ id=900 type=99 } name="Agent A" state=free mission={ build_intel_network={ target="POR" } } } '
              'operative={ id={ id=901 type=99 } name="Agent B" state=free mission=quiet_network } }')
    operatives = {o['name']: o for o in intelligence(make_service(tmp_path, save(agency)))['operatives']['active']}
    assert (operatives['Agent A']['mission'], operatives['Agent A']['mission_target']) == ('build_intel_network', 'POR')
    assert operatives['Agent B']['mission'] == 'quiet_network' and 'mission_target' not in operatives['Agent B']


# finding intel4-07
def test_intel_tokens_and_operations_are_reported_without_an_agency_block(tmp_path):
    # country/intel is keyed by the 1-based position in root/countries: 1 = SPR (itself), 2 = POR.
    rest = ('intel={ 1={ intel={ 10 20 30 40 } } 2={ intel={ 1 2 3 4 } } } '
            'tokens={ operation_assets={ POR={ tokens={ token_embassy } } } } '
            'operations={ finished={ operation_coup={ POR 2 } } }')
    section = intelligence(make_service(tmp_path / 'rest', save(rest, countries('POR'))))
    assert section['layout_present'] is True and 'agency' not in section and 'cryptology' not in section
    assert 'no intelligence_agency block' in section['note']
    assert [r['tag'] for r in section['intel_on_countries']['items']] == ['POR']
    assert list(section['tokens']) == ['POR']
    assert [(r['type'], r['target'], r['times_completed']) for r in section['operations']['finished']] == [('operation_coup', 'POR', 2)]

    nothing = intelligence(make_service(tmp_path / 'nothing', save('', countries('POR'))))
    assert nothing == dict(layout_present=False, note='The save has no intelligence_agency block for this country.')


# finding intel4-11
def test_intelligence_commander_and_character_readers_run_on_one_save(tmp_path):
    # One save with every block these readers use, so each of them is executed at least once by the suite.
    spr = ('intelligence_agency={ is_created=yes name="SIM" defense=1.5 usable_operative_slots=2 max_operative_count=3 '
           ' upgrades={ upgrade_form_department=1 } upgrade=upgrade_crypto_a upgrade_progress=3 '
           ' operative={ id={ id=900 type=99 } name="Agent A" skill=2 traits={ operative_tough } nationalities={ SPR } state=free } '
           ' recruitment={ recruitable_operatives={ { id={ id=950 type=99 } name="Recruit" skill=1 } } } '
           ' cryptology={ targets={ target={ target="ENG" amount=5000 decryption=yes } } } } '
           'tokens={ operation_assets={ ENG={ tokens={ token_embassy } } } } '
           'operations={ running={ { id={ id=7 type=5 } type=operation_easy target="ENG" progress=0.5 } } '
           ' finished={ operation_coup={ ENG 1 } } } '
           'intel={ 2={ intel={ 5 6 7 8 } } } '
           'characters={ character_status={ character={ id=1 type=90 } unit_leader=yes } } '
           'theatres={ theatre={ name="West" orders_group={ name="1st Army" leader={ id=8 type=60 } } } } '
           'units={ division={ id={ id=1 type=51 } location=100 } fleet={ name="Home Fleet" leader={ id=9 type=61 } } }')
    people = ('character_manager={ database={\n'
              ' character={ id={ id=1 type=90 } token="SPR_franco" name="Franco" country="SPR" '
              'country_leaders={ country_leader={ traits={ dictator } } } field_marshal={ id={ id=7 type=60 } skill=4 planning_skill=5 } }\n'
              ' character={ id={ id=2 type=90 } token="SPR_mola" name="Mola" country="SPR" corps_commander={ id={ id=8 type=60 } skill=2 traits={ trickster } } }\n'
              ' character={ id={ id=3 type=90 } token="SPR_admiral" name="Admiral" country="SPR" navy_leader={ id={ id=9 type=61 } skill=1 maneuvering_skill=4 coordination_skill=2 } }\n'
              '} }\n')
    net = strategic(0, 'target="ENG" strength=42.26 states={ 2 } units={ id={ id=900 type=99 } }')
    game = game_files(extra={'common/characters/SPR.txt': 'characters = {\n SPR_franco = { name = "Francisco Franco" field_marshal = { skill = 4 } }\n}\n'})
    service = make_service(tmp_path, save(spr, countries('ENG', 'POR'), net + people), game)

    section = intelligence(service)
    assert section['agency']['name'] == 'SIM' and section['agency']['completed_upgrades_count'] == 1
    assert section['agency']['upgrade_in_progress'] == dict(key='upgrade_crypto_a', name='upgrade_crypto_a', progress_days=3)
    assert section['agency']['operative_slots'] == dict(usable=2, max=3)
    assert section['cryptology']['targets'][0]['progress_pct'] == 25.0       # 5000 of 20000 + 0 x 1000
    assert section['cryptology']['targets'][0]['estimated_days_left'] == 300  # 15000 left at 50 a day
    assert section['operatives']['active'][0]['name'] == 'Agent A'
    assert section['operatives']['recruitable'][0]['name'] == 'Recruit'
    assert section['networks'][0]['strength'] == 42.3 and section['networks'][0]['operatives'] == ['Agent A']
    assert section['tokens']['ENG'][0]['key'] == 'token_embassy'
    assert section['operations']['running'][0]['type'] == 'operation_easy'
    assert section['operations']['finished'][0]['times_completed'] == 1
    assert [r['key'] for r in section['operations']['available_by_target']['ENG'] if r['ready'] == 'yes'][0] == 'operation_easy'
    assert section['intel_on_countries']['items'][0]['tag'] == 'ENG'

    commanders = call(service, 'hoi4_get_country_details', fields=['army'])['sections']['army']['commanders']
    assert [(r['key'], r['assigned']) for r in commanders['field_marshals']] == [('SPR_franco', False)]
    assert [(r['key'], r.get('assigned_to')) for r in commanders['generals']] == [('SPR_mola', '1st Army')]

    theatres = call(service, 'hoi4_get_army_theatres')
    assert re.search(r"'commander': \{'name': 'Mola', 'role': 'corps_commander'", str(theatres))

    found = call(service, 'hoi4_lookup_game_data', query='SPR_franco', kind='character')['items'][0]
    assert found['in_save']['held_by'] == 'SPR'
    assert found['in_save']['roles'] == ['country_leader', 'field_marshal']
    assert found['in_save']['assigned'] is False and found['in_save']['in_unit_leader_roster'] is True


# finding intel4-18
def test_evidence_states_the_crypto_defines_that_were_used(tmp_path):
    spr = 'intelligence_agency={ is_created=yes upgrades={ upgrade_form_department=1 upgrade_crypto_a=2 } }'
    installed = intelligence(make_service(tmp_path / 'installed', save(spr), game_files(defines=DEFINES)))
    assert installed['cryptology']['crypto_points'] == 23000                 # 20000 + 3 x 1000
    assert [int(x) for x in re.findall(r'\((\d+)\)', installed['evidence'])] == [20000, 1000]
    assert 'default' not in installed['evidence']

    # No defines file: the built-in values are used, and the answer says that they are defaults.
    fallback = intelligence(make_service(tmp_path / 'fallback', save(spr), game_files(defines=None)))
    assert fallback['cryptology']['crypto_points'] == 24750                  # 12000 + 3 x 4250
    assert 'NIntel.CRYPTO_BASE_CRYPTO_POINTS_NEEDED (12000, the built-in default' in fallback['evidence']
    assert 'NIntel.CRYPTO_POINTS_NEEDED_PER_STRENGTH (4250, the built-in default' in fallback['evidence']


# finding intel4-20
def test_unsaved_network_strength_and_operation_counts_stay_unknown(tmp_path):
    agency = 'intelligence_agency={ is_created=yes operative={ id={ id=900 type=99 } name="Agent A" skill=2 } }'
    others = countries('ENG', 'POR')
    game = game_files(operations='operation_steal_tech = { days = 60 network_strength = 30 operatives = 1 }\n')

    saved = intelligence(make_service(tmp_path / 'saved', save(agency, others, strategic(0, 'target="ENG" strength=42.26')), game))
    assert saved['networks'][0]['strength'] == 42.3
    assert saved['operations']['available_by_target']['ENG'][0]['ready'] == 'yes'

    # The network is saved without a strength in either layout the reader knows.
    unsaved = intelligence(make_service(tmp_path / 'unsaved', save(agency, others, strategic(0, 'target="ENG" states={ 2 }')), game))
    assert unsaved['networks'][0]['target'] == 'ENG' and 'strength' not in unsaved['networks'][0]
    row = unsaved['operations']['available_by_target']['ENG'][0]
    assert row['ready'] == 'unknown' and row['unknown'] == ['network_strength is not saved (needs 30)'] and 'failed' not in row

    finished = ('operations={ finished={ operation_coup={ ENG "1940.1.1.1" POR } operation_solo={ ENG } '
                'operation_ok={ ENG 2 POR 1 } } }')
    rows = intelligence(make_service(tmp_path / 'finished', save(agency + ' ' + finished, others), game))['operations']['finished']
    seen = [(r['type'], r['target'], r.get('times_completed')) for r in rows]
    assert seen == [('operation_coup', 'ENG', None), ('operation_coup', 'POR', None), ('operation_solo', 'ENG', None),
                    ('operation_ok', 'ENG', 2), ('operation_ok', 'POR', 1)]
    assert rows[0]['saved_value'] == '1940.1.1.1'               # not a count: kept as saved, not counted as 1

    # Decryption progress the save does not hold is not 0 points.
    target = 'intelligence_agency={ is_created=yes cryptology={ targets={ target={ target="ENG" decryption=yes } } } }'
    row = intelligence(make_service(tmp_path / 'progress', save(target, others), game))['cryptology']['targets'][0]
    assert row['target_crypto_points'] == 20000 and 'progress_points' not in row and 'progress_pct' not in row


# finding intel4-22
def test_fractional_upgrade_values_are_summed_not_cut_per_level(tmp_path):
    spr = ('intelligence_agency={ is_created=yes upgrades={ upgrade_form_department=1 upgrade_crypto_a=2 } '
           'cryptology={ targets={ target={ target="ENG" amount=6000 decryption=yes } } } }')

    def cryptology(name, department, first, second):
        upgrades = ('branch_crypto = {\n upgrade_form_department = { level = { modifier = { crypto_department_enabled = 1 %s } } }\n'
                    ' upgrade_crypto_a = { level = { modifier = { decryption_power = %s } } level = { modifier = { decryption_power = %s } } }\n}\n'
                    ) % (department, first, second)
        service = make_service(tmp_path / name, save(spr, countries('ENG')), game_files(upgrades=upgrades, defines=None))
        return intelligence(service)['cryptology']

    assert cryptology('mixed', 'decryption_power = 50', 25.5, 0.5)['decryption_power'] == 76
    assert cryptology('odd', 'decryption_power = 50', 25.5, 0.25)['decryption_power'] == 75.75

    small = cryptology('small', '', 0.5, 0.5)                   # two levels of 0.5 are a power of 1, not 0
    assert small['decryption_power'] == 1
    target = small['targets'][0]
    assert target['active'] is True and target['target_crypto_points'] == 12000
    assert target['estimated_days_left'] == math.ceil((12000 - 6000) / 1.0)
