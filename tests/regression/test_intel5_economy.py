"""hoi4_get_resources and the autonomy part of hoi4_get_subjects: what the figures are, what is cut,
and explanations that are given once per answer."""
from collections import Counter

from _builders_intel5 import ask, make_game, make_service, puppet, save_text, walk


def steel_row(tmp_path, origins='', lines=''):
    countries = ''' AAA={
  resources={ produced={ steel=60 } to_export={ steel=0 } exported={ steel=0 } imported={ }
   to_use={ { steel=60 } { steel=0 } { steel=-4 } }
   %s }
  %s
  units={} }
 BBB={ units={} }''' % (origins, lines)
    save = save_text(countries, states='1={ owner="AAA" } 2={ owner="AAA" } 3={ owner="BBB" }')
    data = ask(make_service(tmp_path, save), 'hoi4_get_resources', resource='steel')
    return data['resources'][0], data['evidence']


OWN_STATE = 'origin={ country="AAA" state=%d efficiency=%s resources={ steel=%s } }'
FROM_SUBJECT = 'extra_resource_origin={ origin={ country="AAA" state=3 efficiency=%s resources={ steel=%s } } giver="BBB" }'


# finding intel5-10
def test_own_states_and_subjects_show_the_same_figure_for_the_same_origin_record(tmp_path):
    full, _ = steel_row(tmp_path / 'full', OWN_STATE % (1, 1, 60) + ' ' + FROM_SUBJECT % (1, 60))
    assert full['top_states'][0]['amount'] == 60 and full['from_subjects'][0]['amount'] == 60
    assert 'amount_before_efficiency' not in full['top_states'][0] and 'amount_before_efficiency' not in full['from_subjects'][0]

    half, evidence = steel_row(tmp_path / 'half', OWN_STATE % (1, 0.5, 60) + ' ' + FROM_SUBJECT % (0.5, 60))
    for row in (half['top_states'][0], half['from_subjects'][0]):
        assert (row['amount'], row['amount_before_efficiency']) == (30, 60)
    assert 'amount_before_efficiency' in evidence

    # Two records of one state are added up and rounded like every other figure of the ledger.
    summed, _ = steel_row(tmp_path / 'summed', OWN_STATE % (2, 1, 0.1) + ' ' + OWN_STATE % (2, 1, 0.2))
    assert summed['top_states'][0]['amount'] == 0.3


# finding intel5-22
def test_need_is_the_saved_need_in_resources_as_in_production(tmp_path):
    lines = 'production={ military_lines={ active_factories=3 resources={ { resource=steel amount=4 need=2 } } } }'
    countries = ''' AAA={
  resources={ produced={ steel=45 } to_use={ { steel=45 } { steel=0 } { steel=-4 } } }
  %s
  units={} }''' % lines
    service = make_service(tmp_path / 'a', save_text(countries))
    section = ask(service, 'hoi4_get_production')['sections']['production']
    assert section['military_lines']['items'][0]['resources'] == [{'resource': 'steel', 'amount': 4, 'need': 2}]
    assert section['factory_summary']['resource_deficits'] == {'steel': 2}
    data = ask(service, 'hoi4_get_resources', resource='steel')
    row = data['resources'][0]
    assert row['production_lines_use'] == 4 == -row['to_use']['production']     # what the lines use
    assert row['production_lines_need'] == 2                                    # what they do not get
    assert 'production_lines_use' in data['evidence'] and 'resource_deficits' in data['evidence']

    # A line that saves no need leaves the key out; a saved need of 0 is given as 0.
    no_need, _ = steel_row(tmp_path / 'b', lines='production={ military_lines={ resources={ { resource=steel amount=4 } } } }')
    assert no_need['production_lines_use'] == 4 and 'production_lines_need' not in no_need
    met, _ = steel_row(tmp_path / 'c', lines='production={ military_lines={ resources={ { resource=steel amount=4 need=0 } } } }')
    assert met['production_lines_need'] == 0


def subjects_answer(tmp_path, autonomy_of, game=None, subjects=('BBB',)):
    """AAA with puppets; autonomy_of(tag) gives the inside of that subject's autonomy_state block."""
    countries = [' AAA={ diplomacy={ active_relations={ %s } } units={} }' % ' '.join(puppet('AAA', tag) for tag in subjects)]
    countries += [' %s={ diplomacy={ autonomy_state={ current_state=autonomy_puppet next_state=autonomy_dominion %s } } units={} }'
                  % (tag, autonomy_of(tag)) for tag in subjects]
    states = '1={ owner="AAA" } ' + ' '.join('%d={ owner="%s" }' % (n, tag) for n, tag in enumerate(subjects, 2))
    return ask(make_service(tmp_path / 'a', save_text('\n'.join(countries), states=states), game), 'hoi4_get_subjects')


# finding intel5-05
def test_an_autonomy_effect_without_game_text_keeps_its_saved_key(tmp_path):
    effects = ('progress=1200 effect={ desc="AUTONOMY_KNOWN_TEXT" value=5 date="1940.1.1.1" } '
               'effect={ desc="autonomy_effect_without_text" value=-3 date="1940.1.1.1" }')
    game = make_game(tmp_path / 'game', [[1, 2]], {1: [1], 2: [2]}, {1: 'One', 2: 'Two'},
                     texts={'AAA': 'Aland', 'BBB': 'Bland', 'autonomy_puppet': 'Puppet', 'AUTONOMY_KNOWN_TEXT': 'Lend-lease received'})
    autonomy = subjects_answer(tmp_path, lambda tag: effects, game)['subjects']['items'][0]['autonomy']
    assert [e['desc'] for e in autonomy['effects']] == ['Lend-lease received', 'autonomy_effect_without_text']
    assert autonomy['current_name'] == 'Puppet' and autonomy['next_name'] == 'autonomy_dominion'


# finding intel5-09
def test_more_than_eight_autonomy_effects_keep_the_largest_and_say_how_many_there_are(tmp_path):
    def autonomy(tmp, count):
        effects = 'progress=1200 ' + ' '.join('effect={ desc="e%d" value=%d date="1940.1.1.1" }' % (i, (i + 1) * (-1 if i == 9 else 1))
                                              for i in range(count))
        data = subjects_answer(tmp, lambda tag: effects)
        return data['subjects']['items'][0]['autonomy'], data

    eight, _ = autonomy(tmp_path / 'eight', 8)
    assert [e['value'] for e in eight['effects']] == [1, 2, 3, 4, 5, 6, 7, 8]          # all of them, in saved order
    assert eight['effects_total'] == 36 and 'effects_count' not in eight

    ten, data = autonomy(tmp_path / 'ten', 10)                                        # 1..9 and -10
    assert [e['value'] for e in ten['effects']] == [-10, 9, 8, 7, 6, 5, 4, 3]          # largest change first, either sign
    assert ten['effects_count'] == 10 and ten['effects_total'] == 35
    assert 'effects_count' in data['autonomy_notes']['effects_note']


# finding performance-09
def test_explanations_that_are_the_same_in_every_row_are_given_once(tmp_path):
    subjects = ('POR', 'MOR', 'AND')
    effect = lambda tag: 'progress=%d effect={ desc="AUTONOMY_LEND_LEASE" value=%d date="1940.1.1.1" }' % (100 + len(tag), 5)
    data = subjects_answer(tmp_path / 'subjects', effect, subjects=subjects)
    rows = data['subjects']['items']
    assert [row['subject'] for row in rows] == list(subjects)
    assert set(data['autonomy_notes']) == {'note', 'effects_note'}
    for row in rows:
        assert row['autonomy']['effects_total'] == 5 and not {'note', 'effects_note'} & set(row['autonomy'])
    assert not repeated_prose(data)

    # One country on its own still carries its explanation with the figures.
    details = ask(make_service(tmp_path / 'one', compare_save(subjects)), 'hoi4_get_country_details', tag='POR', fields=['diplomacy'])
    assert 'autonomy_note' in details['sections']['diplomacy'] and 'note' not in details['sections']['diplomacy']['overlords'][0]['autonomy']

    compared = ask(make_service(tmp_path / 'compare', compare_save(subjects)), 'hoi4_compare_countries', tags=['SPR', *subjects])
    # A row holds the three building counts; what the game shows as Owned and how it is counted stay in hoi4_get_production.
    assert len(compared['comparison']) == 4 and all(set(row['factories_owned']) == {'civilian', 'military', 'dockyards'} for row in compared['comparison'])
    assert 'panel_owned' in compared['factories_owned_note']
    assert compared['factories_owned_note'].startswith('civilian/military/dockyards')
    assert not repeated_prose(compared)

    # The same holds for the snapshots of one campaign.
    service = make_service(tmp_path / 'history', compare_save(subjects))
    (tmp_path / 'history' / 'data' / 'save games' / 'older.hoi4').write_text(
        compare_save(subjects).replace('1940.8.1.1', '1940.7.1.1'), encoding='utf-8')
    history = ask(service, 'hoi4_get_campaign_history')
    assert len(history['items']) == 2 and all('how_the_game_counts' not in row['metrics']['factories_owned'] for row in history['items'])
    assert history['factories_owned_note'] == compared['factories_owned_note'] and not repeated_prose(history)


def compare_save(subjects):
    states = '1={ owner="SPR" buildings={ industrial_complex={ level=4 } arms_factory={ level=3 } } } ' + ' '.join(
        '%d={ owner="%s" buildings={ industrial_complex={ level=1 } } }' % (n, tag) for n, tag in enumerate(subjects, 2))
    countries = [' SPR={ capital=1 cores={ 1 } stability=0.5 politics={ political_power=100 ruling_party=fascism } units={ } '
                 'diplomacy={ active_relations={ %s } } }' % ' '.join(puppet('SPR', tag) for tag in subjects)]
    countries += [' %s={ capital=%d cores={ %d } stability=0.5 politics={ political_power=0 ruling_party=neutrality } units={ } '
                  'diplomacy={ autonomy_state={ current_state=autonomy_puppet next_state=autonomy_dominion progress=100 } } }' % (tag, n, n)
                  for n, tag in enumerate(subjects, 2)]
    return save_text('\n'.join(countries), states=states, player='SPR')


def repeated_prose(data):
    """Sentences of 150 characters or more that an answer carries more than once."""
    texts = Counter(text for node in walk(data) for text in node.values() if isinstance(text, str) and len(text) >= 150)
    return {text: copies for text, copies in texts.items() if copies > 1}
