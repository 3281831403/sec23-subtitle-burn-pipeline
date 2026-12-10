"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: accepted and rejected counters with the rejection reasons, the work the
queries did, cache accounting and the busiest languages.  It carries no wall
clock reading and every ordering is explicit, so two runs over the same batch
render byte identical text.
"""

from __future__ import annotations

import json


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]

    per_kind = {}
    for record in state["records"]:
        name = record["lang"]
        per_kind[name] = per_kind.get(name, 0) + 1
    busiest = sorted(per_kind.items(), key=lambda item: (-item[1], item[0]))[:3]

    cache_stats = state["cache"].stats()
    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    return {
        "cues": accepted,
        "rejected": rejected,
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": accepted + rejected,
        "placements": state["index"]["placements"],
        "plans": int(stats.get("plans", 0)),
        "candidates": int(stats.get("candidates", 0)),
        "cache_hits": cache_stats["hits"],
        "cache_misses": cache_stats["misses"],
        "top_languages": [[name, count] for name, count in busiest],
        "schema": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1)
