# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""“What can I do now?” — decisions and national focuses for a country, from the
installed game's rules checked against the save by the small trigger evaluator.

Each requirement is met / not met / unknown; unknown is never turned into a guess.
"""
from __future__ import annotations

from copy import deepcopy

from .clausewitz import Block, value
from .gamefiles import put, render
from .triggers import IGNORE, _country, combine_and, combine_or, complete_context, entry, evaluate, flags_used, variables_used

MAX_RULE = 90
MAX_FAILED, MAX_UNKNOWN = 3, 2
MAX_NEXT = 4    # focuses a focus opens, named on its row
MAX_LATER = 8   # decisions a category does not show yet, listed when the category is asked for by name
MAX_TARGET_FAILED = 2   # failed rules named for one target that is not ready
MAX_EXCLUDES = 3
MAX_DESCRIPTION = 200
MAX_UNKNOWN_CATEGORIES = 10
MAX_MEMO = 8    # evaluated decision lists kept per country (one per category filter)
WORD = {True: 'yes', False: 'no', None: 'unknown'}
ORDER = {'yes': 0, 'unknown': 1, 'no': 2}
# Rule keys of a mission. The module does not evaluate them, so a row that carries one says so
# (`not_evaluated`); the player cannot start a mission, so such a row is never ready "yes".
NOT_READ = ('activation', 'days_mission_timeout')
# Index labels for shared_focus / joint_focus blocks: they name no focus tree.
PSEUDO_TREES = (None, 'shared', 'joint')
OMITTED_NOTE = ('not_ready_omitted / visibility_unknown_omitted count decisions left out of this list: generic decisions '
                '(not this country\'s own) that are not ready now, or whose visibility the server cannot decide. Those inside a '
                'listed category are part of its hidden count and of decisions_total; visibility_unknown_categories names '
                'categories left out whole. Call again with category=<category key> to list them with their failed rules.')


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
            if key != 'if':
                # An else / else_if with no if before it is not a construct read here: unknown.
                out.append((e, None))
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
        _cut(row, 'variables', used, variables_used(block, ctx, limit=None))
    flags = flags_used(block, ctx) if block is not None else {}
    if flags:
        row.setdefault('flags', {}).update(flags)
        _cut(row, 'flags', flags, flags_used(block, ctx, limit=None))


def _cut(row, key, shown, every):
    """<key>_total when the evidence dict was cut, as for the cut lists."""
    if len(every) > len(shown):
        row[key + '_total'] = len(every)


def _context(intel, tag, c):
    # The completed context (see triggers.complete_context), once per trigger context.
    raw = intel.trigger_context(tag, c)
    done = getattr(intel, '_ctx_done', None)
    if done is None or done[0] is not raw:
        done = intel._ctx_done = (raw, complete_context(raw, intel, c))
    return done[1]


def _days_left(days):
    return isinstance(days, (int, float)) and not isinstance(days, bool) and days > 0


def _decision_status(c):
    """{decision: 'active' | 'cooldown' | another saved state} for non-targeted decisions.

    `active` is read the way the trigger context reads it for has_decision (state = active, or a
    decision_to_remove entry), so a row and a rule in one answer agree. A cooldown needs days left
    in either list. Any other saved state is passed on as it is: what it means is not confirmed.
    """
    status = {}
    ds = c.block('decision_status')
    for b in (ds.blocks('active_timed_decision') if ds is not None else []):
        state = b.get('state')
        if state == 'active':
            status[b.get('decision')] = 'active'
        elif state != 're_enable_cooldown':
            status[b.get('decision')] = state if isinstance(state, str) else 'unknown'
        elif _days_left(b.get('days')):
            status[b.get('decision')] = 'cooldown'
    for b in (ds.blocks('decision_to_remove') if ds is not None else []):
        # Taken and still in effect until its days_remove run out.
        if status.get(b.get('decision')) not in ('active', 'cooldown'):
            status[b.get('decision')] = 'active'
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


def _note(reqs, results, failed, unknown, prefix=''):
    """Add evaluated requirements to a row's results, naming the failed and the unknown ones."""
    for e, r in reqs:
        results.append(r)
        if r is False:
            failed.append(prefix + _rule_text(e))
        elif r is None:
            unknown.append(prefix + _rule_text(e))


def _target_entry(label_key, label, avail_reqs, tstatus):
    """One target that is shown but not ready, with the rules that fail for it."""
    row = {label_key: label}
    reasons = [('already active' if tstatus == 'active' else 'on cooldown') if e is None else _rule_text(e)
               for e, r in avail_reqs if r is False]
    _listed(row, 'failed', reasons, MAX_TARGET_FAILED)
    return row


def decisions(intel, tag, c, category_filter='', limit=40):
    ctx = _context(intel, tag, c)
    # Evaluating every decision against every state is the expensive part and does not depend on
    # `limit`, so it is kept per country and category filter for as long as the save's context lives.
    memo = getattr(intel, '_decisions_memo', None)
    if memo is None or memo[0] is not ctx:
        memo = intel._decisions_memo = (ctx, {})
    name = (category_filter or '').lower()
    built = memo[1].get(name)
    if built is None:
        if len(memo[1]) >= MAX_MEMO:
            memo[1].clear()
        built = memo[1][name] = _evaluated_decisions(intel, tag, c, ctx, category_filter or '')
    return _limited(built, limit)


def _limited(built, limit):
    """The evaluated categories cut to `limit` rows: ready rows first across all categories, then
    unknown, then not ready, so a row the player cannot use never takes the place of one they can."""
    cats = built['categories']
    ranked = sorted((ORDER[d['ready']], ci, ri) for ci, cat in enumerate(cats) for ri, d in enumerate(cat['decisions']))
    keep = {(ci, ri) for _, ci, ri in ranked[:max(0, limit)]}
    out, total, shown = [], 0, 0
    for ci, cat in enumerate(cats):
        rows = [d for ri, d in enumerate(cat['decisions']) if (ci, ri) in keep]
        omitted = cat.get('not_ready_omitted', 0) + cat.get('visibility_unknown_omitted', 0)
        hidden = len(cat['decisions']) - len(rows) + omitted
        total += len(cat['decisions']) + omitted
        shown += len(rows)
        cat = dict(cat, decisions=rows)
        if hidden:
            cat['hidden'] = hidden
        if rows or hidden or cat.get('not_visible_yet'):
            out.append(cat)
    result = dict(categories=out, decisions_total=total, decisions_shown=shown)
    result.update(built['extra'])
    # The caller may shorten what it gets; the kept rows must stay whole.
    return deepcopy(result)


def _evaluated_decisions(intel, tag, c, ctx, category_filter):
    gd = intel.game
    idx = gd.index()
    prefixes = (tag + '_', str(ctx.get('original_tag', tag)) + '_')
    status = _decision_status(c)
    status_known = c.block('decision_status') is not None
    targeted_status = _targeted_decision_status(c)
    targeted_running = {d for d, _ in targeted_status}
    taken_once = _decisions_taken_once(c)
    days_left = _decision_days(c)
    states = ctx['states']
    cats = {}
    matched = 0
    for key, rec in idx['decision_category'].items():
        b = rec['block']
        name = gd.name(key) or key
        asked = bool(category_filter) and category_filter.lower() in (key + ' ' + name).lower()
        if category_filter and not asked:
            continue
        matched += 1
        shown = combine_and([evaluate(b.block('allowed'), ctx), evaluate(b.block('visible'), ctx)])
        # A category asked for by name is listed even when its visibility is unknown (marked so). Any other
        # category the game does not show, or may not show, gets rows only for decisions running in it.
        listed = shown is True or (shown is None and (key.startswith(prefixes) or asked))
        cats[key] = dict(key=key, name=name, visible=shown, decisions=[], asked=asked, listed=listed, reqs=[])
        if b.block('available') is not None:
            # The category's own rule gates every decision in it.
            cats[key]['reqs'] = _requirements(b.block('available'), ctx, keep_from=True)
            cats[key]['available'] = WORD[combine_and([r for _, r in cats[key]['reqs']])]
    for key, rec in idx['decision'].items():
        cat = cats.get(rec.get('category'))
        if cat is None:
            continue
        running = status.get(key)
        if not running and cat['visible'] is False:
            continue
        b = rec['block']
        targets = b.block('targets')
        targeted = b.get('state_target') == 'yes' or (targets is not None and all(isinstance(x, int) for x in targets.bare()))
        # target_array is written `target_array = <name>`; the array itself is not in the save.
        array = b.get('target_array') if b.get('target_array') is not None else b.block('target_array')
        country_target = not targeted and (b.block('target_trigger') is not None or targets is not None or array is not None)
        if b.get('fire_only_once') == 'yes' and not targeted and not country_target and key in taken_once:
            if cat['listed']:
                cat['taken_once_omitted'] = cat.get('taken_once_omitted', 0) + 1
            continue
        country_candidates = None
        existing = ctx.get('existing')
        # target_non_existing = yes: a country that does not exist (yet) can be the target.
        non_existing = country_target and b.get('target_non_existing') == 'yes'
        others_possible = False
        if country_target:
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
                        country_candidates = uniq if existing is None or non_existing else [t for t in uniq if t in existing]
                elif array is None and existing is not None:
                    country_candidates = sorted(existing)
                    # Only the countries that exist are candidates here, so "none is ready" does not settle the others.
                    others_possible = non_existing
        per_target = targeted or (country_candidates is not None)
        # With evaluated targets the FROM parts are checked per target below; otherwise nothing checks them.
        hidden = [('allowed', e, r) for e, r in _requirements(b.block('allowed'), ctx, keep_from=True)]
        hidden += [('visible', e, r) for e, r in _requirements(b.block('visible'), ctx, keep_from=not per_target)]
        shown = combine_and([r for _, _, r in hidden])
        own = key.startswith(prefixes) or rec.get('category', '').startswith(prefixes) or cat.get('asked')
        if shown is False and not running and cat.get('asked') and all(r is not False for where, _, r in hidden if where == 'allowed'):
            # A category asked for by name also lists what the game does not show yet and why, so the
            # order of a chain is visible (e.g. when visibility depends on a country variable threshold).
            later = dict(key=key, name=gd.name(key) or key)
            if isinstance(b.get('cost'), (int, float)):
                later['cost'] = b.get('cost')
            _listed(later, 'failed', [_rule_text(e) for where, e, r in hidden if where == 'visible' and r is False], MAX_FAILED)
            _numbers(later, b.block('visible'), ctx)
            cat.setdefault('not_visible_yet', []).append(later)
        # A decision the save says is running is always listed: its status and deadline are facts.
        if not running:
            if shown is False:
                continue
            # Unknown visibility on another country's or generic decision is noise, not an option: counted, not listed.
            if not cat['listed'] or (shown is None and not own):
                cat['visibility_unknown_omitted'] = cat.get('visibility_unknown_omitted', 0) + 1
                continue
        results, failed, unknown = [], [], []
        _note(cat['reqs'], results, failed, unknown, 'category: ')
        _note(_requirements(b.block('available'), ctx, keep_from=not per_target), results, failed, unknown)
        custom_cost = b.block('custom_cost_trigger')
        if custom_cost is not None:
            _note(_requirements(custom_cost, ctx, keep_from=True), results, failed, unknown, 'custom cost: ')
        raw_cost = b.get('cost')
        cost = raw_cost if isinstance(raw_cost, (int, float)) and not isinstance(raw_cost, bool) else None
        target_ph = '<country>' if country_target else '<state>'
        row = dict(key=key, name=(gd.name(key) or key).replace('[From.GetName]', target_ph).replace('[FROM.GetName]', target_ph))
        if cost is not None:
            row['cost'] = cost
            # Unknown political power is an unknown requirement, never a met one.
            pp = ctx.get('has_political_power')
            affordable = None if pp is None else pp >= cost
            results.append(affordable)
            if affordable is not True:
                (failed if affordable is False else unknown).append(f'political power >= {cost}')
        elif raw_cost is not None:
            # A script constant (@name) or a variable: the price is in the rules but not as a number.
            row['cost_text'] = str(raw_cost)
            results.append(None)
            unknown.append(f'cost = {raw_cost} (not a number in the rule, so the price is unknown)')
        if running:
            row['status'] = running
            if running in ('active', 'cooldown') and days_left.get(key):
                # Remaining days on an active timed decision or mission.
                row['days_left'] = days_left[key]
        if b.block('target_root_trigger') is not None:
            _note(_requirements(b.block('target_root_trigger'), ctx, keep_from=True), results, failed, unknown)
        if shown is None:
            # An own decision whose visibility cannot be decided is not a confident option.
            row['visible'] = 'unknown'
            results.append(None)
            unknown += [f'{where}: {_rule_text(e)}' for where, e, r in hidden if r is None]
        elif shown is False:
            row['visible'] = 'no'
        if running and not targeted and not country_target:
            # Running or cooling down: it cannot be taken again now (a targeted one can, on another target).
            if running in ('active', 'cooldown'):
                results.append(False)
                failed.insert(0, 'already active' if running == 'active' else 'on cooldown')
            else:
                results.append(None)
                unknown.insert(0, f'saved decision state "{running}" is not understood: it may be running')
        skipped = [k for k in NOT_READ if any(e.key == k for e in b.entries())]
        if skipped and not running and key not in targeted_running:
            # A mission is started by the game (activation), never by the player.
            if status_known:
                results.append(False)
                failed.insert(0, 'mission not running: the game starts it, the player cannot')
            else:
                results.append(None)
                unknown.insert(0, 'mission: the save has no decision_status, so whether it is running is unknown')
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
                    if per is True and existing is None and not non_existing:
                        # Without a states block the save does not say whether the country exists.
                        per = None
                    if per is True:
                        ready_countries.append(ctag)
                    elif per is False:
                        if tt is True and seen is True:
                            not_ready_countries.append((ctag, avail_reqs, tstatus))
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
                    row['visible_not_ready'] = [_target_entry('country', clabel(t), reqs, ts) for t, reqs, ts in not_ready_countries[:cap_nr]]
                if unknown_countries and (cat.get('asked') or len(unknown_countries) <= 10):
                    cap_unk = 20 if cat.get('asked') else 10
                    row['unknown_targets'] = [clabel(t) for t in unknown_countries[:cap_unk]]
                    if len(unknown_countries) > cap_unk:
                        row['unknown_targets_total'] = len(unknown_countries)
                if others_possible and not ready_countries:
                    row['targets'] = 'countries that exist were checked; countries that do not exist can be targets too (not evaluated)'
                    skipped = skipped + ['target_non_existing']
                results.append(True if ready_countries else (None if unknown_countries or others_possible else False))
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
                # Running or cooling down on this state, as the save records it per target.
                tstatus = targeted_status.get((key, str(sid)))
                if tstatus:
                    avail_reqs.insert(0, (None, False))
                per = combine_and([tt, seen] + [r for _, r in avail_reqs])
                if per is True and not possible_only:
                    ready_states.append(sid)
                elif per is False:
                    if tt is True and seen is True:
                        not_ready_states.append((sid, avail_reqs, tstatus))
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
                row['visible_not_ready'] = [_target_entry('state', intel.state_label(s), reqs, ts) for s, reqs, ts in not_ready_states[:cap_nr]]
            if unknown_states and not possible_only and (cat.get('asked') or len(unknown_states) <= 10):
                row['unknown_targets'] = [intel.state_label(s) for s in unknown_states[:6]]
                if len(unknown_states) > 6:
                    row['unknown_targets_total'] = len(unknown_states)
            results.append(True if ready_states else (None if unknown_states else False))
        ready = combine_and(results)
        # A generic decision that fails is noise, unless it is the one running now: counted, not listed.
        if ready is False and not own and not running:
            cat['not_ready_omitted'] = cat.get('not_ready_omitted', 0) + 1
            continue
        row['ready'] = WORD[ready]
        _listed(row, 'failed', failed, MAX_FAILED)
        _listed(row, 'unknown', unknown, MAX_UNKNOWN)
        _numbers(row, b.block('available'), ctx)
        if shown is None:
            _numbers(row, b.block('visible'), ctx)
        if skipped:
            row['not_evaluated'] = skipped
        days = b.get('days_remove')
        if isinstance(days, (int, float)):
            row['days_remove'] = days
        # What one use of a custom cost takes is not read, so no count is given beside it.
        if ready is True and not country_target and custom_cost is None:
            n = intel.repeatable_now(b, ctx, cost, targets_ready=ready_targets_count if targeted else None)
            if n is not None:
                row['max_now'] = n
        cat['decisions'].append(row)
    out = []
    unknown_cats, unknown_cat_decisions = [], 0
    for cat in cats.values():
        listed = cat.pop('listed')
        for temporary in ('asked', 'reqs'):
            cat.pop(temporary)
        later = cat.get('not_visible_yet')
        if later and len(later) > MAX_LATER:
            cat['not_visible_yet'], cat['not_visible_yet_total'] = later[:MAX_LATER], len(later)
        if not cat['decisions'] and not later:
            if not listed:
                # A generic category of unknown visibility: named and counted once, not given a line of its own.
                if cat.get('visibility_unknown_omitted'):
                    unknown_cats.append(cat['key'])
                    unknown_cat_decisions += cat['visibility_unknown_omitted']
                continue
            if not cat.get('not_ready_omitted') and not cat.get('visibility_unknown_omitted'):
                continue
        cat['visible'] = WORD[cat['visible']]
        cat['decisions'].sort(key=lambda d: (ORDER[d['ready']], d['key']))
        cat['ready'] = sum(1 for d in cat['decisions'] if d['ready'] == 'yes')
        out.append(cat)
    out.sort(key=lambda c: (-c['ready'], not c['key'].startswith(prefixes), c['key']))
    extra = {}
    not_ready = sum(c.get('not_ready_omitted', 0) for c in out)
    visibility_unknown = sum(c.get('visibility_unknown_omitted', 0) for c in out) + unknown_cat_decisions
    if not_ready:
        extra['not_ready_omitted'] = not_ready
    if visibility_unknown:
        extra['visibility_unknown_omitted'] = visibility_unknown
    _listed(extra, 'visibility_unknown_categories', unknown_cats, MAX_UNKNOWN_CATEGORIES)
    if extra:
        extra['omitted_note'] = OMITTED_NOTE
    if category_filter:
        # Lets the caller tell "no category has this name" from "it matched and shows nothing now".
        extra['categories_matched'] = matched
    return dict(categories=out, extra=extra)


def _stable_branch_gate(block):
    # Branch visibility is cached when the game loads or refreshes the tree. The
    # present value of a flag, for example, cannot reconstruct it at that time.
    for requirement in block.entries():
        key = (requirement.key or '').lower()
        if key in ('always', 'has_dlc') and isinstance(requirement.value, str):
            continue
        if key in ('and', 'or', 'not') and isinstance(requirement.value, Block) and _stable_branch_gate(requirement.value):
            continue
        return False
    return True


def _trees_of(rec):
    """The focus trees a focus belongs to: its own, or for a shared or joint focus the trees that pull it in."""
    if rec is None:
        return set()
    return {rec['tree']} if rec.get('tree') not in PSEUDO_TREES else set(rec.get('trees') or ())


def focuses(intel, tag, c, limit=15):
    gd = intel.game
    ctx = _context(intel, tag, c)
    index = gd.index()['focus']
    tree = c.get('focus_tree') or value(c.block('focus'), 'tree')
    done = ctx['focuses']
    current = value(c.block('focus'), 'current')
    inferred = None
    if tree is None:
        # The save names no tree: it is taken from the focus in progress, or from the completed focuses,
        # only when they point to exactly one tree. Anything less stays unknown.
        now = _trees_of(index.get(current)) if isinstance(current, str) else set()
        if len(now) == 1:
            tree, inferred = next(iter(now)), 'current focus'
        else:
            seen = [t for t in (_trees_of(index.get(f)) for f in done if isinstance(f, str)) if t]
            common = set.intersection(*seen, *([now] if now else [])) if seen else set()
            if len(common) == 1:
                tree, inferred = next(iter(common)), 'completed focuses'
    members = {key for key, rec in index.items()
               if tree is not None and (rec.get('tree') == tree or tree in rec.get('trees', ()))}
    if not members:
        # Not identified is not "nothing available": say so instead of counting zero.
        note = (f'Focus tree {tree} is not in the installed game files, so the available focuses are unknown, not zero. Check that HOI4_GAME_DIR and the mods match the save.'
                if tree is not None else
                'The save does not name the country\'s focus tree (no focus_tree, no focus/tree) and its saved focuses do not point to exactly one tree, so the available focuses are unknown, not zero. Read them in the in-game focus tree.')
        return dict(tree=tree, tree_name=gd.name(tree) if tree else None, current=current, available=None, available_total=None, tree_known=False, note=note)
    visibility = {}

    def branch_visible(key):
        if key in visibility:
            return visibility[key]
        if key not in members:
            return None
        # A cycle or an unrecognised gate has no proven visibility.
        visibility[key] = None
        block = index[key]['block']
        gates = block.values('allow_branch')
        if gates:
            # An explicit gate replaces inherited gates.
            result = combine_and(evaluate(gate, ctx) if isinstance(gate, Block) and _stable_branch_gate(gate) else None for gate in gates)
        else:
            groups = [p.values('focus') for p in block.blocks('prerequisite')]
            result = combine_and(combine_or(branch_visible(parent) if isinstance(parent, str) else None for parent in group) for group in groups)
        visibility[key] = result
        return result

    def locked_out(key):
        """A completed focus excludes this one, so it can never be taken."""
        rec = index.get(key)
        return (rec is not None and key not in done
                and any(f in done for m in rec['block'].blocks('mutually_exclusive') for f in m.values('focus')))

    def successor(key, n):
        """The label of a focus this one leads to, or None when a completed focus has closed the way to it."""
        if locked_out(n['key']):
            return None
        groups = [[f for f in g.values('focus') if isinstance(f, str)] for g in index[n['key']]['block'].blocks('prerequisite')]
        if any(g and all(locked_out(f) for f in g) for g in groups):
            return None
        # The other prerequisite groups that are still open: this focus alone does not unlock it.
        needs = [' or '.join(gd.name(f) or f for f in g if not locked_out(f))
                 for g in groups if g and key not in g and not any(f in done for f in g)]
        inside = [', '.join(n['gives'])] if n.get('gives') else []
        if needs:
            inside.append('also needs ' + ' and '.join(needs))
        return n['name'] + (f" ({'; '.join(inside)})" if inside else '')

    capitulated = ctx.get('capitulated') is True
    point_days = gd.focus_point_days()
    progress = value(c.block('focus'), 'progress')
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
        visible = True if key == current else branch_visible(key)
        if visible is False:
            continue
        reqs = _requirements(b.block('available'), ctx, keep_from=True)
        failed = [_rule_text(e) for e, r in reqs if r is False]
        # Game rule: a capitulated country can start only focuses that set available_if_capitulated = yes.
        blocked = capitulated and key != current and b.get('available_if_capitulated') != 'yes'
        if blocked:
            failed.insert(0, 'country has capitulated (the focus does not set available_if_capitulated = yes)')
        ready = combine_and([visible, not blocked, *(r for _, r in reqs)])
        row = dict(key=key, name=gd.name(key) or key, ready=WORD[ready])
        cost = b.get('cost')
        if isinstance(cost, (int, float)):
            # Days per focus point come from the installed defines, as in the lookup and the focus section.
            row['days'] = round(cost * point_days)
        if key == current:
            row['in_progress'] = True
            if 'days' in row and isinstance(progress, (int, float)) and not isinstance(progress, bool):
                row['days_left'] = max(0, round(row['days'] - progress))
        _listed(row, 'failed', failed, MAX_FAILED)
        unknown = [_rule_text(e) for e, r in reqs if r is None]
        if visible is None:
            row['visible'] = 'unknown'
            unknown.insert(0, 'allow_branch: visibility at the last focus-tree refresh is unknown')
        _listed(row, 'unknown', unknown, MAX_UNKNOWN)
        _numbers(row, b.block('available'), ctx)
        if b.block('bypass') is not None and b.block('bypass').entries():
            # An empty bypass = { } is never met in the game.
            # bypass = { … } met means the game skips the focus (completed at once, without its reward).
            row['bypass_now'] = WORD[evaluate(b.block('bypass'), ctx)]
        _listed(row, 'excludes', [gd.name(f) or f for f in excl], MAX_EXCLUDES)
        # What it opens, with high-value rewards in brackets (e.g. "Focus Name (research slot)").
        nxt = [successor(key, n) for n in gd.focus_leads_to(key)
               if n['key'] in members and n['key'] not in done and branch_visible(n['key']) is True]
        _listed(row, 'leads_to', [label for label in nxt if label], MAX_NEXT)
        desc = gd.name(key + '_desc')
        if desc:
            put(row, 'description', desc, MAX_DESCRIPTION)
        out.append(row)
    out.sort(key=lambda f: (not f.get('in_progress'), ORDER[f['ready']], f['key']))
    result = dict(tree=tree, tree_name=gd.name(tree) if tree else None, current=current, available=out[:limit], available_total=len(out))
    if len(out) > limit:
        result.update(available_returned=limit, available_truncated=True)
    if any('bypass_now' in r for r in out[:limit]):
        result['bypass_note'] = 'bypass_now yes: the game skips this focus when it comes up (completed at once, without its reward); unknown: check in game.'
    if inferred:
        result['tree_inferred_from'] = inferred
    if not out:
        # Zero here is about the national focus tree only.
        result['note'] = ('No national focus of this tree can be started now. Continuous focuses, which the player picks on the same '
                          'screen, are not evaluated here; their rules: hoi4_lookup_game_data with query="*", category="continuous_focus".')
    return result
