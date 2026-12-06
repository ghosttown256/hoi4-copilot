from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
import os
import platform
from pathlib import Path
import re
import sys
import threading
import time

from . import SCHEMA_VERSION, __version__
from .clausewitz import Block
from .errors import CopilotError
from .intelligence import Intelligence, bounded, compare_snapshots, game_release, named_children
from .saves import Config, SaveRepository
from .serialize import compact
from . import actions
from difflib import SequenceMatcher


MAX_STATE_TERMS=12


def resolve_states(intel,terms):
    """State names (exact, partial, then fuzzy) or IDs → ids, the terms not found, and what was left out.

    Only the first 12 terms are looked at and a partial name keeps its first 4 matches;
    both cuts are returned so the caller can say so instead of looking complete."""
    known={int(k) for k,_ in named_children(intel.root.block('states')) if str(k).isdigit()}
    ids=[];missing=[];more=0
    for term in terms[:MAX_STATE_TERMS]:
        if term.isdigit():hits=[int(term)] if int(term) in known else []
        else:
            low=term.lower();named=[(sid,n) for sid,n in intel.names.items() if sid in known]
            exact=[sid for sid,n in named if n.lower()==low];partial=[sid for sid,n in named if low in n.lower()]
            hits=exact or partial[:4]
            if not exact:more+=max(0,len(partial)-4)
            if not hits:
                scored=sorted(((name_similarity(term,n),sid) for sid,n in named),reverse=True)[:1]
                hits=[sid for sc,sid in scored if sc>=0.75]
        if not hits:missing.append(term)
        ids.extend(h for h in hits if h not in ids)
    return ids,missing,dict(not_processed=terms[MAX_STATE_TERMS:],more_matches=more)


def left_out(data,left,omitted=0):
    """Additive markers for a state query that was cut."""
    if left['not_processed']:data['not_processed']=left['not_processed']
    if left['more_matches'] or omitted:data['more_matches']=left['more_matches']+omitted
    if left['not_processed'] or left['more_matches'] or omitted:data['query_note']=f'At most {MAX_STATE_TERMS} terms and states are answered per call, and a partial name keeps its first 4 matches; ask again for the rest.'


GAME_HELP='Tell the player: the game installation was not found. Set HOI4_GAME_DIR in the MCP client configuration to the game folder (the one that contains common/ and localisation/) and restart the client. Tools that read only the save still work.'
BUG_HELP='This is a fault in the server, not in the save or the request. Tell the player what went wrong.'

# Everyday English names for countries whose in-game name differs; used only when the tag exists in the save.
EVERYDAY_NAMES={
    'germany':('GER',),'nazi germany':('GER',),'the reich':('GER',),
    'britain':('ENG',),'great britain':('ENG',),'uk':('ENG',),'u.k.':('ENG',),'united kingdom':('ENG',),'england':('ENG',),'the british':('ENG',),
    'france':('FRA',),'usa':('USA',),'us':('USA',),'u.s.':('USA',),'america':('USA',),'united states':('USA',),
    'ussr':('SOV',),'soviet':('SOV',),'soviets':('SOV',),'soviet union':('SOV',),'russia':('SOV','RUS'),
    'italy':('ITA',),'japan':('JAP',),'china':('CHI','PRC'),'spain':('SPR','SPA'),
    'portugal':('POR',),'holland':('HOL',),'netherlands':('HOL',),'the netherlands':('HOL',),'belgium':('BEL',),
    'poland':('POL',),'sweden':('SWE',),'norway':('NOR',),'denmark':('DEN',),'finland':('FIN',),
    'turkey':('TUR',),'greece':('GRE',),'yugoslavia':('YUG',),'hungary':('HUN',),
    'romania':('ROM',),'bulgaria':('BUL',),'czechoslovakia':('CZE',),'austria':('AUS',),
    'switzerland':('SWI',),'canada':('CAN',),'australia':('AST',),'india':('RAJ',),'south africa':('SAF',),
    'new zealand':('NZL',),'brazil':('BRA',),'mexico':('MEX',),'argentina':('ARG',),'ireland':('IRE',),'egypt':('EGY',),
    'iran':('PER',),'persia':('PER',),'iraq':('IRQ',),'ethiopia':('ETH',),'manchukuo':('MAN',),'mongolia':('MON',),'vichy':('VIC',),'vichy france':('VIC',),
}


def cut_lists(data,path='',out=None,cap=20):
    """Every list in an answer that holds fewer rows than exist: path, rows shown, rows in all."""
    out=[] if out is None else out
    if isinstance(data,dict):
        if data.get('truncated') is True and isinstance(data.get('total'),int):
            items=data.get('items')
            shown=data.get('returned',len(items) if isinstance(items,list) else None)
            if shown is not None and shown<data['total']:
                same=next((x for x in out if x['path']==(path or '.')),None)
                if same:same['lists']=same.get('lists',1)+1   # the same list inside several rows: counted once
                elif len(out)<cap:out.append(dict(path=path or '.',returned=shown,total=data['total']))
        for k,v in data.items():
            if k!='lists_cut':cut_lists(v,f'{path}.{k}' if path else str(k),out,cap)
    elif isinstance(data,list):
        for v in data:cut_lists(v,path+'[*]',out,cap)
    return out


def name_similarity(query,name):
    q,n=query.lower(),name.lower()
    whole=SequenceMatcher(None,q,n).ratio()
    words=n.split()
    per=[max((SequenceMatcher(None,w,x).ratio() for x in words),default=0) for w in q.split()]
    return max(whole,sum(per)/len(per) if per else 0)
from .gamefiles import KINDS, game_data, state_names
from .geography import map_data


LOG_LINE_CHARS=500


class Service:
    def __init__(self, config=None):
        self.config=config or Config.from_env()
        self.repository=SaveRepository(self.config)
        self._intel=OrderedDict()
        self._lock=threading.RLock()

    def intel(self,name=None):
        snapshot=self.repository.load(name)
        key=(str(snapshot.path),snapshot.fingerprint)
        if key not in self._intel:
            self._intel[key]=Intelligence(snapshot,state_names(self.config.game_dir));self._intel[key].game=game_data(self.config.game_dir);self._intel[key].map=map_data(self.config.game_dir)
        self._intel.move_to_end(key)
        # Follow the repository's eviction so no parsed save outlives its snapshot (two retained at most).
        for old in [k for k in self._intel if k!=key and k not in self.repository._cache]:del self._intel[old]
        while len(self._intel)>2:self._intel.popitem(last=False)
        return self._intel[key]

    @staticmethod
    def resolve_country(intel,text,notes=None):
        """A tag, an in-game country name (typos tolerated) or an everyday name, to the tag in this save."""
        if not isinstance(text,str) or not 2<=len(text.strip())<=60:raise CopilotError('INVALID_QUERY','Use a country tag or in-game name of 2–60 characters.','Pass a tag such as "FRA" or an in-game name such as "Free France"; hoi4_list_countries(query="name") finds tags.')
        text=text.strip()
        countries=dict(named_children(intel.root.block('countries')))
        if text.upper() in countries:return text.upper()
        def found(tag):
            if notes is not None:
                label=intel.country_name(tag)
                notes.append(f'"{text}" was read as {tag}'+(f' ({label})' if label else ''))
            return tag
        names=[(k,intel.country_name(k)) for k in countries]
        exact=[k for k,n in names if n and n.lower()==text.lower()]
        if len(exact)==1:return found(exact[0])
        for tag in EVERYDAY_NAMES.get(text.lower(),()):
            if tag in countries:return found(tag)
        scored=sorted(((name_similarity(text,n),k) for k,n in names if n),reverse=True)
        if scored and scored[0][0]>=0.75 and (len(scored)==1 or scored[0][0]-scored[1][0]>=0.05):return found(scored[0][1])
        label=dict(names);close=[f'{k} ({label[k]})' for sc,k in scored[:3] if sc>=0.5]
        raise CopilotError('COUNTRY_NOT_FOUND',f'No single country matches "{text[:60]}" in the selected save.',('Closest: '+', '.join(close)+'. ' if close else '')+'Use hoi4_list_countries(query="name") to find the tag.',candidates=close)

    def country_arg(self,intel,value,notes):
        """A country argument: empty stays empty (the saved player); a tag or name becomes the tag."""
        if value is None or value=='':return ''
        if not isinstance(value,str):raise CopilotError('INVALID_TAG','A country must be text: a tag or an in-game name.','Pass a tag such as "FRA" or a name such as "Free France", or omit it for the player.')
        if not value.strip():return ''
        try:return self.resolve_country(intel,value,notes)
        except CopilotError as ex:
            if ex.code=='INVALID_QUERY':raise CopilotError('INVALID_TAG','Use a country tag (three characters, including dynamic tags such as D01) or an in-game name; omit it to use the saved player.','hoi4_list_countries(query="name") finds tags.') from ex
            raise

    @staticmethod
    def overview(intel,tag):
        """The cheap default answer for a country: key numbers and where to look next."""
        actual,c=intel.country(tag);politics=intel.politics(c);focus=intel.focus(c)
        numbers=intel.metrics(actual);numbers.pop('tag',None)
        return dict(tag=actual,name=intel.country_name(actual),overview=dict(ruling_party=politics.get('ruling_party'),current_focus=focus.get('current'),at_war=bool(intel.enemies_of(actual)),**numbers),sections_available=sorted(intel.GROUPS),hint='Overview only. Pass fields=[...] with names from sections_available for detail, or fields=["all"] for every section (large).')

    def lookup(self,args,limit,notes):
        """Game-rule lookup. It reads the installed game files; a readable save only adds the player's own progress."""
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
        if kind=='doctrine' and args.get('match')!='text':
            # One search over the three doctrine kinds; subdoctrines (the usual question) first.
            parts=[gd.lookup(k,query,cap,category=category) for k in ('subdoctrine','grand_doctrine','doctrine_track')]
            total=sum(x['total'] for x in parts);items=[row for x in parts for row in x['items']][:cap]
            data=dict(query=parts[0]['query'],kind=kind,total=total,truncated=total>len(items),detail='; '.join(dict.fromkeys(x['detail'] for x in parts if x['items'])) or parts[0]['detail'],items=items)
            if parts[0].get('skipped_game_files'):data['skipped_game_files']=parts[0]['skipped_game_files']
        elif args.get('match')=='text':data=gd.search_text('any' if kind=='doctrine' else kind,query,cap,category=category)
        else:data=gd.lookup(kind,query,cap,offset=offset,category=category)
        if category:data['category_filter']=category
        if not data['total']:data['match']='nothing matched; try a shorter fragment, the English in-game name, or another kind (kind="define" for engine constants)'
        intel=meta=None
        try:intel=self.intel(args.get('save_name'));meta=intel.snapshot.provenance()
        except CopilotError as ex:notes.append(f'no readable save ({ex.code}), so the hits are not marked with the player\'s own progress')
        if intel is not None:
            actual,c=intel.country(self.country_arg(intel,args.get('tag',''),notes))
            done={x.get('focus') if isinstance(x,dict) else x for x in intel.focus(c)['completed']}
            for row in data['items']:
                if row['kind']=='focus':row['completed_by_player']=row['key'] in done
                elif row['kind']=='character':
                    where=intel.character_whereabouts(row['key'])
                    if where:row['in_save']=where[0] if len(where)==1 else where
                    else:row['in_save_note']='Not in this save: no country has recruited this character.'
                elif row['kind']=='technology':
                    have=intel.trigger_context(actual,c).get('techs')
                    if have is not None:
                        row['researched_by_player']=row['key'] in have
                        if row.get('prerequisite_techs'):row['prerequisites_researched']=[t for t in row['prerequisite_techs'] if t in have]
                    # Years ahead of the tech's start year on the save date (in game: "4.99 years ahead of time", a longer research time).
                    y=re.match(r'(\d+)\.(\d+)\.(\d+)',str(intel.root.get('date') or ''))
                    if y and isinstance(row.get('start_year'),(int,float)) and not row.get('researched_by_player'):
                        ahead=row['start_year']-(int(y.group(1))+(int(y.group(2))-1)/12+(int(y.group(3))-1)/365)
                        if ahead>0:row['years_ahead_at_save']=round(ahead,2)
                elif row['kind']=='adjacency_rule' and row.get('required_provinces'):
                    try:
                        m=intel.require_map();ctrl=intel.province_controllers()
                        row['controlled_now']=[dict(province=p,state=intel.state_label(m.state_of.get(p)) if m.state_of.get(p) else None,controller=ctrl.get(p),controller_name=intel.country_name(ctrl.get(p)) if ctrl.get(p) else None) for p in row['required_provinces']]
                        st=next((s for s in intel.strait_statuses(actual) if s['key']==row['key']),None)
                        if st:row['status_for_player']={k:st[k] for k in ('status','army','navy','submarine','trade')}
                    except CopilotError:pass
                elif row['kind'] in ('grand_doctrine','subdoctrine'):
                    g_,s_,r_=intel.doctrine_state(c,actual)
                    row['active_for_player']=row['key'] in (g_ if row['kind']=='grand_doctrine' else s_)
                    if row['key'] in r_:row['rewards_unlocked']=r_[row['key']]
        data['game_dir']=str(self.config.game_dir)
        data['note']='Definitions are the installed game rules (version may differ from an old save). Triggers are raw; compare them with save values yourself. ROOT = the country, FROM = the target state in state-targeted decisions.'
        return data,meta

    def status(self):
        settings=self.config.data_dir/'settings.txt'
        save_setting=None
        if settings.is_file():
            try:
                with settings.open('rb') as handle:
                    raw=handle.read(256*1024).decode('utf-8-sig',errors='replace')
                match=re.search(r'^\s*save_as_binary\s*=\s*(yes|no)\b',raw,re.MULTILINE)
                save_setting=match.group(1) if match else 'not explicitly set'
            except OSError:save_setting='not readable'
        return dict(server='hoi4-copilot',version=__version__,python=sys.version.split()[0],python_executable=sys.executable,machine=platform.machine(),system=platform.system(),data_dir=str(self.config.data_dir),save_dirs=self.repository.save_dir_status(),save_as_binary=save_setting,game_runtime='HOI4 may run as x86_64 under Rosetta independently of this native Python process; no process attachment is used' if platform.system()=='Darwin' else 'Read-only file access; no process attachment is used',capabilities=dict(read_only=True,writes=False,screenshot=False,game_control=False,binary_decoder=False,text_saves=True,zip_text_saves=True),cache=dict(loads=self.repository.loads,hits=self.repository.hits,retained_snapshots=len(self.repository._cache)),game_dir=str(self.config.game_dir) if self.config.game_dir else None,state_names_loaded=len(state_names(self.config.game_dir)),game_files=dict(found=self.config.game_dir is not None,skipped=game_data(self.config.game_dir).skipped_report() if self.config.game_dir is not None and game_data(self.config.game_dir) is not None else None,note=None if self.config.game_dir is not None else 'Not found: names, rules, map and decision data are unavailable. The player sets HOI4_GAME_DIR in the MCP client configuration to the game folder (the one that contains common/ and localisation/).'),tools=dict(environment=['HOI4_TOOLS','HOI4_MAX_RESPONSE_CHARS','HOI4_STRUCTURED_CONTENT','HOI4_DATA_DIR','HOI4_SAVE_DIRS','HOI4_GAME_DIR']),schema_version=SCHEMA_VERSION,settings_modified=False)

    def logs(self,lines=80):
        result={}
        for filename in ('game.log','system.log','error.log'):
            path=self.config.data_dir/'logs'/filename
            try:
                if not path.is_file():
                    result[filename]={'available':False};continue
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
            except OSError as ex:result[filename]=dict(available=False,error=str(ex))
        return result

    def invoke(self,name,args=None):
        """One bounded request; structured failures and no reads that change settings."""
        start=time.perf_counter()
        args={} if args is None else args
        if not isinstance(args,dict):return CopilotError('INVALID_ARGUMENTS','Arguments must be a JSON object.','Pass the arguments as an object, e.g. {"tag":"FRA"}.').as_dict()
        notes=[]
        with self._lock:
            try:
                limit=args.get('limit',50)
                if type(limit) is not int or not 1<=limit<=200:raise CopilotError('INVALID_LIMIT','limit must be an integer from 1 to 200.','Pass limit as a whole number between 1 and 200, or omit it.')
                if name=='hoi4_get_server_status':data=self.status();meta=None
                elif name=='hoi4_list_saves':data=self.repository.listing(limit);meta=None
                elif name=='hoi4_read_logs':
                    lines=args.get('lines',80)
                    if type(lines) is not int or not 1<=lines<=500:raise CopilotError('INVALID_LIMIT','lines must be from 1 to 500.','Pass lines as a whole number, or omit it.')
                    data=self.logs(lines);meta=None
                elif name=='hoi4_lookup_game_data':data,meta=self.lookup(args,limit,notes)
                else:
                    intel=self.intel(args.get('save_name'));snap=intel.snapshot;meta=snap.provenance()
                    tag=self.country_arg(intel,args.get('tag',''),notes)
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
                            data=intel.details(tag,fields,limit,debug=args.get('debug') is True)
                            if summary:data['overview']=self.overview(intel,tag)['overview']
                    elif name=='hoi4_get_campaign_briefing':
                        data=intel.briefing(tag,min(limit,20))
                        sections=data.pop('sections')
                        terr=intel.territory(*intel.country(tag),5)
                        data['territory']=dict(non_core_owned_count=terr['non_core_owned_count'],top_non_core=[f"{s.get('name') or s['id']}" for s in terr['non_core_owned']['items']],core_decisions=[dict(name=o['name'],ready_states=sum(1 for s in o['states'] if s['ready']=='yes'),max_now=o.get('max_now')) for o in (terr.get('core_decisions') or [])])
                        data['summary']=dict(research=sections['research'],factory_summary=sections['production']['factory_summary'],division_template_distribution=sections['army']['fielded_by_template_id'],training=sections['army']['divisions_in_training'],aircraft_total=sections['air']['aircraft_total'])
                        war=intel.wars(tag)
                        if war['at_war']:
                            ps=war['wars'][0]['player_summary']
                            quiet=ps.get('enemies_without_casualties') or []   # enemies with no recorded casualties are still enemies
                            data['war_summary']=dict(war=war['wars'][0]['name'],enemies=len(ps['enemies'])+len(quiet),enemies_capitulated=sum(1 for x in ps['enemies'] if x.get('capitulated'))+sum(1 for t in quiet if intel._country_war_facts(t).get('capitulated')),casualties_inflicted=ps['total_casualties_inflicted'],casualties_suffered=ps['total_casualties_suffered'],kill_ratio=ps['kill_ratio'],details='hoi4_get_wars / hoi4_get_army_theatres')
                            for relation,key in (('subject','subjects_not_in_war'),('faction_member','faction_members_not_in_war')):
                                data['war_summary'][key]=[f"{x.get('name') or x['tag']} ({x['tag']})"+(' partial' if x['in_war']=='partial' else '') for x in ps['allies_not_in_war'] if x['relation']==relation]
                        if args.get('previous_save'):
                            data['change_since_previous']=compare_snapshots(self.repository.load(args['previous_save']),snap,tag)
                    elif name=='hoi4_get_wars':
                        data=intel.wars(tag)
                        from .peace import conference_summary
                        pc=conference_summary(intel,data.get('player'))
                        if pc:data['peace_conference']=pc
                    elif name=='hoi4_get_logistics':
                        query=args.get('states') or ''
                        if not isinstance(query,str) or len(query)>200:raise CopilotError('INVALID_QUERY','states must be state names or IDs separated by commas.','Example: states="Suez, Cairo".')
                        ids,missing,left=resolve_states(intel,[t.strip() for t in query.split(',') if t.strip()])
                        data=intel.supply_network(tag,ids,min(limit,20))
                        if missing:data['not_found']=missing
                        left_out(data,left)
                    elif name=='hoi4_get_resources':
                        res=args.get('resource') or ''
                        if not isinstance(res,str) or len(res)>30:raise CopilotError('INVALID_QUERY','resource must be one name such as steel.','Omit resource for the whole ledger.')
                        data=intel.resources(tag,res.strip().lower(),min(limit,30))
                        if res.strip() and not data.get('resources'):data['match']=f'no resource named "{res.strip()[:30]}" in this country\'s ledger; omit resource to list them all'
                    elif name=='hoi4_get_sea_control':
                        region=args.get('region','')
                        if not isinstance(region,str) or len(region)>200:raise CopilotError('INVALID_QUERY','region must be a short name, id or comma-separated list.','Example: region="Western Mediterranean".')
                        actual,_=intel.country(tag);data=intel.sea_control(actual,region,min(limit,30))
                        if region and not data['regions'] and data.get('layout_present',True):data['match']='no strategic region matched; use names as shown in the game (e.g. "Western Mediterranean")'
                    elif name=='hoi4_get_states':
                        query=args.get('query') or '';holder=(args.get('controlled_by') or '').strip()
                        if not isinstance(query,str) or len(query)>200:raise CopilotError('INVALID_QUERY','query must be state names or IDs separated by commas (max 200 characters).','Example: query="Suez, Cairo, Malta".')
                        terms=[t.strip() for t in query.split(',') if t.strip()]
                        free=args.get('free_slots') is True
                        if not terms and not holder and not free:raise CopilotError('MISSING_ARGUMENT','Give query (state names or IDs, comma-separated), controlled_by (country tag or name) or free_slots=true.','Examples: hoi4_get_states(query="Suez, Cairo"); hoi4_get_states(free_slots=true); hoi4_get_states(controlled_by="Italy").')
                        ids,missing,left=resolve_states(intel,terms)
                        data=intel.states(tag,ids[:MAX_STATE_TERMS],self.resolve_country(intel,holder,notes) if holder else '',free,limit)
                        if data.get('states') and intel.root.block('peace_conference') is not None:
                            from .peace import state_prices
                            for row,sid in zip(data['states'],ids[:MAX_STATE_TERMS]):
                                p=state_prices(intel,sid,data['player'])
                                if p:row['peace_conference']=p
                        if missing:data['not_found']=missing
                        left_out(data,left,max(0,len(ids)-MAX_STATE_TERMS))
                    elif name=='hoi4_get_borders':
                        target=(args.get('target') or '').strip()
                        data=intel.borders(tag,self.resolve_country(intel,target,notes) if target else '')
                    elif name=='hoi4_get_available_actions':
                        if intel.game is None:raise CopilotError('GAME_FILES_UNAVAILABLE','The HOI4 installation was not found, so decisions and focuses cannot be evaluated.',GAME_HELP)
                        include=args.get('include','all');category=args.get('category','')
                        if include not in ('all','decisions','focuses','laws'):raise CopilotError('INVALID_INCLUDE','include must be all, decisions, focuses or laws.','Omit include for all.')
                        if not isinstance(category,str) or len(category)>100:raise CopilotError('INVALID_QUERY','category must be a short text filter.','Example: category="civil war".')
                        category=category.strip()
                        actual,c=intel.country(tag);data=dict(tag=actual)
                        if include in ('all','decisions'):
                            data['decisions']=actions.decisions(intel,actual,c,category,min(limit,80))
                            if category and not data['decisions'].get('decisions_total'):data['match']=f'no decision category matched "{category}"; omit category to list them all'
                        # With both lists in one answer the focuses are capped at 12; limit can lower that, include="focuses" raises it to 30.
                        if include in ('all','focuses'):data['focuses']=actions.focuses(intel,actual,c,min(limit,30) if include=='focuses' else min(limit,12))
                        if include in ('all','laws'):
                            laws=intel.laws_available(actual,c)
                            if laws:data['laws']=laws
                        data['legend']='ready: yes = every understood requirement met; no = see failed; unknown = some requirement the evaluator cannot check (check in-game). Rules come from the installed game; installed DLC counts as owned. failed_total / unknown_total count requirements beyond the ones listed; not_evaluated names rule keys the server does not check; visible "unknown" means the decision may not be shown in game. flags = the saved value of each country flag a rule tests ("not set" when the country does not have it); variables likewise. not_visible_yet (only when category is given) = decisions of that category the game does not show yet, with the visibility rule that fails. leads_to on a focus = the focuses it is a prerequisite of, with what they give in brackets.'
                    elif name=='hoi4_get_army_theatres':data=intel.army_theatres(tag)
                    elif name=='hoi4_compare_saves':
                        if not args.get('before_save'):raise CopilotError('MISSING_ARGUMENT','before_save is required; save_name selects the after snapshot.','Take the earlier save id from hoi4_list_saves.')
                        data=compare_snapshots(self.repository.load(args['before_save']),snap,tag)
                    elif name=='hoi4_compare_countries':
                        tags=args.get('tags')
                        if not isinstance(tags,list) or not 1<=len(tags)<=12:raise CopilotError('INVALID_TAGS','Supply 1 to 12 countries (tags or in-game names).','Example: tags=["SPR","Portugal"].')
                        if any(not isinstance(t,str) or not t.strip() for t in tags):raise CopilotError('INVALID_TAGS','Every entry in tags must be a non-empty tag or in-game name.','Example: tags=["SPR","Portugal"].')
                        rows=[];missing=[];failure=None
                        for t in tags:
                            # One unknown country does not lose the others: the valid part is answered and the rest listed.
                            try:rows.append(intel.metrics(self.resolve_country(intel,t,notes)))
                            except CopilotError as ex:
                                if ex.code not in ('COUNTRY_NOT_FOUND','INVALID_QUERY','INVALID_TAG'):raise
                                missing.append(t);failure=failure or ex
                        if not rows:raise failure
                        data={'comparison':rows}
                        if missing:data['not_found']=missing
                    elif name=='hoi4_list_countries':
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
                        note=None;missing_terms=[]
                        if query:
                            if ',' in query:
                                terms=list(dict.fromkeys(t.strip() for t in query.split(',') if t.strip()))[:50]
                                picked=[];seen_tags=set()
                                for term in terms:
                                    hits=[r for r in rows if r['tag'].lower()==term]
                                    if not hits:hits=[r for r in rows if term in r['tag'].lower() or term in (r['name'] or '').lower() or term in (r['cosmetic_tag'] or '').lower()]
                                    if hits:
                                        for r in hits:
                                            if r['tag'] not in seen_tags:seen_tags.add(r['tag']);picked.append(r)
                                    else:missing_terms.append(term)
                                rows=picked
                                if missing_terms and not rows:note='no exact or close match'
                            else:
                                exact=[r for r in rows if query in r['tag'].lower() or query in (r['name'] or '').lower() or query in (r['cosmetic_tag'] or '').lower()]
                                if exact:rows=exact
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
                    elif name=='hoi4_get_subjects':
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
                        if not wanted:data_hint='Compact rows. Pass subject (tag or name) for that subject\'s full politics, logistics, focus and army.'
                        data=dict(overlord=actual,subjects=bounded(subjects,limit),subject_count=len(relationships))
                        if not wanted:data['hint']=data_hint
                        data['subjects']['total']=len(relationships);data['subjects']['truncated']=len(relationships)>limit
                        data['overlord_at_war']=bool(enemies)
                        if enemies:
                            # Across all subjects, also those beyond `limit`.
                            data['not_in_overlord_war']=[dict(tag=s['subject'],name=s.get('name'),in_overlord_war=s['war']['in_overlord_war'],fielded_divisions=intel._country_war_facts(s['subject']).get('fielded_divisions')) for s in relationships if s['war']['in_overlord_war']!='yes']
                            data['war_note']="in_overlord_war compares each subject's saved wars with the overlord's enemies: yes = all, partial = some, no = none. The save does not record why a subject is outside or whether a call to arms is possible; check the diplomacy screen in-game."
                    elif name=='hoi4_get_campaign_history':
                        entries=[]
                        for sid,_,_ in self.repository.files()[:min(limit,8)]:
                            try:
                                historic=self.intel(sid)
                                if historic.root.get('game_unique_id')!=snap.root.get('game_unique_id') or historic.root.get('player')!=snap.root.get('player') or game_release(historic.root.get('version'))!=game_release(snap.root.get('version')):
                                    entries.append(dict(save_id=sid,skipped='different campaign/player/version'));continue
                                entries.append(dict(save=historic.snapshot.provenance(),metrics=historic.metrics(tag)))
                            except CopilotError as ex:entries.append(dict(save_id=sid,error=ex.as_dict()['error']))
                        data=dict(items=entries,order='file modification descending, not guaranteed game chronology',max_snapshots=8)
                    elif name in ('hoi4_get_production','hoi4_get_navy','hoi4_get_air_force','hoi4_get_research','hoi4_get_division_templates'):
                        group={'hoi4_get_production':'production','hoi4_get_navy':'navy','hoi4_get_air_force':'air','hoi4_get_research':'research','hoi4_get_division_templates':'templates'}[name]
                        data=intel.details(tag,[group],limit,production_include=args.get('include') if name=='hoi4_get_production' else None)
                    elif name in ('hoi4_inspect_country_section','hoi4_search_save'):
                        actual,c=intel.country(tag);section=args.get('section','')
                        if isinstance(section,str):section=section.strip()
                        if name=='hoi4_inspect_country_section' and section in ('?','list','*'):
                            # Return a list of the country's blocks without raising an error.
                            blocks=sorted({x.key for x in c.entries() if x.key is not None and isinstance(x.value,Block)})
                            data=dict(tag=actual,sections=blocks,sections_count=len(blocks),note='Exact direct block names of this country; pass one as section.')
                        else:
                            if not isinstance(section,str) or not re.fullmatch(r'[A-Za-z0-9_]+',section):raise CopilotError('INVALID_SECTION','section must be an exact direct country block name.','Use letters, digits and underscores only, e.g. "production"; an unknown name lists the available blocks.')
                            selected=c.block(section)
                            if selected is None:
                                blocks=sorted({x.key for x in c.entries() if x.key is not None and isinstance(x.value,Block)})
                                same=[b for b in blocks if b.lower()==section.lower()]
                                if len(same)==1:section=same[0];selected=c.block(section)
                                else:raise CopilotError('SECTION_NOT_FOUND',f'{section} is not a direct block of {actual}.','Available blocks: '+', '.join(blocks[:80])+('…' if len(blocks)>80 else '')+'. For structured data use hoi4_get_country_details(fields=[...]).',valid=blocks[:80])
                            offset=args.get('offset',0);size=selected.end-selected.start
                            if type(offset) is not int or not 0<=offset<=size:raise CopilotError('INVALID_OFFSET',f'offset must be a whole number from 0 to {size} for this section.','Start at 0 and continue with next_offset from the previous page.')
                            if name=='hoi4_inspect_country_section':
                                page=args.get('page_chars',8000)
                                if type(page) is not int or not 1000<=page<=8000:page=8000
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
                    else:raise CopilotError('UNKNOWN_TOOL',f'Unknown tool: {name}','Start with hoi4_get_campaign_briefing; the tool list is in the tool catalog.')
                cut=cut_lists(data)
                if cut:
                    data['lists_cut']=cut
                    notes.append('Some lists were cut (data.lists_cut): describe only the rows shown and do not generalise about the rest; ask again with a higher limit or a narrower request for the others.')
                warnings=[]
                if meta and meta['age_seconds']>self.config.stale_seconds:warnings.append(dict(code='STALE_SAVE',message='The save is older than the configured freshness threshold; it is not the live game.',age_seconds=meta['age_seconds']))
                if meta and self.config.game_dir is None:warnings.append(dict(code='GAME_FILES_NOT_FOUND',message='Game files were not found: names, rules and map data are unavailable (hoi4_get_server_status explains).'))
                result=dict(success=True,data=data,save=meta,warnings=warnings,notes=notes,elapsed_ms=round((time.perf_counter()-start)*1000,2),schema_version=SCHEMA_VERSION)
                # debug=true returns the uncompacted payload for maintainers.
                if args.get('debug') is True:return result
                out=compact(result);out['success']=True
                out.setdefault('data',{})   # a successful call always carries data, even when everything in it was empty
                return out
            except CopilotError as ex:return ex.as_dict()
            except (ValueError,TypeError,KeyError,AttributeError) as ex:return CopilotError('UNRECOGNIZED_LAYOUT',str(ex),'Use a targeted raw section and report the game version; unknown data is not replaced with invented numbers.').as_dict()
            except OSError as ex:return CopilotError('IO_ERROR',str(ex),'A file could not be read. hoi4_get_server_status shows the paths in use; the MCP client may lack permission for the folder.').as_dict()
            except (ArithmeticError,LookupError,RecursionError) as ex:return CopilotError('UNRECOGNIZED_LAYOUT',f'{type(ex).__name__}: {ex}','A value in the save was not in a form this tool can calculate with. Use a targeted raw section and report the game version; unknown data is not replaced with invented numbers.').as_dict()
            except Exception as ex:return CopilotError('INTERNAL_ERROR',f'{type(ex).__name__}: {str(ex)[:300]}',BUG_HELP).as_dict()
