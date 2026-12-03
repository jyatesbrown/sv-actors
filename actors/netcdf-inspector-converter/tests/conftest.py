import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parents[1] / "core"))

from sv_core.testing import load_manifest  # noqa: E402

MANIFEST = load_manifest(ROOT / "tests" / "fixtures" / "manifest.json")
warnings.filterwarnings("ignore", category=UserWarning)


def fx(fid: str) -> str:
    return str(MANIFEST[fid].local_path)


@pytest.fixture
def open_fx():
    from sv_core.netcdf.adapters import NetCDFAdapter

    opened = []

    def _open(fid):
        src = NetCDFAdapter().open(fx(fid))
        opened.append(src)
        return src

    yield _open
    for s in opened:
        s.close()


def pytest_configure(config):
    config.addinivalue_line("markers", "remote: needs network access to public data servers")
