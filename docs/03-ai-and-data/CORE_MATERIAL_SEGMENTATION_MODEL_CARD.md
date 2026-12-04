# Model Card: CORE Material Segmentation, research prototype `v0.1-e2-s123`

> **Status: research prototype and development candidate.** Selected on validation data only. **Not evaluated on a held-out test set. Not validated on Indian demolition sites or any CORE field data. Not production-ready. No commercial legal clearance established.** Every output needs human review.

> **Website integration (2026-12-05):** the application uses package `core-seg-e2-seed123-repro` `v1.0`, built from the E2 reproduction run `e2-20261204T111812Z-1ee8683a`. Its head is byte-identical (same SHA-256) to the `v0.1-e2-s123` head described here, so this card's validation figures apply. Unlike the CLI prototype, the service reports no confidence. Grouped 5-fold results (seed 123): six-material mIoU 0.521, rigid plastic IoU about 0.19, textile about 0.28. See [`INFERENCE_SERVICE.md`](INFERENCE_SERVICE.md).

## 1. Model identity

| Item | Value |
|---|---|
| Name / version | `core-material-segmentation` / **`v0.1-e2-s123`** |
| Package | `C:\core-data\models\core-material-segmentation\v0.1-e2-s123\` (`head.safetensors`, `model.json`, `SHA256SUMS`); `CURRENT.json` points to it |
| Head checkpoint | `head.safetensors`, SHA-256 in `model.json`/`SHA256SUMS`; 3,465 parameters |
| Backbone | `facebook/dinov2-small`, canonical revision `ed25f3a31f01632728cabb09d1542f84ab7b0056`, `model.safetensors` SHA-256 `ae1e99fcefd534ed978cdeb8326f08030c96e28b7a81ffcbc98a857c84d14be1`. Referenced by path and verified on every load; not copied into the package |
| Source run | E2, seed 123, run `e2-20261202T212405Z-ebcbb5aa`, selected epoch 30 |
| Taxonomy | `candidates-0.1` ([`datasets/mappings/cdw-seg-v1.yaml`](../../datasets/mappings/cdw-seg-v1.yaml)) |

## 2. Architecture

- **Backbone:** frozen DINOv2 ViT-S/14 (22.06 M parameters). Output is the last-layer patch tokens without CLS, FP32.
- **Head:** **strictly linear** 1 × 1 convolution, 384 → 9 classes.
- **Preprocessing:** EXIF orientation applied, then long side 518 px with exact round-half-up, `PIL` bilinear, ImageNet normalisation, zero padding to a multiple of 14.
- **Upsampling:** logits are bilinearly upsampled to the original resolution, then argmax.
- **Confidence:** max softmax over the 9 classes. It is **uncalibrated**.

## 3. Output classes (mask PNG values = source ids)

| Source id | Class | Role |
|---|---|---|
| 1 | skip bin / container | non-material (scored) |
| 2 | concrete | material |
| 3 | soil / fines | material |
| 4 | timber | material |
| 5 | rigid plastic | material |
| 6 | plastic film | material |
| 7 | ferrous metal | material |
| 8 | textile | material |
| 10 | gypsum plasterboard | material |

**Never predicted:**
- 0 (unlabelled / background, which includes the unresolved `GL` regions);
- 9 (`CP`, unresolved).

**There is no background, unknown, mixed, glass or hazard class.** Every pixel, including sky, ground, buildings and people, is assigned one of the 9 classes above.

## 4. Intended use

A research aid that gives a **first-pass visual estimate** of which construction and demolition materials are visible in a photograph of a debris container or pile, with an overlay and confidence map to support **human review**.

**Unsupported uses:**
- structural safety assessment;
- material quality or salvage suitability;
- asbestos or any hazard identification;
- regulatory compliance;
- **mass, volume, density or tonnage estimation** (outputs are visible-area fractions only);
- buyer acceptance or pricing;
- any automated decision without human review.

## 5. Training and validation data

| Item | Value |
|---|---|
| Dataset | CDW-Seg v1 (CC0-1.0): public photographs of construction-site skip bins in Melbourne, Australia |
| Split | `cdw-seg-v1-inferred-groups-v0` (leakage-aware inferred groups). **Train 301** images, **validation 65** (23 groups), test 64 (**never accessed**) |
| Labels | 8 material classes plus the skip bin. `CP` (unresolved) and unlabelled pixels ignored; `GL` (glass-like, undocumented) lies inside the unlabelled class |

## 6. Training and selection configuration

- **Training:** AdamW (lr 1e-3, weight decay 1e-4), 30 epochs, batch 8 images, unweighted cross-entropy on 14 × 14 patch targets (majority class if ≥ 50% of the patch is labelled), FP32, CPU, deterministic.
- **Checkpoint selection:** validation selection-set mIoU (excludes thin classes `soil_fines` and `gypsum_plasterboard`), evaluated every 5 epochs.
- **Seed:** chosen by a rule fixed before later experiments: the highest validation selection score.
- **Alternatives tested:**
  - **E3 (588 px):** not adopted ([`E3_RESULTS.md`](E3_RESULTS.md)).
  - **E4 (class-weighted loss):** not adopted. Rigid-plastic IoU rose by 0.078 and TVD fell by 0.017, but plasterboard IoU fell by 0.147, which fails a preregistered guard ([`E4_RESULTS.md`](E4_RESULTS.md)).
  - See also [`OVERNIGHT_EXECUTION_REPORT_2026-12-03.md`](OVERNIGHT_EXECUTION_REPORT_2026-12-03.md).

## 7. Validation performance (seed 123; validation only)

95% group-bootstrap CIs (10,000 replicates over 23 groups) express **dataset** uncertainty. They're approximate, because there are few and uneven groups.

| Metric | Value | 95% CI |
|---|---|---|
| Material mIoU (8 classes) | 0.375 | [0.244, 0.515] |
| Selection-set mIoU (6 classes) | 0.438 | [0.290, 0.605] |
| Material-only pixel accuracy | 0.637 | [0.491, 0.831] |
| Scored pixel accuracy (**includes the skip bin; not material accuracy**) | 0.813 | [0.753, 0.894] |
| Composition TVD per image (visible area within annotated material) | 0.326 | [0.187, 0.470] |

**Against the baselines** (paired, same resamples):
- composition TVD is lower than the training-average composition by about 0.33 (CI excludes 0);
- material mIoU is about +0.36 higher than majority-class prediction.

The head beats the training average on 50 of 61 validation images.

## 8. Per-class performance and limitations (seed 123, validation)

| Class | IoU | Precision | Recall | Note |
|---|---|---|---|---|
| skip bin | 0.895 | 0.957 | 0.933 | dominates pixel accuracy |
| plastic film | 0.551 | 0.619 | 0.833 | |
| timber | 0.529 | 0.574 | 0.871 | **over-predicted** |
| textile | 0.516 | 0.719 | 0.646 | |
| concrete | 0.444 | 0.960 | **0.452** | **about half of concrete pixels are predicted as timber** |
| ferrous metal | 0.402 | **0.459** | 0.765 | absorbs rigid plastic and background |
| gypsum plasterboard | 0.373 | 0.502 | 0.592 | only 3 validation groups; unreliable |
| rigid plastic | **0.188** | 0.785 | **0.199** | mostly predicted as metal |
| soil / fines | **0.000** | — | 0.000 | 74 k validation pixels in 3 groups; **can't be evaluated** |

**Per-class CIs are very wide.** Concrete IoU is [0.01, 0.93] because concrete appears in only 6 validation groups.

## 9. Confusion patterns

- Concrete → timber (about 47% of concrete pixels).
- Rigid plastic → ferrous metal (about 35%).
- Textile → plastic film or timber.
- Plasterboard → plastic film.

**On unannotated areas** (descriptive): about 50% of unlabelled scene pixels are given a material label, most often ferrous metal (about 22%). `CP` regions are labelled mostly plastic film or timber.

## 10. Provenance and reproducibility

- **Training run record:** `C:\core-data\runs\e2\e2-20261202T212405Z-ebcbb5aa\run.json`. It holds code and input hashes, configuration, environment and `test_split_accessed: false`.
- **Exact reproduction:** E2.1 showed that re-applying the saved head reproduces the training run's validation confusion matrices exactly. The packaged predictor, computing features live, reproduces the per-image confusion matrices exactly on the validation images tested.

## 11. Licence evidence and open legal questions

- **Backbone:** upstream `facebookresearch/dinov2` states "code and model weights are released under the Apache License 2.0". The canonical revision's model card is tagged `apache-2.0`.
- **Discrepancy:** the originally downloaded revision `150c8e7…` (byte-identical files) carried a `cc-by-nc-4.0` card tag. This is recorded in `PROVENANCE.json`. **Commercial clearance hasn't been independently established.**
- **Training data:** CC0-1.0. Note that CDW-Seg originals contain EXIF GPS and may show people or vehicles.
- **Head weights:** trained by CORE. Whether weights trained on third-party data count as derivative works hasn't been legally reviewed.

## 12. Hardware requirements and inference

- **Hardware:** CPU only (tested on a Ryzen 5 5600H, 16 GB RAM, 6 threads, Python 3.14, torch 2.14.0+cpu).
- **Measured performance** (synthetic inputs, one process each, 6 threads; time per image includes writing outputs):

  | Input | Time per image | Peak working set |
  |---|---|---|
  | 1920 × 1080 | 2.7 s | 0.92 GB |
  | 1000 × 3000 | 3.3 s | 1.17 GB |
  | 4000 × 3000 (12 MP) | about 13 s | 2.54 GB |

  - **Startup:** about 22 s per process, for imports, hash verification and loading.
  - **Model compute:** for 12 MP, `model_seconds` is about 3 s; the rest is decoding, rendering and PNG writing.
- **Input limit:** at most 25 MP. Formats: JPEG, PNG, WebP. HEIC isn't supported.

```powershell
$env:CORE_DATA_ROOT = "C:\core-data"
python scripts/ai/predict_materials.py --input "C:\path\to\image.jpg" --output "C:\core-data\predictions\run1"
python scripts/ai/predict_materials.py --input "C:\path\to\folder" --output "C:\core-data\predictions\run2"
# optional: --roi mask.png   --alpha 0.4   --low-confidence-threshold 0.5   --package <dir>
```

**Outputs per image:**
- `_mask.png`: lossless, values = source ids above;
- `_overlay.png`: with a legend;
- `_confidence.png`: uncalibrated max softmax with a scale;
- `_prediction.json`: hashes, model identity, `processing` (geometry, `model_seconds`, `total_seconds`), pixel counts, **visible-area fractions** (of the region, and of predicted material), confidence summary, warnings.

## 13. Human-review requirements

- A trained reviewer must inspect the overlay and confidence map before any use.
- Corrections must be recorded through CORE's human-review workflow.
- **Low confidence isn't an "unknown material" signal, and high confidence isn't proof of correctness.**
- **The low-confidence threshold (default 0.5) is arbitrary.** On validation, 8.3% of scored pixels fall below it, with pixel accuracy 0.35 below vs 0.85 at or above.

## 14. Domain-shift warnings

- Trained on **301 images of Melbourne skip bins**: phone cameras, Australian construction materials, daylight.
- Expect degraded and unpredictable behaviour on:
  - Indian / Delhi-NCR C&D waste (fired-clay brick, AAC, mortar and plaster, stone, monsoon wetness, dust and haze);
  - truck beds and tipping floors, night or low light, very different viewpoints;
  - materials absent from training: **brick, tile, stone, glass, bitumen, insulation**, mixed fines.
- **Brick isn't a class.** Brick-dominated loads will be mislabelled.
- **Not validated on Indian demolition-site data.**
