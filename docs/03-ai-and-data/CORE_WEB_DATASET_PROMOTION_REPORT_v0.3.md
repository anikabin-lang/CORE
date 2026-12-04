# CORE web dataset promotion report v0.3 (2026-12-04)

**Owner:** AI and data (Anika) · **Decision:** D-045 (Proposed) · **Executed:** 2026-12-04T10:50:24Z

**Result: 75 images promoted as candidates. 0 are training-eligible.** No masks exist. Nothing was downloaded, uploaded or trained.

Promotion records the owner's adoption of **AI-assisted** visual screening. It is not a human review, a source-page licence check or a privacy clearance.

## Counts
| Item | Count |
|---|---|
| Downloaded records | 439 (407 in the review pool, 32 outside it) |
| Screening decisions | 79 accept, 320 reject, 7 unsure, 1 pending |
| Screening accepts | 33 polygon, 46 image-level only |
| **Promoted polygon candidates** | **32** |
| **Promoted image-level candidates** | **43** (5 of them have no supported material label) |
| Total user-authorised visual candidates | 75 |
| Legal or provenance hold | 33 (1 accept with an open flag + 30 legal-review + 2 individual exclusions: 1 licence conflict, 1 journal figure) |
| Privacy hold | 3 |
| Held for review | 7 (6 unsure + 1 pending) |
| Excluded | 321 (320 rejects + the Justice Department door) |
| Existing annotations | 0 |
| Needing annotation | 32 |

Pools are disjoint and add up to 439.

## Reconciling 79, 78 and 75
| Step | Accepts left |
|---|---|
| AI screening accepts | 79 |
| Historical brick rubble, open public-domain-mark flag (`web-3f90f83792236e31`) | 78 |
| Rebar workers, privacy undecided (`web-9e9077bd9d69ca86`) | 77 |
| Two more accepts whose screening notes record people or plates (`web-da041e9a53688d7b`, `web-a07596d4e6d887f9`) | **75** |

- **The two extra privacy holds were not named in the brief.** They follow its rule that unresolved privacy goes on hold. All three privacy holds are image-level, so the polygon count drops only by the historical brick photo (33 to 32).
- **The bird nest, burning brush and wire-rope coils were already rejects**, and the door was "unsure". None of them was among the 79.
- The visual review report says "32 legal-review, 0 individual conflicts". `pool_exclusions.jsonl` shows **30 + 2**. The file is right.

## Corrections applied
| Image | Result |
|---|---|
| `web-8e6b93733e4b78c6` (concrete sheet 8) | Stays a polygon candidate; "concrete" is unresolved until the original evidence is reviewed |
| `web-925e534da3ce244c` (concrete sheet 9) | `tile_ceramic`, not concrete (screening already said so) |
| `web-a02d49f12bf37ab1` (glass and ceramics) | Mixed demolition debris; neither glass nor ceramic asserted |

## Checks
| Check | Result |
|---|---|
| Every id and SHA-256 against records, screening and files | pass |
| Review workspace check (`human_review.py check`) | pass |
| AI screening files, `human_review.csv`, `flag_clearances.csv` | unchanged |
| Flagged, outside-pool, excluded or held image promoted | none |
| Duplicate SHA-256 among promoted | none |
| Near-duplicate pairs with both sides promoted | none |
| Overlap with CDW-Seg or CODD (recorded duplicate check) | none |
| `promote.py verify` | 439 records, no problems |
| `datasets/tools/tests` | 151 passed (14 new) |
| EXIF warning (`Truncated File Read`) | 8 originals: 7 rejected and 1 held; **none promoted** |

**Groups that must not be split across train and validation:** 4 acquisition groups hold two or more promoted images (**2 of them span both pools**), and 2 visual sequences do. The readiness gate enforces both. These links are inferred and incomplete.

## Readiness after promotion
Eligible: segmentation **0**, classification **0**, component detection **0**.

| Still blocking the 75 promoted images | Images |
|---|---|
| Source-page licence check by a person | 75 |
| Privacy decision (`people_or_plates`, and `use` where present) | 75 |
| Train/validation assignment | 75 |
| Mask, made and independently verified | 32 |
| Verified image-level labels | 43 |

Record formats are in [`TRAINING_READINESS_AUDIT.md`](TRAINING_READINESS_AUDIT.md). **Dataset-wide licence questions, still open** ([register](WEB_DATASET_LICENCE_REGISTER.md) §5). Settle them before training:
- Is a Commons "public domain" statement enough? **20 promoted images** rely on one (4 segmentation, 16 classification).
- CORE's position on weights trained on CC BY data is an assumption: **38 promoted images** are CC BY.
- Some CC BY files were imported from Flickr, and only Commons' record was relied on.

The other 17 promoted images are CC0. The gate does not test these questions, so the per-image licence check should record them.

The gate also needs both train and validation images before a task is ready.

## Where things are (`C:\core-data\datasets\CORE_WEB_v0.3\`, outside Git)
| Path | Content |
|---|---|
| `segmentation_candidates\` | 32 originals, `manifest.jsonl`, `cvat_staging\` (32 PNG), `cvat_labels.json` |
| `classification_candidates\` | 43 originals, `manifest.jsonl` |
| `held_provenance\`, `held_privacy\`, `excluded\` | `manifest.jsonl` only; no image copies |
| `manifests\` | `held_review.jsonl`, `all_records.jsonl`, `classification_manifest.jsonl`, `cvat_import.jsonl`, `segmentation_training.jsonl` (empty) |
| `reports\` | Authorisation record, candidate lists, `CORE_WEB_DATASET_PROMOTION_AUDIT.json`, readiness report |

The adoption record itself is in `web-acquisition\v0.1\human-review\v0.2\adoptions\20261204T105024Z\`.

## Annotation workflow
**Not run: CVAT was not started, and the import has only been tested on synthetic exports.** Check one real export with `--dry-run` first.

1. Start the local CVAT (see [`ANNOTATION_WORKFLOW_GUIDE.md`](ANNOTATION_WORKFLOW_GUIDE.md) §2):
```bat
cd C:\core-data\tools\cvat\v2.84.0
docker compose --env-file C:\Users\anika\Desktop\CORE\datasets\tools\field\cvat\cvat.env -f docker-compose.yml -f C:\Users\anika\Desktop\CORE\datasets\tools\field\cvat\docker-compose.core.yml -f C:\Users\anika\Desktop\CORE\datasets\tools\field\cvat\docker-compose.egress.yml up -d
```
2. At `http://localhost:8080`, create a **new project** `CORE web segmentation v0.3`, separate from the field pilot. In the label editor's "Raw" tab, paste `segmentation_candidates\cvat_labels.json`. Create a task from the PNG files in `segmentation_candidates\cvat_staging\`.
3. Annotate polygons following [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md), which applies to web images too. Where objects touch or overlap, **put the front object on a higher z-order layer** (guide §6.2): the import refuses two polygons on one layer claiming a pixel, and CVAT puts new polygons on layer 0. A **second person** reviews them. Mark people and number plates with their labels.
4. Export as "CVAT for images 1.1", then:
```bat
set CORE_DATA_ROOT=C:\core-data
python datasets\tools\web_acquisition\web_cvat.py import --export <export.zip> --annotator ann-XX --reviewer rev-XX --verified-utc <ISO time> --dry-run
python datasets\tools\web_acquisition\web_cvat.py import --export <export.zip> --annotator ann-XX --reviewer rev-XX --verified-utc <ISO time>
python datasets\tools\web_acquisition\training_readiness.py --require segmentation
python datasets\tools\web_acquisition\promote.py training-manifest
```
The web importer is separate from the field importer, and field code is unchanged.

## Training with web images, later
- `ml/segdata/web_loader.py` accepts only gate-listed images with verified masks. The frozen CDW-Seg snapshot v1.0 stays web-free, and E2 is unchanged.
- **A decision is needed first:** web masks use `mask-classes-0.1`, which has classes the E2 head lacks (brick, tile, stone, bituminous and others). The loader has no default mapping.
- A combined run (E2 data against E2 data plus web) needs its own protocol, keeping E2's validation set and definitions. Web data would change the training mix, and web validation images would not be comparable with E2's. No test data is involved.
- To withdraw an image, add it to `training\adoption_revocations.csv`. A person's `reject` or `unsure` recorded by `human_review.py approve` withdraws it too. After either, `promote.py verify` reports the mismatch with v0.3's manifests: issue a new dataset version, don't edit v0.3.

## Not checked
- No original was inspected in this task. Screening saw downscaled views only.
- People, plates and watermarks were noted only where screening noticed them. Other promoted images may contain them.
