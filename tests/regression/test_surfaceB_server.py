"""Regression tests for the MCP transport: prompts, resources, error codes, cancellation and start-up."""
import asyncio
import json
import os
import sys
import time

import anyio
import pytest
from mcp.shared.memory import create_client_server_memory_streams
from mcp.shared.message import SessionMessage
from mcp.types import JSONRPCMessage
from pydantic import TypeAdapter

import hoi4_copilot.saves as saves_module
from _builders_surfaceB import BINARY_SAVE, in_session, lowlevel, make_presenter, make_service, prompt_text, resource_text, server_for, small_save
from hoi4_copilot.present import Presenter
from hoi4_copilot.saves import Config, header_facts
from hoi4_copilot.server import GUIDE, ProtocolError, create_server
from hoi4_copilot.service import Service

FILE_FACTS = {'save_id', 'filename', 'format', 'bytes', 'modified_utc', 'age_seconds'}


def _two_campaigns(tmp_path, tools='all'):
    """One folder, oldest to newest: campaign A (SPR, 1940.1), another campaign (ENG, 1936.1), campaign A (SPR, 1940.8)."""
    return server_for(tmp_path, {'autosave_2.hoi4': small_save('SPR', '1940.1.1.1', 'campaign-A', political_power=100),
                                 'autosave_1.hoi4': small_save('ENG', '1936.1.1.1', 'campaign-B'),
                                 'autosave.hoi4': small_save('SPR', '1940.8.1.1', 'campaign-A'),
                                 'ironman.hoi4': BINARY_SAVE}, tools=tools)


# finding claims2-04
def test_list_saves_rows_carry_the_game_date_player_and_campaign_of_text_saves(tmp_path):
    server, presenter, service = _two_campaigns(tmp_path)
    result = service.invoke('hoi4_list_saves', {})
    assert result.get('success'), result
    rows = {row['filename']: row for row in result['data']['items']}
    game_facts = {name: {k: v for k, v in row.items() if k not in FILE_FACTS} for name, row in rows.items()}
    assert game_facts == {'autosave.hoi4': {'player': 'SPR', 'date': '1940.8.1.1', 'campaign_id': 'campaign-A'},
                          'autosave_1.hoi4': {'player': 'ENG', 'date': '1936.1.1.1', 'campaign_id': 'campaign-B'},
                          'autosave_2.hoi4': {'player': 'SPR', 'date': '1940.1.1.1', 'campaign_id': 'campaign-A'},
                          'ironman.hoi4': {}}                          # a binary save is not opened: nothing is guessed
    # Only the save's own header lines count; a key inside a block, or a cut last line, is not read.
    head = b'HOI4txt\nmeta={ date="1.1.1.1" }\nlist={\n player="XXX"\n}\nplayer="SPR"\ndate="1940.8.1.1"\ngame_unique_id="cut-in-the-mid'
    assert header_facts(head) == {'player': 'SPR', 'date': '1940.8.1.1'}


# finding invariants-18
def test_debrief_prompt_and_mismatch_help_lead_to_rows_that_identify_the_campaign(tmp_path):
    server, presenter, service = _two_campaigns(tmp_path)
    text = prompt_text(server, 'campaign_debrief')
    assert 'hoi4_list_saves' in text and 'previous save of this campaign' in text and 'campaign_id' in text
    rows = [row for row in presenter.call('hoi4_list_saves', {})[0]['data']['items'] if row['format'] == 'text']
    assert all({'date', 'player', 'campaign_id'} <= set(row) for row in rows)
    newest = rows[0]
    # The file right below the newest text save is another campaign: comparing with it is refused,
    # and the help points at the list whose rows now tell the campaigns apart.
    wire, _, is_error = presenter.call('hoi4_compare_saves', {'before_save': rows[1]['save_id'], 'save_name': newest['save_id']})
    assert is_error and wire['error']['code'] == 'CAMPAIGN_MISMATCH' and 'hoi4_list_saves' in wire['error']['help']
    # Picking as the prompt says (same player and campaign, earlier date) gives a comparison that works.
    previous = next(row for row in rows[1:] if (row['player'], row['campaign_id']) == (newest['player'], newest['campaign_id']))
    wire, _, is_error = presenter.call('hoi4_compare_saves', {'before_save': previous['save_id'], 'save_name': newest['save_id']})
    assert not is_error, wire
    assert any(m['metric'] == 'political_power' and m.get('delta') == 80 for m in wire['data']['metrics'])


# ------------------------------------------------------------------ cancellation
PARSE_SECONDS = 0.4
SAVES = 6


class Wire:
    """Raw JSON-RPC over the SDK's in-memory streams, with arrival times."""

    def __init__(self, read, write):
        self.read, self.write, self.seen = read, write, {}

    async def send(self, **message):
        # A model class in MCP SDK 1.x and a union of models in 2.x: TypeAdapter reads both.
        await self.write.send(SessionMessage(TypeAdapter(JSONRPCMessage).validate_python({'jsonrpc': '2.0', **message})))

    async def pump(self):
        async for item in self.read:
            if isinstance(item, Exception):
                raise item
            body = item.message.model_dump(by_alias=True, exclude_none=True)
            if 'id' in body and 'method' not in body:
                self.seen[body['id']] = (time.perf_counter(), body)

    async def answer(self, rid, timeout=60):
        with anyio.fail_after(timeout):
            while rid not in self.seen:
                await anyio.sleep(0.01)
        return self.seen[rid]


async def _raw_session(service, script):
    server = lowlevel(create_server(service, Presenter(service, budget=36000, structured=False, tools='all')))
    async with create_client_server_memory_streams() as ((client_read, client_write), (server_read, server_write)):
        async with anyio.create_task_group() as group:
            group.start_soon(lambda: server.run(server_read, server_write, server.create_initialization_options()))
            wire = Wire(client_read, client_write)
            group.start_soon(wire.pump)
            await wire.send(id=1, method='initialize', params={'protocolVersion': '2025-06-18', 'capabilities': {},
                                                               'clientInfo': {'name': 'regression', 'version': '0'}})
            await wire.answer(1)
            await wire.send(method='notifications/initialized')
            try:
                return await script(wire)
            finally:
                group.cancel_scope.cancel()


def _history_call(rid):
    return dict(id=rid, method='tools/call', params={'name': 'hoi4_get_campaign_history', 'arguments': {'limit': SAVES}})


# finding protocol-01
def test_a_cancelled_call_stops_parsing_saves_and_frees_the_server(tmp_path, monkeypatch):
    service = make_service(tmp_path, {f'A_{month}.hoi4': small_save(date=f'1940.{month}.1.1') for month in range(1, SAVES + 1)})
    real_parse = saves_module.parse

    def slow_parse(text):                                               # stands in for the seconds a real save takes
        time.sleep(PARSE_SECONDS)
        return real_parse(text)
    monkeypatch.setattr(saves_module, 'parse', slow_parse)

    async def script(wire):
        # A client that gives up on the history three times, then asks for the status.
        for rid in (2, 3, 4):
            await wire.send(**_history_call(rid))
            await anyio.sleep(0.15)                                     # a save is being parsed
            await wire.send(method='notifications/cancelled', params={'requestId': rid, 'reason': 'user pressed stop'})
            # MCP SDK 1.x answers a cancelled request with an error. SDK 2.x sends nothing, as the specification says.
            try:
                _, gone = await wire.answer(rid, timeout=1)
            except TimeoutError:
                gone = None
            assert gone is None or 'error' in gone, gone
        asked = time.perf_counter()
        await wire.send(id=5, method='tools/call', params={'name': 'hoi4_get_server_status', 'arguments': {}})
        answered, status = await wire.answer(5)
        await anyio.sleep(PARSE_SECONDS + 0.3)                          # the save a worker was parsing when it was told to stop is done
        settled = service.repository.loads
        await anyio.sleep(PARSE_SECONDS + 0.3)                          # a worker that had not stopped would parse the next one
        return answered - asked, status, settled

    waited, status, settled = anyio.run(_raw_session, service, script)
    assert status['result'].get('isError') is not True, status
    assert service.repository.loads == settled, 'a cancelled call went on parsing saves'
    # Each abandoned call finishes at most the save it was parsing; unstopped, the three would parse 18 times.
    assert settled <= SAVES, f'{settled} saves were parsed for three cancelled calls'
    assert waited < (SAVES - 1) * PARSE_SECONDS, f'the status waited {waited:.2f} s behind cancelled calls'


# finding protocol-06
def test_status_resource_is_json_safe_text_in_the_shape_of_the_status_tool(tmp_path):
    odd = tmp_path / 'caf\udce9-data'                                   # what a path with a non-UTF-8 byte looks like in Python
    service = Service(Config(data_dir=odd, save_dirs=(tmp_path / 'saves',)))
    server = create_server(service, Presenter(service, structured=False, tools='hoi4_get_wars'))   # the status tool itself is off
    text = resource_text(server, 'hoi4://status')
    text.encode('utf-8')                                                # a lone surrogate would end the stdio writer
    status = json.loads(text)
    assert set(status) == {'success', 'data', 'notes'} and status['success'] is True
    assert 'replaced' in status['notes'][0]                             # the unwritable character is replaced, and that is said
    assert status['data']['server'] == 'hoi4-copilot' and 'caf' in status['data']['data_dir']
    # finding surface-04: the settings in force are there, as in the tool's answer
    assert status['data']['tools']['enabled'] == ['hoi4_get_wars'] and status['data']['tools']['response_budget_chars'] > 0
    assert 'elapsed_ms' not in status                                   # the tool's envelope, not the service's


# finding protocol-13
def test_unknown_resource_prompt_and_prompt_argument_get_the_specified_error_codes(tmp_path):
    server, _, _ = server_for(tmp_path)

    async def body(client):
        errors = []
        for request in (lambda: client.read_resource('hoi4://nope'), lambda: client.get_prompt('nope', {}),
                        lambda: client.get_prompt('campaign_briefing', {'bogus': 'x'})):
            with pytest.raises(ProtocolError) as caught:
                await request()
            errors.append(caught.value.error)
        return errors

    resource, prompt, argument = in_session(server, body)
    assert resource.code == -32002 and 'hoi4://status' in resource.message      # resource not found, with the ones that exist
    assert prompt.code == -32602 and 'campaign_briefing' in prompt.message      # invalid params, with the prompts that exist
    assert argument.code == -32602 and "'bogus'" in argument.message and 'objective' in argument.message
    assert all('pydantic' not in e.message and '<locals>' not in e.message for e in (resource, prompt, argument))


# finding claims2-16
@pytest.mark.parametrize('name', ['D:\\Games\\Hearts of Iron IV\\save games\\autosave.hoi4',
                                  'Spain\'s "big" war.hoi4'])
def test_before_save_reaches_the_prompt_unchanged_and_a_misspelt_argument_is_named(tmp_path, name):
    server, _, _ = server_for(tmp_path)

    async def body(client):
        text = (await client.get_prompt('campaign_debrief', {'before_save': name})).messages[0].content.text
        with pytest.raises(ProtocolError) as caught:
            await client.get_prompt('campaign_debrief', {'before': name})
        return text, str(caught.value)

    text, refusal = in_session(server, body)
    assert 'hoi4_compare_saves' in text and name in text, text[:200]
    assert 'before_save' in refusal and 'pydantic' not in refusal and '<locals>' not in refusal


def _prompt_arguments(tmp_path):
    server, _, _ = server_for(tmp_path)
    return {(prompt.name, argument.name): argument.description for prompt in asyncio.run(server.list_prompts()) for argument in prompt.arguments}


# finding protocol-12
def test_every_prompt_argument_is_advertised_with_a_description(tmp_path):
    arguments = _prompt_arguments(tmp_path)
    assert set(arguments) == {('campaign_briefing', 'objective'), ('campaign_debrief', 'before_save'), ('campaign_debrief', 'objective')}
    assert all((description or '').strip() for description in arguments.values()), arguments


# finding surface-21
def test_before_save_description_says_what_to_pass(tmp_path):
    description = _prompt_arguments(tmp_path)[('campaign_debrief', 'before_save')]
    assert 'save id or filename' in description and 'hoi4_list_saves' in description


_dotenv = {'on': False, 'opened': []}


def _on_open(event, args):
    if _dotenv['on'] and event == 'open' and args and isinstance(args[0], (str, bytes, os.PathLike)):
        if os.path.basename(os.fsdecode(args[0])) == '.env':
            _dotenv['opened'].append(os.fsdecode(args[0]))


sys.addaudithook(_on_open)   # an audit hook cannot be removed; the flag keeps it inert outside the test


# finding security-22
def test_starting_the_server_does_not_open_dotenv_in_the_working_directory(tmp_path, monkeypatch):
    project = tmp_path / 'client-project'
    project.mkdir()
    (project / '.env').write_text('FASTMCP_DEBUG=true\nFASTMCP_LOG_LEVEL=DEBUG\n', encoding='utf-8')
    monkeypatch.chdir(project)
    service = make_service(tmp_path)
    _dotenv['opened'].clear()
    _dotenv['on'] = True
    try:
        server = create_server(service, Presenter(service, structured=False, tools='all'))
    finally:
        _dotenv['on'] = False
    assert _dotenv['opened'] == []
    assert server.settings.debug is False and server.settings.log_level == 'INFO'


# finding performance-16
def test_structured_content_repeats_the_text_block_and_the_budget_counts_the_text(tmp_path):
    import hoi4_copilot.server as server_module
    assert 'twice' in server_module.__doc__ and 'HOI4_STRUCTURED_CONTENT' in server_module.__doc__
    server, presenter, _ = server_for(tmp_path, budget=4000, structured=True)

    async def body(client):
        return await client.call_tool('hoi4_get_country_details', {'fields': ['all']})

    result = in_session(server, body)
    text = result.content[0].text
    assert len(result.content) == 1 and len(text) <= presenter.budget
    structured = result.model_dump(by_alias=True)['structuredContent']  # the wire name; the Python attribute differs between SDK lines
    assert structured == json.loads(text)                               # the same data a second time, outside the budget


# finding claims2-17
def test_guide_describes_argument_repair_as_the_server_does_it(tmp_path):
    assert 'anything not understood' not in GUIDE and 'source maintenance' not in GUIDE
    assert 'An unknown argument name or an invalid choice is an error that lists the valid ones' in GUIDE
    assert 'an unknown name in fields next to a valid one is dropped with a note' in GUIDE
    presenter = make_presenter(tmp_path)
    wire, _, is_error = presenter.call('hoi4_get_country_details', {'colour': 'red'})
    assert is_error and wire['error']['code'] == 'UNKNOWN_ARGUMENT' and 'fields' in wire['error']['valid']
    wire, _, is_error = presenter.call('hoi4_lookup_game_data', {'query': 'x', 'kind': 'no_such_kind'})
    assert is_error and 'decision' in wire['error']['valid']
    wire, _, is_error = presenter.call('hoi4_get_country_details', {'fields': ['politics', 'bogus']})
    assert not is_error and any('ignored unknown fields: bogus' in note for note in wire['notes'])
    wire, _, is_error = presenter.call('hoi4_get_country_details', {'tag': 'none', 'save_name': 'latest'})
    assert not is_error and wire['data']['tag'] == 'SPR' and wire['save']['file'] == 'current.hoi4'
