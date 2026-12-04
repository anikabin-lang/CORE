# CORE end-to-end AI integration report v1.0

**Date:** 2026-12-05 · **Owner:** Anika (AI/ML and integration) · **Branch:** `main` · **Nothing was pushed.**

## 1. Outcome

A user can open the local website, upload a photograph to an incoming-load inspection, run the real E2
segmentation model through the backend, and see class overlays with estimated visible-area percentages.
This was verified in a real browser with no mock in the AI path.

The model is a **research baseline**. It is not production or field validated.

## 2. Heads and upstream

| Point | Commit |
|---|---|
| Local `main` before synchronisation | `5706967` |
| Synchronised `origin/main` (start of this work) | `aac5add813825bd44e6352cf09563d7f91addbff` |
| Head before the first version of this report | `62f70cfea851fa8bab43a06dba3610368c81e42e` |

The 39 upstream commits and the decision renumbering (D-030–D-033 → D-042–D-045) are recorded in
[`MAIN_SYNCHRONISATION_REPORT.md`](MAIN_SYNCHRONISATION_REPORT.md). A final fetch showed 0 commits behind.
Backups: `C:\core-data\recovery\core-main-integration\`. The pre-sync stash is kept; do not apply it.

## 3. Commits (21, before the report commit)

| # | Hash | Message | Files |
|---|---|---|---|
| 1 | `eb2b768` | feat(data): add reproducible dataset ingestion and audit tooling | 30 |
| 2 | `ab1d3b7` | feat(data): add field annotation pipeline and CVAT tooling | 57 |
| 3 | `786c8ab` | feat(data): add web acquisition with licence and human-review gates | 22 |
| 4 | `401e02e` | feat(ml): add semantic segmentation evaluation framework | 7 |
| 5 | `e66957c` | feat(ml): add reproducible E2 training and snapshot pipeline | 21 |
| 6 | `42c3f25` | feat(ml): add E2 diagnostics and E3/E4 comparative experiments | 6 |
| 7 | `d790f87` | feat(ml): add grouped validation and E5 comparative experiment tooling | 9 |
| 8 | `4344257` | feat(ml): add local segmentation inference prototype and field-pilot checks | 10 |
| 9 | `3f066bf` | docs(ai): document dataset freeze, model experiments and main synchronisation | 46 |
| 10 | `ad5d336` | shared change: record proposed AI decisions D-042 to D-045 | 1 |
| 11 | `e1584e5` | shared change: restore historical records to their recorded bytes | 6 |
| 12 | `21b621b` | shared change: publish CORE inference contract 1.0-draft.2 and propose D-046 | 9 |
| 13 | `e28c48b` | feat(ml): package E2 semantic segmentation inference | 3 |
| 14 | `cc4b27b` | feat(api): add CORE model inference service | 7 |
| 15 | `db4324e` | feat(frontend): add material segmentation results interface | 7 |
| 16 | `77cc430` | feat(api): accept media signed for the loopback address | 1 |
| 17 | `033f69d` | feat(api): match the application's integrity code and refetch unfetched media | 3 |
| 18 | `23a277c` | feat(backend): integrate semantic segmentation inference | 16 |
| 19 | `fe00baa` | test(integration): verify end-to-end CORE AI workflow | 2 |
| 20 | `bce1c21` | docs(ai): document CORE E2 integration and deployment | 4 |
| 21 | `62f70cf` | shared change: record local AI integration status and run steps | 4 |

Commits use the configured Git identity. Files per commit are in the appendix.

Commits after the table (the report commit and the review fixes; this update follows them):

- `3e33a89` docs(ai): add end-to-end AI integration report
- `58b960e` shared change: state the composition denominator in the inference contract
- `69a83e5` feat(frontend): label composition as share of material and mark the container

## 4. Changes in Anika's areas (please review)

- `backend/`: `http` inference adapter (`inference/http.py`), live catalog from the contract, PNG masks,
  optional region confidence, adapter and model-identity checks in the job handler, run `source` derived
  from the adapter, added detections use the configured model's taxonomy. The mock stays the default.
- `database/`: migration `0008` drops the confidence requirement for non-instance predictions. Its
  downgrade fails on purpose if uncalibrated predictions exist.
- `frontend/`: class-coloured masks, opacity slider, results panel, "Research baseline" badge, tests.
- Shared: `contracts/inference/v1` (`1.0-draft.2`), **D-046 (Proposed)**, `STATUS.md`, `ROADMAP.md`,
  `API_CONTRACTS.md`, `LOCAL_SETUP.md`. D-020, D-021 and other Proposed decisions are unchanged.

## 5. Model, versions and how to start

Model package, checkpoint hash, backbone revision and hash, taxonomy version, start commands for
service, backend and frontend, and settings: [`INFERENCE_SERVICE.md`](INFERENCE_SERVICE.md) §2–3.
Model `core-seg-e2-seed123-repro` `v1.0`; head SHA-256
`8ecdf94e7ab1f42f84420778bf10cc8a0e8a047be496bf41a8d205b442ec9af5`; backbone
`ed25f3a31f01632728cabb09d1542f84ab7b0056`, weights SHA-256
`ae1e99fcefd534ed978cdeb8326f08030c96e28b7a81ffcbc98a857c84d14be1`.

## 6. Verification

| Suite | Result |
|---|---|
| Backend, full suite at `69a83e5`, nothing else using the test database | 723 passed |
| `test_live_inference.py` on its own, 4 runs | 7 passed each time |
| ML (`ml/tests`) | 120 passed |
| Dataset tools | 151 passed |
| Frontend (Vitest) | 155 passed; typecheck, lint, format clean |
| Playwright `journeys.spec.ts` + `app.spec.ts`, mock adapter, final build | 14 passed, 1 skipped (viewer permissions: no viewer account was created) |
| Playwright `live-model.spec.ts`, real model, final build | passed |

`ml/tests/test_serving.py` also needs `jsonschema` and `httpx`, which `ml/serving/requirements.txt` (runtime
only) does not list. The first mock browser run failed one sign-in test because I had named the test user
"Demo Admin" while the test expects "E2E Admin"; after renaming that disposable user the whole suite passed.
I cleared the disposable database's login throttle between runs.

**Real end-to-end run** (disposable database `core_e2e_test`, production frontend build):

- Inputs: CDW-Seg **validation** image `2022_0062`, and a photograph already held locally:
  Wikimedia Commons [File:Brick_debris_-_30_May_2026.jpg](https://commons.wikimedia.org/wiki/File:Brick_debris_-_30_May_2026.jpg),
  author Aethonatic, CC0-1.0 (as recorded in the local web manifest; privacy not formally checked; used only
  for this local demonstration, never for training). Although the file is titled brick debris, the model has no
  brick class and labelled most of the scene concrete: a concrete example of the missing unknown class.
- Both succeeded (`source = live`, adapter `http`, 15 predictions, no confidence values stored).
- All masks downloaded in the browser at preview size; overlay toggle and opacity worked; no sideways
  scroll at 390 px.
- One test correction (`plastic_rigid` → `metal_ferrous`) was stored as a separate review; the
  prediction row kept its label. It was made by the test account in the disposable database.
- The first scripted run logged one browser 404 that I could not identify; a second visit to the
  inspection page logged no 4xx or 5xx.

Evidence outside Git, under `C:\core-data\runs\integration-v1.0\`: `screens/` (overlay, opacity,
original, mobile, correction), `logs/` (service, API, worker, `e2e-result.json`), `inputs/`,
`preview-effect/`. Parity record: `C:\core-data\runs\inference-validation\`.

Latency, memory and image limits: [`INFERENCE_SERVICE.md`](INFERENCE_SERVICE.md) §5.

## 7. Not done or not verified

- **No pre-change backend baseline** was completed on `aac5add`; the full suite passes after the changes.
  Some live tests failed intermittently while two test sessions shared one database; they pass alone.
- Service-down, busy, invalid-result and retry paths are covered by automated tests, not exercised in
  the browser.
- No GPU/CUDA, no concurrency test, no HEIC upload in the live run.
- `ml/serving/requirements.txt` was not installed into a fresh environment.
- The service never expires stored results, so it does not answer `410`.
- Stored `raw_result.json` repeats the masks in base64, duplicating the mask objects.
- Pre-demolition component detection has no model; in `http` mode such runs are refused.
- No container or hosted deployment; the service has no authentication and binds to `127.0.0.1`.

## 7a. Corrections made after review (same day)

- The composition card said "share of the visible area in this photograph" while the figures are shares of
  the pixels classed as material, so one class showed two different percentages without explanation. The card,
  `taxonomy.json`, the result schema and D-046 now state the denominator.
- The container's card read "Material region". It now reads "Region (not a material)".
- Still cosmetic: composition bars show labels derived from class codes ("Metal Ferrous") while the results
  table shows the taxonomy names ("Ferrous metal").
- Stopping a background task did not always stop its child server on Windows; an old preview server was found
  and stopped before the final browser runs. No application server is left running.

## 8. Model limitations

No unknown class: every pixel gets one of nine classes. Brick, glass, ceramics, aerated concrete, stone,
PVC and reusable components are not recognised. Rigid plastic and textile are weak. Percentages are
visible image area only. The sealed test set was not opened and nothing was trained.

## 9. Repository notes

- While committing I first made whitespace-only edits to five historical files, then restored their
  original bytes in a later commit with a narrow `.gitattributes` exemption.
- Git stores LF. Three originally CRLF files (two split `*.summary.json`, `docker-compose.core.yml`) are
  therefore LF in the repository, while hash records in `runs/overnight/readiness-v03/` refer to the CRLF
  bytes. Working copies on this machine are unchanged.
- No data, images, masks, weights or `.env` values are in the new commits.
- The frozen snapshot passes its checksums; the E2 head and the E5 report match their recorded hashes.

## 10. Local machine state

Created: `infrastructure/.env` (ignored, random local passwords, `127.0.0.1` addresses), databases `core`
(migrated to `0008`, no organisation yet) and `core_e2e_test`, buckets `core-local` and test buckets.
Docker Desktop and the `postgres` and `s3` containers were left running. The model service, API, worker
and frontend were stopped.

## 11. Next steps (need a person)

1. Anika reviews §4; both decide D-046 (and D-020/D-021).
2. Push when you are ready; this work did not authorise it.
3. To use the app: start as in `INFERENCE_SERVICE.md` §3, then create your organisation with
   `python -m app.admin.create_organization` (see `backend/README.md`).

## Appendix: files per commit

### 1. `eb2b768` feat(data): add reproducible dataset ingestion and audit tooling

```text
datasets/manifests/public/cdw-seg/v1/dataset.yaml
datasets/manifests/public/cdw-seg/v1/manifest.jsonl
datasets/manifests/public/cdw-seg/v1/reports/evaluation.json
datasets/manifests/public/cdw-seg/v1/reports/evaluation.md
datasets/manifests/public/cdw-seg/v1/review/visual_pair_review.json
datasets/manifests/public/cdw-seg/v1/splits/cdw-seg-v1-inferred-groups-v0.jsonl
datasets/manifests/public/cdw-seg/v1/splits/cdw-seg-v1-inferred-groups-v0.summary.json
datasets/manifests/public/codd/v3/dataset.yaml
datasets/manifests/public/codd/v3/manifest.jsonl
datasets/manifests/public/codd/v3/reports/evaluation.json
datasets/manifests/public/codd/v3/reports/evaluation.md
datasets/manifests/public/codd/v3/splits/codd-v3-inferred-groups-v0.jsonl
datasets/manifests/public/codd/v3/splits/codd-v3-inferred-groups-v0.summary.json
datasets/manifests/public/reconmatic/v1.2/dataset.yaml
datasets/manifests/public/reconmatic/v1.2/manifest.jsonl
datasets/mappings/cdw-seg-v1.yaml
datasets/mappings/codd-v3.yaml
datasets/mappings/core_candidate_categories.yaml
datasets/tools/archives.py
datasets/tools/audit_cdwseg.py
datasets/tools/audit_codd.py
datasets/tools/build_manifest.py
datasets/tools/common.py
datasets/tools/duplicates.py
datasets/tools/evaluate.py
datasets/tools/inventory.py
datasets/tools/make_splits.py
datasets/tools/object_matches_codd.py
datasets/tools/requirements.txt
datasets/tools/tests/test_evaluate.py
```

### 2. `ab1d3b7` feat(data): add field annotation pipeline and CVAT tooling

```text
datasets/manifests/field/pilot-v0.1/README.md
datasets/manifests/field/pilot-v0.1/annotation.schema.json
datasets/manifests/field/pilot-v0.1/cvat/labels.json
datasets/manifests/field/pilot-v0.1/dataset.yaml
datasets/manifests/field/pilot-v0.1/evaluation_mapping.yaml
datasets/manifests/field/pilot-v0.1/templates/annotation_provenance.template.json
datasets/manifests/field/pilot-v0.1/templates/cvat_submission.template.json
datasets/manifests/field/pilot-v0.1/templates/image_capture_log.template.csv
datasets/manifests/field/pilot-v0.1/templates/load_capture_log.template.csv
datasets/manifests/field/pilot-v0.1/templates/permission_record.template.md
datasets/manifests/field/pilot-v0.1/templates/reviewer_adjudication.template.csv
datasets/manifests/field/pilot-v0.1/templates/site_collection_log.template.md
datasets/manifests/field/pilot-v0.1/templates/split_definition.template.yaml
datasets/tools/field/agreement.py
datasets/tools/field/build_manifest.py
datasets/tools/field/cvat/acceptance/README.md
datasets/tools/field/cvat/acceptance/compare.py
datasets/tools/field/cvat/acceptance/dump_job.py
datasets/tools/field/cvat/acceptance/make_synthetic.py
datasets/tools/field/cvat/acceptance/netreport.py
datasets/tools/field/cvat/acceptance/plan-B.json
datasets/tools/field/cvat/acceptance/run_ui.py
datasets/tools/field/cvat/acceptance/sampler.ps1
datasets/tools/field/cvat/acceptance/setup_cvat.py
datasets/tools/field/cvat/acceptance/ui/a_access.mjs
datasets/tools/field/cvat/acceptance/ui/a_fix.mjs
datasets/tools/field/cvat/acceptance/ui/a_full.mjs
datasets/tools/field/cvat/acceptance/ui/annotate.mjs
datasets/tools/field/cvat/acceptance/ui/b_access.mjs
datasets/tools/field/cvat/acceptance/ui/cdp.mjs
datasets/tools/field/cvat/acceptance/ui/common.mjs
datasets/tools/field/cvat/acceptance/ui/draw.mjs
datasets/tools/field/cvat/acceptance/ui/expected.mjs
datasets/tools/field/cvat/acceptance/ui/export_ui.mjs
datasets/tools/field/cvat/acceptance/ui/r_adjudicate.mjs
datasets/tools/field/cvat/acceptance/ui/r_review.mjs
datasets/tools/field/cvat/acceptance/ui/smoke.mjs
datasets/tools/field/cvat/acceptance/ui/step.mjs
datasets/tools/field/cvat/acceptance/ui/upload_ui.mjs
datasets/tools/field/cvat/acceptance/winconn.ps1
datasets/tools/field/cvat/acceptance/wincred.py
datasets/tools/field/cvat/cvat.env
datasets/tools/field/cvat/docker-compose.core.yml
datasets/tools/field/cvat/docker-compose.egress.yml
datasets/tools/field/cvat_export.py
datasets/tools/field/cvatlib.py
datasets/tools/field/fieldlib.py
datasets/tools/field/freeze.py
datasets/tools/field/import_cvat.py
datasets/tools/field/make_masks.py
datasets/tools/field/make_split.py
datasets/tools/field/score.py
datasets/tools/field/validate.py
datasets/tools/tests/cvat_fixtures.py
datasets/tools/tests/fixtures/cvat/cvat-2.84.0-job-export-seeded-synthetic.xml
datasets/tools/tests/fixtures/cvat/cvat-2.84.0-job-export-synthetic.xml
datasets/tools/tests/fixtures/cvat/cvat-2.84.0-ui-drawn-job-export-synthetic.xml
```

### 3. `786c8ab` feat(data): add web acquisition with licence and human-review gates

```text
datasets/manifests/public/web-commons/v0.1/dataset.yaml
datasets/manifests/public/web-commons/v0.1/manifest.jsonl
datasets/tools/tests/fixtures/web/commons_search_sample.json
datasets/tools/tests/test_web_acquisition.py
datasets/tools/tests/test_web_human_review.py
datasets/tools/tests/test_web_readiness.py
datasets/tools/web_acquisition/README.md
datasets/tools/web_acquisition/adoption.py
datasets/tools/web_acquisition/commons.py
datasets/tools/web_acquisition/dedup.py
datasets/tools/web_acquisition/download.py
datasets/tools/web_acquisition/human_review.py
datasets/tools/web_acquisition/licence.py
datasets/tools/web_acquisition/promote.py
datasets/tools/web_acquisition/reconmatic.py
datasets/tools/web_acquisition/relevance.py
datasets/tools/web_acquisition/report.py
datasets/tools/web_acquisition/review.py
datasets/tools/web_acquisition/training_readiness.py
datasets/tools/web_acquisition/wa_common.py
datasets/tools/web_acquisition/web_cvat.py
datasets/tools/web_acquisition/zenodo.py
```

### 4. `401e02e` feat(ml): add semantic segmentation evaluation framework

```text
ml/evaluation/__init__.py
ml/evaluation/baselines.py
ml/evaluation/bootstrap.py
ml/evaluation/diagnostics.py
ml/evaluation/labels.py
ml/evaluation/semseg.py
ml/tests/test_evaluation.py
```

### 5. `e66957c` feat(ml): add reproducible E2 training and snapshot pipeline

```text
datasets/tools/tests/test_web_promotion.py
ml/experiments/__init__.py
ml/experiments/cache.py
ml/experiments/e2.py
ml/experiments/guard.py
ml/experiments/paths.py
ml/experiments/records.py
ml/experiments/weights.py
ml/segdata/__init__.py
ml/segdata/build.py
ml/segdata/loader.py
ml/segdata/web_loader.py
ml/tests/test_e2.py
ml/tests/test_snapshot.py
scripts/ai/build_cdw_snapshot.py
scripts/ai/inspect_sample.py
scripts/ai/preflight.py
scripts/ai/run_e2.py
scripts/ai/smoke_snapshot.py
scripts/ai/summarise_e2.py
scripts/ai/train_on_snapshot.py
```

### 6. `42c3f25` feat(ml): add E2 diagnostics and E3/E4 comparative experiments

```text
ml/experiments/e2_diag.py
ml/tests/test_e21.py
ml/tests/test_e34.py
scripts/ai/decide_experiment.py
scripts/ai/measure_e3_cost.py
scripts/ai/run_e2_diag.py
```

### 7. `d790f87` feat(ml): add grouped validation and E5 comparative experiment tooling

```text
ml/experiments/e5.py
ml/experiments/e5_decision.py
ml/experiments/grouped_cv.py
ml/tests/test_e5.py
ml/tests/test_grouped_cv.py
scripts/ai/analyse_grouped_cv.py
scripts/ai/decide_e5.py
scripts/ai/run_e5.py
scripts/ai/run_grouped_cv.py
```

### 8. `4344257` feat(ml): add local segmentation inference prototype and field-pilot checks

```text
datasets/tools/tests/test_cvat_import.py
datasets/tools/tests/test_field_tools.py
ml/inference/__init__.py
ml/inference/package.py
ml/inference/predictor.py
ml/inference/render.py
ml/tests/test_inference.py
scripts/ai/predict_materials.py
scripts/ai/run_field_inference.py
scripts/ai/validate_inference_package.py
```

### 9. `3f066bf` docs(ai): document dataset freeze, model experiments and main synchronisation

```text
datasets/README.md
docs/03-ai-and-data/ANNOTATION_CONVERTER.md
docs/03-ai-and-data/ANNOTATION_GUIDE.md
docs/03-ai-and-data/ANNOTATION_PLATFORM_DECISION.md
docs/03-ai-and-data/ANNOTATION_WORKFLOW_GUIDE.md
docs/03-ai-and-data/BASELINE_BENCHMARK_PROTOCOL.md
docs/03-ai-and-data/CORE_CDW_SEGMENTATION_DATASET_CARD_v1.0.md
docs/03-ai-and-data/CORE_CDW_SEGMENTATION_QUALITY_AUDIT_v1.0.md
docs/03-ai-and-data/CORE_DATASET_FREEZE_REPORT_v1.0.md
docs/03-ai-and-data/CORE_E2_REPRODUCTION_REPORT_v1.0.md
docs/03-ai-and-data/CORE_E5_COMPARISON_REPORT_v0.1.md
docs/03-ai-and-data/CORE_FIELD_TAXONOMY_PROPOSAL.md
docs/03-ai-and-data/CORE_GROUPED_CV_E2_REPORT_v0.1.md
docs/03-ai-and-data/CORE_MATERIAL_SEGMENTATION_MODEL_CARD.md
docs/03-ai-and-data/CORE_TRAINING_LAUNCH_INSTRUCTIONS.md
docs/03-ai-and-data/CORE_WEB_DATASET_PROMOTION_REPORT_v0.3.md
docs/03-ai-and-data/CVAT_ACCEPTANCE_REPORT.md
docs/03-ai-and-data/DATASET_AUDIT.md
docs/03-ai-and-data/DATASET_EVALUATION_REPORT.md
docs/03-ai-and-data/DATASET_INGESTION_REPORT.md
docs/03-ai-and-data/E2_EXPERIMENT.md
docs/03-ai-and-data/E2_RESULTS.md
docs/03-ai-and-data/E2_UNCERTAINTY_AND_DIAGNOSTICS.md
docs/03-ai-and-data/E3_RESOLUTION_ABLATION_PROTOCOL.md
docs/03-ai-and-data/E3_RESULTS.md
docs/03-ai-and-data/E4_RESULTS.md
docs/03-ai-and-data/E5_NONLINEAR_HEAD_EXPERIMENT_v0.1.md
docs/03-ai-and-data/ENVIRONMENT_PREFLIGHT.md
docs/03-ai-and-data/EVALUATION_HARNESS.md
docs/03-ai-and-data/FIELD_DATASET_READINESS_CHECKLIST.md
docs/03-ai-and-data/FIELD_PILOT_LAUNCH_CHECKLIST.md
docs/03-ai-and-data/FIELD_VALIDATION_PROTOCOL.md
docs/03-ai-and-data/GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1.md
docs/03-ai-and-data/MAIN_SYNCHRONISATION_REPORT.md
docs/03-ai-and-data/OVERNIGHT_EXECUTION_LOG.md
docs/03-ai-and-data/OVERNIGHT_EXECUTION_REPORT.md
docs/03-ai-and-data/OVERNIGHT_EXECUTION_REPORT_2026-12-03.md
docs/03-ai-and-data/PILOT_CALIBRATION_PROCEDURE.md
docs/03-ai-and-data/README.md
docs/03-ai-and-data/TRAINING_READINESS_AUDIT.md
docs/03-ai-and-data/WEB_DATASET_ACQUISITION_REPORT.md
docs/03-ai-and-data/WEB_DATASET_HUMAN_REVIEW_PROTOCOL.md
docs/03-ai-and-data/WEB_DATASET_LICENCE_REGISTER.md
docs/03-ai-and-data/WEB_DATASET_REVIEW_GUIDE.md
ml/README.md
scripts/ai/README.md
```

### 10. `ad5d336` shared change: record proposed AI decisions D-042 to D-045

```text
DECISIONS.md
```

### 11. `e1584e5` shared change: restore historical records to their recorded bytes

```text
.gitattributes
datasets/manifests/public/cdw-seg/v1/reports/evaluation.md
datasets/manifests/public/codd/v3/reports/evaluation.md
datasets/tools/field/cvat/docker-compose.core.yml
docs/03-ai-and-data/ANNOTATION_WORKFLOW_GUIDE.md
docs/03-ai-and-data/CORE_E5_COMPARISON_REPORT_v0.1.md
```

### 12. `21b621b` shared change: publish CORE inference contract 1.0-draft.2 and propose D-046

```text
DECISIONS.md
contracts/README.md
contracts/inference/v1/examples/request.json
contracts/inference/v1/examples/result.json
contracts/inference/v1/inference_request.schema.json
contracts/inference/v1/inference_result.schema.json
contracts/inference/v1/models.json
contracts/inference/v1/submission.schema.json
contracts/inference/v1/taxonomy.json
```

### 13. `e28c48b` feat(ml): package E2 semantic segmentation inference

```text
ml/inference/predictor.py
scripts/ai/package_e2_model.py
scripts/ai/validate_inference_package.py
```

### 14. `cc4b27b` feat(api): add CORE model inference service

```text
ml/serving/__init__.py
ml/serving/__main__.py
ml/serving/app.py
ml/serving/protocol.py
ml/serving/requirements.txt
ml/serving/segment.py
ml/tests/test_serving.py
```

### 15. `db4324e` feat(frontend): add material segmentation results interface

```text
frontend/src/features/review/ModelRunsSection.tsx
frontend/src/features/review/Overlay.tsx
frontend/src/features/review/PhotoViewer.tsx
frontend/src/features/review/SegmentationSummary.tsx
frontend/src/features/review/review.module.css
frontend/src/features/review/segmentation.test.tsx
frontend/src/features/review/taxonomy.ts
```

### 16. `77cc430` feat(api): accept media signed for the loopback address

```text
ml/serving/__main__.py
```

### 17. `033f69d` feat(api): match the application's integrity code and refetch unfetched media

```text
ml/serving/app.py
ml/serving/segment.py
ml/tests/test_serving.py
```

### 18. `23a277c` feat(backend): integrate semantic segmentation inference

```text
backend/app/api/v1/reviews.py
backend/app/core/config.py
backend/app/core/storage.py
backend/app/modules/inference/catalog.py
backend/app/modules/inference/client.py
backend/app/modules/inference/contract.py
backend/app/modules/inference/handler.py
backend/app/modules/inference/http.py
backend/app/modules/inference/normalise.py
backend/app/modules/inference/service.py
backend/app/modules/reviews/service.py
backend/app/worker/handlers.py
backend/tests/integration/test_live_inference.py
backend/tests/integration/test_migrations.py
backend/tests/unit/test_live_contract.py
database/migrations/versions/20261205_0008_uncalibrated_confidence.py
```

### 19. `fe00baa` test(integration): verify end-to-end CORE AI workflow

```text
frontend/e2e/README.md
frontend/e2e/live-model.spec.ts
```

### 20. `bce1c21` docs(ai): document CORE E2 integration and deployment

```text
docs/03-ai-and-data/CORE_MATERIAL_SEGMENTATION_MODEL_CARD.md
docs/03-ai-and-data/INFERENCE_SERVICE.md
docs/03-ai-and-data/README.md
ml/README.md
```

### 21. `62f70cf` shared change: record local AI integration status and run steps

```text
ROADMAP.md
STATUS.md
docs/02-architecture/API_CONTRACTS.md
docs/04-development/LOCAL_SETUP.md
```
