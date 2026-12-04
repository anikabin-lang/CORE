# Training launch instructions: CDW-Seg segmentation v1.0

Run from the repository root, in the **global Python 3.14 environment E2 used** (torch 2.14.0+cpu). The runner refuses a different torch, transformers, NumPy or Pillow version.

```bat
set CORE_DATA_ROOT=C:\core-data
```

## 1. Check (trains nothing)
```bat
python scripts\ai\build_cdw_snapshot.py verify
python scripts\ai\run_e2.py verify-weights
python scripts\ai\train_on_snapshot.py check --snapshot-id core-cdw-seg-v1.0-97fac8e5448ccca4
python scripts\ai\smoke_snapshot.py --device cpu
```

## 2. Launch the next training run (**needs approval first**)
```bat
python scripts\ai\train_on_snapshot.py run --snapshot-id core-cdw-seg-v1.0-97fac8e5448ccca4 --seed 123
```
This is the E2 configuration unchanged (frozen DINOv2-S, 518 px, unweighted loss, 30 epochs), reading only the snapshot. It is a **reproduction on frozen data**, not a new experiment.

- Records go to `runs\e2-reproduction-v1.0\<run id>\`. Earlier runs and `v0.1-e2-s123` are not touched.
- Seeds: 42, 123, 2026.
- The original seed-123 run took about 23 minutes with cached features.
- **Check to make afterwards:** the original seed-123 head SHA-256 starts `8ecdf94e7ab1f42f`, selected epoch 30, score 0.4384. **Tested on 2026-12-04:** bit-identical ([report](CORE_E2_REPRODUCTION_REPORT_v1.0.md)).

## Inspect a sample
```bat
python scripts\ai\inspect_sample.py --split val --index 0 --out C:\core-data\work\inspect
```

## GPU (checks only; not a training route)
```bat
C:\core-data\envs\train-cu126\Scripts\python.exe scripts\ai\smoke_snapshot.py --device cuda
```
The E2 runner cannot train on the GPU yet ([freeze report](CORE_DATASET_FREEZE_REPORT_v1.0.md#gpu-readiness)).

## Rules
- Never edit the snapshot. A data change means a new version (D-044).
- There is no test split in the snapshot, and no option to add one.
- Web images are not part of this snapshot.
