"""Public checks for sec23-subtitle-burn-pipeline.

The batch below is generated deterministically so a failure is reproducible.
Nothing here measures a budget; it pins the contract the counted targets are
built on: what a batch reports about itself, what a hit looks like, how the
score floor narrows a result, that the payload round-trips and that the summary
carries the documented fields.
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from subplan import cache, index, pipeline, query  # noqa: E402

DIMS = ((32, 8), (40, 9), (48, 10), (64, 12), (80, 14), (96, 18))
RATES = (120, 180, 300, 480, 720, 960)
KINDS = ("en", "ja", "fr", "de")
DURATIONS = (800, 1500, 2500, 4000, 6000, 9000)
LEVELS = index.BOXES
BOX_BY_NAME = index.BOX_BY_NAME

_NAME = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,8}\Z")


def make_lines(seed, n):
    """Deterministic batch of well formed lines."""
    rng = random.Random(seed)
    lines = []
    for position in range(n):
        d1, d2 = rng.choice(DIMS)
        kind = rng.choice(KINDS)
        if rng.random() < 0.15:
            kind = kind.upper()
        lines.append(
            "q%04d|%s|%d|%d|%d|%d"
            % (position + 1, kind, d1, d2, rng.choice(RATES), rng.choice(DURATIONS))
        )
    return lines


def bad_lines():
    """Twenty malformed lines covering the rejection reasons."""
    return [
        "not-a-cue-line",
        "q0001|en|42|8|300",
        "q0001|en|42|8|300|2500|extra",
        "",
        "Q0001|en|42|8|300|2500",
        "0001|en|42|8|300|2500",
        "q|en|42|8|300|2500",
        "q0001|xx|42|8|300|2500",
        "q0001||42|8|300|2500",
        "q0001|enx|42|8|300|2500",
        "q0001|en|8|8|300|2500",
        "q0001|en|321|8|300|2500",
        "q0001|en|42|1|300|2500",
        "q0001|en|42|81|300|2500",
        "q0001|en|x|8|300|2500",
        "q0001|en|42|8|20|2500",
        "q0001|en|42|8|2000|2500",
        "q0001|en|42|8|300|100",
        "q0001|en|42|8|300|40000",
        "q0001|en|42|8|300|1s",
    ]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    records = []
    for line in lines:
        parts = line.strip().split("|")
        if len(parts) != 6:
            continue
        name, kind, d1_text, d2_text, rate_text, ms_text = parts
        if not _NAME.match(name):
            continue
        kind = kind.lower()
        if kind not in KINDS:
            continue
        if not _DIGITS.match(d1_text) or not _DIGITS.match(d2_text):
            continue
        if not _DIGITS.match(rate_text) or not _DIGITS.match(ms_text):
            continue
        d1, d2 = int(d1_text), int(d2_text)
        rate, ms = int(rate_text), int(ms_text)
        if not (16 <= d1 <= 320 and 2 <= d2 <= 80):
            continue
        if not (40 <= rate <= 1200):
            continue
        if not (300 <= ms <= 30000):
            continue
        records.append(
            {
                "id": len(records),
                "cue": name,
                "lang": kind,
                "cols": d1,
                "rows": d2,
                "cpm": rate,
                "ms": ms,
            }
        )
    return records


def reference_score(record, lvl):
    """Ground truth score for one record at one target."""
    value = 900 - 2 * (record["cols"] - lvl["cols"]) - (record["cpm"] // 2) - (record["ms"] // 60)
    if value < 0:
        return 0
    if value > 1000:
        return 1000
    return value


def reference_hits(records, spec):
    """Ground truth answer for one request."""
    lvl = BOX_BY_NAME[spec["box"]]
    rows = []
    for record in records:
        if record["cols"] < lvl["cols"] or record["rows"] < lvl["rows"]:
            continue
        score = reference_score(record, lvl)
        if score < spec["min_score"]:
            continue
        rows.append((score, record))
    rows.sort(key=lambda pair: (-pair[0], pair[1]["cue"]))
    return [
        {
            "id": record["cue"],
            "box": lvl["name"],
            "score": score,
            "cpm": record["cpm"],
        }
        for score, record in rows[: spec["limit"]]
    ]


def test_batch_counts_clean_and_malformed():
    lines = make_lines(11, 40) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["cues"] == 40
    assert report["rejected"] == len(bad_lines())
    assert report["total"] == len(lines)
    assert sum(report["reject_reasons"].values()) == len(bad_lines())


def test_request_shape_and_order():
    lines = make_lines(12, 60)
    state = pipeline.build(lines)
    spec = {"box": LEVELS[0]["name"], "min_score": 0, "limit": 5}
    answer = pipeline.plan(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    assert isinstance(hits, list) and len(hits) == 5
    for hit in hits:
        assert set(hit) == {"id", "box", "score", "cpm"}
        assert isinstance(hit["id"], str)
        assert hit["box"] == LEVELS[0]["name"]
        assert isinstance(hit["score"], int) and not isinstance(hit["score"], bool)
        assert isinstance(hit["cpm"], int) and not isinstance(hit["cpm"], bool)
    order = [(-hit["score"], hit["id"]) for hit in hits]
    assert order == sorted(order)


def test_score_floor_narrows_result():
    lines = make_lines(13, 80)
    records = parse_reference(lines)
    state = pipeline.build(lines)
    for spec in (
        {"box": LEVELS[0]["name"], "min_score": 350, "limit": 4},
        {"box": LEVELS[-1]["name"], "min_score": 500, "limit": 3},
        {"box": LEVELS[1]["name"], "min_score": 650, "limit": 6},
    ):
        got = [hit["id"] for hit in pipeline.plan(state, spec)["hits"]]
        want = [hit["id"] for hit in reference_hits(records, spec)]
        assert got == want, spec


def test_serialized_payload_roundtrips():
    lines = make_lines(14, 60) + bad_lines()
    records = parse_reference(lines)
    state = pipeline.build(lines)
    data = index.serialize(state["index"])
    assert isinstance(data, bytes) and data
    restored = index.deserialize(data)
    assert index.serialize(restored) == data
    for spec in (
        {"box": LEVELS[0]["name"], "min_score": 350, "limit": 4},
        {"box": LEVELS[-1]["name"], "min_score": 500, "limit": 2},
        {"box": LEVELS[1]["name"], "min_score": 500, "limit": 6},
    ):
        from_copy = query.run(restored, cache.Cache(8), spec)
        assert [hit["id"] for hit in from_copy] == [
            hit["id"] for hit in reference_hits(records, spec)
        ], spec


def test_summary_schema_and_rendered_text():
    lines = make_lines(15, 50)
    state = pipeline.build(lines)
    assert pipeline.plan(state, {"box": LEVELS[0]["name"], "min_score": 0, "limit": 3})["ok"] is True
    report = pipeline.summarize(state)
    expected = {
        "cues",
        "rejected",
        "reject_reasons",
        "total",
        "placements",
        "plans",
        "candidates",
        "cache_hits",
        "cache_misses",
        "top_languages",
        "schema",
    }
    assert set(report) == expected
    assert report["schema"] == "1"
    assert report["plans"] == 1
    assert report["cues"] == 50
    rendered = pipeline.text(state)
    parsed = json.loads(rendered)
    assert parsed == report
    assert parsed["top_languages"]
    for entry in parsed["top_languages"]:
        assert isinstance(entry, list) and len(entry) == 2
        assert isinstance(entry[0], str) and isinstance(entry[1], int)
