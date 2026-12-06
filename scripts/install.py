#!/usr/bin/env python3
# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
r"""Install HOI4 Co-Pilot into this folder, test it and connect an AI assistant.

One script for macOS, Windows and Linux; it needs only a standard Python.

    python scripts/install.py                             install, test, then ask what to connect
    python scripts/install.py --connect claude-desktop    the same without the question
    python scripts/install.py --connect none              install and test only
    python scripts/install.py --game-dir "D:\SteamLibrary\steamapps\common\Hearts of Iron IV"
                                                          the game is not in Steam's default place
    python scripts/install.py --latest                    newest compatible packages instead of the tested set

Everything it creates stays in this folder (.venv and skill-zips). The only file it can
change anywhere else is an assistant's settings file, after showing the change, and a
backup is written next to that file first. Running it again repairs or updates the
installation; it never touches the game, saves or game settings. A .venv it cannot use is
renamed and kept, never deleted.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

# The same floor as requires-python in pyproject.toml; tests/test_installation.py compares them.
MINIMUM = (3, 11)
ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / '.venv'
SERVER_NAME = 'hoi4-copilot'
# -I keeps the assistant's working directory, PYTHONPATH and user site-packages off the import
# path, so only the installed package can answer. -X utf8 makes text behave alike on every system.
SERVER_ARGS = ['-I', '-X', 'utf8', '-m', 'hoi4_copilot.cli', 'serve']
CLIENTS = ('claude-desktop', 'claude-code', 'codex', 'other')
DOWNLOADS = 'https://www.python.org/downloads/'


class Stop(Exception):
    """Ends the installer with a message for the player instead of a traceback."""


def say(text=''):
    print(text, flush=True)


def run(command, **options):
    return subprocess.run([str(part) for part in command], cwd=str(ROOT), **options)


def venv_python(venv=VENV, windows=None):
    windows = os.name == 'nt' if windows is None else windows
    return Path(venv) / ('Scripts/python.exe' if windows else 'bin/python')


def cli_path(windows=None):
    """The installed command as a player types it from this folder."""
    windows = os.name == 'nt' if windows is None else windows
    return '.\\.venv\\Scripts\\hoi4-copilot.exe' if windows else '.venv/bin/hoi4-copilot'


def quoted(text, shell=None):
    """A path or folder setting as one literal argument in the named shell."""
    shell = shell or ('cmd' if os.name == 'nt' else 'posix')
    text = str(text)
    if shell == 'powershell':
        # PowerShell also recognizes typographic single quotes as delimiters. Doubling a
        # delimiter preserves it, and single-quoted strings keep dollar signs and backticks literal.
        return "'" + re.sub(r"['‘’‚‛]", r"\g<0>\g<0>", text) + "'"
    if shell == 'cmd':
        # Windows argv parsing consumes pairs of backslashes before the final double quote.
        return '"%s"' % (text + '\\' * (len(text) - len(text.rstrip('\\'))))
    return "'%s'" % text.replace("'", "'\\''")


def print_commands(render, indent):
    if os.name == 'nt':
        for label, shell in [('PowerShell:', 'powershell'), ('Command Prompt:', 'cmd')]:
            say(indent + label)
            say(indent + render(shell))
    else:
        say(indent + render('posix'))


def clean_windows_folder(path):
    """Remove redundant trailing backslashes from a Windows folder path (keeping drive roots like D:\\).

    Windows PowerShell 5.1 wraps native arguments that contain spaces in double quotes without
    doubling a trailing backslash, which makes \\" swallow the next argument. Stripping redundant
    trailing backslashes avoids that bug in both PowerShell 5.1 and PowerShell 7.
    """
    text = str(path)
    stripped = text.rstrip('\\')
    if not stripped:
        return text
    if len(stripped) == 2 and stripped[1] == ':' and stripped[0].isalpha():
        return stripped + '\\'
    return stripped


def cli_command(command, folders=None, *, shell=None, saves=False):
    """A hoi4-copilot command as the player types it from this folder, naming the folders in use.

    A terminal does not see the settings in an assistant's entry. A user folder in another place
    than the default therefore has to be in the command itself, or the command would work on the
    default folder: for configure-text-saves that would be the wrong settings.txt. The folder
    options go before the command name; `saves` adds the save folders as well.
    """
    shell = shell or ('cmd' if os.name == 'nt' else 'posix')
    windows = shell != 'posix'
    folders = folders or {}
    parts = [cli_path(windows)]
    if (folders.get('HOI4_DATA_DIR') or '').strip():
        data_dir = clean_windows_folder(folders['HOI4_DATA_DIR']) if windows else folders['HOI4_DATA_DIR']
        parts += ['--data-dir', quoted(data_dir, shell)]
    if saves:
        for folder in (folders.get('HOI4_SAVE_DIRS') or '').split(';' if windows else ':'):
            if folder.strip():
                value = clean_windows_folder(folder) if windows else folder
                parts += ['--save-dir', quoted(value, shell)]
    return ' '.join(parts + [command])


# --- 1. Python ---------------------------------------------------------------------------

def check_python(version=None):
    version = tuple(version or sys.version_info[:3])
    if version[:2] < MINIMUM:
        raise Stop('This is Python %s. HOI4 Co-Pilot needs Python %d.%d or newer.\n'
                   'Install the newest Python from %s and run the installer again.'
                   % ('.'.join(map(str, version)), MINIMUM[0], MINIMUM[1], DOWNLOADS))
    return '.'.join(map(str, version))


# --- 2. The private environment ------------------------------------------------------------

def usable(python):
    """True when the environment runs, has pip and was made by this Python minor version."""
    if not Path(python).is_file():
        return False
    probe = 'import sys, pip; print("%d.%d" % sys.version_info[:2])'
    try:
        result = subprocess.run([str(python), '-I', '-c', probe], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == '%d.%d' % sys.version_info[:2]


def set_aside(folder):
    """Rename a folder that is in the way to a name that is not in use, and return the new path.

    Renamed, never deleted: whatever was in the folder is still there afterwards.
    """
    folder = Path(folder)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    number = 1
    while True:
        target = folder.with_name('%s-old-%s%s' % (folder.name, stamp, '-%d' % number if number > 1 else ''))
        if not os.path.lexists(target):
            os.rename(folder, target)
            return target
        number += 1


def ensure_environment():
    python = venv_python(VENV)
    if Path(sys.prefix).resolve() == VENV.resolve():
        return python   # started with the environment's own Python: it is evidently usable
    if usable(python):
        return python
    if os.path.lexists(VENV):
        # It cannot be used, but it may hold more than an installer put there: it is kept under another name.
        try:
            kept = set_aside(VENV)
        except OSError as error:
            raise Stop('The folder .venv in the Co-Pilot folder cannot be used as it is: it is incomplete, or it was made\n'
                       'by another Python version. It could not be renamed to make room for a new one (%s).\n'
                       '- If an AI app is using Co-Pilot right now, quit that app completely and run the installer again.\n'
                       '- Otherwise rename or move the folder .venv yourself, then run the installer again.'
                       % (error.strerror or type(error).__name__))
        say('     The existing .venv cannot be used as it is: it is incomplete, or it was made by another Python version.')
        say('     It was renamed to %s and a new one is created. Nothing in it was deleted;' % kept.name)
        say('     delete that folder yourself when you need nothing from it.')
    result = run([sys.executable, '-m', 'venv', VENV])
    if result.returncode != 0 or not usable(python):
        # Only the half-made folder of this run is removed: there was no .venv a moment ago.
        shutil.rmtree(VENV, ignore_errors=True)
        raise Stop('The private Python environment (.venv) could not be created. The message above, if there is one, gives the reason.\n'
                   '- On Linux, install the venv package of your Python first (Debian/Ubuntu: sudo apt install python3-venv).\n'
                   '- Otherwise install the standard Python from %s and run the installer again.' % DOWNLOADS)
    return python


# --- 3. Packages ---------------------------------------------------------------------------

# pip's own wording when a pinned package has no ready-made build for this computer.
NO_BUILD_FOR_THIS_COMPUTER = ('No matching distribution found', 'Could not find a version that satisfies')
RETRY_HELP = ('- Check the internet connection and run the installer again.\n'
              '- If an AI app is using Co-Pilot right now, quit that app completely first.\n'
              '- On Windows, a very long folder path can be the cause: move this folder to a short path such as C:\\HOI4-Copilot.')


def install_packages(python, latest=False):
    """Install the tested, hash-checked dependency set, then this project.

    requirements.lock covers CPython 3.11-3.15 on Windows, Linux and Apple Silicon Macs. Where it
    has no ready-made package (an Intel Mac, a brand-new Python), the newest compatible versions
    are installed instead and the test that follows decides whether the result works. A package
    that fails its checksum is never worked around: the installer stops.
    """
    # Quiet: pip still prints its warnings and errors, but not a line for every file it fetches.
    pip = [python, '-I', '-m', 'pip', '--quiet', '--disable-pip-version-check', '--no-input']
    lock = ROOT / 'requirements.lock'
    tested = False
    if not latest and lock.is_file():
        result = run(pip + ['install', '--require-hashes', '--only-binary', ':all:', '-r', lock],
                     stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')
        sys.stderr.write(result.stderr)
        sys.stderr.flush()
        tested = result.returncode == 0
        if not tested and 'DO NOT MATCH THE HASHES' in result.stderr:
            raise Stop('A downloaded package did not match the checksum recorded in requirements.lock, so nothing was installed.\n'
                       'This is usually a damaged download: run the installer again. If it happens again, report it\n'
                       '(see README.md, "Help"); do not work around it unless you know why the package differs.')
        if not tested and not any(marker in result.stderr for marker in NO_BUILD_FOR_THIS_COMPUTER):
            raise Stop("The Python packages could not be installed. pip's message above gives the reason.\n" + RETRY_HELP)
        if not tested:
            say('')
            say('  The tested package set has no ready-made build for this computer (for example an Intel Mac')
            say('  or a brand-new Python). Installing the newest compatible versions instead.')
            say('')
    if tested:
        result = run(pip + ['install', '--no-deps', '--force-reinstall', ROOT])
    else:
        result = run(pip + ['install', '--prefer-binary', '--upgrade', '--upgrade-strategy', 'eager', ROOT])
    if result.returncode != 0 or run(pip + ['check']).returncode != 0:
        raise Stop("The Python packages could not be installed. pip's message above gives the reason.\n" + RETRY_HELP)
    return 'the tested set from requirements.lock' if tested else 'the newest compatible versions'


# --- 4. Test -------------------------------------------------------------------------------

def smoke_test(python):
    """Start the installed server the way an assistant does and read the sample campaign."""
    result = run([python, '-I', '-X', 'utf8', ROOT / 'scripts' / 'smoke_test.py', '--synthetic'],
                 capture_output=True, text=True, encoding='utf-8', errors='replace')
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    try:
        summary = json.loads(lines[-1]) if result.returncode == 0 else None
    except (ValueError, IndexError):
        summary = None
    if not isinstance(summary, dict) or not summary.get('success'):
        detail = (result.stderr or result.stdout or '').strip().splitlines()[-12:]
        raise Stop('The installed server did not pass its test:\n  ' + '\n  '.join(detail) +
                   '\nRun the installer again. If it fails the same way, report the lines above (see README.md, "Help").')
    return summary


# --- 5. The player's folders ---------------------------------------------------------------

# The folder settings of the server, and the installer option that stores each for the assistant.
FOLDER_OPTIONS = {'HOI4_GAME_DIR': '--game-dir', 'HOI4_DATA_DIR': '--data-dir', 'HOI4_SAVE_DIRS': '--save-dir'}
GAME_FOLDER_HELP = ('In Steam: right-click Hearts of Iron IV, then Manage > Browse local files. '
                    'The folder that opens (it contains "common" and "localisation") is the game folder.')


def absolute(path):
    return Path(path).expanduser().resolve()


def setting(name, *sources):
    """The first value of a setting in these mappings that is not blank, or ''. Blank means "not set", as in the server."""
    for source in sources:
        value = source.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return ''


def pasted_path(text, windows=None):
    """A folder as typed, pasted or dragged into the terminal: quotes and escaped spaces removed."""
    windows = os.name == 'nt' if windows is None else windows
    text = text.strip()
    if not text:
        return None
    if windows:
        return Path(text.strip('"'))
    try:
        parts = shlex.split(text)
    except ValueError:
        parts = [text]
    return Path(parts[0]) if len(parts) == 1 else Path(text)


def game_folder(path):
    """The checked game folder, or a Stop that says what the right folder looks like."""
    folder = absolute(path)
    if not (folder / 'localisation').is_dir():
        raise Stop('This does not look like the game folder (it has no "localisation" folder inside):\n  %s\n%s'
                   % (folder, GAME_FOLDER_HELP))
    return folder


def folder_environment(options):
    """The HOI4_* settings for --game-dir, --data-dir and --save-dir, checked before anything is written."""
    env = {}
    if options.game_dir:
        env['HOI4_GAME_DIR'] = str(game_folder(options.game_dir))
    for name, value in (('--data-dir', options.data_dir), *(('--save-dir', folder) for folder in options.save_dir or ())):
        if value and not absolute(value).is_dir():
            raise Stop('%s: this folder does not exist:\n  %s' % (name, absolute(value)))
    if options.data_dir:
        env['HOI4_DATA_DIR'] = str(absolute(options.data_dir))
    if options.save_dir:
        env['HOI4_SAVE_DIRS'] = os.pathsep.join(str(absolute(folder)) for folder in options.save_dir)
    return env


def remembered_environment(config=None):
    """Folder settings stored earlier in Claude Desktop's entry (or the --config file), so a re-run starts from them."""
    try:
        path = Path(config).expanduser() if config else claude_desktop_config()
        entry = read_json_config(path).get('mcpServers', {}).get(SERVER_NAME, {})
    except (Stop, OSError):
        return {}
    env = entry.get('env') if isinstance(entry, dict) else None
    return {name: env[name] for name in FOLDER_OPTIONS if isinstance(env, dict) and isinstance(env.get(name), str)}


def diagnose(python, env):
    """What the installed server finds on this computer (the doctor command), or None."""
    result = run([python, '-I', '-X', 'utf8', '-m', 'hoi4_copilot.cli', 'doctor'], capture_output=True, text=True,
                 encoding='utf-8', errors='replace', env={**os.environ, **env})
    try:
        data = json.loads(result.stdout)['data']
    except (ValueError, KeyError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def report_folders(status):
    """Print what was found; returns (saves found, game found)."""
    folders = [entry for entry in status.get('save_dirs') or [] if isinstance(entry, dict)]
    saves = any(entry.get('exists') for entry in folders)
    game = bool((status.get('game_files') or {}).get('found'))
    for entry in folders:
        say('     Save folder: %s  %s' % ('found    ' if entry.get('exists') else 'NOT FOUND', entry.get('path')))
    say('     Game files:  %s  %s' % ('found    ' if game else 'NOT FOUND', status.get('game_dir') or ''))
    setting = status.get('save_as_binary')
    if saves and setting != 'no':
        say('     The game still writes saves Co-Pilot cannot read; step 1 below changes that.')
    return saves, game


def terminal_note(names):
    """What to tell the player about folder variables that the check used but that are not stored for the assistant."""
    if not names:
        return []
    one = len(names) == 1
    return ['Note: this check used %s, which %s set where the installer runs. An assistant app may not'
            % (' and '.join(names), 'is' if one else 'are'),
            'see %s; run the installer with %s to store the folder%s for your assistant.'
            % ('that setting' if one else 'those settings', ' and '.join(FOLDER_OPTIONS[name] for name in names), '' if one else 's')]


def ask_for_game_folder():
    """Interactive: let the player paste the game folder. Returns a checked folder or None."""
    say('')
    say('     The game files were not found, so names, rules and the map would be missing from answers.')
    say('     ' + GAME_FOLDER_HELP)
    while True:
        try:
            answer = input('     Paste or drag that folder here and press Enter (or just Enter to skip): ')
        except EOFError:
            return None
        folder = pasted_path(answer)
        if folder is None:
            return None
        try:
            return game_folder(folder)
        except Stop as stop:
            say('     ' + str(stop).replace('\n', '\n     '))


# --- 6. Skill ZIP --------------------------------------------------------------------------

def build_skill_zips(root=ROOT):
    """Write skill-zips/<skill>.zip for each skill folder: the form assistants accept as an upload.

    Built here rather than kept in the repository, so it can never differ from the skill text.
    Fixed timestamps and order: the same skill always gives the same bytes.
    """
    built = []
    for skill in sorted(path.parent for path in (Path(root) / 'skills').glob('*/SKILL.md')):
        target = Path(root) / 'skill-zips' / (skill.name + '.zip')
        target.parent.mkdir(exist_ok=True)
        files = sorted((path for path in skill.rglob('*') if path.is_file() and not path.name.startswith('.')),
                       key=lambda path: path.relative_to(skill).as_posix())
        members = [((Path(skill.name) / path.relative_to(skill)).as_posix(), path.read_bytes()) for path in files]
        # The ZIP is handed out on its own: it carries the licence, and the version of the server it describes.
        licence = Path(root) / 'LICENSE'
        if licence.is_file():
            members.append((skill.name + '/LICENSE', licence.read_bytes()))
        version = package_version(root)
        if version:
            members.append((skill.name + '/VERSION', ('%s for HOI4 Co-Pilot %s\n' % (skill.name, version)).encode('utf-8')))
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, data in members:
                info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (0o100644) << 16
                archive.writestr(info, data)
        built.append(target)
    return built


def package_version(root=ROOT):
    """The version in src/hoi4_copilot/__init__.py, read as text (the package need not be importable here)."""
    try:
        text = (Path(root) / 'src' / 'hoi4_copilot' / '__init__.py').read_text(encoding='utf-8')
    except OSError:
        return None
    found = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.MULTILINE)
    return found.group(1) if found else None


# --- 7. Connect an assistant ---------------------------------------------------------------

def server_entry(python, env=None):
    entry = {'command': str(python), 'args': list(SERVER_ARGS)}
    if env:
        entry['env'] = dict(env)
    return entry


def claude_desktop_config(system=None, home=None, environ=None):
    """Where Claude Desktop keeps its settings file on this system."""
    system = system or platform.system()
    home = Path(home) if home else Path.home()
    environ = os.environ if environ is None else environ
    name = 'claude_desktop_config.json'
    if system == 'Darwin':
        return home / 'Library' / 'Application Support' / 'Claude' / name
    if system == 'Windows':
        roaming = Path(environ.get('APPDATA') or home / 'AppData' / 'Roaming') / 'Claude'
        local = Path(environ.get('LOCALAPPDATA') or home / 'AppData' / 'Local')
        # A Claude Desktop installed as a Windows app package keeps its own copy of the Roaming folder.
        packaged = sorted((local / 'Packages').glob('Claude_*/LocalCache/Roaming/Claude'))
        folder = next((path for path in packaged + [roaming] if path.is_dir()), roaming)
        return folder / name
    return Path(environ.get('XDG_CONFIG_HOME') or home / '.config') / 'Claude' / name


def read_json_config(path):
    """The settings file as a dict; a missing or empty file is an empty one."""
    path = Path(path)
    if not path.exists():
        return {}
    try:
        text = path.read_text(encoding='utf-8-sig')
        data = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as error:
        raise Stop('%s is not valid JSON (line %d, column %d: %s).\nCorrect it in a text editor, or restore a backup, '
                   'and run the installer again. Nothing was changed.' % (path, error.lineno, error.colno, error.msg))
    except (OSError, UnicodeDecodeError) as error:
        raise Stop('%s could not be read (%s). Nothing was changed.' % (path, error))
    if not isinstance(data, dict) or not isinstance(data.get('mcpServers', {}), dict):
        raise Stop('%s does not hold a settings object with an "mcpServers" object. Nothing was changed.' % path)
    return data


def merged_config(data, entry):
    """A copy of the settings with this server's entry set.

    "command" and "args" are replaced and the folder settings given to the installer are added.
    Everything else in an existing entry (other env values, timeouts, disabled tools) and every
    other server stays as it is.
    """
    servers = dict(data.get('mcpServers', {}))
    previous = servers.get(SERVER_NAME)
    previous = previous if isinstance(previous, dict) else {}
    merged = {**previous, **entry}
    kept_env = previous.get('env') if isinstance(previous.get('env'), dict) else {}
    if kept_env or entry.get('env'):
        merged['env'] = {**kept_env, **entry.get('env', {})}
    servers[SERVER_NAME] = merged
    return {**data, 'mcpServers': servers}


def backup_copy(path):
    """Copy the file next to itself under a name that is not in use, and return the copy's path.

    The name carries the date and time; a number is added when that name is taken, so two
    backups made within one second are both kept. The copy is created exclusively: a file
    that already exists is never written over.
    """
    path = Path(path)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    number = 1
    while True:
        backup = path.with_name('%s.backup-%s%s%s' % (path.stem, stamp, '-%d' % number if number > 1 else '', path.suffix))
        try:
            # Private from the first byte: a settings file can hold the access keys of other servers.
            handle = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
        except FileExistsError:
            number += 1
            continue
        try:
            with os.fdopen(handle, 'wb') as target:
                target.write(path.read_bytes())
            shutil.copystat(path, backup)   # the times and the access rights of the original
        except OSError:
            discard(backup)
            raise
        return backup


def locked(path):
    """Why the system would refuse to replace the file, as (what, how to undo it), or None. Asked before anything is written."""
    try:
        info = os.stat(path)
    except OSError:
        return None
    if os.name == 'nt' and not info.st_mode & stat.S_IWRITE:
        return 'it is marked read-only', 'Right-click the file, open Properties and untick "Read-only"'
    flags = 0
    for name in ('UF_IMMUTABLE', 'UF_APPEND', 'UF_NOUNLINK', 'SF_IMMUTABLE', 'SF_APPEND', 'SF_NOUNLINK'):
        flags |= getattr(stat, name, 0)
    if getattr(info, 'st_flags', 0) & flags:
        return 'it is locked', 'Select the file in Finder, open File > Get Info and untick "Locked"'
    return None


def real_file(path):
    """The file a settings path stands for: for a link, the file it points to, so the link itself is never replaced."""
    path = Path(path)
    try:
        return path.resolve() if path.is_symlink() else path
    except (OSError, RuntimeError):   # a link that leads back to itself
        return path


def discard(path):
    """Delete a file this run created. Windows does not delete a read-only file, so it is made writable first."""
    try:
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
        os.unlink(path)
    except OSError:
        pass


def write_json_config(path, data):
    """Replace the file in one step, after copying the old one next to it. Returns the backup path or None.

    A link is followed: the file it points to is copied and replaced, and the link stays. A file
    the system would not let go of (locked, read-only) is reported before anything is created.
    """
    path = real_file(path)
    refusal = locked(path)
    if refusal:
        raise Stop('%s cannot be changed: %s.\nThe file is unchanged. %s, then run the installer again.' % ((path,) + refusal))
    backup = temporary = None
    replaced = False
    try:
        if path.exists():
            backup = backup_copy(path)
        handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix='.' + path.name + '.')
        with os.fdopen(handle, 'w', encoding='utf-8', newline='\n') as stream:
            stream.write(json.dumps(data, indent=2, ensure_ascii=False) + '\n')
        if path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
        replaced = True
    except (OSError, UnicodeError) as error:
        raise Stop('%s could not be written (%s).\nThe file is unchanged. Close the app that uses it, check that the file and '
                   'its folder can be written to, and run the installer again.' % (path, getattr(error, 'strerror', None) or error))
    finally:
        # Replacing is the last step, so a failure anywhere leaves the file as it was. Then nothing else
        # stays behind either: no half-written file, and no backup of a file that did not change.
        if not replaced:
            for leftover in (temporary, backup):
                if leftover:
                    discard(leftover)
    return backup


def connect_json(path, python, assume_yes, app, env=None):
    """Add or update this server in a JSON settings file with an "mcpServers" object."""
    path = Path(path).expanduser()
    if not path.parent.is_dir():
        raise Stop('The settings folder of %s was not found:\n  %s\nInstall and open %s once, then run the installer again. '
                   'If it keeps its settings elsewhere, pass that file with --config.' % (app, path.parent, app))
    data = read_json_config(path)
    entry = server_entry(python, env)
    updated = merged_config(data, entry)
    if updated == data:
        say('  %s is already connected to this installation. Nothing to change.' % app)
        return False
    previous = data.get('mcpServers', {}).get(SERVER_NAME)
    say('  Settings file: %s' % path)
    if real_file(path) != path:
        say('  It is a link to %s: that file is changed, and the link stays as it is.' % real_file(path))
    say('  %s the entry "%s":' % ('Updates' if previous else 'Adds', SERVER_NAME))
    say('    command: %s' % entry['command'])
    say('    args:    %s' % ' '.join(entry['args']))
    for name, value in sorted(entry.get('env', {}).items()):
        say('    %s: %s' % (name, value))
    kept = (set(previous) - set(entry)) | ({'env'} if previous.get('env') else set()) if isinstance(previous, dict) else set()
    if kept:
        say('    kept from your existing entry: %s' % ', '.join(sorted(kept)))
    if not assume_yes and not confirm('  Write this change? A backup of the file is kept next to it.'):
        say('  Left unchanged.')
        return False
    backup = write_json_config(path, updated)
    say('  Written.' + (' Backup: %s' % backup if backup else ''))
    say('  Quit %s completely and open it again, then start a new chat.' % app)
    return True


def env_options(env, shell):
    parts = []
    for name, value in sorted((env or {}).items()):
        if shell != 'posix' and isinstance(value, str):
            if name == 'HOI4_SAVE_DIRS':
                value = ';'.join(clean_windows_folder(p) for p in value.split(';') if p.strip())
            elif name in FOLDER_OPTIONS:
                value = clean_windows_folder(value)
        parts.append('--env %s ' % quoted('%s=%s' % (name, value), shell))
    return ''.join(parts)


def show_claude_code(python, env=None):
    say('  Run this once in a terminal:')
    print_commands(lambda shell: 'claude mcp add --scope user %s%s -- %s %s' % (
        env_options(env, shell), SERVER_NAME, quoted(python, shell), ' '.join(SERVER_ARGS)), '    ')
    say('  Then type /mcp in a new Claude Code session to check that it is connected.')
    say('  Optional advisor skill: copy the folder skills/hoi4-play-advisor into the "skills" folder inside')
    say('  the ".claude" folder of your home directory.')


def show_codex(python, env=None):
    say('  Run this once in a terminal:')
    print_commands(lambda shell: 'codex mcp add %s %s-- %s %s' % (
        SERVER_NAME, env_options(env, shell), quoted(python, shell), ' '.join(SERVER_ARGS)), '    ')
    say('  Then start a new Codex session.')


def show_other(python, env=None):
    say('  For an app with a JSON settings file, add this inside its "mcpServers" object,')
    say('  or let the installer do it: --connect other --config <path to that file>')
    say('')
    for line in json.dumps({SERVER_NAME: server_entry(python, env)}, indent=2, ensure_ascii=False).splitlines():
        say('    ' + line)
    say('')
    say('  For an app that asks for a command: the command is the first value, the arguments are the list.')


def connect(client, python, assume_yes=False, config=None, env=None):
    if client == 'claude-desktop':
        return connect_json(config or claude_desktop_config(), python, assume_yes, 'Claude Desktop', env)
    if client == 'other' and config:
        return connect_json(config, python, assume_yes, 'the app', env)
    {'claude-code': show_claude_code, 'codex': show_codex, 'other': show_other}[client](python, env)
    return False


def confirm(question):
    try:
        return input(question + ' [y/N] ').strip().lower() in ('y', 'yes')
    except EOFError:
        return False


def ask_and_connect(python, assume_yes, env=None):
    while True:
        say('')
        say('Connect an assistant now?')
        say('  1  Claude Desktop   (the installer writes its settings file; a backup is kept)')
        say('  2  Claude Code      (shows the command to run)')
        say('  3  Codex            (shows the command to run)')
        say('  4  Another app      (shows the settings to paste)')
        say('  Enter = finished')
        try:
            choice = input('> ').strip()
        except EOFError:
            return
        if not choice:
            return
        client = dict(zip('1234', CLIENTS)).get(choice)
        if not client:
            say('  Type 1, 2, 3 or 4, or press Enter.')
            continue
        try:
            connect(client, python, assume_yes, env=env)
        except Stop as stop:
            say('  ' + str(stop).replace('\n', '\n  '))


# --- main ----------------------------------------------------------------------------------

def parse(argv=None):
    parser = argparse.ArgumentParser(description='Install HOI4 Co-Pilot into this folder, test it and connect an AI assistant.')
    parser.add_argument('--connect', choices=CLIENTS + ('none',),
                        help='connect this assistant without asking; "none" installs and tests only')
    parser.add_argument('--config', type=Path, help='settings file to use with --connect claude-desktop or --connect other')
    parser.add_argument('--yes', action='store_true', help='write the settings file without asking for confirmation')
    parser.add_argument('--game-dir', type=Path, metavar='FOLDER',
                        help='the game folder (contains "common" and "localisation"), when it is not in Steam\'s default place')
    parser.add_argument('--data-dir', type=Path, metavar='FOLDER',
                        help='the game\'s user folder (contains settings.txt and "save games"), when it is not in Documents')
    parser.add_argument('--save-dir', type=Path, metavar='FOLDER', action='append',
                        help='a folder with saves; repeat for several (replaces the default "save games" folder)')
    parser.add_argument('--latest', action='store_true',
                        help='install the newest compatible packages instead of the tested set in requirements.lock')
    return parser.parse_args(argv)


def main(argv=None):
    options = parse(argv)
    for stream in (sys.stdout, sys.stderr):   # a folder name the console cannot show must not stop the installer
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='backslashreplace')
    interactive = bool(sys.stdin and sys.stdin.isatty())
    say('HOI4 Co-Pilot installer')
    say('Folder: %s' % ROOT)
    say('')
    say('1/5  Python %s' % check_python())
    env = folder_environment(options)
    say('2/5  Preparing the private Python environment (.venv) ...')
    python = ensure_environment()
    say('3/5  Installing the packages (needs the internet the first time; this can take a minute) ...')
    say('     Installed %s.' % install_packages(python, options.latest))
    say('4/5  Testing the installed server with the sample campaign ...')
    summary = smoke_test(python)
    say('     Passed: the sample campaign was read as %s on %s; %s tools; Co-Pilot %s.'
        % (summary.get('fixture_player'), summary.get('fixture_date'), summary.get('tools'), summary.get('version')))
    for archive in build_skill_zips():
        say('     Advisor skill for upload: %s' % archive.relative_to(ROOT))
    say('5/5  Looking for your game and saves ...')
    # The folders in use: those stored earlier in the assistant's entry, then those given now. They go
    # into the check below, into the assistant's entry and into the commands printed for the player.
    folders = {**remembered_environment(options.config), **env}
    status = diagnose(python, folders)
    # The check also sees the folder variables of the terminal the installer runs in, as a command typed
    # there does. An assistant app may not see them: they are named to the player and never stored unasked.
    in_terminal = {name: setting(name, folders, os.environ) for name in FOLDER_OPTIONS}
    game_found = True
    if status is None:
        say('     Could not be checked now. This command shows it later:')
        print_commands(lambda shell: cli_command('doctor', in_terminal, shell=shell, saves=True), '       ')
    else:
        _, game_found = report_folders(status)
        for line in terminal_note([name for name in FOLDER_OPTIONS if in_terminal[name] and not setting(name, folders)]):
            say('     ' + line)
        if not game_found and interactive and not options.game_dir:
            folder = ask_for_game_folder()
            if folder:
                folders['HOI4_GAME_DIR'] = str(folder)
                game_found = True
                say('     Game files:  found      %s' % folder)
    if options.connect and options.connect != 'none':
        say('')
        say('Connecting %s' % options.connect)
        connect(options.connect, python, options.yes, options.config, folders)
    elif not options.connect and interactive:
        ask_and_connect(python, options.yes, folders)
    elif not options.connect:
        say('')
        say('To connect an assistant, run the installer again with --connect %s' % ' | '.join(CLIENTS))
    windows = os.name == 'nt'
    say('')
    say('Installed. Keep this folder where it is: your assistant starts Co-Pilot from here.')
    if not game_found:
        say('The game files were not found. Run the installer again with --game-dir "<game folder>".')
        say(GAME_FOLDER_HELP)
    say('Next steps (details in docs/%s):' % ('WINDOWS.md' if windows else 'MACOS.md' if sys.platform == 'darwin' else 'INSTALL.md'))
    say('  1. Let the game write saves Co-Pilot can read (once, with the game closed):')
    # Whenever a setting chose the user folder, the command names the folder that was checked: it then
    # changes the settings.txt named below it in any terminal. With no such setting it is the default folder.
    chosen = in_terminal['HOI4_DATA_DIR']
    user_folder = setting('data_dir', status or {}) or chosen
    folders_for_settings = {'HOI4_DATA_DIR': user_folder} if chosen else None
    print_commands(lambda shell: cli_command('configure-text-saves --apply', folders_for_settings, shell=shell), '       ')
    if user_folder:
        say('     It changes one line in this file and keeps a copy of the old file next to it:')
        say('       %s' % (Path(user_folder) / 'settings.txt'))
    say('  2. Save your campaign in the game (not Ironman), then ask your assistant:')
    say('       "Brief me on my latest Hearts of Iron IV save."')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Stop as stop:
        sys.exit('\nThe installer stopped.\n%s' % stop)
    except KeyboardInterrupt:
        sys.exit('\nCancelled. Run the installer again to finish; nothing is left half-done that it cannot repair.')
