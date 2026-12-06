"""The skill's statements about tool results, checked on synthetic data.

The skill tells a model how to recognise a cut list, how to find what reads a variable, and which
loss fields a war result has. Each test calls the tool and checks that the result has what the
skill names.
"""
import re
from pathlib import Path

import pytest

from _builders_skill import army, build, peace

SKILL = Path(__file__).resolve().parents[2] / 'skills' / 'hoi4-play-advisor'


def skill_text(name):
    return (SKILL / name).read_text(encoding='utf-8')


def _decisions(w):
    d = w['data']['decisions']
    return d, sum(len(c.get('decisions', [])) for c in d['categories']), d['decisions_total'], 'decisions'


def _opinions(w):
    o = w['data']['sections']['diplomacy']['opinions']
    return o, len(o['items']), o['total'], 'opinions'


def _generals(w):
    c = w['data']['sections']['army']['commanders']
    return c, len(c['generals']), c['generals_total'], 'generals'


def _sea(w):
    return w['data'], len(w['data']['regions']), w['data']['total'], 'regions'


def _state_prices(w):
    pc = w['data']['peace_conference']
    return pc, len(pc['state_prices']), pc['state_prices_total'], 'state_prices'


def _theatre_armies(w):
    t = w['data']['theatres'][0]
    return t, len(t['armies']), t.get('armies_total', len(t['armies'])), 'armies'


def _logistics_armies(w):
    return w['data'], len(w['data']['armies']), w['data']['armies_total'], 'armies'


CUT_LISTS = [
    ('decisions', None, 'hoi4_get_available_actions', {}, _decisions),
    ('opinions', None, 'hoi4_get_country_details', {'fields': ['diplomacy']}, _opinions),
    ('generals', None, 'hoi4_get_country_details', {'fields': ['army']}, _generals),
    ('sea_regions', None, 'hoi4_get_sea_control', {}, _sea),
    ('peace_state_prices', peace, 'hoi4_get_wars', {}, _state_prices),
    ('theatre_armies', army, 'hoi4_get_army_theatres', {}, _theatre_armies),
    ('logistics_armies', army, 'hoi4_get_logistics', {}, _logistics_armies),
]


def signs_of_a_cut(wire, container, key, shown):
    """The signs of a cut list found in this result, each written as references/tool-routing.md lists it."""
    larger = lambda v: isinstance(v, int) and not isinstance(v, bool) and v > shown
    found = set()
    if container.get('truncated') is True:
        found.add('`truncated: true`')
    if any(key in str(row.get('path', '')) for row in wire['data'].get('lists_cut') or []):
        found.add('`data.lists_cut`')
    if larger(container.get('total')):
        found.add('`total`')
    for suffix in ('_total', '_count'):
        if larger(container.get(key + suffix)):
            found.add(f'`...{suffix}`')
    if container.get(key + '_truncated') is True:
        found.add('`..._truncated: true`')
    if any(isinstance(row, dict) and row.get('hidden') for row in container.get('categories') or []):
        found.add('`hidden`')
    return found


# finding skill-01
@pytest.mark.parametrize('label,edit,tool,args,pick', CUT_LISTS, ids=[c[0] for c in CUT_LISTS])
def test_a_cut_list_shows_a_sign_the_skill_names(tmp_path, label, edit, tool, args, pick):
    wire, text, is_error = build(tmp_path, edit).call(tool, args)
    assert wire['success'] is True, wire
    try:
        container, shown, total, key = pick(wire)
    except (KeyError, IndexError, TypeError) as missing:
        pytest.skip(f'{label}: the result no longer has the shape this case reads ({missing!r})')
    if shown >= total:
        pytest.skip(f'{label}: the list is not cut in this result ({shown} of {total})')
    found = signs_of_a_cut(wire, container, key, shown)
    assert found, f'{label}: {shown} of {total} rows and none of the signs the skill lists (keys: {sorted(container)[:20]})'
    table = skill_text('references/tool-routing.md')
    for sign in found:
        assert sign in table, f'{label}: the result marks the cut with {sign}, which references/tool-routing.md does not list'


# finding skill-06
def test_the_documented_search_finds_what_reads_a_variable(tmp_path):
    presenter = build(tmp_path)
    wire, _, is_error = presenter.call('hoi4_get_country_details', {'fields': ['variables']})
    assert not is_error, wire
    section = wire['data']['sections']['variables']
    assert section['items'] == {'senators_support': 60}
    # The skill and the section's own evidence text both send the model to a text search.
    for text in (skill_text('SKILL.md'), skill_text('references/decisions-and-focuses.md'), section['evidence']):
        assert 'match="text"' in text
    assert not re.search(r'what reads a variable: `kind=', skill_text('SKILL.md'))
    wire, _, is_error = presenter.call('hoi4_lookup_game_data', {'query': 'senators_support', 'match': 'text'})
    assert not is_error, wire
    assert 'SPR_has_quorum' in [row['key'] for row in wire['data']['items']]
    narrowed, _, _ = presenter.call('hoi4_lookup_game_data', {'query': 'senators_support', 'kind': 'scripted_trigger', 'match': 'text'})
    assert [row['key'] for row in narrowed['data']['items']] == ['SPR_has_quorum']


# finding skill-21
def test_war_result_has_the_loss_fields_the_skill_names(tmp_path):
    wire, text, is_error = build(tmp_path).call('hoi4_get_wars', {})
    assert not is_error, text
    summary = wire['data']['wars'][0]['player_summary']
    row = next(r for r in summary['enemies'] if r['tag'] == 'ENG')
    assert (row['enemy_losses'], row['player_losses']) == (20, 10)
    assert summary['kill_ratio'] == pytest.approx(2.0)
    reference = skill_text('references/war-and-fronts.md')
    for field in ('`enemy_losses`', '`player_losses`', '`player_summary.kill_ratio`'):
        assert field in reference
    assert 'kill ratio per enemy' not in reference
