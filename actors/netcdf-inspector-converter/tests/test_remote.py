"""Live OPeNDAP checks against HYCOM. Skipped when the server is unreachable (run with -m remote)."""

import pytest

from conftest import MANIFEST
from src.convert_mode import convert
from src.inputs import parse_input
from src.inspect_mode import inspect
from src.source import resolve
from sv_core.errors import ActorError
from sv_core.limits import Deadline
from sv_core.testing import FixtureUnavailable, resolve_fixture

pytestmark = pytest.mark.remote
URL = MANIFEST["hycom"].source_url


@pytest.fixture(scope="module")
def hycom_available():
    try:
        resolve_fixture(MANIFEST["hycom"], timeout=30)
    except FixtureUnavailable as exc:
        pytest.skip(f"HYCOM OPeNDAP unavailable: {exc}")


async def test_hycom_inspect_and_subset(hycom_available, tmp_path):
    r = await resolve(parse_input({"fileUrl": URL}))
    try:
        report = inspect(r.source, r.info)
        wt = next(v for v in report["variables"] if v["name"] == "water_temp")
        assert wt["dtype"] == "int16" and wt["scaleFactor"] == 0.001 and wt["addOffset"] == 20.0
        assert report["coordinates"]["vertical"]["positive"] == "down"
        req = parse_input(
            {
                "fileUrl": URL,
                "mode": "convert",
                "variables": ["water_temp"],
                "bbox": [-70.1, 40, -70, 40.1],
                "timeRange": ["2024-01-01T00:00:00Z", "2024-01-01T00:00:00Z"],
                "verticalRange": [0, 10],
            }
        )
        res = convert(r.source, req, Deadline(300), str(tmp_path / "o.csv"))
        assert 0 < res.rows <= 200
        with pytest.raises(ActorError) as ei:
            convert(
                r.source,
                parse_input({"fileUrl": URL, "mode": "convert", "variables": ["water_temp"]}),
                Deadline(60),
                str(tmp_path / "big.csv"),
            )
        assert ei.value.code == "OUTPUT_TOO_LARGE" and ei.value.details["estimatedRows"] > 10**12
    finally:
        r.close()
