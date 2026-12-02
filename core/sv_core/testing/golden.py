"""Compare an Actor's output with a stored golden result, ignoring volatile fields."""

from __future__ import annotations

import math
from typing import Any

DEFAULT_IGNORE = frozenset({"runId", "fileUrl", "fullReportUrl", "generatedAt", "elapsedMs", "url", "storeId"})


def normalize(value: Any, ignore: frozenset[str] = DEFAULT_IGNORE, digits: int = 6) -> Any:
    if isinstance(value, dict):
        return {k: normalize(v, ignore, digits) for k, v in sorted(value.items()) if k not in ignore}
    if isinstance(value, (list, tuple)):
        return [normalize(v, ignore, digits) for v in value]
    if isinstance(value, float):
        if math.isnan(value):
            return None
        return round(value, digits)
    return value


def compare(
    actual: Any, golden: Any, ignore: frozenset[str] = DEFAULT_IGNORE, rel_tol: float = 1e-6, path: str = "$"
) -> list[str]:
    """Return a list of human-readable differences (empty when equal)."""
    diffs: list[str] = []
    if isinstance(golden, dict) and isinstance(actual, dict):
        for key in sorted(set(golden) | set(actual)):
            if key in ignore:
                continue
            if key not in actual:
                diffs.append(f"{path}.{key}: missing (expected {_short(golden[key])})")
            elif key not in golden:
                diffs.append(f"{path}.{key}: unexpected {_short(actual[key])}")
            else:
                diffs += compare(actual[key], golden[key], ignore, rel_tol, f"{path}.{key}")
    elif isinstance(golden, list) and isinstance(actual, list):
        if len(golden) != len(actual):
            diffs.append(f"{path}: length {len(actual)} != expected {len(golden)}")
        for i, (a, g) in enumerate(zip(actual, golden, strict=False)):
            diffs += compare(a, g, ignore, rel_tol, f"{path}[{i}]")
    elif isinstance(golden, float) or isinstance(actual, float):
        if golden is None or actual is None:
            if golden is not actual:
                diffs.append(f"{path}: {_short(actual)} != expected {_short(golden)}")
        elif not (isinstance(actual, (int, float)) and isinstance(golden, (int, float))):
            diffs.append(f"{path}: {_short(actual)} != expected {_short(golden)}")
        elif not math.isclose(float(actual), float(golden), rel_tol=rel_tol, abs_tol=1e-9):
            diffs.append(f"{path}: {actual} != expected {golden}")
    elif actual != golden:
        diffs.append(f"{path}: {_short(actual)} != expected {_short(golden)}")
    return diffs


def _short(v: Any, n: int = 80) -> str:
    s = repr(v)
    return s if len(s) <= n else s[: n - 3] + "..."
