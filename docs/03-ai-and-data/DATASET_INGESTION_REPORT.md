# Dataset Ingestion Report — CDW-Seg v1 and CODD v3

**Owner:** AI and data workstream · **Phase:** 0B (AI) · **Task:** 2 · **Date:** 2026-12-02
**Scope:** acquisition, integrity, duplicates, metadata, preliminary class mapping and leakage-aware splits for the two datasets approved in [`DATASET_AUDIT.md`](DATASET_AUDIT.md). ReCoDeWaste stays **excluded** while its licence is unclear. No models were trained.

Evidence markers follow the audit: **[V]** verified by inspecting the files, **[I]** inferred (method stated), **[U]** unresolved.

---

## 1. Summary

| | CDW-Seg v1 | CODD v3 |
|---|---|---|
| Download | ✅ 3 archives, 4.57 GB; MD5 matches figshare for all 3 | ✅ 1 archive, 2.36 GB (Mendeley zip); no publisher zip checksum, 3,000 inner files match publisher SHA-256 |
| ZIP CRC test | ✅ all pass | ✅ pass |
| Images decoded | 430 originals + 860 derived JPEGs + 860 mask PNGs, 0 failures | 3,127, 0 failures |
| Images: published → verified | 430 → **430** | 3,129 → **3,127** |
| Instances: published → verified | 5,413 → **5,413** (COCO); Labelme originals hold **5,535** | 16,545 → **16,519** |
| Exact duplicate images | **8 pairs**, each annotated differently | 0 |
| Near-duplicates / same scene | 4 near-dup pairs + 5 visually confirmed same-scene pairs | Global hashes not usable; **788 object-level re-occurrences**, 556 across source splits |
| Source split | **None distributed** | training/validation/testing folders, **63/18/18** (paper: ≈70/15/15); evidence of image-level random split |
| Site / pile / sequence ids from source | None | None |
| Leakage-aware split produced | `cdw-seg-v1-inferred-groups-v0`: 301/65/64, 0 known duplicate or same-scene pairs across splits | `codd-v3-inferred-groups-v0`: 2,192/431/428 + 76 buffer-excluded, 0 strong re-occurrences across splits |
| Site-independent evaluation possible? | **No** (only partially inferable) | **No** (single facility and camera) |

---

## 2. Storage and acquisition

`CORE_DATA_ROOT=C:\core-data` (Windows user environment variable), outside the repository. The tools refuse to run if it points inside the repo.

```text
C:\core-data\
├── public\cdw-seg\v1\original\{archives, source_metadata, extracted}\
├── public\codd\v3\original\{archives, source_metadata, extracted}\
├── work\{cdw-seg\v1, codd\v3}\      inventory, audits, duplicates, object matches
└── logs\                            download script and log
```

| Dataset | Source | Archive | SHA-256 | Publisher check |
|---|---|---|---|---|
| CDW-Seg | figshare 28573229 v1 | `Original_Images_and_Annotation_Files.zip` (2,303,450,291 B) | `f62abdbe…eec9fc8` | MD5 `74edee95…` ✅ |
| CDW-Seg | " | `Ground_Truths_VOC_Format.zip` (1,349,418,735 B) | `96040928…209f204e` | MD5 `566dfd18…` ✅ |
| CDW-Seg | " | `Ground_Truths_COCO_Format.zip` (920,164,601 B) | `92b54647…8355524` | MD5 `c7c5be49…` ✅ |
| CODD | Mendeley wds85kt64j v3, "download all" | `wds85kt64j-3.zip` (2,355,671,255 B) | `331f4a84…0b66cdfd` | none for zip; 3,000/6,254 inner files match listing SHA-256 |

Full hashes are in each `dataset.yaml`. Access date for all sources: 2026-12-02. Licences were re-verified from the publishers' APIs: CDW-Seg **CC0-1.0**, CODD **CC-BY-4.0**.

**Extraction.** Byte-for-byte extraction into `original/extracted/`, with archives kept unchanged. CODD's 30 `*.pt` model-weight files ("PyTorch Models/") were **not extracted** and remain only inside the original archive. No source file was modified.

**Disk.** About 99 GB free before work began, about 94 GB after: roughly 6.9 GB of archives plus 5.3 GB extracted.

---

## 3. Integrity audit

### 3.1 CDW-Seg v1

**Archive structure [V]**
- `Original_Images_and_Annotation_Files/`: 430 images (400 `.jpg`, 30 `.JPG`) and 430 Labelme JSON files.
- `Ground_Truths_VOC_Format/`: `JPEGImages`, `SegmentationClassPNG`, `SegmentationObjectPNG` and two visualisation folders, 430 files each.
- `Ground_Truths_COCO_Format/`: `JPEGImages`, `Visualization` (430 each) and one `annotations.json`.
- **No split files, no class-name expansion list.**

**Counts [V]**
- 430 images, which matches the paper.
- 5,413 COCO annotations, which matches the paper. This total includes 792 `BIN` (skip bin) objects, so 4,621 are waste-material objects.
- Objects per image: minimum 1, median 10, maximum 54.
- Labelled VOC pixels, excluding background: 2,486,649,926. The paper reports 2,492,021,189, a difference of −0.22% that I couldn't explain.

| Label | COCO instances | Images containing | VOC pixels |
|---|---|---|---|
| BIN | 792 | 298 | 890.8 M |
| CP | 892 | 244 | 232.1 M |
| WT | 853 | 277 | 407.5 M |
| SP | 763 | 235 | 207.2 M |
| ST | 695 | 245 | 306.7 M |
| HP | 482 | 184 | 69.6 M |
| CB | 306 | 115 | 180.8 M |
| FB | 295 | 127 | 61.1 M |
| FD | 174 | 63 | 93.6 M |
| PB | 161 | 91 | 37.1 M |
| *GL (Labelme only)* | *122* | *34* | *0 (dropped)* |

**Findings**

| # | Finding | Evidence |
|---|---|---|
| C1 | **Undocumented 11th label `GL`.** 122 polygons in 34 images exist in the Labelme originals but not in COCO or VOC class masks. Visual sample: flat glass, fluorescent tubes, glassware. 5,413 + 122 = 5,535 Labelme shapes. | [V] counts; [I] meaning |
| C2 | The VOC `SegmentationObjectPNG` keeps the GL shapes as instance ids whose class-mask value is 0. This explains 34 of the 38 COCO/VOC instance-count mismatches. The other 4 have fewer VOC instances than COCO, which is consistent with fully overlapped polygons. | [V] |
| C3 | **Class names are abbreviations only** (`BIN, CB, FD, WT, HP, SP, ST, FB, CP, PB`). `CB` = concrete and `CP` = cardboard were inferred by elimination and visual inspection. `CP` also covers dark corrugated sheets. | [I] |
| C4 | **Image sizes vary**: 12 sizes in the originals. Only 203 of 430 are 4000×3000/3000×4000; 107 are 1944×2592 and 47 are 1080×1920. The paper states 3000×4000 for all images. | [V] |
| C5 | **Several phones, not one**: Google Pixel 4 (144), Samsung SM-S908E (103), iPhone 6 (30), Redmi Note 6 Pro (9), Huawei (3), other (1), no or blank EXIF (140). Capture dates run 2022-?? to 2023-04-03. | [V] EXIF |
| C6 | **EXIF orientation trap.** 159 originals have Orientation ≠ 1 (155 × `6`, 4 × `3`). The COCO, VOC and Labelme coordinates match the oriented frame in all 430 cases. Raw original pixels are misaligned with annotations unless `exif_transpose` is applied; this includes the 4 images rotated 180°, whose dimensions look unchanged. | [V] |
| C7 | The derived JPEGs (COCO and VOC, identical to each other) are re-encoded copies of the originals with EXIF stripped. None is byte-identical to its original. | [V] |
| C8 | **187 originals contain EXIF GPS.** This is a privacy consideration for any redistribution. Coordinates were never written to the repository. | [V] |
| C9 | COCO `file_name` uses Windows backslashes (`JPEGImages\\2022_0001.jpg`), which breaks on POSIX unless normalised. | [V] |
| C10 | Filename series are inconsistent: `2022_NNNN`, `2023_NNNN` and an unpadded `2022_NNN` series (e.g. `2022_388`, `2022_416`). Several unpadded files duplicate padded ones. | [V] |
| — | No decode failures, empty annotations, degenerate polygons, out-of-bounds boxes or `iscrowd` entries found. | [V] |

### 3.2 CODD v3

**Archive structure [V]**
- `training/` 1,984, `validation/` 570, `testing/` 573: one JPEG and one VOC XML each.
- `Detection Results/`: 2 PDFs.
- `PyTorch Models/`: 30 `.pt` files.
- Every image is 1920×1200 RGB JPEG. **No EXIF** in any file.

**Counts [V]**
- 3,127 images (2 fewer than published) and 16,519 objects (26 fewer than published).
- The publisher gives no per-file list for the full dataset, so I couldn't identify the missing items.

| Label | train | val | test | total |
|---|---|---|---|---|
| brick | 1,370 | 372 | 351 | 2,093 |
| concrete | 1,407 | 364 | 384 | 2,155 |
| tile | 1,344 | 346 | 375 | 2,065 |
| wood | 1,131 | 485 | 439 | 2,055 |
| gypsum_board | 1,184 | 276 | 317 | 1,777 |
| foam | 746 | 295 | 300 | 1,341 |
| general_w | 742 | 288 | 266 | 1,296 |
| stone | 744 | 245 | 270 | 1,259 |
| plastic | 675 | 306 | 266 | 1,247 |
| pipes | 715 | 260 | 256 | 1,231 |

**Findings**

| # | Finding | Evidence |
|---|---|---|
| D1 | Source split is 1,984/570/573 = **63.4/18.2/18.3%**; the paper says "approximately 70-15-15". | [V] |
| D2 | XML schema is VOC with a non-standard `<polygon>` (`x1…xN`, `y1…yN`). `truncated`, `difficult` and `occluded` are **0 for every object**, so they carry no information. | [V] |
| D3 | 42 boxes exceed the image bounds by ≤1 px (rounding). 4 objects have no polygon. 1 duplicate box. 1 polygon out of bounds. | [V] |
| D4 | Polygon-to-box IoU: median 0.970, 1st percentile 0.923. That is consistent with SAM-generated masks fitted inside boxes (paper §3.2), not independent tracing. | [V] |
| D5 | Filenames encode capture series: numeric 1–500 (520 images, only brick/concrete/tile, about 4 of each per image), `w-`, `gen-`, `plastic-`, `other-`, `s-`, `p-`, `foam-` and numeric 2835–3021. The prefixes reflect capture sessions, not labels: a `plastic-` image can contain `pipes`. | [V] names; [I] meaning |
| D6 | **21 stems appear in two splits as different images** (e.g. `training/1` ≠ `testing/1`). Image identity must be `split/stem`. | [V] |
| D7 | The 1–500 series closely resembles the 550-image, 3-class precursor dataset (Mendeley 24d45pf8wm). Not hash-verified, because the precursor wasn't downloaded. | [I] |

---

## 4. Duplicate investigation

Method (`datasets/tools/duplicates.py`, `object_matches_codd.py`):
- **Exact duplicates:** SHA-256.
- **Perceptual:** 64-bit pHash and dHash. Near-duplicate if pHash ≤ 6 and dHash ≤ 10; uncertain if pHash ≤ 12 or dHash ≤ 16.
- **CODD object-level:** same class, box IoU ≥ 0.80, and a crop hash within pHash ≤ 8 and dHash ≤ 12 (strong) or ≤ 14 / ≤ 20 (uncertain).
- **Visual checks:** contact sheets, with results recorded below.

### 4.1 CDW-Seg

| Kind | Count | Interpretation |
|---|---|---|
| Exact (byte-identical) | **8 pairs** (`0025=0033`, `0026=0034`, `0027=0035`, `0028=0036`, `0251=0258`, `0252=0259`, `388=408`, `393=412`) | Same photo included twice and **annotated twice, differently**. Labelled-pixel agreement 0.80–0.997 (median ≈ 0.93); instance counts differ, e.g. `0025`: HP 4 vs 1, CB 1 vs 0. This is an incidental 8-image sample of annotation consistency, not a designed agreement study. |
| Near-duplicate | 4 pairs (`0221/0222`, `0233/0234`, `0356/0357`, `0360/0361`) | Consecutive shots of the same skip |
| Uncertain | 13 pairs | 6 inspected: **5 same scene** (`0334/0335`, `0044/0045`, `0185/0186`, `0346/416`, `0360/0362`), **1 false positive** (`0005/0308`). The other 7 are uninspected; those with consecutive numbers are grouped heuristically. |

Decisions are recorded in `datasets/manifests/public/cdw-seg/v1/review/visual_pair_review.json`.

### 4.2 CODD

Whole-image hashes **don't work** here. Every frame shares the same belt and fixed camera, so 4.3 M of the 4.9 M pairs fall within the uncertain threshold. I used object-level matching instead:

| Result | Value |
|---|---|
| Objects hashed | 16,516 |
| Strong same-object re-occurrences | **788 pairs**, linking 283 images into 86 components |
| …crossing the source splits | **556 pairs**; 68 components spanning splits (246 images) |
| Uncertain | 160 pairs |
| Consecutive capture numbers in the same source split | 49.7% (46.9% expected under a random split) |

Visual confirmation:
- **Objects left in place between frames.** For example, `testing/gen-903` and `training/gen-904` share an identical pipe fitting, and `validation/w-598` and `testing/w-600` share an identical timber stack at the belt edge.
- **Re-posed objects.** The same folded plastic strip is "V"-shaped in `validation/plastic-1173` and ">"-shaped in `testing/plastic-1171`. **Box-position matching can't detect re-posed objects**, so the true re-occurrence rate is higher than measured.
- False positives exist: different cobbles in `s-1601`/`s-1767`.

**Conclusion [I]:** the CODD source split was most likely made at image level, ignoring capture sequence. The same physical objects appear in train, validation and test, so published CODD benchmark scores are likely optimistic.

---

## 5. Manifests and metadata

Created under `datasets/manifests/public/<id>/<version>/`:

| File | CDW-Seg v1 | CODD v3 |
|---|---|---|
| `dataset.yaml` | source, licence, archive checksums, layout, `files_root`, limitations | same |
| `manifest.jsonl` | 430 records (0.6 MB) | 3,127 records (2.0 MB) |
| `splits/*-inferred-groups-v0.jsonl` + `.summary.json` | ✅ | ✅ |
| `review/visual_pair_review.json` | ✅ | — |

Record fields:
- `dataset_id`, `dataset_version`, `source_image_id`, `source_split`.
- `relative_path` (relative to `files_root`), `checksum_sha256`, `image_width`, `image_height`, `image_format`.
- `annotation_path`, `source_classes` (verbatim labels with counts), `instances`.
- `group_id: null` with `group_id_status: "not_provided_by_source"`.
- `licence`, `provenance: "public"`, `stage: "post-demolition"`, `flags`.
- CDW-Seg also has `original_*` fields (path, SHA-256, size, EXIF orientation), EXIF capture time and device, and `labelme_shapes`.

**`group_id` is null everywhere. Neither source provides site, pile or sequence identifiers, and none was invented.** Inferred groupings appear only as `inferred_group` in split files.

Flags in use:
- CODD: `object_reoccurs_in_other_image`, `object_reoccurs_across_source_splits`, `bbox_out_of_bounds`, `no_polygon`, `polygon_out_of_bounds`, `duplicate_bbox_in_image`.
- CDW-Seg: `exact_duplicate_image_with_different_annotation`, `perceptual_near_duplicate`, `original_requires_exif_transpose`, `original_has_exif_gps`, `labelme_has_shapes_absent_from_coco`.

---

## 6. Class mapping (preliminary)

The files are in `datasets/mappings/`:
- **`core_candidate_categories.yaml`**: a draft list of candidate categories, **not** a taxonomy. It includes `mixed`, `unknown` and `hazardous_suspect` as legitimate labels, and `ignore_unlabelled`, kept separate from `unknown`.
- **`codd-v3.yaml`** and **`cdw-seg-v1.yaml`**: source labels kept verbatim and CORE candidates kept separate. Each mapping is marked `one_to_one`, `lossy`, `ignore` or `unresolved`, with its evidence.

| Status | CODD | CDW-Seg |
|---|---|---|
| Mapped (high/medium) | brick, concrete, tile, stone, wood, gypsum_board, foam (lossy → insulation), plastic (→ plastic_unspecified) | CB*, FD, WT, HP, SP, ST, FB, PB |
| Ignored (explicit) | — | `_background_` → ignore_unlabelled, `BIN` → ignore_container |
| **Unresolved** | `pipes` (form factor, not material), `general_w` (collection label) | `CP` (cardboard vs corrugated plastic), `GL` (glass incl. fluorescent tubes; Labelme-only) |

\* CB expansion inferred, medium confidence.

**Gaps:**
- No `mixed`, `unknown` or hazardous labels in either dataset.
- No brick, tile or stone in CDW-Seg.
- No metal, glass or soil in CODD.
- Glass appears only through the undocumented CDW-Seg `GL` label.
- No bituminous material and no non-clay blocks anywhere.

**Correction to `DATASET_AUDIT.md`:** the audit said none of the three datasets had a glass class. CDW-Seg *does* contain glass-like annotations (`GL`) in its Labelme originals, but not in its published ground truths.

---

## 7. Splits

### 7.1 Source splits

| | Provided? | How generated | Assessment |
|---|---|---|---|
| CDW-Seg | **No.** The paper reports 75/15/10 but ships no assignments. | Unknown | Published results can't be reproduced split-for-split |
| CODD | Yes, by folder | Not documented | Consistent with an image-level random split; 556 strong cross-split object re-occurrences |

### 7.2 Strategy (`datasets/tools/make_splits.py`)

Groups are built from evidence, assigned whole to one split, and stratified 70/15/15 with a deterministic SHA-256 order:

- **CODD** (`codd-v3-inferred-groups-v0`):
  - Union of capture-number blocks of 20 within each filename series and connected components of strong object re-occurrences.
  - Where consecutive frames still straddle a boundary, the non-train frame is marked `excluded_buffer` (76 images).
  - Block size 20 balances leakage against class balance. With 30, test gets only 26 `gypsum_board`; with 10, more boundaries are needed.
  - Leakage checks: strong cross-split re-occurrences **0** (556 under the source split), adjacent frames across splits **0**, uncertain re-occurrences across splits **3**.
  - Smallest validation/test class count: foam 75.
- **CDW-Seg** (`cdw-seg-v1-inferred-groups-v0`):
  - Union of exact-duplicate groups, near-duplicate clusters, consecutive-number uncertain pairs (heuristic, 10), visually confirmed same-scene pairs (5), EXIF sessions (same device, ≤ 30 min gap; 382 images have a timestamp) and EXIF GPS proximity (≤ 250 m; 82 images have usable coordinates). That gives 73 groups.
  - Result: 301/65/64, with **0** exact, near-duplicate or uncertain pairs across splits.
  - Thin classes in the smaller of validation and test: FD 5, PB 11, FB 21.

### 7.3 Limitations (must accompany any reported result)

- **Neither split is site-independent.**
  - CODD comes from one facility, one camera and one belt. Re-posed objects can't be detected, and boundary handling relies on filename numbering.
  - CDW-Seg has GPS for only 82 images and EXIF time for 382. Images with neither are grouped only by visual similarity, so different shots of the same site may still cross splits.
- Report results on **both** the inferred-group split (realistic) and the CODD source split (comparability), clearly labelled. Never describe either as site-independent or as representative of Indian loads.
- **Fallback:** with no grouping evidence, treat every image as its own group, but only for public pre-training, never for claims. CORE-collected data must record site, load and sequence IDs at capture time.

---

## 8. Annotation quality concerns

1. **CDW-Seg:** two annotations of the same photo disagree by 3–20% of labelled pixels and in instance counts (§4.1), so boundary and instance-count noise should be expected.
2. **CDW-Seg:** undocumented `GL` was dropped. Training on the COCO/VOC files treats glass regions as unlabelled background.
3. **CDW-Seg:** class meanings are partly inferred (`CB`, `CP`, `GL`), and concrete roof tiles sit under `CB`.
4. **CODD:** masks are SAM output from boxes, so their quality is bounded by SAM. The review literature reports 6.6–28.35% IoU loss for SAM-assisted CDW labelling.
5. **CODD:** the occlusion and difficulty flags are unused, and `pipes` and `general_w` are not materials.
6. **Both:** there is no `mixed` or `unknown` labelling, and unannotated regions mean "not labelled", not "unknown".

---

## 9. Reproducibility

Requirements: Python ≥ 3.11 with Pillow and numpy (`datasets/tools/requirements.txt`), `curl`, and about 13 GB of free disk.

```bash
export CORE_DATA_ROOT=/path/outside/repo        # Windows: setx CORE_DATA_ROOT C:\core-data
cd datasets/tools

# 1. download (script kept at $CORE_DATA_ROOT/logs/download.sh; URLs in each dataset.yaml)
#    CDW-Seg: https://ndownloader.figshare.com/files/{52959575,52959710,52959722}
#    CODD:    https://data.mendeley.com/public-api/zip/wds85kt64j/download/3

# 2. verify + extract (weights excluded)
python archives.py verify  cdw-seg v1 && python archives.py verify codd v3
python archives.py extract cdw-seg v1
python archives.py extract codd v3 --exclude-ext .pt

# 3. inventory, audits, duplicates
python inventory.py cdw-seg v1 && python inventory.py codd v3
python audit_cdwseg.py && python audit_codd.py
python duplicates.py cdw-seg v1 --path-glob 'Ground_Truths_COCO_Format/*/JPEGImages/*'
python duplicates.py codd v3 --path-glob '*.jpg'      # recorded; not used for grouping
python object_matches_codd.py

# 4. manifests and splits (written into datasets/manifests/)
python build_manifest.py codd && python build_manifest.py cdw-seg
python make_splits.py codd && python make_splits.py cdw-seg
```

Notes:
- `archives.py extract` for CDW-Seg extracts each zip into `extracted/<zip stem>/`, matching the layout used here.
- Outputs are deterministic given the same archives: SHA-256 ordering, with no randomness.
- The Mendeley per-file listings used for hash checks are saved in `source_metadata/`.

---

## 10. Outstanding issues

**Licensing**
- **CODD (CC BY 4.0):** attribution must appear in model cards and any derived dataset. Whether model weights count as derivative works still needs legal confirmation (open since the audit).
- **CDW-Seg (CC0):** no licence obstacle. But the originals carry GPS for 187 images and may show people or vehicles, so CORE shouldn't redistribute the originals, and derived exports should strip EXIF.
- **CODD archive contents:** it bundles the authors' model weights under the same record. They're unused and unextracted; using them would need its own licence review.
- **ReCoDeWaste:** still excluded; licence still unknown.

**Questions for the authors (recommended emails)**
1. CDW-Seg: expansions of `CB`, `CP` and `GL`; why `GL` was excluded; the 75/15/10 assignment lists; site identifiers; why some images are not 3000×4000.
2. CODD: the 2 missing images and 26 missing objects; how the split was made; whether the 1–500 series is the precursor dataset; capture-session boundaries.

**Recommended next task**
Build a small **evaluation harness and a CORE annotation guide**. The harness loads these manifests and splits, applies the class mappings (excluding unresolved labels), computes visible-area composition per image, and reports results on both splits. The guide covers `mixed`, `unknown` and `hazardous_suspect`, glass and fluorescent tubes, and the capture-time recording of site, load and sequence IDs, ready for the first CORE field collection.
