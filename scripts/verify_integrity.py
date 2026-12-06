#!/usr/bin/env python3
"""Detect accidental changes to a packaged release before serving.

Every file the manifest lists must be present with its recorded hash, and the folders whose
content is loaded or installed as part of the release must hold nothing the manifest does
not list. This is a check against accidents, not an authentication boundary.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sys
import unicodedata

# A file in one of these folders is imported by the server, run by the launcher or installer, or
# copied into a client as a skill. One that the manifest does not list is a change to the release.
CHECKED_FOLDERS=('src','scripts','skills')
# Never part of a release, and expected next to one: what the installer, the interpreter, a test
# run or Finder leaves behind. The same rule as SKIPPED_FOLDERS/leftover() in scripts/release.py.
SKIPPED_FOLDERS=frozenset({'.venv','venv','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','build','dist','.git','.idea','.vscode','node_modules','client-config'})
NOT_LISTED=' (not in the manifest)'


def leftover(rel):
    """True for a path the release builder never ships and never complains about."""
    rel=PurePosixPath(rel)
    if any(part in SKIPPED_FOLDERS or part.endswith('.egg-info') for part in rel.parts):return True
    if rel.name in ('.DS_Store','.env') or '.copilot-backup-' in rel.name:return True
    if rel.suffix in ('.pyc','.pyo'):return True
    return rel.suffix=='.hoi4' and rel.parts[:2]!=('tests','fixtures')


def unlisted(root,listed):
    """Files and links in the checked folders that the manifest does not name."""
    known={unicodedata.normalize('NFC',name) for name in listed}
    found=[]
    for top in CHECKED_FOLDERS:
        for folder,dirs,names in os.walk(root/top):   # os.walk does not descend into linked folders
            base=Path(folder)
            for name in sorted(dirs):
                rel=(base/name).relative_to(root).as_posix()
                if leftover(rel):dirs.remove(name)
                elif (base/name).is_symlink():found.append(rel)
            for name in sorted(names):
                rel=(base/name).relative_to(root).as_posix()
                if not leftover(rel) and unicodedata.normalize('NFC',rel) not in known:found.append(rel)
    return sorted(found)


def verify(root):
    root=Path(root)
    manifest=json.loads((root/'release-manifest.json').read_text(encoding='utf-8'))
    files=manifest['files']
    if not isinstance(files,dict) or not files:return ['release-manifest.json (lists no files)']
    failures=[]
    for rel,digest in files.items():
        path=(root/rel).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:failures.append(rel)
    return failures+[rel+NOT_LISTED for rel in unlisted(root,files)]


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--quiet',action='store_true');a=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    try:failures=verify(root)
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as ex:failures=[f'release-manifest.json ({type(ex).__name__}: {ex})']
    if failures:
        print(json.dumps({'success':False,'error':'RELEASE_CHANGED','files':failures,'help':'Restore the original ZIP or use the explicit maintenance/release process. A file marked "not in the manifest" was added after the release was built: move it out of the release folder. Do not silently bypass this check.'}),file=sys.stderr);raise SystemExit(1)
    if not a.quiet:print('Release integrity verified.')
