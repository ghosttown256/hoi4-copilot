"""Lazy span parser: preserves duplicate keys and bare lists without building a full save AST.

Only immediate children are indexed. Nested blocks retain spans into the same
immutable string and are expanded on demand. Quoted/comment braces are ignored.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from .errors import CopilotError

OPERATORS = ('=', '==', '<', '>', '<=', '>=', '!=')
# The quoted string is possessive: a plain (?:a|b)* keeps one backtracking record per
# character, so one stray quote in front of 20 MB of text cost more than 2 GB of memory.
# re.S lets a backslash be followed by a line break inside a string.
_STRING = r'"(?:[^"\\]++|\\.)*+"'
# A bare token may contain '!' as long as it does not start the operator '!='.
_BARE = r'(?=[^\s{}=<>!#"]|!(?!=))[^\s{}=<>!#"]*+(?:!(?!=)[^\s{}=<>!#"]*+)*+'
TOKEN = re.compile(r'\s+|#[^\r\n]*|' + _STRING + r'|[{}]|==|<=|>=|!=|[=<>]|' + _BARE, re.S)
STRUCTURE = re.compile(_STRING + r'|#[^\r\n]*|[{}"]', re.S)
NUMBER = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z')
_ESCAPED = re.compile(r'\\(["\\])')
NUMBER_HELP = 'Tell the player that this save holds a number that cannot be read. Ask them to save again; hoi4_list_saves shows the other saves.'
INCOMPLETE_HELP = 'Wait for the game to finish saving, then retry. If it happens again, ask the player to save again; hoi4_list_saves shows the other saves.'


def unquote(token: str) -> str:
    """The text of a quoted token. One rule for every string: \\" and \\\\ lose their
    backslash, every other backslash stays as written (the engine also writes literal
    backslashes). Nothing is decoded into control characters or surrogates."""
    body = token[1:-1]
    return _ESCAPED.sub(r'\1', body) if '\\' in body else body


def scalar(token: str):
    if token.startswith('"'):
        return unquote(token)
    if NUMBER.fullmatch(token):
        if any(c in token for c in '.eE'):
            result = float(token)
            if not math.isfinite(result):
                raise CopilotError('SAVE_NUMBER', 'Save contains a non-finite numeric value.', NUMBER_HELP)
            return result
        try:
            return int(token)
        except ValueError as ex:   # Python refuses integer text beyond its digit limit
            raise CopilotError('SAVE_NUMBER', f'Save contains a whole number of {len(token)} characters, which is too long to read.', NUMBER_HELP) from ex
    return token


def _key(token: str) -> str:
    """A key keeps its spelling: 01 and 1, or 1.50 and 1.5, are different keys."""
    return unquote(token) if token.startswith('"') else token


@dataclass(frozen=True)
class Entry:
    key: str | None
    value: object
    operator: str = '='


class Block:
    __slots__ = ('text', 'start', 'end', '_entries')

    def __init__(self, text: str, start: int = 0, end: int | None = None):
        self.text, self.start, self.end = text, start, len(text) if end is None else end
        self._entries = None

    def raw(self, max_chars: int = 5000, offset: int = 0):
        return self.text[self.start + offset:min(self.end, self.start + offset + max_chars)]

    def _next(self, pos):
        while pos < self.end:
            m = TOKEN.match(self.text, pos, self.end)
            if not m:
                raise CopilotError('SAVE_SYNTAX', f'Unterminated quoted string or invalid token at character {pos}.', 'Wait for saving to finish and try a fresh text save.')
            token = m.group()
            pos = m.end()
            if token.isspace() or token.startswith('#'):
                continue
            return token, m.start(), pos
        return None, pos, pos

    def _block_end(self, brace):
        depth = 1
        for m in STRUCTURE.finditer(self.text, brace + 1, self.end):
            token = m.group()
            if token == '"':
                raise CopilotError('SAVE_INCOMPLETE', f'Save contains an unterminated string at character {m.start()}.', INCOMPLETE_HELP)
            if token == '{':
                depth += 1
            elif token == '}':
                depth -= 1
                if depth == 0:
                    return m.start()
        raise CopilotError('SAVE_INCOMPLETE', f'Save contains an unclosed block opened at character {brace}.', INCOMPLETE_HELP)

    def entries(self) -> list[Entry]:
        if self._entries is not None:
            return self._entries
        result = []
        text = self.text
        pos = self.start
        while True:
            token, start, end = self._next(pos)
            if token is None:
                break
            if token == '{':
                close = self._block_end(start)
                result.append(Entry(None, Block(text, end, close)))
                pos = close + 1
                continue
            if token == '}' or token in OPERATORS:
                raise CopilotError('SAVE_SYNTAX', f'Unexpected {token!r} at character {start}.', 'Wait for saving to finish and try a fresh text save.')
            following, _, after = self._next(end)
            if following in OPERATORS:
                value, vstart, vend = self._next(after)
                # Actual 1.19 saves serialize empty enum fields as `role=\nclosed=no`.
                # Preserve the absent value rather than consuming the following key.
                # The look-ahead is only needed when a line break (LF, CRLF or CR) follows the operator.
                if value is None or (value != '{' and (text.find('\n', after, vstart) >= 0 or text.find('\r', after, vstart) >= 0) and self._next(vend)[0] in OPERATORS):
                    result.append(Entry(_key(token), None, following))
                    pos = after
                    continue
                if value in ('}', '=', '=='):
                    raise CopilotError('SAVE_INCOMPLETE', f'Missing value for {token} at character {start}.', INCOMPLETE_HELP)
                if value == '{':
                    close = self._block_end(vstart)
                    result.append(Entry(_key(token), Block(text, vend, close), following))
                    pos = close + 1
                else:
                    result.append(Entry(_key(token), scalar(value), following))
                    pos = vend
            else:
                result.append(Entry(None, scalar(token)))
                pos = end
        self._entries = result
        return result

    def values(self, key: str):
        return [x.value for x in self.entries() if x.key == key]

    def get(self, key: str, default=None):
        return next((x.value for x in self.entries() if x.key == key and not isinstance(x.value, Block)), default)

    def block(self, key: str) -> Block | None:
        return next((x.value for x in self.entries() if x.key == key and isinstance(x.value, Block)), None)

    def blocks(self, key: str) -> list[Block]:
        return [x.value for x in self.entries() if x.key == key and isinstance(x.value, Block)]

    def children(self):
        return [(x.key, x.value) for x in self.entries() if isinstance(x.value, Block)]

    def bare(self):
        return [x.value for x in self.entries() if x.key is None and not isinstance(x.value, Block)]

    def scalars(self):
        return {x.key: x.value for x in self.entries() if x.key is not None and not isinstance(x.value, Block)}


def child(parent: Block | None, key: str) -> Block | None:
    return parent.block(key) if parent is not None else None


def value(parent: Block | None, key: str, default=None):
    return parent.get(key, default) if parent is not None else default


def identifier(parent: Block | None):
    ident = child(parent, 'id')
    return value(ident, 'id') if ident is not None else value(parent, 'id')


def parse(text: str) -> Block:
    # The byte-order mark and the HOI4txt header are skipped, not cut off: positions in
    # error messages are then positions in the file, and a large save is not copied.
    start = 1 if text.startswith('\ufeff') else 0
    if text.startswith('HOI4txt', start):
        start += 7
    root = Block(text, start)
    root.entries()  # Validate the outer structure before publishing a snapshot.
    return root

