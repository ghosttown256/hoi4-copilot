"""Synthetic saves and game folders for the supply, war, resource and autonomy regression tests.

Everything is written into the temporary folder a test gets: no real save and no installed game."""
import struct

from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

ADJACENCIES_HEADER = 'From;To;Type;Through;start_x;start_y;stop_x;stop_y;adjacency_rule_name;Comment\n'


def colour(province):
    """One colour per province id, as map/definition.csv and map/provinces.bmp pair them."""
    return (province % 251 + 1, (province // 251) % 251 + 1, (province // 63001) % 251 + 7)


def write_bmp(path, rows):
    width = len(rows[0])
    pad = (-width * 3) % 4
    body = b''.join(b''.join(bytes((b, g, r)) for r, g, b in row) + b'\0' * pad for row in reversed(rows))
    header = struct.pack('<IHHI', 54 + len(body), 0, 0, 54)
    info = struct.pack('<IiiHHIIiiII', 40, width, len(rows), 1, 24, 0, len(body), 2835, 2835, 0, 0)
    path.write_bytes(b'BM' + header + info + body)


def make_game(folder, grid, states, names=None, texts=None, sea=(), regions=None):
    """A game folder the server can read.

    grid     rows of province ids; neighbours in a row (and above/below) share a border
    states   {state id: [province ids]}
    names    {state id: name}
    texts    further localisation {key: text}
    sea      province ids that are sea
    regions  {strategic region id: [province ids]}"""
    for sub in ('map/strategicregions', 'history/states', 'localisation/english'):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    for sub in ('state_category', 'buildings', 'technologies', 'defines', 'ideas', 'autonomous_states'):
        (folder / 'common' / sub).mkdir(parents=True, exist_ok=True)
    provinces = sorted({p for row in grid for p in row})
    lines = ['0;0;0;0;land;false;unknown;0']
    for p in provinces:
        r, g, b = colour(p)
        lines.append(f'{p};{r};{g};{b};sea;true;ocean;1' if p in sea else f'{p};{r};{g};{b};land;false;plains;1')
    (folder / 'map/definition.csv').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    pixels = []
    for row in grid:
        wide = [colour(p) for p in row for _ in range(2)]
        pixels += [wide, wide]
    write_bmp(folder / 'map/provinces.bmp', pixels)
    (folder / 'map/adjacencies.csv').write_text(ADJACENCIES_HEADER, encoding='utf-8')
    for sid, provs in states.items():
        (folder / f'history/states/{sid}-state.txt').write_text(
            'state={\n id=%d\n provinces={ %s }\n}\n' % (sid, ' '.join(map(str, provs))), encoding='utf-8')
    for rid, provs in (regions or {}).items():
        (folder / f'map/strategicregions/{rid}-region.txt').write_text(
            'strategic_region={ id=%d provinces={ %s } }\n' % (rid, ' '.join(map(str, provs))), encoding='utf-8')
    # The game ships its localisation with a byte-order mark; state names are looked up in *state_names* files.
    for filename, loc in (('state_names_l_english.yml', {f'STATE_{sid}': name for sid, name in (names or {}).items()}),
                          ('test_l_english.yml', texts or {})):
        (folder / 'localisation/english' / filename).write_text(
            'l_english:\n' + ''.join(f' {key}: "{text}"\n' for key, text in loc.items()), encoding='utf-8-sig')
    (folder / 'common/state_category/categories.txt').write_text(
        'state_categories = { town = { local_building_slots = 4 } }\n', encoding='utf-8')
    (folder / 'common/buildings/buildings.txt').write_text(
        'buildings = { supply_node = { base_cost = 20000 level_cap = { province_max = 1 } } '
        'rail_way = { base_cost = 170 level_cap = { province_max = 5 } } '
        'naval_base = { base_cost = 3000 level_cap = { province_max = 10 } } '
        'infrastructure = { base_cost = 6000 level_cap = { state_max = 5 } } }\n', encoding='utf-8')
    (folder / 'common/defines/00_defines.lua').write_text(
        'NDefines = {\nNCountry = {\n\tAUTONOMOUS_TOTAL_SCORE = 5000,\n},\n'
        'NDiplomacy = {\n\tMAX_SCORE_DIFF_TO_CHANGE_AUTONOMY = 100,\n},\n}\n', encoding='utf-8')
    (folder / 'common/autonomous_states/levels.txt').write_text(
        'autonomy_state = { id = autonomy_puppet min_freedom_level = 0.2 is_puppet = yes }\n'
        'autonomy_state = { id = autonomy_dominion min_freedom_level = 0.8 }\n', encoding='utf-8')
    return folder


def strip_game(folder, length, states, names=None, **more):
    """One row of land provinces 1..length."""
    return make_game(folder, [list(range(1, length + 1))], states, names, **more)


def make_service(base, save_text, game=None):
    saves = base / 'data' / 'save games'
    saves.mkdir(parents=True)
    (saves / 'current.hoi4').write_text(save_text, encoding='utf-8')
    (base / 'data' / 'settings.txt').write_text('save_as_binary=no\n', encoding='utf-8')
    return Service(Config(base / 'data', (saves,), stale_seconds=10 ** 9, game_dir=game))


def ask(service, tool, **arguments):
    """The data of a successful tool call."""
    answer = service.invoke(tool, arguments)
    assert answer.get('success'), answer
    return answer['data']


def save_text(countries, states='1={ owner="AAA" }', provinces=None, player='AAA', date='1940.8.1.1', tail=''):
    """A text save. provinces=None leaves the root provinces block out altogether."""
    lines = ['HOI4txt', f'player="{player}"', f'date="{date}"', 'version="1.19.3-test"', 'game_unique_id="regression"',
             'states={ ' + states + ' }']
    if provinces is not None:
        lines.append('provinces={ ' + provinces + ' }')
    lines += ['countries={', countries, '}', tail]
    return '\n'.join(lines) + '\n'


def division(ident, location, supply=0.1):
    return ('division={ id={ id=%d type=51 } location=%d strength=1 organisation=40 '
            'army_current_supply_ratio=%s max_supply=1 }' % (ident, location, supply))


def army(name, members):
    """An army (orders_group) of the divisions with these ids; its own id follows from the first of them."""
    return ('orders_group={ id={ id=%d type=53 } name="%s" %s }'
            % (50000 + members[0], name, ' '.join('member={ unit={ id=%d type=51 } }' % m for m in members)))


def war(first, second, start='1939.9.1.12', lost_first=10, lost_second=20, started_by_first=None):
    """A war_relation record keyed by the second country. started_by_first=None leaves the instigator out."""
    flag = '' if started_by_first is None else ' first_was_instigator=' + ('yes' if started_by_first else 'no')
    return ('%s={ war_relation={ first="%s" second="%s" start_date="%s" first_casualties=%d second_casualties=%d%s } }'
            % (second, first, second, start, lost_first, lost_second, flag))


def puppet(overlord, subject):
    return '%s={ puppet={ first="%s" second="%s" autonomy_state="autonomy_puppet" } }' % (subject, overlord, subject)


def walk(node):
    """Every dict inside a result."""
    if isinstance(node, dict):
        yield node
        for item in node.values():
            yield from walk(item)
    elif isinstance(node, list):
        for item in node:
            yield from walk(item)
