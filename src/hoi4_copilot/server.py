"""MCP transport (official SDK). Tools come from catalog.py and run through present.py.

All tools are strictly read-only. The transport adds nothing to a result: one text
block of compact JSON, plus structuredContent only when HOI4_STRUCTURED_CONTENT=1.
"""
from __future__ import annotations

import asyncio
import json
import sys

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, TextContent
from mcp.types import Tool as WireTool

from . import __version__
from .catalog import INSTRUCTIONS
from .present import Presenter
from .service import Service

GUIDE = INSTRUCTIONS + (
    '\n\nMore: every tool accepts debug=true for full save provenance and timing. '
    'hoi4_get_country_details without fields is a compact overview; fields=["all"] returns every section. '
    'Arguments are forgiving (names for tags, comma lists, "latest" for the newest save) and anything not understood is an error that lists the valid choices. '
    'Settings changes and source maintenance happen only through explicit human-run CLI workflows.'
)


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


class CopilotServer(FastMCP):
    """FastMCP with the tool list and tool calls routed through the presenter.

    Overriding the two public coroutines is the single choke point: arguments reach
    present.py before any schema validation, so an imperfect call is repaired or
    answered in the server's own error format instead of a validator dump.
    """

    def __init__(self, presenter, **kwargs):
        self.presenter = presenter
        super().__init__('hoi4-copilot', instructions=INSTRUCTIONS, **kwargs)

    async def list_tools(self):
        return [wire_tool(t) for t in self.presenter.tools()]

    async def call_tool(self, name, arguments):
        wire, text, is_error = await asyncio.to_thread(self.presenter.call, name, arguments)
        return CallToolResult(content=[TextContent(type='text', text=text)],
                              structuredContent=wire if self.presenter.structured else None, isError=is_error)


def create_server(service=None, presenter=None):
    service = service or Service()
    presenter = presenter or Presenter(service)
    if presenter.unknown_tools:
        print(f'hoi4-copilot: HOI4_TOOLS names not recognised and ignored: {", ".join(presenter.unknown_tools)}', file=sys.stderr)
    mcp = CopilotServer(presenter)
    mcp._mcp_server.version = __version__

    @mcp.resource('hoi4://status', name='status', title='Server status',
                  description='Server version, save folders, save_as_binary setting, game files and cache counters as JSON (same as hoi4_get_server_status).',
                  mime_type='application/json')
    async def status_resource() -> str:
        # Off the event loop: the service lock may be held by a long save parse.
        result = await asyncio.to_thread(service.invoke, 'hoi4_get_server_status')
        return json.dumps(result, ensure_ascii=False)

    @mcp.resource('hoi4://guide', name='guide', title='How to use these tools',
                  description='Short routing guide: which tool answers which question, shared conventions and limits.',
                  mime_type='text/plain')
    def guide_resource() -> str:
        return GUIDE

    @mcp.prompt(name='campaign_briefing', title='Campaign briefing',
                description='Brief me on my campaign from the newest save: date and age of the save, then the three most important actions with evidence.')
    def campaign_briefing(objective: str = '') -> str:
        """objective: optional goal to steer the advice, e.g. "defeat France"."""
        goal = f' My objective: {objective}.' if objective.strip() else ''
        return ('Call hoi4_get_campaign_briefing for the saved player.' + goal + " Answer in the player's language (defaulting to English) with English in-game terms. "
                'State the save date and how old the save is, then rank the three most important actions, each with the number that supports it, '
                'and say which statements are observed facts and which are advice. Look at specific tools only where needed. Do not modify the server or game settings.')

    @mcp.prompt(name='campaign_debrief', title='What changed since an earlier save',
                description='Compare the newest save with an earlier one: both dates, what improved, what got worse.')
    def campaign_debrief(before_save: str = '', objective: str = '') -> str:
        """before_save: the earlier save (id or filename); objective: optional focus of the comparison."""
        goal = objective.strip() or 'Explain what improved and what deteriorated'
        pick = (f'Call hoi4_compare_saves(before_save={before_save.strip()!r}) against the newest save.' if before_save.strip()
                else 'Call hoi4_list_saves, pick the previous save of this campaign, and call hoi4_compare_saves with it as before_save.')
        return (pick + f' Objective: {goal}. State both dates, the campaign checks, the numerical changes and what remains unknown. '
                "Answer in the player's language (defaulting to English) with English in-game terms; do not infer live game progress.")

    return mcp
