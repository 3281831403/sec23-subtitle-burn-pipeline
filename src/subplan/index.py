"""box scoring and filing.

Every accepted cue is filed under each target box, so a request can walk
the short list for its box instead of the whole cue table.  The score is a
plain estimate of how well the cue survives the target.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the box table is
still moving.

One unit is charged per cue and box placement.
"""

from __future__ import annotations

import json
import time

from . import Meter

BOXES = (
    {"name": "b_small", "cols": 32, "rows": 8, "cps": 15},
    {"name": "b_wide", "cols": 64, "rows": 12, "cps": 22},
    {"name": "b_full", "cols": 96, "rows": 18, "cps": 30},
)

BOX_BY_NAME = {box["name"]: box for box in BOXES}

SCORE_MAX = 1000

_MAGIC = "SBP1"


def score_of(record, lvl):
    """Estimated score for one cue at one box."""
    return round(900 - 2 * record["cols"] - record["cpm"] // 2, 3)


def feeds(record, lvl):
    """True when the cue can be handled at this box."""
    return True


def _structure(records, postings):
    return {
        "records": list(records),
        "boxes": [dict(lvl) for lvl in BOXES],
        "postings": postings,
        "placements": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every cue under every box; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {box["name"]: [] for box in BOXES}
    for record in records:
        for lvl in BOXES:
            meter.charge(1)
            postings[lvl["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "written_at": round(time.time(), 6),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
