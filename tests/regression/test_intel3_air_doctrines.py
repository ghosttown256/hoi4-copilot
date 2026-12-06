"""Air region balance, doctrines and Officer Corps spirits: what the save does not hold is unknown (never 0,
"ready" or "inactive"), cut texts and lists are flagged, and a saved track sits under its own track."""
import pytest

from _builders_intel3 import call, details, game, save, service


def wing(i, planes, region, superiority=None):
    saved = '' if superiority is None else f'effective_air_superiority={superiority} effective_planes_count={planes} '
    return (f'air_wings={{ id={{ id={i} type=69 }} name="W{i}" count={planes} mission={{ active=yes effectiveness=0.9 executing_mission=air_superiority '
            f'strategic_region={region} {saved}}} equipment={{ equipment={{ id={{ id=80 type=70 }} amount={planes} }} }} }}')


def strategic_air(**wings):
    return 'strategic_air={ ' + ' '.join(f'{tag}={{ air_wing_pool={{ definition=fighter air_base={{ id=1 type=65 }} {w} }} }}' for tag, w in wings.items()) + ' }\n'


def region(svc, rid):
    return next(r for r in call(svc, 'hoi4_get_air_force')['data']['sections']['air']['region_balance'] if r['id'] == rid)


AT_WAR = 'ENG={ war_relation={ first="SPR" second="ENG" } }'

# One grand doctrine with an infantry and an armor track; finishing the armor track adds a battalion row.
DOCTRINES = {
    'common/doctrines/grand_doctrines/land.txt': ('mobile = { folder = land name = GD_MOBILE xp_cost = 100 xp_type = army tracks = { infantry armor } '
                                                  'milestones = { { army_org = 5 } { additional_brigade_column_size = 1 } } }\n'),
    'common/doctrines/tracks/t.txt': 'infantry = { name = TRACK_INF }\narmor = { name = TRACK_ARM }\n',
    'common/doctrines/subdoctrines/land/a.txt': ('inf_a = { track = infantry name = SUB_INF_A xp_cost = 100 rewards = { r1 = { mastery = 50 x = 1 } r2 = { mastery = 50 y = 1 } } }\n'
                                                 'inf_b = { track = infantry name = SUB_INF_B rewards = { r1 = { } } }\n'
                                                 'arm_a = { track = armor name = SUB_ARM_A rewards = { r1 = { mastery = 50 z = 1 } r2 = { mastery = 70 w = 1 } } }\n'),
}
DOCTRINE_NAMES = ' GD_MOBILE: "Mobile Warfare"\n TRACK_INF: "Infantry"\n TRACK_ARM: "Armor"\n SUB_INF_A: "Infantry A"\n SUB_INF_B: "Infantry B"\n SUB_ARM_A: "Armor A"\n'
SPIRITS = {
    'common/ideas/e.txt': ('ideas = { economy = { war_economy = { modifier = { consumer_goods_expected_value = 0.2 } } } '
                           'academy_spirit = { best_of_best = { modifier = { army_org = 0.05 } } } '
                           'air_force_spirit = { air_innov = { modifier = { air_accidents_factor = -0.1 } } } }\n'),
    'common/idea_tags/t.txt': 'idea_categories = { academy_spirit = { cost = 20 } air_force_spirit = { cost = 50 } }\n',
}


def doctrine_record(tracks):
    return 'doctrine={ countries={ { folder={ { grand_doctrine="mobile" folder="land" tracks={ ' + tracks + ' } } } country="SPR" } } }'


# finding claims2-12
def test_air_superiority_the_save_does_not_hold_is_unknown_not_zero(tmp_path):
    def balance(own_superiority):
        base = tmp_path / str(own_superiority)
        root = strategic_air(SPR=wing(6, 30, 19, own_superiority), ENG=wing(27, 100, 19, 800))
        text = save(' 1={ owner="SPR" }\n 3={ owner="ENG" }', spr='diplomacy={ active_relations={ %s } }' % AT_WAR, others=' ENG={ }', root=root)
        return region(service(base, text), 19)
    row = balance(200)                                   # a saved value is used
    assert row['own']['superiority'] == 200 and row['friendly_share_pct'] == 20.0
    row = balance(None)                                  # no value saved for the only friendly wing
    assert row['own']['planes'] == 30 and 'superiority' not in row['own'] and row['own']['superiority_unknown_wings'] == 1
    assert row.get('friendly_share_pct') is None and 'unknown' in row['friendly_share_note']
    assert row['enemy']['superiority'] == 800


# finding intel3-17
def test_a_subject_outside_any_faction_flies_on_the_players_side(tmp_path):
    # SPR (in no faction) 100, its puppet POR 100, the enemy ENG 100, all over region 5.
    root = strategic_air(SPR=wing(1, 100, 5, 100), POR=wing(2, 100, 5, 100), ENG=wing(3, 100, 5, 100))
    spr = 'diplomacy={ active_relations={ POR={ puppet={ first="SPR" second="POR" autonomy_state="autonomy_puppet" } } %s } }' % AT_WAR
    por = ' POR={ diplomacy={ active_relations={ ENG={ war_relation={ first="POR" second="ENG" } } } } }'
    states = ' 1={ owner="SPR" }\n 2={ owner="ENG" }\n 3={ owner="POR" }'
    svc = service(tmp_path, save(states, spr=spr, others=' ENG={ }' + por, root=root), game(tmp_path, rules=False))
    assert details(svc, 'diplomacy')['in_faction'] is False
    row = region(svc, 5)
    assert row['own']['superiority'] == 100.0 and row['allied']['superiority'] == 100.0 and row['enemy']['superiority'] == 100.0
    assert row['friendly_share_pct'] == 66.7
    assert 'subjects' in call(svc, 'hoi4_get_air_force')['data']['sections']['air']['evidence']


# finding intel3-20
def test_a_layout_the_save_does_not_hold_gives_no_zero_and_no_statement(tmp_path):
    svc = service(tmp_path / 'a', save(' 1={ owner="SPR" }'), game(tmp_path / 'a', rules=False))
    air = call(svc, 'hoi4_get_air_force', debug=True)['data']['sections']['air']
    assert air['layout_present'] is False and air.get('aircraft_total') is None
    assert air.get('active_mission_wings') is None
    occupation = details(svc, 'occupation', debug=True)
    assert occupation['layout_present'] is False and not occupation.get('garrison_template_note')
    # A territory whose listed states hold no building data: the factory totals are unknown, not 0.
    occupied = 'occupation_status={ default_law=civilian_oversight occupation={ FRA={ states={ 2 55 } } } }'
    text = save(' 1={ owner="SPR" }\n 2={ owner="FRA" controller="SPR" }', spr=occupied, others=' FRA={ }')
    territory = details(service(tmp_path / 'b', text, game(tmp_path / 'b', rules=False)), 'occupation', debug=True)['territories']['items'][0]
    assert all(s.get(k) is None for s in territory['states']['items'] for k in ('mil', 'civ', 'dock'))
    totals = territory.get('factories_in_states')
    assert totals is None or all(v is None for v in totals.values())


# finding intel3-14
def test_a_saved_doctrine_track_is_shown_under_its_own_track(tmp_path):
    def tracks(saved):
        base = tmp_path / str(len(saved))
        svc = service(base, save(' 1={ owner="SPR" }', spr='cores={ 1 }', root=doctrine_record(saved)), game(base, DOCTRINES, DOCTRINE_NAMES, rules=False))
        return {t['track']: t for t in details(svc, 'doctrines')['folders'][0]['tracks']}
    inf_done, arm_open = '{ sub_doctrine="inf_a" rewards=2 mastery=100 }', '{ sub_doctrine="arm_a" rewards=1 mastery=60 }'
    in_order = tracks(inf_done + ' ' + arm_open)
    assert (in_order['Infantry']['key'], in_order['Armor']['key']) == ('inf_a', 'arm_a')
    assert 'saved_position' not in in_order['Infantry'] and 'saved_position' not in in_order['Armor']
    swapped = tracks(arm_open + '  ' + inf_done)
    assert (swapped['Infantry']['key'], swapped['Armor']['key']) == ('inf_a', 'arm_a')
    assert 'saved as track 2' in swapped['Infantry']['saved_position']
    # Infantry is complete (2/2), Armor is not (1/2): the battalion row of the Armor track is not reached.
    assert swapped['Infantry']['milestone_reached'] is True
    assert swapped['Armor']['milestone_adds_battalion_row'] is True and swapped['Armor']['milestone_reached'] is False
    alone = tracks(arm_open)
    assert alone['Armor']['key'] == 'arm_a' and alone['Infantry'].get('key') is None
    assert alone['Infantry']['alternatives'] == ['Infantry A', 'Infantry B']


# finding intel3-15
def test_cut_reward_effects_alternatives_and_trait_blocks_are_flagged(tmp_path):
    effects = ' '.join(f'm{i:02d} = 1.{i:02d}5' for i in range(30))          # 30 effects, 359 characters
    files = {
        'common/doctrines/grand_doctrines/land.txt': 'mobile = { folder = land name = GD_MOBILE xp_cost = 100 xp_type = army tracks = { armor } }\n',
        'common/doctrines/tracks/t.txt': 'armor = { name = TRACK_ARM }\n',
        'common/doctrines/subdoctrines/land/a.txt': ('arm_a = { track = armor name = SUB_ARM_A rewards = { r1 = { mastery = 50 z = 1 } r2 = { mastery = 70 ' + effects + ' } } }\n'
                                                     + ''.join('alt_%02d = { track = armor name = SUB_ALT_%02d rewards = { r1 = { } } }\n' % (i, i) for i in range(10))),
    }
    names = DOCTRINE_NAMES + ''.join(' SUB_ALT_%02d: "Alternative %02d"\n' % (i, i) for i in range(10))
    root = 'doctrine={ countries={ { folder={ { grand_doctrine="mobile" folder="land" tracks={ { sub_doctrine="arm_a" rewards=1 mastery=60 daily_mastery=0.5 } } } } country="SPR" } } }'
    bonuses = ' '.join(f'bonus_{i:02d}=0.{i:02d}5' for i in range(40))
    prod = 'production={ industrial_organisations={ big_mio={ id={ id=2 type=79 } size=3 funds=50 trait={ token=t1 ' + bonuses + ' } } } }'
    svc = service(tmp_path, save(' 1={ owner="SPR" }', spr='cores={ 1 }', root=root, prod=prod), game(tmp_path, files, names, rules=False))
    track = details(svc, 'doctrines', limit=4)['folders'][0]['tracks'][0]
    reward = track['next_reward']
    shown = reward['effects']
    assert reward['effects_truncated'] is True and reward['effects_total'] == 30
    assert len(shown) <= 200 and effects.startswith(shown + ' ')              # whole effects only, none cut inside a value
    assert len(track['alternatives']) == 4 and track['alternatives_total'] == 10
    assert len(details(svc, 'doctrines', limit=10)['folders'][0]['tracks'][0]['alternatives']) == 10
    mio = call(svc, 'hoi4_get_production', include=['mios'])['data']['sections']['production']['military_industrial_organisations']['items'][0]
    trait = mio['traits'][0]
    assert mio['traits_truncated'] is True and len(trait) <= 300
    assert all(part in bonuses.split() or part in ('{', 'token=t1') for part in trait.split())   # ends on a whole bonus


# finding intel3-16
def test_lookup_never_calls_a_doctrine_inactive_from_the_incomplete_fallback(tmp_path):
    def row(svc, key, kind):
        return next(r for r in call(svc, 'hoi4_lookup_game_data', query=key, kind=kind)['data']['items'] if r['key'] == key)
    def svc(name, spr='', root=''):
        return service(tmp_path / name, save(' 1={ owner="SPR" }', spr=spr, root=root), game(tmp_path / name, DOCTRINES, DOCTRINE_NAMES, rules=False))
    # Only the unit-modifier list, which names just the doctrines that carry unit modifiers.
    fallback = svc('fallback', spr='deployment={ unit_modifiers={ { type=grand_doctrine id=mobile } { type=sub_doctrine id=arm_a } } }')
    assert row(fallback, 'arm_a', 'subdoctrine')['active_for_player'] is True
    missing = row(fallback, 'inf_a', 'subdoctrine')
    assert 'active_for_player' not in missing and missing['active_for_player_note'].startswith('unknown')
    # No doctrine data at all.
    assert 'active_for_player' not in row(svc('nothing'), 'mobile', 'grand_doctrine')
    # The save's doctrine record is complete: there a doctrine that is not listed is not active.
    record = svc('record', root=doctrine_record('{ sub_doctrine="inf_a" rewards=1 mastery=60 }'))
    assert row(record, 'inf_a', 'subdoctrine')['active_for_player'] is True
    assert row(record, 'arm_a', 'subdoctrine')['active_for_player'] is False


@pytest.mark.parametrize('experience,army_ready', [('experience_status={ army_experience=25.5 }', 'yes'), ('', 'unknown')],
                         ids=['air-experience-not-saved', 'no-experience-block'])
# finding intel3-04
def test_a_spirit_is_not_ready_when_its_experience_is_not_in_the_save(tmp_path, experience, army_ready):
    svc = service(tmp_path, save(' 1={ owner="SPR" }', spr=experience), game(tmp_path, SPIRITS, rules=False))
    spirits = details(svc, 'spirits')['officer_corps_spirits']
    assert spirits['academy_spirit']['available'][0]['ready'] == army_ready
    air = spirits['air_force_spirit']['available'][0]
    assert air['xp_cost'] == 50 and air['ready'] == 'unknown'
    assert any('air experience is not in the save' in x for x in air['unknown'])


@pytest.mark.parametrize('saved,shown,ready', [('19.94', 19.9, 'no'), ('19.96', 19.9, 'no'), ('20', 20.0, 'yes')])
# finding intel3-19
def test_spirit_cost_is_compared_with_the_saved_experience_not_a_rounded_one(tmp_path, saved, shown, ready):
    svc = service(tmp_path, save(' 1={ owner="SPR" }', spr='experience_status={ army_experience=%s }' % saved), game(tmp_path, SPIRITS, rules=False))
    section = details(svc, 'spirits')
    candidate = section['officer_corps_spirits']['academy_spirit']['available'][0]
    assert section['experience'] == {'army': shown}            # shown cut, never rounded up to the cost
    assert candidate['xp_cost'] == 20 and candidate['ready'] == ready
    if ready == 'no':
        assert candidate['failed'] == [f'army experience {saved} < 20']
