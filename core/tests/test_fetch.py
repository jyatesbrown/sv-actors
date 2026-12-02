import httpx
import pytest
import respx

from sv_core import fetch
from sv_core.errors import ActorError


def public(host):
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/a.nc",
        "file:///etc/passwd",
        "http://127.0.0.1/a",
        "http://10.0.0.5/a",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/a",
        "http://[::ffff:127.0.0.1]/a",
        "http://100.64.0.1/a",
        "http://0.0.0.0/a",
        "http://user:pw@example.com/a",
        "http:///nohost",
    ],
)
def test_validate_url_blocks(url):
    with pytest.raises(ActorError) as ei:
        fetch.validate_url(url, resolver=public)
    assert ei.value.code == "URL_NOT_ALLOWED"


def test_validate_url_blocks_hostname_resolving_private():
    with pytest.raises(ActorError):
        fetch.validate_url("http://internal.example/a", resolver=lambda h: ["93.184.216.34", "192.168.1.1"])


def test_validate_url_allows_public():
    assert fetch.validate_url("https://example.com/a.nc", resolver=public)


@pytest.fixture
def public_dns(monkeypatch):
    def resolver(host):
        if host == "evil.example":
            return ["127.0.0.1"]
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch, "_resolve", resolver)
    monkeypatch.setattr(fetch.validate_url, "__defaults__", (resolver,))
    monkeypatch.setattr(fetch._GuardedTransport.__init__, "__defaults__", (resolver,))
    monkeypatch.setattr(fetch.make_client, "__defaults__", (None, fetch.DEFAULT_TIMEOUT, resolver))


@pytest.mark.asyncio
async def test_redirect_to_private_is_rechecked(public_dns):
    with respx.mock(assert_all_called=False) as mock:
        mock.get("https://good.example/a.nc").mock(
            return_value=httpx.Response(302, headers={"location": "http://evil.example/secret"})
        )
        mock.get("http://evil.example/secret").mock(return_value=httpx.Response(200, content=b"secret"))
        with pytest.raises(ActorError) as ei:
            await fetch.fetch_bytes("https://good.example/a.nc", 100)
        assert ei.value.code == "URL_NOT_ALLOWED"


@pytest.mark.asyncio
async def test_download_enforces_size_while_streaming(public_dns, tmp_path):
    body = b"x" * 5000
    with respx.mock() as mock:
        mock.get("https://good.example/big.nc").mock(return_value=httpx.Response(200, content=body))
        target = tmp_path / "f.nc"
        with pytest.raises(ActorError) as ei:
            await fetch.download("https://good.example/big.nc", str(target), max_bytes=1000)
        assert ei.value.code == "FILE_TOO_LARGE"
        assert not target.exists()
        n = await fetch.download("https://good.example/big.nc", str(target), max_bytes=10000)
        assert n == 5000 and target.read_bytes() == body


@pytest.mark.asyncio
async def test_head_reports_size_and_http_errors(public_dns):
    with respx.mock() as mock:
        mock.head("https://good.example/a.nc").mock(
            return_value=httpx.Response(200, headers={"content-length": "1234"})
        )
        mock.head("https://good.example/missing.nc").mock(return_value=httpx.Response(404))
        info = await fetch.head("https://good.example/a.nc")
        assert info.size == 1234
        with pytest.raises(ActorError) as ei:
            await fetch.head("https://good.example/missing.nc")
        assert ei.value.code == "HTTP_ERROR" and ei.value.details["httpStatus"] == 404


def test_requests_session_blocks_private():
    s = fetch.guarded_requests_session()
    with pytest.raises(ActorError):
        s.get("http://127.0.0.1:1/x", timeout=1)


def _rebinding():
    calls = []

    def resolver(host):
        calls.append(host)
        return ["93.184.216.34"] if len(calls) == 1 else ["10.0.0.5"]

    return resolver


@pytest.mark.asyncio
async def test_httpx_connect_rechecks_resolved_address():
    async with fetch.make_client(resolver=_rebinding()) as client:
        with pytest.raises(ActorError) as e:
            await client.get("http://rebind.example/a.nc")
    assert e.value.code == "URL_NOT_ALLOWED"


@pytest.mark.asyncio
async def test_httpx_connects_to_checked_address():
    seen = []

    class Inner:
        async def connect_tcp(self, host, port, *a):
            seen.append(host)
            return "stream"

    backend = fetch._PinnedBackend(Inner(), lambda h: ["93.184.216.34"])
    assert await backend.connect_tcp("files.example", 443) == "stream" and seen == ["93.184.216.34"]


def test_requests_connect_rechecks_resolved_address(monkeypatch):
    monkeypatch.setattr(fetch, "_resolve", _rebinding())
    monkeypatch.setattr(fetch.validate_url, "__defaults__", (fetch._resolve,))
    s = fetch.guarded_requests_session()
    with pytest.raises(ActorError) as e:
        s.get("http://rebind.example/x", timeout=1)
    assert e.value.code == "URL_NOT_ALLOWED"
