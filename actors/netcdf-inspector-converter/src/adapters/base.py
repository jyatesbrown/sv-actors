from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import xarray as xr

# Shared xarray decoding options: CF scale/offset and fill masking on, time decoding off (we decode
# time ourselves with cftime so every calendar is handled the same way), coordinate attributes kept.
OPEN_KWARGS: dict[str, Any] = {
    "mask_and_scale": True,
    "decode_times": False,
    "decode_timedelta": False,
    "decode_coords": False,
    "concat_characters": True,
}


@dataclass
class DimInfo:
    name: str
    group: str
    size: int
    unlimited: bool


@dataclass
class OpenedSource:
    """An opened file or endpoint: one lazily loaded Dataset per group (group path "/" is the root)."""

    format_name: str
    format_version: str | None
    groups: dict[str, xr.Dataset]
    dimensions: list[DimInfo]
    size_bytes: int | None = None
    remote: bool = False
    extra: dict[str, Any] = field(default_factory=dict)
    _closers: list = field(default_factory=list)

    def close(self) -> None:
        for ds in self.groups.values():
            try:
                ds.close()
            except Exception:  # noqa: BLE001
                pass
        for c in self._closers:
            try:
                c()
            except Exception:  # noqa: BLE001
                pass


class FormatAdapter(ABC):
    name: str = "base"

    @staticmethod
    @abstractmethod
    def probe(path: str) -> bool:
        """Cheap check of the file signature."""

    @abstractmethod
    def open(self, path_or_url: str) -> OpenedSource: ...
