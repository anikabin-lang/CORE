# scripts/ai/

**Owner:** AI and data workstream (Anika)

| Script | Purpose |
|---|---|
| `preflight.py` | Read-only environment and GPU preflight. See [`ENVIRONMENT_PREFLIGHT.md`](../../docs/03-ai-and-data/ENVIRONMENT_PREFLIGHT.md) |
| `run_e2.py` | Experiment runner CLI (E2/E3/E4): `fetch-weights`, `verify-weights`, `smoke`, `dry-run`, `run [--seed N] [--experiment E3 --long-side 588 --cache-name e3] [--class-weighting inv_sqrt_freq]`. See [`E2_EXPERIMENT.md`](../../docs/03-ai-and-data/E2_EXPERIMENT.md) |
| `run_e2_diag.py` | Validation re-inference with an exact reproduction gate, group bootstrap (`analyse`), paired cross-experiment comparison (`compare`) |
| `summarise_e2.py` | Three-seed aggregate with comparability checks (`--experiment`) |
| `decide_experiment.py` | Applies the preregistered E3/E4 decision rules mechanically |
| `measure_e3_cost.py` | Synthetic-input cost measurement for resolution options |
| `predict_materials.py` | **Inference CLI** for the packaged model (single image or folder) |
| `validate_inference_package.py` | End-to-end package validation on copied validation images and synthetic images |
| `run_field_inference.py` | Blind inference of the frozen package on `locked_eval` field images from a dataset-freeze record (never opens annotations; no ROI). See [`FIELD_VALIDATION_PROTOCOL.md`](../../docs/03-ai-and-data/FIELD_VALIDATION_PROTOCOL.md) §11 |

All require `CORE_DATA_ROOT` outside the repository and must be run **without** `python -I`, because packages live in the user site-packages. Scripts must stay portable (Python, or POSIX shell).

## Frozen CDW-Seg snapshot (D-044)
| Script | Purpose |
|---|---|
| `build_cdw_snapshot.py` | `audit`, `freeze`, `verify` the train/val snapshot |
| `inspect_sample.py` | Image, mask, overlay and class-pixel distribution for one sample |
| `smoke_snapshot.py` | Loader equivalence with E2 and a batch-1 forward/backward step (CPU or CUDA) |
| `train_on_snapshot.py` | `check`, or `run` the unchanged E2 configuration from the snapshot |

Commands: [`CORE_TRAINING_LAUNCH_INSTRUCTIONS.md`](../../docs/03-ai-and-data/CORE_TRAINING_LAUNCH_INSTRUCTIONS.md).

## Grouped cross-validation

| Script | Purpose |
|---|---|
| `run_grouped_cv.py` | `folds`, `bundle`, `run`: grouped 5-fold of the E2 configuration on the snapshot |
| `analyse_grouped_cv.py` | Pooled metrics and diagnostics for one run (needs SciPy) |

Protocol: [`GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1.md`](../../docs/03-ai-and-data/GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1.md).

## E5 head comparison

| Script | Purpose |
|---|---|
| `run_e5.py` | `bundle`, `gate`, `all`, `unit`: three arms and three seeds on the grouped folds, reusing the grouped-CV feature cache |
| `decide_e5.py` | Preregistered metrics, paired group bootstrap and the eight adoption criteria |

Preregistration: [`E5_NONLINEAR_HEAD_EXPERIMENT_v0.1.md`](../../docs/03-ai-and-data/E5_NONLINEAR_HEAD_EXPERIMENT_v0.1.md).
