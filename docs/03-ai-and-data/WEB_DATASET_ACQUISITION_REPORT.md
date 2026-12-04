# Web Dataset Acquisition Report (v0.1)

**Dates:** 2026-12-03 to 2026-12-04 · **Owner:** AI and data (Anika).
**Related:** [`WEB_DATASET_LICENCE_REGISTER.md`](WEB_DATASET_LICENCE_REGISTER.md) · [`WEB_DATASET_REVIEW_GUIDE.md`](WEB_DATASET_REVIEW_GUIDE.md)

## Bottom line

- **439 photographs were downloaded** from Wikimedia Commons: 409 eligible by licence and metadata, 30 quarantined for legal review.
- **They are much noisier than the count suggests.** On the agent's visual pass, **at most 211 of the 409 eligible images look usable** (111 for polygons, 96 for image-level labels, 4 as components) and **198 look unsuitable**. This is triage, **not human review**, and 211 is an upper bound: it still includes some war or disaster scenes with people as the subject, and municipal paper and plastic bales that aren't C&D waste.
- **Nothing is approved, labelled or trained on.** This is supplementary web data, **not** an Indian field dataset, and it validates nothing about the model on Indian data.

## 1. Sources investigated

| Source | How accessed | Result |
|---|---|---|
| Wikimedia Commons | Official Action API (categories and searches), original files from `upload.wikimedia.org` | Main source |
| Zenodo | Record exports and byte-range file access only | RECONMATIC patches taken; conveyor series assessed, not taken |
| Other repositories (Mendeley, Roboflow, ReCoDeWaste, arXiv, IEEE DataPort) | Web search and existing audit | No new download ([register §6](WEB_DATASET_LICENCE_REGISTER.md)) |
| Search engines | Discovery of source pages only | No image or thumbnail scraping |

## 2. Numbers

| | Count |
|---|---|
| Candidate records discovered (Commons) | **5,836** |
| Rejected on licence or metadata (kept in `rejected/rejected_records.jsonl`) | 4,573 |
| Passed the metadata filter | 1,265 (459 eligible, 804 need review, 2 prohibited) |
| **Images downloaded** | **439** |
| Eligible for research training (licence and metadata only) | 409 |
| Quarantined files | 30 (25 fetched as share-alike or similar; 5 moved after download, §2a. 3,692 records overall need legal review) |
| Download failures | 1 (did not decode) |
| Eligible, agent triage "unsuitable" | 198 |
| Exact duplicates among downloads | 0 |
| Near-duplicate pairs / uncertain pairs | 4 / 4 |
| Exact or near matches with CODD or CDW-Seg | 0 |

**Target check:** at least 1,000 candidates (met). 300–500 eligible unique downloads (met by count: 409; **not met by relevance**: at most about 211).

### 2a. Five files reclassified after download

A final check of the categories of every downloaded file found five whose licence Commons had not confirmed: three US Department of Defense images tagged "check needed" and two Flickr bot imports with no review. They are now `requires_legal_review`. The rules and tests were extended. The immutable records and the files were not edited or moved: the override is `licenses/reclassified.jsonl`, which all reports apply. **These five files still sit in `originals/`**, so select by category, not by folder.

## 3. Material and scene distribution

**By search metadata, eligible images the agent did not mark unsuitable (211; topics overlap).** These are keyword suggestions, **not verified material labels**:

| Topic | Images | Topic | Images |
|---|---|---|---|
| Mixed debris | 129 | Timber | 14 |
| Concrete | 31 | Reusable components | 10 |
| Metal | 28 | Soil, fines, plaster | 9 |
| Brick, masonry | 22 | Tiles, ceramics | 4 |
| Incoming loads, skips | 20 | AAC, fly-ash | 3 |
| Plastic | 20 | Glass | 3 |
| Recycling facility | 15 | Stone | 1 |

**What the pictures show:**
- **Good material:** demolition rubble piles, concrete with rebar, loaded skips and trucks, a few close-ups of tiles, bricks and glass, sorting plants.
- **Common noise:** storm and vegetation debris, beach and river litter, empty skips and bins, intact buildings, ceremonies and portraits, historical black-and-white scenes, excavation without waste, crushed cars, household recyclables, two charts.
- **Repetition:** several photo series (one house demolition, one plastics facility, workers sorting rebar) contribute many similar views. 21 inferred series have three or more images; perceptual hashing catches only near-identical frames.

## 4. India-specific images

**Images with India provenance verified by a person: none.**

Some sources *state* or imply an Indian location. These claims come only from the source, never from appearance:

| Eligible downloads by what the source records | Count |
|---|---|
| Uploader's description **and** community category | 6 |
| Community category only | 8 |
| Community category and coordinates | 6 |
| Description and coordinates together | 0 |
| **Total with any evidence** | **20** |

- Only **6** include the uploader's own description.
- Agent triage of the 20: 5 polygon, 10 image-level, 5 unsuitable.
- Across all candidates, 674 records carry some India evidence.
- Most quarantined downloads (about 25 of 30) also carry India evidence, but they can't be used.

- **Mostly not waste.** The usable India images are largely **new brick stacks, kilns and construction**, not demolition debris.
- **Delhi-NCR debris is essentially absent.**
- **Kota stone, vitrified-tile waste, AAC waste and fibre-cement waste: not obtained.**
- **Licensing is the main limit.** Most Indian uploads on Commons are CC BY-SA.
- The coordinate check uses a coarse outline of India and is only supporting evidence.

## 5. RECONMATIC (Zenodo 23563446)

| Item | Finding |
|---|---|
| Licence | CC BY 4.0 (record export and README) |
| Contents | Nested archive: 9.55 GB of 4,916 photographs of single fragments on a contrasting background, plus 99 MB of 4,085 patches (200 × 200 px) |
| Downloaded | **Patches only**, under `public/reconmatic/v1.2/`. All 4,085 match the authors' SHA-256 list |
| Annotations | Class by folder (AAC, asphalt, ceramics, concrete). No masks or boxes |
| Overlap | 0 exact or near matches with CODD or CDW-Seg |
| Leakage warning | 7 near-duplicate pairs inside the set; 4 cross the authors' train/test split |
| Not Indian | Czech laboratory images |

**Use:** texture and classification experiments only, never scene evaluation. The 9.55 GB source photos are deferred for a human decision.

## 6. Annotation readiness

- **Suitable for CVAT polygon annotation, pending human review:** about **111** eligible images. Image-level only: about 96. Component recognition (pre-demolition): about 4.
- **They can't go through the current field pipeline.** `cvat_export.py`, the importer and `annotation.schema.json` require field image ids (`fimg-…`) and permission records, which web images don't have and must not fake.
- **Needed before annotating, for approval:**
  1. a web-image id and manifest path in the converter and schema, as a new format version; or
  2. a separate CVAT project with its own export path.
  No schema was changed in this task.
- **Review manifest:** `manifests/review_manifest.csv`, with blank human columns and the agent triage in its own column. The agent rewrote this file twice (to add the triage, then to apply the five reclassifications), each time after checking it held no human decisions. Any further agent annotation should go to a separate file.

## 7. Partitioning

All web images are supplementary training candidates only. None is added to CODD or CDW-Seg evaluation splits, and the locked CDW-Seg test split was not accessed. Group by `grouping_key` (author and numbered title series) and `similarity_group`. Both are inferred and incomplete, so never split web images randomly.

## 8. Storage

| Location | Size |
|---|---|
| `C:\core-data\web-acquisition\v0.1\` (originals 1.5 GB, quarantine 79 MB, metadata and sheets) | 1.6 GB |
| `C:\core-data\public\reconmatic\v1.2\` | 200 MB |
| Free on C: afterwards | 61 GB (the brief's 99 GB figure was out of date) |

Originals are byte-for-byte as served. Only contact sheets are derived copies. Source-stated coordinates stay in external metadata, not in Git.

## 9. Method, rate limits and retries

`datasets/tools/web_acquisition/`:

| Tool | Role |
|---|---|
| `commons.py`, `zenodo.py`, `reconmatic.py` | Source adapters and metadata collection |
| `licence.py`, `relevance.py` | Licence classifier; stage-1 filter and India evidence |
| `download.py` | Capped, verified, resumable downloader; checksum verifier |
| `dedup.py` | Duplicates and quality flags |
| `review.py` | Review manifest and contact sheets |
| `report.py` | Summary, licence registry, repository manifest |

**Limits:**
- One request at a time.
- Wikimedia: at least 1 s apart; media throttled below 25 Mbps.
- Zenodo: `Crawl-delay: 10`.
- 429/503: obey `Retry-After`, with an exponential floor, and slow the host down after a 429.
- 401/403: stop.
- Every request made through the client is logged to `logs/requests.jsonl`, with IP addresses removed from error text. A few exploratory and diagnostic requests (including two to `upload.wikimedia.org` while diagnosing the throttling) bypassed the client and are not in the log.

**Selection caps:** 25 per author, 8 per numbered series, 60 per query, 10% disaster or conflict images.

**Observed:** 26 throttled API requests during collection (all completed on retry) and 8 throttled media requests before a contact was supplied.

**Download interruption:** the first full download was stopped by the system for low memory at 439 files. The eligible set was already complete; the remaining 95 planned quarantine files were deliberately not fetched.

**Reproducing:** environment variables `CORE_DATA_ROOT`, `PYTHONUTF8=1` and `WA_WIKIMEDIA_CONTACT` (without it, media requests are throttled with HTTP 429). Run order: [`datasets/tools/web_acquisition/README.md`](../../datasets/tools/web_acquisition/README.md).

**Not done:** watermark detection (left to the human reviewer; none is claimed) and any visual-similarity grouping beyond perceptual hashes.

## 10. Disclosures

- **Early requests named the project.** A few exploratory requests to Zenodo and Wikimedia used a User-Agent containing the project name. All later requests used a generic client name.
- **One disallowed path.** The first RECONMATIC metadata lookup used `zenodo.org/api/records/<id>`, which Zenodo's `robots.txt` disallows. Later access used only allowed paths.
- **Wikimedia contact.** Wikimedia refused most media requests from the anonymous client. With Anika's explicit approval, a public profile URL was sent in the User-Agent to Wikimedia hosts only. It is read from an environment variable and not stored in the repository.
- **Wikimedia API and robots.** `robots.txt` hides `/w/` from crawlers; the API was used under Wikimedia's published API rules, which the brief asked for.

## 11. Remaining gaps and next steps

1. **Human relevance review** of the 409 eligible images (review guide).
2. **Indian demolition waste** is still missing. Web sources can't supply it under these licence rules in useful numbers; it needs permissioned field photos, or Indian contributors licensing their own.
3. **AAC and fly-ash, tiles, stone, glass, gypsum and fibre-cement** are thin or absent as waste.
4. **Incoming-load views** comparable to CDW-Seg are few.
5. **Legal answers** on CC BY-SA and the other questions in the register.
6. A decision on an **annotation path for web images** (§6).
7. Tightening the metadata filter alone won't fix the noise; an image-based relevance screen would need approval, as it may involve a model.
