# E3 Resolution Ablation Protocol (with the conditional E4 class-balancing preregistration)

**Owner:** AI and data workstream · **Preregistered:** 2026-12-02 22:57 UTC, **before any E3 or E4 training**
**Code state at registration:** `ml/experiments` and `ml/evaluation` frozen after 77/77 tests passed. Every E3/E4 run record must carry identical `code_hashes`, checked by the summariser.
**Data:** CDW-Seg v1, split `cdw-seg-v1-inferred-groups-v0`. Train 301 / val 65. **Test never accessed.**

E2 validation results motivate the hypotheses below. **No setting here was tuned on them.**

---

## 1. Question

Does a finer patch grid (a higher input long side) improve frozen DINOv2-S + linear-head material segmentation and visible-area composition on CDW-Seg, at acceptable CPU cost?

## 2. Arms

| Arm | Long side | Grid (4000 × 3000 image) | Status tonight |
|---|---|---|---|
| **E2 (reference)** | 518 | 28 × 37 | Completed (3 seeds). Reused, not re-run |
| **E3** | **588** | 32 × 42 | **To be executed (3 seeds)** |
| Future option | 784 | 42 × 56 | Measured only (2.6 s/img synthetic) |
| Future option | 1036 global | 56 × 74 | Measured only (8.2 s/img); relies on interpolated positional embeddings far beyond 518 |
| Future option | 1036 as 4 × 518 tiles | 56 × 74 | Measured only (2.6 s/img); native-resolution tiles. The preferred future high-resolution arm |

**Why the E2 arm isn't re-run:** the E2.1 reproduction gate showed that the frozen code reproduces E2's validation outputs exactly. The only code changes since E2 are path, id and optional-weighting extensions whose defaults are tested to be bit-identical.

## 3. Fixed (identical to E2)

- **Model:** checkpoint `facebook/dinov2-small@ed25f3a…` (SHA-256 `ae1e99fc…`), frozen, `last_hidden_state` without CLS, FP32, eager attention, 6 threads, deterministic algorithms.
- **Preprocessing:** exact round-half-up resize, `PIL` BILINEAR, ImageNet normalisation, zero padding to a multiple of 14, per-axis patch footprints, 50% majority patch targets.
- **Head and training:** linear 384 → 9 head; AdamW, lr 1e-3, weight decay 1e-4; 30 epochs; batch 8 images; unweighted cross-entropy; validation every 5 epochs.
- **Selection:** checkpoint chosen by selection-set mIoU (excludes `soil_fines` and `gypsum_plasterboard`), ties to the earliest epoch.
- **Seeds:** 42, 123, 2026.
- **Label space and evaluation:** `candidates-0.1`, and the evaluation harness unchanged.

**Only the long side changes (518 → 588).** E3 has its own feature cache (`cache/core/e3`) because the preprocessing differs. Cache keys include the long side.

## 4. Hypotheses (two-sided; the direction is the expectation)

- **H1:** concrete recall and concrete IoU increase.
- **H2:** rigid-plastic IoU increases.
- **H3:** composition TVD decreases.
- **H4 (cost):** about 1.5× feature-extraction time and about 1.3× cache size versus E2. Measured synthetically: 1.0 s vs 0.66 s per 4000 × 3000 image, and 1.97 MB vs 1.52 MB of features.

**Expectation, written down before running:** 588 px shrinks the patch footprint only from about 108 to about 95 original pixels, so **small effects are expected**. Seed SD (about 0.008) is roughly 15× smaller than dataset uncertainty (the selection-mIoU CI spans about 0.32).

## 5. Decision rule for adopting E3 over E2 (preregistered, operational, project-specific)

All of these must hold. Each is evaluated **seed-paired** (E3 seed s vs E2 seed s) on validation:

1. Seed-mean selection-set mIoU ≥ E2 + **0.010** (E2 = 0.4322).
2. At least **2 of 3** seed pairs improve on selection-set mIoU.
3. Seed-mean all-8-class material mIoU does not fall by more than **0.010**.
4. Seed-mean composition TVD does not worsen by more than **0.010**.
5. The gain isn't driven by the skip bin. This holds by construction, since the selection set contains materials only. In addition, no material class with ≥ 1 M validation GT pixels may lose more than **0.05** seed-mean IoU.
6. **Cost is feasible:** packaged-inference time per image ≤ 2× E2, and training-run peak working set ≤ 4 GB.

**Reporting regardless of the decision:**
- the paired group-bootstrap difference (E3 − E2) with a 95% CI for each metric (`run_e2_diag.py compare`, 10,000 replicates, seed 20261203, 23 groups);
- the share of replicates with difference ≥ 0.

These thresholds are operational. A difference that passes them can still have a bootstrap CI that includes 0, and that must be stated.

## 6. Execution constraints

- **Sequential, one process per seed.** Each record is checked after its seed finishes.
- **Don't start** with less than 4 GB of free RAM, or less than 2 hours of the session window left.
- **If the controller shell is reaped,** inspect the child process and don't restart successful work.

## 7. E4: conditional class-balancing (preregistered at the same time)

**Trigger** (evaluated on the preferred model after the E3 decision: E3 if adopted, otherwise E2). Run E4 if **either**:
- seed-mean concrete recall < **0.60**; or
- seed-mean rigid-plastic IoU < **0.30**.

For reference, E2 has concrete recall 0.454 and rigid-plastic IoU 0.192.

**Design:** identical to E2 at **518 px**, which isolates the loss change from resolution. The E2 feature cache is reused because the keys are identical. Only the loss changes:

- **Frequencies:** f_c = share of **training patch targets** of scored class c (ignore = 255 excluded; all 9 scored classes including the skip bin), counted over the 301 training images. The loss operates on patch targets, not pixels.
- **Weights:** w_c = f_c^(−½), normalised so Σ_c f_c·w_c = 1, then **capped at 5.0**. Classes with zero training patches get w_c = 0; they can't occur as targets.
- **Loss:** `cross_entropy(weight=w, ignore_index=255, reduction="sum")` divided by the number of valid patches in the batch. Everything else is as in E2. The weights are computed from training labels only and recorded in each run record.

**Decision rule for adopting E4 over E2:** the same six criteria as §5 (seed-paired against E2), plus:

7. At least one target metric (concrete recall, rigid-plastic IoU) improves seed-mean by ≥ 0.05.
8. Timber IoU (the class currently over-predicted) doesn't fall by more than 0.05.

## 8. Final selection among candidates

- **E2 is the default.**
- A candidate replaces E2 only if it passes its decision rule.
- If both E3 and E4 pass, choose the higher seed-mean selection-set mIoU. If the difference is under 0.005, choose the cheaper one (E4 at 518).
- **No combined 588 px + weighting arm is run tonight**, because it's untested.
- **Seed choice within the chosen experiment:** highest validation selection score, ties to the earliest epoch, as for the E2 package.
- **The selected model is a validation-selected development candidate.** It isn't test-evaluated or field-validated.
