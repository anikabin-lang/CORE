# Authentication and Access Control

**Owner:** Application workstream · **Status:** Phase 0B design (D-011, D-012 proposed)

## 1. Organisation model

- An **Organization** is the tenant. All business data belongs to exactly one organisation.
- A **User** is a global identity (one email). Users get access through **Memberships**.
- A user may belong to several organisations, for example a consultant working for a contractor and a facility. The client has an organisation switcher, and the active organisation is in the URL path (`/api/v1/orgs/{org_id}/…`).
- **Platform admin** (`user.is_platform_admin`) is for internal support only. It is not a membership role, and every platform-admin action is audited.

Cross-organisation sharing, such as a contractor's project feeding a facility's loads or a buyer viewing a passport, is **not in MVP**. Later options are explicit share grants or public passport links with a token. These are recorded as future work.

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
| Create/edit projects, surveys | ✅ | ✅ | | | |
| Create/edit loads, weighbridge records | ✅ | ✅ | ✅ | ✅ | |
| Upload media, start model runs | ✅ | ✅ | ✅ | ✅ | |
| Submit human reviews | ✅ | ✅ | ✅ | | |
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
- **Later:** OIDC (Google, Microsoft Entra) through a managed identity provider. Users then authenticate externally, while memberships and roles stay in CORE.

## 5. Enforcement

1. Middleware resolves the session to the user.
2. For `/orgs/{org_id}/…` routes, a dependency loads the user's **active** membership for `org_id`. If none exists, it returns `404`, so the response doesn't reveal whether the organisation exists.
3. The endpoint's required permission is checked against the membership role, returning `403` if missing.
4. A `TenantContext(org_id, user_id, role)` is passed to services. Repository methods **require** it and always add `WHERE organization_id = :org_id`.
5. Object-storage keys are prefixed by `org_id`, and signed URLs are only issued after the checks above.
6. Tests: every list or get endpoint gets a cross-tenant test (user in org A cannot read org B).

Postgres row-level security can be added later as defence in depth without changing the API.

## 6. Service-to-service

- Worker → inference service: a shared bearer token per environment (`INFERENCE_API_TOKEN`), private network only once hosted.
- Inference service → object storage: **signed GET URLs only**. The inference service gets no storage credentials or database access.
