# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Read the HOI4 text-save setting without matching comments or quoted examples."""
from __future__ import annotations

import re

from .errors import CopilotError


_SETTINGS_TOKENS = re.compile(
    r'"(?:\\.|[^"\\])*"|\#[^\r\n]*'
    r'|(?<![\w.-])save_as_binary\s*=\s*(?P<value>"[^"\r\n]*"?|[^\s#={}"]*)',
    re.IGNORECASE,
)
_SETTINGS_HELP = 'Close HOI4 and leave exactly one save_as_binary=yes or save_as_binary=no assignment in settings.txt.'


def binary_setting_span(text: str) -> tuple[int, int] | None:
    """Return the bounds of the yes/no value, excluding optional quotation marks."""
    span = None
    for match in _SETTINGS_TOKENS.finditer(text):
        token = match.group('value')
        if token is None:
            continue
        if span is not None:
            raise CopilotError('AMBIGUOUS_SETTINGS', 'Multiple save_as_binary assignments.', _SETTINGS_HELP)
        start, end = match.span('value')
        if token.startswith('"') and token.endswith('"') and len(token) >= 2:
            start += 1
            end -= 1
        if text[start:end].lower() not in ('yes', 'no') or (
            match.end() < len(text) and text[match.end()] not in '#{}' and not text[match.end()].isspace()
        ):
            raise CopilotError('AMBIGUOUS_SETTINGS', 'save_as_binary must be yes or no.', _SETTINGS_HELP)
        span = start, end
    return span
