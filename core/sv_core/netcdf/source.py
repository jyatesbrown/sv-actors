"""Resolve a NetCDF source (URL, uploaded record or OPeNDAP URL) to an opened source, size checks first."""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

from sv_core import fetch
from sv_core.errors import FETCH_FAILED, ActorError
from sv_core.limits import check_input_size, human_bytes

from .adapters import NetCDFAdapter, OPeNDAPAdapter, OpenedSource, adapter_for_file
from .errors import NOT_NETCDF

_DAP_PATH = re.compile(r"/(dodsC|opendap|dap|griddap|tabledap)/", re.I)
_DAP_SUFFIX = re.compile(r"\.(dds|das|dmr|dmr\.xml|html|info|ascii)$", re.I)


@dataclass
class Resolved:
    source: OpenedSource
    info: dict
    cleanup: list = field(default_factory=list)

    def close(self) -> None:
        self.source.close()
        for c in self.cleanup:
            try:
                c()
            except Exception:  # noqa: BLE001
                pass


def looks_like_opendap(url: str) -> bool:
    path = urlsplit(url).path
    return bool(_DAP_PATH.search(path)) and not path.lower().endswith((".csv", ".json", ".zip", ".gz"))


def strip_dap_suffix(url: str) -> str:
    base = url.split("?", 1)[0]
    return _DAP_SUFFIX.sub("", base)


def _apify_headers(url: str) -> dict[str, str]:
    token = os.environ.get("APIFY_TOKEN")
    parts = urlsplit(url)
    if "signature=" in parts.query:
        return {}
    host = parts.hostname or ""
    ok = token and parts.scheme == "https" and host == "api.apify.com"
    return {"Authorization": f"Bearer {token}"} if ok else {}


def sniff_type(path: str) -> str:
    with open(path, "rb") as fh:
        head = fh.read(512)
    if head.startswith(b"GRIB"):
        return "GRIB (not supported in this version; planned for v2)"
    if head.startswith(b"\x1f\x8b"):
        return "gzip archive (decompress it first)"
    if head.startswith(b"PK"):
        return "zip archive (extract the .nc file first)"
    if head.lstrip().lower().startswith((b"<!doctype html", b"<html")):
        return "HTML page (the URL points to a web page, not the file)"
    if head.lstrip().startswith((b"{", b"[")):
        return "JSON"
    if head.startswith(b"\x89PNG") or head.startswith(b"\xff\xd8"):
        return "image"
    return "unknown binary or text"


def _not_netcdf(path: str) -> ActorError:
    kind = sniff_type(path)
    return ActorError(
        NOT_NETCDF,
        f"The file is not NetCDF (detected: {kind}).",
        "Provide a NetCDF3 (.nc, CDF signature) or NetCDF4/HDF5 (.nc, .nc4) file, or an OPeNDAP dataset URL.",
        detectedType=kind,
    )


async def _open_opendap(url: str, original: str) -> Resolved:
    base = strip_dap_suffix(url)
    try:
        body, _ = await fetch.fetch_bytes(base + ".dds", 5 * 1024 * 1024)
    except ActorError as exc:
        if exc.code in ("URL_NOT_ALLOWED",):
            raise
        raise ActorError(
            exc.code,
            f"OPeNDAP metadata request failed: {exc.message}",
            "Check that the URL is an OPeNDAP dataset URL (adding .dds in a browser shows its structure).",
            **exc.details,
        ) from exc
    if b"Dataset" not in body[:2000]:
        raise ActorError(
            NOT_NETCDF,
            "The URL looks like OPeNDAP but its .dds response is not a DAP dataset description.",
            "Use the OPeNDAP dataset URL (THREDDS: the dodsC link) without .html or a query string.",
        )
    src = await asyncio.to_thread(OPeNDAPAdapter().open, base)
    return Resolved(src, {"source": {"type": "opendap", "url": original}, "input": {"fileUrl": original}})


async def _download_and_open(url: str, original: str, kind: str, input_key: str, max_bytes: int) -> Resolved:
    headers = _apify_headers(url)
    info = await fetch.head(url, headers=headers)
    check_input_size(info.size, max_bytes)
    if info.content_type and "text/html" in info.content_type.lower() and looks_like_opendap(info.final_url):
        return await _open_opendap(info.final_url, original)
    tmpdir = tempfile.mkdtemp(prefix="nc-")
    path = os.path.join(tmpdir, "input.nc")
    await fetch.download(url, path, max_bytes, headers=headers)
    cleanup = [lambda: _rm(tmpdir)]
    if not NetCDFAdapter.probe(path):
        if info.content_type and "html" in info.content_type.lower():
            _rm(tmpdir)
            # Maybe an OPeNDAP server root or landing page: try .dds once.
            if looks_like_opendap(url):
                return await _open_opendap(url, original)
        err = _not_netcdf(path)
        _rm(tmpdir)
        raise err
    adapter = adapter_for_file(path)
    try:
        src = await asyncio.to_thread(adapter.open, path)
    except Exception:
        _rm(tmpdir)
        raise
    return Resolved(
        src,
        {"source": {"type": kind, "url": original, "sizeBytes": src.size_bytes}, "input": {input_key: original}},
        cleanup,
    )


def _rm(d: str) -> None:
    import shutil

    shutil.rmtree(d, ignore_errors=True)


def _local_record(key: str) -> str | None:
    base = Path(os.environ.get("APIFY_LOCAL_STORAGE_DIR", "storage")) / "key_value_stores" / "default"
    for p in base.glob(f"{key}*"):
        if p.is_file() and not p.name.endswith(".__metadata__.json"):
            return str(p)
    return None


async def resolve(file_url: str | None, file: str | None, max_bytes: int) -> Resolved:
    """Open ``file_url`` (download, or OPeNDAP without download) or the uploaded record ``file``."""
    if file_url:
        url = file_url
        fetch.validate_url(url)
        if looks_like_opendap(url) or url.lower().startswith(("dap2://", "dap4://")):
            return await _open_opendap(url, url)
        return await _download_and_open(url, url, "url", "fileUrl", max_bytes)
    value = file or ""
    if value.lower().startswith(("http://", "https://")):
        fetch.validate_url(value)
        return await _download_and_open(value, value, "upload", "file", max_bytes)
    # A key-value store record key: "key" (default store) or "storeId/key".
    store, _, key = value.rpartition("/")
    store = (
        store
        or os.environ.get("ACTOR_DEFAULT_KEY_VALUE_STORE_ID")
        or os.environ.get("APIFY_DEFAULT_KEY_VALUE_STORE_ID")
    )
    if os.environ.get("APIFY_IS_AT_HOME") == "1" and store:
        url = f"https://api.apify.com/v2/key-value-stores/{quote(store)}/records/{quote(key)}"
        return await _download_and_open(url, value, "upload", "file", max_bytes)
    local = _local_record(key)
    if not local:
        raise ActorError(
            FETCH_FAILED,
            f"Key-value store record {value!r} was not found.",
            "Upload the file in the file field, or give a public fileUrl.",
        )
    check_input_size(os.path.getsize(local), max_bytes)
    if not NetCDFAdapter.probe(local):
        raise _not_netcdf(local)
    src = await asyncio.to_thread(NetCDFAdapter().open, local)
    return Resolved(
        src, {"source": {"type": "upload", "key": value, "sizeBytes": src.size_bytes}, "input": {"file": value}}
    )


__all__ = ["Resolved", "human_bytes", "looks_like_opendap", "resolve", "sniff_type", "strip_dap_suffix"]
