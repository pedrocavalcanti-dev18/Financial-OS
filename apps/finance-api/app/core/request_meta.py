from __future__ import annotations

import hmac
from ipaddress import ip_address, ip_network

from fastapi import Request

from app.core.config import Settings

PROXY_SECRET_HEADER = "x-internal-proxy-secret"
PROXY_CLIENT_IP_HEADER = "x-finance-client-ip"


def _parse_valid_ip(raw: str | None) -> str | None:
    if not raw:
        return None
    candidate = raw.strip()
    if not candidate:
        return None
    try:
        return str(ip_address(candidate))[:64]
    except ValueError:
        return None


def _is_trusted_direct_peer(peer: str | None, settings: Settings) -> bool:
    if not peer:
        return False
    parsed_peer = _parse_valid_ip(peer)
    if parsed_peer is None:
        return False
    peer_obj = ip_address(parsed_peer)
    for entry in settings.trusted_proxy_ip_list:
        try:
            if "/" in entry:
                if peer_obj in ip_network(entry, strict=False):
                    return True
            else:
                if peer_obj == ip_address(entry):
                    return True
        except ValueError:
            continue
    return False


def verify_proxy_secret(request: Request, settings: Settings) -> bool:
    expected = settings.proxy_shared_secret
    if not expected:
        return False
    provided = (request.headers.get(PROXY_SECRET_HEADER) or "").strip()
    if not provided:
        return False
    return hmac.compare_digest(provided, expected)


def get_client_ip(request: Request, settings: Settings) -> str | None:
    raw_peer = request.client.host if request.client else None
    fallback = _parse_valid_ip(raw_peer) or (raw_peer[:64] if raw_peer else None)

    if not settings.trust_proxy_headers:
        return fallback

    proxy_authenticated = (
        bool(settings.proxy_shared_secret)
        and verify_proxy_secret(request, settings)
    )
    peer_trusted = (
        not settings.proxy_shared_secret
        and _is_trusted_direct_peer(raw_peer, settings)
    )

    if not proxy_authenticated and not peer_trusted:
        # Peer direto não confiável e sem segredo de proxy válido:
        # ignorar X-Forwarded-For para impedir bypass de rate limiting.
        return fallback

    dedicated = _parse_valid_ip(request.headers.get(PROXY_CLIENT_IP_HEADER))
    if dedicated is not None:
        return dedicated

    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = _parse_valid_ip(forwarded.split(",")[0])
        if first is not None:
            return first

    return fallback


def request_is_https(request: Request, settings: Settings) -> bool:
    if settings.cookies_secure:
        return True
    if not settings.trust_proxy_headers:
        return False
    raw_peer = request.client.host if request.client else None
    proxy_authenticated = (
        bool(settings.proxy_shared_secret)
        and verify_proxy_secret(request, settings)
    )
    peer_trusted = (
        not settings.proxy_shared_secret
        and _is_trusted_direct_peer(raw_peer, settings)
    )
    if not proxy_authenticated and not peer_trusted:
        return False
    forwarded_proto = request.headers.get("x-forwarded-proto")
    if not forwarded_proto:
        return False
    scheme = forwarded_proto.split(",")[0].strip().lower()
    return scheme == "https"
