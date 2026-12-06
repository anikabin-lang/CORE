# Accessibility

The target is WCAG 2.2 level AA. Accessibility is checked three ways.

## 1. Automated, in the unit tests

`frontend/src/app/accessibility.test.tsx` renders the real routes and runs **axe-core** (WCAG 2.0
A/AA and 2.1 A/AA rules) on the sign-in page, the signed-in inventory page and the not-found page.
A violation fails the build. jsdom does not do layout, so the colour-contrast rule is off there.

## 2. Automated, in a real browser

`frontend/e2e/accessibility.spec.ts` runs **axe-core in Chrome** with the tags `wcag2a`, `wcag2aa`,
`wcag21a`, `wcag21aa`, `wcag22aa` and `best-practice`, so colour contrast is included:

- the sign-in, register and not-found pages, each in **English and Hindi**;
- every workspace section (dashboard, start, sites, projects, loads, inspections, inventory, members);
- an unknown organisation (the error page).

It also checks that each view has exactly one `h1`, that the skip link is the first tab stop and moves
focus into `<main>`, that the first 25 tab stops on the workspace each show a visible focus style, and
that the language toggle changes `<html lang>`.

Result: **0 violations** on all of them. The run found one real issue, which was fixed: the
display-options dock (colour and theme) sat outside any landmark, so it is now an `aside`
with an accessible name.

## 3. By design

| Need | How it is met |
|---|---|
| Keyboard users | A "skip to content" link is the first tab stop; all controls are native buttons and links; `:focus-visible` rings are always visible |
| Screen readers | Landmarks (`header`, `nav`, `main`, `aside`, named regions); form fields have real `<label>`s; errors use `role="alert"`; decorative layers are `aria-hidden` |
| Motion sensitivity | `prefers-reduced-motion` turns off animation and smooth scrolling |
| Low vision | Light and dark themes, relative units, visible text labels rather than colour alone (status badges carry words) |
| Language | `<html lang>` is `en` or `hi` and follows the language toggle, including on first paint |

## Not yet done

- No screen-reader test with NVDA or VoiceOver has been run.
- The audit covers the pages as they load. Individual dialogs and the review workbench with a model result open are not audited separately.
