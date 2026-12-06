#!/usr/bin/env python3
# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Check that the repository is ready to release, and build the player ZIP.

    python scripts/release.py --check    the checks only (CI runs them on every push)
    python scripts/release.py            the checks, then dist/HOI4-Copilot-<version>.zip and its .sha256

The ZIP is `git archive` of the current commit: exactly the tracked files, so nothing that
merely lies in the working folder (a save, a settings backup, a virtual environment) can
end up in it. GitHub's own "Source code (zip)" of a tag has the same content, which makes
attaching this ZIP to a release optional.

The release steps are in CONTRIBUTING.md.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
if not any((Path(entry) / 'hoi4_copilot').is_dir() for entry in sys.path if entry):
    sys.path.insert(0, str(ROOT / 'src'))   # a bare checkout

# Folder names that may follow /Users/ or C:\Users\ in examples. Anything else is treated as a real person's home folder.
PLACEHOLDER_USERS = {'you', 'me', 'name', 'yourname', 'username', 'user', 'player', 'runner', 'shared', 'public'}
HOME_PATH = re.compile(r'(?:/Users/|/home/|[A-Za-z]:\\{1,2}Users\\{1,2})([A-Za-z0-9._-]+)')
EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
ALLOWED_EMAIL_DOMAINS = ('example.com', 'example.org', 'users.noreply.github.com', 'github.com')
TEXT_SUFFIXES = {'.py', '.md', '.toml', '.json', '.yml', '.yaml', '.txt', '.command', '.bat', '.cfg', '.lock', ''}


def git(*arguments):
    result = subprocess.run(['git', *arguments], cwd=ROOT, capture_output=True, text=True, encoding='utf-8')
    return result.stdout if result.returncode == 0 else None


def tracked_files():
    """Tracked paths, or every file outside ignored folders when this is not a git checkout."""
    listed = git('ls-files', '-z')
    if listed is not None:
        return [ROOT / name for name in listed.split('\0') if name]
    skipped = {'.venv', 'venv', '.git', '__pycache__', 'dist', 'build', 'skill-zips', '.pytest_cache'}
    return [path for path in ROOT.rglob('*') if path.is_file()
            and not any(part in skipped or part.startswith('.venv-old-') for part in path.relative_to(ROOT).parts)]


def version_problems(version):
    problems = []
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        problems.append('src/hoi4_copilot/__init__.py: __version__ "%s" is not of the form 1.2.3.' % version)
    changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
    if not re.search(r'^## \[%s\]' % re.escape(version), changelog, re.MULTILINE):
        problems.append('CHANGELOG.md has no section "## [%s]".' % version)
    return problems


def generated_problems(version):
    """docs/tool-catalog.json and the README tool table must be what generate_catalog.py writes."""
    try:
        import generate_catalog
    except ImportError as error:
        return ['The generated files could not be checked (%s). Install the project first: python scripts/install.py' % error]
    problems = []
    fresh = json.dumps(asyncio.run(generate_catalog.catalog()), indent=2, ensure_ascii=False) + '\n'
    if (ROOT / 'docs' / 'tool-catalog.json').read_text(encoding='utf-8') != fresh:
        problems.append('docs/tool-catalog.json is out of date: run python scripts/generate_catalog.py')
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    if generate_catalog.BEGIN + '\n' + generate_catalog.readme_table() + '\n' + generate_catalog.END not in readme:
        problems.append('The tool table in README.md is out of date: run python scripts/generate_catalog.py')
    if json.loads(fresh)['version'] != version:
        problems.append('The tool catalog reports another version than __version__.')
    return problems


def release_tuple(text):
    return tuple(int(part) for part in text.split('.'))


def dependency_problems():
    """The installer's Python floor and the locked SDK must agree with pyproject.toml."""
    import install
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    problems = []
    floor = re.fullmatch(r'>=\s*(\d+)\.(\d+)(?:\.\d+)?', project['requires-python'].strip())
    if not floor or (int(floor[1]), int(floor[2])) != tuple(install.MINIMUM):
        problems.append('pyproject.toml requires-python (%s) and MINIMUM in scripts/install.py %s differ.' % (project['requires-python'], install.MINIMUM))
    requirement = next((entry for entry in project['dependencies'] if re.match(r'mcp\b', entry)), '')
    bounds = re.fullmatch(r'mcp\s*>=\s*([\d.]+)\s*,\s*<\s*([\d.]+)', requirement)
    locked = re.search(r'^mcp==([\d.]+)', (ROOT / 'requirements.lock').read_text(encoding='utf-8'), re.MULTILINE)
    if not bounds:
        problems.append('pyproject.toml: the mcp dependency is expected in the form "mcp>=LOW,<HIGH" (found %r).' % requirement)
    elif not locked:
        problems.append('requirements.lock pins no mcp version.')
    elif not release_tuple(bounds[1]) <= release_tuple(locked[1]) < release_tuple(bounds[2]):
        problems.append('requirements.lock pins mcp %s, outside the range %s in pyproject.toml. Refresh it (CONTRIBUTING.md, "Updating the dependencies").' % (locked[1], requirement))
    return problems


def content_problems(files):
    """Nothing private and nothing that breaks on the other operating system."""
    problems = []
    for path in files:
        name = path.relative_to(ROOT).as_posix()
        if path.suffix == '.hoi4' and not name.startswith('tests/fixtures/'):
            problems.append('%s: a save outside tests/fixtures. Only small synthetic saves written for tests may be committed.' % name)
        if path.suffix not in TEXT_SUFFIXES or not path.is_file():
            continue
        data = path.read_bytes()
        if path.suffix == '.bat' and b'\n' in data.replace(b'\r\n', b''):
            problems.append('%s: a Windows batch file must use CRLF line endings.' % name)
        if path.suffix in ('.command', '.py', '.md') and b'\r\n' in data:
            problems.append('%s: CRLF line endings; this file must use LF.' % name)
        text = data.decode('utf-8', errors='replace')
        for user in sorted(set(HOME_PATH.findall(text))):
            if user.lower().strip('.') not in PLACEHOLDER_USERS:
                problems.append('%s: contains the home folder of a user named "%s". Use a placeholder such as "you".' % (name, user))
        for address in sorted(set(EMAIL.findall(text))):
            if not address.lower().endswith(ALLOWED_EMAIL_DOMAINS):
                problems.append('%s: contains the e-mail address %s.' % (name, address))
    mode = git('ls-files', '-s', '--', '*.command')
    for line in (mode or '').splitlines():
        if not line.startswith('100755'):
            problems.append('%s is not marked executable in git: git update-index --chmod=+x <file>' % line.split('\t')[-1])
    return problems


def check():
    from hoi4_copilot import __version__
    problems = version_problems(__version__) + generated_problems(__version__) + dependency_problems() + content_problems(tracked_files())
    return __version__, problems


def build(version):
    if git('rev-parse', '--is-inside-work-tree') is None:
        raise SystemExit('The ZIP is built with git from a commit; this folder is not a git checkout.')
    if git('status', '--porcelain'):
        raise SystemExit('There are uncommitted changes. Commit them first: the ZIP is built from the commit, not from the working folder.')
    target = ROOT / 'dist' / ('HOI4-Copilot-%s.zip' % version)
    target.parent.mkdir(exist_ok=True)
    result = subprocess.run(['git', 'archive', '--format=zip', '--prefix=hoi4-copilot-%s/' % version, '-o', str(target), 'HEAD'], cwd=ROOT)
    if result.returncode != 0:
        raise SystemExit('git archive failed.')
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_name(target.name + '.sha256').write_text('%s  %s\n' % (digest, target.name), encoding='utf-8', newline='\n')
    return target, digest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--check', action='store_true', help='run the checks only; build nothing')
    options = parser.parse_args(argv)
    version, problems = check()
    if problems:
        print('Not ready to release %s:' % version, file=sys.stderr)
        for problem in problems:
            print('  - ' + problem, file=sys.stderr)
        return 1
    if options.check:
        print(json.dumps({'version': version, 'ready': True}))
        return 0
    target, digest = build(version)
    print(json.dumps({'version': version, 'zip': str(target.relative_to(ROOT).as_posix()), 'bytes': target.stat().st_size, 'sha256': digest}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
