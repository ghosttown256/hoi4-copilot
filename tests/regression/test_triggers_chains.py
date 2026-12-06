"""Trigger evaluator: if / else_if / else chains."""
from hoi4_copilot import triggers as T
from hoi4_copilot.clausewitz import Block

from _builders_triggers import ev, make_game, make_save, make_service, ready

CTX = dict(tag='SPR', flags=set(), focuses=set(), global_flags=set(), enemies={'ENG'}, at_war=True,
           existing={'SPR', 'POR', 'GER'}, country_original_tags={'SPR': 'SPR', 'POR': 'POR', 'GER': 'GER'})
SKIPPED = 'if = { limit = { always = no } always = no }'   # the limit fails: the if demands nothing


# finding triggers-06
def test_an_if_that_does_not_apply_holds_under_or_and_not_as_it_does_under_and(tmp_path):
    assert ev(SKIPPED, CTX) is True
    assert ev('OR = { %s }' % SKIPPED, CTX) is True
    assert ev('OR = { %s always = no }' % SKIPPED, CTX) is True
    assert ev('NOT = { %s }' % SKIPPED, CTX) is False
    assert ev('NOT = { OR = { %s always = no } }' % SKIPPED, CTX) is False
    # Another country's scope has the same rule.
    assert ev('POR = { OR = { if = { limit = { tag = GER } tag = GER } tag = GER } }', CTX) is True
    # For callers that list requirements one by one, such a chain still adds no requirement.
    assert T._entries(Block(SKIPPED).entries(), CTX, None) == []
    game = make_game(tmp_path, '''
 d_and = { available = { if = { limit = { tag = GER } always = no } } }
 d_or = { available = { OR = { if = { limit = { tag = GER } always = no } always = no } } }
 d_not = { available = { NOT = { if = { limit = { tag = GER } always = no } } } }''')
    assert ready(make_service(tmp_path, make_save(), game)) == {'d_and': 'yes', 'd_or': 'yes', 'd_not': 'no'}


# finding triggers-09
def test_an_else_with_no_if_before_it_is_unknown_not_a_requirement(tmp_path):
    # The sibling form is the one read here.
    assert ev('if = { limit = { always = yes } always = yes } else = { always = no }', CTX) is True
    assert ev('if = { limit = { always = no } always = no } else = { always = yes }', CTX) is True
    assert ev('else = { always = no }', CTX) is None
    assert ev('else_if = { limit = { always = yes } always = no }', CTX) is None
    # A rule between the if and the else ends the chain.
    assert ev('if = { limit = { always = yes } always = yes } has_war = yes else = { always = no }', CTX) is None
    # The older nested form: the else inside the if is not demanded on top of a limit that holds.
    assert ev('if = { limit = { always = yes } always = yes else = { always = no } }', CTX) is None
    game = make_game(tmp_path, '''
 d_sibling = { available = { if = { limit = { tag = SPR } always = yes } else = { always = no } } }
 d_nested = { available = { if = { limit = { tag = SPR } always = yes else = { always = no } } } }
 d_lone = { available = { else = { always = no } } }''')
    assert ready(make_service(tmp_path, make_save(), game)) == {'d_sibling': 'yes', 'd_nested': 'unknown', 'd_lone': 'unknown'}
