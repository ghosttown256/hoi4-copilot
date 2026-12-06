# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Read-only lookups in the installed game (never the save).

The game's own script files are the authoritative rules for the installed version
and DLC: decisions, national focuses, ideas/spirits and technologies, plus their
English localisation. Nothing here writes; a missing installation is reported,
never guessed around.
"""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
import re
import threading

from .clausewitz import STRUCTURE, Block, parse
from .errors import CopilotError

STATE_KEY = re.compile(r'STATE_(\d+)\Z')
# A localisation value ends at its closing quote (escapes respected); a trailing comment may
# hold quotes of its own. Lines with unescaped inner quotes fall back to the greedy form.
# The version number and the blank before the quote are both optional (`KEY:0"text"`, `KEY:"text"`).
LOC_STRICT = re.compile(r'^\s*([A-Za-z0-9_.\-]+):\d*\s*"([^"\\]*(?:\\.[^"\\]*)*)"\s*(?:#.*)?$')
LOC_LINE = re.compile(r'^\s*([A-Za-z0-9_.\-]+):\d*\s*"(.*)"\s*(?:#.*)?$')
MAX_FILE_BYTES = 8 * 1024 * 1024
KINDS = ('decision', 'decision_category', 'focus', 'idea', 'technology', 'event', 'character', 'grand_doctrine', 'subdoctrine', 'doctrine_track', 'adjacency_rule', 'occupation_law', 'compliance_modifier', 'building', 'state_category', 'special_project', 'scripted_trigger', 'scripted_effect', 'game_definition', 'documentation', 'define', 'wiki')
# Helpers other definitions call by name, every other definition in common/ and the game's own
# documentation: searched after the definitions a player sees.
SECONDARY_KINDS = ('scripted_trigger', 'scripted_effect', 'game_definition', 'documentation')
# Searched only when asked for by kind: engine constants are terse and numerous; the wiki is old.
ON_REQUEST_KINDS = ('define', 'wiki')
# common/ folders (with subfolders) indexed as kind game_definition. AI weights, name lists, interface
# and map-mode script are left out: they are not rules a player can act on.
GENERIC_DIRS = ('military_industrial_organization', 'dynamic_modifiers', 'on_actions', 'factions', 'raids', 'peace_conference',
                'operations', 'operation_phases', 'unit_leader', 'bop', 'game_rules', 'opinion_modifiers', 'technology_sharing',
                'abilities', 'script_constants', 'resistance_activity', 'intelligence_agency_upgrades', 'intelligence_agencies',
                'equipment_groups', 'scientist_traits', 'continuous_focus', 'terrain', 'strategic_locations', 'resources',
                'modifier_definitions', 'ideologies', 'wargoals', 'scripted_diplomatic_actions', 'timed_activities', 'medals',
                'unit_medals', 'autonomous_states', 'difficulty_settings', 'units', 'country_leader', 'idea_tags',
                'special_projects/prototype_rewards', 'special_projects/specialization', 'special_projects/project_tags')
# Effects worth naming when a focus only matters for what it opens (American Institute of Sciences: a research slot).
FOCUS_GIVES = {'add_research_slot': 'research slot', 'add_tech_bonus': 'research bonus', 'add_doctrine_cost_reduction': 'doctrine discount',
               'create_wargoal': 'wargoal', 'add_building_construction': 'buildings', 'add_extra_state_shared_building_slots': 'building slots',
               'add_state_core': 'cores', 'add_core_of': 'cores', 'annex_country': 'annexation', 'set_autonomy': 'subject', 'puppet': 'subject'}
FOCUS_NEXT = 6
GENERIC_SKIP = re.compile(r'(^|/)(names[^/]*|codenames[^/]*|ai_[^/]*)(/|$)')
# Containers whose children are the definitions (equipments = { infantry_equipment = { … } }).
CONTAINERS = {'equipments', 'duplicate_archetypes', 'sub_units', 'equipment_modules', 'on_actions', 'ideologies', 'abilities',
              'opinion_modifiers', 'leader_traits', 'unit_medals', 'medals', 'resources', 'equipment_group',
              'continuous_focus_palette', 'categories', 'branch_intelligence', 'branch_defense',
              'branch_operation', 'branch_operative', 'branch_crypto', 'idea_categories'}
# Blocks that all share one key and carry their name in `id` (autonomy_state = { id = autonomy_puppet … }).
ID_NAMED = {'technology_sharing_group', 'autonomy_state'}
# Rule blocks that sit inside a definition and never name one: a block that holds any of them is a
# definition itself, not a wrapper around definitions.
RULE_BLOCKS = {'allowed', 'available', 'visible', 'enable', 'trigger', 'remove_trigger', 'cancel_trigger', 'effect', 'modifier',
               'ai_will_do', 'on_add', 'on_remove', 'complete_effect', 'remove_effect', 'initial_trait', 'trait', 'equipment_bonus'}
DOCTRINE_KINDS = ('grand_doctrine', 'subdoctrine', 'doctrine_track')
# Keys of doctrine definitions that are structure/presentation, not effects.
DOCTRINE_META = {'visible', 'track', 'tracks', 'folder', 'name', 'description', 'icon', 'xp_cost', 'xp_type', 'available', 'ai_will_do', 'rewards', 'milestones', 'background', 'icon_frame', 'mastery'}
# A table of constants (NCountry = {), at any indentation. A constant is written in capitals
# (NAVAL_MISSION_COEFS = {), a table name has small letters; NAI is the one exception.
DEFINE_TABLE = re.compile(r'^\s*(N[A-Za-z_]*[a-z][A-Za-z_]*|NAI)\s*=\s*\{')
# The value runs to the end of the line and is trimmed afterwards: a lazy group in front of
# `\s*$` re-scans every run of blanks and takes quadratic time on one long line.
DEFINE_LINE = re.compile(r'^\s*([A-Z][A-Z0-9_]*)\s*=\s*(.*)')
DEFINE_CHARS = 1000
# Presentation/AI keys of a definition itself (its top level only): they cost tokens without
# changing the rules a player sees. Prices and rules (custom_cost_trigger, allowed_civil_war,
# cancel_if_not_visible) are not presentation and stay.
PRUNE = {'ai_will_do', 'icon', 'picture', 'x', 'y', 'relative_position_id', 'search_filters', 'ai_strategy', 'log', 'priority', 'ai_hint_pp_cost', 'sprite', 'dynamic', 'offset', 'position', 'name', 'cost_text'}
# Dropped at any depth: AI weights and debug log lines. Everything else inside a trigger or
# an effect is a rule (`name`, `x`, `priority` are real arguments there).
PRUNE_DEEP = {'ai_will_do', 'log'}
# Possessive (`*+`, `++`): whitespace and comments are consumed whole and never given back.
# The plain form backtracks exponentially on comment banners such as `##########` in game
# files; nothing that follows can start with whitespace or `#`, so
# giving back is never needed for a match.
_WS = r'(?:\s++|#[^\r\n]*+)*+'
# Every way a nested block can fail to parse once its file passed the top-level pass: a lone
# `!`, an operator where a key or a value is expected (after `{`/`}`, after another operator,
# after `key = value`), a number too large to be finite. A hit only means "walk this
# definition to be sure"; no hit means it parses. Both start with a character set and use
# look-behind for the cases, so the search skips ahead to the few characters that matter.
SUSPECT = re.compile(r'[!=<>{}](?:(?<=!)(?!=)|(?<=[{}])' + _WS + r'(?:[=<>]|!=)|(?<=[=<>!])=?+' + _WS + r'[=<>!}]'
                     r'|(?<=[=<>])' + _WS + r'(?:"[^"\\]*+(?:\\.[^"\\]*+)*+"|[^\s{}=<>!#"]++)' + _WS + r'(?:[=<>]|!=))')
SUSPECT_NUMBER = re.compile(r'[eE](?<=[\d.][eE])[+-]?\d{3}|\d{300}')
# A file can name a value once (`@pp = 75`) and use the name (`cost = @pp`). One pass over
# quoted strings, comments and @names; a name counts only at the start of a token.
CONSTANT = re.compile(r'"(?:[^"\\]++|\\.)*+"|#[^\r\n]*+|(?<![^\s=<>{}])(@\w++)([ \t]*+=(?!=)[ \t]*+("[^"\r\n]*+"|[^\s#{}=<>"]++))?')
REPAIRED = 'damaged and repaired while reading'


def find_game_dir(candidates):
    for path in candidates:
        if path and (Path(path) / 'localisation').is_dir():
            return Path(path)
    return None


def _read(path: Path, skipped=None):
    """The file's text, or None when it is missing, unreadable or over the size cap;
    an unreadable or oversized file is recorded in `skipped` (path, reason)."""
    try:
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            if skipped is not None:
                skipped.append((path, f'larger than {MAX_FILE_BYTES // (1024 * 1024)} MiB ({size // (1024 * 1024)} MiB)'))
            return None
        return path.read_text(encoding='utf-8-sig', errors='replace')
    except FileNotFoundError:
        return None
    except OSError as ex:
        if skipped is not None:
            skipped.append((path, f'unreadable ({type(ex).__name__})'))
        return None


def file_stamp(paths):
    """Cheap identity of the files a loader reads (size and modification time each), so a
    patched, added or removed game file is noticed without re-reading anything."""
    out = []
    for path in paths:
        try:
            st = path.stat()
            out.append((str(path), st.st_size, st.st_mtime_ns, st.st_ctime_ns))
        except OSError:
            out.append((str(path), None))
    return tuple(out)


def fresh_cache(sources, keep=lambda value: True, maxsize=4):
    """Cache one loaded value per game folder for as long as its source files are unchanged.
    `sources(game_dir)` lists the files the loader reads; values `keep` rejects (a failed
    load) are returned but never kept."""
    def wrap(build):
        store = OrderedDict()
        lock = threading.Lock()

        def get(game_dir):
            if game_dir is None:
                return build(None)
            key = Path(game_dir)
            stamp = file_stamp(sources(key))
            with lock:
                hit = store.get(key)
                if hit is not None and hit[0] == stamp:
                    store.move_to_end(key)
                    return hit[1]
            value = build(key)
            with lock:
                if keep(value):
                    store[key] = (stamp, value)
                    while len(store) > maxsize:
                        store.popitem(last=False)
                else:
                    store.pop(key, None)
            return value

        def cache_clear():
            with lock:
                store.clear()
        get.cache_clear = cache_clear
        get.__doc__, get.__name__ = build.__doc__, build.__name__
        return get
    return wrap


def loc_entry(line):
    """(key, raw value) of one localisation line, or None."""
    m = LOC_STRICT.match(line) or LOC_LINE.match(line)
    return (m.group(1), m.group(2)) if m else None


def _loc_files(game_dir: Path, pattern='*_l_english.yml'):
    root = Path(game_dir) / 'localisation' / 'english'
    return sorted(root.glob(pattern)) + sorted(root.glob('replace/**/' + pattern))


@fresh_cache(lambda game_dir: _loc_files(game_dir, '*state_names*_l_english.yml'))
def state_names(game_dir: Path | None) -> dict[int, str]:
    if game_dir is None:
        return {}
    names = {}
    for path in _loc_files(game_dir, '*state_names*_l_english.yml'):
        for line in (_read(path) or '').splitlines():
            hit = loc_entry(line)
            m = STATE_KEY.match(hit[0]) if hit else None
            if m:
                names[int(m.group(1))] = clean(hit[1])
    return names


def resolve_constants(text: str) -> str:
    """Game script with every use of a file constant replaced by its value (`@pp = 75` …
    `cost = @pp` reads `cost = 75`), so a price or a research cost written through a name is a
    number like any other. A name the file has not defined by then stays as written."""
    if '@' not in text:
        return text
    values, out, last = {}, [], 0
    for m in CONSTANT.finditer(text):
        name = m.group(1)
        if name is None:
            continue  # a quoted string or a comment
        if m.group(2):
            value = m.group(3)
            values[name] = values.get(value, value)
        elif name in values:
            out.append(text[last:m.start()])
            out.append(values[name])
            last = m.end()
    if not out:
        return text
    out.append(text[last:])
    return ''.join(out)


def lenient_parse(text: str, repairs: list | None = None) -> Block:
    """Parse game script the way the engine tolerates it: stray closing braces are
    dropped and unclosed blocks are closed at end of file. What had to be repaired is
    appended to `repairs`: a repair can move or lose the definitions after the damage,
    so the caller has to be able to say that the file was not read as written."""
    text = resolve_constants(text)
    try:
        return parse(text)
    except CopilotError:
        pass
    out = []; depth = 0; last = 0
    stray = quotes = 0
    for m in STRUCTURE.finditer(text):
        if m.start() < last:
            continue  # inside the removed remainder of an unterminated-quote line
        tok = m.group()
        if tok == '{':
            depth += 1
        elif tok == '}':
            if depth == 0:
                out.append(text[last:m.start()]); last = m.end(); stray += 1; continue
            depth -= 1
        elif tok == '"':
            # Unterminated quote: cut the line's remainder.
            end = text.find('\n', m.start())
            out.append(text[last:m.start()]); last = end if end >= 0 else len(text); quotes += 1
    out.append(text[last:])
    root = parse(''.join(out) + '\n' + '}' * depth)
    if repairs is not None:
        for n, one, many in ((stray, 'stray closing brace dropped', 'stray closing braces dropped'),
                             (quotes, 'line cut after an unpaired quote', 'lines cut after an unpaired quote'),
                             (depth, 'block closed at the end of the file', 'blocks closed at the end of the file')):
            if n:
                repairs.append(f'{n} {one if n == 1 else many}')
    return root


def parse_problem(ex) -> str:
    """What is wrong with a game file, from a parser error. The parser is the save parser and
    words its errors for a save ("Save contains …", "wait for the game to finish saving");
    a game file is not a save and saving again never repairs it."""
    text = re.sub(r'^Save contains\s+', '', str(getattr(ex, 'message', '') or ex)).rstrip('.')
    return text if text and 'sav' not in text.lower() else 'a syntax error'


# A colour code is § and one character of any kind (§Y, §0, the closing §!).
CLEAN_LOC = re.compile(r'§.|£[A-Za-z0-9_|]+')


def clean(text):
    return CLEAN_LOC.sub('', text).replace('\\n', ' ').replace('\\"', '"').strip() if text else text


def _walk(block):
    for e in block.entries():
        if isinstance(e.value, Block):
            _walk(e.value)


def suspicious(text, start=0, end=None):
    """True when text[start:end] holds something a nested block could fail on."""
    start, end = max(0, start), len(text) if end is None else min(len(text), end)
    return SUSPECT.search(text, start, end) is not None or SUSPECT_NUMBER.search(text, start, end) is not None


def sound(block: Block) -> bool:
    """True when the block and everything nested in it parses. Blocks parse lazily, so a
    typo deep inside one definition would otherwise surface later, in an unrelated tool."""
    if not suspicious(block.text, block.start - 1, block.end + 1):
        return True
    try:
        _walk(block)
    except (CopilotError, RecursionError, ValueError):
        return False
    return True


def _lua_comment(line):
    """(code, comment) of one Lua line; `--` inside a quoted string is not a comment."""
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == '\\':
                i += 1
            elif ch == quote:
                quote = None
        elif ch in '"\'':
            quote = ch
        elif line.startswith('--', i):
            return line[:i], line[i + 2:].strip()
        i += 1
    return line, ''


def lua_arithmetic(code):
    """The result of a Lua expression made of plain numbers and + - * / ("0.5 * 2"), written the
    way Lua prints a number; None for a single number and for everything else. A reader that
    takes the first number of such a line would answer 0.5 where the game uses 1."""
    if not re.fullmatch(r'[-+*/()\s.0-9eE]+', code) or not re.search(r'[0-9.)]\s*[-+*/]', code):
        return None
    import ast

    def result(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            x = result(node.operand)
            return None if x is None else (-x if isinstance(node.op, ast.USub) else x)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            x, y = result(node.left), result(node.right)
            if x is None or y is None:
                return None
            if isinstance(node.op, ast.Div):
                return x / y if y else None
            return x + y if isinstance(node.op, ast.Add) else x - y if isinstance(node.op, ast.Sub) else x * y
        return None  # ** and // are Python, not Lua
    try:
        x = result(ast.parse(code.strip(), mode='eval').body)
    except (SyntaxError, ValueError, OverflowError, RecursionError, MemoryError):
        return None
    return None if x is None or x != x or x in (float('inf'), float('-inf')) else '%.14g' % x


def cut(text, limit):
    """(text shortened at a line or token boundary, whether anything was dropped)."""
    if len(text) <= limit:
        return text, False
    head = text[:limit + 1]
    at = head.rfind('\n')
    if at < limit // 2:
        at = max(at, head.rfind(' '))
    return (text[:at] if at > 0 else text[:limit]).rstrip(), True


def put(row, field, text, limit):
    """Set row[field], shortened to `limit`; a cut is flagged as <field>_truncated."""
    row[field], dropped = cut(text, limit)
    if dropped:
        row[field + '_truncated'] = True
    return row


COMMON_DIRS = ('decisions', 'decisions/categories', 'national_focus', 'ideas', 'technologies', 'characters', 'doctrines/grand_doctrines', 'doctrines/tracks',
               'occupation_laws', 'resistance_compliance_modifiers', 'buildings', 'state_category',
               'special_projects/projects', 'scripted_triggers', 'scripted_effects', 'modifiers', 'country_leader')


def _generic_files(game_dir: Path):
    common = Path(game_dir) / 'common'
    out = []
    for sub in GENERIC_DIRS:
        for p in sorted((common / sub).rglob('*.txt')):
            if not GENERIC_SKIP.search(p.relative_to(common).as_posix()):
                out.append(p)
    return out


def _doc_files(game_dir: Path):
    return sorted((Path(game_dir) / 'documentation').glob('*.md'))


def _game_sources(game_dir: Path):
    """Every file GameData reads, for the cache stamp."""
    common = Path(game_dir) / 'common'
    files = [p for sub in COMMON_DIRS for p in sorted((common / sub).glob('*.txt'))]
    files += sorted((common / 'doctrines' / 'subdoctrines').glob('*/*.txt'))
    files += sorted((Path(game_dir) / 'events').glob('*.txt'))
    files += [common / 'defines' / '00_defines.lua', Path(game_dir) / 'map' / 'adjacency_rules.txt']
    files += _generic_files(game_dir) + _doc_files(game_dir)
    files += _loc_files(game_dir)
    for folder in DLC_DIRS:
        files += sorted((Path(game_dir) / folder).glob('*/*.dlc'))
    # Read outside common/: character templates, state resources and the wiki copy.
    files += _history_files(game_dir, 'general') + _history_files(game_dir, 'states') + _wiki_files(game_dir)
    return files


def _history_files(game_dir: Path, sub):
    return sorted((Path(game_dir) / 'history' / sub).glob('*.txt'))


def _wiki_files(game_dir: Path):
    # Article pages only: Category:, File: and Special: pages (%3A in the name) are never read.
    return [p for p in sorted((Path(game_dir) / 'wiki').glob('*.html')) if '%3A' not in p.name]


DLC_DIRS = ('dlc', 'integrated_dlc')
EFFECT_TOOLTIP_NOTE = ('effect_tooltip = { … } only shows text in the tooltip; it changes nothing. What really happens is '
                       'elsewhere: search the variable or flag it names with match="text" to find where it is set and used.')
EVENT_SCOPES = ('In an event ROOT is the country receiving it and FROM the country that sent it. sent_by says what sends it and '
                'to which scope: sent_to FROM means back to the sender of that event, so follow the chain one event at a time. '
                'The game settles FROM while it runs; when an in-game tooltip names another country than this reading, the tooltip '
                'is right.')
WIKI_WARNING = ('From the wiki copy inside the game folder, written in 2016 before release: often wrong for the installed '
                'version. Prefer the game files (any other kind) and say when an answer rests on this page.')
TAG_PREFIX = re.compile(r'[A-Z][A-Z0-9]{2}_')
UNSET = object()
CHARACTER_ROLES = ('country_leader', 'advisor', 'corps_commander', 'field_marshal', 'navy_leader', 'scientist')


class Definitions(dict):
    """{key: record} of one kind of definition. The folders indexed as game_definition share one
    set of keys, and the game uses some keys twice (a peace action category and a peace cost
    modifier are both `belonged_to_someone_else`). The first record stays under its key, so
    `defs[key]` and `defs.get(key)` answer as a plain dict does; every later record of that key
    is kept in `more`, and items() yields those as well, so a lookup or a text search over the
    kind sees each definition with its own folder and file."""

    def __init__(self):
        super().__init__()
        self.more = {}

    def add(self, key, record):
        if key in self:
            self.more.setdefault(key, []).append(record)
        else:
            self[key] = record

    def all(self, key):
        return ([self[key]] if key in self else []) + self.more.get(key, [])

    def items(self):
        yield from super().items()
        for key, records in self.more.items():
            for record in records:
                yield key, record


class GameData:
    def __init__(self, game_dir: Path):
        self.game_dir = Path(game_dir)
        self._loc = None
        self._index = None
        # Game files and definitions that could not be used: dict(file, reason[, key]).
        # A lookup that finds nothing says so instead of looking like "does not exist".
        self.skipped: list[dict] = []

    def _rel(self, path):
        """The path inside the game folder, with forward slashes on every system: it is shown
        to the model and matched against the `category` filter, which is written with slashes."""
        try:
            return Path(path).relative_to(self.game_dir).as_posix()
        except ValueError:
            return Path(path).as_posix()

    def _skip(self, path, reason, key=None):
        row = dict(file=self._rel(path), reason=reason)
        if key is not None:
            row['key'] = str(key)
        if row not in self.skipped:
            self.skipped.append(row)

    def _text(self, path):
        problems = []
        text = _read(path, problems)
        for p, reason in problems:
            self._skip(p, reason)
        return text

    def _parse(self, path):
        """The parsed top level of one game script file, or None when it is missing, unreadable
        or cannot be parsed. Whatever was not read as written is recorded in `skipped`."""
        text = self._text(path)
        if text is None:
            return None
        repairs = []
        try:
            root = lenient_parse(text, repairs)
        except CopilotError as ex:
            self._skip(path, f'the file cannot be parsed ({parse_problem(ex)})')
            return None
        if repairs:
            self._skip(path, f'{REPAIRED} ({", ".join(repairs)}): definitions after the damage may be missing or attached to the wrong block')
        return root

    def _sound_children(self, top, path, label=None):
        """(key, block) of the child blocks of `top` that parse all the way down. Blocks parse
        lazily, so a reader that hands out a block with a typo inside fails later, in whichever
        tool reads that block; the ones left out are recorded, as the index records them."""
        try:
            children = top.children()
        except CopilotError:
            self._skip(path, 'a block in this file cannot be parsed', label)
            return []
        out = []
        for key, block in children:
            if sound(block):
                out.append((key, block))
            else:
                self._skip(path, 'a definition in this file cannot be parsed', key)
        return out

    def skipped_report(self, limit=5):
        """What was left out of the index, for status and for lookups without a hit."""
        self.index()
        self.localisation()
        if not self.skipped:
            return None
        # What could not be read at all comes first; a file that was read after a repair is the lesser problem.
        rows = sorted(self.skipped, key=lambda row: row['reason'].startswith(REPAIRED))
        repaired = sum(row['reason'].startswith(REPAIRED) for row in rows)
        out = dict(count=len(rows), items=rows[:limit],
                   note='These game files or definitions could not be read and are missing from lookups and rule checks.'
                        + (' A repaired file was read, but definitions after its damage can be missing or misplaced.' if repaired else ''))
        if repaired:
            out['repaired_count'] = repaired
        return out

    def localisation(self) -> dict[str, str]:
        if self._loc is None:
            loc = {}
            for path in _loc_files(self.game_dir):
                for line in (self._text(path) or '').splitlines():
                    hit = loc_entry(line)
                    if hit:
                        loc[hit[0]] = hit[1]
            self._loc = loc
        return self._loc

    def _files(self, sub):
        return sorted((self.game_dir / 'common' / sub).glob('*.txt'))

    def display_name(self, kind, key, rec):
        # Doctrines, adjacency rules, characters and events name themselves through a field
        # (`name = LOC_KEY`, an event's `title`).
        if (kind in DOCTRINE_KINDS or kind in ('adjacency_rule', 'character', 'event')) and rec.get('name_key'):
            loc = self.name(rec['name_key']) or (self.name(key) if kind == 'character' else None)
            if loc:
                return loc
            nk = rec['name_key']
            if kind == 'character' and isinstance(nk, str) and nk != key and ' ' in nk:
                return nk
            return key
        if kind == 'idea' and not self.name(key) and rec.get('name_key'):
            # An idea can borrow another's text (idea_RAJ_pmc_2 = { name = idea_RAJ_pmc }: "Private Military Complex").
            return self.name(rec['name_key'])
        if kind == 'game_definition' and rec.get('name_key'):
            return self.name(rec['name_key']) or self.name(key)
        return self.name(key)

    def equipment_costs(self, keys):
        """Production cost and strategic resources of equipment, hulls and modules (common/units/equipment), each from
        its own definition or else its archetype: [{key, name, short_name, build_cost_ic, resources}]."""
        defs = self.index()['game_definition']
        out = []
        for key in keys:
            if not isinstance(key, str):
                continue
            rec = defs.get(key)
            b = rec.get('block') if rec else None
            if not isinstance(b, Block):
                continue
            arch = defs.get(b.get('archetype')) if isinstance(b.get('archetype'), str) else None
            ab = arch.get('block') if arch and isinstance(arch.get('block'), Block) else None
            cost = b.get('build_cost_ic', ab.get('build_cost_ic') if ab is not None else None)
            res = b.block('resources') if b.block('resources') is not None else (ab.block('resources') if ab is not None else None)
            row = dict(key=key, name=self.name(key) or key)
            if self.name(key + '_short'):
                row['short_name'] = self.name(key + '_short')
            if isinstance(cost, (int, float)) and not isinstance(cost, bool):
                row['build_cost_ic'] = cost
            if res is not None:
                row['resources'] = {k: v for k, v in res.scalars().items() if isinstance(v, (int, float))}
            out.append(row)
        return out

    def idea_name(self, key):
        """The in-game name of an idea or national spirit, following its `name = LOC_KEY` field when the key has no text."""
        rec = self.index()['idea'].get(key)
        return self.display_name('idea', key, rec) if rec is not None else self.name(key)

    def index(self):
        if self._index is not None:
            return self._index
        idx = {k: Definitions() for k in KINDS}
        if not (self.game_dir / 'common').is_dir():
            self._skip(self.game_dir / 'common', 'this folder is missing, so no game rules can be read from the game folder')

        screened = {}

        def usable(block, path, key=None):
            # A definition with a typo anywhere inside is left out and reported, so it
            # cannot fail later inside an unrelated tool. A file is screened once; only
            # a file with something suspicious has its definitions checked one by one.
            # The text is kept next to its verdict: an id is unique only among live
            # objects, and the text of a file from which nothing is kept is freed.
            text = block.text
            flagged = screened.get(id(text))
            if flagged is None:
                flagged = screened[id(text)] = (text, suspicious(text))
            if not flagged[1] or sound(block):
                return True
            self._skip(path, 'a definition in this file cannot be parsed', key)
            return False

        def kids(block, path, key=None):
            # Child blocks of a container (category, `ideas = { }`, a focus tree); a malformed
            # container is skipped and reported (None).
            if block is None:
                return []
            try:
                return block.children()
            except CopilotError:
                self._skip(path, 'a block in this file cannot be parsed', key)
                return None

        def add(kind, key, block, path, extra=None, **fixed):
            # `key` is the definition's name, or a function that reads it from the block
            # (a focus `id`), called only once the block is known to parse: reading a field
            # parses the block, and a typo in it must end as a skipped definition, not as an
            # error out of the index.
            if not usable(block, path, key if isinstance(key, str) else fixed.get('tree')):
                return
            if callable(key):
                key = key(block)
            if not isinstance(key, str) or key.startswith('@'):
                return
            defs = idx[kind]
            # A key defined again is the same definition in a later file, except among the
            # common/ folders that share the kind game_definition: there it is another definition.
            if key not in defs or kind == 'game_definition':
                defs.add(key, dict(block=block, file=self._rel(path), **fixed, **(extra(block) if extra else {})))

        def roots(sub):
            for path in self._files(sub):
                root = self._parse(path)
                if root is not None:
                    yield path, root

        def wrapped(root, name, path):
            # The definitions inside every `name = { … }` block of a file. The game reads each
            # such block, not only the first.
            for wrapper in root.blocks(name):
                yield from kids(wrapper, path, name) or []

        def person(key=None):
            # Name and roles of a character or a character template, read once the block is known to parse.
            return lambda b: dict(name_key=b.get('name') if isinstance(b.get('name'), str) else key or b.get('token_base'),
                                  roles=[r for r in CHARACTER_ROLES if b.block(r) is not None] or None)

        for path, root in roots('decisions'):
            for category, cat in root.children():
                for key, block in kids(cat, path, category) or []:
                    add('decision', key, block, path, category=category)
        for path, root in roots('decisions/categories'):
            for key, block in root.children():
                add('decision_category', key, block, path)
        shared_roots = {}
        for path, root in roots('national_focus'):
            for tree_key, tree in root.children():
                if tree_key in ('shared_focus', 'joint_focus'):
                    add('focus', lambda b: b.get('id'), tree, path, tree=tree_key.split('_')[0])
                    continue
                if tree_key != 'focus_tree' or kids(tree, path, 'focus_tree') is None:
                    continue
                tree_id = tree.get('id')
                if isinstance(tree_id, str):
                    shared_roots.setdefault(tree_id, []).extend(x for x in tree.values('shared_focus') if isinstance(x, str))
                for focus in tree.blocks('focus'):
                    add('focus', lambda b: b.get('id'), focus, path, tree=tree_id)
        # A tree pulls in shared focuses with `shared_focus = ROOT_ID`: that focus and every
        # shared focus that depends on it. `trees` lists the trees that offer a shared focus.
        shared = {k: r for k, r in idx['focus'].items() if r['tree'] in ('shared', 'joint')}
        dependants = {}
        for key, rec in shared.items():
            for pre in rec['block'].blocks('prerequisite'):
                for f in pre.values('focus'):
                    dependants.setdefault(f, []).append(key)
        for tree_id, wanted in shared_roots.items():
            seen = set()
            stack = [x for x in wanted if x in shared]
            while stack:
                key = stack.pop()
                if key not in seen:
                    seen.add(key)
                    stack.extend(dependants.get(key, ()))
            for key in seen:
                shared[key].setdefault('trees', []).append(tree_id)
        for path, root in roots('ideas'):
            for category, cat in wrapped(root, 'ideas', path):
                for key, block in kids(cat, path, category) or []:
                    add('idea', key, block, path, lambda b: dict(name_key=b.get('name')) if isinstance(b.get('name'), str) else {}, category=category)
        # Characters (country leaders, advisors, generals): characters = { KEY = { name = … } }.
        for path, root in roots('characters'):
            for key, block in wrapped(root, 'characters', path):
                add('character', key, block, path, person(key))
        # Generic and shared character templates (history/general/*.txt: generate_character = { token_base = … }).
        for path in _history_files(self.game_dir, 'general'):
            root = self._parse(path)
            if root is None:
                continue
            for label, container in [(None, root)] + root.children():
                try:
                    templates = container.blocks('generate_character')
                except CopilotError:
                    self._skip(path, 'a block in this file cannot be parsed', label)
                    continue
                for gc in templates:
                    add('character', lambda b: b.get('token_base'), gc, path, person())
        # Events (events/*.txt): country/news/state/unit leader events by id, named by their title.
        def event_id(b):
            eid = b.get('id')
            return str(eid) if isinstance(eid, (str, int)) else None

        def event_title(b):
            title = b.get('title')
            if title is None and b.block('title') is not None:
                title = b.block('title').get('text')
            return dict(name_key=title if isinstance(title, str) else None)

        for path in sorted((self.game_dir / 'events').glob('*.txt')):
            root = self._parse(path)
            if root is None:
                continue
            for etype, block in root.children():
                # A block without a key (`country_event { … }`, the `=` forgotten) is not an event.
                if isinstance(etype, str) and etype.endswith('_event'):
                    add('event', event_id, block, path, event_title, event_type=etype)
        for path, root in roots('technologies'):
            for key, block in wrapped(root, 'technologies', path):
                add('technology', key, block, path)
        # Technologies point forward only (path = { leads_to_tech = X }); the reverse answers
        # "what must I research first". A technology no other one leads to is a root of its folder.
        for key, rec in idx['technology'].items():
            rec.setdefault('leads_from', [])
        for key, rec in idx['technology'].items():
            for p in rec['block'].blocks('path'):
                target = idx['technology'].get(p.get('leads_to_tech'))
                if target is not None and key not in target['leads_from']:
                    target['leads_from'].append(key)
            # dependencies = { other_tech = 1 }: required as well, written on the technology itself.
            dep = rec['block'].block('dependencies')
            for other in (dep.scalars() if dep is not None else {}):
                if other in idx['technology'] and other not in rec['leads_from']:
                    rec['leads_from'].append(other)
        # Occupation laws, compliance/resistance effects, buildings and state categories:
        # the rules behind "can I build there and what does it yield".
        # 1.19 doctrine system: grand doctrines, tracks and subdoctrines (with rewards).
        for path, root in roots('doctrines/grand_doctrines'):
            for key, block in root.children():
                add('grand_doctrine', key, block, path, lambda b: dict(folder=b.get('folder'), name_key=b.get('name'), desc_key=b.get('description')))
        for path, root in roots('doctrines/tracks'):
            for key, block in root.children():
                add('doctrine_track', key, block, path, lambda b: dict(name_key=b.get('name')))
        for sub in sorted(p.name for p in (self.game_dir / 'common' / 'doctrines' / 'subdoctrines').glob('*') if p.is_dir()):
            for path, root in roots(f'doctrines/subdoctrines/{sub}'):
                for key, block in root.children():
                    add('subdoctrine', key, block, path, lambda b: dict(track=b.get('track'), name_key=b.get('name'), desc_key=b.get('description')), folder=sub)
        # Strait/canal passage rules (map/adjacency_rules.txt), keyed by their name.
        path = self.game_dir / 'map' / 'adjacency_rules.txt'
        root = self._parse(path)
        for b in (root.blocks('adjacency_rule') if root is not None else []):
            add('adjacency_rule', lambda b: b.get('name'), b, path, lambda b: dict(name_key=b.get('name')))
        for path, root in roots('occupation_laws'):
            for key, block in root.children():
                add('occupation_law', key, block, path)
        for path, root in roots('resistance_compliance_modifiers'):
            for key, block in root.children():
                add('compliance_modifier', key, block, path)
        for path, root in roots('buildings'):
            for key, block in wrapped(root, 'buildings', path):
                add('building', key, block, path)
        for path, root in roots('state_category'):
            for key, block in wrapped(root, 'state_categories', path):
                add('state_category', key, block, path)
        # Special projects (1.19 facilities): sp_* = { specialization = … special_project_parent = { … } }.
        # A country can have its own name for a project (USA_sp_naval_nuclear_submarine = "USS Nautilus Program").
        for path, root in roots('special_projects/projects'):
            for key, block in root.children():
                if usable(block, path, key) and block.get('specialization') is not None:
                    add('special_project', key, block, path, lambda b: dict(specialization=b.get('specialization'),
                        parents=[x for x in (b.block('special_project_parent').bare() if b.block('special_project_parent') is not None else []) if isinstance(x, str)] or None))
        if idx['special_project']:
            projects = idx['special_project']
            for loc_key, text in self.localisation().items():
                if len(loc_key) > 4 and loc_key[3] == '_' and loc_key[4:] in projects and TAG_PREFIX.match(loc_key):
                    projects[loc_key[4:]].setdefault('country_names', {})[loc_key[:3]] = clean(text)
        # Scripted triggers and effects: named helpers the other definitions call (congress_high_support_trigger = yes).
        for kind, sub in (('scripted_trigger', 'scripted_triggers'), ('scripted_effect', 'scripted_effects')):
            for path, root in roots(sub):
                for key, block in root.children():
                    if isinstance(block, Block):
                        add(kind, key, block, path)
        # Everything else in common/ that is a rule (MIOs, dynamic modifiers, on_actions, equipment, game rules …).
        # A top-level block is a definition, unless its key is a wrapper whose children are the
        # definitions (sub_units = { infantry = { … } }). A wrapper outside CONTAINERS is told by
        # its shape, never by how few blocks its file holds: it holds nothing but differently
        # named blocks, none of them a rule block such as `allowed` or `modifier`, and it is the
        # only block of its file or the top-level key of several files of its folder. A lone
        # definition (a dynamic modifier, one or two organisations in a country's file) has plain
        # fields, rule blocks or a repeated key such as `trait`, and stays itself.
        # Once a key is a wrapper it is one in every file of its folder, so a file that holds a
        # single definition (common/units/anti-air.txt: sub_units = { anti_air = { … } })
        # indexes anti_air rather than the wrapper.
        def only_named_blocks(block):
            try:
                entries = block.entries()
            except CopilotError:
                return False  # reported when the block is added
            keys = [e.key for e in entries]
            return (len(keys) >= 2 and len(set(keys)) == len(keys) and not RULE_BLOCKS.intersection(keys)
                    and all(isinstance(e.key, str) and isinstance(e.value, Block) for e in entries))

        parsed, seen_in = [], {}
        for path in _generic_files(self.game_dir):
            root = self._parse(path)
            if root is None:
                continue
            folder = path.relative_to(self.game_dir / 'common').parent.as_posix()
            tops = root.children()
            parsed.append((path, folder, tops))
            for key in {k for k, _ in tops}:
                seen_in[(folder, key)] = seen_in.get((folder, key), 0) + 1
        wrappers = {(folder, key) for _, folder, tops in parsed for key, block in tops
                    if isinstance(key, str) and key not in CONTAINERS and key not in ID_NAMED and (len(tops) == 1 or seen_in[(folder, key)] >= 2) and only_named_blocks(block)}
        for path, folder, tops in parsed:
            for key, block in tops:
                if key in ID_NAMED:
                    add('game_definition', lambda b, key=key: b.get('id') if isinstance(b.get('id'), str) else key, block, path,
                        lambda b: {k: v for k, v in (('name_key', b.get('name')), ('desc_key', b.get('desc'))) if isinstance(v, str)},
                        folder=folder, category=key)
                    continue
                inner = kids(block, path, key) if key in CONTAINERS or (folder, key) in wrappers else None
                if not inner:
                    add('game_definition', key, block, path, folder=folder)
                    continue
                if key == 'continuous_focus_palette':
                    # Every continuous focus is written `focus = { id = … }`; the palette's other
                    # blocks (country, position) describe the palette and are not definitions.
                    palette = block.get('id')
                    for ik, ib in inner:
                        if ik == 'focus':
                            add('game_definition', lambda b: b.get('id'), ib, path, folder=folder, category=key,
                                **({'tree': palette} if isinstance(palette, str) else {}))
                    continue
                for ik, ib in inner:
                    prev = next((r for r in idx['game_definition'].all(ik) if r.get('folder') == 'on_actions'), None) if folder == 'on_actions' else None
                    if prev is None:
                        add('game_definition', ik, ib, path, folder=folder, category=key)
                    elif usable(ib, path, ik):
                        # The game runs every file's block of one on_action (on_send_volunteers is in 00_, 07_nsb_,
                        # 12_wuw_ and 13_goe_on_actions); keep them all, not only the first, and name every file.
                        prev['block'] = Block(prev['block'].raw(10 ** 8) + '\n' + ib.raw(10 ** 8))
                        prev['also_in'] = prev.get('also_in', []) + [self._rel(path)]
                        prev['file'] = ', '.join(dict.fromkeys(prev['file'].split(', ') + prev['also_in']))
        # The game's own documentation (documentation/*.md): every trigger, effect, modifier, dynamic
        # variable, console command and script concept with its description.
        for path in _doc_files(self.game_dir):
            text = self._text(path) or ''
            doc = path.stem.replace('_documentation', '')
            scope, head, body = None, None, []

            def flush():
                lines = [x for x in body if x.strip()]
                # A heading whose body is only a list of links is a table of contents, not an entry.
                if head and lines and not all(re.match(r'\s*\*\s*\[[^\]]*\]\(#', x) for x in lines):
                    key = re.sub(r'<[^>]+>', '', head).strip().strip('`')
                    rec = idx['documentation'].get(key)
                    if rec is None:
                        idx['documentation'][key] = dict(text='\n'.join(lines).strip(), file=self._rel(path), doc=doc, scopes=[scope] if scope else [])
                    elif scope and scope not in rec['scopes']:
                        rec['scopes'].append(scope)
            for line in text.splitlines():
                m = re.match(r'(#{2,4})\s+(.*)', line)
                if m:
                    flush()
                    head, body = m.group(2), []
                    sm = re.match(r'.*\bfor scope\s+(\S+)', head)
                    if sm:
                        scope, head = sm.group(1), None
                else:
                    body.append(line)
            flush()
        # Engine constants (common/defines/00_defines.lua): "TABLE.NAME = value -- comment".
        # A value that opens `{` without closing it on the line is a list: its lines
        # (values and their comments) are kept up to the matching `}`.
        path = self.game_dir / 'common' / 'defines' / '00_defines.lua'
        file = self._rel(path)
        table = None
        open_list = None  # (index record, lines so far, brace depth) of an unfinished list
        in_comment = False  # inside a --[[ … ]] block comment, which can span lines
        for line in (self._text(path) or '').splitlines():
            if in_comment:
                end = line.find(']]')
                if end < 0:
                    continue
                line, in_comment = line[end + 2:], False
            m = DEFINE_TABLE.match(line)
            if m:
                table, open_list = m.group(1), None
                continue
            code, comment = _lua_comment(line)
            if line.startswith('--[[', len(code)):
                # Lua ignores everything up to `]]`: a constant in there does not exist.
                end = line.find(']]', len(code))
                if end < 0:
                    in_comment, comment = True, ''
                else:
                    code, comment = _lua_comment(code + line[end + 2:])
            if open_list is not None:
                rec, parts, depth = open_list
                depth += code.count('{') - code.count('}')
                piece = code.strip() + (f'  -- {comment}' if comment else '')
                if piece.strip():
                    parts.append(piece.strip())
                rec['text'] = '\n'.join(parts).rstrip(',')
                open_list = (rec, parts, depth) if depth > 0 else None
            # AI weighting tables are not rules a player can act on.
            m = DEFINE_LINE.match(code) if table and table not in ('NDefines', 'NAI', 'NAITheatre') else None
            value = m.group(2).rstrip() if m else ''
            name = f'{table}.{m.group(1)}' if value else None
            # Lua keeps the last assignment of a name. Inside an unfinished list a name is a
            # field of that list, which must not replace a constant of the table.
            if name and (name not in idx['define'] or open_list is None):
                computed = lua_arithmetic(value.rstrip(',').strip())
                if computed is not None:
                    # The number the game uses comes first, where every reader looks; the expression stays visible.
                    value, comment = computed, f'= {value.rstrip(",").strip()}' + (f'; {comment}' if comment else '')
                tail = f'  -- {comment}' if comment else ''
                depth = value.count('{') - value.count('}')
                rec = idx['define'][name] = dict(text=(value if depth > 0 else value.rstrip(',').strip()) + tail, file=file)
                if depth > 0 and open_list is None:
                    open_list = (rec, [rec['text']], depth)
        self._index = idx
        return idx

    def slot_rules(self):
        """What building slots depend on: slots per state category, buildings that share
        slots, and every technology/idea that changes global_building_slots_factor."""
        if getattr(self, '_slot_rules', None) is None:
            idx = self.index()
            shared = {k for k, rec in idx['building'].items() if 'shares_slots = yes' in render(rec['block'])}
            base = {k: rec['block'].get('local_building_slots') for k, rec in idx['state_category'].items()}
            factor = {}
            for kind in ('technology', 'idea'):
                for key, rec in idx[kind].items():
                    b = rec['block'] if kind == 'technology' else rec['block'].block('modifier')
                    v = b.get('global_building_slots_factor') if b is not None else None
                    if isinstance(v, (int, float)):
                        factor[key] = v
            self._slot_rules = dict(shared=shared, base=base, factor=factor)
        return self._slot_rules

    def adjacency_detail(self, rec):
        # Who may pass, by the passer's relation to whoever controls required_provinces.
        b = rec['block']
        out = {}
        for rel in ('friend', 'neutral', 'contested', 'enemy'):
            m = b.block(rel)
            if m is not None:
                out[rel] = {k: v for k, v in m.scalars().items()}
        req = b.block('required_provinces')
        if req is not None:
            out['required_provinces'] = [x for x in req.bare() if isinstance(x, int)]
        if b.block('is_disabled') is not None:
            put(out, 'is_disabled', render(b.block('is_disabled')), 300)
        out['note'] = ('Relations are from the passer to the controller of required_provinces: friend = same side, '
                       'enemy = at war, contested = provinces split between sides. army/navy/submarine/trade = may pass.')
        return out

    def unit_widths(self):
        """Combat width of each land battalion type (common/units/*.txt: sub_units = { infantry = { combat_width = 2 } })."""
        if getattr(self, '_unit_widths', None) is None:
            out = {}
            for path in sorted((self.game_dir / 'common' / 'units').glob('*.txt')):
                root = self._parse(path)
                for sub in (root.blocks('sub_units') if root is not None else []):
                    for key, b in self._sound_children(sub, path, 'sub_units'):
                        width = b.get('combat_width')
                        if isinstance(width, (int, float)) and not isinstance(width, bool):
                            out[key] = width
            self._unit_widths = out
        return self._unit_widths

    def _named_blocks(self, sub, container=None):
        # {key: block} of every top-level definition in common/<sub>/*.txt (inside `container = { }` when given).
        # Only definitions that parse all the way down: the callers read fields of these blocks later.
        out = {}
        for path in self._files(sub):
            root = self._parse(path)
            if root is None:
                continue
            for top in ([root] if container is None else root.blocks(container)):
                for key, block in self._sound_children(top, path, container):
                    out.setdefault(key, block)
        return out

    def static_modifiers(self):
        """common/modifiers: engine-applied modifiers (stability_good_modifier, gain_focus …)."""
        if getattr(self, '_static', None) is None:
            self._static = self._named_blocks('modifiers')
        return self._static

    def non_core_factory_rule(self):
        """How much of a factory in an owned non-core state the country gets, from common/modifiers (non_core_controller,
        compliance_effect_base, compliance_effect: local_factories) and the compliance thresholds in
        common/resistance_compliance_modifiers (compliance_40: local_factories +0.1). share = 1 + base + per_compliance x
        compliance + the thresholds reached. None when the files give no local_factories rule."""
        if '_non_core_rule' not in self.__dict__:
            sm = self.static_modifiers()

            def lf(name):
                b = sm.get(name)
                return number_or_none(b.get('local_factories')) if b is not None else None
            parts = {k: lf(k) for k in ('non_core_controller', 'compliance_effect_base', 'compliance_effect')}
            rule = None
            if any(v is not None for v in parts.values()):
                thresholds, skipped = [], []
                for key, b in self.direct_definitions('resistance_compliance_modifiers').items():
                    sb = b.block('state_modifier')
                    v = number_or_none(sb.get('local_factories')) if sb is not None else None
                    t = number_or_none(b.get('threshold'))
                    if v is None or t is None or 'compliance' not in str(b.get('type') or ''):
                        continue
                    (skipped if b.block('enabled') is not None else thresholds).append(dict(name=key, threshold=t, local_factories=v))
                rule = dict(base=(parts['non_core_controller'] or 0) + (parts['compliance_effect_base'] or 0),
                            per_compliance=parts['compliance_effect'] or 0, thresholds=sorted(thresholds, key=lambda x: x['threshold']))
                if skipped:
                    rule['not_counted'] = [x['name'] for x in skipped]
            self.__dict__['_non_core_rule'] = rule
        return self.__dict__['_non_core_rule']

    def leader_traits(self):
        """common/country_leader: leader and advisor traits (silent_workhorse = { political_power_factor = 0.15 })."""
        if getattr(self, '_traits', None) is None:
            self._traits = self._named_blocks('country_leader', 'leader_traits')
        return self._traits

    def idea_slot_costs(self):
        """common/idea_tags: default cost (PP or XP) per idea category and slot (academy_spirit = 20, army_spirit = 35, division_command_spirit = 50, economy = 150)."""
        if getattr(self, '_idea_costs', None) is None:
            costs = {}
            for key, b in self._named_blocks('idea_tags', 'idea_categories').items():
                c = b.get('cost')
                if isinstance(c, (int, float)) and not isinstance(c, bool):
                    costs.setdefault(key, c)
                    for s in b.values('slot'):
                        if isinstance(s, str):
                            costs.setdefault(s, c)
            if 'academy_spirit' in costs:
                costs.setdefault('army_academy_spirit', costs['academy_spirit'])
            self._idea_costs = costs
        return self._idea_costs

    def _mio_chain(self, org):
        # An organisation and the ones it includes (`include = generic_ship_organization`), the base last.
        if getattr(self, '_mio', None) is None:
            self._mio, self._mio_traits = self._named_blocks('military_industrial_organization/organizations'), {}
        chain, key = [], org
        while isinstance(key, str) and key in self._mio and key not in chain and len(chain) < 6:
            chain.append(key)
            key = self._mio[key].get('include')
        return chain

    def mio_traits(self, org):
        """{trait token: {name, bonus}} of a military industrial organisation: its own traits and those of
        the organisation it includes (`include = generic_ship_organization`), with the organisation's own
        `override_trait` fields on top and without what it takes away again (`remove_trait`,
        `delete_included_values`), as mio_org_modifiers() reads them. bonus = the trait's saved-rule
        blocks as text; bonus_truncated marks a text that was shortened."""
        chain = self._mio_chain(org)
        if org in self._mio_traits:
            return self._mio_traits[org]
        fields, initial = {}, set()
        for name in reversed(chain):
            blk = self._mio[name]
            deleted = blk.block('delete_included_values')
            if deleted is not None and 'initial_trait' in deleted.bare():
                for token in initial:
                    fields.pop(token, None)
                initial = set()
            for removed in blk.blocks('remove_trait'):
                for token in removed.bare():
                    fields.pop(token, None)
            for kind, b in blk.children():
                if kind not in ('initial_trait', 'trait', 'add_trait', 'override_trait') or not isinstance(b, Block):
                    continue
                token = b.get('token') or (b.get('name') if kind == 'initial_trait' else None)
                if not isinstance(token, str):
                    continue
                have = fields.setdefault(token, {})
                if kind == 'initial_trait':
                    initial.add(token)
                elif kind == 'override_trait' and b.block('delete_included_values') is not None:
                    for gone in b.block('delete_included_values').bare():
                        have.pop(gone, None)
                for e in b.entries():
                    if e.key in ('name', 'limit_to_equipment_type', 'equipment_bonus', 'production_bonus', 'organization_modifier'):
                        have[e.key] = e.value
        out = {}
        for token, have in fields.items():
            parts = [f'{k} = {{ {render(v)} }}' for k, v in have.items() if k != 'name' and isinstance(v, Block)]
            label = have.get('name') if isinstance(have.get('name'), str) else token
            row = out[token] = dict(name=self.name(label) or self.name(token), bonus=None)
            if parts:
                put(row, 'bonus', ' '.join(parts), 260)
        self._mio_traits[org] = out
        return out

    def mio_org_modifiers(self, org):
        """{'initial': {mod: num}, 'traits': {token: {mod: num}}} from a military industrial organisation's
        `organization_modifier` blocks (including inherited `include` chain, `override_trait`, `remove_trait`
        and `delete_included_values`)."""
        cache = self.__dict__.setdefault('_mio_org_mods', {})
        if org in cache:
            return cache[org]
        chain = self._mio_chain(org)
        initial = {}
        traits = {}
        for name in reversed(chain):
            blk = self._mio[name]
            deleted = set(blk.block('delete_included_values').bare()) if blk.block('delete_included_values') is not None else set()
            if 'initial_trait' in deleted:
                initial = {}
            for rb in blk.blocks('remove_trait'):
                for tok in rb.bare():
                    traits.pop(tok, None)
            for kind, b in blk.children():
                if kind not in ('initial_trait', 'trait', 'add_trait', 'override_trait') or not isinstance(b, Block):
                    continue
                om = b.block('organization_modifier')
                vals = {k: float(v) for k, v in om.scalars().items() if isinstance(v, (int, float)) and not isinstance(v, bool)} if om is not None else None
                if kind == 'initial_trait':
                    if vals is not None:
                        initial = vals
                    continue
                token = b.get('token')
                if not isinstance(token, str):
                    continue
                if kind == 'override_trait':
                    del_t = set(b.block('delete_included_values').bare()) if b.block('delete_included_values') is not None else set()
                    if 'organization_modifier' in del_t:
                        traits.pop(token, None)
                    elif vals is not None:
                        traits[token] = vals
                elif vals:
                    traits[token] = vals
                elif kind in ('trait', 'add_trait'):
                    traits.setdefault(token, {})
        res = dict(initial=initial, traits={k: v for k, v in traits.items() if v})
        cache[org] = res
        return res

    def mio_assign_cost_modifier(self, org, unlocked=(), policy=None):
        """Sum of `military_industrial_organization_design_team_assign_cost` from an organisation's initial trait,
        its unlocked traits and its attached policy (if any)."""
        key = 'military_industrial_organization_design_team_assign_cost'
        mods = self.mio_org_modifiers(org)
        total = mods['initial'].get(key, 0.0)
        for tok in unlocked or ():
            total += mods['traits'].get(tok, {}).get(key, 0.0)
        if isinstance(policy, str) and policy:
            if getattr(self, '_mio_policies', None) is None:
                self._mio_policies = self._named_blocks('military_industrial_organization/policies')
            pb = self._mio_policies.get(policy)
            om = pb.block('organization_modifier') if pb is not None else None
            v = om.get(key) if om is not None else None
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                total += float(v)
        return total

    EQ_META = {'year', 'is_archetype', 'is_buildable', 'active', 'type', 'group_by', 'interface_category', 'priority',
               'visual_level', 'naval_weather_penalty_factor', 'max_organisation', 'default_morale', 'lend_lease_cost',
               'supply_consumption', 'air_map_icon_frame', 'can_license', 'is_convertable'}

    def _equipment_rules(self):
        if getattr(self, '_eq_rules', None) is None:
            defs, mods = {}, {}
            # Only definitions that parse all the way down, as in the index: a hull or a module with a
            # typo is left out and reported instead of failing the tool that shows a design built on it.
            for path in sorted((self.game_dir / 'common' / 'units' / 'equipment').glob('*.txt')):
                root = self._parse(path)
                for container in ('equipments', 'duplicate_archetypes'):
                    for top in (root.blocks(container) if root is not None else []):
                        for k, b in self._sound_children(top, path, container):
                            defs.setdefault(k, b)
            for path in sorted((self.game_dir / 'common' / 'units' / 'equipment' / 'modules').glob('*.txt')):
                root = self._parse(path)
                for top in (root.blocks('equipment_modules') if root is not None else []):
                    for k, b in self._sound_children(top, path, 'equipment_modules'):
                        mods.setdefault(k, b)
            self._eq_rules = (defs, mods)
        return self._eq_rules

    def equipment_design_stats(self, archetype, modules, bonus=None):
        """Computed base and mission-adjusted stats of a modular equipment design (aircraft, ship, tank)
        from its chassis/hull chain in common/units/equipment and its modules in common/units/equipment/modules.
        A module the installed files do not define (another game version or DLC set, a file that could not
        be read) adds nothing: the sums are then too low, which stats_partial and modules_not_found say."""
        if not modules or not isinstance(modules, dict):
            return None
        defs, mods = self._equipment_rules()
        if archetype not in defs:
            return None
        chain, cur = [], archetype
        while isinstance(cur, str) and cur in defs and cur not in chain and len(chain) < 8:
            chain.append(cur)
            b = defs[cur]
            nxt = b.get('parent') or b.get('archetype')
            if not nxt or nxt == cur:
                break
            cur = nxt
        base = {}
        res = {}
        for name in reversed(chain):
            for k, v in defs[name].scalars().items():
                if isinstance(v, (int, float)) and not isinstance(v, bool) and k not in self.EQ_META:
                    base[k] = float(v)
            rb = defs[name].block('resources')
            if rb is not None:
                for k, v in rb.scalars().items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        res[k] = v
        add, avg_sum, avg_cnt, mul = {}, {}, {}, {}
        m_add, m_avg_sum, m_avg_cnt, m_mul = {}, {}, {}, {}
        not_found = []
        for slot, mod_key in modules.items():
            if not isinstance(mod_key, str) or mod_key in ('empty', ''):
                continue
            mb = mods.get(mod_key)
            if mb is None:
                if mod_key not in not_found:
                    not_found.append(mod_key)
                continue
            for k, v in (mb.block('add_stats').scalars().items() if mb.block('add_stats') is not None else ()):
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    add[k] = add.get(k, 0.0) + float(v)
            for k, v in (mb.block('add_average_stats').scalars().items() if mb.block('add_average_stats') is not None else ()):
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    avg_sum[k] = avg_sum.get(k, 0.0) + float(v)
                    avg_cnt[k] = avg_cnt.get(k, 0) + 1
            for k, v in (mb.block('multiply_stats').scalars().items() if mb.block('multiply_stats') is not None else ()):
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    mul[k] = mul.get(k, 0.0) + float(v)
            for k, v in (mb.block('build_cost_resources').scalars().items() if mb.block('build_cost_resources') is not None else ()):
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    res[k] = res.get(k, 0) + v
            for mts in mb.blocks('mission_type_stats'):
                lim = mts.block('limit')
                missions = [x for x in ((lim.values('has_air_mission') + list(lim.bare())) if lim is not None else ()) if isinstance(x, str)]
                for m in missions:
                    for k, v in (mts.block('add_stats').scalars().items() if mts.block('add_stats') is not None else ()):
                        if isinstance(v, (int, float)) and not isinstance(v, bool):
                            m_add.setdefault(m, {})[k] = m_add.get(m, {}).get(k, 0.0) + float(v)
                    for k, v in (mts.block('add_average_stats').scalars().items() if mts.block('add_average_stats') is not None else ()):
                        if isinstance(v, (int, float)) and not isinstance(v, bool):
                            m_avg_sum.setdefault(m, {})[k] = m_avg_sum.get(m, {}).get(k, 0.0) + float(v)
                            m_avg_cnt.setdefault(m, {})[k] = m_avg_cnt.get(m, {}).get(k, 0) + 1
                    for k, v in (mts.block('multiply_stats').scalars().items() if mts.block('multiply_stats') is not None else ()):
                        if isinstance(v, (int, float)) and not isinstance(v, bool):
                            m_mul.setdefault(m, {})[k] = m_mul.get(m, {}).get(k, 0.0) + float(v)
        stats = {}
        for k in sorted((set(base) | set(add) | set(avg_sum) | set(mul)) - self.EQ_META):
            val = base.get(k, 0.0) + add.get(k, 0.0) + (avg_sum[k] / avg_cnt[k] if k in avg_sum else 0.0)
            if k in mul:
                val *= 1.0 + mul[k]
            if isinstance(bonus, dict) and isinstance(bonus.get(k), (int, float)) and not isinstance(bonus.get(k), bool):
                val *= 1.0 + float(bonus[k])
            if val != 0:
                stats[k] = round(val, 2)
        if 'thrust' in stats and 'weight' in stats:
            stats['thrust_exceeds_weight'] = stats['thrust'] >= stats['weight']
        mission_stats = {}
        for m in sorted(set(m_add) | set(m_avg_sum) | set(m_mul)):
            ms = {}
            for k in sorted(set(m_add.get(m, ())) | set(m_avg_sum.get(m, ())) | set(m_mul.get(m, ()))):
                tot_cnt = avg_cnt.get(k, 0) + m_avg_cnt.get(m, {}).get(k, 0)
                avg_val = (avg_sum.get(k, 0.0) + m_avg_sum.get(m, {}).get(k, 0.0)) / tot_cnt if tot_cnt else 0.0
                val = base.get(k, 0.0) + add.get(k, 0.0) + m_add.get(m, {}).get(k, 0.0) + avg_val
                tot_mul = mul.get(k, 0.0) + m_mul.get(m, {}).get(k, 0.0)
                if tot_mul:
                    val *= 1.0 + tot_mul
                if isinstance(bonus, dict) and isinstance(bonus.get(k), (int, float)) and not isinstance(bonus.get(k), bool):
                    val *= 1.0 + float(bonus[k])
                ms[k] = round(val, 2)
            if ms:
                mission_stats[m] = ms
        out = dict(stats=stats)
        if mission_stats:
            out['mission_stats'] = mission_stats
        if res:
            out['resources'] = res
        if not_found:
            out['stats_partial'] = True
            out['modules_not_found'] = not_found
            out['stats_note'] = ('The installed game files do not define the modules in modules_not_found, so their stats, cost and '
                                 'resources are not in these sums: the real values differ.')
        return out

    def focus_successors(self):
        """{focus: [focuses that name it in a prerequisite]}, over every tree and the shared focuses."""
        if getattr(self, '_focus_next', None) is None:
            out = {}
            for key, rec in self.index()['focus'].items():
                for group in rec['block'].blocks('prerequisite'):
                    for f in group.values('focus'):
                        if isinstance(f, str) and key not in out.setdefault(f, []):
                            out[f].append(key)
            self._focus_next = out
        return self._focus_next

    # Scopes inside a focus reward that hand what follows to another country (GER = { … },
    # every_other_country = { … }, overlord = { … }) or to something only the running game
    # knows (event_target:x, var:x). State scopes are not listed: buildings and cores are
    # given to the focus country's own states that way. AND / NOT match the tag pattern as
    # well; they are trigger blocks and hold no effect.
    FOREIGN_SCOPE = re.compile(r'[A-Z][A-Z0-9]{2}\Z|(?:every|random|all|any)_\w*countr\w*\Z|\w+_country\Z'
                               r'|(?:overlord|faction_leader)\Z|event_target:|var:')
    # Deeper than any real script; a walk stops there instead of running out of stack.
    MAX_NESTING = 64

    def focus_gives(self, key):
        """Short labels for the high-value effects in a focus reward (research slot, wargoal …), read through
        if/else blocks and the scripted effects the reward calls. Only what the country taking the focus
        gets: effects inside another country's scope are left out, and an effect that sits inside
        random_list / random is labelled "chance of …". Empty when it has none of them."""
        rec, scripted = self.index()['focus'].get(key), self.index().get('scripted_effect', {})
        sure, maybe = [], []

        def walk(b, depth, chance, level):
            for e in b.entries():
                label = FOCUS_GIVES.get(e.key)
                into = maybe if chance else sure
                if label and label not in into:
                    into.append(label)
                if isinstance(e.value, Block):
                    k = e.key or ''
                    if level < self.MAX_NESTING and not self.FOREIGN_SCOPE.match(k):
                        walk(e.value, depth, chance or k in ('random_list', 'random'), level + 1)
                elif e.key in scripted and depth < 2 and isinstance(scripted[e.key].get('block'), Block):
                    walk(scripted[e.key]['block'], depth + 1, chance, level + 1)
        reward = rec['block'].block('completion_reward') if rec else None
        if reward is not None:
            walk(reward, 0, False, 0)
        return sure + [f'chance of {x}' for x in maybe if x not in sure]

    def focus_leads_to(self, key):
        """The focuses a focus is a prerequisite of: name, what they give, and what else they need
        (also_needs = the other prerequisite groups, or_instead = the alternatives inside this one)."""
        rows, index = [], self.index()['focus']
        label = lambda f: self.name(f) or f
        for nxt in self.focus_successors().get(key, []):
            row = dict(key=nxt, name=label(nxt))
            gives = self.focus_gives(nxt)
            if gives:
                row['gives'] = gives
            groups = [[f for f in g.values('focus') if isinstance(f, str)] for g in index[nxt]['block'].blocks('prerequisite')]
            other = [' or '.join(label(f) for f in g) for g in groups if g and key not in g]
            same = [label(f) for g in groups if key in g for f in g if f != key]
            for field, names in (('also_needs', other), ('or_instead', same)):
                if names:
                    row[field] = names[:4]
                    if len(names) > 4:
                        row[field + '_total'] = len(names)
            rows.append(row)
        return rows

    # A Lua number as the defines write it: 4, 0.25, .5, 1e-5, 2.5e+3.
    LUA_NUMBER = r'-?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?'

    def _define_code(self, name):
        """The value of an engine constant without its `-- comments`, or None when it is absent. The
        index keeps the comments for display; a number inside one ("was 3 before") is not a value."""
        rec = self.index()['define'].get(name)
        if not rec:
            return None
        return '\n'.join(_lua_comment(line)[0] for line in rec['text'].splitlines())

    def define_number(self, name, default=None):
        """A numeric engine constant ("NCountry.AUTONOMOUS_TOTAL_SCORE"), or default when absent or not a number."""
        code = self._define_code(name)
        m = re.match(r'\s*(' + self.LUA_NUMBER + ')', code) if code is not None else None
        try:
            return float(m.group(1)) if m else default
        except ValueError:
            return default

    def define_numbers(self, name):
        """A numeric engine constant or table of them ("{ 3 }") as a list of numbers; [] when absent."""
        code = self._define_code(name)
        if code is None:
            return []
        m = re.match(r'\s*\{([^}]*)\}', code)
        body = m.group(1) if m else (re.match(r'\s*(' + self.LUA_NUMBER + ')', code) or [None, ''])[1] or ''
        out = []
        for x in re.findall(self.LUA_NUMBER, body):
            try:
                out.append(int(x) if re.fullmatch(r'-?[0-9]+', x) else float(x))
            except ValueError:
                continue
        return out

    def direct_definitions(self, folder, wrapper=None):
        """{key: Block} read straight from common/<folder>/*.txt (top-level blocks, or the children of `wrapper`).
        For folders the shared index flattens: a balance-of-power file has one top block whose children (side,
        range) would otherwise become the definitions."""
        cache = self.__dict__.setdefault('_direct', {})
        if (folder, wrapper) not in cache:
            out = {}
            for path in sorted((self.game_dir / 'common' / folder).glob('*.txt')):
                try:
                    root = lenient_parse(self._text(path) or '')
                except CopilotError as ex:
                    self._skip(path, f'the file cannot be parsed ({ex.message})')
                    continue
                tops = [b for b in root.blocks(wrapper)] if wrapper else [root]
                for top in tops:
                    for k, b in self._sound_children(top, path, wrapper):
                        if k not in out:
                            out[k] = b
            cache[(folder, wrapper)] = out
        return cache[(folder, wrapper)]

    def modifier_carriers(self, key):
        """Where in the installed game files `key` (stability_factor, political_power_gain, ...) is set:
        {carrier label: [definition keys]}. Labels are index kinds, or gd:<folder> for other common/ files.
        Parsed entries only, so commented-out lines do not count."""
        cache = self.__dict__.setdefault('_carriers', {})
        if key not in cache:
            def has(block, depth=0):
                if depth > 12:
                    return False
                for e in block.entries():
                    if e.key == key and not isinstance(e.value, Block):
                        return True
                    if isinstance(e.value, Block) and has(e.value, depth + 1):
                        return True
                return False
            out = {}
            for kind, recs in self.index().items():
                if kind in ('documentation', 'define', 'wiki'):
                    continue
                for k, rec in recs.items():
                    b = rec.get('block')
                    if not isinstance(b, Block):
                        continue
                    label = kind if kind != 'game_definition' else 'gd:' + str(rec.get('folder'))
                    if label in ('gd:bop', 'gd:peace_conference/cost_modifiers'):
                        continue  # read directly below / not a country modifier
                    try:
                        if has(b):
                            out.setdefault(label, []).append(k)
                    except CopilotError:
                        continue
            for k, b in self.direct_definitions('bop').items():
                if has(b):
                    out.setdefault('gd:bop', []).append(k)
            cache[key] = out
        return cache[key]

    def building_country_modifiers(self):
        """{building key: (controllers or None, {modifier: value})} for buildings whose country_modifiers apply
        to the country that controls the state (landmarks: The Taj Mahal gives RAJ stability_factor = 0.05).
        controllers None = every controller."""
        if getattr(self, '_building_country_mods', None) is None:
            out = {}
            for key, rec in self.index()['building'].items():
                cm = rec['block'].block('country_modifiers')
                if cm is None:
                    continue
                ctl = cm.block('enable_for_controllers')
                controllers = {x for x in ctl.bare() if isinstance(x, str)} if ctl is not None else None
                mods = cm.block('modifiers')
                vals = {k: v for k, v in (mods.scalars().items() if mods is not None else []) if number_or_none(v) is not None}
                if vals:
                    out[key] = (controllers, vals)
            self._building_country_mods = out
        return self._building_country_mods

    def dynamic_modifier_values(self, key):
        """{modifier: number or variable name} of a dynamic modifier (common/dynamic_modifiers)."""
        rec = self.index()['game_definition'].get(key)
        if rec is None or rec.get('folder') != 'dynamic_modifiers':
            return None
        return {k: v for k, v in rec['block'].scalars().items() if k not in ('icon', 'enable', 'remove_trigger')}

    def state_value_rules(self):
        """What a state is worth in a peace conference (NCountry.STATE_VALUE_*): base, the value of each
        building per level (common/buildings `value`), 4 per building slot of the state category, the
        resources of the state's history file and 0.1 per 10,000 population."""
        if getattr(self, '_state_value_rules', None) is None:
            idx = self.index()
            res = {}
            for path in sorted((self.game_dir / 'history' / 'states').glob('*.txt')):
                # Parsed, not searched as text: a commented-out `# resources = { … }` line is not the rule.
                try:
                    root = lenient_parse(self._text(path) or '')
                    state = root.block('state') or root
                    sid, rb = state.get('id'), state.block('resources')
                    amounts = {k: float(v) for k, v in rb.scalars().items() if number_or_none(v) is not None} if rb is not None else None
                except CopilotError as ex:
                    self._skip(path, f'the file cannot be parsed ({ex.message})')
                    continue
                m = re.match(r'(\d+)', path.name)
                if not isinstance(sid, int) or isinstance(sid, bool):
                    sid = int(m.group(1)) if m else None
                if sid is not None and amounts is not None:
                    res[sid] = amounts
            absent = []
            self._state_value_rules = dict(
                base=self._define_or(absent, 'NCountry.STATE_VALUE_BASE', 10.0),
                per_slot=self._define_or(absent, 'NCountry.STATE_VALUE_BUILDING_SLOTS_MULT', 4.0),
                manpower_factor=self._define_or(absent, 'NCountry.STATE_VALUE_MANPOWER_FACTOR', 0.1),
                building_value={k: number_or_none(r['block'].get('value')) or 0 for k, r in idx['building'].items()},
                category_slots={k: number_or_none(r['block'].get('local_building_slots')) for k, r in idx['state_category'].items()},
                resources=res,
                # Engine constants the installed defines do not hold: the numbers above are then built-in defaults.
                defaults_used=absent)
        return self._state_value_rules

    def _define_or(self, absent, name, default):
        """define_number(name), or `default` with the name recorded in `absent`, so an answer built on a
        built-in number can say so instead of citing the installed defines."""
        value = self.define_number(name)
        if value is None:
            absent.append(name)
            return default
        return value

    def peace_bid_factors(self):
        """The conference's own cost factors (NDiplomacy.PEACE_COST_FACTOR_*): uncontested_min / _step / _max for
        a state another winner demanded in an earlier turn, contested for each earlier contest. defaults_used
        names the constants the installed defines do not hold (the built-in number is used for those)."""
        if getattr(self, '_peace_bid_factors', None) is None:
            absent = []
            self._peace_bid_factors = dict(
                uncontested_min=self._define_or(absent, 'NDiplomacy.PEACE_COST_FACTOR_UNCONTESTED_BID_MIN', 1.15),
                uncontested_step=self._define_or(absent, 'NDiplomacy.PEACE_COST_FACTOR_UNCONTESTED_BID_STEP', 0.15),
                uncontested_max=self._define_or(absent, 'NDiplomacy.PEACE_COST_FACTOR_UNCONTESTED_BID_MAX', 1.6),
                contested=self._define_or(absent, 'NDiplomacy.PEACE_COST_FACTOR_CONTESTED_BID', 1.2),
                defaults_used=absent)
        return self._peace_bid_factors

    def peace_cost_modifiers(self):
        """Every scripted peace cost modifier (common/peace_conference/cost_modifiers): key, category,
        action types, enable trigger, multiplier and whether it only applies through a faction rule."""
        if getattr(self, '_peace_modifiers', None) is None:
            out = []
            # Read from the files themselves: the shared index keeps one definition per key, and a peace action
            # category (belonged_to_someone_else in categories/) shares its key with a cost modifier.
            items = []
            for path in sorted((self.game_dir / 'common' / 'peace_conference' / 'cost_modifiers').glob('*.txt')):
                try:
                    root = lenient_parse(self._text(path) or '')
                except CopilotError as ex:
                    self._skip(path, f'the file cannot be parsed ({ex.message})')
                    continue
                # Script constants of the file (`@big = 4`), for `cost_multiplier = @big`.
                constants = {k: v for k, v in root.scalars().items() if k.startswith('@')}
                for wrapper in root.blocks('peace_action_modifiers'):
                    items += [(k, b, path, constants) for k, b in self._sound_children(wrapper, path, 'peace_action_modifiers')]
            for key, b, path, constants in items:
                t = b.get('peace_action_type')
                types = {t} if isinstance(t, str) else {x for x in (b.block('peace_action_type').bare() if b.block('peace_action_type') is not None else []) if isinstance(x, str)}
                mult = b.get('cost_multiplier')
                mult = number_or_none(constants.get(mult, mult) if isinstance(mult, str) else mult)
                if mult is None:
                    # Not applied, and said so: a price that silently lacks a modifier reads as exact.
                    self._skip(path, 'cost_multiplier is not a number this tool can read: the modifier is not applied to peace prices', key)
                    continue
                out.append(dict(key=key, category=b.get('category') or 'other', types=types, enable=b.block('enable'), multiplier=mult,
                                faction_modifier=b.get('faction_modifier') == 'yes', file=str(path.relative_to(self.game_dir))))
            self._peace_modifiers = out
        return self._peace_modifiers

    def faction_rule_peace_modifiers(self):
        """{faction rule key: [peace cost modifier keys]} (common/factions/rules: peace_action_modifiers)."""
        if getattr(self, '_faction_peace', None) is None:
            out = {}
            for key, rec in self.index()['game_definition'].items():
                if rec.get('folder') == 'factions/rules' and rec['block'].block('peace_action_modifiers') is not None:
                    out[key] = [x for x in rec['block'].block('peace_action_modifiers').bare() if isinstance(x, str)]
            self._faction_peace = out
        return self._faction_peace

    def battalion_row_milestones(self):
        """{grand doctrine key: [track keys]} whose milestone (the reward for completing that track) carries
        additional_brigade_column_size: the 5th battalion row of the division designer. A grand doctrine's
        milestones = { } lists one block per track, in the order of its tracks = { }. 1.19.3: Superior
        Firepower via Artillery & Combat Support, Mobile Warfare via Armor, Grand Battleplan and Mass Assault
        via Infantry."""
        if getattr(self, '_row_milestones', None) is None:
            out = {}
            for g, rec in self.index()['grand_doctrine'].items():
                b = rec['block']
                tracks = list(b.block('tracks').bare()) if b.block('tracks') is not None else []
                ms = [x.value for x in (b.block('milestones').entries() if b.block('milestones') is not None else []) if isinstance(x.value, Block)]
                hits = [tracks[i] for i, m in enumerate(ms) if i < len(tracks) and number_or_none(m.get('additional_brigade_column_size'))]
                if hits:
                    out[g] = hits
            self._row_milestones = out
        return self._row_milestones

    def template_designer_limits(self):
        """The division designer's grid from the installed defines (NMilitary): combat battalion columns and
        rows, the support column, and the regimental support row with the battalions a column needs before a
        regimental support can go under it."""
        def one(name):
            v = self.define_numbers('NMilitary.' + name)
            return v[0] if v else None
        need = self.define_numbers('NMilitary.REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS')
        out = dict(battalion_columns=one('MAX_DIVISION_BRIGADE_WIDTH'), battalion_rows=one('MIN_DIVISION_BRIGADE_HEIGHT'),
                   battalion_rows_max=one('MAX_DIVISION_BRIGADE_HEIGHT'), support_companies_max=one('MAX_DIVISION_SUPPORT_HEIGHT'),
                   regimental_support_columns=one('MAX_REGIMENTAL_SUPPORT_WIDTH'), regimental_support_rows=one('MAX_REGIMENTAL_SUPPORT_HEIGHT'),
                   regimental_support_needs_battalions_in_column=need[0] if len(need) == 1 else (need or None))
        rows = self.battalion_row_milestones()
        if not any(v is not None for v in out.values()) and not rows:
            return None
        out['rule'] = ('Slots open in order: the next slot in a column opens when the one above it is filled, and a column '
                       'opens when the column to its left holds a battalion. Regimental support sits under a battalion column '
                       '(one slot per column, at most regimental_support_columns); a slot opens only when that column holds '
                       'regimental_support_needs_battalions_in_column battalions. So 15 battalions as 5 columns of 3 open all 5 '
                       'regimental slots, while 3 columns of 5 open only 3. battalion_rows is the normal column height; the row up '
                       'to battalion_rows_max comes only from a land grand doctrine milestone (extra_battalion_row).')
        if rows:
            out['extra_battalion_row_sources'] = [dict(grand_doctrine=self.display_name('grand_doctrine', g, self.index()['grand_doctrine'][g]) or g,
                                                       track=self.display_name('doctrine_track', t, self.index()['doctrine_track'].get(t, {})) or t)
                                                  for g, ts in rows.items() for t in ts]
        out['source'] = ('common/defines/00_defines.lua (NMilitary); the extra row: additional_brigade_column_size in the '
                         'milestones of common/doctrines/grand_doctrines')
        return out

    def focus_point_days(self):
        rec = self.index()['define'].get('NFocus.FOCUS_POINT_DAYS')
        try:
            return float(re.match(r'\s*([0-9.]+)', rec['text']).group(1)) if rec else 7
        except (AttributeError, ValueError):
            return 7

    def modifier_labels(self, text, limit=40):
        """The game's own tooltip label for each modifier key in a definition ("political_power_cost" ->
        "Daily Political Power Cost"), so a raw value is read with the unit the game shows."""
        loc, out = self.localisation(), {}
        for key in dict.fromkeys(re.findall(r'(?<![\w.])([A-Za-z_][A-Za-z0-9_]*)\s*[=<>]', text)):
            label = loc.get('MODIFIER_' + key.upper())
            if label and key not in out:
                out[key] = re.sub(r'§.|\$|£\w+', '', label).strip()
                if len(out) >= limit:
                    break
        return out

    def autonomy_levels(self):
        # common/autonomous_states/*.txt: autonomy_state = { id = … min_freedom_level = … }.
        if getattr(self, '_autonomy', None) is None:
            out = {}
            for path in sorted((self.game_dir / 'common' / 'autonomous_states').glob('*.txt')):
                try:
                    root = lenient_parse(self._text(path) or '')
                except CopilotError as ex:
                    self._skip(path, f'the file cannot be parsed ({ex.message})')
                    continue
                for k, b in self._sound_children(root, path):
                    if k == 'autonomy_state' and isinstance(b.get('id'), str):
                        out[b.get('id')] = dict(min_freedom_level=b.get('min_freedom_level'), is_puppet=b.get('is_puppet') == 'yes')
            self._autonomy = out
        return self._autonomy

    def infra_speed_rule(self):
        # Construction speed from infrastructure: 1 + infra x INFRA_MAX_CONSTRUCTION_COST_EFFECT /
        # infrastructure state_max (HOI4 wiki, "Infrastructure"; verified in-game: 1.6 at 3, 2.0
        # at 5). Buildings with infrastructure_construction_effect = yes receive it.
        if getattr(self, '_infra_rule', None) is None:
            idx = self.index()
            rec = next((r for k, r in idx['define'].items() if k.split('.')[-1] == 'INFRA_MAX_CONSTRUCTION_COST_EFFECT'), None)
            m = re.match(r'\s*([\d.]+)', rec['text']) if rec else None
            effect = float(m.group(1)) if m else None
            infra = idx['building'].get('infrastructure')
            cap = infra['block'].block('level_cap') if infra else None
            top = cap.get('state_max') if cap is not None else None
            affected = sorted(k for k, r in idx['building'].items() if r['block'].get('infrastructure_construction_effect') == 'yes')
            self._infra_rule = dict(effect=effect, max_level=top if isinstance(top, (int, float)) else None, affected=affected)
        return self._infra_rule

    def allied_buildings(self):
        # Buildings marked `allied_build = yes` in common/buildings: the ones a country can
        # build in states it controls but does not own (occupied land). Factories,
        # dockyards and other slot buildings are not marked.
        if getattr(self, '_allied', None) is None:
            idx = self.index()
            self._allied = sorted(k for k, r in idx['building'].items() if r['block'].get('allied_build') == 'yes' and r['block'].get('is_buildable') != 'no')
        return self._allied

    def naval_mission_names(self):
        # Mission codes follow the order of the per-mission lists in NNavy defines
        # (MISSION_FUEL_COSTS_PRIO_FACTOR = { 0.0, -- HOLD … }). Every value line is one
        # code; a line without a comment gives None, so later codes keep their own name.
        if getattr(self, '_missions', None) is None:
            names = []
            text = _read(self.game_dir / 'common' / 'defines' / '00_defines.lua') or ''
            m = re.search(r'MISSION_FUEL_COSTS_PRIO_FACTOR\s*=\s*\{(.*?)\}', text, re.S)
            for line in (m.group(1).splitlines() if m else []):
                code, comment = _lua_comment(line)
                values = [x for x in code.split(',') if x.strip()]
                if not values or not all(re.fullmatch(r'\s*[+-]?[\d.]+\s*', x) for x in values):
                    continue
                label = comment.split('(')[0].strip().lower().replace(' ', '_') or None
                names += [label if len(values) == 1 else None] * len(values)
            self._missions = names
        return self._missions

    def doctrine_detail(self, kind, key, rec, whole=False):
        """whole=True (a lookup with one or a few exact hits) keeps every effect text in full: it cannot be
        narrowed any further, so a cut there forces a second round (Recon Pull, Assault Detachments)."""
        b = rec['block']
        out = {}
        part_cap, effect_cap = (6000, 6000) if whole else (300, 1200)
        desc = self.name(rec.get('desc_key') or '')
        if desc:
            put(out, 'description', desc, 400)
        for x in ('xp_cost', 'xp_type'):
            if b.get(x) is not None:
                out[x] = b.get(x)
        for part in ('available', 'visible'):
            if b.block(part) is not None and render(b.block(part)) != 'always = yes':
                put(out, part, render(b.block(part)), 300)
        effects = ' '.join((f'{e.key} {e.operator} ' + ('{ ' + render(e.value) + ' }' if isinstance(e.value, Block) else _atom(e.value))).rstrip() for e in b.entries() if e.key and e.key not in DOCTRINE_META)
        if effects:
            put(out, 'effects', effects, effect_cap)
        idx = self.index()
        if kind == 'subdoctrine':
            out['rewards'] = [put(dict(key=rk, name=self.name(f'{key}_{rk}') or rk), 'effects', render(rb), part_cap) for rk, rb in (b.block('rewards').children() if b.block('rewards') is not None else [])]
        elif kind == 'grand_doctrine':
            tracks = [t for t in (b.block('tracks').bare() if b.block('tracks') is not None else [])]
            out['tracks'] = [self.display_name('doctrine_track', t, idx['doctrine_track'].get(t, {})) or t for t in tracks]
            ms = [x.value for x in (b.block('milestones').entries() if b.block('milestones') is not None else []) if isinstance(x.value, Block)]
            out['milestones'] = [put(dict(track=out['tracks'][i] if i < len(out['tracks']) else None), 'effects', render(m), part_cap) for i, m in enumerate(ms)]
        else:
            out['subdoctrines'] = [self.display_name('subdoctrine', s, r) for s, r in idx['subdoctrine'].items() if r.get('track') == key]
            m = b.block('mastery')
            if m is not None:
                put(out, 'mastery', render(m), 200)
        return out

    def dlcs(self):
        """Names found in local DLC descriptors, or None when none could be read.
        The save separately records the expansions enabled for a campaign."""
        if getattr(self, '_dlcs', UNSET) is UNSET:
            names = set()
            for folder in DLC_DIRS:
                for path in sorted((self.game_dir / folder).glob('*/*.dlc')):
                    m = re.search(r'^\s*name\s*=\s*"([^"]+)"', _read(path) or '', re.M)
                    if m:
                        names.add(m.group(1))
            self._dlcs = names or None
        return self._dlcs

    def counts(self):
        return {k: len(v) for k, v in self.index().items()}

    def name(self, key):
        # A text can be only a reference to another key ("$charles_coughlin$"); follow it.
        loc = self.localisation();text = loc.get(key)
        for _ in range(3):
            m = re.fullmatch(r'\s*\$([A-Za-z0-9_.\-]+)\$\s*', text or '')
            if not m or m.group(1) not in loc:
                break
            text = loc[m.group(1)]
        return clean(text)

    def _match(self, kind, key, rec, q, ql, qk, texts):
        """How well a definition matches: 0 the key itself, 1 the key in another case (for a
        constant: its name without the table), 2 its exact display name, 3 a fragment of
        key, name or (constants, when `texts`) value and comment; None = no match."""
        if key == q:
            return 0
        kl = key.lower()
        if kl in (ql, qk) or (kind == 'define' and kl.rsplit('.', 1)[-1] in (ql, qk)):
            return 1
        if kind == 'define':
            text = rec['text'].lower() if texts else ''
            if kl.split('.', 1)[0] in (ql, 'n' + ql):
                # "TRADE" names the table NTrade: its constants come before others that merely contain the word.
                return 2
            if ql in kl or qk in kl or ql in text:
                return 3
            # "NNavy.FUEL": a fragment inside one table, in the constant's name or its comment.
            table, dot, frag = ql.partition('.')
            if dot and frag and kl.startswith(table + '.') and (frag in kl or frag in text):
                return 3
            return 4 if words_match(ql, kl + ' ' + text) else None
        if kind in ('documentation', 'wiki'):
            name = (rec.get('title') or key).lower()
            if name == ql:
                return 2
            if ql in kl or qk in kl or ql in name:
                return 3
            body = rec.get('text', '').lower() if kind == 'documentation' else ''
            return 4 if (len(ql) >= 4 and ql in body) or words_match(ql, kl + ' ' + name + ' ' + body) else None
        name = (self.display_name(kind, key, rec) or '').lower()
        if name == ql or ql in {n.lower() for n in (rec.get('country_names') or {}).values()}:
            return 2
        if rec.get('country_names'):
            # A country's own name for it ("USS Nautilus Program", "The V2 Project") finds it too.
            name += ' ' + ' '.join(rec['country_names'].values()).lower()
        if ql in kl or qk in kl or ql in name:
            return 3
        cat = str(rec.get('category') or '').lower()
        if cat and (qk == cat or (qk == 'army_academy_spirit' and cat == 'academy_spirit')):
            return 3
        return 4 if words_match(ql, kl + ' ' + name) else None

    EVENT_KEYS = ('country_event', 'news_event', 'state_event', 'unit_leader_event', 'operative_leader_event')
    SCOPE_FLOW = {'if', 'else_if', 'else', 'limit', 'hidden_effect', 'effect_tooltip', 'random', 'random_list', 'and', 'or', 'not',
                  'option', 'immediate', 'completion_reward', 'complete_effect', 'remove_effect', 'select_effect', 'effect',
                  'on_add', 'on_remove', 'trigger', 'ai_chance', 'mean_time_to_happen',
                  'timeout_effect', 'cancel_effect', 'bypass_effect', 'on_research_complete'}
    # Kinds whose definitions can send an event (an idea's on_add, a technology's on_research_complete,
    # an on_action's effect or random_events list …).
    EVENT_SENDER_KINDS = ('event', 'focus', 'decision', 'scripted_effect', 'game_definition', 'idea', 'technology',
                          'character', 'special_project')
    # What a block that changes the scope is keyed by: a country tag or a TAG_ token, a state id, ROOT /
    # FROM / PREV / THIS and their chains, the every_ / random_ / all_ / any_ loops, the few named scopes
    # and prefix:name references (event_target:x, var:x). Any other block around an event call is a
    # container of effects (timeout_effect, on_research_complete, an advisor role …) and keeps the scope.
    SCOPE_KEY = re.compile(r'(?:[A-Z][A-Z0-9]{2}(?:_\w+)?|\d+|(?i:ROOT|FROM|PREV|THIS)(?:\.\w+)*|(?:every|random|all|any)_\w+'
                           r'|owner|controller|capital_scope|overlord|faction_leader|[\w.]+:.+)\Z')
    ROOT_SCOPE = 'ROOT (the country running it)'
    SENDERS_SEARCHED = ('events, focuses, decisions, ideas, technologies, characters, special projects, scripted effects and '
                        'the other indexed common/ folders (on_actions among them)')

    def _event_calls(self, block):
        """Every event a definition sends, in script order: [dict(event, sent_to[, option][, delay][, conditional])].
        sent_to is the scope the call stands in: FROM = back to the sender of the event the option belongs to,
        ROOT = the country itself, every_country, a tag … A block that only groups effects (an effect block,
        if / else, a random_list weight) keeps the scope around it; SCOPE_KEY says what a scope looks like."""
        out = []

        def add(eid, option, scope, cond, delay):
            sent = dict(event=str(eid), sent_to=scope or self.ROOT_SCOPE, **({'option': option} if option else {}),
                        **({'delay': delay} if delay else {}), **({'conditional': True} if cond else {}))
            if sent not in out:
                out.append(sent)

        def walk(block, option, scope, cond, weights, level):
            for e in block.entries():
                k = e.key or ''
                if k in self.EVENT_KEYS:
                    eid = e.value.get('id') if isinstance(e.value, Block) else e.value
                    if isinstance(eid, (str, int)):
                        add(eid, option, scope, cond, _delay(e.value) if isinstance(e.value, Block) else None)
                elif isinstance(e.value, Block) and level < self.MAX_NESTING:
                    kl = k.lower()
                    if kl == 'random_events':
                        # The on_action form `random_events = { 100 = some.event 50 = 0 }`: weight = event id,
                        # 0 = nothing happens. One of them fires, so each is conditional.
                        for r in e.value.entries():
                            if r.key is not None and isinstance(r.value, (str, int)) and r.value != 0:
                                add(r.value, option, scope, True, None)
                        continue
                    nxt_option = (e.value.get('name') if isinstance(e.value.get('name'), str) else option) if kl == 'option' else option
                    # The weights of a random_list and every block that only groups effects keep the scope;
                    # the event is sent to another scope only where the key is one.
                    same = weights or kl in self.SCOPE_FLOW or not self.SCOPE_KEY.match(k)
                    # Inside if / else_if / else / random_list the event is sent only when that branch applies.
                    walk(e.value, nxt_option, scope if same else k, cond or kl in ('if', 'else_if', 'else', 'random_list', 'random'),
                         kl == 'random_list', level + 1)
        walk(block, None, None, False, False, 0)
        return out

    def event_senders(self):
        """{event id: [where it is sent from]}: every event option, focus, decision, idea, technology, character,
        special project, scripted effect and other indexed common/ file that sends it, with the option and the scope
        it is sent to (FROM = back to the sender of the event the option belongs to; ROOT = the country itself;
        every_country, a tag …). Built on first use, for the lookup of an event."""
        if getattr(self, '_senders', None) is not None:
            return self._senders
        out = {}
        idx = self.index()
        for kind in self.EVENT_SENDER_KINDS:
            for key, rec in idx[kind].items():
                b = rec.get('block')
                if not isinstance(b, Block) or b.text.find('_event', b.start, b.end) < 0:
                    continue
                try:
                    # A copy is walked and dropped: a Block keeps what it parsed, and walking the indexed
                    # blocks themselves left the whole game script in memory as parse trees.
                    calls = self._event_calls(Block(b.text, b.start, b.end))
                except CopilotError:
                    continue
                for sent in calls:
                    row = dict(kind=kind, key=key, sent_to=sent['sent_to'])
                    row.update({x: sent[x] for x in ('option', 'conditional', 'delay') if x in sent})
                    rows = out.setdefault(sent['event'], [])
                    if row not in rows:
                        rows.append(row)
        self._senders = out
        return out

    def event_label(self, eid):
        rec = self.index()['event'].get(eid, {})
        if isinstance(rec.get('block'), Block) and rec['block'].get('hidden') == 'yes':
            return 'hidden event (not shown to the player)'
        return self.display_name('event', eid, rec) or eid

    def event_sends(self, kind, key):
        """The events a definition sends (forward), with option, scope and delay. Only this definition is
        read: the answer for one decision does not depend on the size of the game."""
        rec = self.index().get(kind, {}).get(key)
        b = rec.get('block') if rec else None
        if not isinstance(b, Block) or b.text.find('_event', b.start, b.end) < 0:
            return []
        try:
            return self._event_calls(b)
        except CopilotError:
            return []

    def _event_texts(self, key, block):
        """(description texts, options) of an event, read from its own fields the way its title is:
        `desc = KEY` or every `desc = { text = KEY … }` (the game picks one by trigger), else the key
        spelled <id>.desc or <id>_desc; options = [dict(key, text)] for each option whose `name` has a text."""
        keys, options = [], []
        for e in block.entries():
            if e.key == 'desc':
                ref = e.value.get('text') if isinstance(e.value, Block) else e.value
                if isinstance(ref, str):
                    keys.append(ref)
            elif e.key == 'option' and isinstance(e.value, Block):
                ref = e.value.get('name')
                if ref is None and e.value.block('name') is not None:
                    ref = e.value.block('name').get('text')
                if isinstance(ref, str) and self.name(ref) and not any(o['key'] == ref for o in options):
                    options.append(dict(key=ref, text=self.name(ref)))
        texts = list(dict.fromkeys(t for t in map(self.name, keys) if t))
        if not texts:
            texts = [t for t in (self.name(key + '.desc'), self.name(key + '_desc')) if t][:1]
        return texts, options

    @staticmethod
    def _state_scope_keys(block, limit=64):
        """Numbers used as a scope (`64 = { … }`) anywhere in a definition, as text. The keys right under
        random_list are weights (50 = a 50 in N chance), not states, and are left out."""
        out = []

        def walk(b, weights, level):
            for e in b.entries():
                if isinstance(e.value, Block) and e.key not in PRUNE_DEEP:
                    k = e.key or ''
                    if not weights and k.isascii() and k.isdigit() and len(k) <= 4 and k not in out:
                        out.append(k)
                    if level < limit:
                        walk(e.value, k == 'random_list', level + 1)
        walk(block, False, 0)
        return out

    def readable(self, row, text, block=None):
        """Names for what a definition only numbers or leaves to the game: state ids (capital = 357 ->
        New England), custom tooltips, and [placeholders] that the game fills in while it runs.
        `block` is the definition `text` was rendered from: with it, numbers used as a scope are read
        from the script itself, so a random_list weight is not taken for a state."""
        loc = self.localisation()
        ids = re.findall(r'(?<![\w.])(?:capital|state|owns_state|controls_state|has_full_control_of_state|set_capital|transfer_state|add_state_core|remove_state_core|state_target)\s*=\s*(\d+)', text)
        for lst in re.findall(r'(?<![\w.])(?:states|targets|state_list)\s*=\s*\{([\d\s]+)\}', text):
            ids += lst.split()
        try:
            ids += self._state_scope_keys(block) if isinstance(block, Block) else re.findall(r'(?:^|[\s{])(\d{1,4})\s*=\s*\{', text)
        except CopilotError:
            pass
        names = {}
        for sid in dict.fromkeys(ids):
            name = clean(loc.get(f'STATE_{sid}'))
            if name:
                names[str(sid)] = name
        if names:
            _capped(row, 'state_names', names, 20)
        tooltips = {}
        for tk in dict.fromkeys(re.findall(r'(?<![\w.])(?:custom_modifier_tooltip|custom_effect_tooltip|custom_trigger_tooltip|tooltip)\s*=\s*([A-Za-z0-9_.\-]+)', text)):
            tt = self.name(tk)
            if tt:
                tooltips[tk] = tt
        if tooltips:
            _capped(row, 'custom_tooltips', tooltips, 12)
        holders = sorted({m for m in re.findall(r'\[[A-Za-z_.][^\[\]]{0,60}\]', ' '.join(str(row.get(k) or '') for k in ('name', 'description')))})
        if holders:
            _capped(row, 'placeholders', holders, 8)
            row['placeholders_note'] = 'Filled in by the game while it runs (a state, a leader, a country); not text to quote.'

    @staticmethod
    def _rec_matches(rec, category='', file=''):
        if category:
            cl = category.strip().lower()
            alts = {cl, 'academy_spirit', 'army_academy_spirit'} if cl in ('academy_spirit', 'army_academy_spirit') else {cl}
            fields = [str(rec.get(x) or '').lower() for x in ('category', 'folder', 'tree', 'track', 'specialization', 'doc', 'event_type', 'file')]
            if not any(a in f for a in alts for f in fields if f):
                return False
        if file:
            fl = file.strip().lower()
            if fl not in str(rec.get('file') or '').lower():
                return False
        return True

    def _plain(self, kind, key, rec):
        # (lower-case definition text with whitespace collapsed and none around = < >, the comment-free
        # text it was made from), for text search. Made on request and not kept: a copy of both for every
        # definition held about twice the game script in memory for as long as the server ran.
        if isinstance(rec.get('block'), Block):
            # Comments are not rules: commented-out code (BRA_execute_the_cohen_plan) must not match.
            raw = re.sub(r'#[^\n]*', '', rec['block'].raw(10 ** 9))
        else:
            raw = rec.get('text', '')
        return _squash(raw), raw

    def _skipped_near(self, parts, category='', file=''):
        """The skipped definitions a lookup is about: their key holds one of the query parts, or their
        file matches the category / file filter. As a report like skipped_report(), or None."""
        filters = [f.strip().lower() for f in (category, file) if f and f.strip()]
        lows = [p.lower() for p in parts if p not in ('*', 'all')]
        near = [row for row in self.skipped
                if (row.get('key') and any(p in row['key'].lower() or p.replace(' ', '_') in row['key'].lower() for p in lows))
                or (filters and any(f in row['file'].lower().replace('\\', '/') for f in filters))]
        if not near:
            return None
        return dict(count=len(near), items=near[:5],
                    note='These definitions or files match the query but could not be read, so they are missing from this answer.')

    def search_text(self, kind, query, limit=10, category='', file=''):
        """Definitions whose text contains the query ("ruling_party = fascism", "MTG_work_with_the_bund",
        "smuggled_weapons"): which focuses, events, decisions … do or check something, with where it stands."""
        idx = self.index()
        if kind == 'wiki':
            self.wiki()
        kinds = tuple(k for k in KINDS if k not in ON_REQUEST_KINDS) if kind == 'any' else (kind,)
        q = _squash(query.strip())
        # The longest unbroken piece of the query has to stand in a definition for the query to match it.
        # That is tested on the file's own text, so only the few candidates are copied and normalised.
        needle = max(re.split(r'[\s=<>]+', q), key=len, default='')
        lowered = (None, None)  # (a file's text, its lower-case form); the definitions of one file follow each other
        found = []
        for k in kinds:
            for key, rec in idx[k].items():
                if not self._rec_matches(rec, category, file):
                    continue
                b = rec.get('block')
                candidate = True
                if needle and isinstance(b, Block):
                    if lowered[0] is not b.text:
                        low = b.text.lower()
                        # A character whose lower-case form is longer would shift every position after it.
                        lowered = (b.text, low if len(low) == len(b.text) else None)
                    if lowered[1] is not None:
                        candidate = lowered[1].find(needle, b.start, b.end) >= 0
                n = self._plain(k, key, rec)[0].count(q) if candidate else 0
                if not n and q in _squash(key.lower()):
                    # The definition's own name (an on_action such as on_send_volunteers is not in its text).
                    n = 1
                if n:
                    found.append((k in SECONDARY_KINDS, k, key, rec, n))
        found.sort(key=lambda x: (x[0], x[1], x[2]))
        items = []
        for _, k, key, rec, n in found[:limit]:
            name = rec.get('title') if k in ('documentation', 'wiki') else (self.event_label(key) if k == 'event' else self.display_name(k, key, rec))
            row = dict(kind=k, key=key, name=name or key, matches=n)
            for x in ('category', 'tree', 'folder'):
                if rec.get(x) is not None:
                    row[x] = rec[x]
            # The place in the original text: find the first word of the query, show the lines around it.
            raw = self._plain(k, key, rec)[1]
            m = re.search(_text_pattern(query), raw, re.I)
            if m:
                # The line before the match (its context, e.g. limit = {), the match, and what follows.
                line = raw.rfind('\n', 0, m.start())
                start = raw.rfind('\n', 0, line) + 1 if line > 0 else 0
                snippet = re.sub(r'\s+', ' ', raw[start:m.end() + 140]).strip()
                put(row, 'where', snippet, 300)
            row['file'] = rec.get('file')
            items.append(row)
        out = dict(query=query.strip(), kind=kind, match='text', total=len(found), truncated=len(found) > limit, items=items,
                   detail='definitions whose text contains the query (spaces around = < > and case are ignored); look one up by key for the whole definition')
        skipped = self.skipped_report()
        if skipped:
            # With or without a hit: what could not be read was not searched, so "nothing else matches" is not known.
            out['skipped_game_files'] = dict(skipped, note='These game files or definitions could not be read: their text was not searched.')
        return out

    def wiki(self):
        """The wiki copy in the game folder (wiki/*.html): article pages only, as plain text. Loaded on
        request (kind="wiki"); 168 articles from 2016, before the game was released."""
        idx = self.index()
        if not idx['wiki']:
            import html as htmllib
            for path in sorted((self.game_dir / 'wiki').glob('*.html')):
                if '%3A' in path.name:
                    continue  # Category:, File:, Special: pages
                raw = self._text(path) or ''
                m = re.search(r'<title>([^<]*)</title>', raw)
                title = htmllib.unescape(m.group(1)).replace(' - Hearts of Iron 4 Wiki', '').strip() if m else path.stem
                start = raw.find('mw-content-text')
                body = _without_elements(raw[start if start >= 0 else 0:], ('script', 'style'))
                # `[^<>]`: a page of stray `<` is given up on at once instead of being rescanned from every one.
                text = re.sub(r'\s+', ' ', htmllib.unescape(re.sub(r'<[^<>]+>', ' ', body))).strip()
                text = re.sub(r'^mw-content-text"[^>]*>\s*', '', text)
                idx['wiki'][path.stem] = dict(title=title, text=text, file=str(path.relative_to(self.game_dir)))
        return idx['wiki']

    def _sub_technology_of(self, key):
        """The technologies that list `key` in their sub_technologies = { }."""
        if getattr(self, '_sub_techs', None) is None:
            out = {}
            for parent, rec in self.index()['technology'].items():
                for sub in rec['block'].blocks('sub_technologies'):
                    for x in sub.bare():
                        if isinstance(x, str) and parent not in out.setdefault(x, []):
                            out[x].append(parent)
            self._sub_techs = out
        return self._sub_techs.get(key, [])

    def lookup(self, kind, query, limit=10, max_chars=3000, offset=0, category='', file=''):
        idx = self.index()
        if kind == 'wiki':
            self.wiki()
        # Engine constants are numerous and terse: searched on request, or for a key nothing else matches.
        kinds = tuple(k for k in KINDS if k not in ON_REQUEST_KINDS) if kind == 'any' else (kind,)
        secondary = set(SECONDARY_KINDS) if kind == 'any' else set()
        q = query.strip()
        parts = list(dict.fromkeys(p.strip() for p in q.split(',') if p.strip())) if ',' in q else [q]
        wildcard = len(parts) == 1 and parts[0].lower() in ('*', 'all') and bool(category or file)
        lows = [p.lower() for p in parts]
        unders = [p.replace(' ', '_') for p in lows]

        def search(kinds, wanted):
            # Each definition once, however many ways it matches: (rank per matching part, kind, key, record).
            found = []
            for k in kinds:
                for key, rec in idx[k].items():
                    if not self._rec_matches(rec, category, file):
                        continue
                    if wildcard:
                        found.append(({0: 3}, k, key, rec))
                        continue
                    ranks = {}
                    for i in wanted:
                        rank = self._match(k, key, rec, parts[i], lows[i], unders[i], texts=True)
                        if rank is not None:
                            ranks[i] = rank
                    if ranks:
                        found.append((ranks, k, key, rec))
            return found

        found = search(kinds, range(len(parts)))
        matched = {i for ranks, _, _, _ in found for i in ranks}
        constants_searched = False
        if kind == 'any' and not wildcard and not (category or file) and len(matched) < len(parts):
            constants_searched = True
            found += search(('define',), [i for i in range(len(parts)) if i not in matched])
            matched = {i for ranks, _, _, _ in found for i in ranks}
        # Keys of a batch that matched nothing, so a mistyped key does not vanish among the hits of the others.
        missing = [] if wildcard else [p for i, p in enumerate(parts) if i not in matched]
        # A part that is a definition's own key is not read as loose words as well ("SPR_filler_00" would
        # match every key with "spr" and "filler" in it and make a complete answer look cut).
        keyed = {i for ranks, _, _, _ in found for i, rank in ranks.items() if rank < 2}
        ranked = []
        for ranks, k, key, rec in found:
            best = min((rank for i, rank in ranks.items() if rank < 4 or i not in keyed), default=None)
            if best is not None:
                ranked.append((best, k, key, rec))
        # Exact matches first (key, key in another case, exact name), then fragments by kind and key.
        exact = sorted((x for x in ranked if x[0] < 3), key=lambda x: x[0])
        hits = exact + sorted((x for x in ranked if x[0] == 3), key=lambda x: (x[1] in secondary, x[1], x[2]))
        # Then definitions that contain every word of a multi-word query ("fuel base", "port fuel").
        hits += sorted((x for x in ranked if x[0] == 4), key=lambda x: (x[1] in secondary, x[1], x[2]))
        defines_only = bool(hits) and all(k == 'define' for _, k, _, _ in hits)
        # How many hits still get their full text. `limit` plays no part: it cuts rows, never the detail of a row.
        few = 12 if defines_only else (max(3, min(len(parts), 12)) if len(parts) > 1 else 3)
        all_detailed = len(hits) <= few
        # A definition found by its own key always gets its definition: it cannot be narrowed any further.
        # Definitions that only carry the same display name get theirs while they are few.
        namesakes = sum(1 for x in exact if x[0] == 2)
        names_detailed = 0 < namesakes <= few
        # Helpers, other common/ files and documentation never take a full definition away from the
        # definitions a player sees: those count alone against `few`.
        primary_hits = [x for x in hits if x[1] not in secondary]
        primary_detailed = bool(secondary) and 0 < len(primary_hits) <= few
        items = []
        detailed_rows = 0
        offset_used = False
        for rank, k, key, rec in hits[:limit]:
            detailed = all_detailed or rank < 2 or (names_detailed and rank == 2) or (primary_detailed and k not in secondary)
            detailed_rows += bool(detailed)
            if k in ('documentation', 'wiki'):
                # Text, not a definition: the game's documentation entry or an old wiki page.
                row = dict(kind=k, key=key, name=rec.get('title') or key)
                if rec.get('doc'):
                    row['doc'] = rec['doc']
                if rec.get('scopes'):
                    _capped(row, 'scopes', rec['scopes'], 6)
                if detailed:
                    _page(row, 'text', rec.get('text', ''), offset, max_chars)
                    offset_used = True
                    row['file'] = rec['file']
                if k == 'wiki':
                    row['warning'] = WIKI_WARNING
                items.append(row)
                continue
            row = dict(kind=k, key=key, name=self.display_name(k, key, rec))
            short = self.name(key + '_short')
            if short and short != row['name']:
                # The Ship Designer and equipment buttons show this label ("Fire Control III" for "Ballistic Computer").
                row['short_name'] = short
            row.update({x: rec[x] for x in ('category', 'tree', 'trees', 'folder', 'track', 'roles', 'event_type', 'specialization', 'parents') if rec.get(x) is not None})
            if k == 'technology' and isinstance(rec.get('block'), Block):
                b = rec['block']
                wanted = [v for e in b.blocks('enable_equipments') for v in e.bare()]
                # equipment_costs answers for at most 12 keys a call; asked in steps, so the row can say how many there are.
                enabled = [r for i in range(0, len(wanted), 12) for r in self.equipment_costs(wanted[i:i + 12])]
                if enabled:
                    _capped(row, 'enables_equipment', enabled, 12)
                for x in ('start_year', 'research_cost'):
                    if isinstance(b.get(x), (int, float)) and not isinstance(b.get(x), bool):
                        row[x] = b.get(x)
                if rec.get('leads_from'):
                    row['prerequisite_techs'] = rec['leads_from']
                    if len(rec['leads_from']) > 1:
                        # Path parents and dependencies are one list in the index; the files do not say more.
                        row['prerequisite_techs_note'] = ('Every technology that leads to it or that it lists as a dependency. Whether all of '
                                                          'them or only one must be researched is not read from the files: check the research screen.')
                elif self._sub_technology_of(key):
                    row['prerequisite_techs_note'] = ('No technology leads to it and it lists no dependency, but it is a sub-technology of '
                                                      + ', '.join(self._sub_technology_of(key)[:4]) + ': whether that one must be researched first is not read from the files.')
                else:
                    row['prerequisite_techs_note'] = 'No technology leads to it: nothing has to be researched before it (it is the first in its branch).'
                if b.block('folder') is None:
                    # No folder: the game does not show it in the research screen (rocket_engines in 1.19).
                    row['in_tech_tree'] = False
                if b.block('allow') is not None:
                    put(row, 'allow', render(b.block('allow')), 200)
            if rec.get('country_names'):
                names = rec['country_names']
                row['country_names'] = dict(list(names.items())[:8])
                if len(names) > 8:
                    row['country_names_total'] = len(names)
            if k == 'focus' and isinstance(rec.get('block'), Block):
                # A focus `cost` is in focus points, not days: NFocus.FOCUS_POINT_DAYS (7) days each.
                cost = rec['block'].get('cost')
                if isinstance(cost, (int, float)) and not isinstance(cost, bool):
                    row['days'] = round(cost * self.focus_point_days())
                if detailed:
                    # What the focus opens: a focus whose own reward looks redundant can be the only way to a research slot.
                    nxt = self.focus_leads_to(key)
                    if nxt:
                        row['leads_to'] = nxt[:FOCUS_NEXT]
                        if len(nxt) > FOCUS_NEXT:
                            row['leads_to_total'] = len(nxt)
            if detailed and k == 'define':
                row.pop('name', None)
                # A long list of constants continues like any definition, a page of DEFINE_CHARS at a time.
                _page(row, 'definition', rec['text'], offset, min(DEFINE_CHARS, max_chars))
                offset_used = True
                row['file'] = rec['file']
            elif k == 'event' and detailed:
                if rec['block'].get('hidden') == 'yes':
                    # Hidden events run in the background and are never shown, so they have no title.
                    row['hidden'] = True
                    if row.get('name') in (None, key):
                        row['name'] = 'hidden event (not shown to the player)'
                sends = self.event_sends('event', key)
                if sends:
                    _capped(row, 'sends', [dict(s, name=self.event_label(s['event'])) for s in sends], 8)
                senders = self.event_senders().get(key, [])
                if senders:
                    # The option's text next to its key, where it has one.
                    row['sent_by'] = [dict(s, **({'option_text': self.name(s['option'])} if s.get('option') and self.name(s['option']) else {}))
                                      for s in senders[:6]]
                    if len(senders) > 6:
                        row['sent_by_total'] = len(senders)
                else:
                    # Empty is "not found where this tool looks", not "nothing sends it".
                    row['sent_by_note'] = ('No sender found in ' + self.SENDERS_SEARCHED + '. History files and what the game '
                                           'fires from its own code were not searched, so other senders may exist.')
                if rec['block'].get('is_triggered_only') != 'yes' and rec['block'].block('trigger') is not None:
                    # Not only sent: the game checks its trigger itself and fires it (mean_time_to_happen = how long on average).
                    mtth = rec['block'].block('mean_time_to_happen')
                    row['fires_by_itself'] = ('the game fires it when its trigger holds' +
                                              (f', after {mtth.get("days") or mtth.get("months")} {"days" if mtth.get("days") else "months"} on average' if mtth is not None and (mtth.get('days') or mtth.get('months')) else ''))
                row['scopes_note'] = EVENT_SCOPES
                descs, options = self._event_texts(key, rec['block'])
                if descs:
                    put(row, 'description', descs[0], 600)
                    if len(descs) > 1:
                        row['description_note'] = f'One of {len(descs)} texts: the game picks by the trigger of each desc in the definition.'
                if options:
                    _capped(row, 'options', options, 8)
                full = render(rec['block'], definition=True)
                _page(row, 'definition', full, offset, max_chars)
                offset_used = True
                row['file'] = rec['file']
                self.readable(row, full, rec['block'])
                if 'effect_tooltip' in full:
                    row['effect_tooltip_note'] = EFFECT_TOOLTIP_NOTE
            elif detailed and k == 'adjacency_rule':
                row.update(self.adjacency_detail(rec))
                row['file'] = rec['file']
            elif detailed and k in DOCTRINE_KINDS:
                row.update(self.doctrine_detail(k, key, rec, whole=rank < 2 or (names_detailed and rank == 2)))
                row['file'] = rec['file']
            elif detailed:
                desc = (self.name(rec['desc_key']) if rec.get('desc_key') else None) or self.name(key + '_desc')
                if desc:
                    put(row, 'description', desc, 600)
                if k == 'game_definition' and rec.get('folder') == 'military_industrial_organization/organizations':
                    inc = rec['block'].get('include')
                    if isinstance(inc, str):
                        row['included_from'] = inc
                    traits = self.mio_traits(key)
                    if traits:
                        row['traits'] = [dict(key=tk, **{x: v for x, v in tv.items() if v is not None}) for tk, tv in list(traits.items())[:25]]
                        if len(traits) > 25:
                            row['traits_total'] = len(traits)
                full = render(rec['block'], definition=True)
                labels = self.modifier_labels(full)
                if labels:
                    row['modifier_labels'] = labels
                    # The label right after the value as well ("political_power_cost = 1 (Daily Political
                    # Power Cost)"): a separate list next to the definition is easy to overlook.
                    full = re.sub(r'(?<![\w.])([A-Za-z_][A-Za-z0-9_]*)(\s*=\s*)([^\s{}]+)',
                                  lambda m: m.group(0) + (f' ({labels[m.group(1)]})' if m.group(1) in labels else ''), full)
                self.readable(row, full, rec['block'])
                if 'effect_tooltip' in full:
                    row['effect_tooltip_note'] = EFFECT_TOOLTIP_NOTE
                if k in ('focus', 'decision', 'scripted_effect'):
                    sends = self.event_sends(k, key)
                    if sends:
                        _capped(row, 'sends_events', [dict(s, name=self.event_label(s['event'])) for s in sends], 8)
                # Long definitions continue on request instead of being lost.
                _page(row, 'definition', full, offset, max_chars)
                offset_used = True
                row['file'] = rec['file']
            items.append(row)
        narrow = 'narrow the query (≤3 hits, ≤12 for kind=define) for definitions'
        if not hits:
            detail = 'no match'
            if constants_searched:
                detail += ' (engine constants were searched as well)'
            elif kind == 'any' and (category or file):
                detail += ' (with a category or file filter the engine constants are left out: ask with kind="define" for those)'
        elif detailed_rows == len(items):
            detail = 'full definitions'
        elif primary_detailed:
            detail = 'full definitions for the game rules hit; names only for helpers, other common/ files and documentation'
        elif detailed_rows and namesakes and not names_detailed:
            detail = (f'full definition for the exact key, names only for the other hits ({namesakes} definitions carry the same name: '
                      'add kind or category to pick one); ' + narrow)
        elif detailed_rows:
            detail = 'full definition for the exact match, names only for the other hits; ' + narrow
        else:
            detail = 'names only; ' + narrow
        keys_cut = sum(1 for x in hits[limit:] if x[0] < 2)
        if keys_cut:
            detail += f'; {keys_cut} more of the keys asked for lie beyond limit={limit}: raise limit or ask for them in another call'
        out = dict(query=q, kind=kind, total=len(hits), truncated=len(hits) > limit, detail=detail, items=items)
        if missing and len(parts) > 1:
            out['not_found'] = missing
        if offset and not offset_used:
            out['offset_note'] = ('offset was not applied: it continues one long definition or text (definition_next_offset, '
                                  'text_next_offset), and no row of this answer has one.')
        if category:
            out['category_filter'] = category
        if file:
            out['file_filter'] = file
        skipped = self.skipped_report()
        if skipped:
            # No hit, or a key of the batch without one: anything skipped may be what was asked for. With
            # hits for everything, only what the query itself points at.
            near = skipped if not hits or missing else self._skipped_near(parts, category, file)
            if near:
                out['skipped_game_files'] = near
        return out


def _capped(row, field, values, limit):
    """Set row[field] to the first `limit` of `values` (a list or a dict); a cut is said as <field>_total."""
    row[field] = dict(list(values.items())[:limit]) if isinstance(values, dict) else list(values[:limit])
    if len(values) > limit:
        row[field + '_total'] = len(values)
    return row


def _page(row, field, full, offset, limit):
    """Set row[field] to the page of `full` that starts at `offset`: at most `limit` characters, cut at a
    line or token boundary. <field>_next_offset is where this page really ended (the white space at the
    cut is skipped), so the pages joined give the whole text; <field>_chars is its length. An offset at
    or past the end gives an empty page that says so, never an empty text that reads as the whole one."""
    if offset and offset >= len(full):
        row[field] = ''
        row[field + '_chars'] = len(full)
        row[field + '_offset'] = offset
        row[field + '_offset_note'] = f'offset {offset} is past the end of this text ({len(full)} characters): nothing lies there.'
        return row
    text, dropped = cut(full[offset:] if offset else full, limit)
    row[field] = text
    nxt = offset + len(text)
    while nxt < len(full) and full[nxt].isspace():
        nxt += 1
    if dropped and nxt < len(full):
        row[field + '_truncated'] = True
        row[field + '_next_offset'] = nxt
    if (dropped and nxt < len(full)) or offset:
        row[field + '_chars'] = len(full)
    if offset:
        row[field + '_offset'] = offset
    return row


def _without_elements(text, tags):
    """`text` without <tag …>…</tag> for each of `tags`. One pass with str.find: an opener that is never
    closed is left alone, where a regular expression rescanned the rest of the page for every such opener."""
    for tag in tags:
        opener, closer = '<' + tag, '</' + tag + '>'
        out, pos = [], 0
        while True:
            a = text.find(opener, pos)
            b = text.find(closer, a) if a >= 0 else -1
            if b < 0:
                break
            out += [text[pos:a], ' ']
            pos = b + len(closer)
        out.append(text[pos:])
        text = ''.join(out)
    return text


def _text_pattern(query):
    # The query as a regex that allows any whitespace where the query has some, and around = < >.
    parts = re.split(r'(\s+|[=<>])', query.strip())
    out = []
    for part in parts:
        if not part or part.isspace():
            out.append(r'\s*' if part else '')
        elif part in '=<>':
            out.append(r'\s*' + re.escape(part) + r'\s*')
        else:
            out.append(re.escape(part))
    return ''.join(out)


def _squash(text):
    text = re.sub(r'\s+', ' ', text.lower())
    return re.sub(r'\s*([=<>])\s*', r'\1', text)


def _delay(block):
    """The delay of an event call (country_event = { id = x days = 180 random_days = 10 }) as text."""
    parts = []
    for k in ('days', 'hours', 'random_days', 'random_hours'):
        v = block.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v:
            parts.append(f'{v:g} {k.replace("_", " ")}')
    return ', '.join(parts) or None


def words_match(query, haystack):
    """Every word of a query of two or more words appears in the text (underscores count as spaces)."""
    words = [w for w in re.split(r'[\s_]+', query) if len(w) >= 3]
    hay = haystack.replace('_', ' ')
    return len(words) >= 2 and all(w in hay for w in words)


def _atom(v):
    if v is None:
        return ''
    if isinstance(v, str) and (not v or re.search(r'[\s{}=<>"]', v)):
        return '"' + v.replace('"', '\\"') + '"'
    return 'yes' if v is True else str(v)


# Deeper than any real script nests. A block below that is named as left out instead of
# running the renderer out of stack on a malformed or hostile file.
RENDER_DEPTH = 64


def render(block: Block, depth=0, definition=False) -> str:
    """Compact Clausewitz text of a block without AI weights and debug log lines.
    definition=True is for a whole definition (a decision, focus, idea…): its own
    presentation keys (icon, position, name…) are left out too, at its top level only."""
    prune = PRUNE if definition and depth == 0 else PRUNE_DEEP
    parts = []
    for e in block.entries():
        if e.key in prune:
            continue
        if isinstance(e.value, Block):
            if depth >= RENDER_DEPTH:
                parts.append(('' if e.key is None else f'{e.key} {e.operator} ') + f'{{ (nested deeper than {RENDER_DEPTH} levels: not shown) }}')
                continue
            inner = render(e.value, depth + 1, definition)
            text = '{ ' + inner + ' }' if inner else '{ }'
        else:
            text = _atom(e.value)
        parts.append(text if e.key is None else f'{e.key} {e.operator} {text}'.rstrip())
    return ' '.join(parts)


def number_or_none(v):
    """A saved or scripted number, or None (text, a block, a boolean)."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


@fresh_cache(_game_sources, maxsize=2)
def game_data(game_dir: Path | None):
    return GameData(game_dir) if game_dir is not None else None


# Blocks that keep the scope of the block around them (control flow, not a scope change).
SAME_SCOPE = {'if', 'else_if', 'else', 'limit', 'hidden_effect', 'effect_tooltip', 'random', 'random_list', 'and', 'or', 'not'}


def _core_grants(block):
    """{state id | None: {recipient, …}} for every `add_core_of = X` effect of a decision.
    The state is the nearest enclosing `<state id> = { }` scope; None means the decision's
    own target state (FROM, or no explicit state). Keys under random_list are weights,
    not states, and only an entry whose key is add_core_of counts (not a flag name).
    `PREV` is resolved to ROOT where the state scope was entered straight from the
    country taking the decision; anywhere else it stays PREV (unknown)."""
    grants = {}

    def walk(b, state, root_here, prev, weights=False, top=False):
        # root_here: this block is in the scope of the country taking the decision;
        # prev: what PREV means here ('ROOT' or None = unknown).
        for e in b.entries():
            if e.key == 'add_core_of' and not isinstance(e.value, Block):
                who = prev if e.value == 'PREV' and prev else e.value
                grants.setdefault(state, set()).add(str(who))
            elif isinstance(e.value, Block) and e.key not in PRUNE_DEEP:
                key = e.key or ''
                if top or weights or key.lower() in SAME_SCOPE:
                    walk(e.value, state, root_here, prev, weights=key == 'random_list' and not weights)
                elif key == 'ROOT':
                    walk(e.value, state, True, None)
                elif key == 'FROM' or (key.isascii() and key.isdigit()):
                    walk(e.value, None if key == 'FROM' else int(key), False, 'ROOT' if root_here else None)
                else:
                    walk(e.value, state, False, None)
    walk(block, None, True, None, top=True)
    return grants


def _core_states(block, tags=('ROOT',), grants=None):
    """State IDs a decision cores for one of `tags` (ROOT = the country taking it)."""
    targets = block.block('targets')
    found = set()
    for state, recipients in (_core_grants(block) if grants is None else grants).items():
        if recipients & set(tags):
            found |= {x for x in (targets.bare() if targets is not None else []) if isinstance(x, int)} if state is None else {state}
    return found


def core_decisions(gd: GameData, tag=None):
    """Decisions whose effect gives the country taking them a core on a state:
    `add_core_of = ROOT`, or `add_core_of = <tag>` for that `tag`. A core handed to
    another country is not a core option. Without `tag`, an explicit recipient counts
    only for the country the decision is named after (TAG_ prefix of key or category)."""
    if getattr(gd, '_core', None) is None:
        rows = []
        for key, rec in gd.index()['decision'].items():
            try:
                grants = _core_grants(rec['block'])
            except CopilotError:
                gd._skip(rec['file'], 'a definition in this file cannot be parsed', key)
                continue
            if grants:
                rows.append(dict(key=key, category=rec.get('category'), block=rec['block'], grants=grants))
        gd._core = rows
    out = []
    for r in gd._core:
        tags = ('ROOT', tag) if tag else ('ROOT', r['key'].split('_')[0], str(r['category'] or '').split('_')[0])
        states = _core_states(r['block'], tags, r['grants'])
        if states:
            out.append(dict(key=r['key'], category=r['category'], block=r['block'], states=states))
    return out
