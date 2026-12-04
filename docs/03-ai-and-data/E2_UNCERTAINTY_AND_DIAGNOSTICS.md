# E2.1: Uncertainty and Diagnostics for E2 (validation only)

**Owner:** AI and data workstream · **Date:** 2026-12-02/03 · **Inputs:** the three E2 runs (seeds 42 / 123 / 2026, see [`E2_RESULTS.md`](E2_RESULTS.md)) · **No retraining; test split never accessed.**

**Artefacts** (`C:\core-data\runs\e2\diagnostics\e21-20261202T222240Z\`):

| File | Content |
|---|---|
| `per_image.jsonl` | Per-image statistics: confusion matrices, composition rows, ignored-region prediction counts |
| `reproduction_gate.json` | Gate result |
| `report-20261202T223248Z.json` | **Authoritative report** |
| `report.json` | **Superseded**: its leave-one-group-out sensitivity section had a bug, now fixed (see §6) |

**Code:** `ml/evaluation/bootstrap.py`, `ml/evaluation/diagnostics.py`, `ml/experiments/e2_diag.py`, `scripts/ai/run_e2_diag.py`.

---

## 1. Was inference repeated?

Yes. E2 saved aggregate confusion matrices and per-image composition rows, but **not per-image masks or confusion matrices**, and the group bootstrap needs the latter. The saved selected heads (SHA-256 checked against the run records) were re-applied to the **cached** validation features:

- 65 / 65 cache hits;
- no backbone load and no training;
- a guard that permits **only** the validation split: 0 rejections, no access-log file.

## 2. Reproduction gate: PASSED (exact)

- **Confusion matrices:** for each seed, the sum of the 65 per-image confusion matrices equals the saved E2 matrix **exactly**, integer for integer.
- **Composition:** every per-image composition row (TVD, MAE, predicted fractions) equals the saved row.
- **Majority baseline:** its summed matrix also equals the saved one.

Every interval below is therefore computed on predictions identical to E2's.

## 3. Bootstrap method

| Item | Value |
|---|---|
| Unit | **Inferred groups** from `cdw-seg-v1-inferred-groups-v0`: **23 groups**, 65 images. Sizes 12, 11, 7, 7, 5, 4, 2, 2 and 15 singletons |
| Resampling | 23 groups drawn with replacement per replicate. Every image of a drawn group is included, weighted by the group's multiplicity |
| Replicates | **10,000**; numpy PCG64 seed 20261203. Index matrix SHA-256 is in the report |
| Pairing | The same index matrix for all three seeds, the majority baseline and the training-average baseline |
| Pixel metrics | Multiplicity-weighted pooled confusion matrices, with the harness's conventions. `metrics_from_confusion` is tested equal to `SemSegEvaluator.result()` |
| Composition | Multiplicity-weighted **image-macro** mean of per-image TVD / MAE, over images with a composition domain (61 of 65) |
| Interval | Percentile 95% |
| Missing-class policy | Fixed class sets. A replicate lacking ground-truth support for any class of a set is **class-incomplete** for that metric: excluded from its interval and counted. "Invalid" (no material pixels, or no composition images) is counted separately; it never occurred |
| Seeds | Each seed gets its own dataset-uncertainty interval. The aggregate averages the three seeds' **metric values** within each replicate. **Predictions are never averaged, and seeds aren't treated as extra samples.** Seed SD is reported separately |

**Class support in validation** (number of the 23 groups containing the class): timber 19, metal_ferrous 16, plastic_film 15, plastic_rigid 13, skip bin 11, textile 9, **concrete 6**, **gypsum_plasterboard 3**, **soil_fines 3**.

**Class-incomplete replicates:** 731 / 10,000 for the 8-material set (driven by `soil_fines` and plasterboard), and 11 / 10,000 for the 6-class selection set.

## 4. Results (95% group-bootstrap CIs; validation)

### 4.1 Seed-mean (n = 3 seeds; dataset uncertainty from the bootstrap, seed variation separately)

| Metric | Point | 95% CI (dataset) | Replicates used | Seed SD |
|---|---|---|---|---|
| Material mIoU, all 8 | 0.377 | **[0.244, 0.515]** | 9,269 | 0.008 |
| Material mIoU, selection set (6) | 0.432 | [0.283, 0.605] | 9,989 | 0.009 |
| Material Dice, all 8 | 0.518 | [0.348, 0.634] | 9,269 | 0.009 |
| **Material-only pixel accuracy** | **0.633** | [0.488, 0.829] | 10,000 | 0.008 |
| Scored pixel accuracy (incl. skip bin) | 0.811 | [0.744, 0.894] | 10,000 | 0.002 |
| Composition TVD (image mean) | 0.327 | [0.185, 0.470] | 10,000 | 0.006 |
| Composition MAE (image mean) | 0.073 | [0.041, 0.105] | 10,000 | 0.001 |

**Seed-to-seed variation is about 15× smaller than dataset uncertainty.** Differences between seeds, or small differences between configurations, can't be read as real without paired comparisons.

### 4.2 Per seed (dataset uncertainty)

| Seed (epoch) | Material mIoU (8) | Selection mIoU | Material pixel acc. | TVD |
|---|---|---|---|---|
| 42 (15) | 0.386 [0.250, 0.521] | 0.437 [0.285, 0.610] | 0.638 [0.493, 0.827] | 0.322 [0.183, 0.465] |
| 123 (30) | 0.375 [0.244, 0.515] | 0.438 [0.290, 0.605] | 0.637 [0.491, 0.831] | 0.326 [0.187, 0.470] |
| 2026 (25) | 0.369 [0.235, 0.513] | 0.422 [0.273, 0.601] | 0.623 [0.480, 0.831] | 0.333 [0.184, 0.477] |

### 4.3 Paired comparisons against the baselines (same resamples)

| Comparison (head − baseline) | Seed-mean point | 95% CI | Share of replicates favouring the head |
|---|---|---|---|
| Composition TVD vs **training average** | −0.333 | **[−0.481, −0.202]** | 100% |
| Composition TVD vs **majority** (per seed) | −0.418 to −0.429 | ≈ [−0.615, −0.215] | 100% |
| Composition MAE vs training average (per seed) | −0.073 to −0.075 | ≈ [−0.107, −0.043] | 100% |
| Material mIoU (8) vs majority | +0.364 | [0.226, 0.504] | 100% |
| Material pixel accuracy vs majority (per seed) | +0.36 to +0.38 | ≈ [0.16, 0.64] | 100% |

**Baseline values:**
- Training-average TVD 0.661 [0.607, 0.715].
- Majority (timber everywhere): TVD 0.751 [0.611, 0.853], material mIoU 0.013 [0.005, 0.026].
- Per image, the head beats the training average on 51 / 50 / 50 of 61 images.

### 4.4 Per-class IoU (seed 42; dataset uncertainty)

| Class | IoU | 95% CI | Class-incomplete replicates |
|---|---|---|---|
| skip bin (non-material) | 0.900 | [0.825, 0.954] | 0 |
| plastic_film | 0.554 | [0.241, 0.689] | 0 |
| textile | 0.517 | [0.070, 0.592] | 0 |
| timber | 0.504 | [0.287, 0.739] | 0 |
| gypsum_plasterboard | 0.466 | [0.029, 0.760] | 369 |
| concrete | 0.445 | **[0.013, 0.932]** | 11 |
| metal_ferrous | 0.389 | [0.048, 0.641] | 0 |
| plastic_rigid | 0.211 | [0.074, 0.574] | 0 |
| soil_fines | 0.000 | [0.000, 0.000] | 380 |

**Headline:** the head's advantage over both baselines is robust. Every paired interval excludes 0, and 100% of replicates favour it. **Class-level performance, however, can't be pinned down on this validation set.** Concrete appears in only 6 groups, so its IoU interval spans nearly the whole range.

## 5. Unannotated-area diagnostic (descriptive only)

These pixels have no reliable material ground truth, so **nothing here counts as a false positive or negative**, and no meaning is given to `CP` or to the `GL` polygons. `GL` regions are part of `_background_` in the class masks, so they aren't separated here. `out_of_set` predictions are 0 by construction, because the head can only predict trained classes.

| Region | Pixels (val) | Images | Predicted as any material | Predicted as skip bin | Largest material shares (pooled) |
|---|---|---|---|---|---|
| `_background_` (unlabelled scene + unannotated debris, including GL) | 190,213,754 | 65 | 0.49 / 0.54 / 0.51 (seeds 42 / 123 / 2026) | 0.51 / 0.46 / 0.49 | metal_ferrous 0.22–0.26, timber 0.08–0.12, plastic_rigid 0.04–0.05, plastic_film ≈ 0.05; soil_fines 0.00 / 0.08 / 0.02 |
| `CP` (unresolved: cardboard or corrugated plastic) | 26,234,212 | 33 | 0.92 / 0.89 / 0.92 | 0.08 / 0.11 / 0.08 | plastic_film 0.41–0.44, timber 0.24–0.32, textile 0.05–0.12, plasterboard 0.05–0.10 |

**Reading:**
- The head has **no background class**, so about half of all unannotated pixels (sky, ground, buildings, unlabelled debris) are given a material label, most often "ferrous metal".
- For deployment, whole-image fractions are therefore contaminated by scene content. The inference package warns about this and supports an ROI mask.
- `CP` regions are mostly labelled plastic film or timber. That is descriptive only and doesn't resolve what `CP` means.

## 6. Sensitivity: leaving out each of the two large groups (seed-mean point estimates)

| Removed group | Images | Material mIoU (8) | Selection mIoU | Head TVD | Training-average TVD |
|---|---|---|---|---|---|
| none | — | 0.377 | 0.432 | 0.327 | 0.661 |
| `cdwseg-ig-c24dc4aa73` | 12 | 0.401 | 0.455 | 0.298 | 0.661 |
| `cdwseg-ig-e18d5970c7` | 11 | 0.354 | 0.401 | 0.353 | 0.679 |

A single group moves the mIoU by ±0.025, but **no conclusion flips**: the head beats both baselines either way.

The superseded `report.json` printed the full-data mIoU in both rows; its composition column was correct. Fixed in `e2_diag.py`, with a regression test.

## 7. Limitations

1. **23 uneven groups;** two of them hold 23 of the 65 images. Percentile intervals with this few clusters may be **too narrow**, so treat them as approximate.
2. **Excluding class-incomplete replicates conditions the interval** on the class being present.
3. **Inferred groups aren't true site identifiers.** Leakage between "groups" from the same site can't be ruled out.
4. **Validation was also used to select checkpoints,** so the point estimates are slightly optimistic.
5. **No test evaluation.** One public dataset (Melbourne skip bins); **no claim about Indian sites.**

## 8. Test-split isolation evidence

- **Re-inference guard:** allowed `{"val"}` only, with 0 rejections. Its counts show `blocked_total` 365 (train and test ids, recognised by id only and never parsed).
- **Access log:** `runs/e2/test_access.jsonl` doesn't exist, so there were no events.
- **Records:** every output records `test_split_accessed: false`.
