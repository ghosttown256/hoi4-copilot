#!/bin/zsh
set -euo pipefail
ROOT="${0:A:h}"
PYTHON=""
for candidate in /Library/Frameworks/Python.framework/Versions/3.15/bin/python3.15 /opt/homebrew/bin/python3.15 python3.15; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(not ((3,15,2) <= sys.version_info[:3] < (3,16,0)))' 2>/dev/null; then
    PYTHON="$candidate"
    break
  fi
done
if [[ -z "$PYTHON" ]]; then
  print -u2 'Python 3.15.2 (standard build) is required. Install the universal2 macOS release from https://www.python.org/downloads/release/python-3152/ and run this file again.'
  exit 1
fi
exec "$PYTHON" "$ROOT/scripts/install.py" "$@"

