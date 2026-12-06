from __future__ import annotations

import hashlib
import ipaddress
import re
import secrets
from urllib.parse import urlparse

from fastapi import Request

from app.core.logging import sanitize_log_text


def generate_session_token() -> str:
    """Generate >=256 bits of CSPRNG URL-safe token entropy."""
    return secrets.token_urlsafe(32)


def generate_csrf_nonce() -> str:
    """Generate 256-bit CSPRNG per-session CSRF nonce."""
    return secrets.token_hex(32)


def hash_session_token(raw_token: str) -> str:
    """Return lowercase SHA-256 hex digest for high-entropy opaque tokens."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def is_valid_token_format(raw_token: str | None) -> bool:
    if not raw_token or not isinstance(raw_token, str):
        return False
    # 32 random bytes base64url encodes to 43 chars; reject oversized/control inputs
    if not (32 <= len(raw_token) <= 128):
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9_-]+", raw_token))


def extract_client_ip(
    request: Request,
    trusted_proxy_networks: list[ipaddress._BaseNetwork],
) -> str:
    """
    Resolve client IP without trusting arbitrary X-Forwarded-For or Forwarded headers.
    Only traverses X-Forwarded-For right-to-left when the direct peer IP belongs to an
    explicitly configured trusted reverse proxy network.
    """
    peer_host = request.client.host if request.client and request.client.host else "unknown"
    try:
        peer_ip = ipaddress.ip_address(peer_host)
    except ValueError:
        return sanitize_log_text(peer_host, max_length=64) or "unknown"

    if not trusted_proxy_networks or not any(peer_ip in net for net in trusted_proxy_networks):
        return str(peer_ip)

    xff = request.headers.get("x-forwarded-for", "")
    if not xff:
        return str(peer_ip)

    hops = [part.strip() for part in xff.split(",") if part.strip()]
    for hop in reversed(hops):
        try:
            hop_ip = ipaddress.ip_address(hop)
        except ValueError:
            return str(peer_ip)
        if not any(hop_ip in net for net in trusted_proxy_networks):
            return str(hop_ip)
    return str(peer_ip)


def extract_request_scheme(
    request: Request,
    trusted_proxy_networks: list[ipaddress._BaseNetwork],
) -> str:
    """Never trust X-Forwarded-Proto unless the immediate peer is a configured trusted proxy."""
    peer_host = request.client.host if request.client and request.client.host else ""
    try:
        peer_ip = ipaddress.ip_address(peer_host)
    except ValueError:
        return request.url.scheme

    if trusted_proxy_networks and any(peer_ip in net for net in trusted_proxy_networks):
        proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        if proto in {"http", "https"}:
            return proto
    return request.url.scheme


def sanitize_user_agent(raw_ua: str | None) -> str | None:
    return sanitize_log_text(raw_ua, max_length=512)


def summarize_device(user_agent: str | None) -> str:
    """Produce a descriptive, non-authoritative browser/OS label from User-Agent."""
    if not user_agent:
        return "Unknown client"
    ua = user_agent.lower()
    browser = "Browser"
    if "edg/" in ua:
        browser = "Edge"
    elif "firefox/" in ua:
        browser = "Firefox"
    elif "chrome/" in ua and "chromium" not in ua:
        browser = "Chrome"
    elif "safari/" in ua and "chrome" not in ua:
        browser = "Safari"
    elif "httpx" in ua or "python" in ua:
        browser = "HTTP Client"

    platform = "Unknown OS"
    if "windows" in ua:
        platform = "Windows"
    elif "mac os" in ua or "macintosh" in ua:
        platform = "macOS"
    elif "linux" in ua:
        platform = "Linux"
    elif "iphone" in ua or "ipad" in ua:
        platform = "iOS"
    elif "android" in ua:
        platform = "Android"

    return f"{browser} on {platform}"


def normalize_origin(raw_origin_or_referer: str | None) -> str | None:
    if not raw_origin_or_referer:
        return None
    parsed = urlparse(raw_origin_or_referer.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def is_origin_allowed(origin: str | None, allowed_origins: list[str]) -> bool:
    if not origin:
        return False
    norm = normalize_origin(origin)
    if not norm:
        return False
    return norm in allowed_origins
