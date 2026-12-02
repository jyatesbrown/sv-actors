"""Streaming table writers (CSV, Parquet, JSON, NDJSON; optional gzip) built on pyarrow, one block at a time."""

from __future__ import annotations

import gzip as gz
import io
import json
import re

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

CONTENT_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "parquet": "application/vnd.apache.parquet",
    "json": "application/json; charset=utf-8",
    "ndjson": "application/x-ndjson; charset=utf-8",
}
GZIP_CONTENT_TYPE = "application/gzip"
GZIP_FORMATS = ("csv", "json", "ndjson")
JSON_SLICE_ROWS = 20_000
# Text starting with these characters is run as a formula by spreadsheet programs.
_FORMULA_START = r"^([=+\-@\t\r])"


def _defuse(text: str) -> str:
    return "'" + text if re.match(_FORMULA_START, text) else text


def _defuse_csv(table: pa.Table) -> pa.Table:
    """Prefix text cells that a spreadsheet would treat as formulas with a single quote (OWASP CSV injection)."""
    cols = []
    for col in table.columns:
        if pa.types.is_string(col.type) or pa.types.is_large_string(col.type):
            col = pc.replace_substring_regex(col, pattern=_FORMULA_START, replacement="'\\1")
        cols.append(col)
    return pa.Table.from_arrays(cols, schema=table.schema)


class TableWriter:
    def __init__(self, path: str, fmt: str, schema: pa.Schema, gzip: bool = False) -> None:
        self.path = path
        self.fmt = fmt
        gzip = gzip and fmt in GZIP_FORMATS
        self.schema = schema
        self.rows = 0
        self._fh = None
        self._writer = None
        if fmt == "parquet":
            self._writer = pq.ParquetWriter(path, schema, compression="zstd")
        elif fmt == "csv":
            self._fh = pa.CompressedOutputStream(path, "gzip") if gzip else open(path, "wb")
            self._csv_schema = pa.schema([f.with_name(_defuse(f.name)) for f in schema], metadata=schema.metadata)
            opts = pacsv.WriteOptions(quoting_style="needed")
            self._writer = pacsv.CSVWriter(self._fh, self._csv_schema, write_options=opts)
        else:
            if gzip:
                self._fh = io.TextIOWrapper(gz.open(path, "wb", compresslevel=6), encoding="utf-8")
            else:
                self._fh = open(path, "w", encoding="utf-8")
            if fmt == "json":
                self._fh.write("[")

    def write(self, table: pa.Table) -> None:
        if table.num_rows == 0:
            return
        table = table.cast(self.schema) if table.schema != self.schema else table
        if self.fmt == "csv":
            self._writer.write_table(_defuse_csv(table).rename_columns(self._csv_schema.names))
        elif self.fmt == "parquet":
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
