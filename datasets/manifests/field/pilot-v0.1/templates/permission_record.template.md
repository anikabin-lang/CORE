# Field Image Permission Record: TEMPLATE

> **Template only. It grants nothing.** A record is valid only when it has been completed and signed by a person authorised to grant permission for the site: the site owner, the operator or their authorised representative.
>
> - **Store the signed record** under `provenance/restricted/permissions/` outside Git.
> - **In manifests**, refer to it only by its pseudonymous `permission_record_id`.
> - **Get it checked:** this wording has not been reviewed by a lawyer. Have it checked before first use.

| Field | Value |
|---|---|
| `permission_record_id` | `perm-<...>` |
| Pseudonymous site id(s) covered | `site-<...>` |
| Site name and address | *(restricted copy only)* |
| Granting party: name, role, organisation | *(restricted copy only)* |
| Basis of authority (owner / operator / contractor with authority) | `<...>` |
| CORE contact (pseudonymous id in Git) | `<...>` |
| Date granted | `<YYYY-MM-DD>` |
| Valid from / until | `<YYYY-MM-DD>` / `<YYYY-MM-DD or open>` |

## Scope (tick each item explicitly; an unticked item is **not** granted)

| # | Permission | Granted? | Conditions |
|---|---|---|---|
| 1 | Photograph materials, loads and debris at the site | ☐ yes ☐ no | `<areas allowed / excluded, escort required ...>` |
| 2 | Store the photographs on CORE-controlled storage | ☐ yes ☐ no | `<location, encryption ...>` |
| 3 | Annotate the photographs (people label materials in them) | ☐ yes ☐ no | `<...>` |
| 4 | Use the photographs to **evaluate** AI models (research) | ☐ yes ☐ no | `<...>` |
| 5 | Use the photographs to **train or improve** AI models (research) | ☐ yes ☐ no | `<...>` |
| 6 | Use in **commercial** model development and products | ☐ yes ☐ no ☐ to be agreed | `<...>` |
| 7 | Share images with named external reviewers or annotators under confidentiality | ☐ yes ☐ no | `<who, under what agreement>` |
| 8 | Publish images or derivatives (papers, public datasets) | ☐ yes ☐ no | default **no** |
| 9 | Record precise location (GPS) in restricted metadata | ☐ yes ☐ no | default **no**; site-level location only |
| 10 | Name the site or organisation in reports | ☐ yes ☐ no | default **no** (pseudonym only) |

## Privacy conditions

- Avoid photographing people's faces and vehicle registration plates. Where they appear, annotate them as privacy regions; derivatives for ordinary research use blur them.
- Strip GPS and identifying EXIF from every derivative. Originals stay in restricted storage.
- Personal information is never published, and never stored in the Git repository.

## Retention and deletion

| Item | Value |
|---|---|
| Retention period for originals | `<...>` |
| Retention period for derivatives and annotations | `<...>` |
| How the granting party requests deletion | `<contact / process>` |
| What deletion covers | originals, derivatives, annotations and predictions for the site. **Models already trained** on the data are handled as agreed here: `<...>` |
| Withdrawal | Future collection and use stop on written withdrawal. Set `permission_status: withdrawn` in the manifest |

## Signatures

| | Name | Signature | Date |
|---|---|---|---|
| Granting party | *(restricted copy)* | | |
| CORE representative | *(restricted copy)* | | |
