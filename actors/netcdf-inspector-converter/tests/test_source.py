import socket
from pathlib import Path

import httpx
import pytest
import respx

from conftest import fx
from src.inputs import parse_input
from src.source import looks_like_opendap, resolve, sniff_type
from sv_core.errors import ActorError

BASE = "https://data.example.org/files"


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    real = socket.getaddrinfo

    def fake(host, *a, **k):
        if host.endswith("example.org"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
        return real(host, *a, **k)

    monkeypatch.setattr(socket, "getaddrinfo", fake)


def mock_file(url, path, content_type="application/x-netcdf", size=None):
    body = Path(path).read_bytes()
    headers = {"content-type": content_type, "content-length": str(size or len(body))}
    respx.head(url).mock(return_value=httpx.Response(200, headers=headers))
    respx.get(url).mock(return_value=httpx.Response(200, content=body, headers={"content-type": content_type}))


@respx.mock
async def test_download_and_inspect():
    mock_file(f"{BASE}/oisst.nc", fx("oisst"))
    r = await resolve(parse_input({"fileUrl": f"{BASE}/oisst.nc"}))
    try:
        assert r.source.format_name == "NetCDF4" and "sst" in r.source.groups["/"]
        assert r.info["source"]["sizeBytes"] == Path(fx("oisst")).stat().st_size
    finally:
        r.close()


@respx.mock
@pytest.mark.parametrize("fid,expect", [("html", "HTML"), ("truncated", "could not be opened")])
async def test_not_netcdf(fid, expect):
    mock_file(f"{BASE}/x.nc", fx(fid), content_type="application/octet-stream")
    with pytest.raises(ActorError) as ei:
        await resolve(parse_input({"fileUrl": f"{BASE}/x.nc"}))
    assert ei.value.code == "NOT_NETCDF" and expect in ei.value.message


@respx.mock
async def test_too_large_rejected_before_download():
    mock_file(f"{BASE}/big.nc", fx("ref_360day"), size=3 * 1024**3)
    with pytest.raises(ActorError) as ei:
        await resolve(parse_input({"fileUrl": f"{BASE}/big.nc"}))
    assert ei.value.code == "FILE_TOO_LARGE"


@respx.mock
async def test_bad_url_404():
    respx.head(f"{BASE}/missing.nc").mock(return_value=httpx.Response(404))
    respx.get(f"{BASE}/missing.nc").mock(return_value=httpx.Response(404))
    with pytest.raises(ActorError) as ei:
        await resolve(parse_input({"fileUrl": f"{BASE}/missing.nc"}))
    assert ei.value.code == "HTTP_ERROR" and "404" in ei.value.message


@pytest.mark.parametrize("url", ["http://127.0.0.1/a.nc", "http://169.254.169.254/latest", "file:///etc/passwd"])
async def test_ssrf_blocked(url):
    with pytest.raises(ActorError) as ei:
        await resolve(parse_input({"fileUrl": url}))
    assert ei.value.code in ("URL_NOT_ALLOWED", "INVALID_INPUT")


def test_opendap_detection():
    assert looks_like_opendap("https://tds.hycom.org/thredds/dodsC/GLBy0.08/expt_93.0")
    assert looks_like_opendap("https://coastwatch.pfeg.noaa.gov/erddap/griddap/jplMURSST41")
    assert not looks_like_opendap("https://www.ncei.noaa.gov/data/x/oisst.nc")


def test_sniff():
    assert "HTML" in sniff_type(fx("html"))


def test_apify_token_only_over_https(monkeypatch):
    from src.source import _apify_headers

    monkeypatch.setenv("APIFY_TOKEN", "t")
    assert _apify_headers("https://api.apify.com/v2/key-value-stores/x/records/f")
    assert _apify_headers("http://api.apify.com/v2/key-value-stores/x/records/f") == {}
    assert _apify_headers("https://api.apify.com/v2/key-value-stores/x/records/f?signature=s") == {}
