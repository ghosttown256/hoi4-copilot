"""Synthetic saves, game folders and MCP sessions for the catalog and transport regression tests.

Everything is built under pytest's tmp_path; nothing here reads a real save or a game installation.
"""
import asyncio
import os
import re
import struct
import time

from hoi4_copilot.catalog import BY_NAME
from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config
from hoi4_copilot.server import create_server
from hoi4_copilot.service import Service

TOOL_NAME = re.compile(r'hoi4_[a-z0-9_]+')


def small_save(player='SPR', date='1940.8.1.1', campaign='campaign-A', political_power=180, extra_country='', extra_root=''):
    """A minimal text save: one country with a few saved values, one neighbour."""
    return f'''HOI4txt
player="{player}"
date="{date}"
version="1.19.3-test"
game_unique_id="{campaign}"
states={{
 1={{ owner="SPR" manpower_pool={{ available=1200 locked=200 total=1400 }} }}
 2={{ owner="POR" manpower_pool={{ available=1500 locked=1000 total=2500 }} }}
}}
{extra_root}countries={{
 SPR={{
  stability=0.35 war_support=0.6
  politics={{ political_power={political_power} ruling_party=fascism }}
  focus={{ current="test_focus" progress=12 completed="test_completed" }}
  diplomacy={{ active_relations={{ }} }}
  {extra_country}
 }}
 POR={{ stability=0.5 politics={{ political_power=0 ruling_party=democratic }} diplomacy={{ active_relations={{ }} }} units={{ }} }}
 ENG={{ stability=0.7 politics={{ political_power=100 ruling_party=democratic }} units={{ }} }}
}}
threat={{threat=0.4}}
'''


BINARY_SAVE = b'HOI4bin' + bytes(64)


def make_service(root, saves=None, game_dir=None, stale_seconds=10 ** 9):
    """A Service over root/data with the given saves, written oldest first (the last one is the newest)."""
    data = root / 'data'
    folder = data / 'save games'
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.time() - 1000
    for name, body in ({'current.hoi4': small_save()} if saves is None else saves).items():
        path = folder / name
        if isinstance(body, bytes):
            path.write_bytes(body)
        else:
            path.write_text(body, encoding='utf-8')
        os.utime(path, (stamp, stamp))
        stamp += 100
    return Service(Config(data, (folder,), stale_seconds=stale_seconds, game_dir=game_dir))


def make_presenter(root, saves=None, tools='all', game_dir=None, budget=None, structured=False):
    return Presenter(make_service(root, saves, game_dir), budget=budget, structured=structured, tools=tools)


def named_tools(text):
    """The catalog tools a text names."""
    return {name for name in TOOL_NAME.findall(text or '') if name in BY_NAME}


def lowlevel(server):
    """The SDK's low-level server inside ours. SDK 2 renamed the attribute."""
    return getattr(server, '_lowlevel_server', None) or server._mcp_server


def in_session(server, body):
    """Run `await body(client)` against the server over the SDK's in-memory transport.

    Built from the parts that MCP SDK 1.x and 2.x share. The session is initialized before
    `body` runs; the server's answer to that is `client.handshake`."""
    import anyio
    from mcp import ClientSession
    from mcp.shared.memory import create_client_server_memory_streams

    async def main():
        low = lowlevel(server)
        async with create_client_server_memory_streams() as ((client_read, client_write), (server_read, server_write)):
            async with anyio.create_task_group() as group:
                group.start_soon(lambda: low.run(server_read, server_write, low.create_initialization_options()))
                try:
                    async with ClientSession(client_read, client_write) as client:
                        client.handshake = await client.initialize()
                        return await body(client)
                finally:
                    group.cancel_scope.cancel()
    return asyncio.run(main())


def prompt_text(server, name, arguments=None):
    result = asyncio.run(server.get_prompt(name, arguments or {}))
    return ' '.join(message.content.text for message in result.messages)


def resource_text(server, uri):
    return list(asyncio.run(server.read_resource(uri)))[0].content


# ------------------------------------------------------------------ a game folder with a strip map
def _bmp(path, rows):
    """Uncompressed 24-bit BMP from rows of (r, g, b) pixels, top row first."""
    width = len(rows[0])
    pad = (-width * 3) % 4
    body = b''.join(b''.join(bytes((b, g, r)) for r, g, b in row) + b'\0' * pad for row in reversed(rows))
    path.write_bytes(b'BM' + struct.pack('<IHHI', 54 + len(body), 0, 0, 54)
                     + struct.pack('<IiiHHIIiiII', 40, width, len(rows), 1, 24, 0, len(body), 2835, 2835, 0, 0) + body)


def _colour(province):
    return (250, 1, 1) if province == 9001 else (province + 1, (province * 7) % 250 + 1, (province * 13) % 250 + 1)


STRIP_STATES = 40      # state s holds the land provinces 2s-1 and 2s; AAA owns 1-30, BBB 31-40


def strip_map_game(root):
    """A game folder whose map is one strip of 40 two-province states."""
    game = root / 'game'
    for sub in ('localisation/english', 'map/strategicregions', 'history/states'):
        (game / sub).mkdir(parents=True)
    (game / 'localisation/english/x_l_english.yml').write_text('l_english:\n AAA: "Alphaland"\n BBB: "Betaland"\n', encoding='utf-8')
    (game / 'localisation/english/state_names_l_english.yml').write_text(
        'l_english:\n' + ''.join(f' STATE_{s}: "State{s:02d}"\n' for s in range(1, STRIP_STATES + 1)), encoding='utf-8')
    provinces = list(range(1, 2 * STRIP_STATES + 1))
    lines = ['0;0;0;0;land;false;unknown;0'] + ['%d;%d;%d;%d;land;false;plains;1' % ((p,) + _colour(p)) for p in provinces]
    lines.append('9001;%d;%d;%d;sea;true;ocean;1' % _colour(9001))
    (game / 'map/definition.csv').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    row = [_colour(p) for p in provinces for _ in range(2)]
    _bmp(game / 'map/provinces.bmp', [[_colour(9001)] * len(row), row, row])
    (game / 'map/adjacencies.csv').write_text('From;To;Type;Through;start_x;start_y;stop_x;stop_y;adjacency_rule_name;Comment\n', encoding='utf-8')
    for s in range(1, STRIP_STATES + 1):
        (game / f'history/states/{s}-x.txt').write_text(f'state={{\n id={s}\n provinces={{ {2 * s - 1} {2 * s} }}\n}}\n', encoding='utf-8')
    (game / 'map/strategicregions/1-x.txt').write_text(
        'strategic_region={ id=1 provinces={ ' + ' '.join(map(str, provinces)) + ' } }\n', encoding='utf-8')
    return game


def theatre_save(theatres, armies, per_army=5):
    """A country at war with `theatres` x `armies` armies; army a of a theatre has per_army + a divisions,
    a commander, a front-line order and a defensive order over six states."""
    out = ['HOI4txt', 'player="AAA"', 'date="1943.6.1.1"', 'version="1.19.3-test"', 'game_unique_id="theatres"', 'states={']
    out += [f' {s}={{ owner="{"AAA" if s <= 30 else "BBB"}" }}' for s in range(1, STRIP_STATES + 1)]
    out += ['}', 'division_templates={',
            ' division_template={ id={ id=10 type=52 } name="Infantry Division" regiments={ infantry={ x=0 y=0 } } }',
            ' division_template={ id={ id=11 type=52 } name="Armoured Division" regiments={ medium_armor={ x=0 y=0 } } }', '}']
    units, blocks, characters, statuses = [], [], [], []
    division = 1000
    for t in range(theatres):
        blocks.append(f'   theatre={{ id={{ id={15 + t} type=67 }}')
        refs = ''
        for a in range(armies):
            group, leader = 500 + t * 100 + a, 3000 + t * 100 + a
            characters.append(f' character={{ id={{ id={leader} type=74 }} country="AAA" token="AAA_gen_{leader}" name="General {t}-{a}" '
                              f'corps_commander={{ id={{ id={leader} type=50 }} skill=3 attack_skill=2 defense_skill=3 planning_skill=1 logistics_skill=2 traits={{ trait_a }} }} }}')
            statuses.append(f'character_status={{ character={{ id={leader} type=74 }} unit_leader=yes }}')
            members = ''
            for k in range(per_army + a):
                units.append(f'   division={{ id={{ id={division} type=51 }} name="Div {division}" division_template_id={{ id={10 + k % 2} type=52 }} '
                             f'location={1 + (a * 3 + k * 5) % 60} strength=0.9 organisation=40 max_supply=100 army_current_supply_ratio=80 dig_in=3 out_of_supply_days=0 }}')
                members += f' member={{ unit={{ id={division} type=51 }} }}'
                division += 1
            blocks.append(f'    orders_group={{ id={{ id={group} type=53 }} name="Army {t}-{a}" leader={{ id={leader} type=50 }} execution_type=1 our_power=900 enemy_power=450 '
                          f'order_instance={{ type=2 unique="Sector {a}" postfix="o_strat_offensive_default" root_front={{ id={7 + t} type=66 }} }} '
                          f'order_instance={{ type=5 states={{ 1 2 3 4 5 6 }} postfix="o_strat_defensive_default" }}{members} }}')
            refs += f' orders_group={{ id={group} type=53 }}'
        blocks.append(f'    field_marshal_group={{ id={{ id={800 + t} type=53 }} name="Army Group {t}"{refs} }}')
        blocks.append(f'    front={{ id={{ id={7 + t} type=66 }} provinces={{ 59 60 }} enemies={{ "BBB" }} }}')
        blocks.append(f'    theater_group={{ name="{("Western", "Eastern", "Southern", "Northern")[t % 4]} Theatre {t}" }} }}')
    out += ['countries={', ' AAA={', '  capital=1',
            '  diplomacy={ active_relations={ BBB={ war_relation={ first="AAA" second="BBB" start_date="1939.9.1.1" first_casualties=1 second_casualties=2 first_was_instigator=yes } } } }',
            '  characters={ ' + ' '.join(statuses) + ' }', '  units={'] + units + ['  }', '  theatres={'] + blocks + ['  }', ' }', ' BBB={ capital=31 }', '}',
                                                                                  'character_manager={ database={'] + characters + ['} }']
    return '\n'.join(out) + '\n'


def decisions_game(root):
    """A game folder with two decision files, to test the file filter of the rules lookup."""
    game = root / 'game'
    (game / 'localisation/english').mkdir(parents=True)
    (game / 'common/decisions/categories').mkdir(parents=True)
    (game / 'localisation/english/x_l_english.yml').write_text('l_english:\n SPR_thing_one: "Thing One"\n POR_thing_two: "Thing Two"\n', encoding='utf-8')
    (game / 'common/decisions/categories/cats.txt').write_text('SPR_cat = { }\nPOR_cat = { }\n', encoding='utf-8')
    (game / 'common/decisions/SPR.txt').write_text('SPR_cat = {\n SPR_thing_one = { icon = x cost = 40 }\n}\n', encoding='utf-8')
    (game / 'common/decisions/POR.txt').write_text('POR_cat = {\n POR_thing_two = { icon = x cost = 20 }\n}\n', encoding='utf-8')
    return game


def server_for(root, saves=None, tools='all', game_dir=None, budget=None, structured=False):
    """(MCP server, presenter, service) over a fresh synthetic folder."""
    presenter = make_presenter(root, saves, tools, game_dir, budget, structured)
    return create_server(presenter.service, presenter), presenter, presenter.service
