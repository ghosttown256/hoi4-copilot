# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
import os
import platform
from pathlib import Path
import re
import stat
import sys
import threading
import time

from . import SCHEMA_VERSION, __version__
from .cancellation import check as check_cancelled
from .clausewitz import Block
from .errors import CopilotError
from .intelligence import Intelligence, bare, bounded, compare_snapshots, game_release, named_children
from .saves import Config, SaveRepository, human_age
from .serialize import compact
from .settings import binary_setting_span
from . import actions
from difflib import SequenceMatcher


MAX_STATE_TERMS=12
PARTIAL_STATE_MATCHES=4
STATE_QUERY_CHARS=1000

_WORD=re.compile(r'[^\W_]+')
# Words that turn a name into a different place: "Southern Ireland" is never a typo for "Northern Ireland".
_OPPOSITES=[({'north','northern'},{'south','southern'}),({'east','eastern'},{'west','western'}),({'upper'},{'lower'}),({'inner'},{'outer'}),({'new'},{'old'}),({'greater'},{'lesser'})]


def match_score(query,name):
    """How well `query` names `name`, from 0 to 1, for accepting a typo.

    Every word of the query must be found in the name, so the worst word decides: a shared
    adjective ("Nationalist China" against "Nationalist Spain") is not a match. A name with
    more words than the query loses 0.1 a word, and opposite direction words score 0."""
    q=_WORD.findall(query.lower());n=_WORD.findall(name.lower())
    if not q or not n:return 0.0
    qs,ns=set(q),set(n)
    for a,b in _OPPOSITES:
        if (qs&a and ns&b and not ns&a) or (qs&b and ns&a and not ns&b):return 0.0
    score=min(max(SequenceMatcher(None,w,x).ratio() for x in n) for w in q)-0.1*max(0,len(n)-len(q))
    if len(q)!=len(n):
        # "Czecho Slovakia" for "Czechoslovakia": the same letters split differently.
        joined=SequenceMatcher(None,''.join(q),''.join(n)).ratio()
        if joined>=0.9:score=max(score,joined)
    return max(score,0.0)


def state_matches(intel,term,known=None):
    """One state term to (ids, how, all_partial): how is 'id', 'exact', 'partial', 'fuzzy' or None."""
    if known is None:known={int(k) for k,_ in named_children(intel.root.block('states')) if re.fullmatch('[0-9]+',str(k))}
    # ASCII digits only: str.isdigit() also accepts "²" and other digits int() refuses or misreads.
    if re.fullmatch('[0-9]+',term):
        return ([int(term)] if int(term) in known else []),'id',[]
    low=term.lower();named=[(sid,n) for sid,n in intel.names.items() if sid in known and isinstance(n,str)]
    exact=[sid for sid,n in named if n.lower()==low]
    if exact:return exact,'exact',[]
    partial=[sid for sid,n in named if low in n.lower()]
    if partial:return partial[:PARTIAL_STATE_MATCHES],'partial',partial
    scored=sorted(((match_score(term,n),sid) for sid,n in named),key=lambda x:(-x[0],x[1]))
    # A guess is taken only when it is clearly the best one; two equally close names stay unanswered.
    if scored and scored[0][0]>=0.75 and (len(scored)==1 or scored[0][0]-scored[1][0]>=0.05):return [scored[0][1]],'fuzzy',[]
    return [],None,[]


def resolve_states(intel,terms,notes=None,max_terms=MAX_STATE_TERMS):
    """State names (exact, partial, then a clear best typo match) or IDs → ids, the terms not found, and what was left out.

    Only the first `max_terms` terms are looked at and a partial name keeps its first 4 matches;
    both cuts are returned so the caller can say so instead of looking complete. A typo match is
    announced in `notes` and in left['guessed'], never passed off as the state that was asked for."""
    known={int(k) for k,_ in named_children(intel.root.block('states')) if re.fullmatch('[0-9]+',str(k))}
    ids=[];missing=[];extra=[];guessed=[]
    for term in terms[:max_terms]:
        hits,how,partial=state_matches(intel,term,known)
        if not hits:missing.append(term)
        if how=='fuzzy':
            label=f'"{term}" was read as state {intel.names.get(hits[0])} ({hits[0]})'
            guessed.append(dict(asked=term,state=intel.names.get(hits[0]),id=hits[0]))
            if notes is not None:notes.append(label)
        ids.extend(h for h in hits if h not in ids)
        extra.extend(h for h in partial if h not in extra)
    left_ids=[h for h in extra if h not in ids]   # each state left out once, however many terms matched it
    left=dict(not_processed=terms[max_terms:],more_matches=len(left_ids),left_ids=left_ids)
    if guessed:left['guessed']=guessed
    return ids,missing,left


def left_out(data,left,omitted=(),intel=None,state_cap=None):
    """Additive markers for a state query that was cut: how many states, which ones, and why."""
    rest=list(left.get('left_ids') or [])
    for sid in omitted:
        if sid not in rest:rest.append(sid)
    if left['not_processed']:data['not_processed']=left['not_processed']
    if rest:
        data['more_matches']=len(rest)
        label=(lambda sid:f'{intel.names.get(sid)} ({sid})' if intel is not None and intel.names.get(sid) else sid)
        data['more_matches_states']=[label(sid) for sid in rest[:20]]
    if left.get('guessed'):data['read_as']=left['guessed']
    why=[]
    if left['not_processed']:why.append(f'only the first {MAX_STATE_TERMS} terms are looked at')
    if left.get('left_ids'):why.append(f'a partial name keeps its first {PARTIAL_STATE_MATCHES} matches')
    if omitted and state_cap:why.append(f'at most {state_cap} states are answered per call')
    if why:data['query_note']=(', and '.join(why)).capitalize()+'; ask again for the rest by full name or ID'+(' (more_matches_states names them).' if rest else '.')


def show_path(path):
    """A path for an answer: the part under the home folder is written as ~/..., so no account name is shown."""
    if path is None:return None
    text=str(path)
    try:home=str(Path.home())
    except (RuntimeError,OSError):return text
    if len(home)>1 and (text==home or text.startswith(home+os.sep) or text.startswith(home+'/')):
        return '~'+text[len(home):].replace('\\','/')
    return text


def read_reason(ex):
    """Why a file could not be read, without the absolute path that str(OSError) carries."""
    return getattr(ex,'strerror',None) or type(ex).__name__


GAME_HELP='Tell the player: the game installation was not found. Set HOI4_GAME_DIR in the MCP client configuration to the game folder (the one that contains common/ and localisation/) and restart the client. Tools that read only the save still work.'
ISSUES='the project\'s issue tracker (the address is in the README)'
BUG_HELP=f'This is a fault in the server, not in the save or the request. Tell the player what went wrong and ask them to report it, with the tool name and the game version, on {ISSUES}.'
LAYOUT_HELP=f'Use a targeted raw section (hoi4_inspect_country_section) and report the game version on {ISSUES}; unknown data is not replaced with invented numbers.'

# Everyday English names for countries whose in-game name differs. A tag is used only when it is in the
# save, and a tag that owns a state is preferred over one that does not.
EVERYDAY_NAMES={
    'germany':('GER',),'nazi germany':('GER',),'the reich':('GER',),'german':('GER',),'germans':('GER',),
    'britain':('ENG',),'great britain':('ENG',),'uk':('ENG',),'u.k.':('ENG',),'united kingdom':('ENG',),'england':('ENG',),'the british':('ENG',),'british':('ENG',),'brits':('ENG',),'english':('ENG',),
    'france':('FRA',),'french':('FRA',),'usa':('USA',),'us':('USA',),'u.s.':('USA',),'u.s.a.':('USA',),'america':('USA',),'united states':('USA',),'united states of america':('USA',),'american':('USA',),'americans':('USA',),
    'ussr':('SOV',),'soviet':('SOV',),'soviets':('SOV',),'soviet union':('SOV',),'russia':('SOV','RUS'),'russian':('SOV','RUS'),'russians':('SOV','RUS'),
    'italy':('ITA',),'italian':('ITA',),'italians':('ITA',),'japan':('JAP',),'japanese':('JAP',),'china':('CHI','PRC'),'chinese':('CHI','PRC'),'spain':('SPR','SPA'),'spanish':('SPR','SPA'),
    'portugal':('POR',),'holland':('HOL',),'netherlands':('HOL',),'the netherlands':('HOL',),'dutch':('HOL',),'belgium':('BEL',),
    'poland':('POL',),'polish':('POL',),'sweden':('SWE',),'norway':('NOR',),'denmark':('DEN',),'finland':('FIN',),
    'turkey':('TUR',),'greece':('GRE',),'yugoslavia':('YUG',),'hungary':('HUN',),
    'romania':('ROM',),'bulgaria':('BUL',),'czechoslovakia':('CZE',),'austria':('AUS',),
    'switzerland':('SWI',),'canada':('CAN',),'australia':('AST',),'india':('RAJ',),'south africa':('SAF',),
    'new zealand':('NZL',),'brazil':('BRA',),'mexico':('MEX',),'argentina':('ARG',),'ireland':('IRE',),'egypt':('EGY',),
    'iran':('PER',),'persia':('PER',),'iraq':('IRQ',),'ethiopia':('ETH',),'manchukuo':('MAN',),'mongolia':('MON',),'vichy':('VIC',),'vichy france':('VIC',),
}


def everyday_key(text):
    """"The U.K." and "uk" are the same everyday name: no article, no dots, single spaces."""
    low=' '.join(text.lower().replace('.','').split())
    return low[4:] if low.startswith('the ') else low


_EVERYDAY={}
for _name,_tags in EVERYDAY_NAMES.items():_EVERYDAY.setdefault(everyday_key(_name),_tags)


def cut_lists(data,path='',out=None,cap=20):
    """Every list in an answer that holds fewer rows than exist: path, rows shown, rows in all.

    The shapes recognised: {items,total[,truncated]}, {truncated,total,returned} beside a list,
    a list K beside K_cut ({total,returned,truncated}) and a list K beside K_total. A list that
    names where the rest is (more_in) is a summary on purpose and is not reported."""
    out=[] if out is None else out
    def add(where,shown,total):
        same=next((x for x in out if x['path']==where),None)
        if same:same['lists']=same.get('lists',1)+1   # the same list inside several rows: counted once
        elif len(out)<cap:out.append(dict(path=where,returned=shown,total=total))
    if isinstance(data,dict):
        total=data.get('total');items=data.get('items')
        if 'more_in' not in data and type(total) is int and data.get('truncated') is not False:
            if isinstance(items,list):
                shown=data.get('returned') if type(data.get('returned')) is int else len(items)
                if shown<total:add(path or 'items',shown,total)
            elif data.get('truncated') is True:
                lists=[k for k,v in data.items() if isinstance(v,list) and k!='lists_cut']
                shown=data.get('returned') if type(data.get('returned')) is int else (len(data[lists[0]]) if len(lists)==1 else None)
                if shown is not None and shown<total:
                    where=(f'{path}.{lists[0]}' if path else lists[0]) if len(lists)==1 else (path or '.')
                    add(where,shown,total)
        # Plain lists a section cut and named itself: truncated_lists holds their keys, <key>_count their full size.
        for k in data.get('truncated_lists') if isinstance(data.get('truncated_lists'),list) else ():
            if isinstance(k,str) and isinstance(data.get(k),list) and isinstance(data.get(k+'_count'),int) and len(data[k])<data[k+'_count']:
                add(f'{path}.{k}' if path else k,len(data[k]),data[k+'_count'])
        for k,v in data.items():
            if k=='lists_cut':continue
            if isinstance(v,list):
                # A list K with its own record K_cut ({total, returned, truncated}) or a count K_total beside it:
                # one cut, reported once, under the path of the list.
                own=data.get(f'{k}_cut')
                if isinstance(own,dict) and type(own.get('total')) is int:
                    shown=own.get('returned') if type(own.get('returned')) is int else len(v)
                    if own.get('truncated') is not False and shown<own['total']:add(f'{path}.{k}' if path else str(k),shown,own['total'])
                elif type(data.get(f'{k}_total')) is int and len(v)<data[f'{k}_total'] and data.get(f'{k}_truncated',True) is True:
                    add(f'{path}.{k}' if path else str(k),len(v),data[f'{k}_total'])
            if isinstance(k,str) and k.endswith('_cut') and isinstance(data.get(k[:-4]),list):continue   # reported with its list
            cut_lists(v,f'{path}.{k}' if path else str(k),out,cap)
    elif isinstance(data,list):
        for v in data:cut_lists(v,path+'[*]',out,cap)
    return out


def theatre_filter(wanted):
    """The theatre argument of hoi4_get_army_theatres as text for Intelligence.army_theatres ('' = all)."""
    if wanted is None:return ''
    if not isinstance(wanted,str):raise CopilotError('INVALID_QUERY','theatre must be text.','Pass part of a theatre name, or omit theatre for all theatres.')
    return wanted


def name_similarity(query,name):
    q,n=query.lower(),name.lower()
    whole=SequenceMatcher(None,q,n).ratio()
    words=n.split()
    per=[max((SequenceMatcher(None,w,x).ratio() for x in words),default=0) for w in q.split()]
    return max(whole,sum(per)/len(per) if per else 0)
from .catalog import BY_NAME
from .gamefiles import KINDS, game_data, state_names
from .geography import map_data


LOG_LINE_CHARS=500
MAX_HISTORY_SNAPSHOTS = 8
# How many save files one history call may read. Sixteen lets the maximum of eight snapshots be found
# behind eight newer files of another campaign.
HISTORY_SCAN_LIMIT = 16
MAX_COMPARED_COUNTRIES = 12

# Read by the service for every tool, or passed by the MCP layer; never an "unknown argument".
INTERNAL_ARGUMENTS = ('debug', 'page_chars', 'budget_limited', 'limit', 'save_name', 'tag')
# String arguments whose handler already answers a wrong type with its own error code.
OWN_TYPE_CHECK = ('tag', 'query', 'section', 'states', 'resource', 'region', 'category', 'overlord_tag', 'include', 'save_name', 'before_save', 'previous_save', 'kind', 'match')
# Tools that read no parsed save: they answer while another call is parsing one.
DIAGNOSTIC_TOOLS = ('hoi4_get_server_status', 'hoi4_list_saves', 'hoi4_read_logs')
# Tools that answer about the whole save, or about countries named in other arguments.
NO_DEFAULT_COUNTRY = ('hoi4_get_world_overview', 'hoi4_list_countries', 'hoi4_compare_countries')
# Save-record fields for maintainers (debug=true); a row that only names a save does not carry them.
# Beside metric rows (compare_countries, campaign_history): the rows carry numbers, not explanations.
FACTORIES_OWNED_NOTE = ('civilian/military/dockyards are factory buildings in owned states the country also controls. The number the game '
                        'shows as Owned can differ (non-core states count by compliance): hoi4_get_production gives it as '
                        'factory_summary.factories_owned.panel_owned, with how it is counted.')
PROVENANCE_ONLY = ('sha256', 'mtime_epoch', 'modified_utc', 'storage_format', 'information_scope', 'age_seconds', 'mod_count')
_SAVED_TAG = re.compile(r'[A-Z0-9]{3}')


def save_label(meta, debug=False):
    """The record that names a save inside an answer: what a reader needs, not the file's fingerprint."""
    if debug or not isinstance(meta, dict):
        return meta
    label = {k: v for k, v in meta.items() if k not in PROVENANCE_ONLY}
    label['age'] = human_age(meta.get('age_seconds'))
    return label


def safe_error(ex):
    """A CopilotError as a result, with the absolute path taken out of a file-read failure."""
    cause = ex.__cause__
    if ex.code == 'SAVE_READ_FAILED' and isinstance(cause, OSError):
        name = Path(str(cause.filename)).name if cause.filename else 'the save'
        return CopilotError(ex.code, f'{name} could not be read: {read_reason(cause)}.', ex.help, **ex.extra).as_dict()
    return ex.as_dict()


class Service:
    def __init__(self, config=None):
        self.config=config or Config.from_env()
        self.repository=SaveRepository(self.config)
        self._intel=OrderedDict()
        self._lock=threading.RLock()
        self._identity=OrderedDict()   # (path, fingerprint) -> campaign identity of files already examined for history

    def intel(self,name=None):
        return self._for_snapshot(self.repository.load(name))

    def _for_snapshot(self, snapshot):
        key=(str(snapshot.path),snapshot.fingerprint)
        # The three loaders return the same object while their files are unchanged, so asking on
        # every call is how a patched or repaired game folder reaches the save tools as well.
        game_dir=self.config.game_dir
        names=state_names(game_dir);game=game_data(game_dir);world=map_data(game_dir)
        usable=lambda m:m is not None and getattr(m,'available',False)
        have=self._intel.get(key)
        if have is not None:
            old_names,old_game,old_map=have._sources
            same_map=old_map is world or (not usable(old_map) and not usable(world))
            if not (old_game is game and same_map and (old_names is names or old_names==names)):have=None
        if have is None:
            have=Intelligence(snapshot,names);have.game=game;self._intel[key]=have
        have.map=world;have._sources=(names,game,world)
        self._intel.move_to_end(key)
        # Follow the repository's eviction so no parsed save outlives its snapshot (two retained at most).
        for old in [k for k in self._intel if k!=key and k not in self.repository._cache]:del self._intel[old]
        while len(self._intel)>2:self._intel.popitem(last=False)
        return have

    @staticmethod
    def country_directory(intel):
        """(countries, [(tag, name)], alive) of a save: what resolving a country name needs, built once per request."""
        countries=dict(named_children(intel.root.block('countries')))
        owners={st.get('owner') for _,st in named_children(intel.root.block('states'))}-{None}
        alive=(lambda tag:tag in owners) if owners else (lambda tag:True)   # a save without state owners cannot tell
        return countries,[(k,intel.country_name(k)) for k in countries],alive

    @staticmethod
    def match_country(text,directory):
        """(tag, way, exact-name tags passed over) for a country text, or None when no single country fits.

        A country that owns a state is preferred over a tag that only exists in the save file, and
        a typo is accepted only when one name is clearly the closest."""
        countries,names,alive=directory
        if text.upper() in countries:return text.upper(),'tag',()
        exact=[k for k,n in names if n and n.lower()==text.lower()]
        everyday=[t for t in _EVERYDAY.get(everyday_key(text),()) if t in countries]
        live=[k for k in exact if alive(k)]
        if len(live)==1:return live[0],'name',()
        if len(live)>1:
            pick=[t for t in everyday if t in live]
            if pick:return pick[0],'everyday name',()
        else:
            pick=[t for t in everyday if alive(t)]
            if pick:return pick[0],'everyday name',tuple(exact)
            if len(exact)==1:return exact[0],'name',()
            if everyday:return everyday[0],'everyday name',()
        # hoi4_list_countries shows a cosmetic tag (the name set a country currently uses); one country carrying it is that country.
        cosmetic=[k for k,b in countries.items() if str(b.get('cosmetic_tag') or '').lower()==text.lower()]
        if len(cosmetic)==1:return cosmetic[0],'cosmetic tag',()
        scored=sorted(((match_score(text,n),k) for k,n in names if n),key=lambda x:(-x[0],x[1]))
        for pool in ([x for x in scored if alive(x[1])],scored):
            if pool and pool[0][0]>=0.75:
                if len(pool)==1 or pool[0][0]-pool[1][0]>=0.05:return pool[0][1],'close spelling',()
                break   # two countries fit equally well: refuse rather than pick one
        return None

    @staticmethod
    def resolve_country(intel,text,notes=None,how=None):
        """A tag, an in-game country name (typos tolerated) or an everyday name, to the tag in this save.

        `how` (a list) receives the way the text was matched: tag, name, everyday name or close spelling."""
        help_text='Pass a tag such as "FRA" or an in-game name such as "Free France"; hoi4_list_countries(query="<part of the name>") finds tags.'
        if not isinstance(text,str) or not 2<=len(text.strip())<=60:raise CopilotError('INVALID_QUERY','Use a country tag or in-game name of 2–60 characters.',help_text)
        text=text.strip()
        directory=Service.country_directory(intel)
        countries,names,alive=directory
        label=dict(names)
        hit=Service.match_country(text,directory)
        if hit is not None:
            tag,way,passed_over=hit
            if how is not None:how.append(way)
            if way!='tag' and notes is not None:
                note=f'"{text}" was read as {tag}'+(f' ({label[tag]})' if label.get(tag) else '')
                if not alive(tag):note+=f'; {tag} owns no state in this save, so it may not exist on the map now'
                for other in passed_over:
                    if other!=tag:note+=f'; {other} has that exact name but owns no state'
                notes.append(note)
            return tag
        # Candidates must resemble the text; "enemy" or "all" is not a misspelt country.
        near=sorted(((max(match_score(text,n),name_similarity(text,n)),k) for k,n in names if n),key=lambda x:(-x[0],x[1]))
        close=[f'{k} ({label[k]})' for sc,k in near[:3] if sc>=0.6]
        raise CopilotError('COUNTRY_NOT_FOUND',f'No single country matches "{text[:60]}" in the selected save.',('Closest: '+', '.join(close)+'. ' if close else '')+'Use hoi4_list_countries(query="<part of the name>") to find the tag.',candidates=close)

    def country_arg(self,intel,value,notes):
        """A country argument: empty stays empty (the saved player); a tag or name becomes the tag."""
        if value is None or value=='':return ''
        if not isinstance(value,str):raise CopilotError('INVALID_TAG','A country must be text: a tag or an in-game name.','Pass a tag such as "FRA" or a name such as "Free France", or omit it for the player.')
        if not value.strip():return ''
        try:return self.resolve_country(intel,value,notes)
        except CopilotError as ex:
            if ex.code=='INVALID_QUERY':raise CopilotError('INVALID_TAG','Use a country tag (three characters, including dynamic tags such as D01) or an in-game name; omit it to use the saved player.','hoi4_list_countries(query="<part of the name>") finds tags.') from ex
            raise

    @staticmethod
    def saved_player(intel):
        """The save's player tag, or None when the save names none (observer game, damaged header)."""
        tag=str(intel.root.get('player') or '').upper().strip()
        return tag if _SAVED_TAG.fullmatch(tag) else None

    @staticmethod
    def overview(intel,tag):
        """The cheap default answer for a country: key numbers and where to look next."""
        actual,c=intel.country(tag);politics=intel.politics(c);focus=intel.focus(c)
        numbers=intel.metrics(actual);numbers.pop('tag',None)
        return dict(tag=actual,name=intel.country_name(actual),overview=dict(ruling_party=politics.get('ruling_party'),current_focus=focus.get('current'),at_war=bool(intel.enemies_of(actual)),**numbers),sections_available=sorted(intel.GROUPS),hint='Overview only. Pass fields=[...] with names from sections_available for detail, or fields=["all"] for every section (large).')

    def lookup(self,args,limit,notes):
        """Game-rule lookup. It reads the installed game files; a readable save only adds a country's own progress."""
        gd=game_data(self.config.game_dir)
        if gd is None:raise CopilotError('GAME_FILES_UNAVAILABLE','The HOI4 installation was not found, so game definitions cannot be read.',GAME_HELP)
        kind=args.get('kind','any');query=args.get('query','');category=(args.get('category') or '').strip() if isinstance(args.get('category'),str) else ''
        if kind not in ('any','doctrine')+KINDS:raise CopilotError('INVALID_KIND',f'kind must be one of {["any","doctrine",*KINDS]}.','Omit kind to search everything except engine constants.')
        # With a category a query without letters or digits ("*", "_", "") browses the whole category.
        if category and isinstance(query,str) and not re.search(r'[A-Za-z0-9]',query):query='*'
        min_len=1 if category and isinstance(query,str) and query.strip()=='*' else 2
        if not isinstance(query,str) or not min_len<=len(query.strip())<=250:raise CopilotError('INVALID_QUERY','Use a key or name fragment of 2–250 characters, or query="*" together with category to list a whole category.', 'Example: query="guerrilla", or query="*", category="sub_units".')
        cap=min(limit,200)
        offset=args.get('offset') or 0
        if type(offset) is not int or offset<0:raise CopilotError('INVALID_OFFSET','offset must be a non-negative whole number.','Use definition_next_offset from the previous answer.')
        doctrine_kinds=('subdoctrine','grand_doctrine','doctrine_track')
        if kind=='doctrine':
            # One search over the three doctrine kinds, by name or by text; subdoctrines (the usual question) first.
            text_search=args.get('match')=='text'
            parts=[gd.search_text(k,query,cap,category=category) if text_search else gd.lookup(k,query,cap,category=category) for k in doctrine_kinds]
            total=sum(x['total'] for x in parts);items=[row for x in parts for row in x['items']][:cap]
            data=dict(query=parts[0]['query'],kind=kind,total=total,truncated=total>len(items),detail=parts[0]['detail'] if text_search else ('; '.join(dict.fromkeys(x['detail'] for x in parts if x['items'])) or parts[0]['detail']),items=items)
            if text_search:data['match']='text'
            if parts[0].get('skipped_game_files'):data['skipped_game_files']=parts[0]['skipped_game_files']
        elif args.get('match')=='text':data=gd.search_text(kind,query,cap,category=category)
        else:data=gd.lookup(kind,query,cap,offset=offset,category=category)
        if category:data['category_filter']=category
        if not data['total']:data['match']='nothing matched; try a shorter fragment, the English in-game name, or another kind (kind="define" for engine constants)'
        if offset:
            # offset continues one long definition; it does not page a list of hits.
            if not any('definition' in row or 'definition_offset' in row for row in data['items']):
                notes.append(f'offset={offset} was not used: offset only continues one long definition (definition_next_offset). These hits are not paged; raise limit (at most 200) or narrow query, kind or category to reach other rows.')
            elif any('definition_offset' in row and not row.get('definition') for row in data['items']):
                notes.append(f'offset={offset} is at or past the end of the definition, so no definition text is shown; start again at offset=0.')
        intel=meta=None
        try:intel=self.intel(args.get('save_name'));meta=intel.snapshot.provenance()
        except CopilotError as ex:notes.append(f'no readable save ({ex.code}), so the hits are not marked with a country\'s own progress')
        if intel is not None:
            asked=self.country_arg(intel,args.get('tag',''),notes)
            saved=self.saved_player(intel)
            if not asked and saved is None:
                notes.append('this save names no player country, so the hits are not marked with a country\'s progress; pass tag to choose one')
            else:self.annotate(intel,data,asked,saved)
        if args.get('debug') is True:
            data['game_dir'] = str(self.config.game_dir)
        data['note']='Definitions are the installed game rules (version may differ from an old save). Triggers are raw; compare them with save values yourself. ROOT = the country, FROM = the target state in state-targeted decisions.'
        return data,meta

    @staticmethod
    def annotate(intel,data,asked,saved):
        """Mark lookup hits with one country's progress, and say which country that is.

        The *_player keys are used only for the saved player; another country gets *_country
        keys, so a key that says "player" is never about someone else."""
        actual,c=intel.country(asked)
        own=actual==saved
        who='player' if own else 'country'
        data['progress_of']=dict(tag=actual,name=intel.country_name(actual),is_player=own)
        # No focus block saved for the country: its completed focuses are unknown, not none.
        done={x.get('focus') if isinstance(x,dict) else x for x in intel.focus(c)['completed']} if c.block('focus') is not None else None
        for row in data['items']:
            if row['kind']=='focus':
                if done is not None:row[f'completed_by_{who}']=row['key'] in done
            elif row['kind']=='character':
                where=intel.character_whereabouts(row['key'])
                if where:row['in_save']=where[0] if len(where)==1 else where
                elif intel.root.block('character_manager') is None:row['in_save_note']='This save has no character_manager block, so who holds this character is unknown.'
                else:row['in_save_note']='Not in this save: no country has recruited this character.'
            elif row['kind']=='technology':
                have=intel.trigger_context(actual,c).get('techs');researched=None
                if have is not None:
                    researched=row[f'researched_by_{who}']=row['key'] in have
                    if row.get('prerequisite_techs'):row['prerequisites_researched']=[t for t in row['prerequisite_techs'] if t in have]
                # Years ahead of the tech's start year on the save date (in game: "4.99 years ahead of time", a longer research time).
                y=re.match(r'(\d+)\.(\d+)\.(\d+)',str(intel.root.get('date') or ''))
                if y and isinstance(row.get('start_year'),(int,float)) and not researched:
                    ahead=row['start_year']-(int(y.group(1))+(int(y.group(2))-1)/12+(int(y.group(3))-1)/365)
                    if ahead>0:row['years_ahead_at_save']=round(ahead,2)
            elif row['kind']=='adjacency_rule' and row.get('required_provinces'):
                try:
                    m=intel.require_map();ctrl=intel.province_controllers()
                    row['controlled_now']=[dict(province=p,state=intel.state_label(m.state_of.get(p)) if m.state_of.get(p) else None,controller=ctrl.get(p),controller_name=intel.country_name(ctrl.get(p)) if ctrl.get(p) else None) for p in row['required_provinces']]
                    st=next((s for s in intel.strait_statuses(actual) if s['key']==row['key']),None)
                    if st:row[f'status_for_{who}']={k:st[k] for k in ('status','army','navy','submarine','trade')}
                except CopilotError:pass
            elif row['kind'] in ('grand_doctrine','subdoctrine'):
                doctrine=intel.doctrine_state(c,actual);g_,s_,r_=doctrine
                held=row['key'] in (g_ if row['kind']=='grand_doctrine' else s_)
                # Only the save's doctrine record is complete: a doctrine missing from the unit-modifier fallback is unknown, not inactive.
                if held or getattr(doctrine,'source',None)=='record':row[f'active_for_{who}']=held
                else:row[f'active_for_{who}_note']='unknown: the save holds no doctrine record for this country, and the unit-modifier list read instead names only doctrines that carry unit modifiers'
                if row['key'] in r_:row['rewards_unlocked']=r_[row['key']]

    def data_file(self,*parts):
        """(path, None) for a regular file inside the HOI4 data folder, or (None, why it is not read).

        A link that leads out of the data folder is not followed: the tools read the game's own
        files, never whatever a link points at. A missing file raises FileNotFoundError."""
        path=self.config.data_dir.joinpath(*parts)
        path.lstat()   # lstat, not is_file(): a permission error must surface, not read as "missing"
        real=path.resolve();root=self.config.data_dir.resolve()
        if root!=real and root not in real.parents:return None,'it is a link that leads outside the HOI4 data folder, so it was not read'
        if not stat.S_ISREG(real.stat().st_mode):return None,'it is not a regular file'
        return real,None

    def binary_setting(self):
        """The save_as_binary value in settings.txt as the status tool reports it; None when there is no settings.txt."""
        try:
            path,why=self.data_file('settings.txt')
            if path is None:return f'not read ({why})'
            with path.open('rb') as handle:
                raw = handle.read(256 * 1024 + 1)
            if len(raw) > 256 * 1024:
                return 'too large to diagnose'
            text = raw.decode('utf-8-sig')
            span = binary_setting_span(text)
            return text[slice(*span)].lower() if span is not None else 'not explicitly set'
        except (FileNotFoundError, NotADirectoryError):
            return None
        except CopilotError:
            return 'ambiguous'
        except (OSError, UnicodeError):
            return 'not readable'

    def game_files_status(self,shown):
        """What the status tool says about the game folder: found or not, what it holds, what was rejected."""
        game=self.config.game_dir
        out=dict(found=game is not None,skipped=None,note=None)
        loaded=None
        if game is None:
            out['note']='Not found: names, rules, map and decision data are unavailable. The player sets HOI4_GAME_DIR in the MCP client configuration to the game folder (the one that contains common/ and localisation/).'
            # Only a value this configuration really rejected is reported (Config.game_dir_setting), never a default.
            problem=self.config.game_dir_problem(shown)
            if problem:
                out['rejected']=dict(HOI4_GAME_DIR=shown(self.config.game_dir_setting),reason=problem['reason'])
                out['note']=problem['note']
            return out,loaded
        folders={}
        for part in ('common','localisation','map','history'):
            try:folders[part]=(game/part).is_dir()
            except OSError:folders[part]=False
        out['folders']=folders
        missing=[part for part,there in folders.items() if not there]
        if missing:
            out['note']='The game folder in use has no '+', '.join(part+'/' for part in missing)+' folder, so what is read from there is unavailable (rules, decisions and focuses from common/, names from localisation/, borders and supply from map/ and history/). HOI4_GAME_DIR must be the folder that contains common/ and localisation/.'
        # The index is shared with running requests; status never waits for one of them.
        if self._lock.acquire(blocking=False):
            try:
                loaded=len(state_names(game))
                gd=game_data(game)
                if gd is not None:
                    out['skipped']=gd.skipped_report()
                    out['definitions_indexed']=sum(len(v) for v in gd.index().values() if isinstance(v,dict))
            finally:self._lock.release()
        else:out['index']='not reported: another request is using the game files; ask again'
        return out,loaded

    def status(self,short_paths=False):
        """Server status. `short_paths` writes the home folder as ~, which is what a model is shown;
        a direct call and debug=true keep the full paths for maintainers."""
        shown=show_path if short_paths else (lambda p:None if p is None else str(p))
        save_dirs=self.repository.save_dir_status()
        for row in save_dirs:
            if isinstance(row,dict) and row.get('path') is not None:row['path']=shown(row['path'])
        from .geography import map_status
        game_files,loaded=self.game_files_status(shown)
        configured={k:os.environ[k][:200] for k in ('HOI4_TOOLS','HOI4_MAX_RESPONSE_CHARS','HOI4_STRUCTURED_CONTENT') if os.environ.get(k)}
        return dict(server='hoi4-copilot',version=__version__,python=sys.version.split()[0],python_executable=shown(sys.executable),machine=platform.machine(),system=platform.system(),data_dir=shown(self.config.data_dir),save_dirs=save_dirs,save_as_binary=self.binary_setting(),game_runtime='HOI4 may run as x86_64 under Rosetta independently of this native Python process; no process attachment is used' if platform.system()=='Darwin' else 'Read-only file access; no process attachment is used',capabilities=dict(read_only=True,writes=False,screenshot=False,game_control=False,binary_decoder=False,text_saves=True,zip_text_saves=True),cache=dict(loads=self.repository.loads,hits=self.repository.hits,retained_snapshots=len(self.repository._cache)),game_dir=shown(self.config.game_dir),state_names_loaded=loaded if self.config.game_dir is not None else 0,game_files=game_files,tools=dict(environment=['HOI4_TOOLS','HOI4_MAX_RESPONSE_CHARS','HOI4_STRUCTURED_CONTENT','HOI4_DATA_DIR','HOI4_SAVE_DIRS','HOI4_GAME_DIR'],configured=configured or None),map=map_status(self.config.game_dir),schema_version=SCHEMA_VERSION,settings_modified=False)

    def _same_campaign(self,snapshot,anchor,tag):
        """None when `snapshot` belongs to the anchor's campaign, else why it is skipped.

        Uses the comparison tool's own rule for mod and DLC lists, so the two tools cannot
        disagree on what one campaign is."""
        meta=snapshot.metadata
        if anchor.metadata['campaign_id'] is None or meta['campaign_id'] is None:return 'campaign identity unavailable'
        if (meta['campaign_id']!=anchor.metadata['campaign_id'] or meta['player']!=anchor.metadata['player']
                or game_release(meta['game_version'])!=game_release(anchor.metadata['game_version'])):
            return 'different campaign/player/version'
        if any(bare(snapshot.root.block(k))!=bare(anchor.root.block(k)) for k in ('mods','dlcs')):
            try:compare_snapshots(snapshot,anchor,tag)
            except CopilotError as ex:
                if ex.code in ('CAMPAIGN_MISMATCH','VERSION_MISMATCH'):return 'different mod or DLC list (hoi4_compare_saves refuses this pair too)'
        return None

    def campaign_history(self, selected, tag, limit, debug=False):
        """Keep the selected snapshot and fill the remaining slots with recent matching saves."""
        anchor = selected.snapshot
        anchor_key = (str(anchor.path), anchor.fingerprint)
        anchor_identity = (anchor.metadata['campaign_id'], anchor.metadata['player'], game_release(anchor.metadata['game_version']))
        wanted = min(limit, MAX_HISTORY_SNAPSHOTS)
        files = [entry for entry in self.repository.files() if entry[0] != anchor.save_id]
        rows = [(anchor.fingerprint[3], anchor.save_id,
                 dict(save=save_label(anchor.provenance(), debug), metrics=selected.metrics(tag)))]
        matches = 1
        examined = other = 0
        cache = self.repository._cache
        for sid, path, info in files:
            if matches == wanted or len(rows) == HISTORY_SCAN_LIMIT:
                break
            check_cancelled()   # between two saves: a cancelled request stops parsing here
            examined += 1
            seen_key = (str(path), self.repository._fingerprint(info))
            known = self._identity.get(seen_key)
            # A file already seen to belong to another campaign is not parsed again.
            if known is not None and None not in (known[0], anchor_identity[0]) and known != anchor_identity:
                other += 1
                rows.append((info.st_mtime_ns, sid, dict(save_id=sid, skipped='different campaign/player/version')))
                continue
            snapshot = None
            try:
                snapshot = self.repository.load(sid)
                # The selected save stays the most recently used one, so reading history never evicts it.
                with self.repository._lock:
                    if anchor_key in cache:
                        cache.move_to_end(anchor_key)
                meta = snapshot.metadata
                self._identity[(str(snapshot.path), snapshot.fingerprint)] = (meta['campaign_id'], meta['player'], game_release(meta['game_version']))
                while len(self._identity) > 256:
                    self._identity.popitem(last=False)
                why = self._same_campaign(snapshot, anchor, tag)
                if why:
                    other += 1
                    row = dict(save_id=sid, skipped=why)
                else:
                    row = dict(save=save_label(snapshot.provenance(), debug), metrics=self._for_snapshot(snapshot).metrics(tag))
                    matches += 1
            except CopilotError as ex:
                row = dict(save_id=sid, error=safe_error(ex)['error'])
            except OSError:
                row = dict(save_id=sid, error=dict(code='IO_ERROR', message='This save could not be read.'))
            except (ArithmeticError, AttributeError, LookupError, RecursionError, TypeError, ValueError):
                row = dict(save_id=sid, error=dict(code='UNRECOGNIZED_LAYOUT',
                                                   message='Metrics could not be calculated from this save.'))
            snapshot = None   # the parsed save is released before the next one is read
            rows.append((info.st_mtime_ns, sid, row))
        if anchor_key in self._intel:
            self._intel.move_to_end(anchor_key)
        not_examined = len(files) - examined
        scan_limited = matches < wanted and len(rows) == HISTORY_SCAN_LIMIT and len(files) + 1 > len(rows)
        data = dict(items=[row for _, _, row in sorted(rows, reverse=True)],
                    order='file modification descending, not guaranteed game chronology', max_snapshots=MAX_HISTORY_SNAPSHOTS,
                    matched=matches, scanned=len(rows), scan_limit=HISTORY_SCAN_LIMIT, scan_limited=scan_limited)
        if other:
            data['other_campaign_files'] = other
        if not_examined:
            data['not_examined'] = not_examined
            data['truncated'] = True
        if scan_limited:
            data['note'] = f'The scan limit was reached. Earlier matching saves may exist: {not_examined} more save files were not examined. Select an older save with save_name to look further back.'
        elif not_examined:
            more = f'{not_examined} more save files, older than the ones examined, were not looked at because limit ({wanted}) was reached'
            data['note'] = more + ('; raise limit (at most %d) or ' % MAX_HISTORY_SNAPSHOTS if wanted < MAX_HISTORY_SNAPSHOTS else '; ') + 'select an older save with save_name to look further back.'
        # Metric rows hold the three building counts only; what they are is said once.
        if any('factories_owned' in row.get('metrics', {}) for row in data['items']):
            data['factories_owned_note'] = FACTORIES_OWNED_NOTE
        return data

    def logs(self,lines=80):
        result={}
        for filename in ('game.log','system.log','error.log'):
            try:
                path,why=self.data_file('logs',filename)
                if path is None:
                    result[filename]=dict(available=False,not_read=why);continue
                size=path.stat().st_size
                with path.open('rb') as handle:
                    start=max(0,size-256*1024)
                    handle.seek(start)
                    raw=handle.read(256*1024)
                text=raw.decode('utf-8',errors='replace')
                tail=text.splitlines()
                if start>0:tail=tail[1:]
                long=sum(1 for x in tail[-lines:] if len(x)>LOG_LINE_CHARS)
                result[filename]=dict(available=True,tail=[x if len(x)<=LOG_LINE_CHARS else x[:LOG_LINE_CHARS]+'…' for x in tail[-lines:]],long_lines_cut=long or None,returned_lines=min(lines,len(tail)),bytes_read=len(raw),file_bytes=size,truncated=start>0 or len(tail)>lines,modified_utc=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat())
            except (FileNotFoundError,NotADirectoryError):result[filename]={'available':False}   # a log the game never wrote
            # The reason without the absolute path: str(OSError) would carry the account folder to the model.
            except OSError as ex:result[filename]=dict(available=False,error=f'{read_reason(ex)} (logs/{filename})')
        return result

    @staticmethod
    def checked(tool,args):
        """Arguments as the handlers expect them. The MCP layer has its own normaliser; this is the
        same contract for a direct call (the CLI's `call`): unknown names and wrong types are
        argument errors, not layout errors or silently ignored."""
        names=[p.name for p in tool.params]
        unknown=[str(k) for k in args if k not in names and k not in INTERNAL_ARGUMENTS]
        if unknown:
            valid=names+['debug']
            raise CopilotError('UNKNOWN_ARGUMENT',f'{tool.name} has no argument '+', '.join(f"'{u[:30]}'" for u in unknown[:5])+'.','Valid arguments: '+', '.join(valid)+'.',valid=valid)
        out=dict(args)
        for p in tool.params:
            value=out.get(p.name)
            if value is None:continue
            if p.kind=='string' and p.name not in OWN_TYPE_CHECK and not isinstance(value,str):
                if p.joins and isinstance(value,list) and all(isinstance(x,str) for x in value):out[p.name]=', '.join(value)
                else:raise CopilotError('INVALID_ARGUMENTS',f'{p.name} must be text.',f'{p.name}: {p.description}')
            elif p.kind=='string' and p.joins and isinstance(value,list) and all(isinstance(x,str) for x in value):out[p.name]=', '.join(value)
            elif p.kind=='list' and isinstance(value,str):
                # One name instead of a list: read as that name, never letter by letter.
                out[p.name]=[x.strip() for x in value.split(',') if x.strip()]
            elif p.kind=='list' and p.name=='include' and (not isinstance(value,list) or any(not isinstance(x,str) for x in value)):
                raise CopilotError('INVALID_INCLUDE','include must be a list of part names.','Use any of: '+', '.join(p.enum)+'.' if p.enum else f'include: {p.description}')
        return out

    def list_countries(self,intel,args,limit):
        countries=intel.root.block('countries');query=args.get('query') or ''
        if not isinstance(query,str) or len(query)>250:raise CopilotError('INVALID_QUERY','query must be a tag, name fragment, or comma-separated list (at most 250 characters).','Example: query="france" or query="GER, ITA, JAP".')
        offset=args.get('offset',0)
        if type(offset) is not int or offset<0:raise CopilotError('INVALID_OFFSET','offset must be a non-negative whole number.','Start at 0 and continue with next_offset from the previous answer.')
        query=query.strip().lower()
        rows=[dict(tag=k,name=intel.country_name(k),capital=intel.state_label(b.get('capital')) if b.get('capital') is not None else None,cosmetic_tag=b.get('cosmetic_tag')) for k,b in named_children(countries)]
        # Countries that own a state come first: 400+ releasable tags that do not exist would otherwise
        # push a dynamic tag such as D04 past the limit.
        owners={st.get('owner') for _,st in named_children(intel.root.block('states'))}
        for r in rows:r['exists']=r['tag'] in owners
        rows.sort(key=lambda r:(r['tag']!=intel.root.get('player'),not r['exists']))
        by_tag={r['tag']:r for r in rows}
        def containing(term):
            hits=[r for r in rows if term in r['tag'].lower() or term in (r['name'] or '').lower() or term in (r['cosmetic_tag'] or '').lower()]
            # The asked tag or full name first, so a small limit cannot cut it behind longer names that contain it.
            rank=lambda r:0 if r['tag'].lower()==term else 1 if (r['name'] or '').lower()==term else 2 if (r['name'] or '').lower().startswith(term) or r['tag'].lower().startswith(term) else 3
            return sorted(hits,key=rank)
        directory=self.country_directory(intel)
        def resolved(term):
            """The country every other tool would take this text for (everyday names and typos included), or None."""
            hit=self.match_country(term,directory) if 2<=len(term)<=60 else None
            if hit is None:return None
            row=by_tag[hit[0]]
            return row if hit[1] in ('tag','name') else dict(row,matched_by=hit[1])
        def found(term):
            first=resolved(term);hits=containing(term)
            return ([first] if first is not None else [])+[r for r in hits if first is None or r['tag']!=first['tag']]
        note=None;missing_terms=[]
        if query:
            if ',' in query:
                terms=list(dict.fromkeys(t.strip() for t in query.split(',') if t.strip()))
                picked=[];seen_tags=set()
                for term in terms:
                    hits=[r for r in rows if r['tag'].lower()==term] or found(term)
                    if hits:
                        for r in hits:
                            if r['tag'] not in seen_tags:seen_tags.add(r['tag']);picked.append(r)
                    else:missing_terms.append(term)
                rows=picked
                if missing_terms and not rows:note='no exact or close match'
            else:
                hits=found(query)
                if hits:rows=hits
                else:
                    # Typos ("Franse") and word order: rank by similarity instead of returning nothing.
                    scored=sorted(((name_similarity(query,r['name'] or r['tag']),r) for r in rows),key=lambda x:-x[0])
                    rows=[dict(r,match=round(sc,2)) for sc,r in scored[:5] if sc>=0.6]
                    note='no exact match; closest names by similarity' if rows else 'no exact or close match'
        total=len(rows)
        data=bounded(rows[offset:],limit);data['total']=total
        shown_end=offset+len(data['items'])
        data['truncated']=shown_end<total
        if offset:data['offset']=offset
        if shown_end<total:data['next_offset']=shown_end
        if missing_terms:data['not_found']=missing_terms
        if note:data['match']=note
        return data

    def raw_section(self,name,intel,tag,args,limit):
        actual,c=intel.country(tag);section=args.get('section','')
        if isinstance(section,str):section=section.strip()
        counts={}
        for x in c.entries():
            if x.key is not None and isinstance(x.value,Block):counts[x.key]=counts.get(x.key,0)+1
        blocks=sorted(counts)
        if name=='hoi4_inspect_country_section' and section in ('?','list','*'):
            # Return a list of the country's blocks without raising an error.
            data=dict(tag=actual,sections=blocks,sections_count=len(blocks),note='Exact direct block names of this country; pass one as section.')
            repeated={k:n for k,n in counts.items() if n>1}
            if repeated:
                data['repeated']=repeated
                data['note']+=' A name in repeated occurs several times: section="name" reads the first block, section="name#2" the second, and so on.'
            return data
        m=re.fullmatch(r'([A-Za-z0-9_]+)(?:#([0-9]{1,4}))?',section) if isinstance(section,str) else None
        if not m:raise CopilotError('INVALID_SECTION','section must be an exact direct country block name.','Use letters, digits and underscores only, e.g. "production" (or "name#2" for the second block of a repeated name); an unknown name lists the available blocks.')
        section,nth=m.group(1),int(m.group(2) or 1)
        if section not in counts:
            same=[b for b in blocks if b.lower()==section.lower()]
            if len(same)==1:section=same[0]
            # The caller's text is echoed cut: an error must fit any response budget.
            else:raise CopilotError('SECTION_NOT_FOUND',f'{section[:60]}{"…" if len(section)>60 else ""} is not a direct block of {actual}.','Available blocks: '+', '.join(blocks[:80])+('…' if len(blocks)>80 else '')+'. For structured data use hoi4_get_country_details(fields=[...]).',valid=blocks[:80])
        same_name=c.blocks(section)
        if not 1<=nth<=len(same_name):raise CopilotError('SECTION_NOT_FOUND',f'{actual} has {len(same_name)} block(s) named {section}; #{nth} does not exist.',f'Use section="{section}" for the first block'+(f', or "{section}#2" to "{section}#{len(same_name)}" for the others.' if len(same_name)>1 else '.'))
        selected=same_name[nth-1]
        offset=args.get('offset',0);size=selected.end-selected.start
        if type(offset) is not int or not 0<=offset<=size:raise CopilotError('INVALID_OFFSET',f'offset must be a whole number from 0 to {size} for this section.','Start at 0 and continue with next_offset from the previous page.')
        if name=='hoi4_inspect_country_section':
            page=args.get('page_chars',8000)
            # A page size outside the range is brought to the nearest end, not silently reset to the largest page.
            page=min(8000,max(200,page)) if type(page) is int else 8000
            content=selected.raw(page,offset);total=size
            data=dict(tag=actual,section=section,content=content,offset=offset,total_characters=total,next_offset=offset+len(content) if offset+len(content)<total else None,truncated=offset+len(content)<total)
        else:
            query=args.get('query','')
            if not isinstance(query,str) or not 1<=len(query)<=200:raise CopilotError('INVALID_QUERY','Use a literal query of 1–200 characters.','The search is literal and case-sensitive.')
            # Bound the scan to a requested direct section and cap returned previews.
            content=selected.text;pos=selected.start+offset;hits=[]
            scan_end=min(selected.end,pos+4*1024*1024)
            while len(hits)<limit:
                found=content.find(query,pos,scan_end)
                if found<0:
                    # Step back by the query length so a match straddling the page boundary is found on the next page.
                    pos=scan_end if scan_end>=selected.end else max(pos+1,scan_end-len(query)+1);break
                hits.append(dict(offset=found-selected.start,preview=content[max(selected.start,found-80):min(selected.end,found+200)]))
                pos=found+len(query)
            data=dict(tag=actual,section=section,match_count=len(hits),matches=hits,next_offset=pos-selected.start if pos<selected.end else None,truncated=pos<selected.end,case_sensitive=True,scan_limit_bytes=4*1024*1024)
        if len(same_name)>1:
            # A save can hold several blocks of one name; reading only the first must not look like the whole.
            data['block']=nth;data['blocks_with_this_name']=len(same_name)
            data['blocks_note']=f'{actual} has {len(same_name)} blocks named {section}; this is block {nth}. Read another one with section="{section}#<number>".'
        return data

    def available_actions(self,intel,tag,args,limit):
        if intel.game is None:raise CopilotError('GAME_FILES_UNAVAILABLE','The HOI4 installation was not found, so decisions and focuses cannot be evaluated.',GAME_HELP)
        include=args.get('include','all');category=args.get('category','')
        # One part, several joined with commas ("decisions,laws"), or all.
        parts={'decisions','focuses','laws'} if include=='all' else {x.strip() for x in include.split(',')} if isinstance(include,str) else set()
        if not parts or not parts<={'decisions','focuses','laws'}:raise CopilotError('INVALID_INCLUDE','include must be all, or one or more of decisions, focuses and laws.','Omit include for all.')
        if not isinstance(category,str) or len(category)>100:raise CopilotError('INVALID_QUERY','category must be a short text filter.','Example: category="civil war".')
        category=category.strip()
        actual,c=intel.country(tag);data=dict(tag=actual)
        idx=intel.game.index()
        if 'decisions' in parts:
            found=data['decisions']=actions.decisions(intel,actual,c,category,min(limit,80))
            if not idx.get('decision'):
                # A folder without rules must not read as "this country has no decisions".
                found['note']='The game folder in use holds no decision definitions (common/decisions), so the available decisions are unknown, not zero. hoi4_get_server_status shows the folder and what it contains.'
            elif category and not found.get('decisions_total'):
                # The name can match a category the game does not show to this country: that is not "no match".
                # The same test actions.decisions applies: the filter text in the category key or its name.
                keys=dict.fromkeys(list(idx.get('decision_category') or {})+[rec.get('category') for rec in idx['decision'].values() if rec.get('category')])
                matched=[k for k in keys if category.lower() in (k+' '+(intel.game.name(k) or k)).lower()]
                count=found.get('categories_matched') or len(matched)
                if count:
                    if matched:data['matched_categories']=[f'{intel.game.name(k)} ({k})' if intel.game.name(k) else k for k in matched[:10]]
                    # A category whose decisions are listed as not_visible_yet explains itself; the others get a sentence.
                    if not found.get('categories'):data['match']=f'decision categories matching "{category}": {count} (matched_categories), but the game shows none of them to {actual} now: a category that matches can be hidden by its own rules or belong to another country.'
                else:data['match']=f'no decision category matched "{category}"; omit category to list them all'
        # Next to the decisions the focuses are capped at 12; limit can lower that, an answer without decisions has room for 30.
        if 'focuses' in parts:data['focuses']=actions.focuses(intel,actual,c,min(limit,12) if 'decisions' in parts else min(limit,30))
        if 'laws' in parts:
            laws=intel.laws_available(actual,c)
            if laws:data['laws']=laws
            elif not idx.get('idea'):data['laws_note']='The game folder in use holds no idea definitions (common/ideas), so the laws that can be changed are unknown, not zero.'
            else:data['laws_note']='No law that can be changed was found for this country in the installed game rules; check the laws screen in-game.'
        # Each part explains fields of this answer, so only the parts that were asked for are explained.
        legend=['ready: yes = every understood requirement met; no = see failed; unknown = some requirement the evaluator cannot check (check in-game). Rules come from the installed game; DLC checks use the campaign’s enabled DLC list when available. is_debug is taken as off (the game is assumed not to run in debug mode), so debug-only decisions are not listed. failed lists the first failed requirements; failed_total / unknown_total, given when that list is cut, are the full number of failed / unknown requirements (the listed ones included). not_evaluated names rule keys the server does not check. flags = the saved value of each country flag a rule tests ("not set" when the country does not have it); variables likewise.']
        if 'decisions' in parts:legend.append('Decisions: visible "unknown" means the decision may not be shown in game. hidden on a category = how many of its decisions were left out of this answer by limit (ask for the category by name, or raise limit). not_visible_yet (only when category is given) = decisions of that category the game does not show yet, with the visibility rule that fails.')
        if 'focuses' in parts:legend.append('Focuses: leads_to = the focuses this one is a prerequisite of, with what they give in brackets.')
        if 'laws' in parts:legend.append('Laws: the save holds only base stability and war support, so a rule on either is checked against the estimate. based_on_estimate marks such a row and estimate_note says what that means; not_listed names laws left out of the list, with not_listed_reason.')
        data['legend']=' '.join(legend)
        return data

    def briefing(self,intel,snap,tag,args,limit):
        debug=args.get('debug') is True
        data=intel.briefing(tag,min(limit,20))
        sections=data.pop('sections')
        terr=intel.territory(*intel.country(tag),5)
        # core_decisions: none without the game files (unknown), an empty list when the rules name no decision for these states.
        data['territory']=dict(non_core_owned_count=terr['non_core_owned_count'],top_non_core=[f"{s.get('name') or s['id']}" for s in terr['non_core_owned']['items']],core_decisions=None if terr.get('core_decisions') is None else [dict(name=o['name'],ready_states=sum(1 for s in o['states'] if s['ready']=='yes'),max_now=o.get('max_now')) for o in terr['core_decisions']])
        # The division mix by template name: a save id such as 51 says nothing to a reader.
        mix=sections['army'].get('fielded_by_template_name') or {}
        factory_summary=sections['production']['factory_summary']
        data['summary']=dict(research=sections['research'],factory_summary=factory_summary,division_template_distribution=mix,training=sections['army']['divisions_in_training'],aircraft_total=sections['air']['aircraft_total'])
        metrics=data.get('metrics')
        if isinstance(metrics,dict) and isinstance(factory_summary,dict):
            # The factory summary is sent once, in summary.factory_summary; metrics keeps what is not in it.
            same=[k for k,v in factory_summary.items() if k in metrics and metrics[k]==v]
            # metrics.factories_owned holds the three building counts of summary.factory_summary.factories_owned.
            counts,full=metrics.get('factories_owned'),factory_summary.get('factories_owned')
            if isinstance(counts,dict) and isinstance(full,dict) and all(full.get(k)==v for k,v in counts.items()):same.append('factories_owned')
            for k in same:del metrics[k]
            # The pointer only where the summary holds a value: for a country without saved production it would point at nothing.
            if any(factory_summary[k] is not None for k in same):metrics['factories_in']='summary.factory_summary'
        research=data['summary']['research']
        techs=research.get('technologies') if isinstance(research,dict) else None
        if isinstance(techs,dict) and techs.get('truncated') is True:
            # A sample by design (the count is beside it): say where the whole list is instead of flagging a cut.
            techs['more_in']='hoi4_get_country_details(fields=["research"])'
        war=intel.wars(tag)
        if war['at_war']:
            ps=war['wars'][0]['player_summary']
            quiet=ps.get('enemies_without_casualties') or []   # enemies with no recorded casualties are still enemies
            data['war_summary']=dict(war=war['wars'][0]['name'],enemies=len(ps['enemies'])+len(quiet),enemies_capitulated=sum(1 for x in ps['enemies'] if x.get('capitulated'))+sum(1 for t in quiet if intel._country_war_facts(t).get('capitulated')),casualties_inflicted=ps['total_casualties_inflicted'],casualties_suffered=ps['total_casualties_suffered'],kill_ratio=ps['kill_ratio'],details='hoi4_get_wars / hoi4_get_army_theatres')
            for relation,key in (('subject','subjects_not_in_war'),('faction_member','faction_members_not_in_war')):
                data['war_summary'][key]=[f"{x.get('name') or x['tag']} ({x['tag']})"+(' partial' if x['in_war']=='partial' else '') for x in ps['allies_not_in_war'] if x['relation']==relation]
        if args.get('previous_save'):
            data['change_since_previous']=self.compared(self.repository.load(args['previous_save']),snap,tag,debug)
        return data

    @staticmethod
    def compared(before,after,tag,debug):
        data=compare_snapshots(before,after,tag,debug=debug)
        for side in ('before','after'):
            if side in data:data[side]=save_label(data[side],debug)
        return data

    @staticmethod
    def perspective(intel,data):
        """wars, states and borders answer for one country: name it as `country`, and keep `player` for the saved player."""
        answered=data.get('player');saved=Service.saved_player(intel)
        if answered is None:return
        data['country']=answered
        if saved is not None and answered!=saved:data['player']=saved

    def subjects(self,intel,tag,args,limit,notes):
        overlord=self.country_arg(intel,args.get('overlord_tag') or '',notes) or tag
        actual,c=intel.country(overlord);relationships=intel.diplomacy(actual,c)['subjects'];subjects=[]
        enemies=intel.enemies_of(actual)
        if enemies:
            # A subject is not automatically in the overlord's wars; only saved war relations count.
            for subject in relationships:
                status,shared,missing=intel.war_participation(subject['subject'],enemies)
                subject['war']=dict(in_overlord_war=status,at_war_with_count=len(shared))
                if status=='partial':subject['war'].update(not_at_war_with=missing[:12],not_at_war_with_count=len(missing))
        # Default is a compact row per subject; full sections only for the one asked for.
        wanted=(args.get('subject') or '').strip()
        if wanted:
            wanted=self.resolve_country(intel,wanted,notes)
            if wanted not in {s['subject'] for s in relationships}:raise CopilotError('NOT_A_SUBJECT',f'{wanted} is not a subject of {actual} in this save.','Call hoi4_get_subjects without subject to list them.')
        if wanted:relationships=sorted(relationships,key=lambda x:x['subject']!=wanted)   # the requested subject first, so limit cannot cut it
        for subject in relationships[:limit]:
            subject.pop('overlord',None)
            row=dict(**subject,**intel.subject_summary(subject['subject']))
            if subject['subject']==wanted:
                try:row['country']=intel.details(wanted,['politics','logistics','focus','army'],min(limit,10))
                except CopilotError as ex:row['error']=ex.as_dict()['error']
            subjects.append(row)
        # The autonomy explanations read the same for every subject: once per answer, not once per row.
        autonomy_notes=intel.notes_once(subjects,'autonomy',intel.AUTONOMY_NOTE_KEYS)
        data=dict(overlord=actual,subjects=bounded(subjects,limit),subject_count=len(relationships))
        if autonomy_notes:data['autonomy_notes']=autonomy_notes
        if not wanted:data['hint']='Compact rows. Pass subject (tag or name) for that subject\'s full politics, logistics, focus and army.'
        data['subjects']['total']=len(relationships);data['subjects']['truncated']=len(relationships)>limit
        data['overlord_at_war']=bool(enemies)
        if enemies:
            # Across all subjects, also those beyond `limit`.
            data['not_in_overlord_war']=[dict(tag=s['subject'],name=s.get('name'),in_overlord_war=s['war']['in_overlord_war'],fielded_divisions=intel._country_war_facts(s['subject']).get('fielded_divisions')) for s in relationships if s['war']['in_overlord_war']!='yes']
            data['war_note']="in_overlord_war compares each subject's saved wars with the overlord's enemies: yes = all, partial = some, no = none. The save does not record why a subject is outside or whether a call to arms is possible; check the diplomacy screen in-game."
        return data

    def answer(self,name,args,limit,notes):
        """(data, save record) for a tool that reads a parsed save or the game files."""
        if name=='hoi4_lookup_game_data':return self.lookup(args,limit,notes)
        debug=args.get('debug') is True
        intel=self.intel(args.get('save_name'));snap=intel.snapshot;meta=snap.provenance()
        tag=self.country_arg(intel,args.get('tag',''),notes)
        if not tag and self.saved_player(intel) is None and name not in NO_DEFAULT_COUNTRY and not (name=='hoi4_get_subjects' and args.get('overlord_tag')):
            # The caller left tag out, so "omit it for the player" would be advice it already followed.
            raise CopilotError('NO_PLAYER_IN_SAVE','This save names no player country (an observer game, or a save header without a player), so there is no default country.','Pass tag with a country tag or name; hoi4_list_countries lists the countries in this save.')
        if name=='hoi4_get_world_overview':data=intel.world(limit)
        elif name=='hoi4_get_country_details':
            fields=args.get('fields')
            if fields is not None and (not isinstance(fields,list) or any(not isinstance(x,str) for x in fields)):raise CopilotError('INVALID_FIELDS','fields must be a list of supported section names.',f'Use any of: {", ".join(sorted(intel.GROUPS))}.')
            # "all" = every section (the direct-call default); "overview" = the compact summary the MCP layer uses by default.
            if fields is not None and any(x.lower()=='all' for x in fields):fields=None
            summary=fields is not None and any(x.lower()=='overview' for x in fields)
            if summary:fields=[x for x in fields if x.lower()!='overview']
            if summary and not fields:data=self.overview(intel,tag)
            else:
                data=intel.details(tag,fields,limit,debug=debug)
                if summary:data['overview']=self.overview(intel,tag)['overview']
        elif name=='hoi4_get_campaign_briefing':data=self.briefing(intel,snap,tag,args,limit)
        elif name=='hoi4_get_wars':
            data=intel.wars(tag)
            from .peace import conference_summary
            pc=conference_summary(intel,data.get('player'))
            if pc:data['peace_conference']=pc
            self.perspective(intel,data)
        elif name=='hoi4_get_logistics':
            query=args.get('states') or ''
            if not isinstance(query,str):raise CopilotError('INVALID_QUERY','states must be state names or IDs separated by commas.','Example: states="Suez, Cairo".')
            if len(query)>STATE_QUERY_CHARS:raise CopilotError('INVALID_QUERY',f'states is too long ({len(query)} characters; at most {STATE_QUERY_CHARS}).',f'Name fewer states per call: only the first {MAX_STATE_TERMS} names or IDs are looked at.')
            ids,missing,left=resolve_states(intel,[t.strip() for t in query.split(',') if t.strip()],notes)
            data=intel.supply_network(tag,ids,min(limit,20))
            if missing:data['not_found']=missing
            left_out(data,left,(),intel)
        elif name=='hoi4_get_resources':
            res=args.get('resource') or ''
            if not isinstance(res,str) or len(res)>30:raise CopilotError('INVALID_QUERY','resource must be one name such as steel.','Omit resource for the whole ledger.')
            data=intel.resources(tag,res.strip().lower(),min(limit,30))
            if res.strip() and not data.get('resources'):
                # No ledger at all is a different answer from a name that is not in the ledger.
                if data.get('layout_present',True):data['match']=f'no resource named "{res.strip()[:30]}" in this country\'s ledger; omit resource to list them all'
                else:data['match']=f'this save holds no resource ledger for {data.get("tag") or "this country"}, so "{res.strip()[:30]}" could not be looked up: unknown, not zero'
        elif name=='hoi4_get_sea_control':
            region=args.get('region','')
            if not isinstance(region,str) or len(region)>200:raise CopilotError('INVALID_QUERY','region must be a short name, id or comma-separated list.','Example: region="Western Mediterranean".')
            actual,_=intel.country(tag);data=intel.sea_control(actual,region,min(limit,30))
            if region and not data['regions'] and data.get('layout_present',True):data['match']='no strategic region matched; use names as shown in the game (e.g. "Western Mediterranean")'
            regions=data.get('regions')
            if isinstance(regions,list):
                # The region list is cut by limit with only a total beside it: say so in the usual way.
                if type(data.get('total')) is int and len(regions)<data['total'] and 'truncated' not in data:
                    data['returned']=len(regions);data['truncated']=True
                if region and 'not_found' not in data:
                    lost=[]
                    for term in dict.fromkeys(t.strip() for t in region.split(',') if t.strip()):
                        hit=intel.region_ids(term)
                        if isinstance(hit,(list,tuple,set)) and not hit:lost.append(term)
                    if lost:data['not_found']=lost
        elif name=='hoi4_get_states':
            query=args.get('query') or '';holder=(args.get('controlled_by') or '').strip()
            if not isinstance(query,str):raise CopilotError('INVALID_QUERY','query must be state names or IDs separated by commas.','Example: query="Suez, Cairo, Malta".')
            if len(query)>STATE_QUERY_CHARS:raise CopilotError('INVALID_QUERY',f'query is too long ({len(query)} characters; at most {STATE_QUERY_CHARS}).',f'Name fewer states per call: at most {MAX_STATE_TERMS} names or IDs are answered. Example: query="Suez, Cairo, Malta".')
            terms=[t.strip() for t in query.split(',') if t.strip()]
            free=args.get('free_slots') is True
            if not terms and not holder and not free:raise CopilotError('MISSING_ARGUMENT','Give query (state names or IDs, comma-separated), controlled_by (country tag or name) or free_slots=true.','Examples: hoi4_get_states(query="Suez, Cairo"); hoi4_get_states(free_slots=true); hoi4_get_states(controlled_by="Italy").')
            ids,missing,left=resolve_states(intel,terms,notes)
            shown=ids[:MAX_STATE_TERMS]
            data=intel.states(tag,shown,self.resolve_country(intel,holder,notes) if holder else '',free,limit)
            if data.get('states') and intel.root.block('peace_conference') is not None:
                from .peace import state_prices
                for row,sid in zip(data['states'],shown):
                    p=state_prices(intel,sid,data['player'])
                    if p:row['peace_conference']=p
            if missing:data['not_found']=missing
            left_out(data,left,ids[MAX_STATE_TERMS:],intel,MAX_STATE_TERMS)
            self.perspective(intel,data)
        elif name=='hoi4_get_borders':
            target=(args.get('target') or '').strip()
            data=intel.borders(tag,self.resolve_country(intel,target,notes) if target else '')
            self.perspective(intel,data)
        elif name=='hoi4_get_available_actions':data=self.available_actions(intel,tag,args,limit)
        elif name=='hoi4_get_army_theatres':data=intel.army_theatres(tag,limit=limit,theatre=theatre_filter(args.get('theatre')))
        elif name=='hoi4_compare_saves':
            if not args.get('before_save'):raise CopilotError('MISSING_ARGUMENT','before_save is required; save_name selects the after snapshot.','Take the earlier save id from hoi4_list_saves.')
            data=self.compared(self.repository.load(args['before_save']),snap,tag,debug)
        elif name=='hoi4_compare_countries':
            tags=args.get('tags')
            example='Example: tags=["SPR","Portugal"].'
            if not isinstance(tags,list) or not 1<=len(tags)<=60:raise CopilotError('INVALID_TAGS',f'Supply 1 to {MAX_COMPARED_COUNTRIES} countries (tags or in-game names).',example)
            if any(not isinstance(t,str) or not t.strip() for t in tags):raise CopilotError('INVALID_TAGS','Every entry in tags must be a non-empty tag or in-game name.',example)
            chosen=[];missing=[];failure=None;repeats=0
            for t in tags:
                # One unknown country does not lose the others: the valid part is answered and the rest listed.
                try:found=self.resolve_country(intel,t,notes)
                except CopilotError as ex:
                    if ex.code not in ('COUNTRY_NOT_FOUND','INVALID_QUERY','INVALID_TAG'):raise
                    missing.append(t);failure=failure or ex;continue
                # "UK", "ENG" and "Britain" are one country: one row, and one of the twelve places.
                if found in chosen:repeats+=1
                else:chosen.append(found)
            if not chosen:raise failure
            if len(chosen)>MAX_COMPARED_COUNTRIES:raise CopilotError('INVALID_TAGS',f'{len(chosen)} different countries were named; at most {MAX_COMPARED_COUNTRIES} are compared in one call.',example)
            data={'comparison':[intel.metrics(t) for t in chosen]}
            # Metric rows hold the three building counts only; what they are is said once.
            if any('factories_owned' in row for row in data['comparison']):data['factories_owned_note']=FACTORIES_OWNED_NOTE
            if repeats:notes.append(f'{repeats} entr{"y" if repeats==1 else "ies"} in tags named a country already in the list; each country is compared once')
            if missing:data['not_found']=missing
        elif name=='hoi4_list_countries':data=self.list_countries(intel,args,limit)
        elif name=='hoi4_get_subjects':data=self.subjects(intel,tag,args,limit,notes)
        elif name=='hoi4_get_campaign_history':
            data = self.campaign_history(intel, tag, limit, debug)
            if data.get('note'):notes.append(data['note'])
        elif name in ('hoi4_get_production','hoi4_get_navy','hoi4_get_air_force','hoi4_get_research','hoi4_get_division_templates'):
            group={'hoi4_get_production':'production','hoi4_get_navy':'navy','hoi4_get_air_force':'air','hoi4_get_research':'research','hoi4_get_division_templates':'templates'}[name]
            data=intel.details(tag,[group],limit,production_include=args.get('include') if name=='hoi4_get_production' else None)
        elif name in ('hoi4_inspect_country_section','hoi4_search_save'):data=self.raw_section(name,intel,tag,args,limit)
        else:raise CopilotError('UNKNOWN_TOOL',f'Unknown tool: {name[:60]}','Start with hoi4_get_campaign_briefing; the tool list is in the tool catalog.')
        return data,meta

    def diagnostic(self,name,args,limit):
        """The three tools that need no parsed save; they run without the service lock."""
        if name=='hoi4_get_server_status':return self.status(short_paths=args.get('debug') is not True)
        if name=='hoi4_list_saves':return self.repository.listing(limit)
        lines=args.get('lines',80)
        if type(lines) is not int or not 1<=lines<=500:raise CopilotError('INVALID_LIMIT','lines must be from 1 to 500.','Pass lines as a whole number, or omit it.')
        return self.logs(lines)

    @staticmethod
    def cut_note(tool,args,limit):
        """What to do about cut lists: a higher limit is offered only when one is possible."""
        param=tool.param('limit')
        top=param.hi if param is not None and type(param.hi) is int else None
        lead='Some lists were cut (data.lists_cut): describe only the rows shown and do not generalise about the rest; '
        if args.get('budget_limited') is True:return lead+'the answer was shortened to fit the response budget, so ask a narrower question (one section, one country, a name filter) for the others.'
        if top is not None and limit<top:return lead+f'ask again with a higher limit (at most {top}) or a narrower request for the others.'
        return lead+('limit is already at its maximum, so ' if top is not None else '')+'ask a narrower question (one section, one country, a name filter) for the others.'

    def invoke(self,name,args=None):
        """One bounded request; structured failures and no reads that change settings."""
        start=time.perf_counter()
        args={} if args is None else args
        if not isinstance(args,dict):return CopilotError('INVALID_ARGUMENTS','Arguments must be a JSON object.','Pass the arguments as an object, e.g. {"tag":"FRA"}.').as_dict()
        notes=[]
        try:
            # The tool name and the arguments are checked before any file is read.
            tool=BY_NAME.get(name) if isinstance(name,str) else None
            if tool is None:raise CopilotError('UNKNOWN_TOOL',f'Unknown tool: {str(name)[:60]}','Start with hoi4_get_campaign_briefing; the tool list is in the tool catalog.')
            args=self.checked(tool,args)
            limit=args.get('limit',50)
            if type(limit) is not int or not 1<=limit<=200:raise CopilotError('INVALID_LIMIT','limit must be an integer from 1 to 200.','Pass limit as a whole number between 1 and 200, or omit it.')
            # Only reading the save and the game files can meet an unknown layout. A fault after that
            # (shaping the answer) is a server fault and is reported as one.
            try:
                # Every request walks the save folders once (one_scan), so it answers from one consistent list.
                if name in DIAGNOSTIC_TOOLS:
                    with self.repository.one_scan():data,meta=self.diagnostic(name,args,limit),None
                else:
                    with self._lock,self.repository.one_scan():
                        check_cancelled()   # a call that was abandoned while it waited for the lock does no work
                        data,meta=self.answer(name,args,limit,notes)
            except CopilotError:raise
            except OSError as ex:
                raise CopilotError('IO_ERROR',f'A file could not be read: {read_reason(ex)}'+(f' ({Path(str(ex.filename)).name})' if ex.filename else '')+'.','hoi4_get_server_status shows the folders in use; the MCP client may lack permission for one of them.') from ex
            except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,LookupError,RecursionError) as ex:
                raise CopilotError('UNRECOGNIZED_LAYOUT',f'{type(ex).__name__}: {str(ex)[:300]}','A value in the save or the game files was not in a form this tool can read. '+LAYOUT_HELP) from ex
            cut=cut_lists(data)
            if cut:
                data['lists_cut']=cut
                notes.append(self.cut_note(tool,args,limit))
            warnings=[]
            if meta and meta['age_seconds'] is None:warnings.append(dict(code='SAVE_TIME_IN_FUTURE',message="The save file's time lies ahead of this computer's clock, so its age is unknown and it may not be the newest save; compare the game date.",ahead_seconds=meta.get('time_ahead_seconds')))
            elif meta and meta['age_seconds']>self.config.stale_seconds:warnings.append(dict(code='STALE_SAVE',message=f'The save is older than {self.config.stale_seconds//60} minutes; it is not the live game.',age_seconds=meta['age_seconds']))
            if meta and self.config.game_dir is None:warnings.append(dict(code='GAME_FILES_NOT_FOUND',message='Game files were not found: names, rules and map data are unavailable (hoi4_get_server_status explains).'))
            # Only the installed game folder is read. A campaign played with mods can have other rules, names and borders.
            elif meta and meta.get('mod_count'):warnings.append(dict(code='MODS_NOT_READ',message=f"This save lists {meta['mod_count']} mod{'' if meta['mod_count']==1 else 's'}. Rules, names and the map are read from the installed game folder, not from mod files, so they can differ from this campaign.",mods=meta['mod_count']))
            result=dict(success=True,data=data,save=meta,warnings=warnings,notes=notes,elapsed_ms=round((time.perf_counter()-start)*1000,2),schema_version=SCHEMA_VERSION)
            # debug=true returns the uncompacted payload for maintainers.
            if args.get('debug') is True:return result
            out=compact(result);out['success']=True
            out.setdefault('data',{})   # a successful call always carries data, even when everything in it was empty
            return out
        except CopilotError as ex:return safe_error(ex)
        except Exception as ex:return CopilotError('INTERNAL_ERROR',f'{type(ex).__name__}: {str(ex)[:300]}',BUG_HELP).as_dict()
