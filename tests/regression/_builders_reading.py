"""Synthetic saves, archives and child processes for the tests of saves.py, clausewitz.py and cli.py.

Everything is built under pytest's tmp_path. No real save or game folder is used.
"""
import io
import os
from pathlib import Path
import subprocess
import sys
import zipfile

from hoi4_copilot.saves import Config
from hoi4_copilot.service import Service

SRC = Path(__file__).resolve().parents[2] / 'src'
STEAM_GAME = ('steamapps', 'common', 'Hearts of Iron IV')
# What release 1.0.0 listed on every platform: on macOS and Linux this is a relative path.
WINDOWS_GUESS = 'C:/Program Files (x86)/Steam/steamapps/common/Hearts of Iron IV'


def save_text(player='SPR', date='1940.8.1.1', campaign='synthetic-campaign', top='', country=''):
    """A small complete text save. `top` is extra top-level text, `country` extra text in the player's block."""
    return (f'HOI4txt\nplayer="{player}"\ndate="{date}"\nversion="1.19.3-test"\ngame_unique_id="{campaign}"\n{top}'
            'states={\n 1={ owner="' + player + '" manpower_pool={ available=1200 locked=200 total=1400 } }\n}\n'
            'countries={\n ' + player + '={ stability=0.35 war_support=0.6 politics={ political_power=180 ruling_party=fascism } ' + country + ' }\n}\n')


SAVE = save_text()


def write_save(folder, name, content=SAVE, mtime=None):
    path = folder / name
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding='utf-8')
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def make_service(tmp_path, saves=None, **config):
    """(service, save folder) over tmp_path/'data'/'save games' holding the given {name: content}."""
    data = tmp_path / 'data'
    folder = data / 'save games'
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in (saves or {}).items():
        write_save(folder, name, content)
    config.setdefault('stale_seconds', 10 ** 9)
    return Service(Config(data, (folder,), **config)), folder


def zip_bytes(members, method=zipfile.ZIP_DEFLATED):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', method) as archive:
        for name, body in members:
            archive.writestr(name, body)
    return buffer.getvalue()


def game_folder(root, state_name=None):
    """A folder the server accepts as the game: it has localisation/ inside."""
    english = root / 'localisation' / 'english'
    english.mkdir(parents=True)
    (root / 'common').mkdir(exist_ok=True)
    if state_name:
        (english / 'state_names_l_english.yml').write_text(f'\ufeffl_english:\n STATE_1:0 "{state_name}"\n', encoding='utf-8')
    return root


def child_env(home=None, **extra):
    """The environment for a child interpreter: this source tree, no HOI4_* settings of the machine."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('HOI4_') and k != 'PYTHONUTF8'}
    env.update(PYTHONPATH=str(SRC), PYTHONDONTWRITEBYTECODE='1')
    if home is not None:
        env.update(HOME=str(home), USERPROFILE=str(home))
    env.update({k: str(v) for k, v in extra.items()})
    return env


def run_cli(args, env=None, cwd=None, text=True):
    return subprocess.run([sys.executable, '-m', 'hoi4_copilot.cli', *[str(a) for a in args]], env=env or child_env(), cwd=cwd,
                          capture_output=True, text=text, timeout=120, stdin=subprocess.DEVNULL,
                          **(dict(encoding='utf-8') if text else {}))


def run_python(code, env=None, cwd=None):
    return subprocess.run([sys.executable, '-c', code], env=env or child_env(), cwd=cwd, capture_output=True, text=True,
                          encoding='utf-8', timeout=120, stdin=subprocess.DEVNULL)
