# Web acquisition tools (v0.1)

Report: [`docs/03-ai-and-data/WEB_DATASET_ACQUISITION_REPORT.md`](../../../docs/03-ai-and-data/WEB_DATASET_ACQUISITION_REPORT.md). Run from the repository root.

**Environment:** `CORE_DATA_ROOT` (data root outside Git), `PYTHONUTF8=1`, and `WA_WIKIMEDIA_CONTACT` (a contact the operator is willing to send to Wikimedia: web page, wiki user or dedicated address; never stored). Without the contact, media downloads are refused with HTTP 429.

**Order:** `commons.py collect` -> `commons.py restage` (after any filter or licence-rule change) -> `download.py plan` -> `download.py fetch --limit 20` -> `download.py fetch` -> `download.py verify` -> `dedup.py` -> `review.py manifest` then `review.py sheets` -> `report.py summary`, `registry`, `repo`.
Human review (after the above): `human_review.py prepare` (once) -> `check` -> `approve --csv <filled copy>`; see [`WEB_DATASET_HUMAN_REVIEW_PROTOCOL.md`](../../../docs/03-ai-and-data/WEB_DATASET_HUMAN_REVIEW_PROTOCOL.md).

Training readiness (read-only): `training_readiness.py [--out REPORT.json] [--require TASK]`; rules and input formats in [`TRAINING_READINESS_AUDIT.md`](../../../docs/03-ai-and-data/TRAINING_READINESS_AUDIT.md).
RECONMATIC: `reconmatic.py fetch`, then `reconmatic.py manifest`.

Tests (offline): `python -m unittest datasets/tools/tests/test_web_acquisition.py`.

## Promotion and web annotation (D-045)
| File | Purpose |
|---|---|
| `adoption.py` | Rules and record format for the owner's adoption of AI screening accepts |
| `promote.py` | `plan`, `promote`, `verify`, `training-manifest` for `$CORE_DATA_ROOT/datasets/CORE_WEB_v0.3/` |
| `web_cvat.py` | Staging, labels and import for a web CVAT project, separate from the field pipeline |

See [`CORE_WEB_DATASET_PROMOTION_REPORT_v0.3.md`](../../../docs/03-ai-and-data/CORE_WEB_DATASET_PROMOTION_REPORT_v0.3.md).
