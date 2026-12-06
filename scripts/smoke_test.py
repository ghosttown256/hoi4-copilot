#!/usr/bin/env python3
"""Real MCP initialize/catalog/call checks over stdio; synthetic mode never reads personal saves.

The result of a tool call is read the way a model reads it: one text block of JSON.
"""
from __future__ import annotations
import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from hoi4_copilot import __version__  # noqa: E402
from hoi4_copilot.catalog import TOOLS  # noqa: E402


def payload(result):
    """The JSON a model sees: exactly one text block."""
    assert len(result.content)==1 and result.content[0].type=='text',result.content
    return json.loads(result.content[0].text)


async def run(synthetic=False):
    with tempfile.TemporaryDirectory(prefix='hoi4-smoke-') as task_dir:
        env=dict(os.environ)
        for name in ('HOI4_TOOLS','HOI4_MAX_RESPONSE_CHARS','HOI4_STRUCTURED_CONTENT'):env.pop(name,None)
        if synthetic:
            data=Path(task_dir);saves=data/'save games';saves.mkdir()
            shutil.copyfile(ROOT/'tests/fixtures/campaign.hoi4',saves/'test.hoi4')
            env['HOI4_DATA_DIR']=str(data);env['HOI4_SAVE_DIRS']=str(saves)
        params=StdioServerParameters(command=sys.executable,args=['-m','hoi4_copilot.cli','serve'],env=env)
        async with stdio_client(params) as (reader,writer):
            async with ClientSession(reader,writer) as session:
                init=await session.initialize();tools=await session.list_tools();resources=await session.list_resources();prompts=await session.list_prompts()
                assert init.serverInfo.version==__version__,init.serverInfo.version
                assert init.instructions and len(init.instructions)<=1500
                assert [t.name for t in tools.tools]==[t.name for t in TOOLS]
                assert all(t.annotations and t.annotations.readOnlyHint for t in tools.tools)
                assert all(t.title and t.description and all('description' in p for p in t.inputSchema['properties'].values()) for t in tools.tools)
                assert len(resources.resources)==2 and len(prompts.prompts)==2
                assert all(r.description for r in resources.resources) and all(p.description for p in prompts.prompts)
                status=await session.call_tool('hoi4_get_server_status',{})
                assert not status.isError and payload(status)['success'] and status.structuredContent is None
                if synthetic:
                    briefing=await session.call_tool('hoi4_get_campaign_briefing',{})
                    body=payload(briefing)
                    assert not briefing.isError and body['data']['tag']=='SPR' and body['save']['date']
                    assert list(body)[:2]==['success','save']
                    tolerant=await session.call_tool('hoi4_get_country_details',{'country':'spr','fields':'politics','limit':'5','save_name':None})
                    assert not tolerant.isError and 'politics' in payload(tolerant)['data']['sections']
                    error=await session.call_tool('hoi4_get_country_details',{'tag':'XXX'})
                    assert error.isError and payload(error)['error']['code']=='COUNTRY_NOT_FOUND' and payload(error)['error']['help']
                    unknown=await session.call_tool('hoi4_get_wars',{'bogus':1})
                    assert unknown.isError and payload(unknown)['error']['code']=='UNKNOWN_ARGUMENT'
                    missing=await session.call_tool('hoi4_no_such_tool',{})
                    assert missing.isError and payload(missing)['error']['code']=='UNKNOWN_TOOL'
                else:
                    saves=await session.call_tool('hoi4_list_saves',{})
                    assert not saves.isError
                    briefing=await session.call_tool('hoi4_get_campaign_briefing',{})
                    assert not briefing.isError,briefing.content
                    assert payload(briefing)['save']['date']
                print(json.dumps(dict(success=True,python=sys.version.split()[0],server=init.serverInfo.name,version=init.serverInfo.version,protocol=init.protocolVersion,tools=len(tools.tools),resources=len(resources.resources),prompts=len(prompts.prompts),synthetic=synthetic)))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--synthetic',action='store_true');a=p.parse_args()
    asyncio.run(run(a.synthetic))
