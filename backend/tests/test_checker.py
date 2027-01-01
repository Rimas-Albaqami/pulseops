import asyncio
from types import SimpleNamespace

import pytest

from app.services import checker


def run(url, **changes):
    settings = {
        "method": "GET",
        "expected_status": 200,
        "keyword": None,
        "timeout_seconds": 2,
        "slow_ms": None,
    }
    return asyncio.run(checker.check(SimpleNamespace(url=url, **(settings | changes))))


def test_healthy_service(service):
    result = run(service.url)
    assert result.ok and not result.slow and result.status_code == 200
    assert result.response_ms < 1000
    assert run(service.url, method="HEAD").ok


def test_wrong_status_and_missing_text(service):
    assert run(service.url, keyword="all good").ok
    assert run(service.url, keyword="database: ok").error == "keyword"
    service.status = 503
    failed = run(service.url)
    assert (failed.ok, failed.error, failed.status_code) == (False, "status", 503)
    assert run(service.url, expected_status=503).ok


def test_slow_and_timeout(service):
    service.delay = 0.3
    slow = run(service.url, slow_ms=100)
    assert slow.ok and slow.slow and slow.response_ms >= 300
    service.delay = 1.5
    assert run(service.url, timeout_seconds=1).error == "timeout"


def test_nothing_listening_and_unknown_host():
    assert run("http://localhost:1/").error == "connection"
    assert run("http://does-not-exist.invalid/").error == "dns"


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.17.0.1",
        "192.168.1.1",
        "169.254.169.254",  # metadata address of most clouds
        "100.100.100.200",  # metadata address of Alibaba Cloud
        "0.0.0.0",
        "::1",
        "fd00::1",
        "::ffff:10.0.0.1",
        "224.0.0.1",
    ],
)
def test_private_addresses_are_refused(address):
    assert not checker.is_public(address)
    host = f"[{address}]" if ":" in address else address
    assert run(f"http://{host}/").error == "private_address"


def test_public_addresses_are_allowed():
    assert checker.is_public("8.8.8.8") and checker.is_public("2001:4860:4860::8888")


def test_other_spellings_of_localhost_are_refused():
    for host in ("2130706433", "0x7f000001", "127.1"):
        assert run(f"http://{host}/").error in ("private_address", "dns")


def test_redirects_are_not_followed(service):
    service.status, service.location = 302, service.url.replace("/health", "/secret")
    assert run(service.url).status_code == 302
    assert service.requests == 1


def test_connects_to_the_address_that_was_checked(service, monkeypatch):
    """A second lookup could return a private address (DNS rebinding)."""
    lookups = []

    async def once(host, port):
        lookups.append(host)
        return "127.0.0.1"

    monkeypatch.setattr(checker, "resolve", once)
    assert run(service.url.replace("localhost", "shop.example")).ok
    assert lookups == ["shop.example"]
