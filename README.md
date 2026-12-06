# CORE: material intelligence for construction and demolition waste

**Track: Smarter Cities & Civic Infrastructure (waste management)**

**Live app: <LIVE_APP_URL>** (register to get your own organisation; the first load after a quiet spell can take a few seconds while the server wakes up)

Every day, demolition sites send loads of debris to recovery facilities. Each load is judged by eye, and the
record is a weighbridge slip or a spreadsheet row. That record has to answer three questions:

1. *What was actually in this load?*
2. *What did the site declare, and what did the weighbridge measure?*
3. *Who looked at it, and what did they decide?*

**CORE answers all three from photographs and video of the load**, and keeps what the AI suggested and what a
person decided as two separate records.

> **CORE doesn't just store loads. It keeps the evidence.** Every load carries its declared origin, its measured
> weights, its photographs, the model's suggestion and the human review, and none of them can overwrite another.

**No external AI API is used.** Segmentation runs in our own inference service (`ml/serving`): a frozen DINOv2
backbone with a small trained head. The head (14 KB) is committed in [`ml/model/`](ml/model/core-seg-e2-seed123-repro-v1.0/);
the backbone is fetched from its pinned revision and verified by SHA-256. Every result the app shows comes from that
model, and the app contains no simulated output.

---

## Who it's for

CORE is for the operator of a construction and demolition (C&D) recovery facility, the contractor who delivers
loads to it, and the city official who has to show that waste was handled properly. They have a weighbridge and a
phone camera, and no data team.

**The problem in one line:** a facility that cannot see what is in each load accepts contaminated material, loses
valuable material, and cannot prove what happened.

## How it decides

CORE decides what to do from the situation in front of it:

| Situation | What CORE decides |
|---|---|
| A load arrives with a declared origin and a weighbridge figure | Stores them **apart**, so a declared number is never shown as a measured one. |
| A weight is wrong | Records a **correction as a new record**. The original stays. |
| A photograph or video is uploaded | Validates it by content (type, size, decoded image), re-encodes it, stores it privately, and extracts representative frames from video with FFmpeg. |
| A large photograph is uploaded | Sends it **straight to storage in parts** with a signed URL. The API never proxies the bytes. |
| A model run finishes | Writes the prediction **once**. It is never edited. |
| A person reviews a suggestion | Saves accept, correct, reject or uncertain as a **separate review record**, so the AI's answer and the human decision are both visible. |
| The model service is unreachable | Retries the job, then fails the run with a clear error. It **never invents a result**. |
| Before-demolition work is requested | Refuses it (HTTP 422). The active scope is after-demolition loads (D-048). |
| Someone asks for another organisation's record | Hides it. The database enforces this with row-level security, not only the interface. |

## Limits

- The model recognises concrete, soil and fines, timber, plastics, ferrous metal, textile and gypsum plasterboard. It has **no class for brick, glass or stone**.
- It is a **research baseline**, evaluated on a small validation set. Its output carries **no confidence value** because the scores are not calibrated, and no accuracy figure is claimed.
- Composition is a share of **visible** material. Mass, volume and market value are not estimated, because photographs cannot support those numbers.
- CORE suggests; a person decides. It is not a compliance or certification tool.
- Hosted e-mail for invitations is not configured, and there is no e-mail verification yet. Self-registration creates a new organisation instead.
- Accessibility is checked by axe in a real browser, not by a screen reader.
- Pre-demolition surveys and component inventory stay in the data model and in historical records, but the interface and API focus on after-demolition loads.

---

## Contents

- [Who it's for](#whos-it-for) · [How it decides](#how-it-decides) · [Limits](#limits)
- [What it does](#what-it-does)
- [Architecture](#architecture)
- [How a load is inspected](#how-a-load-is-inspected)
- [How the AI result is reviewed](#how-the-ai-result-is-reviewed)
- [Sign-in and organisations](#sign-in-and-organisations)
- [Security](#security) · [Accessibility](#accessibility) · [Efficiency](#efficiency) · [Testing](#testing)
- [Project layout](#project-layout) · [Run locally](#run-locally) · [Deploy](#deploy)

---

## What it does

1. **Sign up and get an organisation.** Self-registration creates an organisation and an administrator. Members are invited with roles (admin, member, viewer).
2. **Record the load.** Declared origin and measured weighbridge figures, with corrections as new records.
3. **Inspect it.** A guided flow takes photographs or a video of the load.
4. **Run the AI.** A model run returns material regions and a composition as a share of visible material.
5. **Review.** A person accepts, corrects, rejects or marks each suggestion uncertain.
6. **See the picture.** A dashboard summarises loads and material composition. The interface is in English and Hindi.

## Architecture

```mermaid
flowchart LR
    Browser["React 19 + TypeScript<br/>(Vite static site)"] -->|"same-origin /api"| API["FastAPI modular monolith"]
    API --> DB[("PostgreSQL 18<br/>row-level security")]
    API --> S3[("S3-compatible bucket<br/>private, signed URLs")]
    API --> Q["Job queue + worker<br/>(media, video frames, inference)"]
    Q -->|"signed photo URLs"| AI["Inference service<br/>(DINOv2 + trained head)"]
```

- `backend/`: FastAPI, SQLAlchemy 2 (async), and a worker for media processing and model runs.
- `database/`: Alembic migrations, including the row-level security policies.
- `frontend/`: React 19, TanStack Query, React Router, with API types generated from the OpenAPI schema.
- `contracts/inference/v1`: the versioned contract between the app and any inference service. The app depends only on this.
- `ml/`: the inference module and the service, with the trained 14 KB head in `ml/model/`. No datasets and no backbone weights are stored in this repository.

## How a load is inspected

```mermaid
flowchart LR
    U["Photos or video"] --> V["Validate by content<br/>type · size · decoded image"]
    V --> R["Re-encode<br/>private bucket"]
    R --> F["Video: FFmpeg<br/>representative frames"]
    R --> M["Model run<br/>(signed URLs only)"]
    F --> M
    M --> P["Prediction<br/>written once"]
    P --> H["Human review<br/>separate record"]
```

The inference service accepts no file paths and no free-form URLs. It takes only signed storage URLs from an
allow-list and follows no redirects.

## How the AI result is reviewed

A prediction is never edited. A person opens the photograph, sees the suggested regions, and accepts, corrects,
rejects or marks each one uncertain. Each decision is a new review row with the reviewer and the time. The load
shows both the model's answer and the human decision, so an auditor can always tell which is which.

## Sign-in and organisations

- Registration creates an organisation and its first administrator; further members join by invitation with a role.
- Sessions are server-side, in `HttpOnly`, `SameSite=Lax` cookies (`Secure` when hosted), with idle and absolute timeouts.
- Every request is scoped to one organisation. The API connects as a restricted database role that has no `BYPASSRLS`.
- After sign-in the user lands on the organisation dashboard.

---

## Security

```mermaid
flowchart LR
    R["Request"] --> H["HTTPS + HSTS<br/>strict CSP · nosniff"]
    H --> S["Session cookie<br/>+ CSRF token on writes"]
    S --> L["Rate limits<br/>per account · e-mail · IP"]
    L --> P["Role check<br/>admin · member · viewer"]
    P --> D["PostgreSQL<br/>row-level security"]
```

- **Tenant isolation in the database.** Every row belongs to an organisation and is protected by PostgreSQL row-level security. The API role is not a superuser, owns no tables, and `/readyz` fails if that drifts.
- **Passwords** are hashed with Argon2id. Sign-in cost is deliberate.
- **CSRF token** is required for every unsafe method on every route. Login and registration are rate limited per account, per e-mail and per IP.
- **Browser hardening:** strict CSP, `nosniff`, frame denial, referrer and permissions policies, and HSTS when hosted, on every API response and on the static site (`frontend/vercel.json`, `frontend/netlify.toml`).
- **Uploads** are validated by content, re-encoded, and kept in a private bucket. Photographs are served by short-lived signed URLs.
- **The AI service** accepts only signed storage URLs from an allow-list, with no redirects.
- **No secrets in the repository.** `.env*` is ignored, only `.env.example` files are committed, and CI scans every push for secrets.
- **Supply chain:** dependencies are locked (`uv.lock`, `pnpm-lock.yaml`) and audited in CI; CodeQL scans the Python and TypeScript on every push and weekly; `ruff`'s security rules (`S`) are enforced.
- **Disclosure:** `/.well-known/security.txt` and [`SECURITY.md`](SECURITY.md).

## Accessibility

- Semantic landmarks, a **skip link that is the first tab stop** and moves focus into `<main>`, one `h1` per view, and a real `<label>` on every field.
- **Automated in a real browser:** axe-core with the WCAG 2.0 to 2.2 A and AA rules plus best practices runs on the sign-in, register and not-found pages in English and Hindi, and on every workspace section, with 0 violations including colour contrast.
- **Keyboard-only use is tested:** the first 25 tab stops on the workspace each show a visible focus style.
- **Hindi UI toggle** (`EN` / `हिन्दी`): `<html lang>` follows the language, including on first paint.
- Light and dark themes, status badges that carry words and not only colour, errors with `role="alert"`, and reduced-motion support.
- Details and limits: [`docs/04-development/ACCESSIBILITY.md`](docs/04-development/ACCESSIBILITY.md). No screen-reader test has been run yet.

## Efficiency

Measured on a developer laptop while other software was running, so treat the figures as upper bounds.

- **Small first load:** 153 kB gzip in total (JavaScript and CSS). Every other screen is a lazy route, most between 1 and 9 kB gzip.
- **Hindi strings** (24 kB gzip) load only when Hindi is chosen.
- **Static assets** are content-hashed and served with `immutable` caching.
- **API responses** are gzipped for bodies over 1 KiB.
- **Uploads never pass through the API:** photographs go straight to storage with a signed URL, in parts for large files.
- **Heavy work is off the request path:** renditions, video frames and model runs run in a worker.

### Measured performance

Measured on one laptop (AMD Ryzen 5 5600H, 12 threads, 15 GB RAM, Windows 11) with other software running, against the
production build served by `vite preview` and a local API, database and storage. Treat the figures as indicative.

| Measure | Result |
|---|---|
| First load of the app shell | 153 kB gzip (JavaScript and CSS) |
| Lighthouse, mobile profile, median of 3 runs: sign-in page | performance 99 (range 88 to 100), accessibility 100, best practices 96, SEO 100 |
| Lighthouse, register page | performance 87 (86 to 99), accessibility 100, best practices 96, SEO 100 |
| Lighthouse, signed-in dashboard | performance 59 (58 to 67), accessibility 100, best practices 100, SEO 100. Slower: its charts animate in and lay out under 4x CPU throttling (total blocking time about 3.7 s). Not yet optimised |
| API, 100 sequential requests each, after warm-up | median 31 to 49 ms and 95th percentile 53 to 70 ms for `/auth/me`, the organisation and the lists of loads, inspections, model runs, sites and projects. `/healthz`: 3.5 ms median |
| Model, one 960 x 720 photograph on CPU (15 runs) | median 0.92 s, 95th percentile 1.16 s |
| Model service start | 20 s with the files cached, 133 s on the first cold start (loading PyTorch and the 88 MB backbone from disk) |
| Upload, analysis and review of a load, in a browser (end to end) | 15 to 29 s for one to three photographs, including upload and image processing |

The best-practices score of 96 on the public pages is one console line: the browser logs the expected 401 when the
app asks `/auth/me` before anyone has signed in.

## Testing

```bash
cd backend  && uv run pytest --cov=app        # 763 tests, 94% line coverage of app/ (CI fails below 90%)
cd frontend && pnpm test:coverage             # 162 tests; 82% statements, 72% branches, 83% functions, 84% lines (CI fails below 75/66/78/77)
cd frontend && pnpm e2e                       # Playwright in real Chrome + axe audit (WCAG 2.2 AA + best practice); needs a disposable stack
cd backend  && uv run ruff check . && uv run mypy app   # lint (security rules, complexity limit 10) and types
cd frontend && pnpm lint && pnpm typecheck    # eslint, prettier, strict TypeScript
```

What is covered:
- **Backend:** 763 tests, 267 unit and the rest integration against a real PostgreSQL 18 and S3. Row-level security is tested by running queries as the restricted `core_app` role.
- **Audit rules:** predictions are write-once, reviews are separate rows, corrections are new records, and another organisation's record is hidden.
- **Security:** sessions, CSRF, rate limits, roles, security headers, upload validation.
- **Browser:** the load → inspection → review → accepted journey, the refusal of before-demolition work, a photograph segmented by the real model, and 12 accessibility tests. In all, 27 browser tests (25 run in the last full run; 2 need a second organisation and a viewer account), against a real API, worker, database, storage and model service.
- **AI code:** tests for the inference service (19, all passing in the last run), its input restrictions and the evaluation helpers (run locally; they need `torch`).
- More detail: [`docs/04-development/TESTING.md`](docs/04-development/TESTING.md).

---

## Project layout

```
backend/          FastAPI app, worker, tests
database/         Alembic migrations and row-level security policies
frontend/         React app, Playwright tests, static-host config
contracts/        Versioned inference contract (inference/v1)
ml/               Inference module and service, with the trained head (no datasets, no backbone)
infrastructure/   Docker Compose for PostgreSQL and S3, bucket setup
docs/             Architecture, development and AI/data documents
deploy/space/     One container: PostgreSQL, API, worker and model service (Hugging Face Space)
```

Product context: [`CONTEXT.md`](CONTEXT.md) · Decisions: [`DECISIONS.md`](DECISIONS.md) · Status: [`STATUS.md`](STATUS.md)

## Run locally

```bash
cp infrastructure/.env.example infrastructure/.env      # fill in the blank passwords and keys
docker compose -f infrastructure/docker-compose.yml up -d postgres s3 s3-init

cd backend
uv sync
uv run python -m app.admin.bootstrap
uv run alembic -c ../database/alembic.ini upgrade head
uv run python -m app                                    # http://127.0.0.1:8000/api/v1/docs
uv run python -m app.worker                             # in a second terminal

# the model service (in a third terminal; Python 3.14, CPU PyTorch, see ml/serving/requirements.txt)
cd ../ml && CORE_DATA_ROOT=/some/folder/outside/the/repo python -m serving   # fetches the 88 MB backbone once

cd ../frontend
corepack enable && pnpm install --frozen-lockfile
pnpm dev                                                # http://localhost:5173
```

Local setup on Windows and macOS: [`docs/04-development/LOCAL_SETUP.md`](docs/04-development/LOCAL_SETUP.md).
Browser tests need a disposable stack: [`frontend/e2e/README.md`](frontend/e2e/README.md).

## Deploy

The static site deploys to Vercel (`frontend/vercel.json`) or Netlify (`frontend/netlify.toml`), and the API
to a Hugging Face Space (`deploy/space/`: one container with PostgreSQL 18, the API, the worker and the model
service) with an S3-compatible bucket for photographs. The Space's database is not persistent. The full steps and the post-deploy checks are in
[`docs/04-development/DEPLOYMENT_CHECKLIST.md`](docs/04-development/DEPLOYMENT_CHECKLIST.md).
