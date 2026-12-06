"""Trigger evaluator: the saved numbers a row shows beside a rule (`variables`, `flags`)."""
from hoi4_copilot import triggers as T
from hoi4_copilot.clausewitz import Block

from _builders_triggers import context, decision_rows, make_game, make_save, make_service


# finding triggers-15
def test_a_flag_saved_without_a_value_is_shown_as_set(tmp_path):
    save = make_save(spr='flags={ plain={ date="1940.1.1.1" } counted={ value=4 date="1940.1.1.1" } }')
    game = make_game(tmp_path, '''
 d_plain = { available = { has_country_flag = { flag = plain value > 0 } } }
 d_counted = { available = { has_country_flag = { flag = counted value > 9 } } }
 d_missing = { available = { has_country_flag = { flag = missing value > 0 } } }''')
    service = make_service(tmp_path, save, game)
    rules = Block('has_country_flag = { flag = plain days > 1 } has_country_flag = { flag = counted value > 9 } has_country_flag = { flag = missing value > 0 }')
    assert T.flags_used(rules, context(service)) == {'plain': 'set', 'counted': 4, 'missing': 'not set'}
    rows = decision_rows(service)
    assert rows['d_plain']['flags'] == {'plain': 'set'}
    assert rows['d_counted']['flags'] == {'counted': 4} and rows['d_missing']['flags'] == {'missing': 'not set'}


# finding triggers-16
def test_cut_evidence_says_so_and_a_variable_the_save_lacks_is_not_set(tmp_path):
    variables, flags = 14, 8
    rule = (' '.join('check_variable = { v%d > 0 }' % i for i in range(variables))
            + ' ' + ' '.join('has_country_flag = { flag = f%d value > 0 }' % i for i in range(flags)))
    game = make_game(tmp_path, ' d_many = { available = { %s } }\n'
                               ' d_few = { available = { check_variable = { v0 > 0 } check_variable = { missing_var > 0 } } }' % rule)
    spr = ('variables={ ' + ' '.join('v%d=%d' % (i, i + 1) for i in range(variables)) + ' } flags={ '
           + ' '.join('f%d={ value=%d date="1940.1.1.1" }' % (i, i + 1) for i in range(flags)) + ' }')
    rows = decision_rows(make_service(tmp_path, make_save(spr=spr), game))
    many = rows['d_many']
    assert len(many['variables']) == 12 and many['variables_total'] == variables
    assert len(many['flags']) == 6 and many['flags_total'] == flags
    # Nothing was cut here, so no total; the variable the save does not hold is named, not dropped.
    few = rows['d_few']
    assert few['variables'] == {'v0': 1, 'missing_var': 'not set'} and 'variables_total' not in few
