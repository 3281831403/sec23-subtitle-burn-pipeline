"""Bounded store for assembled list results.

The key of an entry is the full request identity ``(box, min_score, limit)``:
all three decide the answer, so two requests that share a box and limit but
differ in the score floor must never share a resident value.

When the store is full one resident is dropped so a burst of distinct lists
cannot grow it without bound; the victim is the first key in sorted order,
which keeps a run reproducible while the popularity of lists is still
unknown.  A capacity of zero disables the store entirely: every request is
assembled fresh and no resident is ever reported.

Values are handed back exactly as they were stored; callers must not mutate
them (the query stage treats cached lists as immutable).
"""

from __future__ import annotations


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("box"), spec.get("min_score"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            return self._data[key]
        self.misses += 1
        return None

    def put(self, spec, value):
        key = self.key_of(spec)
        if key in self._data:
            self._data[key] = value
            return
        if self.capacity <= 0:
            return
        if len(self._data) >= self.capacity:
            victims = sorted(self._data)
            self._data.pop(victims[0])
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
