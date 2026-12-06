"""hoi4_lookup_game_data: which hits get their full definition, what a batch of keys reports,
and what the answer says about lists it cut and files it could not read."""
import json

from _builders_gamefiles2 import data_of, lookup, presented, service_of


def decisions(n, effects=5):
    body = lambda k: ' '.join(f'add_political_power = {k * 1000 + i}' for i in range(effects))
    return {'common/decisions/a.txt': 'cat_a = {\n' + ''.join(
        f' dec_{k:02d} = {{ cost = {k} complete_effect = {{ {body(k)} }} }}\n' for k in range(1, n + 1)) + '}\n'}


KEYS = [f'dec_{k:02d}' for k in range(1, 15)]


# finding gamefiles2-03
def test_a_batch_keeps_its_definitions_when_limit_or_the_budget_cuts_rows(tmp_path):
    svc = service_of(tmp_path / 'short', decisions(14))
    # Eleven keys at the default limit of ten: ten rows, each with its definition.
    data = presented(svc, query=', '.join(KEYS[:11]))['data']
    assert data['total'] == 11 and len(data['items']) == 10 and data['truncated'] is True
    assert all('definition' in row for row in data['items'])
    assert 'beyond limit=10' in data['detail']
    data = presented(svc, query=', '.join(KEYS[:6]), limit=5)['data']
    assert len(data['items']) == 5 and all('definition' in row for row in data['items'])
    # Ten long decisions exceed the response budget; the lowered limit removes rows, not their text.
    loc = {f'dec_{k:02d}_desc': 'A long description of this decision. ' * 16 for k in range(1, 15)}
    wire = presented(service_of(tmp_path / 'long', decisions(14, effects=170), loc), query=', '.join(KEYS[:10]))
    assert any('limit lowered' in note or 'lists were cut' in note for note in wire.get('notes', []))
    assert len(wire['data']['items']) < 10
    assert all('definition' in row for row in wire['data']['items'])


# finding claims1-15
def test_more_than_twelve_exact_keys_are_detailed_and_a_complete_answer_is_not_flagged_cut(tmp_path):
    keys = ['SPR_big_push', 'SPR_expensive', 'SPR_running'] + [f'SPR_filler_{i:02d}' for i in range(25)]
    body = ''.join(f' {key} = {{ cost = {5 + i} complete_effect = {{ add_political_power = 1 }} }}\n' for i, key in enumerate(keys))
    svc = service_of(tmp_path, {'common/decisions/SPR.txt': 'SPR_recovering = {\n' + body + '}\n'})
    data = presented(svc, query=', '.join(keys[:13]), limit=200)['data']
    assert [row['key'] for row in data['items'] if 'definition' in row] == keys[:13]
    # A key is not also read as loose words: "SPR_filler_00" does not pull in its 24 siblings.
    for asked in (keys[3:4], keys[:10]):
        wire = presented(svc, query=', '.join(asked))
        assert [row['key'] for row in wire['data']['items']] == asked
        assert wire['data']['total'] == len(asked) and wire['data']['truncated'] is False
        assert 'Some lists were cut' not in ' '.join(wire.get('notes', []))


# finding gamefiles2-04
def test_the_exact_key_keeps_its_definition_among_namesakes(tmp_path):
    files = {
        'common/technologies/t.txt': 'technologies = { infantry = { research_cost = 1 start_year = 1936 } }\n',
        'common/ideas/i.txt': 'ideas = { country = { ' + ' '.join(f'inf_idea_{c} = {{ modifier = {{ army_org = 1 }} }}' for c in 'abcde') + ' } }\n',
    }
    # Three definitions that only share the display name: few enough to be shown in full as well.
    data = lookup(service_of(tmp_path / 'three', files, {f'inf_idea_{c}': 'Infantry' for c in 'abc'}), query='infantry')
    assert data['total'] == 4 and all('definition' in row for row in data['items'])
    # Five of them: names only for those, the key itself still in full, and a hint that can be followed.
    data = lookup(service_of(tmp_path / 'five', files, {f'inf_idea_{c}': 'Infantry' for c in 'abcde'}), query='infantry')
    rows = {row['key']: row for row in data['items']}
    assert data['total'] == 6 and 'definition' in rows['infantry'] and rows['infantry']['kind'] == 'technology'
    assert not any('definition' in row for key, row in rows.items() if key != 'infantry')
    assert 'kind or category' in data['detail']


BATCH = {
    'common/decisions/d.txt': 'cat = { good_dec = { cost = 5 } other_dec_one = { cost = 6 } other_dec_two = { cost = 7 } }\n',
    'common/ideas/i.txt': 'ideas = { country = { good_idea = { modifier = { stability_factor = 0.1 } } } }\n',
    'common/defines/00_defines.lua': 'NDefines = {\nNNavy = {\n\tFUEL_COST_MULT = 0.1, -- fuel\n},\n}\n',
}


# finding gamefiles2-11
def test_a_batch_names_the_keys_that_matched_nothing(tmp_path):
    svc = service_of(tmp_path, BATCH)
    data = lookup(svc, query='good_dec, good_idea')
    assert [row['key'] for row in data['items']] == ['good_dec', 'good_idea']
    assert data['detail'] == 'full definitions' and 'not_found' not in data
    data = lookup(svc, query='good_dec, good_idea, no_such_key')
    assert [row['key'] for row in data['items']] == ['good_dec', 'good_idea'] and data['not_found'] == ['no_such_key']
    # Two keys, two rows, both rows from the first key: counting rows cannot show the miss.
    data = lookup(svc, query='other_dec, no_such_key')
    assert [row['key'] for row in data['items']] == ['other_dec_one', 'other_dec_two'] and data['not_found'] == ['no_such_key']
    # A key that only an engine constant carries is looked for there, as it is for a single key.
    data = lookup(svc, query='good_dec, FUEL_COST_MULT')
    assert [row['key'] for row in data['items']] == ['good_dec', 'NNavy.FUEL_COST_MULT'] and 'not_found' not in data


# finding tolerance-22
def test_missing_batch_keys_reach_the_model_through_the_presenter(tmp_path):
    svc = service_of(tmp_path, BATCH)
    wire = presented(svc, query=['good_dec', 'nope_x', 'good_idea', 'zzz_y'])
    assert [row['key'] for row in wire['data']['items']] == ['good_dec', 'good_idea']
    assert wire['data']['not_found'] == ['nope_x', 'zzz_y']
    # Nothing found at all keeps the existing advice.
    assert 'nothing matched' in presented(svc, query='nope_x, zzz_y')['data']['match']


# finding gamefiles2-20
def test_engine_constants_are_said_to_be_searched_only_when_they_were(tmp_path):
    svc = service_of(tmp_path, BATCH)
    assert [row['key'] for row in lookup(svc, query='FUEL_COST_MULT')['items']] == ['NNavy.FUEL_COST_MULT']
    assert lookup(svc, query='no_such_key')['detail'] == 'no match (engine constants were searched as well)'
    filtered = lookup(svc, query='FUEL_COST_MULT', category='cat')
    assert filtered['total'] == 0
    assert 'were searched' not in filtered['detail'] and 'kind="define"' in filtered['detail']
    # Asked for by kind, the remark has no place either way.
    assert lookup(svc, query='no_such_key', kind='decision')['detail'] == 'no match'


# finding regress2-16
def test_a_filter_that_names_the_defines_file_does_not_claim_a_search_of_constants(tmp_path):
    svc = service_of(tmp_path, BATCH)
    assert lookup(svc, query='FUEL_COST_MULT', kind='define', category='00_defines')['total'] == 1
    data = lookup(svc, query='FUEL_COST_MULT', category='00_defines')
    assert data['total'] == 1 or 'were searched' not in data['detail']


# finding gamefiles2-10
def test_a_skipped_definition_is_mentioned_when_the_query_concerns_it(tmp_path):
    gd = data_of(tmp_path, {
        'common/decisions/d.txt': 'cat = { bad_idea_helper = { cost = 5 } unrelated = { cost = 1 } }\n',
        'common/ideas/bad.txt': 'ideas = { country = { good_idea = { modifier = { stability_factor = 0.1 } } '
                                'bad_idea = { modifier = { war_support_factor = = 1 } } } }\n'})
    named = lambda answer: [row.get('key') for row in answer['skipped_game_files']['items']]
    assert named(gd.lookup('idea', 'bad_idea')) == ['bad_idea']                      # no hit at all
    answer = gd.lookup('any', 'bad_idea')                                             # a hit elsewhere hides nothing
    assert [row['key'] for row in answer['items']] == ['bad_idea_helper'] and named(answer) == ['bad_idea']
    assert named(gd.lookup('any', 'unrelated, no_such_key')) == ['bad_idea']         # a key of the batch is missing
    assert 'skipped_game_files' not in gd.lookup('any', 'unrelated')                 # not about the skipped one
    # A text search never read the skipped definition, with or without hits elsewhere.
    assert gd.search_text('any', 'war_support_factor')['total'] == 0
    assert named(gd.search_text('any', 'war_support_factor')) == ['bad_idea']
    answer = gd.search_text('idea', 'factor')
    assert [row['key'] for row in answer['items']] == ['good_idea'] and 'not searched' in answer['skipped_game_files']['note']


LEAVES = ' '.join(f'country_event = {{ id = leaf.{i} }}' for i in range(1, 13))
CUT_LISTS = {
    'events/e.txt': 'country_event = { id = hub.1 title = hub.1.t is_triggered_only = yes option = { name = a ' + LEAVES + ' } }\n'
                    + ''.join(f'country_event = {{ id = leaf.{i} title = leaf.{i}.t is_triggered_only = yes option = {{ name = a }} }}\n' for i in range(1, 13)),
    'common/scripted_effects/s.txt': 'dispatch = { ' + LEAVES + ' }\n',
    'common/decisions/d.txt': 'cat = { big_transfer = { cost = 1 complete_effect = { '
                              + ' '.join(f'transfer_state = {i} custom_effect_tooltip = tt_{i}' for i in range(1, 31)) + ' } } }\n',
    'common/technologies/t.txt': 'technologies = { big_tech = { research_cost = 1 enable_equipments = { ' + ' '.join(f'eq_{i}' for i in range(1, 16)) + ' } } }\n',
    'common/units/equipment/e.txt': 'equipments = { ' + ' '.join(f'eq_{i} = {{ build_cost_ic = {i} }}' for i in range(1, 16)) + ' }\n',
    'common/national_focus/f.txt': 'focus_tree = { id = t focus = { id = F_root cost = 1 } focus = { id = F_next cost = 1 prerequisite = { focus = F_root '
                                   + ' '.join(f'focus = F_alt{i}' for i in range(1, 7)) + ' } '
                                   + ' '.join(f'prerequisite = {{ focus = F_also{i} }}' for i in range(1, 6)) + ' } }\n',
}
CUT_LOC = {k: v for i in range(1, 31) for k, v in ((f'STATE_{i}', f'State {i}'), (f'tt_{i}', f'Tooltip {i}'))}


# finding gamefiles2-17
def test_a_list_cut_inside_a_row_carries_its_total(tmp_path):
    svc = service_of(tmp_path, CUT_LISTS, CUT_LOC)
    first = lambda **args: lookup(svc, **args)['items'][0]
    for args, field, shown, total in (
            (dict(query='hub.1', kind='event'), 'sends', 8, 12),
            (dict(query='dispatch', kind='scripted_effect'), 'sends_events', 8, 12),
            (dict(query='big_transfer'), 'state_names', 20, 30),
            (dict(query='big_transfer'), 'custom_tooltips', 12, 30),
            (dict(query='big_tech', kind='technology'), 'enables_equipment', 12, 15)):
        row = first(**args)
        assert (len(row[field]), row[field + '_total']) == (shown, total), field
    # A list that fits has no total.
    assert 'sends_total' not in first(query='leaf.1', kind='event')


# finding regress2-12
def test_alternatives_and_other_prerequisites_of_a_next_focus_carry_their_total(tmp_path):
    svc = service_of(tmp_path, CUT_LISTS, CUT_LOC)
    nxt = lookup(svc, query='F_root', kind='focus')['items'][0]['leads_to'][0]
    assert nxt['key'] == 'F_next'
    assert (len(nxt['or_instead']), nxt['or_instead_total']) == (4, 6)
    assert (len(nxt['also_needs']), nxt['also_needs_total']) == (4, 5)
    assert json.dumps(nxt)        # plain data, nothing lazy
