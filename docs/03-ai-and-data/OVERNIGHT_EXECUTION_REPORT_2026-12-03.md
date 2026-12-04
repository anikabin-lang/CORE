# Overnight Execution Report: E2.1, E3, E4 and Model Delivery (2026-12-02/03)

**Owner:** AI and data workstream · **Session:** 2026-12-02 22:31 UTC to 2026-12-03 01:32 UTC (about 3 h 01 min; the E2.1 re-inference it resumed had started at 22:22) · **Timeline:** [`OVERNIGHT_EXECUTION_LOG.md`](OVERNIGHT_EXECUTION_LOG.md)

> **Bottom line.** A working local inference package is delivered: **`v0.1-e2-s123`**, a frozen DINOv2 ViT-S/14 with a linear head at 518 px. Two preregistered alternatives were run and **neither was adopted**:
> - **E3** (588 px): no gain.
> - **E4** (class-weighted): improved rigid plastic and composition but broke plasterboard.
>
> All results are **validation-only**. The CDW-Seg test split was never accessed. The model is a **research prototype**, with no field, test or commercial validation.

---

## A. Execution summary

| Stage | Status | Evidence |
|---|---|---|
| E2.1 inference and reproduction gate | ✅ passed exactly | `runs/e2/diagnostics/e21-20261202T222240Z/reproduction_gate.json` |
| E2.1 10k group bootstrap, unannotated diagnostics | ✅ | `report-20261202T223248Z.json` (authoritative) |
| Inference package build and end-to-end validation | ✅ all checks passed | `models/core-material-segmentation/v0.1-e2-s123/`, `runs/inference-validation/20261202T224747Z/` |
| E3 cost assessment (synthetic) | ✅ | `runs/e3/feasibility/cost-20261202T223441Z.json` |
| E3/E4 preregistration and code freeze | ✅ 22:57 UTC | `E3_RESOLUTION_ABLATION_PROTOCOL.md`, `runs/overnight/code_freeze_E3E4.json` |
| E3 (588 px, 3 seeds) | ✅ executed, **not adopted** | [`E3_RESULTS.md`](E3_RESULTS.md) |
| E4 (class-weighted, 3 seeds) | ✅ trigger met, executed, **not adopted** | [`E4_RESULTS.md`](E4_RESULTS.md) |
| Inference performance measurement | ✅ | `runs/inference-validation/perf-20261203T012315Z/` |
| Final verification | ✅ (see K) | this report |

**Incomplete stages:** none of the planned stages. Not attempted, by design: a combined E3+E4 arm (excluded by the preregistration), larger resolutions (784 px or tiling), and any test-set evaluation.

**Failures and recovery:**
1. **Sensitivity-analysis bug:** leave-one-group-out used the full-sample point. It was fixed with a regression test and the analysis was rerun into a new file. The original isn't overwritten; the bootstrap itself was unaffected.
2. **Background shell stopped:** Claude Code stopped the background controller shell twice because system memory was low (E2 seed 2026 earlier; E3 seed 2026 overnight). Each time the child training process **survived and completed** with exit 0, and **nothing was restarted**.
3. **Minor fixes:** a defect in the input-refusal handling, cosmetic legend truncation and a hard-coded focus-class list were fixed before the freeze, each caught by tests or inspection.

---

## B. E2.1: uncertainty and diagnostics

Full write-up: [`E2_UNCERTAINTY_AND_DIAGNOSTICS.md`](E2_UNCERTAINTY_AND_DIAGNOSTICS.md).

- **Reproduction gate:** re-applying each saved head to cached validation features reproduces, **exactly**:
  - the saved summed confusion matrices;
  - the per-image composition metrics;
  - the majority-baseline matrices.

  This holds for all 3 seeds and 65 images.
- **Bootstrap method:** a cluster (group) bootstrap over the **23 inferred validation groups**, 10,000 replicates, PCG64 seed 20261203.
  - Each replicate re-weights whole groups, and metrics are recomputed from per-image confusion matrices.
  - Seed-level metrics are averaged; predictions are never averaged.
  - Fixed class sets. A replicate that loses a class is "class-incomplete" and excluded from that metric (731 of 10,000 for all-8 mIoU; 11 for the selection set).
  - Paired comparisons use identical resamples.
- **Seed-mean 95% CIs:**

  | Metric | Point | 95% CI |
  |---|---|---|
  | All-8 material mIoU | 0.377 | [0.244, 0.515] |
  | Selection-set mIoU | 0.432 | [0.283, 0.605] |
  | Material-only pixel accuracy | 0.633 | [0.488, 0.829] |
  | Scored pixel accuracy | 0.811 | [0.744, 0.894] |
  | Composition TVD | 0.327 | [0.185, 0.470] |
- **Paired against baselines:**
  - TVD against the training-average composition: **−0.333 [−0.481, −0.202]**;
  - mIoU against majority-class prediction: **+0.364 [0.226, 0.504]**.

  Both CIs exclude 0.
- **Unannotated regions** (descriptive; these pixels have no ground truth):
  - about 50% of `_background_` pixels are labelled as material, most often ferrous metal (0.22–0.26 by seed);
  - about 90% of `CP` pixels are labelled material, mostly plastic film or timber.
- **Limitations:**
  - with only 23 groups of uneven size, the CIs are approximate;
  - per-class CIs are very wide (concrete IoU [0.01, 0.93]; concrete appears in 6 groups);
  - soil / fines can't be evaluated (74 k pixels, 3 groups);
  - seed spread is about 15× smaller than dataset uncertainty.

---

## C. E3: resolution ablation (588 px vs 518 px)

- **Cost measurement ran** (synthetic, 4000 × 3000, 6 threads, per-image forward pass):

  | Configuration | Time per image |
  |---|---|
  | 518 px | 0.66 s |
  | 588 px | 1.01 s |
  | 784 px | 2.6 s |
  | 1036 px | 8.2 s |
  | 1036 px as 4 tiles of 518 px | 2.6 s |

  Measurement peak was 1.45 GB.
- **Real cost:** end-to-end was only about 1.07× slower, with a training peak of 2.97 GB.
- **Training:** executed, 3 seeds, all completed, code hashes equal the freeze snapshot.
- **Results (seed mean):**
  - selection 0.426 vs 0.432 (E2);
  - all-8 mIoU 0.367 vs 0.377;
  - TVD 0.319 vs 0.327.
- **Paired E3−E2:**
  - selection −0.006 [−0.016, +0.023];
  - concrete IoU +0.001;
  - rigid-plastic IoU −0.005.
- **Decision: not adopted.** Criteria 1 and 2 failed, and criterion 3 failed marginally (−0.01004). A 12% finer grid doesn't fix concrete → timber or rigid plastic → metal.

---

## D. E4: class-weighted loss

- **Trigger met:** E2 concrete recall was 0.454 (< 0.60) and rigid-plastic IoU was 0.192 (< 0.30).
- **Executed:** 3 seeds at 518 px, reusing the E2 feature cache. Code hashes equal the freeze snapshot.
- **Weights:** `w = f^-0.5` over the training patch-target frequencies, normalised so `Σ f·w = 1`, capped at 5. The cap was never reached.
  - Most up-weighted: rigid plastic 2.26, plasterboard 2.05, textile 1.99.
  - Down-weighted: skip bin 0.71, timber 0.71.
- **Results (seed mean, E4 vs E2):**

  | Metric | E2 | E4 | Notes |
  |---|---|---|---|
  | Selection-set mIoU | 0.432 | **0.443** | 3/3 seeds improve |
  | All-8 mIoU | 0.377 | 0.367 | |
  | TVD | 0.327 | **0.310** | paired −0.017 [−0.032, +0.003] |
  | Rigid-plastic IoU | 0.192 | **0.270** | recall 0.20 → 0.31 |
  | Concrete recall | 0.454 | 0.458 | unchanged |
  | **Plasterboard IoU** | 0.422 | **0.275** | precision 0.61 → 0.34 |
- **Decision: not adopted.** Criterion 5 failed: plasterboard lost 0.147 IoU against a tolerance of 0.05. Every other criterion passed.
  - The rule was preregistered and is applied as written.
  - The trade-off is real but rests on a class seen in only 3 validation groups.
  - Revisiting it needs a new preregistration (see L).

---

## E. Selected model

Selection follows protocol §8: E2 is the default unless an alternative passes every criterion.

| Item | Value |
|---|---|
| Experiment | **E2** (unweighted) |
| Architecture | Frozen DINOv2 ViT-S/14 (`facebook/dinov2-small`, revision `ed25f3a3…`, weights SHA-256 `ae1e99fc…`) with a strictly linear 1 × 1 conv head (384 → 9; 3,465 parameters) |
| Resolution | Long side 518 px, padded to multiples of 14 |
| Seed / checkpoint | Seed **123**, run `e2-20261202T212405Z-ebcbb5aa`, `head_selected.safetensors` (SHA-256 `8ecdf94e…9af5`) |
| Selected epoch | 30 |
| Seed rule | Highest validation selection score among E2 seeds; ties go to the earliest. Fixed before E3 and E4 |

**Validation metrics (seed 123, 95% group-bootstrap CI):**

| Metric | Value | 95% CI |
|---|---|---|
| Material mIoU | 0.375 | [0.244, 0.515] |
| Selection-set mIoU | 0.438 | [0.290, 0.605] |
| Material-only pixel accuracy | 0.637 | [0.491, 0.831] |
| Scored pixel accuracy | 0.813 | [0.753, 0.894] |
| TVD | 0.326 | [0.187, 0.470] |

**Baselines:**
- about 0.33 lower TVD than the training average, and better on 50 of 61 images;
- about +0.36 mIoU over majority-class prediction.

**Per-class IoU:**

| Class | IoU |
|---|---|
| skip bin | 0.895 |
| plastic film | 0.551 |
| timber | 0.529 |
| textile | 0.516 |
| concrete | 0.444 (recall 0.45) |
| ferrous metal | 0.402 |
| plasterboard | 0.373 |
| rigid plastic | 0.188 |
| soil / fines | 0.000 (can't be evaluated) |

Per-class CIs are wide; see the [model card](CORE_MATERIAL_SEGMENTATION_MODEL_CARD.md) §7–9.

---

## F. Model location

```
C:\core-data\models\core-material-segmentation\v0.1-e2-s123\head.safetensors
C:\core-data\models\core-material-segmentation\v0.1-e2-s123\model.json
C:\core-data\models\core-material-segmentation\v0.1-e2-s123\SHA256SUMS
C:\core-data\models\core-material-segmentation\CURRENT.json   -> {"version": "v0.1-e2-s123"}
Backbone (referenced, verified on load, not copied):
C:\core-data\models\facebook__dinov2-small\150c8e7bb7cef2d30ec31b13a517af14840ee3f7\model.safetensors
```

---

## G. Usage commands (PowerShell, from the repository root)

```powershell
$env:CORE_DATA_ROOT = "C:\core-data"

# Single image
python scripts/ai/predict_materials.py --input "C:\path\to\image.jpg" --output "C:\core-data\predictions\run1"

# Directory (JPEG/PNG/WebP; also writes batch_summary-<UTC>.json)
python scripts/ai/predict_materials.py --input "C:\path\to\images" --output "C:\core-data\predictions\run2"

# Options: region of interest mask, overlay opacity, low-confidence threshold, explicit package
python scripts/ai/predict_materials.py --input "C:\path\to\image.jpg" --output "C:\core-data\predictions\run3" `
  --roi "C:\path\to\roi_mask.png" --alpha 0.4 --low-confidence-threshold 0.5 `
  --package "C:\core-data\models\core-material-segmentation\v0.1-e2-s123"
```

**Usage rules:**
- Don't use `python -I`; packages live in the user site-packages.
- Inputs under `C:\core-data\public` (dataset storage) are refused on purpose.
- Existing outputs are never overwritten.
- Images over 25 MP are refused.

---

## H. Output examples (per input `<name>`)

| File | How to inspect |
|---|---|
| `<name>_mask.png` | 8-bit, lossless. Pixel value = source class id: 1 skip bin, 2 concrete, 3 soil, 4 timber, 5 rigid plastic, 6 film, 7 metal, 8 textile, 10 plasterboard. Looks almost black in a viewer; read it with `numpy.array(PIL.Image.open(...))`. Same size as the input after EXIF orientation |
| `<name>_overlay.png` | Original photo with class colours at `--alpha` opacity, plus a legend. This is the main human-review view |
| `<name>_confidence.png` | Max-softmax map (viridis), with the low-confidence threshold marked. Labelled **uncalibrated** |
| `<name>_prediction.json` | Input and package hashes, model identity, geometry, timings, pixel counts per class. **Visible-area fractions** over the region and over predicted material only. `processing` (geometry, `model_seconds`, `total_seconds`). `confidence` (kind, `low_confidence_share`, threshold and its provenance). `warnings`: visible-area-only, no background class (sky and ground are forced into classes unless `--roi` is given), uncalibrated confidence or no hazard inference, domain shift and human review. No mass, volume or tonnage |

**Worked examples** are in `C:\core-data\runs\inference-validation\20261202T224747Z\` (validation copies) and `...\cli_batch\`.

---

## I. Hardware performance

Measured on a Ryzen 5 5600H with 16 GB RAM, CPU only, 6 threads, FP32. Each process ran on its own, sequentially. The images were synthetic.

| Input | Time per image (`predict_file`, including writing outputs) | Peak working set (process) |
|---|---|---|
| 1920 × 1080 | 2.7 s | 0.92 GB |
| 1000 × 3000 (non-square) | 3.3 s | 1.17 GB |
| 4000 × 3000 (12 MP) | 13 s | **2.54 GB** |

**Notes:**
- **Startup:** about 22 s per process, covering imports, backbone and head hash verification, and model load. Batch mode pays this once.
- **Most of the 12 MP time isn't model compute.** The JSON field `processing.model_seconds` (backbone, head and full-resolution logit upsampling) is about 3.0 s of `total_seconds` ≈ 12.7 s. The rest is decoding, rendering the overlay and confidence map, and writing PNGs.
- **Package size:** head 14 KB plus metadata. Backbone 88 MB (shared).
- **Feature caches** (training only, outside Git): E2 530 MB, E3 687 MB.
- **Limits:** about 25 MP maximum; HEIC isn't supported. There's no GPU path, so a GPU wouldn't speed this package up.
- **Repeatability:** a repeated run on the same image gave identical masks (deterministic mode).

---

## J. Outstanding limitations

- **Dataset:**
  - 301 training and 65 validation images of Melbourne skip bins, with 23 validation groups;
  - groups are inferred, not provenance-verified;
  - soil and plasterboard are thinly represented;
  - `CP` and `GL` are unresolved labels, kept out of the scored classes (never forced into a CORE class).
- **Domain shift:** nothing has been validated on Indian or Delhi-NCR C&D waste, truck beds, tipping floors, night, dust or monsoon conditions. Brick, AAC, tile, stone, glass, bitumen and insulation **aren't classes**.
- **Class confusion:**
  - concrete → timber (about 47% of concrete pixels);
  - rigid plastic → metal (about 35%);
  - background is frequently labelled as metal.

  Neither resolution (E3) nor reweighting (E4) fixed concrete.
- **Unknown or hazardous materials:**
  - there's no unknown, mixed or hazard class, so every pixel gets one of 9 labels;
  - the model **can't identify asbestos or any hazard**;
  - confidence is uncalibrated, and low confidence isn't an "unknown" detector.
- **No test evaluation:** the test split (64 images) was never accessed. All numbers are validation numbers that were also used for selection, so they are optimistic.
- **No field validation:** no CORE field data exists yet.
- **Hardware:** CPU-only. 12 MP takes about 13 s and about 2.5 GB, so it isn't suited to real-time use or low-RAM devices.
- **Licensing:**
  - the DINOv2 weights are Apache-2.0 per upstream, but the pinned storage revision carried a `cc-by-nc-4.0` card tag (identical bytes);
  - commercial clearance and the derivative-work status of the head haven't been legally reviewed;
  - CDW-Seg is CC0, but its images contain EXIF GPS.
- **Outputs are visible-area fractions only:** never mass, volume, density or tonnage.

---

## K. Git state and verification

| Check | Result |
|---|---|
| ML synthetic tests (`python -m unittest discover -s ml/tests`) | **77/77 OK** (ran 01:28 UTC) |
| Dataset-tool tests (`python -m unittest discover -s datasets/tools/tests`) | **15/15 OK** |
| Package `SHA256SUMS` | `head.safetensors: OK`, `model.json: OK` |
| Head hash | equals source run `head_selected.safetensors` (`8ecdf94e…`) |
| Backbone hash | `ae1e99fc…` OK; the predictor also verifies it on every load |
| Synthetic inference, non-square inference, directory batch, masks and overlays, JSON, EXIF, refused paths | passed in `validation.json` (`all_passed: true`) and the CLI batch (6/6). Validation-image masks reproduce stored per-image confusion matrices **exactly** |
| Repeatability | identical masks on repeated runs (validation run and performance run) |
| Test isolation | every run record says `test_split_accessed: false`; `test_access.jsonl` absent in `runs/e2`, `runs/e3`, `runs/e4`; inference refuses dataset storage paths |
| No data or weights in Git | no untracked `*.safetensors`, images, archives or arrays. The only untracked file over 1 MB is `datasets/manifests/public/codd/v3/manifest.jsonl` (2.0 MB text metadata manifest from the earlier ingestion task, no images) |
| **Commits / pushes** | **none.** No destructive git operations; no history rewrite. All earlier work is preserved as uncommitted files (see `git status`) |
| Upstream | local `main` is **13 commits behind `origin/main`** (Phase 1.1 application work: backend, database, infrastructure). None touch `ml/`, `datasets/`, `scripts/ai/` or `docs/03-ai-and-data/`. **Not pulled**, because no git operations were authorised |
| Application, backend, schemas, inference contracts | not modified |

**Housekeeping, when authorised:** review `git status`, `git pull --rebase`, then commit this work in small commits. Keep everything under `C:\core-data` out of Git.

---

## L. Next action

**Recommended single next task:** build a small **CORE-domain field validation set**. That means roughly 50–100 photographs from real Delhi-NCR demolition and C&D loads (with consent and provenance), annotated with [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md), including the classes CDW-Seg lacks (brick, AAC, tile, stone).

**Why this task:**
- Both overnight ablations show that the remaining errors aren't fixed by cheap knobs.
- The dominant unknown for CORE is **domain shift**, which no amount of CDW-Seg tuning can measure.
- A field set is needed before any decision on taxonomy extension, decoder or fine-tuning work, or commercial use.

**Not recommended now:**
- re-tuning E4's plasterboard weighting on this same validation set (it would need fresh preregistration);
- opening the CDW-Seg test split, which should be spent once, on a final candidate.
