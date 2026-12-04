# CORE grouped 5-fold cross-validation report v0.1 (E2 configuration, 2026-12-04)

**Owner:** AI and data (Anika) · **Protocol:** [`GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1.md`](GROUPED_CROSS_VALIDATION_PROTOCOL_v0.1.md) · **Run:** `cv-20261204T121102Z-d65daefb`
**Scope:** development data only. Not test, site-independent, field or production evidence.

## 1. Summary
- **All five folds completed; each of the 366 images has exactly one out-of-fold prediction.** The test set stayed sealed.
- **Pooled six-material mIoU 0.521** (95% group interval 0.426 to 0.577), all-8 mIoU 0.511, composition TVD 0.250.
- **This is not an improvement over E2.** The old 65-image validation set is a harder subset: on those images the fold models score 0.426, against E2's 0.438 (post hoc, §6).
- **Weakest classes:** rigid plastic (IoU 0.188) and textile (0.277). Textile looked acceptable on the old split (0.516).
- **Concrete's low recall on the old split (0.452) is mostly one 7-image group**; pooled recall is 0.781.
- **Next experiment (needs approval):** a small non-linear head on the same cached features, with a longer-trained linear control (§10).

## 2. Run
| Item | Value |
|---|---|
| Data | `core-cdw-seg-v1.0-97fac8e5448ccca4`, 366 images, 51 inferred groups |
| Configuration | E2 (frozen DINOv2-S, 518 px, linear head, AdamW 1e-3, weight decay 1e-4, unweighted loss, batch 8, 30 epochs, CPU, seed 123) |
| Only difference | `eval_every = 30`: held-out fold evaluated once, after epoch 30; nothing selected on it |
| Started / finished (UTC) | 2026-12-04T12:11:11Z / 2026-12-04T12:43:19Z (32.3 min) |
| Peak process working set | 2334 MiB (system memory not measured) |
| Features | 358 computed; 8 reads were duplicate images computed earlier **in this run**; no old-cache entry used |
| Old cache comparison | 366 of 366 arrays bit-identical |
| Harness check | historical E2 head reproduced its confusion matrix on the 65 images: True |
| Environment | Python 3.14.2, torch 2.14.0+cpu, as E2 |

## 3. Folds

| Fold | Train | Held out | Groups held out | Six-mat. mIoU | All-8 mIoU | Material acc. | Container IoU | TVD mean / median / p90 | Baseline TVD | Final train loss |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 264 | 102 | 1 | 0.595 | 0.497 | 0.857 | 0.486 | 0.157 / 0.092 / 0.432 | 0.678 | 0.3092 |
| 1 | 286 | 80 | 1 | 0.459 | 0.492 | 0.716 | 0.869 | 0.329 / 0.229 / 0.750 | 0.649 | 0.2947 |
| 2 | 304 | 62 | 16 | 0.431 | 0.433 | 0.691 | 0.855 | 0.264 / 0.207 / 0.606 | 0.698 | 0.3250 |
| 3 | 305 | 61 | 16 | 0.415 | 0.478 | 0.658 | 0.906 | 0.298 / 0.232 / 0.684 | 0.649 | 0.3195 |
| 4 | 305 | 61 | 17 | 0.545 | 0.510 | 0.729 | 0.817 | 0.240 / 0.167 / 0.506 | 0.629 | 0.3066 |

**Folds 0 and 1 are each a single group**, so their scores describe one inferred group each. Fold 0's container IoU (0.486) is far below the others; no cause is assigned. Fold values are not averaged.

Per-class IoU by fold (every class has support in every fold):

| Class | fold 0 | fold 1 | fold 2 | fold 3 | fold 4 |
|---|---|---|---|---|---|
| ignore_container | 0.486 | 0.869 | 0.855 | 0.906 | 0.817 |
| concrete | 0.825 | 0.607 | 0.298 | 0.503 | 0.769 |
| soil_fines | 0.027 | 0.689 | 0.434 | 0.839 | 0.189 |
| timber | 0.878 | 0.524 | 0.663 | 0.583 | 0.643 |
| plastic_rigid | 0.268 | 0.162 | 0.215 | 0.232 | 0.098 |
| plastic_film | 0.775 | 0.542 | 0.600 | 0.592 | 0.604 |
| metal_ferrous | 0.425 | 0.756 | 0.645 | 0.497 | 0.677 |
| textile | 0.401 | 0.166 | 0.167 | 0.083 | 0.481 |
| gypsum_plasterboard | 0.376 | 0.492 | 0.441 | 0.498 | 0.616 |

## 4. Pooled out-of-fold results

| Metric | Value | 95% group interval |
|---|---|---|
| Six-material selection mIoU | 0.521 | 0.426 to 0.577 |
| All-8 material mIoU | 0.511 | 0.438 to 0.547 |
| Mean Dice, 8 materials | 0.655 | 0.583 to 0.684 |
| Container IoU (not a material) | 0.859 | 0.813 to 0.895 |
| Scored-pixel accuracy | 0.822 | 0.792 to 0.846 |
| Material-only pixel accuracy | 0.752 | 0.659 to 0.815 |
| Composition TVD, mean (361 images) | 0.250 | 0.186 to 0.319 |
| Composition TVD, median / p90 | 0.168 / 0.621 |  |
| Composition mean absolute error | 0.056 |  |
| Training-average composition TVD (baseline) | 0.662 |  |

Intervals resample the 51 groups (10,000 replicates). They do not include training or seed variation. 5 images have no material pixel and are left out of composition.

| Class | IoU | 95% interval | Dice | Precision | Recall | Images | Groups |
|---|---|---|---|---|---|---|---|
| ignore_container | 0.859 | 0.813 to 0.895 | 0.924 | 0.909 | 0.940 | 250 | 26 |
| concrete | 0.654 | 0.421 to 0.796 | 0.791 | 0.800 | 0.781 | 104 | 13 |
| soil_fines | 0.507 | 0.119 to 0.696 | 0.672 | 0.789 | 0.586 | 53 | 9 |
| timber | 0.746 | 0.515 to 0.836 | 0.855 | 0.822 | 0.890 | 245 | 45 |
| plastic_rigid | 0.188 | 0.094 to 0.288 | 0.316 | 0.423 | 0.252 | 160 | 29 |
| plastic_film | 0.643 | 0.530 to 0.716 | 0.783 | 0.773 | 0.792 | 197 | 35 |
| metal_ferrous | 0.620 | 0.416 to 0.740 | 0.766 | 0.751 | 0.781 | 194 | 35 |
| textile | 0.277 | 0.118 to 0.438 | 0.434 | 0.487 | 0.392 | 108 | 20 |
| gypsum_plasterboard | 0.454 | 0.373 to 0.613 | 0.625 | 0.736 | 0.543 | 79 | 15 |

Pooled confusion matrix, row = true class, as a share of that row (%). Counts: `analysis/confusion_pooled.csv`.

| true \ predicted | cont | concr | soil | timber | rigid | film | metal | textile | gypsum |
|---|---|---|---|---|---|---|---|---|---|
| ignore_container | 94.0 | 0.3 | 0.4 | 1.6 | 0.2 | 0.6 | 2.8 | 0.1 | 0.1 |
| concrete | 2.4 | 78.1 | 3.5 | 9.5 | 0.7 | 2.7 | 1.9 | 0.9 | 0.3 |
| soil_fines | 14.4 | 16.5 | 58.6 | 2.4 | 0.2 | 0.5 | 2.1 | 5.2 | 0.1 |
| timber | 4.5 | 1.4 | 0.1 | 89.0 | 0.5 | 1.4 | 1.9 | 0.7 | 0.5 |
| plastic_rigid | 8.0 | 1.9 | 0.5 | 10.2 | 25.2 | 9.7 | 37.6 | 6.1 | 0.8 |
| plastic_film | 3.5 | 2.5 | 0.2 | 4.0 | 2.1 | 79.2 | 3.0 | 5.2 | 0.3 |
| metal_ferrous | 7.0 | 1.0 | 0.2 | 7.0 | 3.8 | 1.2 | 78.1 | 1.2 | 0.4 |
| textile | 5.3 | 1.8 | 5.8 | 14.5 | 4.3 | 21.6 | 5.9 | 39.2 | 1.5 |
| gypsum_plasterboard | 3.5 | 5.3 | 0.0 | 25.6 | 1.3 | 4.7 | 4.2 | 1.2 | 54.3 |

## 5. Duplicate pairs (sensitivity, evaluation only)
Each pair is in one fold and receives one prediction. The primary result keeps both annotations.

| Variant | Images | Six-mat. mIoU | All-8 mIoU | Scored acc. | Material acc. | TVD mean |
|---|---|---|---|---|---|---|
| both copies primary | 366 | 0.521 | 0.511 | 0.822 | 0.752 | 0.250 |
| first copy only | 358 | 0.517 | 0.509 | 0.823 | 0.755 | 0.249 |
| second copy only | 358 | 0.520 | 0.511 | 0.824 | 0.756 | 0.248 |
| neither copy | 350 | 0.515 | 0.509 | 0.826 | 0.759 | 0.247 |

The largest per-class change is **textile**: IoU 0.277 with both copies, 0.213 with neither. Pair annotation agreement is 0.848 to 1.000. The effect of duplicates on training was not tested.

| Pair | Fold | Annotation agreement | Accuracy vs first / second | TVD vs first / second |
|---|---|---|---|---|
| 2022_0025 = 2022_0033 | 4 | 0.977 | 0.810 / 0.808 | 0.124 / 0.150 |
| 2022_0026 = 2022_0034 | 4 | 0.989 | 0.747 / 0.739 | 0.251 / 0.260 |
| 2022_0027 = 2022_0035 | 4 | 0.938 | 0.671 / 0.674 | 0.439 / 0.441 |
| 2022_0028 = 2022_0036 | 4 | 0.848 | 0.584 / 0.706 | 0.869 / 0.511 |
| 2022_0251 = 2022_0258 | 4 | 0.999 | 0.618 / 0.618 | 0.370 / 0.370 |
| 2022_0252 = 2022_0259 | 4 | 0.995 | 0.919 / 0.912 | 0.107 / 0.110 |
| 2022_388 = 2022_408 | 3 | 0.992 | 0.692 / 0.688 | 0.451 / 0.444 |
| 2022_393 = 2022_412 | 2 | 1.000 | 0.917 / 0.917 | 0.083 / 0.083 |

## 6. Why the pooled score differs from E2 (post hoc)
Not preregistered. The same out-of-fold predictions, split by the historical partition:

| Scored on | Model | Six-mat. mIoU | All-8 mIoU | Material acc. | TVD mean |
|---|---|---|---|---|---|
| 65 historical validation images | E2 (trained on 301) | 0.438 | 0.375 | 0.637 | 0.326 |
| 65 historical validation images | fold models | 0.426 | 0.376 | 0.634 | 0.321 |
| 301 historical training images | fold models | 0.530 | 0.518 | 0.770 | 0.236 |
| all 366 (pooled) | fold models | 0.521 | 0.511 | 0.752 | 0.250 |

On the old validation images the fold models behave like E2; the same kind of model scores much higher on the other 301 (E2 itself cannot be scored there, having trained on them). The difference lies in **which images are scored**. E3 and E4 were judged on that harder subset.

Also post hoc: without the two single-group folds (folds 2–4 only, 184 images), six-material mIoU is 0.479 and all-8 mIoU 0.480.

## 7. Error diagnosis (preregistered diagnostics)
Figures about the old training or validation images come from the post-hoc split in §6.

| Class | Patch recall: train | Patch recall: held out | Grid ceiling IoU | Error near boundary | Error inside | Predicted ÷ true area | Largest 3 groups' pixel share |
|---|---|---|---|---|---|---|---|
| ignore_container | 0.953 | 0.924 | 0.972 | 0.109 | 0.032 | 1.03 | 49% |
| concrete | 0.925 | 0.792 | 0.955 | 0.352 | 0.151 | 0.98 | 64% |
| soil_fines | 0.867 | 0.591 | 0.937 | 0.575 | 0.302 | 0.74 | 94% |
| timber | 0.935 | 0.884 | 0.966 | 0.238 | 0.049 | 1.08 | 74% |
| plastic_rigid | 0.667 | 0.335 | 0.893 | 0.771 | 0.694 | 0.60 | 61% |
| plastic_film | 0.881 | 0.785 | 0.946 | 0.276 | 0.144 | 1.02 | 57% |
| metal_ferrous | 0.892 | 0.732 | 0.955 | 0.307 | 0.158 | 1.04 | 61% |
| textile | 0.782 | 0.389 | 0.926 | 0.726 | 0.478 | 0.80 | 78% |
| gypsum_plasterboard | 0.798 | 0.569 | 0.936 | 0.624 | 0.328 | 0.74 | 82% |

Pixel recall by ground-truth component size (patch units), with the share of class pixels:

| Class | < 1 | 1–4 | 4–16 | > 16 |
|---|---|---|---|---|
| concrete | 0.10 (0.0%) | 0.17 (0.9%) | 0.34 (3.3%) | 0.80 (95.8%) |
| soil_fines | 0.23 (0.1%) | 0.24 (0.9%) | 0.26 (3.3%) | 0.60 (95.8%) |
| timber | 0.44 (0.0%) | 0.49 (0.7%) | 0.54 (3.8%) | 0.91 (95.4%) |
| plastic_rigid | 0.03 (0.3%) | 0.03 (3.7%) | 0.26 (14.4%) | 0.26 (81.6%) |
| plastic_film | 0.23 (0.2%) | 0.38 (1.6%) | 0.61 (6.1%) | 0.81 (92.2%) |
| metal_ferrous | 0.14 (0.1%) | 0.39 (0.7%) | 0.31 (3.7%) | 0.80 (95.6%) |
| textile | 0.15 (0.1%) | 0.16 (2.2%) | 0.13 (10.1%) | 0.43 (87.6%) |
| gypsum_plasterboard | 0.00 (0.1%) | 0.04 (1.4%) | 0.15 (6.8%) | 0.58 (91.8%) |

The **grid ceiling** (an oracle limited to one class per patch) scores 0.940 on the six materials. Patch resolution is far from the binding limit. Small components are often missed but hold few pixels.

### Concrete
- The brief's precision 0.960 and recall 0.452 are from the old validation set. Pooled: **precision 0.800, recall 0.781**.
- **Absorbed by:** timber 9.5%, soil fines 3.5%, plastic film 2.7%.
- **One group, `…e3793d` (7 images; all in the old validation set), holds 41% of all missed concrete pixels**, with recall 0.003: white slabs predicted as timber.
- **Over or under:** predicted ÷ true area is 0.98 pooled (median image 0.93), so neither is large.
- **Scale:** components over 16 patches hold 95.8% of concrete pixels, so small fragments do not drive the misses.
- **Boundaries:** about 54% of missed concrete pixels lie within one patch of a class change (error 0.352 there, 0.151 inside). The band is a whole patch wide, so this reflects model resolution, not annotation quality.
- **Occlusion:** not annotated, so it cannot be measured.

### Rigid plastic
- IoU 0.188 pooled, 0.098 to 0.268 across folds; 0.196 and 0.170 on the old training and validation images. **Consistently weak.**
- **Absorbed by:** metal 37.6%, timber 10.2%, film 9.7%.
- **Not mainly support:** 160 images in 29 groups.
- **Imbalance is not the only cause.** Training-patch recall is 0.667; textile (0.782) and plasterboard (0.798) have similar training shares (about 3%) and do better. E4's class weighting gained only 0.078 IoU.
- **Both fit and generalisation fail:** held-out patch recall is 0.335. Grid ceiling 0.893, so resolution is not the limit.
- **Confound:** E2's training loss was still falling at epoch 30. This run cannot separate under-training from limited linear separability.
- **Worst group `…c4aa73`:** recall 0.005, 34% of missed pixels. It contains 4 of the 8 duplicate pairs, so disagreement between the two annotations of an image does not explain the misses. Whether the labelling convention itself is right cannot be tested from this data.
- **Visual impression from rendered overlays by the automated analysis (Claude); not a human review:** flat panels, boards and mouldings lying in scrap-metal skips are predicted as metal. Diversity of appearance was not measured.

### Soil fines
- Pooled IoU 0.507, interval 0.119 to 0.696; fold IoU 0.027 to 0.839.
- 9 groups; median group recall 0.039; 5 groups below 0.2. The largest 3 groups hold 94% of soil pixels.
- **No performance conclusion can be drawn.** The pooled figure mostly describes a few large piles.
- **Visual impression from rendered overlays by the automated analysis (Claude); not a human review:** misses include leaf litter annotated as soil, and soil mixed through concrete rubble.

### Textile
- IoU 0.277; recall 0.392. Goes to film 21.6%, timber 14.5%.
- Large gap between training and held-out patch recall: 0.782 against 0.389.
- **Visual impression from rendered overlays by the automated analysis (Claude); not a human review:** the class mixes upholstery, bags, rolls and sheet underlay, several of which resemble other materials.

### Ferrous metal
- IoU 0.620, precision 0.751, recall 0.781.
- **False positives** come mainly from rigid plastic (8.7% of predicted metal) and container (7.7%).
- **Uneven by group:** median group recall 0.295; 15 of 35 groups below 0.2, despite the pooled figure.

### Gypsum / plasterboard
- IoU 0.454. 25.6% of its pixels are predicted as timber.
- 15 groups; the largest 3 hold 82% of its pixels.

### Composition TVD
- Mean 0.250, median 0.168, p90 0.621.
- **Small material areas inflate it.** The 12 images with under 0.5 M material pixels average 0.633, the others 0.237. 4 of the 10 worst are such images. Each image weighs the same; the metric is unchanged.
- **Material predicted as container** is 22% of misclassified material pixels, and the `other_pred` bin carries 26.5% of over-predicted TVD.
- Per image: `analysis/per_image.csv`.

| Image | Fold | Group | TVD | Material pixels | Largest confusions (share of material pixels) |
|---|---|---|---|---|---|
| 2022_0151 | 4 | …bec464 | 1.000 | 95,328 | metal_ferrous → ignore_container 1.00 |
| 2022_0224 | 1 | …0a3111 | 1.000 | 3,405,128 | textile → soil_fines 0.95; textile → ignore_container 0.05 |
| 2022_0250 | 1 | …0a3111 | 1.000 | 275,140 | plastic_film → textile 0.51; plastic_film → ignore_container 0.41 |
| 2022_0265 | 3 | …e3793d | 0.991 | 2,881,498 | concrete → timber 0.77; textile → timber 0.17 |
| 2022_0011 | 2 | …02cd0c | 0.988 | 189,540 | metal_ferrous → timber 0.89; metal_ferrous → plastic_film 0.05 |
| 2022_0264 | 3 | …e3793d | 0.968 | 3,517,826 | concrete → timber 0.67; textile → timber 0.29 |
| 2022_0247 | 1 | …0a3111 | 0.958 | 242,527 | plastic_film → textile 0.51; plastic_film → ignore_container 0.29 |
| 2022_0249 | 1 | …0a3111 | 0.932 | 553,186 | plastic_film → textile 0.48; plastic_film → ignore_container 0.40 |
| 2022_0005 | 2 | …02cd0c | 0.929 | 3,017,285 | soil_fines → concrete 0.41; plastic_rigid → ignore_container 0.23 |
| 2022_0020 | 2 | …02cd0c | 0.896 | 2,354,370 | soil_fines → ignore_container 0.61; soil_fines → metal_ferrous 0.13 |

## 8. Annotation items for human review (post hoc, visual impression)
Nothing was edited. Each item is an impression from rendered overlays by the automated analysis (Claude); not a human review. They are not verified errors and **need human review**. Where the protocol says "one reviewer", it means this automated analysis.

| Image | Observation |
|---|---|
| 2022_0224 | Looks like a soil pile; annotated textile. Predicted soil. It is 5.7% of all textile pixels; without it textile IoU is 0.289 instead of 0.277 |
| 2022_0264, 0265, 0269 (group `…e3793d`) | White slabs annotated concrete; the material is not obvious from the photos (a lightweight block or board is possible) |
| 2022_0151 | Mostly broken glass (not a scored class); only a thin metal strip is annotated, so TVD is 1.0 |

## 9. The three most consequential weaknesses
**Preregistered ranking** (share of misclassified material pixels and of summed TVD, read with group support). The protocol did not say how to combine the two shares; they are added here, and both are shown:

| Rank | Class (as true class) | Share of misclassified material pixels | Share of summed TVD (under-predicted) | Sum | Groups | IoU |
|---|---|---|---|---|---|---|
| 1 | metal_ferrous | 18.2% | 17.8% | 36.0% | 35 | 0.620 |
| 2 | plastic_rigid | 14.9% | 15.3% | 30.2% | 29 | 0.188 |
| 3 | textile | 12.3% | 15.0% | 27.3% | 20 | 0.277 |
| 4 | timber | 14.5% | 12.2% | 26.7% | 45 | 0.746 |
| 5 | soil_fines | 11.9% | 11.5% | 23.4% | 9 | 0.507 |
| 6 | plastic_film | 11.3% | 11.8% | 23.1% | 35 | 0.643 |
| 7 | concrete | 12.2% | 10.3% | 22.6% | 13 | 0.654 |
| 8 | gypsum_plasterboard | 4.7% | 6.0% | 10.7% | 15 | 0.454 |

By this rule the first three are **metal_ferrous, plastic_rigid and textile**. The sums are close, and the rule favours classes with many pixels.

**Judgement (not the preregistered rule)**, weighing how poor and how consistent each failure is:
1. **Rigid plastic read as metal.** The largest single confusion (plastic_rigid → metal_ferrous, 7.5%), the lowest IoU, weak in every fold, broad support, and poorly fitted even on training patches.
2. **Textile.** Second-lowest IoU, large train to held-out gap, confused with film.
3. **Material read as container.** 22% of material errors, across classes, and a direct source of composition error.

Metal ranks first by the rule because it has many pixels; its false positives are partly weakness 1.

## 10. Next experiment: E5, non-linear head (proposal only; nothing run)
| Item | Specification |
|---|---|
| Hypothesis | A linear 1×1 head cannot separate look-alike surfaces (rigid plastic from metal, textile from film) in frozen DINOv2-S patch features |
| Mechanism | One hidden layer allows a non-linear boundary between those classes without new features |
| Change from E2 | Head becomes 1×1 conv 384→256, GELU, 1×1 conv 256→9. Everything else unchanged, including 30 epochs |
| Control arm | E2's linear head trained for 90 epochs, to test whether under-training explains the gap |
| Data | The same 366 images, the same `folds.json` (`104d9e94…`), the features cached by this run. No new data |
| Runs | E2, E5 and control, 5 folds each, seeds 42, 123 and 2026 (E2 seed 123 is this run). Estimated about 4 hours of CPU from this run's timings |
| Metrics | Pooled out-of-fold, mean over seeds; paired group bootstrap; per-class IoU; training and held-out patch recall; TVD; peak memory |

**Adopt E5 as a candidate only if all hold** (fixed now, against E2):
1. Six-material mIoU rises by at least 0.010, and at least 95% of paired replicates are above zero.
2. Rigid-plastic IoU rises by at least 0.05.
3. Mechanism: rigid-plastic training-patch recall rises by at least 0.10, **and** its held-out patch recall rises.
4. No material class with at least 10 groups loses more than 0.03 IoU (soil fines, with 9, is reported only).
5. Mean TVD worsens by no more than 0.010.
6. Six-material mIoU exceeds the 90-epoch control's by at least 0.005.
7. Peak working set at most 4 GB.

**Otherwise reject and keep E2.** If the control alone passes 1, 2, 4 and 5, the finding is under-training, and a longer schedule needs its own protocol. If neither arm raises held-out rigid-plastic recall, the limit is features or data: consider multi-layer features or newly annotated examples next.

**Risks:** a larger head may overfit (training recall up, held-out flat); the development data is now being reused, so gains will be optimistic; 51 groups give wide intervals; adoption here is not test or field evidence.

**Considered and not chosen:** data balancing (E4 not adopted; imbalance is not the only cause); higher resolution (E3 not adopted; ceiling 0.94); augmentation (needs recomputed features); partial fine-tuning (GPU route still blocked); new annotated examples (none are eligible yet).

## 11. Integrity
| Check | Result |
|---|---|
| Test set | 0 source-dataset files and 0 test-named files opened by the run (Python-level log, 6,099 opens); no `test_access.jsonl` |
| Images read | 366 snapshot images |
| Test-id list | `seal_check.py` and the review-pair check read test **ids** from the split file; no test image, mask or statistic |
| Open log coverage | the training run, `folds` and `analyse_grouped_cv.py` ran under the open hook; the `posthoc*.py` scripts did not (they read only the snapshot and this run's outputs) |
| Review-pair file | read once while building folds; 1 of its 5 pairs names a test id and was skipped; no test image or mask opened |
| Order | folds built (no training), protocol saved, source bundled, then launched |
| Groups | no group on both sides of any fold; no duplicate pair split |
| Protected files | 1,685 files (earlier runs, models, snapshot, old cache, web review records) unchanged |
| Existing code | `e2.py` unchanged (`64d4f8aa…`) |
| Tests | `ml/tests` 93 passed; `datasets/tools/tests` 151 passed |
| Git | nothing committed, pushed, pulled or merged; `origin` fetched only. Local `main` is 35 commits behind; upstream changes no ML, dataset or contract files (only `DECISIONS.md` and `.gitignore` overlap this work's area) |

**Provenance** (`runs\grouped-cv-e2-v0.1\`): `source-bundle\` (training code, protocol, configuration, environment, Git state; commit in `git-head.txt`, since `run.json` has no Git field), `source-bundle-analysis\` (analysis, post-hoc and report scripts, written **after** training), `folds.json`, `preflight\`, and the run folder (features, heads, predictions, logits, metrics, logs, `SHA256SUMS`). Analysis needs SciPy 1.18.1, a new import for this repository.

Fold heads (SHA-256): fold 0 `50bd5c8b6b69…`, fold 1 `5b691a7e6106…`, fold 2 `4c78c2fad0ca…`, fold 3 `e11bcd2860f4…`, fold 4 `8d3daac47924…`.

## 12. Limits
- One configuration, one seed. Intervals ignore training and seed variation.
- Groups are inferred from time, GPS and similarity, **not sites**. Related views may cross folds.
- Folds are unequal, and two hold a single group each.
- Each fold trains on 264 to 305 images, not exactly E2's 301.
- No test, field, site-independent or production claim. No model is adopted.
