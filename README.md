<p align="center">
  <img src="docs/assets/readme-banner.svg" alt="CORE: Construction Material Intelligence and Recovery. Understanding construction and demolition material streams." width="100%">
</p>

<p align="center">
  <a href=".github/workflows/backend.yml"><img alt="backend CI" src="https://github.com/anikabin-lang/CORE/actions/workflows/backend.yml/badge.svg?branch=main"></a>
  <a href=".github/workflows/frontend.yml"><img alt="frontend CI" src="https://github.com/anikabin-lang/CORE/actions/workflows/frontend.yml/badge.svg?branch=main"></a>
  <img alt="MVP: After-demolition recovery" src="https://img.shields.io/badge/MVP-after--demolition%20only-a7e1ca?style=flat-square&labelColor=121212">
  <img alt="Inference: E2 baseline v1.0" src="https://img.shields.io/badge/inference-E2%20v1.0%20baseline-a9d2f1?style=flat-square&labelColor=121212">
</p>

<h3 align="center">Construction Material Intelligence and Recovery</h3>
<p align="center"><i>After-demolition material identification, segmentation, and recovery traceability.</i></p>

<br>

CORE is a construction and demolition (C&D) material intelligence and recovery platform focused for the initial MVP on **After-demolition incoming debris loads** (`D-048`). When a load of C&D waste reaches a recovery facility, CORE records **what the load contains** (from photographs and MP4/MOV video walkthroughs), what it weighed, and where it came from. People capture media, the segmentation model (`core-seg-e2-seed123-repro v1.0`) predicts material composition and visible-area overlays, and a human reviewer decides what is true. The model's suggestion and the person's decision are both kept side by side and neither is ever overwritten.

What sets CORE apart is less the AI than the record around it. Every value says whether it was **predicted**, **reviewed**, **measured** or **declared**. Every record points back to the photographs or extracted video frames that support it, and every organisation's data is isolated inside the database itself.

> [!IMPORTANT]
> **Active MVP scope (`D-046`, `D-048`):** CORE's active workflow is **After-demolition (`incoming_load`) material recovery** with FFmpeg video frame extraction, real material segmentation (`core-seg-e2-seed123-repro v1.0`), human review, and English/Hindi localisation. **Before-demolition (`pre_demolition`) building surveys and reusable-component detection are deferred to the future roadmap**: creating new Before-demolition records or running Before-demolition AI inference is disabled (`HTTP 422`), while historical database tables and read compatibility remain intact. See [status and roadmap](#status-and-roadmap).

<br>

## Contents

| Product | Engineering | Working on CORE |
|---|---|---|
| [The problem](#the-problem) | [System architecture](#system-architecture) | [Tech stack](#tech-stack) |
| [Two workflows](#two-workflows-one-platform) | [AI and computer vision](#ai-and-computer-vision) | [Repository structure](#repository-structure) |
| [Pre-demolition](#a--pre-demolition-what-a-building-holds) | [Media and storage](#media-and-storage) | [Local development](#local-development) |
| [Post-demolition](#b--post-demolition-what-a-load-contains) | [Database and data integrity](#database-and-data-integrity) | [Testing and quality](#testing-and-quality) |
| [Prediction versus human review](#prediction-versus-human-review) | [Security and trust](#security-and-trust) | [Status and roadmap](#status-and-roadmap) |
| [Material traceability](#end-to-end-material-traceability) |  | [Documentation](#documentation) |

**Reading the status labels.** Throughout this README:

| Label | Meaning |
|---|---|
| **Implemented** | Built, migrated and covered by automated tests |
| **Implemented, mock AI** | The workflow runs, but its AI output comes from the mock adapter |
| **In progress** | Partly built, or built but not yet through its exit check |
| **Planned** | On the [roadmap](ROADMAP.md), not built |

<br>

---

## The problem

Most C&D waste is down-cycled or landfilled. A large part of the reason is that nobody has reliable, traceable information at the two moments that decide a material's fate.

<table>
<tr>
<td width="50%" valign="top">

#### Before demolition

A building contains doors, windows, steel beams and other elements that could be reused. They are rarely documented in a way that survives the demolition. Without a record of what is there, where it is, what condition it is in and whether it can be reused, it is cheaper to treat the whole building as rubble.

</td>
<td width="50%" valign="top">

#### After demolition

At a recovery facility, each incoming load has to be understood: where it came from, how much it weighs and what it contains. Inspection is mostly visual and manual today. The records are spread across paper, spreadsheets and weighbridge systems, and are hard to connect to the load they describe.

</td>
</tr>
</table>

CORE turns both moments into **structured, evidence-backed digital records** that share one inspection model, one review process and one organisation boundary. That shared base is what later phases will build traceability on.

<br>

---

## Two workflows, one platform

Both workflows end in the same place, an **inspection**. An inspection belongs to exactly one subject: a pre-demolition survey or an incoming load. Photographs, model runs, predictions and reviews all hang from it.

```mermaid
flowchart LR
    subgraph PRE["Pre-demolition"]
        direction LR
        S1[Site] --> S2[Project] --> S3[Building] --> S4[Survey]
    end
    subgraph POST["Post-demolition"]
        direction LR
        L1[Receiving site] --> L2[Incoming load]
    end
    S4 --> I[Inspection]
    L2 --> I
    I --> M[Photographs] --> P[Model run<br/>and predictions] --> R[Human review]
    R --> INV[Component inventory]
    R --> DEC[Load decision<br/>accepted or rejected]

    classDef pre fill:#a9d2f1,stroke:#121212,color:#121212
    classDef post fill:#f6b4a3,stroke:#121212,color:#121212
    classDef shared fill:#fbfaf6,stroke:#121212,color:#121212
    classDef human fill:#a7e1ca,stroke:#121212,color:#121212
    class S1,S2,S3,S4,INV pre
    class L1,L2,DEC post
    class I,M,P shared
    class R human
```

<br>

### A · Pre-demolition: what a building holds (Deferred from MVP, Future Capability)

`Deferred (D-048) · Historical schema preserved`

Pre-demolition building surveys and reusable component detection remain part of CORE's long-term vision on the [roadmap](ROADMAP.md), but active UI entry points, new survey/inspection creation APIs, and `pre_demolition` inference are disabled (`HTTP 422`) for the initial MVP so the product focuses on validated After-demolition debris recovery. Historical database tables, migrations, and read access are preserved intact.

```mermaid
flowchart TD
    A[Site<br/><sub>demolition site</sub>] --> B[Project]
    B --> C[Building<br/><sub>use, storeys, year built, floor area</sub>]
    C --> D[Pre-demolition survey<br/><sub>draft, in progress, completed</sub>]
    D --> E[Inspection<br/><sub>open</sub>]
    E --> F[Photograph upload<br/><sub>direct to object storage</sub>]
    F --> G[Media processing<br/><sub>verify, orient, strip metadata, render</sub>]
    G --> H[Component detection<br/><sub>model run, mock today</sub>]
    H --> J{Human review}
    J -- accepted or corrected --> K[Inventory item<br/><sub>draft</sub>]
    J -- added: a missed component --> K
    J -- rejected --> X[Kept as a rejected review,<br/>no inventory]
    K --> L[Confirmed inventory item]
    M[Manual entry<br/><sub>no prediction</sub>] --> K

    classDef ai fill:#a9d2f1,stroke:#121212,color:#121212
    classDef human fill:#a7e1ca,stroke:#121212,color:#121212
    class H ai
    class J,K,L,M human
```

| Step | What happens |
|---|---|
| **Site, project, building** | A demolition site holds projects, and a project holds buildings. Building records hold use type, storeys, year built and gross floor area. |
| **Survey** | A pre-demolition survey of one building. Its first inspection moves it from `draft` to `in_progress`. A completed survey's inventory is frozen. |
| **Inspection** | Holds the photographs and model runs. Only an `open` inspection accepts new media or new model runs, and the database enforces this. |
| **Upload and processing** | The browser uploads straight to object storage. The backend verifies the file, and a background job makes a clean preview for the model (see [Media and storage](#media-and-storage)). |
| **Component detection** | A model run asks for *instance* predictions: countable objects with a box and an optional mask. Today the answers come from the mock adapter. |
| **Human review** | For each prediction a reviewer **accepts**, **corrects** (label or geometry), or **rejects** it. A reviewer can also **add** a component the model missed. |
| **Component inventory** | A person creates an inventory item from an accepted, corrected or added detection, or enters it by hand. Items move `draft → confirmed`, and can be `withdrawn` with a reason. |

**What an inventory item records, and where each value comes from.** The AI never fills in an inventory item by itself.

| Attribute | Recorded as | Source |
|---|---|---|
| Category, subcategory | taxonomy code, with taxonomy id and version | From a reviewed prediction (`category_basis = ai_reviewed`) or chosen by a person (`manual`) |
| Primary material, description | text | Entered by a person |
| Quantity and unit | number; `each`, `m` or `m2` | Entered by a person |
| Location | level, zone or room, location note | Entered by a person |
| Dimensions | width, height, depth in mm | With a `dimension_basis`: `measured`, `estimated`, `from_drawing` or `ai_estimated` |
| Condition | `good`, `fair`, `poor`, `damaged`, `unknown` | Assessed by a person |
| Reuse potential | `reusable`, `reusable_after_repair`, `recyclable_only`, `not_recoverable`, `undetermined` | Assessed by a person |
| Evidence | one **primary** and any **supporting** photographs, each optionally linked to its prediction and review | Linked by a person; the database checks that it belongs to the same survey |
| Status | `draft`, `confirmed`, `withdrawn`, with who confirmed or withdrew it and when | A person's decision |

```mermaid
stateDiagram-v2
    direction LR
    [*] --> draft : created from a reviewed detection or by hand
    draft --> confirmed : confirmed by a person
    draft --> withdrawn : withdrawn, with a reason
    confirmed --> withdrawn : withdrawn, with a reason
    withdrawn --> [*]
```

<sub>Component inventory item lifecycle, as enforced by a database trigger (migration <code>0007</code>).</sub>

<br>

### B · Post-demolition: what a load contains

`Active MVP · Live ML (E2 baseline) + Mock fallback`

```mermaid
flowchart TD
    A[Receiving site<br/><sub>recovery facility</sub>] --> B[Incoming load<br/><sub>received</sub>]
    B --> C[Declared origin<br/><sub>as stated by the sender</sub>]
    B --> D[Weighbridge record<br/><sub>measured</sub>]
    D -. correction .-> D2[New record that<br/>supersedes the old one]
    B --> E[Inspection]
    E --> F[Photograph upload]
    F --> G[Media processing]
    G --> H[Material classification<br/><sub>model run, mock today</sub>]
    H --> J{Human review}
    J --> K[Load decision<br/><sub>accepted or rejected</sub>]

    classDef declared fill:#f6b4a3,stroke:#121212,color:#121212
    classDef measured fill:#f1e08f,stroke:#121212,color:#121212
    classDef ai fill:#a9d2f1,stroke:#121212,color:#121212
    classDef human fill:#a7e1ca,stroke:#121212,color:#121212
    class C declared
    class D,D2 measured
    class H ai
    class J,K human
```

**Declared origin is not measured weight.** CORE keeps the two apart on purpose.

| | Declared origin | Weighbridge record |
|---|---|---|
| **Value basis** | `declared`: stated by another party | `measured`: read from a weighbridge ticket |
| **Holds** | origin kind (`own_project`, `external`, `unknown`), the sending organisation, site address, contact, external reference, source activity, who declared it | net weight in kg, or gross and tare with `net = gross − tare`; the ticket's unit (`kg` or `t`); ticket reference; who recorded it |
| **Linking** | An `own_project` origin links to one of the organisation's own projects. Another organisation's origin is recorded as stated, with no access to that organisation's records | Belongs to exactly one load |

**Corrections never overwrite a weighing.** Weighbridge records are append-only. A correction is a **new record** that supersedes one earlier record **of the same load**, at most once, and it must give a reason. The full history stays readable. Weights travel as JSON strings, so decimal precision is never lost.

**Material regions and composition.** For a load, the model run can return two other prediction types besides instances. A *region* is a material area, with a mask and an area fraction. A *composition* is a set of class fractions of the **visible area**. Both describe what a photograph shows. Neither is a weight: nothing estimated from images is ever reported as a mass. Load-level composition tables, which compare predicted and reviewed values, are planned for Phase 2.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> received
    received --> inspecting : first inspection
    received --> accepted
    received --> rejected
    inspecting --> reviewed
    inspecting --> accepted
    inspecting --> rejected
    reviewed --> inspecting : another inspection
    reviewed --> accepted
    reviewed --> rejected
    accepted --> [*]
    rejected --> [*]
```

<sub>Incoming load lifecycle, from <code>backend/app/modules/lifecycle.py</code>. Any other move is refused with <code>409</code>.</sub>

<br>

---

## Prediction versus human review

CORE treats AI output as **evidence for a person's decision**, not as a fact. A model can miss a component, mistake one material for another, or draw a box in the wrong place. A record built on that output without review would look precise and be wrong.

<table>
<tr>
<td align="center" width="25%"><img src="https://img.shields.io/badge/-PREDICTED-a9d2f1?style=for-the-badge" alt="Predicted"><br><sub>output of a model run, never edited</sub></td>
<td align="center" width="25%"><img src="https://img.shields.io/badge/-REVIEWED-a7e1ca?style=for-the-badge" alt="Reviewed"><br><sub>a person's decision on a prediction</sub></td>
<td align="center" width="25%"><img src="https://img.shields.io/badge/-MEASURED-f1e08f?style=for-the-badge" alt="Measured"><br><sub>weighbridge, tape, laboratory</sub></td>
<td align="center" width="25%"><img src="https://img.shields.io/badge/-DECLARED-f6b4a3?style=for-the-badge" alt="Declared"><br><sub>stated by another party</sub></td>
</tr>
</table>

```mermaid
flowchart LR
    P[Prediction<br/><sub>append-only</sub>] --> R{Human review<br/><sub>append-only, latest is current</sub>}
    R -- accepted --> OK[Eligible for inventory]
    R -- corrected: label or geometry --> OK
    R -- rejected --> NO[Not eligible]
    MISS[Missed by the model] -- added --> OK
    OK -- a person creates the item --> D[Inventory item: draft]
    D -- a person confirms --> C[Confirmed item<br/><sub>with its evidence photographs</sub>]

    classDef ai fill:#a9d2f1,stroke:#121212,color:#121212
    classDef human fill:#a7e1ca,stroke:#121212,color:#121212
    classDef stop fill:#fbfaf6,stroke:#121212,stroke-dasharray:4 3,color:#121212
    class P ai
    class R,OK,D,C,MISS human
    class NO stop
```

- **Predictions are never edited.** A review is a separate, append-only record. The latest review of a prediction is its current one, and earlier reviews stay in the history.
- **Wrong predictions are corrected or rejected, not deleted.** Corrections are checked against the prediction's type and the taxonomy.
- **Missed detections can be added.** An `added` review has no prediction behind it and is drawn by the reviewer on the photograph.
- **A review never creates inventory by itself.** A person makes an inventory item, and only from a prediction whose *current* review is accepted or corrected, from an added review, or by hand. The database enforces this, along with one active item per detection.
- **Inventory keeps its evidence.** Each item links to the photographs and, where it came from a detection, to the prediction and review it rests on.
- **Visible area is not mass.** A composition fraction describes pixels in a photograph. It is never presented as a measured quantity.

<br>

---

## End-to-end material traceability

Material traceability is CORE's longer-term aim. Today it is **partly built**. Records for the building, survey, inventory, load, weighing, inspection, prediction and review exist. The steps between demolition and a recovered product are planned.

```mermaid
flowchart LR
    B[Building] --> S[Survey and<br/>component inventory]
    S -.-> D[Demolition event]
    D -.-> L[Incoming load]
    P[Project] -- own-project origin --> L
    L --> W[Weighing and<br/>inspection]
    W -.-> PR[Processing batch]
    PR -.-> LAB[Laboratory tests]
    LAB -.-> DIS[Dispatch and<br/>buyer acceptance]
    DIS -.-> OUT[Recovered output<br/><sub>reusable components, recyclable<br/>materials, other outputs</sub>]
    S -.-> PASS[Material passport v0]
    W -.-> PASS

    classDef built fill:#a7e1ca,stroke:#121212,color:#121212
    classDef planned fill:#fbfaf6,stroke:#121212,stroke-dasharray:4 3,color:#121212
    class B,S,L,W,P built
    class D,PR,LAB,DIS,OUT,PASS planned
```

<sub>Solid: implemented. Dashed: planned. The material passport v0 is planned for Phase 3. Demolition events, processing batches, recovered output lots, laboratory tests, dispatch and buyer acceptance are planned for Phase 4 and later.</sub>

Traceability matters because a buyer of recovered material has to trust a claim made by someone else, about something that used to be part of a building. That trust rests on **provenance**. Each material record will link back to its project, load, photographs, model version and reviewer. Important actions already write audit events, and every value already says whether it was predicted, reviewed, measured or declared.

<br>

---

## System architecture

```mermaid
flowchart TB
    subgraph Client["Browser"]
        UI["React + TypeScript SPA<br/><sub>generated OpenAPI client, TanStack Query</sub>"]
    end

    subgraph API["FastAPI backend"]
        AUTH["Auth and sessions<br/><sub>cookies, CSRF, throttling</sub>"]
        ORG["Organisation membership<br/>and permissions"]
        DOM["Domain services<br/><sub>sites, projects, buildings,<br/>surveys, loads, inspections</sub>"]
        MED["Media service<br/><sub>upload intents, verification</sub>"]
        RUN["Model runs<br/>and reviews"]
        INV["Component inventory"]
    end

    subgraph Worker["Background worker"]
        LOOP["Job loop<br/><sub>claim, lease, heartbeat, fenced finalise</sub>"]
        HR["media_rendition"]
        HE["media_pending_expiry"]
        HI["inference_chunk"]
        IC["Inference client interface"]
        MOCK["Mock inference adapter<br/><sub>source = mock</sub>"]
        HTTP["HTTP adapter<br/><sub>planned</sub>"]
    end

    subgraph PG["PostgreSQL 18 · forced row-level security"]
        T1[("Identity and audit<br/><sub>organization, user, membership,<br/>session, audit_event</sub>")]
        T2[("Domain<br/><sub>site … inspection, media_asset</sub>")]
        T3[("Jobs<br/><sub>job, job_execution</sub>")]
        T4[("AI and review<br/><sub>model_run, chunk, input,<br/>prediction, human_review</sub>")]
        T5[("Inventory<br/><sub>component_inventory_item,<br/>component_evidence</sub>")]
    end

    S3[("SeaweedFS · S3-compatible<br/><sub>originals, renditions,<br/>raw results, masks</sub>")]
    AIS["Real inference service<br/><sub>planned, Phase 2</sub>"]

    UI -- "/api/v1 · session cookie + CSRF" --> AUTH
    AUTH --> ORG
    ORG --> DOM & MED & RUN & INV
    UI -- "presigned PUT and GET" --> S3
    AUTH --> T1
    DOM --> T2
    MED --> T2 & T3
    MED -- "verify SHA-256" --> S3
    RUN --> T4 & T3
    INV --> T5
    LOOP -- "core.claim_next_job" --> T3
    LOOP --> HR & HE & HI
    HR <--> S3
    HE --> S3
    HI --> IC
    IC --> MOCK
    IC -.-> HTTP
    HTTP -.-> AIS
    HI -- "fenced finalise" --> T4
    HR -- "fenced finalise" --> T2

    classDef planned fill:#fbfaf6,stroke:#121212,stroke-dasharray:4 3,color:#121212
    class HTTP,AIS planned
```

| Part | Role |
|---|---|
| **Frontend** | A single-page app. It calls the API through a typed client generated from a committed OpenAPI snapshot. CI fails if the snapshot drifts from the backend. It keeps no tokens in web storage. |
| **API** | Every organisation-scoped request runs in a transaction that has the organisation and user set as transaction-local settings. PostgreSQL's row-level security then decides which rows exist for that request. |
| **Worker** | A separate process, `python -m app.worker`, connects as the same unprivileged role as the API. It claims jobs through one security-definer function, holds a lease with heartbeats, and records results only through a *fenced* step that checks it still owns the execution. |
| **Object storage** | Holds bytes only: originals, renditions, raw inference results and masks. The browser reads and writes them through short-lived presigned URLs. Bucket names and keys never appear in API responses. |
| **Inference** | The worker talks to an inference *client interface*. Today only the mock adapter implements it. The HTTP adapter and the real service are planned. |

<br>

---

## AI and computer vision

**Current state:** the full model-run machinery is built and tested, but the only adapter is a **mock**. It returns hand-written fixtures chosen by media id. The shared inference contract (`contracts/inference/v1`) is a **draft**. How to mark it as a draft is still an open, proposed decision ([D-021](DECISIONS.md)), and no shared schema or taxonomy has been published. The application's contract defaults are labelled mock defaults ([D-027](DECISIONS.md)), so they can be replaced once the contract is agreed.

| Concept | What it is | State |
|---|---|---|
| **Inference client** | An interface the worker calls. The application depends only on the versioned contract, never on a model's architecture ([D-004](DECISIONS.md)). | Implemented |
| **Mock adapter** | Implements the proposed service behaviour: stable request ids, fingerprints, replay, `409` on a fingerprint mismatch, `410` after retention, and a SHA-256 check on every download. | Implemented |
| **Model run** | One request to analyse an inspection's media, for one context and set of tasks. Records the adapter, `source` (`mock` or `live`), contract version, model name and version, and taxonomy id and version. | Implemented, mock AI |
| **Chunk** | A batch of inputs sent as one inference request. Its id is the stable request id, and its fingerprint is immutable. | Implemented |
| **Input** | A frozen snapshot of exactly what was sent: rendition key, SHA-256, width, height and preprocessing version. | Implemented |
| **Prediction** | Append-only. Its type is `instance` (a countable object: box and optional mask), `region` (a material area: mask and area fraction) or `composition` (class fractions of the visible area). Coordinates are normalised 0–1 on the upright rendition that was sent. | Implemented, mock AI |
| **Normalisation** | Turns a service result into prediction rows. Masks are stored as PNGs in object storage, never inline. | Implemented, against mock defaults |
| **Provenance** | Each prediction carries its taxonomy id and version, and its run carries the model and contract versions. | Implemented; the fields are mock defaults |
| **Human review** | Accept, correct, reject or add, append-only ([D-003](DECISIONS.md)). | Implemented |
| **Real inference service** | Connected through the agreed contract, frozen at `1.0`. | Planned, Phase 2 |

```mermaid
sequenceDiagram
    autonumber
    actor U as Reviewer
    participant FE as Frontend
    participant API as FastAPI
    participant DB as PostgreSQL
    participant W as Worker
    participant IC as Inference client (mock)
    participant S3 as SeaweedFS

    U->>FE: Run the model on an open inspection
    FE->>API: POST /model-runs with an Idempotency-Key
    API->>DB: Run, chunks, inputs and one inference_chunk job per chunk, in one transaction
    API-->>FE: 202 Accepted
    W->>DB: core.claim_next_job, with a lease
    W->>W: Re-sign rendition URLs, recompute fingerprint
    W->>IC: Submit chunk with request id and fingerprint
    IC-->>W: Result, from fixtures today
    W->>S3: Write raw result and masks under the execution prefix
    W->>DB: Fenced finalise: insert predictions, update states
    loop Until the run is finished
        FE->>API: GET /model-runs/{id}
    end
    FE->>API: GET /model-runs/{id}/predictions
    U->>FE: Accept, correct, reject or add
    FE->>API: POST /predictions/{id}/reviews
    API->>DB: Insert human_review, append-only
```

**Built to survive failure.** No transaction stays open while the worker waits on inference or storage. A transient failure retries the job, while a permanent error on one item finishes only that input. Duplicate or late results change nothing, because only the fenced finalise of the current execution can write predictions, and inserts ignore conflicts. Retrying a run creates a **new run** that contains only the failed or cancelled inputs. Clients poll for progress; there is no push yet.

<br>

---

## Media and storage

`Implemented`

```mermaid
flowchart LR
    A["Upload intent<br/><sub>POST /media/upload-intents<br/>with an Idempotency-Key</sub>"] --> B["Signed upload URLs<br/><sub>single PUT, or multipart<br/>above 16 MiB</sub>"]
    B --> C["Direct transfer<br/><sub>browser to SeaweedFS,<br/>write-once</sub>"]
    C --> D["Complete<br/><sub>parts, size, type and<br/>streamed SHA-256 checked</sub>"]
    D --> E["media_rendition job<br/><sub>orientation, sRGB,<br/>metadata stripped</sub>"]
    E --> F["Ready<br/><sub>preview 2048 px,<br/>thumbnail 512 px</sub>"]
    A -. "upload window passes" .-> X["media_pending_expiry<br/><sub>expired, objects removed</sub>"]
    D -. "mismatch" .-> R["Rejected<br/><sub>with a reason code</sub>"]
```

- **Upload intent.** It names one owner: an open inspection, or a load (documents only). It requires an `Idempotency-Key`. The assets, their expiry jobs and the stored response are written in one transaction. A replay returns the same assets, signed afresh.
- **Direct, write-once transfer.** Files go from the browser straight to storage, with no bytes passing through the API. Single PUTs are signed with type, length and `If-None-Match: *`, so an original can never be replaced. Multipart uploads have every part signed with its exact length, and the server completes the upload itself.
- **Verification.** `complete` streams the stored object through SHA-256 and compares the hash with the client's, along with the declared size and the type detected from the file's magic bytes. A mismatch rejects the asset with a code (`size_mismatch`, `content_type_mismatch`, `content_mismatch`, `checksum_mismatch`).
- **Renditions.** For JPEG, PNG, WebP and HEIC, a background job:
  - checks the hash again;
  - applies the EXIF orientation;
  - converts to sRGB;
  - strips all metadata;
  - writes a preview and a thumbnail.

  The preview is the image the model sees. Videos and documents are stored but not processed.
- **Originals are kept apart from renditions.** The original is the evidence, so it is stored untouched under a server-chosen key, `orgs/{org}/media/{id}/original.{ext}`, and never rewritten. Renditions are derived, normalised and metadata-free. They sit under their own prefix, are recorded only by a fenced job, and can be regenerated without touching the evidence.
- **Location data.** GPS is read from EXIF but stored only if the organisation opts in (off by default), and it is never returned by the API.
- **Lifecycle.** The statuses are `pending → uploaded | rejected | expired | cancelled`. A trigger enforces the moves and keeps the hash immutable once an asset leaves `pending`. Uploads that are still pending after the upload window (24 hours by default) expire, and their objects are removed.

<br>

---

## Database and data integrity

PostgreSQL is the system of record. The schema lives in `database/migrations/` as seven Alembic migrations (`0001`–`0007`), under the `core` schema.

| Principle | How it is enforced |
|---|---|
| **Organisation isolation** | Every tenant table has `organization_id`, and **forced** row-level security filters it by the transaction-local `app.org_id`. The API and the worker connect as `core_app`, a role that cannot bypass RLS. `/readyz` and the worker refuse to run as a role that could. |
| **Composite tenant keys** | Foreign keys include the organisation, for example `(organization_id, project_id)`, so a row can never point at another organisation's data, even through a bug. |
| **Append-only records** | Predictions, human reviews, weighbridge records and audit events are never updated or deleted. Corrections are new rows. `core_app` has no `DELETE` on domain tables. |
| **State machines in the database** | For media, jobs, model runs and inventory, triggers refuse illegal status moves and any change to a terminal row, on top of the API's own checks. Project, survey, load and inspection moves are checked by the API's state machines. |
| **Audit** | `audit_event` records important tenant actions, and `auth_event` records sign-ins, failures, throttling and sign-outs. Both are insert-only. |
| **Idempotency** | Creating uploads and model runs needs an `Idempotency-Key`. The same key with the same body replays the stored response; the same key with a different body returns `409`. |
| **Fenced jobs** | `job` and `job_execution` use leases, heartbeats and fencing by execution id. A stale worker cannot finalise a job it no longer owns. |
| **Evidence provenance** | Inventory evidence links a photograph, and optionally its prediction and review, to an item. The database checks they belong to the same survey and organisation. |

```mermaid
erDiagram
    ORGANIZATION ||--o{ MEMBERSHIP : has
    USER ||--o{ MEMBERSHIP : holds
    ORGANIZATION ||--o{ SITE : owns
    SITE ||--o{ PROJECT : contains
    PROJECT ||--o{ BUILDING : contains
    BUILDING ||--o{ PRE_DEMOLITION_SURVEY : "surveyed by"
    SITE ||--o{ INCOMING_LOAD : receives
    PROJECT |o--o{ INCOMING_LOAD : "own-project origin"
    INCOMING_LOAD ||--o{ WEIGHBRIDGE_RECORD : "weighed in"
    WEIGHBRIDGE_RECORD |o--o| WEIGHBRIDGE_RECORD : supersedes
    PRE_DEMOLITION_SURVEY |o--o{ INSPECTION : "subject of"
    INCOMING_LOAD |o--o{ INSPECTION : "subject of"
    INSPECTION |o--o{ MEDIA_ASSET : holds
    INCOMING_LOAD |o--o{ MEDIA_ASSET : documents
    INSPECTION ||--o{ MODEL_RUN : "analysed by"
    MODEL_RUN ||--|{ MODEL_RUN_CHUNK : "split into"
    MODEL_RUN_CHUNK ||--|{ MODEL_RUN_INPUT : sends
    MEDIA_ASSET ||--o{ MODEL_RUN_INPUT : "snapshot of"
    MODEL_RUN ||--o{ PREDICTION : produces
    MEDIA_ASSET ||--o{ PREDICTION : about
    PREDICTION |o--o{ HUMAN_REVIEW : "judged by"
    MEDIA_ASSET ||--o{ HUMAN_REVIEW : on
    PRE_DEMOLITION_SURVEY ||--o{ COMPONENT_INVENTORY_ITEM : records
    COMPONENT_INVENTORY_ITEM ||--o{ COMPONENT_EVIDENCE : "supported by"
    MEDIA_ASSET ||--o{ COMPONENT_EVIDENCE : photograph
    PREDICTION |o--o{ COMPONENT_EVIDENCE : detection
    HUMAN_REVIEW |o--o{ COMPONENT_EVIDENCE : decision
```

<sub>Simplified. Every table above also belongs to an organisation, which is left out for readability. Job, execution, session, invitation, audit and throttling tables are omitted. An inspection has exactly one subject: a survey or a load. A media asset has exactly one owner: an inspection or, for documents, a load. An <code>added</code> review has no prediction.</sub>

<br>

---

## Security and trust

The measures below are implemented in the codebase. CORE makes **no claim of regulatory compliance**, and it has not been through an external security review.

| Area | Approach |
|---|---|
| **Sessions** | A 256-bit random token in an `HttpOnly`, `SameSite=Lax` cookie, which is `Secure` and `__Host-`-prefixed outside local and test. Only its SHA-256 is stored. Sessions have idle (12 h) and absolute (7 days) expiry, checked on every request, and a new session is issued on sign-in. |
| **Passwords** | Argon2id. Sign-in failures look the same whatever the cause. Self-registration is gated by `PUBLIC_REGISTRATION_ENABLED` (default `false`; [D-047](DECISIONS.md)) and creates a new organisation; joining existing organisations remains invitation-only, and operators can still provision organisations via CLI. |
| **Throttling** | Sign-in attempts are counted per account and per IP in PostgreSQL before the password is checked. Over the limit, the answer is `429` with `Retry-After`. |
| **CSRF** | An `X-CSRF-Token` header is required on every state-changing request, and it is bound to the session token. |
| **Authorisation** | Membership roles are `org_admin`, `project_manager`, `operator`, `reviewer` and `viewer`, checked against a permission matrix. Roles are read on every request, so revocations apply immediately. |
| **Tenant isolation** | Forced RLS plus composite tenant keys, as above. An id from another organisation is `404` in a path and `422` in a body. |
| **Invitations** | The token travels only in the URL fragment of the invitation e-mail. A row-level policy reveals exactly one invitation to its token. An invitation can never take over an existing account. |
| **Media access** | Short-lived presigned URLs: 15 minutes for upload and 10 minutes for download by default. Storage keys and bucket names are never returned, originals are write-once, and GPS is never returned. |
| **Integrity** | SHA-256 verification of every upload and rendition, idempotency keys, append-only records, database-enforced state machines, and fenced background jobs. |
| **Errors and logs** | RFC 9457 problem details, and JSON logs with request ids. |

<br>

---

## Tech stack

Versions are the ranges declared in the project manifests and Compose file.

| Layer | Technology |
|---|---|
| **Frontend** | React 19 · TypeScript 6 · Vite 8 · React Router 8 · TanStack Query 5 · openapi-fetch with types from openapi-typescript · React Hook Form 7 with Zod 4 · lucide-react icons |
| **Overview scene** | Three.js · GSAP · Lenis, used only by the animated `/overview` landing page |
| **Backend** | Python 3.14 · FastAPI 0.165 · Uvicorn · Pydantic 2 and pydantic-settings · SQLAlchemy 2.1 (async) with asyncpg · Alembic · structlog · argon2-cffi |
| **Media** | boto3 (S3 API and presigning) · Pillow · pillow-heif for HEIC. Its wheels are GPLv2, a licence question that is still open ([D-026](DECISIONS.md)) |
| **Database and storage** | PostgreSQL 18.7 · SeaweedFS 4.56 (S3-compatible) |
| **Background work** | A PostgreSQL-backed job queue and a worker process; no external broker |
| **Testing and tooling** | pytest with pytest-asyncio · Ruff · mypy · Vitest · Testing Library · MSW · jsdom · ESLint · Prettier · Playwright (two browser journeys, run by hand) |
| **Infrastructure** | Docker Compose for local services · GitHub Actions (`backend`, `frontend`) · uv and pnpm |

<br>

---

## Repository structure

```text
CORE/
├── backend/             FastAPI service and background worker
│   └── app/
│       ├── api/         HTTP routes (/api/v1) and health checks
│       ├── core/        config, database, tenancy, security, storage, errors, audit, idempotency
│       ├── modules/     identity · places · loads · inspections · media · jobs
│       │                inference · reviews · inventory · lifecycle state machines
│       ├── worker/      job loop and handlers
│       └── admin/       bootstrap, create_organization, OpenAPI export
├── frontend/            React SPA
│   ├── src/app/         shell, routes, navigation, appearance
│   ├── src/features/    sites, projects, surveys, loads, inspections, media,
│   │                    review, inventory, members, dashboard, overview
│   └── e2e/             Playwright journeys (disposable environment only)
├── database/            Alembic configuration and migrations 0001–0007
├── infrastructure/      Docker Compose, .env.example, environment checks, S3 init
├── contracts/           versioned application ↔ inference contract (draft)
├── docs/
│   ├── 01-product/      product notes
│   ├── 02-architecture/ system, data flow, database, auth, storage, API contracts, deployment
│   ├── 03-ai-and-data/  AI, datasets and inference-service design
│   ├── 04-development/  setup, guidelines, testing strategy, troubleshooting
│   └── phase-reports/   completion reports
├── ml/                  models and training
├── datasets/            dataset definitions
├── scripts/ai/          AI tooling
└── tests/               cross-cutting contract and end-to-end material
```

<br>

---

## Local development

> [!NOTE]
> This is a **local development** setup only. There is no staging or production deployment yet; the first staging environment is planned for Phase 3. See [`DEPLOYMENT.md`](docs/02-architecture/DEPLOYMENT.md).

**Prerequisites:**
- Git;
- Docker Desktop (Compose v2) or OrbStack;
- [uv](https://docs.astral.sh/uv/), with Python 3.14;
- Node.js 24 and pnpm 12, through corepack.

The full guide, including Windows, is [`LOCAL_SETUP.md`](docs/04-development/LOCAL_SETUP.md).

**1 · Clone and configure**

```bash
git clone https://github.com/anikabin-lang/CORE.git
cd CORE
cp infrastructure/.env.example infrastructure/.env
```

Fill in the blank values in `infrastructure/.env` with local-only random strings. The file is git-ignored; never commit it.

**2 · Start the infrastructure**

```bash
sh infrastructure/scripts/check-local-env.sh
```

This starts PostgreSQL and SeaweedFS, creates the bucket and its CORS rules, and runs the environment and S3 compatibility checks. To manage the stack directly, use `docker compose -f infrastructure/docker-compose.yml up -d postgres s3`.

**3 · Database and backend**

```bash
cd backend
uv sync
uv run python -m app.admin.bootstrap                     # roles and schema; safe to re-run
uv run alembic -c ../database/alembic.ini upgrade head   # migrations
uv run python -m app                                     # API on http://127.0.0.1:8000
```

**4 · Worker** (in a second terminal, from `backend/`)

```bash
uv run python -m app.worker
```

The worker runs upload expiry, image renditions and (mock) inference. Without it, images stay `queued`.

**5 · Frontend** (from `frontend/`)

```bash
corepack enable
pnpm install
pnpm dev                                                 # http://localhost:5173, proxies /api to :8000
```

**6 · First organisation** (from `backend/`)

```bash
uv run python -m app.admin.create_organization --name "Demo Recovery" --slug demo-recovery \
  --kind recovery_facility --admin-email admin@example.test --admin-name "Demo Admin"
```

Locally, the invitation e-mail is printed to the console. Open its link to set the admin's password, then sign in.

| Address | What |
|---|---|
| http://localhost:5173 | Web app |
| http://127.0.0.1:8000/api/v1/docs | Interactive API documentation |
| http://127.0.0.1:8000/api/v1/openapi.json | OpenAPI schema |
| http://127.0.0.1:8000/healthz | Liveness: `{"status":"ok"}` |
| http://127.0.0.1:8000/readyz | Readiness: `503` if the database role could bypass RLS |

<br>

---

## Testing and quality

**Backend** (from `backend/`):

```bash
uv run ruff check .            # lint
uv run ruff format --check .   # formatting
uv run mypy                    # type checking
uv run pytest tests/unit       # unit tests
uv run pytest                  # everything, including integration tests
```

Integration tests run against PostgreSQL and SeaweedFS from the Compose stack. They use a separate database, `core_test`, which they drop and recreate, and a bucket whose name ends in `-test`. They never touch the development database. Without the services they are skipped locally, while CI requires them.

**Frontend** (from `frontend/`):

```bash
pnpm typecheck      # tsc
pnpm lint           # ESLint
pnpm format:check   # Prettier
pnpm test           # Vitest, Testing Library and MSW
pnpm build          # production build
```

**Browser journeys.** `pnpm e2e` runs two Playwright journeys, one per workflow, against a real API and worker. They write data, so they refuse to start without `CORE_E2E_DISPOSABLE=yes` and must run against a disposable `*_test` database. The steps are in [`frontend/e2e/README.md`](frontend/e2e/README.md). They are not part of CI yet.

**Continuous integration.** Each workflow runs on pushes to `main` and on pull requests that touch its paths.

| Workflow | Checks |
|---|---|
| [`backend`](.github/workflows/backend.yml) | Locked install; Ruff lint and format; mypy; an OpenAPI drift check against `frontend/openapi.json`; unit tests; then integration suites for migrations and bootstrap, RLS and domain, jobs and worker, media, inference and inventory, using real PostgreSQL and SeaweedFS services. |
| [`frontend`](.github/workflows/frontend.yml) | Frozen install; typecheck; lint; format check; Vitest; production build. |

See [`TESTING_STRATEGY.md`](docs/04-development/TESTING_STRATEGY.md) for what each layer is expected to prove.

<br>

---

## Status and roadmap

The detailed, current picture is in [`STATUS.md`](STATUS.md), and the full plan is in [`ROADMAP.md`](ROADMAP.md).

<table>
<tr>
<th width="34%">Implemented</th>
<th width="33%">In progress</th>
<th width="33%">Planned</th>
</tr>
<tr>
<td valign="top">

- Local infrastructure and checks
- Backend skeleton and CI
- Identity, roles and forced RLS
- Authentication, sessions, CSRF, permissions, invitations, public registration (`D-047`)
- Sites, projects, incoming loads, weighbridge records, After-demolition inspections
- PostgreSQL job queue and worker (`FFmpeg` video frame extraction + inference chunks)
- Media upload (photos & MP4/MOV video), verification, expiry, renditions
- Real incoming-load segmentation (`core-seg-e2-seed123-repro v1.0`, `1.0-draft.2`) & mock fallback
- AI Inspection Results Workbench, segmentation overlays, and human review
- Bilingual English (`EN`) & Hindi (`हिन्दी`) workspace + accessibility & performance optimisation

</td>
<td valign="top">

- **Phase 2 hardening:** field calibration and `1.0` inference contract freeze with Anika; CI Playwright E2E gate; containerised deployment definitions (`Dockerfile*`).

</td>
<td valign="top">

- **Phase 3:** material passport v0; basic reporting (tonnage by material, review rates); hosted staging deployment.
- **Phase 4+ / Deferred:** Before-demolition building surveys & reusable component AI/inventory (`D-048`), cross-organisation links, demolition events, processing batches, recovered output lots, laboratory tests, dispatch, buyer acceptance, weighbridge integrations.

</td>
</tr>
</table>

Real AI integration, the final shared inference contract, the remaining UI work and pilot readiness are **separate milestones**. Finishing one does not imply the others. The first pilot jurisdiction is Delhi-NCR, India ([D-014](DECISIONS.md)).

<br>

---

## Documentation

| Topic | Document |
|---|---|
| Product context, users, principles, glossary | [`CONTEXT.md`](CONTEXT.md) |
| Where the project is now | [`STATUS.md`](STATUS.md) |
| Phases and exit checks | [`ROADMAP.md`](ROADMAP.md) |
| Architecture decision log | [`DECISIONS.md`](DECISIONS.md) |
| System architecture | [`SYSTEM_ARCHITECTURE.md`](docs/02-architecture/SYSTEM_ARCHITECTURE.md) |
| Data flow and state machines | [`DATA_FLOW.md`](docs/02-architecture/DATA_FLOW.md) |
| Database design | [`DATABASE.md`](docs/02-architecture/DATABASE.md) |
| Authentication and access control | [`AUTH_AND_ACCESS_CONTROL.md`](docs/02-architecture/AUTH_AND_ACCESS_CONTROL.md) |
| Files and media | [`FILE_STORAGE_AND_MEDIA.md`](docs/02-architecture/FILE_STORAGE_AND_MEDIA.md) |
| API and inference contracts | [`API_CONTRACTS.md`](docs/02-architecture/API_CONTRACTS.md) · [`contracts/`](contracts/README.md) |
| Deployment | [`DEPLOYMENT.md`](docs/02-architecture/DEPLOYMENT.md) |
| AI and data | [`docs/03-ai-and-data/`](docs/03-ai-and-data/README.md) |
| Local setup | [`LOCAL_SETUP.md`](docs/04-development/LOCAL_SETUP.md) |
| Backend and frontend guidelines | [`BACKEND_GUIDELINES.md`](docs/04-development/BACKEND_GUIDELINES.md) · [`FRONTEND_GUIDELINES.md`](docs/04-development/FRONTEND_GUIDELINES.md) |
| Testing | [`TESTING_STRATEGY.md`](docs/04-development/TESTING_STRATEGY.md) |
| Troubleshooting | [`TROUBLESHOOTING.md`](docs/04-development/TROUBLESHOOTING.md) |
| Backend and frontend READMEs | [`backend/README.md`](backend/README.md) · [`frontend/README.md`](frontend/README.md) |
| Rules for AI coding agents | [`AGENTS.md`](AGENTS.md) · [`CLAUDE.md`](CLAUDE.md) |

<br>

<p align="center">
  <sub><b>CORE</b> · Construction Material Intelligence and Recovery<br>Every value says where it came from.</sub>
</p>
