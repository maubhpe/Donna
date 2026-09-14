"""Fail-closed egress allowlist. Not a public-host denylist."""

from __future__ import annotations

import ipaddress
from pathlib import Path
from urllib.parse import urlparse, urlunparse


class EgressDenied(RuntimeError):
    pass


_LOOPBACK_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "host.docker.internal"}
_LOOPBACK_HOSTS = {"localhost", "localhost.localdomain", "ip6-localhost", "127.0.0.1", "::1"}
_PRIVATE_SUFFIXES = (".local", ".internal", ".localhost", ".cluster.local", ".svc")


def rewrite_loopback_url(url: str) -> str:
    """Inside Docker, loopback in a provider URL means the host, not this container."""
    if not Path("/.dockerenv").exists():
        return url
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower()
    if host not in _LOOPBACK_HOSTS:
        return url
    port = parsed.port
    netloc = f"host.docker.internal:{port}" if port else "host.docker.internal"
    if parsed.username is not None:
        user = parsed.username
        if parsed.password is not None:
            user = f"{user}:{parsed.password}"
        netloc = f"{user}@{netloc}"
    return urlunparse(parsed._replace(netloc=netloc))



def _host_from_destination(destination: str) -> str:
    text = (destination or "").strip()
    if not text:
        raise EgressDenied("empty destination")
    if "://" not in text:
        if "/" in text and not text.startswith("["):
            text = "http://" + text
        else:
            return text.split(":")[0].strip().lower().rstrip(".")
    parsed = urlparse(text)
    host = parsed.hostname
    if not host:
        raise EgressDenied("destination has no host")
    return host.strip().lower().rstrip(".")


def _ip(host: str) -> ipaddress._BaseAddress | None:
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def _network(entry: str) -> ipaddress._BaseNetwork | None:
    try:
        return ipaddress.ip_network(entry, strict=False)
    except ValueError:
        return None


def _is_private_ip(addr: ipaddress._BaseAddress) -> bool:
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or getattr(addr, "is_site_local", False)
    )


def _is_private_hostname(host: str) -> bool:
    if host in _LOOPBACK_NAMES:
        return True
    if "." not in host:
        # Compose / Kubernetes single-label service DNS.
        return True
    return host.endswith(_PRIVATE_SUFFIXES)


def _allowlist_match(host: str, allowlist: list[str]) -> bool:
    addr = _ip(host)
    normalized = [str(x or "").strip().lower().rstrip(".") for x in allowlist]
    entries = [e for e in normalized if e]
    # Docker rewrite maps loopback → host.docker.internal; honor loopback allowlist.
    if host == "host.docker.internal":
        loopback_aliases = {"localhost", "localhost.localdomain", "ip6-localhost", "127.0.0.1", "::1"}
        if any(e in loopback_aliases or e == "host.docker.internal" for e in entries):
            return True
    for entry in entries:
        if entry == host:
            return True
        net = _network(entry)
        if addr is not None and net is not None and addr in net:
            return True
        if addr is None and host == entry:
            return True
        if host.endswith("." + entry):
            return True
    return False


def is_public_host(host: str) -> bool:
    """Classify destination as public. Used with allow_public_endpoints, not as the private-mode gate."""
    addr = _ip(host)
    if addr is not None:
        return not _is_private_ip(addr)
    if _is_private_hostname(host):
        return False
    return True


def is_allowed(destination: str, cfg: dict) -> bool:
    try:
        assert_allowed(destination, cfg)
        return True
    except EgressDenied:
        return False


def assert_allowed(destination: str, cfg: dict) -> str:
    """General egress gate (S3, vector, Redis, user fetch). Fail-closed allowlist.

    Public hosts also require egress.allow_public_endpoints. Inference/provider
    base_url uses assert_inference_endpoint instead so Admin can set public IP:port.
    """
    host = _host_from_destination(destination)
    egress = cfg.get("egress") or {}
    allowlist = egress.get("allowlist") or []
    if not isinstance(allowlist, list):
        raise EgressDenied("egress.allowlist is not a list")
    if not _allowlist_match(host, [str(x) for x in allowlist]):
        raise EgressDenied(f"destination not on egress.allowlist: {host}")
    allow_public = bool(egress.get("allow_public_endpoints"))
    if not allow_public and is_public_host(host):
        raise EgressDenied(
            f"public destination denied while allow_public_endpoints is false: {host}"
        )
    return host


def assert_inference_endpoint(destination: str, cfg: dict) -> str:
    """Gate Admin-configured inference / provider base_url only.

    Empty destinations are refused by callers (gated_inference_url /
    assert_gateway_endpoint). Public IP or hostname is allowed so Providers
    can use http://IP:port/... without flipping general allow_public_endpoints.
    Private / loopback / single-label hosts still require egress.allowlist
    (SSRF-safe for non-Admin general egress paths that keep using assert_allowed).
    """
    host = _host_from_destination(destination)
    if is_public_host(host):
        return host
    egress = cfg.get("egress") or {}
    allowlist = egress.get("allowlist") or []
    if not isinstance(allowlist, list):
        raise EgressDenied("egress.allowlist is not a list")
    if not _allowlist_match(host, [str(x) for x in allowlist]):
        raise EgressDenied(f"destination not on egress.allowlist: {host}")
    return host
