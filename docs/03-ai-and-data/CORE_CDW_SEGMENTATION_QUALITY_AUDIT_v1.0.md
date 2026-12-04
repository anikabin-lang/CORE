# Quality audit: CORE CDW Segmentation v1.0

**Snapshot ID:** `core-cdw-seg-v1.0-97fac8e5448ccca4` · **Blocking findings:** 0 · Scope: **train and val only**

## Checks
| Check | Result |
|---|---|
| Images and masks present, decodable, same size | 366 of 366 audited |
| Archive SHA-256 equals `dataset.yaml` | 3 of 3 |
| Extracted images and masks equal their archive members (size, CRC-32) | all |
| Image bytes equal the E2 input checksum list | True (358 unique files) |
| Mask values inside the taxonomy | all |
| Empty masks | 0 |
| VOC mask against rasterised Labelme polygons | {'n': 366, 'min': 1.0, 'median': 1.0} |
| Inferred groups spanning splits (whole split file) | 0 |
| Exact duplicate groups | 8; crossing train/val: 0 |
| Near-duplicate pairs across train/val (pHash ≤ 6 and dHash ≤ 10) | 0 |
| Weaker hash candidates across train/val (pHash ≤ 12 or dHash ≤ 16) | 0 |
| Smallest capture-time gap between a train and a val image | 1245.8 min (times known: {'train': 284, 'val': 48}) |
| Licence | declared and evidence agree: True |

Leakage involving **test** images was not recomputed, because test is sealed. It is inherited from the split's
build-time checks (`splits/cdw-seg-v1-inferred-groups-v0.summary.json`: 0 exact, near or uncertain pairs
crossing). No site identifiers exist, so different views of one site may still cross splits.

## Exact duplicates
| Images | Split | Mask agreement |
|---|---|---|
| 2022_0025, 2022_0033 | val | 0.9062 |
| 2022_0026, 2022_0034 | val | 0.9345 |
| 2022_0027, 2022_0035 | val | 0.8616 |
| 2022_0028, 2022_0036 | val | 0.7958 |
| 2022_0251, 2022_0258 | train | 0.9927 |
| 2022_0252, 2022_0259 | train | 0.9599 |
| 2022_388, 2022_408 | val | 0.9301 |
| 2022_393, 2022_412 | train | 0.9967 |

## Findings by code
| Code | Count |
|---|---|
| exact_duplicate_image | 16 |
| glass_labelme_only | 29 |

## Every record
| Image | Severity | Code | Detail | Disposition |
|---|---|---|---|---|
| 2022_0037 | info | glass_labelme_only | 11 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0038 | info | glass_labelme_only | 15 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0039 | info | glass_labelme_only | 20 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0040 | info | glass_labelme_only | 15 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0041 | info | glass_labelme_only | 14 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0042 | info | glass_labelme_only | 11 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0094 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0095 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0096 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0098 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0099 | info | glass_labelme_only | 2 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0108 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0150 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0151 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0152 | info | glass_labelme_only | 2 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0153 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0154 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0155 | info | glass_labelme_only | 2 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0261 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0262 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0263 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0275 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0324 | info | glass_labelme_only | 2 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0325 | info | glass_labelme_only | 2 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0354 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0358 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0359 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_378 | info | glass_labelme_only | 2 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_380 | info | glass_labelme_only | 1 GL polygon(s), class 0 in the VOC mask | ignored (unlabelled), per protocol 4.4 |
| 2022_0025 | warning | exact_duplicate_image | identical bytes with ['2022_0033']; mask agreement 0.9062 | kept as published, both annotations, same split |
| 2022_0033 | warning | exact_duplicate_image | identical bytes with ['2022_0025']; mask agreement 0.9062 | kept as published, both annotations, same split |
| 2022_0026 | warning | exact_duplicate_image | identical bytes with ['2022_0034']; mask agreement 0.9345 | kept as published, both annotations, same split |
| 2022_0034 | warning | exact_duplicate_image | identical bytes with ['2022_0026']; mask agreement 0.9345 | kept as published, both annotations, same split |
| 2022_0027 | warning | exact_duplicate_image | identical bytes with ['2022_0035']; mask agreement 0.8616 | kept as published, both annotations, same split |
| 2022_0035 | warning | exact_duplicate_image | identical bytes with ['2022_0027']; mask agreement 0.8616 | kept as published, both annotations, same split |
| 2022_0028 | warning | exact_duplicate_image | identical bytes with ['2022_0036']; mask agreement 0.7958 | kept as published, both annotations, same split |
| 2022_0036 | warning | exact_duplicate_image | identical bytes with ['2022_0028']; mask agreement 0.7958 | kept as published, both annotations, same split |
| 2022_0251 | warning | exact_duplicate_image | identical bytes with ['2022_0258']; mask agreement 0.9927 | kept as published, both annotations, same split |
| 2022_0258 | warning | exact_duplicate_image | identical bytes with ['2022_0251']; mask agreement 0.9927 | kept as published, both annotations, same split |
| 2022_0252 | warning | exact_duplicate_image | identical bytes with ['2022_0259']; mask agreement 0.9599 | kept as published, both annotations, same split |
| 2022_0259 | warning | exact_duplicate_image | identical bytes with ['2022_0252']; mask agreement 0.9599 | kept as published, both annotations, same split |
| 2022_388 | warning | exact_duplicate_image | identical bytes with ['2022_408']; mask agreement 0.9301 | kept as published, both annotations, same split |
| 2022_408 | warning | exact_duplicate_image | identical bytes with ['2022_388']; mask agreement 0.9301 | kept as published, both annotations, same split |
| 2022_393 | warning | exact_duplicate_image | identical bytes with ['2022_412']; mask agreement 0.9967 | kept as published, both annotations, same split |
| 2022_412 | warning | exact_duplicate_image | identical bytes with ['2022_393']; mask agreement 0.9967 | kept as published, both annotations, same split |
