#!/usr/bin/env python3
"""Preview/install the HOI4 Co-Pilot MCP entry or skills; preserves unrelated client settings."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid


def atomic_json(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.hoi4-client-',delete=False) as handle:
            tmp=Path(handle.name);handle.write((json.dumps(data,indent=2)+'\n').encode());handle.flush();os.fsync(handle.fileno())
        tmp.chmod(0o600);os.replace(tmp,path)
    finally:
        if tmp and tmp.exists():tmp.unlink()


def read_config(path,fail):
    """The client's JSON object; a missing or empty file is an empty one. Unreadable JSON is refused with its position."""
    if not path.exists():return {}
    try:
        text=path.read_text(encoding='utf-8-sig')   # accepts a UTF-8 byte-order mark
        return json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as ex:
        fail(f'{path} is not valid JSON (line {ex.lineno}, column {ex.colno}: {ex.msg}); comments and trailing commas are not JSON. Correct the file in a text editor and run this again. Nothing was changed.')
    except (UnicodeDecodeError,OSError) as ex:
        fail(f'{path} could not be read as UTF-8 JSON ({ex}). Nothing was changed.')


def install_skills(pairs,backup_dir):
    """Replace every skill folder or none: new copies are staged next to their destinations, each
    existing folder is backed up and set aside, and everything is put back if a step fails."""
    tag='.hoi4-'+backup_dir.name
    staged,moved,placed=[],[],[]
    try:
        for src,dst in pairs:
            new=dst.with_name('.'+dst.name+tag+'-new');staged.append(new);shutil.copytree(src,new)
        for (src,dst),new in zip(pairs,staged):
            if dst.exists():
                backup_dir.mkdir(parents=True,mode=0o700,exist_ok=True);shutil.copytree(dst,backup_dir/dst.name)
                old=dst.with_name('.'+dst.name+tag+'-old');os.rename(dst,old);moved.append((old,dst))
            os.rename(new,dst);placed.append(dst)
    except OSError:
        for dst in placed:shutil.rmtree(dst,ignore_errors=True)
        for old,dst in moved:os.rename(old,dst)
        for new in staged:shutil.rmtree(new,ignore_errors=True)
        raise
    for old,_ in moved:
        if old.is_symlink():old.unlink()
        else:shutil.rmtree(old,ignore_errors=True)   # the private backup keeps the previous version


def link_skills(pairs,backup_dir):
    """Point every skill folder at its copy under the stable "current" link, or none: an existing folder
    is backed up and set aside, and everything is put back if a step fails. A release activated later
    brings its skills with it."""
    tag='.hoi4-'+backup_dir.name
    moved,placed=[],[]
    try:
        for src,dst in pairs:
            if dst.is_symlink():
                old=dst.with_name('.'+dst.name+tag+'-old');os.rename(dst,old);moved.append((old,dst))
            elif dst.exists():
                backup_dir.mkdir(parents=True,mode=0o700,exist_ok=True);shutil.copytree(dst,backup_dir/dst.name)
                old=dst.with_name('.'+dst.name+tag+'-old');os.rename(dst,old);moved.append((old,dst))
            os.symlink(src,dst);placed.append(dst)
    except OSError:
        for dst in placed:dst.unlink()
        for old,dst in moved:os.rename(old,dst)
        raise
    for old,_ in moved:
        if old.is_symlink():old.unlink()
        else:shutil.rmtree(old,ignore_errors=True)   # the private backup keeps the previous version


def ours(link,current):
    """A skill link this installer made: it points into the "current" link's skills folder."""
    return link.is_symlink() and Path(os.readlink(link)).parent==current/'skills'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--client',choices=['claude-desktop','antigravity','claude-code-skills','antigravity-skills'],required=True)
    p.add_argument('--config',type=Path,help='Explicit client JSON or skill-root directory, useful for sandbox tests')
    p.add_argument('--via-current',action='store_true',help='Write the stable "current" link instead of this release folder, so later releases need no client change (install.py --activate moves the link).')
    p.add_argument('--apply',action='store_true');p.add_argument('--replace',action='store_true',help='Explicitly replace only this package’s existing entry/skill, retaining a private backup')
    a=p.parse_args();root=Path(__file__).resolve().parents[1]
    defaults={'claude-desktop':Path.home()/'Library/Application Support/Claude/claude_desktop_config.json','antigravity':Path.home()/'.gemini/config/mcp_config.json','claude-code-skills':Path.home()/'.claude/skills','antigravity-skills':Path.home()/'.gemini/config/skills'}
    target=(a.config or defaults[a.client]).expanduser().resolve()
    backup_root=Path.home()/'.local/state/hoi4-copilot/backups'
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
    if a.client.endswith('skills'):
        sources=sorted((root/'skills').glob('*/SKILL.md'))
        destinations=[target/s.parent.name for s in sources]
        current=root.parent.parent/'current'
        conflicts=[str(x) for x in destinations if x.exists() or x.is_symlink()]
        if conflicts and not a.replace:p.error('Existing skills would be replaced; review them and rerun with --replace if intended: '+', '.join(conflicts))
        # A linked skill folder belongs to something else (a dotfiles repository, another tool): never replaced or
        # followed, unless it is this installer's own link to the "current" release.
        links=[str(x) for x in destinations if x.is_symlink() and not ours(x,current)]
        if links:p.error('These skill folders are symbolic links and are left alone: '+', '.join(links)+'. Remove the link yourself, or install into another folder with --config. Nothing was changed.')
        if a.via_current and (root.parent.name!='releases' or not (current/'skills').is_dir()):p.error(f'{current} does not exist yet. Install with install.py --activate first. Nothing was changed.')
        if a.apply:
            try:
                target.mkdir(parents=True,exist_ok=True)
                if a.via_current:link_skills([(current/'skills'/s.parent.name,d) for s,d in zip(sources,destinations)],backup_root/stamp)
                else:install_skills([(s.parent,d) for s,d in zip(sources,destinations)],backup_root/stamp)
            except OSError as ex:p.error(f'The skills could not be installed ({ex}). Every skill folder is as it was before; nothing was changed.')
        print(json.dumps(dict(apply=a.apply,skills=[str(x) for x in destinations],linked_to=str(current/'skills') if a.via_current else None,backup_root=str(backup_root)),indent=2));return
    data=read_config(target,p.error)
    if not isinstance(data,dict) or not isinstance(data.get('mcpServers',{}),dict):p.error('Client configuration is not an object with an mcpServers object.')
    if 'hoi4-copilot' in data.get('mcpServers',{}) and not a.replace:p.error('The new entry already exists. Review it; --replace updates only that entry with a backup.')
    fragment=root/'client-config'/(a.client+'.json')
    if not fragment.exists():p.error('Run install.command first and run this script from the installed release.')
    try:entry=json.loads(fragment.read_text(encoding='utf-8'))['mcpServers']['hoi4-copilot']
    except (ValueError,KeyError,TypeError,OSError):p.error(f'{fragment} is not the fragment the installer wrote. Run install.command again and run this script from the installed release. Nothing was changed.')
    if a.via_current:
        current=root.parent.parent/'current'
        if root.parent.name!='releases' or not (current/'launch.command').is_file():p.error(f'{current} does not exist yet. Install with install.py --activate first. Nothing was changed.')
        entry=dict(entry,command=str(current/'launch.command'))
    if a.apply:
        if target.exists():
            backup=backup_root/stamp/(a.client+'.json');backup.parent.mkdir(parents=True,mode=0o700,exist_ok=True);shutil.copy2(target,backup);backup.chmod(0o600)
        data.setdefault('mcpServers',{})['hoi4-copilot']=entry;atomic_json(target,data)
    print(json.dumps(dict(apply=a.apply,config=str(target),new_entry={'hoi4-copilot':entry},unrelated_entries_preserved=True,backup_root=str(backup_root)),indent=2))


if __name__=='__main__':main()

