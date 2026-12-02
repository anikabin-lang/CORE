# infrastructure/

**Owner:** Application workstream (Anika) · **Status:** placeholder

Phase 1 will add:

- `docker-compose.yml` with postgres, minio (+ bucket/CORS init), mailpit, api and worker.
- `.env.example` documenting every configuration variable.
- Dockerfiles, or references to `backend/Dockerfile` and `frontend/Dockerfile`.

The AI inference service is **not** in the default stack. The backend uses the mock adapter unless `INFERENCE_ADAPTER=http`.

- Local workflow: [`docs/04-development/LOCAL_SETUP.md`](../docs/04-development/LOCAL_SETUP.md)
- Environments and hosting: [`docs/02-architecture/DEPLOYMENT.md`](../docs/02-architecture/DEPLOYMENT.md)
