# Frontend Guidelines

**Owner:** Application workstream · **Status:** Phase 1.0, revised 2026-12-03 (stack proposed in D-007)

> **Task 10 (D-029) built the skeleton:** `app/` (router, providers, shell, org switcher, guards), `api/`, `components/` and `features/{auth,organizations,dashboard,placeholders}` exist; the other feature folders below come with their screens. Differences so far: TypeScript 6, React Router 8 data mode with `createBrowserRouter`; the dev server proxies `/api` (same origin, no CORS); CSRF token in memory; org-scoped query keys start with `["org", orgId]`. See `frontend/README.md` for commands.

## 1. Stack

React 19 + TypeScript 6.0 (strict; TypeScript 7 later, once lint tooling supports it) + Vite 8 · React Router 8 in data/declarative SPA mode (fall back to 7.x if Task 10 finds SPA mode unsupported) · TanStack Query 5 (server state) · Node.js 24 LTS · pnpm 12 · react-hook-form + zod (forms) · `openapi-typescript` + `openapi-fetch` (typed API client) · MSW (mocks) · Vitest + Testing Library · Playwright (e2e) · ESLint + Prettier.

Styling is plain CSS modules with a small set of CSS variables for spacing and colour. There is no component library in Phase 1. A minimal headless library (e.g. Radix primitives) can be added for dialogs and menus if needed, with a decision entry. Don't add 3D, animation or charting libraries until the roadmap calls for them. Simple tables and bar charts can be plain HTML/SVG.

## 2. Structure

```text
frontend/src/
├── app/            router, providers, layout shell, auth guard, org switcher
├── api/            generated schema types + client wrapper (do not hand-edit generated files)
├── features/
│   ├── auth/
│   ├── organizations/   members, settings
│   ├── projects/        sites, projects, buildings
│   ├── surveys/         surveys, component inventory
│   ├── loads/           load list/detail, origin + weighbridge form
│   ├── inspections/     inspection sessions (survey or load)
│   ├── media/           uploader, gallery
│   ├── inspection/      model runs, viewer, overlays, composition table
│   ├── review/          review queue, review panel
│   ├── passports/
│   └── reports/
├── components/     shared UI primitives (Button, Table, Form fields, Badge, EmptyState)
├── lib/            utilities (formatting units, dates, taxonomy colours)
└── mocks/          MSW handlers + fixtures (from contracts/inference/v1/examples)
```

Each feature contains its routes, components, queries (`useLoads`, `useCreateLoad`) and tests. Features may import from `components/`, `lib/` and `api/`, but not from other features' internals.

## 3. Screens (MVP)

| Screen | Notes |
|---|---|
| Login, org switcher | |
| Projects list / detail | Sites inline; tabs: Buildings, Surveys |
| Building / survey detail | Inspections by level/zone, component inventory table (draft/confirmed), CSV export |
| Component inventory item | Category, quantity, location, condition, reuse potential, dimensions with basis; evidence photos and reviewed detections |
| Load list / detail | Origin (marked **declared**), weighbridge values (**measured**), inspections, model runs, review status |
| Media upload | Drag-and-drop + file picker; progress per file; works on tablet browsers (camera capture via `<input capture>`) |
| Inspection viewer | Image with toggleable layers: boxes, masks, labels; confidence threshold slider; per-label legend from taxonomy |
| Review panel | Next to the viewer: list of predictions, accept/correct/reject, edit label, adjust box, add missed object; keyboard shortcuts (A/C/R, ←/→). In survey inspections: "Add to inventory" from reviewed detections only |
| Review queue | Predictions awaiting review across loads |
| Composition table (Phase 2) | Material × fraction/mass, with **Predicted** vs **Reviewed** columns and source labels |
| Material passport (Phase 3) | Read-only document view + print stylesheet; issue button |
| Reports (Phase 3) | Simple tables: tonnage by material, review rate |
| Members / settings | org_admin only |

## 4. Rendering overlays

- Draw on a `<canvas>` layered over the `<img>`. Coordinates from the API are normalised (0–1), so multiply by the rendered size and redraw on resize.
- Coordinates are relative to the upright inference rendition, which has the same aspect ratio as the displayed image.
- Masks are PNGs. Draw them with a per-label tint at about 40% opacity. Load mask images lazily, only for visible predictions.
- Always show the value basis: **AI-predicted**, **reviewed**, **measured** or **declared**. Never present an AI prediction as a reviewed or measured value.
- Label colours and display names come from the taxonomy file, not from hard-coded label lists.
- **No model-specific logic.** The UI only knows `detection`, `segmentation` and `composition`.

## 5. Mock data rules

- MSW handlers use fixtures copied or imported from `contracts/inference/v1/examples/`.
- Any run or prediction with `source: "mock"` shows a yellow **MOCK DATA** badge. When the whole app runs on MSW (`VITE_USE_MSW=true`), a fixed banner says so.
- Never ship MSW in production builds (only import it when `import.meta.env.DEV` is set).

## 6. Conventions

- Server data lives in TanStack Query only, with no copies in global state. Use local state for UI.
- Forms use zod schemas that mirror the API types, and show server `problem+json` field errors inline.
- Units: show mass in tonnes (t) with 2 decimals and store kg. Show fractions as percentages.
- Dates: show local time and send UTC ISO strings.
- Accessibility: semantic HTML, labelled inputs, a visible focus ring, sufficient contrast, and keyboard use for review actions.
- Use British English in UI copy. Code identifiers follow the API (`organization`).
- File names: `PascalCase.tsx` for components, `camelCase.ts` otherwise. Tests sit next to the file as `*.test.tsx`.
