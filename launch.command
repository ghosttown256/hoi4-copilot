#!/bin/zsh
set -euo pipefail
ROOT="${0:A:h}"
export PYTHONDONTWRITEBYTECODE=1
PYTHON="$ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  print -u2 'Run install.command first, then use the launch.command inside the installed release folder.'
  exit 1
fi
# -I: the checker itself runs isolated (standard library only; nothing next to it, in the working directory or on PYTHONPATH).
"$PYTHON" -I "$ROOT/scripts/verify_integrity.py" --quiet
# -P keeps the client's working directory off sys.path, so only the verified release can be imported.
exec "$PYTHON" -P -m hoi4_copilot.cli "$@"

