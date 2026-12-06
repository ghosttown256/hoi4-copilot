# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Every source of a country modifier the save can tell is held, in one place, so the estimates (stability, war
support, political power, consumer goods) read the same ingredients and say which ones they could not read.

`held_sources` returns the modifier blocks a country holds now; `unread_notes` names the held sources it could not
value (a key the game files do not define, a script constant its file does not define, a building that cannot be
placed without the map), so an estimate lists them in not_counted instead of counting them as zero.

`CARRIERS` maps each place in the game files where such a modifier can be set (an index kind, or gd:<folder>) to
how it is read. The carrier check is a maintainer tool and is not run by the server: after a game patch run

    python -m hoi4_copilot.ingredients "<game folder>"

It lists every carrier of an audited modifier that `CARRIERS` does not name and exits with status 1 when there is
one. Its limits: it sees only the folders GameData indexes plus common/bop (not common/modifiers), and it marks a
carrier as read by its kind, also where the key sits deeper in a definition than `held_sources` looks.
"""
from __future__ import annotations

import re

from .clausewitz import Block, child, identifier, value

# How each carrier found by GameData.modifier_carriers is read. 'read' = summed from the save; 'detect' = the save
# shows the country holds it but its value depends on things the save does not hold (named in not_counted).
# A carrier that is not listed here is reported as UNHANDLED by audit().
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


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def named_children(block):
    return block.children() if block is not None else []


def blocks(block, name):
    return block.blocks(name) if block is not None else []


def bare(block):
    return block.bare() if block is not None else []


NOT_DEFINED = 'not defined in the game files'
# Notes about unread sources shown per estimate; the rest is counted in one closing line.
MAX_UNREAD_NOTES = 12


def constant(block, name):
    """The number a script constant (`@name = 0.1`, set earlier in the same file) has where `block` uses it, or
    None when the file does not define it before that point."""
    found = None
    text = block.text
    definition = re.compile(r'(?<![\w@])' + re.escape(name) + r'\s*=\s*(-?[0-9]+(?:\.[0-9]+)?)(?![\w.])')
    for m in definition.finditer(text, 0, block.start):
        # The last definition before the use counts; one behind a # is a comment.
        if '#' not in text[text.rfind('\n', 0, m.start()) + 1:m.start()]:
            found = m.group(1)
    if found is None:
        return None
    return float(found) if '.' in found else int(found)


def read_values(block, skip=()):
    """({modifier: number}, {modifier: constant name}) of a modifier block: its plain numbers and the script
    constants its file defines, and apart from those the constants that file does not define."""
    vals, missing = {}, {}
    for k, v in block.scalars().items():
        if k in skip:
            continue
        n = number(v)
        if n is None and isinstance(v, str) and v.startswith('@'):
            n = constant(block, v)
            if n is None:
                missing[k] = v
        if n is not None:
            vals[k] = n
    return vals, missing


def held_sources(intel, tag, c):
    """(sources, detected): sources = [dict(source, key, name, values: {modifier: number}, unsettled: [modifier])];
    detected = [dict(source, key, name)] for held carriers whose values cannot be read (faction manifests).
    Held sources that could not be valued at all are kept apart: see unread_notes."""
    cache = intel.__dict__.setdefault('_held_sources', {})
    if tag in cache:
        return cache[tag]
    gd = intel.game
    out, detected, unread = [], [], []
    intel.__dict__.setdefault('_held_unread', {})[tag] = unread
    if gd is None:
        cache[tag] = (out, detected)
        return cache[tag]
    idx = gd.index()

    def miss(source, key, name, reason, modifier=None):
        # A held source the estimate cannot value. modifier None = none of its modifiers could be read.
        unread.append(dict(source=source, key=key, name=name or gd.name(key) or str(key), reason=reason, modifier=modifier))

    def add(source, key, name, block, skip=()):
        if block is None:
            return
        vals, missing = read_values(block, skip)
        label = name or gd.name(key) or key
        if vals:
            out.append(dict(source=source, key=key, name=label, values=vals, unsettled=[]))
        for mk, const in missing.items():
            miss(source, key, label, f'{mk} is set through the script constant {const}, which its file does not define', mk)

    p = intel.politics(c)
    char_name = getattr(intel, 'character_display_name', None)
    hired = intel.hired_advisor_rows(tag, c)
    # Ideas, laws and spirits. A hired advisor's idea token can stand among the ideas: its traits are read below.
    advisor_ideas = {x for r in hired for x in (r.get('idea_token'), r.get('token'))}
    for i in p.get('ideas_and_spirits') or ():
        rec = idx['idea'].get(i)
        if rec is not None:
            add('idea', i, gd.idea_name(i), rec['block'].block('modifier'))
        elif isinstance(i, str) and i not in advisor_ideas and i not in idx['character']:
            miss('idea', i, None, NOT_DEFINED)
    # Advisor traits and the ruling leader's traits.
    traits = gd.leader_traits()

    def add_trait(source, t, who_label):
        label = f'{who_label}: {gd.name(t) or t}'
        if t in traits:
            add(source, t, label, traits[t])
        else:
            miss(source, t, label, NOT_DEFINED)

    for r in hired:
        who_label = char_name(r['token'], cid=r.get('cid'), idea_token=r.get('idea_token'), saved_name=r.get('saved_name')) if callable(char_name) else (gd.name(r['token']) or r['token'])
        for t in r['traits']:
            add_trait('advisor trait', t, who_label)
    leader = ruling_leader(intel, c, p)
    if leader is not None:
        who, cid = leader['token'], leader['cid']
        who_label = (char_name(who, cid=cid) if callable(char_name) else (gd.name(who) if who else None)) or who or f'character {cid}'
        if leader['problem']:
            miss('country leader trait', cid, f'{who_label}: traits', leader['problem'])
        for t in leader['traits']:
            add_trait('country leader trait', t, who_label)
    # Running decisions (standard, timed, and targeted decisions in their days_remove window).
    ds = c.block('decision_status')
    running = [b.get('decision') for b in blocks(ds, 'decision_to_remove')] + [b.get('decision') for b in blocks(ds, 'active_timed_decision') if b.get('state') == 'active']
    for d in dict.fromkeys(x for x in running if isinstance(x, str)):
        rec = idx['decision'].get(d)
        if rec is not None:
            add('decision running', d, None, rec['block'].block('modifier'))
        else:
            miss('decision running', d, None, NOT_DEFINED)
    # Targeted decisions running in their days_remove window are saved as active_targeted_decision with state="completed"
    # and days > 0 (multiple concurrent targets of the same decision each contribute their modifier and are not deduplicated).
    for b in blocks(ds, 'active_targeted_decision'):
        if b.get('state') != 'completed' or (number(b.get('days')) or 0) <= 0:
            continue
        d = b.get('decision')
        rec = idx['decision'].get(d) if isinstance(d, str) else None
        if rec is None:
            if isinstance(d, str):
                miss('decision running', d, None, NOT_DEFINED)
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
        on_provinces = intel.province_modifier_buildings(set(mods))
        if ctrl is not None:
            for prov, keys in on_provinces.items():
                if ctrl.get(prov) == tag:
                    found += keys
        else:
            # Any of them may stand in a province this country controls: named, not taken as absent.
            why = getattr(getattr(intel, 'map', None), 'reason', None)
            for key in sorted({k for keys in on_provinces.values() for k in keys}):
                miss('building', key, None, 'saved on a province, and who controls that province cannot be told without the game map'
                     + (f' ({why})' if why else ''))
        for key in found:
            controllers, vals = mods[key]
            if controllers is None or tag in controllers or orig in controllers:
                out.append(dict(source='building', key=key, name=gd.name(key) or key, values=dict(vals), unsettled=[]))
    # Dynamic modifiers: numbers, or variables the save holds.
    variables = c.block('variables')
    for b in enabled_dynamic_modifiers(c):
        dk = b.get('modifier')
        vals = gd.dynamic_modifier_values(dk)
        if vals is None:
            miss('dynamic modifier', dk, None, NOT_DEFINED)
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
            add('grand doctrine', g, None, gb, DOCTRINE_META)
            ms = [x.value for x in (gb.block('milestones').entries() if gb.block('milestones') is not None else []) if isinstance(x.value, Block)]
            for i, t in enumerate(f.get('tracks') or []):
                if t.get('milestone_reached') and i < len(ms):
                    add('doctrine milestone', g, f"{gd.name(g) or g}: {t.get('track')} milestone", ms[i], DOCTRINE_META)
        elif isinstance(g, str) and g:
            miss('grand doctrine', g, None, NOT_DEFINED)
        for t in f.get('tracks') or []:
            sk = t.get('key')
            sb = idx['subdoctrine'].get(sk, {}).get('block') if sk else None
            if sb is None:
                if isinstance(sk, str) and sk:
                    miss('subdoctrine', sk, None, NOT_DEFINED)
                continue
            add('subdoctrine', sk, None, sb, DOCTRINE_META)
            got = str(t.get('rewards') or '0/').split('/')[0]
            n = int(got) if got.isascii() and got.isdigit() else 0
            rewards = list(sb.block('rewards').children()) if sb.block('rewards') is not None else []
            for rk, rb in rewards[:n]:
                if isinstance(rb, Block):
                    add('doctrine reward', f'{sk}_{rk}', gd.name(f'{sk}_{rk}') or rk, rb, DOCTRINE_META)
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
            elif isinstance(r, str):
                miss('faction rule', r, None, NOT_DEFINED)
        gs = fb.block('goal_status')
        held = [gs.get('manifest')] if gs is not None and gs.get('manifest') else []
        held += [e.value.get('goal') for e in (gs.block('goals').entries() if gs is not None and gs.block('goals') is not None else []) if isinstance(e.value, Block)]
        for g in dict.fromkeys(x for x in held if isinstance(x, str)):
            if g in goals_def:
                detected.append(dict(source='faction manifest or goal', key=g, name=gd.name(g) or g, block=goals_def[g]))
            else:
                miss('faction manifest or goal', g, None, NOT_DEFINED)
    # A subject's autonomy level (common/autonomous_states: autonomy_state = { id = ... modifier = { } }).
    try:
        auto = intel.autonomy(tag)
    except Exception:
        auto = None
    level = auto.get('current') if auto else None
    if level:
        defined = False
        for path in sorted((gd.game_dir / 'common' / 'autonomous_states').glob('*.txt')):
            try:
                from .gamefiles import lenient_parse
                root = lenient_parse(gd._text(path) or '')
            except Exception:
                continue
            for st in root.blocks('autonomy_state'):
                if st.get('id') == level:
                    defined = True
                    add('autonomy level', level, gd.name(level) or level, st.block('modifier'))
        if not defined:
            miss('autonomy level', level, None, NOT_DEFINED)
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
        label = (gd.name(template) if isinstance(template, str) else None) or str(template)
        if definition is None:
            miss('balance of power', template, label, NOT_DEFINED)
            continue
        if v is None:
            miss('balance of power', template, label, 'the save holds no value for it')
            continue
        ranges = list(definition.blocks('range')) + [r for sb in definition.blocks('side') for r in sb.blocks('range')]
        for r in ranges:
            lo, hi = number(r.get('min')), number(r.get('max'))
            if lo is not None and hi is not None and lo <= v <= hi:
                add('balance of power', r.get('id') or template, gd.name(r.get('id') or '') or r.get('id') or template, r.block('modifier'))
                break
        else:
            miss('balance of power', template, label, f'the saved value {v} is in none of the ranges the game files define')
    cache[tag] = (out, detected)
    return cache[tag]


def enabled_dynamic_modifiers(blk):
    """The saved dynamic modifier entries of a country that are in force: every dynamic_modifier block, without the
    entries saved with enabled = no (the same rule as triggers.dynamic_modifiers, which answers has_dynamic_modifier)."""
    return [m for dm in blk.blocks('dynamic_modifier') for m in dm.blocks('modifier')
            if m.get('enabled') != 'no' and isinstance(m.get('modifier'), str)]


def ruling_leader(intel, c, p):
    """dict(cid, token, traits, problem) for the leader the save names first under the ruling party, read from that
    character's own record by its id (characters made from one template share their token). None when the save names
    no leader there. problem says why the traits could not be read; traits is then empty."""
    ruling = p.get('ruling_party')
    party = child(child(c.block('politics'), 'parties'), ruling) if isinstance(ruling, str) else None
    cid = next((identifier(leader.block('character')) for _, leader in named_children(child(party, 'country_leader'))), None)
    if cid is None:
        return None
    record = next((b for _, group in named_children(intel.root.block('character_manager'))
                   for b in blocks(group, 'character') if identifier(b) == cid), None)
    if record is None:
        return dict(cid=cid, token=None, traits=[], problem=f'the save holds no character with id {cid}')
    token = record.get('token') or record.get('template')
    token = token if isinstance(token, str) else None
    # Both saved forms are read: country_leaders={ country_leader={ ... } } and a bare country_leader={ ... } block.
    roles = blocks(record.block('country_leaders'), 'country_leader') or blocks(record, 'country_leader')
    problem = None
    if len(roles) > 1:
        # One role per ideology: only the role of the ruling party applies. A role names the party itself or one
        # of its ideology types (common/ideologies).
        gd = intel.game
        rec = gd.index()['game_definition'].get(ruling) if gd is not None else None
        types = child(rec['block'], 'types') if rec is not None and rec.get('folder') == 'ideologies' else None
        accepted = {ruling} | {k for k, _ in named_children(types)}
        matching = [r for r in roles if r.get('ideology') in accepted]
        if len(matching) != 1:
            problem = f'the save holds {len(roles)} country leader roles for this character and does not settle which one belongs to the ruling party'
        roles = matching if len(matching) == 1 else []
    traits = [t for t in bare(roles[0].block('traits')) if isinstance(t, str)] if roles else []
    return dict(cid=cid, token=token, traits=traits, problem=problem)


def leader_traits(intel, c, p):
    """[(trait, leader token)] of the ruling country leader, from the saved character (traits it has now)."""
    leader = ruling_leader(intel, c, p)
    return [(t, leader['token']) for t in leader['traits']] if leader is not None else []


def unread_notes(intel, tag, c, modifiers=None):
    """Names of the held sources that could not be valued, as not_counted lines: "name (source: reason)". Sources
    of which one modifier could not be read are named only when that modifier is among `modifiers` (None = all)."""
    held_sources(intel, tag, c)
    rows = intel.__dict__.get('_held_unread', {}).get(tag) or []
    notes = list(dict.fromkeys(f"{r['name']} ({r['source']}: {r['reason']})" for r in rows
                               if r['modifier'] is None or modifiers is None or r['modifier'] in modifiers))
    if len(notes) > MAX_UNREAD_NOTES:
        notes = notes[:MAX_UNREAD_NOTES] + [f'{len(notes) - MAX_UNREAD_NOTES} more held sources could not be read (not listed)']
    return notes


def lines_for(intel, tag, c, modifier, scale=100):
    """[dict(source, key, name, pct)] for one modifier from every held source, and the names of held sources whose
    value for it could not be read. With scale=100 pct is a percentage for display (two decimals); with scale=1 it
    is the factor itself, which callers sum and multiply with, so it is not shortened to two decimals."""
    sources, detected = held_sources(intel, tag, c)
    lines, unsettled = [], []
    for s in sources:
        v = s['values'].get(modifier)
        if v:
            # Use underscore source labels (e.g. advisor_trait) for stability and war support lines.
            lines.append(dict(source=s['source'].replace(' ', '_'), key=s['key'], name=s['name'], pct=round(v * scale, 6 if scale == 1 else 2)))
        if modifier in s['unsettled']:
            unsettled.append(f"{s['name']} ({s['source']}: value not in the save)")
    for d in detected:
        if has_key(d['block'], modifier):
            unsettled.append(f"{d['name']} ({d['source']}: scales with progress the save does not hold)")
    return lines, unsettled + unread_notes(intel, tag, c, (modifier,))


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


def unhandled(gd, keys=AUDITED):
    """[(modifier, carrier label, count, examples)] for every carrier the game files use that CARRIERS does not
    name: places where a country modifier is set that held_sources does not read."""
    return [(k, label, row['count'], row['examples']) for k, rows in audit(gd, keys).items()
            for label, row in sorted(rows.items()) if row['how'] == 'UNHANDLED']


def main(argv=None):
    """The maintainer's carrier check: prints the unhandled carriers of a game folder; status 1 when there is one,
    2 when no game folder was given. Reads only."""
    import sys
    from pathlib import Path
    from .gamefiles import game_data
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 1 or not Path(args[0]).is_dir():
        print('usage: python -m hoi4_copilot.ingredients "<game folder>"', file=sys.stderr)
        return 2
    rows = unhandled(game_data(Path(args[0])))
    for k, label, count, examples in rows:
        print(f"UNHANDLED {k}: {label} ({count} definition(s), for example {', '.join(map(str, examples))})")
    if not rows:
        print('Every carrier of the audited modifiers is listed in CARRIERS.')
    return 1 if rows else 0


if __name__ == '__main__':
    raise SystemExit(main())
