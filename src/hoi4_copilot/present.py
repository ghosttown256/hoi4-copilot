"""Presentation layer: everything between the MCP transport and Service.invoke.

Small models call tools imperfectly (a null, a comma string for a list, `country`
instead of `tag`, limit=500) and read large results badly; large models want to be
able to ask for everything. This layer serves both without touching the data shapes:

1. the tool name and the arguments are repaired where the intent is clear, and
   rejected with the valid choices where it is not (never silently ignored);
2. model-facing defaults keep a default call small, explicit arguments lift them;
3. the result is one compact envelope with the save identity first, and a response
   budget lowers the row limit (and says so) rather than flooding the context;
4. every failure has the same shape and names the next step.
"""
from __future__ import annotations

import difflib
import json
import math
import os
import re

from .catalog import BY_NAME, COMMON_ALIASES, CORE, ENUM_SYNONYMS, HOST_ARGUMENTS, TOOLS
from .errors import CopilotError
from .saves import human_age

DEFAULT_BUDGET = 36000
MIN_BUDGET = 4000
PAGE_CHARS = 6000
NULLISH = {'', 'null', 'none', 'undefined', 'nil'}
TRUE = {'true', 'yes', 'y', '1', 'on'}
FALSE = {'false', 'no', 'n', '0', 'off'}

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


def _int(text, default):
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return default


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


def canonical_tool(name):
    """The catalog name a caller meant, or None. Only mechanical or unambiguous repairs."""
    if not isinstance(name, str):
        return None
    if name in BY_NAME:
        return name
    low = re.sub(r'[\s\-.:/]+', '_', name.strip().lower())
    low = re.sub(r'^(mcp_+)?hoi4_copilot_(next_+)?', '', low)     # host prefixes: mcp__server__tool, server:tool
    bare = low[5:] if low.startswith('hoi4_') else low
    forms = [low, 'hoi4_' + bare, 'hoi4_get_' + bare, 'hoi4_list_' + bare]
    forms += [f + 's' for f in forms] + [f[:-1] for f in forms if f.endswith('s')]   # singular / plural
    for form in forms:
        for cand in (form, TOOL_SYNONYMS.get(form)):
            if cand in BY_NAME:
                return cand
    return None


def enabled_tools(spec):
    """HOI4_TOOLS: all (default), core, or a comma list. Returns (names, unknown)."""
    text = (spec or '').strip()
    if not text or text.lower() == 'all':
        return tuple(t.name for t in TOOLS), ()
    if text.lower() == 'core':
        return CORE, ()
    names, unknown = [], []
    for part in text.split(','):
        if not part.strip():
            continue
        if part.strip().lower() == 'core':
            names.extend(n for n in CORE if n not in names)
            continue
        found = canonical_tool(part)
        if found and found not in names:
            names.append(found)
        elif not found:
            unknown.append(part.strip())
    if not names:
        return tuple(t.name for t in TOOLS), tuple(unknown)
    return tuple(t.name for t in TOOLS if t.name in names), tuple(unknown)


def example(tool):
    need = [p for p in tool.params if p.required]
    args = ', '.join(f'{p.name}=...' for p in need)
    return f'{tool.name}({args})'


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
    parts = [x.strip('_') for x in re.split(r'[,;/+&]|_and_', text) if x.strip('_')]         # "decisions,focuses" means both
    if p.name == 'include' and len(parts) > 1 and 'all' in p.enum:
        resolved = [_single_enum(p, part) for part in parts]
        if all(r is not None for r in resolved):
            uniq = list(dict.fromkeys(resolved))
            return uniq[0] if len(uniq) == 1 else 'all'
    close = difflib.get_close_matches(text, p.enum, 3, 0.5)
    raise CopilotError('INVALID_ARGUMENTS', f"{p.name} '{shown(value, 40)}' is not valid for {tool.name}.",
                       f'Use one of: {", ".join(p.enum)}.' + (f' Did you mean {close[0]}?' if close else ''), valid=list(p.enum), did_you_mean=close)


def coerce(tool, p, value, notes):
    """One argument value in the form Service.invoke expects, or a clear error."""
    def bad(expected):
        return CopilotError('INVALID_ARGUMENTS', f'{p.name} must be {expected}; got {shown(value, 60)}.', f'{p.name}: {p.description}')

    if p.kind == 'integer':
        if isinstance(value, bool):
            raise bad('a whole number')
        if isinstance(value, float) and value == int(value):
            value = int(value)
        if isinstance(value, str) and re.fullmatch(r'\s*-?\d+(\.0+)?\s*', value):
            value = int(float(value))
        if not isinstance(value, int):
            raise bad('a whole number')
        low = value if p.lo is None else max(p.lo, value)
        clamped = low if p.hi is None else min(p.hi, low)
        if clamped != value:
            notes.append(f'{p.name} {value} is outside {p.lo}-{p.hi if p.hi is not None else "…"}; used {clamped}')
        return clamped
    if p.kind == 'boolean':
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if p.strict:
            if text == 'true':
                return True
            if text == 'false':
                return False
            raise CopilotError('INVALID_ARGUMENTS', f'{p.name} must be true or false; got {shown(value, 40)}.', f'{p.name}: {p.description}')
        if isinstance(value, (int, float)) and value in (0, 1):
            return bool(value)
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
            if isinstance(item, (dict, list, bool)):
                raise bad('a list of text values')
            if nullish(item):
                continue
            text = str(item).strip().strip('"\'').strip()
            if text and text not in out:
                out.append(text)
        return out or None
    # string
    if isinstance(value, bool):
        raise bad('text')
    if isinstance(value, dict):
        if p.name == 'arguments':
            return json.dumps(value, ensure_ascii=False, separators=(',', ':'), default=str)
        raise bad('text')
    if isinstance(value, (list, tuple)):
        parts = [str(x).strip() for x in value if not isinstance(x, (dict, list)) and not nullish(x)]
        if p.name == 'steps':
            value = '\n'.join(parts)
        elif p.joins or len(parts) == 1:
            value = ', '.join(parts)
        else:
            raise bad('one text value')
    elif isinstance(value, float) and value == int(value):
        value = str(int(value))
    elif not isinstance(value, str):
        value = str(value)
    value = value.strip()
    if p.enum:
        return match_enum(tool, p, value)
    return value or None


def normalize(tool, raw, notes):
    """Raw tool arguments -> (arguments for Service.invoke, debug flag)."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise CopilotError('INVALID_ARGUMENTS', 'Arguments must be a JSON object.', f'Call it like {example(tool)}.')
    names = {p.name: p for p in tool.params}
    out, unknown, debug = {}, [], False
    for key, value in raw.items():
        k = str(key).strip()
        low = re.sub(r'[\s\-]+', '_', k.lower())
        if low in HOST_ARGUMENTS or low.replace('_', '') in HOST_ARGUMENTS:
            continue
        if low == 'debug':
            debug = value is True or (isinstance(value, str) and value.strip().lower() in TRUE) or value == 1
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
        if nullish(value, strict=p.required):
            continue
        new = coerce(tool, p, value, notes)
        if new is None:
            continue
        if target in out and out[target] != new:
            raise CopilotError('INVALID_ARGUMENTS', f"'{k}' and '{target}' were both given with different values.", f'Pass {target} once. {target}: {p.description}')
        out[target] = new
        if alias:
            notes.append(f"argument '{k}' was read as '{target}'")
    if unknown:
        valid = list(names) + ['debug']
        close = [m for u in unknown for m in difflib.get_close_matches(u.lower(), valid, 1, 0.6)]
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
    if 'all' in low or 'everything' in low:
        return ['all']
    known = Intelligence.GROUPS | set(Intelligence.ALIASES) | {'overview'}
    good = [x for x in low if x in known]
    bad = [x for x in low if x not in known]
    if bad and not good:
        valid = sorted(Intelligence.GROUPS)
        close = [m for b in bad for m in difflib.get_close_matches(b, valid, 1, 0.6)]
        raise CopilotError('INVALID_FIELDS', f'Unknown fields: {", ".join(bad[:6])}.',
                           f'Use any of: {", ".join(valid)}; or omit fields for the overview.' + (f' Did you mean {close[0]}?' if close else ''), valid=valid, did_you_mean=close)
    if bad:
        notes.append(f'ignored unknown fields: {", ".join(bad[:6])}; valid: {", ".join(sorted(Intelligence.GROUPS))}')
    return good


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


def fill_help(error):
    if not error.get('help'):
        error['help'] = DEFAULT_HELP.get(error.get('code'), GENERIC_HELP)
    return error


class Presenter:
    """Turns one raw tool call into the envelope the model reads."""

    def __init__(self, service, budget=None, structured=None, tools=None):
        env = os.environ
        self.service = service
        self.budget = max(MIN_BUDGET, budget if budget is not None else _int(env.get('HOI4_MAX_RESPONSE_CHARS'), DEFAULT_BUDGET))
        self.structured = structured if structured is not None else env.get('HOI4_STRUCTURED_CONTENT', '').strip().lower() in TRUE
        self.enabled, self.unknown_tools = enabled_tools(tools if tools is not None else env.get('HOI4_TOOLS', ''))

    def tools(self):
        return [t for t in TOOLS if t.name in self.enabled]

    def tool(self, name, notes):
        found = canonical_tool(name)
        if found is None:
            names = [t.name for t in self.tools()]
            low = re.sub(r'[\s\-.]+', '_', str(name).strip().lower())
            close = difflib.get_close_matches(low if low.startswith('hoi4_') else 'hoi4_' + low, names, 3, 0.55)
            topic = next((s for word, s in SECTION_TOPICS.items() if word in low), None)
            hint = f' For {topic} use hoi4_get_country_details(fields=["{topic}"]).' if topic else ''
            raise CopilotError('UNKNOWN_TOOL', f"There is no tool named '{shown(str(name), 60)}'.",
                               (f'Did you mean {close[0]}?' if close else 'Start with hoi4_get_campaign_briefing.') + hint + f' Tools: {", ".join(names)}.',
                               valid=names, did_you_mean=close)
        if found not in self.enabled:
            raise CopilotError('TOOL_NOT_ENABLED', f'{found} is not enabled in this configuration (HOI4_TOOLS).',
                               f'Enabled tools: {", ".join(self.enabled)}. The five single-section tools are also reachable as hoi4_get_country_details(fields=[...]). To enable everything the player sets HOI4_TOOLS=all in the MCP client configuration.',
                               valid=list(self.enabled))
        if found != name:
            notes.append(f"tool '{shown(str(name), 60)}' was read as '{found}'")
        return BY_NAME[found]

    def shape(self, result, notes, debug):
        merged = []
        for note in list(notes) + list(result.get('notes') or []):
            if note not in merged:
                merged.append(note)
        if debug:
            out = dict(result)
            if merged:
                out['notes'] = merged
            return out
        out = {'success': True}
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
        if merged:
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

    def omitted_note(self, omitted):
        return (f'sections {", ".join(omitted)} were left out to fit the response budget of {self.budget} characters '
                f'(data.sections_omitted); they are not empty: ask for them with fields={json.dumps(omitted)}.')

    def failure(self, error):
        payload = error.as_dict() if isinstance(error, CopilotError) else error
        fill_help(payload.setdefault('error', {}))
        return self.render({'success': False, 'error': payload['error']})

    def execute(self, tool, args, debug, notes):
        call = dict(args)
        if debug:
            call['debug'] = True
        if tool.name == 'hoi4_inspect_country_section':
            call.setdefault('page_chars', PAGE_CHARS)
        result = self.service.invoke(tool.name, call)
        if not result.get('success'):
            return self.failure(result)
        wire, text = self.render(self.shape(result, notes, debug))
        shrink = tool.shrink
        limited = shrink is not None and isinstance(call.get(shrink.name), int)
        first = call.get(shrink.name) if limited else None
        state = dict(omitted=[], current=first)

        def again():
            """Call once more with the current row limit and sections; (wire, text) or a failure."""
            result = self.service.invoke(tool.name, call)
            if not result.get('success'):
                return None, result
            extra = []
            if state['omitted']:
                result['data']['sections_omitted'] = list(state['omitted'])
                extra.append(self.omitted_note(state['omitted']))
            if limited and state['current'] != first:
                extra.append(f'{shrink.name} lowered from {first} to {state["current"]} to fit the response budget of {self.budget} characters. {tool.narrow}'.strip())
            return self.render(self.shape(result, list(notes) + extra, debug)), None

        def lower(floor):
            nonlocal wire, text
            while len(text) > self.budget and limited and state['current'] > floor:
                state['current'] = max(floor, state['current'] // 2)
                call[shrink.name] = state['current']
                out, failed = again()
                if failed:
                    return failed
                wire, text = out
            return None

        # 1. Fewer rows per list, but not below 5: a short list is still worth reading.
        failed = lower(min(first, 5) if limited else 0)
        # 2. Several sections that still do not fit: leave out the largest whole sections, by name.
        #    A section is either there or named as missing, never silently thinner than its rows say.
        sections = (wire.get('data') or {}).get('sections') if isinstance(wire, dict) else None
        if not failed and len(text) > self.budget and tool.name == 'hoi4_get_country_details' and isinstance(sections, dict) and len(sections) > 1:
            keep = list(sections)
            for name in sorted(sections, key=lambda k: len(dumps(sections[k])), reverse=True):
                if len(text) <= self.budget or len(keep) <= 1:
                    break
                keep.remove(name)
                state['omitted'].append(name)
                call['fields'] = list(keep) + (['overview'] if 'overview' in (args.get('fields') or []) else [])
                out, failed = again()
                if failed:
                    break
                wire, text = out
        # 3. Only then down to one row.
        failed = failed or lower(1)
        if failed:
            return self.failure(failed)
        if len(text) > self.budget:
            raise CopilotError('RESPONSE_TOO_LARGE', f'The result is {len(text)} characters; the response budget is {self.budget}.',
                               (tool.narrow or 'Ask for a narrower part of the data.') + ' The player can raise the budget with HOI4_MAX_RESPONSE_CHARS in the MCP client configuration.',
                               actual_chars=len(text), budget_chars=self.budget)
        return wire, text

    def call(self, name, raw):
        """(wire, text, is_error) for one tool call; never raises."""
        notes = []
        try:
            tool = self.tool(name, notes)
            args, debug = normalize(tool, raw, notes)
            wire, text = self.execute(tool, args, debug, notes)
        except CopilotError as ex:
            wire, text = self.failure(ex)
        except Exception as ex:  # a fault here must still reach the model in the normal shape
            wire, text = self.failure(CopilotError('INTERNAL_ERROR', f'{type(ex).__name__}: {shown(str(ex), 300)}',
                                                   'This is a fault in the server, not in the save or the request. Tell the player what went wrong.'))
        return wire, text, not wire.get('success')
