"""A deliberately small evaluator for common game triggers against a save.

Every result is True, False or None (unknown). A trigger key this module does not
understand always yields None, so callers can say met / not met / unknown instead
of guessing. The context dict is built by Intelligence.trigger_context() and completed
by complete_context(): whatever the save does not contain is None there, never an
empty set, so a missing section answers unknown instead of "no".
"""
from __future__ import annotations

import re

from .clausewitz import Block, child, value

OPS = {'>': lambda a, b: a > b, '<': lambda a, b: a < b, '=': lambda a, b: a >= b, '>=': lambda a, b: a >= b, '<=': lambda a, b: a <= b}
# Keys that are tooltips/metadata inside trigger blocks, not conditions.
IGNORE = {'tooltip', 'custom_trigger_tooltip_hidden', 'text'}
TAG = re.compile(r'[A-Z0-9]{3}\Z')
# check_variable = { var = x value = y compare = … }; the long form defaults to greater_than_or_equals.
COMPARE = {'less_than': '<', 'less_than_or_equals': '<=', 'greater_than': '>', 'greater_than_or_equals': '>=', 'equals': '==', 'not_equals': '!='}
VAR_OPS = {'<': lambda a, b: a < b, '<=': lambda a, b: a <= b, '>': lambda a, b: a > b, '>=': lambda a, b: a >= b,
           '==': lambda a, b: abs(a - b) < 1e-9, '!=': lambda a, b: abs(a - b) >= 1e-9}
# Scripted triggers being expanded right now (a trigger that names itself stays unknown).
_EXPANDING: list[str] = []
STATE_QUANTIFIERS = ('any_controlled_state', 'all_controlled_state', 'any_owned_state', 'all_owned_state',
                     'any_owned_controlled_state', 'any_core_state', 'all_core_state')


def dynamic_modifiers(blk):
    """Set of (modifier_name, target_tag_or_None) enabled on a country or state block, or None when blk is None."""
    if blk is None:
        return None
    out = set()
    for dm in blk.blocks('dynamic_modifier'):
        for m in dm.blocks('modifier'):
            name = m.get('modifier')
            if m.get('enabled') == 'no' or not isinstance(name, str):
                continue
            mtag = m.get('tag')
            out.add((name, mtag if isinstance(mtag, str) else None))
    return out


def _has_dynamic_modifier(v, dms, ctx):
    if dms is None:
        return None
    if isinstance(v, str):
        return any(name == v for name, _ in dms)
    if isinstance(v, Block):
        name = v.get('modifier')
        if not isinstance(name, str):
            return None
        sc = v.get('scope')
        if sc is None or (isinstance(sc, str) and sc.upper() == 'THIS'):
            return any(m_name == name for m_name, _ in dms)
        who = _country(sc, ctx)
        if who is None:
            return None
        return (name, who) in dms
    return None


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _cmp(have, op, need):
    have, need = _num(have), _num(need)
    # An operator the table does not have (!=, ==) is not understood: unknown, never ">=".
    return None if have is None or need is None or op not in OPS else OPS[op](have, need)


def _yes(v):
    return v in ('yes', True)


def _country(v, ctx):
    """The country a rule names: a literal tag, ROOT (the country itself), a saved global
    event target (event_target:x), or None for a scope the save cannot resolve here."""
    if not isinstance(v, str):
        return None
    if v.upper() == 'ROOT':
        return ctx['tag']
    if v.upper() == 'FROM' and ctx.get('from_country'):
        return ctx['from_country']
    if v.lower().startswith('event_target:'):
        et = (ctx.get('event_targets') or {}).get(v.split(':', 1)[1])
        return et.get('country') if isinstance(et, dict) else None
    return v if TAG.match(v) else None


def _parse_arrays(vb):
    """Decode saved Clausewitz arrays (`name^0 = ...`) from a `variables` block.

    State scopes are stored as signed 32-bit fixed-point (scaled by 100000) with top bits
    -2^30 (-1073741824 + state_id); those are recorded as ('state', state_id) alongside raw
    numeric elements so `is_in_array` can check both states and numbers.
    """
    if vb is None:
        return None
    out = {}
    for e in vb.entries():
        if not e.key or '^' not in e.key:
            continue
        base, idx = e.key.rsplit('^', 1)
        if not idx.isdigit():
            continue
        v = _num(e.value)
        if v is None:
            continue
        bucket = out.setdefault(base, set())
        bucket.add(v)
        raw_int = round(v * 100000)
        if raw_int < 0:
            sid = raw_int + (1 << 30)
            if 1 <= sid < 100000:
                bucket.add(('state', sid))
    return out


def _controlled_states_cmp(other, op, need, ctx):
    """Compare the number of states `other` controls against `need`.

    Split states (multiple tags hold provinces) widen the [min, max] range; the comparison
    is settled only when both ends agree, otherwise None (unknown).
    """
    if not ctx.get('states_known', True) or not isinstance(other, str):
        return None
    states = ctx.get('states')
    if not states:
        return None
    lo = hi = 0
    for s in states.values():
        ctrl, _ = _holds(s, other)
        if ctrl is True:
            lo += 1
            hi += 1
        elif ctrl is None:
            held = s.get('control')
            if held is None:
                return None
            if other in held:
                hi += 1
    r_lo, r_hi = _cmp(lo, op, need), _cmp(hi, op, need)
    return r_lo if r_lo is not None and r_lo == r_hi else None


def _state_ref(v, ctx, state):
    """State dict referenced by a literal state id or FROM (when a state scope is active)."""
    if isinstance(v, str) and v.upper() == 'FROM':
        return state
    if isinstance(v, int):
        return (ctx.get('states') or {}).get(v)
    return None


def _holds(s, tag):
    """(controls, fully controls) a state: True / False / None each."""
    if 'control' in s:
        held = s['control']  # tags holding provinces of the state; None = not known
        if held is None:
            return None, None
        if tag not in held:
            return False, False
        return (True, True) if len(held) == 1 else (None, False)
    # A context that was not completed: the state-level controller as saved.
    ctrl = (s.get('controller') or s.get('owner')) == tag
    return ctrl, ctrl


def _state_rule(k, s, tag):
    owner = s.get('owner') == tag
    if k in ('owns_state', 'is_owned_by'):
        return owner
    ctrl, full = _holds(s, tag)
    return ctrl if k in ('controls_state', 'is_controlled_by') else combine_and([owner, full])


def _quantified_states(kind, block, tag, ctx):
    """Evaluate state quantifiers (`any_controlled_state`, `all_controlled_state`,
    `any_owned_state`, `all_owned_state`, `any_owned_controlled_state`) against saved states."""
    if not ctx.get('states_known', True) or not isinstance(tag, str):
        return None
    states = ctx.get('states')
    if not states:
        return None
    is_any = kind.startswith('any_')
    saw_none = False
    saw_member = False
    for s in states.values():
        if kind in ('any_controlled_state', 'all_controlled_state'):
            member = _holds(s, tag)[0]
        elif kind in ('any_owned_state', 'all_owned_state'):
            member = None if s.get('owner') is None else (s.get('owner') == tag)
        elif kind in ('any_core_state', 'all_core_state'):
            cores = s.get('cores')
            member = None if cores is None else (tag in cores)
        else:
            own = None if s.get('owner') is None else (s.get('owner') == tag)
            member = combine_and([own, _holds(s, tag)[0]])
        if member is False:
            continue
        if member is True:
            saw_member = True
        r = evaluate(block, ctx, s)
        if is_any:
            term = combine_and([member, r])
            if term is True:
                return True
            if term is None:
                saw_none = True
        else:
            if member is True and r is False:
                return False
            if member is True and r is None:
                saw_none = True
            elif member is None and r is not True:
                saw_none = True
    if is_any:
        return None if saw_none else False
    if not saw_member and not saw_none:
        return False
    return None if saw_none else True


def combine_and(results):
    results = list(results)
    if any(r is False for r in results):
        return False
    return None if any(r is None for r in results) else True


def combine_or(results):
    results = list(results)
    if any(r is True for r in results):
        return True
    return False if results and all(r is False for r in results) else None


def evaluate(block: Block | None, ctx: dict, state: dict | None = None):
    if block is None:
        return True
    return combine_and(_entries(block.entries(), ctx, state))


def _entries(entries, ctx, state):
    """AND over entries, handling if / else_if / else chains in order."""
    results = []
    chain_done = None  # None: no open chain; True/False: an earlier branch matched / did not; 'unknown'
    for e in entries:
        k = (e.key or '').lower() if e.key else None
        if k in IGNORE:
            continue
        if k in ('if', 'else_if', 'else') and isinstance(e.value, Block):
            if k == 'if':
                chain_done = False
            if chain_done is True:
                continue
            if chain_done == 'unknown':
                results.append(None)
                continue
            limit = e.value.block('limit')
            cond = True if k == 'else' else evaluate(limit, ctx, state)
            body = [x for x in e.value.entries() if x.key != 'limit']
            if cond is True:
                results.append(combine_and(_entries(body, ctx, state)))
                chain_done = True
            elif cond is None:
                results.append(None)
                chain_done = 'unknown'
            else:
                chain_done = False
            continue
        chain_done = None
        results.append(entry(e, ctx, state))
    return results


def _other_scope(block, other, ctx, state=None):
    return combine_and(_other_entries(block.entries(), other, ctx, state))


def _other_entries(entries, other, ctx, state=None):
    results = []
    chain_done = None
    for e in entries:
        k = (e.key or '').lower()
        v = e.value
        if not k or k in IGNORE:
            continue
        if k in ('if', 'else_if', 'else') and isinstance(v, Block):
            if k == 'if':
                chain_done = False
            if chain_done is True:
                continue
            if chain_done == 'unknown':
                results.append(None)
                continue
            limit = v.block('limit')
            cond = True if k == 'else' else _other_scope(limit, other, ctx, state) if limit is not None else True
            body = [x for x in v.entries() if x.key != 'limit']
            if cond is True:
                results.append(combine_and(_other_entries(body, other, ctx, state)))
                chain_done = True
            elif cond is None:
                results.append(None)
                chain_done = 'unknown'
            else:
                chain_done = False
            continue
        chain_done = None
        if k in ('and', 'hidden_trigger', 'custom_trigger_tooltip') and isinstance(v, Block):
            results.append(_other_scope(v, other, ctx, state))
            continue
        if k in ('or', 'not') and isinstance(v, Block):
            parts = _other_entries(v.entries(), other, ctx, state)
            r = combine_or(parts)
            results.append(r if k == 'or' else (None if r is None else not r))
            continue
        root = isinstance(v, str) and v.upper() == 'ROOT'
        if k == 'exists' and v in ('yes', 'no'):
            have = ctx.get('existing')
            results.append(None if have is None else (other in have) == _yes(v))
        elif k == 'is_subject_of' and root:
            results.append(None if ctx.get('subjects') is None else other in ctx['subjects'])
        elif k == 'is_in_faction_with' and root:
            results.append(other in ctx.get('faction_members', set()))
        elif k == 'has_war_with' and root:
            results.append(other in ctx['enemies'])
        elif k == 'tag' and isinstance(v, str):
            who = _country(v, ctx)
            results.append(None if who is None else other == who)
        elif k == 'original_tag' and isinstance(v, str):
            who = _country(v, ctx)
            orig = (ctx.get('country_original_tags') or {}).get(other)
            results.append(None if who is None or orig is None else orig == who)
        elif k == 'has_capitulated' and v in ('yes', 'no'):
            caps = ctx.get('capitulated_countries')
            results.append(None if caps is None else (other in caps) == _yes(v))
        elif k == 'num_of_controlled_states':
            results.append(_controlled_states_cmp(other, e.operator, v, ctx))
        elif k == 'has_country_flag' and isinstance(v, str):
            cfl = (ctx.get('country_flags') or {}).get(other)
            results.append(None if cfl is None else v in cfl)
        elif k == 'has_dynamic_modifier':
            dms = (ctx.get('country_dynamic_modifiers') or {}).get(other)
            results.append(_has_dynamic_modifier(v, dms, ctx))
        elif k in STATE_QUANTIFIERS and isinstance(v, Block):
            results.append(_quantified_states(k, v, other, ctx))
        elif k in ('owns_state', 'controls_state', 'has_full_control_of_state'):
            s = _state_ref(v, ctx, state)
            results.append(None if s is None else _state_rule(k, s, other))
        else:
            results.append(None)
    return results


class _single:
    """One entry wrapped as a block, so OR/NOT can combine their entries one by one."""
    def __init__(self, e):
        self._e = e

    def entries(self):
        return [self._e]


def _is_in_array(b, ctx, state):
    """Evaluate `is_in_array = { array = <name> value = <v> }` (or short form `{ <name> = <v> }`)."""
    spec = b.get('array')
    val = b.get('value')
    if spec is None:
        es = [x for x in b.entries() if x.key and x.key.lower() not in IGNORE]
        if len(es) == 1 and not isinstance(es[0].value, Block):
            spec, val = es[0].key, es[0].value
    if not isinstance(spec, str) or val is None:
        return None
    if '.' in spec:
        scope, name = spec.split('.', 1)
        if scope.lower() == 'global':
            arrs = ctx.get('global_arrays')
        elif scope.upper() == 'ROOT' or scope == ctx.get('tag'):
            arrs = ctx.get('arrays')
        elif TAG.match(scope):
            ca = ctx.get('country_arrays')
            arrs = ca.get(scope) if isinstance(ca, dict) else None
        else:
            return None
    else:
        name = spec
        arrs = ctx.get('arrays')
    if arrs is None:
        return None
    bucket = arrs.get(name, ())
    if isinstance(val, str) and val.upper() in ('THIS', 'FROM'):
        if state is None or state.get('id') is None:
            return None
        return ('state', state['id']) in bucket
    num = _num(val)
    if num is not None:
        return num in bucket or (isinstance(val, int) and ('state', val) in bucket)
    return None


def _eval_country_scope(block, target, ctx, state):
    if not isinstance(target, str):
        return None
    if target == ctx.get('tag'):
        return evaluate(block, ctx, state)
    return _other_scope(block, target, ctx, state)


def entry(e, ctx, state=None):
    k, v, op = e.key, e.value, e.operator
    if k is None:
        return None
    kl = k.lower()
    if kl in ('and', 'hidden_trigger', 'custom_trigger_tooltip') and isinstance(v, Block):
        return evaluate(v, ctx, state)
    if kl == 'or' and isinstance(v, Block):
        return combine_or(_entries(v.entries(), ctx, state))
    if kl == 'not' and isinstance(v, Block):
        # NOT = { a b } holds when none of a, b holds.
        r = combine_or(_entries(v.entries(), ctx, state))
        return None if r is None else not r
    if k == 'FROM' and isinstance(v, Block):
        if state is not None:
            return evaluate(v, ctx, state)
        if ctx.get('from_country') is not None:
            return _eval_country_scope(v, ctx['from_country'], ctx, None)
        return None
    if kl == 'from.owner' and isinstance(v, Block):
        return _eval_country_scope(v, state.get('owner'), ctx, state) if state is not None else None
    if k == 'ROOT' and isinstance(v, Block):
        return evaluate(v, ctx, None)
    if isinstance(v, Block) and kl.startswith('event_target:'):
        ets = ctx.get('event_targets')
        if ets is None:
            return None
        et = ets.get(k.split(':', 1)[1])
        if et is None:
            return False
        if 'country' in et:
            return _eval_country_scope(v, et['country'], ctx, state)
        if 'state' in et:
            s = (ctx.get('states') or {}).get(et['state'])
            return None if s is None else evaluate(v, ctx, s)
        return None
    if isinstance(v, Block) and k.isascii() and k.isdigit():
        # A state scope (463 = { NOT = { is_core_of = ROOT } }) is checked against that saved state.
        s = (ctx.get('states') or {}).get(int(k))
        return None if s is None else evaluate(v, ctx, s)
    if k == 'has_event_target' and isinstance(v, str):
        ets = ctx.get('event_targets')
        return None if ets is None else v in ets
    if k == 'is_in_array' and isinstance(v, Block):
        return _is_in_array(v, ctx, state)
    if k == 'has_decision' and isinstance(v, str):
        return None if ctx.get('decisions_active') is None else v in ctx['decisions_active']
    if kl == 'has_dynamic_modifier':
        dms = state.get('dynamic_modifiers') if state is not None else ctx.get('dynamic_modifiers')
        return _has_dynamic_modifier(v, dms, ctx)
    if k == 'has_idea_with_trait' and isinstance(v, str):
        return None if ctx.get('idea_traits') is None else v in ctx['idea_traits']
    if isinstance(v, Block) and TAG.match(k) and k == ctx.get('tag'):
        # A scope to the country itself (USA = { … } for USA) is checked as the country.
        return evaluate(v, ctx, None)
    if isinstance(v, Block) and TAG.match(k):
        # Another country's scope (e.g. ENG = { is_in_faction_with = ROOT }) for rules relating it to
        # ROOT; anything else stays unknown.
        return _other_scope(v, k, ctx, state)
    if k == 'check_variable' and isinstance(v, Block):
        return check_variable(v, ctx)
    scripted = ctx.get('scripted_triggers') or {}
    if k in scripted and v in ('yes', 'no', True, False):
        # A scripted trigger (common/scripted_triggers) is its body, checked in the same scope.
        if k in _EXPANDING or len(_EXPANDING) > 8:
            return None
        _EXPANDING.append(k)
        try:
            r = evaluate(scripted[k], ctx, state)
        finally:
            _EXPANDING.pop()
        return r if r is None or _yes(v) else not r
    if k == 'always':
        return _yes(v)
    if k == 'is_debug':
        return not _yes(v)
    if k == 'is_ai':
        # Certain only for the country that saved the game; any other country may be AI or,
        # in multiplayer, another person.
        return (not _yes(v)) if ctx.get('is_player') is True else None
    if k == 'has_completed_focus':
        return v in ctx['focuses']
    if k == 'has_country_flag' and isinstance(v, str):
        return v in ctx['flags']
    if k == 'has_country_flag' and isinstance(v, Block):
        return flag_test(v, ctx)
    if k == 'has_cosmetic_tag' and isinstance(v, str):
        # The country's display identity (set_cosmetic_tag), saved on the country; "" = none.
        have = ctx.get('cosmetic_tag')
        return None if have is None else v == have
    if k == 'has_global_flag' and isinstance(v, str):
        return v in ctx['global_flags']
    if k in ('tag', 'original_tag', 'has_war_with', 'is_in_faction_with', 'has_subject', 'country_exists') and isinstance(v, str):
        who = _country(v, ctx)
        if who is None:
            return None
        if k == 'tag':
            return who == ctx['tag']
        if k == 'original_tag':
            return v.upper() == 'ROOT' or who == ctx.get('original_tag', ctx['tag'])
        if k == 'has_war_with':
            return who in ctx['enemies']
        if k == 'is_in_faction_with':
            return who in ctx.get('faction_members', set()) and who != ctx['tag']
        if k == 'has_subject':
            return who in ctx.get('subjects', set())
        return None if ctx.get('existing') is None else who in ctx['existing']
    if k == 'has_dlc' and isinstance(v, str):
        # Enabled in the save or installed counts as owned. "No" needs a readable dlc folder:
        # an empty or missing one proves nothing.
        if v in (ctx.get('save_dlcs') or ()) or v in (ctx.get('dlcs') or ()):
            return True
        return False if ctx.get('dlcs') else None
    if k == 'has_country_leader' and isinstance(v, Block):
        # { character = TOKEN ruling_only = yes }: the ruling party's leader; without ruling_only any
        # party's leader. Other forms (id, name) are not settled from the save.
        who, leaders = v.get('character'), ctx.get('leaders')
        if not isinstance(who, str) or leaders is None or set(v.scalars()) - {'character', 'ruling_only'}:
            return None
        return who == leaders['ruling'] if _yes(v.get('ruling_only', 'no')) else who in leaders['all']
    if k == 'has_government' and isinstance(v, str):
        return None if ctx.get('government') is None else v == ctx['government']
    if k == 'has_idea' and isinstance(v, str):
        return None if ctx.get('ideas') is None else v in ctx['ideas']
    if k == 'has_tech' and isinstance(v, str):
        return None if ctx.get('techs') is None else v in ctx['techs']
    if k == 'has_doctrine' and isinstance(v, str):
        docs = ctx.get('doctrines')
        techs = ctx.get('techs')
        if docs is None and techs is None:
            return None
        return v in (docs or ()) or v in (techs or ())
    if k == 'has_subdoctrine' and isinstance(v, str):
        subs = ctx.get('subdoctrines')
        return None if subs is None else v in subs
    if k == 'has_done_agency_upgrade' and isinstance(v, str):
        ups = ctx.get('agency_upgrades')
        return None if ups is None else v in ups
    if k == 'has_intelligence_agency':
        ia = ctx.get('has_intelligence_agency')
        return None if ia is None else ia == _yes(v)
    if k == 'has_war':
        return ctx['at_war'] == _yes(v)
    if k == 'has_civil_war':
        return None if ctx.get('civil_war') is None else ctx['civil_war'] == _yes(v)
    if k == 'has_war_with_non_exiled_country':
        return ctx['at_war_non_exiled'] == _yes(v)
    if k == 'is_subject':
        return None if ctx.get('is_subject') is None else ctx['is_subject'] == _yes(v)
    if k == 'has_autonomy_state' and isinstance(v, str):
        if ctx.get('is_subject') is False:
            return False
        cur = ctx.get('autonomy_state')
        return None if cur is None else cur == v
    if k in ('communism', 'fascism', 'democratic', 'neutrality') and ctx.get('popularity'):
        return _cmp(ctx['popularity'].get(k), op, v)
    if k == 'threat':
        return _cmp(ctx.get('threat'), op, v)
    if k == 'is_major':
        return None if ctx.get('is_major') is None else ctx['is_major'] == _yes(v)
    if k == 'is_in_faction':
        return ctx['in_faction'] == _yes(v)
    if k == 'has_capitulated':
        return ctx.get('capitulated', False) == _yes(v)
    if k in ('has_stability', 'has_war_support'):
        if ctx.get('allow_estimated_support'):
            return _cmp(ctx.get('estimated_stability' if k == 'has_stability' else 'estimated_war_support'), op, v)
        # The save keeps only base values; the game checks modified ones. Never guess.
        return None
    if k in ('has_army_experience', 'has_navy_experience', 'has_air_experience', 'has_political_power', 'has_command_power'):
        return _cmp(ctx.get(k), op, v)
    if k == 'has_equipment' and isinstance(v, Block):
        if ctx.get('stockpile') is None:
            return None  # no saved stockpile block: unknown, not an empty stockpile
        rs = []
        stock = ctx.get('stockpile')
        for x in v.entries():
            if not x.key or stock is None:
                rs.append(None); continue
            have = sum(n for arch, n in stock.items() if arch.startswith(str(x.key)))
            rs.append(_cmp(have, x.operator, x.value))
        return combine_and(rs)
    if k == 'num_of_controlled_states':
        return _controlled_states_cmp(ctx.get('tag'), op, v, ctx)
    if k in ('owns_state', 'controls_state', 'has_full_control_of_state'):
        s = _state_ref(v, ctx, state)
        return None if s is None else _state_rule(k, s, ctx['tag'])
    if kl in STATE_QUANTIFIERS and isinstance(v, Block):
        return _quantified_states(kl, v, ctx.get('tag'), ctx)
    if state is not None:
        if k == 'compliance':
            return _cmp(state.get('compliance'), op, v)
        if k == 'resistance':
            return _cmp(state.get('resistance'), op, v)
        if k == 'state' and isinstance(v, int):
            return None if state.get('id') is None else state['id'] == v
        if k == 'has_state_category' and isinstance(v, str):
            return None if state.get('state_category') is None else state['state_category'] == v
        if k == 'has_state_flag' and isinstance(v, str):
            return None if state.get('flags') is None else v in state['flags']
        if k == 'is_capital' and v in ('yes', 'no'):
            return None if state.get('is_capital') is None else state['is_capital'] == _yes(v)
        if k == 'is_owned_and_controlled_by' and _country(v, ctx):
            who = _country(v, ctx)
            return combine_and([_state_rule('is_owned_by', state, who), _state_rule('is_controlled_by', state, who)])
        if k in ('is_owned_by', 'is_controlled_by', 'is_fully_controlled_by') and _country(v, ctx):
            return _state_rule(k, state, _country(v, ctx))
        if k == 'is_core_of':
            if v == 'ROOT':
                return None if state.get('is_core') is None else bool(state['is_core'])
            who = _country(v, ctx)
            if who and state.get('cores') is not None:
                c_orig = ctx.get('country_original_tags')
                if c_orig is None or who in c_orig:
                    return who in state['cores']
        if kl == 'owner' and isinstance(v, Block):
            return _eval_country_scope(v, state.get('owner'), ctx, state)
        if kl == 'controller' and isinstance(v, Block):
            held = state.get('control')
            if held is not None:
                if len(held) == 1:
                    return _eval_country_scope(v, next(iter(held)), ctx, state)
                ctrl_tag = state.get('controller')
                if isinstance(ctrl_tag, str):
                    return _eval_country_scope(v, ctrl_tag, ctx, state)
                parts = [_eval_country_scope(v, t, ctx, state) for t in held]
                return parts[0] if parts and all(x == parts[0] for x in parts) else None
            ctrl_tag = state.get('controller') or state.get('owner')
            return _eval_country_scope(v, ctrl_tag, ctx, state) if isinstance(ctrl_tag, str) else None
        if kl == 'any_neighbor_state' and isinstance(v, Block):
            nbr_map = ctx.get('state_neighbors')
            sid = state.get('id')
            if nbr_map is None or sid is None:
                return None
            nbrs = nbr_map.get(sid, ())
            if not nbrs:
                return False
            all_states = ctx.get('states') or {}
            return combine_or([evaluate(v, ctx, all_states[nid]) for nid in nbrs if nid in all_states])
    return None


def flag_test(b, ctx):
    """has_country_flag = { flag = x value > 2 days > 30 }: the flag must be set, and its saved value and
    the days since it was set must pass. A flag that is not set fails whatever else is asked. `value = n`
    is settled only when the saved value equals n or is lower (equals and at-least then agree); `date`
    and any other key stay unknown."""
    name, records = b.get('flag'), ctx.get('flag_records')
    if not isinstance(name, str) or records is None:
        return None
    if name not in records:
        return False
    rec, results = records[name], []
    for e in b.entries():
        if e.key == 'flag':
            continue
        have = rec.get('value') if e.key == 'value' else rec.get('days_set') if e.key == 'days' else None
        have, need = _num(have), _num(e.value)
        if e.key not in ('value', 'days') or have is None or need is None:
            results.append(None)
        elif e.operator in ('>', '<'):
            results.append(have > need if e.operator == '>' else have < need)
        elif e.operator == '=' and e.key == 'value':
            results.append(True if have == need else False if have < need else None)
        else:
            results.append(None)
    return combine_and(results)


def flags_used(block, ctx, limit=6):
    """{flag: saved value, or "not set"} of every country flag a rule tests with a value or an age, so a
    failed rule can be explained ("USA_CSA_legitimacy is 1, the decision needs more than 2")."""
    out, records = {}, ctx.get('flag_records')

    def walk(b):
        for e in b.entries():
            if len(out) >= limit:
                return
            if e.key == 'has_country_flag' and isinstance(e.value, Block):
                name = e.value.get('flag')
                if isinstance(name, str):
                    out[name] = records[name].get('value', 'set') if name in records else 'not set'
            elif isinstance(e.value, Block):
                walk(e.value)
    if block is not None and records is not None:
        walk(block)
    return out


def _variable(name, ctx):
    """A country variable's saved value (number), a literal number, or None: scoped names
    (global.x, ROOT.x, var:x) and variables absent from the save are not settled here."""
    if _num(name) is not None:
        return name
    known = ctx.get('variables')
    if not isinstance(name, str) or known is None:
        return None
    name = name[4:] if name.startswith('var:') else name
    if '.' in name or ':' in name or '@' in name or '^' in name:
        return None
    return known.get(name)


def variable_test(b):
    """(variable, operator, value) of a check_variable block, or None for a form not read here.
    Short form: { senators_support < senators_total }; long form: { var = x value = y compare = less_than }."""
    if b.get('var') is not None:
        op = COMPARE.get(b.get('compare', 'greater_than_or_equals'))
        return (b.get('var'), op, b.get('value')) if op else None
    tests = [e for e in b.entries() if e.key and e.key not in ('tooltip',)]
    # A bare `x = 5` is ambiguous between equals and at least: left unknown.
    if len(tests) == 1 and tests[0].operator in ('<', '>', '<=', '>=') and not isinstance(tests[0].value, Block):
        return tests[0].key, tests[0].operator, tests[0].value
    return None


def check_variable(b, ctx):
    test = variable_test(b)
    if test is None:
        return None
    have, need = _variable(test[0], ctx), _variable(test[2], ctx)
    if _num(have) is None or _num(need) is None:
        return None
    return VAR_OPS[test[1]](have, need)


def variables_used(block, ctx, limit=12):
    """{name: saved value} of every country variable a rule compares, following scripted triggers,
    so an answer can show the numeric values."""
    out, seen, scripted = {}, set(), ctx.get('scripted_triggers') or {}

    def walk(b, depth):
        for e in b.entries():
            if len(out) >= limit:
                return
            if e.key == 'check_variable' and isinstance(e.value, Block):
                test = variable_test(e.value)
                for name in (test[0], test[2]) if test else ():
                    if isinstance(name, str) and _variable(name, ctx) is not None and _num(name) is None:
                        out[name] = _variable(name, ctx)
            elif isinstance(e.value, Block):
                walk(e.value, depth)
            elif e.key in scripted and e.key not in seen and depth < 8:
                seen.add(e.key)
                walk(scripted[e.key], depth + 1)
    if block is not None and ctx.get('variables'):
        walk(block, 0)
    return out


def complete_context(ctx, intel, c):
    """A copy of the trigger context with what the evaluator needs beyond it, and with
    None for every section the save does not contain (the context has empty sets there).

    Adds is_player, save_dlcs, states_known and, per state, `control`: the tags that hold
    its provinces (province level, as hoi4_get_states reports it), None when not known.
    """
    if ctx.get('_complete'):
        return ctx
    root, tag = intel.root, ctx['tag']
    out = dict(ctx, _complete=True)
    player = root.get('player')
    out['is_player'] = tag == player.upper() if isinstance(player, str) and player else None
    saved = root.block('dlcs')
    out['save_dlcs'] = {x for x in saved.bare() if isinstance(x, str)} if saved is not None else None
    if child(c.block('production'), 'equipments') is None:
        out['stockpile'] = None
    if child(c.block('politics'), 'ideas') is None:
        out['ideas'] = None
    if c.block('technology') is None:
        out['techs'] = None
    out['states_known'] = root.block('states') is not None
    if not out['states_known']:
        out['existing'] = None
    cores_known = c.block('cores') is not None
    m = getattr(intel, 'map', None)
    m = m if m is not None and getattr(m, 'available', False) else None
    moved = []

    def any_moved():
        # The save stores a province controller only where it differs from the state's owner.
        # Without the map those provinces cannot be placed in a state, so then no owner is sure to hold its state.
        if not moved:
            provinces = root.block('provinces')
            moved.append(provinces is not None and any(isinstance(b.get('controller'), str) for _, b in provinces.children()))
        return moved[0]

    # Global saved event targets (saved_event_target = { country = D04 name = UK_INDIA }).
    ets = {}
    for et in root.blocks('saved_event_target'):
        ename = et.get('name')
        if not isinstance(ename, str):
            continue
        if isinstance(et.get('country'), str):
            ets[ename] = {'country': et.get('country')}
        elif isinstance(et.get('state'), int):
            ets[ename] = {'state': et.get('state')}
    countries_blk = root.block('countries')
    out['event_targets'] = ets if (ets or out['states_known'] or countries_blk is not None) else None
    out['arrays'] = _parse_arrays(c.block('variables'))
    out['global_arrays'] = _parse_arrays(root.block('variables'))
    capitals = {}
    caps_set = set()
    c_flags = {}
    c_orig = {}
    c_arrays = {}
    c_dms = {}
    state_cores = {}
    if countries_blk is not None:
        for ct, cb in countries_blk.children():
            if not isinstance(cb, Block) or not isinstance(ct, str):
                continue
            cap = cb.get('capital')
            if isinstance(cap, int):
                capitals[ct] = cap
            if value(cb.block('diplomacy'), 'capitulated') == 'yes':
                caps_set.add(ct)
            fb = cb.block('flags')
            if fb is not None:
                c_flags[ct] = {e.key for e in fb.entries() if e.key}
            c_orig[ct] = cb.get('original_tag', ct)
            arrs = _parse_arrays(cb.block('variables'))
            if arrs is not None:
                c_arrays[ct] = arrs
            c_dms[ct] = dynamic_modifiers(cb)
            cr = cb.block('cores')
            if cr is not None:
                for x in cr.bare():
                    if isinstance(x, int):
                        state_cores.setdefault(x, set()).add(ct)
        out['capitulated_countries'] = caps_set
        out['country_flags'] = c_flags
        out['country_original_tags'] = c_orig
        out['country_arrays'] = c_arrays
        out['country_dynamic_modifiers'] = c_dms
    else:
        out['capitulated_countries'] = None
        out['country_flags'] = None
        out['country_original_tags'] = None
        out['country_arrays'] = None
        out['country_dynamic_modifiers'] = None
    out.setdefault('dynamic_modifiers', dynamic_modifiers(c))

    states_blk = root.block('states')
    state_blocks = {}
    if states_blk is not None:
        for k, b in states_blk.children():
            if isinstance(b, Block):
                state_blocks[intel.state_id(k)] = b
    states = {}
    for sid, s in (ctx.get('states') or {}).items():
        s = dict(s)
        s['id'] = sid
        if not cores_known:
            s['is_core'] = None
        held = set(intel.state_control(sid)) if m is not None else set()
        if not held and isinstance(s.get('controller'), str):
            held = {s['controller']}
        if not held and isinstance(s.get('owner'), str) and not any_moved():
            held = {s['owner']}
        s['control'] = held or None
        sb = state_blocks.get(sid)
        if sb is not None:
            s['state_category'] = sb.get('state_category') if isinstance(sb.get('state_category'), str) else None
            sfb = sb.block('flags')
            s['flags'] = {e.key for e in sfb.entries() if e.key} if sfb is not None else None
            s['dynamic_modifiers'] = dynamic_modifiers(sb)
        if capitals:
            owner_tag = s.get('owner')
            s['is_capital'] = (capitals.get(owner_tag) == sid) if isinstance(owner_tag, str) else False
        if state_cores:
            s['cores'] = state_cores.get(sid, set())
        states[sid] = s
    out['states'] = states
    if m is not None:
        out['state_neighbors'] = {sid: set(m.neighbours.get(sid, ())) | set(m.blocked.get(sid, ())) for sid in states}
    else:
        out['state_neighbors'] = None
    return out
