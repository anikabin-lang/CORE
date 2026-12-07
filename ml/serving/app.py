"""CORE inference service (contracts/inference/v1): POST/GET /v1/inferences, /v1/models, /v1/health.

Local only. One worker thread, one image at a time, CPU. Media is fetched solely from the configured
storage origins through the signed URLs the application issued; file paths are never accepted.
Request state is kept as JSON files outside Git so a repeated request replays instead of re-running.
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import queue
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .protocol import CONTRACT_VERSION, InferenceRequest, fingerprint, load_contract
from .segment import ItemFailed, run_item

log = logging.getLogger("core.inference")
MAX_MEDIA_BYTES = 25 * 1024 * 1024
MAX_QUEUED = 64
FINAL = {"succeeded", "partially_succeeded", "failed"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # a redirect could leave the allowed origins
        return None


def origin_of(url: str) -> str:
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        return ""
    return f"{p.scheme}://{p.hostname}:{p.port or (443 if p.scheme == 'https' else 80)}"


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def http_fetch(url: str) -> bytes:
    try:
        with _opener.open(url, timeout=30) as r:
            data = r.read(MAX_MEDIA_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise ItemFailed("media_fetch_failed", retryable=exc.code >= 500) from None
    except (urllib.error.URLError, OSError):
        raise ItemFailed("media_fetch_failed", retryable=True) from None
    if len(data) > MAX_MEDIA_BYTES:
        raise ItemFailed("media_too_large")
    return data


class Engine:
    """Request state, the queue and the single worker."""

    def __init__(self, state_dir: Path, predictor_factory: Callable[[], Any], allowed_origins: set[str],
                 fetch: Callable[[str], bytes] = http_fetch, synchronous: bool = False) -> None:
        # synchronous: a request is answered with its finished result (the contract's 200), with no queue,
        # no worker and no state, for hosts where nothing survives a response (serverless functions).
        self.synchronous = synchronous
        self.state_dir = state_dir
        state_dir.mkdir(parents=True, exist_ok=True)
        self.allowed = {origin_of(o) for o in allowed_origins} - {""}
        self.fetch = fetch
        self.declared = load_contract("models.json")["models"][0]
        self.taxonomy = load_contract("taxonomy.json")
        self.material = {c["code"] for c in self.taxonomy["classes"] if c["material"]}
        self.lock = threading.Lock()
        self.files = threading.Lock()  # Windows cannot replace a file while it is being read
        self.jobs: queue.Queue[InferenceRequest | None] = queue.Queue(MAX_QUEUED)
        self.active: set[uuid.UUID] = set()
        self.predictor = None
        self.load_error: str | None = None
        started = time.perf_counter()
        try:
            self.predictor = predictor_factory()
            meta = self.predictor.meta
            declared = (self.declared["model"]["name"], self.declared["model"]["version"])
            if (meta["name"], meta["version"]) != declared:
                raise ValueError(f"package is {meta['name']} {meta['version']}, contract declares {declared}")
        except Exception as exc:
            log.error("model_unavailable: %s", exc)
            self.predictor, self.load_error = None, type(exc).__name__
        self.load_seconds = round(time.perf_counter() - started, 2)
        self.worker = threading.Thread(target=self._work, daemon=True, name="inference")
        if not synchronous:
            self.worker.start()

    # ---------------------------------------------------------------- state
    def _path(self, request_id: uuid.UUID) -> Path:
        return self.state_dir / f"{request_id}.json"

    def read(self, request_id: uuid.UUID) -> dict[str, Any] | None:
        try:
            with self.files:
                return json.loads(self._path(request_id).read_text("utf-8"))
        except FileNotFoundError:
            return None

    def _write(self, request_id: uuid.UUID, record: dict[str, Any]) -> None:
        tmp = self._path(request_id).with_suffix(".part")
        tmp.write_text(json.dumps(record), encoding="utf-8")
        with self.files:
            os.replace(tmp, self._path(request_id))

    @staticmethod
    def submission(request_id: uuid.UUID, record: dict[str, Any]) -> dict[str, Any]:
        return {"request_id": str(request_id), "status": record["status"], "result": record.get("result")}

    # ---------------------------------------------------------------- submit
    def submit(self, r: InferenceRequest) -> tuple[int, dict[str, Any]]:
        d = self.declared
        if r.contract_version != CONTRACT_VERSION:
            raise HTTPException(422, "unsupported_contract_version")
        if r.context != d["context"] or (r.model.name, r.model.version) != (d["model"]["name"], d["model"]["version"]):
            raise HTTPException(422, "unknown_model_or_context")
        if not set(r.tasks) <= set(d["tasks"]):
            raise HTTPException(422, "unsupported_task")
        if fingerprint(r) != r.request_fingerprint:
            raise HTTPException(422, "request_fingerprint_invalid")
        if any(origin_of(m.url) not in self.allowed for m in r.media):
            raise HTTPException(422, "media_origin_not_allowed")
        if self.synchronous:
            if self.predictor is None:
                raise HTTPException(503, "model_unavailable")
            result = self.run(r)
            return 200, self.submission(r.request_id, {"status": result["status"], "result": result})
        with self.lock:
            record = self.read(r.request_id)
            if record is not None:
                if record["fingerprint"] != r.request_fingerprint:
                    raise HTTPException(409, "request_fingerprint_mismatch")
                refetch = any((i.get("error") or {}).get("code") == "media_fetch_failed" and i["error"]["retryable"]
                              for i in (record.get("result") or {}).get("results", []))
                if (record["status"] in FINAL and not refetch) or r.request_id in self.active:
                    return (200 if record["status"] in FINAL else 202), self.submission(r.request_id, record)
            if self.predictor is None:
                raise HTTPException(503, "model_unavailable")
            if self.jobs.full():
                raise HTTPException(503, "busy")
            record = {"fingerprint": r.request_fingerprint, "status": "accepted", "created": time.time()}
            self._write(r.request_id, record)
            self.active.add(r.request_id)
            self.jobs.put_nowait(r)
        return 202, self.submission(r.request_id, record)

    # ---------------------------------------------------------------- worker
    def _predict(self, img):
        return self.predictor.predict_arrays(img)["mask"]

    def run(self, r: InferenceRequest) -> dict[str, Any]:
        names = {c["source_id"]: c["name"] for c in self.predictor.classes}
        started = time.perf_counter()
        items = []
        for ref in r.media:
            try:
                body = run_item(ref, r.tasks, self.fetch, self._predict, names, self.material)
                items.append({"media_id": str(ref.media_id), "status": "ok", **body})
            except ItemFailed as exc:
                items.append({"media_id": str(ref.media_id), "status": "error",
                              "error": {"code": exc.code, "retryable": exc.retryable}})
            except Exception:
                log.exception("inference_failed request_id=%s", r.request_id)
                items.append({"media_id": str(ref.media_id), "status": "error",
                              "error": {"code": "inference_failed", "retryable": True}})
        ok = sum(i["status"] == "ok" for i in items)
        elapsed = int((time.perf_counter() - started) * 1000)
        log.info("request_id=%s attempt_id=%s items=%d ok=%d ms=%d", r.request_id, r.attempt_id, len(items), ok, elapsed)
        return {"contract_version": CONTRACT_VERSION, "request_id": str(r.request_id),
                "status": "succeeded" if ok == len(items) else "partially_succeeded" if ok else "failed",
                "model": {**self.declared["model"], "weights_id": "sha256:" + self.predictor.meta["head"]["sha256"]},
                "taxonomy": self.declared["taxonomy"], "results": items, "timing_ms": elapsed}

    def _work(self) -> None:
        while (r := self.jobs.get()) is not None:
            record = {"fingerprint": r.request_fingerprint, "status": "running", "created": time.time()}
            self._write(r.request_id, record)
            try:
                result = self.run(r)
                self._write(r.request_id, {**record, "status": result["status"], "result": result})
            except Exception:
                log.exception("request_failed request_id=%s", r.request_id)
                self._path(r.request_id).unlink(missing_ok=True)  # GET 404 -> the application resubmits
            finally:
                with self.lock:
                    self.active.discard(r.request_id)

    def close(self) -> None:
        if not self.synchronous:
            self.jobs.put(None)
        if self.worker.is_alive():
            self.worker.join(timeout=120)


def bearer_guard(token: str | None):
    """With a token configured, inference calls need ``Authorization: Bearer <token>`` (D-054).
    Compared in constant time; the health check stays open for the host's probes."""
    expected = f"Bearer {token}".encode() if token else None

    def check(request: Request) -> None:
        if expected is None:
            return
        presented = request.headers.get("authorization", "").encode()
        if not hmac.compare_digest(presented, expected):
            raise HTTPException(401, "unauthorized", headers={"WWW-Authenticate": "Bearer"})

    return check


def create_app(engine: Engine, token: str | None = None) -> FastAPI:
    app = FastAPI(title="CORE inference service", version=CONTRACT_VERSION)
    guarded = [Depends(bearer_guard(token))]

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError):  # never echo the signed URLs back
        return JSONResponse(status_code=422, content={"detail": "invalid_request",
                            "fields": [".".join(str(p) for p in e["loc"]) for e in exc.errors()][:20]})

    @app.get("/v1/health")
    def health():
        ready = engine.predictor is not None
        return JSONResponse(status_code=200 if ready else 503, content={
            "status": "ok" if ready else "model_unavailable", "device": "cpu", "error": engine.load_error,
            "model_load_seconds": engine.load_seconds, "queued": engine.jobs.qsize()})

    @app.get("/v1/models", dependencies=guarded)
    def models():
        return {**load_contract("models.json"), "taxonomy": engine.taxonomy, "available": engine.predictor is not None}

    @app.post("/v1/inferences", dependencies=guarded)
    def submit(request: InferenceRequest):
        status, body = engine.submit(request)
        return JSONResponse(status_code=status, content=body)

    @app.get("/v1/inferences/{request_id}", dependencies=guarded)
    def get(request_id: uuid.UUID):
        record = engine.read(request_id)
        # an unfinished record from before a restart has no worker: treat it as unknown
        if record is None or (record["status"] not in FINAL and request_id not in engine.active):
            raise HTTPException(404, "inference_request_unknown")
        return engine.submission(request_id, record)

    return app
