"""Regression tests for a reduced tool set (HOI4_TOOLS=core or a list): everything the server tells
the model to call must be a tool that configuration offers."""
import asyncio
import json

import pytest

from _builders_surfaceB import BINARY_SAVE, in_session, make_presenter, named_tools, prompt_text, resource_text, server_for, small_save
from hoi4_copilot.catalog import CORE, TOOLS, instructions
from hoi4_copilot.server import ProtocolError


# finding surface-03
def test_core_set_holds_the_tools_its_own_help_texts_and_warnings_name(tmp_path):
    assert {'hoi4_list_saves', 'hoi4_get_server_status'} <= set(CORE)
    core = make_presenter(tmp_path, {'current.hoi4': small_save(), 'ironman.hoi4': BINARY_SAVE}, tools='core')
    for name in ('hoi4_list_saves', 'hoi4_get_server_status'):
        wire, _, is_error = core.call(name, {})
        assert not is_error, wire
    # The newest save is binary: the help sends the model to the save list, which it can call.
    wire, _, is_error = core.call('hoi4_get_campaign_briefing', {})
    assert is_error and wire['error']['code'] == 'BINARY_SAVE', wire
    assert 'hoi4_list_saves' in wire['error']['help'] and named_tools(wire['error']['help']) <= set(core.enabled)
    # No game files: the warning on every result points at the status tool, which it can call.
    wire, _, is_error = core.call('hoi4_get_wars', {'save_name': 'current.hoi4'})
    assert not is_error, wire
    warnings = json.dumps(wire['warnings'])
    assert 'GAME_FILES_NOT_FOUND' in warnings and named_tools(warnings) <= set(core.enabled)


# finding claims2-05
def test_core_session_instructions_prompts_and_error_help_name_only_offered_tools(tmp_path):
    server, presenter, _ = server_for(tmp_path, saves={}, tools='core')      # an empty save folder

    async def body(client):
        init = client.handshake
        offered = {tool.name for tool in (await client.list_tools()).tools}
        prompts = {}
        for prompt in (await client.list_prompts()).prompts:
            prompts[prompt.name] = (await client.get_prompt(prompt.name, {})).messages[0].content.text
        refused = await client.call_tool('hoi4_get_sea_control', {})
        no_saves = await client.call_tool('hoi4_get_campaign_briefing', {})
        return init.instructions, offered, prompts, json.loads(refused.content[0].text), json.loads(no_saves.content[0].text)

    told, offered, prompts, refused, no_saves = in_session(server, body)
    assert offered == set(CORE) and 'hoi4_get_sea_control' not in offered
    assert refused['error']['code'] == 'TOOL_NOT_ENABLED'
    assert named_tools(told) <= offered
    assert prompts and all(named_tools(text) <= offered for text in prompts.values()), prompts
    assert no_saves['error']['code'] == 'NO_SAVES'
    assert named_tools(no_saves['error']['help'] + ' ' + no_saves['error']['message']) <= offered


# finding protocol-03
def test_guide_and_prompts_are_built_for_the_enabled_tools(tmp_path):
    server, presenter, _ = server_for(tmp_path / 'core', tools='core')
    assert named_tools(resource_text(server, 'hoi4://guide')) <= set(presenter.enabled)
    # The debrief prompt needs hoi4_compare_saves, which the core set leaves out: it is not offered.
    assert [prompt.name for prompt in asyncio.run(server.list_prompts())] == ['campaign_briefing']
    with pytest.raises(ProtocolError):
        asyncio.run(server.get_prompt('campaign_debrief', {}))
    # With the comparison enabled the prompt is back, and it finds the earlier save with a tool that is enabled.
    for tools, finder in (('core,hoi4_compare_saves', 'hoi4_list_saves'),
                          ('hoi4_compare_saves,hoi4_get_campaign_history', 'hoi4_get_campaign_history'),
                          ('hoi4_compare_saves', None)):
        server, presenter, _ = server_for(tmp_path / tools.replace(',', '-'), tools=tools)
        text = prompt_text(server, 'campaign_debrief')
        assert named_tools(text) <= set(presenter.enabled), (tools, text)
        assert (finder in text) if finder else ('Ask the player' in text), (tools, text)


# finding tolerance-10
def test_tool_not_enabled_names_the_same_data_elsewhere_only_where_it_exists(tmp_path):
    core = make_presenter(tmp_path / 'core', tools='core')
    navy = core.call('hoi4_get_navy', {})[0]['error']
    assert navy['code'] == 'TOOL_NOT_ENABLED' and 'hoi4_get_country_details(fields=["navy"])' in navy['help']
    sea = core.call('hoi4_get_sea_control', {})[0]['error']
    assert sea['code'] == 'TOOL_NOT_ENABLED'
    assert 'fields=' not in sea['help'] and 'No enabled tool returns the same data' in sea['help']
    # Without hoi4_get_country_details there is no other way to the navy either.
    wars_only = make_presenter(tmp_path / 'wars', tools='hoi4_get_wars')
    assert 'fields=' not in wars_only.call('hoi4_get_navy', {})[0]['error']['help']
    # Nothing in such a help text names a tool that is off.
    for name in ('hoi4_get_navy', 'hoi4_get_sea_control', 'hoi4_compare_saves'):
        help_text = core.call(name, {})[0]['error']['help']
        assert named_tools(help_text) <= set(core.enabled), help_text


# finding claims1-23
def test_instructions_route_only_to_the_tools_that_are_enabled(tmp_path):
    everything = {tool.name for tool in TOOLS}
    server, presenter, _ = server_for(tmp_path / 'all', tools='all')
    assert len(asyncio.run(server.list_tools())) == len(TOOLS) and named_tools(server.instructions) <= everything
    assert 'Sea control -> hoi4_get_sea_control' in server.instructions and 'Fleets -> hoi4_get_navy' in server.instructions

    server, presenter, _ = server_for(tmp_path / 'core', tools='core')
    offered = {tool.name for tool in asyncio.run(server.list_tools())}
    assert offered == set(CORE) and not {'hoi4_get_sea_control', 'hoi4_get_navy'} & offered
    assert named_tools(server.instructions) <= offered
    assert 'Sea control' not in server.instructions                    # no core tool answers it
    assert 'Fleets -> hoi4_get_country_details fields=["navy"]' in server.instructions

    # Any selection: a two-step route is shortened to the step that is enabled.
    assert named_tools(instructions(['hoi4_get_logistics', 'hoi4_read_logs'])) == {'hoi4_get_logistics'}
    assert 'Army supply -> hoi4_get_logistics' in instructions(['hoi4_get_logistics'])
    assert 'Routing:' not in instructions(['hoi4_read_logs'])
