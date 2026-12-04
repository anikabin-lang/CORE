# Web Dataset Review Guide (v0.1)

> **Record decisions with the v0.2 process:** [`WEB_DATASET_HUMAN_REVIEW_PROTOCOL.md`](WEB_DATASET_HUMAN_REVIEW_PROTOCOL.md). Don't enter decisions in `review_manifest.csv`. The rejection and privacy advice below still applies.

**For:** the person who decides which web-sourced images may be annotated or used.
**Data:** `C:\core-data\web-acquisition\v0.1\` (outside Git).
**Related:** [`WEB_DATASET_ACQUISITION_REPORT.md`](WEB_DATASET_ACQUISITION_REPORT.md), [`WEB_DATASET_LICENCE_REGISTER.md`](WEB_DATASET_LICENCE_REGISTER.md), [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md).

**Nothing has been relevance-approved by a person.** Every record starts as `pending_human_review`, with no material tags. The agent's triage column and the search topics are suggestions only and are never ground truth.

## 1. What to open

| File | Use |
|---|---|
| `contact-sheets/eligible_*.jpg` | Images whose licence and metadata passed. Grouped by search topic; India-evidence images have their own sheets |
| `contact-sheets/quarantine_*.jpg` | Licence needs legal review. Look, but **do not annotate or use** until cleared |
| `contact-sheets/index.jsonl` | Maps sheet position → `image_id` |
| `licenses/reclassified.jsonl` | Files moved to legal review after download. **Trust the manifest's `licence_category`, not the folder** |
| `manifests/review_manifest.csv` | **Record your decisions here.** Work on it in a copy, or fill it in place. The tool never overwrites it |
| `metadata/records/<image_id>.json` | Source page, author, licence, description. **Never edit** |

## 2. Decisions to record per image

| Column | Values |
|---|---|
| `relevance_decision` | `accept` · `reject` · `unsure` |
| `annotation_suitability` | `polygon` (material regions visible and large enough) · `image_level` (materials identifiable, regions not practical) · `predemolition_component` (intact doors, windows, fixtures, structural parts) · `unsuitable` |
| `material_tags` | Ids from `ANNOTATION_GUIDE.md` §4.1, separated by `+`. Only what you can see |
| `stage` | `post-demolition` · `pre-demolition` · `unknown`. A building being knocked down is often neither: use `unknown` |
| `people_or_plates` | `none` · `present` (recognisable people or number plates) |
| `watermark_or_overlay` | `none` · `watermark` · `date_stamp` · `caption` |
| `reviewer_notes` | Why you rejected, or what is odd. No personal details |
| `reviewer_id`, `reviewed_utc` | Your pseudonym (`rev-XX`) and the UTC time |

## 3. Reject when

- it isn't a real photograph (drawing, render, collage, screenshot, heavy filter);
- there is no visible construction material or waste relevant to CORE;
- it is a historical, war-damage or disaster image where people or victims are the subject;
- a watermark or overlay covers the material;
- it is too blurred, dark or distant to identify anything;
- it duplicates another image (see `similarity_group`). Keep one and note the others.

## 4. Check the licence too

Open the source page for any image you accept, and confirm:
- the licence shown there matches `licence_id`;
- the author is credible as the author. Re-uploads of other people's photos happen, even on Commons;
- there is no deletion notice or permission warning.

If in doubt, mark `reject` with the note "licence doubt".

## 5. People and privacy

Public licences cover copyright, not privacy or personality rights. For `people_or_plates: present`:
- don't use the image until a privacy owner decides;
- if it is annotated, draw `person` / `vehicle_plate` regions (guide §4.4).

## 6. India-context images

- `india_evidence` lists what supports the location: `description` (stated by the uploader), `category` (community-assigned) and `coordinates` (inside a coarse outline of India).
- Trust `description` plus `coordinates` most. Reject the India claim, not necessarily the image, if the picture contradicts it.
- **These are web photographs, not Indian field validation.** They never go into the field pilot, its manifest or its evaluation.

## 7. After review

- Accepted `eligible` images may be staged for CVAT only through a separate, approved path. The field-pilot tools require permission records and must not be used for web images. Annotating web images needs a decision first (acquisition report, "Annotation readiness").
- Splits: keep everything that shares a `grouping_key` or `similarity_group` on the same side. The grouping is inferred and incomplete.
- Web images never enter the locked CODD or CDW-Seg evaluation splits.
