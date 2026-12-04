# E2: Frozen DINOv2-S Features and a Linear Segmentation Head (CDW-Seg v1)

**Owner:** AI and data workstream · **Status:** executed on 2026-12-02/03 (3 seeds; validation results in [`E2_RESULTS.md`](E2_RESULTS.md)).
**Code:** [`ml/experiments/`](../../ml/experiments/) (`e2.py`, `guard.py`, `cache.py`, `records.py`, `weights.py`, `paths.py`) · **CLI:** [`scripts/ai/run_e2.py`](../../scripts/ai/run_e2.py) · **Tests:** [`ml/tests/test_e2.py`](../../ml/tests/test_e2.py)
**Implements:** [`BASELINE_BENCHMARK_PROTOCOL.md`](BASELINE_BENCHMARK_PROTOCOL.md) E2, with preprocessing and alignment exactly as in [`EVALUATION_HARNESS.md`](EVALUATION_HARNESS.md) §5. Environment: [`ENVIRONMENT_PREFLIGHT.md`](ENVIRONMENT_PREFLIGHT.md).

## 1. Objective

Establish the first learned baseline for **semantic segmentation and visible-area composition** on CDW-Seg v1. A frozen DINOv2 ViT-S/14 backbone is combined with a linear patch classifier and compared with two no-learning baselines. Training uses the **train** split and model selection uses **val**. **Test is not readable** by this runner.

## 2. Model and checkpoint provenance

| Item | Value |
|---|---|
| Repository / revision | `facebook/dinov2-small`, **canonical revision `ed25f3a31f01632728cabb09d1542f84ab7b0056`** (used in provenance and cache keys). The files were originally downloaded from `150c8e7bb7cef2d30ec31b13a517af14840ee3f7`; they are byte-identical, are stored under that directory name (`storage_revision`) and were not re-downloaded |
| Files fetched (only these) | `config.json` (git blob `5664b325…`), `preprocessor_config.json` (git blob `ff5b47c2…`), `model.safetensors` (88,249,960 B) |
| Checkpoint SHA-256 | `ae1e99fcefd534ed978cdeb8326f08030c96e28b7a81ffcbc98a857c84d14be1`, **verified at download and again before every load** |
| Not fetched | `pytorch_model.bin`, README, any other model |
| Storage | `$CORE_DATA_ROOT/models/facebook__dinov2-small/<revision>/` + `PROVENANCE.json`. Plain HTTPS from `/resolve/<revision>/`; no Hugging Face cache used |
| Architecture | ViT-S/14, hidden 384, 12 layers, 6 heads, no register tokens; 22,056,576 parameters |

**Licence note (recorded, not resolved).**
- The **pinned revision's model card is tagged `cc-by-nc-4.0`**.
- The next commit, `ed25f3a3…` (2023-09-06), changes **only README.md** and re-tags the card `apache-2.0`.
- The weights and configuration blobs are byte-identical across the two revisions.
- The upstream repository states "DINOv2 code and model weights are released under the Apache License 2.0" (LICENSE: Apache-2.0).
- The effective licence is therefore recorded as Apache-2.0, with the stale card tag noted. Pinning `ed25f3a` instead would give a cleaner metadata trail with identical files. That is the team's call, and it hasn't been changed here.

## 3. Preprocessing (per EVALUATION_HARNESS §5)

| Step | Implementation |
|---|---|
| Input | Manifest `relative_path` (derived COCO JPEG, already EXIF-oriented). SHA-256 checked against the manifest when loaded. **No `exif_transpose`** |
| Resize | Long side 518, aspect preserved. **Rounding: exact round-half-up**, `w' = ⌊(2·w·518 + m) / (2·m)⌋` with `m = max(w, h)`. 4000 × 3000 → 518 × 389 (388.5 rounds up, matching the spec example); 1080 × 1920 → 291 × 518 |
| Resampler | `PIL.Image.resize(…, Image.Resampling.BILINEAR)` (Pillow convolution resampling, antialiased when downscaling) |
| Normalise | ImageNet mean (0.485, 0.456, 0.406), std (0.229, 0.224, 0.225), asserted equal to the checkpoint's `preprocessor_config.json` |
| Pad | Bottom and right, value 0 after normalisation, to a multiple of 14 (518 × 389 → 518 × 392 → grid 28 × 37) |
| Not used | The HF image processor: its config specifies shortest-edge 256, centre crop 224 and bicubic, which would break alignment |

## 4. Feature extraction

- `Dinov2Model.from_pretrained(dir, local_files_only=True, use_safetensors=True, attn_implementation="eager")`, then `eval()` and `requires_grad_(False)`. The backbone is checked as frozen before every extraction and after training.
- Output is `last_hidden_state` (post final layer-norm). The CLS token is dropped. The token count is asserted to equal `gh·gw + 1`, and the tokens are reshaped row-major to `(384, gh, gw)`, FP32, under `torch.inference_mode()`.
- **Layout verified with the real checkpoint:** a contrasting block on grid cell (5, 20) of a 28 × 37 grid produces its largest feature change at (5, 20).
- `torch.use_deterministic_algorithms(True)`, 6 threads, seed 0. The eager attention path is chosen for determinism.

## 5. Feature cache

- **Location:** `$CORE_DATA_ROOT/cache/core/e2/<key[:2]>/<key>.npy`, plus a `.json` sidecar.
- **Key** = SHA-256 of canonical JSON containing:
  - the image SHA-256;
  - the model repo, revision and checkpoint SHA-256;
  - the full preprocessing configuration (including the rounding rule and resampler);
  - the input geometry (original, content and padded sizes, and the grid);
  - the extraction configuration;
  - the dataset (`cdw-seg@v1`) and taxonomy (`candidates-0.1`) versions;
  - the torch, transformers and Pillow versions.
- **Invalidation:** any change produces a new key, so stale entries are never read; they're kept on disk unused (there's no automatic pruning). Reads re-check the sidecar inputs and the `.npy` SHA-256; a corrupt entry is treated as a miss and logged in the run record.
- **Writes** are atomic. Files are `.npy` with `allow_pickle=False`.
- **Expected size:** about **538 MB** for the 366 train/val images, computed by `dry-run` from manifest metadata.

## 6. Linear head and training

| Item | Setting | Status / rationale |
|---|---|---|
| Head | One `Conv2d(384 → 9, kernel 1)` (8 materials + `ignore_container`); 3,465 parameters; no nonlinearity | Specified |
| Patch targets | Majority scored class within each patch's footprint at **original label resolution**; patches under 50% scored pixels, or padding-only, are `ignore` (255); ties go to the lowest index | Specified (EVALUATION_HARNESS §5) |
| Footprints | **Per-axis scales** `row = ⌊y·h'/(14·H)⌋`, `col = ⌊x·w'/(14·W)⌋`, matching the inference upsampling exactly | **Clarification** of the spec's single scale *s* |
| Ignored / unmapped | Index 0 (unlabelled, which includes the `GL` regions), 9 (`CP`, unresolved) and undeclared values never count towards a target | Specified |
| Loss | Cross-entropy, unweighted, mean over non-ignored patches in the batch | **Proposed.** Avoids fitting class weights to the data; class weighting is a later ablation |
| Optimiser | AdamW, lr 1e-3, betas (0.9, 0.999), weight decay 1e-4 | **Proposed.** Standard, robust for a small linear probe |
| Schedule | 30 epochs, batches of 8 images, constant learning rate, seed 0 (`--seed` for 1 and 2) | **Proposed.** Protocol §8.3 asks for 3 seeds where hardware allows |
| Validation cadence | Every 5 epochs + final | **Proposed.** Each validation pass upsamples 65 full-resolution maps on CPU |
| Selection | Max mean IoU over material classes present in val ground truth, **excluding `soil_fines` and `gypsum_plasterboard`** (below coverage thresholds in val; protocol §5.2); ties go to the earliest epoch | **Proposed.** The exclusion list is fixed in code before any run |
| Artefacts | `head_selected.safetensors`, `head_last.safetensors` (with SHA-256) | — |

Training-split metrics are patch-level (loss and accuracy on targets) for every epoch. Full-resolution metrics are computed on val only.

## 7. Baselines (from `ml/evaluation/baselines.py`)

1. **Majority class.** The most frequent material by training pixels, predicted everywhere.
2. **Training-average composition.** The image-macro mean of training-image material fractions, scored for composition only (semantic metrics: not applicable).

Both are fitted on `Sample`s from `partition == "train"` only, and are evaluated on val with the same evaluator as the head.

## 8. Metrics (val)

Everything comes from `ml/evaluation`, using its conventions unchanged:
- per-class IoU, Dice/F1, precision and recall;
- `miou_material_present` and pixel accuracy;
- class status (present / absent with FPs / absent);
- composition per image (absolute error per class, MAE, **TVD**) aggregated image-macro;
- the selection score and the classes excluded from it.

The selected epoch's full result is saved as `val_result_selected.json`; the baseline results are saved alongside. **Visible-area fractions only; no mass.**

## 9. Test-split isolation

- **`GuardedSplit` is the only path from ids to files.** The split file is read first (ids and partition names only). The manifest is then read line by line, and **lines whose `source_image_id` isn't train/val are skipped on the raw text and never JSON-parsed**, so per-image labels (`source_classes`) of test rows are never loaded. Synthetic tests write test rows as invalid JSON to prove this. Blocked ids are remembered so a request for one can be recognised and logged.
- Requesting the test partition, or any blocked id, **raises `TestSplitAccessError` before a path is built**, and appends an event to `$CORE_DATA_ROOT/runs/e2/test_access.jsonl`. The log is append-only, fsynced, and never rewritten.
- **The CLI has no split option.** The label space is built from the mapping's `source_id` fields, never from COCO `annotations.json` (which contains test labels).
- Every run record states **`test_split_accessed: false`**, and `write_record` refuses any other value. This is true **by construction** (blocked rows are never stored, and every request raises before a path is built); it isn't an observed measurement. The run record's `input_hashes` reads the manifest's bytes to hash them but doesn't interpret them.
- `authorise_test_access()` (which records the event first) exists for a future final evaluation. It is **not wired into E2**, and no test-evaluation procedure is implemented.

## 10. Reproducibility and run records

- **Run id:** `e2-<UTC timestamp>-<8 hex>`.
- **Run directory:** `$CORE_DATA_ROOT/runs/e2/<run_id>/`, created with `exist_ok=False`, so earlier runs can't be overwritten. `run.json` is written atomically and can't be replaced.
- **The record contains:**
  - run id, timestamps and duration;
  - experiment id, dataset and version, split id and partition counts, taxonomy version, label space;
  - model repo, revision, checkpoint SHA-256, verified file hashes and licence evidence;
  - preprocessing, extraction and target configuration;
  - cache statistics;
  - seed, optimiser and hyperparameters, epochs, per-epoch training log;
  - selection rule and history;
  - Python, torch, torchvision, NumPy, Pillow and transformers versions, threads, deterministic flag, and device;
  - validation and baseline metrics, and artefact paths with hashes;
  - **git commit + dirty flag + dirty-tree SHA-256 (covering untracked files)**;
  - **SHA-256 of every CORE code file used** (`ml/evaluation`, `ml/experiments`, the CLI); third-party code is identified by the recorded library versions. Also the SHA-256 of the manifest, `dataset.yaml`, split and mapping files;
  - test-access status and the number of rejections.
- **Failed runs** also write `run.json`, with `status: "failed"`, the error, traceback, completed stages and `test_split_accessed: false`. Required keys that weren't reached are `null`.
- **Synthetic determinism tests**, at 1 and 6 threads: two runs produce identical metrics and a bit-identical selected head, and the second run is served fully from the cache.

## 11. How to execute E2 (later)

Run from the repository root, in the current interpreter, **without `python -I`**:

```bat
set CORE_DATA_ROOT=C:\core-data
python scripts\ai\run_e2.py verify-weights
python scripts\ai\run_e2.py smoke
python scripts\ai\run_e2.py dry-run        & rem metadata only: counts, label space, per-size grids, cache size
python scripts\ai\run_e2.py run --seed 0
python scripts\ai\run_e2.py run --seed 1
python scripts\ai\run_e2.py run --seed 2
```

**Expected cost [A], CPU only:** first feature extraction of 366 images at about 2.6 s each (deterministic eager attention) takes roughly 15–20 minutes, then cache hits. Training is minutes. Each of 7 val evaluations upsamples 65 full-resolution maps, so tens of minutes overall. Peak RAM is a few GB: val masks (uint8) and features are held in memory, and a 4000 × 3000 × 9 fp32 logit map is about 432 MB at a time.

## 12. Known limitations

1. CPU-only PyTorch (see the preflight). Eager attention is about 2× slower than the default path, accepted for determinism.
2. A 518-px long side gives patches of about 108 × 108 original pixels on 4000 × 3000 images. Thin objects will be under-resolved.
3. Patch targets use a hard majority with a 50% scored threshold. Soft targets and different thresholds are later ablations.
4. Val has thin classes (soil_fines, gypsum_plasterboard), and there are only 65 val images. Bootstrap confidence intervals (protocol §8.5) aren't implemented yet.
5. Unannotated debris (index 0, which includes `GL` glass) is unlabelled and neither rewarded nor penalised.
6. The licence-metadata discrepancy in §2.
7. These are same-dataset, same-city results. They carry no site-independent or Indian-waste claim, and no mass claim.

## 13. Verification and corrections

**Instrumentation added before execution** (no change to the experiment logic or settings):
- per-stage timings, with training separated from validation;
- Windows peak working set;
- timestamped progress lines on stderr;
- the full last-epoch validation result saved as an artefact;
- the canonical model revision, with a separate storage directory.

**Verification in the implementation task:**

- The pinned checkpoint was downloaded and verified (SHA-256 and git blob ids).
- The smoke test with real weights on synthetic input passed (shape, frozen, finite, repeatable, layout probe).
- **Dry run on real metadata only:** 301 train / 65 val / 64 blocked; 10 distinct train/val image sizes, giving grids from 21 × 37 to 37 × 28, with no bounds problems. **No CDW-Seg image or mask was opened**, no feature was extracted and no training was done on real data.
- 24 E2 tests on synthetic data, using a tiny random-initialised DINOv2, plus 28 harness tests, all pass.

## 14. Open methodological decisions

- Confirm or amend the proposed optimiser, epoch count, validation cadence, loss weighting and selection exclusions (§6) **before** the first real run. They are fixed in `E2Config`.
- Decide whether to re-pin the checkpoint at `ed25f3a` (identical files, cleaner licence metadata).
- Decide whether 3 seeds are required for E2 on CPU (about 3× runtime, mostly already-cached features).
