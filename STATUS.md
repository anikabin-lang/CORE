# Status

**Last updated:** 2026-12-06 · **Active scope:** after-demolition incoming loads (decision D-048).

## Working today

- **Accounts and tenancy:** public self-registration (D-047), organisations, invitations and roles, PostgreSQL row-level security, sessions, CSRF, throttling.
- **Loads:** incoming loads with a declared origin, append-only weighbridge records and corrections.
- **Inspections and media:** a guided start flow, photograph and video upload straight to storage (multipart for large files), server-side validation and re-encoding, FFmpeg frame extraction for video.
- **AI:** the inference seam and the segmentation service (`ml/serving`, contract `1.0-draft.2`; the 14 KB trained head is in `ml/model/`, the DINOv2 backbone is fetched at start-up; D-046 **Proposed**, D-050); predictions are write-once.
- **Review:** accept, correct, reject or mark uncertain, as separate records.
- **Interface:** React workspace with a dashboard, a review workbench, English and Hindi; signing in lands on the dashboard.
- **Quality gates:** backend, frontend, browser, security and CodeQL workflows (see `docs/04-development/TESTING.md`).

## Not in the active scope

- Before-demolition surveys and component inventory: kept in the data model and in historical records, removed from the active interface and creation routes (D-048).
- A calibrated confidence for model output, mass and volume estimates, market values.
- Hosted e-mail for invitations, e-mail verification, screen-reader testing.

## Open items

- Product and pilot questions are listed in `CONTEXT.md`: pilot customer type, obligations under the C&D Rules 2025 and the DPDP Act, photo privacy, training consent, data residency, field validation of the model.
- Decisions still marked **Proposed** in `DECISIONS.md`, including D-046, are research-baseline choices and are labelled that way in the interface.
