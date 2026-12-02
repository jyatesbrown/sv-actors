"""Streaming table writers (CSV, Parquet, JSON, NDJSON) built on pyarrow, one block at a time."""

from __future__ import annotations

import json

import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

CONTENT_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "parquet": "application/vnd.apache.parquet",
    "json": "application/json; charset=utf-8",
    "ndjson": "application/x-ndjson; charset=utf-8",
}
JSON_SLICE_ROWS = 20_000


class TableWriter:
    def __init__(self, path: str, fmt: str, schema: pa.Schema) -> None:
        self.path = path
        self.fmt = fmt
        self.schema = schema
        self.rows = 0
        self._fh = None
        self._writer = None
        if fmt == "parquet":
            self._writer = pq.ParquetWriter(path, schema, compression="zstd")
        elif fmt == "csv":
            self._fh = open(path, "wb")
            self._writer = pacsv.CSVWriter(self._fh, schema, write_options=pacsv.WriteOptions(quoting_style="needed"))
        else:
            self._fh = open(path, "w", encoding="utf-8")
            if fmt == "json":
                self._fh.write("[")

    def write(self, table: pa.Table) -> None:
        if table.num_rows == 0:
            return
        table = table.cast(self.schema) if table.schema != self.schema else table
        if self.fmt in ("csv", "parquet"):
            self._writer.write_table(table)
        else:
            sep = ",\n" if self.fmt == "json" else "\n"
            # Serialise in slices so a 2M-row block never exists as Python dicts all at once.
            for start in range(0, table.num_rows, JSON_SLICE_ROWS):
                rows = table.slice(start, JSON_SLICE_ROWS).to_pylist()
                parts = [json.dumps(r, ensure_ascii=False, allow_nan=False, default=str) for r in rows]
                if self.fmt == "json":
                    self._fh.write(("\n" if self.rows == 0 and start == 0 else ",\n") + sep.join(parts))
                else:
                    self._fh.write(sep.join(parts) + "\n")
        self.rows += table.num_rows

    def close(self) -> None:
        if self._writer is not None:
            self._writer.close()
        if self._fh is not None:
            if self.fmt == "json":
                self._fh.write("\n]\n" if self.rows else "]\n")
            self._fh.close()
