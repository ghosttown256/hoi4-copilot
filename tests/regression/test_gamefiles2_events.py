"""Event chains, focus rewards and text search as hoi4_lookup_game_data reads them from the game files:
who sends an event and to whom, what a row names, and what one lookup leaves in memory."""
import gc
import tracemalloc

from hoi4_copilot.gamefiles import GameData

from _builders_gamefiles2 import ask, data_of, lookup, make_game, service_of

ROOT = 'ROOT (the country running it)'


def event(i, body='option = { name = my.%d.a }'):
    return f'country_event = {{ id = my.{i} title = my.{i}.t is_triggered_only = yes {body % i if "%d" in body else body} }}\n'


# finding gamefiles2-06
def test_random_list_weights_are_not_named_as_states(tmp_path):
    gamble = 'random_list = { 50 = { add_political_power = 25 } 50 = { add_stability = 0.05 } }'
    gd = data_of(tmp_path, {
        'events/e.txt': 'add_namespace = my\n' + event(1, 'option = { name = my.1.a ' + gamble + ' }')
                        + event(6, 'option = { name = my.6.a 64 = { add_manpower = 1000 } }'),
        'common/national_focus/f.txt': 'focus_tree = { id = t focus = { id = MY_gamble cost = 10 completion_reward = { ' + gamble + ' } } }\n',
    }, {'STATE_50': 'Wurttemberg', 'STATE_64': 'Brandenburg'})
    assert gd.lookup('event', 'my.6')['items'][0]['state_names'] == {'64': 'Brandenburg'}
    for kind, key in (('event', 'my.1'), ('focus', 'MY_gamble')):
        row = gd.lookup(kind, key)['items'][0]
        assert 'random_list' in row['definition'] and 'state_names' not in row, kind


# finding gamefiles2-07
def test_an_event_sent_from_a_chance_branch_or_an_effect_block_goes_to_the_country_itself(tmp_path):
    gd = data_of(tmp_path, {
        'events/e.txt': 'add_namespace = my\n'
                        + event(1, 'option = { name = my.1.a random_list = { 50 = { country_event = { id = my.2 days = 3 } } 50 = { add_stability = 0.05 } } }')
                        + event(6, 'option = { name = my.6.a GER = { country_event = { id = my.8 } } }')
                        + ''.join(event(i) for i in (2, 3, 7, 8)),
        'common/decisions/d.txt': 'cat = { timed_mission = { days_mission_timeout = 30 timeout_effect = { country_event = { id = my.3 } } '
                                  'complete_effect = { country_event = { id = my.7 } } } }\n',
    })
    senders = gd.event_senders()
    assert senders['my.7'] == [dict(kind='decision', key='timed_mission', sent_to=ROOT)]
    assert senders['my.8'][0]['sent_to'] == 'GER'                                   # a real scope still counts
    assert senders['my.2'] == [dict(kind='event', key='my.1', sent_to=ROOT, option='my.1.a', conditional=True, delay='3 days')]
    assert senders['my.3'] == [dict(kind='decision', key='timed_mission', sent_to=ROOT)]
    assert gd.lookup('event', 'my.1')['items'][0]['sends'][0]['sent_to'] == ROOT
    assert all(s['sent_to'] == ROOT for s in gd.lookup('decision', 'timed_mission')['items'][0]['sends_events'])


# finding gamefiles2-08
def test_senders_in_ideas_technologies_and_on_action_lists_are_found(tmp_path):
    gd = data_of(tmp_path, {
        'events/e.txt': 'add_namespace = my\n' + ''.join(event(i) for i in (3, 4, 5, 6, 9)),
        'common/ideas/i.txt': 'ideas = { country = { trigger_idea = { on_add = { country_event = { id = my.4 } } modifier = { stability_factor = 0.1 } } } }\n',
        'common/technologies/t.txt': 'technologies = { tech_a = { research_cost = 1 on_research_complete = { country_event = { id = my.6 } } } }\n',
        'common/on_actions/o.txt': 'on_actions = {\n on_startup = { random_events = { 100 = my.5 50 = 0 } }\n on_daily = { effect = { country_event = { id = my.3 } } }\n}\n',
    })
    sent_by = lambda eid: [(s['kind'], s['key']) for s in gd.lookup('event', eid)['items'][0].get('sent_by', [])]
    assert sent_by('my.3') == [('game_definition', 'on_daily')]
    assert sent_by('my.4') == [('idea', 'trigger_idea')]
    assert sent_by('my.6') == [('technology', 'tech_a')]
    assert sent_by('my.5') == [('game_definition', 'on_startup')]
    assert gd.event_senders()['my.5'][0]['conditional'] is True and '0' not in gd.event_senders()
    # No sender found is "not found where this tool looks", never "nothing sends it".
    row = gd.lookup('event', 'my.9')['items'][0]
    assert 'sent_by' not in row and 'other senders may exist' in row['sent_by_note']


def many_events(game, files=3, per_file=400):
    """About 1.6 MB of events with three options each; the size in characters."""
    size = 0
    for n in range(files):
        text = f'add_namespace = t{n}\n'
        for i in range(per_file):
            options = ''.join(
                f'\toption = {{\n\t\tname = t{n}.{i}.{o}\n\t\tadd_political_power = {50 + o}\n'
                f'\t\tif = {{ limit = {{ has_government = fascism num_of_factories > {30 + o} }}\n\t\t\tadd_stability = 0.05\n'
                f'\t\t\tevery_other_country = {{ limit = {{ is_neighbor_of = ROOT }} add_opinion_modifier = {{ target = ROOT modifier = opinion_{o} }} }}\n\t\t}}\n'
                f'\t\tcountry_event = {{ id = t{n}.{i + 1} days = {o + 1} }}\n\t}}\n' for o in range(3))
            text += f'country_event = {{\n\tid = t{n}.{i}\n\ttitle = t{n}.{i}.t\n\tis_triggered_only = yes\n{options}}}\n'
        (game / 'events').mkdir(exist_ok=True)
        (game / 'events' / f'ev_{n}.txt').write_text(text, encoding='utf-8')
        size += len(text)
    return size


def parsed_options(gd):
    """Option blocks of indexed events whose parse tree is being kept."""
    return sum(1 for rec in gd.index()['event'].values() for e in (rec['block']._entries or [])
               if e.key == 'option' and e.value._entries is not None)


# finding gamefiles2-09
def test_looking_up_one_small_decision_does_not_read_or_keep_the_whole_game(tmp_path):
    game = make_game(tmp_path, {'common/decisions/d.txt': 'cat = { one_dec = { cost = 10 complete_effect = { add_stability = 0.1 } } }\n'})
    script_chars = many_events(game)
    gd = GameData(game)
    gd.lookup('focus', 'nothing_here')                    # everything a names-only lookup needs
    gc.collect()
    tracemalloc.start()
    try:
        before = tracemalloc.get_traced_memory()[0]
        answer = gd.lookup('any', 'one_dec')
        gc.collect()
        retained = tracemalloc.get_traced_memory()[0] - before
    finally:
        tracemalloc.stop()
    row = answer['items'][0]
    assert row['definition'] == 'cost = 10 complete_effect = { add_stability = 0.1 }' and 'sends_events' not in row
    assert parsed_options(gd) == 0
    assert retained < script_chars // 4, f'{retained:,} bytes kept for {script_chars:,} characters of script'


# finding gamefiles1-21
def test_the_sender_index_of_an_event_lookup_keeps_no_parse_trees(tmp_path):
    game = make_game(tmp_path, {})
    many_events(game, files=1, per_file=60)
    gd = GameData(game)
    row = gd.lookup('event', 't0.5')['items'][0]
    assert {s['key'] for s in row['sent_by']} == {'t0.4'} and len(gd.event_senders()) == 60
    # Only the event that was asked for has been parsed; the other 59 are still spans of the file text.
    assert parsed_options(gd) == 3


# finding performance-12
def test_a_text_search_keeps_no_copy_of_the_definitions_it_read(tmp_path):
    rule = ' '.join(f'has_country_flag = flag_{j}' for j in range(40))
    decisions = '\n'.join(f' GEN_decision_{i:03d} = {{\n  cost = 25\n  available = {{ has_war = yes {rule} }}\n'
                          f'  complete_effect = {{ add_political_power = {i} }}\n }}' for i in range(200))
    events = '\n'.join(f'country_event = {{\n id = gen.{i}\n title = gen.{i}.t\n trigger = {{ Has_War  =  YES {rule} }}\n'
                       f' # add_stability = 0.5 in a comment is not a rule\n option = {{ name = gen.{i}.a add_stability = 0.01 }}\n}}' for i in range(1, 201))
    svc = service_of(tmp_path, {'common/decisions/d.txt': 'GEN_cat = {\n' + decisions + '\n}\n', 'events/gen.txt': 'add_namespace = gen\n' + events + '\n'})
    data = lookup(svc, query='has_war = yes', match='text', limit=5)
    assert data['total'] == 400 and len(data['items']) == 5 and 'has_war = yes' in data['items'][0]['where'].lower()
    assert lookup(svc, query='add_stability = 0.01', match='text')['total'] == 200
    assert lookup(svc, query='add_stability = 0.5', match='text')['total'] == 0          # commented-out script
    assert lookup(svc, query='flag_39 } complete_effect', match='text')['total'] == 200   # across lines and blocks
    gd = GameData(tmp_path / 'game')
    gd.search_text('any', 'has_war = yes', 5)
    assert not gd.__dict__.get('_plain_cache')


EVENTS = (
    'add_namespace = my\n'
    'country_event = { id = my.1 title = my.1.t desc = my.1.d is_triggered_only = yes'
    ' option = { name = my.1.a add_stability = 0.05 } option = { name = my.1.b country_event = { id = my.2 } } }\n'
    'country_event = { id = my.2 title = { text = my.2.t trigger = { always = yes } }'
    ' desc = { text = my.2.d trigger = { has_war = yes } } desc = { text = my.2.e trigger = { has_war = no } }'
    ' is_triggered_only = yes option = { name = { text = my.2.a } } }\n'
    'country_event = { id = my.3 title = my.3.t is_triggered_only = yes option = { name = my.3.a } }\n'
    'country_event = { id = my.4 title = my.4.t desc = my.1.d is_triggered_only = yes option = { name = my.4.a } }\n')
EVENT_LOC = {'my.1.t': 'The First Event', 'my.1.d': 'A long description of the first event.', 'my.1.a': 'Very well', 'my.1.b': 'We refuse',
             'my.2.t': 'The Second Event', 'my.2.d': 'Second description.', 'my.2.e': 'Second description in peace.', 'my.2.a': 'Fine',
             'my.3.t': 'The Third Event', 'my.3.desc': 'Third description.', 'my.4.t': 'The Fourth Event'}


# finding gamefiles2-12
def test_an_event_row_reads_its_description_and_option_texts_from_its_own_fields(tmp_path):
    svc = service_of(tmp_path, {'events/a.txt': EVENTS}, EVENT_LOC)
    row = lambda eid: lookup(svc, query=eid, kind='event')['items'][0]
    first = row('my.1')
    assert first['description'] == 'A long description of the first event.' and 'desc = my.1.d' in first['definition']
    assert first['options'] == [dict(key='my.1.a', text='Very well'), dict(key='my.1.b', text='We refuse')]
    second = row('my.2')
    assert second['description'] == 'Second description.' and 'One of 2 texts' in second['description_note']
    assert second['options'] == [dict(key='my.2.a', text='Fine')]
    assert second['sent_by'][0]['option'] == 'my.1.b' and second['sent_by'][0]['option_text'] == 'We refuse'
    assert row('my.3')['description'] == 'Third description.' and 'options' not in row('my.3')   # the <id>.desc spelling still works
    assert row('my.4')['description'] == 'A long description of the first event.'                 # a text shared with another event


TREE = ('focus_tree = {\n id = spr_tree\n country = { factor = 0 modifier = { add = 10 tag = SPR } }\n'
        ' focus = { id = FOC_first cost = 10 x = 0 y = 0 completion_reward = { add_political_power = 10 } }\n'
        ' focus = { id = FOC_own cost = 10 x = 0 y = 1 prerequisite = { focus = FOC_first }'
        ' completion_reward = { if = { limit = { has_war = no } add_research_slot = 1 } 64 = { add_building_construction = { type = arms_factory level = 1 } } } }\n'
        ' focus = { id = FOC_foreign_slot cost = 10 x = 2 y = 1 prerequisite = { focus = FOC_first }'
        ' completion_reward = { GER = { add_research_slot = 1 } every_other_country = { limit = { tag = POR } add_research_slot = 1 } } }\n'
        ' focus = { id = FOC_wargoal_on_us cost = 10 x = 4 y = 1 prerequisite = { focus = FOC_first }'
        ' completion_reward = { GER = { create_wargoal = { type = annex_everything target = ROOT } } } }\n'
        ' focus = { id = FOC_lottery cost = 10 x = 6 y = 1 prerequisite = { focus = FOC_first }'
        ' completion_reward = { random_list = { 5 = { add_tech_bonus = { bonus = 1 uses = 1 category = armor } } 95 = { add_political_power = 1 } } } }\n'
        '}\n')
TREE_LOC = {'FOC_first': 'First Step', 'FOC_own': 'Our Institute', 'FOC_foreign_slot': 'A Gift To Berlin',
            'FOC_wargoal_on_us': 'Provoke Berlin', 'FOC_lottery': 'Lucky Find'}


# finding gamefiles2-14
def test_a_focus_gives_only_what_the_country_taking_it_gets(tmp_path):
    svc = service_of(tmp_path, {'common/national_focus/spr.txt': TREE}, TREE_LOC, country='focus={ tree=spr_tree progress=0 }')
    row = lookup(svc, query='FOC_first', kind='focus')['items'][0]
    gives = {n['key']: n.get('gives', []) for n in row['leads_to']}
    assert gives == {'FOC_own': ['research slot', 'buildings'], 'FOC_foreign_slot': [], 'FOC_wargoal_on_us': [],
                     'FOC_lottery': ['chance of research bonus']}
    focuses = ask(svc, 'hoi4_get_available_actions', include='focuses')['focuses']['available']
    leads = next(r for r in focuses if r['key'] == 'FOC_first')['leads_to']
    assert 'Our Institute (research slot, buildings)' in leads and 'Lucky Find (chance of research bonus)' in leads
    assert 'A Gift To Berlin' in leads and 'Provoke Berlin' in leads
