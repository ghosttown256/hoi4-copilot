"""Every source of a country modifier the save can tell is held, in one place, so the estimates (stability, war
support, political power, consumer goods) read the same ingredients and say which ones they could not read.

`held_sources` returns the modifier blocks a country holds now. `CARRIERS` maps each place in the game files where
such a modifier can be set (an index kind, or gd:<folder>) to how it is read: a carrier that the audit finds in the
installed game but that is not in `CARRIERS` makes the carrier audit fail, so a patch that adds a new kind
of source cannot be silently left out.
"""
from __future__ import annotations

from .clausewitz import Block, child, identifier, value

# How each carrier found by GameData.modifier_carriers is read. 'read' = summed from the save; 'detect' = the save
# shows the country holds it but its value depends on things the save does not hold (named in not_counted);
# 'outside' = sets the modifier somewhere that is not a held country source (an effect, a scope, an AI weight).
CARRIERS = {
    'idea': ('read', 'ideas, laws and national spirits the country holds'),
    'decision': ('read', 'decisions running now (their modifier block)'),
    'building': ('read', 'buildings with country_modifiers in states and provinces the country controls'),
    'gd:dynamic_modifiers': ('read', 'dynamic modifiers on the country, with numbers or variables the save holds'),
    'gd:country_leader': ('read', 'traits of the ruling country leader and of hired advisors'),
    'subdoctrine': ('read', 'active subdoctrines and their unlocked rewards'),
    'grand_doctrine': ('read', 'active grand doctrines and their reached milestones'),
    'gd:factions/rules': ('read', 'rules of the country\'s faction'),
    'gd:bop': ('read', 'the range the country\'s balance of power is in'),
    'gd:factions/goals': ('detect', 'faction manifests and goals: their modifiers scale with progress the save does not hold'),
    'gd:autonomous_states': ('read', 'the autonomy level of a subject (its modifier block)'),
}

UNREADABLE_NOTE = 'country leader traits added or removed by events after game start are read from the save; modifiers set only by an event effect (add_stability) change the saved base, not a modifier'


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def named_children(block):
    return block.children() if block is not None else []


def blocks(block, name):
    return block.blocks(name) if block is not None else []


def bare(block):
    return block.bare() if block is not None else []


def held_sources(intel, tag, c):
    """(sources, detected): sources = [dict(source, key, name, values: {modifier: number}, unsettled: [modifier])];
    detected = [dict(source, key, name)] for held carriers whose values cannot be read (faction manifests)."""
    cache = intel.__dict__.setdefault('_held_sources', {})
    if tag in cache:
        return cache[tag]
    gd = intel.game
    out, detected = [], []
    if gd is None:
        cache[tag] = (out, detected)
        return cache[tag]
    idx = gd.index()

    def add(source, key, name, block):
        if block is None:
            return
        vals = {k: v for k, v in block.scalars().items() if number(v) is not None}
        if vals:
            out.append(dict(source=source, key=key, name=name or gd.name(key) or key, values=vals, unsettled=[]))

    p = intel.politics(c)
    # Ideas, laws and spirits.
    for i in p.get('ideas_and_spirits') or ():
        rec = idx['idea'].get(i)
        if rec is not None:
            add('idea', i, gd.idea_name(i), rec['block'].block('modifier'))
    # Advisor traits and the ruling leader's traits.
    traits = gd.leader_traits()
    char_name = getattr(intel, 'character_display_name', None)
    for r in intel.hired_advisor_rows(tag, c):
        who_label = char_name(r['token'], cid=r.get('cid'), idea_token=r.get('idea_token'), saved_name=r.get('saved_name')) if callable(char_name) else (gd.name(r['token']) or r['token'])
        for t in r['traits']:
            add('advisor trait', t, f"{who_label}: {gd.name(t) or t}", traits.get(t))
    for t, who in leader_traits(intel, c, p):
        who_label = char_name(who) if callable(char_name) else (gd.name(who) or who)
        add('country leader trait', t, f'{who_label}: {gd.name(t) or t}', traits.get(t))
    # Running decisions (standard, timed, and targeted decisions in their days_remove window).
    ds = c.block('decision_status')
    running = [b.get('decision') for b in blocks(ds, 'decision_to_remove')] + [b.get('decision') for b in blocks(ds, 'active_timed_decision') if b.get('state') == 'active']
    for d in dict.fromkeys(x for x in running if isinstance(x, str)):
        rec = idx['decision'].get(d)
        if rec is not None:
            add('decision running', d, None, rec['block'].block('modifier'))
    # Targeted decisions running in their days_remove window are saved as active_targeted_decision with state="completed"
    # and days > 0 (multiple concurrent targets of the same decision each contribute their modifier and are not deduplicated).
    for b in blocks(ds, 'active_targeted_decision'):
        if b.get('state') != 'completed' or (number(b.get('days')) or 0) <= 0:
            continue
        d = b.get('decision')
        rec = idx['decision'].get(d) if isinstance(d, str) else None
        if rec is None:
            continue
        target = b.get('target')
        if isinstance(target, int) and not isinstance(target, bool):
            tlabel = intel.state_label(target)
        elif isinstance(target, str) and target:
            tlabel = intel.country_name(target)
        else:
            tlabel = None
        base_name = gd.name(d) or d
        if tlabel is not None and tlabel != '':
            ts = str(tlabel)
            if '[FROM.GetNameDef]' in base_name or '[FROM.GetName]' in base_name:
                label = base_name.replace('[FROM.GetNameDef]', ts).replace('[FROM.GetName]', ts)
            else:
                label = f"{base_name} ({ts})"
        else:
            label = None
        add('decision running', d, label, rec['block'].block('modifier'))
    # Buildings with country_modifiers (landmarks) in controlled states and provinces.
    mods = gd.building_country_modifiers()
    if mods:
        orig = c.get('original_tag') or tag
        found = []
        for k, st in named_children(intel.root.block('states')):
            if (st.get('controller') or st.get('owner')) != tag:
                continue
            for e in (st.block('buildings').entries() if st.block('buildings') is not None else []):
                if e.key in mods and isinstance(e.value, Block) and (number(e.value.get('level')) or 0) > 0:
                    found.append(e.key)
        try:
            ctrl = intel.province_controllers()
        except Exception:  # no map: province buildings cannot be placed
            ctrl = None
        if ctrl is not None:
            for prov, keys in intel.province_modifier_buildings(set(mods)).items():
                if ctrl.get(prov) == tag:
                    found += keys
        for key in found:
            controllers, vals = mods[key]
            if controllers is None or tag in controllers or orig in controllers:
                out.append(dict(source='building', key=key, name=gd.name(key) or key, values=dict(vals), unsettled=[]))
    # Dynamic modifiers: numbers, or variables the save holds.
    variables = c.block('variables')
    for b in blocks(c.block('dynamic_modifier'), 'modifier'):
        dk = b.get('modifier')
        vals = gd.dynamic_modifier_values(dk) if isinstance(dk, str) else None
        if not vals:
            continue
        got, unsettled = {}, []
        # The save keeps the current value of every variable-driven modifier as value = { ... }, in the order the
        # definition lists them (matching the engine's positional order for variable-driven modifier definitions).
        saved = [x for x in bare(b.block('value')) if number(x) is not None]
        var_keys = [mk for mk, v in vals.items() if number(v) is None and isinstance(v, str)]
        by_order = dict(zip(var_keys, saved)) if len(saved) == len(var_keys) else {}
        for mk, v in vals.items():
            n = number(v)
            if n is None and isinstance(v, str):
                n = by_order.get(mk)
                if n is None:
                    n = number(value(variables, v)) if variables is not None else None
                if n is None:
                    unsettled.append(mk)
                    continue
            if n is not None:
                got[mk] = n
        out.append(dict(source='dynamic modifier', key=dk, name=gd.name(dk) or dk, values=got, unsettled=unsettled))
    # Doctrines: grand doctrine and its reached milestones, subdoctrines and their unlocked rewards.
    try:
        doc = intel.doctrines(c, spirits=False)
    except Exception:
        doc = {}
    from .gamefiles import DOCTRINE_META
    for f in doc.get('folders') or []:
        g = f.get('key')
        gb = idx['grand_doctrine'].get(g, {}).get('block')
        if gb is not None:
            vals = {k: v for k, v in gb.scalars().items() if k not in DOCTRINE_META and number(v) is not None}
            if vals:
                out.append(dict(source='grand doctrine', key=g, name=gd.name(g) or g, values=vals, unsettled=[]))
            ms = [x.value for x in (gb.block('milestones').entries() if gb.block('milestones') is not None else []) if isinstance(x.value, Block)]
            for i, t in enumerate(f.get('tracks') or []):
                if t.get('milestone_reached') and i < len(ms):
                    add('doctrine milestone', g, f"{gd.name(g) or g}: {t.get('track')} milestone", ms[i])
        for t in f.get('tracks') or []:
            sk = t.get('key')
            sb = idx['subdoctrine'].get(sk, {}).get('block') if sk else None
            if sb is None:
                continue
            vals = {k: v for k, v in sb.scalars().items() if k not in DOCTRINE_META and number(v) is not None}
            if vals:
                out.append(dict(source='subdoctrine', key=sk, name=gd.name(sk) or sk, values=vals, unsettled=[]))
            got = str(t.get('rewards') or '0/').split('/')[0]
            n = int(got) if got.isdigit() else 0
            rewards = list(sb.block('rewards').children()) if sb.block('rewards') is not None else []
            for rk, rb in rewards[:n]:
                if isinstance(rb, Block):
                    add('doctrine reward', f'{sk}_{rk}', gd.name(f'{sk}_{rk}') or rk, rb)
    # The country's faction: its rules, and its manifest/goals (detected only).
    rules_def = gd.direct_definitions('factions/rules')
    goals_def = gd.direct_definitions('factions/goals')
    for fb in intel.root.blocks('faction') + blocks(intel.root.block('factions'), 'faction'):
        if tag not in [str(x) for x in bare(fb.block('members'))]:
            continue
        rs = fb.block('rule_status')
        for r in (bare(rs.block('rules')) if rs is not None else []):
            rb = rules_def.get(r)
            if rb is not None:
                add('faction rule', r, None, rb.block('modifier'))
        gs = fb.block('goal_status')
        held = [gs.get('manifest')] if gs is not None and gs.get('manifest') else []
        held += [e.value.get('goal') for e in (gs.block('goals').entries() if gs is not None and gs.block('goals') is not None else []) if isinstance(e.value, Block)]
        for g in dict.fromkeys(x for x in held if isinstance(x, str)):
            if g in goals_def:
                detected.append(dict(source='faction manifest or goal', key=g, name=gd.name(g) or g, block=goals_def[g]))
    # A subject's autonomy level (common/autonomous_states: autonomy_state = { id = ... modifier = { } }).
    try:
        auto = intel.autonomy(tag)
    except Exception:
        auto = None
    level = auto.get('current') if auto else None
    if level:
        for path in sorted((gd.game_dir / 'common' / 'autonomous_states').glob('*.txt')):
            try:
                from .gamefiles import lenient_parse
                root = lenient_parse(gd._text(path) or '')
            except Exception:
                continue
            for st in root.blocks('autonomy_state'):
                if st.get('id') == level:
                    add('autonomy level', level, gd.name(level) or level, st.block('modifier'))
    # Balance of power: the range the value is in.
    bops = gd.direct_definitions('bop')
    pbs = child(intel.root.block('power_balance'), 'power_balances')
    for e in (pbs.entries() if pbs is not None else []):
        pb = e.value
        if e.key is not None or not isinstance(pb, Block):
            continue
        countries = [str(x) for x in bare(pb.block('countries'))]
        template = pb.get('template')
        if tag not in countries and not (not countries and isinstance(template, str) and template.startswith(tag + '_')):
            continue
        definition = bops.get(template)
        v = number(pb.get('value'))
        if definition is None or v is None:
            continue
        ranges = list(definition.blocks('range')) + [r for sb in definition.blocks('side') for r in sb.blocks('range')]
        for r in ranges:
            lo, hi = number(r.get('min')), number(r.get('max'))
            if lo is not None and hi is not None and lo <= v <= hi:
                add('balance of power', r.get('id') or template, gd.name(r.get('id') or '') or r.get('id') or template, r.block('modifier'))
                break
    cache[tag] = (out, detected)
    return cache[tag]


def leader_traits(intel, c, p):
    """[(trait, leader token)] of the ruling country leader, from the saved character (traits it has now)."""
    try:
        leaders = intel.country_leaders(c, p.get('ruling_party'))
    except Exception:
        leaders = None
    token = leaders.get('ruling') if leaders else None
    if token is None:
        return []
    cid = next((k for k, v in intel.character_tokens().items() if v == token), None)
    for _, group in named_children(intel.root.block('character_manager')):
        for b in blocks(group, 'character'):
            if identifier(b) != cid:
                continue
            cl = child(b.block('country_leaders'), 'country_leader')
            return [(t, token) for t in bare(cl.block('traits') if cl is not None else None) if isinstance(t, str)]
    return []


def lines_for(intel, tag, c, modifier, scale=100):
    """[dict(source, key, name, pct)] for one modifier from every held source, and the names of held sources whose
    value for it could not be read."""
    sources, detected = held_sources(intel, tag, c)
    lines, unsettled = [], []
    for s in sources:
        v = s['values'].get(modifier)
        if v:
            # Use underscore source labels (e.g. advisor_trait) for stability and war support lines.
            lines.append(dict(source=s['source'].replace(' ', '_'), key=s['key'], name=s['name'], pct=round(v * scale, 2)))
        if modifier in s['unsettled']:
            unsettled.append(f"{s['name']} ({s['source']}: value not in the save)")
    for d in detected:
        if has_key(d['block'], modifier):
            unsettled.append(f"{d['name']} ({d['source']}: scales with progress the save does not hold)")
    return lines, unsettled


def has_key(block, key, depth=0):
    if depth > 12 or block is None:
        return False
    for e in block.entries():
        if e.key == key and not isinstance(e.value, Block):
            return True
        if isinstance(e.value, Block) and has_key(e.value, key, depth + 1):
            return True
    return False


AUDITED = ('stability_factor', 'war_support_factor', 'party_popularity_stability_factor', 'political_power_gain', 'political_power_factor',
           'political_power_cost', 'consumer_goods_factor', 'consumer_goods_expected_value', 'cic_to_overlord_factor',
           'political_advisor_cost_factor', 'army_advisor_cost_factor', 'navy_advisor_cost_factor', 'air_advisor_cost_factor')


def audit(gd, keys=AUDITED):
    """{modifier: {carrier label: dict(count, how, examples)}}; how = read / detect / UNHANDLED."""
    out = {}
    for k in keys:
        rows = {}
        for label, defs in gd.modifier_carriers(k).items():
            how = CARRIERS.get(label, ('UNHANDLED', ''))[0]
            rows[label] = dict(count=len(defs), how=how, examples=defs[:3])
        out[k] = rows
    return out
