# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Presentation layer: everything between the MCP transport and Service.invoke.

Small models call tools imperfectly (a null, a comma string for a list, `country`
instead of `tag`, limit=500) and read large results badly; large models want to be
able to ask for everything. This layer serves both without touching the data shapes:

1. the tool name and the arguments are repaired where the intent is clear, and
   rejected with the valid choices where it is not (never silently ignored);
2. model-facing defaults keep a default call small, explicit arguments lift them;
3. the result is one compact envelope with the save identity first, and a response
   budget leaves out rows, whole sections and explanatory text (and says so) rather
   than flooding the context;
4. every failure has the same shape, carries the repair notes and names the next step.
"""
from __future__ import annotations

import copy
import difflib
import json
import math
import os
import re

from .catalog import BY_NAME, COMMON_ALIASES, CORE, ENUM_SYNONYMS, HOST_ARGUMENTS, SECTION_TOOLS, TOOLS, Param
from .errors import CopilotError
from .saves import human_age
from .serialize import BOUNDED

DEFAULT_BUDGET = 36000
MIN_BUDGET = 4000
PAGE_CHARS = 6000
MIN_PAGE_CHARS = 1000      # the smallest raw page Service.invoke accepts
ROW_FLOOR = 5              # a list shorter than this is cut only when nothing else helps
NULLISH = {'', 'null', 'none', 'undefined', 'nil'}
TRUE = {'true', 'yes', 'y', '1', 'on'}
FALSE = {'false', 'no', 'n', '0', 'off'}

# Arguments whose whitespace is part of the value: a literal search for "id=5 " is not a search for "id=5".
LITERAL = {('hoi4_search_save', 'query')}
# Tools whose limit also decides how much each row says: lowering it for the budget would trade full
# definitions for bare names, so their rows are cut here instead and every row that stays is complete.
KEEP_LIMIT = {'hoi4_lookup_game_data'}
SAVE_ARGUMENTS = {'save_name', 'previous_save', 'before_save'}
DEBUG = Param('debug', 'boolean', 'true adds full save provenance, timing and raw save keys. Default false.')

# Names a model plausibly uses for a tool, where the intent is unambiguous.
TOOL_SYNONYMS = {
    'hoi4_get_country': 'hoi4_get_country_details', 'hoi4_get_country_detail': 'hoi4_get_country_details', 'hoi4_country_details': 'hoi4_get_country_details',
    'hoi4_get_war': 'hoi4_get_wars', 'hoi4_get_war_status': 'hoi4_get_wars',
    'hoi4_get_army': 'hoi4_get_army_theatres', 'hoi4_get_armies': 'hoi4_get_army_theatres', 'hoi4_get_fronts': 'hoi4_get_army_theatres',
    'hoi4_get_theatres': 'hoi4_get_army_theatres', 'hoi4_get_theaters': 'hoi4_get_army_theatres', 'hoi4_get_army_theaters': 'hoi4_get_army_theatres',
    'hoi4_briefing': 'hoi4_get_campaign_briefing', 'hoi4_get_briefing': 'hoi4_get_campaign_briefing', 'hoi4_campaign_briefing': 'hoi4_get_campaign_briefing',
    'hoi4_get_decisions': 'hoi4_get_available_actions', 'hoi4_get_focuses': 'hoi4_get_available_actions', 'hoi4_get_actions': 'hoi4_get_available_actions',
    'hoi4_get_air': 'hoi4_get_air_force', 'hoi4_get_airforce': 'hoi4_get_air_force', 'hoi4_get_templates': 'hoi4_get_division_templates',
    'hoi4_get_supply': 'hoi4_get_logistics', 'hoi4_lookup': 'hoi4_lookup_game_data', 'hoi4_lookup_game_rules': 'hoi4_lookup_game_data',
    'hoi4_search': 'hoi4_search_save', 'hoi4_get_saves': 'hoi4_list_saves', 'hoi4_get_countries': 'hoi4_list_countries',
    'hoi4_get_status': 'hoi4_get_server_status', 'hoi4_server_status': 'hoi4_get_server_status', 'hoi4_get_logs': 'hoi4_read_logs',
    'hoi4_get_puppets': 'hoi4_get_subjects', 'hoi4_get_world': 'hoi4_get_world_overview', 'hoi4_get_overview': 'hoi4_get_world_overview',
    'hoi4_get_history': 'hoi4_get_campaign_history', 'hoi4_get_fleet': 'hoi4_get_navy', 'hoi4_get_fleets': 'hoi4_get_navy',
    'hoi4_status': 'hoi4_get_server_status', 'hoi4_get_campaign_brief': 'hoi4_get_campaign_briefing', 'hoi4_get_game_data': 'hoi4_lookup_game_data',
    'hoi4_list_tags': 'hoi4_list_countries', 'hoi4_get_factions': 'hoi4_get_world_overview', 'hoi4_get_rules': 'hoi4_lookup_game_data',
}
# Topics that are a section of hoi4_get_country_details, not a tool of their own.
SECTION_TOPICS = {'diplomacy': 'diplomacy', 'politics': 'politics', 'territory': 'territory', 'cores': 'territory', 'doctrines': 'doctrines',
                  'doctrine': 'doctrines', 'occupation': 'occupation', 'focus': 'focus', 'manpower': 'logistics', 'fuel': 'logistics',
                  'intelligence': 'intelligence', 'agency': 'intelligence', 'espionage': 'intelligence', 'operatives': 'intelligence'}
# Topic words in an unknown tool name that the server instructions route to one tool. They are offered
# as "did you mean", not run: the tool answers more than the word asks for.
TOOL_TOPICS = {'law': 'hoi4_get_available_actions', 'peace': 'hoi4_get_wars', 'ship': 'hoi4_get_navy', 'tech': 'hoi4_get_research',
               'supply': 'hoi4_get_logistics', 'railway': 'hoi4_get_logistics'}
# Texts that explain how to read an answer and hold no value from the save: the last thing but rows to go when
# an answer does not fit the response budget.
EXPLANATIONS = ('evidence', 'legend', 'hint', 'how_the_game_counts', 'thresholds', 'next_checks')

GENERIC_HELP = 'Read the message, correct the arguments and call the tool again. hoi4_get_server_status shows paths and configuration.'
DEFAULT_HELP = {
    'INVALID_TAG': 'Pass a country tag or in-game name, or omit it for the player. hoi4_list_countries(query="name") finds tags.',
    'COUNTRY_NOT_FOUND': 'Use hoi4_list_countries(query="name") to find the country in this save.',
    'INVALID_SAVE': 'Pass a save id from hoi4_list_saves, or omit save_name for the newest save.',
    'SAVE_NOT_FOUND': 'Call hoi4_list_saves and pass one of its save ids, or omit save_name for the newest save.',
    'AMBIGUOUS_SAVE': 'Pass the exact save id from hoi4_list_saves.',
    'INVALID_LIMIT': 'Pass limit as a whole number.',
    'INVALID_FIELDS': 'Omit fields for the overview, or pass section names listed in the tool description.',
    'INVALID_QUERY': 'Shorten or correct the text argument.',
    'INVALID_SECTION': 'section must be the exact name of a direct country block; an unknown name lists the available ones.',
    'SAVE_CHANGING': 'The game is still writing the save. Wait a few seconds and call again.',
    'SAVE_READ_FAILED': 'Tell the player the save could not be read; the MCP client may lack permission for the save folder.',
    'UNRECOGNIZED_LAYOUT': 'The save has a layout this tool does not understand. Use hoi4_inspect_country_section for the raw data and tell the player.',
    'IO_ERROR': 'A file could not be read. hoi4_get_server_status shows the paths in use.',
}


def read_budget(text):
    """HOI4_MAX_RESPONSE_CHARS as (budget, problem): a value that cannot be used as written is reported, not hidden."""
    raw = (text or '').strip()
    if not raw:
        return DEFAULT_BUDGET, None
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_BUDGET, f"HOI4_MAX_RESPONSE_CHARS '{shown(raw, 40)}' is not a whole number; the default {DEFAULT_BUDGET} is used"
    if value < MIN_BUDGET:
        return MIN_BUDGET, f'HOI4_MAX_RESPONSE_CHARS {value} is below the minimum; {MIN_BUDGET} is used'
    return value, None


def nullish(value, strict=False):
    """None and '' always mean omitted; the words null/none only for optional values."""
    if value is None:
        return True
    if isinstance(value, str):
        low = value.strip().lower()
        return low == '' or (not strict and low in NULLISH)
    return False


def shown(value, width=80):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= width else text[:width - 1] + '…'


def _spelled(name):
    """A tool name in catalog spelling, without the prefix a host puts in front (mcp__server__tool, server:tool)."""
    low = re.sub(r'[\s\-.:/]+', '_', name.strip().lower())
    return re.sub(r'^(mcp_+)?hoi4_copilot_+(next_+)?', '', low)


def canonical_tool(name):
    """The catalog name a caller meant, or None. Only mechanical or unambiguous repairs."""
    if not isinstance(name, str):
        return None
    if name in BY_NAME:
        return name
    low = _spelled(name)
    bare = low[5:] if low.startswith('hoi4_') else low
    forms = [low, 'hoi4_' + bare, 'hoi4_get_' + bare, 'hoi4_list_' + bare]
    forms += [f + 's' for f in forms] + [f[:-1] for f in forms if f.endswith('s')]   # singular / plural
    for form in forms:
        for cand in (form, TOOL_SYNONYMS.get(form)):
            if cand in BY_NAME:
                return cand
    return None


def suggest_tool(name, names):
    """(tools to offer, section topic) for a name that is no tool. A guess needs a real lead: no name, no guess."""
    if not isinstance(name, str) or not name.strip():
        return [], None
    bare = re.sub(r'^(hoi4_)?(get_|list_)?', '', _spelled(name))
    topic = next((section for word, section in SECTION_TOPICS.items() if word in bare), None)
    if topic and 'hoi4_get_country_details' in names:
        return [], topic
    routed = next((tool for word, tool in TOOL_TOPICS.items() if word in bare and tool in names), None)
    if routed:
        return [routed], None
    # Compared without the prefix every tool shares: "hoi4_get_" alone would make any two names look alike.
    by_bare = {re.sub(r'^hoi4_(get_|list_)?', '', n): n for n in names}
    return [by_bare[m] for m in difflib.get_close_matches(bare, list(by_bare), 3, 0.8)], None


def enabled_tools(spec):
    """HOI4_TOOLS: all (default), core, or a list of names. Returns (names, unknown)."""
    text = (spec or '').strip()
    if not text or text.lower() == 'all':
        return tuple(t.name for t in TOOLS), ()
    names, unknown, everything = [], [], False
    for part in re.split(r'[,;\s]+', text):      # a space or a semicolon for a comma still names the same tools
        if not part:
            continue
        if part.lower() == 'all':
            everything = True
            continue
        if part.lower() == 'core':
            names.extend(n for n in CORE if n not in names)
            continue
        found = canonical_tool(part)
        if found and found not in names:
            names.append(found)
        elif not found:
            unknown.append(part)
    if everything:
        return tuple(t.name for t in TOOLS), tuple(unknown)
    if not names:
        raise CopilotError('INVALID_TOOL_SELECTION', f'HOI4_TOOLS selects no recognized tools: {shown(text, 120)}.',
                           'Set HOI4_TOOLS to all, core, or a comma-separated list of tool names, then restart the server.')
    return tuple(t.name for t in TOOLS if t.name in names), tuple(unknown)


def example(tool):
    need = [p for p in tool.params if p.required]
    args = ', '.join(f'{p.name}=...' for p in need)
    return f'{tool.name}({args})'


def narrowing(tool):
    """The tool's advice for a smaller answer, without the row limit: used where the limit cannot go lower."""
    text = re.sub(r'(?i)\blower (limit|lines)\b(,| or)?\s*', '', tool.narrow)
    text = re.sub(r',?\s*\bor\s*\.', '.', text).strip(' .,')
    return text[0].upper() + text[1:] + '.' if text else ''


def _single_enum(p, text):
    synonyms = ENUM_SYNONYMS.get(p.name, {})
    candidates = [text, synonyms.get(text), text[:-1] if text.endswith('s') else None, text + 's',
                  text[:-3] + 'y' if text.endswith('ies') else None, text[:-2] if text.endswith('es') else None]
    for cand in candidates:
        if cand in p.enum:
            return cand
        if cand and synonyms.get(cand) in p.enum:
            return synonyms[cand]
    squeezed = {v.replace('_', ''): v for v in p.enum}                # sub_doctrine, SubDoctrine, adjacencyrule
    return squeezed.get(text.replace('_', ''))


def match_enum(tool, p, value):
    text = re.sub(r'[\s\-]+', '_', str(value).strip().lower())
    matched = _single_enum(p, text)
    if matched is not None:
        return matched
    parts = [x.strip('_') for x in re.split(r'[,;/+&]|_and_', text) if x.strip('_')]
    if p.joins and len(parts) > 1 and 'all' in p.enum:
        # "decisions,laws" means those two parts and nothing else; Service.invoke takes them comma-joined.
        resolved = [_single_enum(p, part) for part in parts]
        if all(r is not None for r in resolved):
            chosen = [v for v in p.enum if v in resolved and v != 'all']
            return 'all' if 'all' in resolved or len(chosen) == len(p.enum) - 1 else ','.join(chosen)
    close = difflib.get_close_matches(text, p.enum, 3, 0.5)
    raise CopilotError('INVALID_ARGUMENTS', f"{p.name} '{shown(value, 40)}' is not valid for {tool.name}.",
                       f'Use one of: {", ".join(p.enum)}.' + (f' Did you mean {close[0]}?' if close else ''), valid=list(p.enum), did_you_mean=close)


def coerce(tool, p, value, notes):
    """One argument value in the form Service.invoke expects, or a clear error."""
    def bad(expected):
        return CopilotError('INVALID_ARGUMENTS', f'{p.name} must be {expected}; got {shown(value, 60)}.', f'{p.name}: {p.description}')

    if p.kind == 'integer':
        given = value
        if isinstance(value, bool):
            raise bad('a whole number')
        if isinstance(value, float):
            if not math.isfinite(value) or value != int(value):
                raise bad('a whole number')
            value = int(value)
        if isinstance(value, str):
            digits = re.fullmatch(r'\s*(-?)(\d+)(\.0+)?\s*', value)
            if not digits:
                raise bad('a whole number')
            # A number of hundreds of digits is past every limit: it is clamped like any other, not converted.
            whole = digits.group(2).lstrip('0') or '0'
            value = (10 ** 18 if len(whole) > 18 else int(whole)) * (-1 if digits.group(1) else 1)
        if not isinstance(value, int):
            raise bad('a whole number')
        low = value if p.lo is None else max(p.lo, value)
        clamped = low if p.hi is None else min(p.hi, low)
        if clamped != value:
            notes.append(f'{p.name} {shown(str(given).strip(), 24)} is outside {p.lo}-{p.hi if p.hi is not None else "…"}; used {clamped}')
        return clamped
    if p.kind == 'boolean':
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and value in (0, 1):
            return bool(value)
        text = value.strip().lower() if isinstance(value, str) else None
        if text in TRUE:
            return True
        if text in FALSE:
            return False
        raise bad('true or false')
    if p.kind == 'list':
        if isinstance(value, str):
            text = value.strip()
            items = None
            if text.startswith('['):
                try:
                    items = json.loads(text)
                except ValueError:
                    items = None
            if not isinstance(items, list):
                items = [x for x in text.strip('[]').split(',')]
        elif isinstance(value, (list, tuple)):
            items = list(value)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            items = [value]
        else:
            raise bad('a list of text values')
        out = []
        for item in items:
            if isinstance(item, (dict, list, bool)) or (isinstance(item, float) and not math.isfinite(item)):
                raise bad('a list of text values')
            if nullish(item, strict=True):
                continue
            text = str(item).strip().strip('"\'').strip()
            if text.lower() in NULLISH:
                if text:
                    notes.append(f"{p.name}: the entry '{text}' was read as empty and left out")
                continue
            if text not in out:
                out.append(text)
        return out or None
    # string
    if isinstance(value, (bool, dict)):
        raise bad('text')
    if isinstance(value, (list, tuple)):
        parts = [str(x).strip() for x in value if not isinstance(x, (dict, list)) and not nullish(x)]
        if p.joins or len(parts) == 1:
            value = ', '.join(parts)
        else:
            raise bad('one text value')
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise bad('text')
        value = str(int(value)) if value == int(value) else str(value)
    elif not isinstance(value, str):
        value = str(value)
    if (tool.name, p.name) in LITERAL:
        return value or None
    value = value.strip()
    if p.enum:
        return match_enum(tool, p, value)
    return value or None


def _omitted(tool, p, value, notes):
    """True when the caller gave no value. A word such as "none" for an optional argument counts, and is noted."""
    if (tool.name, p.name) in LITERAL:
        return value is None or value == ''
    if nullish(value, strict=True):
        return True
    if p.required or not nullish(value):
        return False
    word = value.strip()
    note = f"{p.name} '{word}' was read as omitted"
    if p.name in SAVE_ARGUMENTS:
        note += f'; a save with that name is selected by its filename ({word}.hoi4)'
    notes.append(note)
    return True


def _same(tool, p, a, b):
    """Two spellings of one argument agree; for text the letter case does not count ("SPR" and "spr")."""
    if a == b:
        return True
    return isinstance(a, str) and isinstance(b, str) and (tool.name, p.name) not in LITERAL and a.casefold() == b.casefold()


def normalize(tool, raw, notes):
    """Raw tool arguments -> (arguments for Service.invoke, debug flag)."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise CopilotError('INVALID_ARGUMENTS', 'Arguments must be a JSON object.', f'Call it like {example(tool)}.')
    names = {p.name: p for p in tool.params}
    out, unknown, debug, given = {}, [], False, {}
    for key, value in raw.items():
        k = str(key).strip()
        low = re.sub(r'[\s\-]+', '_', k.lower())
        if low in HOST_ARGUMENTS or low.replace('_', '') in HOST_ARGUMENTS:
            continue
        if low == 'debug':
            # Read like every other boolean: a value that is not understood is an error, not a silent false.
            if not _omitted(tool, DEBUG, value, notes):
                debug = coerce(tool, DEBUG, value, notes)
            continue
        target, alias = (k if k in names else (low if low in names else None)), False
        if target is None:
            mapped = tool.aliases.get(low) or COMMON_ALIASES.get(low)
            if mapped in names:
                target, alias = mapped, True
        if target is None:
            unknown.append(k)
            continue
        p = names[target]
        if _omitted(tool, p, value, notes):
            continue
        new = coerce(tool, p, value, notes)
        if new is None:
            continue
        if target in out:
            if not _same(tool, p, out[target], new):
                first, second = sorted((given[target], k))
                raise CopilotError('INVALID_ARGUMENTS', f"'{first}' and '{second}' were both given with different values.", f'Pass {target} once. {target}: {p.description}')
            continue
        out[target], given[target] = new, k
        if alias:
            notes.append(f"argument '{k}' was read as '{target}'")
    if unknown:
        valid = list(dict.fromkeys(list(names) + ['debug']))
        # A near-miss in spelling only: at a lower cutoff a shared ending ("_save", "_name") offers unrelated arguments.
        close = [m for u in unknown for m in difflib.get_close_matches(re.sub(r'[\s\-]+', '_', u.lower()), valid, 1, 0.85)]
        what = ', '.join(f"'{shown(u, 30)}'" for u in unknown[:5])
        raise CopilotError('UNKNOWN_ARGUMENT', f'{tool.name} has no argument {what}.',
                           f'Valid arguments: {", ".join(valid)}.' + (f' Did you mean {close[0]}?' if close else ''), valid=valid, did_you_mean=close)
    if tool.name == 'hoi4_get_country_details':
        out['fields'] = _fields(tool, out.get('fields'), notes)
    for p in tool.params:
        if p.name in out:
            continue
        if p.required:
            raise CopilotError('MISSING_ARGUMENT', f'{tool.name} needs {p.name}.', f'{p.name}: {p.description} Call it like {example(tool)}.')
        if p.default is not None:
            out[p.name] = p.default
    return out, debug


def _fields(tool, fields, notes):
    """Sections for hoi4_get_country_details: none -> overview, 'all' -> every section."""
    from .intelligence import Intelligence
    if not fields:
        return ['overview']
    low = [re.sub(r'[\s\-]+', '_', x.lower()) for x in fields]
    everything = 'all' in low or 'everything' in low
    known = Intelligence.GROUPS | set(Intelligence.ALIASES) | {'overview'}
    good = [x for x in low if x in known]
    bad = [x for x in low if x not in known and x not in ('all', 'everything')]
    valid = sorted(Intelligence.GROUPS)
    # "air_force" is no section, "air" is: a valid name inside the unknown one is the likeliest meaning.
    close = [m for b in bad for m in ([v for v in valid if v in b.split('_')][:1] or difflib.get_close_matches(b, valid, 1, 0.8))]
    close = list(dict.fromkeys(close))
    said = ', '.join(shown(b, 40) for b in bad[:6])
    if bad and not good and not everything:
        raise CopilotError('INVALID_FIELDS', f'Unknown fields: {said}.',
                           f'Use any of: {", ".join(valid)}; or omit fields for the overview.' + (f' Did you mean {close[0]}?' if close else ''), valid=valid, did_you_mean=close)
    if bad:
        # The sections that were understood are answered; the others are named, never dropped in silence.
        notes.append(f'ignored unknown fields: {said}' + (f' (did you mean {", ".join(close)}?)' if close else '') + f'; valid: {", ".join(valid)}')
    return ['all'] if everything else good


def clean(obj):
    """A JSON-safe copy: no NaN/Infinity, no lone surrogates, no foreign objects."""
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [clean(v) for v in obj]
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, str):
        return obj.encode('utf-8', 'replace').decode('utf-8')
    if obj is None or isinstance(obj, (bool, int)):
        return obj
    return shown(str(obj), 200)


def dumps(obj):
    text = json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    text.encode('utf-8')
    return text


def _weight(obj):
    """Roughly the characters a value takes in the answer; only used to compare parts with each other."""
    return len(json.dumps(obj, ensure_ascii=False, separators=(',', ':'), default=str))


def _rows(obj):
    """The length of the longest list anywhere in a result."""
    if isinstance(obj, dict):
        return max((_rows(v) for v in obj.values()), default=0)
    if isinstance(obj, list):
        return max(len(obj), max((_rows(v) for v in obj), default=0))
    return 0


def fill_help(error):
    if not error.get('help'):
        error['help'] = DEFAULT_HELP.get(error.get('code'), GENERIC_HELP)
    return error


class Refused(Exception):
    """Service.invoke answered a call with an error envelope."""

    def __init__(self, payload):
        super().__init__(payload.get('error', {}).get('code'))
        self.payload = payload


class Draft:
    """One candidate answer: the shaped result, the row limit it was made with, and what was left out of it to fit."""

    def __init__(self, wire, limit=None):
        self.wire, self.limit = wire, limit
        self.omitted, self.asked, self.unexplained, self.shortened = [], [], [], False

    def copy(self):
        new = Draft(copy.deepcopy(self.wire), self.limit)
        new.omitted, new.asked, new.unexplained, new.shortened = list(self.omitted), list(self.asked), list(self.unexplained), self.shortened
        return new

    @property
    def data(self):
        data = self.wire.get('data')
        return data if isinstance(data, dict) else {}


class Presenter:
    """Turns one raw tool call into the envelope the model reads."""

    def __init__(self, service, budget=None, structured=None, tools=None):
        env = os.environ
        self.service = service
        # Settings that could not be used as written: printed when the server starts and shown by hoi4_get_server_status.
        self.problems = []
        if budget is None:
            budget, problem = read_budget(env.get('HOI4_MAX_RESPONSE_CHARS'))
            if problem:
                self.problems.append(problem)
        self.budget = max(MIN_BUDGET, budget)
        if structured is None:
            flag = env.get('HOI4_STRUCTURED_CONTENT', '').strip().lower()
            structured = flag in TRUE
            if flag and flag not in TRUE and flag not in FALSE:
                self.problems.append(f"HOI4_STRUCTURED_CONTENT '{shown(flag, 40)}' is not understood (use 1 or 0); it stays off")
        self.structured = structured
        self.enabled, self.unknown_tools = enabled_tools(tools if tools is not None else env.get('HOI4_TOOLS', ''))
        if self.unknown_tools:
            self.problems.append(f'HOI4_TOOLS names not recognised and ignored: {", ".join(shown(n, 60) for n in self.unknown_tools)}')

    def tools(self):
        return [t for t in TOOLS if t.name in self.enabled]

    def settings(self):
        """The configuration in force, as hoi4_get_server_status reports it."""
        out = {'response_budget_chars': self.budget, 'structured_content': self.structured,
               'enabled': list(self.enabled), 'enabled_count': len(self.enabled)}
        if self.unknown_tools:
            out['not_recognised'] = list(self.unknown_tools)
        if self.problems:
            out['problems'] = list(self.problems)
        return out

    def tool(self, name, notes):
        found = canonical_tool(name)
        if found is None:
            names = [t.name for t in self.tools()]
            close, topic = suggest_tool(name, names)
            if topic:
                lead = f'For {topic} use hoi4_get_country_details(fields=["{topic}"]).'
            elif close:
                lead = f'Did you mean {close[0]}?'
            else:
                lead = 'Start with hoi4_get_campaign_briefing.' if 'hoi4_get_campaign_briefing' in names else ''
            raise CopilotError('UNKNOWN_TOOL', f"There is no tool named '{shown(str(name), 60)}'.",
                               f'{lead} Tools: {", ".join(names)}.'.strip(), valid=names, did_you_mean=close)
        if found not in self.enabled:
            # Name a way to the same data only where one exists in this configuration.
            section = SECTION_TOOLS.get(found) if 'hoi4_get_country_details' in self.enabled else None
            same = f'The same data: hoi4_get_country_details(fields=["{section}"]). ' if section else 'No enabled tool returns the same data. '
            raise CopilotError('TOOL_NOT_ENABLED', f'{found} is not enabled in this configuration (HOI4_TOOLS).',
                               f'{same}Enabled tools: {", ".join(self.enabled)}. To enable everything the player sets HOI4_TOOLS=all in the MCP client configuration.',
                               valid=list(self.enabled))
        if found != name:
            notes.append(f"tool '{shown(str(name), 60)}' was read as '{found}'")
        return BY_NAME[found]

    def shape(self, result, notes, debug):
        """The envelope in contract order: success, save, warnings, notes, data. notes is always there until seal()."""
        merged = []
        for note in list(notes) + list(result.get('notes') or []):
            # What to do about cut lists depends on the limit and the budget: seal() writes that note.
            if note not in merged and 'lists_cut' not in note:
                merged.append(note)
        out = {'success': True}
        if debug:
            # Everything Service.invoke returned, in the same order as a normal answer.
            for key in ('save', 'warnings'):
                if key in result:
                    out[key] = result[key]
            out['notes'] = merged
            out['data'] = result.get('data', {})
            for key, value in result.items():
                out.setdefault(key, value)
            return out
        meta = result.get('save')
        warnings = [w for w in (result.get('warnings') or []) if isinstance(w, dict)]
        stale = next((w for w in warnings if w.get('code') == 'STALE_SAVE'), None)
        if isinstance(meta, dict):
            age = human_age(meta.get('age_seconds'))
            save = {'file': meta.get('filename'), 'date': meta.get('date'), 'player': meta.get('player'), 'age': age}
            if stale:
                save['stale'] = f'saved {age} ago: a snapshot, not the live game'
            out['save'] = {k: v for k, v in save.items() if v is not None}
        other = [w for w in warnings if w is not stale]
        if other:
            out['warnings'] = other
        out['notes'] = merged
        out['data'] = result.get('data', {})
        return out

    def render(self, wire):
        """(wire, text) with the text guaranteed to be valid JSON in UTF-8."""
        try:
            return wire, dumps(wire)
        except (ValueError, TypeError, UnicodeEncodeError):
            safe = clean(wire)
            if safe.get('success'):
                safe.setdefault('notes', []).append('some values could not be written as JSON and were replaced')
            return safe, dumps(safe)

    def omitted_note(self, asked):
        return (f'sections {", ".join(asked)} were left out to fit the response budget of {self.budget} characters '
                f'(data.sections_omitted); they are not empty: ask for them with fields={json.dumps(asked)}.')

    def cut_advice(self, tool, draft, squeezed):
        """The one note about cut lists: what the model can do next, given the limit used and the budget."""
        text = 'Some lists were cut (data.lists_cut): describe only the rows shown and do not generalise about the rest.'
        p = tool.shrink
        if isinstance(draft.data.get('next_offset'), int) and tool.param('offset') is not None:
            return text + ' Continue with offset set to next_offset.'
        if squeezed:
            return text + f' No more rows fit the response budget of {self.budget} characters in one answer; narrow the request for the others.'
        if p is not None and p.hi is not None and isinstance(draft.limit, int):
            if draft.limit < p.hi:
                return text + f' Ask again with a higher {p.name} (at most {p.hi}) or a narrower request for the others.'
            return text + f' {p.name} is already at its maximum of {p.hi}; narrow the request for the others.'
        return text + ' Narrow the request for the others.'

    def seal(self, tool, draft, first=None):
        """(wire, text) for a draft. The notes on what was lowered or left out come last, after the repairs."""
        wire = dict(draft.wire)
        p = tool.shrink
        lowered = p is not None and isinstance(first, int) and isinstance(draft.limit, int) and draft.limit < first
        extra = []
        if lowered:
            extra.append(f'{p.name} lowered from {first} to {draft.limit} to fit the response budget of {self.budget} characters.')
        if draft.omitted:
            extra.append(self.omitted_note(draft.asked))
        if draft.unexplained:
            extra.append(f'explanatory texts ({", ".join(draft.unexplained)}) were left out to fit the response budget of {self.budget} characters '
                         '(data.explanations_omitted); the values are complete.')
        if draft.data.get('lists_cut'):
            extra.append(self.cut_advice(tool, draft, lowered or draft.shortened))
        notes = list(wire.get('notes') or [])
        notes += [note for note in extra if note not in notes]
        if notes:
            wire['notes'] = notes
        else:
            wire.pop('notes', None)
        return self.render(wire)

    def failure(self, error, notes=()):
        """(wire, text) for a failed call, with the repair notes made before it failed and inside the budget."""
        payload = error.as_dict() if isinstance(error, CopilotError) else error
        problem = fill_help(dict(payload.get('error') or {}))
        # An error may echo the caller's text or list every valid value: neither may flood the context.
        problem['message'] = shown(str(problem.get('message', '')), 600)
        problem['help'] = shown(str(problem['help']), 2000)
        wire = {'success': False, 'error': problem}
        if notes:
            wire['notes'] = list(dict.fromkeys(notes))
        out = self.render(wire)
        for key in sorted((k for k, v in problem.items() if isinstance(v, (list, dict))), key=lambda k: -_weight(problem[k])):
            if len(out[1]) <= self.budget:
                break
            del problem[key]          # the help text names the valid values too
            out = self.render(wire)
        if len(out[1]) > self.budget:
            problem['help'] = shown(problem['help'], 600)
            wire.pop('notes', None)
            out = self.render(wire)
        return out

    def answer(self, tool, call, debug, notes):
        """One Service.invoke call as a shaped envelope; a refusal is raised."""
        result = self.service.invoke(tool.name, call)
        if not result.get('success'):
            raise Refused(result)
        if tool.name == 'hoi4_get_server_status':
            self.add_settings(result)
        return self.shape(result, notes, debug)

    def add_settings(self, result):
        """Add the budget, the tool set and the structured flag in force to a status result: only this layer knows them."""
        if isinstance(result.get('data'), dict):
            block = result['data'].get('tools')
            result['data']['tools'] = dict(block if isinstance(block, dict) else {}, **self.settings())
        return result

    def omit(self, draft, names, args):
        """A copy of a draft without the named sections of hoi4_get_country_details.

        The sections are taken out of the computed answer, so the ones that stay are exactly what the caller's
        field names produced: a part such as "stockpile" never turns into its whole section.
        """
        from .intelligence import Intelligence
        new = draft.copy()
        data = new.data
        fields = [f for f in (args.get('fields') or []) if f not in ('all', 'overview')]
        for name in names:
            del data['sections'][name]
            new.omitted.append(name)
        # Named as the caller named them, so that asking again fetches the same thing.
        new.asked = [f for f in fields if Intelligence.ALIASES.get(f, f) in new.omitted] or list(new.omitted)
        data['sections_omitted'] = list(new.omitted)
        gone = tuple(f'sections.{name}' for name in new.omitted)
        cut = [row for row in data.get('lists_cut') or [] if not str(row.get('path', '')).startswith(gone)]
        if cut:
            data['lists_cut'] = cut
        else:
            data.pop('lists_cut', None)
        return new

    def without_sections(self, draft, args, fits):
        """Leave out the largest whole sections, by name, until the answer fits or one section is left."""
        sections = draft.data.get('sections')
        if not isinstance(sections, dict):
            return draft
        for name in sorted(sections, key=lambda k: -_weight(sections[k]))[:-1]:
            if fits(draft):
                break
            draft = self.omit(draft, [name], args)
        return draft

    def without_explanations(self, draft):
        """Leave out the texts that only explain how to read the answer; the values stay."""
        new, found = draft.copy(), set()

        def strip(node):
            if isinstance(node, dict):
                for key in [k for k in node if k in EXPLANATIONS]:
                    value = node[key]
                    if isinstance(value, str) or (isinstance(value, list) and value and all(isinstance(x, str) for x in value)):
                        del node[key]
                        found.add(key)
                for value in node.values():
                    strip(value)
            elif isinstance(node, list):
                for value in node:
                    strip(value)

        strip(new.wire.get('data'))
        if not found:
            return draft
        new.unexplained = sorted(found)
        new.data['explanations_omitted'] = list(new.unexplained)
        return new

    def with_shorter_lists(self, draft, fits):
        """Last resort: cut the bulkiest lists until the answer fits. Every cut is recorded in data.lists_cut."""
        new = draft.copy()
        data = new.wire.get('data')
        if not isinstance(data, dict):
            return draft
        # (id of the object holding a list, its key) -> rows before the first cut. The holders live as long as
        # `new` does and nothing is added to the tree but the report, which is not walked.
        full = {}
        skip = {'lists_cut', 'sections_omitted', 'explanations_omitted'}

        def lists(node, path, out):
            """Every list held by an object, grouped by its path; a list of lists is not a list of rows."""
            if isinstance(node, dict):
                for key, value in node.items():
                    if key in skip:
                        continue
                    here = f'{path}.{key}' if path else str(key)
                    if isinstance(value, list):
                        bounded = key == 'items' and (set(node) <= BOUNDED or 'total' in node or 'truncated' in node)
                        rows_at = (path or '.') if bounded else here
                        out.setdefault(rows_at, []).append((node, key, bounded))
                        for row in value:
                            lists(row, ('' if rows_at == '.' else rows_at) + '[*]', out)
                    else:
                        lists(value, here, out)
            return out

        def inner(row):
            """The lists inside one row, each counted once."""
            if isinstance(row, dict):
                for key, value in row.items():
                    if isinstance(value, list):
                        yield value
                    elif key not in skip:
                        yield from inner(value)

        def report():
            """One list for the cuts the service made and the ones made here: rows shown and rows in all, per path."""
            found = {}
            for path, held in lists(data, '', {}).items():
                for node, key, bounded in held:
                    total = full.get((id(node), key), node.get('total') if bounded and node.get('truncated') is True else None)
                    if isinstance(total, int) and total > len(node[key]):
                        entry = found.setdefault(path, dict(path=path, returned=0, total=0, lists=0))
                        entry['returned'] += len(node[key])
                        entry['total'] += total
                        entry['lists'] += 1
            for entry in found.values():
                if entry['lists'] == 1:
                    del entry['lists']
            data['lists_cut'] = list(found.values())[:20]

        while not fits(new):
            groups = {path: held for path, held in lists(data, '', {}).items() if any(len(node[key]) > 1 for node, key, _ in held)}
            if not groups:
                break
            # The rows themselves count, not the lists inside them: three theatres stay, their armies are halved.
            path = max(groups, key=lambda g: sum(_weight(node[key]) - sum(_weight(x) for row in node[key] for x in inner(row)) for node, key, _ in groups[g]))
            # Each list of the group as it is now, so that a cut that proves deeper than needed can be taken back.
            held = [(node, key, bounded, node[key], {k: node[k] for k in ('total', 'returned', 'truncated') if k in node}, (id(node), key) in full)
                    for node, key, bounded in groups[path]]

            def trim(keep):
                for node, key, bounded, rows, counts, known in held:
                    if len(rows) > keep:
                        full.setdefault((id(node), key), counts['total'] if bounded and isinstance(counts.get('total'), int) else len(rows))
                        node[key] = rows[:keep]
                        if bounded:
                            node.update(total=full[(id(node), key)], returned=keep, truncated=True)
                    else:
                        node[key] = rows
                        if not known:
                            full.pop((id(node), key), None)
                        if bounded:
                            for name in ('total', 'returned', 'truncated'):
                                node.pop(name, None)
                            node.update(counts)
                report()

            high = max(len(rows) for _, _, _, rows, _, _ in held)
            low = max(1, high // 2)
            trim(low)
            new.shortened = True
            if fits(new):
                # Half was enough, so less than half may be: keep the most rows that still fit.
                while high - low > 1:
                    middle = (low + high) // 2
                    trim(middle)
                    if fits(new):
                        low = middle
                    else:
                        high = middle
                trim(low)
        return new if new.shortened else draft

    def too_large(self, tool, draft, text, first):
        """RESPONSE_TOO_LARGE with advice that can still be followed: nothing the server has already done."""
        tried = ['all but one row of each list']
        if draft.omitted:
            tried.append('all but one section')
        if draft.unexplained:
            tried.append('the explanatory texts')
        advice = narrowing(tool) or 'This tool has no argument that makes its answer smaller.'
        return CopilotError('RESPONSE_TOO_LARGE', f'The result is {len(text)} characters; the response budget is {self.budget}.',
                            f'The server already left out {", ".join(tried)} and the rest still does not fit. {advice} '
                            'The player can raise the budget with HOI4_MAX_RESPONSE_CHARS in the MCP client configuration.',
                            actual_chars=len(text), budget_chars=self.budget)

    def execute(self, tool, args, debug, notes):
        call = dict(args)
        if debug:
            call['debug'] = True
        paged = tool.name == 'hoi4_inspect_country_section'
        if paged:
            # A page is sized to the budget: the envelope and JSON escapes come on top of the raw characters.
            call['page_chars'] = max(MIN_PAGE_CHARS, min(PAGE_CHARS, self.budget - 1000))
        shrink = tool.shrink
        limited = shrink is not None and isinstance(call.get(shrink.name), int)
        first = call[shrink.name] if limited else None

        def attempt(limit=None):
            if limit is not None:
                call[shrink.name] = limit
                call['budget_limited'] = True   # the service then does not advise a higher limit
            draft = Draft(self.answer(tool, call, debug, notes), call[shrink.name] if limited else None)
            return draft, self.seal(tool, draft, first)

        def fits(draft):
            return len(self.seal(tool, draft, first)[1]) <= self.budget

        draft, sealed = attempt()
        for _ in range(4):
            content = draft.data.get('content')
            if not paged or len(sealed[1]) <= self.budget or not isinstance(content, str) or len(content) <= MIN_PAGE_CHARS:
                break
            # Quotes, tabs and line breaks take two characters in JSON: ask for as many raw characters as will fit.
            escaped = _weight(content)
            room = self.budget - (len(sealed[1]) - escaped)
            call['page_chars'] = max(MIN_PAGE_CHARS, min(len(content) - 1, int(len(content) * room / escaped * 0.97)))
            draft, sealed = attempt()
        if len(sealed[1]) <= self.budget:
            return sealed

        # 1. Fewer rows per list through the tool's own limit, but not below 5: a short list is still worth reading.
        #    Between 5 and the limit asked for, the largest limit that fits is used.
        fuller = None
        floor = min(first, ROW_FLOOR) if limited else None
        top = min(first, _rows(draft.wire.get('data'))) if limited else None      # above the longest list a limit changes nothing
        if limited and top > floor and tool.name not in KEEP_LIMIT:
            low, low_sealed = attempt(floor)
            if len(low_sealed[1]) <= self.budget:
                best = low_sealed
                size = {floor: len(low_sealed[1]), top: len(sealed[1])}
                steps = 0
                while top - floor > 1:
                    # Every try computes the tool again. Answers mostly grow evenly with the limit, so the first
                    # tries aim at where the budget should fall; halving finishes what that leaves open.
                    middle = (floor + top) // 2
                    if steps < 3 and size[top] > size[floor]:
                        middle = floor + int((self.budget - size[floor]) * (top - floor) / (size[top] - size[floor]))
                        middle = min(top - 1, max(floor + 1, middle))
                    steps += 1
                    _, tried = attempt(middle)
                    size[middle] = len(tried[1])
                    if size[middle] <= self.budget:
                        floor, best = middle, tried
                    else:
                        top = middle
                return best
            # A limit that does not make the answer smaller is not what makes it large: keep the rows asked for.
            if len(low_sealed[1]) <= 0.99 * len(sealed[1]):
                fuller, draft = draft, low

        # 2. Several sections that still do not fit: leave out the largest whole sections, by name.
        #    A section is either there or named as missing, never silently thinner than its rows say.
        if tool.name == 'hoi4_get_country_details':
            draft = self.without_sections(draft, args, fits)
            if draft.omitted and fuller is not None and fits(draft):
                # Leaving sections out may have made room for the rows that were asked for.
                roomy = self.omit(fuller, draft.omitted, args)
                if fits(roomy):
                    draft = roomy
        # 3. Whatever the tool: the texts that explain the answer, then the bulkiest lists. Rows are worth more
        #    than explanations, so the texts stay only where keeping them costs no row.
        if not fits(draft):
            plain = self.without_explanations(draft)
            if fits(plain):
                draft = plain
            else:
                lean, wordy = self.with_shorter_lists(plain, fits), self.with_shorter_lists(draft, fits)
                draft = wordy if fits(wordy) and wordy.data.get('lists_cut') == lean.data.get('lists_cut') else lean
        sealed = self.seal(tool, draft, first)
        if len(sealed[1]) > self.budget:
            raise self.too_large(tool, draft, sealed[1], first)
        return sealed

    def call(self, name, raw):
        """(wire, text, is_error) for one tool call; never raises."""
        notes = []
        try:
            tool = self.tool(name, notes)
            args, debug = normalize(tool, raw, notes)
            wire, text = self.execute(tool, args, debug, notes)
        except CopilotError as ex:
            wire, text = self.failure(ex, notes)
        except Refused as ex:
            wire, text = self.failure(ex.payload, notes)
        except Exception as ex:  # a fault here must still reach the model in the normal shape
            wire, text = self.failure(CopilotError('INTERNAL_ERROR', f'{type(ex).__name__}: {shown(str(ex), 300)}',
                                                   'This is a fault in the server, not in the save or the request. Tell the player what went wrong.'), notes)
        return wire, text, not wire.get('success')
