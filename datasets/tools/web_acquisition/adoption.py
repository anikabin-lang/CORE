"""User adoption of AI screening decisions: the rules and the record format (D-045).

An adoption is the project owner's authorisation to treat selected AI screening *accepts* as visually
approved candidates. It is NOT a human review, a source-page licence check, a privacy clearance or an
annotation, and it never enters `human_review.csv`, `flag_clearances.csv` or `approved/`.

    human-review/v0.2/adoptions/<stamp>/adoption.json
    human-review/v0.2/adoptions/<stamp>/USER_VISUAL_ADOPTION_AUTHORIZATION_2026-12-04.md

Only the newest record counts. `training/adoption_revocations.csv` withdraws single images, and so does a
person's `reject` or `unsure` recorded by `human_review.py approve` (any approval report).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import human_review as hr
import wa_common as wa

SCHEMA = "web-user-adoption-0.1"
DECISION_SOURCE = "user_adopted_ai_screening"
AUTHORISATION_NAME = "USER_VISUAL_ADOPTION_AUTHORIZATION_2026-12-04.md"
SEGMENTATION, CLASSIFICATION = "segmentation_candidate", "classification_candidate"
REVOCATION_FIELDS = ["image_id", "revoked_by", "revoked_utc", "reason"]
PEOPLE_NOTE = re.compile(r"\b(people|person|persons|plates?|workers?|faces?)\b", re.I)

# Explicit decisions from the task brief of 2026-12-04, resolved to image ids.
MANDATORY_EXCLUDE = {
    "web-3189c7276fe84a4a": "bird nest with chicks",
    "web-63cc5a7bf6e08594": "excavator burning brush",
    "web-844ee9ea51a18790": "wire-rope coils",
    "web-b3064c7f13d40478": "door from a sensitive Justice Department release",
}
MANDATORY_PROVENANCE_HOLD = {
    "web-3f90f83792236e31": "historical brick rubble: public-domain claim not verified",
}
MANDATORY_PRIVACY_HOLD = {
    "web-9e9077bd9d69ca86": "rebar workers: needs a documented privacy and relevance decision; image-level use only",
}
SCREENING_FILE = "ai-screening/screening_decisions.csv"
SPLIT_GROUPS_FILE = "ai-screening/split_groups.json"


def screening_rows(ws: Path) -> dict[str, dict]:
    rows = hr.read_csv(ws / SCREENING_FILE)
    out = {r["image_id"]: r for r in rows}
    if len(out) != len(rows):
        raise ValueError("screening file lists an image more than once")
    return out


def screening_note(row: dict) -> str:
    return (row.get("relevance_notes") or "").split("legal review. ")[-1].strip()


def privacy_noted(row: dict) -> bool:
    return bool(PEOPLE_NOTE.search(screening_note(row)))


def hold_reason(iid: str, row: dict, flags: list[str]) -> tuple[str, str] | None:
    """Why an image may NOT be adopted: ('excluded'|'held_provenance'|'held_privacy'|'held_review', reason)."""
    if iid in MANDATORY_EXCLUDE:
        return "excluded", "explicit user exclusion: " + MANDATORY_EXCLUDE[iid]
    decision = (row.get("human_decision") or "").strip()
    if decision == "reject":
        return "excluded", "rejected in visual screening"
    if decision != "accept":
        return "held_review", f"screening decision is {decision or 'pending'}"
    if flags or iid in MANDATORY_PROVENANCE_HOLD:
        why = [MANDATORY_PROVENANCE_HOLD.get(iid)] + ["open provenance flag " + f for f in flags]
        return "held_provenance", "; ".join(w for w in why if w)
    if iid in MANDATORY_PRIVACY_HOLD:
        return "held_privacy", MANDATORY_PRIVACY_HOLD[iid]
    if privacy_noted(row):
        return "held_privacy", "screening noted people or plates; no privacy decision recorded"
    return None


def use_for(row: dict) -> str | None:
    if row.get("polygon_annotation_suitable") == "yes":
        return SEGMENTATION
    return CLASSIFICATION if row.get("image_level_suitable") == "yes" else None


def revoked(root: Path, problems: list[str]) -> set[str]:
    path = root / "training" / "adoption_revocations.csv"
    if not path.is_file():
        return set()
    rows = hr.read_csv(path)
    if rows and list(rows[0]) != REVOCATION_FIELDS:
        problems.append(f"{path.name}: columns must be exactly {','.join(REVOCATION_FIELDS)}")
    # any listed id is withdrawn, however the row is filled in: revoking can only be stricter
    return {(r.get("image_id") or "").strip() for r in rows}


def load(root: Path, records: dict[str, dict], problems: list[str]) -> dict[str, dict]:
    """Verified adoptions of the newest record, as {image_id: {"use", "privacy_noted"}}. Any inconsistency
    is a dataset problem and nothing is adopted."""
    ws = hr.workspace(root)
    folders = sorted(p for p in (ws / "adoptions").glob("*") if p.is_dir())
    if not folders:
        return {}
    folder = folders[-1]
    path = folder / "adoption.json"

    def refuse(why: str) -> dict:
        problems.append(f"adoption {folder.name}: {why}")
        return {}

    if not path.is_file():
        return refuse("no adoption.json")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("schema") != SCHEMA or doc.get("decision_source") != DECISION_SOURCE:
            return refuse("wrong schema or decision source")
        auth = folder / AUTHORISATION_NAME
        if not auth.is_file() or wa.sha256_file(auth) != doc.get("authorisation_sha256"):
            return refuse("authorisation record is missing or altered")
        if not (doc.get("authorised_by") or "").strip() or not hr._stamp_ok(doc.get("executed_utc") or ""):
            return refuse("no authoriser or execution time")
        if wa.sha256_file(ws / SCREENING_FILE) != doc.get("screening_sha256"):
            return refuse("screening file differs from the one that was adopted")
        screening = screening_rows(ws)
        gone = revoked(root, problems)
        for report in (ws / "approved").glob("approval_report_*.json"):
            gone |= set(json.loads(report.read_text(encoding="utf-8")).get("declined_ids", []))
        out: dict[str, dict] = {}
        for r in doc["rows"]:
            iid, rec, row = r["image_id"], records.get(r["image_id"]), screening.get(r["image_id"])
            if iid in out or rec is None or row is None:
                return refuse(f"{iid}: repeated or unknown image")
            if r["sha256"] != rec["sha256"] or row["sha256"] != rec["sha256"]:
                return refuse(f"{iid}: sha256 mismatch")
            if hold_reason(iid, row, hr.provenance_flags(rec)) or r["use"] != use_for(row):
                return refuse(f"{iid}: not adoptable for {r['use']}")
            out[iid] = {"use": r["use"], "privacy_noted": privacy_noted(row)}
        return {k: v for k, v in out.items() if k not in gone}
    except (KeyError, ValueError, OSError, json.JSONDecodeError) as e:
        return refuse(f"unreadable: {type(e).__name__}: {e}")
