"""list validation and assembly.

A request must be exactly ``{"box", "min_score", "limit"}`` with a known box,
an integer score floor in ``[0, SCORE_MAX]`` and an integer limit in
``[1, LIMIT_MAX]``; booleans are rejected even though they are ints.

Assembly walks the box's posting list, which is already ordered best first with
cue names as the tie breaker, and stops as soon as ``limit`` candidates have
been collected.  The floor is applied afterwards, so one cached, pre-floor list
serves every floor asked for the same box and limit.  The cache stores trimmed
lists and every caller receives a fresh copy, so callers can never mutate a
resident answer.

One unit is charged per cue examined, and only on a cache miss.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = index_mod.SCORE_MAX
LIMIT_MAX = 50

_FIELDS = frozenset(("box", "min_score", "limit"))


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if frozenset(spec) != _FIELDS:
        return False, "bad_keys"
    if not isinstance(spec["box"], str) or spec["box"] not in index_mod.BOX_BY_NAME:
        return False, "bad_box"
    floor = spec["min_score"]
    if isinstance(floor, bool) or not isinstance(floor, int):
        return False, "bad_score"
    if not 0 <= floor <= SCORE_MAX:
        return False, "bad_score"
    limit = spec["limit"]
    if isinstance(limit, bool) or not isinstance(limit, int):
        return False, "bad_limit"
    if not 1 <= limit <= LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["cue"],
        "box": name,
        "score": score,
        "cpm": record["cpm"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for a request."""
    meter = meter if meter is not None else Meter()
    name = spec["box"]
    limit = spec["limit"]
    floor = spec["min_score"]
    lvl = index_mod.BOX_BY_NAME[name]

    cached = cache.get(spec)
    if cached is None:
        records = index["records"]
        trimmed = []
        for rid in index["postings"][name]:
            meter.charge(1)
            record = records[rid]
            trimmed.append(_hit(record, name, index_mod.score_of(record, lvl)))
            if len(trimmed) >= limit:
                break
        cache.put(spec, trimmed)
        cached = trimmed
    return [dict(hit) for hit in cached if hit["score"] >= floor]
