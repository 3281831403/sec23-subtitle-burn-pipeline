"""Intake for raw manifest lines.

A line must carry exactly six pipe separated segments: a cue name matching
``[a-z][a-z0-9_-]{1,15}``, one of the four known languages, two box dimensions,
a reading rate and a duration.  Every numeric field is a plain unsigned integer
inside its documented range.  Anything else is dropped with a reason code
instead of being silently turned into a zero value, and the rejected count is
charged exactly once per examined line.

One unit is charged per line examined; accepted lines are filed later by the
index stage.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("en", "ja", "fr", "de")
_KIND_SET = frozenset(KINDS)

_NAME = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,8}\Z")

COLS_MIN, COLS_MAX = 16, 320
ROWS_MIN, ROWS_MAX = 2, 80
CPM_MIN, CPM_MAX = 40, 1200
MS_MIN, MS_MAX = 300, 30000


def clean_kind(kind):
    """Normalise a language spelling for display."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def _unsigned(text):
    """Parse a strictly unsigned integer, or return ``None``."""
    if not _DIGITS.match(text):
        return None
    return int(text)


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
    A line that fails any check is dropped once with the first reason it trips.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        parts = line.strip().split("|")
        if len(parts) != 6:
            _bump(reasons, "bad_fields")
            continue
        name, kind, cols_text, rows_text, cpm_text, ms_text = parts
        if not _NAME.match(name):
            _bump(reasons, "bad_name")
            continue
        lang = clean_kind(kind)
        if lang not in _KIND_SET:
            _bump(reasons, "bad_lang")
            continue
        cols = _unsigned(cols_text)
        rows = _unsigned(rows_text)
        if (
            cols is None
            or rows is None
            or not COLS_MIN <= cols <= COLS_MAX
            or not ROWS_MIN <= rows <= ROWS_MAX
        ):
            _bump(reasons, "bad_dims")
            continue
        cpm = _unsigned(cpm_text)
        if cpm is None or not CPM_MIN <= cpm <= CPM_MAX:
            _bump(reasons, "bad_rate")
            continue
        ms = _unsigned(ms_text)
        if ms is None or not MS_MIN <= ms <= MS_MAX:
            _bump(reasons, "bad_ms")
            continue
        records.append(
            {
                "id": len(records),
                "cue": name,
                "lang": lang,
                "cols": cols,
                "rows": rows,
                "cpm": cpm,
                "ms": ms,
            }
        )
    return records, reasons
