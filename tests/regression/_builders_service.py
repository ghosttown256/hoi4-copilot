"""Builders for the service regression tests: synthetic saves and game folders, written into tmp_path.

Nothing here reads a real save or a real game installation. Country and state names are made up
or are ordinary country names; every file is created by the test that uses it.
"""
from __future__ import annotations

import os
import struct

from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

COUNTRY = 'stability=0.5 war_support=0.5 politics={ political_power=10 ruling_party=neutrality }'
ADJACENCY_HEADER = 'From;To;Type;Through;start_x;start_y;stop_x;stop_y;adjacency_rule_name;Comment\n'


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


def save_text(countries, states=None, player='SPR', date='1940.8.1.1', version='1.19.3-test', campaign='synthetic', extra=''):
    """A text save. countries: {tag: body or None for the plain body}; states: {id: owner tag or a full body}."""
    states = {1: next(iter(countries))} if states is None else states
    lines = ['HOI4txt']
    if player is not None:
        lines.append('player="%s"' % player)
    lines += ['date="%s"' % date, 'version="%s"' % version]
    if campaign is not None:
        lines.append('game_unique_id="%s"' % campaign)
    lines.append('states={')
    for sid, body in states.items():
        lines.append(' %s={ %s }' % (sid, body if '=' in str(body) else 'owner="%s"' % body))
    lines += ['}', 'countries={']
    for tag, body in countries.items():
        lines.append(' %s={ %s }' % (tag, COUNTRY if body is None else body))
    lines.append('}')
    return '\n'.join(lines) + '\n' + extra


def game_folder(root, names=None, files=None):
    """A game folder with localisation/english and common/. names: {localisation key: text}; files: {relative path: content}."""
    (root / 'localisation' / 'english').mkdir(parents=True, exist_ok=True)
    (root / 'common').mkdir(exist_ok=True)
    loc = ''.join(' %s: "%s"\n' % (key, text) for key, text in (names or {}).items())
    states = ''.join(' %s: "%s"\n' % (key, text) for key, text in (names or {}).items() if key.startswith('STATE_'))
    write(root / 'localisation' / 'english' / 'names_l_english.yml', 'l_english:\n' + loc)
    if states:
        write(root / 'localisation' / 'english' / 'state_names_l_english.yml', 'l_english:\n' + states)
    for rel, content in (files or {}).items():
        write(root / rel, content)
    return root


def service(tmp_path, save=None, saves=None, game=None, **config):
    """A Service over tmp_path/data. `saves` is a list of (file stem, text), oldest first, one hour apart."""
    data = tmp_path / 'data'
    folder = data / 'save games'
    folder.mkdir(parents=True, exist_ok=True)
    if save is not None:
        write(folder / 'current.hoi4', save)
    for index, (stem, text) in enumerate(saves or []):
        path = write(folder / (stem + '.hoi4'), text)
        stamp = 1_700_000_000 + 3600 * index   # in the past: a file dated ahead of the clock has no age
        os.utime(path, (stamp, stamp))
    config.setdefault('stale_seconds', 10 ** 12)
    return Service(Config(data, (folder,), game_dir=game, **config))


def presenter(svc, **options):
    options.setdefault('tools', 'all')
    options.setdefault('structured', False)
    return Presenter(svc, **options)


def ok(svc, tool, **args):
    """The whole result of a call that must succeed."""
    result = svc.invoke(tool, args)
    assert result.get('success'), result
    return result


def failed(svc, tool, **args):
    """The error of a call that must fail."""
    result = svc.invoke(tool, args)
    assert not result.get('success'), result
    return result['error']


def said(result):
    """Everything in an answer a reader could see, as one lower-case string."""
    import json
    return json.dumps(result, ensure_ascii=False).lower()


def _bmp(path, rows):
    width = len(rows[0])
    pad = (-width * 3) % 4
    body = b''.join(b''.join(bytes((b, g, r)) for r, g, b in row) + b'\0' * pad for row in reversed(rows))
    path.write_bytes(b'BM' + struct.pack('<IHHI', 54 + len(body), 0, 0, 54)
                     + struct.pack('<IiiHHIIiiII', 40, width, len(rows), 1, 24, 0, len(body), 2835, 2835, 0, 0) + body)


def map_files(game, provinces_of, adjacencies=''):
    """A strip map: provinces_of = {state id: [province ids]}, provinces side by side in the given order."""
    colour = lambda i: (i % 250 + 1, (i * 7) % 250 + 1, (i * 13) % 250 + 1)
    provinces = [p for group in provinces_of.values() for p in group]
    write(game / 'map' / 'definition.csv', '0;0;0;0;land;false;unknown;0\n' + ''.join(
        '%d;%d;%d;%d;land;false;plains;1\n' % ((p,) + colour(p)) for p in provinces))
    row = [colour(p) for p in provinces for _ in range(2)]
    _bmp(game / 'map' / 'provinces.bmp', [row, row, row])
    write(game / 'map' / 'adjacencies.csv', ADJACENCY_HEADER + adjacencies)
    for sid, group in provinces_of.items():
        write(game / 'history' / 'states' / ('%d-x.txt' % sid), 'state={\n id=%d\n provinces={ %s }\n}\n' % (sid, ' '.join(map(str, group))))
    return game


def later(path, seconds=5):
    """Move a file's modification time forward, as an edit made after the server last looked."""
    info = path.stat()
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + seconds * 1_000_000_000))
