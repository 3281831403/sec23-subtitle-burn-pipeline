"""list validation and assembly.

A request is the triple ``(box, min_score, limit)`` and every key and value
is checked by :func:`validate` before assembly runs; malformed requests are
rejected by the pipeline without touching statistics, the cache or the
index.

Assembly walks the target box's ranked posting short list.  The list is
already restricted to cues whose geometry fits the box and ordered best
first by the box-relative score with the cue name as the tie breaker, so
the walk only touches candidates until the caller's limit is filled or the
score floor is crossed.  The result therefore matches the independent
per-cue reference answer exactly, including ordering and integer scores.

Accounting: one unit is charged per posting entry examined and one per
hit emitted.  Cache hits assemble nothing and charge nothing.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_KEYS = frozenset(("box", "min_score", "limit"))


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if frozenset(spec) != _KEYS:
        return False, "bad_keys"
    box = spec["box"]
    if not isinstance(box, str) or box not in index_mod.BOX_BY_NAME:
        return False, "bad_box"
    floor = spec["min_score"]
    if isinstance(floor, bool) or not isinstance(floor, int):
        return False, "bad_score"
    if not (0 <= floor <= SCORE_MAX):
        return False, "bad_score"
    limit = spec["limit"]
    if isinstance(limit, bool) or not isinstance(limit, int):
        return False, "bad_limit"
    if not (1 <= limit <= LIMIT_MAX):
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["cue"],
        "box": name,
        "score": int(score),
        "cpm": int(record["cpm"]),
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for a valid request."""
    meter = meter if meter is not None else Meter()
    name = spec["box"]
    limit = spec["limit"]
    floor = spec["min_score"]
    lvl = index_mod.BOX_BY_NAME[name]

    cached = cache.get(spec)
    if cached is not None:
        return cached

    by_id = {record["id"]: record for record in index["records"]}
    hits = []
    for record_id in index["postings"][name]:
        meter.charge(1)
        record = by_id[record_id]
        score = index_mod.score_of(record, lvl)
        if score < floor:
            break
        hits.append(_hit(record, name, score))
        meter.charge(1)
        if len(hits) >= limit:
            break

    hits.sort(key=lambda hit: (-hit["score"], hit["id"]))
    cache.put(spec, hits)
    return hits
