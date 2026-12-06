from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from datetime import datetime,timezone
import uuid

from .errors import CopilotError
from dataclasses import replace
from .saves import Config
from .service import Service


SETTINGS_HELP='Close the game, open settings.txt in a text editor and leave exactly one line save_as_binary=no; nothing was changed.'


def _save_as_binary_values(text):
    """(start, end) of the value of every save_as_binary assignment, wherever it stands on a line.

    Comments (# to the end of the line) and the inside of quoted text are not searched.
    """
    masked=[];quoted=comment=False
    for ch in text:
        if ch in '\r\n':quoted=comment=False
        elif comment:ch=' '
        elif ch=='"':quoted=not quoted
        elif quoted:ch='\x00'
        elif ch=='#':comment=True;ch=' '
        masked.append(ch)
    pattern=re.compile(r'(?<![\w.\-])save_as_binary\s*=\s*("[^"\r\n]*"?|[^\s"#{}=]*)',re.IGNORECASE)
    return [m.span(1) for m in pattern.finditer(''.join(masked))]


def text_save_settings(path:Path,apply=False):
    if not path.is_file():raise CopilotError('SETTINGS_NOT_FOUND',f'No settings file at {path}.','Start the game once so it writes settings.txt, or pass --data-dir with the HOI4 user-data folder.')
    real=path.resolve()   # a symlinked settings.txt: read, back up and replace the file it points to, never the link
    raw=real.read_bytes()
    text=raw.decode('utf-8-sig')
    found=_save_as_binary_values(text)
    if len(found)>1:raise CopilotError('AMBIGUOUS_SETTINGS','Multiple save_as_binary assignments; inspect settings manually.',SETTINGS_HELP)
    newline='\r\n' if '\r\n' in text else '\n'
    if found:
        start,end=found[0];token=text[start:end];value=token.strip('"').lower()
        if value not in ('yes','no'):raise CopilotError('AMBIGUOUS_SETTINGS',f'save_as_binary is set to {token or "nothing"}, which is neither yes nor no.',SETTINGS_HELP)
        # Only the value is replaced; quotes, spacing, comments and every other character stay as they are.
        desired=text if value=='no' else text[:start]+token.replace(token.strip('"'),'no')+text[end:]
    else:
        desired=text+('' if not text or text.endswith(('\n','\r')) else newline)+'save_as_binary=no'+newline
    if raw.startswith(b'\xef\xbb\xbf'):desired='\ufeff'+desired
    encoded=desired.encode('utf-8')
    result=dict(changed=False,apply=apply,path=str(path),would_change=encoded!=raw,setting='save_as_binary=no',note='Close HOI4 before applying; restart it afterward and create a new non-Ironman save. Existing binary saves are not converted.')
    if path.is_symlink():result['real_path']=str(real)
    if apply and encoded!=raw:
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6]
        backup=real.with_name(real.name+'.copilot-backup-'+stamp)
        with backup.open('xb') as handle:handle.write(raw)
        backup.chmod(0o600)
        temp=None
        try:
            with tempfile.NamedTemporaryFile(dir=real.parent,prefix='.copilot-settings-',delete=False) as handle:
                temp=Path(handle.name);handle.write(encoded);handle.flush();os.fsync(handle.fileno())
            temp.chmod(stat.S_IMODE(real.stat().st_mode));os.replace(temp,real)
        finally:
            if temp and temp.exists():temp.unlink()
        result.update(changed=True,backup=str(backup))
    return result


def main():
    p=argparse.ArgumentParser(description='Read-only Hearts of Iron IV campaign intelligence MCP server.')
    p.add_argument('--data-dir',type=Path,help='HOI4 user-data folder (not the game app)')
    p.add_argument('--save-dir',type=Path,action='append',help='Explicit save directory; repeat for local/cloud roots')
    sub=p.add_subparsers(dest='command')
    sub.add_parser('serve',help='Run the stdio MCP service')
    sub.add_parser('doctor',help='Read-only runtime/path diagnosis')
    call=sub.add_parser('call',help='Call a tool and print JSON');call.add_argument('tool');call.add_argument('--args',default='{}')
    settings=sub.add_parser('configure-text-saves',help='Preview a settings edit; --apply explicitly writes with a backup')
    settings.add_argument('--apply',action='store_true')
    a=p.parse_args()
    default=Config.from_env();data=a.data_dir.expanduser().resolve() if a.data_dir else default.data_dir
    dirs=tuple(x.expanduser().resolve() for x in a.save_dir) if a.save_dir else ((data/'save games',) if a.data_dir else default.save_dirs)
    # Keep env-derived settings (bug inbox, game dir); only override paths given on the CLI.
    service=Service(replace(default,data_dir=data,save_dirs=dirs))
    try:
        if a.command in (None,'serve'):
            from .server import create_server
            create_server(service).run(transport='stdio');return
        if a.command=='doctor':result=service.invoke('hoi4_get_server_status')
        elif a.command=='call':result=service.invoke(a.tool,json.loads(a.args))
        elif a.command=='configure-text-saves':result=dict(success=True,data=text_save_settings(data/'settings.txt',a.apply))
        print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
        if not result.get('success'):raise SystemExit(1)
    except (CopilotError,ValueError,OSError,TypeError,AttributeError,ArithmeticError,LookupError) as ex:   # a structured error, never a traceback
        result=ex.as_dict() if isinstance(ex,CopilotError) else CopilotError('CLI_ERROR',str(ex),'Check the command and its arguments (--help lists them); the doctor command shows the paths in use.').as_dict()
        print(json.dumps(result,ensure_ascii=False,indent=2));raise SystemExit(1)


if __name__=='__main__':main()
