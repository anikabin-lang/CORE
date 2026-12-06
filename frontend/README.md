# frontend/

**Owner:** Application workstream (Anika) · **Status:** operational workflows (Phase 1.1 Task 11; skeleton Task 10, D-029)

A React 19 + TypeScript 6 + Vite 8 single-page app. It has sign-in, organisation switching, the application shell, typed API access and the MOCK DATA marker, plus the first workflows (Task 11): sites, projects, buildings, surveys, incoming loads with weighbridge records, inspections, and direct-to-storage media upload. The inspection viewer, prediction review and inventory screens come later; Inventory is still a placeholder.

- Conventions and structure: [`docs/04-development/FRONTEND_GUIDELINES.md`](../docs/04-development/FRONTEND_GUIDELINES.md)
- API it consumes: [`docs/02-architecture/API_CONTRACTS.md`](../docs/02-architecture/API_CONTRACTS.md)
- Decision: D-029 in [`DECISIONS.md`](../DECISIONS.md)

## Run it

Needs Node.js 24+ and pnpm 12 (`corepack enable`, or `npm i -g pnpm@12`).

```bash
cd frontend
pnpm install
pnpm dev            # http://localhost:5173, proxies /api to the backend (VITE_BACKEND_URL, default :8000)
```

Start the backend and sign in with a user of an organisation (see `docs/04-development/LOCAL_SETUP.md`). The browser only ever talks to the dev server, so the session and CSRF cookies are same-origin and no CORS is configured.

## Checks

```bash
pnpm typecheck && pnpm lint && pnpm format:check && pnpm test && pnpm build
```

## API client

`openapi.json` is a snapshot of the backend's OpenAPI document and `src/api/schema.d.ts` is generated from it (never edit by hand). After a backend API change:

```bash
pnpm gen:api        # re-exports the snapshot from the backend, regenerates the types
```

CI fails if the snapshot differs from the real application, or the types from the snapshot.

## How authentication works here

The backend owns it. The session is an HttpOnly cookie the page cannot read. CSRF is the double-submit token from login or `GET /auth/csrf`, held **in memory only** and sent as `X-CSRF-Token` on unsafe requests (refreshed once if the server says `csrf_failed`). Nothing is written to `localStorage` or `sessionStorage`. A `401` on a request that needed a session sends the user to the login page with a notice. Permissions and organisation membership shown in the UI are hints: every request is checked again by the backend.

## Workflows (`D-048`: After-demolition MVP focus)

- **After-demolition (Active MVP):** Guided setup or Sites (recovery facility) → Incoming loads → Weighbridge records and Inspections → Photo & MP4/MOV video uploads → Real AI material segmentation (`core-seg-e2-seed123-repro v1.0`) & Human review. A load shows its **declared** origin and its **measured** weights in separate sections; weighbridge records are never edited (a correction adds a record and the old one stays as history).
- **Pre-demolition (Deferred from MVP, Historical access preserved):** Building surveys and inventory routes (`/buildings/:id`, `/surveys/:id`, `/inventory`) remain readable for historical records; creating new surveys, pre-demolition inspections, or `pre_demolition` model runs is disabled in the UI and rejected by the API (`HTTP 422`).

Detail routes are flat (`/orgs/:orgId/loads/:id`, ...); breadcrumbs come from the parent ids each record carries. Sites and buildings have no update endpoint, so they are create and view only.

**Permissions and states.** `src/lib/permissions.ts` mirrors the backend's role matrix and `src/lib/lifecycle.ts` its state machines. They decide which controls to _show_; the backend still decides every request, and a `409` or `403` is displayed where the action was taken.

**Server state.** Every query key starts `["org", orgId, ...]` (`orgKey`). Lists use cursor pages with "Load more". Mutations invalidate the affected resources (creating an inspection also refreshes its survey or load, whose status the server may advance). The page content is keyed by the organisation, so switching drops forms and aborts transfers of the old one; the switcher keeps only the section (never a record id).

## Media upload

`src/features/media/`. The API is asked for instructions (`POST /media/upload-intents` with an `Idempotency-Key`); bytes go **straight to the signed URLs**, never through the API.

- Single `PUT` with exactly the returned headers, or multipart with each part sliced to its signed length (no ETags are sent). Progress per file comes from XHR (`fetch` has none), without cookies or the CSRF header.
- `complete` needs the file's SHA-256 (`crypto.subtle`, which browsers only offer in a **secure context**: HTTPS or `localhost`). Over plain HTTP on a LAN the uploader says so instead of failing obscurely.
- Expired links are refreshed by replaying the same key and the same stored body, which signs fresh URLs for the same assets; only unfinished parts are re-sent. A retry after a lost connection does the same. `412` on a retried `PUT` means the bytes are already stored. A closed window or an `expired` asset cannot be retried: uploading again is a new, explicit request with a new key.
- States shown come from the API: pending, processing (uploaded, rendition queued), ready, failed (`rejected` or processing failed) and expired/cancelled. Originals are never altered or recompressed; signed URLs, bucket and keys are never shown or logged.
- Inspections take images (JPEG, PNG, WebP, HEIC); loads take documents (PDF or a photographed page). Video is not offered. A file's type falls back to its extension because browsers often leave HEIC's empty.

## Tests

`src/test/ops.ts` is a small in-memory stand-in for the operational API (organisation-scoped, with the real lifecycle tables); the upload tests use an injectable transport for storage and one test exercises the real XHR transport.
