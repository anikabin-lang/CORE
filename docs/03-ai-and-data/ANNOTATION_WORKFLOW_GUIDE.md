# Annotation Workflow Guide: CORE India Field Pilot v0.1 (CVAT Community v2.84.0)

**Who this is for:**
- **coordinator:** runs CVAT, stages images, exports, imports;
- **annotators:** `ann-XX`;
- **reviewer/adjudicator:** `rev-XX`.

**Read first:**
- [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md) v0.1, the labelling rules (this guide only covers how to apply them in CVAT);
- [`ANNOTATION_CONVERTER.md`](ANNOTATION_CONVERTER.md);
- [`PILOT_CALIBRATION_PROCEDURE.md`](PILOT_CALIBRATION_PROCEDURE.md).

**Status:**
- The workflow is ready. CVAT runs locally and has been verified end to end with one generated noise image.
- **No field photographs, permissions or annotations exist yet.** Steps 3 onwards wait for them.

## 1. Roles and rules

| Role | CVAT account | CVAT organisation role | May |
|---|---|---|---|
| Coordinator | `core-admin` (or a `coord-XX` Maintainer) | Owner / Maintainer | Create projects and tasks, assign jobs, export, run the CORE tools |
| Annotator A, B, … | `ann-XX` (e.g. `ann-A1`) | **Worker** | See and edit **only jobs assigned to them**. Can't export (verified: 403) |
| Reviewer / adjudicator | `rev-XX` | Worker, with jobs in the validation stage assigned to them (a Supervisor only if they also manage assignments) | Review, raise issues, adjudicate |

- **The reviewer is never the annotator of the same submission.** The validator rejects `self_review`.
- **For a double-annotated image, annotator B is a different person from A.** The validator rejects `double_annotation_not_independent`.
- **Accounts are pseudonymous.**
  - Username = the pseudonym.
  - E-mail = `ann-xx@core-pilot.invalid`. It is non-routable; invitations require some e-mail.
  - First and last name = `pseudonym` / the id, because registration rejects blanks.
- **Real names live only in the restricted register** (`provenance/restricted/`).
- **Never** use the model `v0.1-e2-s123` to pre-label pilot images (protocol §9). Other AI tools (SAM, OpenCV) only with the coordinator's agreement. Declare them in the submission record; every assisted shape gets full human review.

## 2. Start and stop CVAT (coordinator)

```
cd C:\core-data\tools\cvat\v2.84.0
docker compose --env-file C:\Users\anika\Desktop\CORE\datasets\tools\field\cvat\cvat.env ^
  -f docker-compose.yml -f C:\Users\anika\Desktop\CORE\datasets\tools\field\cvat\docker-compose.core.yml ^
  -f C:\Users\anika\Desktop\CORE\datasets\tools\field\cvat\docker-compose.egress.yml up -d
```

- **Egress restriction:** always include `docker-compose.egress.yml` ([acceptance report §5](CVAT_ACCEPTANCE_REPORT.md)).
  - Without it, OPA and Grafana contact GitHub and grafana.com at every start.
  - Switching it on or off changes the network, so run `... down` first. Volumes are kept.
- **Readiness:** about 75–80 s from start until the UI answers. Open **http://localhost:8080** in Chrome, the only supported browser.
- **Binding check:** `Get-NetTCPConnection -State Listen -LocalPort 8080` must show `127.0.0.1` only.
- **Stopping:** use the same command, ending in `stop` instead of `up -d`. It takes about 17 s and data persists.
  - The server and RQ workers are killed after 10 s (exit 137); PostgreSQL and the Redis stores stop cleanly.
  - **Stop only when the Requests page shows no running export or import.**
- **Memory:** CVAT needs about 3.1–3.3 GiB, and the Docker VM grew to about 5 GB during annotation.
  - Before a session, close other large applications.
  - Never run model inference or training alongside CVAT.
  - Optional **lean mode**, saving about 0.9 GiB (tested; analytics stop working):
    `docker stop cvat_clickhouse cvat_grafana cvat_worker_quality_reports cvat_worker_consensus cvat_worker_webhooks`
    - This lasts for the session only: any later `up -d`, or a Docker Desktop restart, starts them again (`restart: always`).
- **Admin password:** it is in Windows Credential Manager (generic credential `CORE/cvat/core-admin`), **not** in a file. Never write it to disk, a script or a log.
- **Fresh machine:** follow the [manual setup](#9-manual-setup-on-a-fresh-machine).

## 3. One-time project setup (coordinator)

1. **Create the organisation** `core-pilot` (top-left organisation menu). Invite each account with role **Worker**.
2. **Create the project** `core-field-pilot-v0.1`:
   - In **Labels → Raw**, paste the contents of `datasets/manifests/field/pilot-v0.1/cvat/labels.json` and save. Don't edit labels in the UI.
   - Any change must come from `cvat_export.py labels`. The importer refuses exports whose labels differ (`label_config_mismatch`).
3. **Check the labels.**
   - Every label shows shape **Polygon**, apart from `image_level`, which is **Tag**.
   - Each material label has its subtype select, `object_type`, `occlusion`, `truncated`, `surface_obscured`, `label_confidence`, `boundary_uncertain`, the eight `hz_*` checkboxes and `notes`.

## 4. Per batch: stage images and create tasks (coordinator)

1. **Prerequisites** (readiness checklist stages 1–3):
   - the manifest is built and validated with 0 errors;
   - permissions are granted;
   - the privacy review is done.
2. **Stage the batch:**
   ```
   python datasets/tools/field/cvat_export.py stage --manifest <manifest.jsonl> --batch-id b01 [--image-ids ids.txt]
   ```
   - This writes `derived/cvat_staging/b01/<image_id>.png` (oriented, metadata-free) and `provenance/cvat/staging-b01.jsonl`.
   - Read the `refused` list. Fix the cause; never work around it.
3. **Choose the double-annotation sample.** At least **10% of the batch's images, spread across sites** (guide §9.2). Use `--image-ids` to stage nothing extra; the sample is a subset of the same batch.
4. **Create tasks in the project** (Tasks → +), using **Select files → Connected file share → `b01/`**. Tasks:
   - `b01-primary-annA1`: the images annotator A is assigned;
   - `b01-independent-annB2`: **only** the double-annotation sample, assigned to annotator B. Created from the share, **never** from A's annotations.

   Task settings:
   - image quality 100;
   - **no overlap**;
   - "Use zip chunks" left at its default;
   - segment size such that **one job = one annotator's work package**, e.g. 25 images.
5. **Assign each job** to its annotator. Note the task and job ids from the URL `…/tasks/<task>/jobs/<job>`.

## 5. Annotating (annotators)

**Before your first production job,** complete the calibration exercise ([`PILOT_CALIBRATION_PROCEDURE.md`](PILOT_CALIBRATION_PROCEDURE.md)).

1. **Polygons only.** Pick the label first. The polygon tool is the only manual tool offered.
   - Close the polygon with **N** or a double-click.
   - Edit points with Shift-click.
2. **Draw back to front.**
   - Draw the large background region first (e.g. `soil_fines`, a `mixed` pile, the `ignore_container` truck bed).
   - Then draw the objects on top of it, and bring each one to the front: object menu **⋮ → To foreground**, or **`+`**.
   - Check the **Layer stack** panel (sort by *Layer*) before saving.
     - In the acceptance test, a mis-click on the neighbouring **To background** item buried a block under the soil region.
     - The importer now refuses a region that is fully hidden by higher layers (`region_fully_hidden`) and warns when more than half of it is hidden.
   - Two overlapping shapes on the **same** layer are rejected at import. CVAT gives new shapes the current layer, so this step is required.
   - CVAT polygons have **no holes**. A region with something inside it is the outer shape plus the inner shape on a higher layer.
3. **Shared edges** between neighbouring regions: use *Snap to contour*, or place points on the neighbour's edge. A small overlap on the same layer is reported. Sharing an edge exactly is fine.
4. **One object split by an occluder** (e.g. a pipe crossed by a bar): draw both parts, select them, and group them with **G**. Groups must have the same label and the same attributes.
5. **For every material region, set:**
   - the **subtype** (leave `unknown` rather than guess);
   - `object_type` (`object` for a countable item ≥ 32 × 32 px, otherwise `region`);
   - `occlusion`, `truncated`, `surface_obscured`;
   - `label_confidence = uncertain` when unsure;
   - `boundary_uncertain` when the edge is unclear.

   **Ignore CVAT's own "occluded" toggle.** The `occlusion` attribute is what counts.
6. **`unknown`:** always choose a `reason`. Choose a `best_guess` only if you have one; it is never used as ground truth.
7. **`mixed`:** `mixed_components` is a comma-separated list of material ids, e.g. `masonry_brick, concrete`. Also set `dominant_component`.
8. **Hazard flags** are the `hz_*` checkboxes **on the material region**: e.g. `concrete` + `fibre_cement` + `hz_asbestos_suspect`. A flag means "specialist must look". It is never a confirmation, and an unticked box never means safe (guide §5). Every `glass` / `tube_lamp` also gets `hz_mercury_lamp`.
9. **Privacy:** draw `person` and `vehicle_plate` regions over people and plates (guide §4.4).
10. **Every image gets exactly one `image_level` tag** (Tag tool):
    - `segmentation_status`: complete, partial or not_feasible;
    - `extra_materials_present` for visible materials you did not segment;
    - `not_feasible_reason` when applicable.
11. **`notes`:** never names, phone numbers, addresses, plates, coordinates or links. The importer rejects them.
12. **Finish:** set the job state to **completed** and tell the coordinator. **Do not** continue editing after the coordinator has exported your submission.

## 6. Submission, review and import (coordinator, reviewer)

Each **submission** is one export of one job, plus one submission record. Imports never overwrite: every changed export becomes a new revision, and the previous one is kept.

1. **Export the submission (draft).** Job → Export job dataset → format **CVAT for images 1.1** → **Save images: off**. Save it outside Git, e.g. `C:\core-data\field\core-pilot\v0.1\provenance\restricted\cvat_exports\incoming\`.
2. **Write the submission record** from [`templates/cvat_submission.template.json`](../../datasets/manifests/field/pilot-v0.1/templates/cvat_submission.template.json):
   - `annotation_pass: primary` (or `independent`), `annotator_id`, `review_status: draft`;
   - `cvat_task_id`, `cvat_job_id`, `batch_id`, `assistance`;
   - optionally `image_ids`: the images assigned to that job. The import then checks that the export holds exactly those.

   **Always export per job.** A task export covering several jobs is refused, because it may mix annotators.

   Store it in `provenance/cvat/submissions/`.
3. **Import:** `import_cvat.py … --dry-run`. Read the report. If it shows **0 errors**, run it again without `--dry-run`.
   - Fix errors in CVAT, in the annotator's job, then re-export.
   - The rejected export is not imported, and nothing partial is written.
4. **Review.**
   - Move the job to stage **validation** and assign it to the reviewer.
   - The reviewer checks every shape against the guide and raises **issues** (Issue tool). Annotators resolve issues in stage *annotation*, then it goes back for validation.
   - When the reviewer is satisfied, set stage **acceptance**, state completed.
5. **Import the reviewed version.** Export again and write a new record with `review_status: reviewed`, `reviewer_id: rev-XX` and `reviewed_at` (UTC). Import it.
   - It becomes **revision 2** of the same annotation chain.
   - Revision 1, the annotator's original submission, stays on disk untouched.
   - If the reviewer or a corrector changed shapes, r2 holds those edits under annotator A's `annotator_id` with `reviewer_id` set. Compare r1 with r2 to see exactly what review changed.
   - A job in validation is usually assigned to the reviewer. The importer therefore accepts the reviewer as the export's assignee for a `reviewed` record.
6. **The independent pass (B) is imported as a draft and normally not reviewed.** It exists to measure agreement and feed adjudication.

## 7. Double annotation and adjudication

1. **Wait for both drafts.** After A's and B's drafts are imported, run:
   ```
   python datasets/tools/field/agreement.py --annotations <field-root>\derived\annotations --manifest <manifest.jsonl>
   ```
   This gives per-label IoU, `mixed`/`unknown` disagreement and hazard-flag disagreements. The thresholds are **provisional**: they mark images for attention and do not pass or fail anyone.
2. **The reviewer compares A and B** image by image: CVAT side by side, or the masks from `make_masks.py`. Every disagreement becomes a row in `reviews/adjudication/reviewer_adjudication.csv` ([template](../../datasets/manifests/field/pilot-v0.1/templates/reviewer_adjudication.template.csv)), recording:
   - the type, both labels and the decision;
   - the **reason** and the guide section;
   - the submission ids of A and B.

   **Any hazard-flag difference is always adjudicated.**
3. **Create the adjudication task**, e.g. `b01-adjudication-revR1`, from the share with the sample's images. Then seed it:
   ```
   python datasets/tools/field/cvat_export.py annotations --register <staging-b01.jsonl> --out seed.xml <A's or B's revision files>
   ```
   In the adjudication job: Menu → **Upload annotations** → format **CVAT 1.1** → attach `seed.xml` → OK.
   - CVAT 2.84 offers **Import mode: Replace / Append** and asks "Replace existing annotations?". Use **Replace**, and only in the new adjudication job, never in A's or B's job.
   - The seed carries all image-level fields (`segmentation_status`, `extra_materials_present`, …) and keeps multi-part objects grouped.
4. **The reviewer edits the seed** to the adjudicated answer and completes the job.
5. **Export and import the adjudication** with a record that has:
   - `annotation_pass: adjudicated`, `review_status: adjudicated`;
   - `annotator_id` = the annotator whose submission seeded the task;
   - `reviewer_id` = the adjudicator, plus `reviewed_at`;
   - `derived_from` = [A's submission id, B's submission id];
   - `adjudication_id`.
6. **Finish the log.** Fill `resulting_annotation_id`, `resulting_revision` and `resulting_submission_id` in the adjudication CSV.

   **The adjudicated revision becomes the reference** (protocol §9). A's and B's originals stay as they were.

## 8. After import

```
python datasets/tools/field/validate.py --manifest <manifest.jsonl> --annotations <field-root>\derived\annotations
python datasets/tools/field/make_masks.py <field-root>\derived\annotations\<image_id>\<file>.json
```

- **Validator:** 0 errors, and every image has a reviewed or adjudicated reference before readiness stage 5.
- **Masks:** derived for inspection or later tooling. The vector files stay authoritative.
- **Then** continue with the readiness checklist (split → freeze → blind inference → score).

## 9. Manual setup on a fresh machine

Requirements:
- Windows 10 2004+ or 11;
- WSL2 and Docker Desktop with the WSL2 backend (both need admin rights and may need a restart);
- Git;
- about 4 GB RAM free;
- about 3 GB disk for images.

```
wsl --install                              # admin; restart if asked (skip if `wsl --status` already shows version 2)
# install Docker Desktop for Windows, enable the WSL2 backend, start it
git clone --depth 1 --branch v2.84.0 https://github.com/cvat-ai/cvat.git C:\core-data\tools\cvat\v2.84.0
cd C:\core-data\tools\cvat\v2.84.0
docker compose --env-file <CORE>\datasets\tools\field\cvat\cvat.env -f docker-compose.yml ^
  -f <CORE>\datasets\tools\field\cvat\docker-compose.core.yml -f <CORE>\datasets\tools\field\cvat\docker-compose.egress.yml up -d
docker exec -it cvat_server bash -ic "python3 ~/manage.py createsuperuser"    # username core-admin, leave e-mail empty
# store the password only in a password manager / Windows Credential Manager (CORE/cvat/core-admin), never in a file
docker image inspect --format "{{index .RepoDigests 0}}" cvat/server:v2.84.0 # compare with the platform decision §4
```

- **Digest mismatch:** if a digest differs from the [recorded ones](ANNOTATION_PLATFORM_DECISION.md#image-digests-measured-docker-image-inspect), record the new digest before using the instance.
- **Data stays on the machine:** don't use CVAT Online, Label Studio Cloud or any hosted copy for pilot images.

## 10. UI details verified in the acceptance test (2026-12-03)

These were verified with scripted browser input, on synthetic images only. See [`CVAT_ACCEPTANCE_REPORT.md`](CVAT_ACCEPTANCE_REPORT.md).

- **Sign-in** has two steps: the username first, then the password field.
- **The toolbar** offers only the polygon tool, the tag tool (which offers only `image_level`) and the AI/OpenCV tools. Rectangles, polylines, points and masks are absent, because the label shapes are polygon-only.
- **Avoid the canvas corners when placing vertices.** The floating layer-stack button (bottom right) and the `^` button (bottom centre) swallow clicks.
- **Grouped parts (G) may sit on different layers.** That's normal when each is brought forward. They import as separate regions sharing one `instance_id`, with the warning `group_parts_on_layers`.
- **Completing a job:** Menu → **Change job state → completed**, then confirm with **Continue**.
- **Coordinator export:** Menu → **Export job dataset**. The defaults are format *CVAT for images 1.1*, Save images *off*; keep them.
  - The notification links to the **Requests** page.
  - On the finished request card, open **⋮ → Download**.
- **Reviewer:** a job in stage *validation* opens in the **Review** workspace.
  - Raise issues with the issue tool: drag a box, type a comment, then **Submit**.
  - Make corrections in the **Standard** workspace (workspace selector, top right).
  - Finish with **Change job state → completed**.
- **Issues and comments are not part of the annotation export.** They stay in CVAT. Record each issue's outcome in the adjudication log (`reason`), or summarise it in the review submission's `notes`.
- **Mixed components** are stored in taxonomy order, not typed order. The list is a set; dominance is `dominant_component`.

