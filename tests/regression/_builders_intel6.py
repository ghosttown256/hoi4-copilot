"""Synthetic game folders and saves for the intel6 regression tests: states and building slots,
pockets, army theatres, the briefing, key numbers and save comparison. Everything is built in the
test's tmp_path; nothing here reads a real save or a real game installation."""
import json
import os
import struct
import time

from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

ADJACENCY_HEADER = 'From;To;Type;Through;start_x;start_y;stop_x;stop_y;adjacency_rule_name;Comment\n'


def _bmp(path, rows):
    width = len(rows[0])
    pad = (-width * 3) % 4
    body = b''.join(b''.join(bytes((b, g, r)) for r, g, b in row) + b'\0' * pad for row in reversed(rows))
    path.write_bytes(b'BM' + struct.pack('<IHHI', 54 + len(body), 0, 0, 54)
                     + struct.pack('<IiiHHIIiiII', 40, width, len(rows), 1, 24, 0, len(body), 2835, 2835, 0, 0) + body)


def _colour(i):
    return (i & 255, (i >> 8) & 255, 200)   # distinct for province ids below 65536


def make_game(root, grid, states, sea=(), names=None, files=None, state_files=None):
    """A game folder with a province map. grid = rows of province ids (provinces side by side or
    one above the other are adjacent); states = {state id: [province ids]}; sea = sea province ids;
    names = {state id: English name}; files = {relative path: text} for common/ and other folders;
    state_files = {file name: text} replaces the generated history/states files."""
    game = root / 'game'
    for sub in ('map', 'history/states', 'localisation/english', 'common'):
        (game / sub).mkdir(parents=True, exist_ok=True)
    ids = sorted({p for row in grid for p in row})
    (game / 'map/definition.csv').write_text('0;0;0;0;land;false;unknown;0\n' + ''.join(
        f'{i};{_colour(i)[0]};{_colour(i)[1]};{_colour(i)[2]};{"sea" if i in sea else "land"};false;plains;1\n' for i in ids),
        encoding='utf-8')
    rows = []
    for row in grid:
        wide = [_colour(i) for i in row for _ in range(2)]
        rows += [wide, wide]
    _bmp(game / 'map/provinces.bmp', rows)
    (game / 'map/adjacencies.csv').write_text(ADJACENCY_HEADER, encoding='utf-8')
    if state_files is None:
        state_files = {f'{sid}-state.txt': 'state={\n id=%d\n provinces={ %s }\n}\n' % (sid, ' '.join(map(str, provinces)))
                       for sid, provinces in states.items()}
    for name, text in state_files.items():
        (game / 'history/states' / name).write_text(text, encoding='utf-8')
    (game / 'localisation/english/state_names_l_english.yml').write_text(
        'l_english:\n' + ''.join(f' STATE_{k}: "{v}"\n' for k, v in (names or {}).items()), encoding='utf-8')
    for rel, text in (files or {}).items():
        (game / rel).parent.mkdir(parents=True, exist_ok=True)
        (game / rel).write_text(text, encoding='utf-8')
    return game


def make_service(root, save, game=None, earlier=None):
    """A Service over root/data with `save` as current.hoi4. earlier = {file name: text} are older
    saves of the same folder, each given an older modification time than the one after it."""
    saves = root / 'data' / 'save games'
    saves.mkdir(parents=True)
    stamp = time.time() - 1000 * (len(earlier or {}) + 1)
    for name, text in (earlier or {}).items():
        (saves / name).write_text(text, encoding='utf-8')
        os.utime(saves / name, (stamp, stamp))
        stamp += 1000
    (saves / 'current.hoi4').write_text(save, encoding='utf-8')
    return Service(Config(root / 'data', (saves,), stale_seconds=10 ** 9, game_dir=game))


def call(svc, tool, **args):
    """The data of a successful tool call; the whole answer must be plain JSON."""
    result = svc.invoke(tool, args)
    assert result.get('success'), result.get('error')
    json.dumps(result, allow_nan=False)
    return result['data']


def answer(svc, tool, budget=None, **args):
    """(wire answer, text) as an MCP client receives them, at the default response budget unless one is given."""
    wire, text, is_error = Presenter(svc, budget=budget, structured=False, tools='all').call(tool, args)
    assert not is_error, wire
    return wire, text


def save_text(states, countries, player='SPR', date='1940.8.1.1', root='', uid='synthetic-campaign', provinces=''):
    """A text save. states = {state id: body}; countries = {tag: body}; root = further root blocks;
    provinces = the body of the root provinces block; uid=None leaves game_unique_id out."""
    out = ['HOI4txt', f'player="{player}"', f'date="{date}"', 'version="1.19.3-test"']
    if uid is not None:
        out.append(f'game_unique_id="{uid}"')
    if root:
        out.append(root)
    if provinces:
        out.append('provinces={ ' + provinces + ' }')
    out.append('division_templates={ division_template={ id={ id=10 type=52 } name="Infantry" regiments={ infantry={ x=0 y=0 } } } }')
    out += ['states={'] + [f' {sid}={{ {body} }}' for sid, body in states.items()] + ['}']
    out += ['countries={'] + [f' {tag}={{ {body} }}' for tag, body in countries.items()] + ['}']
    return '\n'.join(out) + '\n'


def war(first, second):
    return f'{second}={{ war_relation={{ first="{first}" second="{second}" first_casualties=10 second_casualties=20 }} }}'


def relations(*entries):
    return 'diplomacy={ active_relations={ ' + ' '.join(entries) + ' } }'


def divisions(locations, first_id=1, extra='strength=1 organisation=40'):
    """units block text with one division per location; ids count up from first_id."""
    return ' '.join(f'division={{ id={{ id={first_id + n} type=51 }} division_template_id={{ id=10 type=52 }} location={loc} {extra} }}'
                    for n, loc in enumerate(locations))


def members(ids):
    return ' '.join(f'member={{ unit={{ id={i} type=51 }} }}' for i in ids)


def army(number, name, unit_ids, extra=''):
    return f'orders_group={{ id={{ id={number} type=53 }} name="{name}" {members(unit_ids)} {extra} }}'


def theatre(*parts, name='Home Theatre', number=15):
    return f'theatre={{ id={{ id={number} type=67 }} {" ".join(parts)} theater_group={{ name="{name}" }} }}'


def armies_of(data, theatre_index=0):
    return {a['name']: a for a in data['theatres'][theatre_index]['armies']}
