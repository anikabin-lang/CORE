# datasets/

**Owner:** AI and data workstream (Anika) · **Status:** Phase 0B (AI). Manifests exist for CDW-Seg v1 and CODD v3 (see `docs/03-ai-and-data/DATASET_INGESTION_REPORT.md`).

This directory holds **metadata only**: dataset descriptors, manifests, class maps and split definitions. Images, videos, masks, annotation exports and model outputs **never** go into Git. Public dataset evaluation is in [`docs/03-ai-and-data/DATASET_AUDIT.md`](../docs/03-ai-and-data/DATASET_AUDIT.md), [`DATASET_INGESTION_REPORT.md`](../docs/03-ai-and-data/DATASET_INGESTION_REPORT.md) and [`DATASET_EVALUATION_REPORT.md`](../docs/03-ai-and-data/DATASET_EVALUATION_REPORT.md). Annotation of CORE-collected data follows [`ANNOTATION_GUIDE.md`](../docs/03-ai-and-data/ANNOTATION_GUIDE.md).

## 1. Where data actually lives

- All dataset files live **outside the repository**, under a local or remote data root set by the `CORE_DATA_ROOT` environment variable, for example `~/core-data` on macOS or `D:/core-data` on Windows.
- `datasets/raw/` and `datasets/processed/` are git-ignored as a safety net only. Don't rely on them; use `CORE_DATA_ROOT`.
- Never commit: media, archives (`.zip`, `.tar`), annotation dumps, model weights, generated predictions, credentials or signed URLs. Text metadata (manifests, split files) may be a few MB. Any binary file almost certainly doesn't belong here.

## 2. Directory conventions

```text
datasets/
├── README.md
├── manifests/
│   ├── public/                         # third-party research datasets
│   │   └── <dataset_id>/<version>/
│   │       ├── dataset.yaml            # source, licence, provenance, files_root (required)
│   │       ├── manifest.jsonl          # one line per image
│   │       ├── splits/<split_id>.jsonl # group-aware split assignments (+ .summary.json)
│   │       ├── review/                 # human review decisions used as split evidence
│   │       └── reports/                # evaluation.json / evaluation.md (generated, metadata only)
│   ├── core/                           # CORE-collected data (metadata only; see §6)
│   └── field/pilot-v0.1/               # CORE field-validation pilot (provenance: core; see §6)
│       └── <collection_id>/<version>/...
├── mappings/                           # source labels → CORE candidate categories (draft, per dataset version)
│   ├── core_candidate_categories.yaml
│   └── <dataset_id>-<version>.yaml
└── tools/                              # ingestion, audit, manifest, split and evaluation scripts (Python)
    └── tests/                          # unit tests on synthetic fixtures
```

Data root layout (outside git):

```text
$CORE_DATA_ROOT/
├── public/<dataset_id>/<version>/original/archives/        # untouched downloads, exactly as published
├── public/<dataset_id>/<version>/original/source_metadata/ # publisher records (API JSON, file listings)
├── public/<dataset_id>/<version>/original/extracted/       # byte-for-byte extraction; never edited
├── public/<dataset_id>/<version>/derived/    # converted formats, resized images
├── work/<dataset_id>/<version>/               # audit outputs (inventory, duplicates, annotation audit)
├── core/<collection_id>/<version>/...
└── field/core-pilot/v0.1/...                   # field-validation pilot (original/, derived/, provenance/restricted/ ...)
```

Manifest paths are relative to the `files_root` declared in `dataset.yaml`, which is itself relative to `$CORE_DATA_ROOT`.

- `dataset_id` is lowercase kebab-case, e.g. `cdw-seg`, `codd`.
- `version` is the **upstream** version, e.g. `v1` for Figshare v1 or `v3` for Mendeley v3. Derived conversions never overwrite originals.

## 3. `dataset.yaml` (required for every dataset)

```yaml
id: cdw-seg
name: CDW-Seg
version: v1
provenance: public            # public | core
source_url: https://doi.org/10.6084/m9.figshare.28573229
paper_doi: 10.1038/s41597-025-05243-x
licence:
  spdx: CC0-1.0               # SPDX id, or "NONE-STATED" if the source gives none
  url: https://creativecommons.org/publicdomain/zero/1.0/
  commercial_use: allowed     # allowed | attribution-required | not-allowed | unknown
  attribution: "Sirimewan et al., Scientific Data (2025)"
  verified_on: 2026-12-02
  verified_from: Figshare API metadata
accessed_on: 2026-12-02
downloads:
  - file: Original_Images_and_Annotation_Files.zip
    bytes: 2303450291
    sha256: <computed on download>
domain:
  geography: Melbourne, Australia
  scene: skip bins at construction sites
  stage: post-demolition       # post-demolition | pre-demolition
annotation:
  types: [semantic_mask, instance_mask]
  formats: [pascal_voc, coco]
known_limitations:
  - no mixed/unknown class
  - split grouping not documented
```

**A dataset with `commercial_use: unknown` or `not-allowed` must not be downloaded into shared CORE storage or used for training.** It may be listed for reference only.

## 4. `manifest.jsonl` (one JSON object per line, per image or frame)

| Field | Required | Notes |
|---|---|---|
| `source_image_id` | ✅ | Stable ID from the source, unique within the dataset version (e.g. `training/1` for CODD) |
| `dataset_id`, `dataset_version` | ✅ | |
| `relative_path` | ✅ | Image path relative to `files_root` (see `dataset.yaml`) |
| `checksum_sha256` | ✅ | Of the original image file |
| `image_width`, `image_height`, `image_format` | ✅ | As decoded, in pixels |
| `annotation_path` (+ `annotation_sha256` where per-image) | if labelled | Format is declared in `dataset.yaml` |
| `source_classes` | if labelled | Source-native labels with instance counts, unchanged |
| `instances` | if labelled | Instance count from the primary annotation format |
| `source_split` | ✅ | Split as published by the source, or `null` if none is published |
| `group_id` | ✅ | **Only** a site / pile / sequence key provided by the source; otherwise `null` with `group_id_status`. Inferred groupings live in split files (`inferred_group`), never here |
| `licence`, `provenance` | ✅ | SPDX id; `public` or `core` |
| `stage` | ✅ | `post-demolition` or `pre-demolition`. Never mix the two in one training set |
| `capture_*` | optional | e.g. EXIF capture time and device, when present |
| `flags` | optional | Audit findings, e.g. `object_reoccurs_across_source_splits`, `perceptual_near_duplicate` |

## 5. Splits: group by site, pile and sequence

- **Never use random image-level splits** when several images can come from the same site, skip, pile, truck load or capture sequence. Near-identical views leak across splits and inflate scores.
- Assign each `group_id` wholly to one split. Prefer holding out entire **sites or facilities** for test, and also hold out **time periods** for CORE-collected data.
- For public datasets without grouping metadata:
  1. Try to recover groups from filenames, EXIF timestamps or GPS, or near-duplicate clustering.
  2. Record the method in `splits/<split_id>.jsonl`'s header or in `dataset.yaml`.
  3. Report results on **both** the official split (for comparability) and the grouped split (for realism), labelled clearly.
- Split files list `item_id → split`, and are versioned and immutable once results have been reported on them.

## 6. Public data vs CORE-collected data

| | Public research data | CORE-collected data |
|---|---|---|
| Location | `manifests/public/`, `$CORE_DATA_ROOT/public/` | `manifests/core/`, `$CORE_DATA_ROOT/core/` (later, an organisation-scoped bucket) |
| Licence | As published (see `dataset.yaml`) | CORE customer agreement + organisation training-export permission |
| Personal data | Not controlled by CORE | People and number plates may appear; handled under CORE privacy policy (open question) |
| Mixing | Never in the same manifest | Never in the same manifest |

- Training runs may **combine** datasets, but only through a training config that lists each manifest explicitly, so every model can be traced to its sources and licences.
- Human-review exports from the application (`exports/training/…`, see `docs/02-architecture/DATA_FLOW.md` §4) arrive as CORE-collected data. They are only included when the organisation has `allow_training_export = true`.

**Field-validation pilot.** India field-validation data lives in `manifests/field/pilot-v0.1/` and `$CORE_DATA_ROOT/field/core-pilot/v0.1/`, as named in its brief, so it can't be confused with application review exports under `core/`. It is CORE-collected (`provenance: core`), is never mixed with public manifests, and is used to **evaluate** the frozen model, not to train it. Tools: `datasets/tools/field/`, including the CVAT converter `import_cvat.py` / `cvat_export.py` ([`ANNOTATION_CONVERTER.md`](../docs/03-ai-and-data/ANNOTATION_CONVERTER.md)). Protocol: [`FIELD_VALIDATION_PROTOCOL.md`](../docs/03-ai-and-data/FIELD_VALIDATION_PROTOCOL.md).

**Web-sourced supplementary images.** `manifests/public/web-commons/v0.1/` describes per-file-licensed Wikimedia Commons photographs held in `$CORE_DATA_ROOT/web-acquisition/v0.1/` (a recorded deviation from the `public/<id>/<version>/` layout). `manifests/public/reconmatic/v1.2/` follows the normal layout. Both are unreviewed candidates, never evaluation data. Tools: `datasets/tools/web_acquisition/`. Report: [`WEB_DATASET_ACQUISITION_REPORT.md`](../docs/03-ai-and-data/WEB_DATASET_ACQUISITION_REPORT.md).

## 7. Provenance rules

- Every dataset version has a `dataset.yaml` with licence, source, access date and checksums **before** it is used.
- Every class map records how dataset labels map to the CORE taxonomy, including `ignore` mappings and lossy merges.
- Every trained model's card lists the manifests, split IDs and licences (with attribution text) it used.
- Visible-area composition labels are never stored or reported as mass fractions.

## 8. Evaluation

```bash
pip install -r datasets/tools/requirements.txt          # Pillow, numpy, PyYAML
python datasets/tools/evaluate.py <dataset_id>           # writes manifests/public/<id>/<version>/reports/
python -m unittest discover -s datasets/tools/tests -v
```

- Datasets are evaluated one at a time. There is no combined score.
- Findings are tagged `verified`, `inferred`, `warning` (with `basis`) or `unresolved`.
- Reports contain metadata and relative paths only, never image data, and are deterministic for the same inputs.
- A clean report does not establish dataset quality or model performance.
