#!/usr/bin/env python3
# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Write docs/tool-catalog.json (the tool definitions exactly as a client receives them)
and refresh the tool table between the TOOLS markers in README.md."""
import asyncio
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from hoi4_copilot import SCHEMA_VERSION,__version__  # noqa: E402
from hoi4_copilot.catalog import CORE,ENTRY,TOOLS  # noqa: E402
from hoi4_copilot.present import Presenter  # noqa: E402
from hoi4_copilot.server import create_server  # noqa: E402
from hoi4_copilot.service import Service  # noqa: E402

BEGIN,END='<!-- TOOLS:BEGIN -->','<!-- TOOLS:END -->'


def dump(x):
    return x.model_dump(mode='json',by_alias=True,exclude_none=True)


async def catalog():
    service=Service()
    server=create_server(service,Presenter(service,tools='all',structured=False))
    tools=await server.list_tools();resources=await server.list_resources();prompts=await server.list_prompts()
    return {'version':__version__,'schema_version':SCHEMA_VERSION,'instructions':server.instructions,'core_tools':list(CORE),'entry_tools':list(ENTRY),
            'tools':[dump(x) for x in tools],'resources':[dump(x) for x in resources],'prompts':[dump(x) for x in prompts]}


def readme_table():
    """One row per tool: what it is for, in the first sentence of its description."""
    rows=['| Tool | Use it for | Arguments |','|---|---|---|']
    for t in TOOLS:
        first=t.description.split('. ')[0].rstrip('.')+'.'
        marks=(' ★' if t.name in ENTRY else '')+(' ◆' if t.name in CORE else '')
        rows.append(f"| `{t.name}`{marks} | {first.replace('|','/')} | {', '.join('`'+p.name+'`' for p in t.params) or '–'} |")
    rows.append('')
    rows.append(f'★ entry point (hosts that defer tools are asked to keep it loaded) · ◆ in the reduced `HOI4_TOOLS=core` set ({len(CORE)} tools). {len(TOOLS)} tools in total; every tool also accepts `debug=true`.')
    return '\n'.join(rows)


def main():
    data=asyncio.run(catalog())
    (ROOT/'docs/tool-catalog.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n', encoding='utf-8', newline='\n')
    readme=ROOT/'README.md';text=readme.read_text(encoding='utf-8');updated=False
    if BEGIN in text and END in text:
        head,rest=text.split(BEGIN,1);_,tail=rest.split(END,1)
        new=head+BEGIN+'\n'+readme_table()+'\n'+END+tail
        if new!=text:readme.write_text(new,encoding='utf-8',newline='\n')
        updated=True
    print(json.dumps({'version':__version__,'tools':len(data['tools']),'resources':len(data['resources']),'prompts':len(data['prompts']),'readme_table':updated}))


if __name__=='__main__':main()
