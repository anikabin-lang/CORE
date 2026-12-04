# Overnight Execution Report: Training Readiness and Dataset Integrity v0.3 (2026-12-04)

**Owner:** AI and data workstream · Previous session: [`OVERNIGHT_EXECUTION_REPORT_2026-12-03.md`](OVERNIGHT_EXECUTION_REPORT_2026-12-03.md) (moved unchanged).
**Detail:** [`TRAINING_READINESS_AUDIT.md`](TRAINING_READINESS_AUDIT.md)

**Bottom line:** the readiness gate works and reports **0 training-eligible images for every task**. No model was trained, nothing was downloaded or uploaded, nothing was committed.

## Results
| Subject | Result |
|---|---|
| Web dataset | 439 records, 407 in the pool, 24 flagged, 0 human-reviewed, 0 approved, 0 masks |
| AI screening | 79 accept (33 polygon, 46 image-level), 320 reject, 7 unsure, 1 pending, 0 component |
| 79 vs 78 | one accept has an uncleared public-domain-mark flag; 78 was hypothetical, approved is 0 |
| Eligible: segmentation / classification / component | 0 / 0 / 0 |
| Main blocks | no human approval, licence check, privacy decision, annotation or split; 24 flags; 30 quarantined; 2 excluded |
| E2 `v0.1-e2-s123` | weights, artefacts, inputs and metrics consistent; code drift in 2 files; experiment code not in Git |
| GPU | GTX 1650 present, **not usable**: CPU-only torch and no device handling in the code; smoke test not run |
| Next experiment | none for training; see audit §7 |

## Tests actually run
| Run | Result |
|---|---|
| `datasets/tools/tests` | **137 passed**, 12 subtests (113 before + 24 new) |
| `ml/tests`, first run, `CORE_DATA_ROOT` unset | **1 failed**, 76 passed |
| `ml/tests` after the fix, unset | 76 passed, 1 skipped |
| `ml/tests` after the fix, real data root | 77 passed |
| Gate on real data, twice | identical; `--require segmentation` exits 1 |
| `human_review.py check` | all checks pass |

The failure was an existing test-isolation bug: `test_data_root_rules` left `CORE_DATA_ROOT` set, which broke a later test. Two lines added to restore it; no assertion changed.

All 15 requested cases are covered in `test_web_readiness.py`, with rejection and acceptance paths. To check the tests can fail, six checks were disabled in memory one at a time (AI detection, provenance flags, masks, labels, reviewer identity, components); each caused at least one failure.

No formatter, linter or type checker is configured. Changed Python files were byte-compiled.

## Files
**Created**
- `datasets/tools/web_acquisition/training_readiness.py`
- `datasets/tools/tests/test_web_readiness.py`
- `docs/03-ai-and-data/TRAINING_READINESS_AUDIT.md`
- `docs/03-ai-and-data/OVERNIGHT_EXECUTION_REPORT.md` (this file)

**Modified**
- `datasets/tools/web_acquisition/human_review.py`: `approve` refuses AI screening rows and AI-signed clearances
- `ml/tests/test_e2.py`: environment restore
- `datasets/tools/web_acquisition/README.md`, `docs/03-ai-and-data/README.md`, `WEB_DATASET_HUMAN_REVIEW_PROTOCOL.md`
- `DECISIONS.md`: D-043 (Proposed). It is a shared file; a commit needs `shared change:`
- model card and execution log: links to the renamed report

**Renamed:** the previous report, to `OVERNIGHT_EXECUTION_REPORT_2026-12-03.md`.

**Outside Git:** `C:\core-data\runs\overnight\readiness-v03\` (gate reports, test logs, audit scripts, pre-change copies); one preflight record in `runs\preflight\`; an addendum on the v0.2 screening report.

## Choices to confirm
The gate is stricter than the approval gate in ways you did not spell out. Accept or change them with D-043:
- a recorded source-page licence check and privacy decision per image;
- verified labels separate from the reviewer's `visible_materials`;
- only the newest approved pool counts, so a partial later review replaces an earlier full one;
- one AI-marked row in the pool zeroes the whole dataset.

## Remaining blockers
Human review; licence, privacy and flag decisions (including whether to keep the sensitive release at all); annotation route and masks; splits and a loader; a web-training protocol; a GPU environment with device handling; committing `ml/` so experiments are reproducible.
