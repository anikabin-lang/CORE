# CORE inference service (research baseline)

**Owner:** Anika (service, model, contract) · **Decision:** D-046 (Proposed)

The website analyses incoming-load photographs with a local segmentation model. It is a **research
baseline**: not validated for production or field use, and never evaluated on the sealed test set.

## 1. Flow

browser → API (`model_run`) → job queue → worker (`http` adapter) → `ml/serving` on `127.0.0.1:8100`
→ signed GET of the upright preview JPEG → masks → object storage, `prediction` rows → browser.

Human reviews are separate, append-only rows. Predictions are never edited.

## 2. Model package

`core-seg-e2-seed123-repro` `v1.0`, at `ml/model/core-seg-e2-seed123-repro-v1.0/` in this repository
(`head.safetensors`, `model.json`, `SHA256SUMS`, 23 KB in all). The DINOv2-S backbone it names is not in Git; the service
fetches it from its pinned revision into `$CORE_DATA_ROOT` at start-up and verifies its SHA-256.

| Item | Value |
|---|---|
| Head SHA-256 | `8ecdf94e7ab1f42f84420778bf10cc8a0e8a047be496bf41a8d205b442ec9af5` |
| Backbone | `facebook/dinov2-small`, revision `ed25f3a31f01632728cabb09d1542f84ab7b0056` |
| Backbone weights SHA-256 | `ae1e99fcefd534ed978cdeb8326f08030c96e28b7a81ffcbc98a857c84d14be1` |
| Taxonomy | `core-materials-cdwseg` `0.1` (`contracts/inference/v1/taxonomy.json`) |

Build it again with `python scripts/ai/package_e2_model.py` (never overwrites). The backbone is not
copied: it is read from `$CORE_DATA_ROOT/models/…`, or from `CORE_BACKBONE_DIR`, and hash-checked.
Nothing is downloaded by the service. Licence evidence and open legal questions are in the
[model card](CORE_MATERIAL_SEGMENTATION_MODEL_CARD.md) §11.

A later checkpoint replaces the package and `models.json`; the browser API does not change. A taxonomy
change needs a new taxonomy version and a new package.

## 3. Run it locally

Infrastructure, backend and frontend setup: [`LOCAL_SETUP.md`](../04-development/LOCAL_SETUP.md) §3–6.

```sh
# 1. model service (Python 3.14 with ml/serving/requirements.txt)
cd ml
CORE_DATA_ROOT=/path/to/core-data python -m serving

# 2. API and worker, from backend/
uv run python -m app
uv run python -m app.worker

# 3. frontend, from frontend/
pnpm dev            # http://localhost:5173
```

Set `INFERENCE_URL` for **both** the API and the worker if the service is not on port 8100. Then: an incoming load → New inspection →
Add photos → Start model run → open a photograph.

| Setting | Default |
|---|---|
| `CORE_MODEL_DIR` | `ml/model/core-seg-e2-seed123-repro-v1.0` (in this repository) |
| `CORE_INFERENCE_STATE_DIR` | `$CORE_DATA_ROOT/runtime/inference` |
| `CORE_INFERENCE_MEDIA_ORIGINS` | port 8333 on `127.0.0.1` and `localhost` |
| `CORE_INFERENCE_PORT` | `8100` |

The media origin must match `S3_ENDPOINT_URL`, the address the application signs URLs for. On Windows
use `127.0.0.1` there and for `POSTGRES_HOST`: `localhost` waited about 2 s per connection.

## 4. Behaviour

- `GET /v1/health`, `GET /v1/models`, `POST /v1/inferences`, `GET /v1/inferences/{id}`
  (contract `1.0-draft.2`).
- One worker thread, one image at a time, CPU, at most 64 queued requests (`503 busy` beyond).
- A repeated request id with the same fingerprint replays the stored answer; other content is `409`.
  State files are never expired or cleaned up automatically.
- Input: JPEG, PNG or WebP, at most 25 MB and 25 megapixels; transparency is flattened on white.
  The application sends its preview JPEG (long side at most 2048 px).
- Output: one mask per class present, and composition as `visible_area_fraction` over material pixels
  (container excluded). **No confidence is returned**: the softmax is uncalibrated.
- No authentication: the service binds to `127.0.0.1` only. Do not expose it.

## 5. Verification and measurements (2026-12-05, Windows 11, CPU)

| Check or measure | Result |
|---|---|
| Packaged model against stored E2 results, 6 validation images | identical confusion matrices; repeat runs identical |
| Preview input against original input, 8 validation images | mean pixel agreement 98.8 %; largest class-area difference 1.1 points |
| Model load | 18.8 s (service), 21.7 s (standalone) |
| Inference per preview image | 1.0–1.8 s standalone; 2 images in 4.1 s through the service |
| Run queued → finished, through the application | 6.0 s for 2 images, 3.5 s for 1 |
| Peak working set | 1,810 MiB standalone; 882 MiB read from the service process |

GPU/CUDA was not used or tested. Concurrency beyond one request was not measured. The preview
comparison measures agreement between two predictions, not accuracy.

## 6. Known limitations

See `limitations` in `taxonomy.json`, shown on screen. Seed 123, grouped cross-validation: six-material
mIoU 0.521 (three-seed mean 0.514); rigid plastic IoU about 0.19; textile about 0.28. There is no
unknown class, so sky, vegetation and ground are forced into a listed class.
