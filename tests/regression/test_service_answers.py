"""What an answer says about itself: cut lists, the briefing, available actions, resources and raw sections."""
from __future__ import annotations

import json

from hoi4_copilot.present import DEFAULT_BUDGET
from hoi4_copilot.service import cut_lists

from _builders_service import failed, game_folder, ok, presenter, save_text, service

N_REGIONS, N_RELATIONS = 12, 4


def waters(tmp_path):
    """AAA at war with BBB, opinions of four more countries, twelve sea regions "Sea Zone 1".."Sea Zone 12"."""
    relations = ' '.join('R%02d={ cached_sum=%d }' % (i, 10 + i) for i in range(N_RELATIONS))
    countries = {
        'AAA': 'capital=1 stability=0.5 war_support=0.5 politics={ ruling_party=democratic political_power=100 } '
               'diplomacy={ active_relations={ BBB={ war_relation={ first="AAA" second="BBB" first_casualties=1 second_casualties=1 } } %s } }' % relations,
        'BBB': 'capital=2 stability=0.5 war_support=0.5 politics={ ruling_party=fascism political_power=10 }',
    }
    for i in range(N_RELATIONS):
        countries['R%02d' % i] = 'capital=2 stability=0.5 war_support=0.5 politics={ ruling_party=fascism political_power=10 } diplomacy={ active_relations={ AAA={ cached_sum=%d } } }' % (5 + i)
    regions = ' '.join('%d={ dominance={ values={ { "AAA" { individual_ratio=0.6 current=%d target=200 } } { "BBB" { individual_ratio=0.3 current=60 target=90 } } } } }' % (r, 100 + r)
                       for r in range(1, N_REGIONS + 1))
    save = save_text(countries, {1: 'AAA', 2: 'BBB'}, player='AAA', extra='region={ %s }\n' % regions)
    game = game_folder(tmp_path / 'game', {'STRATEGICREGION_%d' % i: 'Sea Zone %d' % i for i in range(1, N_REGIONS + 1)})
    return service(tmp_path, save, game=game)


def army(tmp_path, divisions=4, templates=(('Infantry', 3), ('Light Tanks', 1)), pad='', technologies=1):
    """One country with named division templates, factories and a list of researched technologies."""
    template_lines = ''.join(' division_template={ id={ id=%d type=52 } name="%s" regiments={ infantry={ x=0 y=0 } } }\n' % (10 + i, name)
                             for i, (name, _) in enumerate(templates))
    units, number = [], 0
    for i, (_, share) in enumerate(templates):
        for _ in range(share * divisions // sum(count for _, count in templates)):
            units.append('division={ id={ id=%d type=51 } name="Division %d%s" division_template_id={ id=%d type=52 } location=1 strength=80 organisation=40 }' % (1000 + number, number, pad, 10 + i))
            number += 1
    techs = ' '.join('tech_%03d={ level=1 }' % i for i in range(technologies))
    body = ('capital=1 cores={ 1 2 } stability=0.55 war_support=0.6 politics={ political_power=180 ruling_party=fascism } '
            'fuel_status={ fuel=800 max_fuel=1000 } technology={ technologies={ %s } } units={ %s } '
            'production={ military_lines={ active_factories=3 requested_factories=3 speed=4 cost=2 equipment_variant_index={ id=51 type=70 } } }' % (techs, ' '.join(units)))
    states = {1: 'owner="SPR" buildings={ industrial_complex={ level=4 } arms_factory={ level=3 } dockyard={ level=1 } }',
              2: 'owner="SPR" buildings={ industrial_complex={ level=2 } arms_factory={ level=1 } }'}
    save = save_text({'SPR': body}, states, extra='division_templates={\n%s}\n' % template_lines)
    return service(tmp_path, save)


DECISION_FILES = {
    'common/decisions/categories/cats.txt': 'SPR_open = { }\nSPR_recovering = { }\nSPR_civil_war = { visible = { has_civil_war = yes } }\nGER_stuff = { allowed = { tag = GER } }\n',
    'common/decisions/d.txt': 'SPR_open = {\n'
                              ' SPR_four = { cost = 10 available = { has_country_flag = a has_country_flag = b has_country_flag = c has_country_flag = d } }\n'
                              ' SPR_a1 = { cost = 10 }\n SPR_a2 = { cost = 10 }\n}\n'
                              'SPR_recovering = { SPR_peace_only = { visible = { has_war = no } available = { has_war = no } cost = 40 } }\n'
                              'SPR_civil_war = { SPR_cw1 = { cost = 10 } }\nGER_stuff = { GER_plan = { cost = 10 } }\n',
    'common/national_focus/f.txt': '',
}
ACTORS = {
    # flags={ }: a country without a flags block has unknown flags, one with an empty block has none set.
    'SPR': 'stability=0.35 war_support=0.6 flags={ } politics={ political_power=180 ruling_party=fascism ideas={ } } focus={ progress=0 } units={ } '
           'diplomacy={ active_relations={ GER={ war_relation={ first="SPR" second="GER" first_casualties=10 second_casualties=20 } } } }',
    'GER': 'stability=0.5 politics={ political_power=10 ruling_party=fascism } units={ }',
}


def actors(tmp_path, files=DECISION_FILES):
    names = {'SPR_recovering': 'Recovering from the Civil War', 'GER_stuff': 'German Matters', 'SPR_open': 'Open Matters'}
    return service(tmp_path, save_text(ACTORS, {1: 'SPR', 2: 'GER'}), game=game_folder(tmp_path / 'game', names, files))


def actions(svc, **args):
    return ok(svc, 'hoi4_get_available_actions', include='decisions', **args)['data']


# finding invariants-09
# finding service-10
def test_a_list_shorter_than_its_total_is_reported_as_cut(tmp_path):
    assert cut_lists({'opinions': {'items': [{'tag': 'R03'}], 'total': 4}}) == [dict(path='opinions', returned=1, total=4)]
    assert cut_lists({'opinions': {'items': [1, 2], 'total': 2}}) == []
    svc = waters(tmp_path)
    whole = ok(svc, 'hoi4_get_sea_control', limit=30)
    assert whole['data']['total'] == N_REGIONS == len(whole['data']['regions'])
    assert 'lists_cut' not in whole['data'] and 'truncated' not in whole['data']
    for limit in (8, 2):
        cut = ok(svc, 'hoi4_get_sea_control', limit=limit)
        rows = cut['data']['regions']
        assert len(rows) == limit and cut['data']['total'] == N_REGIONS
        assert cut['data']['truncated'] is True and cut['data']['returned'] == len(rows)
        assert cut['data']['lists_cut'] == [dict(path='regions', returned=len(rows), total=N_REGIONS)]
        assert any('lists were cut' in note for note in cut['notes'])
    opinions = ok(svc, 'hoi4_get_country_details', fields=['diplomacy'], limit=1)
    assert opinions['data']['sections']['diplomacy']['opinions']['total'] == N_RELATIONS
    assert dict(path='sections.diplomacy.opinions', returned=1, total=N_RELATIONS) in opinions['data']['lists_cut']


# finding service-10
def test_a_sea_region_term_that_matches_nothing_is_reported(tmp_path):
    svc = waters(tmp_path)
    for region, lost in (('Sea Zone 3, Atlantis Deep', 'Atlantis Deep'), ('3, 9999', '9999')):
        data = ok(svc, 'hoi4_get_sea_control', region=region)['data']
        assert [row['id'] for row in data['regions']] == [3]
        assert data['not_found'] == [lost]


# finding claims1-21
# finding regress3-10
def test_the_cut_note_offers_a_higher_limit_only_when_one_is_possible(tmp_path):
    advice = lambda result: [note for note in result.get('notes') or [] if 'higher limit' in note]
    cut_note = lambda result: [note for note in result.get('notes') or [] if 'lists were cut' in note]
    svc = army(tmp_path, divisions=300)
    below = ok(svc, 'hoi4_get_country_details', fields=['army'], limit=50)
    assert below['data']['lists_cut'][0] == dict(path='sections.army.divisions', returned=50, total=300)
    assert advice(below) and 'at most 200' in advice(below)[0]
    top = ok(svc, 'hoi4_get_country_details', fields=['army'], limit=200)
    assert cut_note(top) and not advice(top)                                    # 200 is the maximum of the tool
    clamped, _, is_error = presenter(svc, budget=10 ** 7).call('hoi4_get_country_details', {'fields': ['army'], 'limit': 500})
    assert not is_error and cut_note(clamped) and not advice(clamped)
    # The presenter lowers the limit to fit the response budget: a higher limit is then the wrong advice.
    wide = army(tmp_path / 'wide', divisions=300, pad=' of the long synthetic name ' + 'x' * 60)
    lowered, _, is_error = presenter(wide, budget=DEFAULT_BUDGET).call('hoi4_get_country_details', {'fields': ['army'], 'limit': 200})
    assert not is_error and any('lowered from 200' in note for note in lowered['notes'])
    assert cut_note(lowered) and not advice(lowered)


# finding claims1-21
def test_the_briefing_sample_of_technologies_is_not_flagged_as_a_cut_list(tmp_path):
    few = ok(army(tmp_path / 'few', technologies=1), 'hoi4_get_campaign_briefing')
    assert 'lists_cut' not in few['data']
    many = ok(army(tmp_path / 'many', technologies=41), 'hoi4_get_campaign_briefing', limit=20)
    research = many['data']['summary']['research']
    assert research['researched_tech_count'] == 41 and len(research['technologies']['items']) == 20
    assert research['technologies']['more_in'] == 'hoi4_get_country_details(fields=["research"])'
    assert 'summary.research.technologies' not in [cut['path'] for cut in many['data'].get('lists_cut') or []]
    assert not any('higher limit' in note for note in many.get('notes') or [])   # 20 is the briefing's maximum
    full = ok(army(tmp_path / 'full', technologies=41), 'hoi4_get_country_details', fields=['research'], limit=200)
    assert len(full['data']['sections']['research']['technologies']['items']) == 41


# finding invariants-13
# finding performance-10
def test_the_briefing_carries_the_factory_summary_once(tmp_path):
    wire, text, is_error = presenter(army(tmp_path)).call('hoi4_get_campaign_briefing', {})
    assert not is_error, text
    summary, metrics = wire['data']['summary']['factory_summary'], wire['data']['metrics']
    assert summary['factories_owned']['civilian'] == 6 and summary['active_military'] == 3
    assert not {key for key, value in summary.items() if key in metrics and metrics[key] == value}
    assert metrics['factories_in'] == 'summary.factory_summary' and 'political_power' in metrics
    assert text.count('"factories_owned"') == 1


# finding invariants-24
def test_the_briefing_names_the_templates_of_the_division_mix(tmp_path):
    mix = ok(army(tmp_path), 'hoi4_get_campaign_briefing')['data']['summary']['division_template_distribution']
    assert mix == {'Infantry': 3, 'Light Tanks': 1}
    same_name = army(tmp_path / 'same', templates=(('Infantry', 2), ('Infantry', 2)))
    assert ok(same_name, 'hoi4_get_campaign_briefing')['data']['summary']['division_template_distribution'] == {'Infantry': 4}


# finding service-02
# finding actions-21
# finding claims1-13
def test_an_existing_category_is_not_answered_as_no_category_matched(tmp_path):
    svc = actors(tmp_path)
    typo = actions(svc, category='zzzz')
    assert typo['match'] == 'no decision category matched "zzzz"; omit category to list them all'
    assert 'match' not in actions(svc, category='SPR_open')
    # Hidden by its own visible rule, all of its decisions hidden, closed to this country: three real categories.
    for category, key in (('civil', 'SPR_civil_war'), ('SPR_recovering', 'SPR_recovering'), ('civil war', 'SPR_recovering'), ('GER_stuff', 'GER_stuff')):
        data = actions(svc, category=category)
        assert data['decisions']['decisions_total'] == 0
        assert 'no decision category matched' not in json.dumps(data), category
        assert any(key in label for label in data['matched_categories'])
        # Either a sentence says why nothing is shown, or the category itself is listed with the decisions the game hides.
        listed = data['decisions']['categories']
        assert all(row.get('not_visible_yet') for row in listed) if listed else 'matching' in data['match'], category
    assert actions(svc, category='GER_stuff', tag='GER')['decisions']['decisions_total'] == 1


# finding actions-20
def test_the_legend_defines_failed_total_and_hidden(tmp_path):
    svc = actors(tmp_path)
    data = actions(svc)
    row = next(d for c in data['decisions']['categories'] for d in c['decisions'] if d['key'] == 'SPR_four')
    assert len(row['failed']) == 3 and row['failed_total'] == 4          # the full count, as the legend now says
    assert 'beyond the ones listed' not in data['legend'] and 'the full number of failed' in data['legend']
    cut = actions(svc, limit=2)
    assert [c for c in cut['decisions']['categories'] if c.get('hidden')]
    assert 'hidden on a category = how many of its decisions were left out of this answer by limit' in cut['legend']


# finding regress3-17
# finding service-05
def test_rules_missing_from_the_game_folder_are_unknown_not_zero(tmp_path):
    svc = actors(tmp_path)                                               # decisions are there, common/ideas is not
    laws = ok(svc, 'hoi4_get_available_actions', include='laws')['data']
    assert 'laws' not in laws and 'unknown, not zero' in laws['laws_note']
    empty = service(tmp_path / 'empty', save_text(ACTORS, {1: 'SPR', 2: 'GER'}), game=game_folder(tmp_path / 'empty' / 'game'))
    decisions = actions(empty)['decisions']
    assert decisions['decisions_total'] == 0 and 'unknown, not zero' in decisions['note']


# finding intel5-21
# finding service-16
def test_a_missing_resource_ledger_is_not_a_wrong_resource_name(tmp_path):
    ledger = 'units={} resources={ produced={ steel=12 } to_use={ { steel=3 } { steel=0 } { steel=-2 } } imported={ } }'
    svc = service(tmp_path, save_text({'SPR': ledger, 'CCC': 'units={}'}, {1: 'SPR'}))
    assert [row['resource'] for row in ok(svc, 'hoi4_get_resources', resource='steel')['data']['resources']] == ['steel']
    assert 'no resource named "zzz"' in ok(svc, 'hoi4_get_resources', resource='zzz')['data']['match']
    assert ok(svc, 'hoi4_get_resources', tag='CCC')['data'] == {'tag': 'CCC', 'layout_present': False}
    named = ok(svc, 'hoi4_get_resources', tag='CCC', resource='steel')['data']
    assert named['layout_present'] is False
    assert 'no resource ledger' in named['match'] and 'unknown, not zero' in named['match']
    assert 'no resource named' not in named['match'] and 'omit resource' not in named['match']


# finding claims2-13
def test_a_repeated_block_name_is_announced_and_every_block_can_be_read(tmp_path):
    svc = service(tmp_path, save_text({'SPR': 'politics={ ruling_party=fascism } dup={ first=1 } dup={ second=2 }'}, {1: 'SPR'}))
    listing = ok(svc, 'hoi4_inspect_country_section', section='?')['data']
    assert listing['repeated'] == {'dup': 2} and 'dup#2' not in listing['sections']
    first = ok(svc, 'hoi4_inspect_country_section', section='dup')['data']
    assert 'first=1' in first['content'] and first['blocks_with_this_name'] == 2 and first['block'] == 1
    second = ok(svc, 'hoi4_inspect_country_section', section='dup#2')['data']
    assert 'second=2' in second['content'] and second['block'] == 2
    assert ok(svc, 'hoi4_search_save', section='dup#2', query='second')['data']['match_count'] == 1
    assert ok(svc, 'hoi4_search_save', section='dup', query='second')['data']['blocks_with_this_name'] == 2
    assert failed(svc, 'hoi4_inspect_country_section', section='dup#3')['code'] == 'SECTION_NOT_FOUND'
    assert 'blocks_with_this_name' not in ok(svc, 'hoi4_inspect_country_section', section='politics')['data']


# finding service-08
def test_a_raw_page_can_be_made_smaller(tmp_path):
    svc = service(tmp_path, save_text({'SPR': 'rawblock={ %s }' % ' '.join('value_%d=%d' % (i, i) for i in range(2000))}, {1: 'SPR'}))
    page = lambda **args: ok(svc, 'hoi4_inspect_country_section', section='rawblock', **args)['data']
    assert len(page()['content']) == 8000
    small = page(page_chars=1000)
    assert len(small['content']) == 1000 and small['next_offset'] == 1000
    assert len(page(page_chars=10)['content']) == 200            # brought to the smallest page, not reset to the largest
    assert len(page(page_chars=10 ** 6)['content']) == 8000


# finding actions-10
# finding claims1-24
def test_the_legend_explains_only_the_parts_that_were_asked_for(tmp_path):
    svc = actors(tmp_path)
    laws = ok(svc, 'hoi4_get_available_actions', include='laws')['data']['legend']
    assert 'based_on_estimate' in laws and 'hidden on a category' not in laws and 'leads_to' not in laws
    decisions = ok(svc, 'hoi4_get_available_actions', include='decisions')['data']['legend']
    assert 'hidden on a category' in decisions and 'leads_to' not in decisions and 'based_on_estimate' not in decisions
    assert 'leads_to' in ok(svc, 'hoi4_get_available_actions', include='focuses')['data']['legend']


# finding surface-04
def test_a_country_without_a_diplomacy_block_does_not_report_that_it_justifies_nothing(tmp_path):
    body = 'stability=0.5 war_support=0.5 politics={ political_power=10 ruling_party=neutrality }'
    svc = service(tmp_path, save_text({'SPR': body, 'GER': body + ' diplomacy={ }'}, {1: 'SPR', 2: 'GER'}))
    without = ok(svc, 'hoi4_get_country_details', fields=['diplomacy'])['data']['sections']['diplomacy']
    assert without['layout_present'] is False and 'active_justifications' not in without
    saved = ok(svc, 'hoi4_get_country_details', tag='GER', fields=['diplomacy'])['data']['sections']['diplomacy']
    assert saved['layout_present'] is True and saved['active_justifications'] == []
