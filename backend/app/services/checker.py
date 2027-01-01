"""Makes one request and judges the answer. No database code here.

Users choose the address, so this is a server-side request forgery (SSRF) risk: someone
could point a monitor at our own database, or at the cloud metadata address (100.100.100.200
on Alibaba Cloud, 169.254.169.254 elsewhere) and read secrets from the result. So:

1. The name is resolved here, and every address must be public.
2. The connection goes to exactly the address that was checked. Resolving again would let
   an attacker answer differently the second time (DNS rebinding).
3. Redirects are not followed, because they could lead to a private address.
4. The response body is never stored or shown.
"""

import asyncio
import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

import httpx

from app.core.config import get_settings

MAX_BODY = 512 * 1024  # enough to look for a keyword, too little to fill the memory
_TLS = ssl.create_default_context()

ERRORS = {
    "timeout": "No answer in time",
    "dns": "The host name could not be found",
    "connection": "The connection failed",
    "tls": "The HTTPS certificate is not valid",
    "private_address": "Private addresses cannot be monitored",
    "status": "Unexpected status code",
    "keyword": "The expected text was missing",
    "protocol": "The answer was not valid HTTP",
}


class Target(Protocol):
    url: str
    method: str
    expected_status: int
    keyword: str | None
    timeout_seconds: int
    slow_ms: int | None


@dataclass
class Result:
    checked_at: datetime
    ok: bool
    slow: bool = False
    status_code: int | None = None
    response_ms: int | None = None
    error: str | None = None


class CheckError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    mapped = getattr(ip, "ipv4_mapped", None)  # ::ffff:10.0.0.1 is really 10.0.0.1
    ip = mapped or ip
    return ip.is_global and not ip.is_multicast


async def resolve(host: str, port: int) -> str:
    """Returns one safe address for this host."""
    loop = asyncio.get_running_loop()
    try:
        found = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise CheckError("dns") from exc
    addresses = [entry[4][0] for entry in found]
    allowed = host.lower() in get_settings().allowed_private_hosts
    if not allowed and not all(is_public(a) for a in addresses):
        raise CheckError("private_address")
    return next((a for a in addresses if ":" not in a), addresses[0])


async def check(target: Target) -> Result:
    result = Result(checked_at=datetime.now(UTC), ok=False)
    start = time.perf_counter()

    def elapsed() -> int:
        return round((time.perf_counter() - start) * 1000)

    try:
        # One limit for everything. Separate limits per phase could add up to minutes
        # against a server that sends one byte at a time.
        async with asyncio.timeout(target.timeout_seconds):
            await _request(target, result, elapsed)
    except CheckError as exc:
        result.error = exc.code
    except (TimeoutError, httpx.TimeoutException):
        result.error = "timeout"
    except httpx.ConnectError as exc:
        result.error = "tls" if "CERTIFICATE" in str(exc).upper() else "connection"
    except httpx.NetworkError:
        result.error = "connection"
    except (httpx.HTTPError, httpx.InvalidURL):
        result.error = "protocol"
    result.ok = result.error is None
    result.slow = bool(result.ok and target.slow_ms and result.response_ms > target.slow_ms)
    return result


async def _request(target: Target, result: Result, elapsed) -> None:
    url = httpx.URL(target.url)
    port = url.port or (443 if url.scheme == "https" else 80)
    address = await resolve(url.host, port)
    request_args = {
        "headers": {
            "Host": url.netloc.decode(),
            "User-Agent": "PulseOps/1.0 (uptime check)",
            "Accept-Encoding": "identity",  # a compressed body could expand enormously
        },
        # The certificate is still checked against the name, not the address.
        "extensions": {"sni_hostname": url.raw_host.decode()},
    }
    # trust_env=False: a proxy from the environment would undo the pinned address.
    async with (
        httpx.AsyncClient(verify=_TLS, trust_env=False, timeout=target.timeout_seconds) as client,
        client.stream(target.method, url.copy_with(host=address), **request_args) as response,
    ):
        result.response_ms = elapsed()  # until the headers arrived
        result.status_code = response.status_code
        if response.status_code != target.expected_status:
            raise CheckError("status")
        if target.keyword and target.method == "GET":
            body = b""
            async for chunk in response.aiter_raw():
                body += chunk
                if len(body) > MAX_BODY:
                    break
            if target.keyword.encode() not in body:
                raise CheckError("keyword")


def describe(result: Result, target: Target) -> str:
    if result.error == "status":
        return f"Status {result.status_code} instead of {target.expected_status}"
    if result.error:
        return ERRORS[result.error]
    return f"Answered in {result.response_ms:,} ms, above the limit of {target.slow_ms:,} ms"
