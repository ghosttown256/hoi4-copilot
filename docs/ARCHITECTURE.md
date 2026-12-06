# Architecture and maintained invariants

Back to the [README](../README.md). Related: [install](INSTALL.md), [known issues](KNOWN-ISSUES.md).

```text
MCP Client (Claude, Codex, ChatGPT, Antigravity, etc.)
        │ stdio MCP (official Python SDK 1.28.1)
        ▼
server.py — transport only: tool list from catalog.py, one text block per result, isError
        │ bounded async thread dispatch
        ▼
present.py — the model-facing layer: tool-name and argument repair, model-facing
        │      defaults, response budget, slim envelope, one error format
        │      (catalog.py: titles, descriptions, parameters, limits as data)
        ▼
service.py — serialized requests, routing, country and save resolution,
        │      status/logs and the full provenance envelope
        │
        ├─ saves.py — confined roots, actual latest selection, stable read,
        │             explicit formats, bounded ZIP decode, two-snapshot cache
        │
        └─ intelligence.py — country/world projections, metrics, alerts,
              │               relationships, comparisons, history
              ▼
        clausewitz.py — lazy immutable text spans and direct-child indexes

Explicit CLI workflows (not MCP tools):
  cli.py configure-text-saves → preview or --apply with exact backup
  scripts/ → install, client merge, skills, integrity
```

## Why spans

A save can contain tens or hundreds of megabytes. Constructing a Python object
for every scalar in the entire file amplifies memory use. The parser indexes
direct children and retains nested blocks as start/end spans into one immutable
string. It expands only the blocks needed by a query. Compiled structural regexes
skip ordinary text, ignoring quoted/comment braces. Duplicate keys and bare lists
are preserved rather than collapsed into an ordinary dict.

This is a practical reader for the observed save layouts, not a complete
Clausewitz language implementation or an HOI4 engine. Empty saved enum assignments,
shared-focus pairs, scientific numbers, escaped strings, CRLF and irregular
indentation have regressions. Malformed/incomplete blocks produce explicit errors.

## Public API

The project follows Semantic Versioning for three things:

1. **The tool catalog**: the 27 read-only tool names, their parameters and defaults as
   published in [tool-catalog.json](tool-catalog.json), which is generated from
   `catalog.py` and compared with the live server by a test.
2. **The wire contract** (`schema_version` "1.0"): one text block of compact JSON;
   success is `success`, `save` (`file`, `date`, `player`, `age`, optional
   `stale`), optional `warnings` and `notes`, then `data`; failure is `success:
   false` with `error.code`, `error.message`, `error.help` and MCP `isError`.
   `schema_version` changes only when this envelope changes; it is returned with
   `debug=true` and in the server status.
3. **The result shapes inside `data`**: keys may be added; an existing key is not renamed,
   removed or restructured without a major version.

`Service.invoke(name, args)` is the internal seam below the presentation layer:
it keeps the full envelope (`success`, `data`, `save` with every provenance field,
`warnings`, `notes`, `elapsed_ms`, `schema_version`) and its own defaults, and is
what the CLI and scripts call.

## Data contract

Through MCP a successful call carries success/save/data, plus warnings and notes
when there are any; `debug=true` adds the full provenance, elapsed_ms and
schema_version. `structuredContent` is sent only with `HOI4_STRUCTURED_CONTENT=1`;
application failures set isError. The source is
always a saved snapshot. Exact game values, arithmetic projections, thresholds
and advice are kept distinct. Raw values remain raw where units/semantics have
not been established. Metadata includes file identity and campaign ID; reports
omit personal player-name and installation-path fields.

Arrays with row limits expose total/returned/truncated when they were cut; raw
sections and searches have explicit continuation offsets. Unknown values are
omitted (a missing key means unknown, never zero). An absent
layout is not proof of zero units, no wars or disabled DLC. Factory totals remain
null if any line omits a count; observed sums and missing-record counts are also
provided. They are lower-coverage observations, not installed industrial capacity.

## Read boundaries and cache identity

Only explicitly configured save directories are scanned. Paths outside roots,
absolute requested names and traversal are rejected; filenames must resolve
unambiguously. Symlinked save entries outside configured roots are excluded.
Files are read with size caps and before/after inode/size/time checks. A changing
save is retried once, then rejected. ZIP contents are never extracted.

Cache keys include path, device/inode, size, nanosecond mtime and ctime. Loaded
bytes receive SHA-256 provenance. Identical-size replacement cannot reuse the old
parse merely because the text length matches. At most two snapshots are retained,
with an additional aggregate source-text cap; parser object overhead is additional.
The service lock ensures coherent use of mutable caches; blocking parsing runs
off the protocol event loop. There is no hot-reload of implementation modules.

Save decoding is limited to 512 MiB source/decompressed data, 16 ZIP members and
a 500:1 gamestate compression ratio. Searches scan at most 4 MiB per page and log
tails read at most 256 KiB per file. One result through MCP is at most
`HOI4_MAX_RESPONSE_CHARS` characters (default 36,000); a larger one is retried with
a lower row limit, or refused with advice. Source-text memory can still be substantial
for large saves; limits are deliberate, not claims of zero-copy total memory.

## Source protection

The runtime is strictly read-only: it exposes no file-write, exec, capture or
source-edit tool, and it cannot change the game through its catalog. `launch.command` starts
Python with `-P`, so the client's working directory cannot shadow the release. Installed source is read-only by file mode and
launch checks a release hash manifest. These are protections against accidental
changes, not identity-based authentication against an owner with shell access.
Companion skills provide prompt guidance only; they are not an authorization boundary.

Client configuration writers and the optional settings writer are explicit CLI
steps with preview/apply behavior and backups. They are not registered MCP tools.
No private client backups or saves belong in release artifacts.

## Dependency choice

MCP SDK **1.28.1** is intentionally pinned and tested. The current SDK v2 changes
imports and protocol behavior; changing Python versions is not a reason to make
an untested SDK major migration. Runtime dependencies are locked with hashes.
Verified on Python 3.15.2 with the synthetic test suite and the official MCP
stdio smoke test; supports Python 3.11+ across Windows, Linux, and macOS.
The SDK negotiates MCP revisions 2024-11-05 to 2025-11-25.

Official reference: [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk),
[v2 migration notes](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/migration.md).

## Known limits

No binary melt/decode, Ironman conversion, real-time memory, automatic saves,
clicking, console commands, game installation, auto-play, hosted server, network
API, or mod-development actions exist. Full global war grouping, complete
designer combat stats, localization of all IDs, enemy intel parity and all modded
save layouts are not promised. A reference save validates observed structures;
it cannot establish support for all patches/DLC/mods.

