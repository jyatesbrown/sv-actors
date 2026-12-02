"""HTTP(S) fetching with SSRF protection, redirect re-checks and streaming size limits.

Every request (including each redirect hop) is checked: the scheme must be http or https and
every address the host resolves to must be a public unicast address. Private, loopback,
link-local, CGNAT, multicast, reserved and unspecified addresses are refused.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpcore
import httpx

from .errors import FETCH_FAILED, FILE_TOO_LARGE, HTTP_ERROR, URL_NOT_ALLOWED, ActorError
from .limits import human_bytes

ALLOWED_SCHEMES = ("http", "https")
DEFAULT_TIMEOUT = httpx.Timeout(30.0, connect=15.0)
MAX_REDIRECTS = 5
USER_AGENT = "StrataVitaeLabs-Actor/1.0 (+https://apify.com)"
CHUNK = 1024 * 1024


def _resolve(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise ActorError(
            FETCH_FAILED,
            f"The host {host!r} could not be resolved ({exc.strerror or exc}).",
            "Check the URL for typos and that the server is reachable from the public internet.",
        ) from exc
    return sorted({info[4][0] for info in infos})


def is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def validate_url(url: str, resolver=_resolve) -> str:
    """Return ``url`` if it is an http(s) URL whose host resolves only to public addresses."""
    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise ActorError(URL_NOT_ALLOWED, f"Malformed URL: {exc}", "Provide a full http:// or https:// URL.") from exc
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        raise ActorError(
            URL_NOT_ALLOWED,
            f"URL scheme {parts.scheme or '(none)'!r} is not allowed.",
            "Use an http:// or https:// URL.",
        )
    host = parts.hostname
    if not host:
        raise ActorError(URL_NOT_ALLOWED, "The URL has no host.", "Provide a full http:// or https:// URL.")
    if parts.username or parts.password:
        raise ActorError(
            URL_NOT_ALLOWED,
            "URLs with embedded credentials are not accepted.",
            "Use a public URL without user:password@ in it.",
        )
    public_addresses(host, resolver)
    return url


def public_addresses(host: str, resolver=_resolve) -> list[str]:
    """Addresses ``host`` resolves to; raises unless every one is public."""
    try:
        addresses = [str(ipaddress.ip_address(host.strip("[]")))]
    except ValueError:
        addresses = resolver(host)
    blocked = [a for a in addresses if not is_public_ip(a)]
    if blocked or not addresses:
        raise ActorError(
            URL_NOT_ALLOWED,
            f"The host {host!r} resolves to a non-public address ({', '.join(blocked) or 'none'}).",
            "Only files on the public internet can be fetched. Use a public URL.",
        )
    return addresses


class _PinnedBackend(httpcore.AsyncNetworkBackend):
    """Resolves and checks the host at connect time and connects to the checked address.

    Without this, the HTTP client would resolve the host again after validate_url, and a DNS
    answer that changes in between (DNS rebinding) could reach a private address.
    """

    def __init__(self, inner: httpcore.AsyncNetworkBackend, resolver) -> None:
        self._inner = inner
        self._resolver = resolver

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        last: Exception | None = None
        for address in public_addresses(host, self._resolver):
            try:
                return await self._inner.connect_tcp(address, port, timeout, local_address, socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last = exc
        raise last  # type: ignore[misc]

    async def connect_unix_socket(self, *args, **kwargs):
        raise ActorError(URL_NOT_ALLOWED, "Unix sockets are not allowed.", "Use an http:// or https:// URL.")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class _GuardedTransport(httpx.AsyncHTTPTransport):
    def __init__(self, resolver=_resolve, **kwargs) -> None:
        super().__init__(**kwargs)
        self._resolver = resolver
        self._pool._network_backend = _PinnedBackend(self._pool._network_backend, resolver)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        validate_url(str(request.url), self._resolver)
        return await super().handle_async_request(request)


def make_client(headers: dict[str, str] | None = None, timeout=DEFAULT_TIMEOUT, resolver=_resolve) -> httpx.AsyncClient:
    """An httpx client whose transport validates every request, so redirects are re-checked."""
    return httpx.AsyncClient(
        transport=_GuardedTransport(resolver=resolver, retries=1),
        follow_redirects=True,
        max_redirects=MAX_REDIRECTS,
        timeout=timeout,
        headers={"User-Agent": USER_AGENT, **(headers or {})},
    )


@dataclass
class RemoteInfo:
    url: str
    final_url: str
    status: int
    size: int | None
    content_type: str | None
    accepts_ranges: bool


def _http_error(url: str, response: httpx.Response) -> ActorError:
    code = response.status_code
    hint = {
        401: "The server requires a login. Use a public URL or upload the file instead.",
        403: "The server refused access. Use a public URL or upload the file instead.",
        404: "The file was not found. Check the URL.",
        429: "The server is rate limiting requests. Wait and retry.",
    }.get(code, "Check that the URL is correct and the server is up, then retry.")
    return ActorError(HTTP_ERROR, f"GET {url} returned HTTP {code}.", hint, httpStatus=code)


def _wrap_transport_error(url: str, exc: Exception) -> ActorError:
    if isinstance(exc, ActorError):
        return exc
    if isinstance(exc, httpx.TooManyRedirects):
        return ActorError(FETCH_FAILED, f"Too many redirects for {url}.", "Use the final file URL directly.")
    if isinstance(exc, httpx.TimeoutException):
        return ActorError(FETCH_FAILED, f"Timed out fetching {url}.", "Retry later or use another mirror of the file.")
    message = f"Could not fetch {url}: {type(exc).__name__}: {exc}"[:400]
    return ActorError(FETCH_FAILED, message, "Check the URL and retry.")


async def head(url: str, headers: dict[str, str] | None = None, client: httpx.AsyncClient | None = None) -> RemoteInfo:
    """Size and type of a remote file without downloading it (HEAD, falling back to a 1-byte range GET)."""
    validate_url(url)
    own = client is None
    client = client or make_client(headers)
    try:
        try:
            resp = await client.head(url, headers=headers)
        except httpx.HTTPError as exc:
            raise _wrap_transport_error(url, exc) from exc
        if resp.status_code in (405, 501) or (resp.status_code == 403 and "amazonaws" not in url):
            try:
                async with client.stream("GET", url, headers={**(headers or {}), "Range": "bytes=0-0"}) as r2:
                    resp = r2
            except httpx.HTTPError as exc:
                raise _wrap_transport_error(url, exc) from exc
        if resp.status_code >= 400:
            raise _http_error(url, resp)
        size = None
        content_range = resp.headers.get("content-range", "")
        if "/" in content_range and content_range.rsplit("/", 1)[1].isdigit():
            size = int(content_range.rsplit("/", 1)[1])
        elif resp.headers.get("content-length", "").isdigit() and resp.status_code != 206:
            size = int(resp.headers["content-length"])
        if resp.headers.get("content-encoding") not in (None, "identity"):
            size = None
        return RemoteInfo(
            url=url,
            final_url=str(resp.url),
            status=resp.status_code,
            size=size,
            content_type=resp.headers.get("content-type"),
            accepts_ranges=resp.headers.get("accept-ranges", "").lower() == "bytes",
        )
    finally:
        if own:
            await client.aclose()


async def fetch_bytes(url: str, max_bytes: int, headers: dict[str, str] | None = None) -> tuple[bytes, httpx.Response]:
    """Fetch a small resource fully into memory, refusing anything larger than ``max_bytes``."""
    validate_url(url)
    async with make_client(headers) as client:
        try:
            async with client.stream("GET", url) as resp:
                if resp.status_code >= 400:
                    raise _http_error(url, resp)
                buf = bytearray()
                async for chunk in resp.aiter_bytes(CHUNK):
                    buf.extend(chunk)
                    if len(buf) > max_bytes:
                        raise ActorError(
                            FILE_TOO_LARGE,
                            f"{url} is larger than {human_bytes(max_bytes)}.",
                            "Use a smaller resource.",
                            limitBytes=max_bytes,
                        )
                return bytes(buf), resp
        except httpx.HTTPError as exc:
            raise _wrap_transport_error(url, exc) from exc


async def download(
    url: str,
    path: str,
    max_bytes: int,
    headers: dict[str, str] | None = None,
    on_progress=None,
) -> int:
    """Stream ``url`` to ``path``; abort and delete the partial file once ``max_bytes`` is exceeded."""
    validate_url(url)
    written = 0
    async with make_client(headers, timeout=httpx.Timeout(60.0, connect=15.0)) as client:
        try:
            async with client.stream("GET", url) as resp:
                if resp.status_code >= 400:
                    raise _http_error(url, resp)
                declared = resp.headers.get("content-length")
                too_big = declared and declared.isdigit() and int(declared) > max_bytes
                if too_big and not resp.headers.get("content-encoding"):
                    raise ActorError(
                        FILE_TOO_LARGE,
                        f"The file is {human_bytes(int(declared))}; the limit is {human_bytes(max_bytes)}.",
                        "Use a smaller file, or an OPeNDAP URL so only the requested subset is downloaded.",
                        sizeBytes=int(declared),
                        limitBytes=max_bytes,
                    )
                encoded = bool(resp.headers.get("content-encoding"))
                chunks = resp.aiter_bytes(CHUNK) if encoded else resp.aiter_raw(CHUNK)
                with open(path, "wb") as fh:
                    async for chunk in chunks:
                        written += len(chunk)
                        if written > max_bytes:
                            raise ActorError(
                                FILE_TOO_LARGE,
                                f"The download exceeded the {human_bytes(max_bytes)} limit.",
                                "Use a smaller file, or an OPeNDAP URL so only the requested subset is downloaded.",
                                limitBytes=max_bytes,
                            )
                        fh.write(chunk)
                        if on_progress:
                            on_progress(written)
        except BaseException as exc:
            if os.path.exists(path):
                os.remove(path)
            if isinstance(exc, httpx.HTTPError):
                raise _wrap_transport_error(url, exc) from exc
            raise
    return written


def guarded_requests_session(headers: dict[str, str] | None = None):
    """A ``requests.Session`` that validates every request URL (including redirect hops).

    For libraries that take a requests session, such as pydap for OPeNDAP access.
    """
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

    class _Pool(HTTPConnectionPool):
        ConnectionCls = _pinned_connection_classes()[0]

    class _TLSPool(HTTPSConnectionPool):
        ConnectionCls = _pinned_connection_classes()[1]

    class _Adapter(HTTPAdapter):
        def init_poolmanager(self, *args, **kwargs):  # noqa: ANN001
            super().init_poolmanager(*args, **kwargs)
            self.poolmanager.pool_classes_by_scheme = {"http": _Pool, "https": _TLSPool}

        def send(self, request, *args, **kwargs):  # noqa: ANN001
            validate_url(request.url)
            return super().send(request, *args, **kwargs)

    session = requests.Session()
    session.max_redirects = MAX_REDIRECTS
    session.headers.update({"User-Agent": USER_AGENT, **(headers or {})})
    adapter = _Adapter(max_retries=1)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


def _pinned_connection_classes():
    """urllib3 connection classes that check the resolved address at connect time (see _PinnedBackend)."""
    from urllib3.connection import HTTPConnection, HTTPSConnection
    from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
    from urllib3.util import connection

    class _Pinned:
        def _new_conn(self):  # noqa: ANN202
            last: Exception | None = None
            for address in public_addresses(self._dns_host, _resolve):
                try:
                    return connection.create_connection(
                        (address, self.port),
                        self.timeout,
                        source_address=self.source_address,
                        socket_options=self.socket_options,
                    )
                except TimeoutError as exc:
                    last = ConnectTimeoutError(self, f"Connection to {self.host} timed out.")
                    last.__cause__ = exc
                except OSError as exc:
                    last = NewConnectionError(self, f"Failed to establish a new connection: {exc}")
                    last.__cause__ = exc
            raise last  # type: ignore[misc]

    class PinnedHTTPConnection(_Pinned, HTTPConnection):
        pass

    class PinnedHTTPSConnection(_Pinned, HTTPSConnection):
        pass

    return PinnedHTTPConnection, PinnedHTTPSConnection
