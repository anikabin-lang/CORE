# Dataset card: CORE CDW Segmentation v1.0

**Snapshot ID:** `core-cdw-seg-v1.0-97fac8e5448ccca4` · **Status:** frozen release · **Location:** `$CORE_DATA_ROOT/datasets/CORE_CDW_SEGMENTATION_v1.0/` (outside Git)

## Summary
| Item | Value |
|---|---|
| Task | Semantic segmentation of C&D materials and visible-area composition |
| Source | CDW-Seg v1 only (Figshare 10.6084/m9.figshare.28573229.v1) |
| Training images | **301** (28 inferred groups) |
| Validation images | **65** (23 inferred groups) |
| Test images | 64, sealed; **not in the snapshot** |
| Split | `cdw-seg-v1-inferred-groups-v0`, unchanged from E2 |
| Annotations | Published VOC class masks, copied byte for byte |
| Licence | CC0-1.0 (evidence: Figshare API record, licence `CC0`) |

## Classes and pixel counts
| Source | Value | CORE class | Train px | Train % | Train images | Train instances | Val px | Val % | Val images | Val instances |
|---|---|---|---|---|---|---|---|---|---|---|
| _background_ | 0 | ignore_unlabelled | 714,556,412 | 30.15% | 299 | - | 190,213,754 | 31.43% | 65 | - |
| BIN | 1 | ignore_container | 465,546,978 | 19.64% | 198 | 489 | 231,066,122 | 38.18% | 52 | 180 |
| CB | 2 | concrete | 136,163,302 | 5.75% | 84 | 219 | 29,331,417 | 4.85% | 20 | 55 |
| FD | 3 | soil_fines | 85,225,894 | 3.60% | 50 | 147 | 74,143 | 0.01% | 3 | 5 |
| WT | 4 | timber | 348,645,895 | 14.71% | 198 | 618 | 41,220,875 | 6.81% | 47 | 141 |
| HP | 5 | plastic_rigid | 34,118,057 | 1.44% | 123 | 272 | 24,717,099 | 4.08% | 37 | 126 |
| SP | 6 | plastic_film | 140,506,300 | 5.93% | 164 | 534 | 19,944,629 | 3.30% | 33 | 98 |
| ST | 7 | metal_ferrous | 224,705,542 | 9.48% | 163 | 518 | 20,358,510 | 3.36% | 31 | 71 |
| FB | 8 | textile | 38,748,045 | 1.64% | 81 | 213 | 20,840,043 | 3.44% | 27 | 61 |
| CP | 9 | unresolved (ignored) | 152,537,932 | 6.44% | 178 | 654 | 26,234,212 | 4.33% | 33 | 130 |
| PB | 10 | gypsum_plasterboard | 29,067,851 | 1.23% | 75 | 135 | 1,203,330 | 0.20% | 4 | 11 |

Roles: eight materials; `BIN` is trained and scored as `ignore_container` but left out of material mIoU and
composition; `_background_` (unlabelled) and `CP` (unresolved) are ignored. `GL` exists only in the Labelme
files (115 train/val polygons) and is class 0 in the published masks.

## Patch targets (518 px long side, 14 px patches, E2 rule)
| Patch target | Train | Val |
|---|---|---|
| concrete | 20,601 | 2,874 |
| gypsum_plasterboard | 6,281 | 461 |
| ignore_255 | 102,242 | 20,444 |
| ignore_container | 52,861 | 21,621 |
| metal_ferrous | 26,628 | 2,324 |
| plastic_film | 21,517 | 2,622 |
| plastic_rigid | 5,168 | 2,915 |
| soil_fines | 9,739 | 16 |
| textile | 6,654 | 2,116 |
| timber | 52,634 | 7,433 |

## Excluded sources
| Source | Reason |
|---|---|
| CODD v3 | detection annotations; masks are SAM pseudo-labels; different taxonomy |
| RECONMATIC v1.2 | laboratory patch classification; not full-scene segmentation |
| Wikimedia web acquisition v0.1 | 0 human-approved images, 0 masks, open provenance and privacy decisions |
| ReCoDeWaste | no appropriate licence |
| AI screening decisions, pseudo-labels, visual shortlists | never ground truth |

## Intended use and limits
- Training and validation of CORE's segmentation baseline. Results are **validation-only**.
- Splits use **inferred** groups. They do not show generalisation to unseen sites.
- Melbourne skip-bin scenes. No claim about Indian C&D waste or field accuracy.
- Visible-area fractions only. **No mass, volume or density can be inferred from pixels.**
- Unannotated debris is unlabelled, not background: it is neither rewarded nor penalised.
- Validation coverage is thin for `soil_fines` (FD) and `gypsum_plasterboard` (PB); both are excluded from model
  selection, not from the dataset.
- Class expansions (for example CB = concrete) are partly inferred; see `datasets/mappings/cdw-seg-v1.yaml`.
- CC0 covers the authors' rights, not privacy. Images may show people and vehicles. EXIF GPS: derived JPEGs used
  here 0, original files 150 (train/val).
