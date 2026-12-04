# Field Pilot Launch Checklist: CORE India Field Pilot v0.1

**Purpose:** the operational list of everything that must happen before, and while, the first real field photographs enter the pilot.

**Related documents:**
- [`FIELD_DATASET_READINESS_CHECKLIST.md`](FIELD_DATASET_READINESS_CHECKLIST.md): the stage-by-stage data checklist, which this one feeds;
- [`FIELD_VALIDATION_PROTOCOL.md`](FIELD_VALIDATION_PROTOCOL.md);
- [`ANNOTATION_WORKFLOW_GUIDE.md`](ANNOTATION_WORKFLOW_GUIDE.md).

**State on 2026-12-03:**
- **Technical:** ready as verified with scripted browser input; **one human UI pass is still required** (§E). See [`CVAT_ACCEPTANCE_REPORT.md`](CVAT_ACCEPTANCE_REPORT.md).
- **Legal, privacy, field:** not started.
- **No field photographs, permissions, sites or annotations exist.**
- This checklist contains no site names, people or records, and none may be added to it. Filled-in records belong in `C:\core-data\field\core-pilot\v0.1\provenance\restricted\`.

Each item is marked:
- **[H]**: a decision or act that needs human approval or a signature;
- **[T]**: a technical task that can be done and verified with the tools.

## A. Governance and legal: before any site contact

- [ ] **[H]** Legal review of the permission template ([`permission_record.template.md`](../../datasets/manifests/field/pilot-v0.1/templates/permission_record.template.md)). It covers the ten scope items, including model research use, commercial use, GPS, naming, retention, deletion and withdrawal.
- [ ] **[H]** Appoint a **privacy owner**. They decide:
  - [ ] the blurring and filtering method for people, plates and signage;
  - [ ] retention and deletion periods;
  - [ ] whether to block Google Fonts in annotators' browsers, and whether to switch off Docker Desktop usage statistics (acceptance report §5);
  - [ ] who may access `provenance/restricted/`.
- [ ] **[H]** Licence review (acceptance report §6): AGPL Grafana, the **Docker Desktop subscription** status for CORE, MPL Vector.
- [ ] **[H]** Decide D-042: accept or amend it (acceptance report §10).
- [ ] **[H]** Approve the **egress-restricted** CVAT configuration as mandatory (recommended).

## B. Sites and permissions

- [ ] **[H]** Identify candidate sites. Aim for **≥ 3 independent operators or facilities** (protocol §3). With fewer, only load-level conclusions are possible, and reports must say so.
- [ ] **[H]** For **each** site:
  - [ ] a **signed** permission record, covering photography, storage, annotation, evaluation, and model research use where agreed;
  - [ ] the record stored in `provenance/restricted/permissions/`;
  - [ ] `permission_record_id` (`perm-…`) assigned.

  Nothing is photographed before the record is signed. A record is never created on someone's behalf.
- [ ] **[H]** A pseudonymous site identifier (`site-XX`) assigned in the **restricted** site register. Real names and addresses appear only there.
- [ ] **[T]** Confirm that no real site name, address, coordinate, phone number or person's name appears in any non-restricted file (`validate.py` forbidden-key and sensitive-text checks).

## C. People and accounts

- [ ] **[H]** Name the coordinator, at least 2 annotators and a reviewer/adjudicator. The reviewer is never the annotator of the same submission.
- [ ] **[T]** CVAT organisation `core-pilot`, and one account per person:
  - usernames `ann-XX` / `rev-XX`;
  - e-mail `…@core-pilot.invalid`;
  - unique passwords, never shared;
  - role **Worker**.
- [ ] **[H]** Move the CVAT admin credential (now in Windows Credential Manager, `CORE/cvat/core-admin`) into the approved password manager.
- [ ] **[T]** The restricted register mapping pseudonym to person exists, and only the privacy owner and coordinator can read it.

## D. Approved annotation configuration

- [ ] **[T]** Project created from [`cvat/labels.json`](../../datasets/manifests/field/pilot-v0.1/cvat/labels.json), unedited. The importer rejects any drift.
- [ ] **[H]** Annotation guide v0.1 confirmed for the pilot. Any change goes to guide v0.2 with a version bump.
- [ ] **[T]** CVAT started with `docker-compose.core.yml` **and** `docker-compose.egress.yml`. Check:
  - `127.0.0.1:8080` only;
  - `cvat_cvat` network `internal=true`;
  - the share points at `…\v0.1\derived\cvat_staging`, read-only.
- [ ] **[T]** After any CVAT upgrade, re-run the acceptance harness ([`datasets/tools/field/cvat/acceptance/`](../../datasets/tools/field/cvat/acceptance/README.md)) before real use.

## E. Annotator training and calibration

- [ ] **[H]** Stage A: scenario cards answered and discussed ([`PILOT_CALIBRATION_PROCEDURE.md`](PILOT_CALIBRATION_PROCEDURE.md) §3).
- [ ] **[H]** **Required gate before the first real batch:** one person does a short session (about 10 minutes) **by hand** on synthetic images: draw, bring a shape to the front, group two parts, set attributes and a hazard flag, add the tag, complete the job. The coordinator exports it and runs an `import_cvat.py` dry run with 0 errors. The 2026-12-03 acceptance used scripted input only.
- [ ] **[T]** Stage B: tool practice on synthetic images in a throwaway project, which is then deleted.
- [ ] **[H]** Choose the calibration set from the first real photographs:
  - 10–15 images, made of 2–3 whole loads from at least 2 sites;
  - **excluded** from the locked validation set;
  - record the deviation from guide §9.1.
- [ ] **[H]** Stage C, material-label calibration, run on real images, with the adjudicated reference recorded. Agreement thresholds stay **provisional**.

## F. Capture (each field day)

- [ ] **[H]** Safety briefing and PPE. No restricted demolition zones.
- [ ] **[T]** Phone settings:
  - **JPEG (not HEIC), ≤ 25 MP**;
  - correct clock;
  - filters off;
  - location off unless the permission allows GPS.
- [ ] **[H]** Capture following protocol §5: full view, extra viewpoints, ambiguous close-ups, no bursts. No people's faces or plates where avoidable.
- [ ] **[H]** **Daily provenance:**
  - the load capture log and image capture log filled in the **same day**;
  - unknown values left blank, never guessed;
  - the photographer recorded as an `op-XX` pseudonym.
- [ ] **[T]** Originals copied unmodified into `original/images/site-XX/…`, with a second backup in restricted storage.

## G. Ingest, privacy filtering and manifest

- [ ] **[T]** `build_manifest.py` succeeds, and `validate.py --manifest` reports 0 errors.
- [ ] **[H]** Privacy review of every image (`privacy_review_status` ≠ `not_reviewed`), and filtered derivatives made where needed, using the privacy owner's method.
- [ ] **[T]** `cvat_export.py stage` refuses no image for an unexpected reason. Staged copies carry no EXIF or GPS (verified in the acceptance test).

## H. Annotation, review, adjudication

- [ ] **[T]** One task per annotator and pass. Double-annotation tasks are created from the share and never seeded.
- [ ] **[T]** Every submission is exported per **job**, with a submission record, a dry run, then the import. Never edit after export.
- [ ] **[H]** Review in the validation stage. Issues are recorded, and outcomes go into the adjudication log.
- [ ] **[T]** `agreement.py` run on original drafts. ≥ 10% double annotation across sites.
- [ ] **[H]** Adjudication decisions logged with reasons.
- [ ] **[T]** `validate.py --annotations` reports 0 errors, and every image has a reviewed or adjudicated reference.

## I. Final blind-inference readiness

- [ ] **[H]** Split definition written by a person: site-level if ≥ 3 independent sites, with calibration loads excluded.
- [ ] **[T]** `make_split.py`, then `validate.py --split`: no leakage.
- [ ] **[H]** `evaluation_mapping.yaml` reviewed one last time and frozen with the dataset. No change after predictions are seen.
- [ ] **[T]** `freeze.py dataset` succeeds.
- [ ] **[T]** **CVAT stopped** before inference. Inference and CVAT never run at the same time on this laptop (acceptance report §7).
- [ ] **[T]** `run_field_inference.py` (blind, no ROI) → `freeze.py predictions` → `score.py`.
- [ ] **[H]** Report reviewed. It must state:
  - visible-area only;
  - one pilot, not representative;
  - no hazard capability;
  - site generalisation assessable only with ≥ 3 sites.

**No claim of validation on Indian data** before section I is complete.
