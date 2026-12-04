# Grouped cross-validation protocol v0.1 (E2 configuration)

**Owner:** AI and data (Anika) · **Written:** 2026-12-04, before any cross-validation training · **Basis:** [`BASELINE_BENCHMARK_PROTOCOL.md`](BASELINE_BENCHMARK_PROTOCOL.md) §5.2 (optional grouped 5-fold on train+val)

## 1. Question
How well does the unchanged E2 configuration segment materials on held-out inferred groups, and where does it fail? This estimates and diagnoses. **It adopts no model** and tunes nothing.

## 2. Data
- Snapshot `core-cdw-seg-v1.0-97fac8e5448ccca4`: its 301 train and 65 validation images, 366 in total.
- The 64 test images are not in the snapshot and are not accessed. No web images.
- Images, masks and taxonomy are unchanged.

## 3. Groups
The brief's `grouping_key` and `similarity_group` are web-dataset fields; **CDW-Seg has neither**. Its equivalent is `source_group_id` (the split's `inferred_group`), built by `datasets/tools/make_splits.py` as the union of: exact duplicates, near-duplicate clusters, consecutive-numbered uncertain pairs, visually confirmed same-scene pairs, GPS within 250 m and EXIF sessions within 30 minutes.

Checked before folding (the builder stops on any failure):

| Check | Result |
|---|---|
| Exact-duplicate sets (8) inside one group | all 8 |
| Look-alike pairs across groups (pHash ≤ 12 and dHash ≤ 16) | 0 |
| Reviewed same-scene pairs among the 366 (4) inside one group | all 4 |
| Diagnostic: filename-adjacent pairs (number difference ≤ 2) in different folds | 86 of 690 |

The adjacent-filename count is reported, not acted on: group evidence is incomplete, so related views may still cross folds. **Groups are inferred, not sites.**

## 4. Folds
- Five folds by group. Largest group first into the smallest fold, ties broken by a PCG64 permutation with **seed 123**; then the best single group move or swap until none improves.
- Objective, in order: (fold, class) cells with support both inside and outside the fold, for `soil_fines`, `concrete` and `gypsum_plasterboard`; the same for all 8 materials; image-count balance; per-class image-count balance.
- Frozen in `runs\grouped-cv-e2-v0.1\folds.json`, SHA-256 `104d9e940f7fa0ae1d12d6116d8367cb5d7b9acd4bc3aece5a3f7165388b88d0`. The runner refuses to train unless this document names that hash.

| Fold | Held out | Train | Groups held out | Duplicate pairs |
|---|---|---|---|---|
| 0 | 102 | 264 | **1** | 0 |
| 1 | 80 | 286 | **1** | 0 |
| 2 | 62 | 304 | 16 | 1 |
| 3 | 61 | 305 | 16 | 1 |
| 4 | 61 | 305 | 17 | 6 |

Held-out images / groups containing each material:

| Fold | concrete | soil_fines | timber | plastic_rigid | plastic_film | metal_ferrous | textile | gypsum |
|---|---|---|---|---|---|---|---|---|
| 0 | 21/1 | 4/1 | 76/1 | 36/1 | 47/1 | 37/1 | 16/1 | 19/1 |
| 1 | 22/1 | 18/1 | 44/1 | 31/1 | 45/1 | 56/1 | 31/1 | 34/1 |
| 2 | 19/2 | 22/1 | 35/13 | 26/11 | 33/11 | 35/9 | 21/3 | 11/3 |
| 3 | 21/6 | 5/4 | 43/14 | 32/11 | 38/10 | 39/11 | 17/10 | 7/5 |
| 4 | 21/3 | 4/2 | 47/16 | 35/5 | 34/12 | 27/13 | 23/5 | 8/5 |

**Limitations.** The two largest groups (102 and 80 images) each exceed a fold's share, so folds are unequal. In folds 0 and 1 every class is held out from a single group, and those fold scores describe one inferred group each. All 8 materials appear in every fold.

## 5. Training (fixed)
- DINOv2 ViT-S/14, frozen; linear 1×1 head; E2 preprocessing, targets and mask handling.
- AdamW, lr 1e-3, betas 0.9/0.999, weight decay 1e-4, unweighted cross-entropy, 8 images per batch, 30 epochs, CPU, 6 threads, seed 123 in every fold.
- **Only difference from E2: `eval_every = 30`.** The held-out fold is evaluated once, after the final epoch. The epoch-30 head is the model; held-out data selects nothing. A synthetic test shows the evaluation schedule does not change the weights.
- Code: `ml/experiments/grouped_cv.py` imports `e2.py` unchanged.
- No tuning, no reruns of a fold with other settings. A failed fold is reported as failed.

## 6. Features
All 366 features are recomputed on CPU into a new cache inside the run folder, because the existing E2 cache key does not record the device. The old cache is only read, to report how many arrays are bit-identical.

**Harness check before training:** the historical E2 seed-123 head, scored with this code on the 65 historical validation images, must give the historical confusion matrix exactly. Otherwise the run stops.

## 7. Metrics
E2 definitions ([`EVALUATION_HARNESS.md`](EVALUATION_HARNESS.md)), at original resolution.
- **Pooled out-of-fold** (headline): per-image 9×10 confusion matrices summed over all 366, then class metrics. Fold results are shown with their support and are not averaged.
- Six-material selection mIoU (without `soil_fines`, `gypsum_plasterboard`), all-8 mIoU and Dice, container IoU separately, per-class IoU, Dice, precision and recall, scored and material pixel accuracy, composition TVD (mean, median, p90, per image).
- A class with no ground truth in a fold is reported as **not evaluable**, with its false-positive pixels.
- Intervals: group bootstrap over the 51 groups, 10,000 replicates, seed 20261204, 95% percentile. They reflect which groups are sampled, **not** training or seed variation.
- Composition baseline (training-fold average) per fold, for context.

## 8. Duplicate pairs
Primary analysis keeps both annotations (protocol §5.2). Both copies get the same prediction (identical bytes). Sensitivity, evaluation only: pooled metrics with (a) both, (b) the first id of each pair only, (c) the second only, (d) neither; plus each pair's annotation-to-annotation agreement. The effect of duplicates on **training** is not tested.

## 9. Diagnostics (fixed before results)
| Diagnostic | Definition |
|---|---|
| Confusions | Row (where true pixels go) and column (where predictions come from) for every class |
| Fit against generalisation | Patch-level recall and precision of each fold's head on its training patches and on its held-out patches |
| Grid ceiling | Score of an oracle given each patch's true majority class, passed through E2's upsampling |
| Object size | Pixel recall of 8-connected ground-truth components, by area in patch units: < 1, 1–4, 4–16, > 16 |
| Boundaries | Error rate within one patch footprint of a ground-truth class change, against the rest |
| Area bias | Predicted ÷ true pixels, pooled and per image |
| Group spread | Recall per inferred group, for each material |
| Class share | Share of each fold's training patches per class |
| Composition | The 10 highest-TVD images, their per-bin differences and pixel confusions; share of total TVD by group |

- Occlusion is not annotated, so it **cannot be measured**.
- Visual inspection of selected images is allowed and labelled as one reviewer's impression.
- Weaknesses are ranked by share of misclassified material pixels and of summed TVD, read together with group support.

## 10. Reporting limits
No production readiness, no site independence, no field validity. Cross-validation of one configuration with one seed does not compare models.
