# docs/03-ai-and-data/

**Owner:** AI and data workstream (Anika) · **Status:** Phase 0B (AI) in progress

| Document | Purpose |
|---|---|
| [`DATASET_AUDIT.md`](DATASET_AUDIT.md) | Desk audit of public C&D waste datasets: licences, suitability, gaps |
| [`DATASET_INGESTION_REPORT.md`](DATASET_INGESTION_REPORT.md) | Acquisition, integrity, duplicates, manifests, mappings and leakage-aware splits for CDW-Seg v1 and CODD v3 |
| [`DATASET_EVALUATION_REPORT.md`](DATASET_EVALUATION_REPORT.md) | Results of the dataset evaluation utility (`datasets/tools/evaluate.py`) |
| [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md) | CORE annotation protocol v0.1 for field data |
| [`BASELINE_BENCHMARK_PROTOCOL.md`](BASELINE_BENCHMARK_PROTOCOL.md) | Benchmark protocol v0.1: tasks, metrics, splits, candidate models, hardware, reproducibility, selection criteria (no results) |
| [`ENVIRONMENT_PREFLIGHT.md`](ENVIRONMENT_PREFLIGHT.md) | Local environment and GPU preflight (`scripts/ai/preflight.py`) and readiness for E2 |
| [`EVALUATION_HARNESS.md`](EVALUATION_HARNESS.md) | `ml/evaluation` API, metric conventions, and the E2 preprocessing and alignment specification |
| [`E2_EXPERIMENT.md`](E2_EXPERIMENT.md) | E2 runner: frozen DINOv2-S + linear head on CDW-Seg (provenance, cache, test-split isolation, run records, command) |
| [`E2_RESULTS.md`](E2_RESULTS.md) | E2 validation results: 3 seeds vs majority and training-average composition baselines (no test data) |
| [`E2_UNCERTAINTY_AND_DIAGNOSTICS.md`](E2_UNCERTAINTY_AND_DIAGNOSTICS.md) | E2.1: exact reproduction gate, 10,000-replicate group-bootstrap CIs, paired baseline comparisons, unannotated-area diagnostic |
| [`E3_RESOLUTION_ABLATION_PROTOCOL.md`](E3_RESOLUTION_ABLATION_PROTOCOL.md) | Preregistered E3 (588 px) and conditional E4 (class-weighted) protocol and decision rules |
| [`E3_RESULTS.md`](E3_RESULTS.md) | E3 (588 px) validation results and preregistered decision (not adopted) |
| [`E4_RESULTS.md`](E4_RESULTS.md) | E4 (class-weighted loss) validation results and decision |
| [`CORE_MATERIAL_SEGMENTATION_MODEL_CARD.md`](CORE_MATERIAL_SEGMENTATION_MODEL_CARD.md) | Model card for the packaged research-prototype segmentation model |
| [`OVERNIGHT_EXECUTION_LOG.md`](OVERNIGHT_EXECUTION_LOG.md) | Timestamped decisions and evidence for the overnight session |
| [`OVERNIGHT_EXECUTION_REPORT_2026-12-03.md`](OVERNIGHT_EXECUTION_REPORT_2026-12-03.md) | Handover for the E2.1/E3/E4 session: results, model location, usage, limitations |
| [`OVERNIGHT_EXECUTION_REPORT.md`](OVERNIGHT_EXECUTION_REPORT.md) | Latest handover (2026-12-04): training-readiness gate, dataset reconciliation, E2 and GPU audit |
| [`TRAINING_READINESS_AUDIT.md`](TRAINING_READINESS_AUDIT.md) | Web-dataset training-readiness gate: rules, input formats, current counts (**0 eligible**), blockers |
| [`FIELD_VALIDATION_PROTOCOL.md`](FIELD_VALIDATION_PROTOCOL.md) | India field-validation pilot v0.1: collection, metadata, permissions, storage, annotation, group splits, blind evaluation of the frozen model (**no field data collected yet**) |
| [`CORE_FIELD_TAXONOMY_PROPOSAL.md`](CORE_FIELD_TAXONOMY_PROPOSAL.md) | Proposal (not adopted): material families, subtypes as attributes vs classes, uncertainty, hazard flags, geometry |
| [`FIELD_DATASET_READINESS_CHECKLIST.md`](FIELD_DATASET_READINESS_CHECKLIST.md) | Stage-by-stage readiness checklist for the field pilot |
| [`ANNOTATION_PLATFORM_DECISION.md`](ANNOTATION_PLATFORM_DECISION.md) | CVAT Community vs Label Studio Community; the local CVAT v2.84.0 deployment record (digests, memory, privacy) |
| [`ANNOTATION_WORKFLOW_GUIDE.md`](ANNOTATION_WORKFLOW_GUIDE.md) | Operating CVAT for the pilot: roles, staging, annotating, submission, review, double annotation, adjudication |
| [`ANNOTATION_CONVERTER.md`](ANNOTATION_CONVERTER.md) | CVAT ↔ `field-annotation-0.2`: mapping, geometry and rasterisation conventions, errors |
| [`PILOT_CALIBRATION_PROCEDURE.md`](PILOT_CALIBRATION_PROCEDURE.md) | Annotator calibration: scenario cards, calibration set, provisional agreement thresholds (**none measured yet**) |
| [`CVAT_ACCEPTANCE_REPORT.md`](CVAT_ACCEPTANCE_REPORT.md) | End-to-end CVAT UI acceptance (synthetic images): UI export → import → review → adjudication, access tests, credential rotation, network/egress audit, licences, memory |
| [`FIELD_PILOT_LAUNCH_CHECKLIST.md`](FIELD_PILOT_LAUNCH_CHECKLIST.md) | Operational launch checklist separating human approvals [H] from technical tasks [T] (**nothing collected yet**) |
| [`WEB_DATASET_ACQUISITION_REPORT.md`](WEB_DATASET_ACQUISITION_REPORT.md) | Web-sourced supplementary images: sources, counts, distribution, India subset, gaps (**unreviewed, unlabelled**) |
| [`WEB_DATASET_LICENCE_REGISTER.md`](WEB_DATASET_LICENCE_REGISTER.md) | Licence rules, per-category counts, obligations and open legal questions |
| [`WEB_DATASET_REVIEW_GUIDE.md`](WEB_DATASET_REVIEW_GUIDE.md) | How a person reviews relevance, licence and privacy of web images |
| [`WEB_DATASET_HUMAN_REVIEW_PROTOCOL.md`](WEB_DATASET_HUMAN_REVIEW_PROTOCOL.md) | Human relevance review v0.2: review pool, blind contact sheets, blank review CSV, approval gate, open provenance questions (**no human review yet**) |
| [`CORE_DATASET_FREEZE_REPORT_v1.0.md`](CORE_DATASET_FREEZE_REPORT_v1.0.md) | Frozen CDW-Seg segmentation snapshot v1.0: counts, checks, smoke tests, GPU readiness, blockers |
| [`CORE_CDW_SEGMENTATION_DATASET_CARD_v1.0.md`](CORE_CDW_SEGMENTATION_DATASET_CARD_v1.0.md) | Dataset card for the snapshot (generated) |
| [`CORE_CDW_SEGMENTATION_QUALITY_AUDIT_v1.0.md`](CORE_CDW_SEGMENTATION_QUALITY_AUDIT_v1.0.md) | Quality, duplicate and leakage audit of train and val (generated) |
| [`CORE_TRAINING_LAUNCH_INSTRUCTIONS.md`](CORE_TRAINING_LAUNCH_INSTRUCTIONS.md) | Exact commands to verify, inspect and train from the snapshot |
| [`CORE_WEB_DATASET_PROMOTION_REPORT_v0.3.md`](CORE_WEB_DATASET_PROMOTION_REPORT_v0.3.md) | User-adopted web candidates: 32 segmentation, 43 classification, holds, annotation workflow (**0 training-eligible**) |
| [`CORE_E2_REPRODUCTION_REPORT_v1.0.md`](CORE_E2_REPRODUCTION_REPORT_v1.0.md) | E2 seed 123 retrained from the frozen snapshot: bit-identical to the original (validation only) |
| [`GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1.md`](GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1.md) | Preregistered grouped 5-fold cross-validation of the E2 configuration |
| [`CORE_GROUPED_CV_E2_REPORT_v0.1.md`](CORE_GROUPED_CV_E2_REPORT_v0.1.md) | Pooled out-of-fold results, error diagnosis and the proposed next experiment (development data only) |
| [`E5_NONLINEAR_HEAD_EXPERIMENT_v0.1.md`](E5_NONLINEAR_HEAD_EXPERIMENT_v0.1.md) | Preregistration: non-linear head against the E2 linear head, with a 90-epoch control |
| [`CORE_E5_COMPARISON_REPORT_v0.1.md`](CORE_E5_COMPARISON_REPORT_v0.1.md) | E5 results: rejected as a candidate (4 of 8 criteria failed); next experiment proposed |
| [`MAIN_SYNCHRONISATION_REPORT.md`](MAIN_SYNCHRONISATION_REPORT.md) | Pull of the application work into local `main`: restore, decision renumbering and recovery backup |

Dataset metadata, mappings and tools live in [`datasets/`](../../datasets/README.md).

Still to come: an approved material taxonomy beyond the draft one the research model uses. The application-side expectations for the inference contract are in [`../02-architecture/API_CONTRACTS.md`](../02-architecture/API_CONTRACTS.md) §4. They are an evolving shared reference; refine them there, or in `contracts/`, as the AI design develops.

- [`INFERENCE_SERVICE.md`](INFERENCE_SERVICE.md): the local inference service behind the website, its model package, run steps and measurements (D-046).
