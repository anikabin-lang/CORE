# Main synchronisation report

**Date:** 2026-12-05 · **Owner:** Anika · **Task:** CORE, synchronise local `main` with `origin/main` v1.0
**Result:** local `main` matches `origin/main`. Local AI/ML work is restored and uncommitted. Nothing was committed or pushed.

## 1. Heads

| Item | Value |
|---|---|
| Remote | `https://github.com/anikabin-lang/CORE.git` |
| Previous local HEAD | `5706967f4f02abe92acf42a7ce222a312cdd81db` |
| New HEAD and `origin/main` | `aac5add813825bd44e6352cf09563d7f91addbff` |
| Upstream commits integrated | 39, all by Anika Jain |
| Method | `git pull --ff-only origin main` (0 local commits, fast-forward) |
| Starting state | 5 modified, 203 untracked, 0 staged, 0 stashes |

Synchronisation was first deferred on 2026-12-04 because E5 was training. It ran after all E5 runs had finished
and no Python process remained.

## 2. What arrived

375 files changed (352 added, 22 modified, 1 renamed; 76,337 insertions, 399 deletions): `frontend/` 200,
`backend/` 136, `docs/` 13, `database/` 11, `infrastructure/` 7, `.github/` 2, root files 6. Nothing under
`contracts/`, `ml/`, `datasets/`, `scripts/` or `docs/03-ai-and-data/`.

- **Phase 1.0 and Phase 1.1 Tasks 01 onwards:** local stack and S3 checks; backend skeleton; database with
  tenant row-level security; authentication and permissions; core domain APIs; job queue and worker; media upload
  and processing; mock inference with predictions and human review; component inventory; OpenAPI snapshot and CI.
- **Frontend:** React application, operational workflows, Overview page, workspace redesign, Playwright tests.
- **Documentation:** decisions D-006 onwards up to D-041, status, roadmap, redesigned README.

Full list of files: `git diff --name-status 5706967 aac5add`.

## 3. Local work restored

5 modified tracked files and 203 untracked files, all present after the restore.

| Untracked, by folder | Files |
|---|---|
| `datasets/` | 112 |
| `docs/03-ai-and-data/` | 41 |
| `ml/` | 33 |
| `scripts/ai/` | 17 |

Modified tracked files: `DECISIONS.md`, `datasets/README.md`, `docs/03-ai-and-data/README.md`, `ml/README.md`, `scripts/ai/README.md`.

After this report: one more untracked file (the report itself) and one index row in `docs/03-ai-and-data/README.md`.

## 4. Decision IDs reassigned

Upstream had used D-030 to D-041. The four local entries moved to the end of `DECISIONS.md` under new numbers.
Upstream's text is byte-for-byte unchanged, and each local entry keeps its date and **Proposed** status. In the entry
text only decision numbers changed (including cross-references), and the original numbering note was replaced by
one recording the old number and the reason. **No Proposed decision was approved.**

| Old (local) | New | Subject |
|---|---|---|
| D-030 | **D-042** | CVAT Community v2.84.0 for local field annotation |
| D-031 | **D-043** | Training-readiness gate for web-sourced images |
| D-032 | **D-044** | Frozen, manifest-driven training snapshots |
| D-033 | **D-045** | User adoption of AI screening as visual approval only |

The log now has 45 entries with unique IDs. References were updated in 17 local files (only the ID text
differs; checked file by file):

| File |
|---|
| `datasets/tools/field/cvat/acceptance/README.md` |
| `datasets/tools/tests/test_web_promotion.py` |
| `datasets/tools/web_acquisition/README.md` |
| `datasets/tools/web_acquisition/adoption.py` |
| `datasets/tools/web_acquisition/promote.py` |
| `datasets/tools/web_acquisition/training_readiness.py` |
| `docs/03-ai-and-data/ANNOTATION_PLATFORM_DECISION.md` |
| `docs/03-ai-and-data/CORE_DATASET_FREEZE_REPORT_v1.0.md` |
| `docs/03-ai-and-data/CORE_TRAINING_LAUNCH_INSTRUCTIONS.md` |
| `docs/03-ai-and-data/CORE_WEB_DATASET_PROMOTION_REPORT_v0.3.md` |
| `docs/03-ai-and-data/CVAT_ACCEPTANCE_REPORT.md` |
| `docs/03-ai-and-data/FIELD_DATASET_READINESS_CHECKLIST.md` |
| `docs/03-ai-and-data/FIELD_PILOT_LAUNCH_CHECKLIST.md` |
| `docs/03-ai-and-data/FIELD_VALIDATION_PROTOCOL.md` |
| `docs/03-ai-and-data/OVERNIGHT_EXECUTION_REPORT.md` |
| `docs/03-ai-and-data/TRAINING_READINESS_AUDIT.md` |
| `scripts/ai/README.md` |

- `datasets/tools/web_acquisition/promote.py` now writes "D-045" into reports it generates from here on.
- Before and after hashes of the edited files: `renumbered-files.json` in the recovery folder. All 17 old hashes were
  searched for under `$CORE_DATA_ROOT`: only the file snapshots `runs/overnight/readiness-v03/repo_before.sha256`
  and `repo_after.sha256` record any, and they now differ from the repository for those files. Not edited.
- **Not edited:** reports under `$CORE_DATA_ROOT/datasets/CORE_WEB_v0.3/reports/` still cite D-033. Read it as D-045.

## 5. Conflicts and special handling

| Item | Resolution |
|---|---|
| `DECISIONS.md` (the only conflict) | The local change was a pure append. Result: upstream file, then the four renumbered entries |
| `.gitignore` | No local edits, so nothing to combine; upstream's file is in place |
| Staged state | `stash apply` staged four files; unstaged with `git restore --staged .`. Nothing is staged, as before |
| Line endings | `.gitattributes` sets `eol=lf`, so the stash converted three CRLF files to LF. They were copied back byte for byte from the backup: two `*.summary.json` split files under `datasets/manifests/public/` and `datasets/tools/field/cvat/docker-compose.core.yml` |

## 6. Verification

| Check | Result |
|---|---|
| Branch and sync | `main`, 0 ahead, 0 behind |
| Files against backup | none missing; differences are exactly `DECISIONS.md` and the 17 renumbered files (before the two additions in §3) |
| Untracked file set | identical to before the pull |
| E5 frozen sources | byte-identical to the E5 source bundle |
| E5 run folder | matches its `SHA256SUMS` |
| E2, E3, E4, reproduction and grouped-CV runs, frozen snapshot | 2,460 hashes unchanged |
| Field or web-acquisition data in Git | none added; only `README.md` files are tracked under `datasets/` and `ml/` |
| `git diff --check` | clean |
| `ml/tests` | 101 passed |
| `datasets/tools/tests` | 151 passed |

Application tests (backend, database, frontend, end-to-end) were **not** run: they were not in scope and need
dependencies and services that were not installed or started.

**Incoming images:** `frontend/e2e/fixtures/debris-1.jpg` to `-3.jpg` are renders of the project's 3D scene, as
their README says (checked by eye; no EXIF). None is byte-identical to an image under `$CORE_DATA_ROOT`
`datasets/`, `field/`, `web-acquisition/`, `public/` or `work/`.

## 7. Recovery

| Item | Location |
|---|---|
| Backup used for the pull (verified) | `C:\core-data\recovery\pre-pull\20261204T200630Z-sync\` |
| Earlier early copy | `C:\core-data\recovery\pre-pull\20261204T135558Z-preliminary\` |
| Stash, kept | `stash@{0}`, commit `c5715f3f6c5bd8470a0a922f722a13c3ab1f4e4d` |

The backup holds status, heads, tracked patch, file inventories, copies of every modified and untracked file and
their SHA-256 sums; it was re-verified after the restore. Ignored files (only a pytest cache) were not copied.
**Keep the stash until you have committed or reviewed the work.** Applying it again would reintroduce the old
decision numbers.

## 8. Remaining uncommitted work

All AI/ML work is still uncommitted, including `ml/`, `datasets/tools/`, `scripts/ai/` and the AI documents. It
exists on this machine only. A commit that includes `DECISIONS.md` needs the `shared change:` prefix. The three
CRLF files will be converted to LF when added to Git; check anything that hashes them first.

## 9. Outstanding integration concerns

Pulling approves nothing. Upstream records these as waiting for Anika:

- **D-021:** how to mark the inference contract as a draft.
- **D-020 (service side):** request ID and fingerprint behaviour, replay, mismatch response, retention.
- **D-027 and D-028:** mock inference defaults and the mock component category vocabulary.
- **D-017:** moving pre-demolition and component inventory into Phase 1.
- **Contract topics** in `API_CONTRACTS.md` §4, needed before Phase 2.
- **Windows/AMD64 run** of `infrastructure/scripts/check-local-env.sh`.

Also:

- The application runs on a mock inference adapter and mock taxonomy. Nothing connects it to the CDW-Seg research
  models, and E5 did not produce an adoption candidate.
- `STATUS.md` and `ROADMAP.md` do not yet reflect the local AI work, since none of it is pushed.
