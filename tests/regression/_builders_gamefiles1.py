"""Synthetic game folders, saves and services for the regression tests of the game-file index.
Everything is written under the folder a test passes in (pytest's tmp_path)."""
import json
import os

from hoi4_copilot.gamefiles import GameData
from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

# A small text save: SPR is the player. `top` goes in front of the states, `country` into SPR.
SAVE = ('HOI4txt\nplayer="SPR"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="synthetic-campaign"\n'
        '%(top)s'
        'states={\n 1={ owner="SPR" manpower_pool={ available=1200 locked=200 total=1400 } }\n 2={ owner="POR" }\n}\n'
        'countries={\n'
        ' SPR={ stability=0.35 war_support=0.6 politics={ political_power=%(power)s ruling_party=fascism } %(country)s }\n'
        ' POR={ stability=0.5 politics={ political_power=0 } }\n'
        '}\n')


def write_game(root, files, loc=''):
    """The game folder root/game with `files` ({path below the game folder: text}) and one English
    localisation file holding the lines of `loc` (' key:0 "Text"\\n' each)."""
    game = root / 'game'
    english = game / 'localisation' / 'english'
    english.mkdir(parents=True, exist_ok=True)
    (english / 'x_l_english.yml').write_text('l_english:\n' + loc, encoding='utf-8')
    for rel, body in files.items():
        path = game / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding='utf-8')
    return game


def game_data_of(root, files, loc=''):
    """A GameData of its own (not the cached one) over a new synthetic game folder."""
    return GameData(write_game(root, files, loc))


def service_of(root, files, loc='', country='', top='', power=180, save=None):
    """A Service over a new synthetic game folder and a save folder with one save."""
    game = write_game(root, files, loc)
    saves = root / 'data' / 'save games'
    saves.mkdir(parents=True, exist_ok=True)
    text = save if save is not None else SAVE % dict(top=top, country=country, power=power)
    (saves / 'current.hoi4').write_text(text, encoding='utf-8')
    return Service(Config(root / 'data', (saves,), stale_seconds=10 ** 9, game_dir=game))


def call(svc, tool, **args):
    """The data of a tool call that has to succeed."""
    result = svc.invoke(tool, args)
    assert result.get('success'), result.get('error')
    return result['data']


def rewrite(path, body):
    """New content with a clearly later modification time, as a game patch leaves it."""
    before = path.stat()
    path.write_text(body, encoding='utf-8')
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 5 * 10 ** 9))


def blames_the_save(value):
    """The words of the save parser found in `value`: none of them belongs in a message about a game file."""
    low = json.dumps(value).lower()
    return [w for w in ('save_incomplete', 'save_syntax', 'save_number', 'save contains', 'finish saving', 'save again', 'fresh text save')
            if w in low]
