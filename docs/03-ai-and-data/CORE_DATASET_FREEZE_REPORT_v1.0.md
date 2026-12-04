# CORE dataset freeze report: CDW-Seg segmentation v1.0 (2026-12-04)

**Owner:** AI and data (Anika) · **Decision:** D-044 (Proposed)

## `TRAINING_READY = YES` (CPU path)
The E2 baseline can be trained again from the frozen snapshot, in E2's CPU environment. No training was run during the freeze; the seed-123 [reproduction](CORE_E2_REPRODUCTION_REPORT_v1.0.md) was run later the same day. No new experiment is approved: E3 and E4 were not adopted. The GPU is ready for small steps but **not for the E2 runner** (see GPU readiness).

## Snapshot
| Item | Value |
|---|---|
| Snapshot ID | `core-cdw-seg-v1.0-97fac8e5448ccca4` |
| Location | `C:\core-data\datasets\CORE_CDW_SEGMENTATION_v1.0\` (749 files, 444 MB, read-only, outside Git) |
| `checksums.sha256` SHA-256 | `cd64bdc928b7ea83c89c1738fdcb6c8eeeb9b9f4cf7378fbc81fe79167288fbc` |
| Training images | **301** (28 inferred groups) |
| Validation images | **65** (23 inferred groups) |
| Test images | 64: **sealed, not in the snapshot** |
| Split | `cdw-seg-v1-inferred-groups-v0`, unchanged from E2 |
| Excluded sources | CODD, RECONMATIC, Wikimedia web images, ReCoDeWaste, AI screening output |

Per-class pixel, image and instance counts: [dataset card](CORE_CDW_SEGMENTATION_DATASET_CARD_v1.0.md). Thin validation classes: `soil_fines` 3 images, `gypsum_plasterboard` 4 images (both excluded from model selection, as in E2).

## Test seal
- The builder parses only train and validation manifest rows. A Python open hook and a zip-member hook recorded **0 sealed test files opened**, in both builds.
- Archive and manifest files were hashed as whole byte streams. The split file, which lists test ids, was read.
- `runs/e2/test_access.jsonl` is still absent. No test statistic was computed. The whole-dataset counts (430 images, 5,413 objects) were **not** re-verified, because that needs test annotations.

## Validation results
| Check | Result |
|---|---|
| Archives against recorded SHA-256 | 3 of 3 match |
| Extracted images and masks against archive members | all match |
| Licence | CC0-1.0, matching the saved Figshare API record. No README or licence file is inside the archives |
| Images, masks, sizes, class ids | 366 of 366 pass; 0 empty masks |
| Mask against rasterised Labelme polygons | 366 of 366 agree (minimum 1.0) |
| Blocking findings | **0** |
| Exact duplicates | 8 pairs: **3 in train, 5 in validation**, none across. Their two annotations agree on 79.6–99.7% of labelled pixels. Both are kept as published; so 10 of the 65 validation images are copies with differing masks, and both copies are scored (protocol §5.2) |
| Near-duplicates across train/validation | 0 (pHash and dHash, both bands) |
| Inferred groups spanning splits | 0 |
| Smallest train/validation capture-time gap | 1,245.8 min (34 images have no capture time: 17 train, 17 validation) |
| `GL` polygons (Labelme only) | 115 in 29 images; class 0 (ignored) in the masks |
| EXIF GPS | 0 in the images used; 150 original files carry it |
| Records excluded | none from train or validation; exclusions are by partition, source and label (`EXCLUDED_RECORDS.jsonl`) |
| Every finding | [quality audit](CORE_CDW_SEGMENTATION_QUALITY_AUDIT_v1.0.md) |

Leakage involving test images is inherited from the split's build-time checks, not recomputed. No site ids exist, so this is not site-independent evidence.

## E2 comparability
| Check | Result |
|---|---|
| Image bytes against E2's input checksum list | identical (358 unique files) |
| Loader tensor, mask, geometry and targets against current E2 functions | bit-identical, 366 of 366 |
| Train patches / ignored-target fraction against the E2 seed-123 run record | 202,083 / 0.330402305485362, both identical |
| E2 feature cache keys | 366 of 366 hit |
| Features recomputed today against the cache | 10 of 10 bit-identical |
| Rebuild into a second folder | same snapshot ID, same data files |

This covers the recorded code drift in `e2.py` as far as inputs, targets and features go. The training loop was re-run later the same day and was bit-identical ([reproduction report](CORE_E2_REPRODUCTION_REPORT_v1.0.md)).

## Smoke tests (largest-grid train and validation image, batch 1)
| Step | CPU (torch 2.14.0) | CUDA (torch 2.14.1+cu126) |
|---|---|---|
| Image / target | `3×518×392` float32 / `37×28` int64 | same |
| Forward, loss, backward, finite non-zero head gradients | pass (loss 2.626 / 2.853) | pass (loss 2.626 / 2.853) |
| Backbone gradients | none (frozen) | none (frozen) |

## GPU readiness
| Item | Result |
|---|---|
| Environment | `C:\core-data\envs\train-cu126\` (Python 3.12; global Python unchanged); packages in `train-cu126-freeze.txt` |
| GTX 1650, driver 621.24 | CUDA 12.6 build, `sm_75` included, matrix product matches CPU |
| Peak VRAM, batch 1 | 183 MiB allocated, 198 MiB reserved, of 4,096 MiB |
| **Blocker for GPU training 1** | `experiments/e2.py` has no device handling |
| **Blocker for GPU training 2** | E2's strict determinism fails: CUDA has no deterministic 2-D cross-entropy. The smoke test used `warn_only=True` |
| **Blocker for GPU training 3** | The feature-cache key records the torch version but not the device |

A GPU run would be a separate experiment, not the E2 baseline.

## Tests
| Suite | Result |
|---|---|
| `ml/tests`, no data root | 88 passed, 1 skipped |
| `ml/tests`, real data root | 89 passed (12 new in `test_snapshot.py`) |
| `datasets/tools/tests` | 151 passed (137 before the later web promotion work) |
| `git diff --check` | clean |

## Remaining blockers and caveats
1. **Nothing is committed.** `ml/` is untracked, so no commit holds the code behind the snapshot or E2. This is the largest reproducibility risk. Local `main` is also behind `origin/main`.
2. A next experiment needs a written protocol and approval. D-044 is Proposed.
3. `E2_EXPERIMENT.md` §11 shows seeds 0, 1 and 2; the recorded runs used 42, 123 and 2026.
4. The DINOv2 card-tag licence note in `E2_EXPERIMENT.md` §2 is unchanged.
5. `C:\core-data\work\snapshot-rebuild\CORE_CDW_SEGMENTATION_v1.0` is a second full copy made for the reproducibility check (same ID). It is **not** for training.
6. Commands: [launch instructions](CORE_TRAINING_LAUNCH_INSTRUCTIONS.md). Evidence: `C:\core-data\runs\snapshot-v1.0\`.
