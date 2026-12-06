# Testing

| Layer | Tool | What it covers | Run |
|---|---|---|---|
| Backend unit | pytest | settings, domain rules, permissions, media policy, renditions, inference contract, security headers and compression | `cd backend && uv run pytest tests/unit` |
| Backend integration | pytest + real **PostgreSQL 18** + S3 | migrations, row-level security as the restricted role, auth, sessions, CSRF, role-by-endpoint permissions, cross-organisation `404`s, the job queue and worker, media upload, video frames, inference runs, review, inventory | `cd backend && uv run pytest tests/integration` (needs `infrastructure/.env` and the compose stack) |
| Frontend | Vitest + Testing Library + MSW | each page against a fake backend: loading, empty, error and success states, forms and validation, permissions in the UI, both languages | `cd frontend && pnpm test` |
| Accessibility (unit) | axe-core via `vitest-axe` | WCAG 2.0/2.1 A and AA rules on the sign-in, inventory and not-found pages (colour contrast is left to the browser run, because jsdom has no layout) | included in `pnpm test` |
| Accessibility (browser) | Playwright + `@axe-core/playwright` | WCAG 2.0 to 2.2 A and AA plus best practices, including colour contrast, on every public page in English and Hindi and on every workspace section; one `h1` per view; skip link; visible focus; language toggle | `cd frontend && pnpm exec playwright test accessibility.spec.ts` (disposable stack, see `frontend/e2e/README.md`) |
| Browser journeys | Playwright | sign in, create a load, upload, run, review, correct, in a real browser against a real backend | `cd frontend && pnpm exec playwright test journeys.spec.ts` |
| AI service and model code | pytest | the inference service contract, input restrictions (no paths, allow-listed URLs), result schema, the evaluation and training helpers | `python -m pytest ml/tests` from the repository root (needs `torch`, `transformers`, `jsonschema`, `httpx`; 108 tests pass, three of them reading `datasets/mappings`; not run in CI) |

## Edge cases that are tested on purpose

- A user from organisation A asks for organisation B's load, photo or run: the API answers `404`, and the database also refuses the row.
- A second submission of the same model run with the same `Idempotency-Key` returns the original run; a different payload with the same key is rejected.
- A prediction is never changed after it is written; a correction creates a separate review row.
- A photo that fails the media policy (type, size, decodability) is refused (`tests/unit/test_media.py`).
- Repeated wrong passwords lock the account, even for the right password afterwards, and unknown accounts are throttled the same way (`tests/integration/test_auth.py`).
- Registration is rate limited per IP, answers a duplicate e-mail with a neutral `409`, and rolls back atomically on error (`tests/integration/test_registration.py`).
- The mock and live inference adapters cannot be mixed within one run (`inference_adapter_changed`).
- Every response carries the security headers, and large responses are compressed without losing them (`tests/unit/test_security_headers.py`).

## Coverage

| Suite | Result |
|---|---|
| Frontend (166 tests) | 84 % of lines, 82 % of statements, 72 % of branches, 83 % of functions (`pnpm test:coverage`); the run fails below 77 / 75 / 66 / 78 |
| Backend, full suite (765 tests) | 94 % of lines of `app/` (`uv run pytest --cov=app`); CI fails the combined report below 90 % |
| Backend, unit tests alone (267 tests) | 55 % of statements (`uv run pytest tests/unit --cov=app`) |
| Browser tests | 2 journey tests and 11 accessibility tests, all passing locally |

These figures were measured on this code. The frontend tests are timing-sensitive on a heavily loaded
machine: if workers fail to start, run them with `pnpm exec vitest run --maxWorkers=3`.

## Continuous integration

- `backend.yml`: ruff (lint and format, with a complexity limit of 10), mypy, all pytest suites against a throwaway PostgreSQL 18 and S3, a combined coverage report with a floor, and a Docker image build.
- `frontend.yml`: generated API types match the schema, type-check, lint, tests with a coverage floor, production build.
- `e2e.yml`: the browser journeys and the accessibility audit against PostgreSQL, S3, the API, the worker and a production frontend build.
- `security.yml`: secret scan, Python and Node dependency audits.
- `codeql.yml`: CodeQL static analysis for Python and TypeScript.
