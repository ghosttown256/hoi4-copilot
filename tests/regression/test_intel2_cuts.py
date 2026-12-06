"""Lists that are cut say so: political power lines, opinions, sea regions, focuses, commanders,
faction members and subjects carry a total and a truncated flag, and data.lists_cut names them."""
import json

from _builders_intel2 import WAR_WITH_ENG, country, cut_paths, dominance, game, ok, save, section, service, wire

DEFINES = 'NDefines = {\n\nNPolitics = {\n\tBASE_POLITICAL_POWER_INCREASE = 2,\n},\n}\n'
MODIFIERS = ('gain_focus = { political_power_gain = -1 }\n'
             'stability_good_modifier = { political_power_factor = 0.2 }\n'
             'stability_bad_modifier = { political_power_factor = -0.2 }\n')


def power_service(tmp_path, ideas=30):
    """A country with `ideas` spirits of +0.1 political power each, low stability and a running focus."""
    keys = [f'idea_{i:02d}' for i in range(ideas)]
    g = game(tmp_path, files={
        'common/defines/00_defines.lua': DEFINES,
        'common/modifiers/m.txt': MODIFIERS,
        'common/ideas/i.txt': 'ideas = { country = { ' + ' '.join(f'{k} = {{ modifier = {{ political_power_gain = 0.1 }} }}' for k in keys) + ' } }\n'})
    text = save(country(ideas=' '.join(keys), stability=0.3, body='focus={ current="test_focus" progress=12 }'))
    return service(tmp_path, text, g)


def by_formula(power, with_rest=True):
    """The section's own formula over the rows shown, plus the summed rows that were left out."""
    total = lambda kind: (sum(l['value'] for l in power['lines'] if l['modifier'] == kind)
                          + (power.get('lines_not_shown', {}).get(kind, 0) if with_rest else 0))
    return round((power['base'] + total('political_power_gain')) * (1 + total('political_power_factor')) - total('political_power_cost'), 3)


# finding intel2-06
def test_political_power_lines_that_are_cut_carry_total_and_flag(tmp_path):
    power = section(power_service(tmp_path), 'political_power', limit=10)
    assert len(power['lines']) == 20
    assert (power['lines_total'], power['lines_returned'], power['lines_truncated']) == (32, 20, True)
    # The line that moves the total most is kept, wherever it stood in the list.
    assert 'focus in progress' in {l['source'] for l in power['lines']}


# finding intel1-06
def test_political_power_shown_lines_plus_the_rest_give_the_daily_estimate(tmp_path):
    power = section(power_service(tmp_path), 'political_power', limit=5)
    assert by_formula(power, with_rest=False) != power['daily_estimate']      # the rows shown alone do not add up
    assert by_formula(power) == power['daily_estimate']
    assert set(power['lines_not_shown']) <= {'political_power_gain', 'political_power_factor', 'political_power_cost'}


# finding ingredients-07
def test_political_power_cut_reaches_lists_cut_and_the_note(tmp_path):
    out = wire(power_service(tmp_path), 'hoi4_get_country_details', fields=['political_power'])
    assert any(p.endswith('political_power.lines') for p in cut_paths(out)), out['data'].get('lists_cut')
    assert any('lists were cut' in n for n in out['notes'])


# finding invariants-10
def test_political_power_lines_reproduce_the_daily_estimate_at_every_limit(tmp_path):
    svc = power_service(tmp_path)
    for limit in (1, 10, 25, 31):
        power = section(svc, 'political_power', limit=limit)
        assert len(power['lines']) == max(limit, 20) and by_formula(power) == power['daily_estimate'], limit
    whole = section(svc, 'political_power', limit=50)
    assert len(whole['lines']) == 32 and by_formula(whole, with_rest=False) == whole['daily_estimate']
    assert not [k for k in whole if k.startswith('lines_')]
    assert {l['source'] for l in whole['lines']} == {'idea', 'stability', 'focus in progress'}


def opinion_save(others=20, modifiers=8):
    rows = ''
    for i in range(others):
        saved = ' '.join(f'opinion={{ modifier="m{k}" value={k} }}' for k in range(modifiers))
        rows += country(f'C{i:02d}', f'diplomacy={{ active_relations={{ SPR={{ cached_sum={i * 5 - 40} {saved} }} }} }}')
    return save(country(body='diplomacy={ active_relations={ } }') + rows)


# finding intel2-01
def test_opinions_cut_is_flagged_and_modifiers_are_the_largest_with_a_count(tmp_path):
    out = wire(service(tmp_path, opinion_save()), 'hoi4_get_country_details', fields=['diplomacy'], limit=10)
    opinions = out['data']['sections']['diplomacy']['opinions']
    assert (len(opinions['items']), opinions['total'], opinions['returned'], opinions['truncated']) == (10, 20, 10, True)
    assert any(p.endswith('diplomacy.opinions') for p in cut_paths(out))
    assert any('lists were cut' in n for n in out['notes'])
    row = opinions['items'][0]
    assert [m['modifier'] for m in row['their_modifiers']] == ['m7', 'm6', 'm5', 'm4', 'm3']
    assert (row['their_modifiers_total'], row['their_modifiers_truncated']) == (8, True)
    assert 'five largest' in opinions['evidence']


def sea_save(regions):
    rows = ' '.join(f'{i}={{ {dominance(("ENG", 100 * i, 0.5), ("SPR", 50, 0.2))} }}' for i in range(1, regions + 1))
    return save(country(body=f'diplomacy={{ active_relations={{ {WAR_WITH_ENG} }} }}') + country('ENG', party='democratic'),
                root=f'region={{ {rows} }}')


# finding intel2-02
def test_sea_control_default_call_says_regions_were_cut_and_how_they_are_ordered(tmp_path):
    out = wire(service(tmp_path, sea_save(14)), 'hoi4_get_sea_control')
    data = out['data']
    assert (len(data['regions']), data['total'], data['returned'], data['truncated']) == (8, 14, 8, True)
    assert cut_paths(out) == ['regions'] and any('lists were cut' in n for n in out['notes'])
    assert 'ordered by the enemy' in data['evidence']
    # Highest enemy share first: with equal own points that is the region with most enemy points.
    assert data['regions'][0]['id'] == 14


# finding tolerance-11
def test_sea_control_explicit_limit_is_flagged_and_an_uncut_answer_is_not(tmp_path):
    svc = service(tmp_path, sea_save(10))
    one = ok(svc, 'hoi4_get_sea_control', limit=1)
    assert (len(one['data']['regions']), one['data']['total'], one['data']['truncated']) == (1, 10, True)
    assert one['data']['lists_cut'] == [dict(path='regions', returned=1, total=10)]
    full = ok(svc, 'hoi4_get_sea_control', limit=30)
    assert len(full['data']['regions']) == 10 and 'truncated' not in full['data'] and 'lists_cut' not in full['data']


# finding claims1-07
def test_focus_list_cut_is_flagged_like_every_other_cut_list(tmp_path):
    focuses = ['focus_tree = {', ' id = spanish_focus', ' focus = { id = SPA_a cost = 10 x = 1 y = 0 }']
    focuses += [f' focus = {{ id = SPA_x{i:02d} cost = 5 x = {i} y = 1 prerequisite = {{ focus = SPA_a }} }}' for i in range(40)]
    g = game(tmp_path, files={'common/national_focus/spain.txt': '\n'.join(focuses) + '\n}\n',
                              'common/decisions/categories/c.txt': ''})
    text = save(country(body='focus_tree=spanish_focus original_tag="SPR" focus={ completed="SPA_a" } units={ } production={ }'))
    out = wire(service(tmp_path, text, g), 'hoi4_get_available_actions')
    focus = out['data']['focuses']
    assert (len(focus['available']), focus['available_total'], focus['available_returned'], focus['available_truncated']) == (12, 40, 12, True)
    assert 'focuses.available' in cut_paths(out) and any('lists were cut' in n for n in out['notes'])


def commanders_save(marshals=4, generals=12, members=''):
    rows = ''.join(
        f' character={{ id={{ id={100 + i} type=75 }} country="SPR" token="SPR_gen_{i}" name="Gen {i}" '
        f'corps_commander={{ id={{ id={500 + i} type=47 }} skill={i % 5 + 1} attack_skill=1 defense_skill=1 planning_skill=1 logistics_skill=1 }} }}\n'
        for i in range(generals))
    rows += ''.join(
        f' character={{ id={{ id={200 + i} type=75 }} country="SPR" token="SPR_fm_{i}" name="FM {i}" '
        f'field_marshal={{ id={{ id={600 + i} type=47 }} skill={i + 1} attack_skill=1 defense_skill=1 planning_skill=1 logistics_skill=1 }} }}\n'
        for i in range(marshals))
    root = 'character_manager={ database={\n' + rows + '} }\n'
    if members:
        root += f'faction={{ name="Synthetic Axis" members={{ {members} }} }}\n'
    return save(country(body='units={ }') + country('POR'), root=root)


# finding intel2-15
def test_commanders_and_faction_members_cut_reach_lists_cut(tmp_path):
    members = '"SPR" "POR" ' + ' '.join(f'"M{i:02d}"' for i in range(18))
    svc = service(tmp_path, commanders_save(members=members))
    army = ok(svc, 'hoi4_get_country_details', fields=['army'], limit=2)
    cmd = army['data']['sections']['army']['commanders']
    assert (len(cmd['field_marshals']), cmd['field_marshals_total'], cmd['field_marshals_returned'], cmd['field_marshals_truncated']) == (2, 4, 2, True)
    assert (len(cmd['generals']), cmd['generals_total'], cmd['generals_returned'], cmd['generals_truncated']) == (2, 12, 2, True)
    assert {p.rsplit('.', 1)[-1] for p in cut_paths(army)} >= {'field_marshals', 'generals'}
    # Faction members: at least 15 are listed; above that the list follows limit.
    low = ok(svc, 'hoi4_get_country_details', fields=['diplomacy'], limit=5)
    faction = low['data']['sections']['diplomacy']['faction']
    assert (len(faction['members']), faction['members_count'], faction['members_total'], faction['members_truncated']) == (15, 20, 20, True)
    assert any(p.endswith('faction.members') for p in cut_paths(low))
    high = ok(svc, 'hoi4_get_country_details', fields=['diplomacy'], limit=50)
    assert len(high['data']['sections']['diplomacy']['faction']['members']) == 20
    assert 'members_truncated' not in high['data']['sections']['diplomacy']['faction']


LEGEND = 'each value is the cumulative change of the autonomy score'


def overlord_service(tmp_path, subjects=32):
    tags = [f'S{i:02d}' for i in range(subjects)]
    effects = ' '.join(f'effect={{ desc="AUTONOMY_EFFECT_{k}" value={v} date="1939.9.1.1" }}' for k, v in (('X', -120.5), ('Y', 33.25), ('Z', -10.0)))
    relations = ' '.join(f'{t}={{ puppet={{ first="SPR" second="{t}" autonomy_state="autonomy_colony" freedom_level=0.4 start_date="1936.1.1.12" }} cached_sum=50 }}' for t in tags)
    rows = ''.join(country(t, f'diplomacy={{ autonomy_state={{ current_state="autonomy_dominion" prev_state="autonomy_colony" '
                              f'next_state="autonomy_free" progress=3488.5 {effects} }} }}', party='democratic') for t in tags)
    names = {t: f'Subject Country {t}' for t in tags}
    names.update(AUTONOMY_EFFECT_X='Lend-lease from overlord', AUTONOMY_EFFECT_Y='Subject is at war', AUTONOMY_EFFECT_Z='Built in subject')
    return service(tmp_path, save(country(body=f'diplomacy={{ active_relations={{ {relations} }} }}') + rows), game(tmp_path, names=names))


# finding intel2-07
def test_diplomacy_subjects_follow_limit_and_state_the_autonomy_legend_once(tmp_path):
    svc = overlord_service(tmp_path)
    one = ok(svc, 'hoi4_get_country_details', fields=['diplomacy'], limit=3)
    dip = one['data']['sections']['diplomacy']
    assert (len(dip['subjects']), dip['subjects_total'], dip['subjects_returned'], dip['subjects_truncated']) == (3, 32, 3, True)
    assert any(p.endswith('diplomacy.subjects') for p in cut_paths(one))
    assert json.dumps(one['data'], ensure_ascii=False).count(LEGEND) == 1 and LEGEND in dip['autonomy_effects_note']
    assert dip['subjects'][0]['autonomy']['effects_total'] == -97.25          # the figures stay on the row
    # An overlord with many subjects gets an answer through the MCP layer, not RESPONSE_TOO_LARGE.
    assert wire(svc, 'hoi4_get_country_details', fields=['diplomacy'])['success']
    # The subjects tool still gets every row in full.
    subjects = ok(svc, 'hoi4_get_subjects', limit=40)['data']
    # ... and the legend once for the whole answer, not on each of the 32 rows.
    assert subjects['subject_count'] == 32 and LEGEND in subjects['autonomy_notes']['effects_note']
    assert json.dumps(subjects, ensure_ascii=False).count(LEGEND) == 1
