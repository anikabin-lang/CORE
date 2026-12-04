# Dataset Evaluation Report — CDW-Seg v1 and CODD v3

**Owner:** AI and data workstream · **Phase:** 0B (AI) · **Date:** 2026-12-03
**Tool:** `datasets/tools/evaluate.py` (`evaluate-0.1`) · **Generated reports:** `datasets/manifests/public/<id>/<version>/reports/evaluation.{json,md}`

The two datasets are evaluated **separately**, and the tool produces no combined score. **A clean run does not establish dataset quality, label correctness or model performance.** It confirms that the files match their manifests, and it reports the structural risks that are known.

---

## 1. What the utility does

| # | Requirement | How |
|---|---|---|
| 1 | Counts and distributions | Records, instances, per-class counts per split definition (source labels and mapped CORE candidates) |
| 2 | File integrity | Existence, decode (header), SHA-256 recomputed for every image and, for CDW-Seg, every original |
| 3 | Missing / malformed / inconsistent | Annotation parsing per format adapter. Compares instance and class counts with the manifest, and annotation-declared size, mask size and Labelme size with the decoded image |
| 4 | Duplicates | Exact: manifest SHA-256 (**verified**). Perceptual, object-level and visual-review pairs from the ingestion outputs (**inferred**) |
| 5 | Group / object overlap between splits | CORE split groups must not span splits. Evidence pairs that cross splits are counted per split definition |
| 6 | Publisher vs CORE splits | `kind: publisher` (from `source_split`) vs `kind: core_inferred_groups` (from `splits/*.jsonl`) |
| 7–8 | Per-class coverage and gaps | Train/val/test tables. Flags classes below thresholds in val/test (defaults: 30 instances or 10 images, configurable) |
| 9 | Site independence | Possible only if the source supplies site/group ids and has more than one site |
| 10 | Outputs | `evaluation.json` (machine-readable, deterministic, relative paths only) and `evaluation.md` |

**Finding categories.** `verified` (facts and passed checks), `inferred` (heuristic or human-review evidence and CORE groupings), `warning` (usage-limiting conditions, each with `basis: verified|inferred` and `severity: warning|error`) and `unresolved` (questions the data can't answer). Nothing is repaired.

**Run:**

```bash
export CORE_DATA_ROOT=/path/outside/repo
python datasets/tools/evaluate.py codd
python datasets/tools/evaluate.py cdw-seg
python -m unittest discover -s datasets/tools/tests -v
```

Runtime here is about 18 s per dataset with full hashing (`--no-hash` skips checksums and is reported as a warning). Three consecutive runs gave byte-identical reports.

---

## 2. CODD v3

**Verified**
- 3,127 / 3,127 images present, decodable and checksum-matched.
- 3,127 VOC XML files parsed. Instance and class counts match the manifest, and XML sizes match the images.
- 0 exact duplicates.
- No source group ids (none invented).

**Split definitions**

| | publisher | codd-v3-inferred-groups-v0 |
|---|---|---|
| Images | train 1,984 · val 570 · test 573 | train 2,192 · val 431 · test 428 · excluded_buffer 76 |
| Inferred groups | — | 151, 0 spanning splits |
| Strong same-object **image pairs** crossing splits | **275** (from 556 object pairs) | **0** |
| Uncertain same-object image pairs crossing | 86 | 3 |

**CORE-candidate coverage, inferred split (val / test):**
- concrete 297 / 308
- gypsum_plasterboard 287 / 260
- insulation 122 / **75**
- masonry_brick 275 / 306
- natural_stone 253 / 162
- plastic_unspecified 190 / 352
- tile_ceramic 239 / 314
- timber 243 / 285

No class falls below the 30-instance / 10-image thresholds.

**Warnings**
- 275 strong same-object image pairs cross the **publisher** split (error, basis inferred).
- 4 objects have no polygon.
- Site-independent evaluation is not possible: no group ids, and a single facility.

**Unresolved**
- `pipes` and `general_w` have no CORE mapping: 2,527 instances, 15% of all objects. They are excluded from CORE-candidate coverage.

---

## 3. CDW-Seg v1

**Verified**
- 430 / 430 images and 430 / 430 originals present and checksum-matched.
- 430 COCO entries matched to the manifest. Instance and class counts match.
- VOC masks are present and image-sized. Labelme sizes match the oriented images.
- 8 exact-duplicate groups.
- No publisher split distributed.
- No source group ids.

**Split definition `cdw-seg-v1-inferred-groups-v0`:**
- train 301 · val 65 · test 64, from 73 inferred groups, with 0 groups spanning splits.
- Evidence image pairs considered: 8 exact, 4 near-duplicate, 13 uncertain, 5 visual same-scene.
- **0 cross splits.**

**CORE-candidate coverage (val / test)**

| Candidate | val | test | Flag |
|---|---|---|---|
| concrete | 55 | 32 | |
| metal_ferrous | 71 | 106 | |
| plastic_film | 98 | 131 | |
| plastic_rigid | 126 | 84 | |
| timber | 141 | 94 | |
| textile | 61 | **21** | below threshold (test) |
| soil_fines | **5** | **22** | below threshold (val, test) |
| gypsum_plasterboard | **11** | **15** | below threshold (val, test) |

**Warnings**
- 8 exact duplicate pairs (annotated differently).
- 122 `GL` polygons exist only in the Labelme originals.
- 5 class/split cells below coverage thresholds (FB test; FD val and test; PB val and test).
- The publisher split is unavailable, so published results can't be reproduced.
- Site-independent evaluation is not possible.

**Unresolved**
- `CP` (892 instances, 16% of objects) is unmapped.
- `GL` meaning is undocumented.

**Interpretation.** Validation/test metrics for soil_fines, gypsum_plasterboard and textile rest on 5–22 instances in at most 19 images. They will have very wide uncertainty and must not be reported without counts.

---

## 4. Tests

`datasets/tools/tests/test_evaluate.py` runs 15 tests on synthetic fixtures generated in a temp directory. **All pass** (Windows 11, Python 3.14).

| Scenario | Expected finding | Result |
|---|---|---|
| Clean VOC fixture | 0 errors; publisher vs inferred distinguished; site independence false | ✅ |
| Missing image | `image_missing` (error) | ✅ |
| Truncated XML | `annotation_malformed` | ✅ |
| XML size / class edited | `annotation_size_mismatch`, `annotation_class_mismatch` | ✅ |
| Image replaced | `image_checksum_mismatch`, `image_dimension_mismatch`; `--no-hash` → `checksums_skipped` | ✅ |
| Group assigned to train and test | `split_group_spans_splits` | ✅ |
| Identical image in train and test | `split_crossing_exact_sha256` (error, basis verified) | ✅ |
| Split missing / unknown ids | `split_unassigned_images`, `split_unknown_images` | ✅ |
| Coverage threshold | `insufficient_eval_coverage` with exact counts | ✅ |
| Determinism and no absolute paths | identical JSON on rerun, temp path absent | ✅ |
| Mixed datasets in one manifest | refused | ✅ |
| Source files unchanged | hashes identical before/after | ✅ |
| COCO fixture with Labelme-only label | warning + unresolved, no publisher split | ✅ |
| Malformed COCO JSON | `annotation_malformed` | ✅ |
| Missing mask, invalid polygon | `mask_missing`, `annotation_polygon_invalid` | ✅ |

**Not tested:**
- Linux execution. The code uses `pathlib` and has no OS-specific calls, but it has only been run on Windows.
- Corrupted-but-decodable JPEG content, since only headers are decoded.
- Recomputing perceptual or object evidence. The evaluator consumes the ingestion outputs and doesn't regenerate them.

---

## 5. Limitations

1. **Inferred evidence is only as good as its heuristics.** CODD object matching misses re-posed objects. CDW-Seg perceptual matching misses different views of the same site. "0 crossing pairs" means "0 *detected*".
2. **Thresholds (30 instances / 10 images) are heuristics,** not statistical power calculations.
3. **Mapped coverage excludes unresolved labels.** It counts source instances, not pixels or visible area.
4. **Header-only decoding.** Full-decode checks (truncation, corruption) were done at ingestion (`inventory.py`), not by the evaluator.
5. **Perceptual and object evidence lives under `$CORE_DATA_ROOT/work/`.** Without it, the evaluator reports `*_evidence_missing` and evaluates exact duplicates only.
6. **Neither dataset supports site-independent evaluation, and neither represents Indian C&D waste.**

---

## 6. Unresolved issues

- CDW-Seg `CP` and `GL` meanings; CODD `pipes` and `general_w` mappings.
- CODD's 2 missing images and 26 missing objects relative to the publication.
- Annotation-guide thresholds (§9 of `ANNOTATION_GUIDE.md`) need calibrating on CORE pilot data.
- `CONTEXT.md` still lists the target jurisdiction as open, while the current brief targets India / Delhi-NCR. That shared document needs a team update.
