"""hoi4_get_states: free building slots (limit, core split, build-cost note), states without
provinces on the map, and the controlled_by lists."""
import ast
import inspect
import textwrap

from _builders_intel6 import answer, call, make_game, make_service, save_text

from hoi4_copilot.intelligence import Intelligence


def _slot_files(effect=None, infrastructure_max=5):
    files = {
        'common/state_category/c.txt': 'state_categories = { town = { local_building_slots = 4 } }\n',
        'common/buildings/b.txt': (
            'buildings = { arms_factory = { base_cost = 7200 infrastructure_construction_effect = yes level_cap = { shares_slots = yes } } '
            'industrial_complex = { base_cost = 10800 level_cap = { shares_slots = yes } } '
            'infrastructure = { base_cost = 6000 allied_build = yes level_cap = { state_max = %d } } }\n' % infrastructure_max),
        'common/technologies/t.txt': 'technologies = { tech_a = { global_building_slots_factor = 0.5 } }\n',
    }
    if effect is not None:
        files['common/defines/00_defines.lua'] = 'NDefines = {\nNBuildings = {\n\tINFRA_MAX_CONSTRUCTION_COST_EFFECT = %s,\n},\n}\n' % effect
    return files


def _slot_world(root, core, non_core, occupied, cores_block=True):
    """The player owns `core` core states and `non_core` other states and fully occupies `occupied`
    states of another country. Each is a four-slot town with 0-2 factory levels: all have free slots."""
    count = core + non_core + occupied + 1
    game = make_game(root, [[2000 + i for i in range(1, count + 1)]], {i: [2000 + i] for i in range(1, count + 1)},
                     names={i: f'S{i:03d}' for i in range(1, count + 1)}, files=_slot_files())
    states, held = {}, []
    for i in range(1, count):
        owner = 'SPR' if i <= core + non_core else 'POR'
        states[i] = f'owner="{owner}" state_category=town buildings={{ arms_factory={{ level={i % 3} }} infrastructure={{ level=3 }} }}'
        if owner != 'SPR':
            held.append(f'{2000 + i}={{ controller="SPR" }}')
    states[count] = 'owner="ENG" state_category=town'
    cores = 'cores={ ' + ' '.join(map(str, range(1, core + 1))) + ' } ' if cores_block else ''
    player = cores + 'stability=0.5 technology={ technologies={ tech_a={ level=1 } } } production={ general_lines={ } } units={ }'
    save = save_text(states, {'SPR': player, 'POR': 'stability=0.5 units={ }', 'ENG': 'units={ }'}, provinces=' '.join(held))
    return make_service(root, save, game)


# finding intel6-22
def test_building_slots_without_game_files_name_the_game_files_and_no_parameter_is_unused(tmp_path):
    save = save_text({1: 'owner="SPR" state_category=town'}, {'SPR': 'stability=0.35 production={ general_lines={ } } units={}'})
    result = make_service(tmp_path, save).invoke('hoi4_get_states', {'free_slots': True})
    assert not result.get('success') and result['error']['code'] == 'GAME_FILES_UNAVAILABLE', result
    for name in ('_group_extra', 'enemy_pockets'):
        function = inspect.unwrap(getattr(Intelligence, name))
        tree = ast.parse(textwrap.dedent(inspect.getsource(function))).body[0]
        used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        assert [a.arg for a in tree.args.args if a.arg not in used] == [], name


# finding intel6-15, intel5-15
def test_free_slot_states_are_not_called_non_core_when_the_save_has_no_cores_block(tmp_path):
    known = call(_slot_world(tmp_path / 'known', 3, 0, 0), 'hoi4_get_states', free_slots=True)['free_slots']
    assert {s['status'] for s in known['states']} == {'core'}
    svc = _slot_world(tmp_path / 'unknown', 3, 0, 0, cores_block=False)
    territory = call(svc, 'hoi4_get_country_details', fields=['territory'])['sections']['territory']
    assert territory['layout_present'] is False and 'unknown' in territory['evidence']
    unknown = call(svc, 'hoi4_get_states', free_slots=True)['free_slots']
    assert [s['status'] for s in unknown['states']] == ['owned'] * 3
    assert set(unknown['free_by_status']) == {'owned'} and 'cores' in unknown['note']


# finding intel6-11, claims1-17, intel5-18, invariants-11
def test_free_slots_limit_is_the_number_of_states_returned(tmp_path):
    svc = _slot_world(tmp_path / 'small', 20, 1, 1)
    one = call(svc, 'hoi4_get_states', free_slots=True, limit=1)['free_slots']
    assert one['states_with_free_slots'] == 22 and len(one['states']) == 1
    assert (one['total'], one['returned'], one['truncated']) == (22, 1, True)
    fifteen = call(svc, 'hoi4_get_states', free_slots=True, limit=15)['free_slots']
    # One non-core and one occupied state exist: the rows they do not need go to core states.
    assert len(fifteen['states']) == 15 and {s['status'] for s in fifteen['states']} == {'core', 'owned non-core', 'occupied'}
    assert '15 of 22' in fifteen['states_cut'] and 'higher limit' in fifteen['states_cut']
    everything = call(svc, 'hoi4_get_states', free_slots=True, limit=80)['free_slots']
    assert len(everything['states']) == 22 and 'states_cut' not in everything and 'truncated' not in everything
    wire, _ = answer(_slot_world(tmp_path / 'large', 40, 40, 40), 'hoi4_get_states', free_slots=True, limit=200)
    most = wire['data']['free_slots']
    assert most['states_with_free_slots'] == 120 and len(most['states']) == 80
    # At the maximum there is no higher limit to ask for; the hint points at query instead.
    assert 'higher limit' not in most['states_cut'] and 'query' in most['states_cut']
    assert any(row['path'] == 'free_slots' and row['total'] == 120 for row in wire['data']['lists_cut'])


# finding intel6-19
def test_build_cost_note_gives_the_multipliers_of_the_rule_read_from_the_game_files(tmp_path):
    def free_slots(root, effect, infrastructure_max):
        game = make_game(root, [[100, 101]], {1: [100], 2: [101]}, names={1: 'Castile', 2: 'Lisbon'}, files=_slot_files(effect, infrastructure_max))
        states = {1: 'owner="SPR" state_category=town buildings={ arms_factory={ level=2 } infrastructure={ level=3 } }', 2: 'owner="POR"'}
        save = save_text(states, {'SPR': 'stability=0.35 technology={ technologies={ tech_a={ level=1 } } }', 'POR': 'units={}'})
        return call(make_service(root, save, game), 'hoi4_get_states', free_slots=True)['free_slots']
    usual = free_slots(tmp_path / 'usual', '1.0', 5)
    assert usual['build_costs']['infrastructure_speed']['per_level_pct'] == 20.0
    assert [s['construction_speed'] for s in usual['states']] == [1.6] and 'x1.6 at level 3' in usual['build_costs']['note']
    other = free_slots(tmp_path / 'other', '0.5', 10)
    assert other['build_costs']['infrastructure_speed']['formula'] == 'construction speed x (1 + infrastructure x 0.5 / 10)'
    assert other['build_costs']['infrastructure_speed']['per_level_pct'] == 5.0
    assert [s['construction_speed'] for s in other['states']] == [1.15]
    note = other['build_costs']['note']
    assert 'x1.15 at level 3' in note and 'x1.5 at level 10' in note and 'x1.6' not in note and 'x2.0' not in note


# finding intel6-16, intel2-25, intel5-14
def test_state_left_without_provinces_on_the_map_is_still_answered(tmp_path):
    # The third state file lists province 100 again; the map gives it to the state read last,
    # which leaves state 1 with an empty province list.
    files = {f'{sid}-state.txt': 'state={\n id=%d\n provinces={ %d }\n}\n' % (sid, province) for sid, province in ((1, 100), (2, 101), (9, 100))}
    game = make_game(tmp_path, [[100, 101]], {}, names={1: 'Castile', 2: 'Lisbon', 9: 'Later'}, state_files=files)
    save = save_text({1: 'owner="SPR"', 2: 'owner="POR" controller="SPR"'}, {'SPR': 'stability=0.35', 'POR': 'units={}'})
    svc = make_service(tmp_path, save, game)
    assert svc.intel().map.provinces_of == {1: [], 2: [101], 9: [100]}
    assert call(svc, 'hoi4_get_states', query='1')['states'][0]['id'] == 1
    assert [s['id'] for s in call(svc, 'hoi4_get_states', query='2, 1')['states']] == [2, 1]


# finding intel6-21
def test_controlled_by_lists_every_state_the_limit_allows_and_counts_the_rest(tmp_path):
    # States 1-35 are the player's own; 36-45 belong to another country and are held by the player.
    total, own = 45, 35
    game = make_game(tmp_path, [[3000 + i for i in range(1, total + 1)]], {i: [3000 + i] for i in range(1, total + 1)},
                     names={i: f'S{i:03d}' for i in range(1, total + 1)})
    save = save_text({i: f'owner="{"SPR" if i <= own else "ENG"}"' for i in range(1, total + 1)},
                     {'SPR': 'stability=0.35 units={}', 'ENG': 'units={}'},
                     provinces=' '.join(f'{3000 + i}={{ controller="SPR" }}' for i in range(own + 1, total + 1)))
    svc = make_service(tmp_path, save, game)
    full = call(svc, 'hoi4_get_states', controlled_by='SPR', limit=80)
    assert full['controlled_own_state_count'] == own
    assert full['controlled_own'] == [f'S{i:03d}' for i in range(1, own + 1)] and 'controlled_own_cut' not in full
    wire, _ = answer(svc, 'hoi4_get_states', controlled_by='SPR')
    usual = wire['data']
    assert len(usual['controlled_own']) == 30 and all(name.startswith('S') for name in usual['controlled_own'])   # no "+N more" row
    assert usual['controlled_own_cut'] == {'total': own, 'returned': 30, 'truncated': True}
    assert any(row['path'] == 'controlled_own' for row in usual['lists_cut'])
