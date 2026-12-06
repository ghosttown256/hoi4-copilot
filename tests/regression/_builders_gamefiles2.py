"""Synthetic game folders and saves for the gamefiles2 regression tests (game-file lookups, event
chains, engine constants and the peace rules read from the game folder)."""
from pathlib import Path

from hoi4_copilot.gamefiles import GameData
from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

SAVE = '''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic-campaign"
states={
 1={ owner="SPR" manpower_pool={ available=1200 locked=200 total=1400 } buildings={ industrial_complex={ level=3 } } }
 2={ owner="SPR" resistance={ compliance=45 } manpower_pool={ available=10 locked=0 total=10 } buildings={ arms_factory={ level=2 } } }
 3={ owner="POR" manpower_pool={ available=10 locked=0 total=10 } }
}
countries={
 SPR={ stability=0.35 war_support=0.6 cores={ 1 } politics={ political_power=180 ruling_party=fascism } %s units={} }
 POR={ stability=0.5 cores={ 3 } politics={ political_power=0 ruling_party=democratic } units={} }
}
'''


def make_game(tmp_path, files, loc=None) -> Path:
    """A game folder under tmp_path: {relative path: text}, plus English localisation {key: text}."""
    game = Path(tmp_path) / 'game'
    (game / 'localisation' / 'english').mkdir(parents=True, exist_ok=True)
    (game / 'common').mkdir(exist_ok=True)
    for rel, body in files.items():
        path = game / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding='utf-8')
    (game / 'localisation' / 'english' / 'x_l_english.yml').write_text(
        'l_english:\n' + ''.join(f' {k}:0 "{v}"\n' for k, v in (loc or {}).items()), encoding='utf-8-sig')
    return game


def data_of(tmp_path, files, loc=None) -> GameData:
    return GameData(make_game(tmp_path, files, loc))


def make_service(tmp_path, game, country='', save=None) -> Service:
    saves = Path(tmp_path) / 'data' / 'save games'
    saves.mkdir(parents=True, exist_ok=True)
    (saves / 'current.hoi4').write_text(save if save is not None else SAVE % country, encoding='utf-8')
    return Service(Config(Path(tmp_path) / 'data', (saves,), stale_seconds=10 ** 9, game_dir=game))


def service_of(tmp_path, files, loc=None, country='') -> Service:
    return make_service(tmp_path, make_game(tmp_path, files, loc), country)


def ask(svc, tool, **args):
    result = svc.invoke(tool, args)
    assert result.get('success'), result
    return result['data']


def lookup(svc, **args):
    return ask(svc, 'hoi4_lookup_game_data', **args)


def presented(svc, budget=None, **args):
    """The call as a model makes it: through the Presenter (default limit, response budget)."""
    wire, _, is_error = Presenter(svc, budget=budget, structured=False, tools='all').call('hoi4_lookup_game_data', args)
    assert not is_error, wire
    return wire


def pages(svc, field, **args):
    """Follow <field>_next_offset the way the tool text tells a model to: [(offset, row), …]."""
    out, offset = [], 0
    for _ in range(60):
        row = lookup(svc, **(dict(args, offset=offset) if offset else args))['items'][0]
        out.append((offset, row))
        nxt = row.get(field + '_next_offset')
        if nxt is None:
            return out
        assert nxt > offset
        offset = nxt
    raise AssertionError('paging did not end')


# ---------------------------------------------------------------------------------------------
# A peace conference: three winners and losers, values from buildings, slots and population.

PEACE_DEFINES = '''NDefines = {
NCountry = {
	STATE_VALUE_BASE = 10.0,
	STATE_VALUE_BUILDING_SLOTS_MULT = 4.0,
	STATE_VALUE_MANPOWER_FACTOR = 0.1,
},
NDiplomacy = {
	PEACE_COST_FACTOR_UNCONTESTED_BID_MIN = 1.15,
	PEACE_COST_FACTOR_UNCONTESTED_BID_STEP = 0.15,
	PEACE_COST_FACTOR_UNCONTESTED_BID_MAX = 1.6,
	PEACE_COST_FACTOR_CONTESTED_BID = 1.2,
},
}
'''
PEACE_FILES = {
    'common/buildings/00_buildings.txt': 'buildings = {\n infrastructure = { value = 2 }\n arms_factory = { value = 5 }\n industrial_complex = { value = 5 }\n}\n',
    'common/state_category/00_cat.txt': 'state_categories = {\n rural = { local_building_slots = 2 }\n town = { local_building_slots = 4 }\n city = { local_building_slots = 6 }\n}\n',
}
PEACE_LOC = {'GER': 'Germany', 'ITA': 'Italy', 'FRA': 'France', **{f'STATE_{i}': f'State{i}' for i in range(1, 40)}}
PEACE = 'peace_conference={ active_peace={ winners={ GER={ score=1500 score_distribution={ 300 300 300 300 300 } } ITA={ score=500 } } losers={ FRA={ } } %s } }'


def peace_state(sid, owner, pop=100000):
    return f' {sid}={{ owner="{owner}" state_category=town manpower_pool={{ available=0 locked=0 total={pop} }} buildings={{ }} }}\n'


def peace_service(tmp_path, states, modifiers='peace_action_modifiers = {\n}\n', defines=PEACE_DEFINES, history=None, conference=''):
    """A German player in a conference against France; `states` = [(id, owner, population), …]."""
    files = dict(PEACE_FILES)
    files['common/peace_conference/cost_modifiers/00_mods.txt'] = modifiers
    if defines is not None:
        files['common/defines/00_defines.lua'] = defines
    for sid, body in (history or {}).items():
        files[f'history/states/{sid}-State{sid}.txt'] = body
    game = make_game(tmp_path, files, PEACE_LOC)
    country = lambda tag: f' {tag}={{ politics={{ ruling_party=fascism political_power=10 }} units={{}} }}\n'
    save = ('HOI4txt\nplayer="GER"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="synthetic-peace"\n'
            'states={\n' + ''.join(peace_state(*row) for row in states) + '}\n'
            'countries={\n' + country('GER') + country('ITA') + country('FRA') + '}\n' + PEACE % conference + '\n')
    return make_service(tmp_path, game, save=save)
