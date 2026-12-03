# frontend/

**Owner:** Application workstream (Anika) · **Status:** skeleton (Phase 1.1 Task 10, D-029)

A React 19 + TypeScript 6 + Vite 8 single-page app. Today it has sign-in, organisation switching, the application shell, typed API access and the MOCK DATA marker. The workflow screens (projects, surveys, loads, media upload, inspection viewer, review, inventory) come in Task 11 and later; their navigation entries are placeholders.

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
