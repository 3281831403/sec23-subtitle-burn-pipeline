"""box scoring and filing.

Every accepted cue is filed only under the boxes that can actually burn it: a
box keeps cues whose columns and rows are at least as large as its own.  Each
posting list is ordered best first, with the cue name breaking score ties, so a
request walks a short, already ordered list and can stop as soon as it has
enough candidates.

The score mirrors the ground truth estimate: a base of 900, discounted by how
much wider the cue is than the box, by half the reading rate and by the
duration; the result is clamped to ``[0, SCORE_MAX]``.

Serialisation uses a compact, self describing binary layout with no wall clock
field, so the same index always produces the same bytes and a round trip is
byte identical.  One unit is charged per cue filed.
"""

from __future__ import annotations

import struct

from . import Meter
from .ingest import KINDS

BOXES = (
    {"name": "b_small", "cols": 32, "rows": 8, "cps": 15},
    {"name": "b_wide", "cols": 64, "rows": 12, "cps": 22},
    {"name": "b_full", "cols": 96, "rows": 18, "cps": 30},
)

BOX_BY_NAME = {box["name"]: box for box in BOXES}

SCORE_MAX = 1000

_MAGIC = b"SBP1"
# magic, uint16 record count
_HEADER = struct.Struct(">4sH")
# cue name length prefix, then the name bytes
_NAME_HEAD = struct.Struct(">B")
# id, cols, rows, cpm, ms fit in these widths for every accepted cue
_RECORD = struct.Struct(">HBBHH")
_LANG = struct.Struct(">B")


def score_of(record, lvl):
    """Estimated score for one cue at one box, clamped to the score range."""
    value = (
        900
        - 2 * (record["cols"] - lvl["cols"])
        - record["cpm"] // 2
        - record["ms"] // 60
    )
    if value < 0:
        return 0
    if value > SCORE_MAX:
        return SCORE_MAX
    return value


def feeds(record, lvl):
    """True when the cue fits and can be handled at this box."""
    return record["cols"] >= lvl["cols"] and record["rows"] >= lvl["rows"]


def _structure(records, postings):
    return {
        "records": list(records),
        "boxes": [dict(lvl) for lvl in BOXES],
        "postings": postings,
        "placements": sum(len(ids) for ids in postings.values()),
    }


def _build_postings(records):
    postings = {box["name"]: [] for box in BOXES}
    for record in records:
        for lvl in BOXES:
            if feeds(record, lvl):
                postings[lvl["name"]].append(record["id"])
    for lvl in BOXES:
        ids = postings[lvl["name"]]
        ids.sort(
            key=lambda rid: (-score_of(records[rid], lvl), records[rid]["cue"])
        )
    return postings


def build(records, meter=None):
    """File every cue under the boxes it fits; one unit per cue filed."""
    meter = meter if meter is not None else Meter()
    for record in records:
        meter.charge(1)
    return _structure(records, _build_postings(records))


def serialize(index):
    """Write the index out as deterministic bytes."""
    records = index["records"]
    chunks = [_HEADER.pack(_MAGIC, len(records))]
    for record in records:
        name = record["cue"].encode("utf-8")
        chunks.append(_NAME_HEAD.pack(len(name)))
        chunks.append(name)
        chunks.append(
            _RECORD.pack(
                record["id"],
                record["cols"],
                record["rows"],
                record["cpm"],
                record["ms"],
            )
        )
        chunks.append(_LANG.pack(KINDS.index(record["lang"])))
    return b"".join(chunks)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    from .ingest import KINDS

    offset = 0
    magic, count = _HEADER.unpack_from(data, offset)
    if magic != _MAGIC:
        raise ValueError("unknown index payload")
    offset += _HEADER.size
    records = []
    for _ in range(count):
        (name_len,) = _NAME_HEAD.unpack_from(data, offset)
        offset += _NAME_HEAD.size
        cue = data[offset:offset + name_len].decode("utf-8")
        offset += name_len
        rid, cols, rows, cpm, ms = _RECORD.unpack_from(data, offset)
        offset += _RECORD.size
        (lang_idx,) = _LANG.unpack_from(data, offset)
        offset += _LANG.size
        records.append(
            {
                "id": rid,
                "cue": cue,
                "lang": KINDS[lang_idx],
                "cols": cols,
                "rows": rows,
                "cpm": cpm,
                "ms": ms,
            }
        )
    return _structure(records, _build_postings(records))
