"""Fixture manifest: small fixtures live in the repo, large ones are fetched by URL and cached.

A manifest is a JSON list of objects with ``id``, ``source_url`` and either ``path`` (stored in the
repo, relative to the manifest) or ``remote: true`` (downloaded on demand). Remote fixtures that
cannot be fetched raise ``FixtureUnavailable`` so test suites can skip them gracefully.
"""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class FixtureUnavailable(Exception):
    pass


@dataclass
class Fixture:
    id: str
    source_url: str
    description: str = ""
    path: str | None = None
    remote: bool = False
    opendap: bool = False
    tags: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)
    base_dir: Path = Path(".")

    @property
    def local_path(self) -> Path | None:
        return (self.base_dir / self.path) if self.path else None


def load_manifest(path: str | Path) -> dict[str, Fixture]:
    path = Path(path)
    items = json.loads(path.read_text())
    known = {"id", "source_url", "description", "path", "remote", "opendap", "tags"}
    out: dict[str, Fixture] = {}
    for item in items:
        extra = {k: v for k, v in item.items() if k not in known}
        out[item["id"]] = Fixture(**{k: v for k, v in item.items() if k in known}, extra=extra, base_dir=path.parent)
    return out


def cache_dir() -> Path:
    d = Path(os.environ.get("SV_FIXTURE_CACHE", Path.home() / ".cache" / "sv-fixtures"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_fixture(fx: Fixture, timeout: float = 120.0) -> str:
    """Return a local path (or the URL, for OPeNDAP fixtures) for a fixture."""
    if fx.local_path is not None:
        if not fx.local_path.exists():
            raise FileNotFoundError(fx.local_path)
        return str(fx.local_path)
    if fx.opendap:
        try:
            urllib.request.urlopen(fx.source_url + ".dds", timeout=timeout).read(64)
        except Exception as exc:  # noqa: BLE001
            raise FixtureUnavailable(f"{fx.id}: OPeNDAP source unavailable: {exc}") from exc
        return fx.source_url
    target = cache_dir() / f"{fx.id}{Path(fx.source_url.split('?')[0]).suffix or '.bin'}"
    if target.exists() and target.stat().st_size > 0:
        return str(target)
    tmp = target.with_suffix(target.suffix + ".part")
    try:
        req = urllib.request.Request(fx.source_url, headers={"User-Agent": "sv-actors-tests"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as fh:
            while chunk := resp.read(1 << 20):
                fh.write(chunk)
        tmp.rename(target)
    except Exception as exc:  # noqa: BLE001
        tmp.unlink(missing_ok=True)
        raise FixtureUnavailable(f"{fx.id}: source unavailable: {exc}") from exc
    return str(target)
