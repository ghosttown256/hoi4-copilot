"""Trigger evaluator: two properties that hold for every rule it reads."""
import itertools

from _builders_triggers import context, ev, make_game, make_save, make_service

VALUE = {True: 'always = yes', False: 'always = no', None: 'not_a_rule_read_here = yes'}

STATES = '''
 1={ owner="SPR" state_category=city flags={ s_flag=yes } variables={ unrest=1 } resistance={ resistance=10 compliance=40 } }
 2={ owner="POR" controller="SPR" }
 3={ owner="POR" }'''
SPR = '''capital=1 cores={ 1 2 } command_power=25 major=yes cosmetic_tag="SPR_X"
  flags={ f1={ value=3 date="1940.1.1.1" } } variables={ seats=5 } dynamic_modifier={ modifier={ modifier=dm1 } }
  focus={ completed="done_focus" } technology={ technologies={ tech_a={ level=1 } } }
  experience_status={ army_experience=10 } production={ equipments={ } }
  intelligence_agency={ is_created=yes upgrades={ up_a=1 } } decision_status={ }
  diplomacy={ active_relations={ ENG={ war_relation={ first="SPR" second="ENG" } } } }'''
ROOT = 'dlcs={ "example DLC" }\nflags={ world_flag=yes }\nsaved_event_target={ country="POR" name="friend" }'
POLITICS = 'political_power=180 ruling_party=fascism ideas={ war_economy } parties={ fascism={ popularity=60 } }'

RULES = '''tag = SPR
has_country_flag = f1
has_country_flag = nope
has_country_flag = { flag = f1 value > 2 }
has_idea = war_economy
has_idea = other
has_tech = tech_a
has_tech = tech_z
has_doctrine = tech_a
has_government = fascism
has_government = POR
has_government = ENG
has_dlc = "example DLC"
has_dlc = other
has_political_power > 100
has_army_experience > 50
has_command_power > 5
fascism > 0.5
check_variable = { seats > 3 }
has_dynamic_modifier = { modifier = dm1 }
has_dynamic_modifier = { modifier = dm2 }
has_event_target = friend
has_event_target = nobody
event_target:friend = { tag = POR }
country_exists = POR
country_exists = GER
is_major = yes
has_cosmetic_tag = SPR_X
has_intelligence_agency = yes
has_done_agency_upgrade = up_a
has_decision = x
has_equipment = { infantry_equipment > 10 }
owns_state = 1
owns_state = 2
controls_state = 2
has_full_control_of_state = 1
num_of_controlled_states > 1
any_owned_state = { is_capital = yes }
all_owned_state = { is_capital = yes }
any_controlled_state = { is_owned_by = POR }
all_controlled_state = { is_owned_by = ROOT }
any_core_state = { is_owned_by = POR }
all_core_state = { is_owned_by = ROOT }
any_owned_controlled_state = { has_state_flag = s_flag }
1 = { is_capital = yes }
1 = { is_core_of = ROOT }
2 = { is_core_of = POR }
3 = { is_core_of = SPR }
1 = { has_state_category = city }
1 = { has_state_flag = s_flag }
1 = { compliance > 30 }
1 = { resistance > 30 }
1 = { check_variable = { unrest < 3 } }
2 = { is_controlled_by = ROOT }
2 = { is_owned_and_controlled_by = POR }
2 = { owner = { tag = POR } }
2 = { controller = { tag = SPR } }
POR = { has_country_flag = p_flag }
POR = { exists = yes }
POR = { owns_state = 3 }
POR = { any_owned_state = { state = 3 } }'''.splitlines()

# Sections the context always holds as a set (an absent block is read as "none") or that are not facts.
ALWAYS_PRESENT = {'tag', 'original_tag', 'states', 'states_known', 'scripted_triggers', 'focuses', 'global_flags', 'enemies'}
STATE_FACTS = ('owner', 'controller', 'control', 'cores', 'is_capital', 'is_core', 'flags', 'state_category',
               'compliance', 'resistance', 'variables', 'arrays', 'dynamic_modifiers')


def _three_valued_and(values):
    return False if False in values else None if None in values else True


def _three_valued_or(values):
    return True if True in values else None if None in values else False


def _if(limit, body):
    return 'if = { limit = { %s } %s }' % (VALUE[limit], VALUE[body])


# finding triggers-25
def test_an_if_chain_has_one_value_under_and_or_and_not():
    ctx = dict(tag='SPR')
    for limit, body, else_body, beside in itertools.product((True, False, None), repeat=4):
        # What the chain demands: the body when the limit holds, the else body when it fails.
        chain = body if limit is True else else_body if limit is False else None
        text = '%s else = { %s }' % (_if(limit, body), VALUE[else_body])
        case = (limit, body, else_body, beside)
        assert ev(text, ctx) is chain, case
        assert ev('AND = { %s %s }' % (text, VALUE[beside]), ctx) is _three_valued_and([chain, beside]), case
        assert ev('OR = { %s %s }' % (text, VALUE[beside]), ctx) is _three_valued_or([chain, beside]), case
        negated = _three_valued_or([chain, beside])
        assert ev('NOT = { %s %s }' % (text, VALUE[beside]), ctx) is (None if negated is None else not negated), case
        # Without an else, a limit that fails leaves a chain that holds.
        lone = body if limit is True else True if limit is False else None
        assert ev('OR = { %s %s }' % (_if(limit, body), VALUE[beside]), ctx) is _three_valued_or([lone, beside]), case


# finding triggers-25
def test_hiding_a_fact_never_creates_or_flips_a_yes_or_no(tmp_path):
    save = make_save(STATES, spr=SPR, por='capital=2 cores={ 3 } flags={ p_flag=yes }', root=ROOT, politics=POLITICS)
    ctx = context(make_service(tmp_path, save, make_game(tmp_path)))
    full = {rule: ev(rule, ctx) for rule in RULES}
    # The rule set is worth the name: every answer occurs, and most rules are settled on the full save.
    assert sum(1 for v in full.values() if v is not None) > 50 and {True, False} <= set(full.values())
    hidden = [(key, dict(ctx, **{key: None}, _memo={})) for key in ctx if key not in ALWAYS_PRESENT and not key.startswith('_')]
    hidden += [('state ' + fact, dict(ctx, states={sid: dict(s, **{fact: None}) for sid, s in ctx['states'].items()}, _memo={}))
               for fact in STATE_FACTS]
    for what, partial in hidden:
        for rule in RULES:
            assert ev(rule, partial) in (full[rule], None), f'without {what}: {rule} was {full[rule]}'
