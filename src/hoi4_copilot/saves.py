# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import io
import math
import os
from pathlib import Path
import struct
import sys
import threading
import time
import unicodedata
import zipfile

from .clausewitz import INCOMPLETE_HELP, Block, parse
from .errors import CopilotError

USER_DATA = ('Paradox Interactive', 'Hearts of Iron IV')
STEAM_GAME = ('steamapps', 'common', 'Hearts of Iron IV')
NEWEST_WORDS = {'latest', 'newest', 'current', 'last', 'most recent', 'the latest', 'the newest'}
BOM = b'\xef\xbb\xbf'
# A file time this far ahead of the clock still counts as "just saved": file systems
# store coarse times and clocks are corrected in small steps. Further ahead, the age
# of the file is not known.
CLOCK_TOLERANCE = 120
# A HOI4 save archive holds "gamestate" and little else. Both bounds are checked on the
# archive's end record, before any member is turned into a Python object.
MAX_ZIP_MEMBERS = 16
MAX_ZIP_DIRECTORY = 64 * 1024
ARCHIVE_HELP = 'Tell the player that this file is not a readable HOI4 save archive. Ask them to save again; hoi4_list_saves shows the other saves; pass one as save_name.'
STATUS_HINT = 'hoi4_get_server_status shows the folders that are searched'


def _home():
    """The home folder, or None when the system cannot name one (for example a
    container user without an account entry). Explicit HOI4_* folders still work then."""
    try:
        return Path.home()
    except (RuntimeError, KeyError, OSError):
        return None


def _windows_documents():
    """The Documents folder as Windows reports it, or None when it cannot be asked.
    Windows moves this folder when OneDrive backup is on or the player relocated it,
    so it is not always <home>\\Documents."""
    try:
        import ctypes
        import uuid
        shell32, ole32 = ctypes.WinDLL('shell32'), ctypes.WinDLL('ole32')
        shell32.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        shell32.SHGetKnownFolderPath.restype = ctypes.c_long
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        ole32.CoTaskMemFree.restype = None
        folder_id = uuid.UUID('FDD39AD0-238F-46AF-ADB4-6C85480369C7').bytes_le   # FOLDERID_Documents
        dont_verify = 0x4000   # only the path is wanted; a redirected folder on an unreachable share must not be contacted
        buffer = ctypes.c_void_p()
        try:
            if shell32.SHGetKnownFolderPath(folder_id, dont_verify, None, ctypes.byref(buffer)) == 0 and buffer.value:
                found = Path(ctypes.wstring_at(buffer.value))
                if found.is_absolute():
                    return found
        finally:
            ole32.CoTaskMemFree(buffer)
    except Exception:   # no ctypes, not Windows, or the call failed: the registry is asked next
        pass
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
            text, _ = winreg.QueryValueEx(key, 'Personal')
        found = Path(winreg.ExpandEnvironmentStrings(text))
        return found if found.is_absolute() else None
    except Exception:   # not Windows, or the value is missing: the fixed guesses remain
        return None


def _unique(paths):
    """The absolute paths, in order, each once. A path without a root would be looked
    up in the working directory, which must never supply a folder."""
    out = []
    for path in paths:
        if path is not None and path.is_absolute() and path not in out:
            out.append(path)
    return out


def data_dir_candidates(platform=None, home=None, env=None):
    """Where the game may keep its user data on this system, most likely first.
    The arguments default to the running system; tests pass another one."""
    platform = sys.platform if platform is None else platform
    home = _home() if home is None else home
    env = os.environ if env is None else env
    if platform == 'win32':
        # What Windows itself says comes first; the rest are guesses for when it cannot be asked.
        documents = [_windows_documents(), home / 'Documents' if home is not None else None]
        documents += [Path(env[name]) / 'Documents' for name in ('OneDrive', 'OneDriveConsumer', 'OneDriveCommercial') if env.get(name)]
        if home is not None:
            documents.append(home / 'OneDrive' / 'Documents')
    elif home is None:
        documents = []
    elif platform == 'darwin':
        documents = [home / 'Documents']
    else:
        # Linux: the native Steam layout, then Steam from Flatpak and from Snap, which keep
        # their own copy of ~/.local/share, then the Documents layout.
        documents = [home / '.local' / 'share',
                     home / '.var' / 'app' / 'com.valvesoftware.Steam' / '.local' / 'share',
                     home / 'snap' / 'steam' / 'common' / '.local' / 'share',
                     home / 'Documents']
    return _unique(d.joinpath(*USER_DATA) for d in documents if d is not None)


def _default_data_dir():
    """The first candidate that exists, else the most likely one; None without any candidate."""
    candidates = data_dir_candidates()
    return next((c for c in candidates if c.is_dir()), candidates[0] if candidates else None)


def game_dir_candidates(platform=None, home=None, env=None):
    """Where the game is installed by default on this system. Every candidate is an
    absolute path of this platform: a Windows drive path means "the working directory"
    on macOS and Linux, and /Applications means "the current drive" on Windows."""
    platform = sys.platform if platform is None else platform
    home = _home() if home is None else home
    env = os.environ if env is None else env
    if platform == 'win32':
        steam = [Path(env[name]) / 'Steam' for name in ('ProgramFiles(x86)', 'ProgramFiles') if env.get(name)]
        steam += [Path('C:/Program Files (x86)/Steam'), Path('C:/Program Files/Steam'), Path('D:/SteamLibrary')]
        found = [root.joinpath(*STEAM_GAME) for root in steam]
    elif platform == 'darwin':
        found = [Path('/Applications/hoi4.app/Contents/Game')]
        if home is not None:
            found.append(home.joinpath('Library', 'Application Support', 'Steam', *STEAM_GAME))
    elif home is not None:
        steam = [home / '.local' / 'share' / 'Steam', home / '.steam' / 'steam',
                 home / '.var' / 'app' / 'com.valvesoftware.Steam' / '.local' / 'share' / 'Steam',
                 home / 'snap' / 'steam' / 'common' / '.local' / 'share' / 'Steam']
        found = [root.joinpath(*STEAM_GAME) for root in steam]
    else:
        found = []
    return tuple(_unique(found))


GAME_DIR_CANDIDATES = game_dir_candidates()


def _folder(text, source):
    """The absolute path of a folder named in the configuration; `source` is the option
    or variable it came from, for the error."""
    try:
        return Path(text).expanduser().resolve()
    except (RuntimeError, ValueError, OSError) as ex:
        raise CopilotError('INVALID_PATH', f'{source} is not a usable folder path: {str(text)!r} ({ex}).', f'Correct {source} (MCP client configuration or command line). "~" stands for the home folder; "~name" must be an existing user.') from ex


def _nfc(text):
    """Composed Unicode form: "España" typed in chat and the same name as the disk stores it compare equal."""
    return unicodedata.normalize('NFC', text)


def _shown(name):
    """The name as it is printed and accepted back. Linux allows file names that are not
    valid Unicode; their odd bytes are written as \\xNN, so that the listed id of such a
    save can be typed and selects it."""
    try:
        name.encode('utf-8')
        return name
    except UnicodeEncodeError:
        try:
            return os.fsencode(name).decode('utf-8', 'backslashreplace')
        except UnicodeEncodeError:
            return name.encode('utf-8', 'backslashreplace').decode('utf-8')


def _reason(ex):
    return ex.strerror or type(ex).__name__


def _several(items, limit=3):
    return ', '.join(items[:limit]) + (f' and {len(items) - limit} more' if len(items) > limit else '')


def file_age(mtime, now=None):
    """Seconds since the file was written, or None when its time lies ahead of the
    clock (clock or time-zone skew, a copy from another computer): that age is not
    known, and "0 s" would present the least believable time as the freshest save."""
    age = (time.time() if now is None else now) - mtime
    if age < -CLOCK_TOLERANCE:
        return None
    return max(0, round(age, 1))


def human_age(seconds):
    """A save's age as a person would say it: "40 s", "12 min", "5 h", "3 days"."""
    if not isinstance(seconds, (int, float)) or not math.isfinite(seconds):
        return None
    s = max(0, seconds)

    def whole(amount):
        # Halves always go up; round() would make 2.5 h "2 h" and 3.5 h "4 h".
        return int(amount + 0.5)
    # Each unit starts at two of itself, so the first value shown in it is "2", never a
    # jump from "89 s" to "2 min" or from "90 min" to "2 h".
    if s < 120:
        return f'{whole(s)} s'
    if s < 120 * 60:
        return f'{whole(s / 60)} min'
    if s < 48 * 3600:
        return f'{whole(s / 3600)} h'
    return f'{whole(s / 86400)} days'


LISTING_HEAD_BYTES = 4096


def header_facts(head, complete=False):
    """Game date, player and campaign id from the first bytes of a text save, for hoi4_list_saves.

    Only `key=value` lines outside every block are read, so a nested key is never taken for the
    save's own. A key that is not in these bytes is left out, not guessed."""
    import re
    lines = head.decode('utf-8', 'replace').splitlines()[1:]          # line 0 is the HOI4txt marker
    if not complete:
        lines = lines[:-1]                                            # the last line may be cut in the middle
    facts, depth = {}, 0
    for line in lines:
        bare_line = re.sub(r'"(?:[^"\\]|\\.)*"', '""', line)
        if bare_line.count('"') % 2:
            break                                                     # a text value runs over several lines: stop rather than guess
        if depth == 0:
            found = re.fullmatch(r'\s*(date|player|game_unique_id)\s*=\s*("?)([^"\s{}]+)\2\s*', line)
            if found:
                facts.setdefault('campaign_id' if found.group(1) == 'game_unique_id' else found.group(1), found.group(3))
        depth += bare_line.count('{') - bare_line.count('}')
        if depth < 0:
            break
    return facts


def _age_text(mtime, now):
    age = file_age(mtime, now)
    return human_age(age) if age is not None else 'file time is in the future, age unknown'


@dataclass(frozen=True)
class Config:
    data_dir: Path
    save_dirs: tuple[Path, ...]
    max_save_bytes: int = 512 * 1024 * 1024
    stale_seconds: int = 600
    game_dir: Path | None = None
    # HOI4_GAME_DIR as the player set it, also when it was not accepted as the game folder.
    game_dir_setting: Path | None = None

    @classmethod
    def from_env(cls, data_dir=None, save_dirs=None):
        """The folders from the environment. `data_dir` and `save_dirs` are the command-line
        options and win over the variables. An empty value means "not set"; it must never
        select the working directory. Defaults are only looked up where nothing is set."""
        env = os.environ
        cli_saves = [p for p in (save_dirs or ()) if p is not None and str(p).strip()]
        if data_dir is not None and str(data_dir).strip():
            data = _folder(data_dir, '--data-dir')
            roots = ()
        else:
            if env.get('HOI4_DATA_DIR', '').strip():
                data = _folder(env['HOI4_DATA_DIR'], 'HOI4_DATA_DIR')
            else:
                default = _default_data_dir()
                if default is None:
                    raise CopilotError('NO_HOME_FOLDER', 'The home folder of this user could not be determined, so the default HOI4 folders are unknown.', 'Set HOI4_DATA_DIR (the game\'s user-data folder) and HOI4_GAME_DIR (the game folder) in the MCP client configuration.')
                data = _folder(default, 'The default user-data folder')
            roots = tuple(_folder(p, 'HOI4_SAVE_DIRS') for p in env.get('HOI4_SAVE_DIRS', '').split(os.pathsep) if p.strip())
        if cli_saves:
            roots = tuple(_folder(p, '--save-dir') for p in cli_saves)
        from .gamefiles import find_game_dir
        setting = None
        if env.get('HOI4_GAME_DIR', '').strip():
            # A folder the player named is used or reported; a default is never put in its place.
            setting = _folder(env['HOI4_GAME_DIR'], 'HOI4_GAME_DIR')
            game_dir = find_game_dir([setting])
        else:
            game_dir = find_game_dir(_unique(Path(p) for p in GAME_DIR_CANDIDATES))
            game_dir = game_dir.resolve() if game_dir is not None else None
        return cls(data, roots or (data / 'save games',), game_dir=game_dir, game_dir_setting=setting)

    def game_dir_problem(self, shown=str):
        """For the status tool: why HOI4_GAME_DIR was not accepted, as dict(reason, note). None when it
        is not set or names the game folder. `shown` writes a path the way the caller shows paths."""
        setting = self.game_dir_setting
        if setting is None or self.game_dir is not None:
            return None
        try:
            exists = setting.is_dir()
        except OSError:
            exists = False
        why = 'that folder has no localisation/ folder inside, so it is not the game folder' if exists else 'that folder does not exist'
        inner = setting.joinpath('Hearts of Iron IV')
        try:
            inner_is_game = inner.joinpath('localisation').is_dir()
        except OSError:
            inner_is_game = False
        fix = (f'Its sub-folder "{shown(inner)}" looks like the game folder: the player sets HOI4_GAME_DIR to that.' if inner_is_game
               else 'The player corrects HOI4_GAME_DIR in the MCP client configuration to the game folder (the one that contains common/ and localisation/) and restarts the client.')
        return dict(reason=why, note=f'Not found: names, rules, map and decision data are unavailable. HOI4_GAME_DIR is set to "{shown(setting)}", but {why}. {fix}')


@dataclass
class Snapshot:
    path: Path
    save_id: str
    fingerprint: tuple
    root: Block
    metadata: dict

    def provenance(self):
        result = dict(self.metadata)
        now = time.time()
        result['age_seconds'] = file_age(result['mtime_epoch'], now)
        if result['age_seconds'] is None:
            result['time_ahead_seconds'] = round(result['mtime_epoch'] - now)
        return result


class Found(tuple):
    """One walk of the save folders: (files, unreadable), as scan() has always returned
    it, plus what the walk passed over."""

    def __new__(cls, files, unreadable, links=(), real=None):
        self = super().__new__(cls, (files, unreadable))
        self.links = list(links)        # ids of linked entries that were not followed
        self.real = dict(real or {})    # save id -> resolved path
        return self


class SaveRepository:
    def __init__(self, config: Config):
        self.config = config
        self._cache = OrderedDict()
        self._lock = threading.RLock()
        self._request = threading.local()
        self.loads = 0
        self.hits = 0

    def scan(self):
        """(files, unreadable): every save found, newest first, and the folders that could
        not be read as (path, reason). A folder that does not exist is not an error; a folder
        that exists but may not be read is never treated as empty.

        A save is a file whose name ends in .hoi4 in any letter case. Hidden files are not
        saves: macOS writes "._name.hoi4" companions on some volumes. A linked file is listed
        when its target lies inside the same save folder; other links, and linked folders,
        are not followed and are counted in the result's `links`."""
        files, unreadable, links, real, seen, linked = [], [], [], {}, {}, []

        def denied(ex):
            if not isinstance(ex, (FileNotFoundError, NotADirectoryError)):
                unreadable.append((str(ex.filename or '?'), _reason(ex)))

        for idx, root in enumerate(self.config.save_dirs):
            try:
                inside = root.resolve()
            except OSError:
                inside = root
            for folder, dirs, names in os.walk(root, onerror=denied):
                for name in dirs:
                    if Path(folder, name).is_symlink():
                        links.append(f'{idx}:{_shown(Path(folder, name).relative_to(root).as_posix())}/')
                for name in names:
                    if name.startswith('.') or not name.lower().endswith('.hoi4'):
                        continue
                    if len(files) + len(linked) >= 10000:
                        raise CopilotError('SAVE_SCAN_LIMIT', 'More than 10,000 saves were found.', 'Tell the player to set HOI4_SAVE_DIRS in the MCP client configuration to a narrower folder; hoi4_get_server_status shows the folders that are searched.')
                    path = Path(folder, name)
                    sid = f'{idx}:{_shown(path.relative_to(root).as_posix())}'
                    try:
                        is_link = path.is_symlink()
                        target = path.resolve()
                        if not path.is_file() or not target.is_relative_to(inside):
                            if is_link:
                                links.append(sid)
                            continue
                        stat = path.stat()
                        # The inode identifies a file only when it is not 0; some volumes report none.
                        same = (stat.st_dev, stat.st_ino) if stat.st_ino else os.path.normcase(str(target))
                        if is_link:
                            linked.append((sid, path, stat, target, same, idx))
                            continue
                        # Overlapping or repeated save folders reach the same file twice: the first folder wins.
                        if seen.setdefault(same, idx) != idx:
                            continue
                        files.append((sid, path, stat))
                        real[sid] = target
                    except OSError:
                        continue
        # A link is one more name for a file. It is listed only when the file is not listed under its own name.
        for sid, path, stat, target, same, idx in linked:
            if same not in seen:
                seen[same] = idx
                files.append((sid, path, stat))
                real[sid] = target
        return Found(sorted(files, key=lambda x: (x[2].st_mtime_ns, x[0]), reverse=True), unreadable, links, real)

    @contextmanager
    def one_scan(self):
        """Inside the block the save folders are walked once and every lookup uses that
        walk. Service.invoke wraps each request in it: a request is answered from one
        consistent list, and the next request sees a new save at once."""
        state = self._request
        depth = getattr(state, 'depth', 0)
        state.depth = depth + 1
        try:
            yield self
        finally:
            state.depth = depth
            if not depth:
                state.found = None

    def _found(self):
        state = self._request
        if not getattr(state, 'depth', 0):
            return self.scan()
        if getattr(state, 'found', None) is None:
            state.found = self.scan()
        return state.found

    def files(self):
        return self._found()[0]

    def save_dir_status(self):
        """For the status tool: whether each configured save folder exists and can be read."""
        rows = []
        for root in self.config.save_dirs:
            row = dict(path=str(root), exists=root.is_dir(), readable=False)
            try:
                with os.scandir(root):
                    row['readable'] = True
            except (FileNotFoundError, NotADirectoryError):
                pass
            except OSError as ex:
                row['error'] = _reason(ex)
            rows.append(row)
        return rows

    def _unreadable(self, unreadable, files=()):
        """The error for folders that exist but may not be read. Never NO_SAVES, never an older save."""
        shown = _several([f'{path} ({why})' for path, why in unreadable])
        message = f'A save folder could not be read: {shown}.'
        advice = 'Tell the player that the app running this server is not allowed to read that folder. On macOS: System Settings > Privacy & Security > Files and Folders, allow the app, then restart it. hoi4_get_server_status shows the folders that are searched.'
        if files:
            message += ' The newest save may be inside it, so no save was chosen.'
            advice += f' Saves that were found can be read by id (save_name): {self.newest_listing(files)}.'
        return CopilotError('SAVE_DIR_UNREADABLE', message, advice)

    def _nothing_found(self, found):
        """(message, next step, folder rows) when no save was found. A folder that does not
        exist, a folder whose entries are links that were not followed and an empty folder
        need different next steps; "save again" only helps for the last."""
        rows = self.save_dir_status()
        missing = [row['path'] for row in rows if not row['exists']]
        links = len(getattr(found, 'links', ()))
        if rows and len(missing) == len(rows):
            return (f'The save folder does not exist: {_several(missing)}.',
                    'The game keeps its saves somewhere else on this computer, or has not been started yet. Tell the player to set HOI4_DATA_DIR (the game\'s user-data folder, the one that holds "save games") '
                    f'or HOI4_SAVE_DIRS in the MCP client configuration; {STATUS_HINT}. On Windows the folder is inside Documents, which OneDrive backup can move.', rows)
        if links:
            return (f'No .hoi4 saves were found in the configured save folders. {links} linked {"entry was" if links == 1 else "entries were"} not followed: a link that leads out of a save folder is never followed.',
                    f'Tell the player to add the folder that really holds the saves to HOI4_SAVE_DIRS in the MCP client configuration, or to save the game as a normal (non-Ironman) text save; {STATUS_HINT}.', rows)
        message = 'No .hoi4 saves were found in the configured save folders.'
        if missing:
            message += f' Not there at all: {_several(missing)}.'
        return (message, 'Ask the player to save the game as a normal (non-Ironman) text save. hoi4_get_server_status shows the folders that are searched; the player can change them with HOI4_DATA_DIR / HOI4_SAVE_DIRS in the MCP client configuration.', rows)

    def newest_listing(self, files, count=5):
        """"<save id> (<age>)" for the newest saves, for error help texts."""
        now = time.time()
        return ', '.join(f'{sid} ({_age_text(stat.st_mtime, now)})' for sid, _, stat in files[:count])

    def resolve(self, name: str | None = None):
        found = self._found()
        files, unreadable = found[0], found[1]
        if not files:
            if unreadable:
                raise self._unreadable(unreadable)
            message, advice, _ = self._nothing_found(found)
            raise CopilotError('NO_SAVES', message, advice)
        if name is not None and not isinstance(name, str):
            raise CopilotError('INVALID_SAVE', 'A save name must be text.', 'Pass a save id from hoi4_list_saves, or omit it for the newest save.')
        name = (name or '').strip()
        if not name:
            # With a folder that could not be read, the newest save is unknown: say so instead of serving an older one.
            if unreadable:
                raise self._unreadable(unreadable, files)
            return files[0][:2]
        shown = name if len(name) <= 80 else name[:79] + '…'
        listing = f'Newest saves: {self.newest_listing(files)}. Pass one of these ids, or omit the argument for the newest save. An older save is never substituted.'
        if unreadable:
            listing += ' Not searched, because it could not be read: ' + ', '.join(path for path, _ in unreadable[:3]) + '.'
        if '\x00' in name:
            raise CopilotError('INVALID_SAVE', 'A save name cannot contain a NUL character.', listing)
        path = Path(name)
        if path.is_absolute() or name.startswith(('\\\\', '//')):
            # An absolute path is accepted only when it is one of the saves already found in a
            # configured folder. It is compared as text and never looked up on disk: on Windows
            # resolving \\host\share\... would make this computer contact that host.
            def same(text):
                return os.path.normcase(_nfc(os.path.normpath(text)))
            wanted = same(name)
            real = getattr(found, 'real', {})
            inside = [(sid, p) for sid, p, _ in files if wanted in (same(str(p)), same(str(real.get(sid, p))))]
            if inside:
                return inside[0]
            raise CopilotError('INVALID_SAVE', 'That path is not a save inside the configured save folders.', listing)
        if '..' in path.parts:
            raise CopilotError('INVALID_SAVE', 'Use a listed save id or a filename inside the configured save folders.', listing)

        def keys(sid, p):
            return (sid, _shown(p.name), _shown(p.stem), sid.split(':', 1)[1])
        matches = [(sid, p) for sid, p, _ in files if name in keys(sid, p)]
        if not matches:
            # The disk may store "ñ" as n + combining tilde while the name arrives composed, or the reverse.
            want = _nfc(name)
            matches = [(sid, p) for sid, p, _ in files if want in tuple(_nfc(k) for k in keys(sid, p))]
        if not matches:
            low = _nfc(name).lower()
            matches = [(sid, p) for sid, p, _ in files if low in tuple(_nfc(k).lower() for k in keys(sid, p))]
        if len(matches) == 1:
            return matches[0]
        # "latest" and similar words mean the newest save, unless a save really has that name.
        if name.lower() in NEWEST_WORDS:
            if unreadable:
                raise self._unreadable(unreadable, files)
            return files[0][:2]
        if len(matches) > 1:
            raise CopilotError('AMBIGUOUS_SAVE', f'{len(matches)} saves match "{shown}".', 'Pass the exact save id: ' + ', '.join(sid for sid, _ in matches[:5]) + '.')
        if not matches:
            low = _nfc(name).lower().rstrip('/')
            for link in getattr(found, 'links', ()):
                entry = _nfc(link.split(':', 1)[1]).lower().rstrip('/')
                if low in (_nfc(link).lower().rstrip('/'), entry, entry.rsplit('/', 1)[-1], entry.rsplit('/', 1)[-1].rsplit('.', 1)[0]):
                    raise CopilotError('SAVE_NOT_FOUND', f'"{shown}" is a link that leads out of the save folder; such links are never followed.', 'Tell the player to add the folder that really holds this save to HOI4_SAVE_DIRS in the MCP client configuration. ' + listing)
            raise CopilotError('SAVE_NOT_FOUND', f'No save is named "{shown}". Partial filename matching is intentionally disabled.', listing)
        return matches[0]

    @staticmethod
    def _fingerprint(stat):
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

    def _read(self, path):
        for _ in range(2):
            before = path.stat()
            if before.st_size > self.config.max_save_bytes:
                raise CopilotError('SAVE_TOO_LARGE', f'Save is larger than the input limit of {self.config.max_save_bytes // (1024 * 1024)} MiB. The limit is fixed; there is no setting for it.', 'Tell the player this save is too large to read; hoi4_list_saves shows the other saves.')
            with path.open('rb') as handle:
                raw = handle.read(self.config.max_save_bytes + 1)
            after = path.stat()
            if len(raw) <= self.config.max_save_bytes and self._fingerprint(before) == self._fingerprint(after):
                return raw, after
        raise CopilotError('SAVE_CHANGING', 'Save changed while it was being read.', 'Wait until saving finishes, then retry.')

    @staticmethod
    def _zip_directory(raw):
        """(member count, directory bytes) as the archive's end record states them, read
        the way zipfile finds that record, or None when there is no end record (zipfile
        then reports the damage). Nothing is built per member."""
        size = len(raw)
        if size >= 22 and raw[size - 22:size - 18] == b'PK\x05\x06' and raw[size - 2:] == b'\x00\x00':
            at = size - 22
        else:
            at = raw.rfind(b'PK\x05\x06', max(0, size - 22 - 65535))
            if at < 0 or at + 22 > size:
                return None
        count, directory = struct.unpack_from('<HL', raw, at + 10)
        # A ZIP64 archive states the real numbers in a second record, which zipfile prefers.
        locator = at - 20
        if locator >= 0 and raw[locator:locator + 4] == b'PK\x06\x07':
            stated = struct.unpack_from('<Q', raw, locator + 8)[0]
            for record in {stated, locator - 56}:
                if 0 <= record <= size - 56 and raw[record:record + 4] == b'PK\x06\x06':
                    count64, directory64 = struct.unpack_from('<QQ', raw, record + 32)
                    count, directory = max(count, count64), max(directory, directory64)
        return count, directory

    def _decode(self, raw, filename=''):
        storage = 'text'
        label = f' "{filename}"' if filename else ''
        if raw.startswith(b'PK'):
            storage = 'zip-text'
            not_a_save = CopilotError('UNSUPPORTED_ARCHIVE', f'The save archive{label} is not a HOI4 save: expected one "gamestate" entry among at most {MAX_ZIP_MEMBERS} members.', ARCHIVE_HELP)
            try:
                stated = self._zip_directory(raw)
                if stated is not None and (stated[0] > MAX_ZIP_MEMBERS or stated[1] > MAX_ZIP_DIRECTORY):
                    raise not_a_save
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    entries = archive.infolist()
                    states = [x for x in entries if x.filename == 'gamestate']
                    if len(entries) > MAX_ZIP_MEMBERS or len(states) != 1:
                        raise not_a_save
                    item = states[0]
                    if item.file_size > self.config.max_save_bytes or item.flag_bits & 1 or item.file_size > max(1, item.compress_size) * 500:
                        raise CopilotError('ARCHIVE_LIMIT', f'The save archive{label} is encrypted or exceeds the decompression limits.', ARCHIVE_HELP)
                    with archive.open(item) as stream:
                        raw = stream.read(self.config.max_save_bytes + 1)
                    if len(raw) > self.config.max_save_bytes:
                        raise CopilotError('ARCHIVE_LIMIT', f'The save archive{label} is larger than the input limit once decompressed.', ARCHIVE_HELP)
            except (CopilotError, MemoryError):
                raise
            except Exception as ex:
                # zipfile and the decompressors raise many unrelated types for a damaged archive
                # (ValueError, zlib.error, LZMAError, ZstdError, ...). Whatever it is, the file is at fault.
                raise CopilotError('INVALID_ARCHIVE', f'The save archive{label} could not be read: {ex}', 'The file is damaged or not a HOI4 save archive. Ask the player to save again; hoi4_list_saves shows the other saves.') from ex
        # A text editor may have put a UTF-8 byte-order mark in front of the header.
        head = raw[3:10] if raw.startswith(BOM) else raw[:7]
        if head == b'HOI4bin':
            raise CopilotError('BINARY_SAVE', f'The selected save{label} is binary; this server reads text saves only.', 'Tell the player: this save cannot be read. Make a normal non-Ironman save in text format (one-time setup: close the game, run the CLI command "configure-text-saves --apply", start the game and save again; see docs/SAVES-AND-ROSETTA.md). hoi4_list_saves shows which saves are text; pass one as save_name to read it. No settings were changed and no older save was substituted.')
        if head != b'HOI4txt':
            raise CopilotError('UNSUPPORTED_SAVE', 'Expected HOI4txt or a ZIP containing a HOI4txt gamestate. The format is not guessed.', 'Tell the player that this file is not a HOI4 text save. hoi4_list_saves shows the other saves; pass one as save_name.')
        try:
            # A byte-order mark stays in the text; the parser skips it, so positions in error messages stay file positions.
            return raw.decode('utf-8'), storage
        except UnicodeDecodeError as ex:
            raise CopilotError('SAVE_ENCODING', f'Save is not valid UTF-8 text (first invalid byte at offset {ex.start}).', 'Tell the player that this save is damaged or not a text save. Ask them to save again; hoi4_list_saves shows the other saves.') from ex

    def load(self, name: str | None = None) -> Snapshot:
        with self._lock:
            sid, path = self.resolve(name)
            try:
                fingerprint = self._fingerprint(path.stat())
                key = (str(path), fingerprint)
                if key in self._cache:
                    self.hits += 1
                    self._cache.move_to_end(key)
                    return self._cache[key]
                raw, stat = self._read(path)
                filename = _shown(path.name)
                text, storage = self._decode(raw, filename)
                root = parse(text)
                # Every campaign save has a countries section. Without it the file stops early (or is
                # no campaign save), and answering from it would present missing data as an empty world.
                if root.block('countries') is None:
                    raise CopilotError('SAVE_INCOMPLETE', f'The save "{filename}" has no countries section: the file is cut off or is not a campaign save.', INCOMPLETE_HELP)
                mods = root.block('mods')
                metadata = dict(save_id=sid, filename=filename, date=root.get('date'), player=root.get('player'), campaign_id=root.get('game_unique_id'), game_version=root.get('version'), mod_count=len(mods.bare()) if mods is not None else None, storage_format=storage, bytes=stat.st_size, sha256=hashlib.sha256(raw).hexdigest(), mtime_epoch=stat.st_mtime, modified_utc=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(), information_scope='save-file snapshot; may contain information beyond in-game fog of war')
                snap = Snapshot(path, sid, self._fingerprint(stat), root, metadata)
                key = (str(path), snap.fingerprint)
                self._cache[key] = snap
                self.loads += 1
                # Keep two small snapshots for comparisons; avoid retaining gigabytes. The size is
                # the memory the text really takes: one character outside Latin-1 makes Python
                # store the whole text with 2 bytes per character, one emoji with 4.
                while len(self._cache) > 2 or (len(self._cache) > 1 and sum(sys.getsizeof(x.root.text) for x in self._cache.values()) > self.config.max_save_bytes):
                    self._cache.popitem(last=False)
                return snap
            except OSError as ex:
                raise CopilotError('SAVE_READ_FAILED', str(ex), 'Check folder read permissions for the MCP client (on macOS: Privacy & Security -> Files and Folders) and wait for saving to finish.') from ex

    def listing(self, limit=10):
        result = []
        found = self._found()
        files, unreadable = found[0], found[1]
        if not files and unreadable:
            raise self._unreadable(unreadable)
        now = time.time()
        for sid, path, stat in files[:limit]:
            row = dict(save_id=sid, filename=_shown(path.name), format='unreadable', bytes=stat.st_size, modified_utc=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(), age_seconds=file_age(stat.st_mtime, now))
            if row['age_seconds'] is None:
                row['time_note'] = f'The file time is {human_age(stat.st_mtime - now)} ahead of this computer\'s clock (in the future), so the age is unknown and "newest" may be wrong; compare the game dates.'
            try:
                with path.open('rb') as handle:
                    head = handle.read(LISTING_HEAD_BYTES)
                body = head[3:] if head.startswith(BOM) else head
                if body.startswith(b'HOI4txt'):
                    row['format'] = 'text'
                elif body.startswith(b'HOI4bin'):
                    row['format'] = 'binary'
                elif head.startswith(b'PK'):
                    row['format'] = 'zip'
                else:
                    row['reason'] = 'not a HOI4 save: the file does not start with HOI4txt, HOI4bin or a ZIP header'
                if row.get('format') == 'text':
                    # What tells two campaigns in one folder apart; file names and times cannot.
                    row.update(header_facts(body, complete=len(head) < LISTING_HEAD_BYTES))
            except OSError as ex:
                # The newest file stays in the list even when it cannot be opened: it is the one a default call selects.
                row['error'] = _reason(ex)
            result.append(row)
        listing = dict(items=result, total=len(files), returned=len(result), truncated=len(files)>limit, selection_policy='actual newest file by mtime, regardless of format')
        if unreadable:
            listing['unreadable_dirs'] = [dict(path=path, error=why) for path, why in unreadable]
        links = len(getattr(found, 'links', ()))
        if links:
            listing['skipped_links'] = links
        if not files:
            message, advice, rows = self._nothing_found(found)
            listing['save_dirs'] = rows
            listing['note'] = f'{message} {advice}'
        elif links:
            listing['note'] = f'{links} linked {"entry was" if links == 1 else "entries were"} not followed: a link that leads out of a save folder is never followed. The folder that really holds those saves can be added to HOI4_SAVE_DIRS.'
        return listing
