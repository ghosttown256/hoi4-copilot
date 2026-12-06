# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Cooperative cancellation of one tool call.

A tool call runs in a worker thread, and a thread cannot be stopped from outside. When
the client cancels the request (or gives up on it), the transport sets the call's event;
the long loops ask `check()` between two saves and stop there, so an abandoned call
neither keeps the service lock nor parses saves for nobody.

The event travels in a context variable, so no function signature between the transport
and the loops changes, and code that runs outside a tool call (the CLI, tests) is never
cancelled.
"""
from __future__ import annotations

import contextvars
import threading

from .errors import CopilotError

_current = contextvars.ContextVar('hoi4_copilot_cancel_event', default=None)


def run(event, function, *args):
    """Call function(*args) with `event` as the cancel signal of everything it calls."""
    token = _current.set(event)
    try:
        return function(*args)
    finally:
        _current.reset(token)


def new_event():
    return threading.Event()


def cancelled():
    event = _current.get()
    return event is not None and event.is_set()


def check():
    """Stop here when the caller no longer waits for the answer."""
    if cancelled():
        raise CopilotError('CANCELLED', 'The request was cancelled before it finished.', 'Call the tool again when the answer is needed.')
