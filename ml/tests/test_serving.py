"""The local inference service against contracts/inference/v1, with a stub model (no weights, no network)."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import time
import uuid

import jsonschema
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from serving.app import Engine, create_app, origin_of
from serving.protocol import InferenceRequest, fingerprint, load_contract
from serving.segment import ItemFailed, decode, result_from_mask

NAMES = {1: "ignore_container", 2: "concrete", 3: "timber"}
ORIGIN = "http://localhost:8333"


class Stub:
    meta = {"name": "core-seg-e2-seed123-repro", "version": "v1.0", "head": {"sha256": "ab" * 32}}
    classes = [{"source_id": k, "name": v} for k, v in NAMES.items()]

    def predict_arrays(self, img):
        w, h = img.size
        m = np.full((h, w), 1)
        m[:, : w // 2] = 3
        return {"mask": m}


def jpeg(w=40, h=30) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), (120, 90, 60)).save(b, "JPEG")
    return b.getvalue()


DATA = jpeg()


def request_body(**over):
    r = load_contract("examples/request.json")
    r["request_id"] = str(uuid.uuid4())
    r["media"][0].update(url=f"{ORIGIN}/bucket/a.jpg?sig=x", sha256=hashlib.sha256(DATA).hexdigest(), width=40, height=30)
    r.update(over)
    r["request_fingerprint"] = fingerprint(InferenceRequest.model_validate(r))
    return r


def make(tmp_path, factory=Stub, fetch=lambda url: DATA):
    engine = Engine(tmp_path, factory, {ORIGIN}, fetch)
    return engine, TestClient(create_app(engine))


def finished(client, rid):
    for _ in range(200):
        got = client.get(f"/v1/inferences/{rid}").json()
        if got["status"] in ("succeeded", "partially_succeeded", "failed"):
            return got
        time.sleep(0.02)
    raise AssertionError("not finished")


def schema(name):
    return load_contract(name)


def test_example_fingerprint_matches_the_application():
    r = load_contract("examples/request.json")
    assert fingerprint(InferenceRequest.model_validate(r)) == r["request_fingerprint"]


def test_examples_satisfy_the_schemas():
    jsonschema.validate(load_contract("examples/request.json"), schema("inference_request.schema.json"))
    jsonschema.validate(load_contract("examples/result.json"), schema("inference_result.schema.json"))


def test_health_models_and_a_complete_inference(tmp_path):
    engine, client = make(tmp_path)
    assert client.get("/v1/health").json()["status"] == "ok"
    models = client.get("/v1/models").json()
    assert models["available"] and models["models"][0]["status"] == "research_baseline"
    body = request_body()
    first = client.post("/v1/inferences", json=body)
    assert first.status_code == 202
    got = finished(client, body["request_id"])
    jsonschema.validate(got["result"], schema("inference_result.schema.json"))
    item = got["result"]["results"][0]
    assert {r["label"]: r["area_fraction"] for r in item["regions"]} == {"container": 0.5, "timber": 0.5}
    assert all(r["confidence"] is None for r in item["regions"])
    assert item["composition"]["components"] == [{"label": "timber", "fraction": 1.0}]  # container is not a material
    mask = Image.open(io.BytesIO(base64.b64decode(item["regions"][0]["mask"]["data"])))
    assert mask.mode == "L" and mask.size == (40, 30) and set(np.unique(np.asarray(mask))) <= {0, 255}
    # replay: the same id and content is answered from state; other content conflicts
    assert client.post("/v1/inferences", json=body).status_code == 200
    other = dict(body, options={"min_confidence": 0.9})
    other["request_fingerprint"] = fingerprint(InferenceRequest.model_validate(other))
    assert client.post("/v1/inferences", json=other).status_code == 409
    engine.close()


@pytest.mark.parametrize("change,detail", [
    ({"model": {"name": "x", "version": "1"}}, "unknown_model_or_context"),
    ({"contract_version": "9"}, "unsupported_contract_version"),
    ({"tasks": ["instance"]}, "unsupported_task"),
])
def test_requests_outside_the_declaration_are_refused(tmp_path, change, detail):
    engine, client = make(tmp_path)
    got = client.post("/v1/inferences", json=request_body(**change))
    assert (got.status_code, got.json()["detail"]) == (422, detail)
    engine.close()


@pytest.mark.parametrize("url", ["http://evil.example/a.jpg", "file:///etc/passwd", "C:/secret.jpg",
                                 "http://localhost:9999/a.jpg", "http://user@localhost:8333/a.jpg"])
def test_only_the_configured_storage_origin_is_fetched(tmp_path, url):
    engine, client = make(tmp_path, fetch=lambda u: pytest.fail("fetched"))
    body = request_body()
    body["media"][0]["url"] = url
    got = client.post("/v1/inferences", json=body)
    assert got.json()["detail"] == "media_origin_not_allowed"
    engine.close()


def test_invalid_payload_does_not_echo_the_signed_url(tmp_path):
    engine, client = make(tmp_path)
    body = request_body()
    body["media"][0]["width"] = -1
    got = client.post("/v1/inferences", json=body)
    assert got.status_code == 422 and "sig=x" not in got.text
    engine.close()


@pytest.mark.parametrize("fetch,code", [
    (lambda u: (_ for _ in ()).throw(ItemFailed("media_fetch_failed", True)), "media_fetch_failed"),
    (lambda u: b"not an image", "media_integrity_mismatch"),
])
def test_missing_or_changed_media_is_a_per_item_failure(tmp_path, fetch, code):
    engine, client = make(tmp_path, fetch=fetch)
    body = request_body()
    client.post("/v1/inferences", json=body)
    got = finished(client, body["request_id"])
    assert got["status"] == "failed" and got["result"]["results"][0]["error"]["code"] == code
    engine.close()


def test_model_unavailable(tmp_path):
    def broken():
        raise FileNotFoundError("no package")

    engine, client = make(tmp_path, factory=broken)
    assert client.get("/v1/health").status_code == 503
    got = client.post("/v1/inferences", json=request_body())
    assert (got.status_code, got.json()["detail"]) == (503, "model_unavailable")
    assert client.get(f"/v1/inferences/{uuid.uuid4()}").status_code == 404
    engine.close()


def test_an_unfinished_record_from_before_a_restart_is_resubmitted(tmp_path):
    engine, client = make(tmp_path)
    body = request_body()
    (tmp_path / f"{body['request_id']}.json").write_text(json.dumps(
        {"fingerprint": body["request_fingerprint"], "status": "running", "created": 0}))
    assert client.get(f"/v1/inferences/{body['request_id']}").status_code == 404
    assert client.post("/v1/inferences", json=body).status_code == 202
    assert finished(client, body["request_id"])["status"] == "succeeded"
    engine.close()


def test_decode_policy():
    b = io.BytesIO()
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(b, "PNG")
    assert decode(b.getvalue()).getpixel((0, 0)) == (255, 255, 255)
    for bad in (b"", b"garbage", DATA[:100]):
        with pytest.raises(ItemFailed):
            decode(bad)
    b = io.BytesIO()
    Image.new("RGB", (4, 4)).save(b, "GIF")
    with pytest.raises(ItemFailed, match="unsupported_format"):
        decode(b.getvalue())


def test_no_material_pixels_means_no_composition():
    out = result_from_mask(np.full((5, 5), 1), NAMES, {"concrete", "timber"}, ["region", "composition"])
    assert "composition" not in out and out["regions"][0]["label"] == "container"


def test_origin_of():
    assert origin_of("http://localhost:8333/x") == "http://localhost:8333"
    assert origin_of("ftp://localhost/x") == ""


def test_synchronous_mode_answers_with_the_finished_result_and_keeps_no_state(tmp_path):
    engine = Engine(tmp_path, Stub, {ORIGIN}, lambda url: DATA, synchronous=True)
    client = TestClient(create_app(engine))
    body = request_body()
    first = client.post("/v1/inferences", json=body)
    assert first.status_code == 200 and first.json()["status"] == "succeeded"
    jsonschema.validate(first.json()["result"], schema("inference_result.schema.json"))
    assert {r["label"] for r in first.json()["result"]["results"][0]["regions"]} == {"container", "timber"}
    assert list(tmp_path.iterdir()) == []  # nothing survives the response
    assert client.get(f"/v1/inferences/{body['request_id']}").status_code == 404  # the application resubmits
    assert not engine.worker.is_alive()
    engine.close()


def test_a_configured_token_guards_inference_but_not_health(tmp_path):
    engine = Engine(tmp_path, Stub, {ORIGIN}, lambda url: DATA, synchronous=True)
    client = TestClient(create_app(engine, "s3cret-token"))
    body = request_body()
    assert client.get("/v1/health").status_code == 200  # the host's probe needs no secret
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "s3cret-token"}):
        r = client.post("/v1/inferences", json=body, headers=headers)
        assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
        assert client.get("/v1/models", headers=headers).status_code == 401
    ok = client.post("/v1/inferences", json=body, headers={"Authorization": "Bearer s3cret-token"})
    assert ok.status_code == 200 and ok.json()["status"] == "succeeded"
    engine.close()
