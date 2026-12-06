#!/bin/sh
# HOI4 Co-Pilot - Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
# HOI4 Co-Pilot installer for macOS: double-click this file in Finder.
# It does the same as running "python3 scripts/install.py" in Terminal from this folder.
cd "$(dirname "$0")" || exit 1

found=""
for candidate in python3.15 python3.14 python3.13 python3.12 python3.11 python3 \
    /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
    /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    path=$(command -v "$candidate" 2>/dev/null) || continue
    # /usr/bin/python3 is Apple's placeholder: too old, and it can open an "install developer tools" dialog.
    [ "$path" = "/usr/bin/python3" ] && continue
    if "$path" -c 'import sys; raise SystemExit(sys.version_info < (3, 11))' 2>/dev/null; then
        found=$path
        break
    fi
done

if [ -z "$found" ]; then
    echo "Python 3.11 or newer was not found."
    echo "Install the newest Python from https://www.python.org/downloads/ and double-click this file again."
    status=1
else
    "$found" scripts/install.py "$@"
    status=$?
fi

# Started by a double-click, the window would close before the result can be read.
if [ -t 0 ]; then
    printf '\nPress Return to close this window. '
    read -r _
fi
exit "$status"
