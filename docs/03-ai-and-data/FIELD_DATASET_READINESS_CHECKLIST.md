# Field Dataset Readiness Checklist: India Field Pilot v0.1

**Use:** tick in order. A stage starts only when the previous stage is complete. "Tool" means the item is checked automatically. Protocol: [`FIELD_VALIDATION_PROTOCOL.md`](FIELD_VALIDATION_PROTOCOL.md).

**Current state (2026-12-03):**
- Stage 0 is done.
- Stages 1–7 haven't started.
- **No field images exist.**

## Stage 0: Infrastructure (done 2026-12-03)

- [x] Protocol, taxonomy proposal and this checklist written.
- [x] Templates in `datasets/manifests/field/pilot-v0.1/templates/` (header or placeholder only).
- [x] Preregistered draft `evaluation_mapping.yaml`.
- [x] External storage tree `C:\core-data\field\core-pilot\v0.1\` created, empty.
- [x] Tools: `build_manifest`, `validate`, `make_split`, `freeze`, `score`, `run_field_inference`. Synthetic tests pass.
- [x] Model `v0.1-e2-s123` package unchanged (`SHA256SUMS` verifies).

## Stage 1: Before any site visit

- [ ] Permission template reviewed by someone qualified (legal or compliance).
- [ ] Owner named for CORE privacy decisions: blurring method, retention, deletion.
- [x] Annotation tool chosen (CVAT Community v2.84.0, proposed D-042); converter to `field-annotation-0.2` written and tested on synthetic and real CVAT exports of a generated image (2026-12-03). See [`ANNOTATION_WORKFLOW_GUIDE.md`](ANNOTATION_WORKFLOW_GUIDE.md).
- [x] CVAT end-to-end UI acceptance passed on synthetic images; admin password rotated into Windows Credential Manager; egress-restricted configuration added ([`CVAT_ACCEPTANCE_REPORT.md`](CVAT_ACCEPTANCE_REPORT.md), 2026-12-03). Launch items: [`FIELD_PILOT_LAUNCH_CHECKLIST.md`](FIELD_PILOT_LAUNCH_CHECKLIST.md).
- [ ] CVAT organisation, pseudonymous accounts (`ann-XX`, `rev-XX`, Worker role) and the project created from `cvat/labels.json` (workflow guide §3).
- [ ] Annotators trained on guide v0.1: [`PILOT_CALIBRATION_PROCEDURE.md`](PILOT_CALIBRATION_PROCEDURE.md) stages A–B done; calibration groups chosen (stage C).
- [ ] Candidate sites identified. Aim for ≥ 3 independent operators or facilities.
- [ ] For **each** site:
  - [ ] signed permission record stored in `provenance/restricted/permissions/`;
  - [ ] `permission_record_id` assigned;
  - [ ] pseudonym `site-XX` in the restricted site register.
- [ ] Safety briefing and PPE arranged; no restricted demolition zones.

## Stage 2: Capture (per visit)

- [ ] Phone clock correct; original resolution; enhancement filters off; location off unless permitted.
- [ ] **JPEG (not HEIC), at most 25 MP:** iPhone "Most Compatible"; Android standard mode. The frozen model can't read anything else.
- [ ] Capture checklist followed (protocol §5): full view, extra viewpoints, ambiguous close-ups, context, no bursts.
- [ ] Load capture log and image capture log filled the same day. Unknown values left **blank**, not guessed.
- [ ] No names, addresses, phone numbers or plates in any non-restricted file.
- [ ] Originals copied unmodified into `original/images/site-XX/…`, with a second backup.

## Stage 3: Ingest and privacy

- [ ] `build_manifest.py` succeeds: no missing files, no exact duplicate bytes, no forbidden columns.
- [ ] `validate.py --manifest`: 0 errors. Warnings reviewed:
  - [ ] near-duplicates across groups;
  - [ ] GPS or sensitive EXIF;
  - [ ] ineligible images.
- [ ] Privacy review done for every image (`privacy_review_status` ≠ `not_reviewed`).
- [ ] Privacy-filtered derivatives made where needed. The validator shows no sensitive EXIF in derivatives.

## Stage 4: Annotation

- [ ] Every image has image-level tags. Polygons wherever feasible.
- [ ] ≥ 10% of images, sampled across sites, independently double-annotated by different annotators.
- [ ] Disagreements adjudicated and logged with the adjudication template.
- [ ] Model `v0.1-e2-s123` **not** used to pre-label locked-evaluation images; any other assistance recorded and reviewed.
- [ ] `validate.py --annotations`: 0 errors. Every image has a reviewed or adjudicated reference.
- [ ] Agreement statistics computed and compared with the guide's **provisional** thresholds. Findings recorded for guide v0.2.

## Stage 5: Split and freeze (before any model output on field images is seen)

- [ ] Split definition written by a person; unit = `site_id` if ≥ 3 independent sites exist.
- [ ] `make_split.py` run. `validate.py --split`: no site, load or session leakage, no near-duplicate leakage.
- [ ] `evaluation_mapping.yaml` reviewed one last time, and its `status` updated to frozen-with-dataset.
- [ ] `freeze.py dataset` succeeds. The record is stored, and a Git-safe copy is placed in the repo.
- [ ] Coverage table read: classes below the provisional threshold noted as **insufficient coverage**.

## Stage 6: Blind inference and prediction freeze

- [ ] `run_field_inference.py` run. The run record shows `annotations_opened: false`, `roi_used: false` and the package `v0.1-e2-s123`.
- [ ] `freeze.py predictions` succeeds, against the stage-5 dataset freeze.
- [ ] Nobody has inspected predictions before this freeze.

## Stage 7: Scoring and reporting

- [ ] `score.py` succeeds (both freezes verify).
- [ ] The report includes:
  - [ ] coverage;
  - [ ] site count and whether site generalisation is assessable;
  - [ ] Variants A and B;
  - [ ] out-of-taxonomy share and absorption;
  - [ ] scene-as-material;
  - [ ] composition TVD with its floor;
  - [ ] intervals.
- [ ] No thresholds, mappings or model changes made after seeing results; any extra analysis labelled post hoc.
- [ ] The report states:
  - [ ] the results are visible-area only;
  - [ ] it covers one pilot and isn't representative;
  - [ ] there is no hazard capability.
- [ ] Model card updated with field results, without claiming general Indian validation.
