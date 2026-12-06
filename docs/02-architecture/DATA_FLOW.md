# Data Flow

**Owner:** Application workstream · **Status:** Phase 1.0 architecture (revised 2026-12-03)

Entities are defined in [`DATABASE.md`](DATABASE.md). Items marked **[pending Anika]** describe the shared inference boundary. They are application proposals until both workstreams agree them (D-020, D-021).

## 1. The two workflows

```mermaid
flowchart LR
    subgraph Pre["Pre-demolition"]
        S1[Site] --> P[Project] --> B[Building] --> PDS[PreDemolitionSurvey]
    end
    subgraph Post["Post-demolition"]
        S2[Site: facility] --> IL[IncomingLoad]
        IL --> WB[WeighbridgeRecord]
    end
    PDS --> I[Inspection]
    IL --> I
    I --> MA[MediaAsset] --> MR[ModelRun] --> PR[Prediction] --> HR[HumanReview]
    HR --> CI[ComponentInventoryItem]
    PDS --> CI
    IL -.Phase 3.-> MP[MaterialPassport]
    CI -.later.-> MP
```

**Active MVP (`D-048`):** Only the **Post-/After-demolition (`incoming_load`)** workflow is active for new inspection creation and AI inference:

- **Post-demolition (Active MVP):** incoming load (origin + weighbridge) → inspection → media (photo/video) → AI prediction (`incoming_load_materials`) → human review.
- **Pre-demolition (Deferred / Historical schema preserved):** building → survey → historical inspections/inventory remain readable in the database, while new survey/inspection creation and `pre_demolition` inference return `422`.

Processing, lots, lab tests, dispatch and passports are later phases (`ROADMAP.md`).

## 2. Load inspection sequence

```mermaid
sequenceDiagram
    actor Op as Operator
    participant FE as Web client
    participant API as API
    participant OBJ as Object storage
    participant DB as Postgres
    participant WK as Worker
    participant INF as Inference service

    Op->>FE: Create load (origin, vehicle, weighbridge values)
    FE->>API: POST /loads
    API->>DB: insert incoming_load, weighbridge_record, audit_event
    Op->>FE: Start inspection, select photos
    FE->>API: POST /inspections, POST /media/upload-intents (Idempotency-Key)
    API->>DB: one transaction: media_asset(pending), job(media_pending_expiry, at window end), idempotency_key
    API-->>FE: signed PUT URL, or signed part URLs above 16 MB (public endpoint)
    FE->>OBJ: PUT file (If-None-Match: *) or PUT parts
    FE->>API: POST /media/{id}/complete (sha256)
    API->>OBJ: list + complete parts (multipart); stream object, SHA-256 + size + magic bytes (no transaction open)
    API->>DB: lock row; still pending → uploaded (or rejected); job(media_rendition) queued for images
    WK->>OBJ: read original, verify SHA-256; write preview + thumbnail under renditions/{execution_id}/
    WK->>DB: fenced apply: record rendition keys, sizes, hashes
    Op->>FE: Run AI inspection
    FE->>API: POST /model-runs (Idempotency-Key)
    API->>DB: insert model_run, inputs, chunks (request_id + fingerprint), jobs
    WK->>DB: T1 claim chunk job (core.claim_next_job)
    WK->>INF: POST /v1/inferences (request_id, fingerprint, fresh signed URLs, internal endpoint)
    INF->>OBJ: GET renditions
    INF-->>WK: 202 / 200 result
    WK->>OBJ: raw result + masks under executions/{execution_id}/
    WK->>DB: T2 finalise (lease check, predictions, inputs, chunk, rollup)
    FE->>API: GET /model-runs/{id} (poll), GET predictions
    Op->>FE: Accept / correct / reject
    FE->>API: POST /predictions/{id}/reviews
    API->>DB: insert human_review, audit_event
```

The pre-demolition sequence is the same from "Start inspection" onwards, with a survey instead of a load as the subject. After review, the reviewer creates or extends a `component_inventory_item` from reviewed detections (§6).

## 3. Inference work: model run, input, chunk, job, execution

| Record | Responsibility |
|---|---|
| `model_run` | What the user asked for; the status rollup the UI shows |
| `model_run_input` | The outcome for one media item |
| `model_run_chunk` | One inference request. Its `id` is the stable `request_id`; it holds an immutable fingerprint |
| `job` | Queue mechanics for one chunk (or one media task): status, attempts, lease |
| `job_execution` | One attempt. Its `id` is the lease token |

When a run is created, the API writes the run, its inputs, its chunks (each with `request_id` and fingerprint) and one `job` per chunk **in one transaction**, before any network call. Chunk size is configurable (default 8 media; to be agreed with Anika).

## 4. State machines

### 4.1 Job

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: claim (new execution, lease)
    running --> succeeded: finalise ok
    running --> queued: transient error, attempts < max (available_at = backoff)
    running --> queued: lease expired, reclaimed (old execution = lost)
    running --> failed: permanent error, or attempts exhausted
    running --> cancelled: cancelled (execution cancelled, worker fenced out)
    queued --> cancelled: cancelled
    queued --> failed: due, but attempts already exhausted
    succeeded --> [*]
    failed --> [*]
    cancelled --> [*]
```

- Final states never reopen (a trigger enforces every move; built in Task 06, D-025).
- `max_attempts` defaults to 3. A retryable failure re-queues with `available_at = now() + min(base · 2^(attempt−1), max)` (defaults 30 s and 1 h).
- An expired lease is reclaimed by the next claim, which marks the old execution `lost`. On the last attempt the job fails with `attempts_exhausted` instead.
- **Outcomes:** *succeeded*: the work is done and its domain writes committed. *Rescheduled*: this attempt failed (execution `failed`) and the job is `queued` again for later. *Failed*: no more attempts (permanent error or attempts exhausted). *Lost*: an execution whose lease expired and was taken over; its worker can no longer write. *Cancelled*: stopped on request.
- Job status is queue mechanics only. It is not the state of a model run, chunk or input (§4.3–4.4), which Task 08 updates in the same finishing transaction.

### 4.2 Job execution

`running → succeeded | failed | lost | cancelled`, once. Only the execution whose `id` equals `job.current_execution_id` (while the job is `running`) can heartbeat or finalise. `lost` is set by the claim that takes over; `cancelled` by a cancellation.

### 4.3 Chunk and input

- **Chunk:** `pending → in_progress → completed | failed | cancelled`. `completed` means the inference service gave an answer for every input, even if some items failed.
- **Input:** `pending → succeeded | failed | cancelled`.
  - `succeeded` with zero predictions is valid.
  - A per-item error is final **for that run**.
  - Only whole-request transient failures (timeout, connection error, 5xx, `503 busy`) are retried automatically, at the job level, with the same `request_id` and fingerprint.

### 4.4 Model run rollup

The run's status is recalculated inside every chunk's finalise transaction, with the `model_run` row locked:

| Condition | Status |
|---|---|
| No chunk has started | `queued` |
| At least one chunk started and not every input is final | `running` |

Once **every input is final**, the run gets exactly one terminal status, evaluated in this order:

1. **All** inputs `succeeded` → `succeeded`. This applies even if a cancel arrived too late to stop anything.
2. **Some** inputs `succeeded` and some `failed` or `cancelled` → `partially_succeeded`.
3. **None** succeeded and `cancel_requested_at` is set → `cancelled`.
4. **None** succeeded and no cancellation was requested → `failed`.

A run always has at least one input (enforced when it is created).

### 4.5 Cancellation, retry and append-only predictions

- **Cancel:**
  1. Sets `cancel_requested_at`.
  2. Moves queued jobs to `cancelled`, and their inputs to `cancelled`, immediately.
  3. A chunk already submitted to the inference service is allowed to finish, and its results are stored, because the work is done.
  - A cancel endpoint on the inference service is deferred.
- **Automatic retry** (whole request, transient errors): same job, new execution, same `request_id` and fingerprint (§5).
- **User retry:** creates a **new** `model_run` with `retry_of_model_run_id`. It covers only the failed or cancelled inputs and gets new chunks, so new request IDs. Terminal runs never reopen.
- **Append-only (D-003, D-016):** no retry deletes or replaces earlier predictions. "Current results" for a media item in a context are those of the latest run in which that item succeeded, chosen at query time.

### 4.6 Projects, surveys, loads and inspections (Task 05)

Moves not listed are refused with `409`; terminal states have none. Tables: `app/modules/lifecycle.py`.

| Record | Moves | Side effects and rules |
|---|---|---|
| Project | `planned → active → completed`; `planned`, `active` or `completed → archived` | Only `planned` and `active` projects accept new buildings and surveys |
| Survey | `draft → in_progress → completed` | The first inspection moves `draft` to `in_progress`. Completing sets `completed_on`. `completed` accepts no new inspections. Completing needs no draft inventory item (Task 09, D-028); a completed survey's inventory is frozen. Whether all inspections must be closed first is undecided and **not** enforced (D-028) |
| Incoming load | `received → inspecting → reviewed`; `reviewed → inspecting`; `received`, `inspecting` or `reviewed → accepted` or `rejected` | A new inspection moves `received` or `reviewed` to `inspecting`. `accepted` and `rejected` loads accept no new inspections. Weighbridge records can still be added or corrected |
| Inspection | `open → completed`; `open → void` (reason required) | Only `open` inspections accept media, and later model runs. Enforced in the service under a row lock and by a database trigger |

Every move is audited (`*.status_changed`, with `status_from` and `status_to`), including side effects.

## 5. Idempotency and recovery

> **Implemented in Task 08 with the mock adapter (D-027):** the application side of §5.2–5.4 (request id = chunk id, fingerprint without URLs, re-signing on dispatch, replay, crash after submit, fenced finalisation) is built and tested; the service side is `MockInferenceClient`. §5.2–5.4 remain proposals until Anika agrees them.

### 5.1 Application API

`POST /model-runs` and `POST /media/upload-intents` accept an `Idempotency-Key` header (required for upload intents since Task 07), stored in `idempotency_key` in the same transaction as the work:

- same key and same request hash → the stored response (for upload intents: the same assets, with freshly signed URLs);
- same key and a different hash → `409 idempotency_key_reused`.

### 5.2 Request ID and fingerprint (D-020)

- `request_id` = `model_run_chunk.id`. It is written when the run is created, before any network call, and never changes.
- `request_fingerprint` = SHA-256 of the canonical JSON (sorted keys, no whitespace) of the **content** of the request:
  - **Included:** `contract_version`, `context`, `tasks`, `options`, the model selector, and for each media item `(media_id, rendition_sha256, rendition_width, rendition_height)`, in input order.
  - **Excluded:** signed URLs, their expiry times and `attempt_id`, because these change on every attempt.
- `attempt_id` = `job_execution.id`. It is sent for logs and tracing only and is never part of the request's identity.

### 5.3 Refreshed signed URLs on repeated requests **[pending Anika]**

Every execution signs **fresh** GET URLs for the renditions. The URLs use the internal endpoint and a lifetime of `INFERENCE_MEDIA_URL_TTL_S` (default 3600 s). A repeated request therefore has the same `request_id` and the same fingerprint, but different URLs. Proposed service behaviour:

| Service-side state of `request_id` | On a repeated POST with the same fingerprint and new URLs |
|---|---|
| Unknown | Accept as new |
| Accepted, media **not yet fetched** | Replace the stored URLs with the new ones; no new work |
| Media fetched or inference running | Ignore the new URLs; return the current status (`202`) |
| Succeeded, or failed for a non-media reason | Return the stored result or failure; ignore the URLs |
| Failed **only** with retryable media-access errors (`media_fetch_failed`, `media_url_expired`) | Re-fetch with the new URLs and continue under the same `request_id`. This is not duplicate inference, because none ran |

- The service must check the SHA-256 of each downloaded rendition against the value in the request. A mismatch is a non-retryable per-item error, `media_integrity_mismatch`. This guarantees that refreshed URLs can never point at different content under the same fingerprint.
- The service should fetch media promptly after accepting a request.
- The URL lifetime must exceed the service's expected queueing time.

### 5.4 Required inference-service behaviour **[pending Anika]**

| Request | Response |
|---|---|
| `POST /v1/inferences`, new `request_id` | `202 {request_id, status}`, or `200` with the result if it ran synchronously |
| Same `request_id`, same fingerprint | **No new inference work.** The current state: `202` while running, `200` with the stored result, the stored failure, or the URL refresh in §5.3 |
| Same `request_id`, different fingerprint | `409` problem+json, `code: request_fingerprint_mismatch` |
| `GET /v1/inferences/{request_id}` | Status, plus the result when done. This is the replay endpoint; no separate replay API is needed |
| Lookup after the retention period | `410 Gone`. The application fails the chunk with `inference_result_expired`; the user retries as a new run |
| Retention | Request records and results kept for at least 7 days |

**What happens when a worker crashes after submitting but before saving.** The request ID is chosen by the application and stored before submission, so no service-issued ID can be lost. When the lease expires, the next execution POSTs again, which is safe, or GETs by `request_id`, and receives the stored result. No inference work is repeated.

**What still holds if the service can't deduplicate yet.** The application stays correct, because finalisation is lease-guarded and prediction inserts are insert-once. Duplicate *predictions* are impossible. Without the service behaviour above, duplicate *work*, and its cost, is possible. The mock adapter implements §5.2–5.4 exactly, so these paths are tested in Phase 1.1.

### 5.5 Object keys and stale workers

Raw results and masks are written under a prefix that includes the attempt (execution) ID:

```text
orgs/{org}/model-runs/{run}/chunks/{chunk}/executions/{execution}/raw_result.json
orgs/{org}/model-runs/{run}/chunks/{chunk}/executions/{execution}/masks/{media}/{result_index}.png
```

- A worker that has lost its lease can only write under its own execution prefix, so it can never overwrite authoritative output.
- **Authoritative** output is whatever `model_run_chunk.finalized_execution_id` and the prediction payloads point to.
- Prefixes of executions that never became the finalised one are removed by a later clean-up task.
- No S3 conditional writes are needed.

## 6. Transaction boundaries

No database transaction is held open during an S3 or inference call. **Task 06 built this for the generic worker** (`app/modules/jobs/service.py`, `app/worker/loop.py`): claim, each heartbeat, finish and fail are separate short transactions, and a handler's domain writes run inside the fenced finish. The chunk-specific steps below arrive in Task 08.

| Step | Transaction |
|---|---|
| **T1 claim** | `core.claim_next_job(...)` (see `AUTH_AND_ACCESS_CONTROL.md` §5.4). Creates the execution and lease, and returns the job's IDs and organisation. Then, in a tenant transaction, the chunk is marked `in_progress` if the lease token still matches. Commit |
| **Network (no transaction)** | Sign URLs, POST/GET the inference service, write raw result and masks to the execution prefix |
| **Heartbeat** | `UPDATE core.job SET lease_expires_at = now() + :lease WHERE id = :job AND current_execution_id = :token AND status = 'running'`. Zero rows means the lease was lost: stop and discard |
| **T2 finalise** | Tenant transaction. `SELECT … FROM core.job WHERE id = :job FOR UPDATE`. If `status <> 'running'` or `current_execution_id <> :token`, abort without writing. Otherwise: insert predictions (a conflict on the unique key is a no-op), update inputs, the chunk (`finalized_execution_id`), the job and the execution; lock `model_run` and recalculate its status (§4.4); write audit events. Commit |

## 7. Pre-demolition inventory flow (Deferred from MVP · Historical DB rules preserved)

1. The reviewer opens a survey inspection and reviews predictions (accept, correct, reject, add missed object).
2. From one or more **reviewed** detections, or plain photos, the reviewer creates a `component_inventory_item` (draft) or adds evidence to an existing one. The same door seen in three photos becomes one item with three evidence rows.
3. The reviewer sets condition, quantity, location, dimensions and `reuse_potential`, with the basis for dimensions (`measured`, `estimated`, `from_drawing`, `ai_estimated`).
4. The reviewer confirms (or withdraws) items. The survey can complete when no draft items remain; withdrawn items do not count, and the inventory is frozen afterwards (D-028). The inventory can be exported as a table or CSV.

## 8. Human correction feedback loop (to the AI workstream)

1. A `corrected` review stores `corrected_payload` in the same normalised shape as the prediction.
2. A periodic export (Phase 2, backend CLI) writes accepted and corrected annotations with media references to a JSONL manifest under `exports/training/…`.
3. Only media from organisations with `allow_training_export = true` (default `false`) is exported. Consent wording and DPDP obligations are open product questions (`CONTEXT.md`).

## 9. Material passport generation (Phase 3, v0)

A passport is a **snapshot** of the subject, its origin, mass (measured), **reviewed** composition (never raw predictions alone), media references and model versions. Later changes produce a new passport version and never silently change an issued one.

## 10. Data provenance rules

- Every prediction records its run, chunk, input and execution, and through the run, the model, contract and taxonomy versions.
- Every reported quantity or attribute states its value basis: `predicted`, `reviewed`, `measured` or `declared` (D-019).
- An `audit_event` is written for creates, updates, status changes, reviews, inventory changes, passport issue and exports.
