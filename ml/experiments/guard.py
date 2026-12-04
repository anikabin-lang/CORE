"""Test-split isolation for experiment runners.

`GuardedSplit` is the ONLY object that turns image ids into file paths. It reads the split file
first, keeps rows for the allowed partitions (E2: {"train", "val"}), and while streaming the
manifest it keeps records only for allowed ids. Test rows are never stored as paths or labels;
only their ids are remembered so a request for one can be recognised, logged and refused
BEFORE any path is built or any file is opened.

Every refusal is appended to an append-only JSONL access log (opened in append mode, flushed
and fsynced). `authorise_test_access` exists for a future final evaluation: it records the
event first and returns a token; it is NOT used by E2.
"""
from __future__ import annotations

import json
import os
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

E2_ALLOWED = frozenset({"train", "val"})


class TestSplitAccessError(PermissionError):
    pass


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class AccessLog:
    """Append-only JSONL log. Existing lines are never rewritten."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, event: dict[str, Any]) -> None:
        line = json.dumps({"utc": _utc(), **event}, sort_keys=True) + "\n"
        with self.path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())

    def read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(l) for l in self.path.read_text("utf-8").splitlines() if l.strip()]


class GuardedSplit:
    def __init__(self, split_rows: Iterable[dict], manifest_rows: Iterable[dict], log: AccessLog, *,
                 run_id: str, allowed: frozenset[str] = E2_ALLOWED) -> None:
        self.log = log
        self.run_id = run_id
        self.allowed = frozenset(allowed)
        self._partition: dict[str, str] = {}
        self._blocked: dict[str, str] = {}  # id -> partition (ids only, no paths/labels)
        for r in split_rows:
            sid, part = r["source_image_id"], r["split"]
            (self._partition if part in self.allowed else self._blocked)[sid] = part
        self._records: dict[str, dict] = {}
        for r in manifest_rows:  # stream; keep only allowed rows
            sid = r.get("source_image_id")
            if sid in self._partition:
                self._records[sid] = r
        missing = sorted(set(self._partition) - set(self._records))
        if missing:
            raise KeyError(f"split ids without manifest records: {missing[:5]}")
        self.rejections = 0

    # ---------------------------------------------------------------- refusal path
    def _refuse(self, requested: str, kind: str) -> None:
        self.rejections += 1
        caller = traceback.extract_stack(limit=4)[0]
        self.log.append({"event": "rejected", "run_id": self.run_id, "request": kind, "requested": requested,
                         "partition": self._blocked.get(requested, requested if kind == "partition" else "unknown"),
                         "caller": f"{Path(caller.filename).name}:{caller.lineno}"})
        raise TestSplitAccessError(f"access to {kind} {requested!r} is not permitted in this run "
                                   f"(allowed partitions: {sorted(self.allowed)})")

    # ---------------------------------------------------------------- public API
    def ids(self, partition: str) -> list[str]:
        if partition not in self.allowed:
            self._refuse(partition, "partition")
        return sorted(k for k, p in self._partition.items() if p == partition)

    def iter_records(self, partition: str) -> Iterator[dict]:
        for sid in self.ids(partition):
            yield self.record(sid)

    def record(self, image_id: str) -> dict:
        if image_id not in self._records:
            self._refuse(image_id, "image")
        return {**self._records[image_id], "_partition": self._partition[image_id]}

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for p in self._partition.values():
            out[p] = out.get(p, 0) + 1
        out["blocked_total"] = len(self._blocked)  # count only; no ids or partitions disclosed
        return out

    @property
    def test_split_accessed(self) -> bool:
        return False  # by construction: blocked rows are never stored, every request for them raises


def authorise_test_access(log: AccessLog, *, run_id: str, operator: str, reason: str, frozen_candidate: str) -> dict:
    """For a FUTURE final evaluation only. Records the authorisation event before any data is read."""
    if not (operator and reason and frozen_candidate):
        raise ValueError("operator, reason and frozen_candidate are required")
    event = {"event": "authorised", "run_id": run_id, "operator": operator, "reason": reason,
             "frozen_candidate": frozen_candidate}
    log.append(event)
    return event
