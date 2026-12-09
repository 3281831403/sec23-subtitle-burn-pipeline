"""box scoring, filing and compact serialisation.

The three target boxes describe the layout a cue has to survive:

* ``b_small``  32 columns / 8 rows;
* ``b_wide``   64 columns / 12 rows;
* ``b_full``   96 columns / 18 rows.

A cue is filed under every box whose layout it already fits
(:func:`feeds`).  Each box's posting list is kept best-first according to
:func:`score_of`, so a request can walk the short list for its box and stop
as soon as its limit or score floor is reached instead of scanning the whole
cue table.

Scores use the same box-relative estimate as the per-cue reference check:
the column slack against the target box is rewarded (or penalised), reading
speed and duration both cost points, and the result is clamped to
``[0, 1000]`` as an integer.

Serialisation is a small deterministic binary record stream (LEB128
varints and length-prefixed UTF-8 strings) wrapped in a zlib frame.  It is
canonical: decoding and re-encoding yields the exact original bytes, which
is what the replay and round-trip checks rely on.

One unit is charged per cue filed while building; routing the cue into the
matching box lists and sorting the lists are internal work.
"""

from __future__ import annotations

import zlib

from . import Meter

BOXES = (
    {"name": "b_small", "cols": 32, "rows": 8, "cps": 15},
    {"name": "b_wide", "cols": 64, "rows": 12, "cps": 22},
    {"name": "b_full", "cols": 96, "rows": 18, "cps": 30},
)

BOX_BY_NAME = {box["name"]: box for box in BOXES}

SCORE_MAX = 1000
SCORE_MIN = 0

_MAGIC = "SBP1"
_MAGIC_BYTES = _MAGIC.encode("ascii")
_WIRE_VERSION = 2
_WIRE_HEADER = _MAGIC_BYTES + bytes((_WIRE_VERSION,))

_NUMERIC_FIELDS = ("cols", "rows", "cpm", "ms")


def score_of(record, lvl):
    """Estimated score for one cue at one target box (integer, clamped)."""
    value = (
        900
        - 2 * (record["cols"] - lvl["cols"])
        - (record["cpm"] // 2)
        - (record["ms"] // 60)
    )
    if value < SCORE_MIN:
        return SCORE_MIN
    if value > SCORE_MAX:
        return SCORE_MAX
    return value


def feeds(record, lvl):
    """True when the cue's geometry fits the target box layout."""
    return record["cols"] >= lvl["cols"] and record["rows"] >= lvl["rows"]


def _structure(records, postings):
    return {
        "records": list(records),
        "boxes": [dict(lvl) for lvl in BOXES],
        "postings": postings,
        "placements": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every accepted cue under the boxes it fits, ranked best-first.

    One meter unit is charged per cue processed.
    """
    meter = meter if meter is not None else Meter()
    postings = {box["name"]: [] for box in BOXES}
    by_id = {}
    for record in records:
        meter.charge(1)
        by_id[record["id"]] = record
        for lvl in BOXES:
            if feeds(record, lvl):
                postings[lvl["name"]].append(record["id"])
    for name, ids in postings.items():
        lvl = BOX_BY_NAME[name]
        ids.sort(
            key=lambda rid: (-score_of(by_id[rid], lvl), by_id[rid]["cue"])
        )
    return _structure(records, postings)


# --------------------------------------------------------------------------- #
# Compact deterministic wire codec
# --------------------------------------------------------------------------- #
def _varint_encode(value):
    value = int(value)
    if value < 0:
        raise ValueError("cannot encode negative varint")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _varint_decode(buf, pos):
    result = 0
    shift = 0
    while True:
        if pos >= len(buf):
            raise ValueError("truncated varint")
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def _string_encode(text):
    raw = str(text).encode("utf-8")
    return _varint_encode(len(raw)) + raw


def _string_decode(buf, pos):
    length, pos = _varint_decode(buf, pos)
    end = pos + length
    if end > len(buf):
        raise ValueError("truncated string")
    return buf[pos:end].decode("utf-8"), end


def _encode_records(records):
    out = bytearray(_varint_encode(len(records)))
    for record in records:
        out += _varint_encode(record["id"])
        out += _string_encode(record["cue"])
        out += _string_encode(record["lang"])
        for field in _NUMERIC_FIELDS:
            out += _varint_encode(record[field])
    return bytes(out)


def _decode_records(raw):
    pos = 0
    count, pos = _varint_decode(raw, pos)
    records = []
    for _ in range(count):
        record_id, pos = _varint_decode(raw, pos)
        cue, pos = _string_decode(raw, pos)
        lang, pos = _string_decode(raw, pos)
        values = {}
        for field in _NUMERIC_FIELDS:
            values[field], pos = _varint_decode(raw, pos)
        records.append(
            {
                "id": record_id,
                "cue": cue,
                "lang": lang,
                "cols": values["cols"],
                "rows": values["rows"],
                "cpm": values["cpm"],
                "ms": values["ms"],
            }
        )
    if pos != len(raw):
        raise ValueError("trailing bytes in index payload")
    return records


def serialize(index):
    """Write the index out as canonical, compact, deterministic bytes."""
    body = zlib.compress(_encode_records(index["records"]), level=9)
    return _WIRE_HEADER + body


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("unknown index payload")
    data = bytes(data)
    if len(data) < len(_WIRE_HEADER) or data[: len(_MAGIC_BYTES)] != _MAGIC_BYTES:
        raise ValueError("unknown index payload")
    if data[len(_MAGIC_BYTES)] != _WIRE_VERSION:
        raise ValueError("unsupported index payload version")
    try:
        raw = zlib.decompress(data[len(_WIRE_HEADER) :])
        records = _decode_records(raw)
    except (zlib.error, ValueError, UnicodeDecodeError, KeyError, TypeError) as exc:
        raise ValueError("corrupt index payload") from exc
    return build(records)
