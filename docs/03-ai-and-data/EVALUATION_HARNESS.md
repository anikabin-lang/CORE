# Evaluation Harness v0.1: Semantic Segmentation and Visible-Area Composition

**Owner:** AI and data workstream · **Code:** [`ml/evaluation/`](../../ml/evaluation/) (numpy only) · **Tests:** [`ml/tests/test_evaluation.py`](../../ml/tests/test_evaluation.py) · **Version:** `eval-harness-0.1`
**Implements:** [`BASELINE_BENCHMARK_PROTOCOL.md`](BASELINE_BENCHMARK_PROTOCOL.md) §4.4 (semantic and composition) and the E2 baselines (§12).

No model is trained or run by this code. It scores class maps it is given.

---

## 1. API

```python
import sys; sys.path.insert(0, "ml")          # repository root as working directory
from evaluation import (LabelSpace, label_space_from_mapping, SemSegEvaluator,
                        MajorityClassBaseline, TrainingCompositionBaseline, Sample,
                        evaluate_fraction_predictions, to_json)

# 1. label space (from the committed mapping; nothing is reinterpreted)
space = label_space_from_mapping(yaml.safe_load(open("datasets/mappings/cdw-seg-v1.yaml")),
                                 {"_background_": 0, "BIN": 1, "CB": 2, "FD": 3, "WT": 4, "HP": 5,
                                  "SP": 6, "ST": 7, "FB": 8, "CP": 9, "PB": 10})

# 2. score masks
ev = SemSegEvaluator(space)                   # composition=True by default
ev.add(image_id, gt, pred, valid)             # 2-D int arrays of equal shape; valid = bool mask or None
result = ev.result()                          # dict; to_json(result) is deterministic

# 3. baselines (fit on train Samples only)
maj = MajorityClassBaseline(space).fit(train_samples)   # Sample(image_id, "train", gt, valid)
pred = maj.predict(gt.shape)                            # needs only a shape
avg = TrainingCompositionBaseline(space).fit(train_samples)
evaluate_fraction_predictions(space, [(image_id, gt, valid), ...], avg.predict_fractions())
```

| Object | Purpose |
|---|---|
| `LabelSpace` / `ClassSpec(id, name, role, reason)` | Declares every ground-truth id with a role: `material`, `non_material_scored` or `ignore` |
| `label_space_from_mapping(mapping, source_index)` | Builds a label space from `datasets/mappings/*.yaml`. `unresolved` → `ignore` (reason kept); `ignore_container` → `non_material_scored`; other `ignore` → `ignore`; unknown source labels raise |
| `SemSegEvaluator` | Accumulates per-image confusion counts (int64) and composition rows |
| `evaluate_fraction_predictions` | Composition-only scoring for predictors that output fractions, not masks |
| `MajorityClassBaseline`, `TrainingCompositionBaseline` | No-learning baselines; `fit()` accepts only `partition == "train"` |
| `PartitionLeakageError` | Raised **before any label is read** if a non-train sample reaches `fit()` |
| `ShapeMismatchError` | Ground truth, prediction and valid mask must have equal shapes. Resizing is the caller's job |

---

## 2. Pixel accounting

A pixel is **scored** only if `valid` is true **and** its ground-truth id has role `material` or `non_material_scored`.

| Ground-truth pixel | Counted in | Scored? | In composition denominator? |
|---|---|---|---|
| `material` id | confusion matrix | ✅ | ✅ |
| `non_material_scored` id (e.g. skip bin) | confusion matrix | ✅ (painting it as a material is an FP) | ❌ |
| `ignore` id (e.g. unlabelled 0, unresolved `CP`) | `pixels.ignored_by_label` | ❌ | ❌ |
| id not declared (unmapped) | `pixels.unmapped_by_value` | ❌ | ❌ |
| `valid == False` | `pixels.invalid_mask` | ❌ | ❌ |

**Predictions** of an id that isn't scored (an ignore id, an undeclared id, a **negative** id such as `-1`, or an id above the largest declared id) on a scored pixel go to the `out_of_set` column. Lookup tables are sized from the label space, never from the data, so `-1` can't wrap around to the last class. That is an error for the ground-truth class of the pixel. Predictions on non-scored pixels are never counted.

---

## 3. Segmentation metrics

- **Confusion matrix:** rows are scored ground-truth classes (sorted by id); columns are the same classes plus `out_of_set`.
- **Per class:** TP, FP (only from scored rows), FN (including `out_of_set`), **IoU** = TP / (TP + FP + FN), **Dice/F1** = 2TP / (2TP + FP + FN), **precision** = TP / predicted, **recall** = TP / ground truth.
- **Pixel accuracy:** `pixel_accuracy_scored` (all scored rows) and `pixel_accuracy_material_rows`.

**Absent-class convention.** A class is absent when it has no scored ground-truth pixels in the evaluated set. It is never silently scored as 0 or 1:

| `status` | IoU / Dice | Precision | Recall |
|---|---|---|---|
| `present` | computed | computed if predicted, else `null` | computed |
| `absent_with_false_positives` | **0.0** | **0.0** | `null` |
| `absent_not_predicted` | `null` | `null` | `null` |

**Means** (`miou_material_present`, `mdice_material_present`, `miou_scored_present`) are taken only over classes with status `present`. The classes included are listed with each mean. False positives on absent classes are **not hidden**: they appear in `summary.absent_class_false_positive_pixels` and lower the precision and IoU of the true classes. `miou_material_present` excludes non-material classes such as the skip bin; `miou_scored_present` includes them.

---

## 4. Visible-area composition

**Visible-area fractions only.** No mass, volume or density is computed, and no pixel-to-mass conversion is permitted.

For each image *i*:
- **Domain** D_i = scored pixels whose ground-truth role is `material`. This excludes ignored, unlabelled, unmapped, invalid and non-material pixels.
- **Ground truth** q_i,c = |{D_i ∧ gt = c}| / |D_i| for each material class c, and q_i,other = 0.
- **Prediction** p_i,c = |{D_i ∧ pred = c}| / |D_i|. Predictions in D_i that are not a material class go to `other_pred`, so Σ p = Σ q = 1 over the **B = K_material + 1** bins.
- **Per-class absolute error** |p − q|. **Per-image MAE** = mean over the B bins. **TVD** = ½ Σ |p − q| = (B / 2) · MAE.
- **Images with |D_i| = 0 are excluded** (listed), not scored as zero error.

**Aggregation is image-macro:** each image has weight 1, and the report gives mean, median, p90 and max of TVD and MAE, plus the per-class mean absolute error. A pixel-pooled TVD is reported only as `pixel_weighted_diagnostic`, clearly labelled, because large images dominate it.

**Consequences:**
- Unannotated debris (CDW-Seg index 0) affects neither the denominator nor the error. A model that labels it gains or loses nothing in composition. That is checked separately through the diagnostic in protocol §4.4.
- Composition says nothing about pixels outside annotated material.

---

## 5. E2 preprocessing and feature-to-mask alignment (specification, not implemented)

| Step | Specification |
|---|---|
| Images | Manifest `relative_path`, i.e. the derived COCO JPEGs. EXIF orientation is already applied and they are byte-identical to the VOC `JPEGImages` [V, ingestion]. Never use the originals without `exif_transpose` |
| Labels | VOC `SegmentationClassPNG` (palette indices 0–10), at the same size as the image [V, evaluator] |
| Label space | `label_space_from_mapping(cdw-seg-v1.yaml, COCO category ids)`. Materials (8): concrete, soil_fines, timber, plastic_rigid, plastic_film, metal_ferrous, textile, gypsum_plasterboard. `ignore_container` (BIN) is scored as non-material. Ignored: 0 (unlabelled), 9 (`CP`, unresolved) |
| `GL` | **Already class 0** in the VOC masks: 98.3–99.9% of `GL` polygon pixels in all 34 affected images [V, this task]. So it is ignored with no extra rasterisation. The remaining pixels are boundary overlaps with neighbouring classes |
| Splits | `cdw-seg-v1-inferred-groups-v0`: train 301 (fit the head and the baselines), val 65 (checkpoint selection and reported metrics), test 64 **untouched** until selection is frozen and pre-registered (protocol §8.2) |
| Resize | RGB; resize so the **long side = 518 px**, keeping aspect ratio (bilinear, antialias); record the scale factor *s*. *Implemented in E2 as exact round-half-up with `PIL.Image.resize` BILINEAR; see `E2_EXPERIMENT.md` §3* |
| Pad | Pad right and bottom with zeros **after** normalisation to the next multiple of 14 in each dimension; record the padding. E.g. 4000 × 3000 → 518 × 389 → pad to 518 × 392 → patch grid 37 × 28. Verified with the `transformers` DINOv2 implementation on random weights: a 392 × 518 input returns 1,037 tokens (37 × 28 + CLS), so non-square inputs need no extra handling |
| Normalise | ImageNet mean (0.485, 0.456, 0.406), std (0.229, 0.224, 0.225), the DINOv2 default |
| Features | Frozen DINOv2 ViT-S/14, last-layer patch tokens (CLS dropped), reshaped to (384, H/14, W/14), cached as fp32 under `$CORE_DATA_ROOT/cache/dinov2-vits14/<weights sha256>/`. Padding-only patches are kept in the grid but never get targets |
| Patch targets (training) | Each patch maps to its footprint in **original label resolution**: rectangle [x·14/s, (x+1)·14/s) × [y·14/s, (y+1)·14/s), clipped to the image. Target = majority scored class among the footprint's scored pixels. If scored pixels are under 50% of the footprint (or the patch is padding), the target is `ignore` (255) and the patch is excluded from the loss. Soft (distribution) targets are an ablation, not the primary. *Clarified in E2: footprints use per-axis scales (h'/H, w'/W) so they match the inference upsampling exactly; see `E2_EXPERIMENT.md` §6* |
| Head | 1 × 1 convolution 384 → K_scored = 9 logits (8 materials + container). The head can only predict scored ids |
| Inference to mask | Logits (K, H/14, W/14) → bilinear upsample ×14 to the padded input → **crop the padding** → bilinear upsample to the **original label size** (W, H) → argmax → map index to source id. Upsample in row chunks to bound memory (a full 4000 × 3000 × 9 fp32 map is about 432 MB) |
| Scoring | `SemSegEvaluator.add(image_id, gt_original, pred_original, valid=None)`. **Ground truth is never resized.** |
| Baselines | `MajorityClassBaseline` / `TrainingCompositionBaseline` fit on train `Sample`s built from the split file, and evaluated on val with the same evaluator |
| Precision | FP32 on CPU (see [`ENVIRONMENT_PREFLIGHT.md`](ENVIRONMENT_PREFLIGHT.md)) |

**Known alignment risks:**
1. Each 518-px-long-side patch covers about 108 × 108 original pixels on 4000 × 3000 images. Thin objects will be under-resolved. Higher-resolution tiling is a later ablation.
2. The 12 different image sizes mean the per-patch footprint varies between images. That's recorded through *s*.
3. The majority-target threshold (50%) is a protocol choice, fixed before seeing validation results.

---

## 6. Tests

`python -m unittest discover -s ml/tests -v` (don't use `-I`). **28 tests, all passing**, all synthetic, with no datasets, weights or network:

| Group | Tests |
|---|---|
| Segmentation | perfect prediction; completely incorrect; partial overlap (hand-calculated IoU 2/3 and 1/2, Dice 4/5 and 2/3, mIoU 7/12, accuracy 3/4, exact confusion row); class absent from ground truth; false positives for an absent class; ignored pixels; valid mask; unmapped ground-truth and prediction values; non-material class penalising paint-over; unequal image sizes and shape mismatch errors; label-space validation; **negative and out-of-range prediction ids** (regression test using a label space whose highest id is a material, as in CDW-Seg) |
| Composition | hand-calculated per-class error, MAE 0.125, TVD 0.25, image-macro mean 0.125 vs pixel-weighted 1/104; fractions sum to 1 over valid pixels (random case); non-material predictions to `other_pred`; ignored, unannotated and unmapped pixels excluded from the denominator; empty-domain images excluded; input validation |
| Baselines | majority over materials only (container never chosen); lowest-id tie-break; image-macro training composition (0.25 / 0.75, not pixel-pooled 0.4 / 0.6) and its val scoring; `fit()` rejects `val`, `test`, `excluded_buffer` and `training`; non-train labels are never read (the partition is checked before the label); the prediction API takes no labels (signature check) |
| Determinism | identical JSON on repeat and under reversed image order; duplicate image ids rejected |
| Mapping integration | roles built from the committed `cdw-seg-v1.yaml` (`CP` and `GL` unresolved → ignore, `BIN` → non-material, 8 materials); unknown source labels raise |

**Mutation checks** (run on scratch copies, not committed). Four injected bugs were each caught by the suite: absent classes scored as 0, pixel-weighted composition aggregation, a disabled partition guard, and a data-sized lookup table (the `-1` wrap-around bug, found in review and fixed). Prediction isolation of the baselines is structural (`predict()` takes only a shape); the tests check the signature, not runtime access.

## 7. Limitations

- **Semantic and composition only.** Detection and instance metrics (protocol §4.2–4.3) and bootstrap confidence intervals (§8.5) are not implemented yet.
- The harness trusts the caller to pass masks at the original label resolution. It refuses mismatched shapes but can't know whether the caller resized ground truth.
- The harness doesn't enforce test-split discipline. That falls to the E2 runner (protocol §8.2 test-access log).
- A passing test suite means the metric arithmetic matches the documented conventions. It says nothing about dataset quality or any model's performance.
