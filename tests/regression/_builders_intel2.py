"""Synthetic saves and game folders for the diplomacy, army, navy, sea-control and occupation tests.

Everything is built in the test's tmp_path; no real save and no game installation is needed."""
import struct

from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

HEAD = 'HOI4txt\nplayer="SPR"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="synthetic"\n'
WAR_WITH_ENG = 'ENG={ war_relation={ first="SPR" second="ENG" start_date="1940.3.1.1" } }'


def country(tag='SPR', body='', party='fascism', power=180, ideas='', stability=0.5):
    """One country block; `ideas` are the held ideas and spirits, `body` is appended inside the block."""
    return (f' {tag}={{ stability={stability} war_support=0.5 '
            f'politics={{ political_power={power} ruling_party={party} ideas={{ {ideas} }} }} {body} }}\n')


def save(countries, states='1={ owner="SPR" }', root=''):
    """A text save for the player SPR: country blocks, the states block's content, extra root blocks."""
    return f'{HEAD}states={{\n {states}\n}}\ncountries={{\n{countries}}}\n{root}\n'


def game(tmp_path, files=None, names=None):
    """A game folder with a localisation file (key -> text) and any other files (relative path -> content)."""
    g = tmp_path / 'game'
    (g / 'common').mkdir(parents=True, exist_ok=True)
    loc = g / 'localisation' / 'english'
    loc.mkdir(parents=True, exist_ok=True)
    (loc / 'x_l_english.yml').write_text('l_english:\n' + ''.join(f' {k}: "{v}"\n' for k, v in (names or {}).items()), encoding='utf-8')
    for relative, content in (files or {}).items():
        target = g / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
    return g


def _bmp(path, rows):
    width = len(rows[0])
    pad = (-width * 3) % 4
    body = b''.join(b''.join(bytes((b, g, r)) for r, g, b in row) + b'\0' * pad for row in reversed(rows))
    path.write_bytes(b'BM' + struct.pack('<IHHI', 54 + len(body), 0, 0, 54)
                     + struct.pack('<IiiHHIIiiII', 40, width, len(rows), 1, 24, 0, len(body), 2835, 2835, 0, 0) + body)


def game_map(g, strip, states, regions=None, adjacencies=()):
    """A one-row map: `strip` is [(province id, 'land' | 'sea')] from west to east, neighbours touch.

    states and regions map an id to its provinces; adjacencies are extra rows of map/adjacencies.csv."""
    colour = lambda i: (i % 250 + 1, (i * 7) % 250 + 1, (i * 13) % 250 + 1)
    (g / 'map' / 'strategicregions').mkdir(parents=True, exist_ok=True)
    (g / 'history' / 'states').mkdir(parents=True, exist_ok=True)
    (g / 'map' / 'definition.csv').write_text('0;0;0;0;land;false;unknown;0\n' + ''.join(
        f'{i};{colour(i)[0]};{colour(i)[1]};{colour(i)[2]};{kind};false;plains;1\n' for i, kind in strip), encoding='utf-8')
    row = [colour(i) for i, _ in strip for _ in range(2)]
    _bmp(g / 'map' / 'provinces.bmp', [row, row, row])
    (g / 'map' / 'adjacencies.csv').write_text(
        'From;To;Type;Through;start_x;start_y;stop_x;stop_y;adjacency_rule_name;Comment\n' + ''.join(a + '\n' for a in adjacencies), encoding='utf-8')
    for sid, provinces in states.items():
        (g / 'history' / 'states' / f'{sid}-x.txt').write_text(
            f'state={{\n id={sid}\n provinces={{ {" ".join(map(str, provinces))} }}\n}}\n', encoding='utf-8')
    for rid, provinces in (regions or {}).items():
        (g / 'map' / 'strategicregions' / f'{rid}-x.txt').write_text(
            f'strategic_region={{\n id={rid}\n provinces={{ {" ".join(map(str, provinces))} }}\n}}\n', encoding='utf-8')
    return g


def service(tmp_path, text, game_dir=None):
    data = tmp_path / 'data'
    saves = data / 'save games'
    saves.mkdir(parents=True)
    (saves / 'current.hoi4').write_text(text, encoding='utf-8')
    return Service(Config(data, (saves,), stale_seconds=10 ** 9, game_dir=game_dir))


def ok(svc, tool, **args):
    """The service result of one call, which must succeed."""
    result = svc.invoke(tool, args)
    assert result.get('success'), result
    return result


def wire(svc, tool, **args):
    """The same call as an MCP client gets it (default limits, notes, response budget)."""
    out, text, is_error = Presenter(svc, structured=False, tools='all').call(tool, args)
    assert not is_error, text
    return out


def section(svc, name, **args):
    return ok(svc, 'hoi4_get_country_details', fields=[name], **args)['data']['sections'][name]


def cut_paths(result):
    return [x['path'] for x in result['data'].get('lists_cut', [])]


def dominance(*shares):
    """A saved region's dominance block from (tag, current points, control ratio) triples."""
    return 'dominance={ values={ ' + ' '.join(
        f'{{ "{t}" {{ current={points} target={points * 2} individual_ratio={ratio} }} }}' for t, points, ratio in shares) + ' } }'
