# CORE E2 reproduction report v1.0 (2026-12-04)

**Owner:** AI and data (Anika) · **Scope:** validation only. No test, field or commercial evidence.

## 1. Execution status
**Completed, and bit-identical to the original E2 seed-123 run.**

| Item | Value |
|---|---|
| Run id | `e2-20261204T111812Z-1ee8683a` |
| Location | `C:\core-data\runs\e2-reproduction-v1.0\` |
| Started / finished (UTC) | 2026-12-04 11:18:12 / 11:37:51 |
| Original (historical reference) | `runs\e2\e2-20261202T212405Z-ebcbb5aa`, unchanged |
| Command | `python scripts/ai/train_on_snapshot.py run --snapshot-id core-cdw-seg-v1.0-97fac8e5448ccca4 --seed 123` |
| Launch environment | `CORE_DATA_ROOT=C:\core-data`. Also `PYTHONPATH` (a `sitecustomize.py` that only logs file opens; copy in `preflight\`) and `CORE_OPEN_LOG` (where it writes) |

## 2. Configuration
| Item | Value |
|---|---|
| Snapshot | `core-cdw-seg-v1.0-97fac8e5448ccca4`, `checksums.sha256` = `cd64bdc928b7ea83c89c1738fdcb6c8eeeb9b9f4cf7378fbc81fe79167288fbc` |
| Images | 301 train, 65 validation |
| Model | DINOv2 ViT-S/14, frozen; linear head, 9 outputs |
| Preprocessing | 518 px long side, bilinear, ImageNet normalisation, pad to 14 |
| Training | AdamW (betas 0.9, 0.999), learning rate 1e-3 (constant), weight decay 1e-4, 30 epochs, 8 images per batch, unweighted cross-entropy, seed 123, 6 threads; head initialised with the torch default under the seed |
| Selection | best of epochs 5, 10, 15, 20, 25, 30 by mean IoU over materials, excluding `soil_fines` and `gypsum_plasterboard` |
| Environment | CPU; Python 3.14.2, torch 2.14.0+cpu, transformers 5.17.0, NumPy 2.5.3, Pillow 12.3.0; **identical to the original** |
| Git | `5706967`, dirty tree. Not pulled, merged or switched; local `main` is 35 commits behind |

**One change before launch, outside the experiment:** in `train_on_snapshot.py` the output folder became `e2-reproduction-v1.0`, and `snapshot.json` now also records the dataset checksum, path and seed. The empty `runs\e2-snapshot-v1\` from the earlier launch check was left in place.

## 3. Selected epoch
**Epoch 30** (also the last epoch, so `head_selected` equals `head_last`).

| Epoch | 5 | 10 | 15 | 20 | 25 | 30 |
|---|---|---|---|---|---|---|
| Validation selection score | 0.4176 | 0.4144 | 0.4324 | 0.4383 | 0.4308 | **0.4384** |

Epoch 30 beats epoch 20 by only 0.00004.

## 4. Validation metrics (epoch 30)
| Metric | Value |
|---|---|
| Selection score (6 materials) | 0.4384 |
| mIoU, all 8 materials | 0.3754 |
| Mean Dice, 8 materials | 0.5165 |
| mIoU, 8 materials + container | 0.4332 |
| Pixel accuracy, scored pixels | 0.8128 |
| Pixel accuracy, material pixels only | 0.6369 |
| Composition TVD, mean / median / p90 (61 images) | **0.326** / 0.207 / 0.825 |
| Composition mean absolute error | 0.072 |
| Baselines | majority class mIoU 0.013; training-average composition TVD 0.661 |

Four validation images have no material pixel and are left out of composition.

| Class | IoU | Dice | Precision | Recall | Validation images |
|---|---|---|---|---|---|
| concrete | 0.444 | 0.615 | 0.960 | 0.452 | 20 |
| soil_fines | **0.000** | 0.000 | 0.000 | 0.000 | 3 |
| timber | 0.529 | 0.692 | 0.574 | 0.871 | 47 |
| plastic_rigid | **0.188** | 0.317 | 0.785 | 0.199 | 37 |
| plastic_film | 0.551 | 0.710 | 0.619 | 0.834 | 33 |
| metal_ferrous | 0.402 | 0.574 | 0.459 | 0.765 | 31 |
| textile | 0.516 | 0.681 | 0.719 | 0.646 | 27 |
| gypsum_plasterboard | 0.373 | 0.543 | 0.502 | 0.592 | 4 |
| container (not a material) | 0.895 | 0.945 | 0.957 | 0.933 | 52 |

TVD is visible-area composition only. It is not mass or volume.

## 5. Training log
| Epoch | Loss | Patch acc. | Epoch | Loss | Patch acc. | Epoch | Loss | Patch acc. |
|---|---|---|---|---|---|---|---|---|
| 1 | 1.3377 | 0.5574 | 11 | 0.3807 | 0.8854 | 21 | 0.3307 | 0.8993 |
| 2 | 0.6872 | 0.7905 | 12 | 0.3752 | 0.8863 | 22 | 0.3303 | 0.8992 |
| 3 | 0.5809 | 0.8264 | 13 | 0.3679 | 0.8892 | 23 | 0.3275 | 0.8999 |
| 4 | 0.5154 | 0.8488 | 14 | 0.3606 | 0.8910 | 24 | 0.3227 | 0.9016 |
| 5 | 0.4782 | 0.8586 | 15 | 0.3532 | 0.8927 | 25 | 0.3216 | 0.9008 |
| 6 | 0.4534 | 0.8652 | 16 | 0.3485 | 0.8942 | 26 | 0.3209 | 0.9024 |
| 7 | 0.4284 | 0.8728 | 17 | 0.3471 | 0.8944 | 27 | 0.3164 | 0.9032 |
| 8 | 0.4153 | 0.8764 | 18 | 0.3416 | 0.8965 | 28 | 0.3145 | 0.9031 |
| 9 | 0.4039 | 0.8791 | 19 | 0.3388 | 0.8971 | 29 | 0.3125 | 0.9036 |
| 10 | 0.3919 | 0.8823 | 20 | 0.3345 | 0.8990 | 30 | 0.3145 | 0.9027 |

**Not recorded by E2, so not available:**
- Validation loss per epoch.
- Peak **system** memory. Only this process's peak working set was measured (§6).
- Validation metrics at epochs other than the six above. At those six, only the selection score is kept in `run.json`; per-class IoU, Dice, accuracy and TVD are saved for the selected and last epoch.

**Post-hoc diagnostic** (computed after the run on the saved head; not part of E2 or of selection): patch cross-entropy is 0.305 on train (accuracy 0.908) and **0.710 on validation** (accuracy 0.802).

## 6. Comparison with the original seed-123 run
| Compared | Result |
|---|---|
| Selected epoch and score | identical (30, 0.43836483333333337) |
| Selection history (6 checkpoints) | identical |
| Training loss and accuracy, 30 epochs | identical |
| Validation results, per-class metrics, baselines | identical (same file hashes) |
| Head weights file | identical SHA-256 |
| Preprocessing, extraction, targets, selection rule, label space, model | identical |
| Duration | 1,178.7 s against 1,383.3 s |
| Peak process working set | 2,690 MiB against 2,341 MiB |

Validation loss curves cannot be compared: neither run records one.

## 7. Checkpoint
| Item | Value |
|---|---|
| File | `C:\core-data\runs\e2-reproduction-v1.0\e2-20261204T111812Z-1ee8683a\head_selected.safetensors` |
| SHA-256 | `8ecdf94e7ab1f42f84420778bf10cc8a0e8a047be496bf41a8d205b442ec9af5` |
| Equal to | the original head **and** the packaged `v0.1-e2-s123` head |
| Integrity | loads; all weights finite |

## 8. Test set stayed sealed
- The snapshot holds no test data; split counts are 301 / 65 / 0 blocked. The record states `test_split_accessed: false`, and no access log was created.
- A log of Python-level file opens shows **366 snapshot images and 366 masks, no source-dataset file and no file named after a test id**.
- The run record's git hashing reads every untracked repository file as bytes. That includes the CDW-Seg manifest, split file and ingestion reports, which mention test ids and statistics. They are hashed, not parsed.
- The open log does not cover reads made by native libraries or the `git` subprocess.
- No test metric was computed.

## 9. Reproducibility notes
No numerical discrepancy was found. Expected record differences:
- `e2.py` differs from the original run; it matches the E3/E4 code freeze (`64d4f8aa…`). It records three class-weighting fields the original lacks: `class_weighting` and `class_weights` are empty, so **no weighting was applied**. `class_weight_cap` holds its default 5.0, which has no effect without weighting.
- Code hash list: adds snapshot and later evaluation modules; drops `run_e2.py`.
- Input hashes and `files_root` point to the snapshot's manifests; the image and mask bytes are the same.

**Limits of this evidence:**
- Same machine and environment.
- **Cached features were reused** (366 hits, 0 misses), so feature extraction was not repeated here. Earlier the same day, 10 recomputed features matched the cache bit for bit.
- 10 of the 65 validation images are duplicate pairs with differing masks.
- **The code is still not in Git.** Hashes are recorded, but no commit holds these files.

**Preserved with the run:** `run.json` (configuration, environment, code and input hashes, timestamps, log), `snapshot.json`, metric files and both heads. Beside it: `logs\` (console output, opened files), `preflight\` (Git status, implementation hashes, protected-file hashes before and after: 946 files, unchanged), the comparison and diagnostic scripts, and `SHA256SUMS`.

## 10. Recommendation for the next experiment
This run answers whether the frozen snapshot reproduces the baseline: it does. Repeating it again would add nothing.

1. **First, commit `ml/`, `datasets/` and `scripts/ai/`** (needs your instruction).
2. **Next experiment: grouped 5-fold cross-validation on the 366 train and validation images, with the E2 configuration unchanged** ([protocol](BASELINE_BENCHMARK_PROTOCOL.md) §5.2 allows it).
   - Why: 65 validation images give wide uncertainty (E2.1, seed 123: material mIoU 0.375, 95% CI 0.244 to 0.515), and E3 and E4 were judged on them. A better estimate is needed before comparing any new model.
   - It needs a written protocol and approval. Folds go by inferred group, and each exact-duplicate pair must stay in one fold. The test set stays sealed.

`soil_fines` and `plastic_rigid` are the weakest classes. Cross-validation would show how much of that is the small validation set.
