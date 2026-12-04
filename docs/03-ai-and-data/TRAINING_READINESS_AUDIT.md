# Training Readiness Audit (web dataset and E2 baseline)

**Date:** 2026-12-04 · **Owner:** AI and data (Anika) · **Decision:** D-043 (Proposed)
**Result: 0 images are eligible for training, for any task. No model was trained.**

Per-image results list image ids, so they stay outside Git in `C:\core-data\runs\overnight\readiness-v03\readiness_run1.json`.

## 1. Web dataset, reconciled from the files

| Item | Count |
|---|---|
| Downloaded records | 439 |
| Outside the review pool: legal-review category | 30 |
| Outside the review pool: individual licence conflict | 2 |
| Human-review pool | 407 |
| Pool images with an open provenance flag | 24 (8 + 8 public-domain-mark, 6 social-media re-upload, 1 own-work, 1 sensitive release) |
| Flag clearances recorded | 0 |
| Human decisions in `human_review.csv` | 0 of 407 (file unchanged, blank) |
| Human-approved images / approved pools | 0 / none |
| Segmentation masks, verified labels, split files | none |

AI screening (kept in `ai-screening/`, never an approval):

| AI decision | Count |
|---|---|
| Accept | 79 (33 polygon candidates, 46 image-level only; all 79 marked image-level suitable) |
| Component candidates | 0 |
| Reject | 320 |
| Unsure | 7 |
| Pending | 1 |

Source records, manifests and triage (442 files) still match `source_hashes.json`, and `human_review.py check` passes.

### Why 79 accepts but 78 "passing"
One accepted polygon candidate carries the open flag `pd_mark_statement_from_collection`. `approve` holds a flagged image until a clearance row exists, so 79 − 1 = 78.

78 was **hypothetical**: what would pass if a person adopted every AI accept as their own decision. It was never an approval; the approved count is 0.

It also exposed a gap: the AI file met every format rule, so `approve` would have accepted it. **Fixed:** `approve` now refuses rows with a `rev-AI…` reviewer or the AI screening note, and refuses clearances signed `rev-AI…`. The v0.2 screening report's approval steps are therefore incomplete: `relevance_notes` must be rewritten too.

## 2. The gate

```
set CORE_DATA_ROOT=C:\core-data
python datasets/tools/web_acquisition/training_readiness.py [--out <new file outside Git>] [--require segmentation|classification|component_detection]
```
Read-only. `--require` exits 1 unless the task has eligible images in both train and val. Unreadable input exits 2.

### Requirements

| Requirement | Segmentation | Classification | Component |
|---|---|---|---|
| Known record; original present, decodes, SHA-256 matches | ✔ | ✔ | ✔ |
| Eligible licence category, not excluded or quarantined | ✔ | ✔ | ✔ |
| `accept` in the **newest** approved pool written by `approve` | ✔ | ✔ | ✔ |
| Matching suitability flag | polygon | image-level | component |
| Provenance flags cleared by a person | ✔ | ✔ | ✔ |
| Source-page licence check and privacy decision | ✔ | ✔ | ✔ |
| Recorded source group; one train/val assignment; no leakage | ✔ | ✔ | ✔ |
| Verified annotation of that task's own kind | mask | labels | boxes |
| Component taxonomy | — | — | **not defined, so always held** |

**Whole-dataset refusal (everything becomes 0):** AI decisions in the approved pool; a pool without its approval report or built from a screening file; a training input naming an unknown id; a wrong CSV header; missing or unchecked `duplicates.json`.

**Leakage:** images linked by source group, similarity group, hash near-pair or identical SHA-256 must share a side. If any are split across train and val, all linked images are held. `test` is not an allowed split.

**Unknown labels:** `mixed` and `unknown` are never image labels. In a mask they may mark regions, but a mask needs at least one verified material pixel.

### Input formats (all under `web-acquisition/v0.1/training/`; none exist yet)
A person creates these. The tool never writes them.

| File | Columns or fields |
|---|---|
| `image_clearances.csv` | `image_id, sha256, licence_id_seen, people_or_plates (none\|present), privacy_decision (use needed if present), checked_by, checked_utc` |
| `image_labels.csv` | `image_id, sha256, materials (ids joined with +), labels_complete (yes), verified_by, verified_utc` |
| `splits.csv` | `image_id, split (train\|val)` |
| `annotations/<image_id>.json` (`web-segmentation-0.1`, proposed) | `schema, image_id, image_sha256, class_table (mask-classes-0.1), taxonomy_version (candidates-0.1), mask_file, mask_sha256, annotator, reviewer (a different person), verified_utc` |
| mask PNG beside it | 8-bit single channel; same size as the EXIF-oriented original; values from `make_masks.MASK_CLASSES`; 0 = unannotated |
| `components/<image_id>.json` (`web-components-0.1`, placeholder) | `schema, image_id, image_sha256, boxes[x0,y0,x1,y1]` |

Pseudonyms are `rev-XX` (`ann-XX` also for annotators). Timestamps are ISO 8601 with a time zone.

### Limits
- It cannot prove a person looked at anything. A deliberately rewritten AI row would pass.
- It protects only training code that takes its image list from the gate. **No web training loader exists.**
- People or plates are caught from approval notes or the clearance row, not from pixels.
- The image library warns of truncated metadata (EXIF) in at least one original. It still decodes, but its stored orientation may be unreadable; check mask sizes for such files.
- Source groups were inferred at acquisition (uploader and title series) and are incomplete.
- No tool exports web images to an annotation platform or imports masks back. The field pipeline cannot be used.

## 3. Current gate result

439 records evaluated, 0 human-approved rows, 0 dataset problems. Two runs gave identical output.

| Task | Eligible train / val |
|---|---|
| Segmentation | 0 / 0 |
| Classification | 0 / 0 |
| Component detection | 0 / 0 |

Reasons overlap, so they do not sum to 439.

| Reason | Records |
|---|---|
| No human approval; not approved for the task; no split; no source-page check; no privacy decision | 439 each |
| No mask (segmentation) / no verified labels (classification) / no component annotation | 439 each |
| Component taxonomy not defined (component) | 439 |
| No source group (the 32 images outside the pool) | 32 |
| Quarantined or licence not eligible | 30 |
| Unresolved provenance flag | 24 |
| Excluded licence conflict | 2 |

## 4. E2 baseline integrity (`v0.1-e2-s123`)

Read-only audit. **The baseline is unchanged: not retrained, E3 and E4 not adopted.**

| Check | Result |
|---|---|
| `CURRENT.json` | `v0.1-e2-s123` |
| `SHA256SUMS` (head, `model.json`) | match |
| Packaged head = `head_selected` of seed 123 run `e2-…ebcbb5aa` | match |
| DINOv2-S checkpoint (revision `ed25f3a3…`) | matches `model.json` |
| Hashed run artefacts, all three E2 runs (6 each) | match |
| Seed / selected epoch / taxonomy / dataset / split | 123 / 30 / `candidates-0.1` / CDW-Seg v1 / `cdw-seg-v1-inferred-groups-v0`, train and val only |
| Input hashes (dataset file, manifest, split, mapping) | unchanged |
| Code hashes (12 files) | **drift in `ml/experiments/e2.py` and `scripts/ai/run_e2.py`** |
| Material mIoU recomputed from stored confusion matrices | 0.3857 / 0.3754 / 0.3695, equal to the stored values and `E2_RESULTS.md` |
| Seed mean and 95% CI | 0.377 [0.244, 0.515], equal to the E2.1 report |
| E2.1 reproduction gate | recorded as passed (65 images) |

**Findings**
1. **E2 code drift.** The current versions of the two files are the ones E3 and E4 recorded. The exact E2 versions were not found, and re-running E2 with today's code was not tested.
2. **The experiment code is not in Git.** `ml/` code and tests are untracked, so no commit holds the version that produced E2. This is the largest reproducibility risk.
3. **Test split.** All runs record `test_split_accessed: false` and 0 rejections. The access log `runs/e2/test_access.jsonl` does not exist; it is only created when there is an event, so its absence fits but proves nothing.
4. **This audit** opened no CDW-Seg or CODD data file. It hashed the repository manifest and split files, which list test ids. Train/val image checksums were not re-verified.
5. Results remain validation-only on 65 images. Nothing here is test, field or commercial evidence.

## 5. Hardware and environment

| Item | Observed 2026-12-04 |
|---|---|
| GPU | GTX 1650, 4096 MiB (3647 MiB free; browser and chat apps hold some), compute capability 7.5 |
| Driver / CUDA (driver side) | 621.24 / 13.5 |
| Python 3.14.2 | torch 2.14.0, torchvision 0.29.0 (ops work), numpy 2.5.3, transformers 5.17.0; **`torch.version.cuda = None`, CUDA unavailable** |
| Python 3.13.14 / 3.12.10 | no torch |
| conda / virtual environments | none found (searched `C:\core-data` and the home folder to depth 3) |
| RAM | 15.3 GB total, 4.2 GB free |
| Disk C: | 59.9 GB free |
| CUDA smoke test | **not run**: no CUDA-capable environment exists |

**The GTX 1650 cannot be used today, for two separate reasons:**
1. the only PyTorch is a CPU build;
2. the experiment and inference code never moves a model or tensor to a GPU (the predictor records `device: cpu`). A CUDA install alone would change nothing, and `ml/experiments/e2.py` would then **record the GPU name while computing on the CPU**. Fix that before any CUDA run.

**Recommended isolated setup (not performed; needs your approval to download):**
1. `py -3.12 -m venv C:\core-data\envs\core-ml-cuda` (the benchmark protocol's E0 asks for 3.11 or 3.12).
2. Install a CUDA build of torch and matching torchvision into that venv only, from the official PyTorch index. [`ENVIRONMENT_PREFLIGHT.md`](ENVIRONMENT_PREFLIGHT.md) §4 lists `cu126`; that listing was not re-checked.
3. Require `torch.cuda.is_available()` and `sm_75` in `torch.cuda.get_arch_list()`, then run `scripts/ai/preflight.py`.
4. Pin versions in a lock file. Leave the existing Python installs alone.

## 6. Blockers to the first web-data training run
1. No human review: 0 approvals.
2. No source-page licence checks or privacy decisions; 24 flags open; legal questions in the licence register unresolved.
3. No masks or verified labels, and no web annotation route.
4. No split definition and no web training loader.
5. No preregistered protocol for training on web data.
6. No GPU environment, and no device handling in the code.
7. Component detection has no taxonomy.

## 7. Next legitimate experiment
**No training experiment can legitimately start now.**

- **Without new data:** the benchmark protocol (§12) plans zero-shot baselines on CDW-Seg/CODD **validation** images (listed there as "E3", a number later reused for the resolution ablation). I found no results for them. It is inference only, but needs model downloads with licence checks, and its feasibility on this machine is unmeasured.
- **The most useful one:** the preregistered blind evaluation of the frozen model in [`FIELD_VALIDATION_PROTOCOL.md`](FIELD_VALIDATION_PROTOCOL.md). It needs permissions and field photographs first.
- **Web-data training:** needs blockers 1–6 cleared and its own preregistration.

## Update, 2026-12-04: user adoption (D-045)
The sections above describe the state before promotion. See [`CORE_WEB_DATASET_PROMOTION_REPORT_v0.3.md`](CORE_WEB_DATASET_PROMOTION_REPORT_v0.3.md).

| Gate result on real data | Value |
|---|---|
| Human-approved rows | 0 |
| User-adopted rows | 75 (32 segmentation, 43 classification) |
| Eligible: segmentation / classification / component | **0 / 0 / 0** |
| Dataset problems | none |

- **Change to the gate:** a verified adoption record now satisfies the visual-approval requirement only. Every other requirement in section 2 is unchanged.
- **New optional input:** `training/adoption_revocations.csv` (`image_id,revoked_by,revoked_utc,reason`).
- Visual sequences recorded at screening now count as leakage links.
