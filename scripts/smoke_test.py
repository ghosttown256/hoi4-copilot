#!/usr/bin/env python3
# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Start the server as an assistant does (MCP over stdio) and check what comes back.

    python scripts/smoke_test.py --synthetic    the bundled sample campaign; reads nothing else on this computer
    python scripts/smoke_test.py                the player's own newest save and game files

It tests the hoi4_copilot package that this Python would import: the installed one, or the
src/ folder of a checkout (bare, on PYTHONPATH or installed with pip -e). Works with MCP SDK
1.x and 2.x. Prints one JSON line and
exits 0 on success; on failure it prints what went wrong, with the server's own messages.
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'src').resolve()
_spec = importlib.util.find_spec('hoi4_copilot')
# True when the package comes from this checkout's src/ folder rather than from an installed copy.
FROM_SOURCE = _spec is None or not _spec.origin or SOURCE in Path(_spec.origin).resolve().parents
if _spec is None:
    sys.path.insert(0, str(SOURCE))

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

from hoi4_copilot import __version__  # noqa: E402
from hoi4_copilot.catalog import TOOLS  # noqa: E402


class Failed(Exception):
    pass


def check(condition, message):
    """An explicit check: unlike assert it also runs under python -O."""
    if not condition:
        raise Failed(message)


def field(obj, *names):
    """An attribute under its SDK 1.x (camelCase) or SDK 2.x (snake_case) name."""
    for name in names:
        if hasattr(obj, name):
            return getattr(obj, name)
    raise Failed('The MCP SDK object %s has none of the fields %s.' % (type(obj).__name__, ', '.join(names)))


def wire(entry):
    return entry.model_dump(mode='json', by_alias=True, exclude_none=True)


def payload(result):
    """The JSON a model sees: exactly one text block."""
    check(len(result.content) == 1 and result.content[0].type == 'text', 'A tool result must be exactly one text block.')
    return json.loads(result.content[0].text)


def is_error(result):
    return bool(field(result, 'isError', 'is_error'))


def server_environment(synthetic, folder):
    """The server's environment: the player's own, or one that can only see the sample campaign."""
    env = {key: value for key, value in os.environ.items()
           if not (synthetic and key.startswith('HOI4_')) and key not in ('HOI4_TOOLS', 'HOI4_MAX_RESPONSE_CHARS', 'HOI4_STRUCTURED_CONTENT')}
    if synthetic:
        saves = folder / 'save games'
        game = folder / 'no game installed'
        saves.mkdir()
        game.mkdir()   # an existing, empty folder: the default game locations are not searched
        shutil.copyfile(ROOT / 'tests' / 'fixtures' / 'campaign.hoi4', saves / 'test.hoi4')
        env.update(HOI4_DATA_DIR=str(folder), HOI4_SAVE_DIRS=str(saves), HOI4_GAME_DIR=str(game))
    arguments = ['-X', 'utf8', '-m', 'hoi4_copilot.cli', 'serve']
    if FROM_SOURCE:
        env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(SOURCE), env.get('PYTHONPATH')]))
    else:
        arguments.insert(0, '-I')   # as the installer configures assistants: the installed package only
    return StdioServerParameters(command=sys.executable, args=arguments, env=env)


async def run(synthetic, server_log):
    with tempfile.TemporaryDirectory(prefix='hoi4-smoke-') as folder:
        parameters = server_environment(synthetic, Path(folder))
        async with stdio_client(parameters, errlog=server_log) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                init = await session.initialize()
                tools = (await session.list_tools()).tools
                resources = (await session.list_resources()).resources
                prompts = (await session.list_prompts()).prompts
                info = field(init, 'serverInfo', 'server_info')
                check(info.version == __version__, 'The server reports version %s; the package is %s.' % (info.version, __version__))
                check(init.instructions and len(init.instructions) <= 1500, 'The server instructions are missing or longer than 1,500 characters.')
                check([tool.name for tool in tools] == [tool.name for tool in TOOLS], 'The advertised tools differ from catalog.py.')
                for tool in tools:
                    schema = field(tool, 'inputSchema', 'input_schema')
                    check(tool.annotations and field(tool.annotations, 'readOnlyHint', 'read_only_hint'), tool.name + ' is not marked read-only.')
                    check(tool.title and tool.description and all('description' in parameter for parameter in schema['properties'].values()),
                          tool.name + ' lacks a title, a description or a parameter description.')
                check(len(resources) == 2 and len(prompts) == 2, 'Expected 2 resources and 2 prompts.')
                check(all(entry.description for entry in list(resources) + list(prompts)), 'A resource or prompt has no description.')
                if synthetic:
                    catalog = json.loads((ROOT / 'docs' / 'tool-catalog.json').read_text(encoding='utf-8'))
                    for name, entries in (('tools', tools), ('resources', resources), ('prompts', prompts)):
                        check([wire(entry) for entry in entries] == catalog[name],
                              'The live %s differ from docs/tool-catalog.json; run scripts/generate_catalog.py.' % name)
                    check(init.instructions == catalog['instructions'] and catalog['version'] == __version__,
                          'docs/tool-catalog.json is out of date; run scripts/generate_catalog.py.')

                status = await session.call_tool('hoi4_get_server_status', {})
                check(not is_error(status) and payload(status)['success'], 'hoi4_get_server_status failed.')
                check(field(status, 'structuredContent', 'structured_content') is None, 'Structured content was sent although it is switched off.')
                summary = dict(success=True, python=sys.version.split()[0], server=info.name, version=info.version,
                               protocol=field(init, 'protocolVersion', 'protocol_version'), tools=len(tools),
                               resources=len(resources), prompts=len(prompts), synthetic=synthetic)
                if synthetic:
                    briefing = await session.call_tool('hoi4_get_campaign_briefing', {})
                    body = payload(briefing)
                    check(not is_error(briefing) and body['data']['tag'] == 'SPR' and body['save']['date'] == '1940.8.1.1',
                          'The sample campaign was not read as Spain on 1940.8.1.1.')
                    check(list(body)[:2] == ['success', 'save'], 'A result must start with success and save.')
                    tolerant = await session.call_tool('hoi4_get_country_details', {'country': 'spr', 'fields': 'politics', 'limit': '5', 'save_name': None})
                    check(not is_error(tolerant) and 'politics' in payload(tolerant)['data']['sections'], 'Loosely written arguments were not repaired.')
                    for arguments, tool, code in (({'tag': 'XXX'}, 'hoi4_get_country_details', 'COUNTRY_NOT_FOUND'),
                                                  ({'bogus': 1}, 'hoi4_get_wars', 'UNKNOWN_ARGUMENT'),
                                                  ({}, 'hoi4_no_such_tool', 'UNKNOWN_TOOL')):
                        answer = await session.call_tool(tool, arguments)
                        error = payload(answer).get('error', {})
                        check(is_error(answer) and error.get('code') == code and error.get('help'), '%s did not answer %s with help.' % (tool, code))
                    summary.update(fixture_player=body['data']['tag'], fixture_date=body['save']['date'])
                else:
                    saves = await session.call_tool('hoi4_list_saves', {})
                    check(not is_error(saves), 'hoi4_list_saves failed: ' + saves.content[0].text[:400])
                    briefing = await session.call_tool('hoi4_get_campaign_briefing', {})
                    check(not is_error(briefing), 'hoi4_get_campaign_briefing failed: ' + briefing.content[0].text[:400])
                    summary.update(save_date=payload(briefing)['save']['date'])
                return summary


def reasons(error):
    """The underlying messages of an exception, without the layers of task groups around them."""
    inner = getattr(error, 'exceptions', None)
    if inner:
        return [reason for item in inner for reason in reasons(item)]
    return ['%s: %s' % (type(error).__name__, error)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--synthetic', action='store_true', help='use only the bundled sample campaign')
    options = parser.parse_args(argv)
    with tempfile.TemporaryFile('w+', encoding='utf-8', errors='replace') as server_log:
        try:
            print(json.dumps(asyncio.run(run(options.synthetic, server_log))))
            return 0
        except Exception as error:   # one clear report, whatever failed
            server_log.seek(0)
            said = [line.rstrip() for line in server_log.read().splitlines() if line.strip()][-15:]
            print('Smoke test failed: ' + '; '.join(dict.fromkeys(reasons(error))), file=sys.stderr)
            if said:
                print('The server said:\n  ' + '\n  '.join(said), file=sys.stderr)
            print('(Tested: %s.)' % ('the src/ folder of this checkout' if FROM_SOURCE else 'the installed package'), file=sys.stderr)
            return 1


if __name__ == '__main__':
    sys.exit(main())
