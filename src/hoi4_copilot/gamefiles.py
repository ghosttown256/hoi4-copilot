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
LOC_STRICT = re.compile(r'^\s*([A-Za-z0-9_.\-]+):\d*\s+"([^"\\]*(?:\\.[^"\\]*)*)"\s*(?:#.*)?$')
LOC_LINE = re.compile(r'^\s*([A-Za-z0-9_.\-]+):\d*\s+"(.*)"\s*(?:#.*)?$')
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
DOCTRINE_KINDS = ('grand_doctrine', 'subdoctrine', 'doctrine_track')
# Keys of doctrine definitions that are structure/presentation, not effects.
DOCTRINE_META = {'visible', 'track', 'tracks', 'folder', 'name', 'description', 'icon', 'xp_cost', 'xp_type', 'available', 'ai_will_do', 'rewards', 'milestones', 'background', 'icon_frame', 'mastery'}
DEFINE_TABLE = re.compile(r'^(N[A-Za-z_]+)\s*=\s*\{')
DEFINE_LINE = re.compile(r'^\s*([A-Z][A-Z0-9_]*)\s*=\s*(.*?)\s*$')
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


def lenient_parse(text: str) -> Block:
    """Parse game script the way the engine tolerates it: stray closing braces are
    dropped and unclosed blocks are closed at end of file."""
    try:
        return parse(text)
    except CopilotError:
        pass
    out = []; depth = 0; last = 0
    for m in STRUCTURE.finditer(text):
        if m.start() < last:
            continue  # inside the removed remainder of an unterminated-quote line
        tok = m.group()
        if tok == '{':
            depth += 1
        elif tok == '}':
            if depth == 0:
                out.append(text[last:m.start()]); last = m.end(); continue
            depth -= 1
        elif tok == '"':
            # Unterminated quote: cut the line's remainder.
            end = text.find('\n', m.start())
            out.append(text[last:m.start()]); last = end if end >= 0 else len(text)
    out.append(text[last:])
    return parse(''.join(out) + '\n' + '}' * depth)


CLEAN_LOC = re.compile(r'§[A-Za-z!]|£[A-Za-z0-9_|]+')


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
    return files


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


class GameData:
    def __init__(self, game_dir: Path):
        self.game_dir = Path(game_dir)
        self._loc = None
        self._index = None
        # Game files and definitions that could not be used: dict(file, reason[, key]).
        # A lookup that finds nothing says so instead of looking like "does not exist".
        self.skipped: list[dict] = []

    def _skip(self, path, reason, key=None):
        try:
            file = str(Path(path).relative_to(self.game_dir))
        except ValueError:
            file = str(path)
        row = dict(file=file, reason=reason)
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

    def skipped_report(self, limit=5):
        """What was left out of the index, for status and for lookups without a hit."""
        self.index()
        self.localisation()
        if not self.skipped:
            return None
        return dict(count=len(self.skipped), items=self.skipped[:limit],
                    note='These game files or definitions could not be read and are missing from lookups and rule checks.')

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
        return out[:12]

    def idea_name(self, key):
        """The in-game name of an idea or national spirit, following its `name = LOC_KEY` field when the key has no text."""
        rec = self.index()['idea'].get(key)
        return self.display_name('idea', key, rec) if rec is not None else self.name(key)

    def index(self):
        if self._index is not None:
            return self._index
        idx = {k: {} for k in KINDS}

        screened = {}

        def usable(block, path, key=None):
            # A definition with a typo anywhere inside is left out and reported, so it
            # cannot fail later inside an unrelated tool. A file is screened once; only
            # a file with something suspicious has its definitions checked one by one.
            text = block.text
            flagged = screened.get(id(text))
            if flagged is None:
                flagged = screened[id(text)] = suspicious(text)
            if not flagged or sound(block):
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
            # (a focus `id`), called only once the block is known to parse.
            if not usable(block, path, key if isinstance(key, str) else fixed.get('tree')):
                return
            if callable(key):
                key = key(block)
            if not isinstance(key, str) or key.startswith('@') or key in idx[kind]:
                return
            idx[kind][key] = dict(block=block, file=str(path.relative_to(self.game_dir)), **fixed, **(extra(block) if extra else {}))

        def roots(sub):
            for path in self._files(sub):
                text = self._text(path)
                if text is None:
                    continue
                try:
                    yield path, lenient_parse(text)
                except CopilotError as ex:
                    self._skip(path, f'the file cannot be parsed ({ex.message})')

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
            for category, cat in kids(root.block('ideas'), path, 'ideas') or []:
                for key, block in kids(cat, path, category) or []:
                    add('idea', key, block, path, lambda b: dict(name_key=b.get('name')) if isinstance(b.get('name'), str) else {}, category=category)
        # Characters (country leaders, advisors, generals): characters = { KEY = { name = … } }.
        for path, root in roots('characters'):
            for key, block in kids(root.block('characters'), path, 'characters') or []:
                roles = [r for r in ('country_leader', 'advisor', 'corps_commander', 'field_marshal', 'navy_leader', 'scientist') if block.block(r) is not None]
                add('character', key, block, path, name_key=block.get('name') if isinstance(block.get('name'), str) else key, roles=roles or None)
        # Generic and shared character templates (history/general/*.txt: generate_character = { token_base = … }).
        gen_dir = self.game_dir / 'history' / 'general'
        if gen_dir.is_dir():
            for path in sorted(gen_dir.glob('*.txt')):
                text = self._text(path)
                if text is None:
                    continue
                try:
                    root = lenient_parse(text)
                except CopilotError as ex:
                    self._skip(path, f'the file cannot be parsed ({ex.message})')
                    continue
                for container in [root] + [b for _, b in root.children()]:
                    for gc in container.blocks('generate_character'):
                        key = gc.get('token_base')
                        if not isinstance(key, str) or key in idx['character']:
                            continue
                        roles = [r for r in ('country_leader', 'advisor', 'corps_commander', 'field_marshal', 'navy_leader', 'scientist') if gc.block(r) is not None]
                        add('character', key, gc, path, name_key=gc.get('name') if isinstance(gc.get('name'), str) else key, roles=roles or None)
        # Events (events/*.txt): country/news/state/unit leader events by id, named by their title.
        for path in sorted((self.game_dir / 'events').glob('*.txt')):
            text = self._text(path)
            if text is None:
                continue
            try:
                root = lenient_parse(text)
            except CopilotError as ex:
                self._skip(path, f'the file cannot be parsed ({ex.message})')
                continue
            for etype, block in root.children():
                if not etype.endswith('_event'):
                    continue
                eid = block.get('id')
                title = block.get('title')
                if title is None and block.block('title') is not None:
                    title = block.block('title').get('text')
                if isinstance(eid, (str, int)):
                    add('event', str(eid), block, path, name_key=title if isinstance(title, str) else None, event_type=etype)
        for path, root in roots('technologies'):
            for key, block in kids(root.block('technologies'), path, 'technologies') or []:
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
        text = self._text(path)
        if text:
            try:
                rules = lenient_parse(text).blocks('adjacency_rule')
            except CopilotError as ex:
                rules = []
                self._skip(path, f'the file cannot be parsed ({ex.message})')
            for b in rules:
                add('adjacency_rule', lambda b: b.get('name'), b, path, lambda b: dict(name_key=b.get('name')))
        for path, root in roots('occupation_laws'):
            for key, block in root.children():
                add('occupation_law', key, block, path)
        for path, root in roots('resistance_compliance_modifiers'):
            for key, block in root.children():
                add('compliance_modifier', key, block, path)
        for path, root in roots('buildings'):
            for key, block in kids(root.block('buildings'), path, 'buildings') or []:
                add('building', key, block, path)
        for path, root in roots('state_category'):
            for key, block in kids(root.block('state_categories'), path, 'state_categories') or []:
                add('state_category', key, block, path)
        # Special projects (1.19 facilities): sp_* = { specialization = … special_project_parent = { … } }.
        # A country can have its own name for a project (USA_sp_naval_nuclear_submarine = "USS Nautilus Program").
        for path, root in roots('special_projects/projects'):
            for key, block in root.children():
                if isinstance(block, Block) and block.get('specialization') is not None:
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
        # Two passes: a wrapper key (sub_units, leader_traits, peace_action_modifiers, types) is a container in
        # every file of its folder once one file of that folder holds several definitions in it, so a file
        # that holds a single one (common/units/anti-air.txt: sub_units = { anti_air = { … } }) indexes
        # anti_air rather than the wrapper.
        parsed = []
        for path in _generic_files(self.game_dir):
            text = self._text(path)
            if text is None:
                continue
            try:
                root = lenient_parse(text)
            except CopilotError as ex:
                self._skip(path, f'the file cannot be parsed ({ex.message})')
                continue
            folder = path.relative_to(self.game_dir / 'common').parent.as_posix()
            entries = [(k, b) for k, b in root.children() if isinstance(b, Block)]
            rows = []
            for key, block in entries:
                if key == 'technology_sharing_group' and isinstance(block.get('id'), str):
                    rows.append((key, block, None))
                    continue
                inner = kids(block, path, key) if key in CONTAINERS or len(entries) <= 2 else None
                rows.append((key, block, inner if inner and all(isinstance(b, Block) for _, b in inner) else None))
            parsed.append((path, folder, rows))
        wrappers = {(folder, key) for _, folder, rows in parsed for key, _, inner in rows if inner and len(inner) >= 2}
        for path, folder, rows in parsed:
            for key, block, inner in rows:
                if key == 'technology_sharing_group' and isinstance(block.get('id'), str):
                    add('game_definition', block.get('id'), block, path,
                        lambda b: {k: v for k, v in (('name_key', b.get('name')), ('desc_key', b.get('desc'))) if isinstance(v, str)},
                        folder=folder, category=key)
                elif inner and (len(inner) >= 2 or key in CONTAINERS or (folder, key) in wrappers):
                    for ik, ib in inner:
                        prev = idx['game_definition'].get(ik)
                        if folder == 'on_actions' and prev is not None and prev.get('folder') == 'on_actions':
                            # The game runs every file's block of one on_action (on_send_volunteers is in 00_, 07_nsb_,
                            # 12_wuw_ and 13_goe_on_actions); keep them all, not only the first.
                            prev['block'] = Block(prev['block'].raw(10 ** 8) + '\n' + ib.raw(10 ** 8))
                            prev['also_in'] = prev.get('also_in', []) + [str(path.relative_to(self.game_dir))]
                            continue
                        add('game_definition', ik, ib, path, folder=folder, category=key)
                else:
                    add('game_definition', key, block, path, folder=folder)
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
                        idx['documentation'][key] = dict(text='\n'.join(lines).strip(), file=str(path.relative_to(self.game_dir)), doc=doc, scopes=[scope] if scope else [])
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
        file = str(path.relative_to(self.game_dir))
        table = None
        open_list = None  # (index record, lines so far, brace depth) of an unfinished list
        for line in (self._text(path) or '').splitlines():
            m = DEFINE_TABLE.match(line)
            if m:
                table, open_list = m.group(1), None
                continue
            code, comment = _lua_comment(line)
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
            name = f'{table}.{m.group(1)}' if m and m.group(2) else None
            if name and name not in idx['define']:
                value = m.group(2)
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
                try:
                    root = lenient_parse(_read(path) or '')
                except CopilotError:
                    continue
                for sub in root.blocks('sub_units'):
                    for key, b in sub.children():
                        width = b.get('combat_width')
                        if isinstance(width, (int, float)) and not isinstance(width, bool):
                            out[key] = width
            self._unit_widths = out
        return self._unit_widths

    def _named_blocks(self, sub, container=None):
        # {key: block} of every top-level definition in common/<sub>/*.txt (inside `container = { }` when given).
        out = {}
        for path in self._files(sub):
            try:
                root = lenient_parse(_read(path) or '')
            except CopilotError:
                self._skip(path, 'the file cannot be parsed')
                continue
            for top in ([root] if container is None else root.blocks(container)):
                for key, block in top.children():
                    if isinstance(block, Block):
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

    def mio_traits(self, org):
        """{trait token: {name, bonus}} of a military industrial organisation: its own traits and those of
        the organisation it includes (`include = generic_ship_organization`), with the organisation's own
        `override_trait` fields on top. bonus = the trait's saved-rule blocks as text."""
        if getattr(self, '_mio', None) is None:
            self._mio, self._mio_traits = self._named_blocks('military_industrial_organization/organizations'), {}
        if org in self._mio_traits:
            return self._mio_traits[org]
        chain, key = [], org
        while isinstance(key, str) and key in self._mio and key not in chain and len(chain) < 6:
            chain.append(key)
            key = self._mio[key].get('include')
        fields = {}
        for name in reversed(chain):
            for kind, b in self._mio[name].children():
                if kind not in ('initial_trait', 'trait', 'add_trait', 'override_trait') or not isinstance(b, Block):
                    continue
                token = b.get('token') or (b.get('name') if kind == 'initial_trait' else None)
                if not isinstance(token, str):
                    continue
                have = fields.setdefault(token, {})
                for e in b.entries():
                    if e.key in ('name', 'limit_to_equipment_type', 'equipment_bonus', 'production_bonus', 'organization_modifier'):
                        have[e.key] = e.value
        out = {}
        for token, have in fields.items():
            parts = [f'{k} = {{ {render(v)} }}' for k, v in have.items() if k != 'name' and isinstance(v, Block)]
            label = have.get('name') if isinstance(have.get('name'), str) else token
            out[token] = dict(name=self.name(label) or self.name(token), bonus=cut(' '.join(parts), 260)[0] if parts else None)
        self._mio_traits[org] = out
        return out

    def mio_org_modifiers(self, org):
        """{'initial': {mod: num}, 'traits': {token: {mod: num}}} from a military industrial organisation's
        `organization_modifier` blocks (including inherited `include` chain, `override_trait`, `remove_trait`
        and `delete_included_values`)."""
        if getattr(self, '_mio', None) is None:
            self._mio, self._mio_traits = self._named_blocks('military_industrial_organization/organizations'), {}
        cache = self.__dict__.setdefault('_mio_org_mods', {})
        if org in cache:
            return cache[org]
        chain, key = [], org
        while isinstance(key, str) and key in self._mio and key not in chain and len(chain) < 6:
            chain.append(key)
            key = self._mio[key].get('include')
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
            for path in sorted((self.game_dir / 'common' / 'units' / 'equipment').glob('*.txt')):
                try:
                    root = lenient_parse(self._text(path) or '')
                except CopilotError:
                    continue
                for container in ('equipments', 'duplicate_archetypes'):
                    for top in root.blocks(container):
                        for k, b in top.children():
                            if isinstance(b, Block):
                                defs.setdefault(k, b)
            for path in sorted((self.game_dir / 'common' / 'units' / 'equipment' / 'modules').glob('*.txt')):
                try:
                    root = lenient_parse(self._text(path) or '')
                except CopilotError:
                    continue
                for top in root.blocks('equipment_modules'):
                    for k, b in top.children():
                        if isinstance(b, Block):
                            mods.setdefault(k, b)
            self._eq_rules = (defs, mods)
        return self._eq_rules

    def equipment_design_stats(self, archetype, modules, bonus=None):
        """Computed base and mission-adjusted stats of a modular equipment design (aircraft, ship, tank)
        from its chassis/hull chain in common/units/equipment and its modules in common/units/equipment/modules."""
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
        for slot, mod_key in modules.items():
            if not isinstance(mod_key, str) or mod_key in ('empty', ''):
                continue
            mb = mods.get(mod_key)
            if mb is None:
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

    def focus_gives(self, key):
        """Short labels for the high-value effects in a focus reward (research slot, wargoal …), read through
        if/else blocks and the scripted effects the reward calls. Empty when it has none of them."""
        rec, scripted, found = self.index()['focus'].get(key), self.index().get('scripted_effect', {}), []

        def walk(b, depth):
            for e in b.entries():
                label = FOCUS_GIVES.get(e.key)
                if label and label not in found:
                    found.append(label)
                if isinstance(e.value, Block):
                    walk(e.value, depth)
                elif e.key in scripted and depth < 2 and isinstance(scripted[e.key].get('block'), Block):
                    walk(scripted[e.key]['block'], depth + 1)
        reward = rec['block'].block('completion_reward') if rec else None
        if reward is not None:
            walk(reward, 0)
        return found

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
            if other:
                row['also_needs'] = other[:4]
            if same:
                row['or_instead'] = same[:4]
            rows.append(row)
        return rows

    def define_number(self, name, default=None):
        """A numeric engine constant ("NCountry.AUTONOMOUS_TOTAL_SCORE"), or default when absent or not a number."""
        rec = self.index()['define'].get(name)
        m = re.match(r'\s*(-?[0-9.]+)', rec['text']) if rec else None
        try:
            return float(m.group(1)) if m else default
        except ValueError:
            return default

    def define_numbers(self, name):
        """A numeric engine constant or table of them ("{ 3 }") as a list of numbers; [] when absent."""
        rec = self.index()['define'].get(name)
        if not rec:
            return []
        text = rec['text']
        m = re.match(r'\s*\{([^}]*)\}', text)
        body = m.group(1) if m else (re.match(r'\s*(-?[0-9.]+)', text) or [None, ''])[1] or ''
        out = []
        for x in re.findall(r'-?[0-9]+(?:\.[0-9]+)?', body):
            out.append(int(x) if re.fullmatch(r'-?[0-9]+', x) else float(x))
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
                    for k, b in top.children():
                        if isinstance(b, Block) and k not in out:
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
                m = re.match(r'(\d+)', path.name)
                text = self._text(path) or ''
                r = re.search(r'\bresources\s*=\s*\{([^}]*)\}', text)
                if m and r:
                    res[int(m.group(1))] = {k: float(v) for k, v in re.findall(r'(\w+)\s*=\s*(-?[\d.]+)', re.sub(r'#[^\n]*', '', r.group(1)))}
            self._state_value_rules = dict(
                base=self.define_number('NCountry.STATE_VALUE_BASE', 10.0),
                per_slot=self.define_number('NCountry.STATE_VALUE_BUILDING_SLOTS_MULT', 4.0),
                manpower_factor=self.define_number('NCountry.STATE_VALUE_MANPOWER_FACTOR', 0.1),
                building_value={k: number_or_none(r['block'].get('value')) or 0 for k, r in idx['building'].items()},
                category_slots={k: number_or_none(r['block'].get('local_building_slots')) for k, r in idx['state_category'].items()},
                resources=res)
        return self._state_value_rules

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
                for wrapper in root.blocks('peace_action_modifiers'):
                    items += [(k, b, path) for k, b in wrapper.children() if isinstance(b, Block)]
            for key, b, path in items:
                t = b.get('peace_action_type')
                types = {t} if isinstance(t, str) else {x for x in (b.block('peace_action_type').bare() if b.block('peace_action_type') is not None else []) if isinstance(x, str)}
                mult = number_or_none(b.get('cost_multiplier'))
                if mult is None:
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
                    root = lenient_parse(_read(path) or '')
                except CopilotError:
                    continue
                for b in root.blocks('autonomy_state'):
                    if isinstance(b.get('id'), str):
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
        """Installed DLC names (dlc/*/*.dlc and integrated_dlc/*/*.dlc); installed is taken
        as owned/enabled. None when no descriptor could be read: the DLC set is then
        unknown, never "no DLC"."""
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
                  'on_add', 'on_remove', 'trigger', 'ai_chance', 'mean_time_to_happen'}

    def event_senders(self):
        """{event id: [where it is sent from]}: every event option, focus, decision, scripted effect and other
        common/ file that sends it, with the option and the scope it is sent to (FROM = back to the sender of
        the event the option belongs to; ROOT = the country itself; every_country, a tag …). Built on first use."""
        if getattr(self, '_senders', None) is not None:
            return self._senders
        out = {}
        forward = {}
        idx = self.index()

        def walk(block, kind, key, option, scope, cond=False):
            for e in block.entries():
                k = e.key or ''
                if k in self.EVENT_KEYS:
                    eid = e.value.get('id') if isinstance(e.value, Block) else e.value
                    if isinstance(eid, (str, int)):
                        row = dict(kind=kind, key=key, sent_to=scope or 'ROOT (the country running it)')
                        if option:
                            row['option'] = option
                        if cond:
                            row['conditional'] = True
                        delay = _delay(e.value) if isinstance(e.value, Block) else None
                        if delay:
                            row['delay'] = delay
                        rows = out.setdefault(str(eid), [])
                        if row not in rows:
                            rows.append(row)
                        sent = dict(event=str(eid), sent_to=row['sent_to'], **({'option': option} if option else {}), **({'delay': delay} if delay else {}), **({'conditional': True} if cond else {}))
                        fw = forward.setdefault((kind, key), [])
                        if sent not in fw:
                            fw.append(sent)
                elif isinstance(e.value, Block):
                    kl = k.lower()
                    nxt_option = (e.value.get('name') if isinstance(e.value.get('name'), str) else option) if kl == 'option' else option
                    # Inside if / else_if / else / random_list the event is sent only when that branch applies.
                    walk(e.value, kind, key, nxt_option, scope if (kl in self.SCOPE_FLOW or not k) else k,
                         cond or kl in ('if', 'else_if', 'else', 'random_list', 'random'))
        for kind in ('event', 'focus', 'decision', 'scripted_effect', 'game_definition'):
            for key, rec in idx[kind].items():
                b = rec.get('block')
                if isinstance(b, Block) and '_event' in b.raw(10 ** 9):
                    walk(b, kind, key, None, None)
        self._senders = out
        self._sends = forward
        return out

    def event_label(self, eid):
        rec = self.index()['event'].get(eid, {})
        if isinstance(rec.get('block'), Block) and rec['block'].get('hidden') == 'yes':
            return 'hidden event (not shown to the player)'
        return self.display_name('event', eid, rec) or eid

    def event_sends(self, kind, key):
        """The events a definition sends (forward), with option, scope and delay."""
        self.event_senders()
        return self._sends.get((kind, key), [])

    def readable(self, row, text):
        """Names for what a definition only numbers or leaves to the game: state ids (capital = 357 ->
        New England), custom tooltips, and [placeholders] that the game fills in while it runs."""
        loc = self.localisation()
        ids = re.findall(r'(?<![\w.])(?:capital|state|owns_state|controls_state|has_full_control_of_state|set_capital|transfer_state|add_state_core|remove_state_core|state_target)\s*=\s*(\d+)', text)
        for lst in re.findall(r'(?<![\w.])(?:states|targets|state_list)\s*=\s*\{([\d\s]+)\}', text):
            ids += lst.split()
        ids += re.findall(r'(?:^|[\s{])(\d{1,4})\s*=\s*\{', text)
        names = {}
        for sid in dict.fromkeys(ids):
            name = clean(loc.get(f'STATE_{sid}'))
            if name and len(names) < 20:
                names[str(sid)] = name
        if names:
            row['state_names'] = names
        tooltips = {}
        for tk in dict.fromkeys(re.findall(r'(?<![\w.])(?:custom_modifier_tooltip|custom_effect_tooltip|custom_trigger_tooltip|tooltip)\s*=\s*([A-Za-z0-9_.\-]+)', text)):
            tt = self.name(tk)
            if tt and len(tooltips) < 12:
                tooltips[tk] = tt
        if tooltips:
            row['custom_tooltips'] = tooltips
        holders = sorted({m for m in re.findall(r'\[[A-Za-z_.][^\[\]]{0,60}\]', ' '.join(str(row.get(k) or '') for k in ('name', 'description')))})
        if holders:
            row['placeholders'] = holders[:8]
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
        # Lower-case definition text with whitespace collapsed and none around = < > (cached), for text search.
        cache = self.__dict__.setdefault('_plain_cache', {})
        got = cache.get((kind, key))
        if got is None:
            if isinstance(rec.get('block'), Block):
                # Comments are not rules: commented-out code (BRA_execute_the_cohen_plan) must not match.
                raw = re.sub(r'#[^\n]*', '', rec['block'].raw(10 ** 9))
            else:
                raw = rec.get('text', '')
            got = cache[(kind, key)] = (_squash(raw), raw)
        return got

    def search_text(self, kind, query, limit=10, category='', file=''):
        """Definitions whose text contains the query ("ruling_party = fascism", "MTG_work_with_the_bund",
        "smuggled_weapons"): which focuses, events, decisions … do or check something, with where it stands."""
        idx = self.index()
        if kind == 'wiki':
            self.wiki()
        kinds = tuple(k for k in KINDS if k not in ON_REQUEST_KINDS) if kind == 'any' else (kind,)
        q = _squash(query.strip())
        found = []
        for k in kinds:
            for key, rec in idx[k].items():
                if not self._rec_matches(rec, category, file):
                    continue
                plain, raw = self._plain(k, key, rec)
                n = plain.count(q)
                if not n and q in _squash(key.lower()):
                    # The definition's own name (an on_action such as on_send_volunteers is not in its text).
                    n = 1
                if n:
                    found.append((k in SECONDARY_KINDS, k, key, rec, n, raw))
        found.sort(key=lambda x: (x[0], x[1], x[2]))
        items = []
        for _, k, key, rec, n, raw in found[:limit]:
            name = rec.get('title') if k in ('documentation', 'wiki') else (self.event_label(key) if k == 'event' else self.display_name(k, key, rec))
            row = dict(kind=k, key=key, name=name or key, matches=n)
            for x in ('category', 'tree', 'folder'):
                if rec.get(x) is not None:
                    row[x] = rec[x]
            # The place in the original text: find the first word of the query, show the lines around it.
            m = re.search(_text_pattern(query), raw, re.I)
            if m:
                # The line before the match (its context, e.g. limit = {), the match, and what follows.
                line = raw.rfind('\n', 0, m.start())
                start = raw.rfind('\n', 0, line) + 1 if line > 0 else 0
                snippet = re.sub(r'\s+', ' ', raw[start:m.end() + 140]).strip()
                put(row, 'where', snippet, 300)
            row['file'] = rec.get('file')
            items.append(row)
        return dict(query=query.strip(), kind=kind, match='text', total=len(found), truncated=len(found) > limit, items=items,
                    detail='definitions whose text contains the query (spaces around = < > and case are ignored); look one up by key for the whole definition')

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
                body = re.sub(r'<script.*?</script>|<style.*?</style>', ' ', raw[start if start >= 0 else 0:], flags=re.S)
                text = re.sub(r'\s+', ' ', htmllib.unescape(re.sub(r'<[^>]+>', ' ', body))).strip()
                text = re.sub(r'^mw-content-text"[^>]*>\s*', '', text)
                idx['wiki'][path.stem] = dict(title=title, text=text, file=str(path.relative_to(self.game_dir)))
        return idx['wiki']

    def lookup(self, kind, query, limit=10, max_chars=3000, offset=0, category='', file=''):
        idx = self.index()
        if kind == 'wiki':
            self.wiki()
        # Engine constants are numerous and terse: searched on request, or when nothing else matches.
        kinds = tuple(k for k in KINDS if k not in ON_REQUEST_KINDS) if kind == 'any' else (kind,)
        secondary = set(SECONDARY_KINDS) if kind == 'any' else set()
        q = query.strip()
        parts = [p.strip() for p in q.split(',') if p.strip()] if ',' in q else [q]
        wildcard = len(parts) == 1 and parts[0].lower() in ('*', 'all') and bool(category or file)

        def search(kinds):
            # Each definition once, however many ways it matches.
            found = []
            for k in kinds:
                for key, rec in idx[k].items():
                    if not self._rec_matches(rec, category, file):
                        continue
                    if wildcard:
                        found.append((3, k, key, rec))
                        continue
                    best = None
                    for p in parts:
                        pl = p.lower()
                        pk = pl.replace(' ', '_')
                        rank = self._match(k, key, rec, p, pl, pk, texts=True)
                        if rank is not None and (best is None or rank < best):
                            best = rank
                    if best is not None:
                        found.append((best, k, key, rec))
            return found

        found = search(kinds)
        if kind == 'any' and not found and not (category or file):
            found = search(('define',))
        # Exact matches first (key, key in another case, exact name), then fragments by kind and key.
        exact = sorted((x for x in found if x[0] < 3), key=lambda x: x[0])
        hits = exact + sorted((x for x in found if x[0] == 3), key=lambda x: (x[1] in secondary, x[1], x[2]))
        # Then definitions that contain every word of a multi-word query ("fuel base", "port fuel").
        hits += sorted((x for x in found if x[0] == 4), key=lambda x: (x[1] in secondary, x[1], x[2]))
        defines_only = bool(hits) and all(k == 'define' for _, k, _, _ in hits)
        few = 12 if defines_only else (max(3, min(len(parts), limit, 12)) if len(parts) > 1 else 3)
        # An exact match always gets its definition: it cannot be narrowed any further.
        all_detailed = len(hits) <= few
        exact_detailed = 0 < len(exact) <= few
        # Helpers, other common/ files and documentation never take a full definition away from the
        # definitions a player sees: those count alone against `few`.
        primary_hits = [x for x in hits if x[1] not in secondary]
        primary_detailed = bool(secondary) and 0 < len(primary_hits) <= few
        items = []
        for i, (_, k, key, rec) in enumerate(hits[:limit]):
            detailed = all_detailed or (exact_detailed and i < len(exact)) or (primary_detailed and k not in secondary)
            if k in ('documentation', 'wiki'):
                # Text, not a definition: the game's documentation entry or an old wiki page.
                row = dict(kind=k, key=key, name=rec.get('title') or key)
                if rec.get('doc'):
                    row['doc'] = rec['doc']
                if rec.get('scopes'):
                    row['scopes'] = rec['scopes'][:6]
                if detailed:
                    text = rec.get('text', '')
                    part = text[offset:] if offset else text
                    put(row, 'text', part, max_chars)
                    if len(part) > max_chars:
                        row['text_next_offset'] = offset + max_chars
                        row['text_chars'] = len(text)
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
                enabled = self.equipment_costs([v for e in b.blocks('enable_equipments') for v in e.bare()])
                if enabled:
                    row['enables_equipment'] = enabled
                for x in ('start_year', 'research_cost'):
                    if isinstance(b.get(x), (int, float)) and not isinstance(b.get(x), bool):
                        row[x] = b.get(x)
                if rec.get('leads_from'):
                    row['prerequisite_techs'] = rec['leads_from']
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
                put(row, 'definition', rec['text'], DEFINE_CHARS)
                row['file'] = rec['file']
            elif k == 'event' and detailed:
                if rec['block'].get('hidden') == 'yes':
                    # Hidden events run in the background and are never shown, so they have no title.
                    row['hidden'] = True
                    if row.get('name') in (None, key):
                        row['name'] = 'hidden event (not shown to the player)'
                sends = self.event_sends('event', key)
                if sends:
                    row['sends'] = [dict(s, name=self.event_label(s['event'])) for s in sends[:8]]
                senders = self.event_senders().get(key, [])
                if senders:
                    row['sent_by'] = senders[:6]
                    if len(senders) > 6:
                        row['sent_by_total'] = len(senders)
                if rec['block'].get('is_triggered_only') != 'yes' and rec['block'].block('trigger') is not None:
                    # Not only sent: the game checks its trigger itself and fires it (mean_time_to_happen = how long on average).
                    mtth = rec['block'].block('mean_time_to_happen')
                    row['fires_by_itself'] = ('the game fires it when its trigger holds' +
                                              (f', after {mtth.get("days") or mtth.get("months")} {"days" if mtth.get("days") else "months"} on average' if mtth is not None and (mtth.get('days') or mtth.get('months')) else ''))
                row['scopes_note'] = EVENT_SCOPES
                desc = self.name(key + '.desc') or self.name(key + '_desc')
                if desc:
                    put(row, 'description', desc, 600)
                full = render(rec['block'], definition=True)
                part = full[offset:] if offset else full
                put(row, 'definition', part, max_chars)
                if len(part) > max_chars:
                    row['definition_next_offset'] = offset + max_chars
                    row['definition_chars'] = len(full)
                row['file'] = rec['file']
                self.readable(row, full)
                if 'effect_tooltip' in full:
                    row['effect_tooltip_note'] = EFFECT_TOOLTIP_NOTE
            elif detailed and k == 'adjacency_rule':
                row.update(self.adjacency_detail(rec))
                row['file'] = rec['file']
            elif detailed and k in DOCTRINE_KINDS:
                row.update(self.doctrine_detail(k, key, rec, whole=exact_detailed and i < len(exact)))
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
                self.readable(row, full)
                if 'effect_tooltip' in full:
                    row['effect_tooltip_note'] = EFFECT_TOOLTIP_NOTE
                if k in ('focus', 'decision', 'scripted_effect'):
                    sends = self.event_sends(k, key)
                    if sends:
                        row['sends_events'] = [dict(s, name=self.event_label(s['event'])) for s in sends[:8]]
                part = full[offset:] if offset else full
                put(row, 'definition', part, max_chars)
                if len(part) > max_chars:
                    # Long definitions continue on request instead of being lost.
                    row['definition_next_offset'] = offset + max_chars
                    row['definition_chars'] = len(full)
                if offset:
                    row['definition_offset'] = offset
                row['file'] = rec['file']
            items.append(row)
        narrow = 'narrow the query (≤3 hits, ≤12 for kind=define) for definitions'
        if not hits:
            detail = 'no match' + (' (engine constants were searched as well)' if kind == 'any' else '')
        elif all_detailed:
            detail = 'full definitions'
        elif primary_detailed:
            detail = 'full definitions for the game rules hit; names only for helpers, other common/ files and documentation'
        elif exact_detailed:
            detail = 'full definition for the exact match, names only for the other hits; ' + narrow
        else:
            detail = 'names only; ' + narrow
        out = dict(query=q, kind=kind, total=len(hits), truncated=len(hits) > limit, detail=detail, items=items)
        if category:
            out['category_filter'] = category
        if file:
            out['file_filter'] = file
        if not hits and self.skipped_report():
            out['skipped_game_files'] = self.skipped_report()
        return out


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
