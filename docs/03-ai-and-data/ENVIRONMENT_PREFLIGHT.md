# Environment Preflight v0.1

**Owner:** AI and data workstream · **Date:** 2026-12-03 · **Tool:** [`scripts/ai/preflight.py`](../../scripts/ai/preflight.py)
**Raw records:** `$CORE_DATA_ROOT/runs/preflight/preflight-20261202T193855Z.json` is the latest full run. Earlier full run: `…T192452Z`. Both are outside Git.

The environment was **only inspected**. Nothing was installed, upgraded or removed, and no weights or datasets were downloaded. Paths below use `%USERPROFILE%` instead of the account name.

---

## 1. Summary

| Area | Result |
|---|---|
| Driver sees GPU | ✅ NVIDIA GeForce GTX 1650, compute capability **7.5**, driver **621.24** (CUDA UMD 13.5), 4,096 MiB total, about 3,295 MiB free at idle (about 640 MiB used by the Windows desktop) |
| PyTorch can use GPU | ❌ **No.** Installed build is `torch 2.14.0+cpu`: `torch.version.cuda = None`, `cuda.is_available() = False`, `get_arch_list() = []` |
| GPU forward/backward, VRAM, FP16 vs FP32 | **Not run on the GPU.** Skipped because no CUDA build exists (reason recorded). The same code path ran once on CPU as a smoke test, labelled *not GPU evidence* |
| CPU forward/backward | ✅ Finite loss and gradients; repeated forward bit-identical |
| torch ↔ torchvision | ✅ `torchvision.ops.nms` returns the expected result (`[0, 2]`) |
| numpy ↔ torch | ✅ `from_numpy` / `.numpy()` round-trip, no warnings |
| transformers ↔ torch | ✅ `Dinov2Config` / `Dinov2Model` import and run (import takes about 27 s) |
| Frozen DINOv2-S feasibility (CPU) | ✅ Measured with **random weights** (no download): 0.94–1.18 s per 518 × 518 image across two runs, peak working set about 605 MiB. The non-square 392 × 518 input gives the expected 1,037 tokens (37 × 28 + CLS) |
| Evaluation harness | ✅ 28 / 28 synthetic tests pass (see [`EVALUATION_HARNESS.md`](EVALUATION_HARNESS.md)) |

**Wording note:** this report does not say "GPU compatible". The driver sees a compute-capability-7.5 GPU, but the installed PyTorch build has no CUDA support, so no GPU operation has been verified.

---

## 2. Interpreters and packages

| Interpreter | Location | Relevant packages |
|---|---|---|
| **Python 3.14.2** (default `python`, CPython, AMD64) | `C:\Python314\python.exe` | All packages below, installed in the **user site** `%USERPROFILE%\AppData\Roaming\Python\Python314\site-packages` |
| Python 3.13.14 | Microsoft Store install | numpy 2.4.0, Pillow 12.0.0, PyYAML 6.0.3; **no torch** |
| Python 3.12.10 | `%USERPROFILE%\AppData\Local\Programs\Python\Python312\python.exe` | **No packages** |

Packages in the default interpreter:

| Package | Version | Note |
|---|---|---|
| torch | **2.14.0+cpu** | CPU-only wheel |
| torchvision | **0.29.0+cpu** | Matching CPU wheel; works with torch (NMS check) |
| numpy | 2.5.3 | Interop with torch verified |
| Pillow | 12.3.0 | |
| PyYAML | 6.0.3 | |
| scipy | 1.18.1 | |
| transformers | 5.17.0 | Includes DINOv2 (latest on PyPI is 5.25.1) |
| psutil | 7.2.2 | Used for RSS / working-set measurement |
| timm, pycocotools, ultralytics, sam2, segmentation-models-pytorch, onnxruntime | **not installed** | Needed only for later tasks |

**Reproducibility risks**
1. **Everything lives in the user site-packages,** with no virtual environment or lock file. `python -I` (isolated mode) can't import them, so CORE scripts and tests must be run **without** `-I`.
2. Python 3.14 is very recent. CUDA wheels for it exist (§4), but wheel coverage for `pycocotools`, `sam2` and `segmentation-models-pytorch` is unverified.
3. The default interpreter is shared with other work on this machine. Upgrades elsewhere could change CORE results silently.

---

## 3. CPU measurements (random-weight DINOv2 ViT-S/14)

The configuration is hidden 384, 12 layers, 6 heads, patch 14, so 22,056,576 parameters, matching the published ViT-S/14 size class. Weights are random, so **only time and memory mean anything.** Measured with 6 torch threads, median of 3 after one warm-up:

| Input | Patch grid | Tokens | Time per image (run 1 / run 2) | fp32 patch features per image |
|---|---|---|---|---|
| 224 × 224 | 16 × 16 | 257 | 0.25 / 0.18 s | 0.39 MB |
| 448 × 448 | 32 × 32 | 1,025 | 1.01 / 0.80 s | 1.57 MB |
| 518 × 518 | 37 × 37 | 1,370 | 1.18 / 0.94 s | 2.10 MB |
| 392 × 518 (non-square, E2 layout) | 28 × 37 | **1,037 = 37 × 28 + 1** ✅ | not timed | 1.59 MB |

Timings vary by about 20% between runs (laptop CPU, background load), so treat them as order-of-magnitude. Process peak working set: about 605 MiB. A 1 × 1 linear head (384 → 9) forward/backward on a batch of 4 × 37 × 37 features runs with a finite loss.

**Implication for E2 (CDW-Seg, 430 images):** one feature-extraction pass at 518 px long side takes roughly 6–9 minutes on CPU, and a feature cache is about 0.7–0.9 GB (fp32). Training a linear head on cached features is light. **E2 does not need the GPU.**

---

## 4. GPU and precision

### 4.1 What could not be verified

- GPU tensor operations, forward/backward, peak VRAM, cuDNN, and whether the wheel contains `sm_75` kernels. All of these need a CUDA build of PyTorch.
- FP16 vs FP32 numerical parity on the GTX 1650. The checks are **written but have never executed on a GPU**; they run automatically once CUDA is available. They cover:
  - **raw FP16 numerics** with explicit `.half()` casts (matmul, conv2d, large-logit softmax, large-value layer norm, large sum). Autocast is deliberately *not* used for these, because it keeps softmax and layer norm in FP32 and would report a false pass;
  - a separate **end-to-end autocast** check on a tiny conv + softmax network;
  - max absolute difference, relative L2, NaN/Inf and peak memory for each.
- The same function ran once **on CPU** to prove the code path works. All raw FP16 ops computed in `float16` with finite outputs. CPU autocast uses bfloat16. **This is not evidence about the GTX 1650** and is not used for the FP16 decision.

### 4.2 CUDA wheels exist (read-only index check)

`download.pytorch.org` lists Windows `win_amd64` CUDA wheels for **cp312, cp313 and cp314** on `cu126`, `cu130` and `cu132` (torch 2.13.x–2.14.1; 2.15.0 on `cu132`). The installed driver reports CUDA UMD 13.5, which should be able to run cu12.6 and cu13.x builds [A]. **Whether a given build includes `sm_75` must be confirmed with `torch.cuda.get_arch_list()` after installation.** It is not asserted here.

### 4.3 FP16 decision

| Option | Decision |
|---|---|
| Accept for later experiments | ❌ No evidence yet |
| Use only experimentally | Only after the parity check runs on the GTX 1650 and passes the protocol tolerance (`BASELINE_BENCHMARK_PROTOCOL.md` §7.1) |
| **Avoid in the initial benchmark** | ✅ **Yes.** Untested on the target GPU. E2 runs on CPU in FP32 anyway |

The CPU code-path run in §4.1 says nothing about the GTX 1650. The default precision configuration is unchanged: FP32.

---

## 5. Constraints identified

| Constraint | Effect |
|---|---|
| CPU-only PyTorch | Blocks every GPU experiment (E3 GPU timing, E4 fine-tuning). Doesn't block E2 |
| 4 GB VRAM, about 3.3 GB free with the desktop running | Matches protocol §7.3: small-model inference and small fine-tuning only, once CUDA works |
| No tensor cores (TU117) | Little expected FP16 speed-up; FP32 default stays |
| User-site packages, no lock file | Reproducibility risk; recommend a dedicated venv |
| Missing `pycocotools`, `timm`, `sam2`, `ultralytics`, `rfdetr`, `segmentation-models-pytorch` | Needed for E3/E4, not E2 |
| No pretrained weights present | E2 needs DINOv2-S weights (`facebook/dinov2-small`, Apache-2.0); downloading them needs approval |

**Local fine-tuning:** small models (YOLO26-n/s, small SMP models, linear probes) should fit on the GTX 1650 *once a CUDA build is installed* [A]. Grounding DINO / SAM 2 fine-tuning, larger variants and multi-seed sweeps need a different GPU (protocol §7.3).

---

## 6. Readiness for the first experiment (E2: CDW-Seg semantic segmentation and composition)

| Requirement | Status |
|---|---|
| Data: CDW-Seg v1 manifest, split `cdw-seg-v1-inferred-groups-v0`, mapping `cdw-seg-v1.yaml` | ✅ present (unchanged) |
| Evaluation harness (metrics, composition, ignore/unmapped handling) | ✅ implemented and tested |
| No-learning baselines (majority class, training-average composition), train-only | ✅ implemented and tested, including leakage guards |
| Preprocessing and feature-to-mask alignment documented | ✅ [`EVALUATION_HARNESS.md`](EVALUATION_HARNESS.md) §5 |
| Compute for frozen DINOv2-S | ✅ CPU feasible (measured with random weights) |
| DINOv2-S pretrained weights | ⛔ **not present; download needs approval** |
| E2 runner (feature extraction, linear-head training, run records) | ⏳ not implemented (out of scope for this task) |
| GPU | Not required for E2 |

**Verdict:** E2 is **technically ready to implement on CPU**. It can be *executed* once (1) downloading the DINOv2-S weights is approved and (2) the E2 runner is written to the alignment specification. The no-learning baselines can run as soon as a small runner reads the CDW-Seg masks. They need no weights.

---

## 7. Manual intervention needed (not done here)

1. **To verify the GPU,** create a **dedicated virtual environment**. Recommended: the clean Python 3.12 install, leaving the 3.14 user site alone. Install a CUDA build of PyTorch there (e.g. from the `cu126` index), then run `python scripts/ai/preflight.py` in that environment. The GPU and FP16 sections run automatically. Confirm `sm_75` appears in `arch_list`.
2. **Approve downloading DINOv2 ViT-S/14 weights** (`facebook/dinov2-small`, Apache-2.0) for E2, and record their SHA-256.
3. Decide whether CORE ML work standardises on that venv and a pinned lock file (recommended before E3/E4).

## 8. How to rerun

```bash
CORE_DATA_ROOT=C:\core-data python scripts/ai/preflight.py            # do not use -I
python scripts/ai/preflight.py --no-dinov2                             # skip the CPU timing
# The script refuses to run if CORE_DATA_ROOT is unset and no --out is given.
```
