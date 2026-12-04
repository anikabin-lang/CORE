# CVAT UI acceptance harness (synthetic data only)

Re-run this before any CVAT version or label-configuration change ([acceptance report](../../../../../docs/03-ai-and-data/CVAT_ACCEPTANCE_REPORT.md), D-042).
**Never point it at the pilot share or at real photographs.** It creates and deletes temporary accounts.

**Needs:** Windows, Chrome, Node 24+ (built-in `WebSocket`), Python with the field-tool packages plus `requests`, a running local CVAT, and the admin credential in Windows Credential Manager (`CORE/cvat/core-admin`). The harness installs nothing.

**Working directory:** `CORE_CVAT_ACCEPT_DIR` (default `C:\core-data\tools\cvat\acceptance`) holds `field-root/`, `evidence/ui/`, `exports/`, `submissions/`. It stays outside Git.

**Order used on 2026-12-03:**
1. `make_synthetic.py`; record SHA-256 of originals and staged files in `evidence/source-hashes-before.txt` (`sha256sum` format).
2. Start CVAT with `CORE_CVAT_SHARE=<work>/field-root/derived/cvat_staging`.
3. `setup_cvat.py` (users, organisation, project, tasks).
4. `python run_ui.py <user> step.mjs <url-path> <screenshot.png> <script.mjs>` for each role. `annotate.mjs` takes `PLAN=<json>` and `WHO=`; `export_ui.mjs` takes `EXPORT_DIR=`; `upload_ui.mjs` takes `SEED=`. In Git Bash set `MSYS_NO_PATHCONV=1`.
   - Annotator A: `a_full.mjs`, then `a_fix.mjs` if a layer needs correcting. Annotator B: `annotate.mjs` with `plan-B.json`. Access checks: `b_access.mjs`, `a_access.mjs`.
   - Reviewer: move the job to stage `validation` (API or UI), then `r_review.mjs`. Adjudication: `cvat_export.py annotations`, `upload_ui.mjs`, `r_adjudicate.mjs`.
5. Write submission records by hand from `templates/cvat_submission.template.json`; import with `import_cvat.py` (dry run first); check with `compare.py <annotations-dir>`.
6. Delete tasks, project, organisation, test users and their credentials. Revoke admin sessions and tokens. Restore the pilot share. Stop CVAT.

**Hard-coded values:** the access and review scripts contain the job ids of the 2026-12-03 run (6, 7, 8). Replace them with the ids from `evidence/ids.json`. UI scripts expect the labels in `expected.mjs`.

**Network audit:** run a host-network helper that dumps `/proc/net/nf_conntrack` every 2 s into its log, then `netreport.py <log> [since]` **while the same containers are still up** (it names containers by their current IPs). `winconn.ps1` records Docker Desktop's own connections; `sampler.ps1` records memory.

**Browser profiles hold session cookies.** `cdp.mjs` deletes each profile on `close()`. If a script crashes, delete the `%TEMP%\core-cvat-ui-*` folders and revoke sessions.

**Reproducibility limit:** these are the scripts used for the 2026-12-03 run, with file paths made relative afterwards. Only a login smoke test (`python run_ui.py core-admin smoke.mjs`) has been run from this location; the full sequence has not been re-run from here. UI selectors are specific to CVAT v2.84.0.
