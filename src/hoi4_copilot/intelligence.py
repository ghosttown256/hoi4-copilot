# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Evidence-oriented projections over observed save layouts, without game-state writes."""
from __future__ import annotations

from collections import Counter, deque
import math
import re
from .clausewitz import Block, child, identifier, value
from .errors import CopilotError
from .saves import Snapshot


def render_entry(e):
    from .gamefiles import render
    if isinstance(e.value,Block):return f'{e.key} {e.operator} {{ {render(e.value)} }}'
    return f'{e.key} {e.operator} {e.value}'


TAG = re.compile(r'[A-Z0-9]{3}\Z')


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def finite(x):
    """A computed number, or None when it is inf/nan: such a value cannot be sent
    as JSON and tells the player nothing, so it is reported as unknown."""
    return x if isinstance(x, int) or (isinstance(x, float) and math.isfinite(x)) else None


def percentage(v):
    n = number(v)
    if n is None:
        return None
    try:
        return finite(round(n * 100, 2))
    except ArithmeticError:
        return None


def ratio(n, d, scale=1):
    n, d = number(n), number(d)
    if n is None or d is None or not d > 0:
        return None
    try:
        return finite(round(n / d * scale, 3))
    except ArithmeticError:
        return None


def keyed(name, key, saved):
    """A row for a named save block: the block's own key under `name`, then its scalars.

    A saved scalar that is itself called `name` is kept as saved_<name>, so the row
    always builds and nothing from the save is dropped."""
    row = {name: key}
    for k, v in saved.items():
        row['saved_' + k if k == name else k] = v
    return row


def bounded(items, limit):
    return dict(items=items[:limit], total=len(items), returned=min(limit,len(items)), truncated=len(items)>limit)


def game_release(version):
    """The game release in a saved version string, without the checksum: "Operation Postern v1.19.3.0.c01a (8dc5)" ->
    "Operation Postern v1.19.3.0.c01a". The checksum in brackets changes with active mods, not with the game release,
    so saves from the same game version still compare."""
    return re.sub(r'\s*\([0-9a-fA-F]{4}\)\s*$','',str(version or '')).strip() if version is not None else None


def named_children(block):
    return block.children() if block is not None else []


def blocks(block, name):
    return block.blocks(name) if block is not None else []


def bare(block):
    return block.bare() if block is not None else []


def scalars(block):
    return block.scalars() if block is not None else {}


def first_block(parent, *names):
    for name in names:
        b = child(parent,name)
        if b is not None:
            return b
    return None


MONTH_START=(0,31,59,90,120,151,181,212,243,273,304,334)


def game_days(date):
    """A saved game date (e.g. "1940.1.1.12") as days on the game's calendar, which has no leap years;
    the hour is a fraction. None for anything that is not such a date."""
    m=re.fullmatch(r'(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?',str(date or ''))
    if not m or not 1<=int(m.group(2))<=12:return None
    return int(m.group(1))*365+MONTH_START[int(m.group(2))-1]+int(m.group(3))-1+int(m.group(4) or 0)/24


def days_between(start,end):
    """Whole game days from one saved date to another (negative when end is earlier); None when either is unreadable."""
    a,b=game_days(start),game_days(end)
    return None if a is None or b is None else int((b-a)//1)


def numbers_sum(values):
    nums = [number(x) for x in values]
    return finite(sum(nums)) if nums and all(x is not None for x in nums) else None


def average_efficiency(values, active=None):
    """Mean of the saved per-factory efficiency slots (already percentages).

    The save keeps one slot per factory position; when the active count is known
    only the first `active` slots describe working factories, so a line with no
    working factory has no efficiency to report."""
    nums = [number(x) for x in values]
    if not nums or any(x is None for x in nums):
        return None
    n = number(active)
    if n is not None and n <= 0:
        return None
    # A fractional count below one (e.g. 0.5) would select no slot at all; keep every slot then.
    if n is not None and 1 <= int(n) <= len(nums):
        nums = nums[:int(n)]
    try:
        return finite(round(sum(nums) / len(nums), 1))
    except ArithmeticError:
        return None


ORDER_KINDS = (('offensive', 'offensive'), ('defensive', 'area_defense'), ('naval', 'naval_invasion'), ('paratrooper', 'paradrop'), ('front', 'front_line'))
ORDER_TYPES = {0: 'front_line', 1: 'offensive', 2: 'front_line', 3: 'naval_invasion', 4: 'paradrop', 5: 'area_defense', 6: 'fallback_line'}


def order_kind(postfix, order_type=None):
    text = str(postfix or '')
    if text:
        found = next((kind for key, kind in ORDER_KINDS if key in text), None)
        if found:
            return found
    return ORDER_TYPES.get(order_type) or (text or None)


# What a save may hold in focus/current while the focus slot is empty. One test for it, shared by the focus
# section, the political power estimate and the briefing alert, so the three cannot disagree.
NO_FOCUS = (None, '', 'none', '0', 0)


def no_focus(current):
    return not isinstance(current, bool) and current in NO_FOCUS


def faction_label(b):
    # A faction the game or player renamed keeps its own name next to the template; prefer the explicit name.
    template = b.get('template')
    if isinstance(b.get('name'), str) and b.get('name') and isinstance(template, str):
        return b.get('name')
    if isinstance(template, str) and template.startswith('faction_template_'):
        return template[len('faction_template_'):]
    return b.get('name') or template or b.get('icon')


PRODUCTION_FIELD_NOTES = dict(
    speed_raw='production per day in IC for the whole line, after efficiency and bonuses',
    cost_raw='IC per unit of the equipment',
    speed_cost_ratio='speed_raw / cost_raw: arithmetic on the saved raw values, not a verified units-per-day output',
    produced_raw='IC already put into the unit in progress (between 0 and cost_raw); not a daily rate and not a total',
    avg_efficiency_pct='average production efficiency of the line\'s factories, %',
    construction_panel='rebuilt construction panel breakdown: Total = Owned (factories_owned.panel_owned) + factories from exports; Given to Overlord = round(overlord_factor x Total); Trade imports = the civilian factories the saved deals cost; Consumer Goods = floor(share x (Total - Overlord + military factories)), share = base x the factors multiplied; for_construction = the rest. factories_owned.panel_owned.tooltip_lines (present when the country has offsite factories) splits the same civilian count the way the in-game tooltip is read here: Owned = in_core_states + non_core_counted, From occupation = offsite. in_use/unused assume an empty construction queue (the game counts factories building as In Use).',
)

class Intelligence:
    def __init__(self, snapshot: Snapshot, names=None):
        self.names = names or {}
        self.game = None
        self._states = None
        self.snapshot = snapshot
        self.root = snapshot.root
        self._templates = None
        self._equipment = None
        self._manpower = None

    def country(self, tag=''):
        tag = str(tag or self.root.get('player') or '').upper().strip()
        if not TAG.fullmatch(tag):
            raise CopilotError('INVALID_TAG', 'Use a three-character country tag (including dynamic tags such as D01); omit it to use the saved player.', 'Pass a tag such as "FRA", or omit it for the player. hoi4_list_countries(query="name") finds the tag of a country.')
        countries = self.root.block('countries')
        c = child(countries,tag)
        if c is None:
            raise CopilotError('COUNTRY_NOT_FOUND', f'{tag} is absent from the selected save.', 'Use hoi4_list_countries(query="name") to find the countries and tags in this save.')
        return tag,c

    def equipment_type_name(self,archetype):
        game=getattr(self,'game',None)
        return (game.name(archetype) if game is not None else None) or archetype

    def equipment(self):
        if self._equipment is not None:
            return self._equipment
        result = {}
        for archetype,b in named_children(self.root.block('equipments')):
            eid = identifier(b)
            if eid is not None:
                # A design the player never named has no saved name: the game then shows the name of its type
                # (support_equipment_1 is "Support Equipment"), so that is the name here too; archetype keeps the key.
                mods = scalars(b.block('modules'))
                bonus = scalars(b.block('design_team_bonus'))
                row = dict(id=eid, archetype=archetype, name=b.get('name') or self.equipment_type_name(archetype), creator=b.get('creator'), version=b.get('version',b.get('max_version')), obsolete=b.get('obsolete')=='yes', is_frame=b.get('is_frame')=='yes', modules=mods, design_team_bonus=bonus, upgrades=[x.bare() for _,x in named_children(b.block('upgrades'))])
                result[eid] = row
        self._equipment = result
        return result

    def design_with_stats(self, row):
        """A design row with its statistics from the installed game files (chassis/hull base + modules +
        design_team_bonus). Computed for the designs an answer shows, not for every design of every country
        in the save; the shared equipment index stays id, name, archetype and modules."""
        game = getattr(self, 'game', None)
        if game is None or not row.get('modules'):
            return row
        cache = self.__dict__.setdefault('_design_stats', {})
        if row['id'] not in cache:
            cache[row['id']] = game.equipment_design_stats(row['archetype'], row['modules'], row.get('design_team_bonus')) or {}
        return dict(row, **cache[row['id']])

    COMBAT_WIDTH_NOTE=('combat_width = sum of the battalions\' base widths from common/units. Width changes from researched '
                       'technologies and doctrines are not applied, so the in-game width can differ.')

    def templates(self):
        if self._templates is not None:
            return self._templates
        result = {}
        for b in blocks(self.root.block('division_templates'),'division_template'):
            tid = identifier(b)
            if tid is not None:
                regiments = [keyed('type',k,v.scalars()) for k,v in named_children(b.block('regiments'))]
                result[tid] = dict(id=tid, name=b.get('name'), battalions=regiments, battalion_counts=dict(Counter(x['type'] for x in regiments)), support_companies=[keyed('type',k,v.scalars()) for k,v in named_children(b.block('support'))], regimental_support=[keyed('type',k,v.scalars()) for k,v in named_children(b.block('regimental_support'))], colonial_origin=b.get('foreign_template_tag',b.get('colonial_force_tag')))
        widths = self.game.unit_widths() if getattr(self, 'game', None) is not None else {}
        for t in result.values():
            # Combat width = sum of the battalions' widths from common/units; support companies add none.
            w = [widths.get(b.get('type')) for b in t['battalions']]
            if w and all(isinstance(x, (int, float)) for x in w):
                t['combat_width'] = round(sum(w), 1)
        self._templates = result
        return result

    def manpower(self):
        if self._manpower is not None:
            return self._manpower
        by_tag = {}
        with_pool = Counter()
        for _,state in named_children(self.root.block('states')):
            pool = state.block('manpower_pool')
            tag = state.get('controller',state.get('owner'))
            if tag is None:
                continue
            entry = by_tag.setdefault(str(tag),dict(available=0,locked=0,total_population=0,controlled_states=0,complete=True))
            entry['controlled_states'] += 1
            if pool is None:
                # The state is held but adds nothing to the sums, so they are not the whole country.
                entry['states_without_manpower_pool'] = entry.get('states_without_manpower_pool',0) + 1
                entry['complete'] = False
                continue
            with_pool[str(tag)] += 1
            for src,dst in [('available','available'),('locked','locked'),('total','total_population')]:
                n = number(pool.get(src))
                if n is None:
                    entry['complete'] = False
                    entry[dst] = None
                elif entry[dst] is not None:
                    entry[dst] += n
        for tag,entry in by_tag.items():
            if not with_pool[tag]:
                # No pool at all was read: the sums are unknown, not zero.
                entry.update(available=None,locked=None,total_population=None)
        self._manpower = by_tag
        return by_tag

    def politics(self,c,include_estimates=False,tag=None):
        p = c.block('politics')
        ideas = bare(child(p,'ideas'))
        known_laws = {
            'trade': {'free_trade','export_focus','limited_exports','closed_economy','autarkic_economy','special_economic_zones'},
            'conscription': {'disarmed_nation','volunteer_only','limited_conscription','extensive_conscription','service_by_requirement','all_adults_serve','scraping_the_barrel'},
            'economy': {'undisturbed_isolation','isolation','civilian_economy','low_economic_mobilisation','partial_economic_mobilisation','war_economy','tot_economic_mobilisation'},
        }
        out=dict(ruling_party=value(p,'ruling_party'), political_power=value(p,'political_power',c.get('political_power')), base_stability_pct=percentage(c.get('stability')), base_war_support_pct=percentage(c.get('war_support')), command_power=c.get('command_power'), ideas_and_spirits=ideas, laws={k:next((i for i in ideas if i in options),None) for k,options in known_laws.items()}, evidence='country direct scalars and politics; base values may differ from modified in-game totals')
        # The keys are what rules and lookups use; the names are what the player sees (undisturbed_isolation = "Undisturbed Isolation").
        game=getattr(self,'game',None)
        if game is not None:
            # The game files say which category every idea belongs to, so a held law is found whatever it is called
            # (a mod's, a later patch's, a country's own). The name lists above are the fallback without game files.
            idea_index=game.index()['idea']
            for slot_key,idea_cat in self.LAW_SLOTS:
                held=next((i for i in ideas if isinstance(i,str) and (idea_index.get(i) or {}).get('category')==idea_cat),None)
                if held:out['laws'][slot_key]=held
            out['ideas_and_spirits_names']={i:game.idea_name(i) for i in ideas if isinstance(i,str) and game.idea_name(i)}
            out['law_names']={k:game.name(v) for k,v in out['laws'].items() if v and game.name(v)}
            out['evidence']+='. ideas_and_spirits_names and law_names give the in-game name of each key (use those in answers)'
        # The leader and party popularity, so ruling-leader and ideology requirements can be read here too.
        leaders=self.country_leaders(c,value(p,'ruling_party')) if p is not None else None
        if leaders:
            out['country_leader']=dict(token=leaders['ruling'],name=self.character_display_name(leaders['ruling'],cid=leaders.get('ruling_id')))
        pop={k:number(b.get('popularity')) for k,b in named_children(child(p,'parties'))}
        if any(v is not None for v in pop.values()):out['party_popularity_pct']={k:v for k,v in pop.items() if v is not None}
        if include_estimates and game is not None and game.index()['idea']:
            tag=tag or next((k for k,b in named_children(self.root.block('countries')) if b is c),None)
            if tag:
                out.update(self.support_estimates(tag,c,out))
                laws_avail=self.laws_available(tag,c,out)
                if laws_avail:out['laws_available']=laws_avail
        return out

    SOURCES_READ=('ideas and laws','ruling leader traits','advisor traits','running decisions','landmark and other buildings',
                  'dynamic modifiers','doctrines (grand doctrine, milestones, subdoctrines, rewards)','faction rules','balance of power',
                  'autonomy level (of a subject)')

    def support_estimates(self,tag,c,p_out=None):
        """Estimated effective stability and war support from base scalars, ruling party popularity,
        world tension, ideas/laws, hired advisor traits, running decisions, and at-war penalties.
        range_pct is added when the save leaves the offensive/defensive war role open: the lowest and
        highest value the estimate takes over the ways that role can fall."""
        return self._support_estimates(tag,c,p_out)[0]

    def _support_estimates(self,tag,c,p_out=None):
        """(estimates, could_be). could_be[name] ('war_support', 'stability') is what the estimate could be, for
        callers that must not decide on a guess: one percentage per way an unsaved war role can fall (a single
        one when the role is saved or there is no war), in the same order for both names, or None when the
        estimate leaves out a term that has no number at all."""
        gd=getattr(self,'game',None)
        if gd is None or not gd.index()['idea']:return {},{}
        p_out=p_out or self.politics(c)
        out={};could_be={}
        from .ingredients import lines_for
        clamp=lambda x:round(min(100.0,max(0.0,x)),2)
        enemies=self.enemies_of(tag) if tag else set()
        offensive=defensive=False;unsettled_with=[]
        if enemies:
            edges=[e for e in self.war_relations() if tag in (e['first'],e['second'])]
            who=[self.war_instigator(e) for e in edges]
            offensive=any(w==tag for w in who);defensive=any(w not in (None,tag) for w in who)
            # One war without a saved instigator leaves a role open, also next to a war whose role is saved.
            unsettled_with=sorted({e['second'] if e['first']==tag else e['first'] for e,w in zip(edges,who) if w is None})
        role_open=bool(enemies) and (bool(unsettled_with) or not (offensive or defensive))
        open_roles=[r for r,known in (('offensive',offensive),('defensive',defensive)) if role_open and not known]
        # Every way the open roles can fall. Both open: the country is at least one of the two.
        scenarios=[('offensive',),('defensive',),('offensive','defensive')] if len(open_roles)==2 else [(),(open_roles[0],)] if open_roles else [()]
        def role_note(what,points):
            """The not_counted line for war-role terms left open; points = {role: percentage points}."""
            if len(points)==2:
                a,b=points['offensive'],points['defensive']
                span=f'+/-{abs(a):g} %' if a==-b else f'{a:+g} % or {b:+g} %'
            else:
                span=f'{next(iter(points.values())):+g} % if it applies'
            who=' with '+', '.join(unsettled_with) if unsettled_with and (offensive or defensive) else ''
            return f'{what}: the save does not record who started the war{who} ({span})'
        # War support first: at war, stability depends on it (war_support_during_war).
        base_ws=p_out.get('base_war_support_pct');ws_pct=None;ws_by={};loose_w=False
        if base_ws is not None:
            lines=[dict(source='base',key='base_war_support',name='Base War Support',pct=base_ws)]
            unsettled_w=[]
            wt=self.world_tension();wt_impact=gd.define_number('NCountry.WAR_SUPPORT_TENSION_IMPACT',0.4)
            if wt is not None and wt.get('pct') is not None and wt_impact is not None:
                lines.append(dict(source='world_tension',key='WAR_SUPPORT_TENSION_IMPACT',name=f"World Tension ({wt['pct']}%)",pct=round(wt['pct']*wt_impact,2)))
            elif wt_impact:
                # No line rather than a 0 % line: the tension is unknown, not zero.
                unsettled_w.append('world tension: the save holds no readable value');loose_w=True
            # Offensive / defensive war (NCountry.WAR_SUPPORT_OFFNSIVE_WAR -0.2, WAR_SUPPORT_DEFENSIVE_WAR +0.2).
            war_term={'offensive':round((gd.define_number('NCountry.WAR_SUPPORT_OFFNSIVE_WAR',-0.2) or 0)*100,2),
                      'defensive':round((gd.define_number('NCountry.WAR_SUPPORT_DEFENSIVE_WAR',0.2) or 0)*100,2)}
            if offensive and war_term['offensive']:lines.append(dict(source='at_war',key='WAR_SUPPORT_OFFNSIVE_WAR',name='Offensive war',pct=war_term['offensive']))
            if defensive and war_term['defensive']:lines.append(dict(source='at_war',key='WAR_SUPPORT_DEFENSIVE_WAR',name='Defensive war',pct=war_term['defensive']))
            if open_roles:unsettled_w.append(role_note(' or '.join(open_roles)+' war',{r:war_term[r] for r in open_roles}))
            # Penalties the engine stores directly in the save (e.g. heroes_dying_war_support_penalty for "Combat Casualties").
            for k,v in c.scalars().items():
                if str(k).endswith('_war_support_penalty') and number(v):
                    lines.append(dict(source='saved_penalty',key=k,name=self.WAR_SUPPORT_PENALTY_NAMES.get(k,k.replace('_war_support_penalty','').replace('_',' ').capitalize()),pct=round(number(v)*100,2)))
            held,unsettled_h=lines_for(self,tag,c,'war_support_factor') if tag else ([],[])
            lines+=held;unsettled_w+=unsettled_h;loose_w=loose_w or bool(unsettled_h)
            unclamped=round(sum(l['pct'] for l in lines),2)
            ws_pct=clamp(unclamped)
            ws=dict(estimated_pct=ws_pct,unclamped_pct=unclamped,lines=lines,complete=False,not_counted=unsettled_w or None,sources_read=self.SOURCES_READ+('offensive/defensive war','war support penalties the save holds (casualties, bombing, convoys), added with their saved sign'))
            ws_by={s:clamp(unclamped+sum(war_term[r] for r in s)) for s in scenarios}
            if open_roles:ws['range_pct']=[min(ws_by.values()),max(ws_by.values())]
            could_be['war_support']=None if loose_w else [ws_by[s] for s in scenarios]
            eff=self.war_support_modifiers(ws_pct,bool(enemies))
            if eff:ws['effects']=eff
        base_stab=p_out.get('base_stability_pct')
        if base_stab is not None:
            lines=[dict(source='base',key='base_stability',name='Base Stability',pct=base_stab)]
            ruling=p_out.get('ruling_party')
            pop_pct=(p_out.get('party_popularity_pct') or {}).get(ruling) if ruling else None
            pop_factor=gd.define_number('NCountry.BASE_STABILITY_PARTY_POPULARITY_FACTOR',0.15)
            if pop_pct is not None and pop_factor is not None:
                # party_popularity_stability_factor adds directly to the base popularity stability factor.
                extra=sum(l['pct'] for l in lines_for(self,tag,c,'party_popularity_stability_factor',scale=1)[0]) if tag else 0
                f=pop_factor+extra
                lines.append(dict(source='ruling_party_popularity',key=ruling,name=f'Ruling party popularity ({round(pop_pct,1)}% x {round(f,3)})',pct=round(pop_pct*f,2)))
            held,unsettled_s=lines_for(self,tag,c,'stability_factor') if tag else ([],[])
            # Held sources whose popularity factor the save does not hold were taken as 0 in the line above: name them.
            if tag and pop_pct is not None and pop_factor is not None:unsettled_s+=[f'{x}: party_popularity_stability_factor' for x in lines_for(self,tag,c,'party_popularity_stability_factor',scale=1)[1] if x not in unsettled_s]
            lines+=held;loose_s=bool(unsettled_s)
            for k,v in c.scalars().items():
                if str(k).endswith('_stability_penalty') and number(v):
                    lines.append(dict(source='saved_penalty',key=k,name=k.replace('_stability_penalty','').replace('_',' ').capitalize(),pct=round(number(v)*100,2)))
            st_by={s:0.0 for s in scenarios}   # what each way the war role can fall adds to the lines
            if enemies:
                war_base=gd.define_number('NCountry.BASE_STABILITY_WAR_FACTOR',-0.2)
                if war_base:lines.append(dict(source='at_war',key='BASE_STABILITY_WAR_FACTOR',name='At War',pct=round(war_base*100,2)))
                # war_support_during_war (static modifier): stability_factor -0.3 x (1 - war support) while at war.
                wd=gd.static_modifiers().get('war_support_during_war')
                wdv=number(wd.get('stability_factor')) if wd is not None else None
                if wdv and ws_pct is not None:
                    lines.append(dict(source='war_support_during_war',key='war_support_during_war',name=f'War Support ({ws_pct}%)',pct=round(wdv*(1-ws_pct/100)*100,2)))
                    for s in scenarios:st_by[s]+=wdv*(ws_pct-ws_by[s])
                    if open_roles or loose_w:
                        unsettled_s.append('war_support_during_war: follows the war support estimate, which leaves terms out (war_support_estimate.not_counted)')
                        loose_s=loose_s or loose_w
                elif wdv:unsettled_s.append('war_support_during_war: war support unknown');loose_s=True
                # offensive_/defensive_war_stability_factor count for the roles the save settles (both when the country attacks
                # in one war and defends in another); for a role it leaves open they are named, not guessed.
                open_points={};open_names=[]
                for role,known in (('offensive',offensive),('defensive',defensive)):
                    mk=f'{role}_war_stability_factor'
                    wl,wu=lines_for(self,tag,c,mk)
                    if known:
                        lines+=[dict(l,name=f"{l['name']} ({mk})") for l in wl];unsettled_s+=[u for u in wu if u not in unsettled_s];loose_s=loose_s or bool(wu)
                    elif role in open_roles and (wl or wu):
                        open_points[role]=round(sum(l['pct'] for l in wl),2);open_names+=[l['name'] for l in wl]
                        unsettled_s+=[u for u in wu if u not in unsettled_s];loose_s=loose_s or bool(wu)
                        for s in scenarios:
                            if role in s:st_by[s]+=open_points[role]
                if open_points:
                    what=' or '.join(f'{r}_war_stability_factor' for r in open_points)
                    if open_names:what+=' ('+', '.join(dict.fromkeys(open_names))+')'
                    unsettled_s.append(role_note(what,open_points))
            unclamped=round(sum(l['pct'] for l in lines),2)
            est_pct=clamp(unclamped)
            out['stability_estimate']=dict(estimated_pct=est_pct,unclamped_pct=unclamped,lines=lines,complete=False,
                                          not_counted=unsettled_s or None,sources_read=self.SOURCES_READ)
            st_vals=[clamp(unclamped+st_by[s]) for s in scenarios]
            if min(st_vals)!=max(st_vals):out['stability_estimate']['range_pct']=[min(st_vals),max(st_vals)]
            could_be['stability']=None if loose_s else st_vals
            eff=self.stability_modifiers(est_pct)
            if eff:out['stability_estimate']['effects']=eff
        if base_ws is not None:
            out['war_support_estimate']=ws
        return out,could_be

    LAW_SLOTS=(('economy','economy'),('trade','trade_laws'),('conscription','mobilization_laws'))
    LAW_ESTIMATE_NOTE=('Rows with based_on_estimate have a has_war_support / has_stability rule. The save holds only base values, so the rule is '
                       'checked against the estimates in politics (complete: false): a yes or no stands only as far as the estimate does, and '
                       'unknown means a term the estimate leaves out could change the answer. Confirm in game.')
    LAW_NOT_LISTED_REASON=('removal_cost = -1 and no `available` block in the game files: these laws are left out of options, '
                           'and whether the game offers them is not checked here. Read the law screen in game.')

    def laws_available(self,tag,c,p_out=None):
        """Economy, trade and conscription laws the country could switch to, checked against its current state, with
        PP cost and modifiers. The save holds only base stability / war support, so has_stability / has_war_support
        rules are checked against the estimates: an answer stands only where every value the estimate could take
        gives the same one, otherwise the rule is unknown; such rows are marked based_on_estimate."""
        from .actions import MAX_FAILED,MAX_UNKNOWN,WORD,_context,_listed,_requirements,_rule_text
        from .triggers import combine_and,evaluate
        from .ingredients import has_key,lines_for
        gd=getattr(self,'game',None)
        if gd is None or not gd.index()['idea']:return None
        p_out=p_out or self.politics(c)
        est,could_be=self._support_estimates(tag,c,p_out)
        ws_vals,st_vals=could_be.get('war_support'),could_be.get('stability')
        base_ctx=_context(self,tag,c)
        # One context per value the estimates could take (see _support_estimates); an estimate with an open term is not used.
        ctxs=[dict(base_ctx,allow_estimated_support=True,
                   estimated_war_support=ws_vals[i]/100.0 if ws_vals else None,
                   estimated_stability=st_vals[i]/100.0 if st_vals else None) for i in range(max(len(ws_vals or ()),len(st_vals or ()),1))]
        def settled(block):
            got=[evaluate(block,x) for x in ctxs]
            return got[0] if all(g is got[0] for g in got) else None
        def requirements(block):
            per=[_requirements(block,x,keep_from=True) for x in ctxs]
            if any(len(l)!=len(per[0]) or any(a[0] is not b[0] for a,b in zip(l,per[0])) for l in per[1:]):
                # An if / else chain took different branches: nothing in this block is settled.
                return [(e,None) for e,_ in per[0]]
            return [(e,r if all(l[i][1] is r for l in per) else None) for i,(e,r) in enumerate(per[0])]
        def estimate_basis(*rule_blocks):
            """What a row with a has_war_support / has_stability rule rests on; {} for a row without one."""
            basis={}
            for rule,name in (('has_war_support','war_support'),('has_stability','stability')):
                if not any(has_key(b,rule) for b in rule_blocks if b is not None):continue
                e=est.get(name+'_estimate')
                if e is None:basis[name]='no estimate: the save holds no base value';continue
                basis[name+'_pct']=e['estimated_pct']
                if e.get('range_pct'):basis[name+'_range_pct']=e['range_pct']
                if could_be.get(name) is None:basis[name+'_not_counted']=len(e.get('not_counted') or ())
            return basis
        idx=gd.index()['idea'];slot_costs=gd.idea_slot_costs();pp=number(p_out.get('political_power'))
        out={}
        order={'yes':0,'unknown':1,'no':2}
        for slot_key,idea_cat in self.LAW_SLOTS:
            # <category>_cost_factor (e.g. mobilization_laws_cost_factor) scales the base PP cost multiplicatively: cost x (1 + sum(factors)).
            factor_lines,factor_unknown=lines_for(self,tag,c,f'{idea_cat}_cost_factor',scale=1) if tag else ([],[])
            factor=round(sum(l['pct'] for l in factor_lines),4)
            cur_key=(p_out.get('laws') or {}).get(slot_key)
            cur_rec=idx.get(cur_key) if cur_key else None
            rem_block=cur_rec['block'].block('allowed_to_remove') if cur_rec is not None else None
            rem_reqs=requirements(rem_block) if rem_block is not None else []
            rows=[];not_listed=[]
            for key,rec in idx.items():
                if rec.get('category')!=idea_cat or key==cur_key:continue
                b=rec['block']
                if settled(b.block('allowed')) is False or settled(b.block('visible')) is False:continue
                if b.get('removal_cost')==-1 and b.block('available') is None:
                    # Left out, and said so: whether the game offers such a law has to be read in game.
                    not_listed.append(dict(key=key,name=gd.name(key) or key));continue
                reqs=list(rem_reqs)+requirements(b.block('available'))
                cost=number(b.get('cost'))
                if cost is None:cost=slot_costs.get(idea_cat,150)
                base_cost=cost
                if cost is not None and factor:cost=round(cost*(1+factor),2)
                results=[r for _,r in reqs]+([None if pp is None else pp>=cost] if cost is not None else [])
                ready=combine_and(results)
                row=dict(key=key,name=gd.name(key) or key,ready=WORD[ready],cost=cost)
                if factor:row.update(base_cost=base_cost,cost_factor=factor)
                mod=b.block('modifier')
                if mod is not None and mod.scalars():
                    row['modifiers']={k:v for k,v in mod.scalars().items() if k!='custom_modifier_tooltip'}
                failed=[_rule_text(e) for e,r in reqs if r is False]
                if cost is not None and pp is not None and pp<cost:failed.append(f'political power {round(pp,1)} < {cost}')
                _listed(row,'failed',failed,MAX_FAILED)
                unknown=[_rule_text(e) for e,r in reqs if r is None]
                # An "unknown" always names what could not be checked, also when that is the political power itself.
                if cost is not None and pp is None:unknown.append('political power not readable in the save')
                _listed(row,'unknown',unknown,MAX_UNKNOWN)
                basis=estimate_basis(rem_block,b.block('available'),b.block('allowed'),b.block('visible'))
                if basis:row['based_on_estimate']=basis
                rows.append(row)
            rows.sort(key=lambda r:(order.get(r['ready'],1),r['key']))
            if rows or not_listed:
                # No options key when every other law of the slot is in not_listed: an empty list would say there are none.
                out[slot_key]=dict(current=cur_key,current_name=gd.name(cur_key) if cur_key else None,options=rows or None)
                if not_listed:out[slot_key].update(not_listed=not_listed,not_listed_reason=self.LAW_NOT_LISTED_REASON)
                if any('based_on_estimate' in r for r in rows):out[slot_key]['estimate_note']=self.LAW_ESTIMATE_NOTE
                if factor_lines:out[slot_key]['cost_factor_from']=[dict(name=l['name'],factor=l['pct']) for l in factor_lines]
                if factor_unknown:out[slot_key]['cost_factor_not_counted']=factor_unknown
        return out or None

    def in_civil_war(self,tag,enemies):
        """True when a civil_war wargoal links the country with an enemy it is at war with (e.g. a dynamic civil-war tag).
        The wargoal may be saved in the diplomacy block of either side."""
        for _,c in named_children(self.root.block('countries')):
            for wg in blocks(child(c.block('diplomacy'),'wargoals'),'civil_war'):
                a,b=wg.get('wargoaldata_actor'),wg.get('wargoaldata_recipient')
                if tag in (a,b) and ({a,b}-{tag})&set(enemies):return True
        return False

    def world_tension(self):
        """World tension as dict(pct, saved, ...), from the first of three save layouts that is present:
        1. threat = { threat = N }: one number, read as the 0-1 fraction that triggers compare (0.4 -> 40 %).
           A number above 1 cannot be that fraction and may be a percentage, so it gets no percentage.
        2. threat = { threat = { ... threat = N } ... }: one entry per act ("Rhineland", "Declared war on
           Spain") in percentage points; pct is their sum.
        3. no threat block, root world_tension = N: read as a percentage.
        pct is kept within 0-100 (the in-game top bar rounds down to a whole percentage) and is None when it
        cannot be read; `saved` is the number the save holds (for entries their sum, not limited).
        Returns None when the save has neither a threat block nor a root world_tension."""
        def within(pct):
            pct=finite(pct)
            return None if pct is None else round(min(max(pct,0),100),2)
        tb=self.root.block('threat')
        if tb is None:
            wt=finite(number(self.root.get('world_tension')))
            return None if wt is None else dict(pct=within(wt),entries=None,saved=wt,
                                                evidence='Root world_tension, read as a percentage (unit not verified against the in-game top bar).')
        own=finite(number(tb.get('threat')))
        if own is not None:
            if own>1:
                return dict(pct=None,entries=None,saved=own,
                            evidence='threat/threat is one number above 1: it cannot be the 0-1 fraction this layout is read as and may be a percentage, so no percentage is given. Read the top bar in game.')
            return dict(pct=within(own*100),entries=None,saved=own,
                        evidence='threat/threat, one number read as a 0-1 fraction (unit not verified against the in-game top bar).')
        rows=[b for b in tb.blocks('threat')]
        vals=[finite(number(b.get('threat'))) for b in rows]
        unread=sum(v is None for v in vals)
        # An entry without a readable number makes the sum unknown; it is not counted as 0 %.
        total=None if unread else finite(sum(vals))
        top=sorted(((v,b) for v,b in zip(vals,rows) if v is not None),key=lambda x:-x[0])[:3]
        out=dict(pct=within(total),sum_of_entries=None if total is None else round(total,2),entries=len(rows),
                 largest=[dict(label=b.get('label'),tag=b.get('tag'),date=b.get('date'),pct=round(v,2)) for v,b in top],
                 evidence='Sum of the saved threat entries, kept within 0-100 (the in-game top bar displays the integer percentage).')
        out['saved']=out['sum_of_entries']
        if unread:
            out['entries_without_number']=unread
            out['evidence']=f'{unread} of {len(rows)} saved threat entries hold no readable number, so their sum and the percentage are unknown, not 0.'
        return out

    @staticmethod
    def country_variables(c):
        # Numeric country variables as saved (variables = { senators_support=46 … }); None when the block is absent.
        vb=c.block('variables')
        if vb is None:return None
        return {e.key:e.value for e in vb.entries() if e.key and number(e.value) is not None}

    def logistics(self,tag,c):
        fuel = c.block('fuel_status')
        pool = self.manpower().get(tag)
        convoy=c.block('convoys')
        convoy_items=blocks(child(convoy,'equipment'),'equipment')
        convoy_count=numbers_sum(x.get('amount') for x in convoy_items) if convoy_items else value(convoy,'amount')
        return dict(manpower_free=pool.get('available') if pool else None, state_manpower=pool, manpower_ratio_raw=value(c.block('manpower'),'ratio'), fuel=value(fuel,'fuel'), max_fuel=value(fuel,'max_fuel'), fuel_capacity_pct=ratio(value(fuel,'fuel'),value(fuel,'max_fuel'),100), convoys=convoy_count, evidence='fuel_status, convoys/equipment and sum of controlled states/manpower_pool (a state counts for its saved state-level controller, else its owner; state_manpower.complete is false when a held state has no pool or a pool value is missing); absent values remain null')

    def focus(self,c):
        f = c.block('focus')
        completed=[]
        for item in f.values('completed') if f is not None else []:
            if isinstance(item,Block):
                parts=item.bare()
                completed.append(dict(country=parts[0],focus=parts[1]) if len(parts)==2 else dict(raw=item.raw(500)))
            else:completed.append(item)
        out=dict(present=f is not None, current=value(f,'current'), progress_raw=value(f,'progress'), progress_days=value(f,'progress'), completed=completed,completed_count=len(completed), evidence='country/focus; progress is days of work done on the current focus (progress_raw and progress_days are the same saved number); shared-focus completions preserve country and focus IDs')
        game=getattr(self,'game',None)
        if f is not None and no_focus(out['current']):
            # NFocus.MAX_SAVED_FOCUS_PROGRESS: while no focus is selected, the game banks up to this many days for the next focus.
            cap=game.define_number('NFocus.MAX_SAVED_FOCUS_PROGRESS',10) if game is not None else 10
            saved=number(out['progress_days'])
            out['saved_progress_max_days']=cap
            note=f'No focus is selected. The game saves focus progress while none is selected, up to {cap:g} days, and puts it into the next focus'
            if saved is None:
                # No progress value in the save: how much is banked is unknown, not 0 days.
                out['current_note']=note+'. The save holds no progress value here, so how many days are saved now is unknown.'
            else:
                out['saved_progress_days']=min(saved,cap)
                out['current_note']=note+f': {min(saved,cap):g} of {cap:g} days are saved now, so no time is lost until {cap:g} are saved. progress_days here is that saved progress.'
        elif isinstance(out['current'],str) and game is not None:
            out['current_name']=game.name(out['current']) or out['current']
            rec=game.index()['focus'].get(out['current'])
            cost=number(rec['block'].get('cost')) if rec else None
            if cost is not None and number(out['progress_days']) is not None:
                out['days_total']=round(cost*game.focus_point_days());out['days_left']=max(0,round(out['days_total']-out['progress_days']))
        return out

    # The Research & Production slot holds designer ideas of these categories (Standard Oil).
    RP_CATEGORIES=('industrial_concern','materiel_manufacturer','tank_manufacturer','naval_manufacturer','aircraft_manufacturer')
    PP_MODIFIERS=('political_power_gain','political_power_factor','political_power_cost')

    def advisor_rows(self):
        """Every recruited character's advisor roles, by country, from the root character_manager:
        {tag: [dict(cid, token, saved_name, slot, idea_token, cost, traits)]}. cost is the saved political power price."""
        if getattr(self,'_advisor_rows',None) is None:
            out={}
            for _,group in named_children(self.root.block('character_manager')):
                for b in blocks(group,'character'):
                    tag=b.get('country');token=b.get('token') or b.get('template')
                    if not isinstance(tag,str) or not isinstance(token,str):continue
                    cid=identifier(b);sname=b.get('name') if isinstance(b.get('name'),str) else None
                    for a in blocks(b.block('advisors'),'advisor'):
                        out.setdefault(tag,[]).append(dict(cid=cid,token=token,saved_name=sname,slot=a.get('slot'),idea_token=a.get('idea_token') or token,cost=number(a.get('political_power')),
                                                           traits=[x for x in bare(a.block('traits')) if isinstance(x,str)]))
            self._advisor_rows=out
        return self._advisor_rows

    def appointed_advisors(self,c):
        """Hired advisors: country/characters/appointed_advisors = { { slot=… character={ id=… } } } as
        {character token: slot} and (character id, slot) pairs, plus the retired characters' tokens/ids.
        Appointed advisors are stored here rather than in politics/ideas.
        Returns None when the country has no characters block (unknown, not "nobody hired")."""
        cb=c.block('characters')
        if cb is None:return None
        tokens=self.character_tokens();hired={};hired_pairs=set()
        for group in cb.blocks('appointed_advisors'):
            for e in group.entries():
                b=e.value if isinstance(e.value,Block) else None
                cid=identifier(b.block('character')) if b is not None else None
                slot=b.get('slot') if b is not None else None
                if cid is not None and slot:hired_pairs.add((cid,slot))
                tok=tokens.get(cid) if cid is not None else None
                if tok:hired[tok]=slot
        retired_ids={identifier(b.block('character')) for b in cb.blocks('retired_character_status')}
        retired={tokens.get(cid) for cid in retired_ids if cid is not None}
        return dict(hired=hired,retired={t for t in retired if t},hired_pairs=hired_pairs,retired_ids={x for x in retired_ids if x is not None})

    def hired_advisor_rows(self,tag,c):
        # Advisor roles of the hired characters (appointed_advisors; an idea token among the ideas also counts).
        app=self.appointed_advisors(c) or dict(hired={},retired=set(),hired_pairs=set(),retired_ids=set())
        ideas=set(bare(child(c.block('politics'),'ideas')))
        pairs=app.get('hired_pairs') or ()
        return [r for r in self.advisor_rows().get(tag,[])
                if (r.get('cid') is not None and (r['cid'],r['slot']) in pairs)
                or (r.get('cid') is None and app['hired'].get(r['token'])==r['slot'])
                or r['idea_token'] in ideas]

    ADVISOR_COST_MODIFIERS={'political_advisor':'political_advisor_cost_factor','army_chief':'army_advisor_cost_factor',
                            'navy_chief':'navy_advisor_cost_factor','air_chief':'air_advisor_cost_factor'}

    def advisors(self,tag,c,limit=10):
        """Hired advisors per slot and the candidates the country has recruited, with their saved price,
        traits and whether they can be hired now (available/allowed from the game files, PP from the save)."""
        from .actions import MAX_FAILED,MAX_UNKNOWN,WORD,_context,_listed,_requirements,_rule_text
        from .triggers import combine_and,evaluate
        gd=self.game;p=self.politics(c);pp=number(p['political_power']);ideas=set(p['ideas_and_spirits'])
        rows=self.advisor_rows().get(tag,[])
        out=dict(political_power=pp,hired=[],candidates={},candidates_total={})
        # A character with two roles in one slot: the rows are told apart by the role's idea_token.
        roles_in_slot=Counter((r['token'],r['slot']) for r in rows)
        app=self.appointed_advisors(c);hired_rows={id(r) for r in self.hired_advisor_rows(tag,c)}
        retired=app['retired'] if app else set()
        retired_ids=app.get('retired_ids',set()) if app else set()
        ctx=_context(self,tag,c) if gd is not None else None
        chars=gd.index()['character'] if gd is not None else {}
        # The saved price is the base cost; per-slot cost modifiers scale it and the game floors the result.
        from .ingredients import lines_for
        slot_factor={}
        for slot,mk in self.ADVISOR_COST_MODIFIERS.items():
            slot_factor[slot]=round(sum(l['pct'] for l in lines_for(self,tag,c,mk,scale=1)[0]),4) if gd is not None else 0
        for r in rows:
            is_hired=id(r) in hired_rows
            is_retired=(r.get('cid') in retired_ids) if r.get('cid') is not None else (r['token'] in retired)
            name=self.character_display_name(r['token'],cid=r.get('cid'),idea_token=r.get('idea_token'),saved_name=r.get('saved_name'))
            f=slot_factor.get(r['slot']) or 0
            cost=r['cost'] if r['cost'] is None or not f else int(math.floor(r['cost']*(1+f)+1e-9))
            row=dict(key=r['token'],name=name or r['token'],slot=r['slot'],cost=cost)
            if f and r['cost'] is not None:row.update(base_cost=r['cost'],cost_factor=f)
            r=dict(r,cost=cost)
            if roles_in_slot[(r['token'],r['slot'])]>1:row['idea_token']=r['idea_token']
            _listed(row,'traits',[(gd.name(t) if gd is not None else None) or t for t in r['traits']],4)
            if is_hired:
                out['hired'].append(row);continue
            if is_retired:continue
            rec=chars.get(r['token']);adv=None
            if rec is not None:
                # The saved role's own definition (same idea_token); the first block of the slot only when none has that token.
                in_slot=[a for a in rec['block'].blocks('advisor') if a.get('slot')==r['slot']]
                adv=next((a for a in in_slot if a.get('idea_token')==r['idea_token']),in_slot[0] if in_slot else None)
            if ctx is None or adv is None:
                row['ready']='unknown';row['unknown']=['definition not in the installed game files' if gd is not None else 'game files not found']
            else:
                # visible decides whether the game lists the advisor at all, as for decisions and laws.
                shown=evaluate(adv.block('visible'),ctx)
                if shown is False:continue
                if shown is None:row['visible']='unknown'
                reqs=_requirements(adv.block('allowed'),ctx,keep_from=True)+_requirements(adv.block('available'),ctx,keep_from=True)
                results=[x for _,x in reqs]
                if r['cost'] is not None:results.append(None if pp is None else pp>=r['cost'])
                ready=combine_and(results)
                if ready is False and any(x is False for e,x in reqs if e is not None and (e.key or '') in ('original_tag','tag')):continue
                row['ready']=WORD[ready]
                failed=[_rule_text(e) for e,x in reqs if x is False]
                if r['cost'] is not None and pp is not None and pp<r['cost']:failed.append(f'political power {round(pp,1)} < {r["cost"]}')
                _listed(row,'failed',failed,MAX_FAILED)
                unknown=[_rule_text(e) for e,x in reqs if x is None]
                # An "unknown" always names what could not be checked, also when that is the political power itself.
                if r['cost'] is not None and pp is None:unknown.append('political power not readable in the save')
                _listed(row,'unknown',unknown,MAX_UNKNOWN)
            out['candidates'].setdefault(r['slot'],[]).append(row)
        order={'yes':0,'unknown':1,'no':2}
        for slot,items in out['candidates'].items():
            items.sort(key=lambda x:(order.get(x.get('ready'),1),x['cost'] if x['cost'] is not None else 1e9,x['key']))
            out['candidates_total'][slot]=len(items)
            out['candidates'][slot]=items[:limit]
            # candidates.<slot> stays a plain list; a cut one is reported in the shape every cut list has.
            if len(items)>limit:out.setdefault('candidates_cut',{})[slot]=dict(total=len(items),returned=limit,truncated=True)
        # Research & Production: designer ideas held now (their own category, not characters).
        if gd is not None:
            held=[dict(key=i,name=gd.name(i) or i,category=gd.index()['idea'][i].get('category')) for i in sorted(x for x in ideas if isinstance(x,str)) if gd.index()['idea'].get(i,{}).get('category') in self.RP_CATEGORIES]
            if held:out['research_and_production']=held
            # Held sources whose advisor cost factor the save does not hold: the prices above leave them out.
            unread=list(dict.fromkeys(x for mk in self.ADVISOR_COST_MODIFIERS.values() for x in lines_for(self,tag,c,mk,scale=1)[1]))
            if unread:out['cost_factor_not_counted']=unread
            out['slots_in_menu']={k:gd.define_number(f'NCharacter.{d}') for k,d in (('political_advisor','POLITICAL_ADVISOR_SLOTS_IN_MENU'),('high_command','OFFICER_CORP_HIGH_COMMAND_SLOTS_IN_MENU')) if gd.define_number(f'NCharacter.{d}') is not None}
        if app is not None and rows:out['hired_count']=len(out['hired'])
        if not rows:out['note']='No recruited advisor of this country is in the save (character_manager), so hired advisors and candidates are unknown here, not none.'
        out['evidence']=('Characters from the save\'s character_manager (slot, price as political_power, traits); hired = listed in the country\'s characters/appointed_advisors. Retired characters are left out. '
                         'ready checks visible/allowed/available from common/characters (and history/general templates) and the saved political power; "unknown" must be read in game. '
                         'A candidate whose visible rule fails is left out; visible "unknown" means the game may not list the advisor. '
                         'Prices are scaled by political_advisor_cost_factor and, for the three chiefs, army/navy/air_advisor_cost_factor; other cost modifiers and other slots are not applied. '
                         'A character hired in one role can still be listed as a candidate for another role: whether the game allows both is not checked. '
                         'candidates_total counts every candidate of a slot; candidates_cut names the slots whose list was cut to the limit. '
                         'Candidates the game would show only after an event or focus recruits them are not in the save yet.')
        return out

    STABILITY_EFFECT_NAMES={'political_power_factor':'Political Power gain','industrial_capacity_factory':'Factory output',
                            'industrial_capacity_dockyard':'Dockyard output','consumer_goods_factor':'Consumer goods factories factor'}

    WAR_SUPPORT_PENALTY_NAMES={'heroes_dying_war_support_penalty':'Combat Casualties','bombing_war_support_penalty':'Strategic Bombing',
                               'convoys_war_support_penalty':'Convoys Raided','convoys_being_raided_war_support_penalty':'Convoys Raided'}
    WAR_SUPPORT_EFFECT_NAMES={'mobilization_speed':'Mobilization speed','surrender_limit':'Surrender limit','command_power_gain_mult':'Daily command power gain multiplier',
                              'army_core_attack_factor':'Attack on core territory','army_core_defence_factor':'Defence on core territory'}

    def war_support_modifiers(self,pct,at_war=False):
        """What the game lists under "Effects from our current War Support": war_support_good/bad_modifier scaled linearly from
        50 %, and "Effects While At War" (war_support_during_war x (1 - war support))."""
        gd=self.game
        if gd is None or pct is None:return None
        out=[]
        if pct!=50:
            block=gd.static_modifiers().get('war_support_good_modifier' if pct>50 else 'war_support_bad_modifier');scale=abs(pct-50)/50
            for k,v in (block.scalars().items() if block is not None else []):
                if number(v) is not None:out.append(dict(modifier=k,name=self.WAR_SUPPORT_EFFECT_NAMES.get(k,k),pct=round(v*scale*100,2)))
        if at_war:
            wd=gd.static_modifiers().get('war_support_during_war')
            for k,v in (wd.scalars().items() if wd is not None else []):
                if number(v) is not None:out.append(dict(modifier=k,name='Stability (while at war)' if k=='stability_factor' else k,pct=round(v*(1-pct/100)*100,2),while_at_war=True))
        return out or None

    def stability_modifiers(self,pct):
        """What the game lists under "Effects from our current Stability", from the files: the stability_good/bad static
        modifier scaled linearly from 50 % and the resistance target from NResistance.RESISTANCE_TARGET_MODIFIER_PER_STABILITY_LOSS.
        The game scales the static modifier linearly from 50 % and rounds displayed tooltip values down."""
        gd=self.game
        if gd is None or pct is None:return None
        out=[]
        if pct!=50:
            key='stability_good_modifier' if pct>50 else 'stability_bad_modifier'
            block=gd.static_modifiers().get(key);scale=abs(pct-50)/50
            for k,v in (block.scalars().items() if block is not None else []):
                if number(v) is not None:out.append(dict(modifier=k,name=self.STABILITY_EFFECT_NAMES.get(k,k),pct=round(v*scale*100,2)))
        per=gd.define_number('NResistance.RESISTANCE_TARGET_MODIFIER_PER_STABILITY_LOSS')
        if per:out.append(dict(modifier='resistance_target',name='Resistance target in occupied territories',pct=round(per*(100-pct),2)))
        return out or None

    def stability_effect(self,tag,c):
        """The engine's stability modifier at the estimated stability: stability_good_modifier above 50 %,
        stability_bad_modifier below, scaled linearly (full effect at 100 % or 0 %)."""
        gd=self.game
        if gd is None:return None
        est=self.support_estimates(tag,c).get('stability_estimate') if tag else None
        pct=est.get('estimated_pct') if est else None
        if pct is None:
            base=number(c.get('stability'))
            if base is None:return None
            pct=round(base*100,2)
        if pct==50:return None
        key='stability_good_modifier' if pct>50 else 'stability_bad_modifier'
        scale=self.divided(abs(pct-50),50)
        block=gd.static_modifiers().get(key)
        if block is None or scale is None:return None
        mods={k:v*scale for k,v in block.scalars().items() if number(v) is not None}
        return dict(static_modifier=key,stability_pct=pct,scale=round(scale,4),modifiers=mods,estimated=bool(est))

    def political_power(self,tag,c,limit=10):
        """Daily political power as far as the game files and the save allow: base, every idea,
        advisor trait, running decision and engine modifier that changes it, and the total they give.
        Not counted sources are named instead of being taken as zero."""
        gd=self.game;p=self.politics(c);pp=number(p['political_power'])
        out=dict(political_power=pp)
        if gd is None:
            out['note']='Game files not found: the daily gain cannot be computed.';return out
        lines=[]
        def take(source,key,block,name=None,certain=True):
            if block is None:return
            for mk in self.PP_MODIFIERS:
                v=number(block.get(mk))
                if v:
                    row=dict(source=source,key=key,name=name or gd.name(key) or key,modifier=mk,value=v)
                    if not certain:row['certain']=False
                    lines.append(row)
        base=gd.define_number('NPolitics.BASE_POLITICAL_POWER_INCREASE')
        from .ingredients import held_sources,has_key,unread_notes
        held,detected=held_sources(self,tag,c);unsettled=unread_notes(self,tag,c,self.PP_MODIFIERS)
        for src in held:
            for mk in self.PP_MODIFIERS:
                v=src['values'].get(mk)
                # The same label the stability and war support lines give a held source (advisor_trait, country_leader_trait).
                if v:lines.append(dict(source=src['source'].replace(' ','_'),key=src['key'],name=src['name'],modifier=mk,value=v))
                if mk in src['unsettled']:unsettled.append(f"{src['name']} ({src['source']}: value not in the save)")
        for d in detected:
            if any(has_key(d['block'],mk) for mk in self.PP_MODIFIERS):unsettled.append(f"{d['name']} ({d['source']}: scales with progress the save does not hold)")
        eff=self.stability_effect(tag,c)
        if eff is not None:
            for mk in self.PP_MODIFIERS:
                v=number(eff['modifiers'].get(mk))
                if v:lines.append(dict(source='stability',key=eff['static_modifier'],name=f"Stability ({eff['stability_pct']} %)",modifier=mk,value=round(v,4)))
        focus=self.focus(c)
        if focus['present'] and not no_focus(focus['current']):
            # Active focuses apply the gain_focus static modifier (-1.00 PP/day by default) while running.
            take('focus in progress','gain_focus',gd.static_modifiers().get('gain_focus'),name=gd.name(focus['current']) or focus['current'],certain=False)
        # A design team (military industrial organisation) on a running research costs
        # NIndustrialOrganisation.ASSIGN_DESIGN_TEAM_PP_COST_PER_DAY (0.1) a day each (or the MIO's saved
        # research_assign_cost), scaled by military_industrial_organization_design_team_assign_cost from the MIO's
        # unlocked traits, initial trait, attached policy and country modifiers (e.g. Gun Mass Production -15 % -> 0.085).
        per_team=gd.define_number('NIndustrialOrganisation.ASSIGN_DESIGN_TEAM_PP_COST_PER_DAY',0.1)
        tech=c.block('technology')
        if per_team and tech is not None and tech.block('slots') is not None:
            teams=Counter()
            for e in tech.block('slots').entries():
                rec=child(tech.block('technologies'),e.key)
                team=rec.get('locked_design_team') if rec is not None else None
                if isinstance(team,str) and team not in ('','none'):teams[team]+=1
            country_mio_mod=sum(src['values'].get('military_industrial_organization_design_team_assign_cost',0.0) for src in held)
            mios_block=child(c.block('production'),'industrial_organisations')
            for team,n in teams.items():
                mb=mios_block.block(team) if mios_block is not None else None
                saved_cost=number(mb.get('research_assign_cost')) if mb is not None else None
                base_team=saved_cost if saved_cost is not None else per_team
                unlocked=[u.get('trait') for u in mb.blocks('unlocked') if isinstance(u.get('trait'),str)] if mb is not None else []
                policy=(mb.get('attached_policy') or mb.get('policy')) if mb is not None else None
                assign_mod=country_mio_mod+gd.mio_assign_cost_modifier(team,unlocked,policy=policy)
                unit_cost=base_team*max(0.0,1.0+assign_mod)
                val=round(unit_cost*n,4)
                if val>0:
                    row=dict(source='design team in research',key=team,name=self.mio_name(team),modifier='political_power_cost',value=val,research_count=n)
                    if assign_mod:row['assign_cost_modifier']=round(assign_mod,4)
                    lines.append(row)
        gain=sum(l['value'] for l in lines if l['modifier']=='political_power_gain')
        factor=sum(l['value'] for l in lines if l['modifier']=='political_power_factor')
        cost=sum(l['value'] for l in lines if l['modifier']=='political_power_cost')
        out['base']=base;cap=max(limit,20);out['lines']=lines
        if len(lines)>cap:
            # The estimate counts every line. When the list is cut the largest lines are kept and the rest
            # is summed per modifier, so the rows shown plus lines_not_shown still give daily_estimate.
            kept={id(l) for l in sorted(lines,key=lambda l:-abs(l['value']))[:cap]}
            out['lines']=[l for l in lines if id(l) in kept];rest=Counter()
            for l in lines:
                if id(l) not in kept:rest[l['modifier']]+=l['value']
            out.update(lines_total=len(lines),lines_returned=cap,lines_truncated=True,lines_not_shown={k:round(v,4) for k,v in rest.items()})
        if base is not None:out['daily_estimate']=round((base+gain)*(1+factor)-cost,3)
        out['formula']='(base + political_power_gain) x (1 + political_power_factor) - political_power_cost; costs are not scaled by the factor.'
        out['complete']=False
        out['not_counted']=list(dict.fromkeys(unsettled))   # a source with two unread values is named once
        out['sources_read']=self.SOURCES_READ+('stability (static modifier)','focus in progress','design teams on running research')
        out['evidence']='Base from NPolitics.BASE_POLITICAL_POWER_INCREASE; lines from common/ideas, common/country_leader, common/decisions and common/modifiers for what the save shows as held or running. Compare with the in-game Political Power tooltip; a gap is one of not_counted.'
        return out

    def special_projects(self,tag,c,limit=10):
        """Special projects (facilities, 1.19): every project in the country's pool with status
        (not_started, in_progress, completed), prototype progress, the facility running it, and for
        the ones not started whether they can start (parents completed, allowed/available)."""
        from .actions import MAX_FAILED,MAX_UNKNOWN,WORD,_context,_listed,_rule_text,_requirements
        from .triggers import combine_and
        ps=c.block('program_status')
        if ps is None:
            return dict(present=False,note='The save has no program_status for this country, so its special projects are unknown here, not none.')
        gd=self.game;defs=gd.index()['special_project'] if gd is not None else {}
        pool=child(child(ps,'project_pool'),'project')
        # Without the pool block nothing says which projects the country has: counts of 0 would be a guess.
        pool_saved=pool is not None
        m=getattr(self,'map',None)
        where={}
        for prog in ps.blocks('program'):
            prov=number(prog.get('province'));sid=m.state_of.get(prov) if m is not None and getattr(m,'available',False) and prov is not None else None
            fac=dict(facility=prog.get('building'),province=prov)
            if sid is not None:fac['state']=self.state_label(sid)
            if isinstance(prog.get('project'),str):where[prog.get('project')]=fac
            else:where.setdefault(None,[]).append(fac)
        status={}
        for key,b in named_children(pool):
            status[key]='completed' if b.get('completed')=='yes' else ('in_progress' if b.get('start')=='yes' or key in where else 'not_started')
        ctx=_context(self,tag,c) if gd is not None else None
        rows=[]
        for key,b in named_children(pool):
            rec=defs.get(key,{})
            names=rec.get('country_names') or {}
            row=dict(key=key,name=names.get(tag) or (gd.display_name('special_project',key,rec) if gd is not None else None) or key,status=status[key])
            if rec.get('specialization'):row['specialization']=rec['specialization']
            proto=child(b.block('progress'),'prototype_state')
            if status[key]=='in_progress':
                n=number(value(proto,'project_progress'))
                if n is not None:row['progress_pct']=n
                if number(value(proto,'iterations')) is not None:row['iterations']=number(value(proto,'iterations'))
                if key in where:row.update(where[key])
            elif status[key]=='not_started' and rec.get('block') is not None and ctx is not None:
                parents=rec.get('parents') or []
                missing=[x for x in parents if status.get(x)!='completed']
                reqs=_requirements(rec['block'].block('allowed'),ctx,keep_from=True)
                # available is in project scope with FROM = the country: only its FROM parts are read.
                av=rec['block'].block('available')
                for e in (av.entries() if av is not None else []):
                    if e.key=='FROM' and isinstance(e.value,Block):reqs+=_requirements(e.value,ctx,keep_from=True)
                    elif e.key:reqs.append((e,None))
                results=[x for _,x in reqs]+([False] if missing else [])
                row['can_start']=WORD[combine_and(results)]
                bc=rec['block'].block('breakthrough_cost')
                if bc is not None and bc.scalars():row['breakthrough_cost']={k:v for k,v in bc.scalars().items()}
                failed=[f'needs completed project {gd.display_name("special_project",x,defs.get(x,{})) or x}' for x in missing]+[_rule_text(e) for e,x in reqs if x is False]
                _listed(row,'failed',failed,MAX_FAILED)
                _listed(row,'unknown',[_rule_text(e) for e,x in reqs if x is None],MAX_UNKNOWN)
            rows.append(row)
        order={'in_progress':0,'not_started':1,'completed':2};start={'yes':0,'unknown':1,'no':2}
        rows.sort(key=lambda r:(order[r['status']],start.get(r.get('can_start'),3),r['key']))
        counts={k:sum(1 for r in rows if r['status']==k) for k in order}
        # Per specialization: not_started corresponds to the in-game "Available Projects" column.
        spec={};judged=Counter()
        for r in rows:
            name=r.get('specialization') or 'unknown'
            sp=spec.setdefault(name,dict(total=0,not_started=0,in_progress=0,completed=0,can_start_now=0))
            sp['total']+=1;sp[r['status']]+=1
            if r.get('can_start')=='yes':sp['can_start_now']+=1
            if 'can_start' in r:judged[name]+=1
        for name,sp in spec.items():
            # can_start exists only for projects the installed game defines. Where none of the waiting
            # projects was judged the count is unknown and left out; where some were, the rest is counted.
            if sp['not_started'] and not judged[name]:del sp['can_start_now']
            elif judged[name]<sp['not_started']:sp['can_start_not_evaluated']=sp['not_started']-judged[name]
        out=dict(counts=counts if pool_saved else None,by_specialization=spec,projects=dict(items=rows[:limit],total=len(rows),returned=min(limit,len(rows)),truncated=len(rows)>limit))
        if not pool_saved:out['note']='The save has program_status but no project_pool/project block for this country, so which projects it has is unknown here, not none.'
        if where.get(None):out['idle_facilities']=where[None]
        bt=ps.block('breakthrough')
        if bt is not None:
            out['breakthrough_raw']={k:number(v) for k,v in bt.scalars().items() if number(v) is not None}
            # 10000 raw units equal one breakthrough point (fractional remainder is progress toward the next point).
            out['breakthrough_points']={k:round(v/10000,2) for k,v in out['breakthrough_raw'].items()}
        res=child(child(ps,'project_pool'),'resources')
        if res is not None:
            out['project_resources']={k:number(v) for k,v in res.scalars().items() if number(v) is not None}
            out['project_resources_note']=('Resources the running projects use now (the facility card\'s "Resource usage"; e.g. steel), '
                                           'not a stockpile. For what the country has, use hoi4_get_resources.')
        if gd is not None and pool_saved:
            absent=sorted(set(defs)-{k for k,_ in named_children(pool)})
            if absent:out['not_in_pool']=dict(total=len(absent),items=absent[:5],note='Defined in the game but not in this country\'s project pool (usually DLC or allowed not met).')
        # The sentence about can_start is only true when the game files were there to judge with.
        can_start_text=('can_start checks parent projects, allowed and the country part of available; it does not check breakthrough points, resources or a free facility. '
                        'by_specialization.can_start_now counts the projects judged yes (can_start_not_evaluated = waiting projects the installed game does not define). ' if ctx is not None else
                        'can_start and can_start_now need the installed game files and are left out (unknown, not zero). ')
        out['evidence']=('country/program_status: project_pool (start, completed, prototype progress), program (facility building and province per project), breakthrough; '
                         'definitions and country names from common/special_projects/projects. progress_pct is the saved prototype project_progress, passed on as saved '
                         '(whether the save holds 0-1 or 0-100 is not verified; compare with the facility card). '
                         +can_start_text+
                         'breakthrough_points = breakthrough_raw / 10000; a project\'s breakthrough_cost is in those points.')
        return out

    def variables(self,tag,c,limit=10):
        """The country's numeric script variables as saved (Congress seats, counters, mechanic values);
        array elements (name^index) are left out."""
        v=self.country_variables(c)
        if v is None:return dict(present=False,note='The save has no variables block for this country.')
        items=sorted((k,x) for k,x in v.items() if '^' not in k)
        # What the list leaves out is counted, so total is not read as every saved entry.
        saved=[e for e in c.block('variables').entries() if e.key]
        arrays=sum(1 for e in saved if '^' in e.key)
        out=dict(items=dict(items[:limit]),total=len(items),returned=min(limit,len(items)),truncated=len(items)>limit,
                 array_elements_omitted=arrays or None,non_numeric_omitted=(len(saved)-arrays-sum(1 for k in v if '^' not in k)) or None,
                 evidence='country/variables; names are the game\'s own script variables, in alphabetical order. total counts the numeric variables only: array elements (name^index) and '
                          'non-numeric values are left out and counted in array_elements_omitted and non_numeric_omitted. Find what reads one with hoi4_lookup_game_data(query=<variable name>, match="text"); kind="scripted_trigger" or "scripted_effect" narrows it. Without match="text" only definition names are searched.')
        if out['truncated'] or arrays or out['non_numeric_omitted']:
            # limit stops at 200 and this section has no filter, so the raw block is the way to the rest.
            out['more']='For a variable that is not listed, use hoi4_search_save(section="variables", query="<name>") or page the raw block with hoi4_inspect_country_section(section="variables").'
        return out

    def relation_index(self):
        """Puppet pairs and war relations of every country, read once per save.

        A relation is saved once, in the block of the country listed as `first`
        (the overlord, or the country that opened the war), so the other party's
        own block does not mention it. Returns (puppets, wars): puppets maps
        (overlord, subject) to one record, filled from every place the pair is
        saved; wars lists (owner tag, relation key, war_relation block)."""
        cached=getattr(self,'_relation_index',None)
        if cached is not None:return cached
        puppets={};wars=[]
        def puppet(p):
            a,b=p.get('first'),p.get('second')
            rec=puppets.setdefault((a,b),dict(overlord=a,subject=b,autonomy_state=None,freedom_level=None,start_date=None))
            # Some layouts repeat a pair with less detail: one record per pair, first known value kept.
            for k,v in (('autonomy_state',p.get('autonomy_state')),('freedom_level',p.get('freedom_level',p.get('value'))),('start_date',p.get('start_date'))):
                if rec[k] is None and v is not None:rec[k]=v
        for owner,c in named_children(self.root.block('countries')):
            dip=c.block('diplomacy')
            for p in blocks(dip,'puppet'):puppet(p)
            for other,r in named_children(child(dip,'active_relations')):
                for p in r.blocks('puppet'):puppet(p)
                for w in r.blocks('war_relation'):wars.append((owner,other,w))
        for p in blocks(self.root.block('diplomacy'),'puppet'):puppet(p)
        # The subject's own diplomacy/autonomy_state holds the current level; the puppet record
        # can retain the initial level the relation started with.
        for (a,b),rec in puppets.items():
            auto=self.autonomy(b)
            if auto and auto.get('current'):
                if rec['autonomy_state'] and rec['autonomy_state']!=auto['current']:rec['autonomy_state_in_relation']=rec['autonomy_state']
                rec['autonomy_state']=auto['current'];rec['autonomy']=auto
        self._relation_index=(puppets,wars)
        return self._relation_index

    def diplomacy(self,tag,c,limit=None):
        """Subjects, overlords, war relations, wargoals, faction and guarantees of one country.

        Without `limit` every subject and overlord row comes back in full, for the callers that
        walk them all. With `limit` (the country-details section) the two lists are cut to it,
        marked with <list>_total/_returned/_truncated, and the constant autonomy legends are
        stated once for the section instead of once per subject."""
        puppets,saved_wars=self.relation_index()
        # Copies: callers add their own keys to these rows.
        pairs=[dict(p) for p in puppets.values() if tag in (p['overlord'],p['subject'])]
        wars=[];seen=set()
        # The country's own block first (every record as saved, the opponent being the
        # relation's key), then the wars other countries saved with this country as an endpoint.
        for own in (True,False):
            for owner,other,w in saved_wars:
                if (owner==tag)!=own:continue
                a,b=w.get('first'),w.get('second');key=(a,b,w.get('start_date'))
                if not own and (not isinstance(a,str) or not isinstance(b,str) or tag not in (a,b) or key in seen):continue
                seen.add(key)
                wars.append(keyed('opponent',other if own else (b if a==tag else a),w.scalars()))
        for p in pairs:p['name']=self.country_name(p['subject'] if p['overlord']==tag else p['overlord'])
        faction=self.faction_of(tag) if limit is None else self.faction_of(tag,limit)
        out=dict(subjects=[p for p in pairs if p['overlord']==tag],overlords=[p for p in pairs if p['subject']==tag],war_relations=wars,wargoals=self.country_wargoals(tag,c),active_justifications=[p.scalars() for p in blocks(c.block('diplomacy'),'timed_wargoal')] if c.block('diplomacy') is not None else None,layout_present=c.block('diplomacy') is not None,evidence='puppet and war_relation records under diplomacy/active_relations of every country (a relation is saved once, by the overlord or by the country listed first) plus direct/root diplomacy; bilateral war relations are not grouped wars',faction=faction,in_faction=faction is not None,guarantees=self.guarantees(tag))
        if limit is None:return out
        legends={}
        for key in ('subjects','overlords'):
            rows=out[key]
            for p in rows:
                auto=p.get('autonomy')
                if isinstance(auto,dict):
                    for k in ('note','effects_note'):
                        if k in auto:legends.setdefault('autonomy_'+k,auto[k])
                    # A new dict on the row's copy: the relation index keeps the full record for hoi4_get_subjects.
                    p['autonomy']={k:v for k,v in auto.items() if k not in ('note','effects_note')}
            if len(rows)>limit:
                out[key]=rows[:limit];out.update({key+'_total':len(rows),key+'_returned':limit,key+'_truncated':True})
        out.update(legends)
        out['evidence']+=('. subjects and overlords follow limit (subjects_total / overlords_total when rows were cut; hoi4_get_subjects lists the subjects with their strength). '
                          'autonomy_note and autonomy_effects_note explain the autonomy fields of every row. faction.leader is the first saved member of the faction block; '
                          'faction.members shows at least 15 members and follows limit above that (members_total when cut)')
        return out

    def mio_name(self,key):
        """In-game name of a military industrial organisation: its key, or the key without _organization."""
        gd=self.game
        if gd is None:return key
        # The key's own text, else its `name = LOC_KEY`.
        rec=gd.index()['game_definition'].get(key)
        own=rec['block'].get('name') if rec is not None and rec.get('block') is not None else None
        text=gd.name(key) or (gd.name(own) if isinstance(own,str) else None) or (gd.name(key[:-len('_organization')]) if key.endswith('_organization') else None)
        if not text:return key
        # A text can hold references to other localisation keys ($key$).
        return re.sub(r'\$([A-Za-z0-9_.\-]+)\$',lambda m:gd.name(m.group(1)) or m.group(0),text)

    def faction_of(self,tag,limit=15):
        """The faction the country is in, as the save holds it: name as in hoi4_get_world_overview,
        leader (the first saved member; no leader key is read), ideology and members. At least 15
        members are listed, more when `limit` is higher; a cut is marked. None when it is in no faction."""
        for b in self.root.blocks('faction')+blocks(self.root.block('factions'),'faction'):
            members=[str(x) for x in bare(b.block('members'))]
            if tag in members:
                cap=max(limit,15)
                out=dict(name=faction_label(b),leader=members[0],leader_name=self.country_name(members[0]),leader_basis='first saved member',ideology=b.get('ideology'),
                         members_count=len(members),members=[dict(tag=m,name=self.country_name(m)) for m in members[:cap]])
                if len(members)>cap:out.update(members_total=len(members),members_returned=cap,members_truncated=True)
                return out
        return None

    def guarantees(self,tag):
        """Guarantees of independence the save holds (diplomacy/active_relations/<other>/guarantee = { first second
        start_date }: first guarantees second): given by the country and received by it."""
        seen=set();given=[];received=[]
        for _,oc in named_children(self.root.block('countries')):
            for _,rel in named_children(child(oc.block('diplomacy'),'active_relations')):
                for g in rel.blocks('guarantee'):
                    a,b=g.get('first'),g.get('second')
                    if tag not in (a,b) or (a,b) in seen:continue
                    seen.add((a,b))
                    row=dict(tag=b if a==tag else a,since=g.get('start_date'))
                    row['name']=self.country_name(row['tag'])
                    (given if a==tag else received).append(row)
        return dict(given=given,received=received,given_count=len(given),received_count=len(received))

    def opinions(self,tag,c,limit=15):
        """Opinions between this country and others, as the save holds them: diplomacy/active_relations/<other>/cached_sum
        (the opinion the record's owner has of the other). Overlord, subjects and faction members
        always, then the strongest opinions."""
        countries=self.root.block('countries')
        mine={k:number(b.get('cached_sum')) for k,b in named_children(child(c.block('diplomacy'),'active_relations'))}
        rows=[]
        for other,oc in named_children(countries):
            if other==tag:continue
            rel=child(child(oc.block('diplomacy'),'active_relations'),tag)
            theirs=number(rel.get('cached_sum')) if rel is not None else None
            ours=mine.get(other)
            if theirs is None and ours is None:continue
            row=dict(tag=other,name=self.country_name(other),their_opinion_of_us=theirs,our_opinion_of_them=ours)
            if rel is not None:
                mods=[dict(modifier=o.get('modifier'),value=number(o.get('value'))) for o in rel.blocks('opinion') if o.get('modifier')]
                # The five that move the opinion most, not the first five saved; a stable sort keeps saved order among equals.
                mods.sort(key=lambda x:-abs(x['value'] or 0))
                if mods:row['their_modifiers']=mods[:5]
                if len(mods)>5:row.update(their_modifiers_total=len(mods),their_modifiers_returned=5,their_modifiers_truncated=True)
            rows.append(row)
        dip=self.diplomacy(tag,c);key={p['overlord'] for p in dip['overlords']}|{p['subject'] for p in dip['subjects']}|set(self.allies_of(tag))
        rows.sort(key=lambda r:(r['tag'] not in key,-max(abs(r['their_opinion_of_us'] or 0),abs(r['our_opinion_of_them'] or 0))))
        return dict(**bounded(rows,limit),evidence='diplomacy/active_relations/<country>/cached_sum of each side; rows: overlord, subjects and faction members first, then the strongest opinions. '
                    'their_modifiers = the saved opinion modifiers (improve_relation and others), the five largest by absolute value, with their_modifiers_total when more are saved')

    def research(self,c,limit):
        technology=c.block('technology')
        tech_container=child(technology,'technologies')
        if tech_container is None:tech_container=technology
        techs = [dict(id=k,level=b.get('level'),research_points=b.get('research_points')) for k,b in named_children(tech_container) if number(b.get('level')) is not None and b.get('level')>0]
        status = child(technology,'slots')
        if status is None:status=first_block(c,'research','research_status')
        slots = [keyed('key',k,b.scalars()) for k,b in named_children(status)]
        return dict(research_slots=c.get('research_slot',c.get('research_slots')), researched_tech_count=len(techs) if c.block('technology') is not None else None, technologies=bounded(techs,limit), active_research=bounded(slots,limit), active_layout_present=status is not None, evidence='technology/technologies (or technology) children with positive level; technology/slots (or research / research_status) child scalars')

    def army(self,c,limit,tag=None):
        units=c.block('units')
        divisions=[]
        templates=self.templates()
        for b in blocks(units,'division'):
            tid=identifier(b.block('division_template_id'))
            divisions.append(dict(name=b.get('name'),id=identifier(b),template_id=tid,template_name=templates.get(tid,{}).get('name'),location=b.get('location'),strength_raw=b.get('strength'),organisation_raw=b.get('organisation',b.get('organization'))))
        # A division without a template reference is counted apart: str(None) would read as a template id.
        counts=Counter(str(x['template_id']) for x in divisions if x['template_id'] is not None)
        untemplated=sum(1 for x in divisions if x['template_id'] is None)
        # The same count by what the player sees: the template's saved name.
        by_name=Counter(x['template_name'] or (f"template {x['template_id']} (not in the save's template list)" if x['template_id'] is not None else 'no template reference') for x in divisions)
        dep=c.block('deployment')
        training=[]
        for conveyor in blocks(dep,'military_deployment_conveyor'):
            lines=blocks(conveyor,'military_deployment_line')
            training.append(dict(name=conveyor.get('name'),divisions_count=len(lines),progress_percent=[ratio(value(x.block('military_deployment'),'training',x.get('training')),value(x.block('military_deployment'),'max_training',x.get('max_training')),100) for x in lines]))
        modifiers=child(dep,'unit_modifiers')
        doctrine_ids=[x for x in modifiers.values('id') if not isinstance(x,Block)] if modifiers is not None else []
        doctrine_ids.extend(b.get('id') for _,b in named_children(modifiers) if b.get('id') is not None)
        out=dict(layout_present=units is not None,total_fielded_divisions=len(divisions) if units is not None else None,fielded_by_template_id=dict(counts),fielded_by_template_name=dict(by_name.most_common()),divisions_without_template=untemplated or None,unresolved_template_ids=sorted({str(x['template_id']) for x in divisions if x['template_id'] is not None and x['template_id'] not in templates}),divisions=bounded(divisions,limit),divisions_in_training=bounded(training,limit),saved_doctrine_modifier_ids=doctrine_ids,evidence='country/units/division; all direct division blocks counted even when a template reference is missing (divisions_without_template; they are in total_fielded_divisions and under "no template reference" in fielded_by_template_name, not in fielded_by_template_id); fielded_by_template_name counts the same divisions by the template\'s saved name; deployment/unit_modifiers IDs retained where present; commanders (when character_manager is in the save) lists field marshals and generals with assigned_to from theatres, each list cut to limit with <list>_total/_returned/_truncated when rows were left out')
        if tag is not None:
            ul=self.unit_leaders(tag,c)
            if ul is not None:
                land=[r for r in ul['roster'] if r['role'] in ('field_marshal','corps_commander') and not r.get('retired')]
                hidden=[r for r in land if r.get('visible')=='no' or r.get('in_roster') is False]
                active=[r for r in land if r not in hidden]
                def fmt(r):
                    row=dict(name=r['name'],key=r['key'],role=r['role'],skill=r['skill'],attack=r['attack'],defense=r['defense'],planning=r['planning'],logistics=r['logistics'],assigned=r['assigned'])
                    if r.get('assigned_to'):row['assigned_to']=r['assigned_to']
                    if r.get('trait_names'):row['traits']=r['trait_names']
                    if r.get('promoted_from_unit'):row['promoted_from_unit']=True
                    if r.get('visible') not in (None,'yes'):row['visible']=r['visible']
                    return row
                fms=sorted([r for r in active if r['role']=='field_marshal'],key=lambda r:(not r['assigned'],-(r['skill'] or 0),r['name'] or ''))
                gens=sorted([r for r in active if r['role']=='corps_commander'],key=lambda r:(not r['assigned'],-(r['skill'] or 0),r['name'] or ''))
                cmd=dict(assigned_count=sum(1 for r in active if r['assigned']),unassigned_count=sum(1 for r in active if not r['assigned']),field_marshals=[fmt(r) for r in fms[:limit]],generals=[fmt(r) for r in gens[:limit]],generals_total=len(gens))
                if len(fms)>limit:cmd.update(field_marshals_total=len(fms),field_marshals_returned=limit,field_marshals_truncated=True)
                if len(gens)>limit:cmd.update(generals_returned=limit,generals_truncated=True)
                if hidden:cmd['hidden_or_unavailable_count']=len(hidden)
                cmd['note']='assigned_to names the army or army group commanded now; assigned false means the officer is in the pool and leads no army.'
                out['commanders']=cmd
        return out

    def country_templates(self,c,limit):
        found=[]
        # Walk only likely reference holders, not raw regex over arbitrary strings.
        def visit(b,depth=0):
            if depth>12:return
            for key,sub in b.children():
                if key=='division_template_id':
                    tid=identifier(sub)
                    if tid is not None and tid not in found:found.append(tid)
                elif key in ('units','division','deployment','military_deployment_conveyor','military_deployment_line','military_deployment','occupation_status'):
                    visit(sub,depth+1)
        visit(c)
        templates=self.templates()
        out=dict(**bounded([templates[tid] for tid in found if tid in templates],limit), unresolved_ids=[x for x in found if x not in templates], scope='templates referenced by this country; unreferenced available templates may not be represented')
        # How many of the country's fielded divisions use each template (0 = referenced only by training or garrison orders).
        # Without a units block the count is unknown and left out.
        if c.block('units') is not None:
            fielded=Counter(identifier(d.block('division_template_id')) for d in blocks(c.block('units'),'division') if d.block('division_template_id') is not None)
            out['items']=[dict(row,fielded_divisions=fielded.get(row['id'],0)) for row in out['items']]
        if any('combat_width' in t for t in out['items']):out['combat_width_note']=self.COMBAT_WIDTH_NOTE
        limits=self.game.template_designer_limits() if getattr(self,'game',None) is not None else None
        if limits:
            limits=dict(limits)
            row=self.extra_battalion_row(c)
            if row:limits['extra_battalion_row']=row
            out['designer_limits']=limits
        return out

    def extra_battalion_row(self,c):
        """Whether this country has the designer's extra battalion row: the milestone of one track of its land
        grand doctrine (Superior Firepower: Artillery & Combat Support), reached when that track's subdoctrine
        has every reward. `reached` is left out when the save holds no doctrine record for the country."""
        if self.game is None or not self.game.battalion_row_milestones():return None
        doc=self.doctrines(c,spirits=False)
        # Without a doctrine record the doctrines are pieced together from unit modifiers, which can
        # miss a grand doctrine or a subdoctrine: an absent one is then unknown, not "not chosen".
        no_record=doc.get('layout_present') is False
        UNKNOWN='The save holds no doctrine record for this country, so whether the extra battalion row is reached is unknown here; check the doctrine screen in game.'
        land=next((f for f in doc.get('folders') or [] if f.get('folder')=='land'),None)
        if land is None:
            if no_record:return dict(note=UNKNOWN)
            return dict(reached=False,note='No land grand doctrine is chosen; the extra row comes with one track milestone of a land grand doctrine (extra_battalion_row_sources).')
        track=next((t for t in land.get('tracks') or [] if t.get('milestone_adds_battalion_row')),None)
        if track is None:
            if no_record:return dict(grand_doctrine=land.get('grand_doctrine'),note=UNKNOWN)
            return dict(grand_doctrine=land.get('grand_doctrine'),note='This grand doctrine has no milestone that adds a battalion row in the installed game files.')
        out=dict(grand_doctrine=land.get('grand_doctrine'),track=track.get('track'),subdoctrine=track.get('subdoctrine'),rewards=track.get('rewards'))
        if 'milestone_reached' in track:out['reached']=track['milestone_reached']
        elif no_record:out['note']=UNKNOWN
        elif not track.get('subdoctrine'):out.update(reached=False,note='No subdoctrine is chosen in this track; the milestone needs all its rewards.')
        if track.get('next_reward') and not out.get('reached'):out['next_reward']={k:v for k,v in track['next_reward'].items() if k!='effects'}
        return out

    def air_bases(self):
        """{air base id: record} from root strategic_air/air_base. A record is either a carrier's deck
        (carrier = ship id, capacity = planes it holds) or the airfields of a state (state id, capacity)."""
        if getattr(self,'_air_bases',None) is None:
            out={}
            for b in blocks(self.root.block('strategic_air'),'air_base'):
                bid=identifier(b)
                if bid is not None:out[bid]=dict(carrier=identifier(b.block('carrier')),state=b.get('state') if isinstance(b.get('state'),int) else None,capacity=number(b.get('capacity')))
            self._air_bases=out
        return self._air_bases

    def ship_index(self):
        """{ship id: name, class, task force, fleet, owner} for every ship in the save, so a carrier deck
        (strategic_air/air_base/carrier) can be named. name = the saved name override; a ship named from
        the game's name lists has none in the save and is described by its class."""
        if getattr(self,'_ships',None) is None:
            out={};equipment=self.equipment()
            for tag,c in named_children(self.root.block('countries')):
                for fleet in blocks(c.block('units'),'fleet'):
                    for task in blocks(fleet,'task_force'):
                        for ship in blocks(task,'ship'):
                            sid=identifier(ship)
                            if sid is None:continue
                            eid=identifier(ship.block('equipment_variant_index'))
                            if eid is None:eid=identifier(child(ship.block('equipment'),'equipment'))
                            out[sid]=dict(name=value(ship.block('ship_name'),'override'),ship_class=equipment.get(eid,{}).get('name'),definition=ship.get('definition'),task_force=task.get('name'),fleet=fleet.get('name'),owner=tag)
            self._ships=out
        return self._ships

    def wings_by_base(self,tag):
        """{air base id: [wing rows]} for one country, from strategic_air/TAG/air_wing_pool."""
        out={}
        for pool in blocks(child(self.root.block('strategic_air'),tag),'air_wing_pool'):
            bid=identifier(pool.block('air_base'))
            for w in pool.blocks('air_wings'):
                out.setdefault(bid,[]).append(dict(name=w.get('name'),type=pool.get('definition'),planes=number(w.get('count'))))
        return out

    def engagement_rule_name(self,code):
        # The game lists its five engagement rules from 1; the save counts them from 0 (0 = Do Not Engage).
        return self.game.name(f'SHIP_ENGAGEMENT_BUTTON_AGGRESSIVENESS_{code+1}') if self.game is not None and isinstance(code,int) and 0<=code<=4 else None

    def navy(self,c,limit):
        units=c.block('units'); equipment=self.equipment()
        fleets=[];types=Counter();classes=Counter();unresolved=0;by_region=Counter()
        tag=next((k for k,b in named_children(self.root.block('countries')) if b is c),None)
        decks={r['carrier']:(bid,r) for bid,r in self.air_bases().items() if r['carrier'] is not None}
        wings=self.wings_by_base(tag) if tag else {}
        strategic=self.root.block('strategic_air') is not None
        task_names={identifier(t):t.get('name') for f in blocks(units,'fleet') for t in blocks(f,'task_force')}
        deck_totals=Counter()
        # Counted over every task force before any list is cut, so "are they all on hold" has an answer.
        missions=Counter();placed=Counter()
        for fleet in blocks(units,'fleet'):
            taskforces=[]
            for task in blocks(fleet,'task_force'):
                local=Counter();carriers=[]
                for ship in blocks(task,'ship'):
                    definition=ship.get('definition','unknown')
                    eid=identifier(ship.block('equipment_variant_index'))
                    if eid is None:eid=identifier(child(ship.block('equipment'),'equipment'))
                    design=equipment.get(eid,{})
                    local[definition]+=1;types[definition]+=1
                    classes[str(design.get('name',definition))]+=1
                    if eid is not None and eid not in equipment:unresolved+=1
                    if definition=='carrier' and strategic:
                        # The deck is an air base of its own in the save; the wings stationed on it are the air group.
                        row=dict(name=value(ship.block('ship_name'),'override'),ship_class=design.get('name'))
                        deck=decks.get(identifier(ship));deck_totals['carriers']+=1
                        if deck is None:
                            # No deck record: the save holds no air group for this ship (hangar size not saved either).
                            row['air_group_in_save']=False;deck_totals['without_deck_record']+=1
                        else:
                            aboard=wings.get(deck[0],[]);planes=numbers_sum([w['planes'] for w in aboard]) if aboard else 0
                            row.update(hangar_capacity=deck[1]['capacity'],planes_aboard=planes,wings=aboard)
                            if planes==0:row['empty']=True;deck_totals['empty']+=1
                            # A wing without a saved count makes the carrier's total unknown; the wings that
                            # do have one are still counted, apart, so they do not vanish from the summary.
                            known=finite(sum(w['planes'] for w in aboard if w['planes'] is not None)) or 0
                            deck_totals['planes']+=known
                            if planes is None:
                                row.update(planes_aboard_observed=known,wings_without_count=sum(1 for w in aboard if w['planes'] is None))
                                deck_totals['unknown_planes']+=1
                            if deck[1]['capacity'] is not None:deck_totals['capacity']+=deck[1]['capacity']
                        carriers.append(row)
                mission=task.block('mission')
                caps=sum(local[x] for x in ('battleship','battle_cruiser','heavy_cruiser','carrier'))
                screens=sum(local[x] for x in ('destroyer','light_cruiser'))
                flags=bare(child(mission,'accessible_regions_in_fleet'))
                by_region[self.region_name(task.get('location'))]+=sum(local.values())
                code=value(mission,'mission')
                missions[self.mission_name(code) or (f'code {code}' if code is not None else 'unknown')]+=1
                where=self.sea_location(task.get('location'))
                placed['port' if isinstance(where,str) and where.startswith('port') else 'sea' if isinstance(where,str) and where.startswith('sea') else 'unknown']+=1
                row=dict(name=task.get('name'),location=self.sea_location(task.get('location')),ships_by_type=dict(local),ship_count=sum(local.values()),screens=screens,capitals=caps,screens_per_capital=ratio(screens,caps),mission=self.mission_name(value(mission,'mission')),mission_code=value(mission,'mission'),engagement_rule=self.engagement_rule_name(value(mission,'navy_engagement_rule')),engagement_rule_code=value(mission,'navy_engagement_rule'),range_raw=value(mission,'accessible_regions_range'),accessible_regions=[self.region_label(x) for x in bare(child(mission,'accessible_regions'))],unreachable_region_flags=flags.count('no'),regions_in_fleet_flag_count=len(flags))
                # Repair settings as saved on the task force. The save writes repair_split only when it is on.
                row['automatic_split_off']=task.get('repair_split')=='yes'
                if task.get('repair_mode') is not None:row['repair_priority_code']=task.get('repair_mode')
                if task.get('detached_activity') is not None:
                    # Split off from another task force: repairing, refitting, or on its way back (reinforcing).
                    row['detached_activity']=task.get('detached_activity')
                    parent=identifier(task.block('repair_parent'))
                    if parent in task_names:row['detached_from']=task_names[parent]
                split=[task_names[x] for x in (identifier(b) for b in task.blocks('repair_child')) if x in task_names]
                if split:row['detached_task_forces']=split
                if carriers:row['carriers']=carriers
                taskforces.append(row)
            fleets.append(dict(name=fleet.get('name'),task_forces=bounded(taskforces,limit)))
        # Ships in a province without a known strategic region are counted apart, not in a row of the list.
        no_region=by_region.pop(None,0);regions=by_region.most_common()
        # Port or sea is read off the game map. Without the map no task force can be placed, and
        # "0 in port, 0 at sea" would be a guess: both counts are left out and all are counted as unknown.
        m=getattr(self,'map',None);mapped=m is not None and m.available
        placement=dict(task_forces_in_port=placed['port'] if units is not None and mapped else None,task_forces_at_sea=placed['sea'] if units is not None and mapped else None,
                       task_forces_location_unknown=(placed['unknown'] or None) if units is not None else None,
                       location_note='The game map was not read (game folder not found, or its map files are missing or unreadable), so no task force could be placed in port or at sea; location is the saved province number.' if units is not None and not mapped and placed['unknown'] else None)
        # With a wing count missing the plane total is unknown: the known planes are given as observed, with the number of carriers they leave open.
        partial=deck_totals['unknown_planes']
        return dict(layout_present=units is not None,task_forces_total=sum(missions.values()) if units is not None else None,task_forces_by_mission=dict(missions.most_common()),**placement,total_ships=sum(types.values()) if units is not None else None,by_type=dict(types),by_class=dict(classes),carrier_summary=dict(carriers=deck_totals['carriers'],hangar_capacity=deck_totals['capacity'],planes_aboard=None if partial else deck_totals['planes'],planes_aboard_observed=deck_totals['planes'] if partial else None,carriers_with_unknown_planes=partial or None,empty_carriers=deck_totals['empty'],carriers_without_air_group_record=deck_totals['without_deck_record']) if deck_totals['carriers'] else None,ships_by_region=[dict(region=k,ships=v) for k,v in regions[:15]],ships_by_region_total=len(regions) if len(regions)>15 else None,ships_by_region_truncated=True if len(regions)>15 else None,ships_without_region=no_region or None,fleets=bounded(fleets,limit),unresolved_equipment_references=unresolved,evidence='units/fleet/task_force/ship; location is the task force\'s saved province as "port: <state>" or "sea: <strategic region>" (a raw number when the game map is unavailable); task_forces_in_port + task_forces_at_sea + task_forces_location_unknown = task_forces_total (the first two are left out, not 0, when the map could not place any task force); ships_by_region sums ships per strategic region of that province (the 15 regions with most ships, with ships_by_region_total when more exist; ships_without_region counts ships whose province has no known region); mission codes and range retained raw; screening ratio is composition, not combat effectiveness (capitals = battleship, battle_cruiser, heavy_cruiser, carrier; screens = destroyer, light_cruiser; a ship with any other saved definition counts as neither). engagement_rule = the game\'s name for engagement_rule_code (0 Do Not Engage to 4 Always Engage). automatic_split_off = the task force may send damaged ships off to repair (saved repair_split); repair_priority_code = the saved repair_mode as a raw number, its in-game label (never/low/medium/high) is not verified; detached_activity (repairing, refitting, reinforcing) with detached_from marks a task force split off from another, detached_task_forces the ones split off from this one. carriers: each carrier with hangar_capacity and planes_aboard from its deck record in strategic_air and the wings stationed on it (empty true = a deck with no planes; air_group_in_save false = the save has no deck record for the ship, so its planes are unknown, not zero; a wing without a saved count leaves planes_aboard out and gives planes_aboard_observed, the planes of the wings that have one); carrier_summary sums them for the country: planes_aboard is left out when any carrier has such a wing, with planes_aboard_observed and carriers_with_unknown_planes instead')

    def mission_name(self,code):
        names=self.game.naval_mission_names() if self.game is not None else []
        return names[code] if isinstance(code,int) and 0<=code<len(names) else None

    def region_ids(self,query):
        # Strategic regions by id or name; comma-separated queries allowed.
        return self.region_matches(query)[0]

    def region_matches(self,query):
        """Saved strategic regions for a comma list of ids and names: (ids, not_found, read_as, closest).

        A name matches every region whose label contains it. A different sea is never answered in
        its place: a term without a match goes to not_found, and closest names the most similar
        saved regions for it so the caller can ask again. The one reading that is widened is a
        trailing "Sea"/"Ocean" or a leading "the" ("Mediterranean Sea" -> every Mediterranean
        region); it is reported in read_as."""
        from difflib import SequenceMatcher
        regions=[self.state_id(k) for k,_ in named_children(self.root.block('region'))]
        names={r:str(self.region_label(r)) for r in regions};labels={r:n.lower() for r,n in names.items()}
        out=[];not_found=[];read_as=[];closest={}
        for q in [x.strip() for x in str(query).split(',') if x.strip()]:
            # A number is a region id and nothing else: it never matches part of another id or name.
            if re.fullmatch('[0-9]+',q):
                if int(q) not in regions:not_found.append(q)
                elif int(q) not in out:out.append(int(q))
                continue
            ql=q.lower()
            hit=[r for r,l in labels.items() if ql in l]
            if not hit:
                stem=re.sub(r'^the\s+|\s+(sea|ocean)$','',ql).strip()
                # A short stem ("red") would match inside unrelated names.
                if stem!=ql and len(stem)>=5:
                    hit=[r for r,l in labels.items() if stem in l]
                    if hit:read_as.append(dict(asked=q,read_as=stem,regions=[names[r] for r in hit]))
            if not hit:
                not_found.append(q)
                scored=sorted(((SequenceMatcher(None,ql,l).ratio(),names[r]) for r,l in labels.items()),reverse=True)
                near=[n for sc,n in scored[:3] if sc>=0.6]
                if near:closest[q]=near
            out.extend(h for h in hit if h not in out)
        return out,not_found,read_as,closest

    def military_access_from(self,tag):
        """Tags that grant military access to `tag` in saved active_relations.

        A military_access record is read as: `first` has access to the territory of `second`.
        That direction is an assumption; it has not been checked against a real save with
        one-sided access."""
        cache=self.__dict__.setdefault('_military_access',None)
        if cache is None:
            cache={}
            for _,cb in named_children(self.root.block('countries')):
                ar=child(cb.block('diplomacy'),'active_relations')
                for _,rb in named_children(ar):
                    ma=rb.block('military_access')
                    if ma is None:continue
                    first,second=ma.get('first'),ma.get('second')
                    if isinstance(first,str) and isinstance(second,str):
                        cache.setdefault(first,set()).add(second)
            self._military_access=cache
        return cache.get(tag,set())

    def strait_statuses(self,tag):
        """Current passage status of every map/adjacency_rules.txt strait/canal for `tag`.

        Returns a list of dicts with key, name, status (disabled|contested|enemy|friend|neutral|unknown),
        army/navy/submarine/trade ('yes'|'no'|'unknown'), controllers and touching sea_regions.
        """
        cache=self.__dict__.setdefault('_strait_statuses',{})
        if tag in cache:return cache[tag]
        m=getattr(self,'map',None);gd=getattr(self,'game',None)
        if gd is None or m is None or not m.available:
            cache[tag]=[]
            return cache[tag]
        rules=gd.index().get('adjacency_rule',{})
        if not rules:
            cache[tag]=[]
            return cache[tag]
        _,c=self.country(tag);ctrl=self.province_controllers();rel=self.relations_of(tag)
        friends={tag}|rel['subjects']|rel['overlords']|rel['faction']|self.military_access_from(tag)
        from .triggers import complete_context,dynamic_modifiers,evaluate
        raw_ctx=dict(self.trigger_context(tag,c))
        raw_ctx['dynamic_modifiers']=dynamic_modifiers(c)
        ctx=complete_context(raw_ctx,self,c)
        out=[]
        for key,rec in sorted(rules.items()):
            b=rec['block']
            req=[p for p in bare(b.block('required_provinces')) if isinstance(p,int)]
            holders=sorted({ctrl.get(p) for p in req if ctrl.get(p)})
            dis_blk=b.block('is_disabled')
            disabled=evaluate(dis_blk,ctx) if dis_blk is not None else False
            if disabled is True:
                status='disabled'
                access=dict(army='no',navy='no',submarine='no',trade='no')
            else:
                contested=any(b_t in self.enemies_of(a_t) for i,a_t in enumerate(holders) for b_t in holders[i+1:])
                if contested:
                    status='contested'
                else:
                    t_e=evaluate(b.block('is_enemy'),ctx) if b.block('is_enemy') is not None else None
                    t_f=evaluate(b.block('is_friend'),ctx) if b.block('is_friend') is not None else None
                    t_n=evaluate(b.block('is_neutral'),ctx) if b.block('is_neutral') is not None else None
                    has_e=any(h in rel['enemies'] for h in holders)
                    has_f=any(h in friends for h in holders)
                    if t_e is True:status='enemy'
                    elif t_f is True:status='friend'
                    elif t_n is True:status='neutral'
                    elif t_e is False and t_f is False:status='neutral'
                    elif t_f is False and t_n is False:status='enemy'
                    elif t_e is False and t_n is False:status='friend'
                    elif has_e and t_e is not False:status='enemy'
                    elif has_e and t_e is False:status='neutral'
                    elif has_f and t_f is not False:status='friend'
                    elif has_f and t_f is False:status='neutral'
                    elif (b.block('is_enemy') is not None and t_e is None) or (b.block('is_friend') is not None and t_f is None) or (b.block('is_neutral') is not None and t_n is None):
                        status='unknown'
                    elif holders:
                        status='neutral'
                    else:
                        status='unknown'
                if status=='unknown':
                    access={k:'unknown' for k in ('army','navy','submarine','trade')}
                else:
                    sub=b.block(status)
                    access={k:(sub.get(k) if sub is not None and sub.get(k) in ('yes','no') else 'unknown') for k in ('army','navy','submarine','trade')}
                if disabled is None and any(v=='yes' for v in access.values()):
                    for k,v in list(access.items()):
                        if v=='yes':access[k]='unknown'
            sea_regions=sorted({m.region_of[p] for e in getattr(m,'strait_edges_by_rule',{}).get(key,()) for p in e if p in getattr(m,'region_of',{})})
            out.append(dict(key=key,name=gd.display_name('adjacency_rule',key,rec) or key,status=status,**access,controllers=[dict(tag=h,name=self.country_name(h),relation='self' if h==tag else self.relation_label(h,rel)) for h in holders],sea_regions=sea_regions))
        cache[tag]=out
        return out

    def _invasion_blocked_straits(self,src_prov,target_provs,closed_edges,closed_by_rule):
        """(blocked_target_provinces, minimal_closed_straits) for a naval invasion from src_prov."""
        m=getattr(self,'map',None)
        sea_links=getattr(m,'sea_links',None);coastal_sea=getattr(m,'coastal_sea',None)
        if m is None or not m.available or not sea_links or not coastal_sea:return [],[]
        src_sea=coastal_sea.get(src_prov)
        if not src_sea:return [],[]
        # 1. Sea provinces reachable without crossing any closed strait edge.
        reachable=set(src_sea);q=deque(src_sea)
        while q:
            u=q.popleft()
            for v in sea_links.get(u,()):
                edge=(u,v) if u<v else (v,u)
                if v not in reachable and edge not in closed_edges:
                    reachable.add(v);q.append(v)
        blocked_targets=[p for p in target_provs if coastal_sea.get(p) and coastal_sea[p].isdisjoint(reachable)]
        if not blocked_targets:return [],[]
        # 2. 0-1 BFS allowing closed strait edges (cost 1) to find which closed straits block them.
        dist={s:0 for s in src_sea};used={s:frozenset() for s in src_sea};dq=deque(src_sea)
        while dq:
            u=dq.popleft()
            du=dist[u]
            for v in sea_links.get(u,()):
                edge=(u,v) if u<v else (v,u)
                rule=closed_edges.get(edge)
                nd=du+(1 if rule else 0)
                if v not in dist or nd<dist[v]:
                    dist[v]=nd
                    used[v]=used[u]|({rule} if rule else frozenset())
                    if rule:dq.append(v)
                    else:dq.appendleft(v)
        actually_blocked=[];needed_rules=set()
        for p in blocked_targets:
            cands=[s for s in coastal_sea[p] if s in dist]
            if not cands:continue
            best_s=min(cands,key=lambda s:dist[s])
            if used[best_s]:
                actually_blocked.append(p);needed_rules.update(used[best_s])
        return actually_blocked,[closed_by_rule[r] for r in sorted(needed_rules) if r in closed_by_rule]

    def sea_control(self,tag,region='',limit=12):
        # Naval dominance per strategic region (save root `region/<id>/dominance`), with
        # the active-mission air balance of every country in the same region.
        enemies=self.enemies_of(tag);allies=self.own_side(tag)
        side=lambda t:'own' if t==tag else 'allied' if t in allies else 'enemy' if t in enemies else 'neutral'
        wanted,not_found,read_as,closest=self.region_matches(region) if region else (None,[],[],{})
        air=self.air_balance(tag,regions=set(wanted) if wanted else None,all_regions=True)
        air_by={a['id']:a for a in air}
        straits=self.strait_statuses(tag)
        compact_strait=lambda s:dict(key=s['key'],name=s['name'],status=s['status'],navy=s['navy'],submarine=s['submarine'],trade=s['trade'],army=s['army'],controllers=[f"{x['name'] or x['tag']} ({x['tag']}, {x['relation']})" for x in s['controllers']])
        straits_by_region={}
        closed_straits=[]
        for s in straits:
            cs=compact_strait(s)
            if s['navy']=='no' or s['trade']=='no':closed_straits.append(cs)
            for r_id in s['sea_regions']:straits_by_region.setdefault(r_id,[]).append((s,cs))
        rows=[];saved_regions=self.root.block('region')
        def saved(d,key,scale=1):
            # A value the save does not hold stays unknown; it is never reported as 0.
            n=number(d.get(key))
            try:return finite(round(n*scale,1)) if n is not None else None
            except ArithmeticError:return None
        rank=lambda v:(v is None,-(v or 0))
        for k,b in named_children(saved_regions):
            rid=self.state_id(k)
            if wanted is not None and rid not in wanted:continue
            vals=child(child(b,'dominance'),'values')
            shares=[]
            for e in (vals.entries() if vals is not None else []):
                if not isinstance(e.value,Block):continue
                ent=e.value.entries();t=next((x.value for x in ent if x.key is None and isinstance(x.value,str)),None);d=next((x.value for x in ent if isinstance(x.value,Block)),None)
                if t and d is not None:
                    shares.append(dict(tag=t,name=self.country_name(t),side=side(t),control_ratio_pct=saved(d,'individual_ratio',100),dominance=saved(d,'current'),target=saved(d,'target')))
            # Highest control ratio first, dominance points break ties, unknown values last.
            shares.sort(key=lambda x:(rank(x['control_ratio_pct']),rank(x['dominance'])))
            if wanted is None and not any(s['side'] in ('own','enemy','allied') for s in shares):continue
            known=[s for s in shares if s['dominance'] is not None]
            total_dom=finite(sum(s['dominance'] for s in known))
            by_side={k2:round(sum(s['dominance'] for s in known if s['side']==k2)/total_dom*100,1) if total_dom else 0 for k2 in ('own','allied','enemy','neutral')}
            # The leader holds something: a positive control ratio, or failing that the most dominance points.
            top=next((s for s in shares if (s['control_ratio_pct'] or 0)>0),None) or max((s for s in known if s['dominance']>0),key=lambda s:s['dominance'],default=None)
            listed=shares[:6]+[s for s in shares[6:] if s['side']=='own']
            row=dict(region=self.region_label(rid),id=rid,naval=dict(leader=top['name'] or top['tag'] if top else None,dominance_share_by_side_pct={k2:v for k2,v in by_side.items() if v},countries=listed,countries_total=len(shares) if len(listed)<len(shares) else None,countries_truncated=True if len(listed)<len(shares) else None,dominance_unknown_for=[s['tag'] for s in shares if s['dominance'] is None]))
            if not shares:row['naval']['note']='no country has naval dominance here'
            if rid in air_by:row['air']={k2:v for k2,v in air_by[rid].items() if k2 not in ('id','region','strategic_region')}
            r_straits=[cs for raw_s,cs in straits_by_region.get(rid,()) if wanted is not None or raw_s['navy']=='no' or raw_s['trade']=='no']
            if r_straits:row['straits']=r_straits
            rows.append(row)
        rows.sort(key=lambda r:(-(r['naval']['dominance_share_by_side_pct'].get('enemy',0)),r['naval']['dominance_share_by_side_pct'].get('own',0)))
        cut=len(rows)>limit
        # Without a region block nothing is known about any sea: no empty list, which would say no region is contested.
        out=dict(tag=tag,layout_present=saved_regions is not None,regions=rows[:limit] if saved_regions is not None else None,total=len(rows) if saved_regions is not None else None,returned=limit if cut else None,truncated=True if cut else None,
                 not_found=not_found or None,read_as=read_as or None,closest_saved_regions=closest,evidence='regions: the regions asked for, or without region those where the player, an ally or an enemy holds dominance, ordered by the enemy\'s share of dominance (highest first, then the player\'s lowest); total counts them all and returned/truncated say when limit cut the list (raise limit up to 30 or name a region). not_found: terms of region that match no saved region (closest_saved_regions names similar saved regions; another sea is never answered in its place); read_as: a term that was widened. Naval dominance: save region/<id>/dominance. control_ratio_pct = the saved individual_ratio, the "control ratio" in the in-game tooltip (values can sum above 100). dominance = current points (rising toward target); dominance_share_by_side_pct is each side\'s share of the summed current points (computed; dominance_unknown_for lists countries without saved points). Values the save does not hold are left out, never shown as 0. leader: highest positive control ratio, else most points. countries: the six highest plus the player\'s own row (countries_total when more exist). Air: active-mission effective air superiority of every country with wings there. Sides relative to the player: own/allied (faction members, subjects and overlord)/enemy (at war)/neutral. straits/closed_straits report adjacency_rules.txt straits and canals evaluated from saved province controllers; closed_straits is an empty list when every strait could be judged and none is closed to warships or convoys.')
        # An empty list says that every strait could be judged and none is closed; with an unjudged strait the key stays out.
        if closed_straits or (straits and all('unknown' not in (s['navy'],s['trade']) for s in straits)):out['closed_straits']=closed_straits
        if saved_regions is None:out['note']='This save has no naval dominance data (no root region block): sea control is unknown, not zero, and no region name can be matched.'
        return out

    def region_label(self,rid):
        name=self.game.name(f'STRATEGICREGION_{rid}') if self.game is not None else None
        return name or rid

    def region_name(self,province):
        m=getattr(self,'map',None)
        rid=m.region_of.get(province) if m is not None and m.available else None
        return self.region_label(rid) if rid is not None else None

    def sea_location(self,province):
        """A task force's saved province as a name a player recognises."""
        m=getattr(self,'map',None)
        if m is None or not m.available:return province
        sid=m.state_of.get(province)
        if sid is not None:return f'port: {self.state_name(sid)}'
        region=self.region_name(province)
        return f'sea: {region}' if region is not None else province

    @staticmethod
    def state_id(sid):
        return int(sid) if isinstance(sid,str) and re.fullmatch('[0-9]+',sid) else sid

    def state_label(self,sid):
        sid=self.state_id(sid);name=self.names.get(number(sid))
        return f'{name} ({sid})' if name else sid

    def state(self,sid):
        # Buildings are what stands in the state, not the controller's effective output.
        sid=self.state_id(sid)
        if self._states is None:self._states={str(k):b for k,b in named_children(self.root.block('states'))}
        b=self._states.get(str(sid))
        row=dict(id=sid,name=self.names.get(number(sid)))
        if b is None:return row
        buildings = b.block('buildings')
        def level(key):
            if buildings is None:
                return None
            if not buildings.values(key):
                return 0
            return number(value(buildings.block(key), 'level'))
        res=b.block('resistance');pool=b.block('manpower_pool')
        row.update(owner=b.get('owner'),controller=b.get('controller'),category=b.get('state_category'),mil=level('arms_factory'),civ=level('industrial_complex'),dock=level('dockyard'),infra=level('infrastructure'),manpower=number(value(pool,'total')),resistance=round(number(value(res,'resistance')),1) if number(value(res,'resistance')) is not None else None,compliance=round(number(value(res,'compliance')),1) if number(value(res,'compliance')) is not None else None)
        return row

    def occupation(self,c,limit):
        status=c.block('occupation_status');templates=self.templates();territories=[]
        me=next((k for k,b in named_children(self.root.block('countries')) if b is c),None)
        for tag,b in named_children(child(status,'occupation')):
            states=[self.state(s) for s in bare(b.block('states'))]
            for s in states:
                if s.get('owner')==tag:del s['owner']
                if s.get('controller')==me:del s['controller']
            states.sort(key=lambda s:-((s.get('mil') or 0)+(s.get('civ') or 0)+(s.get('dock') or 0)))
            totals = {k: (numbers_sum(s.get(k) for s in states) if states else 0)
                      for k in ('mil','civ','dock')} if b.block('states') is not None else None
            # Garrison manpower per state (state_garrison_data: manpower_pool and army_manpower_need).
            have=need=0;seen_g=False;no_need=no_pool=0
            for _,g in named_children(b.block('state_garrison_data')):
                seen_g=True
                # An entry without a need or without a pool is unknown, not 0: it is counted, not summed.
                if number(g.get('army_manpower_need')) is None:no_need+=1
                else:need+=number(g.get('army_manpower_need'))
                if g.block('manpower_pool') is None:no_pool+=1
                for v in (g.block('manpower_pool').blocks('value') if g.block('manpower_pool') is not None else []):
                    have+=number(v.get('value')) or 0
            row=dict(tag=tag,state_count=len(states),factories_in_states=totals,states=bounded(states,limit),compliance_raw=b.get('compliance'),resistance_raw=b.get('resistance'),law=b.get('occupation_law',value(status,'default_law')),garrison_strength_ratio=b.get('strength_ratio'))
            if seen_g:row['garrison_manpower']=dict(in_garrison=int(have),needed=int(need))
            # A state without a record or without a buildings block has unknown factories, and a garrison
            # entry without a need or a pool an unknown figure: the sum it belongs to is then left out,
            # what the other states hold is given as observed, and the entries missing are counted.
            blind=sum(1 for s in states if any(s.get(k) is None for k in ('mil','civ','dock')))
            if blind and totals is not None:
                row['states_without_factory_data']=blind
                # With no state readable there is nothing observed to sum.
                if blind<len(states):row['factories_in_states_observed']={k:finite(sum(s.get(k) or 0 for s in states)) for k in ('mil','civ','dock')}
            if seen_g and no_pool:row['garrison_manpower'].update(in_garrison=None,in_garrison_observed=int(have),states_without_pool=no_pool)
            if seen_g and no_need:row['garrison_manpower'].update(needed=None,needed_observed=int(need),states_without_need=no_need)
            territories.append(row)
        tid=identifier(child(status,'division_template_id'))
        with_g=[t['garrison_manpower'] for t in territories if t.get('garrison_manpower')]
        gm=None
        if with_g:
            seen=lambda x,k:x[k] if x[k] is not None else x[k+'_observed']
            open_g=sum(1 for x in with_g if x['in_garrison'] is None or x['needed'] is None)
            gm=dict(in_garrison=numbers_sum(x['in_garrison'] for x in with_g),needed=numbers_sum(x['needed'] for x in with_g),territories=len(with_g))
            if open_g:gm.update(in_garrison_observed=sum(seen(x,'in_garrison') for x in with_g),needed_observed=sum(seen(x,'needed') for x in with_g),territories_with_unknown_values=open_g)
        return dict(layout_present=status is not None,default_law=value(status,'default_law'),garrison_template_id=tid,garrison_template_name=templates.get(tid,{}).get('name'),
                    garrison_template_note=None if tid is not None or status is None else 'the save names no garrison template: the game uses its default garrison',
                    garrison_manpower_total=gm,territories=bounded(territories,limit),evidence='occupation_status plus each states/<id> block; mil/civ/dock/infra are building levels standing in the state, not your effective output from it. owner is shown only when it differs from the occupied tag (owner = you means annexed); controller only when it is not you. Names come from the installed game localisation (absent if not found). Compliance/resistance keep saved units; zero garrison ratio is preserved. garrison_manpower: in_garrison = manpower the garrisons hold now, needed = what they need at full strength (state_garrison_data), summed in garrison_manpower_total; this manpower is not in your free pool. Unknown is not summed as 0: factories_in_states is left out when a listed state has no record or no buildings block (factories_in_states_observed sums the others, states_without_factory_data counts them), and in_garrison / needed are left out when a state entry has no pool / no army_manpower_need (in_garrison_observed, needed_observed, states_without_pool, states_without_need; territories_with_unknown_values in the total).')

    def provincial_buildings(self):
        """Building keys built per province (the game marks them with level_cap = { province_max }: supply_node, rail_way,
        naval_base, bunker, coastal_bunker …); their saved location is a province id, not a state id."""
        gd=getattr(self,'game',None)
        if gd is None:return None
        def provincial(b):
            cap=b.block('level_cap')
            return b.get('province_max') is not None or (cap is not None and cap.get('province_max') is not None)
        return {k for k,r in gd.index()['building'].items() if provincial(r['block'])}

    @staticmethod
    def divided(n,d):
        """n / d, or None when n is no number or lies beyond float range (a damaged save can hold such a value):
        the value is then unknown and the tool still answers."""
        if number(n) is None:return None
        try:return finite(n/d)
        except ArithmeticError:return None

    # The game's own building keys, used only when the installed game's building rules cannot be read.
    PROVINCE_BUILDINGS=frozenset(('supply_node','rail_way','naval_base','bunker','coastal_bunker'))
    STATE_BUILDINGS=frozenset(('industrial_complex','arms_factory','dockyard','infrastructure','air_base','anti_air_building',
                               'radar_station','synthetic_refinery','fuel_silo','rocket_site','nuclear_reactor'))

    def queue_location(self,row):
        """A construction-queue row's place: state (+ state_name) and, for a province building, province.
        The save's location is a province id for those (supply_node at 490 lies in Nord du Quebec, while
        state 490 is Pastaza), so state is resolved from the map and stays absent when the map is missing.
        Without the game's building rules only the game's own building keys are told apart; for any other
        building the number stays under state with a note that it may be a province id."""
        loc=row.get('state');prov=self.provincial_buildings()
        if not isinstance(loc,int):return row
        if prov is None:
            kind=row.get('type')
            if kind in self.PROVINCE_BUILDINGS:
                row['province']=loc;row.pop('state',None)
                row['state_note']='province building: the state is unknown without the game map'
            elif kind not in self.STATE_BUILDINGS:
                row['state_note']='the game\'s building rules are not available: if this building is built per province, this number is a province id, not a state'
            return row
        if row.get('type') in prov:
            row['province']=loc;row.pop('state',None)
            try:sid=self.require_map().state_of.get(loc)
            except CopilotError:sid=None
            if sid is not None:row['state']=sid
            else:row['state_note']='province building: the state is unknown without the game map'
        if isinstance(row.get('state'),int):row['state_name']=self.state_name(row['state'])
        return row

    def factories_owned(self,tag,c):
        """Factory buildings in the states the country owns and controls, split by whether the state is a core. The game's
        "Owned" counts all factories in core states and a share of those in owned non-core states, from the game files
        (GameData.non_core_factory_rule): share = 1 - 0.75 (non_core_controller) + 0.65 x compliance (compliance_effect)
        + 0.10 from compliance 40 (compliance_40); non-core shares are summed per factory kind and rounded down.
        Without that rule the share is unknown: panel_owned then holds no number for a kind with non-core factories,
        only its bounds (owned_between). Owned states that another country controls are left out and listed apart."""
        cb=c.block('cores')
        if cb is None:return None
        cores={self.state_id(x) for x in bare(cb)}
        kinds=(('industrial_complex','civilian'),('arms_factory','military'),('dockyard','dockyards'))
        zero=lambda:{v:0 for _,v in kinds}
        total=zero();non_core=zero();occupied=zero();lost=zero();nc_states=[]
        counted={v:0.0 for _,v in kinds};unknown=zero()
        rule=self.game.non_core_factory_rule() if self.game is not None else None
        def share(comp):
            c01=comp/100
            return max(0.0,min(1.0,1+rule['base']+rule['per_compliance']*c01+sum(t['local_factories'] for t in rule['thresholds'] if comp>=t['threshold'])))
        for k,st in named_children(self.root.block('states')):
            if st.get('owner')!=tag:
                # Held, not owned (occupied territory): the game gives the holder part of these factories.
                if (st.get('controller') or st.get('owner'))==tag:
                    for e in (st.block('buildings').entries() if st.block('buildings') is not None else []):
                        for key,label in kinds:
                            if e.key==key and isinstance(e.value,Block):occupied[label]+=int(number(e.value.get('level')) or 0)
                continue
            sid=self.state_id(k);here={}
            for e in (st.block('buildings').entries() if st.block('buildings') is not None else []):
                for key,label in kinds:
                    if e.key==key and isinstance(e.value,Block):here[label]=int(number(e.value.get('level')) or 0)
            holder=st.get('controller')
            if holder is not None and holder!=tag:
                # Owned but held by another country: the owner gets nothing from these factories while it lasts.
                for label,n in here.items():lost[label]+=n
                continue
            for label,n in here.items():
                total[label]+=n
                if sid not in cores:non_core[label]+=n
            if sid not in cores and any(here.values()):
                comp=number(value(st.block('resistance'),'compliance'))
                f=share(comp) if comp is not None and rule is not None else None
                for label,n in here.items():
                    if f is None:unknown[label]+=n
                    else:counted[label]+=n*f
                nc_states.append(dict(state=self.state_name(sid),**{k:v for k,v in here.items() if v},**({'compliance':round(comp,1)} if comp is not None else {}),**({'counted_share':round(f,3)} if f is not None else {})))
        offsite=c.block('buildings')
        off={label:int(number(child(offsite,key).get('level')) or 0) for key,label in kinds if child(offsite,key) is not None} if offsite is not None else {}
        out=dict(total,in_non_core_states=non_core)
        if any(occupied.values()):out['in_occupied_states']=occupied
        if any(lost.values()):out['in_owned_states_held_by_others']=lost
        if any(off.values()):out['offsite']=off
        out['how_the_game_counts']=('civilian/military/dockyards are buildings in owned states the country also controls. The game counts (panel_owned) all in core states + '
                                    'floor(sum of those in non-core states x counted_share) + offsite; trade comes on top (construction_panel). '
                                    'Factories in occupied states are not computed; factories in owned states that another country controls are left out '
                                    '(in_owned_states_held_by_others). Fractional non-core sums near an integer boundary can round either way in-game.')
        floor=lambda x:int(math.floor(x+1e-9))
        listed=lambda d:', '.join(f'{v} {k}' for k,v in d.items() if v)
        # Without the rule nothing says how much of a non-core factory counts: that kind's Owned is unknown, not a guess.
        settled=lambda label:rule is not None or not non_core[label]
        low={label:total[label]-non_core[label]+off.get(label,0) for _,label in kinds}
        po={label:low[label]+floor(counted[label]) if settled(label) else None for _,label in kinds}
        whole=floor(counted['civilian'])
        po.update(in_core_states=total['civilian']-non_core['civilian'],non_core_counted=whole if settled('civilian') else None,
                  non_core_by_compliance=round(counted['civilian'],2) if settled('civilian') else None)
        if rule is not None:
            po['rule']=(f"share = 1 {rule['base']:+g} {rule['per_compliance']:+g} x compliance"+''.join(f" {t['local_factories']:+g} from {t['threshold']:g} %" for t in rule['thresholds'])+' (game files); sum per kind, rounded down')
            if rule.get('not_counted'):po['rule_not_counted']=rule['not_counted']
        else:
            po['rule']=('the non-core factory rule could not be read from the game files: how much of a factory in an owned non-core state counts is unknown, '
                        'so a kind with such factories has no Owned number here, only its bounds in owned_between')
            between={label:[low[label],low[label]+non_core[label]] for _,label in kinds if not settled(label)}
            if between:po['owned_between']=between
        if off.get('civilian'):
            po['offsite']=off['civilian']
            if po['civilian'] is not None:
                # The offsite factories (the country's own buildings block) are shown as their own line.
                po['tooltip_lines']={'Owned':po['civilian']-off['civilian'],'From occupation':off['civilian']}
                po['tooltip_lines_note']=('Owned = in_core_states + non_core_counted; From occupation = offsite. The two add up to civilian; '
                                          'which of the game\'s two lines holds which part has not been checked against the game\'s tooltip.')
        frac=counted['civilian']-whole
        # An edge exists only where a counted non-core factory can drop out: nothing takes Owned below the core states.
        if rule is not None and whole>=1 and frac<0.05:
            n=po['civilian']
            po['on_rounding_edge']=f"{round(counted['civilian'],3)} lies just above a whole number: a small change in compliance or a threshold modifier can make Owned {n-1} or {n}."
            po['owned_either']=[n-1,n]
        if rule is not None and any(unknown.values()):po['not_counted']=f"factories in non-core states without saved compliance: {listed(unknown)}; with them Owned can only be higher"
        if any(occupied.values()):po['not_counted_occupied']=f"factories in occupied states ({listed(occupied)}): share by occupation law, not computed"
        if any(lost.values()):po['not_counted_held_by_others']=f"factories in owned states controlled by another country ({listed(lost)}): not counted for the owner"
        out['panel_owned']=po
        if nc_states:
            nc_states.sort(key=lambda r:-(r.get('civilian',0)+r.get('military',0)+r.get('dockyards',0)))
            out['non_core_states']=nc_states[:8]
            if len(nc_states)>8:out['non_core_states_total']=len(nc_states)
        return out

    def trade_deals(self,tag):
        """The trade deals in the save: each exporter's country/resources holds one export = { receiver resource delivered
        required_cic lended_cic efficiency efficiency_due_to_lost_convoys start_date } per deal. Returns (imports, exports)
        for `tag`, or (None, None) when no country holds a resources block. required_cic is what the buyer pays in civilian
        factories (the trade screen's "1 Civilian Factory for N Resource")."""
        if getattr(self,'_deals',None) is None:
            rows=[];seen=False
            for k,b in named_children(self.root.block('countries')):
                r=b.block('resources') if isinstance(b,Block) else None
                if r is None:continue
                seen=True
                for d in r.blocks('export'):
                    rows.append(dict(exporter=k,receiver=d.get('receiver'),resource=d.get('resource'),delivered=number(d.get('delivered')),
                                     factories=number(d.get('required_cic')),efficiency=number(d.get('efficiency')),
                                     convoy_efficiency=number(d.get('efficiency_due_to_lost_convoys')),since=d.get('start_date')))
            self._deals=rows if seen else None
        if self._deals is None:return None,None
        imp=[d for d in self._deals if d['receiver']==tag and d['exporter']!=tag]
        exp=[d for d in self._deals if d['exporter']==tag and d['receiver']!=tag]
        return imp,exp

    def trade_factories(self,c):
        """Civilian factories trade gives and takes. Every saved deal carries its price (required_cic): the seller's
        factories from trade and the buyer's import cost are the sums over their own deals, so both sides of a deal and
        hoi4_get_resources show the same figure. A deal without a saved price is counted as unknown, not as 0.
        Only where the save holds no deal records for the traded units is floor(units x cic) used instead (cic per
        resource from common/resources), and the answer says so (factories_from / import_cost_from).
        None when the save holds no exported block or the game files are missing."""
        r=c.block('resources');ex=r.block('exported') if r is not None else None
        gd=self.game
        if ex is None or gd is None:return None
        cic={k:number(b.get('cic')) for k,b in gd.direct_definitions('resources','resources').items()}
        missing=set();unreadable=set()
        def factories(block):
            units=0.0;amount=0.0
            for k,v in (block.scalars().items() if block is not None else ()):
                n=number(v)
                if not n:continue
                # A damaged save can hold a number beyond float range: that resource is left out and named, the tool still answers.
                try:
                    n=float(n);part=n*cic[k] if cic.get(k) is not None else None
                except ArithmeticError:
                    unreadable.add(str(k));continue
                amount+=n
                if part is None:missing.add(str(k));continue
                units+=part
            units=finite(units);amount=finite(amount)
            return (int(math.floor(units+1e-9)) if units is not None else None),(round(amount,1) if amount is not None else None)
        exp,exp_units=factories(ex);imp,imp_units=factories(r.block('imported'))
        rates=', '.join(f'{k} {v:g}' for k,v in sorted(cic.items(),key=lambda x:str(x[0])) if v is not None)
        out=dict(factories=exp,exported_units=exp_units,import_cost=imp,imported_units=imp_units,
                 rule=('factories (exports) and import_cost (imports): the civilian factories each saved deal costs (required_cic), summed; '
                       f"floor(units x cic) only where the save holds no deal records (cic from common/resources: {rates or 'not found'})"))
        tag=next((k for k,b in named_children(self.root.block('countries')) if b is c),None)
        bought,sold=self.trade_deals(tag) if tag else (None,None)
        for deals,units,key,side in ((sold,exp_units,'factories','export'),(bought,imp_units,'import_cost','import')):
            if deals is not None and (deals or units==0):
                # The game pays per deal (required_cic: e.g. 9 units per factory with a trade bonus), not floor(units x cic).
                priced=[d['factories'] for d in deals if d['factories'] is not None]
                cost=numbers_sum(priced) if priced else (None if deals else 0)
                out[key]=int(cost) if cost is not None else None
                out[side+'_deals']=len(deals)
                if len(priced)<len(deals):out[key+'_unknown_deals']=len(deals)-len(priced)
            else:
                out[key+'_from']=f'floor({side}ed units x cic): the save holds no deals for these {side}s'
        gaps=([f"no cic in the game files for {', '.join(sorted(missing))}"] if missing else [])+([f"saved amount out of range for {', '.join(sorted(unreadable))}"] if unreadable else [])
        if gaps:out['not_counted']='; '.join(gaps)
        return out

    def construction_panel(self,tag,c,owned,cg,trade=None):
        """The construction panel's tooltip from the game's rule (field_notes.construction_panel says the same):
        Total = Owned + factories from trade; Given to Overlord = round(cic_to_overlord_factor x Total);
        Consumer Goods = floor(consumer goods share x (Total - Given to Overlord + military factories)), at least the
        define minimum and never more than the civilian factories left; the factories the import deals cost come off
        next and the rest is for construction. Owned is factories_owned.panel_owned.civilian; where that is unknown
        (no non-core factory rule) there is no estimate, only one row for each end of the possible range."""
        if not owned or not cg:return None
        from .ingredients import lines_for
        over_lines,over_unread=lines_for(self,tag,c,'cic_to_overlord_factor',scale=1)
        over=round(sum(l['pct'] for l in over_lines),4)
        rnd=lambda x:int(math.floor(x+0.5))
        tr=(trade.get('factories') or 0) if trade else 0;imp=(trade.get('import_cost') or 0) if trade else 0
        po=owned.get('panel_owned') or {}
        least=self.game.define_number('NProduction.MINIMUM_NUMBER_OF_FACTORIES_TAKEN_BY_CONSUMER_GOODS_VALUE',0) or 0
        def panel(n,mil):
            t=n+tr
            g=min(t,rnd(over*t)) if over>0 else 0
            # Consumer goods base = civilian factories after the overlord share (trade included) plus military
            # factories, rounded down; dockyards do not count.
            wanted=max(int(math.floor(cg['share']*(t-g+mil)+1e-9)),int(least))
            # Consumer goods cannot take more civilian factories than there are.
            cons=min(wanted,t-g)
            free=t-g-cons-imp
            row=dict(owned=n,from_trade=tr,total=t,given_to_overlord=g,trade_imports=imp,consumer_goods=cons,in_use=min(t,g+imp+cons),unused=max(free,0),for_construction=max(free,0))
            notes=[]
            if wanted>cons:
                row['consumer_goods_wanted']=wanted
                notes.append('consumer goods take every civilian factory left')
            if free<0:
                row['imports_short_by']=-free
                notes.append('the import deals cost more civilian factories than are left')
            if notes:row['note']='; '.join(notes)
            return row
        def ends(label):
            # (lowest, highest) Owned of one kind: equal when panel_owned holds the number.
            if po.get(label) is not None:return po[label],po[label]
            n=owned.get(label) or 0;nc=(owned.get('in_non_core_states') or {}).get(label) or 0;off=(owned.get('offsite') or {}).get(label) or 0
            return n-nc+off,n+off
        (low,high),(mil_low,mil_high)=ends('civilian'),ends('military')
        out=dict(overlord_factor=over,consumer_goods_share=cg['share'],consumer_goods_base=dict(civilian_after_overlord_plus_military=None,military=mil_low if mil_low==mil_high else None),
                 formula='see field_notes.construction_panel')
        if over_unread:out['overlord_factor_not_counted']=over_unread
        if trade:
            out['from_trade']=trade
            if trade.get('import_cost_from'):
                out['imports_note']=('trade_imports is estimated from the imported units: the save holds no deals for them. The game pays per deal; '
                                     'read the trade screen.')
            elif trade.get('import_cost_unknown_deals'):
                out['imports_note']=f"trade_imports leaves out {trade['import_cost_unknown_deals']} import deal(s) whose cost the save does not hold; read the trade screen."
            if trade.get('factories_unknown_deals'):
                out['exports_note']=f"from_trade leaves out {trade['factories_unknown_deals']} export deal(s) whose price the save does not hold; read the trade screen."
        else:out['from_trade_unknown']='the save holds no exported resources block; factories from trade are not added'
        # Factories that panel_owned leaves out are missing from every row below as well.
        gaps=[po[k] for k in ('not_counted','not_counted_occupied') if po.get(k)]
        if gaps:
            out['not_counted']=gaps
            out['not_counted_note']='Owned, Total, Consumer Goods and for_construction leave these factories out: where the game counts a share of them its figures are higher.'
        if (low,mil_low)==(high,mil_high):
            out['estimate']=panel(low,mil_low)
            e=out['estimate'];out['consumer_goods_base']['civilian_after_overlord_plus_military']=e['total']-e['given_to_overlord']+mil_low
            out['if_owned']=[out['estimate']]
            if po.get('on_rounding_edge'):
                out['if_owned']=[panel(n,mil_low) for n in po['owned_either']]
                out['note_rounding']=po['on_rounding_edge']
            return out
        out['if_owned']=[panel(low,mil_low),panel(high,mil_high)]
        out['note']=(f'Owned is between {low} (no factory in an owned non-core state counted) and {high} (all counted): the game\'s non-core factory rule could not be read. '
                     'Read Owned in the game and use that row, or the formula.')
        return out

    def consumer_goods_share(self,c):
        """The share of civilian factories that goes to consumer goods, from the country's ideas and laws:
        the summed consumer_goods_expected_value (the economy law) x the product of (1 + consumer_goods_factor) over
        every source, stability effect included (at the estimated stability, stability_effect). The game applies it to
        the factories left after any share given to the overlord (plus military factories). Held sources whose value
        the save does not hold are named in not_counted."""
        gd=self.game
        if gd is None:return None
        from .ingredients import held_sources,lines_for
        tag=next((k for k,b in named_children(self.root.block('countries')) if b is c),None)
        held,_=held_sources(self,tag,c) if tag else ([],[])
        expected=0.0;factor=0.0;product=1.0;parts=[]
        for src in held:
            e=number(src['values'].get('consumer_goods_expected_value'));f=number(src['values'].get('consumer_goods_factor'))
            if e:expected+=e;parts.append(dict(name=src['name'],expected_value=e))
            if f:factor+=f;product*=1+f;parts.append(dict(name=src['name'],factor=f))
        if not expected:return None
        eff=self.stability_effect(tag,c) if tag else None
        sf=number(eff['modifiers'].get('consumer_goods_factor')) if eff else None
        if sf:factor+=sf;product*=1+sf;parts.append(dict(name=f"Stability ({eff['stability_pct']} %)",factor=round(sf,4)))
        # The game multiplies the consumer goods factors ("Factors multiplied together"), rather than summing them;
        # NProduction minimum share and count come from the defines.
        low=self.game.define_number('NProduction.MINIMUM_NUMBER_OF_FACTORIES_TAKEN_BY_CONSUMER_GOODS_PERCENT',None)
        share=expected*product
        out=dict(share=round(max(share,low) if low else share,4),expected_value=round(expected,3),factors_multiplied=round(product,4),factor=round(factor,3),from_ideas=parts,
                 note='consumer goods = floor(share x (civilian factories after any overlord share, trade included, + military factories)); '
                      'the factors are multiplied, the stability effect is scaled as in the game.')
        if low and share<low:out['minimum_share']=low
        # Held sources whose value for either modifier the save does not hold: left out of share, so they are named.
        unread=list(dict.fromkeys(x for m in ('consumer_goods_expected_value','consumer_goods_factor') for x in lines_for(self,tag,c,m)[1])) if tag else []
        if unread:out['not_counted']=unread
        return out

    def production(self,tag,c,limit):
        prod=c.block('production');eq=self.equipment();mios=[]
        for key,b in named_children(child(prod,'industrial_organisations')):
            traits=[];cut_traits=False
            for x in b.values('trait'):
                if isinstance(x,Block):
                    text=x.raw(301)
                    if len(text)>300:
                        # A long saved trait block is shown up to its last whole token, and the row says so.
                        text=text[:300].rsplit(None,1)[0];cut_traits=True
                    x=' '.join(text.split())
                traits.append(x)
            row=dict(key=key,name=self.mio_name(key) if self.game is not None else None,id=identifier(b),size=b.get('size'),funds=b.get('funds'),traits=traits)
            if cut_traits:row['traits_truncated']=True
            # Traits the country has bought for the organisation: one saved `unlocked = { trait = … }` each.
            tokens=[t for t in (u.get('trait') for u in b.blocks('unlocked')) if isinstance(t,str)]
            known=self.game.mio_traits(key) if self.game is not None else {}
            row['traits_unlocked']=[dict(key=t,**{k:v for k,v in known.get(t,{}).items() if v}) for t in tokens]
            row['traits_unlocked_count']=len(tokens)
            mios.append(row)
        deficits=Counter()
        def lines(kind):
            result=[]
            for b in blocks(prod,kind):
                eid=identifier(b.block('equipment_variant_index'));design=eq.get(eid,{})
                resources=[]
                rb=b.block('resources')
                # Preserve anonymous resource records as well as repeated named records.
                if rb is not None:
                    candidates=[x for _,x in rb.children()]
                    if rb.get('resource') is not None:candidates.append(rb)
                    for r in candidates:
                        name=r.get('resource');need=number(r.get('need'))
                        resources.append(r.scalars())
                        if name and need is not None and need>0:deficits[str(name)]+=need
                result.append(dict(priority=b.get('priority'),equipment_id=eid,equipment_name=design.get('name'),archetype=design.get('archetype'),active_factories=b.get('active_factories'),requested_factories=b.get('requested_factories'),speed_raw=b.get('speed'),cost_raw=b.get('cost'),produced_raw=b.get('produced'),speed_cost_ratio=ratio(b.get('speed'),b.get('cost')),avg_efficiency_pct=average_efficiency(bare(b.block('factory_efficiencies')),b.get('active_factories')),resources=resources,mio_id=identifier(b.block('industrial_manufacturer'))))
            return result
        military=lines('military_lines');naval=lines('naval_lines')
        queue=[]
        for b in blocks(child(prod,'general_lines'),'building'):
            sub=b.block('building')
            row=dict(priority=b.get('priority'),type=value(sub,'template'),state=value(sub,'location'),amount=b.get('amount'),active_factories=b.get('active_factories'),progress_pct=ratio(b.get('produced'),b.get('cost'),100),speed_raw=b.get('speed'),cost_raw=b.get('cost'))
            self.queue_location(row)
            queue.append(row)
        stock=[];totals=Counter()
        for b in blocks(child(prod,'equipments'),'equipment'):
            eid=identifier(b);design=eq.get(eid,{})
            amount=number(b.get('amount'));arch=design.get('archetype',f'unknown_{eid}')
            stock.append(dict(equipment_id=eid,name=design.get('name'),archetype=arch,amount=amount))
            if amount is not None:totals[str(arch)]+=amount
        energy=child(prod,'energy_production_cost')
        # Coal is also the energy resource (NGame.ENERGY_RESOURCE): an unmet energy need is a
        # coal deficit even when no production line explicitly lists coal.
        coal_missing=number(value(energy,'need'))
        if coal_missing and coal_missing>0:deficits['coal']=round(deficits.get('coal',0)+coal_missing,1)
        # No production block: nothing is known. A production block without lines of a kind: no factory works on that kind.
        total=lambda rows,key:None if prod is None else numbers_sum(x[key] for x in rows) if rows else 0
        factory=dict(active_military=total(military,'active_factories'),requested_military=total(military,'requested_factories'),active_dockyards=total(naval,'active_factories'),requested_dockyards=total(naval,'requested_factories'),active_civs_on_construction=total(queue,'active_factories'),coal_energy_used=value(energy,'amount'),coal_energy_missing=value(energy,'need'),resource_deficits=dict(deficits))
        owned=self.factories_owned(tag,c)
        if owned:factory['factories_owned']=owned
        cg=self.consumer_goods_share(c)
        if cg:factory['consumer_goods']=cg
        panel=self.construction_panel(tag,c,owned,cg,self.trade_factories(c))
        if panel:factory['construction_panel']=panel
        for name,rows in [('military',military),('dockyards',naval),('civs',queue)]:
            factory[name+'_active_observed_sum']=finite(sum(number(x['active_factories']) or 0 for x in rows)) if prod is not None else None
            factory[name+'_active_missing_records']=sum(x['active_factories'] is None for x in rows) if prod is not None else None
        designs=sorted([x for x in eq.values() if x.get('creator')==tag and not x['obsolete'] and not x['is_frame']],key=lambda x:(not bool(x.get('modules')),-(number(x.get('version')) or 0)))
        designs[:limit]=[self.design_with_stats(x) for x in designs[:limit]]
        return dict(layout_present=prod is not None,field_notes=PRODUCTION_FIELD_NOTES,factory_summary=factory,military_lines=bounded(military,limit),naval_lines=bounded(naval,limit),construction_queue=bounded(queue,limit),stockpile_totals_by_archetype=dict(totals),stockpile_in_storage=bounded(stock,limit),equipment_designs=bounded(designs,limit),military_industrial_organisations=bounded(mios,limit),evidence='country/production and global equipments; observed factory sums exclude records with missing active counts; factory totals are absent when the country has no production block and 0 when it has one without lines of that kind. speed_cost_ratio is arithmetic on saved raw values, not a verified per-day output prediction. equipment_name / name = the design\'s saved name, or the in-game name of its type when the player never named it (archetype keeps the key). equipment_designs: stats and mission_stats are computed from the installed game files (chassis/hull base + modules + design_team_bonus). military_industrial_organisations: traits_unlocked = the traits bought for the organisation (saved unlocked records) with their in-game name and the bonus rule from the game files; traits_unlocked_count against size shows unspent growth; traits = the saved trait records, a block longer than 300 characters cut at a whole token (traits_truncated)')

    def air_base_label(self,bid):
        """What a wing's base_id is: a carrier (ship, task force, deck capacity) or the airfields of a state.
        None when the save has no record for the id."""
        rec=self.air_bases().get(bid)
        if rec is None:return None
        if rec['carrier'] is not None:
            ship=self.ship_index().get(rec['carrier'],{})
            return dict(kind='carrier',ship=ship.get('name'),ship_class=ship.get('ship_class'),task_force=ship.get('task_force'),capacity=rec['capacity'])
        if rec['state'] is not None:
            return dict(kind='airfield',state=self.state_name(rec['state']),state_id=rec['state'],capacity=rec['capacity'])
        return None

    def air(self,c,limit):
        units=c.block('units');source=first_block(c,'air_wings','airforce')
        wings=blocks(units,'air_wing')+blocks(source,'air_wing')+blocks(c,'air_wing')
        rows=[dict(name=w.get('name'),id=identifier(w),base=w.get('base'),location=w.get('location'),count=w.get('count'),scalars=w.scalars()) for w in wings]
        tag=next((k for k,b in named_children(self.root.block('countries')) if b is c),None)
        strategic=child(self.root.block('strategic_air'),tag) if tag else None
        equipment=self.equipment()
        for pool in blocks(strategic,'air_wing_pool'):
            for w in pool.blocks('air_wings'):
                mission=w.block('mission')
                loadout=[dict(equipment_id=identifier(x),name=equipment.get(identifier(x),{}).get('name'),amount=x.get('amount')) for x in blocks(w.block('equipment'),'equipment')]
                rows.append(dict(id=identifier(w),name=w.get('name'),definition=pool.get('definition'),base_id=identifier(pool.block('air_base')),base=self.air_base_label(identifier(pool.block('air_base'))),count=w.get('count'),mission=scalars(mission),effectiveness_pct=percentage(value(mission,'effectiveness')),equipment=loadout))
        counts=Counter()
        for w in rows:
            if number(w.get('count')) is not None:counts[str(w.get('definition') or 'unknown')]+=w['count']
        regions=self.air_balance(tag) if tag else []
        present=strategic is not None or bool(wings)
        # No wing layout in the save: how many wings fly a mission is unknown, like aircraft_total.
        return dict(layout_present=present,active_mission_wings=sum(1 for x in rows if x.get('mission',{}).get('active')=='yes') if present else None,region_balance=regions,wings=bounded(rows,limit),aircraft_by_type=dict(counts),aircraft_total=sum(counts.values()) if strategic is not None or wings else None,coverage='recognized wing pools and air_wing blocks; absent layouts remain unknown',evidence='strategic_air/TAG/air_wing_pool/air_wings and country air_wing layouts. base = what base_id is, from strategic_air/air_base: kind carrier (ship name when the save holds one, ship_class, task_force, capacity = planes the deck holds) or kind airfield (state, capacity = planes the state\'s air bases hold); absent when the save has no record for the id. region_balance: the strategic regions where this country flies an active mission (not cut by limit), with the summed effective air superiority per side: own, allied (faction members, the country\'s subjects and its overlord) and enemy (at war); a side whose wings have no saved superiority has no superiority value (superiority_unknown_wings counts them) and friendly_share_pct is then left out')

    def air_balance(self,tag,regions=None,all_regions=False):
        # Sum active-mission effective_air_superiority per strategic region and side,
        # across every country's wings (save data exceeds in-game fog of war).
        # all_regions: also regions where the player has no wings (for a named region).
        enemies=self.enemies_of(tag);allies=self.own_side(tag)
        # Subjects and the overlord fight on the same side whether or not a faction holds them.
        rel=self.relations_of(tag);allies=allies|((rel['subjects']|rel['overlords'])-enemies)
        wanted=regions;regions={}
        for owner,pools in named_children(self.root.block('strategic_air')):
            side='own' if owner==tag else 'allied' if owner in allies else 'enemy' if owner in enemies else ('neutral' if all_regions else None)
            if side is None:continue
            for pool in blocks(pools,'air_wing_pool'):
                for w in pool.blocks('air_wings'):
                    m=w.block('mission')
                    if m is None or m.get('active')!='yes' or m.get('strategic_region') is None:continue
                    if wanted is not None and m.get('strategic_region') not in wanted:continue
                    r=regions.setdefault(m.get('strategic_region'),{})
                    entry=r.setdefault(side,dict(superiority=0.0,valued=0,unvalued=0,planes=0,missions=Counter()))
                    # A mission without a saved value is unknown, not 0: it is counted apart and never summed.
                    sup=number(m.get('effective_air_superiority'))
                    if sup is None:entry['unvalued']+=1
                    else:entry['superiority']+=sup;entry['valued']+=1
                    # A saved 0 is a known value; the wing size stands in only when no effective count is saved.
                    planes=number(m.get('effective_planes_count'))
                    entry['planes']+=planes if planes is not None else number(w.get('count')) or 0
                    entry['missions'][str(m.get('executing_mission','unknown'))]+=1
        out=[]
        for rid,sides in regions.items():
            if 'own' not in sides and not all_regions:continue
            row=dict(region=self.region_label(rid),id=rid)
            for k,v in sides.items():
                side_row=dict(superiority=round(v['superiority'],1) if v['valued'] else None,planes=v['planes'],missions=dict(v['missions']))
                if v['unvalued']:side_row['superiority_unknown_wings']=v['unvalued']
                row[k]=side_row
            friendly=sum(sides[k]['superiority'] for k in ('own','allied') if k in sides)
            hostile=sides.get('enemy',{}).get('superiority',0)
            # A share over a sum that leaves wings out would look exact and be wrong.
            unvalued=sum(sides[k]['unvalued'] for k in ('own','allied','enemy') if k in sides)
            row['friendly_share_pct']=round(friendly/(friendly+hostile)*100,1) if friendly+hostile>0 and not unvalued else None
            if unvalued:row['friendly_share_note']=f'{unvalued} wing(s) on a mission here have no saved air superiority: the share is unknown'
            out.append(row)
        out.sort(key=lambda r:(r['friendly_share_pct'] if r['friendly_share_pct'] is not None else 101))
        return out

    def doctrine_record(self,tag):
        # Root doctrine/countries holds each country's folders: grand doctrine and,
        # per track (in the grand doctrine's track order), subdoctrine, rewards, mastery.
        for x in (child(self.root.block('doctrine'),'countries') or Block('')).entries():
            if isinstance(x.value,Block) and x.value.get('country')==tag:return x.value
        return None

    class DoctrineState(tuple):
        """(grand doctrines, subdoctrines, rewards) plus where they were read: source is 'record' (the save's
        doctrine/countries record: complete) or 'unit_modifiers' (the fallback: only doctrines that carry unit
        modifiers, so a doctrine missing from it is unknown, not inactive)."""
        source=None

    def doctrine_state(self,c,tag=None):
        tag=tag or next((k for k,b in named_children(self.root.block('countries')) if b is c),None)
        rec=self.doctrine_record(tag) if tag else None
        grand,subs,rewards=[],[],{}
        def state(source):
            out=self.DoctrineState((grand,subs,rewards));out.source=source
            return out
        if rec is not None:
            for f in [x.value for x in (rec.block('folder') or Block('')).entries() if isinstance(x.value,Block)]:
                if f.get('grand_doctrine'):grand.append(f.get('grand_doctrine'))
                for t in [y.value for y in (f.block('tracks') or Block('')).entries() if isinstance(y.value,Block)]:
                    if t.get('sub_doctrine'):
                        subs.append(t.get('sub_doctrine'));rewards[t.get('sub_doctrine')]=number(t.get('rewards')) or 0
            return state('record')
        # Fallback: unit_modifiers lists only doctrines that carry unit modifiers.
        for b in [x for x in (child(c.block('deployment'),'unit_modifiers') or Block('')).entries() if isinstance(x.value,Block) and x.key is None]:
            v=b.value;t,i=v.get('type'),v.get('id')
            if not i:continue
            if t=='grand_doctrine' and i not in grand:grand.append(i)
            elif t=='sub_doctrine' and i not in subs:subs.append(i)
            elif t=='rewards':rewards[i]=rewards.get(i,0)+1
        return state('unit_modifiers')

    @staticmethod
    def experience_shown(x):
        """Saved experience for display, cut (not rounded) to one decimal: 19.96 must not read as the 20 a spirit costs."""
        return math.floor(x*10+1e-9)/10

    def doctrines(self,c,limit=20,full_spirits=False,spirits=True):
        """The country's doctrines by folder and track, with Officer Corps spirits. limit bounds the alternatives
        listed per track (alternatives_total says how many exist)."""
        from .gamefiles import render,cut
        tag=next((k for k,b in named_children(self.root.block('countries')) if b is c),None)
        rec=self.doctrine_record(tag) if tag else None
        xp=c.block('experience_status')
        exp={k:self.experience_shown(number(value(xp,k+'_experience'))) for k in ('army','navy','air') if number(value(xp,k+'_experience')) is not None}
        # Without a doctrine/countries record only deployment/unit_modifiers is left: it lists
        # just the doctrines that carry unit modifiers and no mastery, so it can be incomplete.
        FALLBACK='deployment/unit_modifiers'
        fb_g,fb_s,_=self.doctrine_state(c,tag) if rec is None else ([],[],{})
        if self.game is None:
            g,s=(fb_g,fb_s) if rec is None else self.doctrine_state(c,tag)[:2]
            source='Save doctrine/countries record' if rec is not None else f'No doctrine/countries record for this country in the save; read from {FALLBACK}, which lists only doctrines that carry unit modifiers (the list can be incomplete)'
            return dict(layout_present=rec is not None,grand_doctrines=g,subdoctrines=s,experience=exp,evidence=source+'; install the game folder for names, tracks and rewards')
        idx=self.game.index();gd,sd=idx['grand_doctrine'],idx['subdoctrine']
        dflt=next((r['text'] for k,r in idx['define'].items() if k.endswith('DEFAULT_REWARD_MASTERY')),'100')
        default_cost=float(str(dflt).split()[0].rstrip(',')) if str(dflt).split() and str(dflt).split()[0].rstrip(',').replace('.','',1).isdigit() else 100.0
        def name(kind,k):return self.game.display_name(kind,k,idx[kind].get(k,{})) or k
        def track_keys(g):
            b=gd.get(g,{}).get('block')
            return list(b.block('tracks').bare()) if b is not None and b.block('tracks') is not None else []
        def track_row(t,st,chosen):
            # t: the game's track key (None when the save holds a track the game does not list);
            # st: the saved track (None in the unit-modifier fallback); chosen: subdoctrine key.
            row=dict(track=name('doctrine_track',t) if t else None)
            mastery=number(st.get('mastery')) if st is not None else None
            daily=number(st.get('daily_mastery')) if st is not None else None
            # A value the save does not hold stays absent: it is unknown, not 0.
            if mastery is not None:row['mastery']=round(mastery,1)
            if daily is not None:row['daily_mastery']=round(daily,3)
            if st is not None and number(st.get('mastery_bank')):row['mastery_bank']=round(number(st.get('mastery_bank')),1)
            if chosen:
                row.update(subdoctrine=name('subdoctrine',chosen),key=chosen)
                rb=sd.get(chosen,{}).get('block');rlist=list(rb.block('rewards').children()) if rb is not None and rb.block('rewards') is not None else []
                if chosen not in sd:row['not_in_game_files']=True
                if st is None:row['source']=FALLBACK
                else:
                    got=int(number(st.get('rewards')) or 0)
                    row.update(rewards=f'{got}/{len(rlist)}' if chosen in sd else f'{got}/?',rewards_unlocked=[self.game.name(f'{chosen}_{k}') or k for k,_ in rlist[:got]])
                    if got<len(rlist):
                        # Mastery is cumulative; each reward costs its `mastery` (0 is a real cost) or the default.
                        costs=[number(x.get('mastery')) for _,x in rlist[:got+1]]
                        total=sum(default_cost if x is None else x for x in costs)
                        nb=rlist[got][1];effects=[f'{e.key} {e.operator} '+('{ '+render(e.value)+' }' if isinstance(e.value,Block) else str(e.value)) for e in nb.entries() if e.key and e.key!='mastery']
                        row['next_reward']=dict(name=self.game.name(f'{chosen}_{rlist[got][0]}') or rlist[got][0])
                        if mastery is not None:
                            need=total-mastery
                            row['next_reward']['mastery_needed']=round(max(need,0),1)
                            # Days until the threshold is reached: always rounded up.
                            if daily and daily>0 and need>0:row['next_reward']['days_at_current_rate']=math.ceil(round(need/daily,6))
                        # Whole effects only, up to about 200 characters: a cut never ends inside a value, and it is flagged.
                        shown=[]
                        for e in effects:
                            if shown and len(' '.join(shown+[e]))>200:break
                            shown.append(e)
                        eff,dropped=cut(' '.join(shown),200) if len(shown)==1 else (' '.join(shown),False)
                        row['next_reward']['effects']=eff
                        if dropped or len(shown)<len(effects):
                            row['next_reward']['effects_truncated']=True
                            row['next_reward']['effects_total']=len(effects)
            else:
                row['subdoctrine']=None
            if t:
                alts=list(dict.fromkeys(name('subdoctrine',s) for s,r in sd.items() if r.get('track')==t and s!=chosen))
                row['alternatives']=alts[:limit]
                if len(alts)>limit:row['alternatives_total']=len(alts)
            return row
        game_folders=sorted({r.get('folder') for r in gd.values() if r.get('folder')})
        saved={}
        for f in [x.value for x in ((rec.block('folder') if rec is not None else None) or Block('')).entries() if isinstance(x.value,Block)]:
            saved[f.get('folder')]=f
        # A saved folder whose key the game does not use still belongs to the game folder of its grand doctrine.
        moved={}
        for key,f in saved.items():
            home=gd.get(f.get('grand_doctrine'),{}).get('folder')
            if key not in game_folders and home and home not in saved and home not in moved:moved[home]=key
        folders=[];open_folders=[];placed_g=set();placed_s=set()
        def folder_row(folder,f):
            g=f.get('grand_doctrine');keys=track_keys(g)
            saved_tracks=[y.value for y in (f.block('tracks') or Block('')).entries() if isinstance(y.value,Block)]
            # A saved track belongs to the track its subdoctrine has in the game files; the saved position decides
            # only for a track without a subdoctrine or with one the game files do not know.
            slot={};rest=[]
            for i,st in enumerate(saved_tracks):
                home=sd.get(st.get('sub_doctrine'),{}).get('track')
                if home in keys and home not in slot:slot[home]=(i,st)
                else:rest.append((i,st))
            for t in keys:
                if t not in slot and rest and rest[0][0]<len(keys):slot[t]=rest.pop(0)
            tracks=[]
            for n,t in enumerate(keys):
                i,st=slot.get(t,(n,None))
                chosen=st.get('sub_doctrine') if st is not None else None
                tracks.append(track_row(t,st,chosen))
                if i!=n:tracks[-1]['saved_position']=f'saved as track {i+1} of this folder; saved tracks are placed by the track their subdoctrine has in the game files'
                # Two saved tracks whose subdoctrines share one game track: the second can only be placed by position.
                if chosen and sd.get(chosen,{}).get('track') not in (None,t):tracks[-1]['track_mismatch']='the game files put this subdoctrine on another track; milestone flags are left out'
            for _,st in rest:
                # Saved tracks the installed game does not list for this grand doctrine are shown as saved.
                chosen=st.get('sub_doctrine');row=track_row(sd.get(chosen,{}).get('track') if chosen else None,st,chosen)
                row['unmatched']='saved track that the installed game does not list for this grand doctrine'
                tracks.append(row)
            # A track's milestone is the grand doctrine's reward for completing it (all its rewards unlocked).
            row_tracks=set(self.game.battalion_row_milestones().get(g,()))
            for t,tr in zip(keys,tracks):
                if tr.get('track_mismatch'):continue
                got,_,total=str(tr.get('rewards') or '').partition('/')
                if got.isdigit() and total.isdigit() and int(total)>0:tr['milestone_reached']=int(got)>=int(total)
                if t in row_tracks:tr['milestone_adds_battalion_row']=True
            row=dict(folder=folder,grand_doctrine=name('grand_doctrine',g),key=g,tracks=tracks)
            if g not in gd:row['not_in_game_files']=True
            return row
        def open_row(folder,options):
            row=dict(folder=folder)
            f_recs=[r for r in gd.values() if isinstance(r,dict) and r.get('folder')==folder and isinstance(r.get('block'),Block)]
            costs=list(dict.fromkeys(number(r['block'].get('xp_cost')) for r in f_recs if number(r['block'].get('xp_cost')) is not None))
            types=list(dict.fromkeys(r['block'].get('xp_type') for r in f_recs if isinstance(r['block'].get('xp_type'),str)))
            if len(costs)==1:row['xp_cost']=costs[0]
            elif len(costs)>1:row['option_costs']={name('grand_doctrine',k):number(r['block'].get('xp_cost')) for k,r in gd.items() if isinstance(r,dict) and r.get('folder')==folder and isinstance(r.get('block'),Block) and number(r['block'].get('xp_cost')) is not None}
            if len(types)==1:row['xp_type']=types[0]
            row['options']=options
            return row
        for folder in game_folders:
            options=list(dict.fromkeys(name('grand_doctrine',k) for k,r in gd.items() if r.get('folder')==folder))
            if rec is None:
                g=next((k for k in fb_g if gd.get(k,{}).get('folder')==folder),None)
                if not g:open_folders.append(open_row(folder,options));continue
                placed_g.add(g);tracks=[]
                for t in track_keys(g):
                    chosen=next((s for s in fb_s if sd.get(s,{}).get('track')==t and s not in placed_s),None)
                    if chosen:placed_s.add(chosen)
                    tracks.append(track_row(t,None,chosen))
                folders.append(dict(folder=folder,grand_doctrine=name('grand_doctrine',g),key=g,tracks=tracks,source=FALLBACK));continue
            f=saved[folder] if folder in saved else (saved[moved[folder]] if folder in moved else None)
            if f is None or not f.get('grand_doctrine'):
                open_folders.append(open_row(folder,options));continue
            row=folder_row(folder,f)
            if folder not in saved:row['saved_folder']=moved[folder]
            folders.append(row)
        for key,f in saved.items():
            # Folders the save holds and the installed game does not define: reported as saved.
            if key in game_folders or key in moved.values():continue
            if f.get('grand_doctrine'):folders.append(dict(folder_row(key,f),not_in_game_files=True))
            else:open_folders.append(dict(folder=key,options=[],not_in_game_files=True))
        if rec is None:
            unplaced=dict(grand_doctrines=[g for g in fb_g if g not in placed_g],subdoctrines=[s for s in fb_s if s not in placed_s])
        else:unplaced=None
        cost=[dict(folder=x.value.get('folder'),cost_factor=x.value.get('cost_factor'),uses=x.value.get('uses'),source=self.game.name(x.value.get('name') or '') or x.value.get('name')) for x in ((rec.block('cost_reduction') if rec is not None else None) or Block('')).entries() if isinstance(x.value,Block)]
        for x in cost:x['applies_to']='XP cost of grand doctrines and subdoctrines in this folder (common/doctrines documentation); uses = purchases left'
        if rec is not None:evidence='Save doctrine/countries record (grand doctrine per folder; per track: subdoctrine, rewards unlocked, mastery, daily mastery); names and rewards from the installed game (common/doctrines). Saved folders, grand doctrines or tracks the installed game does not list are shown as saved and marked not_in_game_files / unmatched. Details: hoi4_lookup_game_data(kind="subdoctrine"|"grand_doctrine").'
        else:evidence=f'No doctrine/countries record for this country in the save. Grand doctrines and subdoctrines are read from {FALLBACK}, which lists only doctrines that carry unit modifiers: the list can be incomplete, mastery and rewards are unknown, and a folder under no_grand_doctrine or a track without a subdoctrine is not confirmed empty. unplaced holds saved keys the installed game does not put in a folder or track. Names from the installed game (common/doctrines).'
        out=dict(layout_present=rec is not None,folders=folders,no_grand_doctrine=open_folders,unplaced=unplaced if unplaced and any(unplaced.values()) else None,cost_reductions=cost,experience=exp,evidence=evidence)
        if spirits and tag and self.game is not None and self.game.index()['idea']:
            spirits=self.officer_corps_spirits(tag,c,full=full_spirits)
            if spirits:
                out['officer_corps_spirits']=spirits
                out['officer_corps_detail']=('full: every candidate with modifiers, failed and unknown requirements' if full_spirits else
                    'short: the active spirit in full, candidates with key, name and ready only, xp_cost only where it differs from the slot xp_cost. fields=["spirits"] gives every candidate with modifiers and requirements; hoi4_lookup_game_data(query=<key>) gives one.')
        return out

    SPIRIT_SLOTS=(
        ('academy_spirit',('academy_spirit','army_academy_spirit'),'army'),
        ('army_spirit',('army_spirit',),'army'),
        ('division_command_spirit',('division_command_spirit',),'army'),
        ('naval_academy_spirit',('naval_academy_spirit',),'navy'),
        ('navy_spirit',('navy_spirit',),'navy'),
        ('naval_command_spirit',('naval_command_spirit',),'navy'),
        ('air_force_spirit',('air_force_spirit',),'air'),
        ('air_force_command_spirit',('air_force_command_spirit',),'air'),
    )

    SPIRIT_SHORT=('key','name','xp_cost','ready')

    def officer_corps_spirits(self,tag,c,exp=None,full=True):
        """Officer Corps spirits by slot (army, navy, air): the active spirit and the candidate spirits
        unlocked for this country's doctrines and government, with XP cost, modifiers and custom tooltips."""
        from .actions import MAX_FAILED,MAX_UNKNOWN,WORD,_context,_listed,_requirements,_rule_text
        from .triggers import combine_and,evaluate
        gd=getattr(self,'game',None)
        if gd is None or not gd.index()['idea']:return None
        if exp is None:
            # The saved value as it is: the cost is compared with what the country has, not with a rounded display value.
            xp=c.block('experience_status')
            exp={k:number(value(xp,k+'_experience')) for k in ('army','navy','air') if number(value(xp,k+'_experience')) is not None}
        ideas=set(bare(child(c.block('politics'),'ideas')))
        idx=gd.index()['idea'];slot_costs=gd.idea_slot_costs();ctx=_context(self,tag,c)
        def spirit_info(key,rec,slot_cost,branch):
            b=rec['block'];cost=number(b.get('cost'))
            if cost is None:cost=slot_cost
            row=dict(key=key,name=gd.name(key) or key,xp_cost=cost,xp_type=branch)
            mod=b.block('modifier')
            if mod is not None:
                mods={k:v for k,v in mod.scalars().items() if k!='custom_modifier_tooltip'}
                if mods:row['modifiers']=mods
                tts=[gd.name(t) or t for t in mod.values('custom_modifier_tooltip') if isinstance(t,str)]
                if tts:row['custom_tooltips']=tts
            rb=b.block('research_bonus')
            if rb is not None and rb.scalars():row['research_bonus']=dict(rb.scalars())
            return row
        out={}
        order={'yes':0,'unknown':1,'no':2}
        for slot_key,cat_names,branch in self.SPIRIT_SLOTS:
            slot_cost=slot_costs.get(slot_key,20 if 'academy' in slot_key else (35 if slot_key in ('army_spirit','navy_spirit') else 50))
            have_xp=exp.get(branch)
            active_key=next((i for i in ideas if idx.get(i,{}).get('category') in cat_names),None)
            active=spirit_info(active_key,idx[active_key],slot_cost,branch) if active_key and active_key in idx else (dict(key=active_key,name=active_key) if active_key else None)
            candidates=[]
            for key,rec in idx.items():
                if rec.get('category') not in cat_names or key==active_key:continue
                b=rec['block']
                if evaluate(b.block('allowed'),ctx) is False or evaluate(b.block('visible'),ctx) is False:continue
                reqs=_requirements(b.block('allowed'),ctx,keep_from=True)+_requirements(b.block('visible'),ctx,keep_from=True)+_requirements(b.block('available'),ctx,keep_from=True)
                row=spirit_info(key,rec,slot_cost,branch)
                cost=row['xp_cost']
                # A cost that cannot be checked (the save holds no experience for this branch) is unknown, not met.
                results=[r for _,r in reqs]+([have_xp>=cost if have_xp is not None else None] if cost is not None else [])
                ready=combine_and(results)
                row['ready']=WORD[ready]
                failed=[_rule_text(e) for e,r in reqs if r is False]
                if cost is not None and have_xp is not None and have_xp<cost:failed.append(f'{branch} experience {math.floor(have_xp*100+1e-9)/100:g} < {cost:g}')
                _listed(row,'failed',failed,MAX_FAILED)
                unknown=[_rule_text(e) for e,r in reqs if r is None]
                if cost is not None and have_xp is None:unknown.append(f'{branch} experience is not in the save (cost {cost:g})')
                _listed(row,'unknown',unknown,MAX_UNKNOWN)
                candidates.append(row)
            candidates.sort(key=lambda r:(order.get(r['ready'],1),r['key']))
            # Short rows: xp_cost only where it differs from the slot's cost.
            if not full:candidates=[{k:r[k] for k in self.SPIRIT_SHORT if k in r and not (k=='xp_cost' and r[k]==slot_cost)} for r in candidates]
            if active or candidates:
                out[slot_key]=dict(branch=branch,xp_cost=slot_cost,active=active,available=candidates)
        return out or None

    def territory(self,tag,c,limit):
        # Owned states split into cores and non-cores. Non-core owned states give
        # reduced manpower/factory output and are what core/integration decisions target.
        cb=c.block('cores');clb=c.block('claims');known=cb is not None
        cores={self.state_id(x) for x in bare(cb)}
        claims=[self.state_id(x) for x in bare(clb)]
        owned=[self.state_id(k) for k,b in named_children(self.root.block('states')) if b.get('owner')==tag]
        # Without a saved cores block nothing says which owned states are cores: the split is unknown,
        # so no state is called non-core and the counts stay absent (layout_present is False).
        non_core=[self.state(k) for k in owned if k not in cores] if known else []
        for s in non_core:
            s.pop('owner',None)
            if s.get('controller')==tag:s.pop('controller')
        non_core.sort(key=lambda s:-((s.get('manpower') or 0)/1e6+(s.get('mil') or 0)+(s.get('civ') or 0)+(s.get('dock') or 0)))
        own=set(owned)
        # State ids in numeric order (9, 20, 100), anything else after them as text.
        foreign_cores=sorted((x for x in cores if x not in own),key=lambda x:(not isinstance(x,int),x if isinstance(x,int) else str(x)))
        options=self.core_options(tag,c,non_core) if self.game is not None and known else None
        if options:
            # core_via comes from every option, also from those beyond the rows shown.
            via={}
            for o in options:
                for s in o['states']:via.setdefault(s['id'],[]).append(o['key'])
            for s in non_core:
                if s['id'] in via:s['core_via']=via[s['id']]
        core_owned=[self.state_name(k) for k in owned if k in cores]
        # The plain lists are cut to `limit`; their full sizes are the *_count keys and
        # truncated_lists names the ones that were cut.
        cut=[k for k,n in (('core_owned',len(core_owned)),('core_decisions',len(options or ())),('cores_not_owned',len(foreign_cores)),('claims',len(claims))) if n>limit]
        evidence='country cores/claims and states/<id>/owner. Non-core owned states are sorted by manpower (millions) + factories. Which decision cores a state is in the game files: hoi4_lookup_game_data.'
        if not known:evidence='This country has no saved cores block, so which of its owned states are cores is unknown: core and non-core counts and lists are left out. '+evidence
        return dict(layout_present=known,owned_states=len(owned),core_owned=core_owned[:limit],core_owned_count=len(core_owned) if known else None,core_states=len(cores) if known else None,non_core_owned_count=len(non_core) if known else None,core_decisions=options[:limit] if options else options,core_decisions_count=len(options) if options else None,non_core_owned=bounded(non_core,limit),cores_not_owned=[self.state_label(x) for x in foreign_cores][:limit],cores_not_owned_count=len(foreign_cores) if known else None,claims=[self.state_label(x) for x in claims][:limit],claims_count=len(claims) if clb is not None else None,truncated_lists=cut or None,evidence=evidence)

    def core_options(self,tag,c,non_core):
        # Decisions from the installed game whose effect cores one of these states,
        # with each understood requirement checked against this save (None = unknown).
        # All of them, most actionable first: the caller cuts the list and says so.
        from .gamefiles import core_decisions
        from . import triggers
        from .triggers import evaluate,entry,combine_and,_entries
        notes=getattr(triggers,'IGNORE',())   # tooltip keys: not conditions, and they do not end a chain
        wanted={s['id']:s for s in non_core if isinstance(s['id'],int)}
        rows=[r for r in core_decisions(self.game,tag) if r['states'] & wanted.keys()]
        if not rows:return []
        ctx=self.trigger_context(tag,c);raw_states=ctx['states']
        categories=self.game.index()['decision_category']
        W={True:'yes',False:'no',None:'unknown'}
        def requirements(block):
            # Country-level requirements, as hoi4_get_available_actions reads them: an
            # if / else_if / else chain is one requirement (only the matching branch applies),
            # tooltips are not conditions, and FROM parts are checked per state below.
            es=block.entries() if block is not None else [];found=[];i=0
            while i<len(es):
                k=(es[i].key or '').lower();j=i+1
                if not k or es[i].key=='FROM':i=j;continue
                if k=='if':
                    end=j
                    while end<len(es) and (es[end].key or '').lower() in ('else_if','else',*notes):
                        end+=1
                        if (es[end-1].key or '').lower() in ('else_if','else'):j=end
                results=_entries(es[i:j],ctx,None)
                # No result: a tooltip, or a chain without a matching branch. Nothing is required.
                if results:found.append(dict(rule=' '.join(render_entry(x) for x in es[i:j]),met=combine_and(results)))
                i=j
            return found
        out=[]
        for r in rows:
            b=r['block'];avail=b.block('available');tt=b.block('target_trigger')
            cat=(categories.get(r['category']) or {}).get('block')
            # Whether the country may take the decision at all: its own `allowed` and the
            # category's allowed/visible. A definite no drops the option, like the action list does.
            allowed=combine_and([evaluate(b.block('allowed'),ctx,None),evaluate(cat.block('allowed') if cat is not None else None,ctx,None),evaluate(cat.block('visible') if cat is not None else None,ctx,None)])
            # A decision without a visible block is visible.
            vis=evaluate(b.block('visible'),ctx,None)
            if allowed is False or vis is False:continue
            reqs=requirements(avail)+requirements(b.block('target_root_trigger'))
            cost=number(b.get('cost'));pp=ctx['has_political_power']
            if cost is not None:reqs.append(dict(rule=f'political power >= {cost}',met=None if pp is None else pp>=cost))
            per_state=[e for e in (avail.entries() if avail is not None else []) if e.key=='FROM']
            states=[]
            for sid in sorted(r['states'] & wanted.keys(),key=lambda x:-(wanted[x].get('manpower') or 0)):
                st=raw_states.get(sid,{})
                per=[entry(e,ctx,st) for e in per_state]
                tgt=evaluate(tt,ctx,st)
                failed=[render_entry(x) for e in per_state if isinstance(e.value,Block) for x in e.value.entries() if entry(x,ctx,st) is False]
                row=dict(id=sid,name=wanted[sid].get('name'),ready=combine_and([x['met'] for x in reqs]+per+[tgt]),_state_ok=combine_and(per+[tgt]))
                if failed:row['failed']=failed
                if tgt is not True:row['targetable']=W[tgt]
                states.append(row)
            name=(self.game.name(r['key']) or r['key']).replace('[From.GetName]','<state>').replace('[FROM.GetName]','<state>')
            if all(s.pop('_state_ok') is False for s in states):continue
            for s in states:s.pop('_state_ok',None);s['ready']=W[s['ready']]
            for x in reqs:x['met']=W[x['met']]
            row=dict(key=r['key'],name=name,category=self.game.name(r['category']) or r['category'],visible=W[vis],cost=cost,days_remove=number(b.get('days_remove')),requirements=reqs,states=states)
            if allowed is None:row['allowed']='unknown'
            # max_now: how many of the ready states can be done back-to-back with current stock.
            # 0 when no state can be done now, absent when that is not known.
            ready_states=sum(1 for s in states if s['ready']=='yes')
            if ready_states:
                n=self.repeatable_now(b,ctx,cost)
                row['max_now']=min(n,ready_states) if n is not None else None
            else:row['max_now']=0 if all(s['ready']=='no' for s in states) else None
            out.append(row)
        # Most actionable first: visible, then most ready states.
        out.sort(key=lambda o:(o['visible']!='yes',-sum(1 for s in o['states'] if s['ready']=='yes'),-len(o['states'])))
        return out

    def character_tokens(self):
        """Character id -> script token ("USA_franklin_delano_roosevelt") from the root character_manager."""
        if getattr(self,'_character_tokens',None) is None:
            out={}
            for _,group in named_children(self.root.block('character_manager')):
                for b in blocks(group,'character'):
                    cid=identifier(b);token=b.get('token') or b.get('template')
                    if cid is not None and isinstance(token,str):out[cid]=token
            self._character_tokens=out
        return self._character_tokens

    def character_names(self):
        """Saved display names from character_manager ({by_token, by_id}), for generated leaders and advisors."""
        if getattr(self,'_character_names',None) is None:
            by_tok={};by_id={}
            gd=getattr(self,'game',None)
            for _,group in named_children(self.root.block('character_manager')):
                for b in blocks(group,'character'):
                    raw=b.get('name')
                    if not isinstance(raw,str) or not raw:continue
                    tok=b.get('token') or b.get('template')
                    disp=(gd.name(raw) if gd is not None else None) or (None if raw==tok else raw)
                    if not disp:continue
                    cid=identifier(b)
                    if cid is not None:by_id[cid]=disp
                    if isinstance(tok,str):by_tok.setdefault(tok,disp)
            self._character_names=dict(by_token=by_tok,by_id=by_id)
        return self._character_names

    def character_display_name(self,token,cid=None,idea_token=None,saved_name=None):
        gd=getattr(self,'game',None)
        if gd is not None:
            rec=gd.index()['character'].get(token) if isinstance(token,str) else None
            if rec is not None:
                dn=gd.display_name('character',token,rec)
                if dn and dn!=token:return dn
            for k in (token,idea_token,saved_name):
                if isinstance(k,str) and gd.name(k):return gd.name(k)
        if isinstance(saved_name,str) and saved_name and saved_name!=token:return saved_name
        names=self.character_names() if hasattr(self,'root') and self.root is not None else None
        if names:
            if cid is not None and cid in names['by_id']:return names['by_id'][cid]
            if isinstance(token,str) and token in names['by_token']:return names['by_token'][token]
        return saved_name or token

    CHARACTER_ROLES=('country_leader','advisors','scientist','corps_commander','field_marshal','navy_leader','operative')

    @staticmethod
    def leader_role_block(ch):
        """The country-leader role of a saved character: country_leaders={ country_leader={ ... } } (a container,
        like advisors/advisor) or a bare country_leader={ ... } block. Both are read, by every reader, until a
        real save settles which one the game writes."""
        return child(ch.block('country_leaders'),'country_leader') or ch.block('country_leader')

    def unit_leader_assignments(self,c):
        """Map saved unit-leader ids on theatres/fleets to what they command:
        ((id, type) -> {kind, name} for references saved with a type, {id: {kind, name}} for references
        saved without one). { id=7 type=60 } and { id=7 type=61 } are different leaders, so a typed
        reference is never filed under its bare id."""
        by_pair={};by_id={}
        def add(lid,kind,name):
            if lid is None:return
            uid=identifier(lid);utype=lid.get('type') if isinstance(lid,Block) else None
            if uid is None:return
            rec=dict(kind=kind,name=name)
            if utype is not None:by_pair[(uid,utype)]=rec
            else:by_id.setdefault(uid,rec)
        for t in blocks(c.block('theatres'),'theatre'):
            for fg in t.blocks('field_marshal_group'):add(fg.block('leader'),'army_group',fg.get('name'))
            for og in t.blocks('orders_group'):add(og.block('leader'),'army',og.get('name'))
        for fl in blocks(c.block('units'),'fleet'):add(fl.block('leader'),'fleet',fl.get('name'))
        return by_pair,by_id

    def unit_leaders(self,tag,c):
        """Every field marshal, general and admiral held by `tag` in character_manager, joined with
        their army/army-group/fleet assignment, country/characters status, and role visibility trigger.
        None when the save has no character_manager (unknown, not zero commanders)."""
        cm=self.root.block('character_manager')
        if cm is None:return None
        cache=getattr(self,'_unit_leaders',None)
        if cache is None:cache=self._unit_leaders={}
        ckey=(tag,id(c))
        if ckey in cache:return cache[ckey]
        by_pair,by_id=self.unit_leader_assignments(c)
        cb=c.block('characters')
        status_map={};retired_ids=set()
        if cb is not None:
            for cs in cb.blocks('character_status'):
                cid=identifier(cs.block('character'))
                if cid is not None:status_map[cid]=cs.get('unit_leader')=='yes'
            for rs in cb.blocks('retired_character_status'):
                cid=identifier(rs.block('character'))
                if cid is not None:retired_ids.add(cid)
        gd=getattr(self,'game',None)
        char_defs=gd.index().get('character',{}) if gd is not None else {}
        ctx=None
        from .triggers import evaluate
        word={True:'yes',False:'no',None:'unknown'}
        roster=[];by_leader_key={};by_token={}
        for _,group in named_children(cm):
            for ch in blocks(group,'character'):
                if ch.get('country')!=tag:continue
                cid=identifier(ch.block('id'))
                tok=ch.get('token') or ch.get('template')
                raw_name=ch.get('name') or tok
                disp=(gd.name(raw_name) if gd is not None and isinstance(raw_name,str) else None) or raw_name
                in_roster=status_map.get(cid) if status_map else None
                retired=cid in retired_ids
                for rname in ('field_marshal','corps_commander','navy_leader'):
                    rb=ch.block(rname)
                    if rb is None:continue
                    rid=rb.block('id');uid=identifier(rid);utype=rid.get('type') if rid is not None else None
                    # Joined on the saved (id, type) pair. The bare id decides only when one side was saved
                    # without a type; two typed references that differ in type are two different leaders.
                    ass=by_pair.get((uid,utype)) if utype is not None else None
                    if ass is None and uid is not None:
                        ass=by_id.get(uid)
                        if ass is None and utype is None:ass=next((r for (i,_),r in by_pair.items() if i==uid),None)
                    traits=[x for x in bare(rb.block('traits')) if isinstance(x,str)]
                    trait_names=[(gd.name(t) if gd is not None else None) or t for t in traits]
                    vis=None
                    cdef=char_defs.get(tok) if isinstance(tok,str) else None
                    if cdef is not None:
                        rdef=cdef['block'].block(rname) or (cdef['block'].block('corps_commander') if rname=='field_marshal' else None)
                        vblk=rdef.block('visible') if rdef is not None else None
                        if vblk is not None:
                            if ctx is None:ctx=self.trigger_context(tag,c)
                            vis=word[evaluate(vblk,ctx)]
                    rec=dict(
                        id=cid,leader_id=uid,leader_type=utype,key=tok or disp,name=disp,role=rname,
                        skill=number(rb.get('skill')),attack=number(rb.get('attack_skill')),defense=number(rb.get('defense_skill')),
                        planning=number(rb.get('planning_skill')) if rname!='navy_leader' else None,
                        logistics=number(rb.get('logistics_skill')) if rname!='navy_leader' else None,
                        # An admiral's third and fourth skills are other skills than a general's, so they keep their own names.
                        maneuvering=number(rb.get('maneuvering_skill')) if rname=='navy_leader' else None,
                        coordination=number(rb.get('coordination_skill')) if rname=='navy_leader' else None,
                        traits=traits,trait_names=trait_names,assigned=ass is not None,
                        assigned_to=ass['name'] if ass else None,assigned_kind=ass['kind'] if ass else None,
                        promoted_from_unit=rb.get('promoted_from_unit')=='yes',in_roster=in_roster,retired=retired,visible=vis,
                    )
                    roster.append(rec)
                    if uid is not None:
                        # Keys for the readers of an army's or fleet's leader reference: the exact (id, type) pair;
                        # (id, None) for a reference saved without a type; the bare id only for a leader whose own
                        # id was saved without a type. A typed reference with another type finds nobody.
                        if utype is not None:by_leader_key[(uid,utype)]=rec
                        else:by_leader_key.setdefault(uid,rec)
                        by_leader_key.setdefault((uid,None),rec)
                    if isinstance(tok,str):by_token.setdefault(tok,rec)
        res=dict(roster=roster,by_leader_key=by_leader_key,by_token=by_token)
        cache[ckey]=res
        return res

    @staticmethod
    def _commander_brief(rec,leader_blk=None):
        if rec is None:
            if leader_blk is None:return None
            uid=identifier(leader_blk)
            return dict(leader_id=uid,name=None,note='leader id present in save, but character_manager did not resolve it') if uid is not None else None
        out=dict(name=rec['name'],role=rec['role'],skill=rec['skill'])
        if rec.get('trait_names'):out['traits']=rec['trait_names'][:3]
        return out

    def character_whereabouts(self,token):
        """Where a character is in this save: the country that holds them (country=), their roles, whether
        hired or retired there, army/fleet command assignment for unit leaders, and whether that country still owns land.
        None when character_manager does not hold the character: nobody recruited it, or the save has no
        character_manager at all (then who holds it is unknown; the caller tells the two apart by that block).
        Also flags holders that own no states (for example a defeated civil-war tag)."""
        if getattr(self,'_char_blocks',None) is None:
            self._char_blocks={}
            for _,group in named_children(self.root.block('character_manager')):
                for b in blocks(group,'character'):
                    t=b.get('token') or b.get('template')
                    if isinstance(t,str):self._char_blocks.setdefault(t,[]).append(b)
        found=self._char_blocks.get(token)
        if not found:return None
        out=[]
        owners={b.get('owner') for _,b in named_children(self.root.block('states'))}
        for b in found:
            holder=b.get('country')
            row=dict(held_by=holder,held_by_name=self.country_name(holder) or holder,roles=[r for r in self.CHARACTER_ROLES if b.block(r) is not None or (r=='country_leader' and self.leader_role_block(b) is not None)])
            if 'advisors' in row['roles']:row['advisor_slots']=[a.get('slot') for a in blocks(b.block('advisors'),'advisor')]
            hc=child(self.root.block('countries'),holder) if isinstance(holder,str) else None
            if hc is not None:
                app=self.appointed_advisors(hc)
                if app:
                    if token in app['hired']:row['hired_as']=app['hired'][token]
                    if token in app['retired']:row['retired']=True
                if any(r in row['roles'] for r in ('field_marshal','corps_commander','navy_leader')):
                    ul=self.unit_leaders(holder,hc)
                    urec=ul['by_token'].get(token) if ul is not None else None
                    if urec is not None:
                        row['assigned']=urec['assigned']
                        if urec['assigned_to']:row['assigned_to']=urec['assigned_to'];row['assigned_kind']=urec['assigned_kind']
                        if urec.get('in_roster') is not None:row['in_unit_leader_roster']=urec['in_roster']
                        if urec.get('visible') is not None:row['role_visible']=urec['visible']
                row['holder_owns_land']=holder in owners
                if holder not in owners:row['note']=f'{holder} owns no state in this save (for example a defeated civil-war side), so it cannot use this character.'
            out.append(row)
        return out

    def country_leaders(self,c,ruling_party):
        """The saved party leaders as character tokens: ruling (the ruling party's first leader), ruling_id, all
        (every resolved leader) and all_known (False when a leader id has no known character, so `all` may miss one).
        None when the save cannot settle the ruling leader (no party block, or its id has no known character)."""
        parties=child(c.block('politics'),'parties')
        if parties is None:return None
        tokens=self.character_tokens();ruling=None;ruling_id=None;every=set();complete=True
        for party,b in named_children(parties):
            first=True
            for _,leader in named_children(b.block('country_leader')):
                cid=identifier(leader.block('character'))
                token=tokens.get(cid)
                if token is None:
                    # An unresolved leader makes `all` incomplete; an unresolved first leader of the ruling
                    # party leaves the ruling leader unknown. A resolved ruling leader is kept either way.
                    complete=False
                    if party==ruling_party and first:return None
                else:
                    every.add(token)
                    if party==ruling_party and first:ruling=token;ruling_id=cid
                first=False
        return dict(ruling=ruling,ruling_id=ruling_id,all=every,all_known=complete) if ruling is not None else None

    def trigger_context(self,tag,c):
        # Everything the trigger evaluator may compare against, from this save.
        key=(tag,id(c))
        if getattr(self,'_ctx_key',None)==key:return self._ctx
        focus=self.focus(c);flags=c.block('flags');xp=c.block('experience_status');p=self.politics(c)
        # A section the save does not hold is unknown (None), never an empty stockpile or "not a core".
        # Stock whose id is not in the root equipments table cannot be given a type: it is kept as an
        # unclassified amount, so a has_equipment rule it could decide is unknown instead of a definite no.
        eqb=child(c.block('production'),'equipments');stock={} if eqb is not None else None;stock_unclassified=0
        for b in blocks(eqb,'equipment'):
            arch=self.equipment().get(identifier(b),{}).get('archetype');n=number(b.get('amount'))
            if n is None:continue
            if arch:stock[arch]=stock.get(arch,0)+n
            else:stock_unclassified+=n
        cb=c.block('cores');cores={self.state_id(x) for x in bare(cb)}
        states={};owners=set()
        for k,b in named_children(self.root.block('states')):
            sid=self.state_id(k);res=b.block('resistance')
            res_val=number(value(res,'resistance'))
            if res_val is None and res is not None and any(res.get(x) is not None for x in ('compliance','occupied_country_tag','operational_status','resistance_target')):
                res_val=0.0
            states[sid]=dict(owner=b.get('owner'),controller=b.get('controller'),compliance=number(value(res,'compliance')),resistance=res_val,is_core=(sid in cores) if cb is not None else None)
            if b.get('owner'):owners.add(b.get('owner'))
        enemies=self.enemies_of(tag)
        exiled={t for t in enemies if value(child(child(self.root.block('countries'),t),'diplomacy'),'capitulated')=='yes'}
        tech=child(c.block('technology'),'technologies') or c.block('technology')
        gflags=self.root.block('flags')
        dip=self.diplomacy(tag,c)
        auto_blk=child(c.block('diplomacy'),'autonomy_state')
        auto_cur=(auto_blk.get('current_state') if auto_blk is not None and isinstance(auto_blk.get('current_state'),str) else None) or (dip['overlords'][0].get('autonomy_state') if dip['overlords'] else None)
        # Faction blocks are saved at the root or inside a root `factions` container.
        in_faction=any(tag in [str(x) for x in bare(b.block('members'))] for b in self.root.blocks('faction')+blocks(self.root.block('factions'),'faction'))
        ctx=dict(tag=tag,original_tag=c.get('original_tag',tag),focuses={x.get('focus') if isinstance(x,dict) else x for x in focus['completed']},
                 flags={e.key for e in flags.entries() if e.key} if flags is not None else set(),global_flags={e.key for e in gflags.entries() if e.key} if gflags is not None else set(),
                 stockpile=stock,stockpile_unclassified=stock_unclassified if eqb is not None else None,states=states,enemies=enemies,at_war=bool(enemies),at_war_non_exiled=bool(enemies-exiled),existing=owners,
                 government=p['ruling_party'],ideas=set(p['ideas_and_spirits']),
                 techs={k for k,b in named_children(tech) if number(b.get('level')) and b.get('level')>0},is_subject=bool(dip['overlords']),autonomy_state=auto_cur,in_faction=in_faction,
                 has_stability=number(c.get('stability')),has_war_support=number(c.get('war_support')),has_command_power=number(c.get('command_power')),
                 has_army_experience=number(value(xp,'army_experience')),has_navy_experience=number(value(xp,'navy_experience')),has_air_experience=number(value(xp,'air_experience')),has_political_power=number(p['political_power']))
        ctx['faction_members']=self.allies_of(tag)
        # Flags with their saved value and age (has_country_flag = { flag = x value > 2 }): a flag is saved as
        # NAME = { value = 3 date = "1936.1.1.12" }; None when the country has no flags block.
        today=game_days(self.root.get('date'));records=None
        if flags is not None:
            records={}
            for e in flags.entries():
                if not e.key:continue
                set_on=game_days(e.value.get('date')) if isinstance(e.value,Block) else None
                records[e.key]=dict(value=number(e.value.get('value')) if isinstance(e.value,Block) else number(e.value),days_set=int(today-set_on) if today is not None and set_on is not None else None)
        ctx['flag_records']=records
        # The display identity a decision or focus gave the country (e.g. FRA_FREE); None when it has none.
        ctx['cosmetic_tag']=c.get('cosmetic_tag') if isinstance(c.get('cosmetic_tag'),str) else None
        ctx['leaders']=self.country_leaders(c,p['ruling_party'])
        # Party popularity is saved in percent; triggers compare fractions.
        ctx['popularity']={k:number(b.get('popularity'))/100 for k,b in named_children(child(c.block('politics'),'parties')) if number(b.get('popularity')) is not None}
        wt=self.world_tension();ctx['threat']=wt['pct']/100 if wt and wt.get('pct') is not None else None
        ctx['is_major']=c.get('major')=='yes' if c.get('major') is not None else None
        ctx['subjects']={p['subject'] for p in dip['subjects']}
        ctx['capitulated']=value(c.block('diplomacy'),'capitulated')=='yes'
        # Country variables (check_variable) and the game's scripted triggers (congress_high_support_trigger = yes).
        ctx['variables']=self.country_variables(c)
        ctx['scripted_triggers']={k:r['block'] for k,r in self.game.index().get('scripted_trigger',{}).items()} if self.game is not None else None
        # In a civil war (has_civil_war): a civil_war wargoal between this country and an enemy, saved with either side.
        ctx['civil_war']=self.in_civil_war(tag,enemies)
        # Decisions running now (has_decision): timed missions and decisions whose effect lasts days_remove.
        ds=c.block('decision_status')
        ctx['decisions_active']={b.get('decision') for b in blocks(ds,'decision_to_remove')}|{b.get('decision') for b in blocks(ds,'active_timed_decision') if b.get('state')=='active'} if ds is not None else None
        # Traits of what the country holds (has_idea_with_trait): hired advisors and ideas that carry traits.
        held=set(p['ideas_and_spirits']);hired=self.hired_advisor_rows(tag,c);traits={t for r in hired for t in r['traits']}
        # A hired advisor also counts as an active idea in triggers (e.g. has_idea = <advisor_idea_token>).
        if ctx.get('ideas') is not None:ctx['ideas']=set(ctx['ideas'])|{r['idea_token'] for r in hired}
        if self.game is not None:
            ideas=self.game.index()['idea']
            for i in held:
                tb=ideas[i]['block'].block('traits') if i in ideas else None
                traits|={x for x in (tb.bare() if tb is not None else []) if isinstance(x,str)}
        ctx['idea_traits']=traits if self.root.block('character_manager') is not None and c.block('characters') is not None else None
        doc_rec=self.doctrine_record(tag)
        if doc_rec is not None or child(c.block('deployment'),'unit_modifiers') is not None:
            g_docs,s_docs,_=self.doctrine_state(c,tag)
            ctx['doctrines']=set(g_docs)|set(s_docs)
            ctx['subdoctrines']=set(s_docs)
        else:
            ctx['doctrines']=None;ctx['subdoctrines']=None
        ia=c.block('intelligence_agency')
        if ia is not None:
            ctx['has_intelligence_agency']=ia.get('is_created')=='yes'
            ups=ia.block('upgrades')
            ctx['agency_upgrades']={k for k,v in (ups.scalars().items() if ups is not None else ()) if number(v) and number(v)>0}
        else:
            ctx['has_intelligence_agency']=None;ctx['agency_upgrades']=None
        from .triggers import complete_context, dynamic_modifiers
        ctx['dynamic_modifiers']=dynamic_modifiers(c)
        ctx=complete_context(ctx,self,c)
        self._ctx_key,self._ctx=key,ctx
        return ctx

    @staticmethod
    def repeatable_now(b,ctx,cost,targets_ready=None):
        # How many times the decision can be taken back-to-back right now. Limits: political power (the
        # cost, political power the effect takes on top, a has_political_power gate); command power,
        # army / navy / air experience and equipment that `available` gates and complete_effect takes
        # (at its top level or inside hidden_effect); once for an untargeted one-shot or timed decision;
        # the state targets that are ready (pass targets_ready when the caller has counted them).
        # None = no limit is known. That includes an effect that takes one of these resources where it
        # is not followed (an if branch, another scope, a variable amount): a count would be a guess.
        from .triggers import evaluate,entry,combine_and
        avail=b.block('available');eff=b.block('complete_effect')
        if avail is None and cost is None:return None
        CAP=100
        limits=[]
        # resource -> (gate in `available`, which is also the context key of the amount held; effect that changes it)
        SCALAR={'political_power':('has_political_power','add_political_power'),'command_power':('has_command_power','add_command_power'),
                'army_experience':('has_army_experience','army_experience'),'navy_experience':('has_navy_experience','navy_experience'),
                'air_experience':('has_air_experience','air_experience')}
        by_gate={g:r for r,(g,_) in SCALAR.items()};by_effect={e:r for r,(_,e) in SCALAR.items()}
        def gates(block):
            # Top-level conditions, looking through AND-like wrappers.
            for e in (block.entries() if block is not None else []):
                if isinstance(e.value,Block) and (e.key or '').lower() in ('and','hidden_trigger','custom_trigger_tooltip'):yield from gates(e.value)
                else:yield e
        need_eq={};need={}
        for e in gates(avail):
            if e.key=='has_equipment' and isinstance(e.value,Block):
                for x in e.value.entries():
                    if x.key:need_eq[x.key]=(x.operator,number(x.value))
            elif e.key in by_gate and by_gate[e.key] not in need:need[by_gate[e.key]]=(e.operator,number(e.value))
        spend={};spend_eq={};loose=set()
        def walk(block,followed):
            # hidden_effect runs in the same scope; effect_tooltip only shows text. Anything else nested
            # (if, random, another country or state) may not run or may not be this country.
            for e in (block.entries() if block is not None else []):
                k=e.key or ''
                if k=='effect_tooltip':continue
                if k in by_effect and not isinstance(e.value,Block):
                    n=number(e.value)
                    if n is None or (n<0 and not followed):loose.add(by_effect[k])
                    elif n<0:spend[by_effect[k]]=spend.get(by_effect[k],0)+n
                elif k=='add_equipment_to_stockpile' and isinstance(e.value,Block):
                    typ=e.value.get('type');amt=number(e.value.get('amount'))
                    if amt is None or not isinstance(typ,str) or (amt<0 and not followed):loose.add('equipment')
                    elif amt<0:spend_eq[typ]=spend_eq.get(typ,0)+amt
                elif isinstance(e.value,Block):walk(e.value,followed and k=='hidden_effect')
        walk(eff,True)
        # Political power always limits (the cost is paid from it); the others only when `available` gates them.
        if 'political_power' in loose or any(r in need for r in loose) or ('equipment' in loose and need_eq):return None
        def times(have,step,gate,floor=None):
            # Uses until the gate (and the floor: political power must cover the cost) stops being met.
            # Unknown stock, or a gate that spending cannot break (`<`), gives no limit instead of a 0.
            if have is None:return None
            ok=lambda v:True
            op,least=gate if gate is not None else (None,None)
            if op=='>' and least is not None:ok=lambda v:v>least
            elif op in ('>=','=') and least is not None:ok=lambda v:v>=least
            elif floor is None:return None
            n=0
            while n<CAP and ok(have) and (floor is None or have>=floor):have+=step;n+=1
            return n
        price=cost if cost and cost>0 else 0
        take=price-spend.get('political_power',0)
        if take>0:
            n=times(ctx['has_political_power'],-take,need.get('political_power'),floor=price)
            if n is not None:limits.append(n)
        for r,(held,_) in SCALAR.items():
            if r=='political_power' or r not in need or r not in spend:continue
            n=times(ctx.get(held),spend[r],need[r])
            if n is not None:limits.append(n)
        for typ,amt in spend_eq.items():
            if typ not in need_eq or ctx.get('stockpile') is None:continue
            n=times(sum(v for a,v in ctx['stockpile'].items() if a.startswith(typ)),amt,need_eq[typ])
            if n is not None:limits.append(n)
        targets=b.block('targets')
        if b.get('state_target')=='yes' or (targets is not None and all(isinstance(x,int) for x in targets.bare())):
            if targets_ready is None:
                # Each ready state can be targeted once. Without a targets list every saved state
                # that passes target_trigger counts, so this never caps below the caller's own count.
                ids=[x for x in targets.bare() if isinstance(x,int)] if targets is not None else list(ctx['states'])
                tt=b.block('target_trigger');per_state=[e for e in (avail.entries() if avail is not None else []) if e.key=='FROM']
                targets_ready=sum(1 for sid in ids if ctx['states'].get(sid) is not None and combine_and([evaluate(tt,ctx,ctx['states'][sid])]+[entry(e,ctx,ctx['states'][sid]) for e in per_state]) is True)
            if limits:limits.append(targets_ready)
        elif b.get('fire_only_once')=='yes' or any((number(b.get(k)) or 0)>0 for k in ('days_remove','days_re_enable')):
            # One-shot, or running / cooling down after it is taken: once now.
            limits.append(1)
        return min(limits) if limits else None

    GROUPS={'politics','logistics','focus','diplomacy','research','army','templates','navy','occupation','production','air','territory','doctrines','advisors','political_power','special_projects','variables','intelligence'}
    ALIASES={'cores':'territory','claims':'territory','states':'territory','fuel':'logistics','manpower':'logistics','convoys':'logistics','laws':'politics','ideas':'politics','spirits':'doctrines','officer_corps':'doctrines','subjects':'diplomacy','puppets':'diplomacy','factory_summary':'production','military_lines':'production','naval_lines':'production','construction_queue':'production','stockpile':'production','designs':'production','mios':'production','fleet':'navy','ships':'navy','division_templates':'templates','army_summary':'army','navy_summary':'navy','occupation_summary':'occupation','doctrine':'doctrines','subdoctrines':'doctrines','grand_doctrine':'doctrines','advisor':'advisors','pp':'political_power','pp_gain':'political_power','projects':'special_projects','special_project':'special_projects','congress':'variables','intel':'intelligence','agency':'intelligence','cryptology':'intelligence','operations':'intelligence','operatives':'intelligence'}

    # Parts of the production section, for hoi4_get_production(include=[...]) and for fields that name a part
    # (fields=["construction_queue"]). The notes, evidence and layout flag always stay.
    PRODUCTION_PARTS={'factory_summary':('factory_summary',),'military_lines':('military_lines',),'naval_lines':('naval_lines',),'construction_queue':('construction_queue',),'stockpile':('stockpile_totals_by_archetype','stockpile_in_storage'),'equipment_designs':('equipment_designs',),'mios':('military_industrial_organisations',)}
    # Every part is also a field of hoi4_get_country_details, under the name hoi4_get_production gives it.
    ALIASES.update(dict.fromkeys(PRODUCTION_PARTS,'production'))
    PRODUCTION_PART_ALIASES={'designs':'equipment_designs','design':'equipment_designs','queue':'construction_queue','construction':'construction_queue','military_industrial_organisations':'mios','mio':'mios','stockpile_in_storage':'stockpile','stockpile_totals_by_archetype':'stockpile','equipment':'stockpile','factories':'factory_summary'}

    def production_part(self,name):
        n=str(name).strip().lower().replace(' ','_')
        n=self.PRODUCTION_PART_ALIASES.get(n,n)
        if n=='lines':return ('military_lines','naval_lines')
        if n not in self.PRODUCTION_PARTS:
            raise CopilotError('INVALID_INCLUDE',f'include "{name}" is not a part of production.',f'Use all or any of: {", ".join(self.PRODUCTION_PARTS)}.')
        return (n,)

    def production_only(self,section,parts):
        """The production section reduced to the named parts (None or "all": everything)."""
        if not parts or any(str(p).strip().lower()=='all' for p in parts):return section
        names=[n for p in parts for n in self.production_part(p)]
        keep={'layout_present','field_notes','evidence'}|{k for n in names for k in self.PRODUCTION_PARTS[n]}
        out={k:v for k,v in section.items() if k in keep}
        out['parts_included']=list(dict.fromkeys(names))
        out['parts_left_out']=[n for n in self.PRODUCTION_PARTS if n not in names]
        return out

    def details(self,tag='',fields=None,limit=100,debug=False,production_include=None):
        tag,c=self.country(tag)
        selected=fields if fields is not None else sorted(self.GROUPS)
        unknown=set(selected)-self.GROUPS-self.ALIASES.keys()
        if unknown:raise CopilotError('INVALID_FIELDS',f'Unknown fields: {sorted(unknown)}. Use {sorted(self.GROUPS)}.','Pass section names from that list, or omit fields.')
        # fields that name only parts of production (["construction_queue"]) get only those parts.
        if production_include is None and 'production' not in selected:
            named=[x for x in selected if self.ALIASES.get(x)=='production' and self.production_part(x)]
            production_include=named or None
        # fields=["spirits"] / ["officer_corps"] asks for every Officer Corps candidate in full.
        full_spirits=any(x in ('spirits','officer_corps') for x in selected)
        groups=list(dict.fromkeys(self.ALIASES.get(x,x) for x in selected))
        result={'tag':tag,'name':self.country_name(tag),'sections':{},'coverage':{'requested_groups':groups}}
        # Raw save keys are maintainer diagnostics (65–80 keys); gameplay calls omit them.
        if debug:result['coverage']['country_keys']=[x.key for x in c.entries() if x.key is not None]
        for group in groups:
            if group=='politics':
                result['sections']['politics']=self.politics(c,include_estimates=True,tag=tag)
                continue
            if group=='doctrines':
                result['sections']['doctrines']=self.doctrines(c,limit,full_spirits=full_spirits)
                continue
            if group=='diplomacy':
                result['sections']['diplomacy']=dict(self.diplomacy(tag,c,limit),opinions=self.opinions(tag,c,limit))
                continue
            if group=='army':
                result['sections']['army']=self.army(c,limit,tag=tag)
                continue
            fn=getattr(self,'country_templates' if group=='templates' else group)
            args=(tag,c,limit) if group in ('production','territory','advisors','political_power','special_projects','variables','intelligence') else ((tag,c) if group=='logistics' else ((c,) if group in ('focus',) else (c,limit)))
            result['sections'][group]=fn(*args)
            if group=='production' and production_include:result['sections'][group]=self.production_only(result['sections'][group],production_include)
        return result

    def _crypto_numbers(self,c):
        """Cryptology figures of a country, from its intelligence_agency/upgrades and the game's upgrade definitions:
        dict(formed, strength, points, power, base, per_strength, defaults, unread). strength, power and points are
        None (unknown) when a completed upgrade cannot be read (no game files, or a key they do not define) or the
        country is not in the save; `unread` names those upgrades. `defaults` names the NIntel defines that were
        not found, for which the built-in value was used."""
        ia=c.block('intelligence_agency') if c is not None else None
        ups=ia.block('upgrades') if ia is not None else None
        gd=getattr(self,'game',None)
        u_defs=gd.index()['game_definition'] if gd is not None else {}
        formed=False;strength=0;decrypt=0;unread=[]
        for uk,v in (ups.scalars().items() if ups is not None else ()):
            lvl=int(number(v) or 0)
            if lvl<=0:continue
            if uk=='upgrade_form_department':formed=True
            urec=u_defs.get(uk)
            if urec is None:unread.append(uk);continue
            for l_idx,lb in enumerate(urec['block'].blocks('level'),1):
                if l_idx<=lvl:
                    mb=lb.block('modifier')
                    cs=number(lb.get('crypto_strength')) if number(lb.get('crypto_strength')) is not None else (number(mb.get('crypto_strength')) if mb is not None else 0)
                    dp=number(lb.get('decryption_power')) if number(lb.get('decryption_power')) is not None else (number(mb.get('decryption_power')) if mb is not None else 0)
                    if (lb.get('crypto_department_enabled') or (mb.get('crypto_department_enabled') if mb is not None else None)):formed=True
                    # Summed as saved in the files; a fractional level value is not cut per level.
                    strength+=cs or 0
                    decrypt+=dp or 0
        def tidy(x):
            x=round(x,4)
            return int(x) if x==int(x) else x
        out=dict(unread=unread,defaults=[])
        for key,name,builtin in (('base','NIntel.CRYPTO_BASE_CRYPTO_POINTS_NEEDED',12000),('per_strength','NIntel.CRYPTO_POINTS_NEEDED_PER_STRENGTH',4250)):
            v=gd.define_number(name) if gd is not None else None
            if v is None:out['defaults'].append(name);v=builtin
            out[key]=tidy(v)
        known=c is not None and not unread
        out.update(formed=formed if formed or known else None,strength=tidy(strength) if known else None,power=tidy(decrypt) if known else None,
                   points=tidy(out['base']+strength*out['per_strength']) if known else None)
        return out

    def _country_crypto(self,c):
        """(crypto_department_formed, crypto_strength, crypto_points, decryption_power) of a country from its
        intelligence_agency/upgrades; None for a figure that cannot be derived (see _crypto_numbers)."""
        n=self._crypto_numbers(c)
        return n['formed'],n['strength'],n['points'],n['power']

    def intelligence(self,tag,c,limit=10):
        """Intelligence agency, completed and available upgrades, cryptology and active decryption targets,
        operatives, intel networks, operation tokens, running/finished/available operations, and intel on countries."""
        import math
        from .actions import MAX_FAILED,MAX_UNKNOWN,WORD,_context,_listed,_requirements,_rule_text
        ia_saved=c.block('intelligence_agency')
        countries_list=[k for k,_ in named_children(self.root.block('countries'))]
        my_idx=countries_list.index(tag) if tag in countries_list else None
        # Networks of a country: the block keyed by its 0-based position in root/countries.
        so=child(child(self.root.block('strategic_operatives'),'strategic_operative'),str(my_idx)) if my_idx is not None else None
        if ia_saved is None and not blocks(so,'intel_network') and not any(x is not None for x in (c.block('intel'),child(c.block('tokens'),'operation_assets'),c.block('operations'),c.block('cryptology'))):
            return dict(layout_present=False,note='The save has no intelligence_agency block for this country.')
        # Networks, tokens, operations and intel are saved outside the agency block: they are read without it.
        ia=ia_saved if ia_saved is not None else Block('')
        gd=getattr(self,'game',None)
        u_defs=gd.index()['game_definition'] if gd is not None else {}
        order={'yes':0,'unknown':1,'no':2}
        ups_b=ia.block('upgrades')
        completed_levels={k:int(number(v) or 0) for k,v in (ups_b.scalars().items() if ups_b is not None else ()) if number(v) and number(v)>0}
        completed=[]
        for uk,lvl in completed_levels.items():
            urec=u_defs.get(uk,{})
            completed.append(dict(key=uk,name=gd.name(uk) or uk if gd else uk,level=lvl,branch=urec.get('category')))
        cur_up=ia.get('upgrade') or ia.get('current_upgrade')
        up_prog=number(ia.get('upgrade_progress')) if number(ia.get('upgrade_progress')) is not None else number(ia.get('current_upgrade_progress'))
        in_prog=dict(key=cur_up,name=gd.name(cur_up) or cur_up if gd else cur_up,progress_days=up_prog) if isinstance(cur_up,str) and cur_up else None
        created=ia.get('is_created')
        avail_upgrades=[]
        if ia_saved is not None and gd is not None and u_defs:
            ctx=_context(self,tag,c)
            for uk,urec in u_defs.items():
                if urec.get('folder')!='intelligence_agency_upgrades':continue
                levels=urec['block'].blocks('level')
                max_lvl=len(levels) or 1
                cur_lvl=completed_levels.get(uk,0)
                if cur_lvl>=max_lvl:continue
                # The upgrade being worked on is upgrade_in_progress; it is not one that can be started.
                if in_prog is not None and uk==cur_up:continue
                reqs=_requirements(urec['block'].block('available'),ctx,keep_from=True)
                # The upgrade's own rule is not all the game asks: without an agency, or while the agency
                # works on another upgrade (it does one at a time), none can be started.
                failed=[_rule_text(e) for e,r in reqs if r is False];unknown=[_rule_text(e) for e,r in reqs if r is None]
                if in_prog is not None:failed.insert(0,f'another upgrade is in progress ({cur_up})')
                if created=='no':failed.insert(0,'the agency is not created')
                elif created!='yes':unknown.insert(0,'is_created is not saved for this agency')
                ready=False if failed else (None if unknown else True)
                nxt_lb=levels[cur_lvl] if cur_lvl<len(levels) else Block('')
                mdp=urec['block'].block('modifiers_during_progress')
                civ_cost=number(nxt_lb.get('civilian_factory_cost')) or (number(mdp.get('civilian_factory_use')) if mdp is not None else None)
                l_mod=nxt_lb.block('modifier')
                mods={k:v for k,v in ((l_mod.scalars().items() if l_mod is not None else ()) or nxt_lb.scalars().items()) if k!='civilian_factory_cost'}
                row=dict(key=uk,name=gd.name(uk) or uk,branch=urec.get('category'),next_level=cur_lvl+1,max_level=max_lvl,ready=WORD[ready],civilian_factory_cost=civ_cost)
                if mods:row['effects']=mods
                _listed(row,'failed',failed,MAX_FAILED)
                _listed(row,'unknown',unknown,MAX_UNKNOWN)
                avail_upgrades.append(row)
            avail_upgrades.sort(key=lambda r:(order.get(r['ready'],1),r.get('civilian_factory_cost') or 99,r['key']))
        def cut(total,returned):
            # Beside a list that stays a plain list: the marker the answer's lists_cut is built from.
            return dict(total=total,returned=returned,truncated=True) if total>returned else None
        agency=None
        if ia_saved is not None:
            agency=dict(
                is_created=created=='yes',
                name=ia.get('name'),
                defense=number(ia.get('defense')),
                operative_slots=dict(usable=number(ia.get('usable_operative_slots')),max=number(ia.get('max_operative_count'))),
                completed_upgrades_count=len(completed),
                completed_upgrades=completed,
                upgrade_in_progress=in_prog,
                available_upgrades=avail_upgrades[:limit] if avail_upgrades else None,
                available_upgrades_cut=cut(len(avail_upgrades),len(avail_upgrades[:limit])),
            )
        mine=self._crypto_numbers(c)
        my_dec=mine['power']
        cr=ia.block('cryptology') or c.block('cryptology')
        targets_b=cr.block('targets') if cr is not None else None
        t_blocks=(blocks(targets_b,'target')+[e.value for e in targets_b.entries() if e.key is None and isinstance(e.value,Block)]) if targets_b is not None else []
        targets=[];unread=set(mine['unread'])
        for tb in t_blocks:
            ttag=tb.get('target')
            if not isinstance(ttag,str):continue
            theirs=self._crypto_numbers(child(self.root.block('countries'),ttag))
            unread.update(theirs['unread'])
            t_str,t_pts=theirs['strength'],theirs['points']
            # Progress the save does not hold is unknown, not zero points.
            prog=number(tb.get('amount')) if number(tb.get('amount')) is not None else number(tb.get('progress'))
            active=tb.get('decryption')=='yes' or tb.get('active')=='yes'
            known=prog is not None and t_pts is not None
            pct=round(min(100.0,prog/t_pts*100.0),1) if known and t_pts>0 else None
            rem=max(0.0,t_pts-prog) if known else None
            days_left=None if rem is None else (0 if rem<=0 else (math.ceil(rem/my_dec) if active and my_dec is not None and my_dec>0 else None))
            targets.append(dict(target=ttag,target_name=self.country_name(ttag),active=active,progress_points=prog,target_crypto_strength=t_str,target_crypto_points=t_pts,progress_pct=pct,estimated_days_left=days_left))
        cryptology=None
        if ia_saved is not None or cr is not None:
            cryptology=dict(
                crypto_department_formed=mine['formed'],
                crypto_strength=mine['strength'],
                crypto_points=mine['points'],
                decryption_power=my_dec,
                targets=targets,
            )
            if unread:
                cryptology['note']=('The game files were not read' if gd is None else 'The game files do not define '+', '.join(sorted(unread)))+': what completed upgrades give is unknown, so crypto_strength, decryption_power, crypto_points and the progress figures built on them are left out for a country that completed one.'
        op_names={}
        active_ops=[]
        for op in ia.blocks('operative'):
            oid=identifier(op.block('id'))
            oname=op.get('name')
            if oid is not None and oname:op_names[oid]=oname
            traits=[str(x) for x in bare(op.block('traits'))]
            # Saved as mission=<kind> or as mission={ <kind>={ target=TAG } }.
            m_blk=op.block('mission')
            m_kind,m_target=(op.get('mission'),None) if isinstance(op.get('mission'),str) else (None,None)
            if m_blk is not None:
                for mk,mb in m_blk.children():
                    m_kind=mk
                    m_target=mb.get('target')
                    break
            row=dict(id=oid,name=oname,skill=number(op.get('skill')),traits=traits,trait_names=[gd.name(t) or t for t in traits] if gd else None,nationalities=[str(x) for x in bare(op.block('nationalities'))],state=op.get('state'),mission=m_kind,mission_target=m_target)
            op_ref=identifier(op.block('operation'))
            if op_ref is not None:row['operation_id']=op_ref
            active_ops.append(row)
        rec_ops=[]
        rec_b=child(ia.block('recruitment'),'recruitable_operatives')
        rec_blocks=([e.value for e in rec_b.entries() if e.key is None and isinstance(e.value,Block)] if rec_b is not None else []) or [b for b in blocks(ia.block('recruitment'),'recruitable_operatives') if b.get('name') is not None]
        for op in rec_blocks:
            traits=[str(x) for x in bare(op.block('traits'))]
            rec_ops.append(dict(id=identifier(op.block('id')),name=op.get('name'),skill=number(op.get('skill')),traits=traits,trait_names=[gd.name(t) or t for t in traits] if gd else None,nationalities=[str(x) for x in bare(op.block('nationalities'))]))
        networks=[]
        net_by_target={}
        for net in blocks(so,'intel_network'):
            ttag=net.get('target')
            inner=net.block('intel_network')
            sids=bare(net.block('states')) or (bare(inner.block('state_id')) if inner is not None else [])
            uids=[identifier(u) for u in blocks(net.block('units'),'id') if identifier(u) is not None]
            for e in ((net.block('operatives') if net is not None else None) or Block('')).entries():
                if e.key is None and isinstance(e.value,Block):
                    for sub in e.value.entries():
                        if sub.key is None and isinstance(sub.value,Block) and identifier(sub.value) is not None:
                            uids.append(identifier(sub.value))
            str_vals=[number(x) for x in (bare(inner.block('strength')) if inner is not None else ()) if number(x) is not None]
            # A network saved without a strength has an unknown strength, not 0.
            saved=number(net.get('strength')) if number(net.get('strength')) is not None else (max(str_vals) if str_vals else None)
            strength=round(saved,1) if saved is not None else None
            if isinstance(ttag,str):
                known=[x for x in (net_by_target.get(ttag),strength) if x is not None]
                net_by_target[ttag]=max(known) if known else None
            quiet=net.get('quiet')=='yes' or ('yes' in [str(x) for x in (bare(inner.block('sub_network_is_quiet')) if inner is not None else ())])
            networks.append(dict(target=ttag,target_name=self.country_name(ttag) if ttag else None,strength=strength,quiet=quiet,states=[self.state_label(s) for s in sids],operative_ids=uids,operatives=[op_names.get(u,u) for u in uids]))
        tok_b=child(c.block('tokens'),'operation_assets')
        tokens={}
        for ttag,b in named_children(tok_b):
            toks=[str(x) for x in (bare(b.block('tokens')) or bare(b))]
            if toks:tokens[ttag]=[dict(key=t,name=gd.name(t) or t if gd else t) for t in toks]
        ops_b=c.block('operations')
        running_ops=[];on_operation=set()
        for e in ((ops_b.block('running') if ops_b is not None else None) or Block('')).entries():
            if not isinstance(e.value,Block):continue
            rb=e.value
            otype=rb.get('type') if (not e.key or str(e.key).isdigit()) else e.key
            ttag=rb.get('target')
            uids=[identifier(u) for u in blocks(rb.block('operatives'),'id') if identifier(u) is not None]
            for sl in ((rb.block('operative_slots') if rb is not None else None) or Block('')).entries():
                if sl.key is None and isinstance(sl.value,Block) and sl.value.block('operative') is not None:
                    uid=identifier(sl.value.block('operative'))
                    if uid is not None:uids.append(uid)
            on_operation.update(uids)
            running_ops.append(dict(id=identifier(rb.block('id')),type=otype,name=gd.name(otype) or otype if gd and otype else otype,target=ttag,target_name=self.country_name(ttag) if ttag else None,progress=number(rb.get('progress')),state=rb.get('state'),days=number(rb.get('duration')) or number(rb.get('days')),start_date=rb.get('date'),phases=[str(x) for x in bare(rb.block('phases'))] or None,operatives=[op_names.get(u,u) for u in uids]))
        finished_ops=[]
        for e in ((ops_b.block('finished') if ops_b is not None else None) or Block('')).entries():
            if not isinstance(e.value,Block):continue
            fb=e.value
            if fb.get('type') is not None:
                otype=fb.get('type');ttag=fb.get('target')
                finished_ops.append(dict(type=otype,name=gd.name(otype) or otype if gd and otype else otype,target=ttag,target_name=self.country_name(ttag) if ttag else None,last_execution_date=fb.get('last_Execution_date') or fb.get('last_execution_date')))
            elif e.key:
                # <operation>={ TAG count TAG count ... }: a row per target. Only a number after a tag is its
                # count; a target without one keeps its row, and any other value is kept as saved_value.
                otype=e.key;row=None
                for v in bare(fb):
                    if isinstance(v,str) and (v in countries_list or TAG.fullmatch(v)):
                        row=dict(type=otype,name=gd.name(otype) or otype if gd else otype,target=v,target_name=self.country_name(v))
                        finished_ops.append(row)
                    elif row is not None and number(v) is not None and 'times_completed' not in row and 'saved_value' not in row:row['times_completed']=int(v)
                    elif row is not None:row.setdefault('saved_value',v)
        avail_ops={};ops_rows_cut={};targets_with_rows=0
        if gd is not None and u_defs:
            ctx=_context(self,tag,c)
            # An operative that is captured or already on an operation cannot be sent on another one.
            free_ops=[o for o in active_ops if o.get('state')!='captured' and 'operation_id' not in o and o['id'] not in on_operation]
            busy=len(active_ops)-len(free_ops)
            # A target without a network block has no network (0) when the save lists networks at all.
            no_network=0.0 if self.root.block('strategic_operatives') is not None else None
            for ttag in dict.fromkeys(list(net_by_target)+list(tokens)):
                net_str=net_by_target.get(ttag,no_network)
                held_toks={x['key'] for x in tokens.get(ttag,[])}
                # In an operation's rules ROOT is the country that runs it and FROM the target.
                tctx=dict(ctx,from_country=ttag)
                t_rows=[]
                for ok_key,orec in u_defs.items():
                    if orec.get('folder')!='operations':continue
                    ob=orec['block']
                    req_net=number(ob.get('network_strength'))
                    if req_net is None or ob.get('operatives') is None:continue
                    # allowed and visible decide whether the operation is offered; available whether it can start.
                    offered=_requirements(ob.block('allowed'),tctx,keep_from=True)+_requirements(ob.block('visible'),tctx,keep_from=True)
                    if any(r is False for _,r in offered):continue
                    reqs=_requirements(ob.block('available'),tctx,keep_from=True)
                    req_ops=int(number(ob.get('operatives')) or 1)
                    req_toks=[str(x) for x in bare(ob.block('required_tokens'))]
                    missing_toks=[t for t in req_toks if t not in held_toks]
                    failed=[];unknown=[]
                    weak=net_str is not None and net_str<req_net
                    if weak:failed.append(f'network_strength {net_str} < {req_net}')
                    elif net_str is None:unknown.append(f'network_strength is not saved (needs {req_net})')
                    if len(free_ops)<req_ops:failed.append(f'free operatives {len(free_ops)} < {req_ops}'+(f' ({busy} captured or on an operation)' if busy else ''))
                    if missing_toks:failed.append(f'missing tokens: {", ".join(missing_toks)}')
                    failed+=[_rule_text(x) for x,r in reqs if r is False]
                    unknown+=[_rule_text(x) for x,r in reqs+offered if r is None]
                    ready='no' if failed else ('unknown' if unknown else 'yes')
                    if ready=='no' and missing_toks and weak:continue
                    row=dict(key=ok_key,name=gd.name(ok_key) or ok_key,ready=ready,network_strength_needed=req_net,operatives_needed=req_ops,days=number(ob.get('days')))
                    if req_toks:row['required_tokens']=req_toks
                    _listed(row,'failed',failed,MAX_FAILED)
                    _listed(row,'unknown',unknown,MAX_UNKNOWN)
                    # Parts of the definition this reader does not check (the equipment cost, which target or state may be picked).
                    skipped=[k for k in ('equipment','selection_target','selection_target_state') if any(x.key==k for x in ob.entries())]
                    if skipped:row['not_evaluated']=skipped
                    t_rows.append(row)
                t_rows.sort(key=lambda r:(order[r['ready']],r.get('network_strength_needed') or 0,r['key']))
                if t_rows:
                    targets_with_rows+=1
                    if len(avail_ops)<limit:
                        avail_ops[ttag]=t_rows[:limit]
                        if len(t_rows)>limit:ops_rows_cut[ttag]=cut(len(t_rows),limit)
        enemies=self.enemies_of(tag)
        intel_rows=[]
        intel_b=c.block('intel')
        inner_intel=intel_b.block('intel') if intel_b is not None else None
        bare_intel=[e.value for e in inner_intel.entries() if e.key is None and isinstance(e.value,Block)] if inner_intel is not None else []
        if bare_intel:
            for c_idx,b in enumerate(bare_intel):
                if not 0<=c_idx<len(countries_list):continue
                other=countries_list[c_idx]
                if other==tag:continue
                vals=[number(b.get(k)) or 0.0 for k in ('civilian','army','navy','airforce')]
                if any(v>0 for v in vals):
                    intel_rows.append(dict(tag=other,name=self.country_name(other),at_war=other in enemies,civilian=round(vals[0],1),army=round(vals[1],1),navy=round(vals[2],1),airforce=round(vals[3],1)))
        else:
            for idx_str,b in named_children(intel_b):
                if not str(idx_str).isdigit():continue
                c_idx=int(idx_str)-1
                if not 0<=c_idx<len(countries_list):continue
                other=countries_list[c_idx]
                if other==tag:continue
                vals=[number(x) for x in bare(b.block('intel'))]
                if len(vals)==4 and any(v and v>0 for v in vals):
                    intel_rows.append(dict(tag=other,name=self.country_name(other),at_war=other in enemies,civilian=round(vals[0] or 0,1),army=round(vals[1] or 0,1),navy=round(vals[2] or 0,1),airforce=round(vals[3] or 0,1)))
        intel_rows.sort(key=lambda r:(not r['at_war'],-(r['civilian']+r['army']+r['navy']+r['airforce']),r['tag']))
        def define_text(key,name):
            # The value that was used, and whether it is the installed one.
            return f'{name} ({mine[key]})' if name not in mine['defaults'] else f'{name} ({mine[key]}, the built-in default: the define was not read from the game files)'
        derived='crypto_strength and decryption_power are summed from completed upgrades in common/intelligence_agency_upgrades' if gd is not None else 'without the game files what completed upgrades give is unknown, so crypto_strength and decryption_power are left out for a country that completed one'
        out=dict(
            layout_present=True,
            agency=agency,
            cryptology=cryptology,
            operatives=dict(active=active_ops,recruitable=rec_ops),
            networks=networks,
            tokens=tokens,
            operations=dict(running=running_ops,finished=finished_ops,available_by_target=avail_ops or None,available_by_target_cut=cut(targets_with_rows,len(avail_ops)),available_by_target_rows_cut=ops_rows_cut or None),
            intel_on_countries=bounded(intel_rows,limit),
            evidence='country/intelligence_agency (upgrades, operative, recruitment), country/cryptology, root/strategic_operatives/strategic_operative/<country_index>/intel_network (0-based position in root/countries), country/tokens/operation_assets, country/operations, and country/intel (1-based index into root/countries). '
                     +derived+'; crypto_points = '+define_text('base','NIntel.CRYPTO_BASE_CRYPTO_POINTS_NEEDED')+' + crypto_strength x '+define_text('per_strength','NIntel.CRYPTO_POINTS_NEEDED_PER_STRENGTH')+'. '
                     'ready on an upgrade or operation: yes = every checked requirement met, no = see failed, unknown = see unknown; not_evaluated = parts of the definition that are not checked; a *_cut entry = total and returned of a list cut at limit.',
        )
        if ia_saved is None:
            out['note']='The save has no intelligence_agency block for this country, so the agency, its upgrades and its operatives are not reported; networks, tokens, operations and intel are saved in other blocks and are.'
        return out

    def _active_wars(self):
        """War rosters in save order, including records under root diplomacy."""
        if hasattr(self, '_active_war_rows'):
            return self._active_war_rows
        rows = []
        seen = set()
        for block in self.root.blocks('active_war') + blocks(self.root.block('diplomacy'), 'active_war'):
            attackers = tuple(dict.fromkeys(t for t in bare(block.block('attackers')) if isinstance(t, str)))
            defenders = tuple(dict.fromkeys(t for t in bare(block.block('defenders')) if isinstance(t, str)))
            name, start = block.get('name'), block.get('start_date')
            identity = (name, start, frozenset(attackers), frozenset(defenders))
            if identity not in seen:
                seen.add(identity)
                rows.append(dict(name=name, start_date=start, main_attacker=block.get('original_attacker'),
                                 attackers=attackers, defenders=defenders))
        self._active_war_rows = rows
        return rows

    @staticmethod
    def _has_war_sides(war):
        return bool(war['attackers'] and war['defenders'] and set(war['attackers']).isdisjoint(war['defenders']))

    def war_relations(self):
        """Known bilateral records plus opposing pairs established by active war rosters."""
        if hasattr(self, '_war_relations'):
            return self._war_relations
        edges = []
        for (a, b, start), row in self._war_relation_records().items():
            flag = row.get('first_was_instigator')
            edges.append(dict(first=a, second=b, start_date=start,
                              first_casualties=number(row.get('first_casualties')),
                              second_casualties=number(row.get('second_casualties')),
                              first_instigator=(flag == 'yes') if flag in ('yes', 'no') else None))
        seen = {frozenset((edge['first'], edge['second'])) for edge in edges}
        for war in self._active_wars():
            if not self._has_war_sides(war):
                continue
            for a in war['attackers']:
                for b in war['defenders']:
                    pair = frozenset((a, b))
                    if pair in seen:
                        continue
                    seen.add(pair)
                    # A war roster identifies opponents; it does not allocate casualties or
                    # say which country declared each bilateral war.
                    edges.append(dict(first=a, second=b, start_date=None, first_casualties=None,
                                      second_casualties=None, first_instigator=None))
        self._war_relations = edges
        return edges

    def subject_naming(self):
        # {subject tag: (overlord tag, autonomy level)} from the saved puppet relations, read once per save.
        if getattr(self,'_subject_naming',None) is None:
            out={}
            for (a,b),rec in self.relation_index()[0].items():
                if isinstance(a,str) and isinstance(b,str):out[b]=(a,rec.get('autonomy_state') if isinstance(rec.get('autonomy_state'),str) else None)
            self._subject_naming=out
        return self._subject_naming

    def country_name(self,tag):
        # In-game display name: cosmetic tag and ruling ideology change it
        # (e.g. FRA_FREE = "Free France", or ideology-specific cosmetic tags).
        if self.game is None:return None
        c=child(self.root.block('countries'),str(tag))
        loc=self.game.localisation()
        ideology=value(child(c,'politics'),'ruling_party') if c is not None else None
        # A subject takes the name the game texts give it under its overlord, most specific first:
        # <TAG>_<OVERLORD>_<ideology>_autonomy_<level>, ..._autonomy_<level>, ..._<ideology>_subject, ..._subject.
        subject=self.subject_naming().get(str(tag)) if c is not None else None
        # A dynamic country (D01, a civil-war side) has no texts of its own: after its cosmetic tag and its own
        # tag, the tag it split from (original_tag) names it, with its own ruling ideology.
        origin=c.get('original_tag') if c is not None else None
        for base in ([c.get('cosmetic_tag')] if c is not None and c.get('cosmetic_tag') else [])+[str(tag)]+([origin] if isinstance(origin,str) and origin and origin!=str(tag) else []):
            keys=[]
            if subject:
                ovl,level=subject
                pre=f'{base}_{ovl}'
                # The level is saved as its id, which carries the prefix (autonomy_colony -> KEN_ENG_autonomy_colony).
                if level:
                    level=level if level.startswith('autonomy_') else f'autonomy_{level}'
                    keys+=([f'{pre}_{ideology}_{level}'] if ideology else [])+[f'{pre}_{level}']
                keys+=([f'{pre}_{ideology}_subject'] if ideology else [])+[f'{pre}_subject']
            for key in keys+([f'{base}_{ideology}'] if ideology else [])+[base]:
                # Names with unresolved $VARIABLES$ (e.g. protectorates) fall through to the base name.
                if loc.get(key) and '$' not in loc[key]:
                    from .gamefiles import clean
                    return clean(loc[key])
        return None

    def _country_war_facts(self,tag):
        c=child(self.root.block('countries'),tag)
        if c is None:return dict(tag=tag)
        d=c.block('diplomacy');units=c.block('units')
        row=dict(tag=tag,name=self.country_name(tag),fielded_divisions=len(units.blocks('division')) if units is not None else None)
        if value(d,'capitulated')=='yes':
            row.update(capitulated=True,capitulated_date=value(d,'capitulated_date'),exile_host=value(d,'hosting_our_government_in_exile'))
        return row

    def province_modifier_buildings(self,keys):
        """{province id: [building keys]} for province buildings of the given kinds (landmarks) in the save."""
        cache=self.__dict__.setdefault('_pmods',{})
        ck=frozenset(keys)
        if ck not in cache:
            out={}
            for k,b in named_children(self.root.block('provinces')):
                bb=b.block('buildings') if isinstance(b,Block) else None
                if bb is None or not str(k).isdigit():continue
                found=[e.key for e in bb.entries() if e.key in keys and isinstance(e.value,Block) and (number(e.value.get('level')) or 0)>0]
                if found:out[int(k)]=found
            cache[ck]=out
        return cache[ck]

    def province_buildings(self):
        # Saved province buildings (root provinces/<id>/buildings): supply hubs,
        # railways and naval bases with level and undamaged level.
        if getattr(self,'_pbuild',None) is None:
            out={}
            for k,b in named_children(self.root.block('provinces')):
                bb=b.block('buildings') if isinstance(b,Block) else None
                if bb is None or not str(k).isdigit():continue
                row={}
                for name in ('supply_node','rail_way','naval_base'):
                    x=bb.block(name)
                    if x is not None and number(x.get('level')):
                        row[name]=(int(number(x.get('level'))),int(number(x.get('healthy_levels')) if number(x.get('healthy_levels')) is not None else number(x.get('level'))))
                if row:out[int(k)]=row
            self._pbuild=out
        return self._pbuild

    def province_links(self):
        # The map builds this adjacency (crossable links only) before it reports itself available.
        return self.require_map()._padj

    # How far supply_network looks for a hub or port of the player's side, in land-province steps.
    SUPPLY_SEARCH_STEPS=14

    def supply_network(self,tag,ids=(),limit=10):
        # Supply hubs, railways and ports around the player's armies, from saved province
        # buildings and the game map. Reach is measured in land-province steps; the game's
        # own supply-flow calculation is not saved.
        tag,c=self.country(tag);m=self.require_map();ctrl=self.province_controllers();pb=self.province_buildings();adj=self.province_links()
        # Subjects and overlords count like faction members: borders() and the war tools already put them on the player's side.
        friends=self.own_side(tag);hostile=self.enemies_of(tag)
        # Without the root provinces block no hub, port or railway was read: those figures are unknown, not zero.
        records=self.root.block('provinces') is not None
        def hub(p,kind):
            x=pb.get(p,{}).get(kind)
            return x if x and ctrl.get(p) in friends else None
        def describe(p,kind):
            lvl,ok=pb[p][kind];sid=m.state_of.get(p)
            row=dict(state=self.state_name(sid) if sid else None,province=p,level=lvl)
            if ok<lvl:row['damaged_to']=ok
            if ctrl.get(p)!=tag:row['holder']=self.country_name(ctrl.get(p)) or ctrl.get(p)
            return row
        def nearest(starts,kind,cap=self.SUPPLY_SEARCH_STEPS):
            seen=set(starts);front=list(starts)
            for step in range(cap+1):
                found=[p for p in front if hub(p,kind)]
                if found:
                    best=max(found,key=lambda p:pb[p][kind][0])
                    return dict(describe(best,kind),steps=step)
                nxt=[]
                for p in front:
                    for q in adj.get(p,()):
                        # Supply does not cross land the enemy holds: such provinces are not walked through.
                        if q not in seen and q not in m.sea and ctrl.get(q) not in hostile:seen.add(q);nxt.append(q)
                if not nxt:
                    # The land ran out before the limit: an island, or a pocket closed by enemy-held land.
                    return dict(found=False,searched_steps=step,whole_area_searched=True)
                front=nxt
            # Said outright: a dropped key would read as "unknown", and these are the armies worst off.
            return dict(found=False,searched_steps=cap)
        capital_state=c.get('capital')
        capital_provs=set(m.provinces_of.get(capital_state,[])) if capital_state is not None else set()
        own_rail=lambda p:bool(pb.get(p,{}).get('rail_way')) and ctrl.get(p) in friends
        rail_beside=lambda p:sum(1 for q in adj.get(p,()) if own_rail(q))
        def rail_link(start,queued=False):
            # Is the hub on a rail network (adjacent provinces with railways, held by your
            # side) that reaches a friendly port or your capital? Indicator, not flow.
            # A built hub is on the network only when the railway runs in its own province, the rule
            # a port at the far end has to meet too. A queued hub may still be waiting for its last
            # stretch of railway, so its walk also starts from a line beside it.
            if not queued and start not in capital_provs and not own_rail(start):
                return dict(connected=False,rail_in_province=False,rail_next_to=rail_beside(start))
            seen={start};front=[start];steps=0
            while front and steps<400 and len(seen)<5000:
                for p in front:
                    if p in capital_provs:return dict(connected=True,to='capital',via_rail_provinces=steps)
                    if p!=start and hub(p,'naval_base'):return dict(connected=True,to=f'port: {self.state_name(m.state_of.get(p))}',via_rail_provinces=steps)
                nxt=[]
                for p in front:
                    for q in adj.get(p,()):
                        if q not in seen and own_rail(q):seen.add(q);nxt.append(q)
                front=nxt;steps+=1
            return dict(connected=False)
        def rail(provs):
            lv=[pb.get(p,{}).get('rail_way',(0,0))[0] for p in provs]
            return dict(provinces=len(lv),with_rail=sum(1 for x in lv if x),max_level=max(lv,default=0),damaged=sum(1 for p in provs if 'rail_way' in pb.get(p,{}) and pb[p]['rail_way'][1]<pb[p]['rail_way'][0]))
        divisions={}
        for d in blocks(c.block('units'),'division'):
            ident=d.block('id')
            if ident is not None:divisions[(ident.get('id'),ident.get('type'))]=d
        armies=[]
        for t in blocks(c.block('theatres'),'theatre'):
            for g in t.blocks('orders_group'):
                members=[divisions.get((value(x.block('unit'),'id'),value(x.block('unit'),'type'))) for x in g.blocks('member')]
                members=[d for d in members if d is not None]
                locs=[d.get('location') for d in members if isinstance(d.get('location'),int) and d.get('location') not in m.sea]
                if not locs:continue
                states=Counter(m.state_of.get(p) for p in locs if m.state_of.get(p) is not None)
                area=[p for sid in states for p in m.provinces_of.get(sid,[])]
                cond=self.division_condition(members)
                hubrow=port=area_rail=None
                if records:
                    hubrow=nearest(set(locs),'supply_node');port=nearest(set(locs),'naval_base');area_rail=rail(area)
                    if 'steps' in hubrow:
                        hubrow['rail_link']=rail_link(hubrow['province'])
                        # Distance per division: supply falls off with distance from a hub.
                        per={p:nearest({p},'supply_node').get('steps') for p in set(locs)}
                        far=[d for d in locs if per.get(d) is None or per[d]>4]
                        hubrow['divisions_over_4_steps']=len(far)
                        known=[per[d] for d in locs if per.get(d) is not None]
                        if known:hubrow['max_steps']=max(known)
                    else:
                        # No hub within reach of any division, so every one of them is over 4 steps from a hub.
                        hubrow['divisions_over_4_steps']=len(locs)
                row=dict(army=g.get('name'),divisions=len(members),condition=cond,located_in=[self.state_name(s) for s,_ in states.most_common(3)],nearest_supply_hub=hubrow,nearest_port=port,rail_in_area=area_rail)
                armies.append(row)
        armies.sort(key=lambda a:a['condition'].get('avg_supply_pct',101))
        # armies stays a plain list (lowest supply first); armies_total is the full count.
        # Without the country's units and theatres blocks no army was read: unknown, not an empty army list.
        unit_data=c.block('units') is not None and c.block('theatres') is not None
        out=dict(tag=tag,armies=armies[:limit] if unit_data else None,armies_total=len(armies) if unit_data else None,armies_truncated=True if len(armies)>limit else None)
        if not unit_data:out['armies_note']='The save holds no units or theatres block for this country, so its armies are unknown, not none.'
        # Supply hubs in the construction queue: where, how far, and whether a railway
        # held by your side already reaches the province (rail_in_province / rail_next_to) and links it on.
        queued=[]
        for b in blocks(child(c.block('production'),'general_lines'),'building'):
            sub=b.block('building')
            p=sub.get('location') if sub is not None else None
            if sub is None or sub.get('template')!='supply_node' or not isinstance(p,int):continue
            sid=m.state_of.get(p)
            row=dict(state=self.state_name(sid) if sid else None,state_id=sid,province=p,progress_pct=ratio(b.get('produced'),b.get('cost'),100),priority=b.get('priority'))
            if self.queued_amount(b)==0:row['repair']=True
            if records:
                row['rail_in_province']=own_rail(p)
                row['rail_next_to']=rail_beside(p)
                link=rail_link(p,queued=True)
                if not row['rail_in_province'] and not row['rail_next_to']:link=dict(connected=False)
                row['rail_link']=link
            queued.append(row)
        out['supply_hubs_queued']=queued[:max(limit,10)]
        if len(queued)>len(out['supply_hubs_queued']):out['supply_hubs_queued_total']=len(queued)
        if ids:
            sids=list(ids)
            out['states']=[]
            for s in sids:
                provs=m.provinces_of.get(s,[])
                # A count of 0 means "none built" only when the buildings were read: not without province
                # records, and not for a state the installed map lists no provinces for.
                known=records and bool(provs)
                hubs_here=[describe(p,'supply_node') for p in provs if 'supply_node' in pb.get(p,{})] if known else None
                ports_here=[describe(p,'naval_base') for p in provs if 'naval_base' in pb.get(p,{})] if known else None
                row=dict(state=self.state_name(s),rail=rail(provs) if known else None,supply_hubs=hubs_here,supply_hubs_count=len(hubs_here) if known else None,
                         # The queue is placed by province: for a state without provinces on the map nothing can be said.
                         supply_hubs_queued=[{k:v for k,v in q.items() if k not in ('state','state_id')} for q in queued if q['state_id']==s] if provs else None,
                         ports=ports_here,ports_count=len(ports_here) if known else None)
                if not provs:row['on_map']=False
                # The nearest hub of your side may stand in a neighbouring state.
                if known:row['nearest_hub_of_your_side']=nearest(set(provs),'supply_node')
                out['states'].append(row)
        if records:
            hubs=[p for p,r in pb.items() if 'supply_node' in r and ctrl.get(p)==tag]
            damaged=[p for p in hubs if pb[p]['supply_node'][1]<pb[p]['supply_node'][0]]
            out['your_supply_hubs']=dict(count=len(hubs),damaged_count=len(damaged),damaged=[describe(p,'supply_node') for p in damaged[:10]])
        else:
            out['province_records']=False
            out['your_supply_hubs']=dict(known=False)
            out['province_records_note']='This save holds no province records (no root provinces block), so supply hubs, ports and railways were not read: they are unknown, not zero. Army supply % and the construction queue are as saved.'
        out['evidence']=('Saved province buildings (supply_node, rail_way, naval_base: level and undamaged level) and the installed map. Your side = you, your faction, your subjects and your overlord. '
                         'steps = land provinces between the army and the nearest hub/port of your side, not counted through provinces an enemy holds (capitals also supply and are not counted). '
                         f'The search stops after {self.SUPPLY_SEARCH_STEPS} land steps: found false with searched_steps = no hub/port of your side within that many steps, and divisions_over_4_steps then counts every division; '
                         'whole_area_searched true = the land the army can reach without crossing enemy-held provinces (an island or a pocket) holds none at all. '
                         'armies is cut to the limit, lowest supply first; armies_total is the full number. rail_link: whether that hub is joined by railway provinces held by your side to a friendly port or your capital '
                         '(a hub without such a link gets little supply); the railway has to run in the hub\'s own province, otherwise connected is false with rail_in_province false and rail_next_to = the railway provinces of your side beside it. '
                         'rail_in_area covers the states the army stands in. states: supply_hubs_count/ports_count 0 = none built; nearest_hub_of_your_side = the hub of your side with the fewest land steps from the state '
                         '(0 = inside it), also for an enemy state you plan to attack. Hub, port and rail figures are left out (unknown, not 0) when the save holds no province records (province_records false) or the installed map lists no provinces for a state (on_map false). '
                         'Army supply % is the saved division value. supply_hubs_queued: supply hubs in your construction queue with province, progress and whether railway held by your side runs in or next to the province and links it to a port or your capital. '
                         'The game\'s supply-flow and throughput are not saved; treat steps and rail levels as indicators.')
        return out

    def resources(self,tag,resource='',limit=10):
        # The country's saved resource ledger (country/resources): produced, to_use (three
        # signed groups that sum to the net), to_export/exported, imported, and `origin`
        # records per producing state or giver, with delivery efficiency.
        tag,c=self.country(tag);r=c.block('resources')
        if r is None:return dict(tag=tag,layout_present=False)
        sc=lambda b:{k:number(v) for k,v in (b.scalars().items() if b is not None else []) if number(v) is not None}
        produced=sc(r.block('produced'));to_export=sc(r.block('to_export'));exported=sc(r.block('exported'));imported=sc(r.block('imported'))
        # A figure whose block the save does not hold is unknown (None), not 0; inside a saved block a missing resource is 0.
        figure=lambda name,table,n,digits=None:None if r.block(name) is None else (table.get(n,0) if digits is None else round(table.get(n,0),digits))
        groups=[sc(x.value) for x in (r.block('to_use') or Block('')).entries() if isinstance(x.value,Block)]
        names=sorted(set(produced)|{k for g in groups for k in g}|set(imported))
        if resource:names=[n for n in names if resource in n]
        # Each line record saves two figures: `amount` (what the line uses) and `need` (the part it does
        # not get, which hoi4_get_production reports as the deficit). They are kept apart under the same names.
        prod_use=Counter();prod_need=Counter()
        for kind in ('military_lines','naval_lines'):
            for b in blocks(c.block('production'),kind):
                rb=b.block('resources')
                cand=[x for _,x in rb.children()]+([rb] if rb is not None and rb.get('resource') is not None else []) if rb is not None else []
                for x in cand:
                    n=x.get('resource');a=number(x.get('amount'));short=number(x.get('need'))
                    if n and a:prod_use[str(n)]+=a
                    # Present (also as 0) once a line saved a need for the resource; absent = not saved.
                    if n and short is not None:prod_need[str(n)]+=max(short,0)
        # Per-state producers (own origins) and givers (subjects' resource rights). Both lists show what
        # arrives (saved amount x saved efficiency); the saved amounts are summed next to it for comparison.
        states={};givers={};states_raw={};givers_raw={}
        def origins(block):
            for o in block.blocks('origin'):yield o,None
            for e in block.blocks('extra_resource_origin'):
                for o in e.blocks('origin'):yield o,e.get('giver')
        for o,giver in origins(r):
            amounts=sc(o.block('resources'));eff=number(o.get('efficiency'))
            if giver and giver!=tag:got,raw=givers.setdefault(giver,Counter()),givers_raw.setdefault(giver,Counter())
            elif o.get('country')==tag and isinstance(o.get('state'),int):got,raw=states.setdefault(o.get('state'),Counter()),states_raw.setdefault(o.get('state'),Counter())
            else:continue
            for k,v in amounts.items():
                got[k]+=v*(eff if eff is not None else 1);raw[k]+=v
        def delivered(table,raw,key,n):
            # amount_before_efficiency only where efficiency changed the figure.
            amount,before=round(table[key][n],1),round(raw[key][n],1)
            return dict(amount=amount,amount_before_efficiency=before if before!=amount else None)
        imp_deals,exp_deals=self.trade_deals(tag)
        ledger=[]
        for n in names:
            g=[x.get(n,0) for x in groups]
            row=dict(resource=n,produced=figure('produced',produced,n),export_quota=figure('to_export',to_export,n),exported=figure('exported',exported,n,1),imported=figure('imported',imported,n,1),net=round(sum(g),1) if g else None)
            if prod_use.get(n):row['production_lines_use']=round(prod_use[n],1)
            if n in prod_need:row['production_lines_need']=round(prod_need[n],1)
            if len(g)==3:row['to_use']=dict(after_export=g[0],other=g[1],production=g[2])
            elif g:row['to_use_groups']=g
            subjects=[dict(tag=t,name=self.country_name(t),**delivered(givers,givers_raw,t,n)) for t,v in sorted(givers.items(),key=lambda x:-x[1].get(n,0)) if v.get(n)]
            row['from_subjects']=subjects[:5]
            producers=sorted(((sid,v[n]) for sid,v in states.items() if v.get(n)),key=lambda x:-x[1]);top=producers[:limit]
            # Both lists are cut; the full sizes are given when rows were left out.
            if len(subjects)>5:row['from_subjects_count']=len(subjects)
            if len(producers)>limit:row['producing_states_count']=len(producers)
            for key,rows_,who in (('imported_from',imp_deals,'exporter'),('exported_to',exp_deals,'receiver')):
                if rows_ is None:continue
                mine=sorted((d for d in rows_ if d['resource']==n),key=lambda d:-(d['delivered'] or 0))
                if not mine:continue
                row[key]=[{**dict(tag=d[who],name=self.country_name(d[who]),amount=round(d['delivered'],1) if d['delivered'] is not None else None,factories=d['factories']),
                           **({'convoy_efficiency':d['convoy_efficiency']} if d['convoy_efficiency'] is not None and d['convoy_efficiency']<1 else {})} for d in mine[:8]]
                if len(mine)>8:row[key+'_count']=len(mine)
            row['top_states']=[]
            for sid,_ in top:
                s=self.state(sid);entry=dict(state=s.get('name') or sid,**delivered(states,states_raw,sid,n),infra=s.get('infra'))
                if s.get('owner') not in (None,tag):entry.update(occupied=True,factories_allowed=False)
                # free_slots is an extra: game files that cannot be read must not cost the whole ledger.
                try:slots=self.building_slots(sid,tag)
                except CopilotError:slots=None
                if slots:entry['free_slots']=slots.get('free')
                row['top_states'].append(entry)
            ledger.append(row)
        ledger.sort(key=lambda x:(x['net'] is None,x['net'] or 0))
        law=next((i for i in self.politics(c)['ideas_and_spirits'] if i in ('free_trade','export_focus','limited_exports','closed_economy')),None)
        deals=None
        if imp_deals is not None:
            deals=dict(imports_count=len(imp_deals),import_factories=int(sum(d['factories'] or 0 for d in imp_deals)),exports_count=len(exp_deals),
                       export_units=round(sum(d['delivered'] or 0 for d in exp_deals),1))
        return dict(tag=tag,trade_law=law,trade_deals=deals,resources=ledger,evidence='country/resources: produced = total from controlled states (after compliance/efficiency as saved); export_quota = to_export set by the trade law (e.g. limited_exports 25 %), exported = actually sold; to_use.after_export = produced − quota, to_use.production = consumption of production lines, to_use.other = other saved consumption (source not identified); net = sum of to_use, negative = deficit. production_lines_use = the sum of the saved amount of your military and naval lines (what they use, matches to_use.production); production_lines_need = the sum of their saved need, the part they do not get, the same figure hoi4_get_production shows per line and as resource_deficits (0 = the lines save a need of 0, absent = no need saved). A figure is left out when the save holds no block for it (unknown, not 0). imported_from / exported_to: the trade deals as saved (each exporter keeps one export record per deal): the other country, the units delivered and the civilian factories the buyer pays (factories); convoy_efficiency below 1 when convoys are lost. trade_deals.import_factories is the "Trade imports" line of the construction panel; top_states from your origin records with infrastructure and free building slots. amount in top_states and from_subjects = the saved amount of the origin records x their saved efficiency; amount_before_efficiency is added where the two differ.')

    def country_wargoals(self,tag,c):
        # 1.19 keeps a country's held wargoals in diplomacy/wargoals (keyed by type).
        enemies=self.enemies_of(tag)
        out=[]
        for kind,b in named_children(child(c.block('diplomacy'),'wargoals')):
            actor,target=b.get('wargoaldata_actor') or tag,b.get('wargoaldata_recipient')
            if not isinstance(target,str):continue
            # at_war is about the saved actor, which need not be the country whose block holds the record.
            row=dict(actor=actor,target=target,target_name=self.country_name(target),type=b.get('type') or kind,type_name=self.game.name(b.get('type') or kind) if self.game is not None else None,at_war=target in (enemies if actor==tag else self.enemies_of(actor)))
            # A wargoal from a focus or justification may include an expiry date (e.g. expire="1940.1.1.12").
            # No expire in the record = the save sets no end date for it.
            expire=b.get('expire')
            if isinstance(expire,str) and game_days(expire) is not None and not expire.startswith('1.1.1'):
                row['expire']=expire;left=days_between(self.root.get('date'),expire)
                if left is not None:row['days_left']=left
            out.append(row)
        return out

    def all_wargoals(self):
        # Every held wargoal in the save, for "who can declare war on whom".
        if getattr(self,'_all_wg',None) is None:
            rows=[]
            for t,c in named_children(self.root.block('countries')):
                for w in self.country_wargoals(t,c):rows.append(dict(w,actor_name=self.country_name(w['actor'])))
            self._all_wg=rows
        return self._all_wg

    def _player_war(self,player,local,side):
        # The war as the game's War Summary shows it: the player's faction and subjects
        # against everyone at war with them. The war graph above also pulls in parallel
        # parallel wars connected through shared enemies, whose losses the player's War Summary leaves out.
        try:c=self.country(player)[1];subs={p['subject'] for p in self.diplomacy(player,c)['subjects']}
        except CopilotError:subs=set()
        own={t for t in (self.allies_of(player)|subs|{player}) if t in side and side[t]==side[player]}
        pairs=[e for e in local if (e['first'] in own)!=(e['second'] in own)]
        enemies={e['second'] if e['first'] in own else e['first'] for e in pairs}
        own_lost=numbers_sum(e['first_casualties'] if e['first'] in own else e['second_casualties'] for e in pairs)
        enemy_lost=numbers_sum(e['second_casualties'] if e['first'] in own else e['first_casualties'] for e in pairs)
        return dict(your_side=sorted(own),enemies=sorted(enemies),your_side_losses=own_lost,enemy_losses=enemy_lost,note='Totals over the saved bilateral wars between your faction and subjects and everyone at war with them, as the in-game War Summary counts them. Bilateral totals run from the first war between two countries, so a war joined later can include earlier losses (e.g. Poland 1939).')

    AUTONOMY_EFFECTS_SHOWN=8
    # The explanations inside an autonomy object; they read the same for every subject.
    AUTONOMY_NOTE_KEYS=('note','effects_note')

    @staticmethod
    def notes_once(rows,field,keys):
        """Take explanations that read the same in every row out of rows[i][field] and return them
        once, as {key: text}, for the top of the answer. The objects are replaced by copies:
        some of them are cached per save and are also shown whole elsewhere."""
        shared={}
        for row in rows:
            obj=row.get(field)
            if not isinstance(obj,dict):continue
            for k in keys:
                if isinstance(obj.get(k),str):shared.setdefault(k,obj[k])
            row[field]={k:v for k,v in obj.items() if k not in shared or v!=shared[k]}
        return shared

    def autonomy(self,tag):
        # country/diplomacy/autonomy_state: progress, current/previous/next level and path,
        # plus the effects pushing it; levels' min_freedom_level from common/autonomous_states.
        c=child(self.root.block('countries'),str(tag))
        a=child(child(c,'diplomacy'),'autonomy_state')
        if a is None:return None
        name=lambda k:(self.game.name(k) if self.game is not None else None) or k
        level=lambda k:self.game.autonomy_levels().get(k) if self.game is not None and k else None
        out=dict(current=a.get('current_state'),current_name=name(a.get('current_state')),progress=number(a.get('progress')))
        if a.get('next_state'):out.update(next=a.get('next_state'),next_name=name(a.get('next_state')))
        if a.get('prev_state'):out['previous']=a.get('prev_state')
        path=[x for x in a.values('path') if isinstance(x,str)]
        if path:out['path']=path
        cur,nxt=level(out['current']),level(out.get('next'))
        if cur:out['current_min_freedom_level']=cur.get('min_freedom_level')
        if nxt:out['next_min_freedom_level']=nxt.get('min_freedom_level')
        # A key the installed game has no text for (a mod, a scripted effect) is shown as saved, like the level names.
        eff=[dict(desc=name(e.get('desc')) if e.get('desc') else None,value=number(e.get('value')),since=e.get('date')) for e in a.blocks('effect')]
        eff=[e for e in eff if e['value']]
        if eff:
            if len(eff)>self.AUTONOMY_EFFECTS_SHOWN:
                # The rows that move the score most are kept, and the cut is said: effects_total still sums all of them.
                out['effects']=sorted(eff,key=lambda e:-abs(e['value']))[:self.AUTONOMY_EFFECTS_SHOWN]
                out['effects_count']=len(eff)
            else:out['effects']=eff
            # Each effect value is the cumulative autonomy score change since its date; their sum is the total change.
            total=round(sum(e['value'] for e in eff),3)
            out['effects_total']=total
            if out.get('progress') is not None and len({e['since'] for e in eff})==1:
                out['progress_at_effects_start']=round(out['progress']-total,3)
            out['effects_note']=('each value is the cumulative change of the autonomy score (progress) since its date, not a daily or monthly rate; '
                                 'effects_total is the change since then. Negative moves the subject toward the previous, less free level, positive toward the next. '
                                 f'With more than {self.AUTONOMY_EFFECTS_SHOWN} saved effects only the largest are listed and effects_count gives their number; effects_total covers all of them.')
        # Freedom = score / NCountry.AUTONOMOUS_TOTAL_SCORE (5000), so a level spans (its min to the next min) x 5000
        # points (e.g. score 3488 in a 3000-4000 tier displays as 488 of 1000 toward the next autonomy level).
        total=self.game.define_number('NCountry.AUTONOMOUS_TOTAL_SCORE') if self.game is not None else None
        window=self.game.define_number('NDiplomacy.MAX_SCORE_DIFF_TO_CHANGE_AUTONOMY') if self.game is not None else None
        cmin,nmin,score=(cur or {}).get('min_freedom_level'),(nxt or {}).get('min_freedom_level'),out.get('progress')
        if total and score is not None and isinstance(cmin,(int,float)):
            out['freedom_level']=round(score/total,4)
            out['points_in_level']=round(score-cmin*total,2)
            if isinstance(nmin,(int,float)):
                out['points_needed_for_next']=round((nmin-cmin)*total,2)
                out['points_to_next']=round(nmin*total-score,2)
                if window is not None:out['within_change_window_of_next']=out['points_to_next']<=window
            if window is not None:
                out['within_change_window_of_previous']=out['points_in_level']<=window
                out['change_window_points']=window
        out['note']=('progress is the saved autonomy score; freedom_level = progress / NCountry.AUTONOMOUS_TOTAL_SCORE. points_in_level of '
                     'points_needed_for_next is the "x/1000 points until Dominion" of the in-game tooltip. A level change by diplomacy is '
                     'allowed within NDiplomacy.MAX_SCORE_DIFF_TO_CHANGE_AUTONOMY points of the next or previous cap.')
        return out

    def _war_groups(self, player):
        """Prefer each saved roster. Group bilateral records without a roster by opposition."""
        edges = [e for e in self.war_relations() if e['first'] != e['second']]
        by_pair = {}
        for edge in edges:
            by_pair.setdefault(frozenset((edge['first'], edge['second'])), []).append(edge)
        declared = [war for war in self._active_wars() if self._has_war_sides(war)]
        coverage = Counter(frozenset((a, b)) for war in declared for a in war['attackers'] for b in war['defenders'])
        for war in declared:
            side = {t: 0 for t in war['attackers']}
            side.update((t, 1) for t in war['defenders'])
            local = []
            for a in war['attackers']:
                for b in war['defenders']:
                    pair = frozenset((a, b))
                    if coverage[pair] == 1:
                        local.extend(by_pair[pair])
                    else:
                        # The bilateral record does not allocate its losses to individual
                        # named wars. Preserve the opponent without counting those losses twice.
                        local.append(dict(first=a, second=b, start_date=None, first_casualties=None,
                                          second_casualties=None, first_instigator=None))
            yield war, side, local, True
        edges = [edge for pair, records in by_pair.items() if pair not in coverage for edge in records]
        adjacent={}
        for e in edges:
            adjacent.setdefault(e['first'],set()).add(e['second']);adjacent.setdefault(e['second'],set()).add(e['first'])
        seen=set()
        for start in sorted(adjacent,key=lambda t:(t!=player,t)):
            if start in seen:continue
            # Two-colour each connected war graph into opposing sides.
            side={start:0};queue=[start];bipartite=True
            while queue:
                t=queue.pop()
                for o in adjacent[t]:
                    if o not in side:side[o]=1-side[t];queue.append(o)
                    elif side[o]==side[t]:bipartite=False
            seen.update(side)
            members=set(side);local=[e for e in edges if e['first'] in members]
            yield None, side, local, bipartite

    def _war_rosters(self, player, factions):
        """Project conflict names and sides without reading unit, casualty or subject summaries."""
        for declared, side, local, bipartite in self._war_groups(player):
            sides = [sorted(t for t, group in side.items() if group == k) for k in (0, 1)]
            labels = []
            for members in sides:
                names = sorted({factions[t] for t in members if factions.get(t)})
                labels.append(names[0] if names else members[0])
            name = ' vs '.join(labels)
            if declared is not None:
                roles = ('attackers', 'defenders')
                roster = dict(declared, name=declared['name'] or name, roles_known=True, derived_from='active_war')
            else:
                day = lambda date: tuple(int(x) if x.isdigit() else 0 for x in str(date).split('.'))
                starts = [str(e['start_date']) for e in local if e['start_date']]
                start = min(starts, key=day, default=None)
                # The attackers are the side that opened the conflict. When only one side started
                # any of its bilateral wars, that is the side; when both did, the wars with the
                # earliest start date decide, and a tie between the sides leaves it unknown. Counting
                # declarations would let later ones outvote the war that began it all.
                started = {side[who] for edge in local if (who := self.war_instigator(edge)) is not None}
                if len(started) == 2 and start is not None:
                    started = {side[who] for edge in local if edge['start_date'] and day(edge['start_date']) == day(start)
                               and (who := self.war_instigator(edge)) is not None}
                known = len(started) == 1
                first_attacks = 0 in started if known else sides[0][0] < sides[1][0]
                roles = ('attackers', 'defenders') if first_attacks else ('defenders', 'attackers')
                roster = dict(name=name, start_date=start, roles_known=known, derived_from='war_relations')
            roster.update(zip(roles, sides))
            yield roster, roles, side, local, bipartite

    def wars(self,tag='',player_required=True):
        try:player,_=self.country(tag)
        except CopilotError:
            # Grouping the wars needs no player; the world overview still wants them then.
            if player_required:raise
            player=None
        factions={}
        for b in self.root.blocks('faction')+blocks(self.root.block('factions'),'faction'):
            label=faction_label(b)
            for m in bare(b.block('members')):factions.setdefault(str(m),label)
        conflicts = []
        for roster, roles, side, local, bipartite in self._war_rosters(player, factions):
            sides = (roster[roles[0]], roster[roles[1]])
            def summary(k):
                facts=[self._country_war_facts(t) for t in sides[k]]
                for f in facts:f['faction']=factions.get(f['tag'])
                # A country without a units block (or without a country block) has unknown
                # strength: it is counted as missing, never as zero divisions.
                missing=sum(1 for f in facts if f.get('fielded_divisions') is None)
                # Each end of a bilateral war is counted for the side it is on. In a war graph that does not
                # split into two sides an edge can have both ends on one side: both losses are then that side's.
                lost=[x for e in local for end,x in (('first',e['first_casualties']),('second',e['second_casualties'])) if side[e[end]]==k]
                divs=[f['fielded_divisions'] for f in facts if f.get('fielded_divisions') is not None]
                labels=sorted({f['faction'] for f in facts if f['faction']})
                for f in facts:
                    # A co-belligerent outside the side's faction(s) must not read as a member.
                    if labels and not f['faction']:f['in_faction']=False
                if len(labels)==1:
                    for f in facts:
                        if f['faction']==labels[0]:del f['faction']
                return dict(factions=labels,members=facts,total_fielded_divisions=sum(divs) if divs else None,countries_without_unit_data=missing,casualties_suffered=numbers_sum(lost),capitulated_count=sum(1 for f in facts if f.get('capitulated')))
            conflict = dict(roster, bilateral_wars=len(local))
            conflict.update({roles[0]: summary(0), roles[1]: summary(1)})
            if not bipartite:conflict['note']='Sides overlap (a country is at war with members of its own side); grouping is approximate. casualties_suffered of a side then includes what its members lost fighting each other.'
            if player is not None and player in side:
                rows=[]
                for e in local:
                    if player not in (e['first'],e['second']):continue
                    mine=e['first']==player;other=e['second'] if mine else e['first']
                    row=self._country_war_facts(other);row.pop('fielded_divisions',None)
                    who=self.war_instigator(e)
                    row.update(war_start=e['start_date'],enemy_losses=e['second_casualties'] if mine else e['first_casualties'],player_losses=e['first_casualties'] if mine else e['second_casualties'],player_started=(who==player) if who is not None else None,started_by=who)
                    rows.append(row)
                rows.sort(key=lambda r:-(r['enemy_losses'] or 0))
                inflicted=numbers_sum(r['enemy_losses'] for r in rows);suffered=numbers_sum(r['player_losses'] for r in rows)
                quiet=[r['tag'] for r in rows if r['enemy_losses']==0 and r['player_losses']==0]
                # A war without losses yet (declared today) still has a start date and a country that started it.
                quiet_facts=[{k:v for k,v in r.items() if k not in ('enemy_losses','player_losses')} for r in rows if r['tag'] in quiet]
                conflict['player_summary']=dict(side=roles[side[player]],enemies=[r for r in rows if r['tag'] not in quiet],enemies_without_casualties=quiet,enemies_without_casualties_facts=quiet_facts,total_casualties_inflicted=inflicted,total_casualties_suffered=suffered,kill_ratio=ratio(inflicted,suffered) if suffered else None)
                if not roster['roles_known']:conflict['player_summary']['side_note']='roles_known is false: side only names the key that holds the player\'s side, the save does not decide who started this war.'
                conflict['player_war']=self._player_war(player,local,side)
                outside=self.allies_outside_war(player,{r['tag'] for r in rows})
                conflict['player_summary'].update(allies_not_in_war_count=len(outside),allies_not_in_war=outside)
                if outside:conflict['player_summary']['allies_not_in_war_note']="The player's subjects and faction members with no saved war against the player's enemies here (in_war no), or only some of them (partial). The save does not record why or whether a call to arms is possible or pending; check the diplomacy screen in-game."
            conflicts.append(conflict)
        conflicts.sort(key=lambda x:'player_summary' not in x)
        allies=self.allies_of(player) if player is not None else set()
        wg=self.all_wargoals()
        # Held wargoals that are not yet a war: the countries that can declare war now.
        pending=[w for w in wg if not w['at_war']]
        involving=[w for w in pending if w['target'] in allies or w['actor'] in allies]
        against=[w for w in involving if w['target'] in allies and w['actor'] not in allies]
        ours=[w for w in involving if w['actor'] in allies and w['target'] not in allies]
        # Held by one member of the player's faction against another (the player included, as
        # holder or as target): not usable while both are members, so in neither of the other lists.
        within=[w for w in pending if w['actor'] in allies and w['target'] in allies and w['target']!=w['actor']]
        return dict(player=player,wargoals_within_your_side=within[:20],wargoals_within_your_side_count=len(within),wargoals_within_your_side_note='wargoals held inside your own faction: yours against a member, and a member\'s against you or another member (actor = the holder). They cannot start a war while both countries are in the faction, so the other two lists leave them out',at_war='player_summary' in conflicts[0] if conflicts else False,wars=conflicts,wargoals_pending_against_your_side=against[:20],wargoals_pending_against_your_side_count=len(against),your_side_wargoals_pending=ours[:20],your_side_wargoals_pending_count=len(ours),evidence='Named active_war records provide their saved sides. Remaining wars are grouped from bilateral war_relation records, so inferred sides can differ from formal declarations. Inferred attackers/defenders follow the saved first_was_instigator of each bilateral war (yes = first started it, no = second; started_by on the enemy rows): the attackers are the side that started them, and when both sides started some, the side that started the earliest one (start_date). roles_known false = the save does not decide it (no instigator saved, or both sides started a war on the earliest date), and the two keys are then only labels for the sides, not who attacked. A row without started_by and player_started has no saved instigator. enemies_without_casualties = tags of the player\'s enemies with no recorded losses on either side; enemies_without_casualties_facts gives their war_start and who started it. In a war whose sides overlap (note on the war) casualties_suffered counts every loss of the side\'s members, also against each other. total_fielded_divisions sums the members that have unit data and is absent when none has; countries_without_unit_data counts the others. in_faction false = a member outside the faction(s) of its side. The pending wargoal lists show at most 20 rows; the *_count keys give the full number. expire/days_left on a pending wargoal = the saved date it runs out and the game days until then (absent = no end date saved). Casualties are per bilateral war as saved; capitulation from country diplomacy.')

    def _war_relation_records(self):
        """Every saved war_relation block once, keyed (first, second, start_date) -> its scalars.

        Kept next to war_relations() because two things need the raw record: the instigator
        flag has three states (yes / no / not saved) and player_war_relations exposes the
        saved scalars of every bilateral war, also those stored in the opponent's block."""
        if getattr(self,'_war_records',None) is None:
            records={}
            for _,c in named_children(self.root.block('countries')):
                for _,r in named_children(child(c.block('diplomacy'),'active_relations')):
                    for w in r.blocks('war_relation'):
                        a,b=w.get('first'),w.get('second')
                        if isinstance(a,str) and isinstance(b,str):records.setdefault((a,b,w.get('start_date')),w.scalars())
            self._war_records=records
        return self._war_records

    def war_instigator(self,e):
        """The tag that started one bilateral war (first_was_instigator yes -> first,
        no -> second), or None when the save does not record it."""
        flag = e['first_instigator']
        return e['first'] if flag is True else e['second'] if flag is False else None

    def enemies_of(self,tag):
        # One tag -> enemies table per war-relation list: callers ask once per ally, subject and
        # holder, and filtering every bilateral war each time grew with the size of the faction.
        relations=self.war_relations();index=self.__dict__.get('_enemy_index')
        if index is None or index[0] is not relations:
            table={}
            for e in relations:
                table.setdefault(e['first'],set()).add(e['second']);table.setdefault(e['second'],set()).add(e['first'])
            index=self._enemy_index=(relations,table)
        return set(index[1].get(tag,()))

    def allies_of(self,tag):
        allies={tag}
        for b in self.root.blocks('faction')+blocks(self.root.block('factions'),'faction'):
            members=[str(x) for x in bare(b.block('members'))]
            if tag in members:allies.update(members)
        return allies

    def own_side(self,tag):
        """`tag` with its faction members, its subjects and its overlord: the countries whose land,
        supply hubs, ports, ships and wings stand on `tag`'s side on the map. allies_of() stays
        the faction alone. A country `tag` is at war with is never on its side."""
        cache=self.__dict__.setdefault('_own_side',{})
        if tag not in cache:
            side=set(self.allies_of(tag))
            for overlord,subject in self.relation_index()[0]:
                if overlord==tag and isinstance(subject,str):side.add(subject)
                elif subject==tag and isinstance(overlord,str):side.add(overlord)
            cache[tag]=frozenset((side-self.enemies_of(tag))|{tag})
        return set(cache[tag])

    def war_participation(self,tag,enemies):
        """How far `tag` shares a set of enemies: ('yes'|'partial'|'no', shared, missing).

        A subject or faction member is not automatically in every war of its
        overlord/faction (e.g. a puppet created mid-war); only saved war_relations count."""
        mine=self.enemies_of(tag);shared=sorted(enemies&mine);missing=sorted(enemies-mine)
        return ('yes' if not missing else 'partial' if shared else 'no'),shared,missing

    def allies_outside_war(self,tag,enemies):
        """Subjects and faction members of `tag` that are not at war with all of `enemies`."""
        if not enemies:return []
        _,c=self.country(tag)
        subjects={p['subject']:p for p in self.diplomacy(tag,c)['subjects'] if isinstance(p['subject'],str)}
        rows=[]
        for t in list(subjects)+sorted(self.allies_of(tag)-{tag}-set(subjects)):
            if t in enemies:continue
            status,shared,missing=self.war_participation(t,enemies)
            if status=='yes':continue
            row=self._country_war_facts(t)
            row.update(relation='subject' if t in subjects else 'faction_member',in_war=status)
            if t in subjects:row['autonomy_state']=subjects[t].get('autonomy_state')
            if status=='partial':row.update(at_war_with_count=len(shared),not_at_war_with=missing[:12],not_at_war_with_count=len(missing))
            rows.append(row)
        return rows

    BORDER_NOTE='Province-level control as saved, reported by state name (the same state can appear on both sides when a front runs through it); sea routes/naval invasions are not covered. Borders count only where troops can cross: links touching states the game marks impassable are excluded (reported as impassable_border). General HOI4 engine rule (not in the game script files): units cannot attack an enemy from the land of a country that is not itself at war with that enemy; a call to arms brings that country and its border into the war. A strait crossing (two land provinces joined across a sea province in map/adjacencies.csv) counts as a border; strait_only / via_strait_only mark contact that exists only across a strait, which can be closed to troops (adjacency rules in the game files, enemy ships in the strait). When province buildings are saved, direct.own_state_supply and direct.target_state_supply list supply hubs, ports and railway levels on each side of the border (0 = none built) plus nearest_hub (land steps through that side\'s land, which includes its faction, subjects and overlord; searched up to 8 steps, found false = none within searched_steps, whole_area_searched true = none on all the land that side can reach) when a border state has no hub of its own.'

    def province_controllers(self):
        """Land province -> controlling tag. The save stores a province controller only
        where it differs from the state's owner, so a front inside a state is resolved."""
        if getattr(self,'_province_controllers',None) is None:
            m=self.require_map()
            owners={int(k):b.get('owner') for k,b in named_children(self.root.block('states')) if str(k).isdigit()}
            saved={}
            for k,b in named_children(self.root.block('provinces')):
                who=b.get('controller') if isinstance(b,Block) else None
                if isinstance(who,str) and str(k).isdigit():saved[int(k)]=who
            self._province_controllers={p:saved.get(p) or owners.get(sid) for p,sid in m.state_of.items() if isinstance(saved.get(p) or owners.get(sid),str)}
        return self._province_controllers

    def state_control(self,sid):
        """Counter of controlling tags over a state's provinces."""
        m=self.require_map();ctrl=self.province_controllers()
        return Counter(ctrl[p] for p in m.provinces_of.get(sid,[]) if p in ctrl)

    def state_name(self,sid):
        return self.names.get(sid) or sid

    def require_map(self):
        m=getattr(self,'map',None)
        if m is None or not m.available:
            raise CopilotError('MAP_UNAVAILABLE','State borders need the installed game map'+(f' ({m.reason})' if m is not None and m.reason else '')+'.',self.MAP_HELP)
        return m

    MAP_HELP='Tell the player: the game map could not be read; the message names the reason. When no game folder was found, set HOI4_GAME_DIR in the MCP client configuration to the game folder (the one that contains map/ and common/) and restart the client. When one map file is named as missing or damaged, let Steam verify the game files. Tools that do not need the map still work, for example hoi4_get_wars, hoi4_get_country_details and hoi4_get_production.'
    GAME_FILES_HELP='Tell the player: the game installation was not found. Set HOI4_GAME_DIR in the MCP client configuration to the game folder (the one that contains common/ and localisation/) and restart the client. Tools that read only the save still work.'

    def divisions_by_state(self,tag):
        """How many of `tag`'s divisions stand in each state (division location province)."""
        m=self.require_map();c=child(self.root.block('countries'),tag);units=c.block('units') if c is not None else None
        return Counter(m.state_of.get(d.get('location')) for d in (units.blocks('division') if units is not None else []))

    def border_states(self,tag,blocked=False,strait_only=False):
        """{other controller: {own state: {their states}}} for every neighbour of `tag`
        that troops can cross to (land/strait), from province-level control;
        blocked=True gives the links that touch impassable states instead;
        strait_only=True keeps the crossable state pairs joined by straits alone."""
        if getattr(self,'_borders',None) is None:
            m=self.require_map();ctrl=self.province_controllers();index=({},{});kinds={}
            for a,b,kind in m.links:
                ca,cb=ctrl.get(a),ctrl.get(b)
                if not ca or not cb or ca==cb:continue
                sa,sb=m.state_of[a],m.state_of[b]
                wall=sa in m.impassable or sb in m.impassable
                side=index[1 if wall else 0]
                side.setdefault(ca,{}).setdefault(cb,{}).setdefault(sa,set()).add(sb)
                side.setdefault(cb,{}).setdefault(ca,{}).setdefault(sb,set()).add(sa)
                if not wall:
                    kinds.setdefault((ca,cb,sa,sb),set()).add(kind);kinds.setdefault((cb,ca,sb,sa),set()).add(kind)
            straits={}
            for (ca,cb,sa,sb),seen in kinds.items():
                if seen=={'strait'}:straits.setdefault(ca,{}).setdefault(cb,{}).setdefault(sa,set()).add(sb)
            self._strait_borders=straits;self._borders=index
        if strait_only:return self._strait_borders.get(tag,{})
        return self._borders[1 if blocked else 0].get(tag,{})

    def strait_only_states(self,tag,other):
        """Own states of `tag` whose every crossing to land `other` controls is a strait."""
        full=self.border_states(tag).get(other,{});narrow=self.border_states(tag,strait_only=True).get(other,{})
        return {s for s,theirs in full.items() if narrow.get(s)==theirs}

    def _names(self,sids,limit=6):
        sids=sorted(sids,key=lambda s:str(self.state_name(s)))
        return [self.state_name(s) for s in sids[:limit]]+([f'+{len(sids)-limit} more'] if len(sids)>limit else [])

    def relations_of(self,tag):
        _,c=self.country(tag);d=self.diplomacy(tag,c)
        subjects={p['subject'] for p in d['subjects']};overlords={p['overlord'] for p in d['overlords']}
        return dict(enemies=self.enemies_of(tag),subjects=subjects,overlords=overlords,faction=self.allies_of(tag)-{tag}-subjects-overlords)

    @staticmethod
    def relation_label(other,rel):
        return next((label for label,key in (('enemy','enemies'),('subject','subjects'),('overlord','overlords'),('faction_member','faction')) if other in rel[key]),'other')

    def _border_state_supply(self,sids,side_tag,other_tag,limit=6):
        """Compact supply-hub, port and railway summary per border state for `side_tag` (None when
        the save holds no province buildings). Counts only provinces held by `side_tag` when a state
        is split, and looks for the nearest hub through `side_tag`'s own side (excluding `other_tag`)."""
        if self.root.block('provinces') is None:return None
        m=self.require_map();ctrl=self.province_controllers();pb=self.province_buildings();adj=self.province_links()
        # Subjects and overlords supply each other like faction members (the same side as in supply_network).
        allies=self.own_side(side_tag)
        side_friends={side_tag} if other_tag in allies else (allies|{side_tag})-{other_tag}
        def nearest_hub(starts,cap=8):
            seen=set(starts);front=list(starts)
            for step in range(1,cap+1):
                nxt=[]
                for p in front:
                    for q in adj.get(p,()):
                        if q in seen or q in m.sea or ctrl.get(q) not in side_friends:continue
                        seen.add(q);nxt.append(q)
                found=[p for p in nxt if 'supply_node' in pb.get(p,{})]
                if found:
                    best=max(found,key=lambda p:(pb[p]['supply_node'][0],m.state_of.get(p) in sids,-p))
                    row=dict(state=self.state_name(m.state_of.get(best)),steps=step)
                    if ctrl.get(best)!=side_tag:row['holder']=self.country_name(ctrl.get(best)) or ctrl.get(best)
                    return row
                front=nxt
                if not front:return dict(found=False,searched_steps=step,whole_area_searched=True)
            # Said outright, so that a state without a hub in reach does not look like one nobody checked.
            return dict(found=False,searched_steps=cap)
        ordered=sorted(sids,key=lambda s:str(self.state_name(s)))
        rows=[]
        for s in ordered[:limit]:
            all_provs=m.provinces_of.get(s,[])
            provs=[p for p in all_provs if ctrl.get(p)==side_tag] or all_provs
            hubs=[p for p in provs if 'supply_node' in pb.get(p,{})]
            ports=[pb[p]['naval_base'][0] for p in provs if 'naval_base' in pb.get(p,{})]
            rails=[pb.get(p,{}).get('rail_way',(0,0))[0] for p in provs]
            dmg=sum(1 for p in provs if 'rail_way' in pb.get(p,{}) and pb[p]['rail_way'][1]<pb[p]['rail_way'][0])
            row=dict(state=self.state_name(s),supply_hubs_count=len(hubs),ports_count=len(ports),rail_max_level=max(rails,default=0),rail_provinces=sum(1 for x in rails if x),provinces=len(provs))
            if ports:row['max_port_level']=max(ports)
            if dmg:row['rail_damaged']=dmg
            if not hubs and provs:row['nearest_hub']=nearest_hub(provs)
            rows.append(row)
        return rows

    def borders(self,tag='',target=''):
        player,_=self.country(tag);rel=self.relations_of(player);mine=self.border_states(player)
        friends=sorted(rel['subjects'])+sorted(rel['faction']|rel['overlords'])
        if not target:
            order={'enemy':0,'subject':1,'overlord':2,'faction_member':3,'other':4}
            rows=[dict(tag=o,name=self.country_name(o),relation=self.relation_label(o,rel),via=self._names(states,4),strait_only=True if self.strait_only_states(player,o)==set(states) else None) for o,states in mine.items()]
            rows.sort(key=lambda r:(order[r['relation']],r['tag']))
            blocked=[]
            for a in friends:
                status,_,_=self.war_participation(a,rel['enemies'])
                if status=='yes' or not rel['enemies']:continue
                reach=sorted(o for o in self.border_states(a) if o in rel['enemies'] and o not in self.enemies_of(a))
                if reach:blocked.append(dict(tag=a,name=self.country_name(a),relation=self.relation_label(a,rel),borders_enemies=[self.country_name(o) or o for o in reach[:6]],borders_enemies_count=len(reach) if len(reach)>6 else None))
            return dict(player=player,neighbours=rows,neighbour_count=len(rows),allies_outside_war_bordering_enemies=blocked,hint='Pass target (tag or in-game name) for one country: direct border, borders through subjects/faction members and whether each is at war with the target.',note=self.BORDER_NOTE,map_notes=list(getattr(self.map,'notes',None) or ()) or None)
        target,_=self.country(target)
        if target==player:raise CopilotError('INVALID_TAG','target must be another country than the player.','Pass target as the tag or in-game name of another country, or omit target to list every neighbour.')
        at_war=target in rel['enemies'];divisions=self.divisions_by_state(player)
        out=dict(player=player,target=dict(tag=target,name=self.country_name(target),relation=self.relation_label(target,rel)),at_war='yes' if at_war else 'no')
        direct=mine.get(target,{})
        out['direct_border']='yes' if direct else 'no'
        wall=self.border_states(player,blocked=True).get(target,{})
        if wall:out['impassable_border']=dict(own_states=self._names(wall),target_states=self._names(set().union(*wall.values())),meaning='These states touch on the map, but at least one side is impassable terrain: troops cannot enter or attack across it.')
        narrow=self.strait_only_states(player,target)
        if direct:
            target_sids=set().union(*direct.values())
            drow=dict(own_states=self._names(direct),target_states=self._names(target_sids),player_divisions_in_own_states=sum(divisions.get(s,0) for s in direct),via_strait_only=self._names(narrow) if narrow else None)
            own_sup=self._border_state_supply(direct,player,target)
            tgt_sup=self._border_state_supply(target_sids,target,player)
            if own_sup is not None:
                drow['own_state_supply']=own_sup
                if len(direct)>len(own_sup):drow['own_state_supply_total']=len(direct)
            if tgt_sup is not None:
                drow['target_state_supply']=tgt_sup
                if len(target_sids)>len(tgt_sup):drow['target_state_supply_total']=len(target_sids)
            out['direct']=drow
        through=[]
        for a in friends:
            states=self.border_states(a).get(target)
            if not states:continue
            their_narrow=self.strait_only_states(a,target)
            through.append(dict(tag=a,name=self.country_name(a),relation=self.relation_label(a,rel),at_war_with_target='yes' if target in self.enemies_of(a) else 'no',their_states=self._names(states,5),target_states=self._names(set().union(*states.values()),5),player_divisions_there=sum(divisions.get(s,0) for s in states),via_strait_only=self._names(their_narrow,5) if their_narrow else None))
        out['through_allies_count']=len(through);out['through_allies']=through[:8]
        label=lambda t:self.country_name(t) or t
        summary=[f'{label(player)} is at war with {label(target)}.' if at_war else f'{label(player)} is not at war with {label(target)}.']
        if direct and narrow==set(direct):
            # A crossing over a sea province is not shared land, and it can be closed.
            summary.append(f'{label(player)} controls no land that touches {label(target)}-controlled land; the only crossing is over a strait, from: '+', '.join(str(x) for x in out['direct']['own_states'])+'. A strait can be closed to troops (adjacency rules, enemy ships in the strait); check in-game.')
        else:
            summary.append(f'{label(player)} controls passable land bordering {label(target)}-controlled land: '+', '.join(str(x) for x in out['direct']['own_states'])+'.' if direct else f'{label(player)} controls no passable land bordering {label(target)}-controlled land'+(' (the only contact, '+', '.join(str(x) for x in out['impassable_border']['own_states'])+', is impassable terrain).' if wall else '.'))
            if narrow:summary.append('Of these, the contact is only across a strait from: '+', '.join(str(x) for x in out['direct']['via_strait_only'])+'.')
        inside=[x['name'] or x['tag'] for x in through if x['at_war_with_target']=='yes'];outside=[x['name'] or x['tag'] for x in through if x['at_war_with_target']=='no']
        more=lambda names:f' (+{len(names)-8} more)' if len(names)>8 else ''
        if inside:summary.append('Allies with a border that are at war with the target: '+', '.join(inside[:8])+more(inside)+'.')
        if outside:summary.append('Allies with a border that are NOT at war with the target: '+', '.join(outside[:8])+more(outside)+'.')
        m=getattr(self,'map',None);m=m if m is not None and m.available else None
        if m is not None:
            ctrl=self.province_controllers()
            coastal=getattr(m,'coastal_sea',{});reg_of=getattr(m,'region_of',{})
            target_sea_regions={reg_of[s] for p,who in ctrl.items() if who==target for s in coastal.get(p,()) if s in reg_of}
            relevant=[dict(key=s['key'],name=s['name'],status=s['status'],navy=s['navy'],trade=s['trade'],army=s['army'],controllers=s['controllers']) for s in self.strait_statuses(player) if any(x['tag']==target for x in s['controllers']) or (s['navy']=='no' and bool(set(s['sea_regions'])&target_sea_regions))]
            if relevant:
                out['relevant_straits']=relevant
                for s in relevant:
                    if s['navy']=='no':summary.append(f"Strait/canal {s['name']} is closed to {label(player)}'s navy (status: {s['status']}, trade: {s['trade']}).")
        out['summary']=summary;out['note']=self.BORDER_NOTE
        if getattr(self.map,'notes',None):out['map_notes']=list(self.map.notes)
        return out

    SHARED_FALLBACK=('arms_factory','industrial_complex','dockyard','synthetic_refinery','fuel_silo','rocket_site','nuclear_reactor')

    def slot_factor(self,tag):
        """Sum of global_building_slots_factor from `tag`'s researched technologies and active ideas."""
        cache=self.__dict__.setdefault('_slot_factor',{})
        if tag not in cache:
            c=child(self.root.block('countries'),tag);rules=self.game.slot_rules()['factor'];total=0.0;sources=[]
            if c is not None:
                technology=c.block('technology');tech=child(technology,'technologies')
                # Same fallback as research(): some layouts keep the technologies directly under technology.
                if tech is None:tech=technology
                have={k for k,b in named_children(tech) if isinstance(b,Block) and (number(b.get('level')) or 0)>0}
                have|={str(x) for x in self.politics(c).get('ideas_and_spirits') or []}|{str(x) for x in (self.politics(c).get('laws') or {}).values()}
                for key in sorted(have & rules.keys()):total+=rules[key];sources.append(key)
            cache[tag]=(round(total,4),sources)
        return cache[tag]

    @staticmethod
    def queued_amount(b):
        # amount = new levels queued; a saved amount of 0 is a repair entry (to_repair=N) and
        # takes no new slot. A missing amount counts as one level.
        n=number(b.get('amount'))
        return 1 if n is None else max(0,int(n))

    def queued_buildings(self,tag):
        """Slot-sharing buildings in `tag`'s construction queue, per state."""
        cache=self.__dict__.setdefault('_queued',{})
        if tag not in cache:
            c=child(self.root.block('countries'),tag);out=Counter()
            shared=self.game.slot_rules()['shared'] or set(self.SHARED_FALLBACK)
            for b in blocks(child(c.block('production') if c is not None else None,'general_lines'),'building'):
                sub=b.block('building')
                if sub is not None and sub.get('template') in shared and number(sub.get('location')) is not None:out[int(sub.get('location'))]+=self.queued_amount(b)
            cache[tag]=out
        return cache[tag]

    def building_slots(self,sid,holder):
        """total = floor(category slots x (1 + holder's slot factor)) + the state's saved
        extra slots; used = levels of slot-sharing buildings; queued = holder's queue."""
        if self.game is None:return None
        if self._states is None:self.state(sid)
        b=self._states.get(str(sid));rules=self.game.slot_rules()
        base=rules['base'].get(b.get('state_category')) if b is not None else None
        if not isinstance(base,(int,float)):return None
        shared=rules['shared'] or set(self.SHARED_FALLBACK)
        factor,_=self.slot_factor(holder)
        total=int(base*(1+factor)+1e-6)+int(number(b.get('extra_shared_slots')) or 0)
        used=sum(int(number(value(e.value,'level')) or 0) for e in (b.block('buildings').entries() if b.block('buildings') is not None else []) if e.key in shared and isinstance(e.value,Block))
        queued=self.queued_buildings(holder).get(int(sid),0)
        # 0 only when the holder's production block was read; without it the queue is unknown.
        queue_read=child(child(self.root.block('countries'),holder),'production') is not None
        return dict(total=total,used=used,queued=queued if queued or queue_read else None,free=max(total-used-queued,0))

    def free_slot_states(self,tag,limit=15):
        """States `tag` owns or fully holds, with free building slots, most free first."""
        player,c=self.country(tag)
        # The game folder gives both the slot rules and the map: a building-slot question
        # without it should name the game files, not the state borders.
        if self.game is None:raise CopilotError('GAME_FILES_UNAVAILABLE','Building slots need the installed game files.',self.GAME_FILES_HELP)
        self.require_map()
        # Without a saved cores block nothing says which owned states are cores (as in territory()).
        cores_block=c.block('cores');cores_known=cores_block is not None
        cores={self.state_id(x) for x in bare(cores_block)};rows=[]
        for k,b in named_children(self.root.block('states')):
            if not str(k).isdigit():continue
            sid=int(k);owner=b.get('owner');control=self.state_control(sid)
            if not (control and set(control)=={player}):continue
            slots=self.building_slots(sid,player)
            if not slots or slots['free']<=0:continue
            status='occupied' if owner!=player else 'owned' if not cores_known else 'core' if sid in cores else 'owned non-core'
            row=dict(name=self.state_name(sid),status=status,owner=owner if owner!=player else None,**slots)
            if owner!=player:row['factories_allowed']=False
            res=b.block('resistance');comp=number(value(res,'compliance'))
            if row['status']!='core' and comp is not None:row['compliance']=round(comp,1)
            infra=number(value(child(b.block('buildings'),'infrastructure'),'level'))
            if infra is not None:
                row['infra']=infra
                speed=self.construction_speed(infra)
                if speed is not None:row['construction_speed']=speed
            rows.append(row)
        by=Counter();free=Counter()
        for r in rows:by[r['status']]+=1;free[r['status']]+=r['free']
        factor,sources=self.slot_factor(player)
        # Show the roomiest states of every status, so core states never hide the (often larger)
        # free space in owned non-core and occupied states. One row per status in turn: `limit`
        # is a true maximum, and room one status does not need goes to the others.
        order=('core','owned','owned non-core','occupied')
        groups={st:sorted((x for x in rows if x['status']==st),key=lambda r:(-r['free'],str(r['name']))) for st in order}
        take=dict.fromkeys(order,0);room=max(0,limit)
        while room>0 and any(take[st]<len(groups[st]) for st in order):
            for st in order:
                if room>0 and take[st]<len(groups[st]):take[st]+=1;room-=1
        shown=[r for st in order for r in groups[st][:take[st]]]
        occ=self.game.allied_buildings()
        cut={}
        if len(shown)<len(rows):
            hidden=', '.join(f'{len(groups[st])-take[st]} {st}' for st in order if len(groups[st])>take[st])
            more='ask again with a higher limit for the rest' if limit<self.FREE_SLOT_LIMIT_MAX else 'limit is at its maximum, so name the other states in query to read their building_slots'
            # total/returned/truncated is the shape the server reports under data.lists_cut.
            cut=dict(states_cut=f'{len(shown)} of {len(rows)} states shown (the roomiest of each status); not shown: {hidden}. To see them, {more}.',total=len(rows),returned=len(shown),truncated=True)
        note='total = floor(state category slots x (1 + slot_factor)) + the state\'s saved extra slots; used = built levels of slot-sharing buildings (factories, dockyards, refineries, silos…); queued = your construction queue; free = total - used - queued. Only states you hold completely are listed. occupied (owned by another country): factories_allowed=false; you can only build the buildings in occupied_buildable there (allied_build in the game files), so their free slots are not room for factories. For occupied states the factor is taken from your technologies, which is an assumption; compliance/resistance effects on what a factory there yields are in hoi4_lookup_game_data (kind compliance_modifier / occupation_law).'
        if not cores_known:note+=' The save holds no cores block for this country, so which owned states are cores is unknown: they are listed with status "owned".'
        return dict(states=shown,states_with_free_slots=len(rows),**cut,build_costs=self.build_costs(),occupied_buildable=[self.game.name(k) or k for k in occ] if occ else None,free_by_status={k:dict(states=by[k],free_slots=free[k]) for k in by},slot_factor=factor,slot_factor_from=sources,note=note)

    # The highest limit hoi4_get_states accepts; above it "ask again with a higher limit" is a dead end.
    FREE_SLOT_LIMIT_MAX=80

    def construction_speed(self,infra):
        # 1 + infra x effect / max level, both from the game files; None when unknown.
        if self.game is None or number(infra) is None:return None
        r=self.game.infra_speed_rule()
        if not r['effect'] or not r['max_level']:return None
        return round(1+number(infra)*r['effect']/r['max_level'],2)

    def build_costs(self):
        # base_cost from common/buildings, plus the infrastructure speed rule from the files.
        if self.game is None:return None
        idx=self.game.index()['building'];out={}
        for k in ('industrial_complex','arms_factory','dockyard','infrastructure','supply_node','rail_way'):
            v=number(idx[k]['block'].get('base_cost')) if k in idx else None
            if v is not None:out[self.game.name(k) or k]=v
        r=self.game.infra_speed_rule();known=bool(r['effect'] and r['max_level'])
        rule=dict(formula=f"construction speed x (1 + infrastructure x {r['effect']} / {r['max_level']})",per_level_pct=round(r['effect']/r['max_level']*100,1),applies_to=[self.game.name(k) or k for k in r['affected'] if k in ('industrial_complex','arms_factory','dockyard','infrastructure','supply_node','rail_way','air_base','naval_base','synthetic_refinery','anti_air_building','bunker','radar_station','fuel_silo')]) if known else None
        if known:
            # The example follows the rule that was read, so the note cannot contradict construction_speed.
            top=r['max_level'];mid=min(3,top)
            example=', '.join(f"x{round(1+lvl*r['effect']/top,2)} at level {lvl:g}" for lvl in dict.fromkeys((mid,top)))
            speed=f'Infrastructure multiplies construction speed (construction_speed on each state row) using INFRA_MAX_CONSTRUCTION_COST_EFFECT and infrastructure state_max (e.g. {example}).'
        else:
            speed='The infrastructure speed rule (INFRA_MAX_CONSTRUCTION_COST_EFFECT and infrastructure state_max) could not be read from the game files, so construction_speed is not given.'
        return dict(base_cost=out,infrastructure_speed=rule,note=f'Base construction cost from the game files. {speed} Days = cost / (factory output x construction_speed x other bonuses).') if out else None

    def build_rule(self,owner,player):
        # Owned (core or not) = every building; held but owned by another country = only
        # `allied_build` buildings from the game files (no factories or dockyards).
        if owner==player or self.game is None:return None
        allowed=self.game.allied_buildings()
        return dict(factories_allowed=False,buildable_here=[self.game.name(k) or k for k in allowed],rule='occupied: only buildings with allied_build = yes in common/buildings (not owned by you)')

    def state_cores_map(self):
        """state_id -> sorted list of tags that hold a core on it; None when the save holds no country cores."""
        if '_state_cores_map' not in self.__dict__:
            countries=self.root.block('countries')
            if countries is None:
                self.__dict__['_state_cores_map']=None
            else:
                out={};saw_cores=False
                for ctag,cb in named_children(countries):
                    cr=cb.block('cores') if isinstance(cb,Block) else None
                    if cr is None:continue
                    saw_cores=True
                    for x in bare(cr):
                        if isinstance(x,int):out.setdefault(x,set()).add(ctag)
                self.__dict__['_state_cores_map']={k:sorted(v) for k,v in out.items()} if saw_cores else None
        return self.__dict__['_state_cores_map']

    def state_row(self,sid,player):
        row=self.state(sid);m=getattr(self,'map',None)
        row={k:row.get(k) for k in ('id','name','owner','controller','category','mil','civ','dock','infra','manpower')}
        core_map=self.state_cores_map()
        if core_map is not None:
            ctags=core_map.get(self.state_id(sid),())
            if ctags:row['cores']=[dict(tag=t,name=self.country_name(t)) for t in ctags]
        if m is None or not m.available:return self.relate(row,player)
        control=self.state_control(sid)
        if control:
            top=control.most_common()
            row['controller']=top[0][0] if len(top)==1 else None
            if len(top)>1:row['province_control']=dict(top)
        provinces=self.root.block('provinces');levels=[];hub_levels=[];hq_levels=[];vp=0
        # Ports and victory points live in the save's province records: without that block,
        # or for a state the map does not know, they are unknown rather than zero.
        read=provinces is not None and bool(m.provinces_of.get(sid))
        for p in m.provinces_of.get(sid,[]):
            b=child(provinces,str(p))
            if b is None:continue
            pb=b.block('buildings')
            level=number(value(child(pb,'naval_base'),'level'))
            if level:levels.append(level)
            hub=number(value(child(pb,'naval_supply_hub'),'level'))
            if hub:hub_levels.append(hub)
            hq=number(value(child(pb,'naval_headquarters'),'level'))
            if hq:hq_levels.append(hq)
            vp+=number(b.get('victory_points')) or 0
        coastal_read=read and bool(levels or hub_levels or hq_levels)
        row.update(
            naval_base=(max(levels) if levels else 0) if read else None,
            naval_bases=len(levels) if len(levels)>1 else None,
            naval_supply_hub=(max(hub_levels) if hub_levels else 0) if coastal_read else None,
            naval_supply_hubs=len(hub_levels) if len(hub_levels)>1 else None,
            naval_headquarters=(max(hq_levels) if hq_levels else 0) if coastal_read else None,
            naval_headquarters_count=len(hq_levels) if len(hq_levels)>1 else None,
            victory_points=vp if read else None,
            # A state the map files leave without provinces (listed again by a later state file) has no region.
            region=self.region_name((m.provinces_of.get(sid) or [None])[0]),
            impassable=True if sid in m.impassable else None,
        )
        divisions=self.divisions_by_state(player).get(sid)
        if divisions:row['player_divisions']=divisions
        holder=row.get('controller') or row.get('owner')
        if isinstance(holder,str):row['building_slots']=self.building_slots(sid,holder)
        if holder==player:
            rule=self.build_rule(row.get('owner'),player)
            if rule:row['build_rule']=rule
        speed=self.construction_speed(row.get('infra'))
        if speed is not None:row['construction_speed']=speed
        return self.relate(row,player)

    def relate(self,row,player):
        """owner_relation / controller_relation to the player (self, enemy, subject, overlord, faction_member, other),
        so "have I taken X" and "is X held by a friend" need no second tool."""
        cache=self.__dict__.setdefault('_relations_cache',{})
        rel=cache.get(player)
        if rel is None:rel=cache[player]=self.relations_of(player)
        for k in ('owner','controller'):
            if isinstance(row.get(k),str):row[k+'_relation']='self' if row[k]==player else self.relation_label(row[k],rel)
        return row

    def _state_names_cut(self,sids,cap):
        """State names in name order, at most `cap`, and the cut marker for the list: total/returned/truncated
        (the shape the server reports under data.lists_cut), or None when every name is shown."""
        sids=sorted(sids,key=lambda s:str(self.state_name(s)))
        return [self.state_name(s) for s in sids[:cap]],self._cut(len(sids),cap)

    def states(self,tag='',ids=(),controlled_by='',free_slots=False,limit=15):
        player,_=self.country(tag);out=dict(player=player)
        if free_slots:out['free_slots']=self.free_slot_states(player,limit)
        if ids:out['states']=[self.state_row(s,player) for s in ids]
        if controlled_by:
            holder,_=self.country(controlled_by);m=self.require_map();ctrl=self.province_controllers();pb=self.province_buildings()
            owners={int(k):b.get('owner') for k,b in named_children(self.root.block('states')) if str(k).isdigit()}
            held={};own_held={};split_states=[]
            for p,who in ctrl.items():
                sid=m.state_of[p]
                if who==holder:
                    if owners.get(sid)!=holder:held.setdefault(owners.get(sid),{}).setdefault(sid,0);held[owners.get(sid)][sid]+=1
                    else:own_held[sid]=own_held.get(sid,0)+1
            # `limit` lifts the name lists above their usual length (30 fully held, 8 partly held).
            full_cap=max(limit,30);part_cap=max(limit,8)
            rows=[]
            for owner,states in sorted(held.items(),key=lambda x:-len(x[1])):
                full=[s for s,n in states.items() if n==len([p for p in m.provinces_of[s] if p in ctrl])]
                partial=[s for s in states if s not in full]
                names,cut=self._state_names_cut(full,full_cap);part_names,part_cut=self._state_names_cut(partial,part_cap)
                rows.append(dict(owner=owner,owner_name=self.country_name(owner),state_count=len(states),states=names,states_cut=cut,partly_held=part_names,partly_held_cut=part_cut))
            own_full=[s for s,n in own_held.items() if n==len([p for p in m.provinces_of[s] if p in ctrl])]
            own_partial=[s for s in own_held if s not in own_full]
            all_held=sorted(set(own_held)|{s for st in held.values() for s in st},key=lambda s:str(self.state_name(s)))
            for sid in all_held:
                sc=self.state_control(sid)
                if len(sc)>1:
                    ports=[dict(province=p,level=lvl,**({'damaged_to':ok} if ok<lvl else {})) for p in m.provinces_of.get(sid,[]) if ctrl.get(p)==holder and 'naval_base' in pb.get(p,{}) for lvl,ok in (pb[p]['naval_base'],)]
                    split_states.append(dict(id=sid,state=self.state_name(sid),owner=owners.get(sid),province_control=dict(sc.most_common()),ports_held=ports or None))
            own_names,own_cut=self._state_names_cut(own_full,full_cap);own_part_names,own_part_cut=self._state_names_cut(own_partial,part_cap)
            out.update(
                controlled_by=holder,
                controlled_foreign=rows,
                controlled_foreign_state_count=sum(r['state_count'] for r in rows),
                controlled_own=own_names or None,
                controlled_own_cut=own_cut,
                controlled_own_partly_held=own_part_names or None,
                controlled_own_partly_held_cut=own_part_cut,
                controlled_own_state_count=len(own_held),
                controlled_state_count=len(all_held),
                # With saved province controllers an empty list says that no held state is split; without them it is unknown.
                controlled_split=split_states if ctrl else None,
            )
        # Each sentence explains fields of this answer: an answer without rows carries no legend.
        notes=[]
        if out.get('states'):
            notes.append('owner = who the state belongs to; controller = who holds it now (province_control lists tags by province count when a state is split); cores = countries with a core on the state.')
            if any('naval_base' in r for r in out['states']):
                notes.append('naval_base = highest port level in the state, 0 = no port.')
                if any(r.get('naval_supply_hub') is not None or r.get('naval_headquarters') is not None for r in out['states']):notes.append('naval_supply_hub and naval_headquarters are reported on coastal states with ports (0 when none built).')
                if any(r.get('naval_base') is None or r.get('victory_points') is None for r in out['states']):notes.append('naval_base and victory_points are absent when the save has no province records to read them from.')
            if any(r.get('building_slots') for r in out['states']):notes.append('building_slots: total/used/queued/free for whoever holds the state (see free_slots=true for the formula); queued is absent when the construction queue of the holder could not be read.')
        if controlled_by:notes.append('controlled_by returns both controlled_foreign (states owned by another tag where holder controls provinces) and controlled_own (holder\'s own states where holder controls provinces), plus controlled_split (contested states with province_control and ports_held); a list of names that was shortened has a *_cut entry beside it (total, returned), and a higher limit shows more names. Province-level control as saved.')
        if notes:out['note']=' '.join(notes)
        return out

    def subject_summary(self,tag):
        """Compact facts for one subject; full sections stay behind subject_tag/details."""
        c=child(self.root.block('countries'),tag)
        if c is None:return {}
        state_records=self.root.block('states')
        owned=[self.state(self.state_id(k)) for k,b in named_children(state_records) if b.get('owner')==tag]
        owned.sort(key=lambda s:-((s.get('mil') or 0)+(s.get('civ') or 0)+(s.get('dock') or 0)+(s.get('manpower') or 0)/1e6))
        factories = None
        if state_records is not None:
            factories = {k: numbers_sum(s.get(k) for s in owned) if owned else 0 for k in ('mil','civ','dock')}
        row=dict(ruling_party=self.politics(c).get('ruling_party'),fielded_divisions=self._country_war_facts(tag).get('fielded_divisions'),manpower_free=self.logistics(tag,c).get('manpower_free'),factories_in_states=factories,state_count=len(owned) if state_records is not None else None,states=[s.get('name') or s['id'] for s in owned[:5]],current_focus=self.focus(c).get('current'))
        if value(c.block('diplomacy'),'capitulated')=='yes':row['capitulated']=True
        m=getattr(self,'map',None)
        if m is not None and m.available:
            touching=sorted(self.country_name(o) or o for o in self.border_states(tag))
            row['borders']=touching[:8]
            if len(touching)>8:row['borders_count']=len(touching)
        return row

    @staticmethod
    def division_condition(members):
        # supply_pct = army_current_supply_ratio / max_supply, both saved per division.
        supply=[ratio(d.get('army_current_supply_ratio'),d.get('max_supply'),100) for d in members]
        supply=[x for x in supply if x is not None]
        org=[number(d.get('organisation')) for d in members];org=[x for x in org if x is not None]
        dig=[number(d.get('dig_in')) for d in members];dig=[x for x in dig if x is not None]
        # A count of 0 is a fact when its source was saved; the key is absent only without it.
        days=[number(d.get('out_of_supply_days')) for d in members];days=[x for x in days if x is not None]
        result=dict(avg_supply_pct=round(sum(supply)/len(supply),1) if supply else None,min_supply_pct=round(min(supply),1) if supply else None,low_supply_divisions=sum(1 for x in supply if x<75) if supply else None,out_of_supply_divisions=sum(1 for x in days if x>0) if days else None,avg_organisation_raw=round(sum(org)/len(org),1) if org else None,avg_dig_in=round(sum(dig)/len(dig),1) if dig else None)
        # Every division in a group being out of supply at once is a strong encirclement/pocket indicator;
        # supply_gain is the saved daily supply each division receives.
        oos=result.get('out_of_supply_divisions')
        if oos and members and oos==len([d for d in members if d is not None]) and len(members)>=2:result['all_out_of_supply']=True
        gain=[number(d.get('supply_gain')) for d in members];gain=[x for x in gain if x is not None]
        if gain:
            # A damaged save can hold a number beyond float range: the average is then unknown, the tool still answers.
            try:result['avg_supply_gain']=finite(round(sum(gain)/len(gain),3))
            except ArithmeticError:pass
        return {k:v for k,v in result.items() if v is not None}

    CAPITAL_POCKET_MAX=25

    def _countries_map(self):
        cmap=getattr(self,'_cmap',None)
        if cmap is None:
            cmap=self._cmap=dict(named_children(self.root.block('countries')))
        return cmap

    @staticmethod
    def _cut(total,shown):
        """Marker beside a plain list that was shortened: total/returned/truncated, the shape the server
        reports under data.lists_cut. None when nothing was left out."""
        return dict(total=total,returned=shown,truncated=True) if total>shown else None

    def _land_sides(self,tag):
        """(side, passable) for `tag`'s troops on land. side = tag, its faction, its subjects and its
        overlords: their capitals supply its troops. passable adds the countries that grant tag military
        access (the same friendly set strait_statuses uses). A country at war with tag is in neither."""
        cache=self.__dict__.setdefault('_land_sides_cache',{})
        if tag not in cache:
            side=set(self.allies_of(tag))
            # A tag without a country block (a dynamic tag seen only in a war) has just its faction.
            if self._countries_map().get(tag) is not None:
                rel=self.relations_of(tag);side|={x for x in rel['subjects']|rel['overlords'] if isinstance(x,str)}
            hostile=self.enemies_of(tag);side-=hostile
            cache[tag]=(side,(side|set(self.military_access_from(tag)))-hostile)
        return cache[tag]

    def _pocket_states(self,provinces,limit=6):
        """Names of the states under `provinces` (the id where the game files give no name), at most
        `limit`, and the cut marker for that list."""
        m=self.map
        # state_name gives text or, without a localised name, the integer id: sort them as text.
        names=sorted({self.state_name(m.state_of.get(p)) for p in provinces if m.state_of.get(p) is not None},key=str)
        return names[:limit],self._cut(len(names),limit)

    def _pocket(self,tag,start_prov,cap=4000):
        """From one land province: the friendly area it belongs to and whether hostile land closes that
        area off from its side's capital (or encircles it in a small closed capital pocket <= 25
        provinces with no neutral escape). Land that merely has no land link to the capital (an island,
        an overseas holding, an exclave beside neutral land) is not cut off. Cached per area."""
        cache=self.__dict__.setdefault('_pockets',{})
        if (tag,start_prov) in cache:return cache[(tag,start_prov)]
        m=self.map;ctrl=self.province_controllers();pb=self.province_buildings();adj=self.province_links()
        side,friends=self._land_sides(tag);hostile=self.enemies_of(tag);cmap=self._countries_map()
        cap_of={}
        for a in side:
            ac=cmap.get(a)
            if ac is not None and ac.get('capital') is not None:
                for p in m.provinces_of.get(ac.get('capital'),[]):cap_of.setdefault(p,set()).add(a)
        seen={start_prov};front=[start_prov];ring=set();neutral_ring=set();port=None;hub=None;cap_hit=set()
        large_with_cap=False
        while front and len(seen)<cap:
            for p in front:
                if p in cap_of:cap_hit|=cap_of[p]
                if port is None and ctrl.get(p) in friends and 'naval_base' in pb.get(p,{}):port=p
                if hub is None and ctrl.get(p) in friends and 'supply_node' in pb.get(p,{}):hub=p
            if cap_hit and len(seen)>self.CAPITAL_POCKET_MAX:
                large_with_cap=True;break
            nxt=[]
            for p in front:
                for q in adj.get(p,()):
                    if q in seen or q in m.sea:continue
                    h=ctrl.get(q)
                    if h in hostile:ring.add(h);continue
                    if h in friends:seen.add(q);nxt.append(q)
                    elif h:neutral_ring.add(h)
            front=nxt
        if large_with_cap or (cap_hit and (len(seen)>self.CAPITAL_POCKET_MAX or not ring or neutral_ring)):
            res=dict(cut_off=False,reaches='capital')
        elif cap_hit:
            caps=sorted(cap_hit);states,states_cut=self._pocket_states(seen)
            res=dict(cut_off=True,kind='capital_pocket',pocket_provinces=len(seen),pocket_states=states,ring_held_by=sorted(ring),capitals_in_pocket=caps)
            if states_cut:res['pocket_states_cut']=states_cut
            if hub is not None:res['hub_in_pocket']=self.state_name(m.state_of.get(hub))
            if port is not None:
                ps=self.state_name(m.state_of.get(port))
                res.update(port_in_pocket=ps,note=f'Closed pocket around friendly capital ({", ".join(caps)}) with a port ({ps}): local capital supply and sea supply may remain until taken.')
            else:
                res['note']=f'Closed landlocked pocket around friendly capital ({", ".join(caps)}): troops are encircled with no retreat, though the game still grants local capital supply while the capital holds.'
        elif len(seen)>=cap:
            res=dict(cut_off=False,reaches='a large area of its own side')
        elif ring and not neutral_ring:
            states,states_cut=self._pocket_states(seen)
            res=dict(cut_off=True,kind='pocket' if len(seen)<=60 else 'region cut off from the capital',pocket_provinces=len(seen),pocket_states=states,ring_held_by=sorted(ring))
            if states_cut:res['pocket_states_cut']=states_cut
            if hub is not None:res['hub_in_pocket']=self.state_name(m.state_of.get(hub))
            if port is not None:res.update(port_in_pocket=self.state_name(m.state_of.get(port)),note='Cut off by land, but a port with a naval base is inside: supply may still come by sea.')
        else:
            # No capital by land, yet no enemy closes the area in: an island, an overseas holding, an
            # exclave beside neutral land or troops abroad. That is not a pocket, in peace or in war.
            res=dict(cut_off=False,reaches='own land with no land link to the capital')
        # Every province of the area shares the answer. A start on land its side does not hold can
        # join two separate areas, so only that province is remembered then.
        for p in (seen if ctrl.get(start_prov) in friends else {start_prov}):cache[(tag,p)]=res
        return res

    # A pocket of enemy troops is reported up to this many provinces.
    ENEMY_POCKET_MAX=60

    def enemy_pockets(self,tag):
        """Closed pockets of enemy divisions whose ring touches `tag` (indicator from the map and province
        control), most divisions first. The caller decides how many to show."""
        m=getattr(self,'map',None)
        if m is None or not m.available:return []
        enemies=self.enemies_of(tag)
        if not enemies:return []
        ctrl=self.province_controllers();adj=self.province_links();pb=self.province_buildings();cmap=self._countries_map()
        # Land of tag's subjects, overlords and access-givers closes a pocket as its own land does.
        friends=self._land_sides(tag)[1]|{tag}
        enemy_side=set(enemies)
        for e in list(enemies):enemy_side|=self.allies_of(e)
        enemy_side-=friends
        cap_of={};divs_by_prov={}
        for et in enemy_side:
            ec=cmap.get(et)
            if ec is None:continue
            if ec.get('capital') is not None:
                for p in m.provinces_of.get(ec.get('capital'),[]):cap_of.setdefault(p,set()).add(et)
            for d in blocks(ec.block('units'),'division'):
                loc=d.get('location')
                if isinstance(loc,int) and loc not in m.sea:
                    divs_by_prov.setdefault(loc,Counter())[et]+=1
        if not divs_by_prov:return []
        seeds={p for p,h in ctrl.items() if p not in m.sea and h in enemy_side and any(nb not in m.sea and ctrl.get(nb)==tag for nb in adj.get(p,()))}
        visited=set();pockets=[]
        for sp in sorted(seeds):
            if sp in visited:continue
            comp={sp};q=[sp];ring=set();neutral_ring=set();caps=set();best_port=None;too_big=False
            while q:
                cur=q.pop(0)
                if cur in cap_of:caps|=cap_of[cur]
                if 'naval_base' in pb.get(cur,{}):
                    lvl=pb[cur]['naval_base'][0]
                    if best_port is None or lvl>best_port[0]:best_port=(lvl,self.state_name(m.state_of.get(cur)))
                for nb in adj.get(cur,()):
                    if nb in m.sea:continue
                    h=ctrl.get(nb)
                    if h in enemy_side:
                        if nb not in comp:
                            comp.add(nb)
                            if len(comp)>self.ENEMY_POCKET_MAX:too_big=True;break
                            q.append(nb)
                    elif h in friends:ring.add(h)
                    elif h:neutral_ring.add(h)
                if too_big:break
            visited|=comp
            if too_big or tag not in ring:continue
            if caps and (len(comp)>self.CAPITAL_POCKET_MAX or neutral_ring):continue
            dc=Counter()
            for p in comp:
                if p in divs_by_prov:dc+=divs_by_prov[p]
            total_divs=sum(dc.values())
            if not total_divs:continue
            states,states_cut=self._pocket_states(comp)
            row=dict(kind='capital_pocket' if caps else 'pocket',provinces=len(comp),states=states,enemy_divisions=total_divs,by_country=dict(dc.most_common(5)),ring_held_by=sorted(ring))
            if states_cut:row['states_cut']=states_cut
            if len(dc)>5:row['by_country_cut']=self._cut(len(dc),5)
            if neutral_ring:row['neutral_border']=sorted(neutral_ring)
            if caps:row['capitals_in_pocket']=sorted(caps)
            if best_port is not None:row['port_in_pocket']=f'{best_port[1]} (level {best_port[0]})'
            if caps and best_port is not None:
                row['note']=f'Capital ({", ".join(sorted(caps))}) and port ({best_port[1]}, level {best_port[0]}) inside: local capital and sea supply may remain until taken.'
            elif caps:
                row['note']=f'Capital ({", ".join(sorted(caps))}) inside: encircled with no retreat, though local capital supply remains until the capital falls.'
            elif best_port is not None:
                row['note']=f'Port inside ({best_port[1]}, level {best_port[0]}): sea supply or evacuation may remain possible until taken.'
            pockets.append(row)
        pockets.sort(key=lambda x:(-x['enemy_divisions'],x['provinces']))
        return pockets

    # Rows shown per list in hoi4_get_army_theatres; a theatre or army filter lifts the smaller ones to DETAIL_ROWS.
    ARMIES_SHOWN=22;ORDERS_SHOWN=6;FRONTS_SHOWN=10;POCKETS_SHOWN=3;ENEMY_POCKETS_SHOWN=6;DETAIL_ROWS=40

    def encirclement(self,tag,locs,shown=None):
        """Indicator per army: how many of its divisions stand on land that land an enemy holds cuts off from
        their side's capital (a pocket), and which pockets, the one with most divisions first. None
        without the map or without divisions on land."""
        m=getattr(self,'map',None)
        if m is None or not m.available:return None
        land=[p for p in locs if p not in m.sea]
        if not land:return None
        shown=self.POCKETS_SHOWN if shown is None else shown
        pockets={};cut=0
        for p in land:
            r=self._pocket(tag,p)
            if r['cut_off']:
                # One cached record per pocket: state names do not tell two pockets in one state apart.
                cut+=1;pockets.setdefault(id(r),dict(r,divisions=0))['divisions']+=1
        out=dict(cut_off_divisions=cut,divisions_on_land=len(land))
        if pockets:
            rows=sorted(pockets.values(),key=lambda x:-x['divisions'])
            out['pockets']=rows[:shown]
            if len(rows)>shown:out['pockets_cut']=self._cut(len(rows),shown)
        return out

    EXECUTION_MODES={0:'Careful',1:'Balanced',2:'Aggressive'}

    @staticmethod
    def _exec_fields(blk):
        out={}
        ex=blk.get('execution_type') if blk is not None else None
        if isinstance(ex,int) and not isinstance(ex,bool):
            if ex in Intelligence.EXECUTION_MODES:out['execution_mode']=Intelligence.EXECUTION_MODES[ex]
            else:out['execution_type_code']=ex
        if blk is not None and blk.get('training')=='yes':out['training']=True
        return out

    def army_theatres(self,tag='',limit=None,theatre='',army=''):
        """Theatres with their fronts, army groups and armies. limit = armies shown per theatre (the
        largest first; default ARMIES_SHOWN). theatre / army = only theatres / armies whose name (for an
        army also its army group's name) contains the text (several: comma-separated); a filtered answer
        shows longer order, front and pocket lists, which is how rows left out of the full answer are read."""
        tag,c=self.country(tag)
        theatres=c.block('theatres')
        limit=self.ARMIES_SHOWN if type(limit) is not int or limit<1 else limit
        want_theatre=[x.strip().lower() for x in theatre.split(',') if x.strip()] if isinstance(theatre,str) else []
        want_army=[x.strip().lower() for x in army.split(',') if x.strip()] if isinstance(army,str) else []
        detail=bool(want_theatre or want_army)
        orders_shown=self.DETAIL_ROWS if detail else self.ORDERS_SHOWN;fronts_shown=self.DETAIL_ROWS if detail else self.FRONTS_SHOWN
        ul=self.unit_leaders(tag,c)
        ul_map=ul['by_leader_key'] if ul is not None else {}
        def resolve_cmd(blk):
            lid=blk.block('leader')
            if lid is None:return None
            uid=identifier(lid);utype=lid.get('type')
            rec=ul_map.get((uid,utype)) or ul_map.get(uid)
            return self._commander_brief(rec,lid)
        m=getattr(self,'map',None);m=m if m is not None and m.available else None
        ctrl=self.province_controllers() if m is not None else {}
        enemies=self.enemies_of(tag)
        closed_by_rule={s['key']:s for s in self.strait_statuses(tag) if s['navy']=='no'} if m is not None else {}
        closed_edges={e:r for e,r in getattr(m,'strait_sea_edges',{}).items() if r in closed_by_rule} if m is not None and closed_by_rule else {}
        divisions={}
        templates=self.templates()
        for d in blocks(c.block('units'),'division'):
            ident=d.block('id')
            if ident is not None:divisions[(ident.get('id'),ident.get('type'))]=d
        def unit_key(b):return (value(b,'id'),value(b,'type'))
        combats=[]
        for lc in blocks(self.root.block('combat'),'land_combat'):
            atk={unit_key(u) for u in blocks(lc.block('attacker'),'unit')}
            dfn={unit_key(u) for u in blocks(lc.block('defender'),'unit')}
            loc=lc.get('location')
            st_name=self.state_name(m.state_of.get(loc)) if m is not None and isinstance(loc,int) and m.state_of.get(loc) is not None else None
            dur=number(lc.get('duration'))
            combats.append((atk,dfn,st_name,int(dur) if dur is not None and dur==int(dur) else dur))
        result=[];theatre_names=[]
        for t in blocks(theatres,'theatre'):
            names=[g.get('name') for g in t.blocks('theater_group')]
            t_name=names[0] if names else f'theatre {identifier(t)}'
            theatre_names.append(str(t_name))
            if want_theatre and not any(x in str(t_name).lower() for x in want_theatre):continue
            groups={identifier(g):g for g in t.blocks('orders_group')}
            fronts={identifier(f):f for f in t.blocks('front')}
            def front_enemies(fid):
                f=fronts.get(fid)
                return sorted(str(x) for x in bare(child(f,'enemies')) if str(x) in enemies) if f is not None else []
            army_groups={identifier(g):g for g in t.blocks('field_marshal_group')}
            parent={}
            for gid,g in army_groups.items():
                for ref in g.blocks('orders_group'):parent[identifier(ref)]=g.get('name')
            if want_army:
                groups={gid:g for gid,g in groups.items() if any(x in str(g.get('name') or '').lower() or x in str(parent.get(gid) or '').lower() for x in want_army)}
                if not groups:continue
            def read_orders(g):
                """(orders shown, at-war countries faced, number of orders the save holds)."""
                orders=[];seen=set();facing=set()
                for o in g.blocks('order_instance'):
                    rf=o.block('root_front')
                    if rf is not None:facing.update(front_enemies(identifier(rf)))
                    if o.get('virtual_order')=='yes' or o.get('virtual_creator') is not None:continue
                    kind=order_kind(o.get('postfix'),o.get('type'))
                    states=bare(o.block('states'))
                    path_provs=[p for p in bare(o.block('path')) if isinstance(p,int)] if not states and m is not None and o.block('path') is not None else []
                    path_sids=list(dict.fromkeys(m.state_of.get(p) for p in path_provs if m.state_of.get(p) is not None)) if path_provs else []
                    region=o.get('unique') or (self.region_name(path_provs[-1]) if m is not None and path_provs else None)
                    s_list=states if states else (path_sids if not o.get('unique') else [])
                    key=(kind,region) if o.get('unique') else (kind,region,tuple(s_list))
                    if key in seen:continue
                    seen.add(key)
                    row=dict(type=kind,target_region=region)
                    if s_list:
                        row['states']=[self.state_label(s) for s in s_list[:8]]+([f'+{len(s_list)-8} more states'] if len(s_list)>8 else [])
                    convoys=number(value(o.block('convoys'),'convoys'))
                    if convoys is not None:row['convoys']=convoys
                    start=o.get('starting_date')
                    if isinstance(start,str) and not start.startswith('1.1.1'):row['scheduled_start']=start
                    if closed_edges and (o.get('type')==3 or kind=='naval_invasion'):
                        src_prov=o.get('invasion_source')
                        inv_targets=[p for p in bare(o.block('path')) if isinstance(p,int)]
                        if isinstance(src_prov,int) and inv_targets:
                            blocked_provs,needed=self._invasion_blocked_straits(src_prov,inv_targets,closed_edges,closed_by_rule)
                            if blocked_provs and needed:
                                row['blocked_by_straits']=[dict(key=s['key'],name=s['name'],status=s['status'],navy=s['navy']) for s in needed]
                                row['blocked_target_provinces']=blocked_provs[:12]
                                row['total_target_provinces']=len(inv_targets)
                                row['strait_warning']=f"Naval route from province {src_prov} is blocked by closed strait/canal ({', '.join(s['name'] for s in needed)}): {len(blocked_provs)} of {len(inv_targets)} target provinces cannot be reached by surface ships."
                    orders.append(row)
                return orders[:orders_shown],facing,len(orders)
            # A field marshal's army group can hold the battleplan order itself while its child armies
            # contain only members; those child armies inherit the group's order.
            group_orders={gid:read_orders(g) for gid,g in army_groups.items()}
            group_of={}
            for gid,g in army_groups.items():
                for ref in g.blocks('orders_group'):group_of[identifier(ref)]=gid
            armies=[]
            for gid,g in groups.items():
                members=[divisions.get(unit_key(m.block('unit'))) for m in g.blocks('member')]
                comp=Counter(templates.get(identifier(d.block('division_template_id')),{}).get('name') or 'unknown template' for d in members if d is not None)
                orders,facing,orders_total=read_orders(g)
                inherited=None
                if not orders and gid in group_of and group_orders[group_of[gid]][0]:
                    inherited,group_facing,inherited_total=group_orders[group_of[gid]];facing=facing|group_facing
                located=None
                if m is not None:
                    # Where the divisions stand now, as opposed to what the order targets.
                    spots=Counter();holders={}
                    for d in members:
                        if d is None:continue
                        loc=d.get('location');sid=m.state_of.get(loc)
                        key=self.state_name(sid) if sid is not None else ('at sea' if loc in m.sea else 'unknown')
                        spots[key]+=1
                        if sid is not None and ctrl.get(loc) not in (None,tag):holders.setdefault(key,set()).add(ctrl[loc])
                    located=[dict(state=k,divisions=v,**({'controlled_by':sorted(holders[k])} if k in holders else {})) for k,v in spots.most_common(4)]
                    if len(spots)>4:located.append(dict(state=f'+{len(spots)-4} more states',divisions=sum(spots.values())-sum(v for _,v in spots.most_common(4))))
                our,enemy=number(g.get('our_power')),number(g.get('enemy_power'))
                pocket=self.encirclement(tag,[d.get('location') for d in members if d is not None and isinstance(d.get('location'),int)],self.DETAIL_ROWS if detail else None) if m is not None and members else None
                cmd=resolve_cmd(g)
                m_keys={unit_key(mb.block('unit')) for mb in g.blocks('member')}-{(None,None)}
                combat_info=None
                if combats and m_keys:
                    c_atk=c_def=c_battles=0;c_states=[];c_dur=[]
                    for atk,dfn,st_name,dur in combats:
                        na=len(m_keys & atk);nd=len(m_keys & dfn)
                        if na or nd:
                            c_battles+=1;c_atk+=na;c_def+=nd
                            if st_name and st_name not in c_states:c_states.append(st_name)
                            if dur is not None:c_dur.append(dur)
                    if c_battles:
                        combat_info=dict(battles=c_battles,divisions_attacking=c_atk,divisions_defending=c_def)
                        if c_states:combat_info['states']=c_states[:6]
                        if len(c_states)>6:combat_info['states_cut']=self._cut(len(c_states),6)
                        if c_dur:combat_info['max_duration_hours']=max(c_dur)
                row=dict(name=g.get('name'),**({'commander':cmd} if cmd else {}),army_group=parent.get(gid),divisions_count=len(members),located_in=located,**({'encirclement':pocket} if pocket else {}),composition=dict(comp),**self._exec_fields(g),orders=orders)
                if orders_total>len(orders):row['orders_cut']=self._cut(orders_total,len(orders))
                if inherited:
                    row['orders_from_army_group']=inherited
                    if inherited_total>len(inherited):row['orders_from_army_group_cut']=self._cut(inherited_total,len(inherited))
                row.update(**({'combat':combat_info} if combat_info else {}),facing=sorted(facing),our_power=round(our,1) if our is not None else None,enemy_power=round(enemy,1) if enemy is not None else None,power_ratio=ratio(our,enemy) if enemy else None,condition=self.division_condition([d for d in members if d is not None]))
                armies.append(row)
            armies.sort(key=lambda a:-a['divisions_count'])
            armies_total=len(armies);armies=armies[:limit]
            assigned={unit_key(m.block('unit')) for g in t.blocks('orders_group') for m in g.blocks('member')}
            unassigned=sum(1 for u in t.blocks('unit') if unit_key(u) not in assigned)
            hostile=Counter();front_provs={}
            for fid,f in fronts.items():
                foes=front_enemies(fid)
                if foes:
                    key=', '.join(foes);provs=[p for p in bare(child(f,'provinces')) if isinstance(p,int)]
                    hostile[key]+=len(provs)
                    front_provs.setdefault(key,[]).extend(provs)
            enemy_fronts=[]
            for k,v in hostile.most_common(fronts_shown):
                row=dict(enemies=k,front_provinces=v)
                if m is not None and front_provs.get(k):
                    fprovs=front_provs[k];foe_set=set(k.split(', '))
                    adj=self.province_links();pb=self.province_buildings()
                    f_sids=list(dict.fromkeys(m.state_of.get(p) for p in fprovs if m.state_of.get(p) is not None))
                    holders=sorted({ctrl.get(p) for p in fprovs if ctrl.get(p) and ctrl.get(p)!=tag})
                    if f_sids:row['states']=[self.state_name(s) for s in f_sids[:8]]
                    if len(f_sids)>8:row['states_cut']=self._cut(len(f_sids),8)
                    if holders:row['held_by']=holders
                    # Enemy land behind the front, breadth-first, so the states and ports listed are the
                    # nearest ones (steps = provinces from the front), not an arbitrary pick.
                    steps={}
                    for q in sorted({q for p in fprovs for q in adj.get(p,()) if q not in m.sea and ctrl.get(q) in foe_set}|{q for s in f_sids for q in m.provinces_of.get(s,[]) if ctrl.get(q) in foe_set}):steps[q]=1
                    queue=list(steps);at=0
                    while at<len(queue) and len(steps)<self.FRONT_DEPTH_PROVINCES:
                        cur=queue[at];at+=1
                        for q in sorted(adj.get(cur,())):
                            if q not in steps and q not in m.sea and ctrl.get(q) in foe_set:
                                steps[q]=steps[cur]+1;queue.append(q)
                                if len(steps)>=self.FRONT_DEPTH_PROVINCES:break
                    e_sids=list(dict.fromkeys(m.state_of.get(p) for p in queue if m.state_of.get(p) is not None))
                    if e_sids:row['enemy_states']=[self.state_name(s) for s in e_sids[:8]]
                    if len(e_sids)>8:row['enemy_states_cut']=self._cut(len(e_sids),8)
                    ports=[dict(state=self.state_name(m.state_of.get(p)),province=p,holder=ctrl.get(p),level=lvl,**({'damaged_to':ok} if ok<lvl else {})) for p in sorted((p for p in queue if 'naval_base' in pb.get(p,{})),key=lambda p:(steps[p],-pb[p]['naval_base'][0],p)) for lvl,ok in (pb[p]['naval_base'],)]
                    if ports:row['enemy_ports']=ports[:6]
                    if len(ports)>6:row['enemy_ports_cut']=self._cut(len(ports),6)
                enemy_fronts.append(row)
            t_row=dict(name=t_name,enemy_fronts=enemy_fronts,army_groups=[dict(name=g.get('name'),**({'commander':resolve_cmd(g)} if resolve_cmd(g) else {}),**self._group_extra(g,group_orders.get(identifier(g))),armies=[parent_name for parent_name in [groups[identifier(r)].get('name') for r in g.blocks('orders_group') if identifier(r) in groups]]) for g in army_groups.values()],armies=armies,unassigned_divisions=unassigned)
            if len(hostile)>len(enemy_fronts):t_row['enemy_fronts_cut']=self._cut(len(hostile),len(enemy_fronts))
            # armies_total / armies_shown are the older keys; armies_cut is the shape data.lists_cut reports.
            if len(armies)<armies_total:t_row.update(armies_total=armies_total,armies_shown=len(armies),armies_cut=self._cut(armies_total,len(armies)))
            result.append(t_row)
        ep=self.enemy_pockets(tag) if m is not None and enemies else []
        # An empty list says the save shows no theatre: not sent when the block is missing or a filter matched nothing.
        out=dict(tag=tag,layout_present=theatres is not None,theatres=result if result or (theatres is not None and not detail) else None)
        if detail:
            if want_theatre:out['theatre_filter']=', '.join(want_theatre)
            if want_army:out['army_filter']=', '.join(want_army)
            # theatres_truncated=False: fewer theatres than theatres_total is the caller's filter, not a cut.
            out.update(theatres_total=len(theatre_names),theatres_shown=len(result),theatres_truncated=False)
            if not result:out['match']='no theatre'+(' or army' if want_army else '')+' name contains the filter text; omit the filter for all of them'+(f'. Theatres: {", ".join(theatre_names[:30])}' if theatre_names else '')
        out['evidence']=self._theatre_evidence(result,ep,theatres is not None)
        if ep:
            shown=self.DETAIL_ROWS if detail else self.ENEMY_POCKETS_SHOWN
            out['enemy_pockets']=ep[:shown]
            if len(ep)>shown:out['enemy_pockets_cut']=self._cut(len(ep),shown)
        return out

    # How many enemy provinces behind a front are searched for enemy_states and enemy_ports.
    FRONT_DEPTH_PROVINCES=120

    @staticmethod
    def _theatre_evidence(theatres,enemy_pockets,layout_present):
        """The legend of hoi4_get_army_theatres: only the sentences whose fields are in this answer, so an
        answer without theatres is not mostly explanation."""
        if not theatres:
            return 'country/theatres: '+('no theatre to list (none is saved, or none matches the filter).' if layout_present else 'the save holds no theatres block for this country, so no fronts or armies can be listed.')
        armies=[a for t in theatres for a in t['armies']];groups=[g for t in theatres for g in t['army_groups']]
        def has(key,rows=None):return any(r.get(key) not in (None,[],{}) for r in (armies if rows is None else rows))
        cut=any(k.endswith('_cut') for t in theatres for r in [t]+t['armies']+t['enemy_fronts'] for k in r) or any('pockets_cut' in (a.get('encirclement') or {}) for a in armies)
        parts=['country/theatres orders_group, order_instance and front, plus root combat/land_combat.']
        if has('commander') or has('commander',groups):parts.append('commander = assigned general or field marshal from character_manager (name, role, skill, top traits; full roster in hoi4_get_country_details(fields=["army"])); omitted when none is assigned.')
        if any(has(k) or has(k,groups) for k in ('execution_mode','execution_type_code','training')):parts.append('execution_mode = battleplan stance (Careful/Balanced/Aggressive; execution_type_code for any other saved integer); training = true while the army runs Exercise.')
        if has('combat'):parts.append('combat = ongoing land battles of the army\'s divisions (they may not yet show in war_relation casualties).')
        if has('located_in'):parts.append('located_in = where the army\'s divisions stand now (controlled_by when the province is not the player\'s).')
        if has('encirclement'):parts.append('encirclement (indicator from province control and the map): cut_off_divisions = divisions on land that enemy-held land closes off from their side\'s capital, or in a small closed capital pocket (<=25 provinces). Land with a neutral neighbour or with no enemy beside it (an island, an overseas holding) is not counted; land of subjects, overlords, faction members and countries granting military access is friendly. A new pocket may still show high saved supply_pct, which lags.')
        if enemy_pockets:parts.append('enemy_pockets (top level) = closed pockets of enemy divisions touching your fronts.')
        if has('orders') or has('orders_from_army_group') or has('orders',groups):parts.append('orders[].target_region is the saved name of what the order aims at, NOT where the army is; for an order with only a province path, states and target_region are derived from the map.')
        if has('our_power') or has('enemy_power') or has('our_power',groups):parts.append('our_power/enemy_power/power_ratio are the save\'s planning estimates, not observed combat.')
        if has('facing') or has('facing',groups):parts.append('facing = at-war countries on the army order front.')
        if any(t['enemy_fronts'] for t in theatres):parts.append('enemy_fronts = theatre front segments bordering at-war countries (with the map: enemy_states and enemy_ports behind the front, nearest first).')
        if has('condition'):parts.append('condition: supply_pct = saved army_current_supply_ratio/max_supply (low below 75; low_supply_divisions and out_of_supply_divisions are 0 when saved and none qualifies, absent when not saved); organisation is the raw saved value, not a share of the template maximum.')
        if cut:parts.append('A list that was shortened has a *_cut entry beside it (total, returned); armies keeps the largest armies of each theatre.')
        parts.append('Raw data: hoi4_inspect_country_section(section="theatres").')
        return ' '.join(parts)

    @staticmethod
    def _group_extra(g,orders):
        """Order, stance and planning power of an army group; orders = read_orders() of the group or None."""
        out=Intelligence._exec_fields(g)
        if orders and orders[0]:
            out['orders']=orders[0]
            if orders[2]>len(orders[0]):out['orders_cut']=Intelligence._cut(orders[2],len(orders[0]))
        if orders and orders[1]:out['facing']=sorted(orders[1])
        our,enemy=number(g.get('our_power')),number(g.get('enemy_power'))
        if our is not None:out['our_power']=round(our,1)
        if enemy is not None:out['enemy_power']=round(enemy,1)
        if our is not None and enemy:out['power_ratio']=round(our/enemy,3)
        return out

    def world(self,limit=100):
        factions=[];wars=[]
        for b in self.root.blocks('faction')+blocks(self.root.block('factions'),'faction'):
            # Same label as hoi4_get_wars when the save keeps only a faction template.
            factions.append(dict(name=b.get('name') or faction_label(b),ideology=b.get('ideology'),members=bare(b.block('members'))))
        wt=self.world_tension()
        player_wars=None
        try:
            # Each pair is saved once, in the block of `first`: read every country's relations.
            tag,_=self.country();player_wars=[keyed('opponent',b if a==tag else a,w) for (a,b,_start),w in self._war_relation_records().items() if tag in (a,b)]
        except CopilotError:pass
        membership = {}
        for faction in factions:
            for tag in faction['members']:
                membership.setdefault(str(tag), faction['name'])
        wars = [roster for roster, *_ in self._war_rosters(self.root.get('player'), membership)]
        for war in self._active_wars():
            if not self._has_war_sides(war):
                wars.append(dict(war, roles_known=False))
        # A save holds a block for every releasable tag; only a tag that owns a state is a country
        # on the map (the test hoi4_list_countries reports as exists). Player first, then save order.
        player=self.root.get('player');states=self.root.block('states')
        tags=[k for k,_ in named_children(self.root.block('countries'))]
        owners={st.get('owner') for _,st in named_children(states)} if states is not None else None
        present=sorted((k for k in tags if owners is None or k in owners or k==player),key=lambda k:k!=player)
        return dict(player=player,date=self.root.get('date'),game_version=self.root.get('version'),world_tension_raw=wt.get('saved') if wt else None,world_tension_pct=wt.get('pct') if wt else None,world_tension=wt,factions=bounded(factions,limit),active_wars=bounded(wars,limit) if wars else None,player_war_relations=player_wars,country_tags=bounded(present,limit),country_tags_without_states=len(tags)-len(present) if owners is not None else None,enabled_mods=bare(self.root.block('mods')) if self.root.block('mods') is not None else None,enabled_dlcs=bare(self.root.block('dlcs')) if self.root.block('dlcs') is not None else None,coverage='Grouped wars come from active_war blocks or, when absent, are derived from bilateral war_relations (see hoi4_get_wars; roles_known false = the save does not decide who attacked, attackers/defenders are then only the two sides). player_war_relations lists every bilateral war of the saved player, also those stored in the block of the opponent. country_tags = tags that own at least one state, the player first; country_tags_without_states counts the other tags in the save (releasable or landless; hoi4_list_countries lists them). world_tension_raw = the value as saved, not capped at 100. Missing mod/DLC metadata is not proof they are disabled.')

    # Scalar numbers of the production factory summary that belong to a country's key numbers.
    METRIC_FACTORY_KEYS=('active_military','requested_military','active_dockyards','requested_dockyards','active_civs_on_construction','coal_energy_used','coal_energy_missing')

    def metrics(self,tag='',sections=None):
        """Key numbers of one country, as numbers only: one row per country or per save stays small. The
        explanations and per-state lists of the factory summary (how_the_game_counts, consumer_goods,
        construction_panel) stay in the production section. sections = details() sections already built
        for this country (politics, logistics, army, production): they are reused, not built again."""
        tag,c=self.country(tag);have=sections or {}
        p=have.get('politics') or self.politics(c);l=have.get('logistics') or self.logistics(tag,c)
        army=have.get('army') or self.army(c,1);prod=have.get('production') or self.production(tag,c,1)
        xp=c.block('experience_status')
        exp={k+'_experience':round(number(value(xp,k+'_experience')),1) if number(value(xp,k+'_experience')) is not None else None for k in ('army','navy','air')}
        factory=prod['factory_summary'];owned=factory.get('factories_owned')
        out=dict(tag=tag,political_power=p['political_power'],base_stability_pct=p['base_stability_pct'],base_war_support_pct=p['base_war_support_pct'],manpower_free=l['manpower_free'],fuel=l['fuel'],fuel_capacity_pct=l['fuel_capacity_pct'],convoys=l['convoys'],fielded_divisions=army['total_fielded_divisions'],**exp)
        out.update((k,factory.get(k)) for k in self.METRIC_FACTORY_KEYS)
        # No deficit is a fact only when the production block was read.
        out['resource_deficits']=factory.get('resource_deficits') if prod['layout_present'] else None
        # Factory buildings in owned states; what the game panel counts is in the production section.
        if owned:out['factories_owned']={k:owned.get(k) for k in ('civilian','military','dockyards')}
        out.update((k,v) for k,v in factory.items() if k.endswith(self.METRIC_BOOKKEEPING))
        return out

    # Counters about the records behind a total: kept in a metrics row, not compared between saves.
    METRIC_BOOKKEEPING=('_active_observed_sum','_active_missing_records')

    REQUEST_GAP_MIN=15;REQUEST_GAP_SHARE=0.5
    # What the briefing alerts are derived from; `not_checked` names those the save does not hold.
    ALERT_CHECKS=('fuel','stability','political_power','focus','production','air')

    def briefing(self,tag='',limit=20):
        tag,c=self.country(tag);d=self.details(tag,['politics','logistics','focus','army','production','research'],limit)
        s=d['sections'];alerts=[];not_checked=[]
        # The wings are read once, all of them: the alert looks at every wing, the section shows `limit`.
        air=self.air(c,10**6);wings=air['wings']['items']
        s['air']=dict(air,wings=bounded(wings,limit));d['coverage']['requested_groups'].append('air')
        def alert(priority,code,title,evidence,action):alerts.append(dict(priority=priority,code=code,title=title,evidence=evidence,suggested_action=action))
        fuel=s['logistics']['fuel_capacity_pct']
        if fuel is None:not_checked.append('fuel')
        elif fuel<20:alert('high','FUEL_LOW','Fuel reserve below 20% capacity',{'fuel_capacity_pct':fuel},'Inspect current fuel balance and fleet/air missions in-game before expanding operations.')
        stability=s['politics']['base_stability_pct']
        if stability is None:not_checked.append('stability')
        elif stability<40:alert('medium','BASE_STABILITY_LOW','Saved base stability is below 40%',{'base_stability_pct':stability},'Check the modified stability total and available decisions in-game; base stability alone is not the final modifier.')
        pp=number(s['politics']['political_power'])
        if pp is None:not_checked.append('political_power')
        elif pp>=150:alert('opportunity','POLITICAL_POWER_AVAILABLE','Political Power available for a policy review',{'political_power':pp},'Review advisors and laws against the campaign objective; 150 is a review threshold, not proof a specific change is legal.')
        f=s['focus']
        if not f['present']:not_checked.append('focus')
        elif no_focus(f['current']):
            # Every spelling of "no focus" banks the same saved progress; the focus section works
            # it out for an absent `current` only, so it is read from the saved progress here.
            game=getattr(self,'game',None)
            cap=f.get('saved_progress_max_days')
            if cap is None:cap=game.define_number('NFocus.MAX_SAVED_FOCUS_PROGRESS',10) if game is not None else 10
            saved=f.get('saved_progress_days')
            if saved is None:
                done=number(f.get('progress_days'));saved=min(done,cap) if done is not None else None
            # Without a saved progress value nobody can tell whether days are being lost: worth a look, not an "info".
            now=f' ({saved:g} now)' if saved is not None else ' (how many are saved now is not in the save)'
            alert('medium' if saved is None or saved>=cap else 'info','FOCUS_SLOT_CHECK','No focus selected',{'focus_current':f['current'],'focus_layout_present':True,'saved_progress_days':saved,'saved_progress_max_days':cap,'completed_count':f['completed_count']},
                  f'Choose the next focus. Up to {cap:g} days are saved while none is selected{now}, so time is lost only once {cap:g} are saved.')
        factory=s['production']['factory_summary']
        if not s['production']['layout_present']:not_checked.append('production')
        deficits=factory['resource_deficits']
        if deficits:alert('high','RESOURCE_DEFICIT','Production records unmet resources',deficits,'Review trade, production priorities, and occupation/resource access before adding factories.')
        # Requesting more factories than exist is a normal way to auto-assign new ones, so a
        # gap is not a problem. Only an extreme gap is mentioned, as neutral information.
        for active,requested,label,kind in [('active_military','requested_military','military factories','military_lines'),('active_dockyards','requested_dockyards','dockyards','naval_lines')]:
            a,r=number(factory[active]),number(factory[requested])
            if a is None or r is None:
                # A line without either count hides that total; the complete lines still show a gap.
                lines=[(number(b.get('active_factories')),number(b.get('requested_factories'))) for b in blocks(c.block('production'),kind)]
                lines=[x for x in lines if None not in x]
                if lines:a=sum(x[0] for x in lines);r=sum(x[1] for x in lines)
            if a is not None and r is not None and r-a>=self.REQUEST_GAP_MIN and a<r*self.REQUEST_GAP_SHARE:alert('info','FACTORY_REQUEST_FAR_ABOVE_ACTIVE',f'Requested {label} are far above those working',{'working':a,'requested':r},'Information only: requesting more than exist is a common, deliberate way to auto-assign new factories. No action implied.')
        if not air['layout_present']:not_checked.append('air')
        low=sorted((x for x in wings if x.get('mission',{}).get('active')=='yes' and number(x.get('effectiveness_pct')) is not None and x['effectiveness_pct']<50),key=lambda x:x['effectiveness_pct'])
        if low:
            # The worst wings, at most `limit`; low_wings is how many there are.
            evidence={'low_wings':len(low),'wings':[dict(name=x.get('name'),aircraft=x.get('count'),saved_effectiveness_pct=x.get('effectiveness_pct'),strategic_region=x.get('mission',{}).get('strategic_region')) for x in low[:limit]]}
            if len(low)>limit:evidence['wings_cut']=self._cut(len(low),limit)
            alert('medium','AIR_MISSION_EFFECTIVENESS_LOW','Active wings have saved mission effectiveness below 50%',evidence,'Check range coverage, airbase and mission conditions in-game. The saved value alone does not identify the cause.')
        alerts.sort(key=lambda x:{'high':0,'medium':1,'opportunity':2,'info':3}.get(x['priority'],4))
        # "No alerts" must stay visible: an empty collection is dropped by the compact serializer,
        # and a missing key would read as "unknown". It is only said when at least one check had
        # data; the checks without data are named, so "none" never covers a check that did not run.
        alert_rows=bounded(alerts,limit)
        if not alerts and len(not_checked)<len(self.ALERT_CHECKS):alert_rows['none']=True
        if not_checked:alert_rows['not_checked']=not_checked
        return dict(tag=tag,name=self.country_name(tag),faction=self.faction_of(tag),in_faction=self.faction_of(tag) is not None,alerts=alert_rows,metrics=self.metrics(tag,s),focus=s['focus'],sections=d['sections'],next_checks=['Confirm date and save age before acting.','Match priorities to the player’s objective, opponent, and in-game supply/air picture.','Check the in-game map for live frontlines; a save is a point-in-time snapshot, not a live map.'],thresholds='Fuel 20%, base stability 40%, PP 150 and active-wing saved effectiveness 50% are advice conventions in code, not engine legality rules. Requested factories above working ones are reported only as info, and only when fewer than half of at least 15 extra requested are working. alerts.none = no check that had data raised an alert; alerts.not_checked names the checks whose values the save does not hold for this country.',coverage=d['coverage'])


def compare_snapshots(before: Snapshot, after: Snapshot,tag='',debug=False):
    """What changed for `tag` between two saves of one campaign. debug=True returns the full provenance
    record of both saves; otherwise before/after name the file, date, player and age."""
    a=Intelligence(before);b=Intelligence(after)
    tag=tag or after.root.get('player') or ''
    same_campaign='Compare two saves of the same campaign: hoi4_list_saves lists the available saves with their dates; pass the earlier one as before_save (previous_save in the briefing).'
    if before.path==after.path and before.fingerprint==after.fingerprint:
        raise CopilotError('SAME_SNAPSHOT','Select two different saves to measure campaign change.','Pass an earlier save of the same campaign as before_save (previous_save in the briefing); hoi4_list_saves lists the available saves.')
    # Identity first: a country missing from one save is usually a symptom of comparing two
    # campaigns, and that is the answer the caller needs.
    if before.root.get('player')!=after.root.get('player'):
        raise CopilotError('CAMPAIGN_MISMATCH','Saves have different player tags; select matching campaign saves.',same_campaign)
    if game_release(before.root.get('version'))!=game_release(after.root.get('version')):
        raise CopilotError('VERSION_MISMATCH','Saves have different game versions; numerical comparison is disabled.','Compare two saves written by the same game version; hoi4_list_saves lists the available saves.')
    before_id,after_id=before.root.get('game_unique_id'),after.root.get('game_unique_id')
    if before_id is not None and after_id is not None and before_id!=after_id:
        raise CopilotError('CAMPAIGN_MISMATCH','Saves have different game_unique_id values.',same_campaign)
    same_id=before_id is not None and after_id is not None
    warnings=[]
    if not same_id:warnings.append('At least one save has no game_unique_id: player and game version match, but that both saves belong to one campaign could not be confirmed.')
    # With a common campaign id a changed mod or DLC list is a change inside the campaign (a mod
    # or a music pack switched on), and the same list in another order is no change at all.
    # Without the id the lists are the only other sign of identity, so a difference is refused.
    for key,label in (('mods','Mods'),('dlcs','DLCs')):
        was=[str(x) for x in bare(before.root.block(key))];now=[str(x) for x in bare(after.root.block(key))]
        added=[x for x in now if x not in was];removed=[x for x in was if x not in now]
        if not (added or removed):continue
        if not same_id:raise CopilotError('CAMPAIGN_MISMATCH',f'Saved {key} lists differ and the saves share no game_unique_id.',same_campaign)
        change='; '.join(f'{word} {", ".join(names[:5])}'+(f' and {len(names)-5} more' if len(names)>5 else '') for word,names in (('added',added),('removed',removed)) if names)
        warnings.append(f'{label} changed between the saves ({change}): a difference in the numbers can come from that.')
    def metrics_of(intel,snapshot,role):
        # Name the save that lacks the country: "the selected save" is ambiguous with two saves.
        try:return intel.metrics(tag)
        except CopilotError as ex:
            if ex.code!='COUNTRY_NOT_FOUND':raise
            raise CopilotError('COUNTRY_NOT_FOUND',f'{str(tag).upper().strip()} is absent from the {role} save ({snapshot.path.name}).','Pass a tag that exists in both saves (hoi4_list_countries shows the tags of a save), or choose two saves of the same campaign.') from ex
    am,bm=metrics_of(a,before,'before'),metrics_of(b,after,'after')
    if before.metadata['mtime_epoch']>after.metadata['mtime_epoch']:
        warnings.append('before was modified later than after; modification time is not game chronology')
    if not before.root.get('date') or not after.root.get('date'):
        warnings.append('One snapshot has no parsed game date; chronology cannot be established.')
    def date_key(raw):
        match=re.fullmatch(r'(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?',str(raw or ''))
        return tuple(int(x or 0) for x in match.groups()) if match else None
    a_date,b_date=date_key(before.root.get('date')),date_key(after.root.get('date'))
    if a_date and b_date and a_date>b_date:
        warnings.append('before has a later in-game date than after; deltas still mean after minus before, not chronological progress.')
    def numbers_of(m):
        """A metrics() result as one flat name -> value map: a nested block of numbers (factories_owned,
        resource_deficits) becomes dotted names, so its numbers are compared too."""
        out={}
        for k,v in m.items():
            if k=='tag' or k.endswith(Intelligence.METRIC_BOOKKEEPING):continue
            if isinstance(v,dict):out.update((f'{k}.{kk}',vv) for kk,vv in v.items() if not isinstance(vv,(dict,list)))
            else:out[k]=v
        return out
    an,bn=numbers_of(am),numbers_of(bm)
    # A resource with a deficit in one save only: the other save has none (0) when its production
    # block was read, and stays unknown when it was not.
    for mine,other,m in ((an,bn,am),(bn,an,bm)):
        if isinstance(m.get('resource_deficits'),dict):
            for k in [k for k in other if k.startswith('resource_deficits.')]:mine.setdefault(k,0)
    rows=[]
    for k in list(bn)+[k for k in an if k not in bn]:
        x,y=an.get(k),bn.get(k)
        # Unknown in both saves: a row that holds only a name tells nothing.
        if x is None and y is None:continue
        rows.append(dict(metric=k,before=x,after=y,delta=round(number(y)-number(x),3) if number(x) is not None and number(y) is not None else None))
    def save_of(snapshot):
        full=snapshot.provenance()
        return full if debug else {k:full.get(k) for k in ('save_id','filename','date','player','age_seconds')}
    af=a.focus(a.country(tag)[1]);bf=b.focus(b.country(tag)[1])
    return dict(tag=tag,before=save_of(before),after=save_of(after),metrics=rows,new_completed_focuses=[x for x in bf['completed'] if x not in af['completed']],warnings=warnings,comparison_scope='Same player and game version, and the same game_unique_id when both saves carry one (a changed mod or DLC list is then a warning; without a common id it is refused). metrics lists every key number known in at least one of the saves: factories_owned.* are factory buildings in owned states, resource_deficits.* unmet resource needs. No per-day rates are inferred.')
