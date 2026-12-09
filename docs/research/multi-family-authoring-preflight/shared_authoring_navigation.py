"""Shared, bounded read-only navigation for live authorability calibration.

Freeze this adapter before observation. It must be identical in both arms,
independent of either writer, and must not disclose the target edit.
"""
import hashlib
import json
from types import MappingProxyType

MAX_COUNT = 12
MAX_SOURCE_BYTES = 2800


class SourceView:
    """Bind opaque unit handles and line windows to one immutable snapshot."""

    def __init__(self, units):
        if not units or any(not isinstance(k, str) or not k or not isinstance(v, str)
                            for k, v in units.items()):
            raise ValueError("A source view requires named text units")
        self._units = MappingProxyType(dict(units))
        self.snapshot = hashlib.sha256(json.dumps(
            self._units.copy(), sort_keys=True, ensure_ascii=False,
            separators=(",", ":")).encode()).hexdigest()
        self._paths = MappingProxyType({
            f'{self.snapshot}:u{ix}': path for ix, path in enumerate(sorted(units), 1)
        })

    def list(self):
        return {"status": "ok", "snapshot": self.snapshot,
                "units": [{"unit": u, "path": p,
                           "line_count": len(self._units[p].splitlines())}
                          for u, p in self._paths.items()]}

    def path(self, unit):
        return self._paths.get(unit) if isinstance(unit, str) else None

    def read(self, unit, start, count):
        path = self.path(unit)
        if path is None:
            return {"status": "invalid_unit", "field": "unit",
                    "hint": "Use an exact unit handle from list in this snapshot."}
        lines = self._units[path].splitlines()
        if not lines:
            return {"status": "empty_unit", "unit": unit, "lines": []}
        if type(start) is not int or not 1 <= start <= len(lines):
            return {"status": "invalid_start", "field": "start", "minimum": 1,
                    "maximum": len(lines), "hint": "The first line is 1."}
        if type(count) is not int or not 1 <= count <= MAX_COUNT:
            return {"status": "invalid_count", "field": "count", "minimum": 1,
                    "maximum": MAX_COUNT}
        results = []
        size = 2
        end = min(start - 1 + count, len(lines))
        for ix in range(start - 1, end):
            item = {"line": ix + 1, "text": lines[ix]}
            charge = len(json.dumps(item, ensure_ascii=True, separators=(",", ":")).encode()) + bool(results)
            if size + charge > MAX_SOURCE_BYTES:
                if not results:
                    return {"status": "line_too_large", "line": ix + 1,
                            "hint": "This line exceeds the bounded read; choose a different start."}
                break
            size += charge
            results.append(item)
        last = results[-1]["line"]
        return {"status": "ok", "unit": unit, "lines": results,
                "window_truncated": last < end,
                "next_start": last + 1 if last < len(lines) else None}
