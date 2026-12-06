"""Synthetic game folder and mid-conference save for the peace tests. Everything is built in tmp_path.

State value in this game: base 10 + 4 per building slot (town: 4 slots = 16) + 5 per arms factory level
+ 0.1 per 10,000 population. A town without buildings and population is worth 26; with ten arms factories 76.
"""
import textwrap

from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

DEFINES = textwrap.dedent('''\
    NDefines = {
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
''')
BUILDINGS = 'buildings = {\n infrastructure = { value = 2 }\n arms_factory = { value = 5 }\n industrial_complex = { value = 5 }\n}\n'
CATEGORIES = 'state_categories = {\n rural = { local_building_slots = 2 }\n town = { local_building_slots = 4 }\n city = { local_building_slots = 6 }\n}\n'
NAMES = {'GER': 'Germany', 'ITA': 'Italy', 'FRA': 'France', 'POL': 'Poland', 'ENG': 'United Kingdom', 'AUS': 'Austria'}
FACTORIES = 'arms_factory={ level=10 }'

GER = 'GER={ score=1500 score_distribution={ 300 300 300 300 300 } }'
ITA = 'ITA={ score=500 score_distribution={ 100 100 100 100 100 } }'


def make_game(root, modifiers='', faction_rules=''):
    """A game folder with just what the peace code reads. `modifiers` is the body of peace_action_modifiers."""
    g = root / 'game'
    for sub in ('localisation/english', 'common/buildings', 'common/state_category', 'common/defines',
                'common/peace_conference/cost_modifiers', 'common/factions/rules', 'history/states'):
        (g / sub).mkdir(parents=True)
    (g / 'localisation/english/state_names_l_english.yml').write_text(
        'l_english:\n' + ''.join(f' STATE_{i}: "State{i}"\n' for i in range(1, 200)), encoding='utf-8')
    (g / 'localisation/english/countries_l_english.yml').write_text(
        'l_english:\n' + ''.join(f' {tag}: "{name}"\n' for tag, name in NAMES.items()), encoding='utf-8')
    (g / 'common/buildings/00_buildings.txt').write_text(BUILDINGS, encoding='utf-8')
    (g / 'common/state_category/00_cat.txt').write_text(CATEGORIES, encoding='utf-8')
    (g / 'common/defines/00_defines.lua').write_text(DEFINES, encoding='utf-8')
    (g / 'common/peace_conference/cost_modifiers/00_mods.txt').write_text(
        'peace_action_modifiers = {\n' + modifiers + '\n}\n', encoding='utf-8')
    if faction_rules:
        (g / 'common/factions/rules/00_rules.txt').write_text(faction_rules, encoding='utf-8')
    return g


def state(sid, owner, controller=None, pop=0, buildings=''):
    """A saved town. pop=None leaves the manpower_pool block out."""
    ctrl = f' controller="{controller}"' if controller else ''
    pool = f' manpower_pool={{ available=0 locked=0 total={pop} }}' if pop is not None else ''
    return f' {sid}={{ owner="{owner}"{ctrl} state_category=town{pool} buildings={{ {buildings} }} }}\n'


def countries(*tags):
    return ''.join(f' {tag}={{ politics={{ ruling_party=fascism political_power=10 }} units={{}} }}\n' for tag in tags)


def bid(negotiator, state_id=None, status=2, cost=26, giver='FRA', kind='take_states', extra=''):
    """One saved demand. negotiator=None and state_id=None leave those keys out."""
    who = f'negotiator="{negotiator}" taker="{negotiator}" ' if negotiator else ''
    where = f' state={state_id}' if state_id is not None else ''
    return f'{kind}={{ {who}giver="{giver}"{where} cost={cost} status={status} {extra} }}'


def bidding(*bids):
    """One finished turn of one winner."""
    return 'bidding={ actions={ ' + ' '.join(bids) + ' } }'


def active_peace(winners=GER + ' ' + ITA, losers=('FRA',), history=None, extra=''):
    """One active_peace block. history: {winner tag: [bidding(...) of turn 1, of turn 2, ...]}."""
    turns = ' '.join(f'{tag}={{ {" ".join(rounds)} }}' for tag, rounds in (history or {}).items())
    return ('active_peace={ ' + extra + ' winners={ ' + winners + ' } losers={ ' + ' '.join(t + '={ }' for t in losers)
            + ' } history={ ' + turns + ' } }')


def make_service(root, game_dir, states, tags, peace, player='GER', extra_root=''):
    """A Service over one save. `peace` is one or more active_peace blocks (see active_peace)."""
    data = root / 'data'
    saves = data / 'save games'
    saves.mkdir(parents=True)
    text = (f'HOI4txt\nplayer="{player}"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="synthetic-peace"\n'
            + 'states={\n' + states + '}\ncountries={\n' + countries(*tags) + '}\n' + extra_root + '\n'
            + 'peace_conference={ ' + peace + ' }\n')
    (saves / 'current.hoi4').write_text(text, encoding='utf-8')
    return Service(Config(data, (saves,), stale_seconds=10 ** 9, game_dir=game_dir))


def call(service, tool, **args):
    answer = service.invoke(tool, args)
    assert answer.get('success'), answer
    return answer['data']


def conference(service, **args):
    return call(service, 'hoi4_get_wars', **args)['peace_conference']


def state_answer(service, sid):
    """The peace_conference section hoi4_get_states gives for one state."""
    return call(service, 'hoi4_get_states', query=str(sid))['states'][0]['peace_conference']
