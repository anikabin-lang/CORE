# ml/

**Owner:** AI and data workstream (Anika) · **Status:** Phase 0B (AI): evaluation harness, the E2 runner and grouped cross-validation; research models trained on public CDW-Seg data only (no field or production model)

| Path | Contents |
|---|---|
| `evaluation/` | Semantic-segmentation and visible-area composition metrics plus no-learning baselines (numpy only). See [`docs/03-ai-and-data/EVALUATION_HARNESS.md`](../docs/03-ai-and-data/EVALUATION_HARNESS.md) |
| `experiments/` | Experiment runners. E2: frozen DINOv2-S + linear head ([`E2_EXPERIMENT.md`](../docs/03-ai-and-data/E2_EXPERIMENT.md)), test-split guard, feature cache, run records, pinned weights |
| `segdata/` | Frozen CDW-Seg snapshot: train/val-only builder and audit, checksum-verifying loader ([launch instructions](../docs/03-ai-and-data/CORE_TRAINING_LAUNCH_INSTRUCTIONS.md)) |
| `experiments/grouped_cv.py` | Grouped cross-validation of E2 ([report](../docs/03-ai-and-data/CORE_GROUPED_CV_E2_REPORT_v0.1.md)). Its analysis script also needs SciPy (used: 1.18.1) |
| `experiments/e5.py`, `experiments/e5_decision.py` | E5 head comparison and its preregistered decision rule ([report](../docs/03-ai-and-data/CORE_E5_COMPARISON_REPORT_v0.1.md): rejected) |
| `inference/` | Packaged-model inference: predictor (masks, overlays, uncalibrated confidence, JSON), rendering, package builder. See the [model card](../docs/03-ai-and-data/CORE_MATERIAL_SEGMENTATION_MODEL_CARD.md) |
| `model/` | The model package the service loads by default: `head.safetensors` (14,012 bytes), `model.json`, `SHA256SUMS` |
| `tests/` | Synthetic unit tests: `python -m unittest discover -s ml/tests -v` (run without `-I`; set `CORE_DATA_ROOT` to include the real-checkpoint smoke test) |

Planned: model code, training and evaluation runners, and the inference service. The inference service must implement [`contracts/inference/`](../contracts/). The trained linear head of the model the application uses (14 KB) is committed in [`model/`](model/core-seg-e2-seed123-repro-v1.0/), byte for byte (`.gitattributes` marks it `-text`) with its `model.json` and `SHA256SUMS`. The frozen DINOv2-S backbone (88 MB) is not: `python -m serving` fetches it from its pinned revision into `$CORE_DATA_ROOT` and checks its SHA-256. Caches, run outputs and every other weights file are never committed (see `.gitignore`).

## Local inference service

`serving/` is the contract service the application calls (`python -m serving`). See [`docs/03-ai-and-data/INFERENCE_SERVICE.md`](../docs/03-ai-and-data/INFERENCE_SERVICE.md).
