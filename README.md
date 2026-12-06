# CORE: material intelligence for construction and demolition waste

**PromptWars x Vantix AI · Track: Smarter Cities & Civic Infrastructure · Focus: waste management**

> Every demolition site sends loads of debris to a recovery facility. CORE records what is in each
> load, from photographs and video, so more of it can be recovered instead of landfilled.

## The problem

Construction and demolition (C&D) waste is one of the largest waste streams of a growing city.
Most of it is down-cycled or landfilled, and the reason is rarely a lack of recycling capacity.
At the recovery facility, each incoming load is judged by eye. The record is a weighbridge slip,
a paper note or a spreadsheet row, and nothing links it to what the load actually contained.
Operators cannot tell a clean load of ferrous metal from one mixed with plastics and plasterboard,
so valuable material is lost and contaminated material is accepted.

**Who has this problem:** the operator of a recovery facility, the contractor delivering the load,
and the city official who has to show that waste was handled properly.

## How CORE solves it

For each incoming load, CORE keeps one structured record built the same way every time:

**photographs and video → AI suggestion → a person decides → both are kept side by side.**

1. **Sign up and get an organisation.** Self-registration creates an organisation and an administrator. Members can be invited with roles (admin, member, viewer). Every query is scoped to the organisation.
2. **Record the load.** Declared origin and measured weighbridge figures are stored apart, so a declared number is never shown as a measured one. Corrections are new records, never edits.
3. **Inspect it.** A guided flow takes photographs or a video. The server validates and re-encodes images, extracts representative frames from video with FFmpeg, and stores everything privately with signed URLs.
4. **Run the AI.** A model run sends the photographs to an inference service that returns material regions (concrete, soil and fines, timber, plastics, ferrous metal, textile, gypsum plasterboard) and a composition as a share of visible material.
5. **Review.** A person accepts, corrects, rejects or marks each suggestion uncertain. The model's output is never edited; the review is a separate record, so you can always see what the AI said and what a person decided.
6. **See the picture.** A dashboard summarises loads and material composition. The interface is available in English and Hindi.

## What is real and what is a demo

| Part | State |
|---|---|
| Accounts, organisations, roles, loads, weighbridge records, inspections, photographs, video frames, review | **Real**, on PostgreSQL 18 with row-level security |
| AI segmentation model | **Real.** A frozen DINOv2 backbone with a small trained head, packaged as an inference service (`ml/serving`). It is a research baseline, and its output carries no confidence value because the scores are not calibrated. See [`ml/README.md`](ml/README.md) |
| AI output in the **hosted** demo | Depends on the deployment. When the model service is not attached, a fixed-answer mock adapter is used and every result is labelled **MOCK DATA** in the interface |
| Mass, volume and market value | Not estimated. Photographs cannot support those numbers, so CORE does not invent them |

Nothing in the interface shows mock output as model output, and no accuracy figure is claimed.

## Quality evidence

Every number below was measured on the code in this repository.

| Area | Evidence |
|---|---|
| **Backend tests** | 765 tests (267 unit, the rest integration against a real PostgreSQL 18 and S3), all passing. Line coverage of `app/` is **94 %**; CI fails below 90 % |
| **Frontend tests** | 166 unit and component tests, all passing. Coverage: 82 % statements, 72 % branches, 83 % functions, 84 % lines; CI fails below 75 / 66 / 78 / 77 |
| **Browser tests** | Playwright in real Chrome against a real API, worker, database and storage: the load → inspection → review → accepted journey, the check that before-demolition work is refused (2 tests), and an accessibility audit (11 tests) |
| **Accessibility** | axe-core with the WCAG 2.0 to 2.2 A and AA rules plus best practices, run on the sign-in, register and not-found pages in English and Hindi, and on every workspace section, with 0 violations including colour contrast. One `h1` per view, a skip link that is the first tab stop, visible focus on every stop, a language toggle that updates `<html lang>`. Details and limits: [`docs/04-development/ACCESSIBILITY.md`](docs/04-development/ACCESSIBILITY.md) |
| **Security** | Row-level security, Argon2id, CSRF on every unsafe route, login throttling, strict security headers on every response, signed URLs, no secrets in the repository, secret scanning, dependency audits and CodeQL in CI. See [`SECURITY.md`](SECURITY.md) |
| **Static checks** | `ruff` (including the security rule set and a complexity limit of 10), `mypy`, `eslint`, `prettier`, strict TypeScript, and a generated API client checked against the OpenAPI snapshot in CI |
| **AI code** | 108 tests for the inference service, input restrictions and evaluation helpers (run locally; they need `torch`) |

## Efficiency

Measured on a developer laptop while other software was running, so treat the figures as upper bounds.

| Measure | Result |
|---|---|
| First load of the app shell | 153 kB gzip in total (JavaScript and CSS) |
| Other screens | Loaded on demand: most are 1 to 9 kB gzip, the photo viewer is 15 kB; the Hindi strings (24 kB gzip) load only when Hindi is chosen |
| Static assets | Content-hashed and served with `immutable` caching |
| API responses | gzip for bodies over 1 KiB |
| API latency, local, 40 requests each | `GET /auth/me` 38 ms median; lists of loads, inspections and sites 54 to 61 ms median, 63 to 149 ms at the 95th percentile |
| Sign-in (Argon2id verification) | 235 ms. This cost is deliberate |
| Photograph upload | Straight to storage with a signed URL, in parts for large files; the API never proxies the bytes |

## Architecture

```mermaid
flowchart LR
    Browser["React 19 + TypeScript<br/>(Vite static site)"] -->|"same-origin /api"| API["FastAPI modular monolith"]
    API --> DB[("PostgreSQL 18<br/>row-level security")]
    API --> S3[("S3-compatible bucket<br/>private, signed URLs")]
    API --> Q["Job queue + worker<br/>(media, video frames, inference)"]
    Q -->|"signed photo URLs"| AI["Inference service<br/>(model, or mock adapter)"]
```

- `backend/`: FastAPI, SQLAlchemy 2 (async), a worker for media processing and model runs
- `database/`: Alembic migrations, including the row-level security policies
- `frontend/`: React 19, TanStack Query, React Router, API types generated from the OpenAPI schema
- `contracts/inference/v1`: the versioned contract between the app and any inference service. The app depends only on this
- `ml/`: the inference module and the service. No datasets or weights are stored in this repository

## Run it locally

```bash
cp infrastructure/.env.example infrastructure/.env      # fill in the blank passwords and keys
docker compose -f infrastructure/docker-compose.yml up -d postgres s3 s3-init

cd backend
uv sync
uv run python -m app.admin.bootstrap
uv run alembic -c ../database/alembic.ini upgrade head
uv run python -m app                                    # http://127.0.0.1:8000/api/v1/docs

cd ../frontend
corepack enable && pnpm install --frozen-lockfile
pnpm dev                                                # http://localhost:5173
```

Run the checks:

```bash
cd backend  && uv run pytest --cov=app && uv run ruff check . && uv run mypy app
cd frontend && pnpm test:coverage && pnpm lint && pnpm typecheck
```

Browser tests need a disposable stack: [`frontend/e2e/README.md`](frontend/e2e/README.md).
Hosting the demo: [`docs/04-development/DEPLOYMENT_CHECKLIST.md`](docs/04-development/DEPLOYMENT_CHECKLIST.md).

## Known limits

- The segmentation model has no class for brick, glass or stone, and has only been evaluated on a small research validation set. It suggests; a person decides.
- Hosted e-mail for invitations is not configured; self-registration creates a new organisation instead, and there is no e-mail verification yet.
- Accessibility is checked by axe in a real browser, not by a screen reader. No screen-reader testing has been done yet.
- Pre-demolition surveys and component inventory exist in the data model and historical records are kept, but the interface and API focus on after-demolition loads (decision D-048).

## More

- Product context: [`CONTEXT.md`](CONTEXT.md) · Decisions: [`DECISIONS.md`](DECISIONS.md) · Architecture: [`docs/02-architecture/`](docs/02-architecture)
- Local setup on Windows and macOS: [`docs/04-development/LOCAL_SETUP.md`](docs/04-development/LOCAL_SETUP.md)
