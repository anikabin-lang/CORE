# contracts/

**Owner:** Shared (Anika + Anika) · **Status:** placeholder. Draft v1 schemas are due in Phase 0B (AI) / Phase 1.

This is the versioned interface between the application and the AI inference service.

```text
contracts/inference/v1/
├── inference_request.schema.json   (to be written)
├── inference_result.schema.json    (to be written)
├── taxonomy.json                   (AI-owned: labels, display names, colours, version)
└── examples/                       (request/result examples used by backend mock, frontend MSW and tests)
```

Rules:

- Both workstreams generate code from these files. Never hand-copy the shapes.
- A minor version adds optional fields only. A major version (`v2/`) is for breaking changes.
- These schemas are an evolving shared reference. Either workstream can change them; record the change in `DECISIONS.md` and use a `shared change:` commit message.

Draft shape and rationale: [`docs/02-architecture/API_CONTRACTS.md`](../docs/02-architecture/API_CONTRACTS.md) §4.
