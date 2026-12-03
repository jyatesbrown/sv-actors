import asyncio
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[1] / "core"))
warnings.filterwarnings("ignore", category=UserWarning)
FIX = Path(__file__).parent / "fixtures"


def run_local(name: str, raw: dict):
    """Extract from a local fixture through the same path as a downloaded NetCDF file."""
    from src.extract import extract
    from src.inputs import parse_input
    from src.source import Dataset
    from sv_core.limits import Deadline
    from sv_core.netcdf.adapters import NetCDFAdapter
    from sv_core.netcdf.source import Resolved

    req = parse_input({"sourceUrl": "https://example.com/x.nc", **raw})
    src = NetCDFAdapter().open(str(FIX / name))
    dset = Dataset("netcdf", req.source_url, src.groups["/"], Resolved(src, {}))
    try:
        return asyncio.run(extract(dset, req, Deadline(60)))
    finally:
        dset.close()


def pytest_configure(config):
    config.addinivalue_line("markers", "remote: needs network access to public data servers")


@pytest.fixture
def local():
    return run_local
