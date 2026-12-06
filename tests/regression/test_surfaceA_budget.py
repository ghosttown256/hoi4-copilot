"""The response budget: an answer that is too large is made smaller in the way that loses least, and says how."""
import pytest

from _builders_surfaceA import (CAMPAIGN, army_save, big_decisions_game, briefing_save, crowded_save, heavy_save, make_presenter, make_service,
                                many_fleets, navy_save, raw_blocks_save, record_calls, stockpile_save, wars_save)
from hoi4_copilot.catalog import BY_NAME, TOOLS
from hoi4_copilot.present import DEFAULT_BUDGET, MIN_BUDGET, PAGE_CHARS, Draft, Presenter, narrowing
from hoi4_copilot.serialize import compact

PRODUCTION_PARTS_NOT_ASKED = ('factory_summary', 'military_lines', 'naval_lines', 'construction_queue', 'equipment_designs')


def answered(presenter, name, args=None):
    wire, text, is_error = presenter.call(name, args or {})
    assert not is_error, wire.get('error')
    assert len(text) <= presenter.budget
    return wire


def notes_of(wire):
    return ' '.join(wire.get('notes') or [])


# finding performance-06
def test_entry_tool_answers_at_the_minimum_budget(tmp_path):
    presenter = make_presenter(tmp_path, briefing_save(), budget=1)
    assert presenter.budget == MIN_BUDGET == 4000            # a lower setting is raised to the documented minimum
    wire = answered(presenter, 'hoi4_get_campaign_briefing')
    # The fixed explanations are what did not fit: they are named, and the values stay.
    assert wire['data']['explanations_omitted'] and 'summary' in wire['data']
    assert 'explanatory texts' in notes_of(wire)
    assert 'Lower limit' not in notes_of(answered(presenter, 'hoi4_get_campaign_briefing', {'limit': 1}))


# finding protocol-05
@pytest.mark.parametrize('budget', [MIN_BUDGET, 5000, 6000])
def test_raw_page_fits_every_budget_that_can_be_set(tmp_path, budget):
    wire = answered(make_presenter(tmp_path, raw_blocks_save(), budget=budget), 'hoi4_inspect_country_section', {'section': 'plain'})
    assert wire['data']['content'] and 0 < wire['data']['next_offset'] < PAGE_CHARS


# finding surface-07
def test_page_size_follows_the_budget_and_the_escaping(tmp_path):
    roomy = answered(make_presenter(tmp_path / 'a', raw_blocks_save()), 'hoi4_inspect_country_section', {'section': 'plain'})
    assert roomy['data']['next_offset'] == PAGE_CHARS         # with room to spare a page is the documented 6,000 characters
    # Quotes and line breaks take two characters each in JSON: the page shrinks until the answer fits.
    tight = make_presenter(tmp_path / 'b', raw_blocks_save(), budget=7000)
    wire = answered(tight, 'hoi4_inspect_country_section', {'section': 'quoted'})
    assert 3000 < wire['data']['next_offset'] < PAGE_CHARS
    assert wire['data']['content'].count('"') > 1000


# finding claims2-07
def test_small_pages_still_read_the_whole_block(tmp_path):
    whole = answered(make_presenter(tmp_path / 'a', raw_blocks_save(), budget=10 ** 6), 'hoi4_inspect_country_section', {'section': 'tabbed'})
    total = whole['data']['total_characters']
    presenter = make_presenter(tmp_path / 'b', raw_blocks_save(), budget=MIN_BUDGET)
    pages, offset = [], 0
    while offset is not None:
        data = answered(presenter, 'hoi4_inspect_country_section', {'section': 'tabbed', 'offset': offset})['data']
        pages.append(data['content'])
        offset = data.get('next_offset')
        assert len(pages) < 40
    assert len(pages) > 3 and sum(map(len, pages)) == total
    assert ''.join(pages)[:PAGE_CHARS] == whole['data']['content']


# finding claims1-11
def test_higher_limit_never_returns_fewer_rows(tmp_path):
    presenter = make_presenter(tmp_path, navy_save(), budget=DEFAULT_BUDGET)

    def rows(limit):
        wire = answered(presenter, 'hoi4_get_navy', {'limit': limit})
        fleets = wire['data']['sections']['navy']['fleets']['items']
        return sum(len(f['task_forces']['items']) for f in fleets), notes_of(wire)

    fitting = [limit for limit in range(5, 13) if 'lowered from' not in rows(limit)[1]]
    best = rows(fitting[-1])[0]
    assert fitting[-1] > 5 and best > 25
    for limit in (fitting[-1] + 1, 50, 200):
        got, notes = rows(limit)
        assert got >= best, f'limit={limit} returned {got} rows; limit={fitting[-1]} fits and returns {best}'
        assert f'limit lowered from {limit} to {fitting[-1]}' in notes
        assert 'higher limit' not in notes and 'Lower limit' not in notes


# finding surface-08
def test_notes_after_a_cut_name_one_next_step(tmp_path):
    service = make_service(tmp_path, crowded_save())
    search = answered(Presenter(service, tools='all'), 'hoi4_search_save', {'section': 'haystack', 'query': 'needle', 'limit': 200})
    lowered = [n for n in search['notes'] if n.startswith('limit lowered from 200')]
    assert lowered and 'Lower limit' not in lowered[0]
    paged = answered(Presenter(service, budget=MIN_BUDGET, tools='all'), 'hoi4_list_countries', {'limit': 200})
    assert paged['data']['next_offset'] and 'next_offset' in notes_of(paged) and 'higher limit' not in notes_of(paged)
    assert BY_NAME['hoi4_get_world_overview'].param('limit').hi == 200
    full = answered(Presenter(service, tools='all'), 'hoi4_get_world_overview', {'limit': 200})
    assert full['data']['lists_cut'][0]['returned'] == 200 < full['data']['lists_cut'][0]['total']
    assert 'already at its maximum of 200' in notes_of(full) and 'higher limit' not in notes_of(full)
    assert len([n for n in full['notes'] if 'lists_cut' in n]) == 1


# finding surface-02
def test_batch_lookup_keeps_full_definitions_when_rows_are_cut(tmp_path):
    keys = [f'BIG_decision_{chr(97 + i)}' for i in range(12)]
    service = make_service(tmp_path, CAMPAIGN, game_dir=big_decisions_game(tmp_path, keys))
    args = {'query': ', '.join(keys), 'limit': 12}
    roomy = answered(Presenter(service, budget=120000, tools='all'), 'hoi4_lookup_game_data', args)
    assert len(roomy['data']['items']) == 12 and all('definition' in row for row in roomy['data']['items'])
    limits = record_calls(service)
    tight = answered(Presenter(service, budget=DEFAULT_BUDGET, tools='all'), 'hoi4_lookup_game_data', args)
    rows = tight['data']['items']
    assert 8 <= len(rows) < 12 and all('definition' in row for row in rows)       # fewer keys, each one complete
    assert tight['data']['lists_cut'] == [{'path': '.', 'returned': len(rows), 'total': 12}]
    assert tight['data']['truncated'] is True and tight['data']['returned'] == len(rows)
    assert [call.get('limit') for call in limits] == [12]                          # the limit also sets the detail: it is not lowered
    assert 'more specific query' not in notes_of(tight)


# finding surface-01
def test_part_of_a_section_stays_a_part_when_sections_are_left_out(tmp_path):
    service = make_service(tmp_path, many_fleets(12))
    args = {'fields': ['mios', 'navy'], 'limit': 20}
    wanted = answered(Presenter(service, tools='all'), 'hoi4_get_country_details', args)['data']['sections']['production']
    assert wanted['parts_included'] == ['mios'] and 'military_lines' not in wanted
    calls = record_calls(service)
    presenter = Presenter(service, budget=6000, tools='all')
    tight = answered(presenter, 'hoi4_get_country_details', args)
    assert tight['data']['sections_omitted'] == ['navy']
    assert sorted(tight['data']['sections']['production']) == sorted(wanted)
    assert all(call['fields'] == ['mios', 'navy'] for call in calls)               # the caller's own names, every time
    # A section that is left out is named the way the caller asked for it, so that asking again fetches the same part.
    draft = Draft(answered(Presenter(service, tools='all'), 'hoi4_get_country_details', args))
    assert presenter.omit(draft, ['production'], args).asked == ['mios']


# finding regress3-03
@pytest.mark.parametrize('budget', [10000, MIN_BUDGET])
def test_stockpile_is_not_widened_to_all_of_production(tmp_path, budget):
    service = make_service(tmp_path, stockpile_save())
    alone = answered(Presenter(service, budget=MIN_BUDGET, tools='all'), 'hoi4_get_country_details', {'fields': ['stockpile']})
    assert alone['data']['sections']['production']['parts_included'] == ['stockpile']
    wire = answered(Presenter(service, budget=budget, tools='all'), 'hoi4_get_country_details', {'fields': ['stockpile', 'navy', 'air']})
    production = wire['data']['sections']['production']
    assert production['parts_included'] == ['stockpile']
    assert not [part for part in PRODUCTION_PARTS_NOT_ASKED if part in production]
    omitted = wire['data']['sections_omitted']
    assert omitted and set(omitted) <= {'navy', 'air'}
    assert 'fields=[' in notes_of(wire) and all(name in notes_of(wire) for name in omitted)


# finding claims1-01
def test_large_army_is_answered_with_its_cut_rows_counted(tmp_path):
    assert BY_NAME['hoi4_get_army_theatres'].shrink.hi == 22                       # armies per theatre: the limit that is lowered to fit
    wire = answered(make_presenter(tmp_path, army_save(8, 12), budget=DEFAULT_BUDGET), 'hoi4_get_army_theatres')
    theatres = wire['data']['theatres']
    assert len(theatres) == 8                                                       # every theatre stays; armies are cut
    shown = sum(len(t['armies']) for t in theatres)
    assert 40 < shown < 96
    per_theatre = shown // 8
    assert wire['data']['lists_cut'] == [{'path': 'theatres[*].armies', 'returned': per_theatre, 'total': 12, 'lists': 8}]
    assert 'do not generalise' in notes_of(wire) and f'limit lowered from 22 to {per_theatre}' in notes_of(wire)
    assert 'higher limit' not in notes_of(wire)                                     # the budget set the limit: raising it would not help


# finding docs-05
def test_small_army_is_answered_at_the_minimum_budget(tmp_path):
    wire = answered(make_presenter(tmp_path, army_save(1, 4), budget=MIN_BUDGET), 'hoi4_get_army_theatres')
    assert len(wire['data']['theatres'][0]['armies']) == 4 and 'lists_cut' not in wire['data']
    full = answered(make_presenter(tmp_path / 'default', army_save(2, 15)), 'hoi4_get_army_theatres')
    assert [len(t['armies']) for t in full['data']['theatres']] == [15, 15] and 'notes' not in full


# finding surface-06
def test_too_large_advice_can_be_followed(tmp_path):
    for tool in TOOLS:
        assert 'ower limit' not in narrowing(tool) and 'ower lines' not in narrowing(tool), tool.name
    both = [tool for tool in TOOLS if 'lower limit' in tool.narrow.lower() and narrowing(tool)]
    assert both and all(narrowing(tool)[0].isupper() and narrowing(tool).endswith('.') for tool in both)      # the other advice is kept
    service = make_service(tmp_path, wars_save(60))
    presenter = Presenter(service, budget=MIN_BUDGET, tools='all')
    # What used to fail is answered: the list the limit does not govern is cut and counted.
    wire = answered(presenter, 'hoi4_get_world_overview', {'limit': 1})
    assert any(row['path'] == 'player_war_relations' and row['total'] == 60 for row in wire['data']['lists_cut'])
    assert 'Lower limit' not in notes_of(wire)
    assert [p.name for p in BY_NAME['hoi4_get_wars'].params] == ['tag', 'save_name']
    answered(presenter, 'hoi4_get_wars')
    # If nothing more can be left out, the refusal names only what is still possible.
    for name in ('hoi4_get_wars', 'hoi4_get_world_overview'):
        error = presenter.too_large(BY_NAME[name], Draft({'success': True, 'data': {}}, 1), 'x' * 5000, 1).as_dict()['error']
        assert error['code'] == 'RESPONSE_TOO_LARGE' and error['budget_chars'] == MIN_BUDGET
        assert 'Lower limit' not in error['help'] and 'narrower part' not in error['help']
        assert 'HOI4_MAX_RESPONSE_CHARS' in error['help']
    assert 'no argument that makes its answer smaller' in presenter.too_large(BY_NAME['hoi4_get_wars'], Draft({}), 'x', None).help


# finding surface-24
def test_fitting_the_budget_costs_few_computations(tmp_path):
    service = make_service(tmp_path / 'a', heavy_save())
    calls = record_calls(service)
    wire = answered(Presenter(service, budget=MIN_BUDGET, tools='all'), 'hoi4_get_country_details', {'fields': ['all']})
    assert len(wire['data']['sections_omitted']) >= 3 and len(calls) <= 2          # sections are left out of the computed answer
    # A limit that does not make the answer smaller is tried once and then left alone.
    service = make_service(tmp_path / 'b', wars_save(400))
    calls = record_calls(service)
    wire = answered(Presenter(service, tools='all'), 'hoi4_get_world_overview')
    assert len(calls) <= 2 and 'lowered from' not in notes_of(wire)
    assert any(row['path'] == 'player_war_relations' for row in wire['data']['lists_cut'])
    # The search for the largest limit that fits is aimed by the size of the answers, not walked step by step.
    service = make_service(tmp_path / 'c', crowded_save())
    calls = record_calls(service)
    wire = answered(Presenter(service, budget=MIN_BUDGET, tools='all'), 'hoi4_list_countries', {'limit': 200})
    assert 'limit lowered from 200' in notes_of(wire) and len(calls) <= 6


# finding surface-04
def test_lists_the_save_shows_to_be_empty_are_sent(tmp_path):
    save = CAMPAIGN.replace('units={} }\n ENG', 'units={} diplomacy={ active_relations={ } } }\n ENG')
    assert save != CAMPAIGN
    wire = answered(make_presenter(tmp_path, save), 'hoi4_get_country_details', {'tag': 'POR', 'fields': ['diplomacy']})
    section = wire['data']['sections']['diplomacy']
    for name in ('subjects', 'war_relations', 'wargoals', 'active_justifications'):
        assert section[name] == [], name
    assert section['overlords'] and section['guarantees']['given'] == []


# finding claims1-22
def test_an_empty_list_is_kept_and_an_unknown_value_is_dropped(tmp_path):
    shaped = compact({'none': [], 'unknown': None, 'no_block': {}, 'zero': 0, 'no': False, 'blank': '',
                      'bounded': {'items': [], 'total': 0, 'returned': 0, 'truncated': False}, 'rows': [{'kept': [], 'gone': None}]})
    assert shaped == {'none': [], 'zero': 0, 'no': False, 'blank': '', 'bounded': {'items': []}, 'rows': [{'kept': []}]}
    presenter = make_presenter(tmp_path, CAMPAIGN)
    subjects = answered(presenter, 'hoi4_get_subjects', {'tag': 'POR'})['data']
    assert subjects['subjects'] == {'items': []} and subjects['subject_count'] == 0
    assert answered(presenter, 'hoi4_get_wars', {'tag': 'POR'})['data']['wargoals_within_your_side'] == []
