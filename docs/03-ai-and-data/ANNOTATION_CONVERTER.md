# Annotation Converter: CVAT ↔ CORE `field-annotation-0.2`

**Tools:** `datasets/tools/field/`:
- `cvat_export.py` (CORE → CVAT);
- `import_cvat.py` (CVAT → CORE);
- `make_masks.py` (derived masks);
- `agreement.py`;
- `cvatlib.py` (the mapping).

**Schema:** [`datasets/manifests/field/pilot-v0.1/annotation.schema.json`](../../datasets/manifests/field/pilot-v0.1/annotation.schema.json). The validator enforces it.
**Pinned input:** CVAT Community **v2.84.0**, export format **"CVAT for images 1.1"**, job or task level.

**Tested against:**
- synthetic exports built in the v2.84.0 layout;
- two **real** v2.84.0 exports of one generated noise image ([platform decision §5](ANNOTATION_PLATFORM_DECISION.md));
- the **native UI export of shapes drawn through the CVAT web UI** (synthetic images; [`CVAT_ACCEPTANCE_REPORT.md`](CVAT_ACCEPTANCE_REPORT.md)). It is kept unmodified as `fixtures/cvat/cvat-2.84.0-ui-drawn-job-export-synthetic.xml`.

It has never been tested on real field annotations, because none exist.

## 1. Canonical format: `field-annotation-0.2`

The guide already defined the format: guide §8, protocol §9, and the `annotation_provenance` template (0.1). **0.2 extends 0.1. It doesn't compete with it.** 0.1 files stay valid and behave exactly as before.

| Addition in 0.2 | Why |
|---|---|
| `regions[].z_order` (int, default 0) | CVAT polygons **cannot have holes**. The docs' own workaround is layering. Higher `z_order` owns overlapping pixels. This **implements** guide §6.2 ("the front object owns the shared pixels"), so the guide is unchanged. Overlap **within one layer** is still an error |
| `regions[].tool_source` | CVAT's shape `source`, which detects AI-assisted shapes and shapes seeded from another annotation |
| `submission {submission_id, submitted_at, export_sha256, submission_record_sha256, label_config_sha256, cvat{…}}` | Ties every revision to the exact export bytes and the coordinator's submission record |
| `derived_from` [submission ids], `adjudication_id` | Link an adjudicated revision to the submissions and the adjudication-log row it resolves |

**Kept from 0.1:**
- one file per revision, `revision` incrementing, never overwritten;
- `annotation_id`, `annotation_pass`, `image_id`, `image_sha256`;
- `coordinate_frame: exif_oriented`, `image_width`/`image_height` = the manifest's `oriented_*`;
- provenance: `annotator_id`, `reviewer_id`, `review_status`, `created_at`, `reviewed_at`, `guide_version`, `taxonomy_version`, `tool`, `tool_version`, `assistance`;
- `image_level`;
- regions with `polygons[{exterior, holes}]`, attributes, `hazard_flags`, `occlusion`, `truncated`, `surface_obscured`, `label_confidence`, `boundary_uncertain`.

Proposed guide v0.2 note: [taxonomy proposal §8](CORE_FIELD_TAXONOMY_PROPOSAL.md).

## 2. Coordinate convention

- **Frame:** EXIF-oriented pixels. The origin is the **top-left corner** of the top-left pixel; x points right, y down.
- **Pixels:** pixel (row r, col c) covers `[c, c+1) × [r, r+1)`.
- **Values:** floats are kept exactly as CVAT exports them (2 decimals).
- **Rings:** implicitly closed. A repeated closing point is tolerated. Vertices may lie within 0.5 px outside the image.
- **Staging removes orientation ambiguity.** CVAT receives already-oriented PNGs, so CVAT's frame and the CORE frame are identical by construction. The importer still requires CVAT `width × height` to equal the manifest's `oriented_width × oriented_height`. A swap (raw frame) is a `dimension_mismatch` error.

## 3. Mapping (CVAT → canonical)

| CVAT | Canonical | Rule |
|---|---|---|
| `<image name>` | `image_id` | The base name must be `fimg-<16 hex>.png`, **and** that staged name must be in the staging register of the submission's batch. Filename alone is never identity |
| Register `original_sha256` | `image_sha256` | Must equal the manifest `checksum_sha256`. If the staged file is present, its sha256 must equal the register's |
| `<polygon label>` | `regions[].label` | Must be a `candidates-0.1` region label (case-sensitive). Never mapped or renamed |
| `points="x,y;…"` | `polygons[0].exterior` | Unchanged values. Validated: ≥ 3 points, finite, within bounds, area ≥ 1 px², no self-intersection |
| `z_order` | `z_order` | Unchanged |
| `group_id` (same label and attributes) | Same layer: one region with several `polygons`. **Different layers** (what the UI produces when each part is brought forward): one region per part, each keeping its `z_order`, all sharing one `instance_id` (`g-…`), with the warning `group_parts_on_layers` | Multi-part objects (guide §6.2). A group mixing labels or attributes is an error |
| `object_type` attribute | `is_region` (`region` → true); `instance_id` = `region_id` for objects | `mixed` is always a region |
| `<subtype key>` | `attributes.<subtype key>` | Only on its class (guide §4.1); value from the guide list |
| `unknown.reason` / `best_guess` | `attributes.reason` / `best_guess` (omitted when `none`) | `reason` left at `__undefined__` is an error |
| `mixed.mixed_components` (text) / `dominant_component` | List (sorted, deduplicated) / value | Every component must be a material id |
| `hz_<flag>` checkboxes | `hazard_flags` [list, guide order] | Flags, never labels. `glass` + `tube_lamp` without `mercury_lamp` is an error |
| `occlusion`, `truncated`, `surface_obscured`, `label_confidence`, `boundary_uncertain` | Same names | CVAT's own `occluded` flag is **not** used; the CORE attribute is authoritative. A conflict gives the warning `occlusion_flag_ignored` |
| `notes` (text) | `attributes.notes` | Rejected if it contains an e-mail, phone number, coordinate pair or URL |
| `source` | `tool_source` | `semi-auto` / `auto` / `consensus` need declared `assistance`. `file` is allowed only in an adjudicated pass |
| `<tag label="image_level">` | `image_level` | Exactly one per image. `segmentation_status` must be chosen. `materials_present` = region materials ∪ `extra_materials_present` |
| `<meta>` owner/assignee/e-mail/URLs | **not copied** | The assignee username is only cross-checked against the submission's `annotator_id` |
| `<dumped>` (local time + offset) | `created_at` and `submission.submitted_at`, in UTC | Deterministic: comes from the export, not the clock |

**Completeness** is checked against the export's own scope, not the whole staging batch, because a job is normally a subset of the batch:
- CVAT exports every frame of the job, annotated or not, so the number of `<image>` elements must equal `<meta><job><size>`;
- if the submission record lists `image_ids`, the export must contain exactly those (`missing_image` / `unexpected_image`).

The batch register is used for identity only.

**Refused:**
- `box`, `polyline`, `points`, `mask`, `ellipse`, `cuboid`, `skeleton`, `track`;
- project-level exports (they mix annotators);
- task-level exports of a task with **more than one job** (possibly several annotators). Export each job;
- interpolation mode;
- labels or attributes that differ from `labels.json` (`label_config_mismatch`).

**`region_id`** is `r-` + sha256(label, z_order, polygons)[:12]. It is content-derived because CVAT 1.1 has no stable shape id, so identical shapes give identical ids. Two identical shapes in one image are a `duplicate_shape` error.

**`annotation_id`** is `fann-` + sha256(`image_id|pass|annotator_id`)[:16], one chain per image, pass and annotator.

## 4. Geometry decisions

| CVAT behaviour | Representation | Loss? |
|---|---|---|
| Overlapping polygons on **different** layers | Kept as drawn, with `z_order`. The higher layer wins at rasterisation | None. The vectors are exactly what the annotator drew |
| A region buried by higher layers | Validator: **error** `region_fully_hidden` (no pixel left); **warning** `region_mostly_hidden` (under half left) | n/a. The UI acceptance test showed how easily a part is sent *to background* by mistake |
| Overlapping polygons on the **same** layer | **Error** (`validator:region_overlap`) | n/a: ambiguous by definition. New CVAT shapes go on the current layer (`zLayer.cur`, `annotation-reducer.ts`), so the annotator must bring the front object forward (`+`) |
| Holes | Not drawable as CVAT polygons. Draw the inner region on a higher layer | None in pixels. The canonical vector stays "outer region + inner region on top" rather than a ring with a hole |
| Shared edges | Allowed. Pixel-centre sampling with half-open edges gives every boundary pixel to exactly one region | None |
| Points at the image border | Within 0.5 px tolerance | None |
| Masks / brush | **Disabled** (all labels are polygon-only) and refused by the importer | Avoided. A pixel-exact mask needs its own geometry type; masks are out of v0.1 |
| AI/OpenCV tools (can't be disabled per label) | Accepted only with declared `assistance`. Full review is still required (guide §6.2) | n/a |

**Occlusion and partial visibility:** annotate the visible extent only, with no amodal completion (guide §6.4). Layering doesn't change this: a lower region's hidden part has no pixels.

## 5. Raster masks (`make_masks.py`)

- **Derived only.** The vector JSON stays authoritative. Each mask has a sidecar that records the source file's sha256.
- **Class table `mask-classes-0.1`:**
  - `0 = no_region`: no polygon covers the pixel. This is **not** background and **not** `unknown`.
  - `1..26` = `fieldlib.REGION_LABELS` in order: 19 materials, `mixed`, `unknown`, `ignore_container`, `ignore_background`, `ignore_unlabelled`, `person`, `vehicle_plate`.
  - These are **annotation ids, not model class ids**. `evaluation_mapping.yaml` maps between the two. Values are classes, **not instances**.
  - Each id is unique (asserted), so there are no collisions.
- **Rasterisation:**
  - Pixel-centre sampling: a pixel is in a polygon iff its centre `(c+0.5, r+0.5)` is inside, using the even-odd rule, so holes work.
  - Edges are half-open: an edge spans `y1 ≤ y < y2`, and a centre exactly on a left edge counts as inside. A 10 × 10 square from (10,10) to (20,20) is exactly 100 pixels (tested).
  - Layers are drawn in ascending `z_order`, so the higher layer wins.
  - A same-layer overlap stops mask generation.
- **One rasteriser.** The same function (`fieldlib.rasterize`) feeds the validator, the scorer and mask generation. It replaced the earlier Pillow fill, which also coloured boundary pixels. No field results existed, so nothing was rescored.
- **Output:** 8-bit PNG, the same size as the oriented image. Deterministic for a given Pillow version. Never overwritten.

## 6. Running the importer

```
python datasets/tools/field/import_cvat.py --export job_12_annotations.zip ^
    --submission C:\core-data\field\core-pilot\v0.1\provenance\cvat\submissions\job12-primary.json ^
    --manifest  C:\core-data\field\core-pilot\v0.1\manifests\manifest.jsonl ^
    --register  C:\core-data\field\core-pilot\v0.1\provenance\cvat\staging-b01.jsonl --dry-run
```

1. **Dry run.** Reads, converts, then runs the **dataset validator's own annotation checks** on the files it would write, so there is one rule set, not two. It prints a readable report: findings by code with examples, and the planned files. It writes nothing.
2. **Without `--dry-run`.** Writes only if there are **zero errors**; otherwise nothing at all.
   - `derived/annotations/<image_id>/<annotation_id>.r<NNN>.json` holds the new revisions (`write_new`, never overwritten).
   - A revision **identical** to the latest one is skipped ("unchanged"), so re-importing the same export is a no-op.
   - The raw export is archived at `provenance/restricted/cvat_exports/<submission_id>.zip`.
   - The report goes to `provenance/imports/<submission_id>.md`.
3. Originals are never opened. Staged copies are only read, to check their hashes.

### Errors (nothing is written)

**Export and submission:**
- `unreadable_export`, `unsupported_export_scope`, `unsupported_mode`;
- `submission_invalid`, `task_mismatch`, `job_mismatch`, `annotator_mismatch`;
- `label_config_mismatch`.

**Image identity:**
- `unknown_image`, `duplicate_export_image`, `filename_collision`;
- `checksum_mismatch`, `staged_file_mismatch`;
- `dimension_mismatch`, `missing_image`, `unexpected_image`, `unannotated_image`.

**Labels and attributes:**
- `unsupported_shape`, `unknown_label`;
- `unknown_attribute`, `invalid_attribute`;
- `missing_image_level_tag`, `image_level_incomplete`;
- `sensitive_text`.

**Geometry:** `invalid_geometry`, `inconsistent_group`, `duplicate_shape`, `validator:region_fully_hidden`.

**Validator** (prefixed `validator:`):
- `region_overlap`, `missing_required_flag`;
- `undeclared_assistance`, `not_independent`;
- `self_review`, `schema_violation`, and the rest of `validate.py`'s annotation errors.

### Warnings

- `export_contains_image_copies` (ignored, never extracted);
- `annotator_unverified` (no job assignee in the export);
- `occlusion_flag_ignored`;
- `shared_boundary_pixels`, `object_below_min_size`, `unresolved_label` (from the validator).

## 7. CORE → CVAT (`cvat_export.py`)

- **`labels`** writes the CVAT "Raw" label JSON, generated from `fieldlib`, which reads `candidates-0.1` and the guide's lists. The stored copy is [`pilot-v0.1/cvat/labels.json`](../../datasets/manifests/field/pilot-v0.1/cvat/labels.json), with sha256 `6d7ac0a8…99590ad`. A test fails if the two drift.
- **`stage`** writes metadata-free, oriented PNG copies named by `image_id`, plus the staging register. Rules:
  - permission must be granted and the privacy review done;
  - the original's checksum must match;
  - the privacy-filtered derivative is used when one exists;
  - each batch is staged once and never overwritten.
- **`annotations`** writes canonical files as CVAT 1.1 XML to seed a new **adjudication** task.
  - Shapes keep `z_order`.
  - Multi-part objects keep one CVAT group: several polygons in one region, or several regions sharing an `instance_id`.
  - The `image_level` tag carries every field: `segmentation_status`, `not_feasible_reason`, `extra_materials_present` (materials present but not drawn), and `notes`. Before the acceptance test, only `segmentation_status` was written.
  - Holes are refused, because CVAT can't represent them.

## 8. Known limitations

- **Annotator identity comes from the submission record, not the drawing.** CVAT doesn't record who drew each shape. The record is cross-checked against the job assignee when the export names one, so job-level exports are preferred.
- **`region_id` follows geometry.** Editing a polygon gives it a new id in the next revision. Compare revisions by pixels or labels, not by region id.
- **`mixed_components` is free text checked against the taxonomy.** CVAT has no multi-select.
- **No masks, boxes or tracks in v0.1.**
- **Real-export verification covered:**
  - API-created shapes;
  - a CVAT upload/export round trip;
  - **UI-drawn shapes exported through the native UI**: annotation, review, adjudication, export, import and validation, all passing ([acceptance report](CVAT_ACCEPTANCE_REPORT.md)).

  The UI input was scripted (Chrome DevTools input events), not typed by a person.
- **The typed order of `mixed_components` is not preserved.** It is stored in taxonomy order as a set; dominance is recorded in `dominant_component`.
- **CVAT issues and comments are not in exports.** Record review outcomes in the adjudication log.
- **Agreement (`agreement.py`) pairs each annotator's original draft submission.** Reviewed revisions are not independent.
