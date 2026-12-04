# CORE Baseline Benchmark Protocol v0.1

**Owner:** AI and data workstream · **Phase:** 0B (AI) · **Date:** 2026-12-03 · **Status:** protocol only. No model has been trained, run or measured, and **this document contains no performance results.**

**Inputs (source of truth):**
- `datasets/manifests/public/{codd/v3, cdw-seg/v1}/`: manifests, splits, evaluation reports.
- `datasets/mappings/`: class mappings, `candidates-0.1`.
- [`DATASET_AUDIT.md`](DATASET_AUDIT.md), [`DATASET_INGESTION_REPORT.md`](DATASET_INGESTION_REPORT.md), [`DATASET_EVALUATION_REPORT.md`](DATASET_EVALUATION_REPORT.md), [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md).

Markers: **[V]** verified from repository files or primary licence/package sources on 2026-12-03 (§13) · **[P]** protocol decision (proposed) · **[A]** assumption to verify during execution.

---

## 1. Executive summary

1. **Three tasks, scored separately:** detection, instance segmentation, and semantic segmentation with visible-area composition. CODD v3 and CDW-Seg v1 are **never pooled** and never given a combined score.
2. **The datasets support different tasks:**
   - **CODD** is a detection benchmark. Its masks are SAM-generated pseudo-labels, and it has no meaningful composition task.
   - **CDW-Seg** is the semantic-segmentation and composition benchmark, with secondary instance and detection use. It is small (64 test images), and three classes are thin.
3. **Primary splits are CORE's leakage-aware inferred-group splits.** The CODD publisher split is evaluated only as a labelled comparison, because 275 strong same-object image pairs cross it. **Neither dataset permits a claim of generalisation to unseen sites or to Indian C&D waste.**
4. **Shortlist:**
   - **Retained:**
     - YOLO26 n/s: reference baseline; AGPL-3.0, so a deployment blocker.
     - RF-DETR N/S and Seg-N/S: Apache-2.0 alternative.
     - Grounding DINO (original, Swin-T): zero-shot detection.
     - SAM 2.1 tiny/small: box-prompted masks; not evaluated on CODD masks.
     - DINOv2 ViT-S/14: frozen features with probes, not a detector.
     - A small permissive semantic baseline: DeepLabV3+/U-Net via `segmentation-models-pytorch`.
   - **SegFormer-B0 is excluded from the deployable track.** Its NVIDIA licence restricts it to non-commercial research and evaluation **[V]**.
   - SAM 3 and DINOv3 are deferred until their custom licences are reviewed.
5. **Hardware:** a GTX 1650 (4 GB) is enough for small-model inference and some small fine-tuning at 512–640 px, batch 1–4. Grounding DINO and SAM 2 fine-tuning, larger variants and multi-seed sweeps need a separate GPU. **FP32 is the default.** Mixed precision is used only after a measured parity check on this card.
6. **No single weighted score.** Models get a scorecard with per-class results, confidence intervals, resource use and licence status. "Pilot candidate" requires pre-registered evidence (§9). Public-data results alone can never make a model "validated".
7. **Proposed first experiment (E2):** CDW-Seg semantic segmentation and visible-area composition on the **validation split only**, comparing a no-learning class-prior baseline with a frozen DINOv2-S linear probe. It runs locally, uses Apache-2.0 components, and exercises the most CORE-relevant metric path without touching test data.

---

## 2. Benchmark objectives

| # | Objective | Non-objective |
|---|---|---|
| O1 | Measure how well candidate models detect and segment C&D **materials** in public debris imagery, per class | Claiming field accuracy for Indian facilities |
| O2 | Build and validate a reusable, deterministic evaluation harness on top of the existing manifests | Changing manifests, splits or source annotations |
| O3 | Quantify leakage sensitivity (CODD publisher vs inferred split) | Using the publisher test as a headline metric |
| O4 | Measure visible-area composition error on CDW-Seg | Any pixel-to-mass conversion (prohibited) |
| O5 | Establish resource and latency feasibility on the local machine | Pretending large-model experiments fit in 4 GB |
| O6 | Produce evidence for a shortlist of pilot candidates and the gaps the pilot must close | Selecting a production model |

---

## 3. Dataset suitability matrix

| Task | CODD v3 | CDW-Seg v1 |
|---|---|---|
| **A. Detection** | **Supported, primary.** Hand-made boxes (2 annotators and a supervisor, teacher-model assisted) [V]. Mostly singulated objects on a conveyor, so easier than mixed loads | **Supported, secondary.** Boxes derived from manual polygons. Ill-defined for amorphous classes (`FD` fill dirt) |
| **B. Instance segmentation** | **Weakly supported.** Masks are SAM output from boxes [V], so mask metrics measure agreement with SAM pseudo-labels, not true boundaries | **Supported, limited.** Manual Labelme polygons, COCO instances. 430 images; duplicate-annotation agreement only 0.80–0.997 [V] |
| **C. Semantic segmentation** | **Not supported.** No region annotation of mixed material; belt background dominates | **Supported, primary.** VOC class masks from manual polygons |
| **C. Visible-area composition** | **Not meaningful.** Singulated objects placed on a belt, not loads | **Supported, primary, with caveats:** unannotated pixels (class 0) are *unlabelled*, not background or unknown; skip-bin and `CP` pixels excluded (§4.4) |
| Mixed / unknown handling | Not evaluable (no such labels) | Not evaluable (no such labels) |
| Hazard flags | Not evaluable | Not evaluable (`GL` incl. fluorescent tubes is outside the published ground truth) |
| Site-independent generalisation | **Not possible** (one facility, no site ids) [V] | **Not possible** (no site ids; GPS on only 82 images) [V] |
| Indian C&D representativeness | None | None |

---

## 4. Task-specific metrics

All metrics are computed on **one dataset × one split definition × one class set** at a time.

### 4.1 Common conventions [P]

- **Coordinate frame:** EXIF-oriented display frame, matching the manifest `relative_path` images (CDW-Seg derived JPEGs; CODD has no EXIF).
- **Canonical box format:** COCO `[x, y, w, h]` in absolute pixels of the manifest image. For the shared contract (`API_CONTRACTS.md` §4), boxes are also exportable as normalised `{x, y, w, h}` in 0–1 with a top-left origin. **The contract itself is not changed.**
- **Evaluation resolution:** predictions are mapped back to the **original annotation resolution** before scoring. Masks use bilinear upsampling of logits or probabilities, then argmax or threshold. Ground truth is never resized for scoring.
- **Two class sets:**
  - **Source-label** (all source labels, for comparability with publications).
  - **CORE-candidate** (mapped labels only). This is primary for CORE decisions.
- **Unresolved labels** (`pipes`, `general_w`, `CP`) and `GL` are **ignore regions** in the CORE-candidate set:
  - A prediction that overlaps an ignore region at IoU ≥ 0.5 (boxes and instances), or falls on ignore pixels (semantic), counts as **neither TP nor FP**.
  - Ignore regions are never counted as misses.
  - They are **not** reinterpreted as any class.

### 4.2 A. Object detection

| Metric | Definition |
|---|---|
| AP50, AP50–95 | COCO protocol (101-point interpolated precision; IoU 0.50:0.05:0.95), using `pycocotools` or `faster-coco-eval` [A: verify Windows / Python wheels] |
| AP_S/M/L | COCO area ranges at evaluation resolution. Reported but not used for selection |
| Per-class AP50 / AP50–95 | Every eligible class, with instance count |
| Per-class precision / recall | At the **operating point** chosen on validation (§8.4) |
| False-positive analysis | Each FP is classified (TIDE-style) as classification, localisation (0.1 ≤ IoU < 0.5), both, duplicate, background or ignore-overlap (excluded) |
| Missed detections | Per-class FN count and rate at the operating point, by area range and by the `occlusion`-like proxy available (CODD stacked/adhered images can't be identified from metadata, so this isn't reported per subset) |
| Confusion matrix | Class × class (+ background) at IoU ≥ 0.5 and the operating confidence |

### 4.3 B. Instance segmentation

| Metric | Definition |
|---|---|
| Mask AP50, AP50–95 | COCO `segm` protocol |
| Mask IoU | Mean IoU over matched TP instances, per class |
| Boundary quality | Boundary IoU (Cheng et al., 2021) at dilation 2% of image diagonal, **CDW-Seg only** |
| Overlaps | Predictions may overlap (COCO instance semantics). Ground-truth overlaps in CDW-Seg are taken as-is from COCO polygons, not repaired |
| Pseudo-labels | **CODD masks are SAM pseudo-labels.** CODD mask metrics are reported as "agreement with SAM-derived masks" and are never used to rank boundary quality. **SAM-based candidates are not evaluated on CODD masks** (circular evaluation) |
| Pseudo-labels for training | Pseudo-labels generated by any candidate model must never enter an evaluation set. Training on them needs a separate run id and a flag in the scorecard |

### 4.4 C. Semantic segmentation and visible-area composition (CDW-Seg)

**Label policy for CDW-Seg VOC class masks [P]:**

| Source index / label | Treatment |
|---|---|
| 0 `_background_` | **Unlabelled** (scene and unannotated debris). Ignored for material metrics; reported diagnostically (below) |
| 1 `BIN` | Non-material class. Trained and scored as `ignore_container` but **excluded from material mIoU and composition** |
| 9 `CP` | Unresolved, ignored |
| `GL` (Labelme only) | Rasterised from Labelme polygons into an ignore mask at evaluation time; source files untouched |
| 2–8, 10 | Mapped to CORE candidates per `datasets/mappings/cdw-seg-v1.yaml` |

**Metrics:**
- **Per-class IoU** from the confusion matrix accumulated over all test pixels (dataset-level, not a mean of per-image IoUs).
- **mIoU** over eligible material classes.
- **Dice/F1** and **pixel precision and recall** per class.
- **Per-image IoU distribution** (median, 10th percentile).
- **Diagnostic only:** the share of unlabelled (index 0) pixels predicted as a material ("material predicted in unannotated area"). It isn't an error, because unannotated debris exists.

**Visible-area composition [P]:**
- For image *i*, the domain *D_i* = pixels annotated with an eligible material class (ground-truth domain).
- Ground-truth fraction *q_i,c* = share of *D_i* labelled *c*. Predicted fraction *p_i,c* = share of *D_i* predicted as *c* (predictions outside eligible materials inside *D_i* become an `other_pred` bin).
- **Primary metric:** per-image total variation distance TVD_i = ½ Σ_c |p_i,c − q_i,c|. Report mean, median and 90th percentile over test images, plus per-class absolute error in percentage points.
- **Diagnostic metric:** composition over the model's own predicted material pixels across the whole image. This is biased by unannotated debris, so it's never used for selection.
- Fractions are always labelled `visible_area_fraction`. **No mass, volume or density is derived. No pixel-to-mass conversion is permitted.**

### 4.5 Calibration and abstention (all tasks)

- **Calibration:** expected calibration error (15 bins) and reliability diagrams of confidence vs precision for matched detections and instances, and per-pixel max-softmax for semantic segmentation.
- **Abstention:** risk–coverage curves. Report coverage at precision targets fixed on validation (e.g. 0.90 [P]).
- **Unknown handling:** neither dataset has `unknown` or `mixed` labels, so **open-set or unknown-material performance can't be measured.** The scorecard says "not evaluable", never "pass".

---

## 5. Dataset-specific experimental design and splits

Split files are read as committed. **No split is modified or overwritten.**

### 5.1 CODD v3

| Item | Specification |
|---|---|
| Eligible tasks | A (primary). B only as SAM-pseudo-label agreement. C not used |
| Source-label set | 10 labels: brick, concrete, foam, general_w, gypsum_board, pipes, plastic, stone, tile, wood |
| CORE-candidate set | 8: masonry_brick, concrete, insulation (lossy), gypsum_plasterboard, natural_stone, tile_ceramic, timber, plastic_unspecified |
| Excluded / ignore | `pipes`, `general_w` (unresolved; 2,527 instances = 15%) → ignore regions in the CORE-candidate set |
| Annotation limitations | Masks from SAM; `occluded`/`difficult`/`truncated` all 0; 4 objects without polygon; 42 boxes overshoot ≤1 px (clipped at load, source untouched) |
| **Primary split** | `codd-v3-inferred-groups-v0`: train 2,192 · val 431 · test 428. **76 `excluded_buffer` images are used for neither training nor evaluation** |
| Comparison split | Publisher `training/validation/testing` (1,984/570/573). Models trained on publisher-train are evaluated only on publisher-test and reported as **"publisher split (known leakage)"** |
| Leakage | 0 strong same-object pairs cross the inferred split; 3 uncertain pairs do; re-posed objects are undetectable; 275 strong pairs cross the publisher split [V] |
| Leakage-sensitivity indicator | Δ = metric(publisher test) − metric(inferred test) for the same architecture and recipe. Report it, don't interpret it as generalisation |
| Coverage | Every CORE-candidate class has ≥ 75 instances in val and test [V]. No class is below the default thresholds |
| Held-out evaluation | Meaningful **within one facility and camera**. Not site-independent |

### 5.2 CDW-Seg v1

| Item | Specification |
|---|---|
| Eligible tasks | C (primary), B (secondary), A (derived boxes, secondary) |
| Source-label set | BIN, CB, FD, WT, HP, SP, ST, FB, CP, PB |
| CORE-candidate set | concrete (CB, inferred expansion), soil_fines, timber, plastic_rigid, plastic_film, metal_ferrous, textile, gypsum_plasterboard; `BIN` → `ignore_container` |
| Excluded / ignore | `CP` (892 instances, 16%), `GL` (122, Labelme only), unlabelled index 0 |
| Annotation limitations | Abbreviated labels; `GL` dropped from published ground truth; 8 duplicate photos annotated differently; 12 image sizes; derived JPEGs re-encoded |
| **Only split** | `cdw-seg-v1-inferred-groups-v0`: train 301 · val 65 · test 64 (73 inferred groups). The publisher distributes no split |
| Duplicate photos | Each byte-identical pair is grouped into one split [V]. In training, **both annotations are kept** as published (no repair). In evaluation, if a pair falls in val/test, both copies are scored and the pair is reported as a known annotation-noise case |
| Leakage | 0 detected exact, near-duplicate, uncertain or visually-confirmed pairs cross [V]. Different views of the same site without GPS or EXIF links may still cross |
| Coverage | Below thresholds (30 instances / 10 images): FD val 5 and test 22; PB val 11 and test 15; FB test 21 [V]. **These classes' metrics are reported with counts and CIs and are excluded from model-selection decisions** |
| Variance control | Optional **grouped 5-fold cross-validation on train+val only** (folds by inferred group, fixed seed) for model-selection stability. Test stays frozen |
| Held-out evaluation | Weak. 64 test images give wide intervals. Not site-independent |

---

## 6. Candidate models

Licences and versions were checked against primary sources on 2026-12-03 (§13). **Licence notes are not legal advice.** Commercial deployment needs review.

| Candidate | Task / role in CORE | Mode | Annotation compatibility | Local compute (GTX 1650) [A unless noted] | Licence [V] | Decision |
|---|---|---|---|---|---|---|
| **YOLO26-n / -s** (det, `-seg`) — `ultralytics` 8.4.x; `yolo26-seg.yaml` present in repo | A, B. Field-deployable real-time baseline; reference point | Fine-tune from COCO weights | YOLO txt (boxes / polygons), converted from manifests | Inference fine at 640, batch 1. Fine-tuning n/s at 640 likely feasible at small batch | **AGPL-3.0.** CORE's SaaS use would need an Enterprise licence or AGPL compliance | **Retain as reference baseline; deployment blocked pending licensing.** Ignore the unexplained `yolo26-sem` config until documented |
| **RF-DETR N / S** and **RF-DETR-Seg N / S** — `rfdetr` 1.12.x | A, B. Licence-clean alternative to YOLO | Fine-tune | COCO JSON | Transformer with DINOv2 backbone. Inference likely fine. Fine-tuning at 4 GB uncertain, needs measurement | **Apache-2.0** for `rfdetr` and N/S/M/L detection plus all Seg sizes. Atto/Femto/Pico/XL/2XL under PML 1.0 (excluded) | **Retain.** Added to the brief's list because it closes the YOLO licence gap |
| **Grounding DINO (original, Swin-T)** — IDEA-Research repo or `transformers` | A, zero-shot text-prompted detection. Pre-labelling aid and open-vocabulary baseline | Pretrained, no fine-tuning locally | Text prompts = class display names (prompt set versioned) | Inference only. VRAM at 640–800 px must be measured. Fine-tuning needs an external GPU | **Apache-2.0** | **Retain (zero-shot only).** Grounding DINO 1.5/1.6 **excluded**: hosted API, data leaves the machine, not reproducible offline |
| **SAM 2.1 hiera-tiny / -small** — `sam2` 1.1.0 or `transformers` | B. Box-prompted mask generation and refinement; annotation assistance; video propagation (future) | Pretrained (promptable) | Prompts from GT boxes (oracle upper bound) or detector boxes (pipeline) | Inference fine. Upstream recommends WSL on Windows [V], so prefer the `transformers` implementation natively. Fine-tuning external | **Apache-2.0** (code and checkpoints) | **Retain.** **Not evaluated on CODD masks** (circular) |
| **SAM 3 / 3.1** | Text-prompted concept segmentation | — | — | Not assessed | **Custom "SAM License" (2025-11-19)** | **Deferred** pending legal review |
| **DINOv2 ViT-S/14** (21 M params [V]) | Frozen features for (a) a linear patch-level semantic probe on CDW-Seg, (b) material classification of GT crops or regions (upper bound given perfect localisation). **Not a detector or segmenter by itself** | Frozen backbone and trained linear head | Masks or crops | Feature caching to disk feasible. Linear heads train on CPU or GPU | **Apache-2.0** | **Retain** |
| **DINOv3** | As above | — | — | — | **Custom DINOv3 License** | **Deferred** pending legal review |
| **DeepLabV3+ / U-Net (small encoder)** — `segmentation-models-pytorch` 0.6.x | C. Permissive supervised semantic baseline | Fine-tune | Class masks (VOC) | Feasible at 512 px, batch 2–4 | Library **MIT**. **Encoder weights licences vary**; record per encoder | **Retain** as the deployable semantic baseline |
| **SegFormer-B0** — NVlabs, `transformers` | C. Lightweight semantic segmentation | Fine-tune | Class masks | Feasible | **NVIDIA Source Code License: non-commercial, research or evaluation only** (repo licence; HF MiT weights link to it) | **Excluded from the deployable track.** May run only as a clearly labelled *research-only reference*, never a pilot candidate without a licence from NVIDIA |

**General notes**
- A bigger model is not assumed to be better. Every candidate is compared at sizes that fit the local machine first (§7).
- Package versions above are the latest on PyPI on 2026-12-03 [V]. Each run **pins exact versions** in its run record (§8).
- The local interpreter is Python 3.14. A dedicated ML environment with Python 3.11 or 3.12 is recommended [A], because wheel availability for 3.14 isn't guaranteed across `torch`, `pycocotools` and `sam2`.

---

## 7. Hardware constraints

**Machine:** NVIDIA GTX 1650 (4 GB, Turing TU117, compute capability 7.5, **no tensor cores**) · Ryzen 5 5600H (6C/12T) · 16 GB RAM · Windows 11.

### 7.1 Defaults [P]

- **Inference:** batch 1, sequential. Detection and instance segmentation at 640 px long side (YOLO/RF-DETR default letterbox, recorded). Semantic segmentation: CDW-Seg resized to 1024 px long side with 512 × 512 sliding windows (⅓ overlap), logits stitched and upsampled to label resolution.
- **Precision:** **FP32 by default.** AMP/FP16 is enabled per model only after a **parity check** on the validation split: no NaN/Inf, and primary metric within 0.5 points of the FP32 result. Reasons: TU117 has no tensor cores (little speed gain), and FP16 instability is reported on GTX 16-series cards [A]. The parity result is recorded.
- **Pre-flight (E0):** `torch.cuda.get_arch_list()` must include `sm_75` for the installed wheel [A]. Record driver, CUDA runtime and cuDNN versions. Record idle VRAM used by Windows.
- **CPU fallback:** every inference benchmark is also run on CPU (12 threads, recorded) for latency only. Metrics must match the GPU run within tolerance.
- **Windows specifics:** DataLoader `num_workers` ≤ 4 with spawn. Laptop on mains power in a fixed power mode (recorded). Background GPU load closed.

### 7.2 Measurements

| Quantity | Method |
|---|---|
| Peak VRAM | `torch.cuda.max_memory_allocated()` and `max_memory_reserved()` per run, plus `nvidia-smi` sampling at 1 Hz |
| Peak RAM | Process peak RSS (`psutil`, benchmark environment only) |
| Latency | 10 warm-up images, then ≥ 100 timed images. Report median and p90 ms per image for pre-processing, model and post-processing separately and end-to-end; `torch.cuda.synchronize()` around timings |
| Throughput | Not reported at batch > 1 for local runs |

### 7.3 Feasibility classification [A until E0/E1 measure it]

| Experiment | Local (GTX 1650) | Needs separate GPU (≥ 16–24 GB) |
|---|---|---|
| Inference: YOLO26-n/s, RF-DETR N/S, SAM 2.1 tiny/small, DINOv2-S, SMP small | ✅ expected | — |
| Inference: Grounding DINO Swin-T | ⚠️ measure; fall back to 512–640 px | if > 3.5 GB |
| Fine-tune YOLO26-n/s, SMP small (512–640 px) | ✅ expected (small batch, more epochs) | multi-seed sweeps |
| Fine-tune RF-DETR N/S / Seg-N/S | ⚠️ uncertain (batch 1–2 + gradient accumulation) | likely |
| DINOv2-S linear probes (cached features) | ✅ | — |
| Fine-tune Grounding DINO, SAM 2, any m/l/x variant, DINOv2-B+ | ❌ | ✅ |
| 3 seeds × all candidates × both datasets | ❌ (time) | ✅ |

Anything marked ❌ is **not attempted locally**. Its absence is recorded in the scorecard as "not run (hardware)".

---

## 8. Reproducibility requirements

### 8.1 Run record (one JSON per run) [P]

The run record is stored outside Git at `$CORE_DATA_ROOT/runs/<run_id>/run.json`. A metrics-only copy without image data may later be committed under `ml/benchmarks/` (not created in this task).

| Field | Content |
|---|---|
| `run_id`, `created_at`, `git_commit`, `git_dirty` | Identity |
| `dataset_id`, `dataset_version`, `manifest_sha256`, `dataset_yaml_sha256` | From `evaluation.json` `input_digests` |
| `split_id`, `split_file_sha256`, `split_partition_used` | `train`/`val`/`test`; `excluded_buffer` must never appear |
| `class_set`, `mapping_file_sha256`, `taxonomy_version` | e.g. `core-candidates` / `candidates-0.1` |
| `model_family`, `variant`, `checkpoint_source_url`, `checkpoint_sha256`, `licence` | Exact weights |
| `framework_versions` | Lock file / `pip freeze`, Python, torch, CUDA, cuDNN, driver |
| `hardware` | GPU, VRAM, CPU, RAM, OS build, power mode |
| `preprocessing` | Resize policy, letterbox, normalisation, sliding window, EXIF handling |
| `seeds` | Python, NumPy, torch, CUDA, DataLoader worker seed |
| `determinism` | `cudnn.deterministic=True`, `cudnn.benchmark=False`, `torch.use_deterministic_algorithms(True, warn_only=True)`; list any non-deterministic ops reported |
| `thresholds` | Confidence, NMS IoU, mask threshold, and where each was chosen (always `val`) |
| `precision_mode` | FP32 / AMP and the parity-check reference |
| `metrics`, `resources` | Per §4 and §7.2 |

### 8.2 Data discipline

- **The test partition is frozen.** It is not used for thresholds, checkpoint selection, early stopping, prompt wording, augmentation choices or architecture choices.
- **Test evaluation is one-shot per frozen candidate.** Every test access is appended to `$CORE_DATA_ROOT/runs/test_access_log.jsonl` (run id, candidate id, reason). Repeated test evaluation of the same candidate requires a written reason.
- Prompt sets for zero-shot models are versioned files and are tuned on validation only.
- `excluded_buffer` CODD images are not used anywhere.

### 8.3 Repeatability

- **Zero-shot and inference-only runs:** execute twice. Outputs must be identical, or metrics within 0.1 points. Otherwise the run is flagged non-deterministic and the spread is reported.
- **Fine-tuned models:** **3 training seeds** (0, 1, 2) on the primary split where hardware allows. Report the mean, standard deviation and each seed. If only one seed is feasible locally, the scorecard says so.

### 8.4 Thresholds and operating points

- **Detection and instance:** the operating confidence is chosen on validation to maximise macro-F1 over eligible classes (single global threshold [P]). NMS IoU is the framework default, recorded and not tuned on test.
- **Semantic:** argmax; no per-class thresholds.

### 8.5 Confidence intervals

- **Cluster bootstrap by split group** on the test partition: resample `inferred_group` ids with replacement, 1,000 resamples, seed 0. Report 95% percentile intervals for every headline and per-class metric. For CODD publisher-split results (no groups), the same bootstrap uses CORE inferred groups mapped onto those images.
- **Model comparisons use paired bootstrap** (same resampled groups for both models). A difference is "supported" only if its 95% interval excludes 0.

---

## 9. Model-selection criteria

### 9.1 Scorecard (per model × dataset × task × split; no weighted total)

| Section | Contents |
|---|---|
| Identity | Model, variant, checkpoint hash, run ids, licence status (`deployable` / `research-only` / `needs-review`) |
| Primary metric | AP50–95 (A), mask AP (B), mIoU (C) with 95% CI; mean ± sd over seeds |
| Per-class | Each eligible class with instance count, metric and CI; **worst class highlighted** |
| Errors | FP breakdown, FN rate per class, confusion matrix |
| Calibration and abstention | ECE, reliability plot, coverage at the validation-fixed precision target |
| Unknown / unsupported | "Not evaluable on public data". Also listed: behaviour on ignore regions (e.g. how often `pipes` or `CP` regions attract confident predictions) |
| Composition (CDW-Seg) | TVD mean, median and p90 with CI; per-class absolute error |
| Leakage sensitivity (CODD) | Publisher-vs-inferred Δ |
| Resources | Peak VRAM, peak RAM, latency median/p90 (GPU, CPU), precision mode |
| Coverage caveats | Thin classes (FD, PB, FB) marked "not used for selection" |
| Not run | Experiments skipped for hardware or licence reasons |

### 9.2 Minimum evidence before calling a model a "CORE pilot candidate" [P]

All of these must hold, on the **primary split's test partition**, after one-shot evaluation:

1. **Reproducible:** run record complete; repeatability check passed (§8.3).
2. **Licence path:** `deployable`, or a documented and costed route to it. `research-only` models can't be pilot candidates.
3. **Fits the edge envelope:** peak VRAM ≤ 3.5 GB at batch 1 at the chosen resolution on the GTX 1650, or an explicitly documented server deployment assumption.
4. **Beats baselines with evidence:** the paired-bootstrap 95% CI of the primary metric improvement is above 0 against (a) the trivial baseline (class prior or majority, §11 E2) and (b) the zero-shot baseline for that task where one exists.
5. **No hidden class failure:** every eligible class that meets the coverage thresholds has a per-class metric whose CI lower bound is above a **pre-registered floor**. Floors are written into `$CORE_DATA_ROOT/runs/preregistration.json` **before** the first test evaluation. Initial proposal: AP50 ≥ 0.30 (detection), IoU ≥ 0.30 (semantic) [P, to be confirmed by the team].
6. **Composition (CDW-Seg, if the candidate is used for composition):** mean TVD CI upper bound below the class-prior baseline's mean TVD.
7. **Honest scope statement** attached: same-facility / same-dataset evidence only; no site-independent or Indian-waste claim; no mass claim.

Meeting 9.2 makes a model a **candidate for the CORE pilot**, nothing more. Pilot-readiness for deployment requires evaluation on CORE-collected data with site-held-out splits (§10).

---

## 10. Pilot dataset requirements (CORE-collected)

Follows [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md) §1–2, §8–9.

### 10.1 Required per image

`site_id` · `project_id` · `load_id` (and ticket ref) · `capture_session_id` · `sequence_index` · `media_asset_id` (image id) · `image_sha256` · `captured_at` (UTC + offset) · device make/model/app version · `viewpoint` · `lighting` · `weather` · `surface_condition` · annotation provenance (`annotator_id`, `assistance`, `guide_version`, `taxonomy_version`) · `review_status` (`reviewed`/`adjudicated` only in evaluation sets) · `weighbridge_record_id` for loads.

### 10.2 Coverage targets [P, to be confirmed against pilot logistics]

- **≥ 6 sites,** including ≥ 3 recovery facilities and ≥ 2 demolition sites. The test partition contains **≥ 2 sites never seen in training**.
- **Several capture positions:** truck bed at the weighbridge (top-down and oblique) and tipping floor.
- **Conditions:** direct sun, overcast, low light/artificial, and wet/after-rain and dusty/haze conditions represented in the test partition.
- **Occlusion:** natural mixed loads with heavy occlusion, not staged singulated objects.
- **Per class:** ≥ 50 instances (or ≥ 30 images for region classes) from ≥ 3 sites in the test partition. `mixed`, `unknown` and `hazardous_suspect` are included so abstention and flagging *can* be evaluated.
- **Double annotation:** ≥ 10% (guide §9), to estimate the label-noise ceiling.

### 10.3 Splitting

- **Group hierarchy:** `site_id` ⊃ `load_id` / `pile_id` ⊃ `capture_session_id` ⊃ image. Splits keep whole sites together (primary) and never split a load or session.
- Leave-one-site-out cross-validation for variance; one frozen site-held-out test set.
- The same physical object (same load or pile) never appears in two partitions.

### 10.4 Linking to physical measurement (without treating area as mass)

- Predictions are stored per `media_asset_id` and linked to `load_id`, then `WeighbridgeRecord` (net mass, measured) and, for a sampled subset, sorted-fraction weighings (`measured_fraction_*`).
- **Analysis allowed:** correlation and agreement studies between `visible_area_fraction` and `measured_fraction` (e.g. Bland–Altman per class), reported as such.
- **Not allowed:** writing any image-derived value into mass fields, or presenting a visible-area fraction as a mass fraction. A future mass-estimation model would be a separate, separately validated model with its own protocol.

---

## 11. Known limitations

1. **No public data represents Indian C&D waste.** No public dataset allows site-independent evaluation.
2. CODD is a singulated-object conveyor scene from one facility. Strong detection scores there may not transfer to mixed loads.
3. CODD masks are SAM pseudo-labels, so mask metrics are agreement measures only.
4. CDW-Seg is small (64 test images). Three classes are thin, the annotation noise is measurable, `CP` is unresolved and `GL` was dropped.
5. Leakage detection is heuristic. "0 crossing pairs" means 0 *detected*.
6. Ignore-region handling for unresolved labels changes what counts as an FP. Results on the source-label set and the CORE-candidate set are not comparable to each other.
7. Licence findings are reading-level checks of primary licence files, not legal advice.
8. Hardware feasibility marked [A] is unmeasured until E0/E1.
9. Mixed, unknown and hazard behaviour can't be evaluated until pilot data exists.

---

## 12. Proposed execution sequence

| Step | Content | Data touched | Where |
|---|---|---|---|
| **E0** Environment pre-flight | ML env (Python 3.11/3.12), pinned lock file, `sm_75` check, FP32/AMP parity harness, idle VRAM, CPU thread config | none | local |
| **E1** Evaluation harness | Loaders from manifests and splits (no copying), class-set and ignore-region logic, COCO/semantic/composition metrics, bootstrap, run records. **Validated on synthetic cases** (GT = prediction → perfect scores; known perturbations → known scores) and on GT-as-prediction for both datasets | train/val only for smoke tests | local |
| **E2** *(first experiment)* CDW-Seg semantic + composition baselines | (a) class-prior composition baseline (training-set mean fractions) and majority-class segmentation; (b) DINOv2-S frozen features + linear patch head; **validation only** | CDW-Seg train/val | local |
| **E3** Zero-shot baselines | Grounding DINO-T (versioned prompts) on CODD val and CDW-Seg val; SAM 2.1 tiny/small box-prompted with **GT boxes** (oracle) on CDW-Seg val | val | local (measure VRAM) |
| **E4** Small fine-tuned models | YOLO26-n/s (CODD det; CDW-Seg seg); RF-DETR N/Seg-N; SMP DeepLabV3+ small (CDW-Seg); DINOv2 crop classifier (upper bound); seed 0 locally, seeds 1–2 where hardware allows | train/val | local (+ external GPU if needed) |
| **E5** Selection on validation | Operating points, prompt sets, checkpoints frozen; pre-registration file written | val | — |
| **E6** One-shot test | Frozen candidates on primary test; CODD publisher-split comparison runs | test (logged) | local |
| **E7** Scorecards | Per §9.1; publish metrics-only summaries | — | — |
| **E8** Pilot preparation | Field capture per §10 and the annotation guide; repeat E2–E7 with site-held-out splits | CORE data | — |

---

## 13. Sources (accessed 2026-12-03)

| Item | Source | Finding |
|---|---|---|
| Ultralytics licence | https://raw.githubusercontent.com/ultralytics/ultralytics/main/LICENSE ; https://www.ultralytics.com/license | GNU AGPL-3.0; Enterprise licence for closed-source/commercial use |
| Ultralytics version, YOLO26 configs | https://pypi.org/pypi/ultralytics/json ; GitHub `ultralytics/cfg/models/26/` | 8.4.225 (2026-12-01); `yolo26-seg.yaml`, `yolo26-sem.yaml` present |
| RF-DETR | https://raw.githubusercontent.com/roboflow/rf-detr/develop/LICENSE ; README ; https://pypi.org/pypi/rfdetr/json | Apache-2.0 (package, N/S/M/L det, all Seg); PML 1.0 for A/F/P/XL/2XL det; 1.12.1 |
| SAM 2 / 2.1 | https://raw.githubusercontent.com/facebookresearch/sam2/main/LICENSE ; README ; https://pypi.org/pypi/sam2/json | Apache-2.0 (+ BSD-3 cctorch); 2.1 checkpoints; WSL recommended on Windows; `sam2` 1.1.0 |
| SAM 3 | https://raw.githubusercontent.com/facebookresearch/sam3/main/LICENSE | Custom "SAM License", last updated 2025-11-19 |
| Grounding DINO | https://raw.githubusercontent.com/IDEA-Research/GroundingDINO/main/LICENSE ; README ; https://github.com/IDEA-Research/Grounding-DINO-1.5-API | Apache-2.0; 1.5 accessed through hosted API with token |
| DINOv2 | https://raw.githubusercontent.com/facebookresearch/dinov2/main/LICENSE ; README | Apache-2.0; ViT-S/14 21 M params |
| DINOv3 | https://ai.meta.com/resources/models-and-libraries/dinov3-license | Custom DINOv3 License (not reviewed in full) |
| SegFormer | https://raw.githubusercontent.com/NVlabs/SegFormer/master/LICENSE | NVIDIA Source Code License for SegFormer: non-commercial, research or evaluation only |
| transformers support | GitHub API `huggingface/transformers/src/transformers/models/{grounding_dino,sam2,dinov2,segformer}` ; https://pypi.org/pypi/transformers/json | All present; transformers 5.25.1 (Apache-2.0) |
| segmentation-models-pytorch, torch | https://pypi.org/pypi/segmentation-models-pytorch/json ; https://pypi.org/pypi/torch/json | 0.6.0 (MIT); torch 2.15.0 (requires Python ≥ 3.11) |
