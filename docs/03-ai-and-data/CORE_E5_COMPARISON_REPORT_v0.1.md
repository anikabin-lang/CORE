# CORE E5 comparison report v0.1: non-linear segmentation head

**Date:** 2026-12-05 · **Owner:** Anika (AI/ML and Data) · **Preregistration:** `E5_NONLINEAR_HEAD_EXPERIMENT_v0.1.md`
**Status:** research evidence only. No model is adopted, tested on the sealed test set or described as final.

## 1. Decision

**E5 is rejected as a candidate.** It fails four of the eight preregistered criteria (1, 2, 3 and 5).

| # | Criterion (E5 against E2 unless stated) | Result | Threshold | Outcome |
|---|---|---|---|---|
| 1 | Six-material mIoU gain | −0.003 | ≥ 0.010 | **fail** |
| 2 | Paired replicates with a positive difference | 48.9% | ≥ 95% | **fail** |
| 3 | Rigid-plastic IoU gain | +0.015 | ≥ 0.05 | **fail** |
| 4 | Rigid-plastic patch recall: training gain; held-out gain | +0.220; +0.018 | ≥ 0.10; > 0 | pass |
| 5 | Largest IoU loss in a guarded class (textile) | 0.047 | ≤ 0.03 | **fail** |
| 6 | Mean TVD worsening | −0.003 (slightly better) | ≤ 0.010 | pass |
| 7 | Six-material mIoU over the 90-epoch control | +0.009 | ≥ 0.005 | pass |
| 8 | Peak E5 process working set | 1,739 MiB | ≤ 4,096 MiB | pass |

Criteria 4 and 7 pass but do not mean the head is useful: the held-out part of criterion 4 only had to be above
zero, and criterion 7 is passed against a control that is itself worse than E2.

## 2. What was run

Three arms, seeds 42, 123 and 2026, the five grouped folds of v0.1, 366 development images, cached CPU features.
E2 seed 123 is the grouped-CV run, accepted after the gate: its configuration, folds and environment match, and
retraining all five folds gave bit-identical weights and losses. The other 40 fold-runs were trained.
Each arm-seed gives exactly one out-of-fold prediction per image.

## 3. Pooled results

| Metric (mean of 3 seeds; 95% group interval) | A: E2 linear, 30 ep | B: E5 non-linear, 30 ep | C: linear, 90 ep |
|---|---|---|---|
| Six-material mIoU | 0.514 (0.420 to 0.571) | 0.512 (0.410 to 0.574) | 0.503 (0.409 to 0.556) |
| Eight-material mIoU | 0.510 (0.437 to 0.544) | 0.501 (0.411 to 0.547) | 0.489 (0.409 to 0.534) |
| Pixel accuracy, material | 0.748 (0.655 to 0.809) | 0.746 (0.639 to 0.811) | 0.735 (0.632 to 0.796) |
| TVD mean | 0.255 (0.191 to 0.323) | 0.252 (0.186 to 0.331) | 0.264 (0.202 to 0.338) |
| Eight-material mean Dice | 0.653 | 0.643 | 0.634 |
| Pixel accuracy, all scored | 0.820 | 0.824 | 0.811 |
| TVD median | 0.171 | 0.174 | 0.177 |
| TVD p90 | 0.649 | 0.648 | 0.672 |

Seed variability (standard deviation over three seeds), reported separately from the group intervals:

| Arm | SD six mIoU | SD eight mIoU | SD TVD |
|---|---|---|---|
| e2 | 0.0095 | 0.0075 | 0.0060 |
| e5 | 0.0033 | 0.0081 | 0.0041 |
| control90 | 0.0045 | 0.0101 | 0.0050 |

The group intervals say how much a number depends on which groups are in the data. They do not include training
or seed variation.

The E5 − E2 six-material difference (−0.003) is smaller than E2's own seed standard deviation (0.0095). The
single-seed E2 figure reported in grouped CV v0.1 (0.521) was the highest of the three seeds; the mean is 0.514.

### Paired group bootstrap (10,000 replicates, one index matrix for all arms and seeds)

| Paired difference (95% interval; share > 0) | E5 − E2 | control − E2 | E5 − control |
|---|---|---|---|
| miou_six | -0.003 (-0.035 to +0.020; 0.49) | -0.011 (-0.026 to +0.004; 0.09) | +0.009 (-0.016 to +0.028; 0.79) |
| miou_materials8 | -0.009 (-0.041 to +0.016; 0.33) | -0.020 (-0.045 to +0.007; 0.09) | +0.011 (-0.012 to +0.029; 0.86) |
| pixel_accuracy_material | -0.001 (-0.027 to +0.015; 0.45) | -0.013 (-0.035 to +0.003; 0.06) | +0.012 (-0.004 to +0.022; 0.94) |
| tvd_mean | -0.003 (-0.022 to +0.029; 0.38) | +0.009 (-0.009 to +0.035; 0.82) | -0.012 (-0.020 to +0.001; 0.03) |
| iou_ignore_container | +0.017 (-0.001 to +0.039; 0.97) | -0.007 (-0.016 to +0.004; 0.10) | +0.024 (+0.010 to +0.039; 1.00) |
| iou_concrete | +0.007 (-0.019 to +0.032; 0.70) | -0.008 (-0.026 to +0.014; 0.25) | +0.015 (-0.017 to +0.035; 0.84) |
| iou_soil_fines | -0.035 (-0.099 to +0.040; 0.36) | -0.077 (-0.169 to +0.035; 0.24) | +0.042 (-0.008 to +0.071; 0.95) |
| iou_timber | +0.001 (-0.012 to +0.016; 0.66) | -0.007 (-0.014 to +0.009; 0.15) | +0.009 (-0.006 to +0.017; 0.91) |
| iou_plastic_rigid | +0.015 (-0.010 to +0.042; 0.89) | -0.003 (-0.017 to +0.007; 0.28) | +0.018 (-0.004 to +0.045; 0.94) |
| iou_plastic_film | +0.004 (-0.044 to +0.050; 0.58) | -0.020 (-0.036 to -0.007; 0.00) | +0.024 (-0.013 to +0.063; 0.91) |
| iou_metal_ferrous | +0.004 (-0.014 to +0.027; 0.68) | -0.002 (-0.014 to +0.018; 0.39) | +0.006 (-0.023 to +0.032; 0.69) |
| iou_textile | -0.047 (-0.171 to +0.037; 0.30) | -0.026 (-0.102 to +0.042; 0.27) | -0.021 (-0.087 to +0.061; 0.29) |
| iou_gypsum_plasterboard | -0.021 (-0.082 to +0.023; 0.18) | -0.019 (-0.062 to +0.026; 0.26) | -0.002 (-0.048 to +0.018; 0.45) |

## 4. The hypothesis is not supported

The hypothesis named two confusions. Neither improved.

| True plastic_rigid predicted as | e2 | e5 | control90 |
|---|---|---|---|
| plastic_rigid | 25.1% | 27.0% | 25.2% |
| metal_ferrous | 36.7% | 36.8% | 35.6% |
| timber | 11.1% | 9.8% | 11.4% |
| plastic_film | 10.2% | 12.6% | 11.4% |

| True textile predicted as | e2 | e5 | control90 |
|---|---|---|---|
| textile | 34.9% | 25.8% | 33.4% |
| plastic_film | 24.2% | 32.1% | 25.7% |
| timber | 13.6% | 13.8% | 13.6% |
| metal_ferrous | 6.9% | 7.8% | 6.0% |

- **Rigid plastic read as ferrous metal:** unchanged (36.7% → 36.8%). Rigid IoU rose by 0.015 in all three seeds,
  but the paired interval crosses zero (−0.010 to +0.042) and the gain is under a third of the threshold.
- **Textile read as plastic film:** worse (24.2% → 32.1%). Textile recall fell from 0.349 to 0.258 and IoU by 0.047;
  its paired interval is wide (−0.171 to +0.037).
- The skip-container class improved (IoU +0.017, positive in 97% of replicates). This was not a hypothesis or a
  criterion, so it is an observation only.

## 5. Capacity, training time and generalisation

| Patch recall (mean of 3 seeds) | e2 train | e2 held-out | e5 train | e5 held-out | control90 train | control90 held-out |
|---|---|---|---|---|---|---|
| concrete | 0.919 | 0.786 | 0.969 | 0.801 | 0.930 | 0.766 |
| concrete (material only) | 0.933 | 0.809 | 0.974 | 0.818 | 0.943 | 0.788 |
| soil_fines | 0.884 | 0.632 | 0.935 | 0.613 | 0.895 | 0.574 |
| soil_fines (material only) | 0.921 | 0.714 | 0.951 | 0.714 | 0.927 | 0.655 |
| timber | 0.935 | 0.876 | 0.978 | 0.877 | 0.942 | 0.866 |
| timber (material only) | 0.953 | 0.919 | 0.983 | 0.906 | 0.957 | 0.909 |
| plastic_rigid | 0.670 | 0.335 | 0.890 | 0.353 | 0.702 | 0.334 |
| plastic_rigid (material only) | 0.696 | 0.357 | 0.903 | 0.372 | 0.726 | 0.356 |
| plastic_film | 0.880 | 0.781 | 0.955 | 0.811 | 0.889 | 0.774 |
| plastic_film (material only) | 0.897 | 0.806 | 0.964 | 0.829 | 0.907 | 0.796 |
| metal_ferrous | 0.888 | 0.724 | 0.963 | 0.728 | 0.899 | 0.719 |
| metal_ferrous (material only) | 0.921 | 0.785 | 0.976 | 0.787 | 0.930 | 0.782 |
| textile | 0.767 | 0.359 | 0.899 | 0.297 | 0.815 | 0.362 |
| textile (material only) | 0.787 | 0.377 | 0.910 | 0.315 | 0.834 | 0.384 |
| gypsum_plasterboard | 0.800 | 0.583 | 0.929 | 0.590 | 0.840 | 0.565 |
| gypsum_plasterboard (material only) | 0.821 | 0.608 | 0.940 | 0.606 | 0.859 | 0.586 |

E5 fits the training data much better than E2 and does not transfer it:

| Rigid plastic | E2 | E5 | 90-epoch control |
|---|---|---|---|
| Training-patch recall | 0.670 | 0.890 | 0.702 |
| Held-out patch recall | 0.335 | 0.353 | 0.334 |
| Final training loss (range over folds and seeds) | 0.30–0.33 | 0.10–0.12 | 0.26–0.29 |

**Preregistered interpretations:**

- **Under-training: not found.** The control lost 0.011 six-material mIoU and added 0.009 TVD. It fails the
  analogues of criteria 1, 2 and 3 (and passes 5 and 6). Its first 30 epochs repeat E2 exactly for every seed, so
  the difference comes from the extra 60 epochs, which lowered training loss without helping held-out groups.
  Plastic-film IoU fell by 0.020 (interval −0.036 to −0.007).
- **"Representation or data may be limiting" did not formally trigger.** It required neither arm to raise held-out
  rigid-plastic recall, and E5 raised it by 0.018.

**Reading (not a preregistered conclusion):** more head capacity and more training time both improve the fit to
training patches and leave held-out rigid plastic almost unchanged. That points to generalisation across groups,
not to capacity or optimisation time, as the limit. It does not separate "too little varied data" from "the frozen
features cannot tell these materials apart".

## 6. Classes

| IoU by class | e2 | e5 | control90 |
|---|---|---|---|
| ignore_container | 0.858 | 0.875 | 0.851 |
| concrete | 0.654 | 0.662 | 0.646 |
| soil_fines | 0.536 | 0.500 | 0.459 |
| timber | 0.739 | 0.740 | 0.732 |
| plastic_rigid | 0.183 | 0.198 | 0.180 |
| plastic_film | 0.633 | 0.637 | 0.613 |
| metal_ferrous | 0.618 | 0.622 | 0.616 |
| textile | 0.258 | 0.211 | 0.232 |
| gypsum_plasterboard | 0.458 | 0.437 | 0.438 |

| Dice by class | e2 | e5 | control90 |
|---|---|---|---|
| ignore_container | 0.923 | 0.933 | 0.920 |
| concrete | 0.791 | 0.796 | 0.785 |
| soil_fines | 0.697 | 0.667 | 0.628 |
| timber | 0.850 | 0.851 | 0.845 |
| plastic_rigid | 0.309 | 0.331 | 0.305 |
| plastic_film | 0.775 | 0.778 | 0.760 |
| metal_ferrous | 0.764 | 0.767 | 0.763 |
| textile | 0.409 | 0.348 | 0.376 |
| gypsum_plasterboard | 0.628 | 0.608 | 0.610 |

| Precision by class | e2 | e5 | control90 |
|---|---|---|---|
| ignore_container | 0.904 | 0.910 | 0.898 |
| concrete | 0.810 | 0.806 | 0.809 |
| soil_fines | 0.780 | 0.783 | 0.760 |
| timber | 0.820 | 0.821 | 0.814 |
| plastic_rigid | 0.403 | 0.434 | 0.385 |
| plastic_film | 0.763 | 0.739 | 0.742 |
| metal_ferrous | 0.756 | 0.767 | 0.758 |
| textile | 0.498 | 0.539 | 0.431 |
| gypsum_plasterboard | 0.728 | 0.685 | 0.723 |

| Recall by class | e2 | e5 | control90 |
|---|---|---|---|
| ignore_container | 0.944 | 0.958 | 0.943 |
| concrete | 0.773 | 0.787 | 0.763 |
| soil_fines | 0.632 | 0.581 | 0.536 |
| timber | 0.882 | 0.883 | 0.878 |
| plastic_rigid | 0.251 | 0.270 | 0.252 |
| plastic_film | 0.788 | 0.821 | 0.778 |
| metal_ferrous | 0.772 | 0.768 | 0.767 |
| textile | 0.349 | 0.258 | 0.334 |
| gypsum_plasterboard | 0.553 | 0.548 | 0.527 |

Confusion rows for the other classes and the per-seed confusion matrices are in the run folder. Share of
misclassified material pixels predicted as the skip container:

| Arm | Share of misclassified material pixels predicted as container |
|---|---|
| e2 | 23.3% |
| e5 | 21.7% |
| control90 | 23.6% |

Soil fines (9 groups) is not guarded and supports no conclusion; its IoU differs between arms by up to 0.077.

## 7. Folds, subsets and sensitivity

| Fold | e2 six | e5 six | control90 six | e2 rigid IoU | e5 rigid IoU | control90 rigid IoU | e2 TVD | e5 TVD | control90 TVD |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 0.589 | 0.602 | 0.570 | 0.254 | 0.307 | 0.259 | 0.162 | 0.151 | 0.172 |
| 1 | 0.449 | 0.473 | 0.458 | 0.149 | 0.149 | 0.124 | 0.338 | 0.304 | 0.316 |
| 2 | 0.440 | 0.425 | 0.418 | 0.214 | 0.231 | 0.214 | 0.257 | 0.310 | 0.314 |
| 3 | 0.416 | 0.433 | 0.405 | 0.234 | 0.232 | 0.215 | 0.298 | 0.287 | 0.306 |
| 4 | 0.523 | 0.484 | 0.514 | 0.097 | 0.105 | 0.106 | 0.256 | 0.255 | 0.254 |

| Subset (descriptive) | Images | e2 six | e2 rigid IoU | e2 TVD | e5 six | e5 rigid IoU | e5 TVD | control90 six | control90 rigid IoU | control90 TVD |
|---|---|---|---|---|---|---|---|---|---|---|
| folds_2_to_4 | 184 | 0.473 | 0.161 | 0.271 | 0.456 | 0.169 | 0.285 | 0.457 | 0.159 | 0.292 |
| historical_val_65 | 65 | 0.415 | 0.174 | 0.330 | 0.370 | 0.194 | 0.358 | 0.399 | 0.167 | 0.344 |
| without_fold_0 | 264 | 0.465 | 0.159 | 0.291 | 0.461 | 0.165 | 0.291 | 0.458 | 0.153 | 0.300 |
| without_fold_1 | 286 | 0.527 | 0.188 | 0.231 | 0.517 | 0.206 | 0.237 | 0.509 | 0.188 | 0.249 |

| Recomputed on | Six gain | Rigid IoU gain | Criterion 1 | Criterion 3 |
|---|---|---|---|---|
| folds_2_to_4 | -0.0164 | +0.0079 | fail | fail |
| without_fold_0 | -0.0042 | +0.0065 | fail | fail |
| without_fold_1 | -0.0107 | +0.0180 | fail | fail |

- **Folds 0 and 1** (one inferred group each) do not drive the rejection. Criteria 1 and 3 fail without fold 0,
  without fold 1 and on folds 2–4 alone. The six-material difference is more negative without them (−0.016 on
  folds 2–4).
- **Historical 65-image validation subset** (secondary, descriptive): E5 scores 0.370 against E2's 0.415.
- By fold, E5 is above E2 in folds 0, 1 and 3 and below in folds 2 and 4.
- Per image (seed-averaged TVD, 361 images with material pixels): E5 is better than E2 by more than 0.05 on 68,
  worse by more than 0.05 on 56, and within 0.05 on 237.

## 8. Annotation audit

Panels and a review table for `2022_0224`, `0264`, `0265`, `0269` and `0151` are in
`runs/e5-nonlinear-head-v0.1/reports/annotation-audit/`. Automated impressions, not a human review:

- `0224`: the region labelled textile looks like a soil pile; both heads predict soil fines.
- `0264`, `0265`, `0269`: pale reinforced panels labelled concrete, read as timber by both heads; material unclear.
- `0151`: mostly unlabelled broken glass; composition error rests on a thin strip that may be part of the skip.

Nothing was edited.

## 9. Recommended next experiment (proposal only; needs approval and preregistration)

**E6: group-wise learning curve with the E2 linear head.**

- **Question:** does held-out recognition of rigid plastic and textile still improve as more groups are added?
- **Why:** E5 and the control rule out head capacity and training time as useful levers here. Before paying for
  field collection and annotation, check whether more varied data of this kind moves held-out results.
- **Change:** within each fold's training set, train on nested subsets of whole groups holding about 25%, 50% and
  75% of the images; compare with the existing 100% results. Same folds, features, head and seeds. Hold the number
  of optimiser steps at the 100% value, so that less data does not also mean less training. Trains on no new data.
- **Report:** held-out and training patch recall and IoU for rigid plastic and textile, six-material mIoU, TVD,
  and the actual group, image and class-patch counts at each fraction.
- **Decision (to be fixed in the preregistration):** if rigid-plastic held-out recall rises clearly from 50% to
  100% (suggested: ≥ 0.03, positive in ≥ 95% of paired replicates), prioritise collecting and annotating more
  groups containing these materials. If the curve is flat, prioritise a separately approved study of the
  representation (for example resolution or backbone) before more annotation of the same kind.
- **Cost:** 45 fold-runs, roughly 5 hours of CPU at the rates observed here.
- **Risks:** two groups hold 102 and 80 images, so fractions will be uneven; 51 groups from one public dataset give
  a noisy curve; a flat curve does not prove that data from other sites would not help. Holding optimiser steps fixed
  gives smaller fractions many more epochs, and longer training slightly lowered some held-out metrics here, which
  could inflate the apparent gain from adding data. The control left held-out rigid recall almost unchanged, but the
  preregistration should fix the step rule and acknowledge this.

Separately, the annotation questions in §8 should be adjudicated by a person.

## 10. Execution, provenance and integrity

**History**

| When (2026-12-04/05, local) | Event |
|---|---|
| 19:17–19:20 | Gate passed |
| 19:20–19:50 | E5 seed 123 completed |
| 19:50–about 20:00 | Control seed 123 interrupted after 2 folds: Claude Code stopped the background job for low system memory |
| 21:04 | Restarted at the user's request; the completed unit was skipped, control seed 123 restarted from fold 0 |
| 21:45 | At the user's request ("keep the training on"), a watchdog outside the repository was added to restart a dead runner and prevent idle sleep. **It never had to restart anything** and exited at 01:24 |
| 01:23 | All units completed |

The interrupted folder `units/control90-s123-20261204T142024Z-565436e5/` is kept as diagnostics; its `run.json`
still says `running` and it has no opened-files log. Its outputs are not used.

**Time and memory**

| Arm | Seed | Six mIoU | Eight mIoU | Rigid IoU | TVD mean | TVD median | TVD p90 | Peak MiB | Minutes |
|---|---|---|---|---|---|---|---|---|---|
| e2 | 42 | 0.518 | 0.517 | 0.180 | 0.253 | 0.165 | 0.646 | 2027 | 28.6 |
| e2 | 123 | 0.521 | 0.511 | 0.188 | 0.250 | 0.168 | 0.621 | 2334 | 32.3 |
| e2 | 2026 | 0.503 | 0.502 | 0.181 | 0.262 | 0.179 | 0.682 | 1696 | 36.5 |
| e5 | 42 | 0.508 | 0.494 | 0.195 | 0.256 | 0.183 | 0.643 | 1739 | 37.3 |
| e5 | 123 | 0.514 | 0.510 | 0.202 | 0.248 | 0.163 | 0.650 | 1618 | 29.9 |
| e5 | 2026 | 0.513 | 0.499 | 0.198 | 0.252 | 0.176 | 0.653 | 1691 | 40.9 |
| control90 | 42 | 0.508 | 0.500 | 0.177 | 0.258 | 0.175 | 0.624 | 1834 | 43.0 |
| control90 | 123 | 0.502 | 0.489 | 0.184 | 0.267 | 0.187 | 0.696 | 1834 | 27.8 |
| control90 | 2026 | 0.499 | 0.480 | 0.178 | 0.266 | 0.168 | 0.695 | 1841 | 43.8 |

The eight trained arm-seeds took 4.8 hours of wall-clock in total; times vary with other load on the machine.
Each ran in its own process, apart from E2 seed 123 (the grouped-CV process, which also extracted features).

**Provenance** (all under `$CORE_DATA_ROOT/runs/e5-nonlinear-head-v0.1/`)

- `source-bundle/`: protocol, training, evaluation and decision code with hashes, environment, weight check. The
  runner and decision script verify these hashes before running.
- `units/*/run.json`: configuration, seeds, code hashes, snapshot checksums, environment (Python 3.14.2, torch
  2.14.0+cpu, transformers 5.17.0, numpy 2.5.3, pillow 12.3.0), resources.
- `units/*/fold*/`: final heads (SHA-256 in `fold.json`), per-epoch losses, per-image confusion matrices and
  predictions, logits, fold results. `feature_manifest.json` hashes all 366 features; identical for every unit.
- `results/`: preregistered metrics, bootstrap and decision. `reports/` and `analysis-code/`: post-hoc tables,
  per-arm intervals and annotation panels, written after training and not part of the decision.
- `SHA256SUMS`: the whole folder.

**Integrity**

- Test set: not in the snapshot; no completed unit's opened-files log or the gate's names a test or source-dataset
  file, and no `test_access` log exists for CORE data. The post-hoc scripts did not run under the file-open seal;
  they read the snapshot, the saved run results and the repository.
- No web-acquired images, pseudo-labels or dataset changes.
- Protected files (snapshot, E2, E3, E4, reproduction and grouped-CV runs): 2,460 files hashed before the runs are unchanged.
- Tests: `ml/tests` 101 passed; `datasets/tools/tests` 151 passed; `git diff --check` clean.
- Git: nothing committed or pushed.

## 11. Limits

- One public dataset; inferred groups are not verified sites; no site-independent or production claim.
- Three seeds give a rough estimate of seed variation.
- The historical validation subset had already informed E3/E4 judgements.
- E5 tested one hidden width, one learning rate and one schedule, without regularisation. It rejects this
  preregistered head, not every non-linear head.

## Appendix: per-arm, per-seed and per-fold detail

| Arm-seed | fold 0 six | fold 1 six | fold 2 six | fold 3 six | fold 4 six | fold 0 eight | fold 1 eight | fold 2 eight | fold 3 eight | fold 4 eight |
|---|---|---|---|---|---|---|---|---|---|---|
| control90-s123 | 0.573 | 0.456 | 0.421 | 0.398 | 0.512 | 0.473 | 0.496 | 0.395 | 0.466 | 0.488 |
| control90-s2026 | 0.568 | 0.456 | 0.405 | 0.410 | 0.510 | 0.472 | 0.497 | 0.361 | 0.474 | 0.488 |
| control90-s42 | 0.570 | 0.462 | 0.428 | 0.407 | 0.520 | 0.471 | 0.501 | 0.413 | 0.472 | 0.492 |
| e2-s123 | 0.595 | 0.459 | 0.431 | 0.415 | 0.545 | 0.497 | 0.492 | 0.433 | 0.478 | 0.510 |
| e2-s2026 | 0.581 | 0.443 | 0.440 | 0.413 | 0.493 | 0.493 | 0.486 | 0.433 | 0.480 | 0.469 |
| e2-s42 | 0.592 | 0.445 | 0.448 | 0.419 | 0.530 | 0.498 | 0.486 | 0.449 | 0.483 | 0.497 |
| e5-s123 | 0.612 | 0.470 | 0.433 | 0.424 | 0.485 | 0.505 | 0.511 | 0.418 | 0.489 | 0.464 |
| e5-s2026 | 0.589 | 0.469 | 0.416 | 0.447 | 0.496 | 0.499 | 0.507 | 0.382 | 0.503 | 0.466 |
| e5-s42 | 0.604 | 0.480 | 0.426 | 0.429 | 0.470 | 0.503 | 0.512 | 0.393 | 0.498 | 0.454 |

| Comparison | Replicates excluded (eight-material mIoU) |
|---|---|
| E5 − E2 | 1 |
| control − E2 | 1 |
| E5 − control | 1 |

