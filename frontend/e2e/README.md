# Browser journeys (Playwright)

Two journeys drive the real UI against a real backend:

- **Pre-demolition:** site, project, building, survey and inspection (seeded through the API), then in the browser: upload photographs, run the (mock) model, accept a detection, record an inventory item from it, confirm it.
- **Post-demolition:** a load with declared origin and a weighbridge record (API), then in the browser: inspection, upload, model run, accept a prediction, accept the load.

They **write data**, so they must never run against the development database.

## Disposable environment

1. Create a database whose name ends in `_test`, bootstrapped and migrated (the backend's `tests/testdb.py` helpers refuse any other name), for example `core_e2e_test`.
2. Create a bucket for it with CORS for the frontend origin:
   `S3_BUCKET=core-local-e2e-test S3_CORS_ALLOWED_ORIGINS=http://localhost:4180 uv run infrastructure/s3/init_bucket.py`
3. Run the API and the worker with `POSTGRES_DB=core_e2e_test S3_BUCKET=core-local-e2e-test`, the API on another port (e.g. `--port 8010`).
4. Create an organisation and its admin there: `POSTGRES_DB=core_e2e_test uv run python -m app.admin.create_organization …`, then accept the printed invitation to set the password.
5. Serve a production build that proxies `/api` to that API:
   `pnpm build && VITE_BACKEND_URL=http://localhost:8010 pnpm preview --port 4180`.

## Run

```sh
CORE_E2E_DISPOSABLE=yes E2E_BASE_URL=http://localhost:4180 \
E2E_EMAIL=admin@example.invalid E2E_PASSWORD=… pnpm e2e
```

Without `CORE_E2E_DISPOSABLE=yes` the journeys refuse to start. They use the installed Google Chrome (`E2E_BROWSER_CHANNEL` to change it). The photographs in `fixtures/` are renders of CORE's own procedural 3D scene, not site photographs.
