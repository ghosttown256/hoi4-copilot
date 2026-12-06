# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""The peace conference: the saved conference (root `peace_conference/active_peace`) and the cost of
taking or puppeting a state, worked out the way the game does it.

Cost of a state = state value x every active cost modifier (common/peace_conference/cost_modifiers),
rounded once to a whole number. State value = NCountry.STATE_VALUE_BASE + building values + 4 per category
building slot + history resources + 0.1 per 10,000 population (GameData.state_value_rules). A modifier is
active when its `enable` trigger holds with ROOT = negotiator, FROM = taker, FROM.FROM = giver and
FROM.FROM.FROM = the state; faction modifiers apply only through a rule of the negotiator's faction.
A trigger this module cannot settle leaves its modifier unknown: it is listed, never guessed.
"""
from __future__ import annotations

import math

from .clausewitz import Block, child, value
from .errors import CopilotError
from .triggers import combine_or


def named_children(block):
    return block.children() if block is not None else []


def bare(block):
    return block.bare() if block is not None else []

# Saved bid status codes: 2 = standing uncontested demand (carried out when the conference ends unless contested later);
# 3 = contested in the latest round (re-bid or forfeit); 4 = contested in an earlier round and dropped (score refunded).
BID_STATUS = {2: 'standing (uncontested)', 3: 'contested: re-bid or forfeit', 4: 'contested earlier, dropped (score refunded)'}
REFS = ('ROOT', 'FROM', 'FROM.FROM', 'FROM.FROM.FROM', 'ROOT.FROM', 'ROOT.FROM.FROM', 'ROOT.FROM.FROM.FROM', 'PREV', 'THIS')
SCOPE_WORDS = ('ROOT', 'FROM', 'PREV', 'THIS')
# A fault of these kinds inside the conference reader is a save layout it does not know, not a failed tool call.
LAYOUT_FAULTS = (TypeError, ValueError, KeyError, AttributeError, IndexError)


def scope_word(v):
    """ROOT, FROM.FROM, prev ...: a scope reference in any letter case (the game reads them case-insensitively)."""
    return isinstance(v, str) and bool(v) and all(part in SCOPE_WORDS for part in v.upper().split('.'))


def status_word(code):
    if code is None:
        return 'status not saved'
    return BID_STATUS.get(code) or f'unknown status {code}'


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def round_cost(x):
    return int(math.floor(x + 0.5))


class Peace:
    def __init__(self, intel):
        self.intel = intel
        self.game = intel.game
        root = intel.root.block('peace_conference')
        saved = root.blocks('active_peace') if root is not None else []
        # A finished conference stays in the save. Should a running one be saved beside it, the running one is
        # the conference being asked about; among finished ones the last saved is taken and the count is reported.
        running = [b for b in saved if b.get('completed') != 'yes']
        self.block = running[0] if running else saved[-1] if saved else None
        self.saved_blocks = len(saved)
        self._countries = {}
        self._cores = {}
        self._claims = {}
        self._depth = set()
        self.unknown_triggers = {}  # trigger key -> times it could not be settled (diagnostics)

    # ------------------------------------------------------------------ saved conference

    @property
    def present(self):
        return self.block is not None

    @property
    def finished(self):
        # A finished conference stays in the save with completed=yes and the winners under `done`.
        return self.present and self.block.get('completed') == 'yes'

    @property
    def active(self):
        return self.present and not self.finished

    def _once(self, name, build):
        cache = self.__dict__.setdefault('_once_cache', {})
        if name not in cache:
            cache[name] = build() if self.active else {}
        return cache[name]

    def participants(self):
        """(winner tags, loser tags) as saved, also for a finished conference (whose winners may only be left
        under `done`)."""
        if not self.present:
            return [], []
        winners = [k for k, _ in named_children(self.block.block('winners'))]
        done = self.block.block('done')
        for e in (done.entries() if done is not None else []):
            tag = e.key if e.key is not None else e.value
            if isinstance(tag, str) and tag not in winners:
                winners.append(tag)
        return winners, [k for k, _ in named_children(self.block.block('losers'))]

    def winners(self):
        return self._once('winners', lambda: {k: b for k, b in named_children(self.block.block('winners'))})

    def losers(self):
        return self._once('losers', lambda: {k: b for k, b in named_children(self.block.block('losers'))})

    def puppeted(self):
        """{puppet: overlord} decided in this conference so far (saved `subject`)."""
        return self._once('puppeted', lambda: {k: b.get('overlord') for k, b in named_children(self.block.block('subject'))})

    def liberated(self):
        return self._once('liberated', lambda: {k: [x for x in bare(b.block('liberators')) if isinstance(x, str)] for k, b in named_children(self.block.block('liberated'))})

    def entries(self, block):
        # The lazy parser reads a block again on every entries() call; the modifiers are evaluated thousands of times.
        cache = self.__dict__.setdefault('_entries', {})
        key = id(block)
        if key not in cache:
            cache[key] = (block, list(block.entries()))
        return cache[key][1]

    def bids(self):
        """Every saved bid: country, turn (1 = first), action, taker, giver, state, cost, status."""
        if getattr(self, '_bids', None) is not None:
            return self._bids
        out = []
        for ck, cb in named_children(self.block.block('history')) if self.active else []:
            for turn, bid in enumerate(cb.blocks('bidding'), 1):
                acts = bid.block('actions')
                for kind, a in (acts.children() if acts is not None else []):
                    if isinstance(a, Block):
                        out.append(dict(country=ck, turn=turn, action=kind, taker=a.get('taker'), giver=a.get('giver'),
                                        negotiator=a.get('negotiator'), state=a.get('state'), cost=number(a.get('cost')),
                                        status=a.get('status'), puppet=a.get('puppet'), liberate=a.get('liberate')))
        self._bids = out
        return out

    def newest_bids(self):
        """{state id: {negotiator: its newest saved record on that state}}. A re-bid in a later turn replaces
        the record of the earlier one, so a state has one standing per winner."""
        if getattr(self, '_newest', None) is None:
            out = {}
            for b in self.bids():
                if isinstance(b['state'], int):
                    have = out.setdefault(b['state'], {}).get(b['negotiator'])
                    if have is None or b['turn'] >= have['turn']:
                        out[b['state']][b['negotiator']] = b
            self._newest = out
        return self._newest

    def standing(self, sid, player):
        """Where one state stands for `player`: (bucket, the player's newest record, rival records still open).
        bucket is exactly one of 'yours' (standing demand), 'contested' (the player's demand is in a contest, or
        a rival bid on it after the player's demand), 'others' (only other winners demand it) and 'free'."""
        records = self.newest_bids().get(sid, {})
        mine = records.get(player)
        rivals = [b for n, b in records.items() if n != player and b['status'] in (2, 3)]
        if mine is not None and mine['status'] == 3:
            return 'contested', mine, rivals
        if mine is not None and mine['status'] == 2:
            later = any(b['turn'] > mine['turn'] for b in rivals)
            return ('contested' if later else 'yours'), mine, rivals
        return ('others' if rivals else 'free'), mine, rivals

    def stateless_demands(self):
        """{giver: [open demand saved without a state key]} (status 2 or 3). Whether the game saves such demands
        (a puppet demand, perhaps) is not known; if it does, they are reported, not counted as states."""
        out = {}
        for b in self.bids():
            if not isinstance(b['state'], int) and b['status'] in (2, 3) and isinstance(b['giver'], str):
                out.setdefault(b['giver'], []).append(b)
        return out

    def turn(self):
        """The conference turn: the saved bidding rounds are the finished turns, so the open turn is one more
        (1/2/3 saved bidding rounds correspond to turn 2/3/4 in the game window)."""
        if not self.active:
            return None
        rounds = [len(cb.blocks('bidding')) for _, cb in named_children(self.block.block('history'))]
        return max(rounds + [0]) + 1

    # ------------------------------------------------------------------ state value

    def state_value(self, sid):
        """The value breakdown as shown (one decimal). `note` names every input that was missing and counted as 0."""
        v = self._value(sid)
        return v[0] if v is not None else None

    def _value(self, sid):
        """(breakdown as shown, exact total). The price is worked out from the exact total: rounding the shown
        total again would put it one off near a half."""
        cache = self.__dict__.setdefault('_values', {})
        if sid not in cache:
            cache[sid] = self._build_value(sid)
        return cache[sid]

    def _build_value(self, sid):
        rules = self.game.state_value_rules()
        b = self.state_block(sid)
        if b is None:
            return None
        buildings, undefined = 0, []
        for e in (b.block('buildings').entries() if b.block('buildings') is not None else []):
            if isinstance(e.value, Block):
                level = number(e.value.get('level'))
                if isinstance(e.key, str) and not e.key.isdigit() and e.key not in rules['building_value'] and level != 0:
                    undefined.append(e.key)
                buildings += (rules['building_value'].get(e.key) or 0) * (level or 0)
        slots = rules['category_slots'].get(b.get('state_category'))
        pool = b.block('manpower_pool')
        pop = number(pool.get('total')) if pool is not None else None
        res = rules['resources'].get(int(sid), {})
        built = buildings + rules['per_slot'] * (slots or 0)
        manpower = pop / 1e4 * rules['manpower_factor'] if pop is not None else None
        exact = rules['base'] + built + sum(res.values()) + (manpower or 0)
        out = dict(base=rules['base'], buildings=round(built, 1), resources=round(sum(res.values()), 1),
                   manpower=round(manpower, 1) if manpower is not None else None)
        missing = []
        if slots is None:
            missing.append('state category without local_building_slots: slots counted as 0')
        if pop is None:
            missing.append('no population saved (manpower_pool total): manpower counted as 0')
        if undefined:
            missing.append('buildings the game files do not define, counted as 0: ' + ', '.join(sorted(set(undefined))))
        if missing:
            out['note'] = '; '.join(missing)
        out['total'] = round(exact, 1)
        return out, exact

    # ------------------------------------------------------------------ trigger evaluation

    def state_block(self, sid):
        if getattr(self, '_states', None) is None:
            self._states = {str(k): b for k, b in named_children(self.intel.root.block('states'))}
        return self._states.get(str(sid))

    def existing(self):
        """Countries that exist now (they own a state)."""
        if getattr(self, '_existing', None) is None:
            self._existing = sorted({b.get('owner') for _, b in named_children(self.intel.root.block('states')) if b.get('owner')})
        return self._existing

    def country(self, tag):
        if tag not in self._countries:
            c = child(self.intel.root.block('countries'), tag)
            self._countries[tag] = c
        return self._countries[tag]

    def cores(self, tag):
        if tag not in self._cores:
            c = self.country(tag)
            self._cores[tag] = {self.intel.state_id(x) for x in bare(c.block('cores'))} if c is not None and c.block('cores') is not None else None
        return self._cores[tag]

    def claims(self, tag):
        if tag not in self._claims:
            c = self.country(tag)
            self._claims[tag] = {self.intel.state_id(x) for x in bare(c.block('claims'))} if c is not None and c.block('claims') is not None else None
        return self._claims[tag]

    def side(self, tag):
        if tag in self.winners():
            return 'winners'
        if tag in self.losers():
            return 'losers'
        return None

    def resolve(self, ref, scopes):
        """A scope reference (ROOT, FROM.FROM, PREV, a tag) -> ('country', tag) / ('state', id) / None."""
        if isinstance(ref, int):
            return ('state', ref)
        if not isinstance(ref, str):
            return None
        if scope_word(ref):
            return scopes.get(ref.upper())
        if ref.isupper() and len(ref) == 3 and self.country(ref) is not None:
            return ('country', ref)
        return None

    def fully_held(self, sid, tag):
        """Does `tag` hold every province of the state: True / False, or None when control per province cannot
        be read (no game map) and the state-level controller is all the save tells."""
        try:
            held = self.intel.state_control(sid)
        except CopilotError:
            return None
        if not held:
            return None
        return set(held) == {tag}

    def evaluate(self, block, scopes, here):
        if block is None:
            return True
        return self.all_of(self.entries(block), scopes, here)

    def all_of(self, entries, scopes, here):
        # AND that stops at the first False: a modifier for another country fails on its first tag check.
        unknown = False
        for e in entries:
            r = self.entry(e, scopes, here)
            if r is False:
                return False
            unknown |= r is None
        return None if unknown else True

    def any_of(self, entries, scopes, here):
        unknown = False
        for e in entries:
            r = self.entry(e, scopes, here)
            if r is True:
                return True
            unknown |= r is None
        return None if unknown else False

    def entry(self, e, scopes, here):
        r = self._entry(e, scopes, here)
        if r is None and e.key:
            self.unknown_triggers[e.key] = self.unknown_triggers.get(e.key, 0) + 1
        return r

    def _entry(self, e, scopes, here):
        k, v, op = e.key, e.value, e.operator
        if not k:
            return None
        kl = k.lower()
        if isinstance(v, Block):
            if kl == 'and':
                return self.evaluate(v, scopes, here)
            if kl == 'or':
                return self.any_of(self.entries(v), scopes, here)
            if kl == 'not':
                r = self.any_of(self.entries(v), scopes, here)
                return None if r is None else not r
            if scope_word(k) or (k.isupper() and len(k) == 3):
                target = self.resolve(k, scopes)
                if target is None:
                    return None
                return self.evaluate(v, dict(scopes, PREV=here, THIS=target), target)
            if kl == 'any_allied_country' and here is not None and here[0] == 'country':
                results = [self.evaluate(v, dict(scopes, PREV=here, THIS=('country', t)), ('country', t)) for t in self.intel.allies_of(here[1]) if t != here[1]]
                return combine_or(results)
            if k == 'has_war_with_wargoal_against' and here is not None and here[0] == 'country':
                t = self.resolve(v.get('target'), scopes)
                if t is None or t[0] != 'country':
                    return None
                kind = v.get('type')
                tag_, c = here[1], self.country(here[1])
                if c is None:
                    return None
                goals = self.intel.diplomacy(tag_, c).get('wargoals') or []
                return any(g.get('actor') == tag_ and g.get('target') == t[1] and (kind is None or g.get('type') == kind) for g in goals)
            if kl in ('any_country', 'all_country'):
                unknown = False
                for tag in self.existing():
                    target = ('country', tag)
                    r = self.evaluate(v, dict(scopes, PREV=here, THIS=target), target)
                    if kl == 'any_country' and r is True:
                        return True
                    if kl == 'all_country' and r is False:
                        return False
                    unknown |= r is None
                return None if unknown else kl == 'all_country'
            return None
        if k == 'always':
            return v == 'yes'
        st = self.game.index()['scripted_trigger'].get(k)
        if st is not None and v in ('yes', 'no') and k not in self._depth:
            # A scripted trigger (GER_is_west_coast_north_america_state = yes) is its definition, in this scope.
            self._depth.add(k)
            try:
                r = self.evaluate(st['block'], scopes, here)
            finally:
                self._depth.discard(k)
            return None if r is None else r == (v == 'yes')
        if here is None:
            return None
        kind, x = here
        if kind == 'country':
            c = self.country(x)
            if c is None:
                return None
            if k == 'tag':
                t = self.resolve(v, scopes)
                if t is not None:
                    return t == ('country', x)
                # A scope word that leads nowhere is not a tag to compare with.
                return None if scope_word(v) else v == x
            if k == 'original_tag':
                if not scope_word(v):
                    return (c.get('original_tag') or x) == v
                t = self.resolve(v, scopes)
                if t is None or t[0] != 'country':
                    return None
                return (c.get('original_tag') or x) == (value(self.country(t[1]), 'original_tag') or t[1])
            if k == 'has_government':
                party = value(c.block('politics'), 'ruling_party')
                if not scope_word(v):
                    return None if party is None else party == v
                # has_government = ROOT: the same ruling ideology as that country.
                t = self.resolve(v, scopes)
                other = value(child(self.country(t[1]), 'politics'), 'ruling_party') if t is not None and t[0] == 'country' else None
                return None if party is None or other is None else party == other
            if k == 'is_major':
                # A major is saved with major=yes; other countries have no such key.
                return (c.get('major') == 'yes') == (v == 'yes')
            if k == 'is_subject':
                subj = any(p['subject'] == x for p in self.intel.relation_index()[0].values())
                return subj == (v == 'yes')
            if k == 'has_country_flag' and isinstance(v, str):
                flags = c.block('flags')
                return v in {e.key for e in flags.entries()} if flags is not None else False
            if k == 'pc_is_puppeted':
                return (x in self.puppeted()) == (v == 'yes')
            if k == 'pc_is_liberated':
                return (x in self.liberated()) == (v == 'yes')
            if k == 'pc_is_on_same_side_as':
                t = self.resolve(v, scopes)
                if t is None or t[0] != 'country':
                    return None
                # A country outside the conference is on no side.
                a, b = self.side(x), self.side(t[1])
                return a is not None and a == b
            if k == 'pc_is_puppeted_by':
                t = self.resolve(v, scopes)
                if t is None or t[0] != 'country':
                    return None
                return self.puppeted().get(x) == t[1]
            if k in ('pc_is_loser', 'pc_is_winner'):
                return (self.side(x) == ('losers' if k == 'pc_is_loser' else 'winners')) == (v == 'yes')
            if k == 'has_completed_focus':
                done = {f.get('focus') if isinstance(f, dict) else f for f in self.intel.focus(c)['completed']}
                return v in done
            if k == 'has_global_flag' and isinstance(v, str):
                flags = self.intel.root.block('flags')
                return v in {e.key for e in flags.entries()} if flags is not None else False
            if k == 'is_in_faction_with':
                t = self.resolve(v, scopes)
                if t is None or t[0] != 'country':
                    return None
                return t[1] in self.intel.allies_of(x) and t[1] != x
            if k == 'has_capitulated':
                cap = value(c.block('diplomacy'), 'capitulated') == 'yes'
                return cap == (v == 'yes')
            if k == 'exists' and v in ('yes', 'no'):
                # A save keeps a block for every tag; a country exists while it owns a state (existing()).
                if self.intel.root.block('states') is None:
                    return None
                return (x in self.existing()) == (v == 'yes')
            return None
        # state scope
        s = self.state_block(x)
        if s is None:
            return None
        if k in ('is_core_of', 'is_claimed_by'):
            t = self.resolve(v, scopes)
            if t is None or t[0] != 'country':
                return None
            if self.country(t[1]) is None:
                return False
            # A country without a cores/claims block has none.
            have = self.cores(t[1]) if k == 'is_core_of' else self.claims(t[1])
            return x in (have or set())
        if k == 'state':
            return number(v) == x
        if k == 'has_state_flag' and isinstance(v, str):
            flags = s.block('flags')
            return v in {e.key for e in flags.entries()} if flags is not None else False
        if k in ('is_controlled_by', 'is_owned_by', 'is_fully_controlled_by'):
            t = self.resolve(v, scopes)
            if t is None or t[0] != 'country':
                return None
            owner, ctrl = s.get('owner'), s.get('controller') or s.get('owner')
            if k == 'is_owned_by':
                return owner == t[1]
            if k == 'is_controlled_by':
                return ctrl == t[1]
            # A control trigger: who owns the state is not part of it (a loser's state is never the taker's).
            if ctrl != t[1] or s.block('contested_owners'):
                return False
            return self.fully_held(x, t[1])
        if k == 'compliance':
            have = number(value(s.block('resistance'), 'compliance'))
            need = number(v)
            if have is None:
                return False if s.block('resistance') is None and op == '>' and need is not None and need >= 0 else None
            if need is None:
                return None
            return have > need if op == '>' else have < need if op == '<' else have >= need
        return None

    # ------------------------------------------------------------------ costs

    def faction_rules(self, tag):
        cache = self.__dict__.setdefault('_rules', {})
        if tag not in cache:
            cache[tag] = self._faction_rules(tag)
        return cache[tag]

    def _faction_rules(self, tag):
        # Factions are saved at the root or inside a root `factions` container.
        container = self.intel.root.block('factions')
        for f in self.intel.root.blocks('faction') + (container.blocks('faction') if container is not None else []):
            if tag in [str(m) for m in bare(f.block('members'))]:
                rs = f.block('rule_status')
                return [x for x in bare(rs.block('rules')) if isinstance(x, str)] if rs is not None and rs.block('rules') is not None else []
        return []

    def modifiers(self, action, negotiator, taker, giver, sid):
        """(active, unknown) cost modifiers for one peace action on one state."""
        by_rule = self.game.faction_rule_peace_modifiers()
        allowed = {m for r in self.faction_rules(negotiator) for m in by_rule.get(r, [])}
        scopes = {'ROOT': ('country', negotiator), 'FROM': ('country', taker), 'FROM.FROM': ('country', giver),
                  'ROOT.FROM': ('country', taker), 'ROOT.FROM.FROM': ('country', giver)}
        if sid is not None:
            scopes['FROM.FROM.FROM'] = scopes['ROOT.FROM.FROM.FROM'] = ('state', sid)
        active, unknown = [], []
        for m in self.game.peace_cost_modifiers():
            if action not in m['types'] or (m['faction_modifier'] and m['key'] not in allowed):
                continue
            r = self.evaluate(m['enable'], scopes, scopes['ROOT'])
            row = dict(key=m['key'], category=m['category'], multiplier=m['multiplier'])
            if r is True:
                active.append(row)
            elif r is None:
                unknown.append(row)
        return active, unknown

    def bid_factor(self, negotiator, sid, turn):
        """The conference's own cost factors on a state in this turn (NDiplomacy.PEACE_COST_FACTOR_*): another
        winner's standing demand on it from an earlier turn (status 2: x1.15, +0.15 a turn, at most x1.60; the
        developer diary: "Each turn a bid goes uncontested, it increases in cost for everyone else except for the
        person who made the bid"), and each contest the negotiator was in on it (status 3, open: the re-bid; status 4,
        dropped earlier: x1.20 each).

        The statuses follow BID_STATUS. They were not checked against a mid-conference save of the real game: if
        such a save shows a rival's standing demand saved under another status, change the two filters below
        and BID_STATUS together."""
        d = self.game.define_number
        lo, step, hi = d('NDiplomacy.PEACE_COST_FACTOR_UNCONTESTED_BID_MIN', 1.15), d('NDiplomacy.PEACE_COST_FACTOR_UNCONTESTED_BID_STEP', 0.15), d('NDiplomacy.PEACE_COST_FACTOR_UNCONTESTED_BID_MAX', 1.6)
        contest = d('NDiplomacy.PEACE_COST_FACTOR_CONTESTED_BID', 1.2)
        rows = [b for b in self.bids() if b['state'] == sid and b['turn'] < turn]
        stood = {b['turn'] for b in rows if b['negotiator'] != negotiator and b['status'] == 2}
        lost = sum(1 for b in rows if b['negotiator'] == negotiator and b['status'] in (3, 4))
        out = {}
        if stood:
            out['rival_bid_standing'] = round(min(lo + step * (len(stood) - 1), hi), 3)
        if lost:
            out['contested_before'] = round(contest ** lost, 3)
        return out

    def cost(self, action, negotiator, taker, giver, sid, turn=None):
        worth = self._value(sid)
        if worth is None:
            return None
        val, exact = worth
        active, unknown = self.modifiers(action, negotiator, taker, giver, sid)
        factor = 1.0
        by_cat = {}
        for m in active:
            factor *= m['multiplier']
            by_cat[m['category']] = round(by_cat.get(m['category'], 1.0) * m['multiplier'], 3)
        for k, f in (self.bid_factor(negotiator, sid, turn).items() if turn else ()):
            factor *= f
            by_cat[k] = f
        out = dict(cost=round_cost(exact * factor), value=val, multiplied_by=round(factor, 3), by_category=by_cat)
        if unknown:
            out['unknown_modifiers'] = unknown
            out['cost_range'] = [round_cost(exact * factor * min(1.0, min_prod(unknown))), round_cost(exact * factor * max(1.0, max_prod(unknown)))]
        return out


def min_prod(rows):
    p = 1.0
    for r in rows:
        if r['multiplier'] < 1:
            p *= r['multiplier']
    return p


def max_prod(rows):
    p = 1.0
    for r in rows:
        if r['multiplier'] > 1:
            p *= r['multiplier']
    return p


STATUS_WORDS = BID_STATUS
PER_LOSER_ROWS = 6


def _who(intel, tag):
    """A winner's display name; a bid saved without a negotiator is said to be so, not left as null."""
    if not tag:
        return 'unknown winner (no negotiator saved)'
    return intel.country_name(tag) or tag


def _bid_row(intel, b):
    row = dict(turn=b['turn'], action=b['action'], cost=b['cost'], status=status_word(b['status']))
    if isinstance(b['state'], int):
        row['state'] = intel.state_name(b['state'])
    if b['giver']:
        row['from'] = intel.country_name(b['giver']) or b['giver']
    if b['taker'] and b['taker'] != b['negotiator']:
        row['for'] = intel.country_name(b['taker']) or b['taker']
    for key in ('puppet', 'liberate'):
        # The country the demand would puppet or set free, as saved.
        if isinstance(b[key], str):
            row[key] = intel.country_name(b[key]) or b[key]
    return row


def _finished(intel, pz, player):
    """A finished conference, worded for the asked country's part in it."""
    winners, losers = pz.participants()
    name = intel.country_name(player) or player
    role = 'winner' if player in winners else 'loser' if player in losers else 'not involved' if winners or losers else None
    owner_note = 'hoi4_get_country_details(fields=["territory"]) and hoi4_get_states show owner and controller.'
    if role == 'winner':
        note = (f'The conference is over and its demands are carried out: states now have their new owner. A state {name} was given can '
                'still be held by another country\'s troops (controller), and the map shows it in their colour until it is taken; ' + owner_note)
    elif role == 'loser':
        note = (f'The conference is over and its demands are carried out: {name} was on the losing side, and states now have their new owner. '
                + owner_note)
    elif role == 'not involved':
        note = (f'A finished peace conference is still in the save; {name} took no part in it (see winners and losers). '
                'Its demands are carried out: states now have their new owner. ' + owner_note)
    else:
        note = ('A finished peace conference is still in the save, without its winners and losers. Its demands are carried out: '
                'states now have their new owner. ' + owner_note)
    out = dict(active=False, finished=True, named_after_state=intel.state_name(pz.block.get('peace_conference_name_state_id')) if pz.block.get('peace_conference_name_state_id') else None,
               role=role, winners=[dict(tag=t, name=intel.country_name(t)) for t in winners][:12], winners_total=len(winners) or None,
               losers=[dict(tag=t, name=intel.country_name(t)) for t in losers][:12], losers_total=len(losers) or None, note=note)
    if pz.saved_blocks > 1:
        out['conferences_saved'] = pz.saved_blocks
        out['note'] += f' The save holds {pz.saved_blocks} finished conferences; this is the last one saved.'
    return out


def _unreadable(exc):
    return dict(unreadable=True, note='The saved peace conference has a layout this version does not read '
                f'({type(exc).__name__}), so nothing is reported about it; the rest of this answer is not affected. '
                'Report the game version; the number in the game window is the one to trust.')


def conference_summary(intel, player, limit=10):
    """The active peace conference as the player sees it, or None when the save holds none."""
    try:
        return _conference_summary(intel, player, limit)
    except LAYOUT_FAULTS as exc:
        # The caller builds the war report in the same call: one unreadable record must not cost that answer.
        return _unreadable(exc)


def _conference_summary(intel, player, limit):
    pz = Peace(intel)
    if pz.finished:
        return _finished(intel, pz, player)
    if not pz.active or intel.game is None:
        return None if not pz.active else dict(active=True, note='Game files are needed to read the conference rules.')
    turn = pz.turn()
    winners = pz.winners()
    me = winners.get(player)
    # A winner without a saved score has an unknown score, not 0.
    scores = {t: number(b.get('score')) for t, b in winners.items()}
    pool = sum(v for v in scores.values() if v is not None and v > 0)
    dist = [x for x in (me.block('score_distribution').bare() if me is not None and me.block('score_distribution') is not None else []) if number(x) is not None]
    out = dict(active=True, turn=turn, turns_total=len(dist) or None, score_turns_left=max(0, len(dist) - turn) if dist else None,
               named_after_state=intel.state_name(pz.block.get('peace_conference_name_state_id')) if pz.block.get('peace_conference_name_state_id') else None)

    def share(v):
        return round(100 * v / pool, 1) if pool and v is not None and v >= 0 else None

    if me is not None:
        wsb = me.block('war_score_breakdown')
        parts = wsb.block('war_score_breakdown') if wsb is not None else None
        out['you'] = dict(score=scores[player], share_of_score_pct=share(scores[player]),
                          score_added_per_turn=dist, original_score=number(me.get('original_score')),
                          war_participation=number(me.get('ratio')),
                          war_score_breakdown={k: round(v) for k, v in (parts.scalars().items() if parts is not None else []) if number(v) is not None})
    else:
        out['you'] = dict(note=f'{player} is not a winner in this conference.')
    # Every saved winner: one that has spent its whole score still holds its demands.
    out['winners'] = [dict(tag=t, name=intel.country_name(t), score=v, share_of_score_pct=share(v))
                      for t, v in sorted(scores.items(), key=lambda x: (x[1] is None, -(x[1] or 0)))]
    out['winners_total'] = len(winners)
    losers = pz.losers()
    owned = {}
    for k, b in named_children(intel.root.block('states')):
        if b.get('owner') in losers:
            owned.setdefault(b.get('owner'), []).append(int(k))
    puppets, freed = pz.puppeted(), pz.liberated()
    # Losers with states left are in demands_by_loser; this list keeps the ones puppeted or liberated in the conference.
    out['losers'] = [dict(tag=t, name=intel.country_name(t), **({'puppeted_by': puppets[t]} if t in puppets else {}),
                          **({'liberated_by': freed[t]} if t in freed else {})) for t in losers if t in puppets or t in freed]
    out['losers_total'] = len(losers)
    bids = pz.bids()
    mine = [b for b in bids if b['negotiator'] == player]
    if mine:
        counts = {}
        for b in mine:
            key = f"turn {b['turn']}"
            word = status_word(b['status'])
            counts.setdefault(key, {})[word] = counts.setdefault(key, {}).get(word, 0) + 1
        out['your_bids_by_turn'] = counts
        last = max(b['turn'] for b in mine)
        rows = [_bid_row(intel, b) for b in mine if b['turn'] == last]
        for r in rows:
            r.pop('turn', None)
        out['your_bids_last_turn'] = dict(turn=last, bids=rows[:10], **({'more': len(rows) - 10} if len(rows) > 10 else {}))
    # A rival can bid on a state in the turn the player demanded it or in any later one.
    first = {}
    for b in mine:
        if isinstance(b['state'], int):
            first[b['state']] = min(first.get(b['state'], b['turn']), b['turn'])
    rivals = [b for b in bids if b['negotiator'] != player and b['state'] in first and b['turn'] >= first[b['state']]]
    if rivals:
        out['rival_bids_on_your_states'] = [dict(state=intel.state_name(b['state']), turn=b['turn'], by=_who(intel, b['negotiator']),
                                                 action=b['action'], cost=b['cost'], status=status_word(b['status'])) for b in rivals][:10]
        if len(rivals) > 10:
            out['rival_bids_on_your_states_total'] = len(rivals)
    # Where each loser's states stand, by the newest record of each winner: one bucket per state.
    loose = pz.stateless_demands()
    demands, where = [], {}
    for t, sids in owned.items():
        if t in puppets:
            continue
        buckets = dict(yours=[], contested=[], others=[], free=[])
        since = []
        for s in sids:
            bucket, own, rival = pz.standing(s, player)
            where[s] = bucket
            buckets[bucket].append(s)
            if bucket == 'contested' and own['status'] == 2:
                since.append(s)
        mine_s, contested = buckets['yours'], buckets['contested']
        row = dict(tag=t, name=intel.country_name(t) or t, states=len(sids), yours=len(mine_s), contested_yours=len(contested),
                   others_demand=len(buckets['others']), free=len(buckets['free']))
        if mine_s:
            row['your_states'] = [intel.state_name(s) for s in mine_s][:10] + ([f'... {len(mine_s) - 10} more'] if len(mine_s) > 10 else [])
        if contested:
            row['contested_states'] = [intel.state_name(s) for s in contested]
        if since:
            # Saved as the player's standing demand, with a rival's bid from a later turn on it.
            row['rival_bid_since'] = [intel.state_name(s) for s in since]
        if loose.get(t):
            row['demands_without_state'] = [dict(action=b['action'], by=_who(intel, b['negotiator']), status=status_word(b['status'])) for b in loose[t]][:10]
        demands.append(row)
    if demands:
        demands.sort(key=lambda r: -(r['yours'] + r['contested_yours'] + r['free']))
        out['demands_by_loser'] = demands[:15]
        if len(demands) > 15:
            out['demands_by_loser_total'] = len(demands)
    # Prices for the player: every state a loser still owns, the most valuable first.
    if me is not None:
        rows, totals = [], {}
        for t, sids in owned.items():
            if t in puppets:
                continue
            for sid in sids:
                take = pz.cost('take_states', player, player, t, sid, turn)
                pup = pz.cost('puppet', player, player, t, sid, turn)
                if take is None:
                    continue
                pup = pup or take
                unsure = bool(take.get('unknown_modifiers') or pup.get('unknown_modifiers'))
                demanded = where.get(sid) == 'yours'
                tt = totals.setdefault(t, dict(take=[0, 0, 0], puppet=[0, 0, 0], left=0, demanded=0, unknown=False, value=False))
                for key, c in (('take', take), ('puppet', pup)):
                    low, high = c.get('cost_range') or (c['cost'], c['cost'])
                    for i, x in enumerate((c['cost'], low, high)):
                        tt[key][i] += x
                tt['unknown'] |= unsure
                tt['value'] |= 'note' in take['value']
                tt['demanded'] += demanded
                if demanded:
                    continue  # already demanded by you: in the loser's totals, not offered again as a row
                tt['left'] += take['cost']
                rival = sorted({_who(intel, b['negotiator']) for b in pz.standing(sid, player)[2]})
                rows.append(dict(state=intel.state_name(sid), id=sid, owner=intel.country_name(t) or t, value=take['value']['total'], take_cost=take['cost'],
                                 controlled_by_you=(pz.state_block(sid).get('controller') == player) or None,
                                 **({'demanded_by': rival} if rival else {}),
                                 **({'cost_unsure': True, 'cost_range': take['cost_range']} if take.get('unknown_modifiers') else {}),
                                 **({'value_unsure': True} if 'note' in take['value'] else {})))
        rows.sort(key=lambda r: -r['value'])
        out['state_prices'] = rows[:limit]
        out['state_prices_total'] = len(rows)
        per_loser = []
        for t, v in sorted(totals.items(), key=lambda x: -x[1]['puppet'][0]):
            row = dict(tag=t, name=intel.country_name(t), take_all_states=v['take'][0], puppet=v['puppet'][0])
            if v['unknown']:
                row.update(cost_unsure=True, take_all_states_range=v['take'][1:], puppet_range=v['puppet'][1:])
            if v['value']:
                row['value_unsure'] = True
            if v['demanded']:
                row.update(already_demanded_by_you=v['demanded'], remaining_take_cost=v['left'])
            if any(b['negotiator'] == player for b in loose.get(t, [])):
                row['your_demands_without_state'] = sorted({b['action'] for b in loose[t] if b['negotiator'] == player})
            per_loser.append(row)
        out['per_loser'] = per_loser[:PER_LOSER_ROWS]
        if len(per_loser) > PER_LOSER_ROWS:
            out['per_loser_total'] = len(per_loser)
    # The factors and constants actually used for the prices above, so the rule text cannot disagree with them.
    bf = intel.game.peace_bid_factors()
    absent = intel.game.state_value_rules().get('defaults_used', []) + bf['defaults_used']
    out['rules'] = dict(
        score='score = what you can spend now. score_added_per_turn is paid once per turn for turns_total turns (score_turns_left more payments); '
              'after that no new score comes, but the conference goes on until every winner has chosen Confirm and Exit. Score buys nothing else.',
        turn='Submit Demands submits your demands and ends your turn. A demand that stands uncontested is carried out when the conference ends.',
        contested='Two winners demanding the same state in one turn: neither gets it, the score is refunded (in full the first time, then 8 % less '
                  f'each further turn, down to 76 %), and you can re-bid (x{bf["contested"]:g} each time) or forfeit, also after the score turns. '
                  f'A state another winner demanded in an earlier turn costs you x{bf["uncontested_min"]:g} more, +{bf["uncontested_step"]:g} a turn '
                  f'(at most x{bf["uncontested_max"]:g}). '
                  'rival_bid_since: your demand is saved as standing and another winner bid on that state in a later turn.',
        prices='Prices are for you as negotiator and taker, at this turn\'s factors; state_prices leaves out states you already demand. '
               'per_loser covers every state the loser still owns: already_demanded_by_you counts the ones you demand and '
               'remaining_take_cost is the price of the others. '
               'hoi4_get_states(query="<state>") gives one state\'s value breakdown and its cost modifiers by category.',
        winners='Every country at war with the losers is a winner, also countries at war with you. winners lists every saved winner, '
                'also one with no score left; a winner without a score key has no score shown.')
    out['evidence'] = ('Saved peace_conference/active_peace (winners, losers, subject, liberated, history of bids). Prices = state value '
                       '(NCountry.STATE_VALUE_*) x the active cost modifiers (common/peace_conference/cost_modifiers, faction rules) x the '
                       'conference factors. cost_unsure = a condition could not be settled: cost_range (per loser take_all_states_range, '
                       'puppet_range) is the lowest and highest price it leaves open. value_unsure = an input of the state value is missing '
                       'and was counted as 0; hoi4_get_states names it.')
    if absent:
        out['evidence'] += ' The installed defines give no number for these, so built-in default numbers are used: ' + ', '.join(absent) + '.'
    return out


def state_prices(intel, sid, player):
    """One state's peace prices for the player while a conference runs, or None."""
    try:
        return _state_prices(intel, sid, player)
    except LAYOUT_FAULTS as exc:
        return _unreadable(exc)


def _state_prices(intel, sid, player):
    pz = Peace(intel)
    if not pz.active or intel.game is None or player not in pz.winners():
        return None
    s = pz.state_block(sid)
    owner = s.get('owner') if s is not None else None
    if owner not in pz.losers():
        if owner == player:
            return dict(note='Already yours: you own this state, so it is not part of the conference.')
        return dict(note=f'Owned by {intel.country_name(owner) or owner}, which is not a loser of this conference: it cannot be demanded here.')
    turn = pz.turn()
    out = {}
    for action in ('take_states', 'puppet'):
        c = pz.cost(action, player, player, owner, sid, turn)
        if c is None:
            continue
        row = dict(cost=c['cost'], multiplied_by=c['multiplied_by'], by_category=c['by_category'])
        if c.get('unknown_modifiers'):
            row['unknown_modifiers'] = c['unknown_modifiers']
            row['cost_range'] = c['cost_range']
        out['take_state' if action == 'take_states' else 'puppet_this_state'] = row
        out['value'] = c['value']
    notes = ['puppet_this_state is this state\'s share of puppeting its owner (the game sums every state of the owner).']
    # The same standing hoi4_get_wars reports for this state, so the two tools give one answer.
    bucket, own, rival = pz.standing(sid, player)
    if own is not None and own['status'] in (2, 3):
        out['your_demand'] = status_word(own['status'])
    if bucket == 'yours':
        out['already_demanded_by_you'] = True
        notes.append('You already hold a standing demand on this state (hoi4_get_wars leaves it out of state_prices); the prices are what it would cost now.')
    elif bucket == 'contested' and own['status'] == 2:
        out['rival_bid_since'] = True
        notes.append('Your demand on this state is saved as standing, and another winner bid on it in a later turn.')
    if rival:
        out['demanded_by'] = sorted({_who(intel, b['negotiator']) for b in rival})
    overlord = pz.puppeted().get(owner)
    if owner in pz.puppeted():
        out['owner_puppeted_by'] = _who(intel, overlord) if overlord else 'overlord not saved'
        notes.append(f'{intel.country_name(owner) or owner} was made a subject in this conference, so hoi4_get_wars lists none of its states for demands; '
                     'the prices are what the rules give if the conference window still offers the state.')
    out['note'] = ' '.join(notes)
    absent = intel.game.state_value_rules().get('defaults_used', []) + intel.game.peace_bid_factors()['defaults_used']
    if absent:
        out['note'] += ' The installed defines give no number for these, so built-in default numbers are used: ' + ', '.join(absent) + '.'
    return out
