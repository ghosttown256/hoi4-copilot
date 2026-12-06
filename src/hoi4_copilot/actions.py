"""“What can I do now?” — decisions and national focuses for a country, from the
installed game's rules checked against the save by the small trigger evaluator.

Each requirement is met / not met / unknown; unknown is never turned into a guess.
"""
from __future__ import annotations

from .clausewitz import Block, value
from .errors import CopilotError
from .gamefiles import _read, lenient_parse, render
from .triggers import IGNORE, _country, combine_and, complete_context, entry, evaluate, flags_used, variables_used

MAX_RULE = 90
MAX_FAILED, MAX_UNKNOWN = 3, 2
MAX_NEXT = 4    # focuses a focus opens, named on its row
MAX_LATER = 8   # decisions a category does not show yet, listed when the category is asked for by name
WORD = {True: 'yes', False: 'no', None: 'unknown'}
# Rule keys this module does not read. What they mean has to be confirmed against the
# installed game, so a row that carries one says so (`not_evaluated`) and is otherwise unchanged.
NOT_READ = ('custom_cost_trigger', 'activation', 'days_mission_timeout')


def _rule_text(e):
    if isinstance(e.value, Block):
        text = f'{e.key} {e.operator} {{ {render(e.value)} }}'
    else:
        text = f'{e.key} {e.operator} {e.value}'
    return text if len(text) <= MAX_RULE else text[:MAX_RULE - 1] + '…'


def _requirements(block, ctx, state=None, keep_from=False):
    """Top-level requirements with their result.

    An if / else_if / else chain is replaced by the requirements of the branch that
    applies, so a failed rule is the one that failed. FROM parts need a target: without
    a state they are left out (the caller checks them per target) or, with keep_from,
    listed as unknown, because nothing else will check them.
    """
    return _expand(block.entries() if block is not None else [], ctx, state, keep_from)


def _mentions_from(e):
    """True when an entry or any nested block references FROM (including FROM.owner or value = FROM)."""
    k = e.key or ''
    if k == 'FROM' or k.upper().startswith('FROM.'):
        return True
    if isinstance(e.value, str) and (e.value.upper() == 'FROM' or e.value.upper().startswith('FROM.')):
        return True
    if isinstance(e.value, Block):
        return any(_mentions_from(sub) for sub in e.value.entries())
    return False


def _from_entries(block):
    """Top-level entries (keeping if / else_if / else chains together) that depend on FROM."""
    if block is None:
        return []
    entries = block.entries()
    out = []
    i = 0
    while i < len(entries):
        e = entries[i]
        key = (e.key or '').lower()
        if key == 'if' and isinstance(e.value, Block):
            j = i + 1
            while j < len(entries) and (entries[j].key or '').lower() in ('else_if', 'else') and isinstance(entries[j].value, Block):
                j += 1
            chain = entries[i:j]
            if any(_mentions_from(x) for x in chain):
                out.extend(chain)
            i = j
            continue
        if _mentions_from(e):
            out.append(e)
        i += 1
    return out


def _expand(entries, ctx, state, keep_from):
    out = []
    i = 0
    while i < len(entries):
        e = entries[i]
        key = (e.key or '').lower()
        if e.key is None or key in IGNORE:
            i += 1
            continue
        if key in ('if', 'else_if', 'else') and isinstance(e.value, Block):
            j = i + 1
            while j < len(entries) and (entries[j].key or '').lower() in ('else_if', 'else') and isinstance(entries[j].value, Block):
                j += 1
            chain = entries[i:j]
            if state is None and not keep_from and any(_mentions_from(x) for x in chain):
                i = j
                continue
            for x in chain:
                cond = True if x.key.lower() == 'else' else evaluate(x.value.block('limit'), ctx, state)
                if cond is None:
                    # Which branch applies is not known: the chain is one unknown requirement.
                    out.append((x, None))
                    break
                if cond:
                    out.extend(_expand([y for y in x.value.entries() if y.key != 'limit'], ctx, state, keep_from))
                    break
            i = j
            continue
        if state is None and not keep_from and _mentions_from(e):
            i += 1
            continue
        out.append((e, entry(e, ctx, state)))
        i += 1
    return out


def _listed(row, key, items, most):
    """A cut list never hides that it was cut: <key>_total is added when it is longer."""
    if items:
        row[key] = items[:most]
        if len(items) > most:
            row[key + '_total'] = len(items)


def _numbers(row, block, ctx):
    """The saved values of the country variables a requirement compares (e.g. senators_support,
    quorum_high), so a failed or met rule can be explained with numbers."""
    used = variables_used(block, ctx) if block is not None else {}
    if used:
        row['variables'] = used
    flags = flags_used(block, ctx) if block is not None else {}
    if flags:
        row.setdefault('flags', {}).update(flags)


def _context(intel, tag, c):
    # The completed context (see triggers.complete_context), once per trigger context.
    raw = intel.trigger_context(tag, c)
    done = getattr(intel, '_ctx_done', None)
    if done is None or done[0] is not raw:
        done = intel._ctx_done = (raw, complete_context(raw, intel, c))
    return done[1]


def _decision_status(c):
    status = {}
    ds = c.block('decision_status')
    for b in (ds.blocks('active_timed_decision') if ds is not None else []):
        status[b.get('decision')] = 'active' if b.get('state') != 're_enable_cooldown' else 'cooldown'
    for b in (ds.blocks('decision_to_remove') if ds is not None else []):
        # Taken and still in effect until its days_remove run out.
        status.setdefault(b.get('decision'), 'active')
    for b in (ds.blocks('decision_to_re_enable') if ds is not None else []):
        days = b.get('days')
        if isinstance(days, (int, float)) and days > 0:
            status.setdefault(b.get('decision'), 'cooldown')
    return status


def _decisions_taken_once(c):
    """Completed non-targeted decisions recorded with a 0-day re-enable marker in `decision_status`,
    which Clausewitz keeps permanently so `fire_only_once = yes` decisions cannot be taken again."""
    done = set()
    ds = c.block('decision_status')
    if ds is None:
        return done
    still_running = {
        b.get('decision')
        for name in ('active_timed_decision', 'decision_to_remove')
        for b in ds.blocks(name)
        if b.get('state') != 're_enable_cooldown'
    }
    for b in ds.blocks('decision_to_re_enable'):
        d, days = b.get('decision'), b.get('days')
        if isinstance(d, str) and days == 0 and not isinstance(days, bool) and d not in still_running:
            done.add(d)
    for b in ds.blocks('active_timed_decision'):
        d, days = b.get('decision'), b.get('days')
        if isinstance(d, str) and b.get('state') == 're_enable_cooldown' and days == 0 and not isinstance(days, bool) and d not in still_running:
            done.add(d)
    return done


def _decision_days(c):
    """Days left on running timed decisions and missions (active_timed_decision / decision_to_remove `days`)."""
    out = {}
    ds = c.block('decision_status')
    for name in ('active_timed_decision', 'decision_to_remove'):
        for b in (ds.blocks(name) if ds is not None else []):
            d = b.get('days')
            if isinstance(d, (int, float)) and not isinstance(d, bool) and d > 0 and b.get('state') != 're_enable_cooldown':
                out.setdefault(b.get('decision'), d)
    return out


def _targeted_decision_status(c):
    """{(decision, target_key): 'active' | 'cooldown'} for running or cooling targeted decisions."""
    out = {}
    ds = c.block('decision_status')
    if ds is None:
        return out
    for b in ds.blocks('active_targeted_decision'):
        d, tgt, st, days = b.get('decision'), b.get('target'), b.get('state'), b.get('days')
        if not isinstance(d, str) or tgt is None:
            continue
        tkey = str(tgt)
        if st == 're_enable_cooldown' and isinstance(days, (int, float)) and not isinstance(days, bool) and days > 0:
            out[(d, tkey)] = 'cooldown'
        elif st in ('completed', 'active') and isinstance(days, (int, float)) and not isinstance(days, bool) and days > 0:
            out.setdefault((d, tkey), 'active')
    for b in ds.blocks('targeted_decision_to_re_enable'):
        d, tgt, days = b.get('decision'), b.get('target'), b.get('days')
        if isinstance(d, str) and tgt is not None and isinstance(days, (int, float)) and not isinstance(days, bool) and days > 0:
            out.setdefault((d, str(tgt)), 'cooldown')
    return out


def decisions(intel, tag, c, category_filter='', limit=40):
    gd = intel.game
    ctx = _context(intel, tag, c)
    idx = gd.index()
    prefixes = (tag + '_', str(ctx.get('original_tag', tag)) + '_')
    status = _decision_status(c)
    targeted_status = _targeted_decision_status(c)
    taken_once = _decisions_taken_once(c)
    days_left = _decision_days(c)
    states = ctx['states']
    cats = {}
    for key, rec in idx['decision_category'].items():
        b = rec['block']
        shown = combine_and([evaluate(b.block('allowed'), ctx), evaluate(b.block('visible'), ctx)])
        name = gd.name(key) or key
        asked = bool(category_filter) and category_filter.lower() in (key + ' ' + name).lower()
        if category_filter and not asked:
            continue
        # A category asked for by name is shown even when its visibility is unknown (marked so), never dropped.
        if shown is False or (shown is None and not key.startswith(prefixes) and not asked):
            continue
        cats[key] = dict(key=key, name=name, visible=shown, decisions=[], asked=asked)
        if b.block('available') is not None:
            cats[key]['not_evaluated'] = ['available']
    for key, rec in idx['decision'].items():
        cat = cats.get(rec.get('category'))
        if cat is None:
            continue
        b = rec['block']
        targets = b.block('targets')
        targeted = b.get('state_target') == 'yes' or (targets is not None and all(isinstance(x, int) for x in targets.bare()))
        # target_array is written `target_array = <name>`; the array itself is not in the save.
        array = b.get('target_array') if b.get('target_array') is not None else b.block('target_array')
        country_target = not targeted and (b.block('target_trigger') is not None or targets is not None or array is not None)
        if b.get('fire_only_once') == 'yes' and not targeted and not country_target and key in taken_once:
            continue
        country_candidates = None
        if country_target:
            existing = ctx.get('existing')
            has_builtin_array = isinstance(array, str) and array.lower() in ('subjects', 'enemies', 'allies', 'faction_members')
            if has_builtin_array:
                arr_l = array.lower()
                if arr_l == 'subjects' and ctx.get('subjects') is not None:
                    country_candidates = sorted(ctx['subjects'])
                elif arr_l == 'enemies' and ctx.get('enemies') is not None:
                    country_candidates = sorted(ctx['enemies'])
                elif arr_l in ('allies', 'faction_members') and ctx.get('faction_members') is not None:
                    country_candidates = sorted(x for x in ctx['faction_members'] if x != tag)
            elif b.block('target_trigger') is not None:
                if targets is not None:
                    raw_t = [x for x in targets.bare() if isinstance(x, str)]
                    resolved_t = [_country(x, ctx) for x in raw_t]
                    if resolved_t and all(t is not None for t in resolved_t):
                        uniq = list(dict.fromkeys(resolved_t))
                        country_candidates = [t for t in uniq if t in existing] if existing is not None else uniq
                elif array is None and existing is not None:
                    country_candidates = sorted(existing)
        per_target = targeted or (country_candidates is not None)
        # With evaluated targets the FROM parts are checked per target below; otherwise nothing checks them.
        hidden = [('allowed', e, r) for e, r in _requirements(b.block('allowed'), ctx, keep_from=True)]
        hidden += [('visible', e, r) for e, r in _requirements(b.block('visible'), ctx, keep_from=not per_target)]
        shown = combine_and([r for _, _, r in hidden])
        own = key.startswith(prefixes) or rec.get('category', '').startswith(prefixes) or cat.get('asked')
        if shown is False and cat.get('asked') and all(r is not False for where, _, r in hidden if where == 'allowed'):
            # A category asked for by name also lists what the game does not show yet and why, so the
            # order of a chain is visible (e.g. when visibility depends on a country variable threshold).
            later = dict(key=key, name=gd.name(key) or key)
            if isinstance(b.get('cost'), (int, float)):
                later['cost'] = b.get('cost')
            _listed(later, 'failed', [_rule_text(e) for where, e, r in hidden if where == 'visible' and r is False], MAX_FAILED)
            _numbers(later, b.block('visible'), ctx)
            cat.setdefault('not_visible_yet', []).append(later)
        # Unknown visibility on another country's or generic decision is noise, not an option.
        if shown is False or (shown is None and not own):
            continue
        reqs = _requirements(b.block('available'), ctx, keep_from=not per_target)
        cost = b.get('cost')
        cost = cost if isinstance(cost, (int, float)) else None
        if cost is not None:
            # Unknown political power is an unknown requirement, never a met one.
            pp = ctx.get('has_political_power')
            reqs.append((None, None if pp is None else pp >= cost))
        target_ph = '<country>' if country_target else '<state>'
        row = dict(key=key, name=(gd.name(key) or key).replace('[From.GetName]', target_ph).replace('[FROM.GetName]', target_ph))
        if cost is not None:
            row['cost'] = cost
        running = status.get(key)
        if running:
            row['status'] = running
            if days_left.get(key):
                # Remaining days on an active timed decision or mission.
                row['days_left'] = days_left[key]
        if b.block('target_root_trigger') is not None:
            reqs.extend(_requirements(b.block('target_root_trigger'), ctx, keep_from=True))
        results = [r for _, r in reqs]
        failed = [_rule_text(e) if e is not None else f'political power >= {cost}' for e, r in reqs if r is False]
        unknown = [_rule_text(e) if e is not None else f'political power >= {cost}' for e, r in reqs if r is None]
        if shown is None:
            # An own decision whose visibility cannot be decided is not a confident option.
            row['visible'] = 'unknown'
            results.append(None)
            unknown += [f'{where}: {_rule_text(e)}' for where, e, r in hidden if r is None]
        if running and not targeted and not country_target:
            # Running or cooling down: it cannot be taken again now (a targeted one can, on another target).
            results.append(False)
            failed.insert(0, 'already active' if running == 'active' else 'on cooldown')
        if country_target:
            if country_candidates is None:
                # Targets come from a custom array or script; their conditions are not evaluated.
                row['targets'] = 'countries (not evaluated)'
                results.append(None)
            else:
                vis_from = _from_entries(b.block('visible'))
                avail_from = _from_entries(b.block('available'))
                ready_countries, not_ready_countries, unknown_countries = [], [], []
                for ctag in country_candidates:
                    cctx = dict(ctx, from_country=ctag)
                    tt = evaluate(b.block('target_trigger'), cctx)
                    if tt is False:
                        continue
                    seen = combine_and([r for _, r in _expand(vis_from, cctx, None, True)]) if vis_from else True
                    if seen is False:
                        continue
                    avail_reqs = _expand(avail_from, cctx, None, True) if avail_from else []
                    tstatus = targeted_status.get((key, ctag))
                    if tstatus:
                        avail_reqs.insert(0, (None, False))
                    per = combine_and([tt, seen] + [r for _, r in avail_reqs])
                    if per is True:
                        ready_countries.append(ctag)
                    elif per is False:
                        if tt is True and seen is True:
                            reasons = [('already active' if tstatus == 'active' else 'on cooldown') if e is None else _rule_text(e) for e, r in avail_reqs if r is False][:2]
                            not_ready_countries.append((ctag, reasons))
                    else:
                        unknown_countries.append(ctag)
                clabel = lambda t: f'{intel.country_name(t)} ({t})' if intel.country_name(t) else t
                row['targets_ready'] = len(ready_countries)
                if unknown_countries:
                    row['targets_unknown'] = len(unknown_countries)
                if ready_countries:
                    row['example_targets'] = [clabel(t) for t in ready_countries[:3]]
                    cap = 20 if cat.get('asked') else 10
                    row['ready_targets'] = [clabel(t) for t in ready_countries[:cap]]
                    if len(ready_countries) > cap:
                        row['ready_targets_total'] = len(ready_countries)
                if not_ready_countries and (cat.get('asked') or not ready_countries):
                    row['targets_visible_not_ready'] = len(not_ready_countries)
                    cap_nr = 8 if cat.get('asked') else 4
                    row['visible_not_ready'] = [dict(country=clabel(t), **({'failed': reasons} if reasons else {})) for t, reasons in not_ready_countries[:cap_nr]]
                if unknown_countries and (cat.get('asked') or len(unknown_countries) <= 10):
                    cap_unk = 20 if cat.get('asked') else 10
                    row['unknown_targets'] = [clabel(t) for t in unknown_countries[:cap_unk]]
                    if len(unknown_countries) > cap_unk:
                        row['unknown_targets_total'] = len(unknown_countries)
                results.append(True if ready_countries else (None if unknown_countries else False))
        ready_targets_count = None
        if targeted and not ctx.get('states_known', True):
            row['targets'] = 'states (not in the save)'
            results.append(None)
        elif targeted:
            # Without a targets list every state is a candidate and target_trigger filters. When the
            # candidates come from target_array or from script (neither list nor trigger), they are
            # not known here: a state that passes is then only possible, never ready.
            ids = [x for x in targets.bare() if isinstance(x, int)] if targets is not None else list(states)
            possible_only = targets is None and (array is not None or b.block('target_trigger') is None)
            vis_from = _from_entries(b.block('visible'))
            avail_from = _from_entries(b.block('available'))
            ready_states, not_ready_states, unknown_states = [], [], []
            for sid in ids:
                st = states.get(sid)
                if st is None:
                    continue
                tt = evaluate(b.block('target_trigger'), ctx, st)
                if tt is False:
                    continue
                seen = combine_and([r for _, r in _expand(vis_from, ctx, st, True)]) if vis_from else True
                if seen is False:
                    continue
                avail_reqs = _expand(avail_from, ctx, st, True) if avail_from else []
                per = combine_and([tt, seen] + [r for _, r in avail_reqs])
                if per is True and not possible_only:
                    ready_states.append(sid)
                elif per is False:
                    if tt is True and seen is True:
                        reasons = [_rule_text(e) for e, r in avail_reqs if r is False][:2]
                        not_ready_states.append((sid, reasons))
                else:
                    unknown_states.append(sid)
            ready_targets_count = len(ready_states)
            row['targets_ready'] = len(ready_states)
            if unknown_states:
                row['targets_unknown'] = len(unknown_states)
            if possible_only:
                row['targets'] = 'states from target_array (not evaluated)' if array is not None else 'states set by script (not evaluated)'
            if ready_states:
                row['example_targets'] = [intel.state_label(s) for s in ready_states[:3]]
                cap = 20 if cat.get('asked') else 10
                row['ready_targets'] = [intel.state_label(s) for s in ready_states[:cap]]
                if len(ready_states) > cap:
                    row['ready_targets_total'] = len(ready_states)
            if not_ready_states and (cat.get('asked') or not ready_states):
                row['targets_visible_not_ready'] = len(not_ready_states)
                cap_nr = 8 if cat.get('asked') else 4
                row['visible_not_ready'] = [dict(state=intel.state_label(s), **({'failed': reasons} if reasons else {})) for s, reasons in not_ready_states[:cap_nr]]
            if unknown_states and not possible_only and (cat.get('asked') or len(unknown_states) <= 10):
                row['unknown_targets'] = [intel.state_label(s) for s in unknown_states[:6]]
            results.append(True if ready_states else (None if unknown_states else False))
        ready = combine_and(results)
        # A generic decision that fails is noise, unless it is the one running now.
        if ready is False and not own and not running:
            continue
        row['ready'] = WORD[ready]
        _listed(row, 'failed', failed, MAX_FAILED)
        _listed(row, 'unknown', unknown, MAX_UNKNOWN)
        _numbers(row, b.block('available'), ctx)
        if shown is None:
            _numbers(row, b.block('visible'), ctx)
        skipped = [k for k in NOT_READ if any(e.key == k for e in b.entries())]
        if skipped:
            row['not_evaluated'] = skipped
        days = b.get('days_remove')
        if isinstance(days, (int, float)):
            row['days_remove'] = days
        if ready is True and not country_target:
            n = intel.repeatable_now(b, ctx, cost, targets_ready=ready_targets_count if targeted else None)
            if n is not None and n != 1:
                row['max_now'] = n
        cat['decisions'].append(row)
    order = {'yes': 0, 'unknown': 1, 'no': 2}
    out = []
    for cat in cats.values():
        cat.pop('asked', None)
        later = cat.get('not_visible_yet')
        if later and len(later) > MAX_LATER:
            cat['not_visible_yet'], cat['not_visible_yet_total'] = later[:MAX_LATER], len(later)
        if not cat['decisions'] and not later:
            continue
        cat['visible'] = WORD[cat['visible']]
        cat['decisions'].sort(key=lambda d: (order[d['ready']], d['key']))
        cat['ready'] = sum(1 for d in cat['decisions'] if d['ready'] == 'yes')
        out.append(cat)
    out.sort(key=lambda c: (-c['ready'], not c['key'].startswith(prefixes), c['key']))
    total = sum(len(c['decisions']) for c in out)
    shown = 0
    for cat in out:
        room = max(0, limit - shown)
        if len(cat['decisions']) > room:
            cat['hidden'] = len(cat['decisions']) - room
            cat['decisions'] = cat['decisions'][:room]
        shown += len(cat['decisions'])
    return dict(categories=[c for c in out if c['decisions'] or c.get('hidden')], decisions_total=total, decisions_shown=shown)


def _shared_focuses(gd, tree):
    """Shared focuses a tree pulls in: the ones it names with `shared_focus = <id>` and every
    shared focus below them (through prerequisites). Read from the game files, because the
    index files every shared focus under the pseudo-tree 'shared'."""
    cache = getattr(gd, '_tree_shared', None)
    if cache is None:
        roots, needs = {}, {}
        for path in gd._files('national_focus'):
            text = _read(path)
            if text is None:
                continue
            try:
                for key, block in lenient_parse(text).children():
                    if key == 'focus_tree':
                        roots.setdefault(block.get('id'), set()).update(x for x in block.values('shared_focus') if isinstance(x, str))
                    elif key == 'shared_focus' and isinstance(block.get('id'), str):
                        needs.setdefault(block.get('id'), {f for p in block.blocks('prerequisite') for f in p.values('focus')})
            except CopilotError:
                continue
        cache = gd._tree_shared = (roots, needs)
    roots, needs = cache
    found = set(roots.get(tree, ())) & needs.keys()
    while True:
        more = {k for k, need in needs.items() if k not in found and need & found}
        if not more:
            return found
        found |= more


def focuses(intel, tag, c, limit=15):
    gd = intel.game
    ctx = _context(intel, tag, c)
    index = gd.index()['focus']
    tree = c.get('focus_tree') or value(c.block('focus'), 'tree')
    done = ctx['focuses']
    current = value(c.block('focus'), 'current')
    inferred = None
    if tree is None and isinstance(current, str) and index.get(current, {}).get('tree') not in (None, 'shared'):
        # The focus in progress belongs to the tree in use.
        tree, inferred = index[current]['tree'], 'current focus'
    members = ({k for k, rec in index.items() if rec.get('tree') == tree} | _shared_focuses(gd, tree)) if tree is not None else set()
    if not members:
        # Not identified is not "nothing available": say so instead of counting zero.
        note = (f'Focus tree {tree} is not in the installed game files, so the available focuses are unknown, not zero. Check that HOI4_GAME_DIR and the mods match the save.'
                if tree is not None else
                'The save does not name the country\'s focus tree (no focus_tree, no focus/tree), so the available focuses are unknown, not zero. Read them in the in-game focus tree.')
        return dict(tree=tree, tree_name=gd.name(tree) if tree else None, current=current, available=[], available_total=None, tree_known=False, note=note)
    out = []
    for key, rec in index.items():
        if key not in members or key in done:
            continue
        b = rec['block']
        prereq_groups = [[x for x in p.values('focus')] for p in b.blocks('prerequisite')]
        if not all(any(f in done for f in g) for g in prereq_groups if g):
            continue
        excl = [f for m in b.blocks('mutually_exclusive') for f in m.values('focus')]
        if any(f in done for f in excl):
            continue
        reqs = _requirements(b.block('available'), ctx, keep_from=True)
        ready = combine_and([r for _, r in reqs])
        row = dict(key=key, name=gd.name(key) or key, ready=WORD[ready])
        cost = b.get('cost')
        if isinstance(cost, (int, float)):
            row['days'] = round(cost * 7)
        if key == current:
            row['in_progress'] = True
        _listed(row, 'failed', [_rule_text(e) for e, r in reqs if r is False], MAX_FAILED)
        _listed(row, 'unknown', [_rule_text(e) for e, r in reqs if r is None], MAX_UNKNOWN)
        _numbers(row, b.block('available'), ctx)
        if b.block('bypass') is not None and b.block('bypass').entries():
            # An empty bypass = { } is never met in the game.
            # bypass = { … } met means the game skips the focus (completed at once, without its reward).
            row['bypass_now'] = WORD[evaluate(b.block('bypass'), ctx)]
        if b.block('allow_branch') is not None:
            row['not_evaluated'] = ['allow_branch']
        if excl:
            row['excludes'] = [gd.name(f) or f for f in excl[:3]]
        # What it opens, with high-value rewards in brackets (e.g. "Focus Name (research slot)").
        nxt = [n for n in gd.focus_leads_to(key) if n['key'] in members and n['key'] not in done]
        if nxt:
            row['leads_to'] = [n['name'] + (f" ({', '.join(n['gives'])})" if n.get('gives') else '') for n in nxt[:MAX_NEXT]]
            if len(nxt) > MAX_NEXT:
                row['leads_to_total'] = len(nxt)
        desc = gd.name(key + '_desc')
        if desc:
            row['description'] = desc[:200]
        out.append(row)
    order = {'yes': 0, 'unknown': 1, 'no': 2}
    out.sort(key=lambda f: (not f.get('in_progress'), order[f['ready']], f['key']))
    result = dict(tree=tree, tree_name=gd.name(tree) if tree else None, current=current, available=out[:limit], available_total=len(out))
    if any('bypass_now' in r for r in out[:limit]):
        result['bypass_note'] = 'bypass_now yes: the game skips this focus when it comes up (completed at once, without its reward); unknown: check in game.'
    if inferred:
        result['tree_inferred_from'] = inferred
    return result
