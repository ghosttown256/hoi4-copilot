"""Tool names: the forms hosts build are repaired, and a guess is offered only where there is a real lead."""
import pytest

from _builders_surfaceA import CAMPAIGN, make_presenter
from hoi4_copilot.catalog import TOOLS
from hoi4_copilot.present import Presenter, canonical_tool, enabled_tools

HOST_PREFIXES = ['mcp__hoi4-copilot__', 'mcp__hoi4_copilot__', 'hoi4-copilot__', 'mcp_hoi4-copilot_', 'hoi4-copilot:']


class NoService:
    def invoke(self, name, args=None):
        raise AssertionError('an unknown tool name must be refused before the service is asked')


def unknown(name):
    wire, _text, is_error = Presenter(NoService(), tools='all').call(name, {})
    assert is_error and wire['error']['code'] == 'UNKNOWN_TOOL', wire
    return wire['error']


# finding protocol-09
@pytest.mark.parametrize('prefix', HOST_PREFIXES)
def test_host_prefix_of_the_server_name_is_removed(prefix):
    assert canonical_tool(prefix + 'hoi4_get_wars') == 'hoi4_get_wars'


# finding regress3-04
def test_tool_selection_accepts_the_prefixed_name_and_the_earlier_server_name():
    assert enabled_tools('mcp__hoi4-copilot__hoi4_get_wars, hoi4_get_navy') == (('hoi4_get_wars', 'hoi4_get_navy'), ())
    assert canonical_tool('mcp__hoi4-copilot-next__hoi4_get_wars') == 'hoi4_get_wars'


# finding surface-10
def test_prefixed_call_gives_the_same_answer_as_the_plain_name(tmp_path):
    presenter = make_presenter(tmp_path, CAMPAIGN)
    plain, _text, is_error = presenter.call('hoi4_get_wars', {})
    assert not is_error
    for name in ('mcp__hoi4-copilot__hoi4_get_wars', 'mcp__hoi4-copilot__get_wars'):
        wire, _text, is_error = presenter.call(name, {})
        assert not is_error and wire['data'] == plain['data']
        assert wire['notes'] == [f"tool '{name}' was read as 'hoi4_get_wars'"]


# finding tolerance-14
@pytest.mark.parametrize('prefix', HOST_PREFIXES)
def test_every_tool_is_found_under_every_host_prefix(prefix):
    assert [t.name for t in TOOLS if canonical_tool(prefix + t.name) != t.name] == []


# finding protocol-16
@pytest.mark.parametrize('asked, routed', [('hoi4_get_laws', 'hoi4_get_available_actions'), ('hoi4_get_peace_conference', 'hoi4_get_wars'),
                                           ('hoi4_get_ships', 'hoi4_get_navy'), ('hoi4_get_technology', 'hoi4_get_research'),
                                           ('hoi4_get_supply_hubs', 'hoi4_get_logistics'), ('hoi4_get_navvy', 'hoi4_get_navy')])
def test_unknown_tool_is_sent_to_the_tool_that_answers_the_topic(asked, routed):
    error = unknown(asked)
    assert error['did_you_mean'] == [routed] and error['help'].startswith(f'Did you mean {routed}?')


# finding surface-09
@pytest.mark.parametrize('asked, section', [('hoi4_get_focus', 'focus'), ('hoi4_get_diplomacy', 'diplomacy'), ('hoi4_get_doctrines', 'doctrines'),
                                            ('hoi4_get_politics', 'politics'), ('hoi4_get_espionage', 'intelligence')])
def test_section_topic_gets_the_section_hint_and_no_other_guess(asked, section):
    error = unknown(asked)
    assert error['help'].startswith(f'For {section} use hoi4_get_country_details(fields=["{section}"]).')
    assert 'Did you mean' not in error['help'] and 'did_you_mean' not in error


# finding tolerance-09
def test_no_lead_means_no_guess(tmp_path):
    for name in ('', None, 'xyz', 'banana'):
        error = unknown(name)
        assert 'did_you_mean' not in error and error['help'].startswith('Start with hoi4_get_campaign_briefing.')
    presenter = make_presenter(tmp_path, CAMPAIGN)
    for tool, argument in (('hoi4_compare_saves', 'after_save'), ('hoi4_get_wars', 'name'), ('hoi4_get_states', 'state_names'), ('hoi4_get_states', 'maxResults')):
        wire, _text, is_error = presenter.call(tool, {argument: 'Germany'})
        assert is_error and wire['error']['code'] == 'UNKNOWN_ARGUMENT'
        assert 'did_you_mean' not in wire['error'] and 'Did you mean' not in wire['error']['help']
        assert 'save_name' in wire['error']['valid']
    wire, _text, is_error = presenter.call('hoi4_get_states', {'controled_by': 'SPR'})
    assert is_error and wire['error']['did_you_mean'] == ['controlled_by']
