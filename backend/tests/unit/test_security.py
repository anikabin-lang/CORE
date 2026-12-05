from __future__ import annotations

import ipaddress
import re

import pytest

from app.core.security import client_ip, organization_slug_from_name, validate_new_password

_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


@pytest.mark.parametrize(
    "name",
    [
        "Delhi NCR Recovery Yard",
        "  Acme   Demolition & Salvage!! ",
        "---",
        "Élan Builders — Phase II",
        "A" * 120,
    ],
)
def test_organization_slug_from_name_satisfies_db_check(name: str) -> None:
    slug = organization_slug_from_name(name)
    assert _SLUG_RE.match(slug), slug
    assert len(slug) <= 63


def test_organization_slug_from_name_varies_across_calls() -> None:
    first = organization_slug_from_name("Demo Recovery Facility")
    second = organization_slug_from_name("Demo Recovery Facility")
    assert first != second


def test_validate_new_password_rejects_whitespace_only() -> None:
    with pytest.raises(ValueError, match="blank"):
        validate_new_password("            ")
    assert validate_new_password("correct horse battery") == "correct horse battery"


def test_client_ip_ignores_forwarded_header_when_untrusted() -> None:
    assert client_ip("198.51.100.5", forwarded_for="203.0.113.9") == "198.51.100.5"
    untrusted_proxy = (ipaddress.ip_network("10.0.0.0/8"),)
    assert (
        client_ip("198.51.100.5", forwarded_for="203.0.113.9", trusted_proxy_cidrs=untrusted_proxy)
        == "198.51.100.5"
    )


def test_client_ip_walks_trusted_proxies_right_to_left() -> None:
    trusted = (ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("127.0.0.1/32"))
    # Spoofed leftmost value is ignored because 203.0.113.9 is the first untrusted hop.
    resolved = client_ip(
        "10.0.1.4",
        forwarded_for="198.51.100.99, 203.0.113.9, 10.0.2.8",
        trusted_proxy_cidrs=trusted,
    )
    assert resolved == "203.0.113.9"
    # Invalid header falls back safely to the direct peer IP.
    assert (
        client_ip("10.0.1.4", forwarded_for="not-an-ip", trusted_proxy_cidrs=trusted) == "10.0.1.4"
    )
