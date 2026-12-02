import json

import pyarrow as pa

from src import writers
from src.writers import TableWriter


def _table(n):
    return pa.table({"i": pa.array(range(n), pa.int64()), "s": pa.array([f"r{k}" for k in range(n)], pa.string())})


def test_json_written_in_slices(tmp_path, monkeypatch):
    monkeypatch.setattr(writers, "JSON_SLICE_ROWS", 3)
    t = _table(7)
    for fmt in ("json", "ndjson"):
        path = tmp_path / f"o.{fmt}"
        w = TableWriter(str(path), fmt, t.schema)
        w.write(t)
        w.write(t)
        w.close()
        text = path.read_text()
        rows = json.loads(text) if fmt == "json" else [json.loads(line) for line in text.splitlines()]
        assert [r["i"] for r in rows] == list(range(7)) * 2
