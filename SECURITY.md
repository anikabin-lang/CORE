# Security

CORE handles photographs and records for construction and recovery organisations, so tenant
isolation and authentication are built into the database and the API, not left to the UI.

## What is enforced, and where

| Control | Where | Checked by |
|---|---|---|
| Every row belongs to an organisation and is protected by PostgreSQL **row-level security** | `database/migrations`, `backend/app/core/tenancy.py` | `backend/tests/integration` (queries run as the restricted `core_app` role) |
| The API role is not a superuser, has no `BYPASSRLS` and owns no tables; `/readyz` fails if that drifts | `backend/app/api/health.py` | readiness tests |
| Passwords hashed with **Argon2id** (cost floors enforced outside tests) | `backend/app/core/security.py` | `tests/unit/test_security.py` |
| Server-side sessions in `HttpOnly`, `SameSite=Lax`, `Secure` (hosted) cookies; idle and absolute timeouts | `backend/app/modules/identity` | identity integration tests |
| **CSRF token** required for every unsafe method on every route | `backend/app/api/deps.py` | `tests/integration` auth tests |
| Login and registration **rate limits** per account, per e-mail and per IP | `backend/app/modules/identity` | `test_registration.py` |
| Role checks (admin, member, viewer) on every organisation route | `backend/app/modules/identity/permissions.py` | `tests/unit/test_permissions.py` |
| **Security headers** on every API response (CSP, `nosniff`, frame denial, referrer and permissions policies, HSTS when hosted) | `backend/app/core/security_headers.py` | `tests/unit/test_security_headers.py` |
| Same headers and a script-free CSP on the static site | `frontend/vercel.json`, `frontend/netlify.toml` | deployment check in `docs/04-development/DEPLOYMENT_CHECKLIST.md` |
| Uploads are validated by content (type, size, decoded image), re-encoded, and stored in a private bucket; photos are served by short-lived signed URLs | `backend/app/modules/media` | `tests/unit/test_media.py`, `test_renditions.py` |
| Predictions are write-once; human reviews are separate, append-only rows | `backend/app/modules/reviews` | review integration tests |
| The AI service accepts no file paths and no free-form URLs, only signed storage URLs from an allow-list, with no redirects | `ml/serving` | `ml/tests/test_serving.py` |
| No credentials in the repository: `.env*` is ignored, only `.env.example` files are committed, and CI scans every push for secrets | `.gitignore`, `.github/workflows/security.yml` | CI |
| Dependencies are locked (`uv.lock`, `pnpm-lock.yaml`) and audited in CI | `.github/workflows/security.yml` | CI |
| Static analysis of the Python and TypeScript code on every push and weekly | `.github/workflows/codeql.yml` | CI |
| Lint rules that flag insecure code (`ruff` rule set `S`) are enforced | `backend/pyproject.toml` | CI |
| A published contact and policy for reporting vulnerabilities | `frontend/public/.well-known/security.txt` | served at `/.well-known/security.txt` |

## Known limits

- Hosted e-mail is not wired up: invitations answer `503 email_unavailable` outside local development.
- Public self-registration is off unless `PUBLIC_REGISTRATION_ENABLED=true`.
- There is no malware scanning of uploaded files beyond decoding and re-encoding them as images.
- Rate-limit counters live in PostgreSQL, which is fine for one region and a small team, not for a large public service.

## Reporting a problem

Open a private security advisory on the GitHub repository. Please do not open a public issue for a
vulnerability.
