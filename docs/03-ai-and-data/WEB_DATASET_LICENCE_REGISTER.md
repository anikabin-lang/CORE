# Web Dataset Licence Register (v0.1)

**Date:** 2026-12-04 · **Owner:** AI and data (Anika). **This is not legal advice.** Classification is automatic, from each source's machine-readable fields. No person has checked the source pages one by one.

## 1. Where the per-image register lives

| File | Content |
|---|---|
| `C:\core-data\web-acquisition\v0.1\licenses\registry.jsonl` | All **5,836** Commons candidates: licence name, id, version, URL, category, reasons, source page, discovery and acquisition time |
| [`datasets/manifests/public/web-commons/v0.1/manifest.jsonl`](../../datasets/manifests/public/web-commons/v0.1/manifest.jsonl) | The **439** downloaded files with attribution fields and hashes. E-mail addresses removed |
| [`datasets/manifests/public/reconmatic/v1.2/dataset.yaml`](../../datasets/manifests/public/reconmatic/v1.2/dataset.yaml) | RECONMATIC licence and attribution |

## 2. Rules applied (`datasets/tools/web_acquisition/licence.py`)

| Category | What goes in it | Downloaded? |
|---|---|---|
| `eligible_for_research_training` | CC0; public domain **with** an identified author or source; CC BY (any version or port) **with** a licence URL and an author or attribution line | Yes, to `originals/` |
| `requires_legal_review` | CC BY-SA; GFDL; GODL-India, FAL, OGL, "Attribution", "No restrictions"; any recorded personality or trademark restriction; deletion, review or missing-information categories; dual licensing that includes share-alike; licence name and URL disagreeing | Capped sample only, to `quarantine/files/` |
| `prohibited_or_unverified` | NC, ND, all rights reserved, fair use, unrecognised or missing | **Never** |

Doubt only ever moves a file towards review or exclusion.

**Final category check on all downloaded files (2026-12-04):** categories were searched for unconfirmed-licence wording. Five files were found (three DoD images tagged "check needed", two Flickr bot imports without a review) and moved to `requires_legal_review`; the rules were extended. Override list: `licenses/reclassified.jsonl`. The five files remain physically in `originals/`.

## 3. Counts

| Category | Candidates | Passed metadata filter | Downloaded |
|---|---|---|---|
| Eligible | 2,132 | 459 | 409 |
| Requires legal review | 3,692 | 804 | 30 |
| Prohibited or unverified | 12 | 2 | 0 |

**Downloaded, eligible (409):** public domain 128 · CC BY 2.0 123 · CC0 97 · CC BY 4.0 33 · CC BY 3.0 26 · CC BY 3.0 US 2.
**Downloaded, quarantined (30):** CC BY-SA 4.0 14 · CC BY-SA 3.0 5 · CC BY-SA 2.0 3 · GODL-India 3 · public domain (check needed) 3 · CC BY 2.0 (unreviewed import) 2.
**Candidates by licence, largest:** CC BY-SA 4.0 1,833 · BY-SA 2.0 866 · public domain 783 · BY-SA 3.0 634 · CC BY 2.0 614 · CC0 606.

## 4. Obligations if an eligible image is ever used

- **CC BY:** credit the author as the source asks, name the licence with its link, link the source page, and say if the image was changed. Carry the attribution list with any model card or redistribution.
- **CC0 and public domain:** no licence obligation. Record the source anyway.
- **All files:** copyright licences don't cover privacy, personality or trademark rights. People appear in many images.

## 5. Questions for legal review

1. May CC BY-SA images be used for training, and what would share-alike mean for model weights or a redistributed dataset? Until answered, they stay in quarantine.
2. GODL-India (Government Open Data Licence): may it be used for training?
3. "Public domain" on Commons is often a jurisdiction-specific claim (e.g. US government works, expired terms). Is the Commons statement enough, or does each need checking?
4. Some CC BY files on Commons were imported from Flickr. We did not access Flickr; we rely on Commons' record.
5. CORE's working position on weights trained on CC BY data is still an assumption (`DATASET_AUDIT.md` §4).

## 6. Other sources assessed

| Source | Licence found | Decision |
|---|---|---|
| RECONMATIC, Zenodo 23563446 | CC BY 4.0 | Patch subset downloaded; source photos deferred |
| Zenodo "Images of Construction and Demolition Waste… Conveyor Belt" series (e.g. 7795526) | CC BY 4.0 | Not downloaded: lab belt-sorter footage of brick fragments, about 17 GB per record |
| Zenodo 12734334 (project deliverable PDF) | CC BY 4.0 | Not a dataset |
| Mendeley CDW detection datasets | CC BY 4.0 (audited earlier) | CODD already held; no new download |
| ReCoDeWaste | none stated | Excluded |
| Roboflow Universe projects | stated per project; uploader provenance unclear | Not used |
| arXiv 2601.17038 debris set (1,800 images) | not determined | Not downloaded |
| Unsplash, Flickr, Pinterest, social media, search-engine thumbnails | n/a | Not accessed for images |
