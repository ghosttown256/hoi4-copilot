"""Advisor candidates: which definition judges a saved role, what is left out, and how a cut list says so."""
from _builders_intel1 import advisor_campaign, call, make_service, section, war_campaign


# finding intel1-03
def test_advisor_whose_visible_rule_fails_is_left_out_like_a_decision(tmp_path):
    hidden = 'visible = { has_country_flag = never_set }'
    unsettled = 'visible = { has_war_support > 0.5 }'
    role = ' SPR_adv%d = { name = SPR_adv%d advisor = { slot = political_advisor idea_token = SPR_adv%d_idea %s available = { has_political_power > 10 } } }\n'
    saved = ' character={ id={ id=%d type=71 } token="SPR_adv%d" country="SPR" advisors={ advisor={ slot=political_advisor idea_token=SPR_adv%d_idea political_power=150 } } }'
    game = {'common/characters/SPR.txt': 'characters = {\n' + role % (1, 1, 1, '') + role % (2, 2, 2, hidden) + role % (3, 3, 3, unsettled) + '}\n',
            'common/decisions/SPR.txt': 'SPR_cat = { SPR_hidden = { %s cost = 1 } SPR_shown = { cost = 1 } }\n' % hidden,
            'common/decisions/categories/c.txt': 'SPR_cat = { }\n'}
    manager = 'threat={threat=0.4}\ncharacter_manager={ database={' + ''.join(saved % (900 + i, i, i) for i in (1, 2, 3)) + ' } }'
    svc = war_campaign(tmp_path, relations='', tail=manager, flags='flags={ other=1 }', characters='characters={ appointed_advisors={ } }', game=game)
    # The evaluator settles the rule as false: a decision with the same visible block is not listed.
    shown = [d['key'] for c in call(svc, 'hoi4_get_available_actions', include='decisions')['decisions']['categories'] for d in c['decisions']]
    assert shown == ['SPR_shown']
    advisors = section(svc, 'advisors')
    rows = {row['key']: row for row in advisors['candidates']['political_advisor']}
    assert rows['SPR_adv1']['ready'] == 'yes' and 'visible' not in rows['SPR_adv1']
    assert 'SPR_adv2' not in rows and advisors['candidates_total'] == {'political_advisor': 2}
    # A visible rule the save cannot settle keeps the row and says so.
    assert rows['SPR_adv3']['visible'] == 'unknown'
    assert 'visible' in advisors['evidence']


# finding intel1-08
def test_two_roles_of_one_character_in_one_slot_are_each_judged_by_their_own_definition(tmp_path):
    saved = ('character={ id={ id=902 type=71 } token="SPR_adv2" country="SPR" advisors={ '
             'advisor={ slot=political_advisor idea_token=SPR_adv2_idea political_power=100 } '
             'advisor={ slot=political_advisor idea_token=SPR_adv2_alt political_power=150 } } }')
    defined = (' SPR_adv2 = { name = SPR_adv2\n'
               '  advisor = { slot = political_advisor idea_token = SPR_adv2_idea available = { has_country_flag = flag_one } }\n'
               '  advisor = { slot = political_advisor idea_token = SPR_adv2_alt available = { has_country_flag = flag_two } }\n }')
    svc = advisor_campaign(tmp_path, chars=saved, chardefs=defined, focus='flags={ flag_two=1 } focus={ current="test_focus" progress=12 }')
    rows = {row['idea_token']: row for row in section(svc, 'advisors')['candidates']['political_advisor']}
    # Only flag_two is set: the role that needs it can be hired, the other cannot; idea_token tells the rows apart.
    assert (rows['SPR_adv2_alt']['cost'], rows['SPR_adv2_alt']['ready']) == (150, 'yes')
    assert (rows['SPR_adv2_idea']['cost'], rows['SPR_adv2_idea']['ready']) == (100, 'no')
    assert rows['SPR_adv2_idea']['failed'] == ['has_country_flag = flag_one']


# finding intel1-14
def test_cut_candidates_and_cut_traits_are_reported(tmp_path):
    chars = ''.join(' character={ id={ id=%d type=71 } token="SPR_adv%d" country="SPR" advisors={ advisor={ slot=political_advisor '
                    'idea_token=SPR_adv%d_idea political_power=%d traits={ t1 t2 t3 t4 t5 t6 } } } }\n' % (900 + i, i, i, 100 + i) for i in range(16))
    save = ('HOI4txt\nplayer="SPR"\ndate="1940.8.1.1"\nversion="1.19.3-test"\ngame_unique_id="x"\nstates={\n 1={ owner="SPR" }\n}\n'
            'countries={\n SPR={ stability=0.5 politics={ political_power=100 ruling_party=fascism ideas={ } } '
            'characters={ appointed_advisors={ { slot=political_advisor character={ id=900 type=71 } } } } }\n}\n'
            'character_manager={ database={\n%s} }\n' % chars)
    result = make_service(tmp_path, save).invoke('hoi4_get_country_details', dict(fields=['advisors'], limit=3))
    assert result['success'], result
    advisors = result['data']['sections']['advisors']
    # 16 recruited, 1 hired: 15 candidates, 3 shown. The list keeps its shape; the cut is reported beside it.
    assert isinstance(advisors['candidates']['political_advisor'], list) and len(advisors['candidates']['political_advisor']) == 3
    assert advisors['candidates_total'] == {'political_advisor': 15}
    assert advisors['candidates_cut'] == {'political_advisor': {'total': 15, 'returned': 3, 'truncated': True}}
    assert {'path': 'sections.advisors.candidates_cut.political_advisor', 'returned': 3, 'total': 15} in result['data']['lists_cut']
    assert any('cut' in note.lower() for note in result['notes'])
    # Six saved traits, four shown, and the row says how many there are.
    hired = advisors['hired'][0]
    assert hired['traits'] == ['t1', 't2', 't3', 't4'] and hired['traits_total'] == 6
