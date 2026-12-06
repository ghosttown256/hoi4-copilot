"""Synthetic game folders, saves and maps for the modifier-ingredient and map regression tests.

Everything is written below the directory a test passes in (its tmp_path); nothing outside it is read.
"""
import struct

from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

DEFINES = ('NDefines = {\n\nNPolitics = {\n\tBASE_POLITICAL_POWER_INCREASE = 2,\n},\n\nNCountry = {\n'
           '\tBASE_STABILITY_PARTY_POPULARITY_FACTOR = 0.15,\n\tWAR_SUPPORT_TENSION_IMPACT = 0.4,\n'
           '\tBASE_STABILITY_WAR_FACTOR = -0.2,\n\tWAR_SUPPORT_OFFNSIVE_WAR = -0.2,\n\tWAR_SUPPORT_DEFENSIVE_WAR = 0.2,\n},\n}\n')
BASE_FILES = {
    'localisation/english/x_l_english.yml': ('l_english:\n SPR: "Spain"\n POR: "Portugal"\n ENG: "United Kingdom"\n'
                                             ' STATE_1: "Castile"\n STATE_3: "Lisbon"\n STATE_4: "Gibraltar"\n'),
    'common/defines/00_defines.lua': DEFINES,
    'common/modifiers/00_static.txt': ('stability_good_modifier = { political_power_factor = 0.2 }\n'
                                       'stability_bad_modifier = { political_power_factor = -0.2 }\n'
                                       'war_support_during_war = { stability_factor = -0.3 }\n'),
}
ECONOMY = ('economy = { war_economy = { cost = 150 modifier = { consumer_goods_expected_value = 0.2 } } '
           'civilian_economy = { cost = 150 modifier = { consumer_goods_expected_value = 0.35 } } }')
ADJACENCIES_HEADER = 'From;To;Type;Through;start_x;start_y;stop_x;stop_y;adjacency_rule_name;Comment\n'
# Province id -> (red, green, blue) of the three-province strip map.
COLOUR = {100: (10, 20, 30), 102: (40, 50, 60), 103: (70, 80, 90)}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


def make_game(root, files=None):
    """A game folder with names, defines and static modifiers, plus the given files ({relative path: text})."""
    game = root / 'game'
    for rel, body in {**BASE_FILES, **(files or {})}.items():
        write(game / rel, body)
    return game


def make_save(spr='', spr_politics='', ideas='war_economy', por='', state1='', state2='', top=''):
    """Player SPR (stability 35 %, war support 60 %, fascism rules), POR and ENG; world tension 40 %.
    SPR owns state 1, POR state 3 and ENG state 4 (the strip map's states)."""
    return ('HOI4txt\nplayer="SPR"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="synthetic"\n'
            'states={\n 1={ owner="SPR" %s }\n 3={ owner="POR" %s }\n 4={ owner="ENG" }\n}\n'
            'countries={\n SPR={ stability=0.35 war_support=0.6 %s politics={ political_power=180 ruling_party=fascism %s ideas={ %s } } }\n'
            ' POR={ stability=0.5 %s }\n ENG={ stability=0.5 politics={ political_power=0 } }\n}\n%s\nthreat={threat=0.4}\n'
            % (state1, state2, spr, spr_politics, ideas, por or 'politics={ political_power=0 }', top))


def make_service(root, save_text, game):
    data = root / 'data'
    saves = data / 'save games'
    saves.mkdir(parents=True, exist_ok=True)
    write(saves / 'current.hoi4', save_text)
    return Service(Config(data, (saves,), stale_seconds=10 ** 9, game_dir=game))


def call(service, tool, **args):
    answer = service.invoke(tool, args)
    assert answer.get('success'), answer
    return answer['data']


def country(service, tag='SPR'):
    """(intel, country block) of the loaded save."""
    intel = service.intel()
    return intel, intel.root.block('countries').block(tag)


def estimates(service):
    """(stability_estimate, war_support_estimate, political_power) of the player."""
    sections = call(service, 'hoi4_get_country_details', fields=['politics', 'political_power'])['sections']
    return sections['politics']['stability_estimate'], sections['politics']['war_support_estimate'], sections['political_power']


def line_values(estimate):
    """{(source, key): pct or value} of an estimate's lines (an estimate without lines has none)."""
    return {(row['source'], row['key']): row.get('pct', row.get('value')) for row in estimate.get('lines') or []}


def write_bmp(path, rows, height=None):
    """An uncompressed 24-bit bitmap from rows of (red, green, blue) pixels, top row first. `height` overrides
    the number of rows the header announces."""
    width = len(rows[0])
    pad = (-width * 3) % 4
    body = b''.join(b''.join(bytes((b, g, r)) for r, g, b in row) + b'\0' * pad for row in reversed(rows))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'BM' + struct.pack('<IHHI', 54 + len(body), 0, 0, 54)
                     + struct.pack('<IiiHHIIiiII', 40, width, len(rows) if height is None else height, 1, 24, 0, len(body), 2835, 2835, 0, 0) + body)


def add_strip_map(game):
    """Three land provinces side by side: 100 (state 1) | 102 (state 3) | 103 (state 4)."""
    write(game / 'map/definition.csv', '0;0;0;0;land;false;unknown;0\n'
          + ''.join('%d;%d;%d;%d;land;false;plains;1\n' % ((pid,) + rgb) for pid, rgb in COLOUR.items()))
    row = [COLOUR[pid] for pid in (100, 102, 103) for _ in range(2)]
    write_bmp(game / 'map/provinces.bmp', [row, row, row])
    write(game / 'map/adjacencies.csv', ADJACENCIES_HEADER)
    for sid, pid in ((1, 100), (3, 102), (4, 103)):
        write(game / ('history/states/%d-x.txt' % sid), 'state={\n id=%d\n provinces={ %d }\n}\n' % (sid, pid))
    return game
