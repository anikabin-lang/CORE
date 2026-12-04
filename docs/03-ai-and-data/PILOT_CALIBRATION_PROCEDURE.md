# Pilot Calibration Procedure: Annotators for CORE India Field Pilot v0.1

**Purpose:** before production annotation, make sure every annotator applies [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md) v0.1 the same way, and measure how well they agree.

**Status:**
- The exercise below is ready.
- **No pilot photographs exist,** so no calibration has been run.
- **No inter-annotator agreement has been measured.** None will be claimed until real, independent annotations of real, permitted photographs exist.
- The guide's thresholds stay **provisional** (guide §9.4 [A]).

## 0. Four different things, often all called "calibration"

| | What it establishes | Material needed | Can be done now? | Status (2026-12-03) |
|---|---|---|---|---|
| **1. Technical workflow calibration** | The software and procedure work: drawing, layers, groups, attributes, tags, submission, export, import, review, adjudication, agreement computation | Generated synthetic images | **Yes** | **Done.** [CVAT acceptance report](CVAT_ACCEPTANCE_REPORT.md): the full UI → export → import → review → adjudication chain passed on synthetic images |
| **2. Annotator training** | Each annotator knows the guide's rules and the tool | Scenario cards (§3, written descriptions) plus tool practice on synthetic images (stage B) | **Yes** | Ready; not yet run with people |
| **3. Material-label calibration** | Annotators label **real materials** consistently: AAC vs plaster, Kota vs other stone, mixed vs unknown | **Real, permitted pilot photographs**, a reserved calibration set (§4), and an adjudicated reference | **No** | Waits for photographs |
| **4. Inter-annotator agreement measurement** | Label reliability on the evaluation data (guide §9.2–9.4) | ≥ 10% of the **locked-evaluation** images, double-annotated independently across sites | **No** | Waits for photographs and independent annotations |

Rules:
- **Synthetic images are never evidence for 3 or 4.** Noise and flat-colour drawings contain no construction material. Any agreement number computed on them, including the one in the acceptance report, measures the software, not people.
- **No agreement score is reported** until 4 has been done on real images.

## 1. Stages

| Stage | When | Material | Output |
|---|---|---|---|
| A. Rules | Before any photo exists (now) | The guide plus the scenario cards in §3 | Each annotator's written answers, discussed against the expected answers |
| B. Tool | Before any photo exists | CVAT with **generated** images only (noise or flat colours), made by the coordinator in a throwaway project | Annotator can draw layers, groups and tags and complete a job. **Never kept as data** |
| C. Calibration set | After the first permitted photographs are staged | A reserved calibration subset (§4) | Independent annotations by every annotator, an adjudicated reference, and an agreement report (§5) |
| D. Production | After C, and after any guide changes from C | Pilot batches | The workflow guide, sections 4–7 |

Synthetic images exist only for software tests and tool practice. **They are never pilot data, never in a manifest, and never scored.**

## 2. Annotator instructions (hand out with the guide)

1. **Decision order for every region** (guide §4.2):
   1. Is it material?
   2. Can you name one material with confidence?
   3. If not, are the materials intermixed below 32 × 32 px? Then use `mixed`.
   4. Otherwise use `unknown`.
2. **Subtypes are attributes, not classes.** AAC is `masonry_block_other` + `block_subtype: aac`. It is never `concrete`. Glass is never plastic, and brick is never concrete.
3. **When unsure of a subtype,** choose `unknown` for the subtype and set `label_confidence: uncertain`. Don't guess.
4. **Keep the uncertainty labels distinct:**
   - `unknown` means present but unidentifiable;
   - `mixed` means intermixed below object size;
   - `ignore_unlabelled` means deliberately not annotated;
   - occlusion and partial visibility are **attributes** (`occlusion`, `truncated`), not labels.
5. **Hazards are flags on a material region.** They never confirm anything. Asbestos can only be established by accredited laboratory analysis (guide §5).
6. **Visible extent only.** In a pile, annotate the top surface. Never infer what lies underneath.
7. **No mass, volume or density judgements** (guide §7).

## 3. Scenario cards (Stage A)

Each card describes a situation in words; no image is involved. Annotators write down the label, attributes and flags, then compare with the expected answer and the guide section.

### 3.1 Material identification and India-specific subtypes

| # | Situation | Expected answer | Guide |
|---|---|---|---|
| M1 | Light-grey, very regular, light, porous block with fine air voids | `masonry_block_other`, `block_subtype: aac` | §4.1 |
| M2 | Grey, dense, brick-sized unit, smooth faces, ash-grey colour | `masonry_block_other`, `block_subtype: fly_ash`. If it might be a cement block: `unknown` subtype + `uncertain` | §4.1 |
| M3 | Red fired-clay brick fragment with mortar stuck to one face | `masonry_brick`, `brick_subtype: clay_fired`. The mortar is part of the brick object unless it is a separable piece ≥ 32 px | §4.1, §6.3 |
| M4 | Thin flat pieces of plaster with paint on one side | `concrete`, `cementitious_subtype: mortar_plaster`, `surface_obscured: paint` | §4.1, §6.4 (open question §11.2) |
| M5 | Polished, greenish-blue/grey limestone slab pieces | `natural_stone`, `stone_subtype: kota`. If kota vs other limestone is unclear: `stone_subtype: unknown` | §4.1 |
| M6 | Glossy floor-tile shards with a uniform body colour | `tile_ceramic`, `tile_subtype: vitrified` (`ceramic` if the glaze sits on a different-coloured body) | §4.1 |
| M7 | A broken washbasin | `tile_ceramic`, `tile_subtype: sanitary` | §4.1 |
| M8 | Corrugated grey fibre-cement roofing sheet | `concrete`, `cementitious_subtype: fibre_cement`, **`hz_asbestos_suspect`**. Never "asbestos": the photo can't confirm it | §5 |
| M9 | Fluorescent tube, intact or broken | `glass`, `glass_subtype: tube_lamp` **and** `hz_mercury_lamp` | §4.1, §5 |
| M10 | Woven white polypropylene cement sack | `plastic_film` (not `textile`) | §4.1 |
| M11 | Corrugated plastic roofing sheet | `plastic_rigid` (not `paper_cardboard`) | §4.1 |
| M12 | Rusty bars, can't tell if steel | `metal_ferrous` if rebar is clearly visible; otherwise `metal_unspecified` | §4.1 |
| M13 | Old timber door with flaking paint | `timber`, `hz_lead_paint_suspect`, `surface_obscured: paint` | §5 |
| M14 | Paint tin with dried residue | Material of the tin (`metal_unspecified` if unclear) + `hz_chemical_container` | §5 |

### 3.2 Unknown, mixed, unlabelled

| # | Situation | Expected answer |
|---|---|---|
| U1 | Lumps coated in wet mud; material not identifiable | `unknown`, `reason: coated_or_dusty`, `surface_obscured: mud`. `best_guess` only if you have one |
| U2 | Fine rubble: soil with brick crumbs and plaster bits, all < 32 px | `mixed`, `mixed_components: soil_fines, masonry_brick, concrete`, `dominant_component` as seen (or `none_clear`). It is a region |
| U3 | A pile of 6 large, clearly separate concrete and brick chunks | **Split** into separate polygons. Don't use `mixed` (§4.2) |
| U4 | Night photo, very dark corner | `unknown`, `reason: low_light`; or leave it unannotated and set `segmentation_status: partial` |
| U5 | Area beyond the truck you were told not to annotate | `ignore_unlabelled` (**not** `unknown`) |
| U6 | Truck bed, skip sides | `ignore_container`. Sky, ground, buildings: `ignore_background` |

### 3.3 Geometry, occlusion and layers

| # | Situation | Expected answer |
|---|---|---|
| G1 | A brick lying on a soil pile | Soil region on layer 0; the brick polygon on top, brought forward (`+`). Its `occlusion` is `none` if the whole brick is visible |
| G2 | A pipe half under a concrete slab | Pipe: visible part only, `occlusion: partial`. Slab on a higher layer if the polygons overlap |
| G3 | A timber plank crossed by a rebar, so the plank is visible in two parts | Two timber polygons **grouped** (G), plus the rebar on a higher layer |
| G4 | A beam cut off by the image edge | `truncated: true` |
| G5 | A doughnut-shaped region of soil around a tile | Soil polygon + tile polygon on a higher layer. CVAT has no holes |
| G6 | Two piles touching | Shared edge on the same layer with no overlap: use Snap to contour |
| G7 | A worker standing in front of the load | `person` region on top. Material behind it is not inferred |
| G8 | A number plate visible | `vehicle_plate` region |

### 3.4 Disagreement-resolution exercises (for the reviewer and annotators together)

| # | A says | B says | How to resolve (record in the adjudication log) |
|---|---|---|---|
| D1 | `concrete` | `mixed` (crushed rubble) | Apply the decision order. Can one material be named with confidence at annotation scale? If the pieces are separable, split them (§4.2) |
| D2 | `masonry_block_other`/`aac` | `concrete`/`mortar_plaster` | Look for AAC's air voids and regular shape. If still unresolved: `masonry_block_other` + subtype `unknown` + `uncertain`. Log it as guide-clarification evidence (proposal §8) |
| D3 | flagged `hz_asbestos_suspect` | not flagged | **Always adjudicated** (guide §9.3). Proposed practice: keep the flag where a guide §5 cue is visible, because a flag only routes to a specialist |
| D4 | `unknown` | `soil_fines` | Is the material identifiable? `unknown` is not a shortcut (§4.2). Record the `reason` |
| D5 | Polygon includes the truck edge | Polygon stops at the visible material | The visible material extent wins. Fix the boundary |
| D6 | Overlapping shapes on the same layer | n/a | The importer rejects it; the annotator fixes the layer |

## 4. The calibration set (Stage C, after real photographs exist)

1. **Reserve the set before production annotation.**
   - Use **whole loads or capture sessions**, not single images, so group-aware splits remain intact (protocol §10).
   - **Recommendation for a 50–100 image pilot: 10–15 images** (roughly 10–15%), made of 2–3 whole loads from **at least 2 different sites**. Choose loads that show the hard distinctions: AAC/plaster, brick/fly-ash, Kota/other stone, and mixed fines.
     - 30 images (guide §9.1) would remove 30–60% of a pilot this size from evaluation.
     - Fewer than 10 can't cover the hard distinctions.
     - Taking 10–15 rather than 30 is a deviation from guide §9.1. Record it as a human decision.
   - **Exclude these loads from the locked validation set.** Every annotator sees them, they are discussed openly, and their reference is shaped by calibration feedback, so they are not blind.
   - The separate **≥ 10% double-annotation sample is different.** It is drawn from the locked-evaluation images and **stays** in the locked set, because it is annotated independently and adjudicated without discussion.
2. **Mark the set:**
   - in the manifest `flags`: `calibration`;
   - in the split definition: assign those groups to `excluded`, reason `calibration`, so annotators who discussed them are not the evaluation reference.

   Recommended: keep them excluded. If the team decides to evaluate them anyway, record that decision and its reason before the dataset freeze.
3. **Annotate.**
   - **Every annotator** annotates the set independently: one CVAT task per annotator, from the share, never seeded.
   - The reviewer adjudicates (workflow guide §7) to create the reference.
4. **Compare each annotator with the adjudicated reference and with each other** using `agreement.py`. Pairs are the `primary` and `independent` passes: run it once per annotator pair, with the pair imported as those passes.

## 5. Agreement measurement and thresholds

`agreement.py` reports:
- per-label pixel IoU;
- per-site IoU;
- `mixed`/`unknown` disagreement;
- instance-count differences;
- hazard-flag disagreements.

It reports nothing when there are no real pairs.

| Metric | Provisional threshold (guide §9.4) | Use |
|---|---|---|
| Per-label pixel IoU between annotators | ≥ 0.70 | Below: discuss the class, clarify the guide, re-annotate that class's sample |
| `mixed`/`unknown` disagreement | ≤ 20% | Above: clarify the decision order with examples from the set |
| Hazard-flag disagreement | 0 | Every case is adjudicated |

- **The thresholds are for steering, not certification.** They mark where to look. They are not pass/fail for a person.
- **Small samples are noisy.** Report how many images and sites each number rests on, which the tool does.
- **Re-calibrate after the pilot.** Propose updated thresholds from the pilot's own distribution, as guide v0.2 evidence. Don't change them during the pilot.
- **Context.** Two annotations of the same public CDW-Seg photos agreed on only 80–99.7% of labelled pixels (guide §9.2). That doesn't make it a target for CORE.

## 6. Records

Keep with the pilot, outside Git when they contain pseudonym-to-person links:
- Stage A answers (pseudonymous);
- the calibration agreement report;
- adjudication-log rows;
- every guide clarification that results, collected for guide v0.2 in [taxonomy proposal §8](CORE_FIELD_TAXONOMY_PROPOSAL.md).

**Re-calibrate after every guide version change** (guide §9.1).
