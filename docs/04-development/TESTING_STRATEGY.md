# Testing Strategy

**Owner:** Application workstream (ML tests are owned by the AI workstream in `ml/tests/`) · **Status:** Phase 0B

## 1. Layers

| Layer | Where | Tools | What |
|---|---|---|---|
| Backend unit | `backend/tests/unit/` | pytest | Services with fakes, permission mapping, schema validation, mock adapter determinism |
| Backend integration | `backend/tests/integration/` | pytest + real Postgres (Compose or CI service) + MinIO | Repositories, migrations, API endpoints through `httpx.AsyncClient`, worker job lifecycle |
| Frontend unit/component | `frontend/src/**/*.test.tsx` | Vitest + Testing Library + MSW | Forms, tables, overlay coordinate maths, review interactions |
| Contract | `tests/contract/` | pytest + jsonschema | `contracts/inference/v1/examples/*` validate against the schemas; backend normalisation accepts every example; OpenAPI snapshot diff |
| End-to-end | `tests/e2e/` | Playwright | Key journeys against the Compose stack with the mock adapter |

The database is never mocked in integration tests. Postgres-specific behaviour (SKIP LOCKED, jsonb, constraints) has to be tested for real.

## 2. Must-have tests (MVP)

- **Tenant isolation:** for each org-scoped resource, a user from org B gets `404` for org A's records, in both list and get.
- **Permissions:** each role × each protected action matches the matrix in `AUTH_AND_ACCESS_CONTROL.md`.
- **Prediction immutability:** no code path updates a `prediction`, and reviews append.
- **Model run lifecycle:** queued → running → succeeded/failed, retry, lease expiry and cancellation.
- **Mock labelling:** mock runs persist `source="mock"`, and the UI renders the badge.
- **Upload flow:** intent → PUT → complete, rejecting wrong type or size or a missing object.
- **Migrations:** `alembic upgrade head` on an empty database, and `downgrade -1` and back up for the latest migration.

## 3. E2E journeys (Phase 2)

1. Log in → create a project → create a load with weighbridge values.
2. Upload two images → run inspection (mock) → see boxes and masks → accept one prediction, correct one, reject one.
3. View load composition (predicted vs reviewed).
4. Issue a material passport (Phase 3) → print view.

## 4. Test data

- Factories (`factory_boy` or simple builder functions) for backend entities.
- Fixture images: a few small, licence-safe images in `tests/fixtures/media/`, under 200 KB each. **No customer media in git.**
- Inference fixtures come only from `contracts/inference/v1/examples/`, shared with the AI workstream.

## 5. CI gates

Every push to `main` runs lint, type-check, unit, integration and contract tests. E2E runs on push once it exists (Phase 2). A red `main` is fixed before new feature work.

## 6. Coverage

No numeric target. Aim for complete coverage of tenancy, permissions, the job lifecycle and contract normalisation, which are the places where silent bugs are expensive.
