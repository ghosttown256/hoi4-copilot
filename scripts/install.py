#!/usr/bin/env python3
"""Install into a versioned user directory; never overwrite existing installations or edit client configs."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import sysconfig


def stop(message):
    """A plain sentence and exit code 1: the person installing is not shown a Python traceback."""
    print('install: '+message,file=sys.stderr)
    raise SystemExit(1)


def step(command,failure):
    try:subprocess.run(command,check=True)
    except subprocess.CalledProcessError as ex:stop(f'{failure} (exit code {ex.returncode}; the output above has the details).')
    except OSError as ex:stop(f'{failure} ({ex}).')


def copy_release(source,staging,manifest):
    """Exactly the files the manifest lists, plus the manifest: nothing else that lies in the delivery folder."""
    for rel in [*manifest['files'],'release-manifest.json']:
        destination=staging/rel
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source/rel,destination)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--destination',type=Path,help='Optional isolated destination for testing; default is a versioned Application Support directory')
    p.add_argument('--activate',action='store_true',help='After a successful install, point the "current" link next to the releases folder at this release. Clients configured with configure_clients.py --via-current then start it in their next session; no client configuration changes.')
    a=p.parse_args()
    if not (3,15,2)<=sys.version_info[:3]<(3,16,0):p.error('Use standard Python 3.15.2 or a later 3.15 maintenance release.')
    if sysconfig_free_threaded():p.error('Use the standard Python build, not the experimental free-threaded build, for the tested dependency set.')
    source=Path(__file__).resolve().parents[1]
    # -I: the checker imports only the standard library, never a module that lies next to it or on PYTHONPATH.
    step([sys.executable,'-I',str(source/'scripts/verify_integrity.py')],'The delivery folder does not match its release manifest. Unzip the original ZIP again and run install.command from there; nothing was installed')
    packed=(source/'release-manifest.json').read_bytes()
    digest=hashlib.sha256(packed).hexdigest()[:10]
    manifest=json.loads(packed)
    version=manifest['version']   # the manifest names the release; nothing is hard-coded here
    target=(a.destination or Path.home()/'Library'/'Application Support'/'HOI4 Copilot'/'releases'/(version+'-'+digest)).expanduser().resolve()
    if target==source or target.is_relative_to(source):p.error('Destination must be outside the delivery folder to avoid recursive copying.')
    if target.exists():
        if not (target/'release-manifest.json').is_file() or (target/'release-manifest.json').read_bytes()!=packed:
            stop(f'{target} already exists but does not hold this release; it may be left over from an older or interrupted installation. Rename or remove that folder and run install.command again, or pass --destination with a new folder. Nothing was replaced.')
        step([sys.executable,'-I',str(target/'scripts/verify_integrity.py')],f'The release already installed in {target} no longer matches its manifest. Local changes are never overwritten: rename or remove that folder and run install.command again; nothing was replaced')
    else:
        # Copied next to the destination and moved into place in one step, so an interrupted
        # installation never leaves a half-filled release folder behind.
        staging=target.with_name(target.name+'.partial')
        if staging.is_symlink() or (staging.exists() and not staging.is_dir()):stop(f'{staging} is in the way and is not a folder this installer made. Remove it and run install.command again.')
        try:
            target.parent.mkdir(parents=True,exist_ok=True)
            if staging.exists():shutil.rmtree(staging)   # left by an interrupted run; only this installer writes there
            copy_release(source,staging,manifest)
        except OSError as ex:
            shutil.rmtree(staging,ignore_errors=True)
            stop(f'The release could not be copied to {target.parent} ({ex}). Nothing was installed.')
        except BaseException:
            shutil.rmtree(staging,ignore_errors=True)
            raise
        step([sys.executable,'-I',str(staging/'scripts/verify_integrity.py')],f'The copy in {staging} does not match the release manifest. Remove that folder and run install.command again; nothing was installed')
        os.replace(staging,target)
    venv=target/'.venv'
    again=f'Run install.command again to continue; the release folder {target} is kept'
    if not (venv/'bin/python').exists():step([sys.executable,'-m','venv',str(venv)],'The virtual environment could not be created. '+again)
    python=venv/'bin/python'
    step([str(python),'-m','pip','install','--disable-pip-version-check','--require-hashes','-r',str(target/'requirements.lock')],'The pinned dependencies could not be installed (this step needs the network). '+again)
    # The package is made importable by a path file instead of an editable install: that would build with
    # setuptools and wheel fetched from the index unpinned and unhashed, unlike everything in requirements.lock.
    site=Path(sysconfig.get_path('purelib','venv',{'base':str(venv),'platbase':str(venv)}))
    site.mkdir(parents=True,exist_ok=True)
    (site/'hoi4_copilot.pth').write_text(str(target/'src')+'\n',encoding='utf-8')
    step([str(python),str(target/'scripts/smoke_test.py'),'--synthetic'],'The installed server did not pass its synthetic connection test. '+again)
    output=target/'client-config';output.mkdir(exist_ok=True)
    entry={'command':str(target/'launch.command'),'args':['serve'],'env':{'PYTHONDONTWRITEBYTECODE':'1'}}
    for client in ('claude-desktop','antigravity'):
        (output/(client+'.json')).write_text(json.dumps({'mcpServers':{'hoi4-copilot':entry}},indent=2)+'\n')
    (output/'claude-code.txt').write_text('claude mcp add --transport stdio --scope user hoi4-copilot -- '+shlex_quote(str(target/'launch.command'))+' serve\n')
    current=current_link(target)
    if current is not None:
        (output/'claude-code-current.txt').write_text('claude mcp add --transport stdio --scope user hoi4-copilot -- '+shlex_quote(str(current/'launch.command'))+' serve\n')
    # Read-only release files discourage accidental edits; this is not a model identity gate.
    for rel in manifest['files']:
        path=target/rel
        path.chmod(0o555 if path.suffix in ('.sh','.command') else 0o444)
    (target/'release-manifest.json').chmod(0o444)
    activated=None
    if a.activate:
        if current is None:stop('--activate needs the default layout (a release inside a "releases" folder); the release is installed but not activated.')
        activated=activate(target,current)
    print(json.dumps({'success':True,'installed_release':str(target),'activated':activated,'python':str(python),'architecture':platform.machine(),'client_config_fragments':str(output),'next':'Use docs/INSTALL.md to merge one new entry, install the skill, and verify from each client. Existing MCPs, skills, game settings and saves were not changed.'},indent=2))


def current_link(release):
    """The "current" link next to the releases folder, or None outside the default layout."""
    release=Path(release)
    return release.parent.parent/'current' if release.parent.name=='releases' else None


def activate(release,current):
    """Point `current` at the release in one step (a new link renamed over the old one), so a client that
    starts the server at that moment gets either the old or the new release, never a missing path."""
    if current.exists() and not current.is_symlink():stop(f'{current} exists and is not a link; it is left alone. Nothing was activated.')
    previous=os.readlink(current) if current.is_symlink() else None
    temporary=current.with_name(current.name+'.new')
    if temporary.is_symlink() or temporary.exists():temporary.unlink()
    os.symlink(os.path.relpath(release,current.parent),temporary)
    os.replace(temporary,current)
    return dict(link=str(current),release=str(release),previous=previous)


def sysconfig_free_threaded():
    return bool(sysconfig.get_config_var('Py_GIL_DISABLED'))


def shlex_quote(s):
    import shlex
    return shlex.quote(s)


if __name__=='__main__':main()
