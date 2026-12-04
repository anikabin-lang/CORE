# Annotation Platform Decision: CORE India Field Pilot v0.1

**Status:** proposed ([D-042](../../DECISIONS.md)). CVAT Community v2.84.0 is deployed locally and has been verified end to end with **one generated noise image**.
**Owner:** AI and data (Anika).
**Date:** 2026-12-03.

**No field photographs, annotations or permissions exist.** Nothing below measures annotation quality, and nothing validates the model on Indian data.

## 1. Recommendation

**CVAT Community v2.84.0, self-hosted on this machine and bound to `127.0.0.1`.** It is the only option evaluated that meets four needs with Community features alone:
- polygon-only labels;
- per-label attributes;
- a native export that keeps z-order, groups and every attribute;
- per-job assignment, so annotator B can't see annotator A's work.

That last point was verified on the running instance (§5).

Label Studio Community stays the documented fallback, but only if CVAT's memory footprint becomes unworkable (§6). It would need extra CORE-side tracking for assignment and review, which its Community edition doesn't provide.

## 2. Sources

Official pages read on 2026-12-03:
- docs.cvat.ai:
  - installation (Community);
  - the CVAT XML 1.1 format;
  - the tasks page (label shapes, attributes);
  - shapes, annotation with polygons, masks, grouping, the objects sidebar (z-order);
  - user roles, manual QA, quality control, consensus;
  - dataset import.
- github.com/cvat-ai/cvat: releases, `LICENSE`, `docker-compose.yml`.
- labelstud.io: install, export, PolygonLabels, BrushLabels, Community vs Enterprise comparison.
- github.com/HumanSignal/label-studio: releases, `LICENSE`.

Where the docs were silent, the **CVAT v2.84.0 source** was read at tag `v2.84.0`, commit `a2faa79245d17c8659dacfc0d246e83e981815f2`:
- `formats/cvat.py` (exporter);
- `bindings.py` (export metadata);
- `media_extractors.py` (EXIF);
- `annotation-reducer.ts` (z-layer).

Some claims are taken from the running instance; these are marked **[measured]**.

## 3. Comparison

| Need | CVAT Community v2.84.0 | Label Studio Community 1.23.2 |
|---|---|---|
| **Polygons** | Yes. Points are exported with 2 decimals (`%.2f`) in pixel coordinates. **No holes**: the docs say "CVAT does not support cutting transparent holes in polygons" and suggest layering instead | Yes (PolygonLabels). Points are a **percentage of image size** (0–100), so conversion multiplies by width and height. Holes are not stated |
| **Masks** | Yes: brush/mask shapes, exported as RLE with a bounding box | Yes (BrushLabels), exported as RLE ("only RLE is supported for now") |
| **Restricting a label to one shape** | Yes: "Label shape". Setting `polygon` hides the other manual tools for that label. AI/OpenCV tools stay available | Defined by the labelling-config XML |
| **Attributes** | Per-label select / radio / checkbox / text / number. **Exported on every shape [measured]** | Per-region Choices/TextArea exist in the config language. Whether they survive COCO export is **not stated**; JSON export keeps them |
| **Z-order / overlap** | `z_order` per shape, with "to foreground/background" controls; exported | Not stated |
| **Groups** | `group_id` on shapes; exported **[measured]** | `parentID` hierarchy (a different concept) |
| **Native export** | "CVAT for images 1.1" XML: one file holding labels, attributes, z_order, group_id and source | JSON (all project types), COCO, YOLO, VOC and others |
| **Annotation source** | `source` = manual / semi-auto / auto / file **[measured]**, so AI assistance and seeded shapes can be detected | Predictions are separate objects |
| **Who annotated** | Not per shape. Job meta names the job **assignee and their e-mail**, and the task owner and their e-mail (`bindings.py`) | Annotation `completed_by` is in JSON exports |
| **Assignment and blinding** | Organisation **Worker** role: "access only to the jobs assigned to them" **[measured, §5]** | Community: ❌ assign tasks, ❌ assign reviewers, ❌ project membership, ❌ role-based access control |
| **Review workflow** | Job stages annotation → validation → acceptance, with job states. Reviewers raise **issues** in review mode. Manual QA has no plan restriction in the docs | Community: ❌ reviewer assignment, ❌ comments and notifications, ❌ annotation history |
| **Agreement / quality analytics** | Quality-control analytics: "Available in: CVAT Online, CVAT Enterprise". **Not used.** CORE computes agreement itself (`agreement.py`) | Community: ❌ agreement metrics, ❌ consensus matrices |
| **EXIF orientation** | Applied on ingest (`ImageOps.exif_transpose` in `media_extractors.py`). CORE removes the question by staging pre-oriented, metadata-free PNGs | Not stated |
| **Local deployment** | Docker Compose, 18 containers. Default traefik ports `8080:8080` and `8090:8090` publish on **all interfaces**; CORE overrides this (§4) | `pip install label-studio` or a single container; SQLite or PostgreSQL |
| **Hardware** | Not stated in the docs. **[measured]** about 3.3 GiB across containers (§6) | "minimum of 8GB RAM, but 16GB RAM is recommended"; 50 GB disk for production |
| **Licence** | MIT ("Copyright (C) 2018-2022 Intel Corporation, (C) 2022-2025 CVAT.ai Corporation"); bundled services under their own licences (§4) | Apache 2.0 |

### Limitations of the Community editions

**CVAT Community:**
- Quality analytics, immediate job feedback and ground-truth conflict review are Online/Enterprise only.
- There is no per-shape author.
- Polygons can't have holes.
- Workers can't export their own jobs **[measured: 403]**, so a coordinator account does the exports.

**Label Studio Community:**
- Task and reviewer assignment, project roles, agreement, comments and annotation history are all Enterprise/Starter Cloud only.

## 4. Deployment record (CVAT)

| Item | Value |
|---|---|
| Release | **v2.84.0** (GitHub "Latest", released 24 Nov 2026). Cloned at the tag into `C:\core-data\tools\cvat\v2.84.0`, outside the repository. Commit `a2faa79245d17c8659dacfc0d246e83e981815f2` |
| Compose | Upstream `docker-compose.yml` from that tag, plus the CORE override [`datasets/tools/field/cvat/docker-compose.core.yml`](../../datasets/tools/field/cvat/docker-compose.core.yml) and [`cvat.env`](../../datasets/tools/field/cvat/cvat.env) (`CVAT_VERSION=v2.84.0`) |
| Docker | Docker Desktop 4.65.0, engine 29.2.1, Compose v5.1.0, WSL2 backend (`docker-desktop` distro). VM memory limit 7.43 GiB |
| Network | traefik `ports: !override` → **`127.0.0.1:8080` only**, with no 8090 dashboard port. Verified with `docker compose config`, `docker ps` (`127.0.0.1:8080->8080/tcp`) and `Get-NetTCPConnection` (only `127.0.0.1:8080` listening) |
| Image input | Read-only bind mount of `C:\core-data\field\core-pilot\v0.1\derived\cvat_staging` at `/home/django/share` (connected file share). Originals are never mounted |
| Persistent data | Docker named volumes `cvat_cvat_db`, `cvat_cvat_data`, `cvat_cvat_keys`, `cvat_cvat_logs`, `cvat_cvat_inmem_db`, `cvat_cvat_events_db`, `cvat_cvat_cache_db`. They live in Docker Desktop's WSL disk, outside the repository |
| Admin | `core-admin`, with **no e-mail**. **Password rotated on 2026-12-03** ([acceptance report §4](CVAT_ACCEPTANCE_REPORT.md)). It is stored only in Windows Credential Manager (generic credential `CORE/cvat/core-admin`). The earlier plaintext file was restricted, then deleted |
| State after verification | All smoke-test projects, tasks, organisations and users deleted. 0 projects, 0 tasks, 1 user **[measured]**. Docker Desktop was **started for this work** (it had been stopped). CVAT was **stopped** afterwards (`docker compose … stop`) to free memory; its data persists |

### Image digests [measured: `docker image inspect`]

| Image | Digest |
|---|---|
| `cvat/server:v2.84.0` | `sha256:db57fd80c929b8a2c6ae875a5781a5750b73397495121cdd6d736ff3fc04b51c` |
| `cvat/ui:v2.84.0` | `sha256:bd20650bcedda42c0fd143795726e97e7d0897b496c805e35354932614e61463` |
| `postgres:15-alpine` | `sha256:f7d23353e1b15400d22ebe31189f4d314b87a4c129cc400c8c2d8d4ca127bf81` |
| `redis:7.2.17-alpine` | `sha256:2f66de68111e64c3927859f158f8e666066dae2b97d9f82770a6f37a5aa1c335` |
| `apache/kvrocks:2.15.0` | `sha256:0192707bd335ad546d8ec7826b1553b674fff27d6cea4195e22c0f1adbdbea40` |
| `traefik:v3.6` (floating tag) | `sha256:31267173a15b4944e797a76ffd9c419707c8d8b32fe5b610f80cd0cfa05f372d` |
| `openpolicyagent/opa:1.12.2` | `sha256:b1400dba9c2356292d8229cbceddcd95158c7d2a8e1f53947ae3bd8e70478b61` |
| `clickhouse/clickhouse-server:23.11-alpine` | `sha256:731d490d85e5572ad2f519f0e467d8dc604bf692cb52541434e612a9747c1cf4` |
| `timberio/vector:0.26.0-alpine` | `sha256:13779856a8afe8240a1549208040dec12a50cd9b9d98b577d9327d2c212499d8` |
| `grafana/grafana-oss:10.1.2` | `sha256:63854c5592bab6c7b8ac2ceb35b420925465eb24ef05f2402e4cb805253efb46` |

**Licences of the bundled images**, verified on 2026-12-03 from the upstream licence files **at the pinned versions**, plus the image's own copy where one ships ([acceptance report §6](CVAT_ACCEPTANCE_REPORT.md)):

| Component (version actually running) | Licence |
|---|---|
| CVAT server and UI v2.84.0 | MIT |
| Traefik **v3.6.25** (tag `v3.6` floats) | MIT |
| Open Policy Agent v1.12.2 | Apache-2.0 |
| ClickHouse 23.11.5.29 | Apache-2.0 |
| Apache Kvrocks 2.15.0 (image label says `v2.15.0-rc1`) | Apache-2.0 |
| Grafana ClickHouse data-source plugin v4.8.2 | Apache-2.0 |
| Vector v0.26.0 | MPL-2.0 |
| PostgreSQL 15.19 | PostgreSQL Licence |
| Redis 7.2.17 | BSD-3-Clause |
| **Grafana OSS v10.1.2** | **AGPL-3.0** (the licence text is in the image) |

Obligations needing legal review are listed in the acceptance report §6.
- **AGPL Grafana** matters if it is modified or offered over a network.
- **MPL Vector** matters if Vector is modified and distributed.
- **Docker Desktop** needs a paid subscription for larger organisations.

`traefik:v3.6` and `postgres:15-alpine` are moving tags. To reproduce exactly, pull by digest: `image@sha256:...`.

The first `docker compose pull` failed once with a Docker Hub TLS handshake timeout. `docker compose up -d` then pulled successfully.

### Installed dependencies

**On the host:** nothing new was installed. Docker Desktop, WSL2, Git and Python 3.14 were already present.

**Used by the CORE tools:** the Python packages Pillow, numpy, PyYAML, defusedxml 0.7.1 and jsonschema 4.26.0, all already present in the user site (`ENVIRONMENT_PREFLIGHT.md`). jsonschema is optional: without it, only the structural schema check is skipped.

## 5. Verified behaviour [measured on the running instance]

Everything here used **one generated 240 × 180 noise image**, not a photograph. All objects were deleted afterwards.

1. **The CORE label configuration is accepted as is.** `labels.json` has 26 polygon labels plus one `image_level` tag, 27 labels in all.
2. **Shapes created through the API export as expected.**
   - Each polygon carries `source="manual"`, `z_order`, `group_id`, and **every** attribute, including defaults.
   - Values are newline-separated in `<meta>`.
   - The export holds the owner username and e-mail (here empty) and a `localhost` URL.
3. **The importer reads that real export with 0 errors.** Two real exports are kept as test fixtures in `datasets/tools/tests/fixtures/cvat/`.
4. **The adjudication seed round-trips without changes.** Canonical file → `cvat_export.py annotations` → CVAT upload ("CVAT 1.1") → export → canonical gives identical regions. Shapes come back with `source="file"`, which the importer accepts only in an adjudicated pass.
5. **Blinding.** In an organisation, annotator B (role Worker) saw **0 jobs** and got **403** on annotator A's job and task annotations. A saw only their assigned job. Neither Worker could start an export (403).
6. **Connected share.** Tested with a scratch folder mounted in place of the pilot staging directory, then restored.
   - The mount is read-only inside the container: a write was refused.
   - A task created from `b01/<image_id>.png` has `storage: share`. No image file was copied into `cvat_data`, which grew 356 → 500 KB of metadata only.
   - Frames are named `b01/<image_id>.png`. A seed file using bare `<image_id>.png` names still matched (6 of 6 shapes after upload), and the export keeps the `b01/` prefix, which the importer strips.
   - CVAT does make **compressed chunk and preview copies** of the frames in its cache volumes (`cvat_cache_db`, `cvat_data`). These derive from the metadata-free staging copies and stay in the local Docker volumes. Deleting the task removes them.

## 6. Memory and disk [measured]

| | Value |
|---|---|
| Container memory, steady state after start and smoke test (`docker stats`) | `cvat_server` 458 MiB; 8 RQ workers 185–353 MiB each (about 2.1 GiB); clickhouse 382 MiB; grafana 126 MiB; postgres 62 MiB; others < 35 MiB each. **Total ≈ 3.3 GiB** |
| Host free physical memory | **3.9 GB before** starting Docker and CVAT → **1.0 GB after** (15.3 GB total, other applications open) |
| Image disk | ≈ 1.5 GB uncompressed (`cvat/server` 0.71 GB) |
| Volumes after the smoke test | ≈ 87 MB (`cvat_db` 70 MB, events 15 MB) |
| Disk free on C: | 81 GB |

**Assessment:** it works on this laptop, but memory is tight. Annotation in Chrome adds browser memory on top.

- **Before a session:** close other large applications.
- **Option (not applied): limit the WSL VM** with `%USERPROFILE%\.wslconfig` → `[wsl2]` `memory=6GB`. This needs `wsl --shutdown`, which stops Docker.
- **Option (not tested): run without the analytics trio** (`cvat_clickhouse`, `cvat_vector`, `cvat_grafana`, about 0.5 GiB). The CVAT server ships events to vector, so test this before relying on it.
- **Stop CVAT when not annotating:** `docker compose ... stop`. Data persists in the volumes.

Label Studio needs one process instead of 18 containers, but its docs still recommend 8–16 GB. Switching only makes sense if CVAT can't run alongside the browser. If that happens, record the measured failure here and in D-042 **before** switching.

## 7. Privacy

- **No hosted services.** CVAT Online, Label Studio Cloud and image hosting are not used. Images reach CVAT only through the read-only share.
- **Only CORE staging copies reach CVAT.** They are:
  - named `<image_id>.png`;
  - EXIF-oriented, with EXIF, GPS, XMP and ICC removed;
  - made from the privacy-filtered derivative when one exists.

  Images without `permission_status: granted` or without a privacy review are refused at staging.
- **CVAT exports contain usernames and e-mails** (owner, assignee).
  - The importer never copies `<meta>` into canonical files.
  - The raw export is archived only under `provenance/restricted/cvat_exports/`.
  - A test asserts that no `@`, owner username or URL reaches the outputs.
- **Accounts use pseudonyms** (`ann-XX`, `rev-XX`). Organisation invitations need an e-mail, so use a non-routable `ann-xx@core-pilot.invalid`. CVAT registration requires non-blank first and last names: use `pseudonym` / the id.
- **Docker Hub access is needed only to pull images.** Outbound traffic from the running CVAT was **not audited**. If that matters, add a Windows Firewall rule or disconnect the network during annotation sessions. Annotation doesn't need the internet.
- **Exports**: export **annotations only** (`save_images=false`). If an export contains `images/`, the importer warns, ignores them, and never extracts them.

## 8. What was not done

- **No real annotation session.** No human has used the UI yet, so UI ergonomics are unverified, especially z-layer handling and polygon drawing speed on 12 MP images.
- **The UI for `__undefined__` selects was not checked.** It is the blank option that forces a choice for `unknown.reason` and `segmentation_status`. The importer rejects any shape left at `__undefined__`.
- **No HTTPS.** Not needed while bound to localhost. A networked deployment would need its own decision.
- **Analytics** were not disabled and their resource use was not tuned.
