# contracts/

**Owner:** Shared (Anika + Anika) · **Status:** draft `1.0-draft.2` (D-046, Proposed).

This is the versioned interface between the application and the AI inference service.

```text
contracts/inference/v1/
├── inference_request.schema.json
├── inference_result.schema.json
├── submission.schema.json   (answer of POST and GET)
├── models.json              (model and context the real service declares)
├── taxonomy.json            (AI-owned: labels, display names, colours, version, limitations)
└── examples/                (request/result; both sides assert the example fingerprint)
```

Rules:

- Both workstreams generate code from these files. Never hand-copy the shapes.
- A minor version adds optional fields only. A major version (`v2/`) is for breaking changes.
- These schemas are an evolving shared reference. Either workstream can change them; record the change in `DECISIONS.md` and use a `shared change:` commit message.

Draft shape and rationale: [`docs/02-architecture/API_CONTRACTS.md`](../docs/02-architecture/API_CONTRACTS.md) §4.
