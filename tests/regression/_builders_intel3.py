"""Synthetic game folders and saves for the intel3 regression tests: factories and trade, the construction
panel, air, doctrines and Officer Corps spirits, territory and occupation. Everything is built in tmp_path."""
import struct

from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

# The rules the factory code reads: the non-core share, one compliance threshold, two economy laws, a subject idea,
# resource prices, the building kinds (one built per province) and the consumer-goods minimum.
RULES = {
    'common/modifiers/m.txt': 'non_core_controller = { local_factories = -0.75 }\ncompliance_effect = { local_factories = 0.65 }\n',
    'common/resistance_compliance_modifiers/c.txt': 'compliance_40 = { type = compliance threshold = 40 state_modifier = { local_factories = 0.1 } }\n',
    'common/ideas/e.txt': ('ideas = { economy = { war_economy = { modifier = { consumer_goods_expected_value = 0.2 } } '
                           'civilian_economy = { modifier = { consumer_goods_expected_value = 0.35 } } } '
                           'country = { puppet_idea = { modifier = { cic_to_overlord_factor = 0.25 } } } }\n'),
    'common/resources/r.txt': 'resources = { steel = { cic = 0.125 } oil = { cic = 0.125 } }\n',
    'common/buildings/b.txt': ('buildings = { arms_factory = { level_cap = { shares_slots = yes } } industrial_complex = { level_cap = { shares_slots = yes } } '
                               'dockyard = { level_cap = { shares_slots = yes } } infrastructure = { } supply_node = { level_cap = { province_max = 1 } } }\n'),
    'common/defines/00_defines.lua': 'NDefines = {\nNProduction = {\n\tMINIMUM_NUMBER_OF_FACTORIES_TAKEN_BY_CONSUMER_GOODS_VALUE = 1,\n},\n}\n',
}


def game(tmp_path, files=None, loc='', rules=True):
    """A game folder with the factory RULES (unless rules=False), extra `files` and localisation lines `loc`."""
    g = tmp_path / 'game'
    (g / 'localisation' / 'english').mkdir(parents=True)
    (g / 'common').mkdir()
    (g / 'localisation' / 'english' / 'x_l_english.yml').write_text('l_english:\n' + loc, encoding='utf-8')
    for rel, body in {**(RULES if rules else {}), **(files or {})}.items():
        p = g / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding='utf-8')
    return g


def bmp(path, rows):
    """A 24-bit provinces.bmp from rows of (r, g, b)."""
    width = len(rows[0])
    pad = (-width * 3) % 4
    body = b''.join(b''.join(bytes((b, g, r)) for r, g, b in row) + b'\0' * pad for row in reversed(rows))
    path.write_bytes(b'BM' + struct.pack('<IHHI', 54 + len(body), 0, 0, 54)
                     + struct.pack('<IiiHHIIiiII', 40, width, len(rows), 1, 24, 0, len(body), 2835, 2835, 0, 0) + body)


def add_map(g, states):
    """Add a strip of land provinces to game folder `g`; states = {state id: [province ids]}."""
    (g / 'map').mkdir(exist_ok=True)
    (g / 'history' / 'states').mkdir(parents=True, exist_ok=True)
    provinces = [p for ps in states.values() for p in ps]
    colour = lambda i: (i % 250 + 1, (i * 7) % 250 + 1, (i * 13) % 250 + 1)
    (g / 'map' / 'definition.csv').write_text('0;0;0;0;land;false;unknown;0\n' + ''.join(
        f'{i};{colour(i)[0]};{colour(i)[1]};{colour(i)[2]};land;false;plains;1\n' for i in provinces), encoding='utf-8')
    row = [colour(i) for i in provinces for _ in range(2)]
    bmp(g / 'map' / 'provinces.bmp', [row, row, row])
    (g / 'map' / 'adjacencies.csv').write_text('From;To;Type;Through;start_x;start_y;stop_x;stop_y;adjacency_rule_name;Comment\n', encoding='utf-8')
    for sid, ps in states.items():
        (g / 'history' / 'states' / f'{sid}-x.txt').write_text(
            'state={\n id=%d\n provinces={ %s }\n}\n' % (sid, ' '.join(map(str, ps))), encoding='utf-8')
    return g


def save(states, spr='', others='', root='', prod='production={ }', ideas='war_economy'):
    """A save whose player is SPR: `states` are state records, `spr` goes into the SPR country block,
    `others` are further country blocks and `root` further top-level blocks."""
    return ('HOI4txt\nplayer="SPR"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="x"\nstates={\n%s\n}\n'
            'countries={\n SPR={ stability=0.5 politics={ political_power=100 ruling_party=fascism ideas={ %s } } %s %s }\n%s\n}\n%s\n'
            % (states, ideas, prod, spr, others, root))


def service(tmp_path, text, game_dir=None):
    d = tmp_path / 'data'
    saves = d / 'save games'
    saves.mkdir(parents=True)
    (saves / 'current.hoi4').write_text(text, encoding='utf-8')
    return Service(Config(d, (saves,), stale_seconds=10 ** 9, game_dir=game_dir))


def call(svc, tool, **args):
    r = svc.invoke(tool, args)
    assert r.get('success'), r
    return r


def details(svc, field, **args):
    """One section of hoi4_get_country_details."""
    alias = {'spirits': 'doctrines'}
    return call(svc, 'hoi4_get_country_details', fields=[field], **args)['data']['sections'][alias.get(field, field)]


def factory_summary(svc, tag=''):
    return call(svc, 'hoi4_get_production', include=['factory_summary'], tag=tag)['data']['sections']['production']['factory_summary']
