"""Testes obrigatórios da Ordem 032 — SEC-001, SEC-002, SEC-003 e SEC-006."""
from __future__ import annotations

from fastapi.testclient import TestClient
from starlette.requests import Request

from app.core.config import Settings
from app.core.request_meta import (
    PROXY_CLIENT_IP_HEADER,
    PROXY_SECRET_HEADER,
    get_client_ip,
    request_is_https,
    verify_proxy_secret,
)
from app.main import create_app


def _make_settings(**overrides) -> Settings:
    values = dict(
        database_url="postgresql+psycopg://user:pass@localhost:5432/db",
        jwt_secret="x" * 40,
        environment="development",
        cors_origins="https://finance-os-95s1.vercel.app",
        log_level="WARNING",
    )
    values.update(overrides)
    return Settings(**values)


def _make_request(
    headers: dict[str, str] | None = None,
    client: tuple[str, int] | None = ("198.51.100.50", 44321),
) -> Request:
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1"))
        for k, v in (headers or {}).items()
    ]
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/api/v1/auth/login",
        "raw_path": b"/api/v1/auth/login",
        "query_string": b"",
        "headers": raw_headers,
        "client": client,
        "server": ("testserver", 80),
    }
    return Request(scope)


# ---------------------------------------------------------------------------
# SEC-001: get_client_ip() e resistência a spoofing de X-Forwarded-For
# ---------------------------------------------------------------------------


def test_sec001_ip_normal_sem_cabecalho() -> None:
    settings = _make_settings(trust_proxy_headers=True)
    req = _make_request(headers={}, client=("198.51.100.50", 12345))
    assert get_client_ip(req, settings) == "198.51.100.50"


def test_sec001_xff_falsificado_de_peer_nao_confiavel_e_ignorado() -> None:
    settings = _make_settings(trust_proxy_headers=True)
    req = _make_request(
        headers={"x-forwarded-for": "1.2.3.4"},
        client=("198.51.100.50", 12345),
    )
    assert get_client_ip(req, settings) == "198.51.100.50"


def test_sec001_multiplos_ips_peer_nao_confiavel_vs_proxy_legitimo() -> None:
    # Peer não confiável sem segredo: ignora toda a cadeia X-Forwarded-For
    s_untrusted = _make_settings(
        trust_proxy_headers=True, proxy_shared_secret="super-secret-proxy-key-32-chars"
    )
    req_spoof = _make_request(
        headers={"x-forwarded-for": "1.2.3.4, 203.0.113.10"},
        client=("198.51.100.50", 12345),
    )
    assert get_client_ip(req_spoof, s_untrusted) == "198.51.100.50"

    # Proxy legítimo autenticado via segredo compartilhado: usa IP encaminhado
    req_legit = _make_request(
        headers={
            PROXY_SECRET_HEADER: "super-secret-proxy-key-32-chars",
            PROXY_CLIENT_IP_HEADER: "203.0.113.42",
            "x-forwarded-for": "1.2.3.4, 203.0.113.42",
            "x-forwarded-proto": "https",
        },
        client=("198.51.100.50", 12345),
    )
    assert verify_proxy_secret(req_legit, s_untrusted) is True
    assert get_client_ip(req_legit, s_untrusted) == "203.0.113.42"
    assert request_is_https(req_legit, s_untrusted) is True


def test_sec001_ip_invalido_e_requisicao_sem_peer() -> None:
    settings = _make_settings(trust_proxy_headers=True)
    req_invalid = _make_request(
        headers={"x-forwarded-for": "invalid-ip, also-bad"},
        client=("127.0.0.1", 12345),
    )
    assert get_client_ip(req_invalid, settings) == "127.0.0.1"

    req_no_client = _make_request(headers={}, client=None)
    assert get_client_ip(req_no_client, settings) is None


def test_sec001_rate_limit_nao_pode_ser_contornado_com_xff_falsificado(tx_app) -> None:
    # Configura limite baixo por IP (2 tentativas) com peer não confiável (testclient)
    tx_app.app.state.settings.trust_proxy_headers = True
    tx_app.app.state.settings.login_rate_limit_per_ip = 2
    tx_app.app.state.auth_service.rate_limiter.reset()

    statuses = []
    for idx in range(3):
        resp = tx_app.client.post(
            "/api/v1/auth/login",
            json={"email": f"spray{idx}@financepix.com", "password": "WrongPassword123"},
            headers={"X-Forwarded-For": f"10.20.30.{idx + 1}"},
        )
        statuses.append(resp.status_code)

    # Mesmo trocando X-Forwarded-For a cada tentativa, a 3a requisição é bloqueada com 429
    assert statuses[0] == 401
    assert statuses[1] == 401
    assert statuses[2] == 429


# ---------------------------------------------------------------------------
# SEC-002: Documentação pública desabilitada em produção e ativa em dev
# ---------------------------------------------------------------------------


def test_sec002_docs_disponiveis_em_desenvolvimento(settings: Settings) -> None:
    dev_settings = settings.model_copy(update={"environment": "development"})
    app = create_app(dev_settings)
    try:
        with TestClient(app) as client:
            assert client.get("/docs").status_code == 200
            assert client.get("/redoc").status_code == 200
            assert client.get("/openapi.json").status_code == 200
            root_body = client.get("/").json()
            assert root_body["docs"] == "/docs"
            assert root_body["openapi"] == "/openapi.json"
    finally:
        app.state.engine.dispose()


def test_sec002_docs_desabilitados_em_producao_preservando_endpoints(
    settings: Settings,
) -> None:
    prod_settings = settings.model_copy(update={"environment": "production"})
    app = create_app(prod_settings)
    try:
        schema = app.openapi()
        total_operations = sum(len(methods) for methods in schema["paths"].values())
        assert total_operations >= 57
        assert "/api/v1/health" in schema["paths"]
        assert "/api/v1/auth/login" in schema["paths"]

        with TestClient(app) as client:
            assert client.get("/docs").status_code == 404
            assert client.get("/redoc").status_code == 404
            assert client.get("/openapi.json").status_code == 404

            root_body = client.get("/").json()
            assert "docs" not in root_body
            assert "openapi" not in root_body

            health = client.get("/api/v1/health")
            assert health.status_code == 200
            assert health.json()["status"] == "ok"
    finally:
        app.state.engine.dispose()


# ---------------------------------------------------------------------------
# SEC-003: Security Headers HTTP no Backend FastAPI
# ---------------------------------------------------------------------------


def test_sec003_security_headers_presentes_em_respostas_da_api(
    settings: Settings,
) -> None:
    prod_settings = settings.model_copy(
        update={
            "environment": "production",
            "cors_origins": "https://finance-os-95s1.vercel.app",
        }
    )
    app = create_app(prod_settings)
    try:
        with TestClient(app) as client:
            resp = client.get(
                "/api/v1/health",
                headers={"Origin": "https://finance-os-95s1.vercel.app"},
            )
            assert resp.status_code == 200
            assert resp.headers.get("x-content-type-options") == "nosniff"
            assert resp.headers.get("x-frame-options") == "DENY"
            assert resp.headers.get("referrer-policy") == "no-referrer"
            assert "camera=()" in (resp.headers.get("permissions-policy") or "")
            assert (
                resp.headers.get("content-security-policy")
                == "default-src 'none'; frame-ancestors 'none'"
            )
            # CORS permanece intacto
            assert (
                resp.headers.get("access-control-allow-origin")
                == "https://finance-os-95s1.vercel.app"
            )
    finally:
        app.state.engine.dispose()


# ---------------------------------------------------------------------------
# SEC-006: Proteção de acesso direto ao backend com segredo compartilhado
# ---------------------------------------------------------------------------


def test_sec006_proxy_shared_secret_bloqueia_acesso_direto(settings: Settings) -> None:
    secret = "proxy-shared-secret-value-0123456789abcdef"
    prod_settings = settings.model_copy(
        update={
            "environment": "production",
            "proxy_shared_secret": secret,
        }
    )
    app = create_app(prod_settings)
    try:
        with TestClient(app) as client:
            # Sem segredo: bloqueado com 403
            direct = client.post(
                "/api/v1/auth/login",
                json={"email": "a@b.com", "password": "Password12345"},
            )
            assert direct.status_code == 403
            assert direct.json()["error"]["code"] == "PROXY_AUTH_REQUIRED"

            # Segredo inválido: bloqueado com 403
            wrong = client.post(
                "/api/v1/auth/login",
                json={"email": "a@b.com", "password": "Password12345"},
                headers={PROXY_SECRET_HEADER: "wrong-secret"},
            )
            assert wrong.status_code == 403

            # Health check continua acessível para monitoramento do Render
            health = client.get("/api/v1/health")
            assert health.status_code == 200

            # Com segredo válido do proxy Vercel: chega normalmente ao handler de auth
            via_proxy = client.post(
                "/api/v1/auth/login",
                json={"email": "naoexiste@financepix.com", "password": "Password12345"},
                headers={
                    PROXY_SECRET_HEADER: secret,
                    PROXY_CLIENT_IP_HEADER: "203.0.113.88",
                },
            )
            assert via_proxy.status_code == 401
    finally:
        app.state.engine.dispose()
