# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""MCP transport (official SDK). Tools come from catalog.py and run through present.py.

All tools are strictly read-only. The transport adds nothing to a result: one text
block of compact JSON. With HOI4_STRUCTURED_CONTENT=1 the same data is sent a second
time as structuredContent, so a host that forwards both blocks receives up to twice
HOI4_MAX_RESPONSE_CHARS; the response budget counts the text block.
"""
from __future__ import annotations

import asyncio
import sys
from typing import Annotated

try:  # MCP SDK 2.x
    from mcp.server.mcpserver import MCPServer as _SdkServer
    SDK_MAJOR = 2
except ModuleNotFoundError:  # MCP SDK 1.x
    from mcp.server.fastmcp import FastMCP as _SdkServer
    SDK_MAJOR = 1
try:  # MCP SDK 2.x
    from mcp.shared.exceptions import MCPError as ProtocolError
except ImportError:  # MCP SDK 1.x
    from mcp.shared.exceptions import McpError as ProtocolError
from mcp.types import INVALID_PARAMS, CallToolResult, ErrorData
from mcp.types import Tool as WireTool
from pydantic import Field

from . import __version__, cancellation
from .catalog import BY_NAME, instructions
from .present import Presenter
from .service import Service

RESOURCE_NOT_FOUND = -32002   # the code the MCP specification gives for an unknown resource


def protocol_error(code, message, data=None):
    """A JSON-RPC error for the client. SDK 1.x wraps an ErrorData; SDK 2.x takes the parts."""
    if SDK_MAJOR >= 2:
        return ProtocolError(code, message, data)
    return ProtocolError(ErrorData(code=code, message=message, data=data))


def guide(enabled=None):
    """The text of hoi4://guide for the tools that are enabled (all of them when enabled is None)."""
    on = set(BY_NAME) if enabled is None else set(enabled)
    return instructions(enabled) + (
        '\n\nMore: every tool accepts debug=true for full save provenance and timing. '
        + ('hoi4_get_country_details without fields is a compact overview; fields=["all"] returns every section. ' if 'hoi4_get_country_details' in on else '')
        + 'Arguments are forgiving (names for tags, comma lists, "latest" for the newest save; null, "none" or "" count as omitted). '
        'An unknown argument name or an invalid choice is an error that lists the valid ones; an unknown name in fields next to a valid one is dropped with a note. '
        'The server changes no settings: the one settings change it knows (text saves) is a CLI command the player runs.'
    )


GUIDE = guide()


def ignore_working_directory_dotenv():
    """Keep the SDK from opening ".env" in the working directory.

    The MCP client chooses that directory (often a project folder), and this server reads
    only the configured HOI4 folders. The SDK's settings class names the file itself, so
    the name is cleared there; an SDK without that class has nothing to clear.
    """
    try:
        from mcp.server.fastmcp.server import Settings
        Settings.model_config['env_file'] = None
    except (ImportError, AttributeError, KeyError, TypeError):
        pass


def wire_tool(tool):
    """A catalog entry as the MCP tool definition a client receives."""
    meta = {}
    if tool.entry:
        # Hosts that defer tool definitions are asked to keep the entry points loaded.
        meta['anthropic/alwaysLoad'] = True
        meta['antigravity/alwaysLoad'] = True
    data = {
        'name': tool.name,
        'title': tool.title,
        'description': tool.description,
        'inputSchema': tool.input_schema(),
        'annotations': {'title': tool.title, 'readOnlyHint': tool.read_only, 'destructiveHint': False,
                        'idempotentHint': tool.read_only, 'openWorldHint': False},
    }
    if meta:
        data['_meta'] = meta
    return WireTool.model_validate(data)


class CopilotServer(_SdkServer):
    """The SDK server (FastMCP in SDK 1.x, MCPServer in 2.x) with the tool list and tool calls routed through the presenter.

    Overriding the public coroutines is the single choke point: arguments reach
    present.py before any schema validation, so an imperfect call is repaired or
    answered in the server's own error format instead of a validator dump. Unknown
    resources, prompts and prompt arguments get the error codes of the MCP specification.
    """

    def __init__(self, presenter, **kwargs):
        self.presenter = presenter
        ignore_working_directory_dotenv()
        if SDK_MAJOR >= 2:
            kwargs.setdefault('version', __version__)
        super().__init__('hoi4-copilot', instructions=instructions(presenter.enabled), **kwargs)

    async def list_tools(self):
        return [wire_tool(t) for t in self.presenter.tools()]

    async def call_tool(self, name, arguments, *args, **kwargs):
        # SDK 2.x passes extra context arguments; the presenter needs none of them.
        cancel = cancellation.new_event()
        try:
            wire, text, is_error = await asyncio.to_thread(cancellation.run, cancel, self.presenter.call, name, arguments)
        finally:
            # Reached before the worker is done only when the request was cancelled or the client
            # went away. A thread cannot be interrupted, so it is told to stop at its next check.
            cancel.set()
        # Built from wire-format names, which both SDK lines accept (2.x renamed the Python attributes).
        result = {'content': [{'type': 'text', 'text': text}], 'isError': is_error}
        if self.presenter.structured:
            result['structuredContent'] = wire
        return CallToolResult.model_validate(result)

    async def read_resource(self, uri, *args, **kwargs):
        # SDK 2.x passes a request context as well; it goes on to the SDK unchanged.
        known = sorted(str(r.uri) for r in self._resource_manager.list_resources())
        if str(uri) not in known:
            raise protocol_error(RESOURCE_NOT_FOUND, f'Resource not found: {str(uri)[:200]}. Resources: {", ".join(known)}.', {'uri': str(uri)[:200]})
        return await super().read_resource(uri, *args, **kwargs)

    async def get_prompt(self, name, arguments=None, *args, **kwargs):
        prompt = self._prompt_manager.get_prompt(name)
        if prompt is None:
            names = ', '.join(p.name for p in self._prompt_manager.list_prompts()) or 'none in this configuration'
            raise protocol_error(INVALID_PARAMS, f'Unknown prompt: {str(name)[:100]}. Prompts: {names}.')
        valid = [a.name for a in prompt.arguments or []]
        given = arguments if isinstance(arguments, dict) else {}
        unknown = [str(k)[:40] for k in given if k not in valid]
        if unknown:
            raise protocol_error(INVALID_PARAMS, f'Prompt {name} has no argument {", ".join(repr(k) for k in unknown[:5])}. '
                                                 f'Valid arguments: {", ".join(valid) or "none"}.')
        wrong = [k for k, v in given.items() if not isinstance(v, str)]
        if wrong:
            raise protocol_error(INVALID_PARAMS, f'Prompt argument {wrong[0]} must be text.')
        return await super().get_prompt(name, given, *args, **kwargs)


def status_text(presenter):
    """The status as the hoi4_get_server_status tool words it: same shape, same JSON-safe text.

    It does not go through the tool gate, so the resource answers whatever HOI4_TOOLS enables."""
    result = presenter.service.invoke('hoi4_get_server_status')
    if not result.get('success'):
        return presenter.failure(result)[1]
    return presenter.render(presenter.shape(presenter.add_settings(result), [], False))[1]


def create_server(service=None, presenter=None):
    service = service or Service()
    presenter = presenter or Presenter(service)
    for problem in presenter.problems:      # settings that could not be used as written
        print(f'hoi4-copilot: {problem}', file=sys.stderr)
    mcp = CopilotServer(presenter)
    if SDK_MAJOR < 2:
        mcp._mcp_server.version = __version__   # SDK 1.x has no constructor argument for it
    enabled = set(presenter.enabled)

    @mcp.resource('hoi4://status', name='status', title='Server status',
                  description='Server version, save folders, save_as_binary setting, game files and cache counters as JSON (same as hoi4_get_server_status).',
                  mime_type='application/json')
    async def status_resource() -> str:
        # Off the event loop: the service lock may be held by a long save parse.
        return await asyncio.to_thread(status_text, presenter)

    @mcp.resource('hoi4://guide', name='guide', title='How to use these tools',
                  description='Short routing guide: which tool answers which question, shared conventions and limits.',
                  mime_type='text/plain')
    def guide_resource() -> str:
        return guide(presenter.enabled)

    # A prompt is offered only when the tool it tells the model to call is enabled (HOI4_TOOLS).
    if 'hoi4_get_campaign_briefing' in enabled:
        @mcp.prompt(name='campaign_briefing', title='Campaign briefing',
                    description='Brief me on my campaign from the newest save: date and age of the save, then the three most important actions with evidence.')
        def campaign_briefing(objective: Annotated[str, Field(description='Optional goal to steer the advice, e.g. "defeat France".')] = '') -> str:
            goal = f' My objective: {objective.strip()}.' if objective.strip() else ''
            return ('Call hoi4_get_campaign_briefing for the saved player.' + goal + " Answer in the player's language (defaulting to English) with English in-game terms. "
                    'State the save date and how old the save is, then rank the three most important actions, each with the number that supports it, '
                    'and say which statements are observed facts and which are advice. Look at specific tools only where needed. Do not modify the server or game settings.')

    if 'hoi4_compare_saves' in enabled:
        if 'hoi4_list_saves' in enabled:
            find = 'Call hoi4_list_saves, pick the previous save of this campaign (same player and campaign_id as the newest save, an earlier date), and call hoi4_compare_saves with it as before_save.'
        elif 'hoi4_get_campaign_history' in enabled:
            find = 'Call hoi4_get_campaign_history, pick the previous save of this campaign from its rows, and call hoi4_compare_saves with that save id as before_save.'
        else:
            find = 'Ask the player which earlier save of this campaign to compare with, then call hoi4_compare_saves with it as before_save.'

        @mcp.prompt(name='campaign_debrief', title='What changed since an earlier save',
                    description='Compare the newest save with an earlier one: both dates, what improved, what got worse.')
        def campaign_debrief(before_save: Annotated[str, Field(description='The earlier save to compare with: a save id or filename from hoi4_list_saves. Omit to let the assistant pick the previous save of this campaign.')] = '',
                             objective: Annotated[str, Field(description='Optional focus of the comparison, e.g. "industry".')] = '') -> str:
            goal = objective.strip() or 'Explain what improved and what deteriorated'
            # The name goes in as the player wrote it: quoting or escaping it would change what the model passes on.
            pick = (f'Call hoi4_compare_saves against the newest save. Pass this text unchanged as before_save: {before_save.strip()}\n' if before_save.strip() else find + ' ')
            return (pick + f'Objective: {goal}. State both dates, the campaign checks, the numerical changes and what remains unknown. '
                    "Answer in the player's language (defaulting to English) with English in-game terms; do not infer live game progress.")

    return mcp
