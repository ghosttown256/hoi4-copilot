"""max_now on a decision ("how many in a row"), the equipment stock a has_equipment rule compares, the name of a
dynamic country, and production parts as fields of hoi4_get_country_details."""
from hoi4_copilot.catalog import BY_NAME
from hoi4_copilot.clausewitz import parse
from hoi4_copilot.intelligence import Intelligence
from hoi4_copilot.triggers import evaluate

from _builders_intel4 import call, decision_files, decision_rows, make_service, save, wire

XP = 'experience_status={ army_experience=%s navy_experience=%s air_experience=%s }'


def rows(tmp_path, body, spr=''):
    return decision_rows(make_service(tmp_path, save(spr), decision_files(body)))


def max_now(row):
    """max_now of a ready row; the key is left out when the decision can be taken once."""
    assert row['ready'] == 'yes', row
    return row.get('max_now', 1)


# finding actions-04
def test_max_now_follows_political_power_gates_and_every_gated_resource(tmp_path):
    # 180 political power, 25 command power, 30 experience of each kind.
    body = '''
 SPR_plain    = { cost = 10 }
 SPR_army_xp  = { cost = 10 available = { has_army_experience > 24 } complete_effect = { army_experience = -25 } }
 SPR_navy_xp  = { cost = 10 available = { has_navy_experience > 24 } complete_effect = { navy_experience = -25 } }
 SPR_air_xp   = { cost = 10 available = { has_air_experience > 24 } complete_effect = { air_experience = -25 } }
 SPR_cp       = { cost = 10 available = { has_command_power > 20 } complete_effect = { add_command_power = -20 } }
 SPR_pp_gate  = { cost = 25 available = { has_political_power > 100 } }
 SPR_extra_pp = { cost = 10 complete_effect = { add_political_power = -100 } }
 SPR_branch   = { cost = 10 complete_effect = { if = { limit = { has_war = yes } add_political_power = -100 } } }
 SPR_tooltip  = { cost = 10 complete_effect = { effect_tooltip = { add_political_power = -100 } } }'''
    got = rows(tmp_path, body, XP % (30, 30, 30))
    assert max_now(got['SPR_plain']) == 18                      # 180 / 10
    # 30 experience or 25 command power: the gate fails after one use.
    assert [max_now(got[k]) for k in ('SPR_army_xp', 'SPR_navy_xp', 'SPR_air_xp', 'SPR_cp')] == [1, 1, 1, 1]
    assert max_now(got['SPR_pp_gate']) == 4                     # 180 -> 155 -> 130 -> 105 -> 80: the gate is > 100
    assert max_now(got['SPR_extra_pp']) == 2                    # 110 a use: 180 -> 70 -> -40
    # Political power taken inside an if branch may or may not be taken: no count is given.
    assert 'max_now' not in got['SPR_branch'] and got['SPR_branch']['ready'] == 'yes'
    assert max_now(got['SPR_tooltip']) == 18                    # effect_tooltip only shows text


# finding intel4-08
def test_resource_spent_without_a_gate_does_not_limit_max_now(tmp_path):
    body = '''
 SPR_xp_free = { cost = 10 complete_effect = { army_experience = -10 } }
 SPR_eq_free = { cost = 10 complete_effect = { add_equipment_to_stockpile = { type = infantry_equipment amount = -100 } } }'''
    for xp in (0, 25):
        got = rows(tmp_path / str(xp), body, XP % (xp, 0, 0))
        # Nothing in `available` asks for army experience or equipment: only political power limits (180 / 10).
        assert max_now(got['SPR_xp_free']) == 18, xp
        assert max_now(got['SPR_eq_free']) == 18, xp


# finding intel4-09
def test_gated_cost_inside_hidden_effect_limits_max_now(tmp_path):
    gate = 'available = { has_equipment = { infantry_equipment > %d } }'
    spend = 'add_equipment_to_stockpile = { type = infantry_equipment amount = -%d }'
    body = '\n'.join([
        ' SPR_top    = { cost = 10 %s complete_effect = { %s } }' % (gate % 99, spend % 100),
        ' SPR_hidden = { cost = 10 %s complete_effect = { hidden_effect = { %s } } }' % (gate % 99, spend % 100),
        ' SPR_thrice = { cost = 10 %s complete_effect = { hidden_effect = { hidden_effect = { %s } } } }' % (gate % 29, spend % 30),
        ' SPR_cp     = { cost = 10 available = { has_command_power > 20 } complete_effect = { hidden_effect = { add_command_power = -20 } } }',
        ' SPR_other  = { cost = 10 %s complete_effect = { POR = { %s } } }' % (gate % 99, spend % 100)])
    got = rows(tmp_path, body)                                   # 120 infantry equipment, 25 command power
    assert max_now(got['SPR_top']) == 1 and max_now(got['SPR_hidden']) == 1 and max_now(got['SPR_cp']) == 1
    assert max_now(got['SPR_thrice']) == 4                       # 120 -> 90 -> 60 -> 30 -> 0: the gate is > 29
    # The gated equipment is taken in another scope, which is not followed: no count is given.
    assert got['SPR_other']['ready'] == 'yes' and 'max_now' not in got['SPR_other']


# finding intel4-15
def test_unclassified_stock_makes_a_has_equipment_rule_unknown_instead_of_no(tmp_path):
    body = ' SPR_need_guns = { cost = 10 available = { has_equipment = { infantry_equipment > 1000 } } }'
    known = 'equipment={ id={ id=51 type=70 } amount=120 }'
    unresolved = 'equipment={ id={ id=999 type=70 } amount=%d }'   # id 999 is not in the root equipments table
    more = parse('has_equipment = { infantry_equipment > 1000 }')
    less = parse('has_equipment = { infantry_equipment < 1000 }')

    def answers(name, stock):
        service = make_service(tmp_path / name, save(stock=stock), decision_files(body))
        intel = service.intel()
        tag, c = intel.country('')
        ctx = intel.trigger_context(tag, c)
        return ctx, evaluate(more, ctx), evaluate(less, ctx), decision_rows(service)['SPR_need_guns']['ready']

    ctx, above, below, ready = answers('classified', known)
    assert (ctx['stockpile'], ctx['stockpile_unclassified']) == ({'infantry_equipment_1': 120}, 0)
    assert (above, below, ready) == (False, True, 'no')

    # 5000 pieces of an unknown type could be infantry equipment: neither comparison is a fact.
    ctx, above, below, ready = answers('unclassified', known + ' ' + unresolved % 5000)
    assert (ctx['stockpile'], ctx['stockpile_unclassified']) == ({'infantry_equipment_1': 120}, 5000)
    assert (above, below, ready) == (None, None, 'unknown')

    # 100 unknown pieces cannot lift 120 over 1000: the answer does not depend on them.
    ctx, above, below, ready = answers('too_few', known + ' ' + unresolved % 100)
    assert (above, below, ready) == (False, True, 'no')


# finding intel4-16
def test_dynamic_country_is_named_after_the_tag_it_split_from(tmp_path):
    loc = 'l_english:\n SPR: "Spain"\n SPR_fascism: "Nationalist Spain"\n SPR_communism: "Soviet Spain"\n ENG: "United Kingdom"\n'
    others = (' D01={ original_tag="SPR" stability=0.4 politics={ ruling_party=communism } }\n'
              ' D02={ original_tag="SPR" stability=0.4 politics={ ruling_party=neutrality } }\n'
              ' ENG={ politics={ ruling_party=democratic } }\n')
    service = make_service(tmp_path, save(others=others, states='1={ owner="SPR" } 2={ owner="D01" } 3={ owner="D02" }'),
                           {'localisation/english/x_l_english.yml': loc})
    names = {x['tag']: x.get('name') for x in call(service, 'hoi4_list_countries')['items']}
    assert names['SPR'] == 'Nationalist Spain'
    assert names['D01'] == 'Soviet Spain'                        # the original tag's text for its own ideology
    assert names['D02'] == 'Spain'                               # no text for that ideology: the plain name
    assert call(service, 'hoi4_get_country_details', tag='Soviet Spain', fields=['politics'])['tag'] == 'D01'


# finding tolerance-18
def test_every_production_part_is_a_field_of_country_details(tmp_path):
    service = make_service(tmp_path, save())
    parts = next(p.enum for p in BY_NAME['hoi4_get_production'].params if p.name == 'include')
    assert set(parts) == set(Intelligence.PRODUCTION_PARTS)
    for part in parts:
        production = wire(service, 'hoi4_get_country_details', fields=[part])['data']['sections']['production']
        assert production['parts_included'] == [part]
    short = wire(service, 'hoi4_get_country_details', fields=['designs'])['data']['sections']['production']
    assert short['parts_included'] == ['equipment_designs']
