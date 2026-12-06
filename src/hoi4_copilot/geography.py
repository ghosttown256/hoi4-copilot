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
RELOAD = threading.Lock()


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
    stride = (width * 3 + 3) & ~3
    if offset + stride * height > len(data):
        return 'provinces.bmp is truncated (fewer pixel rows than its header announces)'
    return data, offset, width, height, stride


def _colour_pairs(path: Path):
    """Unordered pairs of distinct pixel colours (raw 3-byte BGR) that share an edge;
    None when the file is not a usable bitmap (`_bitmap` gives the reason)."""
    bitmap = _bitmap(path)
    if isinstance(bitmap, str):
        return None
    data, offset, width, height, stride = bitmap
    n = width * 3
    pairs = set()
    add = pairs.add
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
                        add((a, b) if a < b else (b, a))
        previous = row
    return pairs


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
        except (OSError, ValueError, struct.error) as ex:
            self.reason = f'map files unreadable: {type(ex).__name__}'
            self.transient = True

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
        colours = {}
        land = set()
        ocean = set()
        for line in (map_dir / 'definition.csv').read_text(encoding='latin-1').splitlines():
            parts = line.split(';')
            if len(parts) < 5 or not parts[0].strip().isdigit():
                continue
            pid = int(parts[0])
            colours[bytes((int(parts[3]), int(parts[2]), int(parts[1])))] = pid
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
        if not colours or not self.state_of:
            self.reason = 'definition.csv or history/states is empty'
            return
        pairs = _colour_pairs(map_dir / 'provinces.bmp')
        if pairs is None:
            problem = _bitmap(map_dir / 'provinces.bmp')
            self.reason = problem if isinstance(problem, str) else 'provinces.bmp could not be read'
            return
        if pairs and not any(a in colours and b in colours for a, b in pairs):
            # Zero links would read as "no border anywhere"; the two files do not belong together.
            self.reason = 'the colours in provinces.bmp match no province in definition.csv'
            return
        provinces = set()
        for a, b in pairs:
            pa, pb = colours.get(a), colours.get(b)
            if pa in land and pb in land:
                provinces.add((pa, pb) if pa < pb else (pb, pa))
            elif pa in ocean and pb in ocean:
                self.sea_links.setdefault(pa, set()).add(pb)
                self.sea_links.setdefault(pb, set()).add(pa)
            elif pa in land and pb in ocean:
                self.coastal_sea.setdefault(pa, set()).add(pb)
            elif pb in land and pa in ocean:
                self.coastal_sea.setdefault(pb, set()).add(pa)
        straits = set()
        adjacencies = map_dir / 'adjacencies.csv'
        if adjacencies.is_file():
            # Every row counts, with or without a header line (a header has no numeric ids).
            for line in adjacencies.read_text(encoding='latin-1').splitlines():
                parts = line.split(';')
                if len(parts) < 3 or not parts[0].strip().isdigit() or not parts[1].strip().isdigit():
                    continue
                a, b = sorted((int(parts[0]), int(parts[1])))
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
        # Province adjacency over crossable links only. Intelligence.province_links() reads
        # this cache, so supply and rail steps never run through impassable states.
        self._padj = adjacent
        self._available = True


@fresh_cache(_map_sources, keep=lambda m: m is None or m.available or not m.transient, maxsize=2)
def map_data(game_dir: Path | None):
    return MapData(game_dir) if game_dir is not None else None
