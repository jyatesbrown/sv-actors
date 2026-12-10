"""Live check against FEMA's NFHL service and the Census geocoder (run with -m remote)."""

import asyncio

import pytest

from src.http import Http, make_client
from src.inputs import parse_input
from src.main import resolve_all
from sv_core.limits import Deadline

pytestmark = pytest.mark.remote


def test_live_known_locations():
    async def go():
        async with make_client() as c:
            req = parse_input(
                {
                    "locations": [
                        "1700 Convention Center Dr, Miami Beach, FL 33139",
                        {"id": "orlando", "lat": 28.5383, "lon": -81.3792},
                    ]
                }
            )
            return await resolve_all(Http(c), req, Deadline(300), None)

    mb, orl = asyncio.run(go())
    assert mb["status"] == "OK" and mb["sfha"] and mb["floodZone"].startswith("A")
    assert mb["firmPanel"].startswith("12086C") and mb["communityId"] == "120651"
    assert orl["status"] == "OK" and not orl["sfha"] and orl["communityName"] == "CITY OF ORLANDO"
