"""Token-lean response shaping applied to every successful tool result.

Contract: an absent key means the value is unknown/absent in the save;
0, false and "" are always kept. Empty lists/objects are dropped, so whether a
section's layout was recognized is carried by its `layout_present` flag.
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
            if val is None or (isinstance(val, (list, dict)) and not val):
                continue
            out[key] = val
        return out
    if isinstance(obj, list):
        return [compact(x) for x in obj]
    return obj
