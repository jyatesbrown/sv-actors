import json

import pytest

from sv_core.testing import FixtureUnavailable, compare, load_manifest, normalize, resolve_fixture


def test_compare_and_normalize():
    golden = {"a": 1.0, "b": [1, 2], "runId": "x"}
    assert compare({"a": 1.0000000001, "b": [1, 2], "runId": "y"}, golden) == []
    diffs = compare({"a": 2.0, "b": [1], "c": 1}, golden)
    assert any("$.a" in d for d in diffs) and any("length" in d for d in diffs) and any("$.c" in d for d in diffs)
    assert normalize({"x": float("nan"), "fileUrl": "u"}) == {"x": None}


def test_manifest_and_resolve(tmp_path):
    (tmp_path / "f.nc").write_bytes(b"CDF")
    manifest = tmp_path / "m.json"
    manifest.write_text(
        json.dumps(
            [
                {"id": "local", "source_url": "https://x", "path": "f.nc"},
                {"id": "gone", "source_url": "http://127.0.0.1:9/none.nc", "remote": True, "custom": 1},
            ]
        )
    )
    fx = load_manifest(manifest)
    assert resolve_fixture(fx["local"]).endswith("f.nc")
    assert fx["gone"].extra == {"custom": 1}
    with pytest.raises(FixtureUnavailable):
        resolve_fixture(fx["gone"], timeout=2)
