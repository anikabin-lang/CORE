# Data Flow

**Owner:** Application workstream · **Status:** Phase 0B design

## 1. End-to-end material chain

```mermaid
flowchart LR
    S[Site] --> P[Project]
    P --> PDS[PreDemolitionSurvey]
    PDS --> CA[ComponentAsset]
    P --> DE[DemolitionEvent]
    DE --> IL[IncomingLoad]
    P --> IL
    IL --> WB[WeighbridgeRecord]
    IL --> MA[MediaAsset]
    MA --> MR[ModelRun] --> PR[Prediction] --> HR[HumanReview]
    IL --> PB[ProcessingBatch] --> ROL[RecoveredOutputLot]
    ROL --> LT[LaboratoryTest]
    ROL --> DR[DispatchRecord] --> BA[BuyerAcceptance]
    IL --> MP[MaterialPassport]
    ROL --> MP
    CA --> MP
```

The **MVP covers** Site → Project → IncomingLoad → WeighbridgeRecord / MediaAsset → ModelRun → Prediction → HumanReview → MaterialPassport (v0). The rest is later work (see `DATABASE.md` §2).

## 2. Load inspection flow (MVP core)

```mermaid
sequenceDiagram
    actor Op as Operator
    participant FE as Web client
    participant API as API
    participant OBJ as Object storage
    participant DB as Postgres
    participant WK as Worker
    participant INF as Inference service

    Op->>FE: Create load (project, vehicle ref, weighbridge values)
    FE->>API: POST /loads
    API->>DB: insert incoming_load, weighbridge_record, audit_event
    Op->>FE: Select photos
    FE->>API: POST /media/upload-intents
    API->>DB: insert media_asset (status=pending)
    API-->>FE: presigned PUT URL(s)
    FE->>OBJ: PUT file
    FE->>API: POST /media/{id}/complete (sha256)
    API->>OBJ: HEAD (verify size/type)
    API->>DB: media_asset status=uploaded
    Op->>FE: Run inspection
    FE->>API: POST /model-runs {media_asset_ids, tasks}
    API->>DB: insert model_run (status=queued)
    WK->>DB: claim job (FOR UPDATE SKIP LOCKED)
    WK->>INF: InferenceRequest (signed media URLs)
    INF->>OBJ: GET media
    INF-->>WK: InferenceResult
    WK->>OBJ: store mask PNGs (if any)
    WK->>DB: insert predictions; model_run status=succeeded
    FE->>API: GET /model-runs/{id} (poll)
    FE->>API: GET /model-runs/{id}/predictions
    Op->>FE: Accept / correct / reject
    FE->>API: POST /predictions/{id}/reviews
    API->>DB: insert human_review, audit_event
```

## 3. Model run states

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: worker claims
    running --> succeeded
    running --> failed: error / timeout
    failed --> queued: retry (attempts < max)
    queued --> cancelled: user cancels
    succeeded --> [*]
    failed --> [*]
    cancelled --> [*]
```

`attempts`, `last_error`, `started_at` and `finished_at` are stored on `model_run`. If a worker dies, a job left in `running` past its lease timeout returns to `queued`.

## 4. Human correction feedback loop (to the AI workstream)

1. A `HumanReview` with decision `corrected` stores `corrected_payload` in the same normalised shape as the prediction.
2. A periodic export (Phase 2), run by a backend CLI command, writes accepted and corrected annotations with media references to a dataset manifest (JSONL) in an agreed bucket prefix (`exports/training/…`).
3. The AI workstream ingests the manifests into `datasets/`. Only media the organisation has agreed may be used for training is exported. This needs an organisation-level setting and is an open question in `CONTEXT.md`.

## 5. Material passport generation (Phase 3, v0)

A passport is a **snapshot**. When it is issued, the service gathers the subject (a load, or later a lot or component), its project and site, weighbridge mass, **reviewed** composition (human-accepted or corrected values, never raw predictions alone), media references and model versions. It then stores the result as a versioned JSON document. Later changes to the source data produce a new passport version and never silently change an issued one.

## 6. Data provenance rules

- Every prediction records `model_run_id` and, through it, the model name, model version, contract version and taxonomy version.
- Every reported material quantity must say whether it comes from **predicted**, **reviewed** or **measured** values (e.g. weighbridge or lab).
- An `audit_event` is written for creates, updates, status changes, reviews, passport issue and exports.
