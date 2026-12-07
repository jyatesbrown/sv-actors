"""Actor entry point: inspect or convert a NetCDF file / OPeNDAP dataset."""

from __future__ import annotations

import asyncio
import math
import os
import tempfile

from apify import Actor

from sv_core import runtime
from sv_core.billing import Ledger, units
from sv_core.errors import INVALID_INPUT, ActorError
from sv_core.limits import Deadline

from .config import (
    EVENT_CONVERTED,
    EVENT_DATASET_ROWS,
    EVENT_INSPECT,
    EVENT_ROWS,
    EVENT_STATS,
    HARD_LIMITS,
    ROWS_PER_UNIT,
)
from .convert_mode import convert
from .inputs import parse_input
from .inspect_mode import inspect
from .source import resolve
from .writers import CONTENT_TYPES, GZIP_CONTENT_TYPE, GZIP_FORMATS


def run_deadline() -> Deadline:
    return runtime.run_deadline(HARD_LIMITS)


async def store_file(key: str, path: str, content_type: str) -> str:
    return await runtime.store_file(Actor, key, path, content_type)


def row_budget(req) -> int | None:
    """Rows that fit in the run's maximum charge when every row is also written to the dataset."""
    if not req.write_all_rows_to_dataset:
        return None
    info = Actor.get_charging_manager().get_pricing_info()
    prices = info.per_event_prices
    if info.is_pay_per_event and EVENT_DATASET_ROWS not in prices:
        raise ActorError(
            INVALID_INPUT,
            "writeAllRowsToDataset is not available yet.",
            "Turn off writeAllRowsToDataset: the first 100 rows go to the dataset and the full result to the file.",
        )
    per_unit = float(prices.get(EVENT_ROWS, 0)) + float(prices.get(EVENT_DATASET_ROWS, 0))
    limit = float(info.max_total_charge_usd)
    if not info.is_pay_per_event or not per_unit or math.isinf(limit):
        return None
    fixed = float(prices.get(EVENT_CONVERTED, 0)) + (float(prices.get(EVENT_STATS, 0)) if req.include_stats else 0)
    return max(0, math.floor((limit - fixed) / per_unit + 1e-9)) * ROWS_PER_UNIT


def dataset_sink(loop: asyncio.AbstractEventLoop):
    """Push rows from the conversion thread, waiting for each push so memory stays bounded."""

    def push(rows: list[dict]) -> None:
        asyncio.run_coroutine_threadsafe(Actor.push_data(rows), loop).result()

    return push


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
        write_all = req.write_all_rows_to_dataset
        sink = dataset_sink(asyncio.get_running_loop()) if write_all else None
        result = await asyncio.to_thread(
            convert, resolved.source, req, deadline, os.path.join(out_dir, key), sink, row_budget(req)
        )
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
            "rowsInDataset": result.rows if write_all else len(result.preview),
            "datasetPreview": not write_all and result.rows > len(result.preview),
            "notes": result.notes,
        }
        if req.include_stats:
            summary["stats"] = result.stats
        if not write_all:
            if result.preview:
                await Actor.push_data(result.preview)
            await Actor.push_data(
                {
                    "type": "result-file",
                    **{
                        k: summary[k]
                        for k in (
                            "fileUrl",
                            "fileKey",
                            "rowCount",
                            "rowsInDataset",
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
        if write_all:
            ledger.add(EVENT_DATASET_ROWS, units(result.rows, ROWS_PER_UNIT))
        if req.include_stats:
            ledger.add(EVENT_STATS)
        return summary
    finally:
        resolved.close()


async def main() -> None:
    await runtime.run_actor(process)
