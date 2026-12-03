"""Actor entry point: extract lat/lon(/depth) point time series from a gridded dataset."""

from __future__ import annotations

import csv
import os
import tempfile

from apify import Actor

from sv_core import runtime
from sv_core.billing import Ledger, units

from .config import EVENT_POINTS, EVENT_RUN, HARD_LIMITS, PUSH_BATCH, VALUES_PER_UNIT
from .extract import COLUMNS, OOB, extract
from .inputs import parse_input
from .source import open_dataset


def csv_cell(v):
    """Text from remote metadata (units, names) must not run as a spreadsheet formula."""
    if v is None:
        return ""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def write_csv(rows: list[dict], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: csv_cell(r.get(k)) for k in COLUMNS})


async def process(raw: dict, ledger: Ledger) -> dict:
    req = parse_input(raw)
    if req.health_check:
        from .healthcheck import run_health_check

        result = await run_health_check(req.health_check)
        await Actor.set_value("OUTPUT", result)
        await Actor.push_data(result)
        return result
    deadline = runtime.run_deadline(HARD_LIMITS)
    dset = await open_dataset(req.source_url)
    try:
        rows, summary = await extract(dset, req, deadline)
    finally:
        dset.close()
    summary = {
        "type": "summary",
        "source": {"type": dset.kind, "url": req.source_url},
        **summary,
        "outputFormat": req.output_format,
        "subsetRequests": dset.stats["requests"],
        "valuesFetched": dset.stats["values"],
    }
    if dset.kind == "erddap-griddap":
        summary["bytesFetched"] = dset.stats["bytes"]
    billable = sum(1 for r in rows if r["flag"] != OOB)
    summary["billableValues"] = billable
    if req.output_format == "csv":
        path = os.path.join(tempfile.mkdtemp(prefix="out-"), "output.csv")
        write_csv(rows, path)
        summary["fileKey"] = "output.csv"
        summary["fileUrl"] = await runtime.store_file(Actor, "output.csv", path, "text/csv; charset=utf-8")
        await Actor.push_data({"type": "result-file", **{k: summary[k] for k in ("fileUrl", "fileKey", "rows")}})
    else:
        for i in range(0, len(rows), PUSH_BATCH):
            await Actor.push_data(rows[i : i + PUSH_BATCH])
    await Actor.set_value("OUTPUT", summary)
    Actor.log.info(
        f"{len(rows)} rows ({billable} billable) from {summary['subsetRequests']} subset request(s), "
        f"{summary['valuesFetched']} grid values fetched"
    )
    ledger.add(EVENT_POINTS, units(billable, VALUES_PER_UNIT))
    ledger.add(EVENT_RUN)
    return {**summary, "rowsPreview": rows[:50]}


async def main() -> None:
    await runtime.run_actor(process)
