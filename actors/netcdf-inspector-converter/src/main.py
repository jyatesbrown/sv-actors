"""Actor entry point: inspect or convert a NetCDF file / OPeNDAP dataset."""

from __future__ import annotations

import asyncio
import os
import tempfile
from datetime import UTC, datetime

from apify import Actor

from sv_core.billing import Ledger, units
from sv_core.errors import ActorError, internal_error
from sv_core.limits import Deadline
from sv_core.logging import log_event

from .config import EVENT_CONVERTED, EVENT_INSPECT, EVENT_ROWS, EVENT_STATS, HARD_LIMITS, ROWS_PER_UNIT
from .convert_mode import convert
from .inputs import parse_input
from .inspect_mode import inspect
from .source import resolve
from .writers import CONTENT_TYPES, GZIP_CONTENT_TYPE, GZIP_FORMATS


def run_deadline() -> Deadline:
    budget = HARD_LIMITS.run_timeout_s
    timeout_at = os.environ.get("ACTOR_TIMEOUT_AT") or os.environ.get("APIFY_TIMEOUT_AT")
    if timeout_at:
        try:
            end = datetime.fromisoformat(timeout_at.replace("Z", "+00:00"))
            budget = min(budget, (end - datetime.now(UTC)).total_seconds())
        except ValueError:
            pass
    return Deadline(max(30.0, budget - HARD_LIMITS.timeout_margin_s))


async def store_file(key: str, path: str, content_type: str) -> str:
    """Write a result file to the default key-value store and return its URL."""
    store = await Actor.open_key_value_store()
    store_id = os.environ.get("ACTOR_DEFAULT_KEY_VALUE_STORE_ID")
    token = os.environ.get("APIFY_TOKEN")
    if Actor.is_at_home() and store_id and token:
        import httpx

        # The internal API base URL keeps the upload off billed external data transfer.
        base = str(Actor.configuration.api_base_url or "https://api.apify.com").rstrip("/")
        Actor.log.info(f"Uploading result file via {base.split('//')[-1].split('/')[0]}")
        url = f"{base}/v2/key-value-stores/{store_id}/records/{key}"

        async def body():
            with open(path, "rb") as fh:
                while chunk := fh.read(1 << 20):
                    yield chunk

        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as client:
            resp = await client.put(
                url, content=body(), headers={"Content-Type": content_type, "Authorization": f"Bearer {token}"}
            )
            resp.raise_for_status()
    else:
        with open(path, "rb") as fh:
            await store.set_value(key, fh.read(), content_type=content_type)
    return await store.get_public_url(key)


async def process(raw: dict, ledger: Ledger) -> dict:
    req = parse_input(raw)
    if req.health_check:
        from .healthcheck import run_health_check

        result = await run_health_check(req.health_check)
        Actor.log.info(f"Health check passed: {len(req.health_check['cases'])} case(s)")
        await Actor.set_value("OUTPUT", result)
        await Actor.push_data(result)
        return result
    deadline = run_deadline()
    resolved = await resolve(req)
    try:
        if req.mode == "inspect":
            report = await asyncio.to_thread(inspect, resolved.source, resolved.info)
            await Actor.push_data({"type": "inspect", **report})
            await Actor.set_value("OUTPUT", report)
            ledger.add(EVENT_INSPECT)
            return report
        out_dir = tempfile.mkdtemp(prefix="out-")
        gzipped = req.gzip and req.output_format in GZIP_FORMATS
        key = f"output.{req.output_format}" + (".gz" if gzipped else "")
        result = await asyncio.to_thread(convert, resolved.source, req, deadline, os.path.join(out_dir, key))
        content_type = GZIP_CONTENT_TYPE if gzipped else CONTENT_TYPES[req.output_format]
        file_url = await store_file(key, result.path, content_type)
        summary = {
            "type": "convert",
            "source": resolved.info["source"],
            "variables": result.variables,
            "layout": req.layout,
            "outputFormat": req.output_format,
            "gzip": gzipped,
            "rowCount": result.rows,
            "estimatedRows": result.estimated_rows,
            "columns": result.columns,
            "units": result.units,
            "fileKey": key,
            "fileUrl": file_url,
            "rowsInDataset": result.buffer is not None,
            "notes": result.notes,
        }
        if req.include_stats:
            summary["stats"] = result.stats
        if result.buffer is not None:
            if result.buffer:
                await Actor.push_data(result.buffer)
        else:
            await Actor.push_data(
                {
                    "type": "result-file",
                    **{
                        k: summary[k]
                        for k in (
                            "fileUrl",
                            "fileKey",
                            "rowCount",
                            "columns",
                            "units",
                            "outputFormat",
                            "gzip",
                            "layout",
                            "variables",
                            "notes",
                        )
                    },
                }
            )
        await Actor.set_value("OUTPUT", summary)
        ledger.add(EVENT_CONVERTED)
        ledger.add(EVENT_ROWS, units(result.rows, ROWS_PER_UNIT))
        if req.include_stats:
            ledger.add(EVENT_STATS)
        return summary
    finally:
        resolved.close()


async def main() -> None:
    async with Actor:
        raw = await Actor.get_input() or {}
        ledger = Ledger()
        try:
            await process(raw, ledger)
        except Exception as exc:  # noqa: BLE001
            ledger.discard()
            err = exc if isinstance(exc, ActorError) else internal_error(exc)
            if not isinstance(exc, ActorError):
                Actor.log.exception("Unexpected error")
            record = err.to_record()
            log_event(Actor.log, "error", **record)
            await Actor.push_data({"type": "error", **record})
            await Actor.set_value("OUTPUT", record)
            await Actor.fail(status_message=err.status_message())
            return
        await ledger.commit()
