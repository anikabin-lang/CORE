from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import Settings
from app.core.errors import Conflict, NotFound
from app.core.logging import build_formatter
from app.main import create_app

PROBLEM_JSON = "application/problem+json"


class Item(BaseModel):
    name: str
    quantity: int


def _app_with_test_routes(settings: Settings) -> FastAPI:
    """The real app plus routes that exist only in tests."""
    app = create_app(settings)

    @app.get("/_test/not-found")
    async def not_found() -> None:
        raise NotFound("Load 123 was not found.")

    @app.get("/_test/conflict")
    async def conflict() -> None:
        raise Conflict("Already exists.")

    @app.post("/_test/items")
    async def create_item(item: Item) -> Item:
        return item

    @app.get("/_test/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail: password=hunter2")

    return app


@pytest.fixture
def client(no_db_settings: Settings) -> Iterator[TestClient]:
    with TestClient(_app_with_test_routes(no_db_settings), raise_server_exceptions=False) as c:
        yield c


def _assert_problem(response_json: dict[str, object], status: int) -> None:
    assert response_json["status"] == status
    assert isinstance(response_json["type"], str)
    assert isinstance(response_json["title"], str)
    assert isinstance(response_json["instance"], str)
    assert isinstance(response_json["request_id"], str)


def test_create_app(no_db_settings: Settings) -> None:
    app = create_app(no_db_settings)
    assert app.openapi_url == "/api/v1/openapi.json"
    assert app.docs_url == "/api/v1/docs"
    assert {"/healthz", "/readyz"} <= set(app.openapi()["paths"])


def test_healthz(client: TestClient) -> None:
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
    assert len(r.headers["X-Request-ID"]) >= 8


def test_openapi_served_under_api_prefix(client: TestClient) -> None:
    r = client.get("/api/v1/openapi.json")
    assert r.status_code == 200
    assert r.json()["info"]["title"] == "CORE API"


def test_readyz_reports_unconfigured_database(client: TestClient) -> None:
    r = client.get("/readyz")
    assert r.status_code == 503
    assert r.headers["content-type"] == PROBLEM_JSON
    assert r.json()["code"] == "database_not_configured"


def test_request_id_is_echoed_when_safe(client: TestClient) -> None:
    r = client.get("/healthz", headers={"X-Request-ID": "abc-12345678"})
    assert r.headers["X-Request-ID"] == "abc-12345678"


def test_unsafe_request_id_is_replaced(client: TestClient) -> None:
    r = client.get("/healthz", headers={"X-Request-ID": "bad id\twith spaces"})
    assert r.headers["X-Request-ID"] != "bad id\twith spaces"
    assert len(r.headers["X-Request-ID"]) == 32


def test_unknown_route_is_problem_json(client: TestClient) -> None:
    r = client.get("/nope", headers={"X-Request-ID": "req-00000001"})
    assert r.status_code == 404
    assert r.headers["content-type"] == PROBLEM_JSON
    body = r.json()
    _assert_problem(body, 404)
    assert body["type"] == "about:blank"
    assert body["title"] == "Not Found"
    assert body["instance"] == "/nope"
    assert body["request_id"] == "req-00000001"


def test_method_not_allowed_keeps_allow_header(client: TestClient) -> None:
    r = client.post("/healthz")
    assert r.status_code == 405
    assert r.headers["content-type"] == PROBLEM_JSON
    assert "GET" in r.headers["allow"]


def test_domain_errors(client: TestClient) -> None:
    r = client.get("/_test/not-found")
    assert r.status_code == 404
    assert r.headers["content-type"] == PROBLEM_JSON
    body = r.json()
    _assert_problem(body, 404)
    assert body["type"] == "urn:core:problem:not_found"
    assert body["code"] == "not_found"
    assert body["detail"] == "Load 123 was not found."

    r = client.get("/_test/conflict")
    assert r.status_code == 409
    assert r.json()["code"] == "conflict"


def test_validation_error_lists_fields_without_echoing_input(client: TestClient) -> None:
    csrf = "c" * 43  # double-submit CSRF token: cookie and header must match
    client.cookies.set("core_csrf", csrf)
    r = client.post(
        "/_test/items",
        json={"name": "door", "quantity": "lots-of-secret"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 422
    assert r.headers["content-type"] == PROBLEM_JSON
    body = r.json()
    _assert_problem(body, 422)
    assert body["code"] == "validation_failed"
    assert body["errors"][0]["field"] == "quantity"
    assert body["errors"][0]["message"]
    assert "lots-of-secret" not in r.text


def test_unhandled_exception_hides_internals(client: TestClient) -> None:
    r = client.get("/_test/boom", headers={"X-Request-ID": "req-boom-0001"})
    assert r.status_code == 500
    assert r.headers["content-type"] == PROBLEM_JSON
    assert r.headers["X-Request-ID"] == "req-boom-0001"
    body = r.json()
    _assert_problem(body, 500)
    assert body["request_id"] == "req-boom-0001"
    assert "hunter2" not in r.text
    assert "RuntimeError" not in r.text
    assert "Traceback" not in r.text


def test_unhandled_exception_is_logged_as_json(no_db_settings: Settings) -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(build_formatter("json"))
    app = _app_with_test_routes(no_db_settings)
    with TestClient(app, raise_server_exceptions=False) as c:
        logging.getLogger().addHandler(handler)
        try:
            c.get("/_test/boom", headers={"X-Request-ID": "req-boom-0002"})
        finally:
            logging.getLogger().removeHandler(handler)
    events = [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]
    errors = [e for e in events if e.get("event") == "request.unhandled_exception"]
    assert errors, events
    assert errors[0]["request_id"] == "req-boom-0002"
    assert errors[0]["level"] == "error"
    assert "hunter2" in json.dumps(errors[0]["exception"])  # full detail stays server-side

    access = [e for e in events if e.get("event") == "request.completed"]
    assert access
    assert access[0]["request_id"] == "req-boom-0002"
    assert access[0]["status"] == 500
