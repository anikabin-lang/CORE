# E4 Results: Class-Weighted Loss (inverse-sqrt frequency, 518 px), CDW-Seg v1, validation only

**Owner:** AI and data workstream · **Executed:** 2026-12-03 (00:13–01:22 UTC) · **Protocol:** [`E3_RESOLUTION_ABLATION_PROTOCOL.md`](E3_RESOLUTION_ABLATION_PROTOCOL.md) §7, preregistered 22:57 UTC on 2026-12-02, before any E3 or E4 training
**Decision: E4 NOT adopted. E2 (unweighted, 518 px) is retained.** E4 failed preregistered criterion 5: gypsum plasterboard IoU fell by 0.147 (tolerance 0.05). It passed every other criterion.

> All numbers are **validation** results (65 images; 61 with composition). The test split was never accessed. Composition values are visible-area fractions, not mass.

## 1. Trigger and what changed

- **Trigger (protocol §7):** E2 seed-mean concrete recall was 0.454 (< 0.60) and rigid-plastic IoU was 0.192 (< 0.30). Both conditions fired; one was enough.
- **The only change:** cross-entropy class weights `w_c = f_c^-0.5`. The weights are normalised so that `Σ f_c·w_c = 1`, then capped at 5.0. `f_c` is the training patch-target frequency. Zero-frequency classes would get 0; none occurred.
- **Everything else matched E2:** 518 px, the same E2 feature cache (366/366 hits, 0 misses per seed), checkpoint, hyperparameters, seeds 42 / 123 / 2026, selection rule and evaluation code.
- **Code freeze:** the code hashes for all three runs equal the preregistered freeze snapshot (`code_freeze_E3E4.json`, digest `d8f15b3e…`; 15/15 files match).

| Class (training order) | Patch count | Frequency | Weight |
|---|---|---|---|
| skip bin | 52,861 | 0.2616 | 0.706 |
| concrete | 20,601 | 0.1019 | 1.132 |
| soil / fines | 9,739 | 0.0482 | 1.646 |
| timber | 52,634 | 0.2605 | 0.708 |
| rigid plastic | 5,168 | 0.0256 | 2.259 |
| plastic film | 21,517 | 0.1065 | 1.107 |
| ferrous metal | 26,628 | 0.1318 | 0.995 |
| textile | 6,654 | 0.0329 | 1.991 |
| gypsum plasterboard | 6,281 | 0.0311 | 2.050 |

The cap was never reached: the weights before and after the cap are identical. The weights are recorded in each `run.json` under `class_weights`.

## 2. Runs

| Seed | Run ID | Selected epoch | Selection score | Material mIoU (8) | mDice | TVD | MAE |
|---|---|---|---|---|---|---|---|
| 42 | `e4-20261203T001338Z-c16f1496` | 15 | 0.451 | 0.376 | 0.520 | 0.302 | 0.067 |
| 123 | `e4-20261203T003320Z-ec5edc2a` | 30 | 0.445 | 0.362 | 0.503 | 0.313 | 0.069 |
| 2026 | `e4-20261203T005257Z-6b8b8b89` | 25 | 0.434 | 0.364 | 0.509 | 0.316 | 0.070 |
| **Mean ± SD** | | | **0.443 ± 0.009** | **0.367 ± 0.008** | 0.511 ± 0.009 | **0.310 ± 0.008** | 0.069 ± 0.002 |
| E2 (reference) | | | 0.432 ± 0.009 | 0.377 ± 0.008 | 0.518 ± 0.009 | 0.327 ± 0.006 | 0.073 ± 0.001 |

**E4 group-bootstrap 95% CIs** (seed mean, 10,000 replicates, 23 groups):

| Metric | Point | 95% CI |
|---|---|---|
| Material mIoU | 0.367 | [0.237, 0.511] |
| Selection-set mIoU | 0.443 | [0.287, 0.614] |
| Material-only pixel accuracy | 0.645 | [0.498, 0.836] |
| TVD | 0.310 | [0.168, 0.460] |
| Paired TVD against the training-average baseline | −0.350 | [−0.492, −0.211] |

The E4 reproduction gate **passed exactly** (`runs/e4/diagnostics/e21-20261203T011254Z/`).

## 3. Paired comparison E4 − E2 (seed mean; same group resamples; 10,000 replicates)

| Metric | E2 | E4 | Difference | 95% CI | Share of replicates ≥ 0 |
|---|---|---|---|---|---|
| Selection-set mIoU | 0.432 | 0.443 | **+0.011** | [−0.015, +0.021] | 0.91 |
| Material mIoU (8) | 0.377 | 0.367 | −0.010 | [−0.030, +0.012] | 0.26 |
| Material Dice (8) | 0.518 | 0.511 | −0.008 | [−0.027, +0.015] | 0.29 |
| Rigid-plastic IoU | 0.192 | 0.270 | **+0.078** | [−0.063, +0.100] | 0.91 |
| Concrete IoU | 0.445 | 0.446 | +0.001 | [−0.028, +0.007] | 0.52 |
| Ferrous-metal IoU | 0.387 | 0.389 | +0.002 | [−0.068, +0.008] | 0.48 |
| Timber IoU | 0.523 | 0.529 | +0.006 | [−0.011, +0.041] | 0.77 |
| Composition TVD (lower is better) | 0.327 | 0.310 | **−0.017** | [−0.032, +0.003] | 0.05 |

**Seed-paired selection differences:** +0.015 (seed 42), +0.006 (seed 123), +0.012 (seed 2026). All three improved.

### Per class (seed mean, E2 → E4)

| Class | IoU | Precision | Recall | Validation pixels |
|---|---|---|---|---|
| concrete | 0.445 → 0.446 | 0.957 → 0.947 | 0.454 → 0.458 | 29.3 M |
| rigid plastic | 0.192 → **0.270** | 0.780 → 0.660 | 0.203 → **0.314** | 24.7 M |
| **gypsum plasterboard** | 0.422 → **0.275** | 0.613 → **0.337** | 0.579 → 0.603 | 1.2 M (**3 groups**) |
| textile | 0.495 → 0.490 | 0.763 → 0.681 | 0.587 → 0.639 | 20.8 M |
| plastic film | 0.551 → 0.536 | 0.620 → 0.607 | 0.832 → 0.822 | 19.9 M |
| ferrous metal | 0.387 → 0.389 | 0.439 → 0.447 | 0.767 → 0.752 | 20.4 M |
| timber | 0.523 → 0.529 | 0.564 → 0.588 | 0.880 → 0.842 | 41.2 M |
| soil / fines | 0.000 → 0.004 | — | 0.000 → 0.009 | 0.07 M |
| skip bin | 0.899 → 0.896 | 0.962 → 0.968 | 0.933 → 0.923 | 231 M |

**Plasterboard IoU per E4 seed:** 0.299 / 0.228 / 0.298. The 2.05× weight makes the head **over-predict plasterboard**: precision falls by about half. In unannotated `CP` regions, the share labelled plasterboard rises from about 0.10 to about 0.17 (descriptive only).

## 4. Preregistered decision (applied mechanically by `scripts/ai/decide_experiment.py`)

| # | Criterion | Value | Pass |
|---|---|---|---|
| 1 | Selection gain ≥ +0.010 | +0.0112 | ✅ |
| 2 | ≥ 2 of 3 seed pairs improve | 3 of 3 | ✅ |
| 3 | All-8 mIoU drop ≤ 0.010 | −0.0095 | ✅ (margin 0.0005) |
| 4 | TVD worsening ≤ 0.010 | −0.017 (improved) | ✅ |
| 5 | No material class with ≥ 1 M validation pixels loses > 0.05 IoU | **plasterboard −0.147** | ❌ |
| 6 | Peak working set ≤ 4 GB | 2.63 GB | ✅ |
| 7 | Concrete recall or rigid-plastic IoU gains ≥ 0.05 | rigid-plastic IoU +0.078 (concrete recall +0.003) | ✅ |
| 8 | Timber IoU drop ≤ 0.05 | +0.006 | ✅ |

**Decision file:** `runs/e4/diagnostics/e21-20261203T011254Z/decision-E4-20261203T012202Z.json`.

Protocol §8 makes E2 the default unless an alternative passes every criterion. E3 and E4 both failed, so **`v0.1-e2-s123` remains the selected model**. No combined arm was run, as preregistered.

## 5. Interpretation (not a re-litigation of the decision)

- **Rigid plastic (target):** weighting moved the rigid-plastic operating point toward recall: recall +0.11, precision −0.12, net IoU +0.078. The paired CI includes 0, because only a few groups contain rigid plastic.
- **Concrete (target):** essentially unchanged, recall +0.003. Concrete → timber confusion **isn't a class-imbalance problem**: concrete is already the third most frequent training class. Together with E3, this points to a feature or appearance limitation of the frozen backbone with a linear head.
- **Composition:** E4 gave the largest composition improvement seen so far, TVD −0.017. 95% of replicates favour E4, but the CI still just includes 0.
- **The failing class is the least reliable one:** plasterboard has 1.2 M validation pixels in **3 groups**, just over the 1 M threshold. The rule was fixed in advance and is applied as written. A reasonable later study could treat plasterboard differently (for example, cap its weight or exclude it from weighting), but that needs a **new preregistration**, and it must not be tuned on this validation result alone.
- **Seed spread:** about the same as E2 (selection SD 0.009).

## 6. Cost (measured, CPU)

| | E2 (518) | E4 (518, weighted) |
|---|---|---|
| Feature extraction or cache load | 408 s (first seed, cold) | about 51 s (E2 cache, warm) |
| Head training (excluding validation) | 33 s | about 21 s |
| Validation passes (6×) | about 963 s | about 838 s |
| Total per seed | about 1,400 s | about 1,170 s |
| Peak working set | 2.28–2.37 GB | 2.63 GB |

Inference cost is identical to E2: the same backbone, a head of the same shape, and no runtime change.

## 7. Execution notes

- **Execution:** all three seeds ran sequentially in one background controller and exited 0. No interruption or restart.
- **Test isolation:** every record states `test_split_accessed: false`, and `runs/e4/test_access.jsonl` doesn't exist.
- **Artefacts** (outside Git, under `C:\core-data\runs\e4\`): run folders, `aggregate-20261203T011239Z.json`, `diagnostics/e21-20261203T011254Z/` (`per_image.jsonl`, `reproduction_gate.json`, `report.json`, `compare-vs-ref-20261203T012156Z.json`, decision file) and `logs/`.
