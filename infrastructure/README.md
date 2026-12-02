# infrastructure/

**Owner:** Application workstream (Anika) · **Status:** Phase 1.1 Task 01. Local development stack.

| Path | Contents |
|---|---|
| `docker-compose.yml` | Compose project `core-local`: `postgres` (PostgreSQL 18), `s3` (SeaweedFS, S3 API on 8333), `s3-init` (bucket + CORS), `s3-tools` (profile `tools`, used by the checks) |
| `.env.example` | Every variable, with no credentials. Copy it to `.env` (git-ignored) and fill in the blanks |
| `s3/s3_settings.py` | S3 settings from `S3_*` variables, shared by the scripts. Storage is replaceable by configuration |
| `s3/init_bucket.py` | Creates the bucket and applies CORS (boto3); safe to repeat |
| `s3/compat_check.py` | S3 compatibility checks (host, container and cleanup roles) |
| `scripts/check-local-env.sh` | Starts the stack and runs every check: PostgreSQL 18, S3 compatibility, image architectures |

```bash
cp infrastructure/.env.example infrastructure/.env   # fill in POSTGRES_PASSWORD, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY
sh infrastructure/scripts/check-local-env.sh
```

- The S3 service can be swapped (e.g. for Garage) by changing only the `s3` service in Compose. Application code and scripts only see the `S3_*` variables.
- The API, worker and Dockerfiles are added in later Phase 1.1 tasks. The AI inference service is **not** in the default stack; the backend uses the mock adapter unless `INFERENCE_ADAPTER=http`.
- Local workflow and Windows instructions: [`docs/04-development/LOCAL_SETUP.md`](../docs/04-development/LOCAL_SETUP.md)
- Environments and hosting: [`docs/02-architecture/DEPLOYMENT.md`](../docs/02-architecture/DEPLOYMENT.md)
