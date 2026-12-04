# E5: non-linear segmentation head, preregistration v0.1

Written and frozen **before** any E5 training. This file, the code and the decision script are hashed into
`$CORE_DATA_ROOT/runs/e5-nonlinear-head-v0.1/source-bundle/`; the runner refuses to start if any of them changes.
Results are reported separately in `CORE_E5_COMPARISON_REPORT_v0.1.md`.

This is an approved research experiment. **No outcome adopts a model automatically.**

## 1. Hypothesis

A non-linear segmentation head may improve separation between visually similar construction materials,
particularly rigid plastic against ferrous metal and textile against plastic film, while retaining the frozen
DINOv2 representation.

Motivation (grouped CV v0.1): rigid-plastic IoU 0.188; its patch recall is 0.667 on training patches and 0.335 on
held-out patches under the linear head, and the training loss was still falling at epoch 30.

## 2. Data

| Item | Value |
|---|---|
| Snapshot | `core-cdw-seg-v1.0-97fac8e5448ccca4` at `$CORE_DATA_ROOT/datasets/CORE_CDW_SEGMENTATION_v1.0/`, unchanged |
| Images | 366 development images (301 historical train + 65 historical val), 51 inferred groups |
| Folds | `runs/grouped-cv-e2-v0.1/folds.json`, SHA-256 `104d9e940f7fa0ae1d12d6116d8367cb5d7b9acd4bc3aece5a3f7165388b88d0`; held-out sizes 102, 80, 62, 61, 61. Identical for every arm and seed |
| Features | The grouped-CV run's own DINOv2 ViT-S/14 cache (`cv-20261204T121102Z-d65daefb/feature-cache`, CPU), read-only. All 366 must be verified hits in an environment equal to that run's; any miss stops the run. Nothing is recomputed |
| Test split | Sealed. Not in the snapshot; under the data root the runner can open only the snapshot, model weights, the grouped-CV run (read only) and its own folder |
| Excluded | Web-acquired images, pseudo-labels, any new data |

## 3. Arms

| Arm | Head | Epochs | Parameters |
|---|---|---|---|
| A (`e2`) | `Conv2d(384, 9, 1)` | 30 | 3,465 |
| B (`e5`) | `Conv2d(384, 256, 1)`, exact GELU, `Conv2d(256, 9, 1)` | 30 | 100,873 |
| C (`control90`) | as A | 90 | 3,465 |

Shared and unchanged from E2: frozen backbone, 518 px long side with its normalisation and padding, patch-target
rule, AdamW (lr 1e-3, betas 0.9/0.999, weight decay 1e-4), unweighted cross-entropy, batches of 8 images,
constant learning rate, torch default initialisation under the run seed, CPU with 6 threads and deterministic
algorithms. No dropout, extra layers, augmentation, class weights or fine-tuning.

**Seeds:** 42, 123 and 2026 for all three arms. The seed sets initialisation and batch order; the shuffle
generator is separate from initialisation, so all arms see the same batch order for a given seed.

**Reuse:** Arm A seed 123 is the grouped-CV run itself, accepted only after the gate in §5. The other 8 arm-seed
combinations (40 fold-runs) are trained: B 123, C 123, A 42, B 42, C 42, A 2026, B 2026, C 2026.

**Evaluation epoch:** the final one (30 or 90). No epoch, setting or seed is chosen from held-out results.

## 4. Implementation

Every arm uses `e2.train_head` and `grouped_cv.run_fold` unmodified. Arm B substitutes only the head class they
construct (`ml/experiments/e5.py`). Each arm-seed runs in its own Python process, so that peak process working
set is attributable to it.

## 5. Gate before training

1. The grouped-CV run is completed, with a training configuration, fold checksum and environment equal to Arm A
   seed 123; each saved head matches its recorded hash; each fold's per-image confusion matrices sum to its result.
2. All five folds are retrained at seed 123 with the linear head through the substitution mechanism. Weights must
   be bit-identical to the saved heads and per-epoch losses identical. This checks the code path; its outputs are
   not used as results.

If the gate fails, nothing is trained.

## 6. Metrics

Per arm and seed, pooled over the 366 out-of-fold predictions (confusion matrices summed, then metrics):
six-material selection mIoU (concrete, timber, rigid plastic, plastic film, ferrous metal, textile);
all-eight-material mIoU; per-class IoU, Dice, precision, recall; pixel accuracy; composition TVD (mean, median,
p90, per image); the same per fold; training-patch and held-out-patch recall.

- **Arm value:** the metric per seed, then the mean of the three seeds. Differences are differences of arm values.
- **Training-patch recall:** class recall over non-ignored patches of the five fold heads' own training sets,
  summed. **Held-out patch recall:** the same over the held-out sets.
- **Material-only patch recall** (descriptive): the same, without true-material patches predicted as the skip
  container in the denominator.
- **Paired group bootstrap:** 10,000 replicates, seed 20261204, resampling the 51 inferred groups with all their
  images. One index matrix for every arm and seed; each arm's replicate metrics are averaged over seeds, then
  differenced. Replicates in which a class set is incomplete are excluded and counted.
  *The intervals describe sensitivity to which groups are in the data. They do not include training or seed
  variation, which is reported separately as the standard deviation over three seeds.*
- **Descriptive only:** folds 2–4; criteria 1 and 3 recomputed on folds 2–4 and without fold 0 or fold 1 (folds 0
  and 1 each hold out a single group); the historical 65-image validation subset. None of these changes a decision
  or introduces tuning.

This differs from `BASELINE_BENCHMARK_PROTOCOL.md` §8 (seeds 0–2; 1,000 replicates on the test partition) as
specified in the E5 brief. No test evaluation takes place.

## 7. Adoption criteria (fixed)

E5 is a **candidate** only if all eight hold. Gains are E5 minus E2, in absolute units.

| # | Criterion |
|---|---|
| 1 | Six-material mIoU gain ≥ 0.010 |
| 2 | ≥ 95% of paired bootstrap replicates have a positive six-material mIoU difference |
| 3 | Rigid-plastic IoU gain ≥ 0.05 |
| 4 | Rigid-plastic training-patch recall gain ≥ 0.10, **and** held-out patch recall gain > 0 |
| 5 | No material class present in ≥ 10 inferred groups loses > 0.03 IoU (soil fines has 9 groups: reported, not guarded) |
| 6 | Mean composition TVD worsens by ≤ 0.010 |
| 7 | E5 six-material mIoU exceeds the 90-epoch control's by ≥ 0.005 |
| 8 | Peak process working set of every E5 run ≤ 4 GB (4,096 MiB) |

The executable form is `ml/experiments/e5_decision.py`, applied by `scripts/ai/decide_e5.py`.

**Fixed interpretations**

- **Under-training:** if the control against E2 passes the analogues of criteria 1, 2, 3, 5 and 6, report evidence
  of under-training and recommend a separately documented longer-training experiment.
- If neither E5 nor the control raises held-out rigid-plastic patch recall, conclude that the frozen representation
  or the available training data may be limiting, and do not add model complexity without further evidence.
- A candidate is still only a candidate: no test evaluation, deployment or adoption follows from this experiment.

## 8. Failure conditions

- Gate failure, a checksum or environment mismatch, or a feature-cache miss: stop; train nothing further.
- A non-finite loss or a crashed fold: that arm-seed is failed and its directory kept. A rerun uses a new directory
  and is disclosed.
- If any of the nine arm-seed results is missing, the decision script does not run and **E5 is not adopted**.
- Any attempt to open a file outside the sealed paths raises an error and stops the run.

## 9. Annotation audit (separate from the experiment)

Comparison panels are prepared for `2022_0224`, `2022_0264`, `2022_0265`, `2022_0269` and `2022_0151`. The
concerns are automated visual impressions, not confirmed errors. Masks, labels, snapshot and experiment inputs
are not modified; adjudication is a future human decision.

## 10. Limits known in advance

Inferred groups are not verified sites; the folds are uneven; one public dataset; the historical validation set
has already influenced E3/E4 judgements; three seeds give a coarse estimate of seed variation. Nothing here
supports a claim of site-independent or production performance.
