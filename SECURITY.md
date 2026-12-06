# Security

HOI4 Co-Pilot runs on your own computer, reads Hearts of Iron IV saves, the game's files
and the game's log files, and hands what it reads to the AI assistant you connected. It
opens no network connection of its own and its tools change nothing on disk. The exact
boundaries are described in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#what-the-server-may-read).

## Supported versions

Fixes are made on the newest release only. Update before reporting
(see [docs/INSTALL.md](docs/INSTALL.md#updating)).

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Use GitHub's private reporting instead: on the repository page open **Security**, then
**Report a vulnerability**. Describe what an attacker could read, change or run, the
version, your operating system, and the smallest steps that show it.

This is a hobby project maintained in spare time, so an answer can take a while.

## What counts

- A tool, resource or prompt that reads a file outside the configured save folders, the
  game folder and the game's log folder.
- Anything that makes the server write, delete or execute something.
- The installer changing a file other than the ones it announces (its own folder and the
  assistant settings file it shows before writing).
- A crafted save or game file that makes the server hang or use unbounded memory.

A wrong number or a missing value in an answer is a normal bug: please open an ordinary issue.
