"""Country arguments: tags, in-game names, everyday names and typos; the country list and comparison."""
from __future__ import annotations

from hoi4_copilot.service import EVERYDAY_NAMES

from _builders_service import failed, game_folder, ok, save_text, service

WORLD = {
    'SPR': 'Nationalist Spain', 'SPA': 'Republican Spain', 'CHI': 'China', 'PRC': 'Communist China',
    'ENG': 'United Kingdom', 'RAJ': 'British Raj', 'NIR': 'Northern Ireland', 'KOR': 'Korea',
    'USA': 'United States', 'SOV': 'Soviet Union', 'HOL': 'Netherlands', 'POR': 'Portugal',
    'GER': 'German Reich', 'DDR': 'East Germany', 'WGR': 'West Germany', 'ALG': 'Algeria', 'NGR': 'Niger',
    'UKR': 'Ukraine', 'POL': 'Poland', 'FRA': 'France',
}


def world(tmp_path, names=WORLD, owners=None, with_game=True):
    """Every country owns one state unless `owners` says which tags do."""
    owners = list(names) if owners is None else owners
    save = save_text({tag: None for tag in names}, {i + 1: tag for i, tag in enumerate(owners)})
    game = game_folder(tmp_path / 'game', names) if with_game else None
    return service(tmp_path, save, game=game)


def resolved(svc, text):
    """The tag a country argument is taken for, or the error code."""
    result = svc.invoke('hoi4_get_country_details', {'tag': text, 'fields': ['overview']})
    return result['data']['tag'] if result.get('success') else result['error']['code']


def listed(svc, query, **args):
    return [row['tag'] for row in ok(svc, 'hoi4_list_countries', query=query, **args)['data']['items']]


# finding service-01
# finding tolerance-03
def test_a_shared_adjective_or_demonym_never_selects_another_country(tmp_path):
    svc = world(tmp_path)
    assert resolved(svc, 'Communist China') == 'PRC'
    assert resolved(svc, 'Nationalist Spian') == 'SPR'          # a real typo is still tolerated
    for text, wrong in (('Nationalist China', 'SPR'), ('Communist Spain', 'PRC'), ('Republican China', 'SPA'), ('Northern Korea', 'NIR')):
        got = resolved(svc, text)
        assert got != wrong and got in ('CHI', 'SPR', 'SPA', 'KOR', 'COUNTRY_NOT_FOUND'), (text, got)
    for text in ('British', 'Brits', 'the British'):
        assert resolved(svc, text) == 'ENG', text               # never the British Raj
    error = failed(svc, 'hoi4_get_country_details', tag='Nationalist China')
    assert error['code'] == 'COUNTRY_NOT_FOUND' and error['candidates']


# finding service-04
def test_a_name_prefers_the_country_that_owns_a_state(tmp_path):
    names = dict(SPA='Nationalist Spain', SPR='Spanish Republic', SOV='Soviet Union', RUS='Russia', FRA='France')
    svc = world(tmp_path, names, owners=['SPA', 'SOV', 'FRA'])   # SPR and RUS are in the save but own nothing
    assert resolved(svc, 'Spain') == 'SPA'                       # the everyday table lists SPR first
    assert resolved(svc, 'Russia') == 'SOV'                      # the exact name sits on the landless RUS
    landless = ok(svc, 'hoi4_get_country_details', tag='Spanish Republic', fields=['overview'])
    assert landless['data']['tag'] == 'SPR'
    assert any('owns no state' in note for note in landless['notes']), landless['notes']


# finding tolerance-24
def test_everyday_names_with_an_article_or_dots_resolve_and_plain_words_get_no_candidates(tmp_path):
    svc = world(tmp_path)
    for text, tag in (('UK', 'ENG'), ('U.K.', 'ENG'), ('The UK', 'ENG'), ('the US', 'USA'), ('U.S.A.', 'USA'), ('the USSR', 'SOV')):
        assert resolved(svc, text) == tag, text
    for text in ('enemy', 'allies', 'all', 'mine'):
        error = failed(svc, 'hoi4_get_country_details', tag=text)
        assert error['code'] == 'COUNTRY_NOT_FOUND'
        assert 'candidates' not in error and 'Closest' not in error['help'], (text, error)


# finding tolerance-02
# finding claims2-09
# finding service-03
def test_the_country_list_finds_every_name_the_country_arguments_accept(tmp_path):
    svc = world(tmp_path)
    assert all(EVERYDAY_NAMES[name] == ('ENG',) for name in ('britain', 'uk', 'england'))
    for text in ('UK', 'England', 'Britain', 'the British', 'America', 'USSR', 'Holland', 'German Reich', 'Portugl'):
        tag = resolved(svc, text)
        assert len(tag) == 3, text
        assert listed(svc, text)[0] == tag, (text, listed(svc, text))
    # Without game files no name is loaded; the everyday name still finds the tag, and only that tag.
    bare = world(tmp_path / 'bare', with_game=False)
    assert resolved(bare, 'Portugal') == 'POR' and listed(bare, 'Portugal') == ['POR']


# finding claims2-08
def test_an_exact_tag_is_the_first_row_of_the_country_list(tmp_path):
    svc = world(tmp_path)
    assert listed(svc, 'GER')[0] == 'GER'                         # before Algeria and Niger, which contain "ger"
    assert set(listed(svc, 'GER')) >= {'GER', 'ALG', 'NGR'}
    assert listed(svc, 'GER', limit=1) == ['GER']
    assert listed(svc, 'GER, SPR') == ['GER', 'SPR']


# finding claims2-19
# finding regress3-11
# finding service-23
def test_a_comma_list_searches_every_term_and_tolerates_a_typo(tmp_path):
    svc = world(tmp_path)
    short = ok(svc, 'hoi4_list_countries', query='Q01, GER')['data']
    assert [row['tag'] for row in short['items']] == ['GER'] and short['not_found'] == ['q01']
    query = ','.join(['Q%02d' % i for i in range(52)] + ['GER'])  # 53 terms inside the 250-character limit
    assert len(query) <= 250
    long = ok(svc, 'hoi4_list_countries', query=query, limit=200)['data']
    assert [row['tag'] for row in long['items']] == ['GER']
    assert len(long['not_found']) == 52 and 'match' not in long
    typo = ok(svc, 'hoi4_list_countries', query='Portugl, Untied Kingdom')['data']
    assert {row['tag'] for row in typo['items']} >= {'POR', 'ENG'}
    assert 'no exact or close match' not in typo.get('match', '')
    nothing = ok(svc, 'hoi4_list_countries', query='Q01, Q02')['data']
    assert nothing['total'] == 0 and nothing['match'] == 'no exact or close match'


# finding tolerance-17
def test_spellings_of_one_country_are_compared_once(tmp_path):
    svc = world(tmp_path)
    tags = lambda result: [row['tag'] for row in result['data']['comparison']]
    assert tags(ok(svc, 'hoi4_compare_countries', tags=['SPR', 'spr', 'ENG'])) == ['SPR', 'ENG']
    merged = ok(svc, 'hoi4_compare_countries', tags=['UK', 'ENG', 'Britain', 'England', 'SPR'])
    assert tags(merged) == ['ENG', 'SPR']
    assert any('compared once' in note for note in merged['notes'])
    thirteen = ['SPR', 'spr', 'Spr', 'sPr', 'spR', 'SPr', 'sPR', 'ENG', 'eng', 'Eng', 'UK', 'Britain', 'POR']
    assert sorted(tags(ok(svc, 'hoi4_compare_countries', tags=thirteen))) == ['ENG', 'POR', 'SPR']
    too_many = failed(svc, 'hoi4_compare_countries', tags=list(WORLD)[:13])
    assert too_many['code'] == 'INVALID_TAGS'
