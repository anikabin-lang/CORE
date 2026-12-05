# Authentication and Access Control

**Owner:** Application workstream · **Status:** Phase 1.0 architecture, revised 2026-12-03 (D-011, D-012 proposed)

## 1. Organisation model

- An **Organization** is the tenant. All business data belongs to exactly one organisation.
- A **User** is a global identity (one email). Users get access through **Memberships**.
- A user may belong to several organisations, for example a consultant working for a contractor and a facility. The client has an organisation switcher, and the active organisation is in the URL path (`/api/v1/orgs/{org_id}/…`).
- **Platform admin** (`user.is_platform_admin`) is for internal support only. It is not a membership role, and every platform-admin action is audited.

Cross-organisation **sharing** is **not in the MVP**: for example, a contractor's project feeding a facility's loads, or a buyer viewing a passport. A facility can still record where a load came from, without owning or seeing the sender's records. It uses free-text, `declared` origin fields on its own `incoming_load` (D-018, `DATABASE.md` §4.3). No row ever has a foreign key to another organisation's data. Controlled linking later goes through a `cross_org_link` that the source organisation accepts (`DATABASE.md` §4.7).

## 2. Roles (per membership)

| Role | Intent |
|---|---|
| `org_admin` | Manages the organisation, members, sites and settings; can do everything below |
| `project_manager` | Manages projects and surveys, issues passports, sees reports |
| `operator` | Logs loads and weighbridge records, uploads media, starts inspections |
| `reviewer` | Reviews and corrects AI output; can also do everything an operator can |
| `viewer` | Read-only access to the organisation's data and reports |

## 3. Permission matrix (MVP)

| Action | org_admin | project_manager | reviewer | operator | viewer |
|---|:-:|:-:|:-:|:-:|:-:|
| Manage members and org settings | ✅ | | | | |
| Create/edit sites | ✅ | ✅ | | | |
| Create/edit projects, buildings, surveys | ✅ | ✅ | | | |
| Create/edit loads (incl. origin), weighbridge records | ✅ | ✅ | ✅ | ✅ | |
| Create inspections, upload media, start model runs | ✅ | ✅ | ✅ | ✅ | |
| Submit human reviews | ✅ | ✅ | ✅ | | |
| Create/edit/confirm component inventory items | ✅ | ✅ | ✅ | | |
| Issue / revoke material passports | ✅ | ✅ | | | |
| View everything in the org, reports, audit | ✅ | ✅ | ✅ | ✅ | ✅ |
| Export training data | ✅ | | | | |

Permissions are code constants (`Permission.LOAD_WRITE`, …) mapped to roles in one module. Endpoints declare the permission they need, and they never check role names directly. This lets roles change later without editing every endpoint. Project-level restrictions, where a member only sees some projects, are a future extension.

## 4. Authentication (MVP)

- Email and password. Passwords are hashed with **Argon2id**. Login attempts are rate-limited per IP and per account.
- A successful login creates a server-side session row (`session` table: `id, user_id, created_at, expires_at, last_seen_at, ip, user_agent`). The opaque session ID goes in a cookie: `HttpOnly; Secure; SameSite=Lax; Path=/`.
- **CSRF:** double-submit token (`X-CSRF-Token` header) on POST/PUT/PATCH/DELETE.
- Sessions have a 12-hour idle timeout and a 7-day absolute limit (configurable). Logout deletes the session.
- **Invitations:** an `org_admin` invites by email, which creates a `membership(status=invited)` and a single-use token. Locally, emails go to the console or Mailpit.
- **Implemented in Task 04** (details and the choices the bullets above left open: D-023):
  - endpoints: `GET /api/v1/auth/csrf`, `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`, `POST /api/v1/auth/invitations/accept`; members and invitations under `/api/v1/orgs/{org_id}`;
  - every login failure (wrong password, unknown e-mail, no password yet, disabled account) gets the same `401 invalid_credentials` after exactly one Argon2id verification; throttled attempts get `429` with `Retry-After`;
  - only `org_admin` (`Permission.MEMBERS_MANAGE`) invites, changes roles and revokes members; the last active `org_admin` cannot be demoted or revoked;
  - organisations are created by an operator: `python -m app.admin.create_organization` (no self-service sign-up in Phase 1.1).
- **Phase A2.1 amendment (D-047, Accepted 2026-12-06):**
  - `PUBLIC_REGISTRATION_ENABLED` defaults to `false` in application config (`Settings`), is explicitly enabled via environment variables (`PUBLIC_REGISTRATION_ENABLED=true`) in local development and competition deployment, and can be disabled at any time without a code change by setting `PUBLIC_REGISTRATION_ENABLED=false` (making `POST /api/v1/auth/register` return `404`).
  - `POST /api/v1/auth/register` adds public self-registration (`full_name`, `email`, `password`, `organization_name`, optional `organization_kind` defaulting to `recovery_facility`) executed as `core_app` (`NOBYPASSRLS`) for public evaluation where evaluators have no inbox or pre-issued credentials.
  - Validates input, applies PostgreSQL `auth_throttle` limits (`register_ip`, `register_email`), hashes with Argon2id before opening the transaction, and atomically creates `user`, a new `organization` (with a collision-safe derived slug), active `org_admin` `membership`, `audit_event`, `session` and `auth_event`, returning `201` with `HttpOnly` session and CSRF cookies.
  - Existing accounts and pending invitation placeholders (`password_hash IS NULL`) are never overwritten, logged into or attached (preventing pending-invitation account takeover without the original invitation token); duplicate registrations return HTTP `409` with the neutral message `"Registration could not be completed. If you already have an account, please sign in."` and retain rate limiting. Note that returning `409` rather than `201` can still reveal account existence by status code; a generic `200`/`202` response is incompatible with immediate inbox-free evaluation login.
  - Joining an **existing** organisation remains strictly invitation-only (`D-023`); `app.admin.bootstrap` and `app.admin.create_organization` remain separate CLI tools never run on startup.
  - Email verification, OTP, external OAuth and CAPTCHA are omitted for competition evaluation; production hardening adds `email_verified_at` verification, limits unverified organisations (inviting members, training exports, passports) and keeps `PUBLIC_REGISTRATION_ENABLED=false` unless explicitly enabled with abuse controls.
  - `TRUSTED_PROXY_CIDRS` defaults to empty (trust no forwarded-proxy headers until a hosting provider is selected).
- **Open decisions** (not implemented, not invented): password reset and change (needed before the pilot); what a platform admin may do; whether only `org_admin` may grant `org_admin`; final lockout thresholds; retention of `session`, `auth_event` and `auth_throttle` rows; trusted proxy headers (`TRUSTED_PROXY_CIDRS`) once hosted.
- **Later:** OIDC (Google, Microsoft Entra) through a managed identity provider. Users then authenticate externally, while memberships and roles stay in CORE.

## 5. Enforcement

Tenant isolation has three layers, each of which would stop a cross-tenant leak on its own:

1. **Application.** The API checks membership and permission, and every repository query filters by `organization_id`.
2. **Composite foreign keys.** These make cross-tenant references impossible (`DATABASE.md` §1).
3. **PostgreSQL row-level security** (D-011).

### 5.1 Request path

1. Middleware resolves the session to the user.
2. For `/orgs/{org_id}/…` routes, a dependency loads the user's **active** membership for `org_id`. If there is none, it returns `404`, so the response doesn't reveal whether the organisation exists.
3. The endpoint's required permission is checked against the membership role, returning `403` if missing.
4. A `TenantContext(org_id, user_id, role)` is passed to services. Repository methods **require** it and always add `WHERE organization_id = :org_id`.
5. All tenant database work runs inside `tenant_session(ctx)` (§5.3).
6. Object-storage keys are prefixed by `org_id`, and signed URLs are only issued after the checks above.

### 5.2 Database roles

| Role | LOGIN | Owns objects | BYPASSRLS | Used by | Privileges |
|---|:-:|:-:|:-:|---|---|
| `core_migrator` | yes | **yes**: schema `core`, all tables and functions except the claim function | **yes** | Alembic and one-off admin scripts only. **Never** the API or the worker | DDL. Cross-tenant data migrations |
| `core_app` | yes | no | **no** | API and worker | `SELECT/INSERT/UPDATE` on tenant tables (no `UPDATE`/`DELETE` on append-only tables); `EXECUTE` on `core.claim_next_job` only |
| `core_job_claimer` | **no** (`NOLOGIN`) | only `core.claim_next_job` | **no** | Nobody directly. It exists only as the owner of the claim function | `USAGE` on schema `core`. Column grants only: on `core.job`, `SELECT (id, organization_id, kind, media_asset_id, status, available_at, attempts, max_attempts, current_execution_id, lease_expires_at)` and `UPDATE (status, attempts, current_execution_id, lease_expires_at, last_error_code, finished_at, updated_at)`; on `core.job_execution`, `SELECT (id, organization_id, status)`, `INSERT` of a new execution and `UPDATE (status, finished_at, error_code)`. **Nothing else** (Task 06, D-025) |

All three roles are `NOSUPERUSER NOCREATEDB NOCREATEROLE`. `core_job_claimer` is also `NOINHERIT`. `core_migrator` is the only member of `core_job_claimer`, `WITH INHERIT FALSE, SET TRUE, ADMIN FALSE`: it can hand the function over (`ALTER FUNCTION … OWNER`) and, with `SET ROLE`, drop it in a later migration, but never holds the claimer's privileges.

**Implemented in Task 03:** the bootstrap (`python -m app.admin.bootstrap`, run as the PostgreSQL superuser, idempotent) creates the three roles and re-asserts their attributes on every run. It sets a login role's password (as a SCRAM-SHA-256 verifier computed client-side) only when it creates the role or the role has none; because roles are cluster-wide, changing an existing password is an explicit `--rotate-passwords` run (Task 04). It also revokes `CONNECT`/`TEMP` on the database from `PUBLIC` (granting `CONNECT` to `core_app` and `core_migrator`), revokes `CREATE` on `public`, creates schema `core` owned by `core_migrator` with nothing granted to `PUBLIC`, and removes `PUBLIC`'s default `EXECUTE` on functions `core_migrator` creates. Migration `0001` grants `USAGE` on `core` to `core_app`. **Implemented in Task 06:** the bootstrap grants `core_migrator`'s membership of `core_job_claimer` (`WITH INHERIT FALSE, SET TRUE, ADMIN FALSE`) and revokes any other membership of it; migration `0004` grants the claimer `USAGE` and its column privileges, and refuses to run if the membership is missing or inherits. Alembic refuses to run as a superuser or as `core_app`, and `/readyz` returns `503 database_role_unsafe` if the API's role is a superuser, has `BYPASSRLS`, owns tables or functions in `core`, or is a member of any role (Task 06); the worker refuses to start for the same reasons.

**FORCE ROW LEVEL SECURITY and BYPASSRLS:**

- Every tenant table has `ENABLE ROW LEVEL SECURITY` **and** `FORCE ROW LEVEL SECURITY`. FORCE means that **owning a table never implies bypassing its policies**. The only bypass anywhere is the explicit `BYPASSRLS` attribute of `core_migrator`, a single, auditable role that no runtime process uses.
- `core_app` and `core_job_claimer` both lack `BYPASSRLS` and own no tables, so RLS always applies to them. FORCE is therefore irrelevant to them; it guards against future changes of ownership.
- The claim function runs as `core_job_claimer` (SECURITY DEFINER). It sees jobs across tenants **only** through RLS policies written for that role, on `core.job` and `core.job_execution`. It has no privileges on any other table, so it cannot read tenant data, even across tenants.

### 5.3 Tenant policies and pooled connections

Each tenant table has a policy for `core_app`:

```sql
CREATE POLICY tenant_isolation ON core.<table> TO core_app
  USING (organization_id = NULLIF(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (organization_id = NULLIF(current_setting('app.org_id', true), '')::uuid);
```

- `tenant_session(ctx)` opens a transaction and runs `SELECT set_config('app.org_id', :org_id, true)` first. The third argument `true` makes the setting **transaction-local**. It disappears at commit or rollback, so a pooled connection can never carry one tenant's context into the next transaction, with or without a pooler in transaction mode.
- **Fail closed:** if `app.org_id` is unset or empty, the policy compares with `NULL` and the query returns **no rows**.
- `membership` additionally allows `user_id = NULLIF(current_setting('app.user_id', true), '')::uuid` for `SELECT` only, so `/me` can list a user's organisations. Inserts and updates stay tenant-only.
- `organization` is keyed on `id`: a row is visible when it is the current tenant or the current user has an **active** membership in it. Inserts and updates require `id` to be the current tenant.
- Migration `0001` wraps both settings in `core.current_org_id()` and `core.current_user_id()` (SQL functions, `STABLE`, inlined by the planner); a malformed value raises an error rather than matching rows.
- `user` and `session` are global tables without tenant RLS. They are reached only by the authentication code.

### 5.4 Claiming jobs across organisations

```sql
-- As built in migration 0004 (Task 06). Task 08 adds model_run_chunk_id to the result.
CREATE FUNCTION core.claim_next_job(p_worker_id text, p_kinds text[], p_lease_seconds integer)
RETURNS TABLE (job_id uuid, organization_id uuid, kind text, media_asset_id uuid,
               execution_id uuid, attempt_no integer, lease_expires_at timestamptz)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp      -- hardened: nothing resolvable from user schemas
AS $$ ... $$;
-- body: every object schema-qualified (core.job, core.job_execution, pg_catalog.now())

REVOKE ALL ON FUNCTION core.claim_next_job(text, text[], integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION core.claim_next_job(text, text[], integer) TO core_app;
GRANT CREATE ON SCHEMA core TO core_job_claimer;          -- only for the handover
ALTER FUNCTION core.claim_next_job(text, text[], integer) OWNER TO core_job_claimer;
REVOKE CREATE ON SCHEMA core FROM core_job_claimer;

-- Every organisation, but unfinished rows only (plus rows finished in the
-- claimer's own transaction, which PostgreSQL requires for its own UPDATEs).
CREATE POLICY claimer_select ON core.job FOR SELECT TO core_job_claimer
  USING (status IN ('queued', 'running') OR finished_at = pg_catalog.now());
CREATE POLICY claimer_update ON core.job FOR UPDATE TO core_job_claimer
  USING (status IN ('queued', 'running')) WITH CHECK (status IN ('running', 'failed'));
CREATE POLICY claimer_select ON core.job_execution FOR SELECT TO core_job_claimer
  USING (status = 'running' OR finished_at = pg_catalog.now());
CREATE POLICY claimer_insert ON core.job_execution FOR INSERT TO core_job_claimer
  WITH CHECK (status = 'running');
CREATE POLICY claimer_update ON core.job_execution FOR UPDATE TO core_job_claimer
  USING (status = 'running') WITH CHECK (status = 'lost');
```

Also at bootstrap: `REVOKE CREATE ON SCHEMA public FROM PUBLIC`, and `REVOKE ALL ON SCHEMA core FROM PUBLIC`, with `USAGE` granted only to the three roles. This stops anyone placing look-alike objects in a schema the function might resolve.

**Function body:**

1. Validate its arguments: `p_kinds` must be a non-empty subset of the known kinds; `p_lease_seconds` must be between 30 and 3600; `p_worker_id` 1–200 characters. Otherwise it raises `invalid_parameter_value`.
2. Select one row from `core.job` where `kind = ANY(p_kinds)` and either (`status = 'queued' AND available_at <= now()`) or (`status = 'running' AND lease_expires_at < now()`). Order by `available_at`, `FOR UPDATE SKIP LOCKED`, `LIMIT 1`.
3. If the job was `running` with an expired lease, mark its current execution `lost`.
4. If `attempts >= max_attempts`, mark the job `failed` (`attempts_exhausted`) and look for the next one.
5. Insert a new `job_execution`, then set the job to `running` with `current_execution_id`, `lease_expires_at` and `attempts + 1`.
6. Return **identifiers only**.

The worker then opens `tenant_session(organization_id)` and does all further work under normal RLS as `core_app`.

### 5.5 Stale workers

- The execution ID is the lease token.
- Heartbeats and the finalise transaction both require `current_execution_id = :token AND status = 'running'`, the latter under `SELECT … FOR UPDATE` (`DATA_FLOW.md` §6).
- A worker whose lease expired and was reclaimed matches zero rows. It aborts without writing.
- Its object-storage writes are confined to its own execution prefix (`DATA_FLOW.md` §5.5).
- **As built (Task 06):** a handler's domain writes run inside the fenced finishing transaction, so a stale worker writes nothing; cancelling a running job closes its execution as `cancelled`, which fences the worker out the same way. `tests/integration/test_jobs_db.py` and `test_worker.py` cover the full takeover sequence.

### 5.6 Tests (must pass)

- With no tenant set, every tenant table returns zero rows for `core_app`.
- Organisation A cannot read or write organisation B's rows: through the API (`404`), and directly as `core_app` with A's context.
- A composite foreign key rejects a row that references another organisation's parent.
- `core.claim_next_job` returns jobs from several organisations, and `core_app` cannot `SELECT` another tenant's `job` rows directly.
- `EXECUTE` on the claim function is denied to `PUBLIC`. The function's `search_path` setting is `pg_catalog, pg_temp`.
- A stale lease token can neither heartbeat nor finalise.

## 6. Service-to-service

- Worker → inference service: a shared bearer token per environment (`INFERENCE_API_TOKEN`), private network only once hosted.
- Inference service → object storage: **signed GET URLs only**. The inference service gets no storage credentials or database access.
