"""What the documents promise about a modded campaign, a country named by its cosmetic tag,
and the oldest Python 3.11 releases."""
from __future__ import annotations

from hoi4_copilot import clausewitz

from _builders_service import game_folder, ok, save_text, service

NAMES = {'SPR': 'Spain', 'ENG': 'United Kingdom', 'RAJ': 'British Raj'}


def modded(tmp_path, extra, with_game=True):
    save = save_text({'SPR': None}, {1: 'SPR'}, extra=extra)
    game = game_folder(tmp_path / 'game', NAMES) if with_game else None
    return service(tmp_path, save, game=game)


def codes(result):
    return [warning['code'] for warning in result['warnings']]


# finding docs-13
def test_a_save_that_lists_mods_says_that_mod_files_are_not_read(tmp_path):
    result = ok(modded(tmp_path, 'mods={ "mod/ugc_1.mod" "mod/ugc_2.mod" }\n'), 'hoi4_get_country_details', fields=['overview'])
    warning = next(w for w in result['warnings'] if w['code'] == 'MODS_NOT_READ')
    assert warning['mods'] == 2 and '2 mods' in warning['message'] and 'not from mod files' in warning['message']


# finding docs-13
def test_a_save_without_mods_gets_no_mod_warning(tmp_path):
    for number, extra in enumerate(('', 'mods={ }\n')):
        result = ok(modded(tmp_path / str(number), extra), 'hoi4_get_country_details', fields=['overview'])
        assert 'MODS_NOT_READ' not in codes(result)


# finding docs-13
def test_without_game_files_only_the_missing_game_folder_is_reported(tmp_path):
    result = ok(modded(tmp_path, 'mods={ "mod/ugc_1.mod" }\n', with_game=False), 'hoi4_get_country_details', fields=['overview'])
    assert 'GAME_FILES_NOT_FOUND' in codes(result) and 'MODS_NOT_READ' not in codes(result)


# finding docs-16
def test_a_cosmetic_tag_shown_by_the_country_list_names_that_country(tmp_path):
    countries = {'SPR': None, 'ENG': None, 'RAJ': 'cosmetic_tag="RAJ_UK" stability=0.5 war_support=0.5 politics={ political_power=10 ruling_party=neutrality }'}
    svc = service(tmp_path, save_text(countries, {1: 'SPR', 2: 'ENG', 3: 'RAJ'}), game=game_folder(tmp_path / 'game', NAMES))
    listed = ok(svc, 'hoi4_list_countries', query='RAJ_UK')
    assert [(row['tag'], row['cosmetic_tag']) for row in listed['data']['items']] == [('RAJ', 'RAJ_UK')]
    result = ok(svc, 'hoi4_get_country_details', tag='raj_uk', fields=['overview'])
    assert result['data']['tag'] == 'RAJ'
    assert any('"raj_uk" was read as RAJ' in note for note in result['notes'])


# finding docs-16
def test_a_cosmetic_tag_carried_by_two_countries_names_neither(tmp_path):
    body = 'cosmetic_tag="SHARED_NAME" stability=0.5 war_support=0.5 politics={ political_power=10 ruling_party=neutrality }'
    svc = service(tmp_path, save_text({'SPR': None, 'ENG': body, 'RAJ': body}, {1: 'SPR', 2: 'ENG', 3: 'RAJ'}), game=game_folder(tmp_path / 'game', NAMES))
    result = svc.invoke('hoi4_get_country_details', {'tag': 'SHARED_NAME', 'fields': ['overview']})
    assert not result.get('success') and result['error']['code'] == 'COUNTRY_NOT_FOUND'


TOKEN_CASES = ('a!=b', 'a!b', 'a!', '!a', 'a!!=b', '!', 'a ! b', 'x != 3', 'a!=!b', '!!', 'k="v!=" z!=1',
               'a!!!=b c!d!e', 'tag!=GER has_war=yes', '!=', 'a<=b!c', 'limit = { a!=b c=1 }', 'x=1 # a!=b\ny!=2')


def tokens(pattern, text):
    return [match.group() for match in pattern.finditer(text) if not match.group().isspace()]


# finding floors-10
def test_the_tokenizer_for_old_python_3_11_reads_every_case_like_the_normal_one():
    normal, plain = clausewitz.token_pattern(clausewitz._BARE), clausewitz.token_pattern(clausewitz._BARE_PLAIN)
    assert clausewitz.sound(plain)
    if clausewitz.sound(normal):      # false only on CPython 3.11.0 to 3.11.4, where the plain form is used
        for text in TOKEN_CASES:
            assert tokens(plain, text) == tokens(normal, text), text
    assert tokens(plain, 'abc!=5') == ['abc', '!=', '5']
    assert tokens(plain, 'a!!=b') == ['a!', '!=', 'b']


# finding floors-10
def test_the_tokenizer_in_use_keeps_the_operator_apart_from_the_name():
    assert clausewitz.sound(clausewitz.TOKEN)
    entry = clausewitz.Block('abc!=5').entries()[0]
    assert (entry.key, entry.operator, entry.value) == ('abc', '!=', 5)
