#!/usr/bin/env python3
"""Build deterministic skill/delivery ZIPs and their source integrity inventory.

Only what the lists below name is shipped. Known leftovers (caches, virtual environments,
tool folders, saves outside the fixtures) are passed over; anything else stops the build
before a single file is written, so a private file is never bundled and a new file is
never dropped without the maintainer noticing.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import zipfile

import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from hoi4_copilot import __version__  # noqa: E402  (the single source of the version)

STAMP=(2026,12,5,12,0,0)   # fixed so the same tree always gives the same ZIP
TOP='hoi4-copilot-'+__version__   # folder inside the ZIP, whatever the checkout folder is called

# The release: these files at the top level, and files with these endings in these folders.
TOP_FILES=frozenset({'.gitignore','CHANGELOG.md','LICENSE','NOTICE.md','README.md','install.command','launch.command','pyproject.toml','requirements.lock'})
FOLDERS={'docs':('.md','.json'),'scripts':('.py',),'skill-zips':('.zip',),'skills':('.md',),'src':('.py',)}
# Sanitized, synthetic saves only. A real save must never be listed here.
FIXTURE_SAVES=frozenset({'tests/fixtures/campaign.hoi4'})
# Never shipped and no reason to stop: caches, virtual environments, tool folders, installer output.
# scripts/verify_integrity.py carries the same rule (SKIPPED_FOLDERS/leftover).
SKIPPED_FOLDERS=frozenset({'.venv','venv','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','build','dist','.git','.idea','.vscode','node_modules','client-config'})


def leftover(rel):
    """True for a path that is never shipped and never an error."""
    rel=Path(rel)
    if any(part in SKIPPED_FOLDERS or part.endswith('.egg-info') for part in rel.parts):return True
    if rel.name in ('.DS_Store','.env') or '.copilot-backup-' in rel.name:return True
    if rel.suffix in ('.pyc','.pyo'):return True
    if rel.suffix=='.hoi4' and rel.parts[:2]!=('tests','fixtures'):return True
    # Hidden entries at the top level are tool state (.claude, .coverage, ...); the manifest is written by this script.
    return len(rel.parts)==1 and (rel.name=='release-manifest.json' or (rel.name.startswith('.') and rel.name not in TOP_FILES))


def shipped(rel):
    rel=Path(rel)
    if len(rel.parts)==1:return rel.name in TOP_FILES
    return rel.as_posix() in FIXTURE_SAVES or rel.suffix in FOLDERS.get(rel.parts[0],())


def scan():
    """(files to ship, entries that are neither shipped nor known leftovers), both sorted."""
    ship,unexpected=[],[]
    for folder,dirs,names in os.walk(ROOT):   # os.walk does not descend into linked folders
        base=Path(folder)
        for name in sorted(dirs):
            rel=(base/name).relative_to(ROOT)
            if leftover(rel):dirs.remove(name)
            elif (base/name).is_symlink():unexpected.append(f'{rel.as_posix()} (symbolic link; links are never followed)')
        for name in names:
            path=base/name;rel=path.relative_to(ROOT)
            if leftover(rel):continue
            if path.is_symlink():unexpected.append(f'{rel.as_posix()} (symbolic link; links are never followed)')
            elif path.is_file() and shipped(rel):ship.append(path)
            elif rel.suffix=='.hoi4':unexpected.append(f'{rel.as_posix()} (a save that is not a registered fixture)')
            else:unexpected.append(rel.as_posix())
    return sorted(ship),sorted(unexpected)


def add(archive,path,arcname):
    info=zipfile.ZipInfo(str(arcname),STAMP)
    mode=0o755 if path.suffix in ('.command','.sh') else 0o444
    info.external_attr=(0o100000|mode)<<16
    info.compress_type=zipfile.ZIP_DEFLATED
    archive.writestr(info,path.read_bytes())


def stop(message,lines=()):
    print(message,file=sys.stderr)
    for line in lines:print('  '+line,file=sys.stderr)
    raise SystemExit(1)


def main():
    files,unexpected=scan()
    if unexpected:
        stop('Nothing was built. These entries are neither part of the release nor known leftovers:',unexpected+['Move them out of the tree. If one belongs in the release, add it to TOP_FILES, FOLDERS or FIXTURE_SAVES in scripts/release.py (a fixture save only after checking that it is synthetic, not a private save).'])
    zips=ROOT/'skill-zips';zips.mkdir(exist_ok=True)
    skills=sorted(s for s in (ROOT/'skills').iterdir() if s.is_dir())
    for stale in zips.glob('*.zip'):
        if stale.stem not in {s.name for s in skills}:stale.unlink()   # a removed skill must not keep shipping
    for skill in skills:
        with zipfile.ZipFile(zips/(skill.name+'.zip'),'w') as archive:
            for path in files:
                if path.is_relative_to(skill):add(archive,path,Path(skill.name)/path.relative_to(skill))
    files,unexpected=scan()   # again: the skill ZIPs were just rebuilt or removed
    if unexpected:stop('Nothing was built. The tree changed during the build:',unexpected)
    manifest={'version':__version__,'python_target':'3.15.2','files':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    (ROOT/'release-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    destination=ROOT.parent/f'HOI4-Copilot-{__version__}.zip'
    with zipfile.ZipFile(destination,'w') as archive:
        for path in files+[ROOT/'release-manifest.json']:add(archive,path,Path(TOP)/path.relative_to(ROOT))
    with zipfile.ZipFile(destination) as archive:
        expected=[f'{TOP}/{name}' for name in [*manifest['files'],'release-manifest.json']]
        if archive.testzip() is not None or archive.namelist()!=expected:
            destination.unlink()
            stop('The ZIP that was written does not hold exactly the manifest files; it was removed.')
    checksum=hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix('.zip.sha256').write_text(checksum+'  '+destination.name+'\n')
    print(json.dumps({'version':__version__,'zip':str(destination),'top_folder':TOP,'bytes':destination.stat().st_size,'files':len(files)+1,'sha256':checksum}))


if __name__=='__main__':main()
