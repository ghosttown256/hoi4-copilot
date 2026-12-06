"""The peace conference: the saved conference (root `peace_conference/active_peace`) and the cost of
taking or puppeting a state, worked out the way the game does it.

Cost of a state = state value x every active cost modifier (common/peace_conference/cost_modifiers),
rounded to a whole number. State value = NCountry.STATE_VALUE_BASE + building values + 4 per category
building slot + history resources + 0.1 per 10,000 population (GameData.state_value_rules). A modifier is
active when its `enable` trigger holds with ROOT = negotiator, FROM = taker, FROM.FROM = giver and
FROM.FROM.FROM = the state; faction modifiers apply only through a rule of the negotiator's faction.
A trigger this module cannot settle leaves its modifier unknown: it is listed, never guessed.
"""
from __future__ import annotations

import math

from .clausewitz import Block, child, value
from .triggers import combine_and, combine_or


def named_children(block):
    return block.children() if block is not None else []


def bare(block):
    return block.bare() if block is not None else []

# Saved bid status codes: 2 = standing uncontested demand (carried out when the conference ends unless contested later);
# 3 = contested in the latest round (re-bid or forfeit); 4 = contested in an earlier round and dropped (score refunded).
BID_STATUS = {2: 'standing (uncontested)', 3: 'contested: re-bid or forfeit', 4: 'contested earlier, dropped (score refunded)'}
ACTIONS = ('take_states', 'puppet', 'liberate', 'force_government')
REFS = ('ROOT', 'FROM', 'FROM.FROM', 'FROM.FROM.FROM', 'ROOT.FROM', 'ROOT.FROM.FROM', 'ROOT.FROM.FROM.FROM', 'PREV', 'THIS')


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def round_cost(x):
    return int(math.floor(x + 0.5))


class Peace:
    def __init__(self, intel):
        self.intel = intel
        self.game = intel.game
        root = intel.root.block('peace_conference')
        self.block = root.block('active_peace') if root is not None else None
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

    def turn(self):
        """The conference turn: the saved bidding rounds are the finished turns, so the open turn is one more
        (1/2/3 saved bidding rounds correspond to turn 2/3/4 in the game window)."""
        if not self.active:
            return None
        rounds = [len(cb.blocks('bidding')) for _, cb in named_children(self.block.block('history'))]
        return max(rounds + [0]) + 1

    # ------------------------------------------------------------------ state value

    def state_value(self, sid):
        rules = self.game.state_value_rules()
        b = self.state_block(sid)
        if b is None:
            return None
        buildings = 0
        for e in (b.block('buildings').entries() if b.block('buildings') is not None else []):
            if isinstance(e.value, Block):
                buildings += (rules['building_value'].get(e.key) or 0) * (number(e.value.get('level')) or 0)
        slots = rules['category_slots'].get(b.get('state_category'))
        pool = b.block('manpower_pool')
        pop = number(pool.get('total')) if pool is not None else None
        res = rules['resources'].get(int(sid), {})
        out = dict(base=rules['base'], buildings=round(buildings + rules['per_slot'] * (slots or 0), 1),
                   resources=round(sum(res.values()), 1), manpower=round(pop / 1e4 * rules['manpower_factor'], 1) if pop is not None else None)
        if slots is None:
            out['note'] = 'state category without local_building_slots: slots counted as 0'
        out['total'] = round(sum(v for k, v in out.items() if isinstance(v, (int, float))), 1)
        return out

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
        if ref in scopes:
            return scopes[ref]
        if ref.isupper() and len(ref) == 3 and self.country(ref) is not None:
            return ('country', ref)
        return None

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
            if k in REFS or (k.isupper() and len(k) == 3):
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
                return t is not None and t == ('country', x) if t is not None else v == x
            if k == 'original_tag':
                return (c.get('original_tag') or x) == v
            if k == 'has_government':
                party = value(c.block('politics'), 'ruling_party')
                return None if party is None else party == v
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
            if k == 'exists':
                return True if v == 'yes' else False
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
            return owner == t[1] and ctrl == t[1] and not s.block('contested_owners')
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
        for f in self.intel.root.blocks('faction'):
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
        winner's demand on it from an earlier turn (x1.15, +0.15 a turn, at most x1.60; the developer diary: "Each turn
        a bid goes uncontested, it increases in cost for everyone else except for the person who made the bid"), and
        each earlier contest the negotiator dropped on it (x1.20)."""
        d = self.game.define_number
        lo, step, hi = d('NDiplomacy.PEACE_COST_FACTOR_UNCONTESTED_BID_MIN', 1.15), d('NDiplomacy.PEACE_COST_FACTOR_UNCONTESTED_BID_STEP', 0.15), d('NDiplomacy.PEACE_COST_FACTOR_UNCONTESTED_BID_MAX', 1.6)
        contest = d('NDiplomacy.PEACE_COST_FACTOR_CONTESTED_BID', 1.2)
        rows = [b for b in self.bids() if b['state'] == sid and b['turn'] < turn]
        stood = {b['turn'] for b in rows if b['negotiator'] != negotiator and b['status'] == 3}
        lost = sum(1 for b in rows if b['negotiator'] == negotiator and b['status'] == 4)
        out = {}
        if stood:
            out['rival_bid_standing'] = round(min(lo + step * (len(stood) - 1), hi), 3)
        if lost:
            out['contested_before'] = round(contest ** lost, 3)
        return out

    def cost(self, action, negotiator, taker, giver, sid, turn=None):
        val = self.state_value(sid)
        if val is None:
            return None
        active, unknown = self.modifiers(action, negotiator, taker, giver, sid)
        factor = 1.0
        by_cat = {}
        for m in active:
            factor *= m['multiplier']
            by_cat[m['category']] = round(by_cat.get(m['category'], 1.0) * m['multiplier'], 3)
        for k, f in (self.bid_factor(negotiator, sid, turn).items() if turn else ()):
            factor *= f
            by_cat[k] = f
        out = dict(cost=round_cost(val['total'] * factor), value=val, multiplied_by=round(factor, 3), by_category=by_cat)
        if unknown:
            out['unknown_modifiers'] = unknown
            out['cost_range'] = [round_cost(val['total'] * factor * min(1.0, min_prod(unknown))), round_cost(val['total'] * factor * max(1.0, max_prod(unknown)))]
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


def _bid_row(intel, b):
    row = dict(turn=b['turn'], action=b['action'], cost=b['cost'], status=STATUS_WORDS.get(b['status'], b['status']))
    if isinstance(b['state'], int):
        row['state'] = intel.state_name(b['state'])
    if b['giver']:
        row['from'] = intel.country_name(b['giver']) or b['giver']
    if b['taker'] and b['taker'] != b['negotiator']:
        row['for'] = intel.country_name(b['taker']) or b['taker']
    return row


def conference_summary(intel, player, limit=10):
    """The active peace conference as the player sees it, or None when the save holds none."""
    pz = Peace(intel)
    if pz.finished:
        return dict(active=False, finished=True, named_after_state=intel.state_name(pz.block.get('peace_conference_name_state_id')) if pz.block.get('peace_conference_name_state_id') else None,
                    note='The conference is over and its demands are carried out: states now have their new owner. A state you were given can still be '
                         'held by another country\'s troops (controller), and the map shows it in their colour until you take it; '
                         'hoi4_get_country_details(fields=["territory"]) and hoi4_get_states show owner and controller.')
    if not pz.active or intel.game is None:
        return None if not pz.active else dict(active=True, note='Game files are needed to read the conference rules.')
    turn = pz.turn()
    winners = pz.winners()
    me = winners.get(player)
    scores = {t: number(b.get('score')) or 0 for t, b in winners.items()}
    pool = sum(v for v in scores.values() if v > 0)
    dist = [x for x in (me.block('score_distribution').bare() if me is not None and me.block('score_distribution') is not None else []) if number(x) is not None]
    out = dict(active=True, turn=turn, turns_total=len(dist) or None, score_turns_left=max(0, len(dist) - turn) if dist else None,
               named_after_state=intel.state_name(pz.block.get('peace_conference_name_state_id')) if pz.block.get('peace_conference_name_state_id') else None)
    if me is not None:
        wsb = me.block('war_score_breakdown')
        parts = wsb.block('war_score_breakdown') if wsb is not None else None
        out['you'] = dict(score=scores[player], share_of_score_pct=round(100 * scores[player] / pool, 1) if pool else None,
                          score_added_per_turn=dist, original_score=number(me.get('original_score')),
                          war_participation=number(me.get('ratio')),
                          war_score_breakdown={k: round(v) for k, v in (parts.scalars().items() if parts is not None else []) if number(v) is not None})
    else:
        out['you'] = dict(note=f'{player} is not a winner in this conference.')
    out['winners'] = [dict(tag=t, name=intel.country_name(t), score=v, share_of_score_pct=round(100 * v / pool, 1)) for t, v in sorted(scores.items(), key=lambda x: -x[1]) if v > 0]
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
            word = STATUS_WORDS.get(b['status'], str(b['status']))
            counts.setdefault(key, {})[word] = counts.setdefault(key, {}).get(word, 0) + 1
        out['your_bids_by_turn'] = counts
        last = max(b['turn'] for b in mine)
        rows = [_bid_row(intel, b) for b in mine if b['turn'] == last]
        for r in rows:
            r.pop('turn', None)
        out['your_bids_last_turn'] = dict(turn=last, bids=rows[:10], **({'more': len(rows) - 10} if len(rows) > 10 else {}))
    my_states = {(b['state'], b['turn']) for b in mine if isinstance(b['state'], int)}
    rivals = [b for b in bids if b['negotiator'] != player and (b['state'], b['turn']) in my_states]
    if rivals:
        out['rival_bids_on_your_states'] = [dict(state=intel.state_name(b['state']), turn=b['turn'], by=intel.country_name(b['negotiator']) or b['negotiator'],
                                                 action=b['action'], cost=b['cost'], status=STATUS_WORDS.get(b['status'], b['status'])) for b in rivals][:10]
        if len(rivals) > 10:
            out['rival_bids_on_your_states_total'] = len(rivals)
    # Where each loser's states stand: a state with a standing (status 2) or contested (3) demand is spoken for.
    latest = {}
    for b in bids:
        if isinstance(b['state'], int) and b['status'] in (2, 3):
            latest.setdefault(b['state'], []).append(b)
    demands = []
    for t, sids in owned.items():
        if t in puppets:
            continue
        mine_s = [s for s in sids if any(b['negotiator'] == player and b['status'] == 2 for b in latest.get(s, []))]
        contested = [s for s in sids if any(b['negotiator'] == player and b['status'] == 3 for b in latest.get(s, []))]
        others = [s for s in sids if s not in mine_s and s not in contested and latest.get(s)]
        free = [s for s in sids if not latest.get(s)]
        if mine_s or contested or others or free:
            row = dict(tag=t, name=intel.country_name(t) or t, states=len(sids), yours=len(mine_s), contested_yours=len(contested),
                       others_demand=len(others), free=len(free))
            if mine_s:
                row['your_states'] = [intel.state_name(s) for s in mine_s][:10] + ([f'... {len(mine_s) - 10} more'] if len(mine_s) > 10 else [])
            if contested:
                row['contested_states'] = [intel.state_name(s) for s in contested]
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
                if any(b['negotiator'] == player and b['status'] == 2 for b in latest.get(sid, [])):
                    continue  # already demanded by you
                take = pz.cost('take_states', player, player, t, sid, turn)
                pup = pz.cost('puppet', player, player, t, sid, turn)
                if take is None:
                    continue
                tt = totals.setdefault(t, dict(take_all=0, puppet=0, unknown=False))
                tt['take_all'] += take['cost']
                tt['puppet'] += pup['cost'] if pup else 0
                tt['unknown'] |= bool(take.get('unknown_modifiers') or (pup or {}).get('unknown_modifiers'))
                rival = sorted({intel.country_name(b['negotiator']) or b['negotiator'] for b in latest.get(sid, []) if b['negotiator'] != player})
                rows.append(dict(state=intel.state_name(sid), id=sid, owner=intel.country_name(t) or t, value=take['value']['total'], take_cost=take['cost'],
                                 controlled_by_you=(pz.state_block(sid).get('controller') == player) or None,
                                 **({'demanded_by': rival} if rival else {}),
                                 **({'cost_unsure': True} if take.get('unknown_modifiers') else {})))
        rows.sort(key=lambda r: -r['value'])
        out['state_prices'] = rows[:limit]
        out['state_prices_total'] = len(rows)
        out['per_loser'] = [dict(tag=t, name=intel.country_name(t), take_all_states=v['take_all'], puppet=v['puppet'], **({'cost_unsure': True} if v['unknown'] else {}))
                            for t, v in sorted(totals.items(), key=lambda x: -x[1]['puppet'])][:6]
    out['rules'] = dict(
        score='score = what you can spend now. score_added_per_turn is paid once per turn for turns_total turns (score_turns_left more payments); '
              'after that no new score comes, but the conference goes on until every winner has chosen Confirm and Exit. Score buys nothing else.',
        turn='Submit Demands submits your demands and ends your turn. A demand that stands uncontested is carried out when the conference ends.',
        contested='Two winners demanding the same state in one turn: neither gets it, the score is refunded (in full the first time, then 8 % less '
                  'each further turn, down to 76 %), and you can re-bid (x1.2 each time) or forfeit, also after the score turns. '
                  'A state another winner demanded in an earlier turn costs you x1.15 more, +0.15 a turn.',
        prices='Prices are for you as negotiator and taker; state_prices leaves out states you already demand. '
               'hoi4_get_states(query="<state>") gives one state\'s value breakdown and every cost modifier.',
        winners='Every country at war with the losers is a winner, also countries at war with you.')
    out['evidence'] = ('Saved peace_conference/active_peace (winners, losers, subject, liberated, history of bids). Prices = state value '
                       '(NCountry.STATE_VALUE_*) x the active cost modifiers (common/peace_conference/cost_modifiers, faction rules) x the '
                       'conference factors. cost_unsure = a condition could not be settled.')
    return out


def state_prices(intel, sid, player):
    """One state's peace prices for the player while a conference runs, or None."""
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
    out['note'] = 'puppet_this_state is this state\'s share of puppeting its owner (the game sums every state of the owner).'
    return out
