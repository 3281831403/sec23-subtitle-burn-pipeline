"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: intake counters (including every rejection reason), the index
placement count, plan/candidate counters, cache counters and the busiest
languages as ``[name, count]`` pairs.

The report is fully deterministic: it carries no wall-clock reading, so
two replays of the same batch render byte-identical text and the rendered
JSON parses back to the same report object.
"""

from __future__ import annotations

import json


SCHEMA = "1"
TOP_LANGUAGES = 3


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]

    per_kind = {}
    for record in state["records"]:
        name = record["lang"]
        per_kind[name] = per_kind.get(name, 0) + 1
    top_languages = [
        [name, count]
        for name, count in sorted(per_kind.items(), key=lambda item: (-item[1], item[0]))[
            :TOP_LANGUAGES
        ]
    ]

    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    cache = state.get("cache")
    cache_stats = cache.stats() if cache is not None else {}
    index_obj = state.get("index") or {}

    return {
        "cues": accepted,
        "rejected": rejected,
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": accepted + rejected,
        "placements": int(index_obj.get("placements", 0)),
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": int(cache_stats.get("hits", 0)),
        "cache_misses": int(cache_stats.get("misses", 0)),
        "top_languages": top_languages,
        "schema": SCHEMA,
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1)
