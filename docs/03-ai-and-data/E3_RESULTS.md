# E3 Results: Resolution Ablation (588 px vs 518 px), CDW-Seg v1, validation only

**Owner:** AI and data workstream · **Executed:** 2026-12-02/03 (22:57–00:03 UTC) · **Protocol:** [`E3_RESOLUTION_ABLATION_PROTOCOL.md`](E3_RESOLUTION_ABLATION_PROTOCOL.md), preregistered 22:57 UTC before training
**Decision: E3 NOT adopted. E2 (518 px) is retained.**

> All numbers are **validation** results (65 images; 61 with composition). The test split was never accessed. Composition values are visible-area fractions, not mass.

## 1. What changed

Only the preprocessing long side changed, **518 → 588 px**. That gives a 32 × 42 grid instead of 28 × 37 on a 4000 × 3000 image, so each patch covers about 95 instead of about 108 original pixels.

Everything else matched E2: checkpoint, frozen backbone, linear head, hyperparameters, seeds 42 / 123 / 2026, selection rule and evaluation code. Code hashes for all three E3 runs **equal the preregistered freeze snapshot** (digest `d8f15b3e…`). E3 used its own feature cache (`cache/core/e3`; 358 entries, about 0.7 GB).

## 2. Runs

| Seed | Run ID | Selected epoch | Selection score | Material mIoU (8) | mDice | Material pixel acc. | TVD | MAE |
|---|---|---|---|---|---|---|---|---|
| 42 | `e3-20261202T225739Z-e8360019` | 10 | 0.433 | 0.378 | 0.518 | 0.637 | 0.314 | 0.070 |
| 123 | `e3-20261202T232355Z-a99d20d2` | 20 | 0.438 | 0.371 | 0.511 | 0.642 | 0.309 | 0.069 |
| 2026 | `e3-20261202T234351Z-a69f80d5` | 30 | 0.406 | 0.351 | 0.493 | 0.616 | 0.334 | 0.074 |
| **Mean ± SD** | | | **0.426 ± 0.017** | **0.367 ± 0.014** | 0.507 ± 0.013 | 0.632 | **0.319 ± 0.013** | 0.071 ± 0.003 |
| E2 (reference) | | | 0.432 ± 0.009 | 0.377 ± 0.008 | 0.518 ± 0.009 | 0.633 | 0.327 ± 0.006 | 0.073 ± 0.001 |

**E3 group-bootstrap 95% CIs (seed mean, 10,000 replicates, 23 groups):**
- material mIoU 0.367 [0.238, 0.521];
- selection-set mIoU 0.426 [0.281, 0.615];
- TVD 0.319 [0.173, 0.458];
- paired TVD against the training-average baseline −0.341 [−0.498, −0.210].

The E3 reproduction gate passed exactly (`runs/e3/diagnostics/e21-20261203T000356Z/`).

## 3. Paired comparison E3 − E2 (seed-mean; same group resamples; 10,000 replicates)

| Metric | E2 | E3 | Difference | 95% CI | Share of replicates ≥ 0 | Seed-paired differences (42 / 123 / 2026) |
|---|---|---|---|---|---|---|
| Selection-set mIoU | 0.432 | 0.426 | **−0.006** | [−0.016, +0.023] | 0.34 | −0.004 / −0.000 / −0.015 |
| Material mIoU (8) | 0.377 | 0.367 | −0.010 | [−0.020, +0.018] | 0.31 | −0.007 / −0.005 / −0.018 |
| Material Dice (8) | 0.518 | 0.508 | −0.011 | [−0.020, +0.018] | 0.33 | — |
| Concrete IoU | 0.445 | 0.447 | +0.001 | [−0.041, +0.012] | 0.54 | +0.010 / −0.001 / −0.004 |
| Rigid-plastic IoU | 0.192 | 0.188 | −0.005 | [−0.013, +0.073] | 0.35 | −0.036 / +0.012 / +0.010 |
| Ferrous-metal IoU | 0.387 | 0.362 | −0.025 | [−0.060, +0.016] | 0.22 | — |
| Timber IoU | 0.523 | 0.514 | −0.009 | [−0.051, −0.001] | 0.01 | — |
| Composition TVD (lower is better) | 0.327 | 0.319 | **−0.008** | [−0.035, +0.008] | 0.19 | −0.008 / −0.017 / +0.000 |

**Per class (seed mean, E2 → E3):**
- concrete recall 0.454 → 0.459;
- concrete precision 0.957 → 0.945;
- rigid-plastic recall 0.203 → 0.195;
- rigid-plastic precision 0.780 → 0.839;
- ferrous-metal precision 0.439 → 0.401;
- timber recall 0.880 → 0.882.

## 4. Preregistered decision (applied mechanically by `scripts/ai/decide_experiment.py`)

| # | Criterion | Value | Pass |
|---|---|---|---|
| 1 | Selection gain ≥ +0.010 | −0.0064 | ❌ |
| 2 | ≥ 2 of 3 seed pairs improve | 0 of 3 | ❌ |
| 3 | All-8 mIoU drop ≤ 0.010 | −0.01004 | ❌ (**marginal:** over the tolerance by 0.00004) |
| 4 | TVD worsening ≤ 0.010 | −0.0080 (improved) | ✅ |
| 5 | No material class with ≥ 1 M val pixels loses > 0.05 IoU | worst: plasterboard −0.042 | ✅ |
| 6 | Peak working set ≤ 4 GB | 2.97 GB | ✅ |

Decision file: `runs/e3/diagnostics/e21-20261203T000356Z/decision-E3-20261203T001313Z.json`.

## 5. Interpretation

- **Hypotheses:** H1 (concrete) and H2 (rigid plastic) **aren't supported**. Effects are about zero, with CIs straddling 0. H3 (composition) shows a small, non-significant improvement in TVD (−0.008, CI includes 0).
- **Why so small:** a 12% finer grid doesn't resolve the main errors (concrete read as timber, rigid plastic read as metal). That suggests those errors are mostly about **feature content or class appearance**, not spatial resolution, at least within this range.
- **Larger resolution steps** (784 px, or 518-px tiles of a 1036 rescale) remain untested. They would need a new preregistration.
- **Seed sensitivity:** E3 seed variation is larger than E2's (SD 0.017 vs 0.009), driven by seed 2026.

## 6. Cost (measured, CPU)

| | E2 (518) | E3 (588) |
|---|---|---|
| Feature extraction, first seed | 408 s | 435 s (≈ 1.07×; image decoding dominates) |
| Head training (excl. validation) | 33 s | 24 s |
| Validation passes (6×) | ~963 s | ~843 s |
| Peak working set | 2.28–2.37 GB | 2.85–2.97 GB |
| Feature cache | 538 MB | ~698 MB |

The synthetic forward-pass ratio (about 1.5×) overstated the real end-to-end cost.

## 7. Execution notes

- **Background shell stopped:** during seed 2026, Claude Code stopped the background controller shell because system memory was low. The seed 2026 process survived, finished normally (exit 0) and wrote its own record. **Nothing was restarted.**
- **Test isolation:** all records state `test_split_accessed: false`, and `runs/e3/test_access.jsonl` doesn't exist.
