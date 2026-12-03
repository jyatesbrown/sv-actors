"""Actor entry point: inspect or convert a NetCDF file / OPeNDAP dataset."""

from __future__ import annotations

import asyncio
import os
import tempfile

from apify import Actor

from sv_core import runtime
from sv_core.billing import Ledger, units
from sv_core.limits import Deadline

from .config import EVENT_CONVERTED, EVENT_INSPECT, EVENT_ROWS, EVENT_STATS, HARD_LIMITS, ROWS_PER_UNIT
from .convert_mode import convert
from .inputs import parse_input
from .inspect_mode import inspect
from .source import resolve
from .writers import CONTENT_TYPES, GZIP_CONTENT_TYPE, GZIP_FORMATS


def run_deadline() -> Deadline:
    return runtime.run_deadline(HARD_LIMITS)


async def store_file(key: str, path: str, content_type: str) -> str:
    return await runtime.store_file(Actor, key, path, content_type)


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
    await runtime.run_actor(process)
