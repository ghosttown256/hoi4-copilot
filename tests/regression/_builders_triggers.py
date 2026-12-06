"""Synthetic save and game folders for the trigger-evaluator regression tests.

Everything is built under pytest's tmp_path. The save has Spain (SPR) as the player, Portugal
(POR) and England (ENG); what a test needs beyond that is passed in as save text.
"""
import struct

from hoi4_copilot import triggers as T
from hoi4_copilot.clausewitz import Block
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

TWO_STATES = ' 1={ owner="SPR" }\n 2={ owner="POR" }'


def make_save(states=TWO_STATES, spr='', por='', root='', politics='political_power=180 ruling_party=fascism'):
    """Save text. `spr` / `por` are added to the country blocks, `root` to the top level."""
    return f'''HOI4txt
player="SPR"
date="1940.8.1.1"
version="1.19.3-test"
game_unique_id="synthetic-triggers"
{root}
states={{
{states}
}}
countries={{
 SPR={{ stability=0.35 war_support=0.6 {spr}
  politics={{ {politics} }} }}
 POR={{ stability=0.5 {por}
  politics={{ political_power=0 ruling_party=fascism }} }}
 ENG={{ politics={{ political_power=0 ruling_party=democratic }} }}
}}
'''


def _bmp(path, rows):
    """Uncompressed 24-bit BMP from rows of (r, g, b) pixels, top row first."""
    width = len(rows[0])
    pad = (-width * 3) % 4
    body = b''.join(b''.join(bytes((b, g, r)) for r, g, b in row) + b'\0' * pad for row in reversed(rows))
    header = struct.pack('<IHHI', 54 + len(body), 0, 0, 54) + struct.pack('<IiiHHIIiiII', 40, width, len(rows), 1, 24, 0, len(body), 2835, 2835, 0, 0)
    path.write_bytes(b'BM' + header + body)


def write_map(game, provinces, states):
    """A one-strip map: `provinces` are land province ids from left to right, `states` is {state id: [province ids]}."""
    (game / 'map').mkdir(parents=True, exist_ok=True)
    (game / 'history/states').mkdir(parents=True, exist_ok=True)

    def colour(i):
        return i % 250 + 1, (i * 7) % 250 + 1, (i * 13) % 250 + 1

    lines = ['0;0;0;0;land;false;unknown;0'] + ['%d;%d;%d;%d;land;false;plains;1' % (i, *colour(i)) for i in provinces]
    (game / 'map/definition.csv').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    row = [colour(i) for i in provinces for _ in range(2)]
    _bmp(game / 'map/provinces.bmp', [row, row, row])
    (game / 'map/adjacencies.csv').write_text('From;To;Type;Through;start_x;start_y;stop_x;stop_y;adjacency_rule_name;Comment\n', encoding='utf-8')
    for sid, provs in states.items():
        text = 'state={\n id=%d\n provinces={ %s }\n}\n' % (sid, ' '.join(map(str, provs)))
        (game / f'history/states/{sid}-x.txt').write_text(text, encoding='utf-8')


def make_game(tmp_path, decisions='', laws=None, world=None):
    """A game folder with the decisions of category SPR_cat, optional law ideas and an optional map
    (`world` = (provinces, states) for write_map)."""
    game = tmp_path / 'game'
    (game / 'localisation/english').mkdir(parents=True)
    (game / 'common/decisions/categories').mkdir(parents=True)
    (game / 'localisation/english/x_l_english.yml').write_text('l_english:\n STATE_1: "Castile"\n', encoding='utf-8')
    (game / 'common/decisions/categories/cats.txt').write_text('SPR_cat = { }\n', encoding='utf-8')
    (game / 'common/decisions/SPR.txt').write_text('SPR_cat = {\n%s\n}\n' % decisions, encoding='utf-8')
    if laws is not None:
        (game / 'common/ideas').mkdir(parents=True)
        (game / 'common/ideas/laws.txt').write_text(laws, encoding='utf-8')
    if world is not None:
        write_map(game, *world)
    return game


def make_service(tmp_path, save, game):
    saves = tmp_path / 'data' / 'save games'
    saves.mkdir(parents=True)
    (saves / 'current.hoi4').write_text(save, encoding='utf-8')
    return Service(Config(tmp_path / 'data', (saves,), stale_seconds=10 ** 9, game_dir=game))


def actions(service, **args):
    result = service.invoke('hoi4_get_available_actions', args)
    assert result.get('success'), result
    return result['data']


def decision_rows(service):
    """{decision key: row} of hoi4_get_available_actions(include="decisions")."""
    data = actions(service, include='decisions')
    return {d['key']: d for cat in data['decisions'].get('categories', []) for d in cat['decisions']}


def ready(service):
    return {key: row['ready'] for key, row in decision_rows(service).items()}


def context(service, tag='SPR'):
    """The completed trigger context of a country."""
    intel = service.intel(None)
    tag, country = intel.country(tag)
    return intel.trigger_context(tag, country)


def ev(rule, ctx, state=None):
    return T.evaluate(Block(rule), ctx, state)
