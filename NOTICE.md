# Notices

Copyright (c) 2026 ghosttown256

HOI4 Co-Pilot is released under the
[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE).

## Third-party software

Nothing from another project is copied into this repository. The installer downloads
the following packages from [PyPI](https://pypi.org/) into the private `.venv` folder;
each keeps its own licence.

Direct dependency:

| Package | Licence | Used for |
|---|---|---|
| [mcp](https://github.com/modelcontextprotocol/python-sdk) (Model Context Protocol SDK) | MIT | The protocol between the assistant and Co-Pilot |

Packages that the SDK itself needs (the exact versions are listed in
[requirements.lock](requirements.lock)):

| Licence | Packages |
|---|---|
| MIT | annotated-types, anyio, attrs, h11, jsonschema, jsonschema-specifications, mcp-types, pydantic, pydantic-core, pyjwt, referencing, rpds-py, truststore, typing-inspection |
| MIT-0 | cffi |
| BSD-3-Clause | click, httpcore2, httpx2, idna, pycparser, sse-starlette, starlette, uvicorn |
| Apache-2.0 | opentelemetry-api, python-multipart |
| Apache-2.0 or BSD-3-Clause | cryptography |
| PSF-2.0 | typing-extensions, pywin32 (Windows only) |

The SDK also contains an HTTP transport, which is why packages such as `starlette` and
`uvicorn` are installed. Co-Pilot does not use it: it talks to the assistant over
standard input and output only and opens no network connection.

The tests use [pytest](https://pytest.org/) (MIT). It is not needed to run Co-Pilot.

## Sample data

`tests/fixtures/campaign.hoi4` is a small made-up save written for the tests and the
installer's self-test. The repository contains no real save files and no player data.

## Trademarks

Hearts of Iron IV and Clausewitz are trademarks of Paradox Interactive AB. HOI4 Co-Pilot
is an independent fan-made tool. It is not affiliated with or endorsed by Paradox
Interactive, and it contains no game files.
