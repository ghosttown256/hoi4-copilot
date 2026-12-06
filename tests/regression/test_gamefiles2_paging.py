"""hoi4_lookup_game_data: a long definition, engine constant or documentation text comes in pages.
Following <field>_next_offset must return every token exactly once, and an offset that cannot be
applied says so."""
import re

from hoi4_copilot.gamefiles import GameData, render

from _builders_gamefiles2 import data_of, lookup, pages, presented, service_of

NUMBERS = [str(1000 + i) for i in range(200)]
EFFECTS = ' '.join(f'add_political_power = {n}' for n in NUMBERS)


def joined(rows):
    return ' '.join(row['definition'] for _, row in rows)


# finding gamefiles2-01
def test_pages_of_a_long_definition_join_to_the_whole_definition(tmp_path):
    # `pad` moves the place where the 3,000th character falls inside "add_political_power = 1109".
    for pad in range(8):
        svc = service_of(tmp_path / f'pad{pad}', {
            'common/decisions/a.txt': 'cat_a = {\n long_dec = { cost = 1' + '5' * pad + ' complete_effect = { ' + EFFECTS + ' } }\n}\n'})
        full = render(GameData(tmp_path / f'pad{pad}' / 'game').index()['decision']['long_dec']['block'], definition=True)
        got = pages(svc, 'definition', query='long_dec')
        assert len(got) > 1
        assert re.findall(r'add_political_power = (\d+)', joined(got)) == NUMBERS, pad
        assert joined(got).split() == full.split(), pad
    # An event is paged by the same rule.
    svc = service_of(tmp_path / 'event', {
        'events/a.txt': 'add_namespace = my\ncountry_event = { id = my.1 title = my.1.t is_triggered_only = yes option = { name = my.1.a ' + EFFECTS + ' } }\n'})
    full = render(GameData(tmp_path / 'event' / 'game').index()['event']['my.1']['block'], definition=True)
    got = pages(svc, 'definition', query='my.1', kind='event')
    assert len(got) > 1 and joined(got).split() == full.split()


# finding claims1-05
def test_a_number_at_the_page_boundary_is_not_cut_in_half(tmp_path):
    # Move the boundary one character at a time across "army_attack_factor = 0.25": 0.25 must never read as 25.
    for shift in range(1, 40):
        body = ('cost = 1 complete_effect = { ' + 'x' * shift + ' = yes ' + 'add_stability = 0.01 ' * 139
                + 'army_attack_factor = 0.25 add_war_support = 0.75 ' + 'add_political_power = 150 ' * 60 + '}')
        gd = data_of(tmp_path / f's{shift}', {'common/decisions/long.txt': 'SPR_cat = {\n SPR_long = { ' + body + ' }\n}\n'})
        first = gd.lookup('decision', 'SPR_long')['items'][0]
        second = gd.lookup('decision', 'SPR_long', offset=first['definition_next_offset'])['items'][0]
        both = (first['definition'] + ' ' + second['definition']).split()
        at = both.index('army_attack_factor')
        assert both[at + 1:at + 3] == ['=', '0.25'], (shift, first['definition'][-28:], second['definition'][:14])


# finding regress2-03
def test_pages_of_documentation_and_wiki_text_keep_every_word(tmp_path):
    words = [f'word{i:04d}' for i in range(900)]
    svc = service_of(tmp_path, {
        'documentation/effects_documentation.md': '## long_effect\n' + ' '.join(words) + '\n',
        'wiki/Combat.html': '<html><head><title>Combat - Hearts of Iron 4 Wiki</title></head><body><div id="mw-content-text"><p>'
                            + ' '.join(words) + '</p></div></body></html>'})
    for args in (dict(query='long_effect', kind='documentation'), dict(query='Combat', kind='wiki')):
        got = pages(svc, 'text', **args)
        assert len(got) > 1
        assert ' '.join(row['text'] for _, row in got).split() == words, args
        assert got[1][1]['text_chars'] == len(' '.join(words))


# finding tolerance-01
def test_next_offset_is_where_the_page_ended_and_no_page_starts_inside_a_token(tmp_path):
    body = ' '.join(f'add_political_power = {i}' for i in range(900))
    svc = service_of(tmp_path, {'common/decisions/long.txt': 'generic_cat = { very_long_decision = { cost = 1 complete_effect = { ' + body + ' } } }\n'})
    got = pages(svc, 'definition', query='very_long_decision')
    assert len(got) > 3 and got[0][1]['definition_chars'] > 20000
    seen = {int(n) for n in re.findall(r'add_political_power = (\d+)', joined(got))}
    assert seen == set(range(900))
    for offset, row in got[:-1]:
        # Nothing but the white space at the cut lies between the returned text and the next offset.
        assert row['definition_next_offset'] - (offset + len(row['definition'])) <= 1
    for _, row in got[1:]:
        first = row['definition'].split()[0]
        assert first in ('add_political_power', '=', '}') or first.isdigit(), row['definition'][:24]


# finding protocol-21
def test_an_offset_past_the_end_says_so_instead_of_an_empty_full_definition(tmp_path):
    long_effects = ' '.join(f'add_political_power = {i}' for i in range(400))
    svc = service_of(tmp_path, {'common/decisions/SPR.txt':
                                'SPR_recovering = {\n SPR_short = { cost = 40 remove_effect = { add_political_power = 5 } }\n'
                                ' SPR_long_decision = { cost = 10 complete_effect = { ' + long_effects + ' } }\n}\n'})
    full = lookup(svc, query='SPR_short')['items'][0]['definition']
    assert lookup(svc, query='SPR_short', offset=10)['items'][0]['definition'] == full[10:]
    row = lookup(svc, query='SPR_short', offset=999999)['items'][0]
    assert row['definition'] == '' and row['definition_chars'] == len(full)
    assert 'past the end' in row['definition_offset_note']
    # The ordinary way to get there: two hits, one long; its next offset is applied to the short one too.
    both = 'SPR_short, SPR_long_decision'
    nxt = next(r for r in lookup(svc, query=both)['items'] if r['key'] == 'SPR_long_decision')['definition_next_offset']
    rows = {r['key']: r for r in presented(svc, query=both, offset=nxt)['data']['items']}
    assert rows['SPR_long_decision']['definition']
    assert rows['SPR_short']['definition'] == '' and rows['SPR_short']['definition_chars'] == len(full)


# finding gamefiles2-16
def test_a_cut_engine_constant_continues_and_an_unused_offset_is_named(tmp_path):
    big = ''.join(f'\t\t{i}.5, -- ENTRY NUMBER {i}\n' for i in range(120))
    files = {
        'common/defines/00_defines.lua': 'NDefines = {\nNMilitary = {\n\tSMALL = 4, -- small\n\tBIG_LIST = {\n' + big + '\t},\n},\n}\n',
        'common/decisions/d.txt': 'cat = { good_dec = { cost = 5 } ' + ' '.join(f'other_dec_{i} = {{ cost = {i} }}' for i in range(4)) + ' }\n',
        'common/doctrines/subdoctrines/sea/cap.txt': 'naval_gunfire_support = { track = capital_ships name = SUB_NGS xp_cost = 100 shore_bombardment_bonus = 0.25 }\n',
    }
    svc = service_of(tmp_path, files)
    got = pages(svc, 'definition', query='BIG_LIST', kind='define')
    assert len(got) > 1 and got[0][1]['definition_truncated'] is True
    text = '\n'.join(row['definition'] for _, row in got)
    assert all(f'ENTRY NUMBER {i}' in text for i in range(120))
    # Rows that have no paged text: the answer says that the offset did nothing.
    gd = GameData(tmp_path / 'game')
    assert 'offset_note' in gd.lookup('subdoctrine', 'naval_gunfire_support', offset=50)
    assert 'offset_note' in gd.lookup('decision', 'dec', offset=50)          # five hits: names only
    assert 'offset_note' not in gd.lookup('decision', 'good_dec', offset=3)


# finding gamefiles2-25
def test_pages_join_to_the_definition_at_any_page_size(tmp_path):
    gd = data_of(tmp_path, {'common/decisions/a.txt': 'cat_a = {\n long_dec = { cost = 1 complete_effect = { ' + EFFECTS + ' } }\n}\n'})
    full = render(gd.index()['decision']['long_dec']['block'], definition=True)
    for size in (40, 333, 1000, 2999, 3000, len(full) - 1, len(full)):
        parts, offset = [], 0
        for _ in range(400):
            row = gd.lookup('decision', 'long_dec', max_chars=size, offset=offset)['items'][0]
            assert len(row['definition']) <= size
            parts.append(row['definition'])
            if 'definition_next_offset' not in row:
                break
            assert row['definition_truncated'] is True and row['definition_chars'] == len(full)
            offset = row['definition_next_offset']
        assert ' '.join(parts).split() == full.split(), size
