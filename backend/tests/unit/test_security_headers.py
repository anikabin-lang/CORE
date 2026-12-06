"""Every response carries the defensive headers; the docs page keeps its looser CSP."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security_headers import DOCS_CSP, STRICT_CSP
from app.main import create_app

BASE_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
}


@pytest.fixture
def client(no_db_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(no_db_settings), raise_server_exceptions=False) as c:
        yield c


def test_json_responses_get_the_strict_policy(client: TestClient) -> None:
    response = client.get("/healthz")
    for name, value in BASE_HEADERS.items():
        assert response.headers[name] == value
    assert response.headers["content-security-policy"] == STRICT_CSP
    assert "camera=()" in response.headers["permissions-policy"]


def test_error_responses_get_the_headers_too(client: TestClient) -> None:
    response = client.get("/no/such/route")
    assert response.status_code == 404
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == STRICT_CSP


def test_docs_page_keeps_its_own_csp(client: TestClient) -> None:
    response = client.get("/api/v1/docs")
    assert response.headers["content-security-policy"] == DOCS_CSP
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_hsts_only_outside_local_and_test(client: TestClient) -> None:
    assert "strict-transport-security" not in client.get("/healthz").headers


def test_large_responses_are_compressed_and_small_ones_are_not(client: TestClient) -> None:
    big = client.get("/api/v1/openapi.json", headers={"Accept-Encoding": "gzip"})
    assert big.status_code == 200
    assert big.headers["content-encoding"] == "gzip"
    assert big.headers["x-content-type-options"] == "nosniff"  # headers survive compression
    assert (
        "content-encoding"
        not in client.get("/healthz", headers={"Accept-Encoding": "gzip"}).headers
    )
