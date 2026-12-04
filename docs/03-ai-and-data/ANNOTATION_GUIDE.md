# CORE Annotation Guide v0.1

**Owner:** AI and data workstream · **Status:** v0.1 **draft** for the first CORE field collection (India, Delhi-NCR) · **Date:** 2026-12-03
**Applies to:** images and video frames collected by or for CORE. It does not re-annotate public datasets.
**Label set:** the candidate ids in [`datasets/mappings/core_candidate_categories.yaml`](../../datasets/mappings/core_candidate_categories.yaml) (`candidates-0.1`). This is **not** a final taxonomy. Items marked **[A]** are assumptions to check in the field.

---

## 0. Non-negotiable rules

1. **A photograph never establishes:**
   - structural safety or stability;
   - the presence or absence of asbestos or any other hazardous substance;
   - material quality, strength, grade or fitness for reuse;
   - regulatory or contractual compliance.

   Annotations record **what is visible**. Hazard labels are **flags for specialist inspection**, never findings.
2. **Visible area is not mass.** Image annotations support *visible-area* estimates only. Mass comes only from physical measurement (weighbridge, sorted-fraction weighing). The two are never stored in the same field, and one is never relabelled as the other.
3. **`mixed` and `unknown` are legitimate labels.** Use them instead of guessing. Unlabelled pixels are a different thing (`ignore_unlabelled`) and must never be read as `unknown`.
4. **Never invent identifiers or metadata.** If a site, load or sequence ID was not recorded at capture, leave it empty and flag the image. Don't reconstruct it later from appearance.
5. **Two separate tasks.** Pre-demolition component inventory (§3) and post-demolition material classification (§4) are separate tasks, separate datasets and separate label sets. Never mix them in one training set; the `stage` field says which is which.
6. **Original files are immutable.** Annotations refer to an image by checksum. Corrections create a new annotation revision; they never overwrite the old one.

---

## 1. Identifiers

Every image must carry these identifiers **at capture time**. They mirror the application entities in `docs/02-architecture/DATABASE.md`.

| Field | Required | Format / source | Purpose |
|---|---|---|---|
| `organization_id` | ✅ | UUID from the application | Tenancy, consent scope |
| `site_id` | ✅ | UUID (`Site`) | **Primary split group** for evaluation |
| `project_id` | pre-demolition ✅; loads if known | UUID (`Project`) | Provenance |
| `survey_id` | pre-demolition ✅ | UUID (`PreDemolitionSurvey`) | Groups component images |
| `load_id` | post-demolition ✅ | UUID (`IncomingLoad`) and the ticket reference | Links images to weighbridge mass |
| `pile_id` | if a tipped pile is photographed | Free text, unique per site per day | Same pile across shots |
| `capture_session_id` | ✅ | UUID created when the capture app opens a session | Sequence grouping |
| `sequence_index` | ✅ | Integer, order within the session | Detects near-duplicates and adjacency |
| `media_asset_id` | ✅ | UUID (`MediaAsset`) | The image itself |
| `image_sha256` | ✅ | Computed on upload | Immutability, deduplication |

**Splits** are made by `site_id`, falling back to `load_id` or `capture_session_id`, **never by image**. Images without `site_id` are excluded from evaluation sets.

---

## 2. Capture metadata and conditions

| Field | Required | Notes |
|---|---|---|
| `captured_at` | ✅ | ISO 8601 with offset, e.g. `2026-12-03T10:15:00+05:30`; stored in UTC |
| `device_make`, `device_model`, `app_version` | ✅ | From EXIF or the capture app |
| `original_width`, `original_height`, `exif_orientation` | ✅ | Recorded as captured; see §6.1 for the coordinate frame |
| `viewpoint` | ✅ | `truck_bed_top_down` · `truck_bed_oblique` · `tipping_floor_pile` · `conveyor` · `skip_or_bin` · `building_interior` · `building_exterior` · `other` |
| `camera_height_m`, `distance_m` | recommended | Approximate; say `unknown` if not measured |
| `lighting` | ✅ | `direct_sun` · `overcast` · `shade` · `artificial` · `low_light` · `night` |
| `weather` | ✅ | `dry` · `rain` · `after_rain` · `dust` · `haze_smog` [A: Delhi-NCR winter haze, monsoon Jul–Sep, summer dust] |
| `surface_condition` | ✅ | `dry` · `wet` · `dusty` · `mixed` |
| `capture_location` | per organisation policy | Site-level only. GPS is stored only if the organisation allows it and is stripped from every export (`FILE_STORAGE_AND_MEDIA.md` §7) |
| `weighbridge_record_id` | loads ✅ | Link to measured mass. **Never** filled from an image estimate |

**People and vehicles.** Avoid photographing people's faces and registration plates. If they appear, annotate them as `person` / `vehicle_plate` privacy regions (§4.4) so exports can blur them. Don't use them for anything else.

---

## 3. Pre-demolition component inventory (`stage: pre-demolition`)

**Purpose.** Inventory potentially recoverable components in a standing building during a `PreDemolitionSurvey`. Annotations describe **what is visible**; they do not certify that a component can be reused.

### 3.1 Component classes (v0.1)

| id | Includes | Notes [A] |
|---|---|---|
| `door` | Door leaf, with frame if visible | Record the frame separately if detached |
| `window` | Frame and glazing | `glazing: yes/no/unknown` attribute |
| `grille_railing` | Window grilles, balcony and stair railings, gates | Common in Indian buildings; usually ferrous |
| `structural_steel_member` | Exposed beams, columns, angles, trusses | Visible members only; never infer hidden steel |
| `timber_member` | Beams, rafters, joists, door/window frames reused as members | |
| `roof_sheet` | Metal, fibre-cement or plastic sheets | Fibre-cement **also** gets `hazardous_suspect: asbestos_suspect` (§5) |
| `roof_tile` | Clay or concrete roof tiles | |
| `floor_or_wall_tile` | Ceramic, vitrified, natural stone tiles in place | |
| `stone_slab` | Kota, granite, marble, sandstone slabs (floors, sills, counters) | |
| `sanitary_ware` | WCs, basins, cisterns | |
| `electrical_fixture` | Switchboards, light fittings, fans | Fluorescent tubes also flagged (§5) |
| `mep_equipment` | Pumps, tanks, AC units, water heaters | |
| `pipework` | Visible pipes | `material` attribute required |
| `other_component` | Anything recoverable not listed above | Describe in `notes` |

**Attributes (all components):**
- `material`: a §4.1 class id, or `unknown`.
- `condition_visual`: `intact`, `visibly_damaged` or `unknown`. This is a visual note only, not a quality rating.
- `count_visible`.
- `location_in_building`: floor, room or elevation, as free text.
- `reuse_candidate_note`: free text, the annotator's observation, not an assessment.
- `hazard_flags` (§5).
- `dimensions_measured`: tape or laser measurements only. **Never** estimate dimensions from a photo without a calibrated reference.

Walls, slabs and other built fabric that can't be removed as a unit are **not** components. Record their material in the survey, not as a component.

---

## 4. Post-demolition material classification (`stage: post-demolition`)

**Purpose.** Label the visible materials in loads arriving at recovery facilities: in truck beds, on tipping floors, on conveyors and in skips.

### 4.1 Material classes (candidate ids)

| id | Definition | India-specific sub-type attribute [A] |
|---|---|---|
| `concrete` | Cementitious concrete in any form | `cementitious_subtype`: `concrete` · `mortar_plaster` · `fibre_cement` · `unknown` |
| `masonry_brick` | Fired-clay brick and brick fragments | `brick_subtype`: `clay_fired` · `unknown` |
| `masonry_block_other` | Non-clay blocks | `block_subtype`: `aac` · `fly_ash` · `cement_block` · `unknown` |
| `tile_ceramic` | Ceramic, porcelain or vitrified tiles; sanitary-ware fragments | `tile_subtype`: `ceramic` · `vitrified` · `sanitary` · `unknown` |
| `natural_stone` | Natural stone pieces, slabs, cobbles (not crushed concrete) | `stone_subtype`: `kota` · `granite` · `marble` · `sandstone` · `other` · `unknown` |
| `soil_fines` | Soil, sand and fine mineral material below object scale | |
| `timber` | Wood and engineered wood | `treated_suspect` → see §5 |
| `metal_ferrous` | Steel and iron, including rebar | |
| `metal_nonferrous` | Aluminium, copper, brass | |
| `metal_unspecified` | Metal where ferrous / non-ferrous is not visually clear | |
| `plastic_rigid` | Pipes, containers, rigid sheets | |
| `plastic_film` | Film, bags, wrap | |
| `plastic_unspecified` | Plastic where rigid vs film is unclear | |
| `gypsum_plasterboard` | Plasterboard and drywall | |
| `insulation` | Foams, mineral wool | `insulation_subtype`: `foam` · `mineral_wool` · `unknown` |
| `paper_cardboard` | Paper and cardboard | Corrugated *plastic* sheet is `plastic_rigid` |
| `textile` | Fabric, carpet, sacks of fabric | Woven polypropylene sacks are `plastic_film` |
| `glass` | Flat glass, container glass, glass tubes | `glass_subtype`: `flat` · `container` · `tube_lamp` · `unknown`. Every `tube_lamp` **also** gets `hazardous_suspect` (§5) |
| `bituminous` | Asphalt, bitumen, roofing felt | |

Why sub-types are attributes: they record India-relevant distinctions without changing the shared class list. Whether a sub-type becomes its own class is decided after field data shows it is visually separable and commercially relevant.

### 4.2 Review labels

| id | Use when | Required attributes |
|---|---|---|
| `mixed` | A region holds **two or more materials intermixed below the minimum object size** (§6.3), and you can't separate them at annotation scale, e.g. rubble fines with brick and plaster crumbs | `mixed_components`: list of class ids you can see (optional) · `dominant_component`: a class id or `none_clear` |
| `unknown` | Material is present but **cannot be identified**: too dark, blurred, coated in mud or dust, or unfamiliar | `reason`: `low_light` · `blur` · `coated_or_dusty` · `too_small` · `unfamiliar` · `other` · `best_guess` (optional class id; not used as ground truth) |

**Decision order for each region:**
1. Is it material at all? If not, use a non-material label (§4.4).
2. Can you name a single material with confidence? Use that class.
3. Are several materials intermixed below object size? Use `mixed`.
4. Otherwise, use `unknown`.

Don't use `mixed` for a pile you could split into separate polygons with reasonable effort; split it instead. Don't use `unknown` to save time on a region you could identify.

### 4.3 Hazard flags

These are not classes; see §5. A region always gets a **material class** (or `unknown`) **plus**, where relevant, a `hazardous_suspect` flag.

### 4.4 Non-material labels

| id | Use |
|---|---|
| `ignore_container` | Truck body, skip, bin, conveyor, pallet, bulk bag |
| `ignore_background` | Ground outside the load, sky, buildings, equipment |
| `ignore_unlabelled` | Pixels deliberately left unannotated (e.g. outside the review area). **Not** `unknown` |
| `person` | Any person. Privacy region only |
| `vehicle_plate` | Registration plates. Privacy region only |

`person` and `vehicle_plate` are annotation-tool privacy labels. They are intentionally **not** part of the material candidate list (`candidates-0.1`) and are never exported as training classes.

---

## 5. Suspected hazardous materials

**A flag means "a specialist must look at this". It never means "this is hazardous", and a missing flag never means "this is safe".**

| `hazardous_suspect` value | Typical visual cue [A] | Required action |
|---|---|---|
| `asbestos_suspect` | Corrugated or flat grey fibre-cement sheets, pipes, old roofing, lagging | Flag the region. Do **not** handle, break or sample. Route to specialist inspection. Only accredited laboratory analysis can establish asbestos |
| `mercury_lamp` | Fluorescent tubes, CFLs | Flag; separate handling |
| `lead_paint_suspect` | Old flaking paint on metal or timber | Flag |
| `treated_timber_suspect` | Green-tinged or stamped treated timber, railway sleepers | Flag |
| `chemical_container` | Paint, solvent or adhesive containers with residue | Flag |
| `e_waste_battery` | Batteries, electronic boards, cables with equipment | Flag |
| `contaminated_suspect` | Oily, stained or odorous material | Flag |
| `other_hazard_suspect` | Anything else that concerns the annotator | Describe in `notes` |

Rules:
- Flags are applied **in addition to** the material class: `concrete` + `cementitious_subtype: fibre_cement` + `asbestos_suspect`.
- Flagged items go to the application's human-review queue. The platform never shows an image-based flag as a confirmed hazard.
- Annotators and field staff never collect physical samples as part of annotation.
- Images of flagged regions are kept for audit, but are never presented as evidence of absence.

---

## 6. Geometry conventions

### 6.1 Coordinate frame

- Annotate in the **display orientation**, with EXIF orientation applied. Store the original file unchanged together with its `exif_orientation`.
- The export records `coordinate_frame: exif_oriented`.
- Lesson from CDW-Seg: 159 public images needed rotating before their annotations aligned, including 180° rotations whose dimensions look unchanged.

### 6.2 Primary geometry: polygons

- **Instance polygons** are the primary annotation. Boxes are derived from polygons and are never drawn separately for the same object.
- **Boundary accuracy:** within about 1% of the object's longer side, or 5 px at native resolution, whichever is larger.
- Holes are allowed where clearly visible. Use multi-part polygons for one object split by an occluder.
- **No overlaps.** Each pixel belongs to exactly one label. Where objects touch, the boundary goes where the visible edge is, and the front object owns the shared pixels.
- **Model or SAM assistance** is allowed only with full human review of every polygon. Record it in provenance (§8). Assisted polygons without review are excluded from evaluation sets.

### 6.3 Objects vs regions

- **Countable objects** get one polygon each with an instance id: a brick, a door, a pipe, a timber piece. The minimum object size is **32 × 32 px** at native resolution.
- **Amorphous regions** get a region polygon without instance semantics (`is_region: true`). Examples: `soil_fines`, `mixed` rubble, a pile of crushed tiles. Smaller fragments of an identifiable material become part of the surrounding region, which is often `mixed`.

### 6.4 Occlusion and partial visibility

- Annotate the **visible extent only**. Amodal completion (guessing hidden shape) is not used in v0.1.
- `occlusion`: `none`, `partial` (under 50% hidden) or `heavy` (50% or more hidden), as the annotator estimates.
- `truncated`: `true` if the object is cut off by the image border.
- `surface_obscured`: `dust`, `mud`, `water`, `paint` or `none`.
- In piles, label only the **top visible surface**. Never infer what lies beneath.

### 6.5 Bounding boxes (where a box-only task is used)

- Boxes are tight, axis-aligned and cover visible pixels only.
- Never draw a box for an amorphous region.

---

## 7. Visible area vs measured mass

| Quantity | Source | Field family | Allowed claims |
|---|---|---|---|
| Visible-area fraction per class | Image annotations or predictions | `visible_area_*` | "X% of the **visible surface** in these images is concrete" |
| Measured mass | Weighbridge (gross / tare / net) | `measured_mass_*` | "Net load mass was Y kg" |
| Sorted-fraction mass | Physical sorting and weighing of a sample | `measured_fraction_*` | "Sample sorted to Z% brick **by mass**" |
| Estimated mass composition | A separately validated model | Must be labelled `estimated` with method and validation reference | Only after validation against paired measured data |

Annotators never write mass, volume or density values from images. For a subset of loads, collect **paired** data: images plus weighbridge plus sorted fractions. This is what any future mass-estimation research needs.

---

## 8. Provenance

Every annotation revision records:

| Field | Notes |
|---|---|
| `annotation_id`, `revision` | Revisions append; never overwrite |
| `image_sha256` | Ties the annotation to exact bytes |
| `annotator_id` | Pseudonymous id from the annotation tool, not a name |
| `reviewer_id`, `review_status` | `draft` · `reviewed` · `adjudicated` · `rejected` |
| `created_at`, `reviewed_at` | UTC |
| `guide_version` | `annotation-guide-0.1` |
| `taxonomy_version` | `candidates-0.1` |
| `tool`, `tool_version` | Annotation tool, to be chosen |
| `assistance` | `none` · `model:<name>@<version>` · `sam:<version>` |
| `notes` | Free text |

Exports carry dataset-level provenance in the `dataset.yaml` format described in `datasets/README.md`.

---

## 9. Quality control and disagreement resolution

1. **Training and qualification.** Each annotator labels a fixed calibration set of about 30 images with an adjudicated reference before doing production work. Re-qualify after every guide version change.
2. **Double annotation.** At least **10%** of images, sampled by site, are annotated independently by two annotators. This is the main measure of label reliability.
   - Context: two annotations of the same photos in the public CDW-Seg dataset agreed on only 80–99.7% of labelled pixels.
3. **Agreement metrics** are computed per class and per site:
   - pixel IoU between annotators;
   - instance-count difference;
   - agreement on `mixed` / `unknown` usage;
   - hazard-flag agreement (any disagreement goes to adjudication).
4. **Thresholds (initial, to be calibrated) [A]:** per-class pixel IoU below 0.70, or more than 20% disagreement on `mixed` / `unknown`, triggers a guide clarification and re-annotation of that class's double-annotated sample.
5. **Adjudication.** A senior reviewer resolves disagreements, records the decision and reason in a disagreement log, and the adjudicated version becomes the reference. Recurring disagreements produce a numbered guide change.
6. **Audit sampling.** Each week, 5% of reviewed images are re-checked by a different reviewer.
7. **Gold set.** A frozen, adjudicated set per site type, used to monitor annotator drift over time.
8. **Never silently fix.** Corrections create new revisions with a reason, and the old revision stays available.

---

## 10. Data management reminders

- Media never goes into Git. Manifests and annotation metadata follow `datasets/README.md`.
- Use grouped splits by `site_id`, then `load_id` or `capture_session_id`. Never split randomly by image.
- Keep public research data and CORE-collected data in separate manifests.
- Training use requires the organisation's training-export permission.

---

## 11. Open questions for the field pilot [A]

1. Which materials dominate Delhi-NCR loads, and which sub-types (AAC vs clay brick, kota vs granite) are commercially important enough to become classes?
2. Is `mortar_plaster` visually separable from `concrete` and `soil_fines` in typical loads?
3. What capture positions are practical at weighbridges and tipping floors (height, angle, safety)?
4. Can annotators reach the §9 agreement thresholds on `mixed` / `unknown`, especially for fines-dominated loads?
5. How do monsoon wetness and winter haze affect identifiability, and how often?
6. Which hazard cues (e.g. fibre-cement sheets) appear often enough to need dedicated reviewer training?

## Version history

| Version | Date | Change |
|---|---|---|
| 0.1 | 2026-12-03 | First draft for field pilot |
