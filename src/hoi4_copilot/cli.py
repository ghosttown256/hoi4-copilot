# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from datetime import datetime,timezone
import uuid

from .errors import CopilotError
from .saves import Config
from .service import Service
from .settings import binary_setting_span


def _locked(path:Path):
    """Why the system would refuse to replace the file, or None. Asked before anything is written."""
    info=path.stat()
    if os.name=='nt' and not info.st_mode & stat.S_IWRITE:return 'it is marked read-only (Properties > Read-only)'
    if getattr(info,'st_flags',0) & (getattr(stat,'UF_IMMUTABLE',0)|getattr(stat,'SF_IMMUTABLE',0)):return 'it is locked (Finder > Get Info > Locked)'
    return None


def _remove(path:Path):
    """Delete a file this command created. Windows does not delete a read-only file, so it is made writable first."""
    try:
        path.chmod(stat.S_IREAD|stat.S_IWRITE);path.unlink()
    except OSError:pass


def text_save_settings(path:Path,apply=False):
    if not path.is_file():raise CopilotError('SETTINGS_NOT_FOUND',f'No settings file at {path}.','Start the game once so it writes settings.txt, or pass --data-dir with the HOI4 user-data folder.')
    real=path.resolve()   # a symlinked settings.txt: read, back up and replace the file it points to, never the link
    raw=real.read_bytes()
    text=raw.decode('utf-8-sig')
    span = binary_setting_span(text)
    newline='\r\n' if '\r\n' in text else '\n'
    if span is not None:
        start, end = span
        desired = text if text[start:end].lower() == 'no' else text[:start] + 'no' + text[end:]
    else:
        desired=text+('' if not text or text.endswith(('\n','\r')) else newline)+'save_as_binary=no'+newline
    if raw.startswith(b'\xef\xbb\xbf'):desired='\ufeff'+desired
    encoded=desired.encode('utf-8')
    result=dict(changed=False,apply=apply,path=str(path),would_change=encoded!=raw,setting='save_as_binary=no',note='Close HOI4 before applying; restart it afterward and create a new non-Ironman save. Existing binary saves are not converted.')
    if path.is_symlink():result['real_path']=str(real)
    if apply and encoded!=raw:
        unlock='Close HOI4, make sure settings.txt is not locked or read-only and that its folder can be written to, then run the command again.'
        locked=_locked(real)
        if locked:raise CopilotError('SETTINGS_NOT_WRITABLE',f'{real} cannot be replaced: {locked}. Nothing was changed.',unlock)
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6]
        backup=real.with_name(real.name+'.copilot-backup-'+stamp)
        created=[];replaced=False
        try:
            with backup.open('xb') as handle:
                created.append(backup);handle.write(raw)
            backup.chmod(0o600)
            with tempfile.NamedTemporaryFile(dir=real.parent,prefix='.copilot-settings-',delete=False) as handle:
                created.append(Path(handle.name));handle.write(encoded);handle.flush();os.fsync(handle.fileno())
            created[-1].chmod(stat.S_IMODE(real.stat().st_mode));os.replace(created[-1],real)
            replaced=True
        except OSError as ex:
            raise CopilotError('SETTINGS_NOT_WRITABLE',f'{real} could not be replaced ({ex.strerror or type(ex).__name__}). Nothing was changed and no backup was kept.',unlock) from ex
        finally:
            # A refused replace leaves the folder as it was: no backup of an unchanged file, no temporary file.
            if not replaced:
                for leftover in created:_remove(leftover)
        result.update(changed=True,backup=str(backup))
    return result


def _print_json(result, stream):
    rendered = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if stream.encoding:
        try:
            rendered.encode(stream.encoding)
        except UnicodeEncodeError:
            # Redirected output on Windows can use a legacy code page. JSON escapes
            # preserve the original characters even when the stream cannot print them.
            rendered = json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False)
    print(rendered, file=stream)


def _folder_option(text):
    """An empty option value means "not given", as for the environment variables: it must never select the working directory."""
    return Path(text) if text.strip() else None


def main():
    p=argparse.ArgumentParser(description='Read-only Hearts of Iron IV campaign intelligence MCP server.')
    p.add_argument('--data-dir',type=_folder_option,help='HOI4 user-data folder (not the game app)')
    p.add_argument('--save-dir',type=_folder_option,action='append',help='Explicit save directory; repeat for local/cloud roots')
    sub=p.add_subparsers(dest='command')
    sub.add_parser('serve',help='Run the stdio MCP service')
    sub.add_parser('doctor',help='Read-only runtime/path diagnosis')
    call=sub.add_parser('call',help='Call a tool and print JSON');call.add_argument('tool');call.add_argument('--args',default='{}')
    settings=sub.add_parser('configure-text-saves',help='Preview a settings edit; --apply explicitly writes with a backup')
    settings.add_argument('--apply',action='store_true')
    a=p.parse_args()
    try:
        # Inside the try: a folder that cannot be used (an unknown "~user", no home folder) is a structured error too.
        config=Config.from_env(a.data_dir,a.save_dir)
        service=Service(config)
        if a.command in (None,'serve'):
            from .server import create_server
            create_server(service).run(transport='stdio');return
        # A person at their own terminal reads whole paths; a model is shown the home folder as ~.
        if a.command=='doctor':result=service.invoke('hoi4_get_server_status',{'debug':True})
        elif a.command=='call':result=service.invoke(a.tool,json.loads(a.args))
        elif a.command=='configure-text-saves':result=dict(success=True,data=text_save_settings(config.data_dir/'settings.txt',a.apply))
        _print_json(result, sys.stdout)
        if not result.get('success'):raise SystemExit(1)
    except (CopilotError,ValueError,OSError,TypeError,AttributeError,ArithmeticError,LookupError,RuntimeError) as ex:   # a structured error, never a traceback
        result=ex.as_dict() if isinstance(ex,CopilotError) else CopilotError('CLI_ERROR',str(ex),'Check the command and its arguments (--help lists them); the doctor command shows the paths in use.').as_dict()
        stream = sys.stderr if a.command in (None, 'serve') else sys.stdout
        _print_json(result, stream)
        raise SystemExit(1)


if __name__=='__main__':main()
