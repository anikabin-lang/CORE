# Web Dataset Human Review Protocol (v0.2)

**Date:** 2026-12-04 · **Owner:** AI and data (Anika).
**Status:** prepared. **No human review has happened.** No image is approved, labelled or annotated.
**Replaces:** the decision-recording steps of [`WEB_DATASET_REVIEW_GUIDE.md`](WEB_DATASET_REVIEW_GUIDE.md) (v0.1). Its rejection and privacy advice still applies.

## 1. Workspace (outside Git)

`C:\core-data\web-acquisition\v0.1\human-review\v0.2\`

| File | Use |
|---|---|
| `human_review.csv` | **Blank template.** One row per pool image; only `image_id` and `sha256` are filled. Copy it before editing |
| `sheets\` | 21 contact sheets. Each cell shows only a position and `image_id` |
| `review_index.jsonl` | Traceability: sheet and position, source record, image file, source page, licence, attribution, provenance flags, duplicate group |
| `pool_exclusions.jsonl` | Every excluded image with its reason |
| `flag_clearances.csv` | Where a person records that a provenance question has been resolved |
| `validation_report.json`, `source_hashes.json` | Checks, and hashes of the source files at preparation time |

The original records, photographs, `review_manifest.csv` (with the automated triage) and `candidates.jsonl` are not modified.

**Keep it blind.** `review_index.jsonl` also holds the automated triage and source-stated location hints. Don't read them before deciding.

## 2. The review pool

| | Count |
|---|---|
| Downloaded images | 439 |
| Effective category `requires_legal_review` (excluded) | 30 (includes 5 reclassified after download) |
| Effective category eligible | 409 |
| Excluded for an individual licence conflict | 2 |
| **Review pool** | **407** |
| Of which carry an open provenance flag | 24 |

**The two individual exclusions:**
- a file labelled public domain whose source description states a copyright with all rights reserved;
- a four-panel figure from a journal article, possibly containing third-party images, and not a photograph.

Their ids and reasons are in `pool_exclusions.jsonl`. The effective category comes from the records plus `licenses/reclassified.jsonl`, **never from the folder**: five excluded files still sit in `originals/`.

**The pool includes everything the automated triage marked unsuitable.** That triage is unverified and must not pre-filter the human review.

## 3. Contact sheets

Groups follow the **search query or Commons category that retrieved each image**, through a fixed mapping in `human_review.py`. File names, descriptions, keyword topics and pixels play no part. An image found by several queries appears once.

**A group is not a material label.** Many images will not match their group.

| Group | Images | Sheets |
|---|---|---|
| Mixed demolition debris | 218 | 9 |
| Concrete and reinforcement | 15 | 1 |
| Brick and masonry | 36 | 2 |
| Timber | 0 | 0 |
| Metals | 32 | 2 |
| Plastics | 24 | 1 |
| Glass and ceramics | 1 | 1 |
| Incoming loads and skips | 34 | 2 |
| Recycling facilities | 46 | 2 |
| Uncertain or miscellaneous | 1 | 1 |

Timber is empty because no eligible image was retrieved by a wood-specific query. Timber may well be visible in other groups.

## 4. How to complete the review

1. Copy `human_review.csv` to `human_review_<your pseudonym>.csv`. Never edit the template.
2. Work sheet by sheet. For each image, **open the original** (`review_index.jsonl` gives `image_path` by `image_id`; the file name is the `image_id` in `originals\`). Thumbnails are not enough to judge materials.
3. Fill that image's row. Rows you haven't reached stay completely blank.
4. Save as CSV UTF-8. If a spreadsheet program reformats `review_timestamp`, set the column to text.
5. Validate:
   ```
   set CORE_DATA_ROOT=C:\core-data
   python datasets/tools/web_acquisition/human_review.py approve --csv <your file>
   ```
   Any problem means **nothing is written**. Fix the listed rows and run it again. Partial reviews are fine: blank rows are reported as pending.

### Fields

| Field | Allowed values | Needed when |
|---|---|---|
| `image_id`, `sha256` | Prefilled. Don't change | always |
| `human_decision` | `accept` · `reject` · `unsure`; blank = not yet reviewed | always, once reviewed |
| `primary_scene_type` | `mixed_demolition_debris` · `concrete_and_reinforcement` · `brick_and_masonry` · `timber` · `metals` · `plastics` · `glass_and_ceramics` · `incoming_loads_and_skips` · `recycling_facilities` · `uncertain_or_miscellaneous` | accept |
| `visible_materials` | [Guide §4.1](ANNOTATION_GUIDE.md) ids, `mixed` or `unknown`, joined with `+` (e.g. `concrete+metal_ferrous`). **Only what you can see** | accept with polygon or image-level `yes` |
| `polygon_annotation_suitable` | `yes` · `no`: material regions are visible and large enough to outline | accept |
| `image_level_suitable` | `yes` · `no`: materials identifiable for the whole image | accept |
| `component_detection_suitable` | `yes` · `no`: intact doors, windows, fixtures or structural parts | accept |
| `relevance_notes` | Free text. Record `people`, `plates`, `watermark` or `duplicate of <image_id>` here. No names or other personal details | as needed |
| `reviewer` | `rev-XX` pseudonym | any decision |
| `review_timestamp` | ISO 8601 with time zone, e.g. `2026-12-05T10:00:00+05:30` | any decision |

An `accept` needs at least one suitability `yes`. When unsure whether an image is acceptable, use `unsure`; it never enters the approved pool.

### Reject when

- it isn't a real photograph;
- no construction material or waste relevant to CORE is visible;
- people, victims or a ceremony are the subject, including war and disaster scenes of that kind;
- a watermark or overlay covers the material;
- it is too blurred, dark or distant;
- it repeats another image (note which one).

## 5. The approval gate

`approve` writes `approved\approved_pool_<time>.jsonl`, the **only** list any later work may use. It contains `accept` rows that pass all of these:

- the id is in the review pool **and** still eligible when `approve` runs (a later reclassification blocks it);
- the `sha256` matches the record;
- every value is valid, and no id is listed twice;
- every provenance flag has a clearance row;
- no row carries an AI screening mark: a `rev-AI…` reviewer (reserved for machines) or the "AI-assisted screening" note.
  If you start from an AI screening file, set your own `reviewer` and `review_timestamp` **and rewrite `relevance_notes`**, only on rows you checked.

**Approval is not training readiness.** See [`TRAINING_READINESS_AUDIT.md`](TRAINING_READINESS_AUDIT.md).

Quarantined, excluded, reclassified and unknown ids are refused, and the whole submission is rejected. These refusals are covered by tests (`datasets/tools/tests/test_web_human_review.py`).

**Limits.** The gate protects only work that reads the approved pool. It can't stop someone copying files out of `originals\` by hand. It can't tell whether the person in `reviewer` really did the review.

**Approval is relevance approval only.** It is not legal clearance, privacy clearance or annotation. A recorded `people` or `plates` note still needs a privacy decision before annotation.

## 6. Provenance flags (24 images)

A flagged image can be reviewed and accepted, but stays out of the approved pool until someone adds a row to `flag_clearances.csv` (`image_id, provenance_flag, cleared_by, cleared_utc, basis`). Don't clear a flag without checking the source.

| Flag | Images | Question to resolve |
|---|---|---|
| `pd_mark_applied_by_flickr_uploader` | 8 | A "Public Domain Mark" is a statement by an uploader, not a dedication. Did they hold the rights? |
| `pd_mark_statement_from_collection` | 8 | Historical collection images with a PD Mark and no stated jurisdiction basis |
| `reupload_from_social_media` | 6 | Credited to social-media posts of public agencies. Does the agency's licence cover them? |
| `own_work_claim_cites_third_party_website` | 1 | "Own work" with a link to an outside website: possible copy |
| `sensitive_justice_department_release` | 1 | From a sensitive official document release. Should CORE hold it at all? |

## 7. Other unresolved licence and provenance matters

These apply to the whole pool, not to particular flagged files:

- **No source page has been checked by a person.** Licences come from Commons' machine-readable fields as retrieved on 2026-12-03/04, and may have changed since.
- **About 200 pool images were imported from Flickr.** We rely on Commons' review records.
- **Public-domain claims** are often jurisdiction-specific (US government works, expired terms). 128 eligible downloads were classed public domain.
- **Template text** such as "This tag does not indicate the copyright status of the attached work" appears on some US government images. It was judged a template artefact, not a conflict; confirm during review.
- **People appear in many images.** Copyright licences don't cover privacy or personality rights.
- **Location is unverified.** No image has an Indian (or other) location verified by a person; source descriptions and coordinates are hints only. The review CSV deliberately has no location field.
- **Legal questions** from the [licence register](WEB_DATASET_LICENCE_REGISTER.md) §5 remain open.

## 8. Validation (at preparation)

All checks passed:
- pool ids unique and equal to the current eligible records minus the exclusions;
- no quarantine-category, quarantine-folder, reclassified or excluded id in the pool;
- every pool file present and matching its SHA-256;
- CSV, index and sheets describe the same 407 images, each exactly once;
- every human cell blank;
- source records, manifests and triage unchanged.

Re-run any time with `human_review.py check`. After review starts it still checks the blank template.

## 9. After review

Annotation of approved web images **cannot** use the field pipeline (`cvat_export.py`, `import_cvat.py`, `annotation.schema.json` require field ids and permission records). It needs a separate decision. Nothing here creates field ids or permission records, or changes the field schema or importer.
