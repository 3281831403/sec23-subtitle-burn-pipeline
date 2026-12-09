"""Intake for raw manifest lines.

A manifest line has exactly six ``|`` separated segments::

    cue|lang|cols|rows|cpm|ms

The collector may feed arbitrary text, so intake is the boundary where every
rule from the field table is enforced:

* exactly six segments;
* the cue name matches ``[a-z][a-z0-9_-]{1,15}``;
* the language is one of the known kinds (case is folded to lower case);
* the four numeric fields are unsigned decimal integers of at most eight
  digits and sit inside the documented ranges;
* the geometry, reading speed and duration are plausible.

A line that fails any rule is dropped and counted under a short reason code;
the whole batch is never aborted.  One unit is charged per manifest line
examined; the per-segment normalisation no longer bills separately.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("en", "ja", "fr", "de")
KIND_SET = frozenset(KINDS)

#: Cue names: a lower case letter followed by 1..15 word-ish characters.
NAME_RE = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")

#: Unsigned decimal integers, at most eight digits (no sign, no spaces).
DIGITS_RE = re.compile(r"[0-9]{1,8}\Z")

# Field ranges from the task field table.
COLS_MIN, COLS_MAX = 16, 320
ROWS_MIN, ROWS_MAX = 2, 80
CPM_MIN, CPM_MAX = 40, 1200
MS_MIN, MS_MAX = 300, 30000

# Reason codes reported in the run summary.
REASON_BAD_FIELDS = "bad_fields"
REASON_BAD_NAME = "bad_name"
REASON_BAD_LANG = "bad_lang"
REASON_BAD_NUMBER = "bad_number"
REASON_BAD_COLS = "bad_cols"
REASON_BAD_ROWS = "bad_rows"
REASON_BAD_RATE = "bad_rate"
REASON_BAD_MS = "bad_ms"


def clean_kind(kind):
    """Normalise a language spelling for storage and display."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def _digits(text):
    """Return the integer for a decimal field, or ``None`` when malformed."""
    if not isinstance(text, str) or not DIGITS_RE.match(text):
        return None
    return int(text)


def parse_line(line):
    """Validate and parse one raw line.

    Returns ``(record, reason)`` where exactly one of the two is ``None``:
    ``record`` is the normalised dict when the line is accepted and
    ``reason`` is a short code when it is rejected.
    """
    text = line.strip() if isinstance(line, str) else ""
    parts = text.split("|")
    if len(parts) != 6:
        return None, REASON_BAD_FIELDS

    name, kind_text, cols_text, rows_text, rate_text, ms_text = parts

    if not NAME_RE.match(name):
        return None, REASON_BAD_NAME

    lang = clean_kind(kind_text)
    if lang not in KIND_SET:
        return None, REASON_BAD_LANG

    cols = _digits(cols_text)
    rows = _digits(rows_text)
    cpm = _digits(rate_text)
    ms = _digits(ms_text)
    if cols is None or rows is None or cpm is None or ms is None:
        return None, REASON_BAD_NUMBER

    if not (COLS_MIN <= cols <= COLS_MAX):
        return None, REASON_BAD_COLS
    if not (ROWS_MIN <= rows <= ROWS_MAX):
        return None, REASON_BAD_ROWS
    if not (CPM_MIN <= cpm <= CPM_MAX):
        return None, REASON_BAD_RATE
    if not (MS_MIN <= ms <= MS_MAX):
        return None, REASON_BAD_MS

    return (
        {
            "cue": name,
            "lang": lang,
            "cols": cols,
            "rows": rows,
            "cpm": cpm,
            "ms": ms,
        },
        None,
    )


def parse_lines(lines, meter=None):
    """Split and validate raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the
    number of lines dropped for it; ids are assigned in acceptance order
    starting at 0.  One meter unit is charged per line examined.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        record, reason = parse_line(line)
        if record is None:
            _bump(reasons, reason)
            continue
        record["id"] = len(records)
        records.append(record)
    return records, reasons
