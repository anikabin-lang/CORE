# CORE Field Taxonomy Proposal (for decision; nothing here is adopted)

**Owner:** AI and data workstream · **Date:** 2026-12-03 · **Status:** **proposal**. The current label set stays `candidates-0.1` and [`ANNOTATION_GUIDE.md`](ANNOTATION_GUIDE.md) v0.1 is unchanged.
**Decision needed from:** Anika (AI and data). Anika also needs to be involved for anything that touches `contracts/inference/` (shared; it needs a version bump and a `DECISIONS.md` entry).

> **Purpose.** Lay out the options for an India-ready taxonomy and their consequences, so the decision is made deliberately and **after** the field pilot shows which distinctions are visible and common. This document does **not** choose a taxonomy, and doesn't change what annotators do in the pilot.

---

## 1. Where things stand

| Layer | Current state | Source |
|---|---|---|
| Annotation label set | `candidates-0.1`: 19 materials + `mixed` / `unknown` + non-material + privacy labels; India sub-types as **attributes** | [`core_candidate_categories.yaml`](../../datasets/mappings/core_candidate_categories.yaml), guide §4 |
| Deployed model | 9 output classes (`v0.1-e2-s123`), trained on CDW-Seg (Melbourne) | [model card](CORE_MATERIAL_SEGMENTATION_MODEL_CARD.md) |
| Inference contract | `contracts/inference/` v1 draft; label set owned by AI workstream | `docs/02-architecture/API_CONTRACTS.md` §4 |

The field pilot annotates with `candidates-0.1`, which already separates every priority material (brick, AAC, fly-ash, tile, Kota, glass and so on), either as a class or as a subtype attribute. **The pilot doesn't need a taxonomy change to measure them.**

## 2. A. Material families (proposed grouping, for reporting and contracts)

| Family | `candidates-0.1` classes |
|---|---|
| Concrete and cementitious | `concrete` (subtypes: concrete, mortar_plaster, fibre_cement) |
| Masonry | `masonry_brick`, `masonry_block_other` |
| Stone | `natural_stone` |
| Ceramic | `tile_ceramic` |
| Timber | `timber` |
| Metal | `metal_ferrous`, `metal_nonferrous`, `metal_unspecified` |
| Plastic | `plastic_rigid`, `plastic_film`, `plastic_unspecified` |
| Glass | `glass` |
| Soil and fines | `soil_fines` |
| Board and lining | `gypsum_plasterboard`, `insulation` |
| Other materials | `paper_cardboard`, `textile`, `bituminous` |
| Other or mixed | `mixed` (review label), `unknown` (review label) |

**Families are a reporting and contract layer.** They don't replace classes. A family-level result (e.g. "masonry 40%") is always derivable from class labels, but class labels can't be recovered from a family.

## 3. B. Subtypes: attributes or trainable classes?

| Subtype | Current | Option 1: keep as attribute | Option 2: promote to trainable class |
|---|---|---|---|
| Fired-clay brick | class `masonry_brick` | — | already a class |
| AAC block | `masonry_block_other` + `block_subtype: aac` | AAC is visible in the data, but the model reports `masonry_block_other` only | `masonry_block_aac`: AAC has a distinct recovery route and is commercially relevant [A] |
| Fly-ash block | `block_subtype: fly_ash` | as above | `masonry_block_flyash`: likely hard to separate visually from cement block [A] |
| Mortar / plaster | `concrete` + `cementitious_subtype: mortar_plaster` | concrete's recovery route applies | `mortar_plaster`: different fines content and recovery value [A]; visual separability unknown (guide §11 Q2) |
| Fibre-cement | `concrete` + `fibre_cement` + `asbestos_suspect` flag | hazard flag covers routing | a separate class would invite the model to "detect asbestos". **Not recommended** |
| Ceramic / vitrified tile | `tile_ceramic` + `tile_subtype` | the recovery route is similar | probably not worth splitting |
| Kota stone | `natural_stone` + `stone_subtype: kota` | — | `natural_stone_kota` if Kota is common and valuable in Delhi-NCR loads [A] |

**Criteria for promoting a subtype to a trainable class.** All four must hold, measured on the pilot and later field data:
1. **Visible:** independent annotators agree on the subtype at the region level. Use the pilot double-annotation agreement for that subtype; the threshold is to be calibrated, not assumed.
2. **Frequent:** the subtype is present in enough independent sites and loads to train and evaluate it. Pilot coverage gives the first estimate.
3. **Decision-relevant:** it changes a recovery, pricing or handling decision in CORE's workflow (product owner input).
4. **Not a hazard proxy:** promotion must not turn a hazard suspicion into an image-based "finding".

**Consequences of promotion:**
- **Model architecture:** the linear head grows by one output per promoted class. Frozen-feature heads are cheap to retrain, but each new class needs annotated pixels in many independent groups. E2 showed that classes in ≤ 3 validation groups (soil, plasterboard) produced unusable estimates.
- **Data requirements:** roughly, *every* promoted class needs presence in tens of independent loads across several sites for training, **plus** a separate locked set for evaluation. Attributes need far less, because they are only reported.
- **Inference contract:** a new class id is a **contract change**. It needs:
  - a `contracts/inference/` version bump;
  - a `DECISIONS.md` entry;
  - application-side handling for the new label and its colour, review UI and composition tables.

  Attributes that the model doesn't predict don't affect the contract.
- **Backward compatibility:** keep a published mapping from new classes to families and to `candidates-0.1` ids, so older reviews and reports stay comparable.

**Recommendation (not a decision):**
- Keep **all** subtypes as attributes for the pilot.
- Decide promotion per subtype after the pilot, using the four criteria.
- Start any class expansion with the families the current model **lacks entirely**: masonry (brick), block, tile, stone and glass. Fine subtypes come after that.

## 4. C. Uncertainty categories (kept separate)

| Category | Meaning | Representation | Ever ground truth for a material? |
|---|---|---|---|
| `unknown` | Material present but not identifiable | review label + `reason` | It's a label in its own right; never converted to a material |
| `mixed` | Several materials intermixed below object scale | review label + `mixed_components`, `dominant_component` | Ditto |
| Unlabelled | Pixels deliberately not annotated | `ignore_unlabelled`, or no region | Never scored; **never** read as `unknown` |
| Occluded | Material partly hidden by something in front | `occlusion: partial / heavy` **attribute** on the region | The visible part keeps its material label |
| Partially visible | Cut off by the image border | `truncated: true` **attribute** | The visible part keeps its material label |

Occlusion and partial visibility are **attributes, not labels**, matching guide §6.4. Turning them into labels would destroy the material information of the visible part.

**Model-side proposal.** The deployed model has none of these. A future model would need an explicit `unknown` / out-of-taxonomy output (or abstention) and a `background` class. Both are contract changes (§3), and both need field data that the pilot will start to provide.

## 5. D. Hazard indicators

- Hazards are **flags** (`hazard_flags`, guide §5) on a material region, **never classes**. The validator rejects a hazard used as a region label.
- **A photograph never confirms asbestos.** `asbestos_suspect` means "a specialist must inspect"; a missing flag means nothing about safety.
- **Recommendation:** no model should output hazard *classes*. If a future model produces a "suspect" signal, the contract must present it as **"route to specialist inspection"**, never "hazard detected / absent", and the application must never display it as a finding.

## 6. E. Annotation geometry

| Aspect | Current rule (guide) | Pilot addition (provisional, in `field-annotation-0.1`) |
|---|---|---|
| Polygon segmentation | instance polygons primary; holes and multi-part allowed; no overlaps; boundary within ~1% / 5 px (§6.2) | validated: ≥ 3 points, non-zero area, in bounds, no self-intersection, holes inside exterior, no region overlap |
| Instance vs region | countable objects get `instance_id`; amorphous material uses `is_region: true` (§6.3); minimum object 32 × 32 px | the validator warns on smaller objects |
| Material-region boundaries | visible edge; the front object owns shared pixels | — |
| Occlusion / partial visibility | `occlusion`, `truncated`, `surface_obscured` (§6.4) | — |
| Annotation uncertainty | `unknown` + reason (§4.2) | `label_confidence: confident / uncertain` and `boundary_uncertain: true / false` per region. **Provisional** fields for the pilot, to study ambiguity (e.g. AAC vs plaster); not used to drop ground truth |
| Reviewer disagreement | double annotation ≥ 10%, adjudication, disagreement log (§9) | `annotation_pass` (primary / independent / adjudicated); adjudication log template |
| Image level | — | `segmentation_status` (complete / partial / not_feasible), `materials_present` |

**Agreement thresholds stay provisional.** The guide's 0.70 IoU and 20% `mixed`/`unknown` values are [A] and will be calibrated on pilot data. No new thresholds are introduced here.

## 7. Options summary

| Option | What changes | Cost | When it makes sense |
|---|---|---|---|
| **O1. Status quo** (attributes only; model unchanged) | nothing | none | for the pilot, and the default until evidence exists |
| **O2. Family-level model** (about 12 families + background + unknown) | new head, new contract version | moderate data: each family across many sites | if the pilot shows large out-of-taxonomy shares (brick, tile, stone) |
| **O3. Family + selected subtypes** (e.g. AAC, mortar_plaster, Kota) | as O2 plus subtype classes | high data and annotation agreement requirements | only for subtypes meeting all four §3 criteria |
| **O4. Two-level output** (family class + subtype attribute head) | contract carries family and an optional subtype with its own confidence | highest engineering cost | longer term, if subtype decisions matter commercially |

**Every option except O1 needs** new training data, a new model version, a new locked evaluation and a contract version bump with a `DECISIONS.md` entry.

## 8. Proposed guide v0.2 changes (collected, not applied)

1. Add `label_confidence` and `boundary_uncertain` as optional region fields, if the pilot shows they are used consistently.
2. Add `image_level.segmentation_status` and `materials_present` to the guide.
3. Add viewpoints seen in Indian facilities if `other` is used often (e.g. ground-level heap, sorting line, storage bay).
4. Add `site_kind` values `construction_site`, `renovation_site`, `collection_point` and `storage_area` (used in the pilot manifest), and align them with the application `Site.kind`.
5. Clarify `ignore_container` for truck bodies and tipping-floor walls.
6. State explicitly that the model under evaluation must not pre-label locked-evaluation images.
7. Geometry (§6.2): state that regions may be stored as **layers** (`z_order`) where the front layer owns the overlapping pixels. This is how the CVAT workflow represents holes and objects lying on a region (`field-annotation-0.2`, [`ANNOTATION_CONVERTER.md`](ANNOTATION_CONVERTER.md) §4). The pixel rule ("each pixel belongs to exactly one label") is unchanged; overlap within one layer stays an error.
8. Document the CVAT attribute names (`object_type`, `hz_*` checkboxes, `image_level` tag) as the tool-side form of §4–§6, or leave them in the workflow guide only.
