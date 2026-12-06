#!/usr/bin/env python3
# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Install from the player ZIP the way a player does, and check the result.

    python scripts/check_player_zip.py           build the ZIP from the current commit and test it
    python scripts/check_player_zip.py --keep    the same, and leave the test folder for a look

What it does, on the system it runs on:

1. builds dist/HOI4-Copilot-<version>.zip with scripts/release.py and compares it with its
   checksum file and with the list of committed files;
2. unpacks it into a new folder with spaces in its name;
3. installs from that folder with the starter a player double-clicks (install-windows.bat or
   install-macos.command; on Linux the installer itself), connecting no assistant;
4. damages the new environment, puts a file of its own into it and installs again: the
   installer has to keep that folder under another name, with the file, and build a new one;
5. runs the printed settings example for a folder named My $Campaigns. Each native shell
   must change only the literal folder and save a backup of the original file.

It needs git, a committed working folder, an internet connection for the Python packages and
a few minutes. It writes only to dist/ and to its own test folder, and reads no assistant's
settings. CI runs it on Windows, macOS and Linux (.github/workflows/ci.yml).

The installer's output is shown while it runs. A step that hangs is ended after 20 minutes,
together with everything it started. Prints one JSON line and exits 0 on success; on failure
it says what went wrong and keeps the test folder.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == 'nt'
MACOS = sys.platform == 'darwin'
SLOW = 1200   # seconds; a step that takes longer is ended and reported, well before CI gives up on the job
# Folder settings of the person running the check must not reach the installation under test.
OWN_SETTINGS = ('HOI4_DATA_DIR', 'HOI4_SAVE_DIRS', 'HOI4_GAME_DIR', 'HOI4_TOOLS', 'PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV')
MARKER = 'my own file.txt'


class Failed(Exception):
    pass


def check(condition, message):
    """An explicit check: unlike assert it also runs under python -O."""
    if not condition:
        raise Failed(message)


def say(text=''):
    print(text, flush=True)


def end_tree(process):
    """End a command together with everything it started; otherwise a program it left behind keeps its output open."""
    try:
        if WINDOWS:
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(process.pid)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(process.pid, signal.SIGKILL)   # the command was started as the leader of its own group
    except OSError:
        pass
    try:
        process.kill()
    except OSError:
        pass


def run(command, folder, shell=False, show=False, extra_env=None):
    """Run a command in a folder and return (exit status, everything it printed).

    `show` also prints each line as it arrives. A command that is still running after SLOW
    seconds is ended, with everything it started, and reported with what it printed until then.
    """
    environment = {name: value for name, value in os.environ.items() if name not in OWN_SETTINGS}
    if extra_env:
        environment.update(extra_env)
    environment['HOI4_COPILOT_NO_PAUSE'] = '1'   # the Windows starter does not wait for a key
    process = subprocess.Popen(command if shell else [str(part) for part in command], cwd=str(folder), shell=shell, env=environment,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               encoding='utf-8', errors='replace', start_new_session=not WINDOWS)
    late = threading.Event()

    def too_slow():
        late.set()
        end_tree(process)

    limit = threading.Timer(SLOW, too_slow)
    limit.start()
    lines = []
    try:
        for line in process.stdout:
            lines.append(line)
            if show:
                sys.stdout.write(line)
                sys.stdout.flush()
        status = process.wait()
    finally:
        limit.cancel()
        if process.poll() is None:   # interrupted from the keyboard: nothing is left running
            end_tree(process)
        process.stdout.close()
    output = ''.join(lines)
    if late.is_set():
        text = command if shell else ' '.join(str(part) for part in command)
        raise Failed('A step did not finish within %d seconds and was ended:\n  %s%s'
                     % (SLOW, text, '' if show or not output else '\nWhat it printed until then:\n' + output))
    return status, output


# --- 1. the ZIP ----------------------------------------------------------------------------

def build():
    """Build the ZIP with the release script; returns (path, version)."""
    status, output = run([sys.executable, ROOT / 'scripts' / 'release.py'], ROOT)
    check(status == 0, 'scripts/release.py did not build the ZIP:\n' + output)
    summary = json.loads(output.strip().splitlines()[-1])
    return ROOT / summary['zip'], summary['version']


def archive_problems(archive, version, tracked):
    """What is wrong with the ZIP as a player download; an empty list when nothing is."""
    problems = []
    recorded = archive.with_name(archive.name + '.sha256').read_text(encoding='utf-8')
    if recorded != '%s  %s\n' % (hashlib.sha256(archive.read_bytes()).hexdigest(), archive.name):
        problems.append('%s.sha256 does not hold the checksum of the ZIP.' % archive.name)
    top = 'hoi4-copilot-%s/' % version
    with zipfile.ZipFile(archive) as bundle:
        names = [name for name in bundle.namelist() if not name.endswith('/')]
        outside = sorted(name for name in names if not name.startswith(top))
        if outside:
            problems.append('Not inside the folder %s: %s' % (top, ', '.join(outside)))
        packed = {name[len(top):] for name in names if name.startswith(top)}
        if packed != set(tracked):
            problems.append('The ZIP does not hold exactly the committed files (missing: %s; extra: %s).'
                            % (', '.join(sorted(set(tracked) - packed)) or 'none', ', '.join(sorted(packed - set(tracked))) or 'none'))
        if top + 'install-macos.command' in names:
            starter = bundle.getinfo(top + 'install-macos.command')
            if b'\r' in bundle.read(starter):
                problems.append('install-macos.command has Windows line endings in the ZIP; macOS cannot run it.')
            if starter.create_system != 3 or not (starter.external_attr >> 16) & 0o111:
                problems.append('install-macos.command is not marked executable in the ZIP; a double-click would not run it.')
        if top + 'install-windows.bat' in names and b'\n' in bundle.read(top + 'install-windows.bat').replace(b'\r\n', b''):
            problems.append('install-windows.bat does not have Windows line endings in the ZIP.')
    return problems


def tracked_files():
    status, output = run(['git', 'ls-files', '-z'], ROOT)
    check(status == 0, 'git ls-files failed:\n' + output)
    return [name for name in output.split('\0') if name]


# --- 2. unpacking --------------------------------------------------------------------------

def unpack(archive, target):
    """Unpack as the player's system does: file contents untouched, and on macOS and Linux the
    permission that makes the starter runnable is restored."""
    if MACOS:
        status, output = run(['ditto', '-x', '-k', archive, target], ROOT)    # what a double-click in Finder uses
        check(status == 0, 'ditto could not unpack the ZIP:\n' + output)
    elif not WINDOWS and shutil.which('unzip'):
        status, output = run(['unzip', '-q', archive, '-d', target], ROOT)
        check(status == 0, 'unzip could not unpack the ZIP:\n' + output)
    else:
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(target)
            for info in bundle.infolist():
                mode = (info.external_attr >> 16) & 0o777
                if not WINDOWS and mode and not info.is_dir():
                    os.chmod(Path(target) / info.filename, mode)
    folders = [path for path in Path(target).iterdir() if path.is_dir()]
    check(len(folders) == 1, 'The ZIP should unpack to one folder; found: %s' % ', '.join(path.name for path in folders))
    return folders[0]


# --- 3. installing as a player -------------------------------------------------------------

def starter():
    """The command a player starts the installer with on this system."""
    if WINDOWS:
        return ['cmd', '/d', '/c', 'install-windows.bat']
    if MACOS:
        return ['./install-macos.command']
    return ['python3', 'scripts/install.py']


def environment_python(folder):
    return folder / '.venv' / ('Scripts/python.exe' if WINDOWS else 'bin/python')


def install(folder, *options):
    """Run the starter in the unpacked folder; returns what it printed."""
    command = starter() + list(options)
    say('> ' + ' '.join(str(part) for part in command))
    status, output = run(command, folder, show=True)
    check(status == 0, 'The installer ended with status %s.' % status)
    check('Passed: the sample campaign was read as SPR on 1940.8.1.1' in output, 'The installer did not report a passed self-test.')
    status, version = run([environment_python(folder), '-I', '-c', 'import sys, pip, hoi4_copilot; print(sys.version.split()[0])'], folder)
    check(status == 0, 'The installed environment cannot import Co-Pilot:\n' + version)
    return output, version.strip()


# --- 4. an environment that cannot be used ---------------------------------------------------

def damage_environment(folder):
    """Make .venv unusable the way an interrupted installation does (no pip) and put a file into it that no installer made."""
    environment = folder / '.venv'
    packages = [path for path in list(environment.glob('lib/python*/site-packages')) + [environment / 'Lib' / 'site-packages'] if path.is_dir()]
    check(len(packages) == 1 and (packages[0] / 'pip').is_dir(), 'pip was not found in the new environment.')
    shutil.rmtree(packages[0] / 'pip')
    (environment / MARKER).write_text('not a file of the installer\n', encoding='utf-8')


def kept_environment(folder):
    """The folder the installer renamed .venv to, checked: exactly one, with the added file still in it."""
    kept = sorted(folder.glob('.venv-old-*'))
    check(len(kept) == 1, 'Expected one kept environment (.venv-old-...), found: %s' % (', '.join(path.name for path in kept) or 'none'))
    check((kept[0] / MARKER).is_file() and (kept[0] / MARKER).read_text(encoding='utf-8') == 'not a file of the installer\n',
          'The file placed in the old environment is gone or changed: the installer must keep that folder as it was.')
    check(not (folder / '.venv' / MARKER).exists(), 'The new environment still holds the file of the old one: it was not built anew.')
    return kept[0]


# --- 5. the printed command ------------------------------------------------------------------

def printed_command(output, shell='sh'):
    """Read the exact example for a shell. Windows output labels each variant."""
    lines = [line.strip() for line in output.splitlines()]
    matches = [line for i, line in enumerate(lines) if line.endswith('configure-text-saves --apply')
               and (shell == 'sh' or (i > 0 and lines[i - 1] == shell + ':'))]
    check(len(matches) == 1, 'Expected one configure-text-saves command for %s; found %d.' % (shell, len(matches)))
    return matches[0]


def check_printed_command(folder, output, user_folder):
    """Run each printed example in its intended shell against the temporary settings file."""
    labels = ('PowerShell', 'Command Prompt') if WINDOWS else ('sh',)
    commands = {label: printed_command(output, label) for label in labels}
    for label, line in commands.items():
        path = str(user_folder)
        # Compare the characters in the displayed argument before running any example.
        if label == 'PowerShell':
            for quote in "'‘’‚‛":
                path = path.replace(quote, quote * 2)
        elif label == 'sh':
            path = path.replace("'", "'\\''")
        check('--data-dir' in line and path in line, 'The printed command does not name the user folder it was given:\n  ' + line)

    # Each PowerShell session gets the same local variable; sh reads it from its
    # environment. If the command expands $Campaigns, it reaches the decoy.
    # An omitted --data-dir can only reach a temporary default folder.
    terminals = [('sh', 'sh')]
    if WINDOWS:
        available = [binary for binary in ('powershell', 'pwsh') if shutil.which(binary)]
        check(available, 'No PowerShell executable is available to test the printed Windows command.')
        terminals = [('Command Prompt', 'cmd')] + [('PowerShell', binary) for binary in available]
    env = {'Campaigns': 'Expanded', 'HOI4_DATA_DIR': str(user_folder.parent / 'unused default folder')}
    old = b'language="l_english"\r\nsave_as_binary=yes\r\n'
    new = old.replace(b'=yes', b'=no')
    decoy = user_folder.with_name('My Expanded')
    decoy.mkdir()
    decoy_settings = decoy / 'settings.txt'
    decoy_settings.write_bytes(old)
    settings = user_folder / 'settings.txt'
    for label, terminal in terminals:
        line = commands[label]
        settings.write_bytes(old)
        before = set(user_folder.iterdir())
        if label == 'PowerShell':
            # Pass the printed line verbatim as the body of the command. The first
            # line supplies the local variable, as in an existing player session.
            script = '$Campaigns = $env:Campaigns\n' + line + '\nexit $LASTEXITCODE'
            command = [terminal, '-NoProfile', '-NonInteractive', '-Command', script]
        elif label == 'Command Prompt':
            command = line
        else:
            command = [terminal, '-c', line]
        status, answer = run(command, folder, shell=label == 'Command Prompt', extra_env=env)
        check(set(decoy.iterdir()) == {decoy_settings} and decoy_settings.read_bytes() == old,
              'In %s the printed command changed the expanded folder %s.' % (terminal, decoy))
        check(status == 0, 'In %s the printed command ended with status %s:\n  %s\n%s' % (terminal, status, line, answer))
        check(settings.read_bytes() == new, 'In %s the printed command did not change %s:\n  %s\n%s'
              % (terminal, settings, line, answer))
        backups = set(user_folder.iterdir()) - before
        check(len(backups) == 1 and next(iter(backups)).read_bytes() == old,
              'In %s the printed command left no exact backup of the old settings file.' % terminal)
        say('  %s: %s' % (terminal, line))


# --- main ------------------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--keep', action='store_true', help='leave the test folder in place when the check has passed')
    options = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):   # a folder name the log cannot show must not stop the check
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='backslashreplace')

    say('1/5  Building the player ZIP ...')
    archive, version = build()
    tracked = tracked_files()
    problems = archive_problems(archive, version, tracked)
    check(not problems, 'The ZIP is not what a player should get:\n  - ' + '\n  - '.join(problems))
    say('     %s: %d files, checksum file correct.' % (archive.relative_to(ROOT).as_posix(), len(tracked)))

    # RUNNER_TEMP is the short temporary folder of a GitHub runner; Windows paths have a length limit.
    work = Path(tempfile.mkdtemp(prefix='HOI4 Co-Pilot player test ', dir=os.environ.get('RUNNER_TEMP') or None)).resolve()
    try:
        say('2/5  Unpacking into "%s" ...' % work)
        folder = unpack(archive, work / 'download')
        user_folder = work / 'user folder' / 'My $Campaigns'
        (user_folder / 'save games').mkdir(parents=True)
        no_settings = work / 'no assistant settings.json'    # does not exist: nothing is read from a real assistant

        say('3/5  Installing with the starter of this system ...')
        _, python = install(folder, '--connect', 'none', '--config', no_settings)
        check((folder / 'skill-zips' / 'hoi4-play-advisor.zip').is_file(), 'The advisor skill ZIP was not built.')
        check(not list(folder.glob('.venv-old-*')), 'A first installation must not set an environment aside.')

        say('4/5  Installing again over an environment that cannot be used ...')
        damage_environment(folder)
        output, python = install(folder, '--connect', 'none', '--config', no_settings, '--data-dir', user_folder)
        kept = kept_environment(folder)
        say('     Kept as %s, with the file that was in it.' % kept.name)

        say('5/5  Running the printed settings command in each available native shell ...')
        check_printed_command(folder, output, user_folder)
    except BaseException:
        say('The test folder is kept for a look: %s' % work)
        raise
    if not options.keep:
        shutil.rmtree(work, ignore_errors=True)
    say(json.dumps({'success': True, 'version': version, 'zip': archive.relative_to(ROOT).as_posix(), 'files': len(tracked),
                    'system': sys.platform, 'starter': starter()[-1], 'python_in_environment': python}))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Failed as failed:
        sys.exit('\nThe player ZIP check failed.\n%s' % failed)
