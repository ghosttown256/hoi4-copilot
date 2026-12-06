"""Territory and occupation sections of hoi4_get_country_details: every cut list says so (in the section and in
data.lists_cut), limit bounds the states inside an occupied territory, and nothing is said about a block the
save does not hold."""
from hoi4_copilot.present import Presenter

from _builders_intel3 import call, details, game, save, service

OCCUPIED_STATE = ('{ owner="%s" controller="SPR" state_category=large_town buildings={ arms_factory={ level=2 } industrial_complex={ level=3 } '
                  'dockyard={ level=1 } infrastructure={ level=3 } } manpower_pool={ available=1200 locked=200 total=1400000 } '
                  'resistance={ resistance=12.345 compliance=33.21 } }')


def occupier(tmp_path, sizes):
    """SPR occupying `sizes` = [(tag, number of states)], every state with a name of ordinary length."""
    total = sum(n for _, n in sizes)
    names = ''.join(f' STATE_{i}: "Oblast Number {i}"\n' for i in range(1, total + 1))
    states = occupied = ''
    first = 1
    for tag, n in sizes:
        ids = range(first, first + n)
        first += n
        states += ''.join(f' {s}={OCCUPIED_STATE % tag}\n' for s in ids)
        occupied += f'{tag}={{ states={{ {" ".join(map(str, ids))} }} compliance=20 resistance=30 strength_ratio=0 }} '
    spr = 'occupation_status={ default_law=civilian_oversight occupation={ ' + occupied + '} }'
    return service(tmp_path, save(states, spr=spr), game(tmp_path, loc=names, rules=False))


def occupation_through_presenter(svc, **args):
    wire, _, is_error = Presenter(svc, budget=36000).call('hoi4_get_country_details', dict(fields=['occupation'], **args))
    assert not is_error, wire.get('error')
    return wire['data']['sections']['occupation']['territories']['items']


# finding intel3-05
def test_cut_core_decisions_are_marked_and_core_via_keeps_every_state(tmp_path):
    # Nine coring decisions, each ready for one of nine owned non-core states.
    decisions = 'SPR_cat = {\n' + ''.join(
        ' SPR_core_%d = { available = { FROM = { compliance > 35 } } targets = { %d } cost = 40 remove_effect = { FROM = { add_core_of = ROOT } } }\n' % (i, i)
        for i in range(1, 10)) + '}\n'
    states = '\n'.join(' %d={ owner="SPR" resistance={ compliance=50 } manpower_pool={ total=%d } }' % (i, 1000 * i) for i in range(1, 10))
    svc = service(tmp_path, save(states, spr='cores={ 100 }'), game(tmp_path, {'common/decisions/SPR.txt': decisions}))
    full = details(svc, 'territory', limit=50)
    assert len(full['core_decisions']) == 9 and full['core_decisions_count'] == 9 and not full.get('truncated_lists')
    answer = call(svc, 'hoi4_get_country_details', fields=['territory'], limit=4)
    cut = answer['data']['sections']['territory']
    assert len(cut['core_decisions']) == 4 and cut['core_decisions_count'] == 9
    assert 'core_decisions' in cut['truncated_lists']
    assert dict(path='sections.territory.core_decisions', returned=4, total=9) in answer['data']['lists_cut']
    # core_via is built from all nine decisions, not from the rows shown.
    via = {s['id']: s.get('core_via') for s in details(svc, 'territory', limit=9)['non_core_owned']['items']}
    assert via == {i: ['SPR_core_%d' % i] for i in range(1, 10)}
    assert all(s.get('core_via') for s in cut['non_core_owned']['items'])


# finding intel3-21
def test_cut_territory_lists_reach_lists_cut_and_the_note(tmp_path):
    # SPR owns states 1-5 (all cores), has three cores it does not own and three claims.
    states = '\n'.join(f' {i}={{ owner="SPR" }}' for i in range(1, 6)) + '\n 20={ owner="ENG" }\n 21={ owner="ENG" }'
    svc = service(tmp_path, save(states, spr='cores={ 1 2 3 4 5 20 21 100 } claims={ 30 31 32 }', others=' ENG={ }'))
    answer = call(svc, 'hoi4_get_country_details', fields=['territory'], limit=2)
    territory = answer['data']['sections']['territory']
    assert territory['truncated_lists'] == ['core_owned', 'cores_not_owned', 'claims']
    cut = {c['path']: (c['returned'], c['total']) for c in answer['data']['lists_cut']}
    assert cut == {'sections.territory.core_owned': (2, 5), 'sections.territory.cores_not_owned': (2, 3), 'sections.territory.claims': (2, 3)}
    assert any('lists were cut' in n for n in answer['notes'])
    # Nothing is cut: no entry and no note.
    whole = call(svc, 'hoi4_get_country_details', fields=['territory'], limit=10)
    assert not whole['data'].get('lists_cut') and not whole['data']['sections']['territory'].get('truncated_lists')


# finding intel2-04
def test_every_occupied_territory_is_reachable_within_the_response_budget(tmp_path):
    sizes = [('SOV', 190), ('FRA', 40), ('POL', 25), ('YUG', 20), ('GRE', 15), ('HOL', 10), ('BEL', 8), ('DEN', 5)]
    svc = occupier(tmp_path / 'many', sizes)
    seen = {limit: occupation_through_presenter(svc, **({} if limit is None else {'limit': limit})) for limit in (None, 3, 8, 200)}
    # All eight territories, with their summary, at the default limit and above; asking for more never returns fewer.
    for limit in (None, 8, 200):
        assert [t['tag'] for t in seen[limit]] == [tag for tag, _ in sizes], limit
        assert [t['state_count'] for t in seen[limit]] == [n for _, n in sizes]
    assert len(seen[8]) >= len(seen[3]) == 3
    # One territory of 300 states still answers at limit 1.
    alone = occupation_through_presenter(occupier(tmp_path / 'one', [('SOV', 300)]), limit=1)
    assert alone[0]['state_count'] == 300 and alone[0]['states']['returned'] == 1


# finding intel3-18
def test_limit_bounds_the_states_listed_inside_an_occupied_territory(tmp_path):
    svc = occupier(tmp_path / 'forty', [('SOV', 40)])
    answer = call(svc, 'hoi4_get_country_details', fields=['occupation'], limit=3)
    territory = answer['data']['sections']['occupation']['territories']['items'][0]
    assert territory['state_count'] == 40 and territory['factories_in_states'] == {'mil': 80, 'civ': 120, 'dock': 40}   # totals over all 40
    states = territory['states']
    assert (len(states['items']), states['returned'], states['total'], states['truncated']) == (3, 3, 40, True)
    assert any(c['path'].endswith('territories.items[*].states') and c['total'] == 40 for c in answer['data']['lists_cut'])
    # A large occupied country answers within the default budget without the caller narrowing anything.
    assert occupation_through_presenter(occupier(tmp_path / 'large', [('SOV', 260)]))[0]['state_count'] == 260


# finding intel2-14
def test_no_garrison_statement_for_a_country_without_an_occupation_block(tmp_path):
    occupying = 'occupation_status={ default_law=civilian_oversight occupation={ FRA={ states={ 2 } compliance=20 resistance=30 strength_ratio=0 } } }'
    svc = service(tmp_path, save(' 1={ owner="SPR" }\n 2={ owner="FRA" controller="SPR" }', spr=occupying, others=' FRA={ }\n POR={ }'))
    # The block exists and names no template: the note has a basis in the save.
    with_block = details(svc, 'occupation')
    assert with_block['layout_present'] is True and 'default garrison' in with_block['garrison_template_note']
    without = details(svc, 'occupation', tag='POR')
    assert without['layout_present'] is False and not without.get('garrison_template_note')
