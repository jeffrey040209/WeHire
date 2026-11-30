import socket

import pytest
from pydantic import ValidationError
from starlette.requests import Request

from app.core import security
from app.core.config import Settings


def request(peer, **headers):
    raw = [(name.lower().replace("_", "-").encode(), value.encode()) for name, value in headers.items()]
    return Request({"type": "http", "method": "POST", "path": "/", "headers": raw, "client": (peer, 1234)})


@pytest.fixture
def trust(monkeypatch):
    def configure(*proxies):
        settings = Settings(_env_file=None, trusted_proxies=list(proxies))
        monkeypatch.setattr(security, "get_settings", lambda: settings)
    security._proxy_dns.clear()
    yield configure
    security._proxy_dns.clear()


def test_no_trusted_proxies_ignores_forwarded_headers(trust):
    trust()
    assert security.client_ip(request("172.18.0.5", cf_connecting_ip="203.0.113.7", x_forwarded_for="203.0.113.8")) == "172.18.0.5"


def test_trusted_proxy_prefers_cloudflare_header(trust):
    trust("172.18.0.0/16")
    assert security.client_ip(request("172.18.0.5", cf_connecting_ip="203.0.113.7", x_forwarded_for="198.51.100.1")) == "203.0.113.7"


def test_trusted_proxy_falls_back_to_rightmost_forwarded_for_then_peer(trust):
    trust("172.18.0.5")
    # Left-most entries are client-supplied; the right-most was appended by the edge proxy.
    assert security.client_ip(request("172.18.0.5", cf_connecting_ip="not-an-ip", x_forwarded_for="1.2.3.4, 203.0.113.9")) == "203.0.113.9"
    assert security.client_ip(request("172.18.0.5", x_forwarded_for="garbage")) == "172.18.0.5"
    assert security.client_ip(request("172.18.0.5")) == "172.18.0.5"


def test_untrusted_peer_cannot_choose_its_bucket(trust):
    trust("172.18.0.0/16")
    assert security.client_ip(request("198.51.100.20", cf_connecting_ip="203.0.113.7")) == "198.51.100.20"
    assert security.client_ip(request("testclient", cf_connecting_ip="203.0.113.7")) == "testclient"


def test_trusted_proxy_hostname_is_resolved_and_cached(trust, monkeypatch):
    calls = []
    def fake_getaddrinfo(host, port):
        calls.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.20.0.4", 0))]
    monkeypatch.setattr(security.socket, "getaddrinfo", fake_getaddrinfo)
    trust("frontend")
    assert security.client_ip(request("172.20.0.4", cf_connecting_ip="203.0.113.7")) == "203.0.113.7"
    assert security.client_ip(request("172.20.0.9", cf_connecting_ip="203.0.113.7")) == "172.20.0.9"
    assert calls == ["frontend"]


def test_unresolvable_proxy_hostname_trusts_nobody(trust, monkeypatch):
    def failing(host, port):
        raise socket.gaierror("no such host")
    monkeypatch.setattr(security.socket, "getaddrinfo", failing)
    trust("frontend")
    assert security.client_ip(request("172.20.0.4", cf_connecting_ip="203.0.113.7")) == "172.20.0.4"


@pytest.mark.parametrize("entry", ["not a host", "-frontend", "http://frontend", ""])
def test_invalid_trusted_proxy_entries_are_rejected(entry):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, trusted_proxies=[entry])


def test_trusted_proxies_load_from_json_env(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXIES", '["frontend", "172.18.0.0/16", "::1"]')
    assert Settings(_env_file=None).trusted_proxies == ["frontend", "172.18.0.0/16", "::1"]
