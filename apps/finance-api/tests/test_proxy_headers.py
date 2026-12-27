from __future__ import annotations

from starlette.requests import Request

from app.core.config import Settings
from app.core.request_meta import get_client_ip, request_is_https


def _settings(**overrides) -> Settings:
    values = dict(
        database_url="postgresql+psycopg://user:pass@localhost:5432/db",
        jwt_secret="x" * 40,
        environment="development",
        cors_origins="http://localhost:3000",
    )
    values.update(overrides)
    return Settings(**values)


def _request(headers: dict[str, str] | None = None, client=("127.0.0.1", 12345)) -> Request:
    raw_headers = [
        (key.lower().encode("latin-1"), value.encode("latin-1"))
        for key, value in (headers or {}).items()
    ]
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": raw_headers,
        "client": client,
        "server": ("testserver", 80),
    }
    return Request(scope)


def test_proxy_headers_are_ignored_when_untrusted() -> None:
    settings = _settings(trust_proxy_headers=False)
    request = _request(
        {
            "x-forwarded-for": "203.0.113.9, 10.0.0.1",
            "x-forwarded-proto": "https",
        }
    )
    assert get_client_ip(request, settings) == "127.0.0.1"
    assert request_is_https(request, settings) is False


def test_proxy_headers_are_used_when_trusted() -> None:
    settings = _settings(trust_proxy_headers=True)
    request = _request(
        {
            "x-forwarded-for": "203.0.113.9, 10.0.0.1",
            "x-forwarded-proto": "https, http",
        }
    )
    assert get_client_ip(request, settings) == "203.0.113.9"
    assert request_is_https(request, settings) is True


def test_proxy_headers_invalid_values_fall_back_safely() -> None:
    settings = _settings(trust_proxy_headers=True)
    request = _request(
        {
            "x-forwarded-for": "not-an-ip, 10.0.0.1",
            "x-forwarded-proto": "ftp",
        }
    )
    assert get_client_ip(request, settings) == "127.0.0.1"
    assert request_is_https(request, settings) is False


def test_production_cookie_is_secure_even_over_http() -> None:
    settings = _settings(environment="production", trust_proxy_headers=False)
    request = _request()
    assert request_is_https(request, settings) is True
