from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import io
import lzma
import os
from pathlib import Path
import sys
import threading
import time
import unicodedata
import zipfile
import zlib

from .clausewitz import Block, parse, value
from .errors import CopilotError

def _default_data_dir() -> Path:
    docs = Path.home() / 'Documents' / 'Paradox Interactive' / 'Hearts of Iron IV'
    if sys.platform.startswith('linux'):
        xdg = Path.home() / '.local' / 'share' / 'Paradox Interactive' / 'Hearts of Iron IV'
        return xdg if xdg.is_dir() or not docs.is_dir() else docs
    return docs


DEFAULT_DATA = _default_data_dir()
NEWEST_WORDS = {'latest', 'newest', 'current', 'last', 'most recent', 'the latest', 'the newest'}
BOM = b'\xef\xbb\xbf'


def _nfc(text):
    """Composed Unicode form: "España" typed in chat and the same name as the disk stores it compare equal."""
    return unicodedata.normalize('NFC', text)


def _reason(ex):
    return ex.strerror or type(ex).__name__


def human_age(seconds):
    """A save's age as a person would say it: "40 s", "12 min", "5 h", "3 days"."""
    if not isinstance(seconds, (int, float)):
        return None
    s = max(0, seconds)
    if s < 90:
        return f'{round(s)} s'
    if s < 90 * 60:
        return f'{round(s / 60)} min'
    if s < 48 * 3600:
        return f'{round(s / 3600)} h'
    return f'{round(s / 86400)} days'


GAME_DIR_CANDIDATES = (
    Path('/Applications/hoi4.app/Contents/Game'),
    Path.home() / 'Library' / 'Application Support' / 'Steam' / 'steamapps' / 'common' / 'Hearts of Iron IV',
    Path('C:/Program Files (x86)/Steam/steamapps/common/Hearts of Iron IV'),
    Path('C:/Program Files/Steam/steamapps/common/Hearts of Iron IV'),
    Path('D:/SteamLibrary/steamapps/common/Hearts of Iron IV'),
    Path.home() / '.local' / 'share' / 'Steam' / 'steamapps' / 'common' / 'Hearts of Iron IV',
    Path.home() / '.steam' / 'steam' / 'steamapps' / 'common' / 'Hearts of Iron IV',
)


@dataclass(frozen=True)
class Config:
    data_dir: Path
    save_dirs: tuple[Path, ...]
    max_save_bytes: int = 512 * 1024 * 1024
    stale_seconds: int = 600
    game_dir: Path | None = None

    @classmethod
    def from_env(cls):
        # An empty variable means "not set"; it must never select the working directory.
        data = Path(os.environ.get('HOI4_DATA_DIR') or DEFAULT_DATA).expanduser().resolve()
        raw = os.environ.get('HOI4_SAVE_DIRS', '')
        roots = tuple(Path(p).expanduser().resolve() for p in raw.split(os.pathsep) if p) or (data / 'save games',)
        from .gamefiles import find_game_dir
        game = os.environ.get('HOI4_GAME_DIR')
        game_dir = find_game_dir([Path(game).expanduser()] if game else GAME_DIR_CANDIDATES)
        return cls(data, roots, game_dir=game_dir)


@dataclass
class Snapshot:
    path: Path
    save_id: str
    fingerprint: tuple
    root: Block
    metadata: dict

    def provenance(self):
        result = dict(self.metadata)
        result['age_seconds'] = max(0, round(time.time() - result['mtime_epoch'], 1))
        return result


class SaveRepository:
    def __init__(self, config: Config):
        self.config = config
        self._cache = OrderedDict()
        self._lock = threading.RLock()
        self.loads = 0
        self.hits = 0

    def scan(self):
        """(files, unreadable): every save found, newest first, and the folders that could
        not be read as (path, reason). A folder that does not exist is not an error; a folder
        that exists but may not be read is never treated as empty."""
        files, unreadable, seen = [], [], {}

        def denied(ex):
            if not isinstance(ex, (FileNotFoundError, NotADirectoryError)):
                unreadable.append((str(ex.filename or '?'), _reason(ex)))

        for idx, root in enumerate(self.config.save_dirs):
            try:
                inside = root.resolve()
            except OSError:
                inside = root
            for folder, _, names in os.walk(root, onerror=denied):
                for name in names:
                    if not name.endswith('.hoi4'):
                        continue
                    if len(files) >= 10000:
                        raise CopilotError('SAVE_SCAN_LIMIT', 'More than 10,000 saves were found.', 'Tell the player to set HOI4_SAVE_DIRS in the MCP client configuration to a narrower folder; hoi4_get_server_status shows the folders that are searched.')
                    path = Path(folder, name)
                    try:
                        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(inside):
                            continue
                        stat = path.stat()
                        # Overlapping or repeated save folders reach the same file twice: the first folder wins.
                        if seen.setdefault((stat.st_dev, stat.st_ino), idx) != idx:
                            continue
                        files.append((f'{idx}:{path.relative_to(root).as_posix()}', path, stat))
                    except OSError:
                        continue
        return sorted(files, key=lambda x: (x[2].st_mtime_ns, x[0]), reverse=True), unreadable

    def files(self):
        return self.scan()[0]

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
        shown = ', '.join(f'{path} ({why})' for path, why in unreadable[:3]) + (f' and {len(unreadable) - 3} more' if len(unreadable) > 3 else '')
        message = f'A save folder could not be read: {shown}.'
        advice = 'Tell the player that the app running this server is not allowed to read that folder. On macOS: System Settings > Privacy & Security > Files and Folders (or Full Disk Access), allow the app, then restart it. hoi4_get_server_status shows the folders that are searched.'
        if files:
            message += ' The newest save may be inside it, so no save was chosen.'
            advice += f' Saves that were found can be read by id (save_name): {self.newest_listing(files)}.'
        return CopilotError('SAVE_DIR_UNREADABLE', message, advice)

    def newest_listing(self, files, count=5):
        """"<save id> (<age>)" for the newest saves, for error help texts."""
        now = time.time()
        return ', '.join(f'{sid} ({human_age(now - stat.st_mtime)})' for sid, _, stat in files[:count])

    def resolve(self, name: str | None = None):
        files, unreadable = self.scan()
        if not files:
            if unreadable:
                raise self._unreadable(unreadable)
            raise CopilotError('NO_SAVES', 'No .hoi4 saves were found in the configured save folders.', 'Ask the player to save the game as a normal (non-Ironman) text save. hoi4_get_server_status shows the folders that are searched; the player can change them with HOI4_DATA_DIR / HOI4_SAVE_DIRS in the MCP client configuration.')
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
        path = Path(name)
        if path.is_absolute():
            # An absolute path is accepted only when it is one of the saves already found in a configured folder.
            try:
                wanted = path.resolve()
            except OSError:
                wanted = None
            inside = [(sid, p) for sid, p, _ in files if wanted is not None and _nfc(str(p.resolve())) == _nfc(str(wanted))]
            if inside:
                return inside[0]
            raise CopilotError('INVALID_SAVE', 'That path is not a save inside the configured save folders.', listing)
        if '..' in path.parts:
            raise CopilotError('INVALID_SAVE', 'Use a listed save id or a filename inside the configured save folders.', listing)

        def keys(sid, p):
            return (sid, p.name, p.stem, sid.split(':', 1)[1])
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
            raise CopilotError('SAVE_NOT_FOUND', f'No save is named "{shown}". Partial filename matching is intentionally disabled.', listing)
        return matches[0]

    @staticmethod
    def _fingerprint(stat):
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

    def _read(self, path):
        for _ in range(2):
            before = path.stat()
            if before.st_size > self.config.max_save_bytes:
                raise CopilotError('SAVE_TOO_LARGE', f'Save exceeds the configured input limit of {self.config.max_save_bytes // (1024 * 1024)} MiB.', 'Tell the player this save is too large to read; hoi4_list_saves shows the other saves.')
            with path.open('rb') as handle:
                raw = handle.read(self.config.max_save_bytes + 1)
            after = path.stat()
            if len(raw) <= self.config.max_save_bytes and self._fingerprint(before) == self._fingerprint(after):
                return raw, after
        raise CopilotError('SAVE_CHANGING', 'Save changed while it was being read.', 'Wait until saving finishes, then retry.')

    def _decode(self, raw, filename=''):
        storage = 'text'
        if raw.startswith(b'PK'):
            storage = 'zip-text'
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    entries = archive.infolist()
                    states = [x for x in entries if x.filename == 'gamestate']
                    if len(entries) > 16 or len(states) != 1:
                        raise CopilotError('UNSUPPORTED_ARCHIVE', 'Expected one gamestate entry in a small HOI4 ZIP archive.')
                    item = states[0]
                    if item.file_size > self.config.max_save_bytes or item.flag_bits & 1 or item.file_size > max(1, item.compress_size) * 500:
                        raise CopilotError('ARCHIVE_LIMIT', 'Archive is encrypted or exceeds decompression limits.')
                    with archive.open(item) as stream:
                        raw = stream.read(self.config.max_save_bytes + 1)
                    if len(raw) > self.config.max_save_bytes:
                        raise CopilotError('ARCHIVE_LIMIT', 'Decompressed save exceeds the input limit.')
            except (zipfile.BadZipFile, RuntimeError, EOFError, NotImplementedError, zlib.error, lzma.LZMAError, OSError) as ex:
                raise CopilotError('INVALID_ARCHIVE', f'The save archive could not be read: {ex}', 'The file is damaged or not a HOI4 save archive. Ask the player to save again; hoi4_list_saves shows the other saves.') from ex
        # A text editor may have put a UTF-8 byte-order mark in front of the header.
        head = raw[3:10] if raw.startswith(BOM) else raw[:7]
        if head == b'HOI4bin':
            label = f' "{filename}"' if filename else ''
            raise CopilotError('BINARY_SAVE', f'The selected save{label} is binary; this server reads text saves only.', 'Tell the player: this save cannot be read. Make a normal non-Ironman save in text format (one-time setup: close the game, run the CLI command "configure-text-saves --apply", start the game and save again; see docs/SAVES-AND-ROSETTA.md). hoi4_list_saves shows which saves are text; pass one as save_name to read it. No settings were changed and no older save was substituted.')
        if head != b'HOI4txt':
            raise CopilotError('UNSUPPORTED_SAVE', 'Expected HOI4txt or a ZIP containing a HOI4txt gamestate. The format is not guessed.', 'Tell the player that this file is not a HOI4 text save. hoi4_list_saves shows the other saves; pass one as save_name.')
        try:
            # A byte-order mark stays in the text; the parser skips it, so positions in error messages stay file positions.
            return raw.decode('utf-8'), storage
        except UnicodeDecodeError as ex:
            raise CopilotError('SAVE_ENCODING', 'Save is not valid UTF-8 text.', 'Tell the player that this save is damaged or not a text save. Ask them to save again; hoi4_list_saves shows the other saves.') from ex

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
                text, storage = self._decode(raw, path.name)
                root = parse(text)
                metadata = dict(save_id=sid, filename=path.name, date=root.get('date'), player=root.get('player'), campaign_id=root.get('game_unique_id'), game_version=root.get('version'), storage_format=storage, bytes=stat.st_size, sha256=hashlib.sha256(raw).hexdigest(), mtime_epoch=stat.st_mtime, modified_utc=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(), information_scope='save-file snapshot; may contain information beyond in-game fog of war')
                snap = Snapshot(path, sid, self._fingerprint(stat), root, metadata)
                key = (str(path), snap.fingerprint)
                self._cache[key] = snap
                self.loads += 1
                # Keep two small snapshots for comparisons; avoid retaining gigabytes.
                while len(self._cache) > 2 or (len(self._cache) > 1 and sum(len(x.root.text) for x in self._cache.values()) > self.config.max_save_bytes):
                    self._cache.popitem(last=False)
                return snap
            except OSError as ex:
                raise CopilotError('SAVE_READ_FAILED', str(ex), 'Check folder read permissions for the MCP client (on macOS: Privacy & Security -> Files and Folders) and wait for saving to finish.') from ex

    def listing(self, limit=10):
        result = []
        files, unreadable = self.scan()
        if not files and unreadable:
            raise self._unreadable(unreadable)
        for sid, path, stat in files[:limit]:
            row = dict(save_id=sid, filename=path.name, format='unreadable', bytes=stat.st_size, modified_utc=datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(), age_seconds=max(0, round(time.time()-stat.st_mtime,1)))
            try:
                with path.open('rb') as handle:
                    head = handle.read(10)
                body = head[3:] if head.startswith(BOM) else head
                row['format'] = 'text' if body.startswith(b'HOI4txt') else ('binary' if body.startswith(b'HOI4bin') else ('zip' if head.startswith(b'PK') else 'unknown'))
            except OSError as ex:
                # The newest file stays in the list even when it cannot be opened: it is the one a default call selects.
                row['error'] = _reason(ex)
            result.append(row)
        listing = dict(items=result, total=len(files), returned=len(result), truncated=len(files)>limit, selection_policy='actual newest file by mtime, regardless of format')
        if unreadable:
            listing['unreadable_dirs'] = [dict(path=path, error=why) for path, why in unreadable]
        return listing
