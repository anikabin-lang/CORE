# Site Collection Log: TEMPLATE

> **Restricted when filled in.** Keep completed copies in `provenance/restricted/site_register/` outside Git. Only the pseudonymous `site_id` and the non-identifying fields marked **(Git-safe)** may appear in repository manifests or reports.

## A. Site register entry (one per site)

| Field | Value | Git-safe? |
|---|---|---|
| `site_id` (pseudonym, e.g. `site-P01`; assigned once, never reused) | `<...>` | ✅ |
| `site_kind`: `demolition_site` / `construction_site` / `renovation_site` / `recovery_facility` / `collection_point` / `storage_area` / `other` | `<...>` | ✅ |
| Real site name | `<...>` | ❌ |
| Address and locality | `<...>` | ❌ |
| District-level area (e.g. "Delhi-NCR, Gurugram district") | `<...>` | ✅ (coarse only) |
| Operator / contractor organisation | `<...>` | ❌ |
| Independent of other sites? (different operator, contractor or facility) | `<yes / no / unknown: why>` | ✅ |
| `permission_record_id` | `perm-<...>` | ✅ |
| Safety induction / PPE / escort requirements | `<...>` | ✅ |
| Areas where photography is **not** allowed | `<...>` | ❌ |

## B. Visit log (one row per visit)

| Visit date (local) | `capture_session_id`s | Photographer (`op-..`) | Load ids photographed | Images | Weather / lighting | Deviations or incidents |
|---|---|---|---|---|---|---|
| `<...>` | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` |

## C. Material coverage observed at this site (tick what was seen; don't guess)

`masonry_brick` ☐ · AAC ☐ · fly-ash block ☐ · `concrete` ☐ · mortar / plaster ☐ · `tile_ceramic` ☐ · Kota or other stone ☐ · `timber` ☐ · ferrous metal ☐ · non-ferrous metal ☐ · `glass` ☐ · `plastic_rigid` ☐ · `plastic_film` ☐ · `soil_fines` ☐ · mixed / unclassified ☐ · items needing specialist inspection ☐
