# CORE — Product Context

> Phase 0A was written from the Phase 0B application brief because the repository started empty. Items marked **[assumption]** are working assumptions that either workstream can refine. Related questions are tracked under *Open questions*.

## Problem

Construction and demolition (C&D) waste is one of the largest waste streams. Most of it is down-cycled or landfilled. A large part of the reason is that nobody has reliable, traceable information about:

- what materials and reusable components a building contains before demolition;
- what is actually in each load arriving at a recovery facility;
- how recovered material was processed and tested, and whether a buyer can trust it.

Inspection today is mostly visual and manual, and records are scattered across paper, spreadsheets and weighbridge systems.

## What CORE does

1. **Before demolition**, it records pre-demolition surveys and the reusable components (`ComponentAsset`) identified in them.
2. **During demolition**, it logs demolition events that produce material.
3. **At the facility**, it records incoming loads with weighbridge data and photos or video.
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
- **Model-agnostic application.** The application uses a stable, versioned inference contract and never depends on a specific model architecture.
- **Plain first.** The early UI is functional and data-focused. Visual identity, 3D and animation come later.
- **Multi-organisation.** Data belongs to an organisation and access is granted through membership roles.

## Out of scope for now

- Elaborate 3D building or site visualisation.
- Final visual identity and branding.
- Marketplace or payments between sellers and buyers.
- Native mobile apps (the web client should still work on a tablet or phone browser).
- Integrations with specific weighbridge hardware (MVP uses manual entry or import).

## Glossary

| Term | Meaning |
|---|---|
| Pre-demolition survey | Inspection of a building before demolition to inventory materials and reusable components |
| Component asset | A reusable building element (e.g. steel beam, door, brick panel) identified for recovery |
| Demolition event | A recorded demolition activity that produces material |
| Incoming load | A delivery of material (usually by truck) arriving at a recovery facility |
| Weighbridge record | Gross, tare and net weight measurement for a load |
| Model run | One execution of the AI inference pipeline on one or more media assets (the "inference job") |
| Prediction | One AI output from a model run: a detection, segmentation or composition estimate |
| Human review | A person's decision on a prediction: accept, correct or reject |
| Processing batch | A processing operation (crushing, screening, sorting) that turns input loads into outputs |
| Recovered output lot | An identifiable quantity of processed, recovered material |
| Laboratory test | A quality or compliance test on a lot |
| Material passport | A traceable record of a material's origin, composition, processing, quality and destination |
| Material taxonomy | The versioned list of material classes the AI and application share (owned by the AI workstream) |

## Open questions

1. Which jurisdiction(s) and standards apply first (UK, EU, other)? This affects lab tests, passports and data residency.
2. Who is the first customer: a recovery facility, a demolition contractor or a developer?
3. Does the initial material taxonomy cover broad classes (concrete, brick, timber, metal, plastic, gypsum, glass, soil, mixed) or finer grades?
4. Is composition reported as visible area fraction, estimated mass fraction, or both?
5. What retention and privacy rules apply to site photos (people, vehicles, number plates, GPS)?
