"""The envelope: key order, and what a failed call still tells the model."""
import json

import pytest

from _builders_surfaceA import CAMPAIGN, make_presenter
from hoi4_copilot.present import DEFAULT_BUDGET, MIN_BUDGET

LONG_ECHOES = [('hoi4_get_country_details', {'fields': ['x' * 50000]}, 'INVALID_FIELDS'),
               ('hoi4_get_production', {'include': ['y' * 50000]}, 'INVALID_INCLUDE'),
               ('hoi4_inspect_country_section', {'section': 's' * 50000}, 'SECTION_NOT_FOUND')]


# finding surface-18
@pytest.mark.parametrize('budget', [DEFAULT_BUDGET, MIN_BUDGET])
@pytest.mark.parametrize('name, args, code', LONG_ECHOES, ids=[case[2] for case in LONG_ECHOES])
def test_failure_fits_the_response_budget(tmp_path, budget, name, args, code):
    wire, text, is_error = make_presenter(tmp_path, CAMPAIGN, budget=budget).call(name, args)
    assert is_error and wire['error']['code'] == code
    assert len(text) <= min(budget, 4000)                    # the caller's text is quoted, not repeated in full
    assert wire['error']['help']


# finding protocol-14
def test_debug_answer_keeps_the_order_of_the_wire_contract(tmp_path):
    presenter = make_presenter(tmp_path, CAMPAIGN)
    for args in ({}, {'debug': True}, {'debug': True, 'country': 'SPR'}):
        _wire, text, is_error = presenter.call('hoi4_get_wars', args)
        assert not is_error
        keys = [key for key in json.loads(text) if key in ('success', 'save', 'warnings', 'notes', 'data')]
        assert keys == [key for key in ('success', 'save', 'warnings', 'notes', 'data') if key in keys] and keys[:2] == ['success', 'save']
    assert 'notes' in keys and 'elapsed_ms' in json.loads(text)


# finding surface-12
def test_repair_notes_survive_a_failed_call(tmp_path):
    presenter = make_presenter(tmp_path, CAMPAIGN)
    wire, _text, is_error = presenter.call('wars', {'country': 'Atlantis'})
    assert is_error and wire['error']['code'] == 'COUNTRY_NOT_FOUND'
    assert wire['notes'] == ["tool 'wars' was read as 'hoi4_get_wars'", "argument 'country' was read as 'tag'"]
    wire, _text, is_error = presenter.call('hoi4_get_navy', {'country': 'Atlantis', 'limit': 5000})
    assert is_error and wire['notes'][0] == "argument 'country' was read as 'tag'" and 'limit 5000 is outside' in wire['notes'][1]
    # The note that explains the failure: file= was read as save_name, and no save has that name.
    wire, _text, is_error = presenter.call('hoi4_get_wars', {'file': 'missing', 'tag': 'SPR'})
    assert is_error and "argument 'file' was read as 'save_name'" in wire['notes']
    wire, _text, is_error = presenter.call('hoi4_get_wars', {'tag': 'Atlantis'})
    assert is_error and 'notes' not in wire
