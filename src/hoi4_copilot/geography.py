# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Which states touch which, derived read-only from the installed game's map.

The game stores no state adjacency list: provinces are colours in
`map/provinces.bmp`, `map/definition.csv` maps colour to province id and type,
and `history/states/*.txt` assigns provinces to states. Two states are land
neighbours when any of their land provinces share a pixel edge;
`map/adjacencies.csv` removes impassable borders and adds strait crossings.
States marked `impassable = yes` (deserts, jungle interiors) cannot be entered by
troops: links touching them are kept apart in `blocked`, never in `neighbours`.
Computed once and kept in memory until the map files change; nothing is written.
"""
from __future__ import annotations

from pathlib import Path
import re
import struct
import threading

from .errors import CopilotError
from .gamefiles import file_stamp, fresh_cache, lenient_parse

NONZERO = re.compile(rb'[^\x00]+')
STATE_ID = re.compile(r'\bid\s*=\s*(\d+)')
STATE_PROVINCES = re.compile(r'\bprovinces\s*=\s*\{([^}]*)\}')
STATE_IMPASSABLE = re.compile(r'\bimpassable\s*=\s*yes\b')
MAX_BMP_BYTES = 256 * 1024 * 1024
# In a province map every colour is a province of definition.csv. A file with more border pixels than this in a
# colour no province has is not that map (a damaged or wrong file); reading on would only cost time.
MAX_UNKNOWN_BORDER_PIXELS = 1_000_000
RELOAD = threading.Lock()
# The maps read last, by game folder, so the server status can show their state without reading a map itself.
_LATEST: dict[Path, 'MapData'] = {}


def _whole(text: str):
    """The non-negative whole number a CSV field holds, or None."""
    text = text.strip()
    return int(text) if text.isascii() and text.isdigit() else None


def _bitmap(path: Path):
    """(pixel data, offset, width, height, stride) of an uncompressed 24-bit bitmap, or the
    reason it cannot be used (a string)."""
    size = path.stat().st_size
    if size > MAX_BMP_BYTES:
        return f'provinces.bmp is larger than {MAX_BMP_BYTES // (1024 * 1024)} MiB'
    data = path.read_bytes()
    if data[:2] != b'BM' or len(data) < 54:
        return 'provinces.bmp is not a bitmap file'
    offset = struct.unpack_from('<I', data, 10)[0]
    width, height = struct.unpack_from('<ii', data, 18)
    bpp, compression = struct.unpack_from('<HI', data, 28)
    height = abs(height)
    if bpp != 24 or compression != 0 or width < 2:
        return 'provinces.bmp is not an uncompressed 24-bit bitmap'
    if height < 1:
        return 'provinces.bmp has no pixel rows'
    stride = (width * 3 + 3) & ~3
    if offset + stride * height > len(data):
        return 'provinces.bmp is truncated (fewer pixel rows than its header announces)'
    return data, offset, width, height, stride


def _province_pairs(bitmap, colours):
    """(pairs, unknown) from what `_bitmap` returned: the unordered pairs of province ids whose
    pixels share an edge, and the number of border pixels left out because one of the two
    colours is no province (`colours`: raw 3-byte BGR -> province id). Only pairs of known
    provinces are kept, so memory follows the number of provinces, not the picture. pairs is
    None when the scan was given up after MAX_UNKNOWN_BORDER_PIXELS such pixels."""
    data, offset, width, height, stride = bitmap
    n = width * 3
    pairs = set()
    add = pairs.add
    province = colours.get
    unknown = 0
    previous = None
    for y in range(height):
        row = data[offset + y * stride:offset + y * stride + n]
        # XOR as big integers finds every differing byte at C speed; only border
        # pixels (a few percent) reach the Python loop.
        for other, shift in ((row[3:], 3), (previous, 0)):
            if other is None:
                continue
            base = row[:n - shift] if shift else row
            if base == other:
                continue
            diff = (int.from_bytes(base, 'big') ^ int.from_bytes(other, 'big')).to_bytes(len(base), 'big')
            for m in NONZERO.finditer(diff):
                for p in range(m.start() // 3, (m.end() - 1) // 3 + 1):
                    a = base[p * 3:p * 3 + 3]
                    b = other[p * 3:p * 3 + 3]
                    if a != b:
                        pa, pb = province(a), province(b)
                        if pa is None or pb is None:
                            unknown += 1
                        elif pa != pb:
                            add((pa, pb) if pa < pb else (pb, pa))
        if unknown > MAX_UNKNOWN_BORDER_PIXELS:
            return None, unknown
        previous = row
    return pairs, unknown


def _areas(text: str):
    """(id, [province ids], impassable) for every `state = { }` / `strategic_region = { }`
    block of a file: each block with its own id, provinces and flag."""
    out = []
    try:
        for _, block in lenient_parse(text).children():
            ident, provinces = block.get('id'), block.block('provinces')
            if isinstance(ident, int) and provinces is not None:
                out.append((ident, [p for p in provinces.bare() if isinstance(p, int)], block.get('impassable') == 'yes'))
    except CopilotError:
        out = []
    if len(out) == 1 and not out[0][2] and STATE_IMPASSABLE.search(re.sub(r'#.*', '', text)):
        # One state per file (the game's own layout): the flag counts wherever it stands.
        out = [(out[0][0], out[0][1], True)]
    if out:
        return out
    # A file the parser cannot split: the first id and province list, as a last resort.
    text = re.sub(r'#.*', '', text)
    ident, provinces = STATE_ID.search(text), STATE_PROVINCES.search(text)
    if ident and provinces:
        return [(int(ident.group(1)), [int(p) for p in provinces.group(1).split() if p.isascii() and p.isdigit()], bool(STATE_IMPASSABLE.search(text)))]
    return []


def _core_files(game_dir: Path):
    # The files and folders whose change means "try the map again".
    g = Path(game_dir)
    return [g / 'map' / 'definition.csv', g / 'map' / 'provinces.bmp', g / 'map' / 'adjacencies.csv', g / 'history' / 'states', g / 'map' / 'strategicregions']


def _map_sources(game_dir: Path):
    g = Path(game_dir)
    return _core_files(g) + sorted((g / 'history' / 'states').glob('*.txt')) + sorted((g / 'map' / 'strategicregions').glob('*.txt'))


class MapData:
    """state_of[province]; neighbours[state] -> {state: 'land' | 'strait'} for links
    troops can cross; blocked[state] -> {state} for links that touch impassable land."""

    def __init__(self, game_dir: Path):
        self.game_dir = Path(game_dir)
        self._attempt()

    def _attempt(self):
        self.state_of: dict[int, int] = {}
        self.neighbours: dict[int, dict[int, str]] = {}
        self.blocked: dict[int, set[int]] = {}
        self.impassable: set[int] = set()
        # Province level, for saves where a front runs inside a state:
        # (province a, province b, 'land' | 'strait') for every land link between provinces
        # that belong to a state, including links that touch an impassable state (borders
        # report those apart). crossable_links leaves the impassable ones out: the links
        # troops and supply can actually use.
        self.links: list[tuple[int, int, str]] = []
        self.crossable_links: list[tuple[int, int, str]] = []
        self.provinces_of: dict[int, list[int]] = {}
        self.region_of: dict[int, int] = {}      # province -> strategic region id
        self.sea: set[int] = set()               # sea and lake provinces
        self.sea_links: dict[int, set[int]] = {}
        self.coastal_sea: dict[int, set[int]] = {}
        self.strait_sea_edges: dict[tuple[int, int], str] = {}
        self.strait_edges_by_rule: dict[str, list[tuple[int, int]]] = {}
        # What the map could not take into account although it is usable (a missing
        # adjacencies.csv): callers can show these next to border answers.
        self.notes: list[str] = []
        self._available = False
        self.reason = None
        # True when the load failed on a read error rather than on the files' content.
        self.transient = False
        self._padj = None
        self._stamp = file_stamp(_core_files(self.game_dir))
        try:
            self._load()
        except OSError as ex:
            self.reason = f'map files unreadable: {self._named(ex)}'
            self.transient = True
        except (ValueError, struct.error) as ex:
            # The files were read but not understood: tried again when they change, not on every question.
            self.reason = f'map files could not be understood ({type(ex).__name__})'

    def _named(self, ex: OSError):
        # The file a read error is about, relative to the game folder (never the folder's own path).
        try:
            name = Path(ex.filename)
        except TypeError:
            return type(ex).__name__
        try:
            name = name.relative_to(self.game_dir).as_posix()
        except ValueError:
            name = name.name
        return f'{name} ({type(ex).__name__})'

    def status(self):
        """What the server status shows about this map: whether it is usable, why not, and what it
        could not take into account."""
        out = dict(read=True, available=self._available)
        if self.reason:
            out['reason'] = self.reason
        if self.notes:
            out['notes'] = list(self.notes)
        return out

    @property
    def available(self):
        # A failed load is tried again once the map files change (a file that was missing
        # or half-written during a game update), instead of staying failed for good.
        if not self._available:
            with RELOAD:
                if not self._available and file_stamp(_core_files(self.game_dir)) != self._stamp:
                    self._attempt()
        return self._available

    @available.setter
    def available(self, value):
        self._available = bool(value)

    def _load(self):
        map_dir = self.game_dir / 'map'
        for name in ('definition.csv', 'provinces.bmp'):
            if not (map_dir / name).is_file():
                self.reason = f'map/{name} is missing'
                return
        colours = {}
        land = set()
        ocean = set()
        bad_rows = 0
        for line in (map_dir / 'definition.csv').read_text(encoding='latin-1').splitlines():
            parts = line.split(';')
            pid = _whole(parts[0]) if len(parts) >= 5 else None
            if pid is None:
                continue
            red, green, blue = (_whole(x) for x in parts[1:4])
            if None in (red, green, blue) or max(red, green, blue) > 255:
                # One damaged row costs that province, not the whole map.
                bad_rows += 1
                continue
            colours[bytes((blue, green, red))] = pid
            ptype = parts[4].strip()
            if ptype == 'land':
                land.add(pid)
            elif ptype in ('sea', 'lake'):
                self.sea.add(pid)
                if ptype == 'sea':
                    ocean.add(pid)
        for path in sorted((self.game_dir / 'history' / 'states').glob('*.txt')):
            for sid, provinces, impassable in _areas(path.read_text(encoding='utf-8-sig', errors='replace')):
                if impassable:
                    self.impassable.add(sid)
                for p in provinces:
                    # A province listed twice belongs to the state read last, in both maps.
                    before = self.state_of.get(p)
                    if before is not None and before != sid and p in self.provinces_of.get(before, ()):
                        self.provinces_of[before].remove(p)
                    self.state_of[p] = sid
                    if p not in self.provinces_of.setdefault(sid, []):
                        self.provinces_of[sid].append(p)
        for path in sorted((map_dir / 'strategicregions').glob('*.txt')):
            for rid, provinces, _ in _areas(path.read_text(encoding='utf-8-sig', errors='replace')):
                for p in provinces:
                    self.region_of[p] = rid
        if not colours:
            self.reason = 'map/definition.csv lists no province'
            return
        if not self.state_of:
            self.reason = 'history/states assigns no province to a state'
            return
        bitmap = _bitmap(map_dir / 'provinces.bmp')
        if isinstance(bitmap, str):
            self.reason = bitmap
            return
        pairs, unknown = _province_pairs(bitmap, colours)
        bitmap = None
        if pairs is None:
            self.reason = (f'provinces.bmp is not the province map of definition.csv: more than '
                           f'{MAX_UNKNOWN_BORDER_PIXELS:,} border pixels have a colour that is no province')
            return
        if unknown and not pairs:
            # Zero links would read as "no border anywhere"; the two files do not belong together.
            self.reason = 'the colours in provinces.bmp match no province in definition.csv'
            return
        provinces = set()
        for pa, pb in pairs:
            if pa in land and pb in land:
                provinces.add((pa, pb))
            elif pa in ocean and pb in ocean:
                self.sea_links.setdefault(pa, set()).add(pb)
                self.sea_links.setdefault(pb, set()).add(pa)
            elif pa in land and pb in ocean:
                self.coastal_sea.setdefault(pa, set()).add(pb)
            elif pb in land and pa in ocean:
                self.coastal_sea.setdefault(pb, set()).add(pa)
        # Seen before adjacencies.csv takes impassable borders out: a map whose only land borders are impassable is still a map.
        land_borders = any(a in self.state_of and b in self.state_of for a, b in provinces)
        straits = set()
        adjacencies = map_dir / 'adjacencies.csv'
        if adjacencies.is_file():
            # Every row counts, with or without a header line (a header has no numeric ids).
            for line in adjacencies.read_text(encoding='latin-1').splitlines():
                parts = line.split(';')
                if len(parts) < 3 or _whole(parts[0]) is None or _whole(parts[1]) is None:
                    continue
                a, b = sorted((_whole(parts[0]), _whole(parts[1])))
                kind = parts[2].strip()
                rule = parts[8].strip() if len(parts) > 8 else ''
                if kind == 'impassable':
                    provinces.discard((a, b))
                elif kind == 'sea' and a in land and b in land:
                    straits.add((a, b))
                if rule and a in ocean and b in ocean:
                    self.strait_sea_edges[(a, b)] = rule
                    self.strait_edges_by_rule.setdefault(rule, []).append((a, b))
                    self.sea_links.setdefault(a, set()).add(b)
                    self.sea_links.setdefault(b, set()).add(a)
        else:
            self.notes.append('map/adjacencies.csv is missing: impassable province borders are counted as passable and strait crossings are unknown')
        adjacent = {}
        for kind, source in (('strait', straits), ('land', provinces)):
            for a, b in source:
                sa, sb = self.state_of.get(a), self.state_of.get(b)
                if sa is None or sb is None:
                    continue
                self.links.append((a, b, kind))
                if sa not in self.impassable and sb not in self.impassable:
                    self.crossable_links.append((a, b, kind))
                    adjacent.setdefault(a, set()).add(b)
                    adjacent.setdefault(b, set()).add(a)
                if sa == sb:
                    continue
                if sa in self.impassable or sb in self.impassable:
                    self.blocked.setdefault(sa, set()).add(sb)
                    self.blocked.setdefault(sb, set()).add(sa)
                    continue
                self.neighbours.setdefault(sa, {})[sb] = kind
                self.neighbours.setdefault(sb, {})[sa] = kind
        if not self.links and not land_borders:
            # No link at all is a picture that is not this map (one colour, sea only), not a world
            # without borders: every border answer would be a confident "no".
            self.reason = 'provinces.bmp shows no border between two land provinces that belong to states'
            return
        if bad_rows:
            self.notes.append(f'map/definition.csv: {bad_rows} province row(s) skipped (a colour value is not a whole number from 0 to 255); borders of those provinces are missing')
        if unknown:
            self.notes.append(f'map/provinces.bmp: {unknown} border pixel(s) have a colour that is no province in map/definition.csv; borders there are missing')
        # Province adjacency over crossable links only. Intelligence.province_links() reads
        # this cache, so supply and rail steps never run through impassable states.
        self._padj = adjacent
        self._available = True


@fresh_cache(_map_sources, keep=lambda m: m is None or m.available or not m.transient, maxsize=2)
def map_data(game_dir: Path | None):
    if game_dir is None:
        return None
    m = MapData(game_dir)
    _LATEST[Path(game_dir)] = m
    for old in list(_LATEST)[:-2]:
        _LATEST.pop(old, None)
    return m


def map_status(game_dir: Path | None):
    """The state of the map read last for this game folder, for the server status. It reads
    nothing: a map that no tool has needed yet is reported as not read."""
    if game_dir is None:
        return None
    m = _LATEST.get(Path(game_dir))
    return m.status() if m is not None else dict(read=False, note='The map is read together with the first save.')
