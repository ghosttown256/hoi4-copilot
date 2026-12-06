# HOI4 Co-Pilot — Copyright (c) 2026 ghosttown256
# Licensed under the GNU Affero General Public License v3.0 (AGPL-3.0). See LICENSE.
"""Token-lean response shaping applied to every successful tool result.

Contract: an absent key means the value is unknown/absent in the save;
0, false, "" and an empty list are always kept, so "the save shows none" reads
as an empty list and never as a missing key. Empty objects are dropped, so whether
a section's layout was recognized is carried by its `layout_present` flag.
Collections are only annotated with total/returned/truncated when truncated.
"""
from __future__ import annotations

BOUNDED = {'items', 'total', 'returned', 'truncated'}


def compact(obj):
    if isinstance(obj, dict):
        if set(obj) == BOUNDED and obj.get('truncated') is False:
            obj = {'items': obj['items']}
        out = {}
        for key, val in obj.items():
            val = compact(val)
            if val is None or (isinstance(val, dict) and not val):
                continue
            out[key] = val
        return out
    if isinstance(obj, list):
        return [compact(x) for x in obj]
    return obj
