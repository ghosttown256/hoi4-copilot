"""Building the game-file index from damaged files: one bad definition or file is left out and
reported, in words about the game file, and everything else stays usable."""
import pytest

from _builders_gamefiles1 import blames_the_save, call, game_data_of, service_of

FINE = {'common/decisions/categories/cats.txt': 'SPR_cat = { }\n',
        'common/decisions/d.txt': 'SPR_cat = {\n SPR_fine = { cost = 40 }\n}\n'}
# One definition with a typo, per kind of file the index reads with a reader of its own.
TYPOS = {
    'event, doubled operator': ('events/a.txt', 'add_namespace = t\ncountry_event = { id = t.1 title = t.1.t }\ncountry_event = { id = t.2 title = = t.2.t }\n'),
    'event, typo further in': ('events/a.txt', 'country_event = { id = t.1 title = t.1.t }\ncountry_event = { id = t.2 title = t.2.t fire_only_once = = yes option = { name = a } }\n'),
    'character': ('common/characters/c.txt', 'characters = { SPR_good = { name = SPR_good } SPR_bad = { name = SPR_bad portraits = = x } }\n'),
    'character, name itself': ('common/characters/c.txt', 'characters = { SPR_good = { name = ok } SPR_bad = { name = = x } }\n'),
    'character template': ('history/general/00_generic.txt', 'generate_character = { token_base = gen_ok name = ok }\ngenerate_character = { token_base = = gen_bad }\n'),
    'special project': ('common/special_projects/projects/p.txt', 'sp_good = { specialization = specialization_land }\nsp_bad = { specialization = specialization_land complexity = = sp_complexity.small }\n'),
}
GOOD_NEIGHBOUR = {'events/a.txt': ('event', 't.1'), 'common/characters/c.txt': ('character', 'SPR_good'),
                  'history/general/00_generic.txt': ('character', 'gen_ok'), 'common/special_projects/projects/p.txt': ('special_project', 'sp_good')}


# finding gamefiles1-01
@pytest.mark.parametrize('label', list(TYPOS))
def test_one_malformed_definition_is_left_out_and_reported_and_its_neighbours_are_indexed(tmp_path, label):
    rel, body = TYPOS[label]
    gd = game_data_of(tmp_path, {**FINE, rel: body})
    idx = gd.index()
    assert 'SPR_fine' in idx['decision']
    kind, key = GOOD_NEIGHBOUR[rel]
    assert key in idx[kind], sorted(idx[kind])
    assert any(row['file'] == rel for row in gd.skipped), gd.skipped


# finding regress2-01
@pytest.mark.parametrize('label', list(TYPOS))
def test_status_and_unrelated_tools_answer_beside_one_malformed_definition(tmp_path, label):
    rel, body = TYPOS[label]
    svc = service_of(tmp_path, {**FINE, rel: body})
    status = call(svc, 'hoi4_get_server_status')
    assert status['game_files']['skipped']['count'] >= 1
    assert call(svc, 'hoi4_lookup_game_data', query='SPR_fine')['total'] == 1
    call(svc, 'hoi4_get_campaign_briefing')
    call(svc, 'hoi4_get_available_actions')


def event_without_a_key():
    return {**FINE, 'events/a.txt': 'add_namespace = t\ncountry_event { id = t.1 }\ncountry_event = { id = t.2 title = t.2.t }\n'}


# finding gamefiles1-06
def test_a_problem_in_a_game_file_is_never_worded_as_a_problem_with_the_save(tmp_path):
    files = {
        # Two files no repair can save: a number that is not finite and one too long to read.
        'common/decisions/a.txt': 'cat = { dec = { cost = 1 } }\nvalue = 1e999\n',
        'common/decisions/b.txt': 'cat = { dec2 = { cost = 1 } }\nvalue = ' + '9' * 5000 + '\n',
        # A battalion type with a typo, in a folder the briefing reads.
        'common/units/infantry.txt': 'sub_units = {\n infantry = { combat_width = 2 }\n cavalry = { combat_width = = 2 }\n}\n',
        **event_without_a_key(),
    }
    country = 'units={ division={ id={ id=1 type=51 } division_template_id={ id=10 type=52 } location=100 strength=85 organisation=40 } }'
    top = 'division_templates={\n division_template={ id={ id=10 type=52 } name="Infantry" regiments={ infantry={ x=0 y=0 } } }\n}\n'
    svc = service_of(tmp_path, files, country=country, top=top)
    call(svc, 'hoi4_get_campaign_briefing')
    report = call(svc, 'hoi4_lookup_game_data', query='no_such_definition').get('skipped_game_files')
    assert report and not blames_the_save(report), report
    gd = game_data_of(tmp_path / 'direct', files)
    gd.index()
    assert {'common/decisions/a.txt', 'common/decisions/b.txt', 'common/units/infantry.txt'} <= {row['file'] for row in gd.skipped}
    assert not blames_the_save(gd.skipped), gd.skipped


def decisions_around_a_freed_file(pad_chars):
    pad = '# ' + 'x' * pad_chars + '\n'
    return {
        'common/decisions/a.txt': pad + 'cat = { dec_one = { cost = 10 } dec_two = { cost = 20 } }\n',
        # Every key repeats a.txt: nothing of this file is kept, so its text is freed ...
        'common/decisions/b.txt': pad + 'cat = { dec_one = { cost = 11 } dec_two = { cost = 21 } }\n',
        'common/decisions/c.txt': 'cat = { dec_three = { cost = 3 } }\n',
        # ... and a later text of the same length can take its place in memory.
        'common/decisions/d.txt': pad + 'cat = { dec_bad = { cost = = 5 } dec_ok4 = { cost = 1 } }\n',
    }


# finding gamefiles1-05
def test_a_broken_definition_is_reported_whatever_file_was_read_and_dropped_before_it(tmp_path):
    for pad in (20_000, 200_000, 1_200_000):
        gd = game_data_of(tmp_path / str(pad), decisions_around_a_freed_file(pad))
        decisions = gd.index()['decision']
        assert 'dec_bad' not in decisions and 'dec_ok4' in decisions, pad
        assert any(row.get('key') == 'dec_bad' for row in gd.skipped), (pad, gd.skipped)


# finding regress2-04
def test_every_malformed_definition_is_skipped_among_hundreds_of_files(tmp_path):
    sizes = (300, 700, 1500, 4000, 9000, 40000)
    files, bad = dict(FINE), []
    files['common/decisions/0000.txt'] = 'SPR_cat = { SPR_first = { cost = 1 } }\n'
    for i in range(1, 301):
        pad = '#' + 'p' * sizes[(i // 3) % len(sizes)] + '\n'   # a dropped file and the two after it share a size
        if i % 3 == 0:
            body = 'SPR_cat = { SPR_first = { cost = 2 } }\n'       # repeats a key: nothing of the file is kept
        elif i % 3 == 1:
            body = f'SPR_cat = {{ SPR_ok{i} = {{ cost = 3 }} }}\n'
        else:
            body = f'SPR_cat = {{ SPR_bad{i} = {{ cost = = 2 }} }}\n'
            bad.append(f'SPR_bad{i}')
        files[f'common/decisions/f{i:04d}.txt'] = pad + body
    svc = service_of(tmp_path, files)
    gd = game_data_of(tmp_path / 'direct', files)
    assert [key for key in gd.index()['decision'] if key.startswith('SPR_bad')] == []
    assert sorted(row['key'] for row in gd.skipped if 'cannot be parsed' in row['reason']) == sorted(bad)
    call(svc, 'hoi4_get_available_actions')


# finding security-04
def test_looking_up_a_skipped_definition_answers_with_the_skip_report(tmp_path):
    def pad(text, n):
        return text + '#' * (n - len(text) - 1) + '\n'
    for n in (600, 20_000, 300_000):
        files = {'common/decisions/00_first.txt': 'cat_b = {\n ok_b = { cost = 1 }\n}\n',
                 'common/decisions/01_a.txt': pad('cat_b = {\n ok_b = { cost = 2 }\n}\n', n),
                 'common/decisions/02_b.txt': 'cat_d = {\n ok_d = { cost = 1 }\n}\n',
                 'common/decisions/03_c.txt': pad('cat_c = {\n broken_decision = { available = { has_war = = yes } }\n good_decision = { cost = 5 }\n}\n', n)}
        data = call(service_of(tmp_path / str(n), files), 'hoi4_lookup_game_data', query='broken_decision')
        assert data['total'] == 0, n
        rows = data['skipped_game_files']['items']
        assert [(row['file'], row.get('key')) for row in rows] == [('common/decisions/03_c.txt', 'broken_decision')], (n, rows)


SECOND_BLOCKS = {
    'idea': ('common/ideas/i.txt', 'second_block_law',
             'ideas = { country = { first_spirit = { modifier = { stability_factor = 0.1 } } } }\n'
             'ideas = { economy = { second_block_law = { modifier = { stability_factor = 0.2 } } } }\n'),
    'character': ('common/characters/c.txt', 'AAA_second',
                  'characters = { AAA_first = { name = AAA_first country_leader = { ideology = x } } }\n'
                  'characters = { AAA_second = { name = AAA_second advisor = { slot = political_advisor } } }\n'),
    'technology': ('common/technologies/t.txt', 't_second',
                   'technologies = { t_first = { research_cost = 1 folder = { name = x } } }\n'
                   'technologies = { t_second = { research_cost = 1 folder = { name = x } } }\n'),
    'building': ('common/buildings/b.txt', 'b_second',
                 'buildings = { b_first = { base_cost = 1 } }\nbuildings = { b_second = { base_cost = 2 } }\n'),
    'state_category': ('common/state_category/s.txt', 'cat_second',
                       'state_categories = { cat_first = { local_building_slots = 1 } }\n'
                       'state_categories = { cat_second = { local_building_slots = 2 } }\n'),
}


# finding gamefiles1-18
@pytest.mark.parametrize('kind', list(SECOND_BLOCKS))
def test_a_second_wrapper_block_in_one_file_is_indexed_like_the_first(tmp_path, kind):
    rel, second, body = SECOND_BLOCKS[kind]
    gd = game_data_of(tmp_path, {rel: body})
    assert second in gd.index()[kind], (sorted(gd.index()[kind]), gd.skipped)


# dec_a lacks its closing brace; the repair closes it at the end of the file, around dec_b and dec_c.
MISSING_BRACE = 'cat = {\n dec_a = { cost = 1 available = { has_war = yes }\n dec_b = { cost = 2 }\n dec_c = { cost = 3 }\n}\n'
# dec_a's name lacks its closing quote: the string would run on to the next quote, two lines down.
STRAY_QUOTE = 'cat = {\n dec_a = { name = "abc\n  cost = 1 }\n dec_b = { name = "x" cost = 2 }\n}\ncat2 = { dec_c = { cost = 3 } }\n'


# finding gamefiles1-10
@pytest.mark.parametrize('text, repair', [(MISSING_BRACE, 'closed at the end of the file'), (STRAY_QUOTE, 'unpaired quote')])
def test_a_repaired_game_file_is_named_in_lookups_and_in_the_status(tmp_path, text, repair):
    svc = service_of(tmp_path, {'common/decisions/d.txt': text})
    data = call(svc, 'hoi4_lookup_game_data', query='dec_no_such', kind='decision')
    assert data['total'] == 0
    report = data['skipped_game_files']
    assert report['repaired_count'] == 1 and 'repaired' in report['note']
    row = report['items'][0]
    assert row['file'] == 'common/decisions/d.txt' and repair in row['reason'], row
    assert not blames_the_save(report)
    assert call(svc, 'hoi4_get_server_status')['game_files']['skipped']['repaired_count'] == 1


# finding gamefiles1-09
def test_a_small_game_folder_is_read_end_to_end_through_the_tools(tmp_path):
    files = {
        **FINE,
        'common/national_focus/spain.txt': 'focus_tree = { id = spanish_focus focus = { id = SPA_stamp_out cost = 10 x = 3 y = 4 } }\n',
        'common/ideas/laws.txt': 'ideas = { economy = { war_economy = { cost = 150 modifier = { stability_factor = -0.05 } } } }\n',
        'common/technologies/infantry.txt': 'technologies = { infantry_weapons = { research_cost = 1.5 start_year = 1936 folder = { name = infantry_folder } } }\n',
        'common/characters/SPR.txt': 'characters = { SPR_leader = { name = SPR_leader country_leader = { ideology = fascism_ideology } } }\n',
        'common/units/infantry.txt': 'sub_units = { infantry = { combat_width = 2 } }\n',
        'common/defines/00_defines.lua': 'NDefines = {\nNFocus = {\n\tFOCUS_POINT_DAYS = 7, -- days per point\n},\n}\n',
        'events/spain.txt': 'add_namespace = spain\ncountry_event = { id = spain.1 title = spain.1.t option = { name = spain.1.a } }\n',
    }
    loc = ' SPR_fine:0 "A Fine Decision"\n SPA_stamp_out:0 "Stamp Out Dissent"\n war_economy:0 "War Economy"\n infantry_weapons:0 "Infantry Weapons"\n spain.1.t:0 "News from Spain"\n'
    svc = service_of(tmp_path, files, loc)
    status = call(svc, 'hoi4_get_server_status')
    assert status['game_files']['found'] is True and not status['game_files'].get('skipped')
    for query, kind, key in (('A Fine Decision', 'decision', 'SPR_fine'), ('SPA_stamp_out', 'focus', 'SPA_stamp_out'),
                             ('War Economy', 'idea', 'war_economy'), ('infantry_weapons', 'technology', 'infantry_weapons'),
                             ('spain.1', 'event', 'spain.1'), ('SPR_leader', 'character', 'SPR_leader'),
                             ('infantry', 'game_definition', 'infantry'), ('NFocus.FOCUS_POINT_DAYS', 'define', 'NFocus.FOCUS_POINT_DAYS')):
        data = call(svc, 'hoi4_lookup_game_data', query=query, kind=kind)
        assert [row['key'] for row in data['items']] == [key], (query, data)
    text = call(svc, 'hoi4_lookup_game_data', query='stability_factor = -0.05', match='text')
    assert [row['key'] for row in text['items']] == ['war_economy']
