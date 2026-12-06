"""Which files the game-file index reads and how: the cache stamp, the engine constants (Lua),
localisation lines, file paths on Windows, and a game folder without common/."""
import time
from pathlib import Path, PureWindowsPath


import hoi4_copilot.gamefiles as gamefiles
from hoi4_copilot.gamefiles import DEFINE_LINE, GameData, _game_sources, clean, game_data, loc_entry

from _builders_gamefiles1 import call, game_data_of, rewrite, service_of, write_game

SOURCES = {
    'history/general/00_generic.txt': 'generate_character = { token_base = generic_general name = "Old Name" corps_commander = { skill = 1 } }\n',
    'history/states/1-Castile.txt': 'state = { id = 1 resources = { steel = 10 } }\n',
    'wiki/Naval_warfare.html': '<html><title>Naval warfare - Hearts of Iron 4 Wiki</title><div id="mw-content-text">OLD wiki text about convoys</div></html>',
    'common/units/infantry.txt': 'sub_units = { infantry = { combat_width = 2 } }\n',
    'common/decisions/d.txt': 'SPR_cat = { SPR_x = { cost = 40 } }\n',
    'common/defines/00_defines.lua': 'NDefines = {\nNCountry = {\n\tSTATE_VALUE_BASE = 10,\n},\n}\n',
}


# finding gamefiles1-11
def test_every_file_the_index_reads_is_in_the_cache_stamp_and_an_edit_gives_new_data(tmp_path):
    game = write_game(tmp_path, SOURCES)
    stamped = {path.relative_to(game).as_posix() for path in _game_sources(game)}
    assert set(SOURCES) <= stamped, sorted(set(SOURCES) - stamped)
    assert game_data(game).index()['character']['generic_general']['name_key'] == 'Old Name'
    assert game_data(game).state_value_rules()['resources'] == {1: {'steel': 10.0}}
    assert game_data(game).wiki()['Naval_warfare']['text'] == 'OLD wiki text about convoys'
    first = game_data(game)
    assert game_data(game) is first                     # nothing changed: the same data is served
    rewrite(game / 'history/general/00_generic.txt', 'generate_character = { token_base = generic_general name = "New Name After The Patch" }\n')
    assert game_data(game).index()['character']['generic_general']['name_key'] == 'New Name After The Patch'
    rewrite(game / 'history/states/1-Castile.txt', 'state = { id = 1 resources = { steel = 9999 aluminium = 5 } }\n')
    assert game_data(game).state_value_rules()['resources'] == {1: {'steel': 9999.0, 'aluminium': 5.0}}
    rewrite(game / 'wiki/Naval_warfare.html', SOURCES['wiki/Naval_warfare.html'].replace('OLD wiki text', 'NEW and longer wiki text'))
    assert game_data(game).wiki()['Naval_warfare']['text'] == 'NEW and longer wiki text about convoys'


# finding regress2-09
def test_a_lookup_sees_an_edited_character_template_wiki_page_or_decision_on_the_next_call(tmp_path):
    svc = service_of(tmp_path, SOURCES)
    game = tmp_path / 'game'

    def keys(**args):
        return [row['key'] for row in call(svc, 'hoi4_lookup_game_data', **args).get('items', [])]
    assert keys(query='generic_general', kind='character') == ['generic_general']
    assert 'OLD wiki text' in call(svc, 'hoi4_lookup_game_data', query='naval warfare', kind='wiki')['items'][0]['text']
    assert 'cost = 40' in call(svc, 'hoi4_lookup_game_data', query='SPR_x')['items'][0]['definition']
    rewrite(game / 'history/general/00_generic.txt', 'generate_character = { token_base = new_admiral name = NEW navy_leader = { skill = 1 } }\n')
    assert keys(query='new_admiral', kind='character') == ['new_admiral']
    assert keys(query='generic_general', kind='character') == []
    rewrite(game / 'wiki/Naval_warfare.html', SOURCES['wiki/Naval_warfare.html'].replace('OLD wiki text', 'NEW wiki text, with more of it,'))
    assert 'NEW wiki text' in call(svc, 'hoi4_lookup_game_data', query='naval warfare', kind='wiki')['items'][0]['text']
    rewrite(game / 'common/decisions/d.txt', 'SPR_cat = { SPR_x = { cost = 75 } }\n')
    assert 'cost = 75' in call(svc, 'hoi4_lookup_game_data', query='SPR_x')['items'][0]['definition']


# finding performance-15
def test_one_status_call_checks_the_game_files_for_changes_once(tmp_path, monkeypatch):
    files = {f'common/decisions/d_{i:03d}.txt': f'GEN_cat = {{ GEN_decision_{i:03d} = {{ cost = 25 }} }}\n' for i in range(120)}
    svc = service_of(tmp_path, files)
    call(svc, 'hoi4_get_server_status')                 # builds the index
    sources = len(_game_sources(tmp_path / 'game'))
    assert sources >= 120
    stamped = []
    real = gamefiles.file_stamp

    def counted(paths):
        paths = list(paths)
        stamped.append(len(paths))
        return real(paths)
    monkeypatch.setattr(gamefiles, 'file_stamp', counted)
    call(svc, 'hoi4_get_server_status')
    assert stamped.count(sources) == 1, stamped


LUA = '''-- header
NDefines = {

NGame = {
	START_DATE = "1936.1.1.12",
	GAME_SPEED_SECONDS = { 2.0, 0.5, 0.2, 0.1, 0.0 }, -- game speeds for each level.
},

NCountry = {
	STATE_VALUE_BASE = 10,
	--[[ a block comment that
	OLD_VALUE = 99,   -- switched off by the block comment
	spans lines ]]
	POPULATION_YEARLY_GROWTH_BASE = 0.015,
	--[[ one line ]] ONE_LINE = 3,
	DUPLICATE = 1,
	DUPLICATE = 2,		-- Lua keeps the last assignment
	NEGATIVE = -0.5,
	EXPR = 0.5 * 2,	-- an expression
	RANGE = 10 - 4,
	AFTER = 7,
},
	NIndented = {
		INDENTED_VALUE = 4,
	},
NFocus = {
	FOCUS_POINT_DAYS = 7,
},
}
'''


# finding gamefiles1-17
def test_engine_constants_follow_lua_for_block_comments_repeats_expressions_and_indented_tables(tmp_path):
    gd = game_data_of(tmp_path, {'common/defines/00_defines.lua': LUA})
    defines = gd.index()['define']
    assert 'NCountry.OLD_VALUE' not in defines
    assert gd.define_number('NCountry.POPULATION_YEARLY_GROWTH_BASE') == 0.015   # the line after the block comment is read
    assert gd.define_number('NCountry.DUPLICATE') == 2
    assert 'NCountry.INDENTED_VALUE' not in defines and gd.define_number('NIndented.INDENTED_VALUE') == 4
    assert gd.define_number('NCountry.STATE_VALUE_BASE') == 10 and gd.define_number('NCountry.NEGATIVE') == -0.5
    assert gd.define_number('NCountry.AFTER') == 7 and gd.focus_point_days() == 7
    assert gd.define_numbers('NGame.GAME_SPEED_SECONDS') == [2.0, 0.5, 0.2, 0.1, 0.0]
    assert defines['NGame.START_DATE']['text'] == '"1936.1.1.12"'
    assert gd.define_number('NCountry.ONE_LINE') == 3                            # a block comment that ends on its line
    # An expression of numbers is worked out as Lua does, and stays visible next to its result.
    assert gd.define_number('NCountry.EXPR') == 1.0 and defines['NCountry.EXPR']['text'] == '1  -- = 0.5 * 2; an expression'
    assert gd.define_number('NCountry.RANGE') == 6 and gd.define_numbers('NCountry.RANGE') == [6]


# finding gamefiles1-23
def test_a_very_long_line_of_blanks_in_the_engine_constants_is_read_in_linear_time(tmp_path):
    def line(blanks):
        return '\tSOME_DEFINE = 1' + ' ' * blanks + 'x' + ' ' * blanks + 'y'
    # 400 KB: the 1.0.0 pattern retried from every blank and needed minutes here; a linear one needs milliseconds.
    started = time.perf_counter()
    assert DEFINE_LINE.match(line(200_000)).group(1) == 'SOME_DEFINE'
    assert time.perf_counter() - started < 5
    gd = game_data_of(tmp_path, {'common/defines/00_defines.lua': 'NDefines = {\nNGame = {\n\tSTART_DATE = "1936.1.1.12",\n' + line(200_000) + '\n},\n}\n'})
    started = time.perf_counter()
    defines = gd.index()['define']
    assert time.perf_counter() - started < 5
    assert defines['NGame.START_DATE']['text'] == '"1936.1.1.12"' and 'NGame.SOME_DEFINE' in defines


# finding gamefiles1-19
def test_a_localisation_line_without_a_blank_is_read_and_every_colour_code_is_removed(tmp_path):
    assert loc_entry(' KEY:0 "With a space"') == ('KEY', 'With a space')
    assert loc_entry(' KEY: "No number"') == ('KEY', 'No number')
    assert loc_entry(' KEY:0"No space before the quote"') == ('KEY', 'No space before the quote')
    assert loc_entry(' KEY:"No number, no space"') == ('KEY', 'No number, no space')
    assert clean('§YYellow§! and §gGrey§!') == 'Yellow and Grey'
    assert clean('§0Zero§!') == 'Zero'
    loc = (' spaced_idea:0 "Spaced Name"\n tight_idea:0"Tight Name"\n bare_idea:"Bare Name"\n digit_idea:0 "§0Digit Colour§!"\n'
           ' letter_idea:0 "§YLetter Colour§!"\n MODIFIER_STABILITY_FACTOR:0 "§0Stability§!"\n')
    ideas = 'ideas = { country = {\n spaced_idea = { modifier = { stability_factor = 0.1 } }\n tight_idea = { }\n bare_idea = { }\n digit_idea = { }\n letter_idea = { }\n} }\n'
    gd = game_data_of(tmp_path, {'common/ideas/i.txt': ideas}, loc)
    names = {key: gd.lookup('idea', key)['items'][0]['name'] for key in ('spaced_idea', 'tight_idea', 'bare_idea', 'digit_idea', 'letter_idea')}
    assert names == {'spaced_idea': 'Spaced Name', 'tight_idea': 'Tight Name', 'bare_idea': 'Bare Name',
                     'digit_idea': 'Digit Colour', 'letter_idea': 'Letter Colour'}
    assert gd.modifier_labels('stability_factor = 0.1')['stability_factor'] == 'Stability'


# finding gamefiles1-20
def test_a_game_folder_without_common_says_that_no_rules_can_be_read(tmp_path):
    svc = service_of(tmp_path, {})                      # localisation/ only
    files = call(svc, 'hoi4_get_server_status')['game_files']
    assert files['found'] is True
    rows = files['skipped']['items']
    assert [row['file'] for row in rows] == ['common'] and 'missing' in rows[0]['reason']
    report = call(svc, 'hoi4_lookup_game_data', query='infantry_equipment')['skipped_game_files']
    assert report['items'][0]['file'] == 'common'


class WindowsSeparatorPath(type(Path())):
    """The one property of a Windows path that matters here, on any system: str() of a relative
    path uses backslashes and as_posix() uses slashes. Absolute paths stay as they are, so the
    files are read from where they really are."""

    def __str__(self):
        text = super().__str__()
        return text if Path(text).is_absolute() else text.replace('/', '\\')

    def as_posix(self):
        return super().__str__().replace('\\', '/')


def windows_like(tmp_path, files):
    relative = (WindowsSeparatorPath(tmp_path) / 'common' / 'ideas' / 'navy_spirits.txt').relative_to(WindowsSeparatorPath(tmp_path))
    real = PureWindowsPath('C:/Games/HOI4/common/ideas/navy_spirits.txt').relative_to(PureWindowsPath('C:/Games/HOI4'))
    assert str(relative) == str(real) == 'common\\ideas\\navy_spirits.txt'      # the stand-in behaves like the real class
    assert relative.as_posix() == real.as_posix() == 'common/ideas/navy_spirits.txt'
    data = GameData(write_game(tmp_path, files))
    data.game_dir = WindowsSeparatorPath(data.game_dir)
    return data


WINDOWS_FILES = {
    'common/ideas/navy_spirits.txt': 'ideas = { naval_academy_spirit = { best_of_the_best_spirit = { modifier = { navy_leader_start_level = 1 } } } }\n',
    'common/national_focus/spain.txt': 'focus_tree = { id = spanish_focus focus = { id = SPA_stamp_out cost = 10 x = 3 y = 4 } }\n',
    'common/decisions/broken.txt': 'cat = { dec_bad = { cost = = 5 } }\n',
    'common/on_actions/00_on_actions.txt': 'on_actions = { on_startup = { effect = { set_global_flag = a } } }\n',
    'common/on_actions/01_on_actions.txt': 'on_actions = { on_startup = { effect = { set_global_flag = b } } }\n',
    'common/defines/00_defines.lua': 'NDefines = {\nNGame = {\n\tSTART_DATE = "1936.1.1.12",\n},\n}\n',
}


# finding gamefiles1-22
def test_file_paths_in_answers_use_forward_slashes_on_windows(tmp_path):
    data = windows_like(tmp_path, WINDOWS_FILES)
    hit = data.lookup('any', '*', category='navy_spirits.txt')
    assert hit['total'] == 1 and hit['items'][0]['file'] == 'common/ideas/navy_spirits.txt'
    idx = data.index()
    assert idx['game_definition']['on_startup']['file'] == 'common/on_actions/00_on_actions.txt, common/on_actions/01_on_actions.txt'
    assert idx['define']['NGame.START_DATE']['file'] == 'common/defines/00_defines.lua'
    assert [row['file'] for row in data.skipped] == ['common/decisions/broken.txt']


# finding platforms-15
def test_a_category_filter_with_a_slash_matches_on_windows(tmp_path):
    data = windows_like(tmp_path, WINDOWS_FILES)
    totals = {category: data.lookup('any', '*', category=category)['total']
              for category in ('ideas/navy_spirits.txt', 'common/ideas', 'national_focus/spain')}
    assert totals == {'ideas/navy_spirits.txt': 1, 'common/ideas': 1, 'national_focus/spain': 1}
