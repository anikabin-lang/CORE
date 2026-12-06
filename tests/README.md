# tests/

**Owner:** Application workstream (Anika) · **Status:** placeholder

This folder holds tests that span components. Unit and integration tests sit next to the code (`backend/tests/`, `frontend/src/**/*.test.tsx`). ML tests live in `ml/tests/` (AI workstream).

| Path | Contents |
|---|---|
| `contract/` | Validates `contracts/inference/v1` schemas and examples, and checks that the backend accepts every example |
| `e2e/` | Playwright journeys against the Compose stack (real model service) |
| `fixtures/media/` | Small, licence-safe sample images (< 200 KB each). No customer media. |

Strategy: [`docs/04-development/TESTING_STRATEGY.md`](../docs/04-development/TESTING_STRATEGY.md)
