# CVAT End-to-End Acceptance Report: CORE Field Pilot v0.1

**Date:** 2026-12-03.
**Platform:** CVAT Community v2.84.0, local, `127.0.0.1:8080`.
**Owner:** AI and data (Anika).
**Evidence (outside Git):** `C:\core-data\tools\cvat\acceptance\`:
- `evidence/`: logs, screenshots, comparison output, network and resource samples;
- `exports/`: every unmodified UI export;
- `submissions/`: submission records;
- `field-root/`: the synthetic test field root.

## Verdict

| Readiness | Status |
|---|---|
| **Technical** (software and workflow) | **Ready, verified by proxy.** The brief asks for a *manually* created UI annotation. Here the input was **scripted** mouse and keyboard events in a real browser, **no person drew anything**, so that criterion is not met as written. On that basis, the whole chain passed on synthetic images: UI drawing → native UI export → dry-run → import → validation → review → second revision → independent annotation → agreement → adjudication (UI upload of a CORE seed, UI edit, UI export) → import → full dataset validation, with 0 errors after five converter defects found by this test were fixed (§3). **One short human pass is required before the first real batch** (launch checklist §E). |
| **Legal, privacy, field collection** | **Not ready.** No legal review, no privacy owner, no signed permissions, no sites, no photographs ([`FIELD_PILOT_LAUNCH_CHECKLIST.md`](FIELD_PILOT_LAUNCH_CHECKLIST.md)). |

- **No real field photograph, field annotation or permission record was used or created.** All images were generated drawings labelled "SYNTHETIC TEST IMAGE - NOT FIELD DATA", with test identifiers suffixed `SYNTH`.
- **No model was trained or run.** The model package was not touched.

## 1. Method

- **Synthetic images:** two 1280 × 960 drawings made through the real CORE path, in a test-only field root:
  - `build_manifest` → `cvat_export.py stage`;
  - one PNG;
  - one JPEG stored rotated with **EXIF Orientation 6**, plus synthetic Make, Model and GPS tags, to exercise orientation and metadata stripping.
- **CVAT:** the pinned deployment with the new egress restriction (§5). Its share was pointed at the test staging folder for the test and restored to the pilot folder afterwards.
- **Accounts:** temporary `ann-TA1`, `ann-TB2` and `rev-TR1`, each with its own random password held only in Windows Credential Manager. All three are Workers in an organisation, plus `core-admin`. Deleted afterwards (§4).
- **UI input:** **scripted, not typed by a person.** Headless Chrome 140 was driven over the DevTools protocol with real mouse and keyboard events (`Input.dispatchMouseEvent` / `dispatchKeyEvent`) into the live CVAT web app:
  - clicking polygon vertices on the canvas;
  - choosing labels in the popover;
  - setting attributes in the sidebar (selects by keyboard, checkboxes, text);
  - "To foreground" from the object menu;
  - grouping with G;
  - adding tags;
  - saving, changing job state, exporting, uploading.

  Admin set-up (users, organisation, project, tasks, job stage changes) used the REST API, as the coordinator would use the admin UI.
- **Ergonomics not covered:** human drawing speed, comfort, and behaviour on 12 MP photographs were **not** tested.

## 2. UI export test (Priority A)

| # | Step | Result |
|---|---|---|
| 1 | Open the task as annotator A | ✅ The job opens. The EXIF-rotated image displays upright. The toolbar offers only polygon, tag and AI/OpenCV tools; the label-shape restriction works |
| 2–4 | Draw polygons; set labels and subtype attributes | ✅ Seven polygons on two images: soil, brick (`clay_fired`), concrete (`fibre_cement` + `hz_asbestos_suspect`), unknown (reason + best guess), AAC block (`aac`), mixed, and a two-part plastic object |
| 5 | Occlusion, visibility, uncertainty | ✅ `occlusion` partial/heavy, `surface_obscured`, `label_confidence`, `boundary_uncertain`, `truncated`, `object_type` |
| 6 | Overlapping polygons on different layers | ✅ Layers 0–4, from "To foreground" in the object menu, visible in the new **Layer stack** panel |
| 7 | Save and submit | ✅ Saved, then Menu → Change job state → completed → Continue. The job state became `completed` |
| 8 | **Native UI export** | ✅ Menu → Export job dataset. The defaults were *CVAT for images 1.1*, Save images off. The download came from the Requests page (⋮ → Download), about 105 KB |
| 9 | Archive the unmodified export | ✅ `exports/A-r1/` (sha256 `3a40e420…`), plus the importer's restricted archive copy |
| 10 | Dry run | ✅ 0 errors. One informational warning, `group_parts_on_layers` |
| 11 | Geometry, attributes, identity, provenance | ✅ 50/50 comparison checks (§3) |
| 12 | Import into a test-only annotation directory | ✅ Two r1 files, the restricted export archive and the import report |
| 13 | Re-export through CORE tooling | ✅ `cvat_export.py annotations` seed (after fixes D4–D5) |
| 14 | Adjudication task | ✅ Seed uploaded through the **UI** (Menu → Upload annotations → CVAT 1.1 → Replace). The reviewer edited it in the UI and completed it. UI export |
| 15 | Adjudicated result keeps its sources | ✅ `derived_from` = [A's original `sub-3a40…`, B's original `sub-7406…`, A's reviewed `sub-7eb5…`], `adjudication_id` set. Seeded regions are `tool_source: file`, the adjudicator's new region `manual` |

Before the fixes, the **first** UI export was **rejected** by the converter (`inconsistent_group`, D1). That export is kept as `exports/A-draft0/`.

## 3. Round-trip verification and discrepancies

`compare.py` checks the expected fixture (`ui/expected.mjs`, what A intended) against the imported canonical files. Result: **50 PASS, 0 FAIL**:
- **Labels:** all preserved.
- **Attributes:** all preserved, including the hazard flag, subtypes and the text attributes.
- **Geometry:** every vertex within **0.93 px** of the intended image coordinate. That is the screen-pixel quantisation at the 0.919 zoom used.
- **Exact values:** all labels, layers and **every coordinate are identical** to the values in CVAT's own export.
- **Layer order:** follows the drawing and foreground order.
- **Dimensions:** 1280 × 960 = the manifest's oriented size.
- **Identity:** `image_sha256` = the original's manifest checksum.
- **Alignment:** pixel probes of the generated masks match the colour of the **original** image after EXIF orientation, on both images. This includes the JPEG whose stored pixels are rotated.
- **Sources unchanged:** originals and staged copies are byte-identical before and after.
- **No leaks:** the canonical files contain no `@`, `core-admin`, `localhost`, `http`, `email`, `GPS` or EXIF device strings.

**Discrepancies found and how they were handled.** None was silently discarded.

| # | Discrepancy | Cause | Resolution |
|---|---|---|---|
| D1 | The converter **rejected real UI output**: grouped parts had z 1 and 2 | Each part brought "To foreground" gets its own layer. The converter required one layer per group | **Fixed, lossless.** Parts on different layers become separate regions sharing one `instance_id` (`g-…`), each keeping its layer. Warning `group_parts_on_layers`. Agreement instance counts use `instance_id` |
| D2 | A region sent **"To background"** by mistake (z −1, under the soil) would have imported silently as valid | Most likely the scripted click landed on the neighbouring menu item while the menu was still opening (it did not recur once the script waited). A person can make the same slip | **New check.** `region_fully_hidden` (error) and `region_mostly_hidden` (warning, under 50% visible). The real export was blocked until the annotator fixed the layer in the UI |
| D3 | `agreement.py` paired the **latest** revision, i.e. A's reviewed r2 | Revision choice | **Fixed.** It pairs each annotator's **original draft** submission and reports the submission ids used (`pairs_used`) |
| D4 | The adjudication seed carried only `segmentation_status`. A's `extra_materials_present: glass` was **dropped** | `cvat_export.py` wrote one tag attribute | **Fixed.** The seed writes every image-level field. The broken seed is kept as `adjudication/seed-imgA.v1-missing-tag-fields.xml` |
| D5 | The seed would have **lost the group** for parts on different layers | Groups were only made from multi-polygon regions | **Fixed.** Regions sharing an `instance_id` get one CVAT group. Verified: the same `g-07dc28e67122` came back after the UI upload, edit and export |
| D6 | `mixed_components` typed as "soil_fines, masonry_brick" is stored as "masonry_brick, soil_fines" | Intentional normalisation (set semantics, taxonomy order) | **Documented, not changed.** Dominance is kept in `dominant_component` |
| D7 | Vertices differ from the intended points by ≤ 0.93 px | Screen-pixel resolution of drawing at zoom < 1 | Inherent to UI drawing. The converter preserves CVAT's stored values exactly |
| D8 | CVAT **issues and comments** (review) are not in annotation exports | CVAT design | **Documented.** Record outcomes in the adjudication log or the review submission's notes |
| D9 | CVAT 2.84 upload dialog: **Import mode Replace/Append**, plus a confirmation | Newer than the guide text | Workflow guide updated (§7, §10) |

Regression tests for D1–D5 and for the real UI export were added: 5 tests plus the unmodified fixture `cvat-2.84.0-ui-drawn-job-export-synthetic.xml`.

## 4. Annotator, reviewer and credential tests (Priorities B, C)

| Check | Result |
|---|---|
| A sees only A's job | ✅ Jobs list count 1; `/api/jobs/6` 200 |
| B can't see A's job | ✅ Jobs list count 1 (B's own). A's job URL in the UI shows **"Error during fetching a job — You do not have permission to perform this action."** `/api/jobs/6`, `/annotations`, `/api/tasks/6` and its annotations all return **403** |
| A can't see B's job | ✅ Same, with 403s on all four |
| Reviewer reaches the validation workflow | ✅ The job moved to stage validation and was assigned to `rev-TR1`. It opens in the **Review** workspace. The issue tool created issue #1 with a comment. Corrections were made in Standard, then completed. The reviewer gets 403 on B's job |
| Submitted annotations immutable in CORE | ✅ r1 files are hash-identical after the reviewed import |
| Review corrections produce new revisions | ✅ r2 is `reviewed` by `rev-TR1`, with the IST review time normalised to UTC. Brick occlusion partial→none and concrete confidence uncertain→confident appear only in r2 |
| Adjudicated annotation references both originals | ✅ (§2, step 15). The full validator picks the adjudicated revision as the reference for the sample image and A's reviewed r2 for the other. 0 errors |
| Agreement uses the correct independent submissions | ✅ After D3: `pairs_used` = A `sub-3a40…` (draft) × B `sub-7406…`. The resulting numbers measure **scripted synthetic shapes only and are not an agreement result** |
| Seeded or uploaded shapes passed off as independent | ✅ Refused: `annotator_mismatch`, and the independence rule `not_independent` fires on the real seeded export |
| Re-importing the same export | ✅ No-op ("unchanged") |
| Test accounts afterwards | ✅ All 3 deleted, with their Credential Manager entries. The organisation, project and tasks were deleted. CVAT holds **0 projects, 0 tasks, 0 organisations, 1 user** (`core-admin`) |
| No shared credentials | ✅ One unique random password per account, never printed, passed to the browser only through the process environment |

**Administrator credential (Priority C)**

1. **Before:** the plaintext file `C:\core-data\tools\cvat\secrets\core-admin.txt` was readable by **BUILTIN\Users** and writable by **Authenticated Users** (inherited ACL).
2. **Restricted:** the ACL was cut to the owning account and SYSTEM, with inheritance removed.
3. **Rotated:** a new 24-byte random password was set through `manage.py shell` on stdin (no argv or environment), and the old API tokens were revoked. The new password works and the old one is rejected.
4. **Stored:** in **Windows Credential Manager**, as generic credential `CORE/cvat/core-admin` (DPAPI-protected, per user). It was read back and verified. Move it to the team's password manager if one is adopted.
5. **Deleted:** the plaintext file is gone; verified absent.
6. **Searched:** a final scan for the **current** password (UTF-8 and UTF-16), found in **no** file:
   - the repository (496 files);
   - `C:\core-data\tools` (3,469);
   - all of `%TEMP%` (34,126; **212 files were locked or unreadable and were not checked**);
   - Claude Code project transcripts (187);
   - the Bash and PowerShell history files.

   Not scanned: other folders, other disks' areas, memory and the page file. Just after rotation, a scan for both the old and new passwords of the repository, the acceptance folder, the session scratch folder, the `cvat_server` and traefik logs and the `cvat_logs` volume also found nothing.
7. **Not printed:** no password appears in any report, terminal output or document.
8. **Browser sessions (found at final review and closed).** The UI driver had left 42 temporary Chrome profiles in `%TEMP%`, holding `core-admin` and test-user session state. All were deleted; the API tokens and all server-side sessions were revoked (45, then 3 more from the follow-up smoke tests); the driver now deletes each profile, including when a script fails.

## 5. Network and privacy audit (Priority D)

**Method:**
- **Every flow leaving any container:** the Docker VM's connection-tracking table (`/proc/net/nf_conntrack`), sampled every 2 s from a host-network helper built from an already-present image. It shows each flow's container source IP and real destination.
- **Windows side:** Docker Desktop's own outbound TCP connections, polled every 2 s.
- **Page side:** every request made by the CVAT web page, recorded by the browser driver.
- **Names:** DNS was matched against the destinations' published names.

**Limits:**
- Flows shorter than the TIME_WAIT window are still captured. UDP lasting under about 2 s could be missed.
- Payloads were **not** inspected; only destinations.

### Findings

**Upstream configuration (`docker-compose.yml` as published), startup and idle:**

| Container | Destination | Evidence | Content |
|---|---|---|---|
| `cvat_grafana` | `grafana.com` (34.120.177.193) and the GitHub CDN `objects.githubusercontent.com` (185.199.111.133) | Grafana's log: "Downloaded and extracted grafana-clickhouse-datasource v4.8.2". `GF_INSTALL_PLUGINS` reinstalls it at every container creation. The built-in defaults are `reporting_enabled`, `check_for_updates` and `check_for_plugin_updates` = true | Plugin download and Grafana's own checks. No CVAT data |
| `cvat_opa` | `api.github.com` (20.207.73.85) | Shortly after start; OPA runs without `--disable-telemetry` | OPA version or telemetry check |
| `traefik` | none observed | `checkNewVersion` is not disabled upstream | n/a |
| `cvat_server` and workers | none observed | Settings hold only documentation links, plus a ReDoc CDN link loaded by the browser if the API-docs page is opened. E-mail is disabled | n/a |

**With `docker-compose.egress.yml` (now part of the start command):**

| Observation | Result |
|---|---|
| Network | The `cvat` network is `internal: true`. Only traefik also joins `cvat_cvat_edge`, to publish `127.0.0.1:8080` |
| Egress test | From `cvat_server` and `cvat_grafana`, outbound HTTPS **fails**: no name resolution or route. From traefik (edge) it succeeds; traefik has its update check and usage reporting disabled |
| Flows during startup, every UI session (annotators A and B, reviewer, adjudicator, two seed uploads), 6 UI exports, review and adjudication (14:41–15:41 UTC) | **No external flow from any container**, apart from the one deliberate reachability test from traefik at 14:43:36. That test is identified by its source IP 172.19.0.2 (traefik's edge address) and its time |
| Field image or annotation content sent externally | **None observed.** No container except traefik can reach outside, and traefik never initiated an external flow on its own during the hour |
| Internal connectivity | Server, OPA bundle fetch, workers, database, Redis and export/import all work. Login and OPA-authorised calls return 200 |

**Remaining outbound behaviour (unresolved; needs a human decision):**
1. **CVAT web UI → Google Fonts** (`fonts.googleapis.com`, `fonts.gstatic.com`) on every page load, from the annotator's **browser**.
   - It reveals the user's IP address, a CVAT-style page fetch and the time. **No image or annotation content** is in these requests.
   - The server-side egress rule can't stop it.
   - Options: a browser or Windows firewall rule blocking those hosts (the UI falls back to system fonts; untested), or accept it.
2. **Docker Desktop → `api.docker.com`** (AWS IPv6, three addresses matched exactly) at start and periodically.
   - This is Docker Desktop's own account, update and usage traffic. No container data was seen in it, but its payload wasn't inspected.
   - Option: Docker Desktop Settings → General → turn off "Send usage statistics", and turn off automatic update checks. This is a **human decision** about a system application; nothing was changed.
3. **Traefik keeps the ability** to reach the internet; it must, in order to publish the port. Its known phone-home features are disabled. No traefik-initiated external flow was seen.
4. **Grafana analytics** in egress mode have no ClickHouse plugin, so the dashboards are empty. Anonymous Grafana access was downgraded from **Admin** (upstream) to **Viewer**.

**Grafana is not open without a login.** Upstream configures Grafana for anonymous Admin, but traefik puts `/analytics` behind CVAT's own authentication (`grafana_conf.yml`, forwardAuth). Checked: `/analytics/` and `/analytics/api/search` return **401** without credentials. What an authenticated CVAT user permitted to open Analytics can do inside Grafana is governed by that anonymous role, hence the downgrade to Viewer in egress mode. The CVAT event logs there include usernames and actions.

**Port binding:** only `127.0.0.1:8080` listens, re-verified after every restart. The upstream `8090` mapping is not published.

## 6. Container licences (from authoritative sources)

**Method:**
- **Upstream licence file at the exact pinned version.** The fetched file is identified by version tag: `traefik v3.6.25`, `opa v1.12.2`, `ClickHouse v23.11.5.29-stable`, `vector v0.26.0`, `postgres REL_15_19`, `redis 7.2.17`, `kvrocks v2.15.0`, `grafana v10.1.2`, `clickhouse-datasource v4.8.2`, and the CVAT clone at `v2.84.0`.
- **Licence text inside the image,** where one ships. Grafana's image ships the AGPL-3.0 text.
- **Running versions,** confirmed by each binary's version output.
- **OCI image labels are unreliable here:**
  - `cvat/ui`'s "Apache-2.0" label describes its nginx base image;
  - `cvat/server`'s version label is the Ubuntu base;
  - `apache/kvrocks:2.15.0` carries the label **`v2.15.0-rc1`**.

| Component | Licence | Obligation to review before redistribution or hosting |
|---|---|---|
| CVAT v2.84.0 | MIT | Keep the notice when redistributing |
| Traefik v3.6.25 | MIT | Keep the notice |
| OPA 1.12.2, ClickHouse 23.11.5.29, Kvrocks 2.15.0, Grafana ClickHouse plugin 4.8.2 | Apache-2.0 | NOTICE and licence retention, change notices |
| Vector 0.26.0 | MPL-2.0 | File-level copyleft: modified Vector source files must be shared if distributed |
| PostgreSQL 15.19 | PostgreSQL Licence | Keep the notice |
| Redis 7.2.17 | BSD-3-Clause | Keep the notice. **Redis ≥ 7.4 changed licence (RSALv2/SSPL), so don't upgrade without review** |
| **Grafana OSS 10.1.2** | **AGPL-3.0** | **Legal review needed** before offering it over a network to others or modifying it. Unmodified, local, internal use, as now, is the low-risk case |
| Docker Desktop (host) | Docker Subscription Service Agreement | **Paid subscription required** for organisations above Docker's size or revenue thresholds; CORE must check its status. Alternative: Docker Engine in WSL2 without Desktop |
| Base OS packages and Python wheels inside the images | Various | **Not audited.** A full SBOM (e.g. Syft) is recommended before any redistribution |

Nothing is redistributed today: images are pulled from their publishers and run locally.

## 7. Resources (Priority E)

Sampled about every 8 s (`docker stats` plus host free memory, 380 samples).

| Phase | Measured |
|---|---|
| Docker Desktop running, CVAT stopped | Host free **2.4–2.8 GB**; Docker VM 0.7 GB |
| Cold start (`up -d`) to API and UI ready | **75 s** (upstream configuration); **81 s** (egress configuration) |
| Idle after start | Containers ≈ 3.0–3.1 GiB; host free ≈ 1.0–1.3 GB |
| Annotation sessions (UI, headless Chrome open) | Containers median **3.13 GiB**, max **3.28 GiB**. Docker VM up to **5.05 GB**. Host free median **0.94 GB**, **minimum 0.21 GB** |
| Export (annotations only, about 105 KB) | No visible change above sampling noise (under 100 MiB) |
| Largest containers | `cvat_server` 582 MiB; 4 RQ workers about 320–340 MiB each; ClickHouse 295 MiB; 4 more workers about 180 MiB each |
| **Lean mode** (ClickHouse, Grafana, quality, consensus and webhook workers stopped) | **≈ 2.24 GiB** (13 containers). UI save and UI export work. The server's event warnings move into Vector retries. Analytics are unavailable |
| `down` / `stop` | 8 s / **17 s**. PostgreSQL, Redis and Kvrocks exit 0. Server, RQ workers and ClickHouse are **killed after 10 s (137)**, so stop only when no request is running |
| Disk | Images about 1.5 GB. CVAT volumes about 100 MB (DB 71 MB, events 26 MB). Clone 267 MB. Acceptance evidence 472 MB, of which 455 MB is the conntrack log; delete when no longer needed |

**Operational recommendation** for a 16 GB laptop:
1. **Annotation is the only heavy workload during a session.** No model inference, training or Docker builds alongside CVAT. Run inference only after `docker compose ... stop`, and if possible quit Docker Desktop.
2. **Close other large applications before starting.** One Chrome window for CVAT; avoid many tabs.
3. **Use lean mode** for annotation-only days, saving about 0.9 GiB.
4. **Cap the WSL VM** (human action, needs `wsl --shutdown`): `%USERPROFILE%\.wslconfig` → `[wsl2]` `memory=5GB`. The VM reached 5.05 GB here, so 5 GB is the floor; test before relying on it.
5. **Stop CVAT at the end of each session.** The data persists.

## 8. Calibration readiness (Priority F)

[`PILOT_CALIBRATION_PROCEDURE.md`](PILOT_CALIBRATION_PROCEDURE.md) §0 now separates four things.

| Kind | Can be done without field imagery? | Status |
|---|---|---|
| Technical workflow calibration | Yes | **Done** (this report) |
| Annotator training: stage A (scenario cards), stage B (tool practice) | Yes: written cards, plus synthetic images for the tool mechanics | Ready; not yet run with people |
| Material-label calibration (stage C) | **No:** needs real permitted photographs | Waits |
| Inter-annotator agreement measurement | **No:** needs real photographs and independent human annotations | Waits; **no score is claimed** |

**Subset recommendation for a 50–100 image pilot:**
- **10–15 images** (2–3 whole loads, at least 2 sites) as the calibration set, **excluded** from the locked validation set. This deviates from guide §9.1's "about 30", so record it.
- The separate ≥ 10% double-annotation sample comes from the locked set and **stays** in it.

## 9. Remaining human approvals

- Legal review of the permission template, and the licence obligations in §6: AGPL Grafana, Docker Desktop subscription, MPL Vector.
- A privacy owner: blurring method, retention, and whether to block Google Fonts and Docker Desktop telemetry (§5).
- Whether to adopt the egress restriction as mandatory (recommended), and whether to adopt lean mode.
- The WSL memory cap (§7).
- Moving the admin credential into an approved password manager.
- The calibration subset size and its exclusion (§8).
- D-042 (§10).
- The full field launch list: [`FIELD_PILOT_LAUNCH_CHECKLIST.md`](FIELD_PILOT_LAUNCH_CHECKLIST.md).

## 10. D-042: recommendation for Anika

**What it establishes:**
- CVAT Community **v2.84.0**, self-hosted on `127.0.0.1`, is the field-pilot annotation tool.
- Images reach CVAT only as metadata-stripped staging copies.
- Exports are converted by `import_cvat.py` into `field-annotation-0.2`, with z-order layers and submission provenance, and 0.1 stays valid.
- It is a tool of the AI and data workstream, not part of the application. `contracts/` is unchanged.
- Changing the CVAT version needs a new entry.

**Alternatives it rejects:**
- **Label Studio Community:** no assignment, reviewer roles, agreement or history in Community.
- **Implicitly, hosted and paid editions:** CVAT Online and Enterprise, Label Studio Cloud.

**Consistency with the field-validation protocol:** consistent.
- Local storage, blind annotation and no model pre-labelling (protocol §9).
- Double annotation and adjudication (§9).
- The append-only provenance the freeze and score tools rely on.
- Protocol §9 and §15.2 already point to it.

**Future compatibility constraints it creates:**
- **Version pin.** The importer validates exports against `labels.json` and expects the v2.84.0 XML layout. A CVAT upgrade needs a re-run of this acceptance test, using the UI-export fixture and `ui/` scripts as the harness.
- **Format.** The canonical format becomes 0.2. The validator, scorer and mask tools depend on its z-order semantics.
- **Docker Desktop** dependency on Windows, with its licensing (§6).
- **The upstream compose file** has internet-reaching defaults that CORE overrides. Each upgrade must re-check the overrides (§5).
- **AGPL Grafana** is bundled.

**Recommendation:** keep D-042 **Proposed** until legal review answers §6. Then accept it with these amendments, written by Anika (this report does not edit the shared record):
1. The egress override (`docker-compose.egress.yml`) is part of the decision.
2. Any CVAT upgrade requires this UI acceptance test to pass again (harness: `datasets/tools/field/cvat/acceptance/`).
3. The admin credential lives in a password manager.
4. Docker Desktop licensing is confirmed, or replaced by Docker Engine in WSL2.
5. Note that the acceptance test found and fixed five converter defects (§3), so a pin without the test is not enough.

## 11. Changes made by this task

**Converter and validator:**
- `import_cvat.py`: groups on different layers handled losslessly.
- `validate.py`: `region_fully_hidden` / `region_mostly_hidden`.
- `fieldlib.py`: `region_visibility`.
- `agreement.py`: original drafts, `pairs_used`, instance counts by `instance_id`.
- `cvat_export.py`: full image-level tag in seeds; groups for shared `instance_id`.

**Deployment:**
- New `datasets/tools/field/cvat/docker-compose.egress.yml`.
- `docker-compose.core.yml` and `cvat.env` unchanged.

**Tests:** 5 new regression tests and one real UI-export fixture. Dataset-tool suite **82/82**; ML suite **77/77**.

**Documents:**
- this report;
- `FIELD_PILOT_LAUNCH_CHECKLIST.md`;
- updates to the workflow guide (§2, §5, §7, new §10), the converter document, the platform decision (§4 licences and admin credential), the calibration procedure (§0, §4) and the indexes.

**Harness:** the scripts used here are copied to `datasets/tools/field/cvat/acceptance/` with relative paths (see its README). Only a login smoke test has been run from that location; the full sequence has not been re-run from there.

**Not changed:** `DECISIONS.md` (D-042 left as is), `contracts/`, the application, the model package, historical results, the CDW-Seg test split.
