# Browser tests (Playwright)

Everything runs in a real browser against a real API, worker and object storage. Only the AI is the backend's labelled mock (`source = mock`, shown as **MOCK DATA**).

`journeys.spec.ts` holds the two workflow journeys:

- **Pre-demolition:** site, project, building, survey and inspection (seeded through the API), then in the browser: upload photographs, run the (mock) model, accept a detection, record an inventory item from it, confirm it.
- **Post-demolition:** a load with declared origin and a weighbridge record (API), then in the browser: inspection, upload, model run, accept a prediction, accept the load.

`app.spec.ts` covers the rest:

- the public Overview (the 3D scene reaching `ready`, the chapter rail, scrolling, the footer);
- sign-in failure and success, sign-out, protected pages, and the API refusing a write without a CSRF token;
- every workspace section, and every in-app link on it;
- organisation switching, and another organisation's record staying hidden;
- the empty, loading and error states;
- a viewer's read-only access, in the UI and the API;
- a multipart upload straight to storage;
- desktop, tablet and mobile layouts, with no sideways scrolling.

Every test fails on console errors, uncaught exceptions, failed requests and `5xx` answers. Expected `4xx` answers are part of normal flows and are ignored.

`auth.setup.ts` signs in once per run and saves the sessions in `test-results/.auth/`. Signing in for every test would trip the login throttle (5 attempts per account and 50 per IP every 15 minutes, D-023).

They **write data**, so they must never run against the development database.

## Disposable environment

1. Create a database whose name ends in `_test`, bootstrapped and migrated (the backend's `tests/testdb.py` helpers refuse any other name), for example `core_e2e_test`.
2. Create a bucket for it with CORS for the frontend origin:
   `S3_BUCKET=core-local-e2e-test S3_CORS_ALLOWED_ORIGINS=http://localhost:4180 uv run infrastructure/s3/init_bucket.py`
3. Run the API and the worker with `POSTGRES_DB=core_e2e_test S3_BUCKET=core-local-e2e-test`, the API on another port (e.g. `--port 8010`).
4. Create two organisations with the same admin e-mail, so that switching can be tested: run `POSTGRES_DB=core_e2e_test uv run python -m app.admin.create_organization …` twice and accept both printed invitations. The first acceptance sets the password; accept the second while signed in. Then invite a `viewer` into one of them, from the Members page or `POST /orgs/{org}/invitations`, and accept that invitation too. Locally, invitation e-mails are printed to the API's console.
5. Serve a production build that proxies `/api` to that API:
   `pnpm build && VITE_BACKEND_URL=http://localhost:8010 pnpm preview --port 4180`.

## Run

```sh
CORE_E2E_DISPOSABLE=yes E2E_BASE_URL=http://localhost:4180 \
E2E_EMAIL=admin@example.invalid E2E_PASSWORD=… \
E2E_VIEWER_EMAIL=viewer@example.invalid E2E_VIEWER_PASSWORD=… pnpm e2e
```

The viewer is optional: without it the permission test is skipped. Screenshots of the major pages, states and layouts go to `test-results/screens/`, or to `E2E_SCREENSHOT_DIR`. A failing test keeps its trace in `test-results/`.

Without `CORE_E2E_DISPOSABLE=yes` the tests refuse to start. They use the installed Google Chrome (`E2E_BROWSER_CHANNEL` to change it). The photographs in `fixtures/` are renders of CORE's own procedural 3D scene, not site photographs.

## Real model (opt-in)

`live-model.spec.ts` runs the incoming-load workflow against the real model. Start the inference service
(`python -m serving` from `ml/`), run the API and worker with `INFERENCE_ADAPTER=http`, then add
`E2E_LIVE_MODEL=yes` and run `pnpm e2e live-model.spec.ts`. The other journeys expect the mock adapter.
