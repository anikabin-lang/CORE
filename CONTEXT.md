# CORE — Product Context

> Phase 0A was written from the Phase 0B application brief because the repository started empty. Items marked **[assumption]** are working assumptions that either workstream can refine. Related questions are tracked under *Open questions*. Revised 2026-12-03 after the Phase 1.0 architecture alignment: the first jurisdiction is India (D-014), and both central workflows are in Phase 1 (D-017).

## Problem

Construction and demolition (C&D) waste is one of the largest waste streams. Most of it is down-cycled or landfilled. A large part of the reason is that nobody has reliable, traceable information about:

- what materials and reusable components a building contains before demolition;
- what is actually in each load arriving at a recovery facility;
- how recovered material was processed and tested, and whether a buyer can trust it.

Inspection today is mostly visual and manual, and records are scattered across paper, spreadsheets and weighbridge systems.

## What CORE does

> **Active MVP Scope (`D-048`, 2026-12-06):** CORE's initial product and active MVP focus exclusively on **Post-/After-demolition intelligence** (`incoming_load`): incoming debris inspections with photo and MP4/MOV video uploads, live material segmentation (`core-seg-e2-seed123-repro v1.0`), human verification, and recovery tracking. **Pre-demolition** building surveys and reusable-component AI/inventory are deferred to a future post-MVP roadmap phase (`D-048`); creation of new pre-demolition inspections is rejected by the API (`HTTP 422`), while historical schema and records are preserved.

The long-term architecture spans the full C&D lifecycle (`D-015`):

- **After-demolition intelligence (Active MVP):** identify, segment, and review materials in incoming C&D debris loads.
- **Before-demolition intelligence (Deferred / Future Phase 4+):** identify reusable building components before demolition.

Both run through the same chain: an **inspection** → media → AI prediction → human review (D-015).

1. **Before demolition**, it records buildings, pre-demolition surveys and a **component inventory** of the reusable components found. Each inventory item is confirmed by a person and supported by photos and reviewed AI detections.
2. **During demolition**, it logs demolition events that produce material.
3. **At the facility**, it records incoming loads with weighbridge data, photos or video, and the load's **declared origin**. The origin is often another organisation, and is recorded as stated, without access to that organisation's records (D-018).
4. **AI inspection** runs on that media: object detection, segmentation masks and material-composition estimates.
5. **Human review**: operators accept, correct or reject AI output. Corrections are kept, and can feed back into model improvement.
6. **Processing and quality**: processing batches turn input loads into recovered output lots, which receive laboratory tests.
7. **Dispatch**: lots are dispatched to buyers, who record acceptance.
8. **Material passport**: a traceable record of origin, composition, processing, testing and destination.

## Users [assumption]

| User | Typical organisation | Main tasks |
|---|---|---|
| Organisation admin | Any | Manage members, sites, settings |
| Project manager | Demolition contractor / developer | Projects, surveys, reporting |
| Site / weighbridge operator | Recovery facility | Log loads, capture media, run inspection |
| Reviewer / QA | Recovery facility | Review and correct AI output, approve records |
| Viewer / external stakeholder | Client, auditor, buyer | Read reports and passports |

## Core principles

- **Human in the loop.** AI output is advisory. A human decision is recorded separately and never overwrites the original prediction.
- **Traceability.** Every material record links to its source: project, load, media, model version and reviewer. Important actions create audit events.
- **Say where every value came from.** Values are marked **predicted** (AI), **reviewed** (a human decision on AI output), **measured** (weighbridge, tape, lab) or **declared** (stated by another party). Reusable components, recyclable materials and other recovered outputs are kept distinct (D-019).
- **Model-agnostic application.** The application uses a stable, versioned inference contract and never depends on a specific model architecture.
- **Plain first.** The early UI is functional and data-focused. Visual identity, 3D and animation come later.
- **Multi-organisation.** Data belongs to an organisation and access is granted through membership roles.

## Out of scope for now

- Elaborate 3D building or site visualisation.
- Final visual identity and branding.
- Marketplace or payments between sellers and buyers.
- Native mobile apps (the web client should still work on a tablet or phone browser).
- Integrations with specific weighbridge hardware (MVP uses manual entry or import).
- In Phase 1: a full material passport, advanced reporting, procurement, marketplace and enterprise features.

## Initial jurisdiction and regulatory considerations

The first pilot is in **Delhi-NCR, India** (D-014). The items below are **requirements to validate** with the pilot customer and qualified legal counsel. Adding fields or privacy controls does **not** make CORE compliant, and CORE makes no compliance claim.

- **Construction and Demolition Waste Management Rules, 2025** (replacing the 2016 Rules). As currently understood, these bring producer responsibility obligations, targets for using recycled C&D material, and registration and reporting through an online system. Which records the pilot must keep or report needs confirming: registration numbers, quantities by waste category, transport documents.
- **Digital Personal Data Protection Act, 2023 and its Rules**, which commence in phases. Site photos can contain people and vehicle registration plates, and EXIF can contain GPS. Open: notices and purposes, consent for use of media in model training, retention periods, data-principal requests, and where data is hosted.
- **Practical conditions:** patchy mobile networks (resumable uploads), mostly Android devices, possibly Hindi UI text.

## Glossary

| Term | Meaning |
|---|---|
| Pre-demolition survey | Inspection of a building before demolition to inventory materials and reusable components |
| Building | A structure within a project that is surveyed before demolition |
| Inspection | One inspection session of a survey or a load. It holds the media, model runs and reviews for that session |
| Component inventory item | A physical, reusable building element (e.g. door, window, steel beam), or a group of identical ones, confirmed by a person, with location, condition, dimensions and reuse potential. Formerly "component asset" |
| Reviewed detection | An AI prediction together with its current human review (accepted or corrected), or a missed object added by a reviewer. It is a statement about an image, not a physical inventory record |
| Demolition event | A recorded demolition activity that produces material |
| Incoming load | A delivery of material (usually by truck) arriving at a recovery facility |
| Weighbridge record | Gross, tare and net weight measurement for a load |
| Model run | A user's request to run AI inference on one or more media items of an inspection. Internally it is split into chunks (one inference request each), each executed by a queued job |
| Prediction | One AI output from a model run: a detection, segmentation or composition estimate |
| Human review | A person's decision on a prediction: accept, correct or reject |
| Processing batch | A processing operation (crushing, screening, sorting) that turns input loads into outputs |
| Recovered output lot | An identifiable quantity of processed, recovered material |
| Laboratory test | A quality or compliance test on a lot |
| Material passport | A traceable record of a material's origin, composition, processing, quality and destination |
| Material / component taxonomy | The versioned lists of material classes and component classes that the AI and application share. Content is owned by the AI workstream; the mapping to application categories is shared |
| Value basis | Where a value came from: predicted, reviewed, measured or declared |

## Open questions

1. ~~Which jurisdiction applies first?~~ **India, Delhi-NCR** (D-014). Still open: the exact obligations under the C&D Waste Management Rules 2025 and the DPDP Act/Rules for the pilot (see above), and whether data must be hosted in India.
2. Who is the first pilot customer: a recovery facility, a demolition contractor or both? Both workflows are built either way; this decides which one is demonstrated first.
3. Does the initial material taxonomy cover broad classes (concrete, brick, timber, metal, plastic, gypsum, glass, soil, mixed) or finer grades?
4. Is composition reported as visible area fraction, estimated mass fraction, or both?
5. What retention and privacy rules apply to site photos (people, vehicles, number plates, GPS)? Current defaults: GPS not stored, no training export without an organisation opt-in, no automatic blurring.
6. Which component categories, condition scale and dimensions matter to the pilot for the pre-demolition inventory?
7. Does the pilot need resumable uploads and Hindi UI text in the first version?
