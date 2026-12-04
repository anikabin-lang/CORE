# E2 Results: Frozen DINOv2-S + Linear Head on CDW-Seg v1

**Owner:** AI and data workstream · **Executed:** 2026-12-02 / 03 (UTC 20:54–22:10) · **Status:** completed, 3 of 3 seeds

> **All numbers below are VALIDATION results** (65 images; 61 with annotated material). They are not test results; the test split was never accessed. They come from one public dataset of skip bins in Melbourne, so **they say nothing about generalisation to other sites, to Indian C&D waste, or about commercial readiness.** Composition values are **visible-area fractions only**, never mass.

Runner, preprocessing and isolation design: [`E2_EXPERIMENT.md`](E2_EXPERIMENT.md). Metric conventions: [`EVALUATION_HARNESS.md`](EVALUATION_HARNESS.md). Protocol: [`BASELINE_BENCHMARK_PROTOCOL.md`](BASELINE_BENCHMARK_PROTOCOL.md).

---

## 1. Objective

Establish whether **frozen DINOv2 ViT-S/14 patch features with a strictly linear head** learn useful material segmentation and visible-area composition on CDW-Seg v1, compared with two no-learning baselines. The training settings were preregistered and not tuned.

## 2. Dataset and split

| Item | Value |
|---|---|
| Dataset | CDW-Seg v1 (`datasets/manifests/public/cdw-seg/v1`), licence CC0-1.0 |
| Split | `cdw-seg-v1-inferred-groups-v0`: **train 301**, **val 65**, test 64 (**blocked**) |
| Label space | `candidates-0.1` via `datasets/mappings/cdw-seg-v1.yaml`. 8 materials (concrete, soil_fines, timber, plastic_rigid, plastic_film, metal_ferrous, textile, gypsum_plasterboard), plus `ignore_container` (skip bin), scored as non-material. Ignored: `_background_` (unlabelled, which includes `GL`) and `CP` (unresolved) |
| Val pixels | 388,756,168 scored; 190,213,754 unlabelled and 26,234,212 `CP` ignored; 0 unmapped; 0 predicted out-of-set |
| Composition domain | 61 val images. 4 have no annotated material (`2022_0150`, `0152`, `0153`, `0154`) and are excluded, not scored as 0 |

Input hashes (manifest, `dataset.yaml`, split, mapping) are identical across the three run records.

## 3. Model provenance

| Item | Value |
|---|---|
| Model | `facebook/dinov2-small`, **canonical revision `ed25f3a31f01632728cabb09d1542f84ab7b0056`** (model card tagged `apache-2.0`) |
| Checkpoint | `model.safetensors` SHA-256 `ae1e99fcefd534ed978cdeb8326f08030c96e28b7a81ffcbc98a857c84d14be1`, verified before every load |
| Config files | `config.json` blob `5664b325…`, `preprocessor_config.json` blob `ff5b47c2…`; identical at the canonical revision (checked through the Hub API on 2026-12-03) |
| Local copy | Originally downloaded from revision `150c8e7…` (card tagged `cc-by-nc-4.0`). Byte-identical files, **not re-downloaded**. `PROVENANCE.json` names the canonical revision and keeps the original download record and the licence-metadata discrepancy |
| Licence status | Upstream states Apache-2.0 for code and weights. **Commercial legal clearance has not been independently established** |

## 4. Frozen-feature configuration

- **Input:** manifest JPEG (EXIF-oriented), long side 518 with exact round-half-up, `PIL` BILINEAR, ImageNet normalisation, zero-padded bottom/right to a multiple of 14.
- **Features:** `last_hidden_state` with CLS dropped, row-major patches reshaped to (384, gh, gw), FP32, eager attention, deterministic algorithms, 6 threads. The backbone is frozen and checked before and after training.
- **Real image sizes in train/val:** 10 distinct sizes, giving grids from 37 × 21 to 28 × 37.
- **Cache:** 358 entries, one per unique train/val image checksum (8 val/train images are byte-duplicates). Every cache key uses the canonical revision.

## 5. Training configuration (preregistered, unchanged)

Strictly linear head (`Conv2d 384 → 9`, 1 × 1); AdamW, lr 1e-3, weight decay 1e-4; 30 epochs; 8 images per batch; unweighted cross-entropy (ignore 255); validation every 5 epochs; FP32; patch target = majority class if at least 50% of the footprint's pixels are scored; per-axis footprints. **Selection:** max val material mIoU excluding `soil_fines` and `gypsum_plasterboard`, ties to the earliest epoch. Seeds 42, 123 and 2026.

## 6. Per-seed results (validation)

| Seed | Run ID | Selected epoch | Selection score* | Material mIoU (all 8) | Material mDice | Pixel acc. (scored) | Pixel acc. (material rows) | Composition TVD mean / median / p90 | Composition MAE mean |
|---|---|---|---|---|---|---|---|---|---|
| 42 | `e2-20261202T205457Z-edca0242` | 15 | 0.437 | 0.386 | 0.528 | 0.811 | 0.638 | 0.322 / 0.261 / 0.821 | 0.072 |
| 123 | `e2-20261202T212405Z-ebcbb5aa` | 30 | 0.438 | 0.375 | 0.516 | 0.813 | 0.637 | 0.326 / 0.207 / 0.825 | 0.072 |
| 2026 | `e2-20261202T214719Z-86e4de6d` | 25 | 0.422 | 0.369 | 0.511 | 0.810 | 0.623 | 0.333 / 0.234 / 0.846 | 0.074 |

\* The selection score excludes `soil_fines` and `gypsum_plasterboard`. **It is optimistic,** because the same validation set chose the epoch.

**Selected vs last epoch (material mIoU):** seed 42: 0.386 vs 0.371; seed 123: same epoch; seed 2026: 0.369 vs 0.371. Selection bias is small.

Validation history (selection score at epochs 5–30):
- seed 42: 0.401, 0.436, **0.437**, 0.424, 0.431, 0.422
- seed 123: 0.418, 0.414, 0.432, 0.438, 0.431, **0.438**
- seed 2026: 0.352, 0.401, 0.410, 0.415, **0.422**, 0.420

The curves plateau around epochs 15–30. Seed 123 selected the final epoch, so its head may still have been improving slowly. The settings were not retuned.

## 7. Mean and standard deviation across seeds (n = 3, sample SD, ddof = 1)

| Metric | Mean ± SD | Range |
|---|---|---|
| Selection score | 0.432 ± 0.009 | 0.422–0.438 |
| Material mIoU (all 8 present classes) | **0.377 ± 0.008** | 0.370–0.386 |
| Material mDice | 0.518 ± 0.009 | 0.511–0.528 |
| Pixel accuracy (scored) | 0.811 ± 0.002 | 0.810–0.813 |
| Composition TVD (image mean) | **0.327 ± 0.006** | 0.322–0.334 |
| Composition MAE (image mean) | 0.073 ± 0.001 | 0.072–0.074 |

**The SD is not a confidence interval.** Features are fixed, so seeds change only the head's initialisation and shuffle order. Uncertainty from the 65-image validation set itself is not captured: bootstrap intervals (protocol §8.5) aren't implemented yet. MAE is averaged over 9 bins (8 materials + `other_pred`), so TVD = 4.5 × MAE; the two are not independent evidence.

## 8. Baseline comparison (same 65 validation images; both baselines fitted on train only)

| Predictor | Material mIoU | Pixel acc. (scored) | Composition TVD mean (median) |
|---|---|---|---|
| Majority class (**timber** everywhere, chosen from 301 training images) | 0.013 | 0.106 | 0.751 (0.895) |
| Training-average composition (300 training images with material; fractions only, no mask) | n/a | n/a | 0.661 (0.658) |
| **DINOv2-S + linear head (mean of 3 seeds)** | **0.377** | **0.811** | **0.327** (0.21–0.26) |

**Paired per-image composition** against the training-average baseline, on the 61 scorable images: the head's TVD is lower on **51, 50 and 50 images** (seeds 42 / 123 / 2026), with median paired differences of −0.370, −0.408 and −0.386. That is a consistent improvement, not one driven by a few images. About 10 images per seed are still worse than the baseline.

**The majority baseline per class:** it predicts timber, so timber IoU is 0.106 (precision 0.106, recall 1.0) and every other class is 0. Its mIoU is roughly 0.106 / 8.

## 9. Per-class analysis (validation, mean over 3 seeds)

| Class | Val GT pixels | IoU (± SD) | Dice | Precision | Recall | Main confusion (seed 42, % of GT pixels) |
|---|---|---|---|---|---|---|
| ignore_container (non-material) | 231,066,122 | 0.899 ± 0.004 | 0.947 | 0.962 | 0.933 | timber 3.4%, metal 2.7% |
| plastic_film | 19,944,629 | 0.551 ± 0.003 | 0.710 | 0.620 | 0.832 | timber 9.7% |
| timber | 41,220,875 | 0.523 ± 0.016 | 0.687 | 0.564 | **0.880** | metal 3.8%, container 3.5%; **over-predicted** (precision 0.56) |
| textile | 20,840,043 | 0.495 ± 0.037 | 0.662 | 0.763 | 0.587 | plastic_film 16.8%, timber 15.2% |
| concrete | 29,331,417 | 0.445 ± 0.001 | 0.616 | **0.957** | **0.454** | **timber 47.3%** |
| gypsum_plasterboard ‡ | 1,203,330 | 0.422 ± 0.046 | 0.592 | 0.613 | 0.579 | plastic_film 13.1%, container 9.0% |
| metal_ferrous | 20,358,510 | 0.387 ± 0.016 | 0.558 | **0.439** | 0.767 | container 13.4%, timber 9.6%; attracts plastic_rigid |
| plastic_rigid | 24,717,099 | **0.192 ± 0.017** | 0.322 | 0.780 | **0.203** | **metal_ferrous 34.5%**, timber 15.9%, plastic_film 11.6% |
| soil_fines ‡ | **74,143** | **0.000 ± 0.000** | 0.000 | 0.000 | 0.000 | container 39.4%, plasterboard 25.7%, timber 24.3%; never predicted |

‡ Excluded from checkpoint selection because of low validation coverage (protocol §5.2); still reported.

**Failure analysis:**
1. **Concrete → timber is the largest single error.** Nearly half of all concrete pixels are labelled timber, while concrete predictions are rarely wrong (precision 0.96). The head under-calls concrete in favour of timber, the most frequent material in training.
2. **Rigid plastic is mostly mistaken for metal** (34.5%), consistent with the steel/hard-plastic confusion the dataset authors reported. IoU 0.19 is the weakest of the classes with real coverage.
3. **Soil/fines fails completely.** It has only 74 k validation pixels (0.02% of scored pixels), and fine granular material is poorly resolved at about 108 × 108 original pixels per patch. This class can't be judged from this validation set.
4. **Metal_ferrous** has high recall but low precision: it absorbs plastic_rigid and some skip-bin pixels.
5. **The skip bin itself** is segmented well (IoU 0.90). It dominates scored pixels, which is why scored pixel accuracy (0.81) looks much better than material-only pixel accuracy (0.62–0.64). **Pixel accuracy should not be read as material performance.**

## 10. Composition analysis (visible-area fractions only)

- **Mean per-image TVD** is 0.327 for the head vs 0.661 for the training-average baseline and 0.751 for majority. The median is lower (0.21–0.26), but the p90 is about 0.82–0.85, so a minority of images are badly wrong. Those are typically images dominated by one material that the head confuses (e.g. concrete read as timber).
- **Per-class mean absolute error, head vs baseline (seed 42):**
  - concrete 0.090 vs 0.182;
  - timber 0.134 vs 0.282;
  - plastic_film 0.087 vs 0.227;
  - metal_ferrous 0.100 vs 0.223;
  - plastic_rigid 0.113 vs 0.158;
  - textile 0.052 vs 0.108;
  - plasterboard 0.010 vs 0.058;
  - soil_fines 0.001 vs 0.083;
  - `other_pred` (material pixels predicted as skip bin) 0.057 vs 0.
- These are **image-level visible-area shares within annotated material**. Unannotated debris (class 0, including glass) is outside the domain. **No mass, volume or density is implied.**
- **Not reported:** the "material predicted in unannotated area" diagnostic (protocol §4.4) isn't implemented yet.

## 11. Runtime and hardware (CPU only: Ryzen 5 5600H, 16 GB; torch 2.14.0+cpu)

| Seed | Total | Features (extract / cache load) | Train targets | Val masks + baselines | Head training (excl. val) | Validation passes (6×) | Peak working set |
|---|---|---|---|---|---|---|---|
| 42 | 28.9 min | 408 s (358 extracted, ~1.1 s/img) | 100 s | 201 s | 33 s | 974 s | 2.37 GB |
| 123 | 23.1 min | 67 s (366 cache hits) | 97 s | 201 s | 33 s | 963 s | 2.34 GB |
| 2026 | 22.9 min | 66 s (366 cache hits) | 97 s | 201 s | 33 s | 951 s | 2.28 GB |

- **Full-resolution validation dominates the runtime** (about 160 s per pass). Training the linear head takes about 33 s.
- **Cache:** seed 42 had 358 misses and 8 hits (the 8 byte-duplicate images), exactly as predicted. Seeds 123 and 2026 had 366 hits and 0 misses. There were 0 invalid entries.
- **Execution incident:** during seed 2026, Claude Code stopped the controlling background shell because *system* memory was critically low (about 2.5 GB free of 15.3 GB, with other applications running). The seed 2026 Python process kept running, completed normally (exit 0), and wrote its own record. **No run was restarted or rerun.** All three records passed the comparability checks.

## 12. Test-split isolation evidence

- Every run record states `test_split_accessed: false`. This holds **by construction**: test rows are never JSON-parsed or stored, and any request for them raises before a path is built.
- `test_access.jsonl` **does not exist**: there were zero rejected and zero authorised test-access events.
- **Split counts in every record:** train 301, val 65, `blocked_total` 64.
- **The feature cache holds exactly 358 image checksums,** equal to the set of unique train/val checksums obtained through the guard. Test checksums were never read for this comparison.
- The aggregate summary asserts `test_split_accessed: false` and completed status for all three runs.

## 13. Limitations and recommendations

**Limitations:**
1. Validation only, n = 65 (61 for composition); one dataset, one city, skip-bin scenes. No confidence intervals; the seed SD understates uncertainty.
2. **The selected-epoch metrics are slightly optimistic,** because selection and reporting share the validation set.
3. **The 518-px long side is coarse** (about 108 px patches on 4000 × 3000 images), which hurts thin or fine classes.
4. **Two thin classes:** `soil_fines` (74 k pixels) and `gypsum_plasterboard` (1.2 M pixels) can't be judged reliably.
5. **Unannotated debris and `CP`** (unresolved cardboard / corrugated plastic) are ignored; `GL` (glass) is inside class 0.
6. **The scope of the assessment:** frozen features are clearly better than both baselines, consistently across seeds, on this dataset. That shows the features carry material information that a linear head can use. It does **not** show suitability for CORE's field conditions, which needs the pilot data (protocol §10).

**Recommended next experiments.** Each needs new preregistration; none is tuned on these validation results:
1. Add **bootstrap CIs** grouped by inferred group, and the unannotated-area diagnostic, to the harness before any further comparisons.
2. **Resolution ablation:** a higher long side, or tiling, with frozen features, to test whether the concrete / timber / fines errors come from resolution.
3. **Soft or class-balanced targets** as a preregistered ablation, aimed at concrete recall and rigid plastic.
4. **Speed up validation** by upsampling only to a capped resolution for checkpoint selection, keeping the final full-resolution evaluation. That would make more seeds and ablations practical on CPU.
5. Keep the **test split untouched** until a candidate is frozen and preregistered (protocol §8.2, §9.2).
