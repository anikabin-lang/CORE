# Field Validation Protocol: CORE India Field Pilot v0.1

**Owner:** AI and data workstream · **Version:** 0.1 · **Date:** 2026-12-03 · **Status:** draft, written **before** any field data exists
**Model under evaluation:** `v0.1-e2-s123` (frozen; [model card](CORE_MATERIAL_SEGMENTATION_MODEL_CARD.md))
**Related:**
- [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md) (labels, identifiers, geometry; unchanged by this protocol);
- [`CORE_FIELD_TAXONOMY_PROPOSAL.md`](CORE_FIELD_TAXONOMY_PROPOSAL.md);
- [`FIELD_DATASET_READINESS_CHECKLIST.md`](FIELD_DATASET_READINESS_CHECKLIST.md);
- [`datasets/manifests/field/pilot-v0.1/`](../../datasets/manifests/field/pilot-v0.1/README.md).

> **No field image has been collected.** This document and its tools prepare the collection. Nothing here is evidence about how the model performs in India, and the model has **not** been validated on Indian data.

---

## 1. Objective

**Question:** how well does the current material-segmentation model, unchanged, perform on real Delhi-NCR construction and demolition imagery? Where does it fail, and how much of the visible material is outside its 9 classes?

**This pilot measures, not improves.**
- The model isn't trained, fine-tuned or recalibrated on field data.
- Its taxonomy, preprocessing and inference defaults don't change.
- Evaluation uses the exact package (`head.safetensors` SHA-256 `8ecdf94e…9af5`; backbone `facebook/dinov2-small` revision `ed25f3a3…`, weights SHA-256 `ae1e99fc…`).
- A future model trained with field data gets a **new version** and a **new, separate** locked evaluation.

**Secondary outputs:**
- what Indian loads actually contain, as visible-area coverage;
- whether the annotation guide works in the field (agreement, `mixed` / `unknown` usage);
- evidence for the taxonomy decisions in [`CORE_FIELD_TAXONOMY_PROPOSAL.md`](CORE_FIELD_TAXONOMY_PROPOSAL.md).

## 2. Collection scope

| Item | Pilot target | Notes |
|---|---|---|
| Photographs | **50–100** real photographs | A pilot, not a statistically representative survey of Indian C&D waste |
| Geography | Delhi-NCR | Report the district only (coarse). Precise locations are restricted |
| Stage | `post-demolition` (loads, piles, debris) | Pre-demolition component imagery is a separate dataset (guide §3) and isn't part of this pilot |
| Environments | demolition sites; construction and renovation sites; C&D collection points; incoming debris loads; sorting areas; storage areas | Recorded per site as `site_kind`, per image as `viewpoint` |
| Not allowed | restricted demolition zones, unsafe positions, entering active work areas, handling material, collecting samples | Safety overrides coverage |

## 3. Site and load diversity

- **Independent sites:** aim for **≥ 3 independent sites**, meaning different operators, contractors or facilities.
  - Several sites are better than many images from one location.
  - Three sites still **isn't enough to establish broad geographic generalisation**; reports must say so.
- **Balance:** aim for no single site to supply more than about half of the images. Not enforced; deviations are reported.
- **Loads:** aim for **several physical loads or piles per site**. About 2–5 photographs per load is plenty. Many near-identical frames add little information and raise leakage risk.
- **Time:** where practical, spread visits over different days and times. This samples lighting and dust conditions.
- **If fewer than 3 independent sites are reached:**
  - the evaluation unit becomes the load (or capture session);
  - every report states: **"site-independent generalisation cannot be assessed"**.

## 4. Material coverage

**Priority:**
1. fired-clay brick;
2. AAC block;
3. fly-ash block;
4. concrete;
5. mortar and plaster;
6. ceramic and vitrified tiles;
7. Kota and other natural stone;
8. timber;
9. ferrous and non-ferrous metal;
10. glass;
11. rigid plastic;
12. plastic film;
13. soil and fines;
14. mixed and unclassified debris;
15. material needing specialist inspection (flags only).

**How each is represented** (guide §4.1, `candidates-0.1`; no new labels):

| Priority material | Label | Subtype attribute | Model `v0.1-e2-s123` class? |
|---|---|---|---|
| Fired-clay brick | `masonry_brick` | `brick_subtype: clay_fired` | **No** |
| AAC block | `masonry_block_other` | `block_subtype: aac` | **No** |
| Fly-ash block | `masonry_block_other` | `block_subtype: fly_ash` | **No** |
| Concrete | `concrete` | `cementitious_subtype: concrete` | Yes |
| Mortar / plaster | `concrete` | `cementitious_subtype: mortar_plaster` | Counted as concrete in the primary row; reported separately too (§13) |
| Ceramic / vitrified tile | `tile_ceramic` | `tile_subtype: ceramic / vitrified / sanitary` | **No** |
| Kota / other stone | `natural_stone` | `stone_subtype: kota / granite / marble / sandstone / other` | **No** |
| Timber | `timber` | — | Yes |
| Ferrous metal | `metal_ferrous` | — | Yes |
| Non-ferrous metal | `metal_nonferrous` | — | **No** |
| Metal, type unclear | `metal_unspecified` | — | Partial (not scored per class) |
| Glass | `glass` | `glass_subtype` | **No** |
| Rigid plastic | `plastic_rigid` | — | Yes |
| Plastic film | `plastic_film` | — | Yes |
| Plastic, type unclear | `plastic_unspecified` | — | Partial (not scored per class) |
| Soil / fines | `soil_fines` | — | Yes (scored 0 IoU on CDW-Seg validation) |
| Mixed debris | `mixed` | `mixed_components`, `dominant_component` | **No** |
| Unidentifiable | `unknown` | `reason` | **No** |
| Specialist inspection | a material label **plus** `hazard_flags` | e.g. `asbestos_suspect` | **No hazard capability** |

**Rules:**
- Don't assume a material will be present.
- Coverage is **counted, not targeted by force**. The validator reports, per label and subtype, the images, sites and independent groups covered.
- A material that isn't found is reported as absent.

## 5. Capture procedure (checklist for the photographer)

**Before the visit:**
- ☐ Signed permission record exists, with its `permission_record_id`.
- ☐ Site pseudonym assigned in the restricted site register.
- ☐ Safety briefing done; PPE worn; restricted zones known.
- ☐ Phone clock set to network time.
- ☐ Camera at original resolution, with HDR / beauty / "AI enhance" filters **off** if the phone allows.
- ☐ **Compatible with the frozen model.** It accepts only **JPEG / PNG / WebP up to 25 MP**, and originals are never re-encoded.
  - On iPhone, set Camera → Formats → **Most Compatible** (JPEG, not HEIC).
  - On Android, use the standard photo mode, not 50 / 108 MP high-resolution modes.
  - The validator marks anything else as an error, because it could never be evaluated.
- ☐ Location tagging off unless the permission record allows GPS.

**For each physical load or pile:**
1. Open a new `capture_session_id`, or continue the visit's session, and note the `load_id` (pseudonymous; the ticket reference stays in the restricted log).
2. Take **one full view** of the whole load from a safe position (truck-bed top-down or oblique, or the whole pile).
3. Take **1–3 further viewpoints** if permitted (another side, a different height).
4. Take **close-ups of visually ambiguous material** (e.g. AAC vs plaster, Kota vs concrete, brick dust), keeping some surrounding context visible.
5. Take **one context image** of the surroundings if useful for interpretation (avoid people and plates).
6. **Avoid bursts** and near-identical repeats. If several frames are taken, keep the best and record that the others exist.
7. Record in the load capture log:
   - viewpoint, lighting, weather, surface condition;
   - approximate distance and camera height if known (otherwise leave blank);
   - anything unusual.
8. Never move, break, wet or clean material to improve a photo. Never photograph by reaching into an active work area.

**Conditions to cover where safe:** daylight; low light (no night work in active areas); dry; wet or monsoon-affected; dusty or hazy; near and far; steep and shallow angles; partial occlusion; large mixed piles; incoming truck inspection views.

**Don't:**
- edit, crop, filter, recolour, rename-in-camera-roll or re-save originals;
- photograph faces or vehicle registration plates deliberately (if unavoidable, record it for privacy review);
- record names, phone numbers or addresses in any file that isn't in `provenance/restricted/`.

## 6. Required metadata

**Formats:**
- **Manifest format:** `field-manifest-0.1`, defined in [`datasets/tools/field/fieldlib.py`](../../datasets/tools/field/fieldlib.py) (`MANIFEST_FIELDS`).
- **Human input:** `templates/image_capture_log.template.csv`.
- **Measured fields** are computed by `build_manifest.py` from the file: SHA-256, size, format, dimensions, EXIF orientation, oriented size, GPS and sensitive-EXIF presence.

| Brief item | Field(s) | Origin |
|---|---|---|
| Site ID | `site_id` (`site-XX` pseudonym), `site_kind` | capture log; real identity only in the restricted register |
| Project ID | `project_id` (`proj-…`) | capture log; often `null` + status `unavailable` |
| Load ID | `load_id` (`load-…`), `pile_id` | capture log |
| Capture session | `capture_session_id` (`sess-…`) | capture log / app |
| Sequence ID | `sequence_index` within the session (guide §1) | capture log / app |
| Image ID | `image_id` = `fimg-` + first 16 hex characters of the file's SHA-256 (deterministic, non-identifying), plus `checksum_sha256` | computed |
| Capture timestamp | `captured_at` (ISO 8601 **with offset**), `captured_at_source` | capture log / app. EXIF times without an offset are **not** converted; the row is flagged instead |
| Camera / device | `device_make`, `device_model`, `app_version` | capture log, else EXIF (`device_source: exif`) |
| Capture conditions | `viewpoint`, `lighting`, `weather`, `surface_condition`, `camera_height_m`, `distance_m` | capture log (guide §2 vocabularies) |
| Annotator identity | `annotator_id` (`ann-XX`) | annotation file |
| Annotation version | `annotation_id`, `revision`, `guide_version`, `taxonomy_version` | annotation file |
| Review status | `review_status`, `reviewer_id`, `reviewed_at` | annotation file |
| Permission | `permission_record_id`, `permission_status` | capture log |
| Privacy | `privacy_review_status`, `privacy_filtered_path`, `gps_in_original`, `sensitive_exif_tags` | capture log + computed |
| Application keys | `organization_id`, `media_asset_id` | `null` + `not_yet_assigned` until the pilot is imported into the application |

**Rules:**
- **Unknown is explicit.** Every nullable field that is `null` must carry `<field>_status` ∈ {`not_recorded`, `unavailable`, `not_yet_assigned`, `withheld_sensitive`, `not_applicable`}. Nothing is reconstructed from appearance (guide §0.4).
- **Evaluation eligibility.** An image can enter `locked_eval` or `dev` only with a real `site_id`, `capture_session_id` and `sequence_index`, and `permission_status: granted`. Otherwise it goes to `excluded`, with the reason.
- **Forbidden in repository manifests:** site or facility names, addresses, coordinates, contact details, people's names, vehicle registrations, free-text notes. The tools reject these columns.
- **Alignment with the application schema.** The pseudonymous ids are pre-application stand-ins:
  - `site_id` ≈ `Site`;
  - `project_id` ≈ `Project`;
  - `load_id` ≈ `IncomingLoad`;
  - images ≈ `MediaAsset`.

  On import into the application they gain real UUIDs. The mapping is kept in restricted storage.

## 7. Permission and privacy requirements

- **No assumed permission.** Publicly visible imagery isn't automatically authorised for AI work. Each site needs a completed and signed [`permission_record.template.md`](../../datasets/manifests/field/pilot-v0.1/templates/permission_record.template.md), covering:
  - photographing, storing and annotating;
  - model evaluation;
  - model training;
  - commercial development;
  - external reviewers;
  - publication;
  - GPS;
  - naming;
  - retention, deletion and withdrawal.

  **The templates grant nothing.** No permission has been obtained, and none may be recorded unless it actually exists. The wording needs legal review before first use.
- **Scope gating:**
  - `permission_status ≠ granted` → the image can't be used for evaluation;
  - training use additionally needs scope item 5;
  - commercial use needs item 6.
- **Privacy controls:**
  - avoid faces and plates;
  - annotate any that appear as `person` / `vehicle_plate` privacy regions;
  - make **privacy-filtered derivatives**: GPS and identifying EXIF stripped, faces and plates blurred. These go in `derived/privacy_filtered/` for ordinary research use.
- **Originals** stay in restricted storage, unmodified.
- **The validator reports sensitive EXIF by tag name only, never by value.** It treats a derivative that still carries GPS or identifying EXIF as an **error**.
- **Never in Git:** personal information, precise coordinates, real site identities or media.
- **Withdrawal or deletion:**
  - set `permission_status: withdrawn`;
  - remove the media and derived files as the record specifies;
  - record the change.

  A withdrawal after a freeze invalidates that freeze. A new freeze is needed, and the change is reported.

## 8. Storage architecture

```text
$CORE_DATA_ROOT/field/core-pilot/v0.1/          (C:\core-data\field\core-pilot\v0.1\, created empty 2026-12-03)
├── original/images/            camera originals; read-only after ingest
├── original/source_metadata/   raw capture-app exports
├── derived/privacy_filtered/   GPS-stripped, blurred copies
├── derived/annotations/        field-annotation-0.1 revisions (append-only)
├── derived/inference/          blind model outputs + run records
├── manifests/                  built manifest, split files
├── reviews/adjudication/       disagreement and adjudication logs
├── reports/                    validation / evaluation reports
└── provenance/
    ├── freezes/                dataset and prediction freeze records
    └── restricted/             site register, signed permissions, named capture logs (named people only)

repo: datasets/manifests/field/pilot-v0.1/     Git-safe metadata only (see its README)
```

**Placement:**
- This follows the brief's `field/` location rather than `datasets/README.md`'s generic `core/`. The deviation is recorded in the pilot README and `datasets/README.md`.
- Field data is CORE-collected (`provenance: core`) and **never** shares a manifest with public datasets.
- The field tools refuse to read under `$CORE_DATA_ROOT/public`, and refuse a data root inside the repository.

## 9. Annotation requirements

- **Guide.** Annotators follow [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md) v0.1 exactly. Proposed changes are collected in the taxonomy proposal §8; they are **not** applied silently.
- **Tool.** CVAT Community v2.84.0, running locally ([`ANNOTATION_PLATFORM_DECISION.md`](ANNOTATION_PLATFORM_DECISION.md), [`ANNOTATION_WORKFLOW_GUIDE.md`](ANNOTATION_WORKFLOW_GUIDE.md)). Its exports are converted by `import_cvat.py` ([`ANNOTATION_CONVERTER.md`](ANNOTATION_CONVERTER.md)).
- **Format.** Annotations use `field-annotation-0.2` ([schema](../../datasets/manifests/field/pilot-v0.1/annotation.schema.json)): one JSON file per revision ([template](../../datasets/manifests/field/pilot-v0.1/templates/annotation_provenance.template.json)). 0.2 adds per-region `z_order` layers, because CVAT polygons have no holes, and submission provenance. 0.1 files stay valid. The format holds:
  - image-level tags (`segmentation_status`, `materials_present`);
  - polygon regions, with holes and multi-part polygons, in the EXIF-oriented frame;
  - attributes, hazard flags, occlusion, truncation and surface state;
  - the provisional `label_confidence` / `boundary_uncertain`;
  - full provenance.
- **Image-level tags for every image.** Polygon segmentation applies wherever feasible. `segmentation_status: not_feasible` images still contribute image-level presence.
- **Double annotation.** A representative subset, **at least 10% of images, sampled across sites** (guide §9), is annotated independently by two annotators (`annotation_pass: primary` / `independent`, different `annotator_id`), then adjudicated (`annotation_pass: adjudicated`).
- **Agreement thresholds stay provisional.** The guide's 0.70 per-class IoU and 20% `mixed`/`unknown` disagreement are marked [A]. They are re-calibrated from pilot agreement data and aren't treated as validated.
- **Ground-truth reference per image.** Use the latest adjudicated revision. Otherwise use the latest reviewed `primary` revision with valid geometry. Drafts, rejected revisions and unreviewed model-assisted annotations are **never** ground truth.
- **Model assistance.**
  - The model under evaluation (`v0.1-e2-s123`) must **not** be used to pre-label locked-evaluation images. That would bias the reference towards its own errors.
  - Other assistance (e.g. SAM) must be recorded in `assistance` and fully reviewed.

## 10. Group-aware split methodology

- **No random image-level splits.** Images that share a site, project, load, session or sequence are kept together.
- **All initial pilot images go to `locked_eval`.** The model never trains on this data. A `dev` collection is created only if enough **independent sites** exist to spare whole sites for it (practically ≥ 5 sites, so that ≥ 3 remain locked). Its uses would be taxonomy work, guide calibration and future model development, never adjusting the evaluation of `v0.1-e2-s123`.
- **Split unit:**
  - `site_id` when ≥ 3 independent sites exist;
  - otherwise `load_id` (or `capture_session_id`), with the explicit statement that site generalisation is **not** assessed.
- **Process:**
  1. A person writes [`split_definition.template.yaml`](../../datasets/manifests/field/pilot-v0.1/templates/split_definition.template.yaml) **before any model output on field images is seen**.
  2. `make_split.py` assigns whole groups and sends ineligible images to `excluded`.
  3. `validate.py --split` must report **no** site, project, load or session leakage, and no near-duplicate pair across `locked_eval` / `dev`.
- **Immutability.** Split files are immutable once a freeze references them.

## 11. Blind evaluation protocol

| Step | Action | Tool / record | Gate |
|---|---|---|---|
| 1 | Collect field images under signed permission | capture logs → `build_manifest.py` | — |
| 2 | Independent human annotation, double annotation subset, adjudication | annotation tool → `field-annotation-0.1` files | annotators never see model predictions on these images |
| 3 | Validate and **freeze** manifest, annotations, split and `evaluation_mapping.yaml` | `freeze.py dataset` (re-runs `validate.py`; **refuses on any error**) | freeze record with SHA-256 of every file and a digest |
| 4 | **Freeze the model package**: verify `SHA256SUMS`, head and backbone hashes | the predictor does this on load; also recorded in step 7 | package must equal `v0.1-e2-s123` |
| 5 | Run the model on `locked_eval` images **without loading annotations** and with **no ROI**, using package defaults | `scripts/ai/run_field_inference.py` (reads only manifest and split) | run record: `annotations_opened: false`, `roi_used: false` |
| 6 | Save predictions (mask, overlay, confidence, JSON per image) with hashes and run metadata | `derived/inference/field-<UTC>/<image_id>/` + `run.json` | outputs never overwritten |
| 7 | **Freeze predictions** | `freeze.py predictions` (hashes all outputs, the run record and the package files; records the dataset-freeze digest) | refuses unless the package head hash equals the one **pinned in `evaluation_mapping.yaml`**, every per-image JSON reports that head and backbone, and the run record shows a blind, ROI-free run against this freeze |
| 8 | Only then score against the annotations | `score.py` (refuses unless both freezes verify, the prediction freeze is later, and the pinned model and blind run record check out again) | report written once |

**After step 8, nothing is changed in response to the results:** no thresholds, taxonomy mappings or ROI rules, and no retraining. Any later analysis is labelled **post hoc**. A class without enough coverage is reported as **insufficient coverage**, with no performance estimate.

**Why no ROI in step 5.** The predictor's mask doesn't depend on the ROI; the ROI only changes the fractions in the per-image JSON. Using an annotation-derived ROI at inference time would leak ground truth into the blind step. So:
- segmentation metrics are computed on annotated pixels;
- composition uses the annotated load region at scoring time only.

## 12. Existing model limitations (designed into the evaluation)

**Model `v0.1-e2-s123`:**
- **Classes:** 9 — skip bin / container, concrete, soil / fines, timber, rigid plastic, plastic film, ferrous metal, textile, gypsum plasterboard.
- **Missing classes:** brick, AAC or other block, tile, natural stone, glass, non-ferrous metal, insulation, paper, bitumen, `mixed`, `unknown`, hazard. There is also **no background class**.
- **Forced labelling:** every pixel is forced into one of the 9 classes. On CDW-Seg validation, about half of unannotated scene pixels were called material, mostly ferrous metal (E2.1).
- **CDW-Seg validation weaknesses:**
  - concrete was read as timber (about 47% of concrete pixels);
  - rigid plastic was read as metal;
  - soil was never predicted correctly.

**How the evaluation handles this** (frozen in [`evaluation_mapping.yaml`](../../datasets/manifests/field/pilot-v0.1/evaluation_mapping.yaml)):
- A ground-truth label is compared with a model class **only when they are identical**.
- Brick is **never** mapped to concrete, AAC is never mapped to concrete, and glass is never mapped to plastic.
- **Out-of-taxonomy materials are measured explicitly.** Each one is a row of a rectangular confusion matrix (ground-truth row × model class), showing what the model calls it.
- A prediction on an out-of-taxonomy pixel is **not** a valid classification. The pixel shares are reported as **out-of-taxonomy share**, not accuracy.
- Composition reports its **unavoidable error floor**, which is the visible share of out-of-taxonomy, mixed and unknown material in the load.

**ROI investigation (conclusion):**
- For the pilot, an explicit ROI is **not needed for blind inference**: segmentation is scored on annotated pixels, and composition on the annotated load region.
- For any deployment-style use on Indian imagery, an operator-drawn load ROI **is necessary** to keep sky, ground and buildings out of composition fractions. `predict_materials.py --roi` exists.
- **An ROI is only a mitigation.** It doesn't give the model a background, unknown or out-of-taxonomy capability, and material inside the ROI that the model doesn't know is still forced into one of its 9 classes.

## 13. Field-validation metrics

All metrics are **visible-area** and computed by `score.py` with the frozen mapping.

| Metric | Definition | Use |
|---|---|---|
| Rectangular confusion matrix | pixels per ground-truth row (label, or label\|subtype) × model class, pooled and per image | primary descriptive output |
| Per-class IoU, precision, recall: **Variant A** (supported region) | only pixels whose ground truth is a supported class | comparable with CDW-Seg validation numbers |
| Per-class IoU, precision: **Variant B** (full annotated region) | false positives include predictions on out-of-taxonomy, review, partially supported and scene pixels | deployment realism |
| mIoU A / B | mean over supported material classes **with sufficient coverage** | headline, always with its CI and coverage list |
| Material pixel accuracy A | correct pixels / supported-material pixels | |
| Out-of-taxonomy share | share of load pixels whose ground truth is out-of-taxonomy, `mixed`, `unknown` or partially supported | how much of the load this model *cannot* label correctly |
| Out-of-taxonomy absorption | for each such row, the distribution of predicted classes | e.g. "brick → concrete X%, timber Y%" (descriptive, never accuracy) |
| Scene predicted as material | share of `ignore_background` pixels predicted as a material class | quantifies the missing background class |
| Concrete by subtype | concrete row split by `cementitious_subtype` | is mortar or plaster recognised as concrete? (descriptive) |
| Composition TVD | per image, ground-truth vs predicted visible-area composition in the annotated load region; image-macro mean | with its **unavoidable floor** (out-of-taxonomy share) |
| Group-bootstrap 95% intervals | 10,000 replicates, seed 20261203. The unit is site if there are ≥ 3 sites in `locked_eval`, otherwise load (labelled) | uncertainty; class-incomplete replicates are excluded and counted |
| Coverage | per label and subtype: images, sites, independent groups, pixels | gate for per-class metrics |

**Coverage gate (provisional):** a class gets per-class metrics only if present in **≥ 3 independent groups** of `locked_eval`. Otherwise only counts are reported. This is based on E2.1, where classes in ≤ 3 validation groups had unusable intervals.

**Hazards:** never scored. The model has no hazard capability, and nothing in the report may imply that it detects or excludes hazards.

## 14. Acceptance criteria

These criteria decide whether the **dataset and the evaluation are valid**. They are **not pass or fail targets for the model**. No model performance threshold is preregistered for this first measurement; its purpose is to measure. Any later deployment decision needs its own preregistered criteria.

**A. Dataset ready to freeze** (all must hold; see the readiness checklist):
1. `validate.py` reports **0 errors**:
   - schema, files, checksums, dimensions, orientation;
   - sequence, load and session nesting;
   - annotation geometry and provenance;
   - split leakage.
2. Every `locked_eval` image has eligible permission (`granted`) and real site, session and sequence ids.
3. Every `locked_eval` image has a reference annotation: reviewed or adjudicated, geometry-valid.
4. ≥ 10% of images independently double-annotated across sites, and adjudicated.
5. Privacy review is complete for every image. Derivatives carry no GPS or identifying EXIF.
6. The split definition and `evaluation_mapping.yaml` were written before any model output on field images was seen.

**B. Evaluation valid** (otherwise the report is marked invalid, and no performance claim is made):
1. The prediction freeze verifies, was made after and against the dataset freeze, and the package hashes equal `v0.1-e2-s123`. Enforced by `freeze.py` and `score.py` against the hashes pinned in the mapping.
2. The run record shows `annotations_opened: false` and `roi_used: false`. Also enforced. The inference runner verifies only the manifest, split and mapping hashes; it never opens annotation files.
3. Nothing listed in the freezes changed before scoring.

**C. Reporting requirements:**
- coverage table;
- site count, and whether site generalisation is assessable;
- Variants A and B;
- out-of-taxonomy share and absorption;
- intervals;
- the explicit statements that the results are visible-area only, about one pilot, and not representative of Indian C&D waste generally.

## 15. Unresolved questions

1. **Access:** which sites will grant written permission for photography and research use, and on what terms (training? commercial?)?
2. ~~Annotation tool and export path.~~ **Resolved 2026-12-03 (proposed, D-042):** CVAT Community v2.84.0 locally, plus `import_cvat.py` → `field-annotation-0.2`. It has been verified with a generated image only. The first real session should start with a dry-run import.
3. **Coverage:** whether ≥ 3 independent sites are reachable. If not, only load-level conclusions are possible.
4. **Ground truth for ambiguous materials:**
   - can annotators reliably separate AAC from plaster, mortar from concrete, and Kota from concrete in photos?
   - how should close-up verification be recorded without sampling?
5. **Container semantics:** truck bodies and floors vs CDW-Seg skip bins. `ignore_container` is scored, but its meaning may differ.
6. **Privacy policy:** CORE's organisation-level privacy policy is still an open question (`FILE_STORAGE_AND_MEDIA.md` §7). Blurring method and retention periods need an owner.
7. **Legal review** of the permission template.
8. **Calibration** of the guide's provisional agreement thresholds and of the coverage gate (3 groups), from pilot data.
9. **Mass:** whether paired weighbridge and sorted-fraction data can be collected for a subset (guide §7). Not part of this pilot's metrics.
