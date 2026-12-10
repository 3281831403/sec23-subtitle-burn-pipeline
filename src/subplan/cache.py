"""Bounded store for assembled list results.

The key of an entry is the box and the limit: the two things that decide how
long a result list may be; the score floor is applied by the caller, so lists
with different floors share one entry.  When the store is full one resident is
dropped before the new entry is added, so the resident count never exceeds the
capacity, including a capacity of zero.  The victim is the first key in sort
order, which keeps eviction reproducible while list popularity is still unknown.

Resident lists are treated as immutable; callers receive copies from the
query stage.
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
        return (spec.get("box"), spec.get("limit"))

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
        if len(self._data) >= self.capacity and self._data:
            victims = sorted(self._data)
            self._data.pop(victims[0])
        if len(self._data) < self.capacity:
            self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
