"""Outbound URL & network security validation (OWASP ASVS SSRF & TLS enforcement)."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from shared.utilities.exceptions import BrokerConnectionError

_CLOUD_METADATA_HOSTS: frozenset[str] = frozenset(
    {
        "169.254.169.254",
        "metadata.google.internal",
        "metadata",
        "100.100.100.200",
        "fd00:ec2::254",
    }
)


def is_exact_loopback_host(host: str | None) -> bool:
    """Return True strictly for exact loopback hosts (never 'localhost.evil.com')."""
    if not host:
        return False
    h = host.strip().lower().rstrip(".")
    if h == "localhost":
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def validate_outbound_broker_url(
    url: str,
    *,
    allow_loopback: bool = False,
    allowed_hosts: frozenset[str] | None = None,
    require_https_for_remote: bool = True,
) -> str:
    """Validate an outbound broker/bridge URL against SSRF, link-local, and scheme abuses."""
    raw = url.strip()
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").strip().lower().rstrip(".")

    if scheme not in ("http", "https") or not host:
        raise BrokerConnectionError(
            "Broker URL must use http/https with a valid hostname.",
            retryable=False,
        )
    if parsed.username is not None or parsed.password is not None:
        raise BrokerConnectionError(
            "Broker URL must not embed credentials in userinfo.",
            retryable=False,
        )
    if host in _CLOUD_METADATA_HOSTS:
        raise BrokerConnectionError(
            "Blocked broker URL targeting cloud metadata host.",
            retryable=False,
        )

    loopback = is_exact_loopback_host(host)
    if loopback and not allow_loopback:
        raise BrokerConnectionError(
            "Loopback broker URL is not permitted for this adapter.",
            retryable=False,
        )
    if not loopback and require_https_for_remote and scheme != "https":
        raise BrokerConnectionError(
            "Remote broker endpoints must use HTTPS.",
            retryable=False,
        )

    if allowed_hosts is not None and not loopback:
        if host not in allowed_hosts:
            allowed_str = ", ".join(sorted(allowed_hosts))
            raise BrokerConnectionError(
                f"Host '{host}' is not in the permitted broker host allowlist ({allowed_str}).",
                retryable=False,
            )

    # Check literal IP addresses for link-local / multicast / reserved / private ranges
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise BrokerConnectionError(
                f"Blocked non-routable/link-local broker IP '{host}'.",
                retryable=False,
            )
        if not allow_loopback and (ip.is_private or ip.is_loopback):
            raise BrokerConnectionError(
                f"Private/internal IP '{host}' is blocked for external broker connections.",
                retryable=False,
            )
    except ValueError:
        # Hostname — if remote & not explicitly allowlisted, check DNS only when resolvable
        if not loopback and allowed_hosts is None:
            try:
                infos = socket.getaddrinfo(host, parsed.port or (443 if scheme == "https" else 80))
                for info in infos:
                    resolved_ip = ipaddress.ip_address(info[4][0])
                    if (
                        resolved_ip.is_link_local
                        or resolved_ip.is_multicast
                        or resolved_ip.is_unspecified
                        or (not allow_loopback and (resolved_ip.is_private or resolved_ip.is_loopback))
                    ):
                        raise BrokerConnectionError(
                            f"Broker hostname '{host}' resolved to restricted internal address.",
                            retryable=False,
                        )
            except socket.gaierror:
                # Offline/unresolvable DNS in dev/test; scheme & host syntax already validated
                pass

    return raw.rstrip("/")
