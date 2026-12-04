"""E5 runner (E5_NONLINEAR_HEAD_EXPERIMENT_v0.1).

    python scripts/ai/run_e5.py bundle                      # freeze source, protocol and environment
    python scripts/ai/run_e5.py gate                        # verify E2 seed-123 reuse and equivalence
    python scripts/ai/run_e5.py all                         # every pending arm and seed, one process each
    python scripts/ai/run_e5.py unit --arm e5 --seed 123    # one arm and seed

Needs CORE_DATA_ROOT and E2's CPU environment. Writes only under `runs/e5-nonlinear-head-v0.1/`.
There is no test option: under the data root only the frozen train/val snapshot, the model weights and
the grouped-CV run (read only) can be opened.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from experiments import e2, e5, grouped_cv, records  # noqa: E402
from experiments.paths import core_data_root  # noqa: E402

PROTOCOL = "docs/03-ai-and-data/E5_NONLINEAR_HEAD_EXPERIMENT_v0.1.md"
SOURCES = ("ml/experiments", "ml/evaluation", "ml/segdata", "ml/tests", "scripts/ai/run_e5.py",
           "scripts/ai/decide_e5.py", "datasets/mappings/cdw-seg-v1.yaml", PROTOCOL)


def seal(data_root: Path, opened: set[str]) -> None:
    """Under the data root: read the snapshot, models and grouped-CV run; read and write only the E5 folder."""
    def norm(p) -> str:
        return os.path.normcase(os.path.abspath(os.fspath(p)))

    root = norm(data_root) + os.sep
    write_ok = norm(data_root / "runs" / e5.EXPERIMENT_DIR) + os.sep
    read_ok = tuple(norm(data_root / p) + os.sep for p in (
        "datasets/CORE_CDW_SEGMENTATION_v1.0", "models", f"runs/{grouped_cv.EXPERIMENT_DIR}")) + (write_ok,)

    def hook(event, args):
        if event != "open" or not args or not isinstance(args[0], (str, os.PathLike)):
            return
        p = norm(args[0])
        opened.add(p)
        if not p.startswith(root):
            return
        mode, flags = (args[1] if len(args) > 1 else None), (args[2] if len(args) > 2 else 0)
        writing = bool(set("wax+") & set(mode or "")) or bool(isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
        if not p.startswith(write_ok if writing else read_ok):
            raise PermissionError(f"{'write' if writing else 'read'} outside the sealed E5 paths: {p}")

    sys.addaudithook(hook)


def source_files() -> list[Path]:
    out = []
    for rel in SOURCES:
        src = REPO / rel
        out += [src] if src.is_file() else sorted(p for p in src.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    return out


def bundle(out: Path) -> None:
    dest = out / "source-bundle"
    dest.mkdir()
    for p in source_files():
        target = dest / "src" / p.relative_to(REPO)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)

    def text(name: str, *cmd: str) -> None:
        r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        (dest / name).write_text(r.stdout, encoding="utf-8")

    text("git-head.txt", "git", "rev-parse", "HEAD", "origin/main")
    text("git-status.txt", "git", "status", "--porcelain=v1", "--branch", "--untracked-files=all")
    text("git-tracked-changes.patch", "git", "diff")
    text("pip-freeze.txt", sys.executable, "-m", "pip", "freeze")
    text("verify-weights.json", sys.executable, "scripts/ai/run_e2.py", "verify-weights")
    data_root = core_data_root()
    (dest / "configuration.json").write_text(grouped_cv.dumps({
        "arms": e5.ARMS, "seeds": e5.SEEDS, "units": e5.UNITS, "folds_sha256": e5.FOLDS_SHA256, "feature_run": e5.CV_RUN,
        "snapshot_id": grouped_cv.SNAPSHOT_ID,
        "snapshot_checksums_sha256": e2.sha256_file(data_root / "datasets" / "CORE_CDW_SEGMENTATION_v1.0" / "checksums.sha256"),
        "environment": records.environment(), "utc": records.utc_now()}), encoding="utf-8")
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(dest).as_posix()}\n"
                   for p in sorted(dest.rglob("*")) if p.is_file())
    (dest / "SHA256SUMS").write_text(sums, encoding="utf-8", newline="\n")
    print(f"bundle: {dest} ({sums.count(chr(10))} files)")


def frozen(out: Path) -> None:
    """Refuse to train if the protocol or any bundled source has changed since `bundle`."""
    manifest = dict(line.split("  ", 1)[::-1] for line in (out / "source-bundle" / "SHA256SUMS").read_text("utf-8").splitlines())
    changed = [rel[4:] for rel, digest in manifest.items() if rel.startswith("src/") and e2.sha256_file(REPO / rel[4:]) != digest]
    if changed or f"src/{PROTOCOL}" not in manifest:
        raise SystemExit(f"source or protocol differs from the frozen bundle: {changed}")


def completed(out: Path, arm: str, seed: int) -> list[Path]:
    return [d for d in sorted((out / "units").glob(f"{arm}-s{seed}-*"))
            if (d / "run.json").is_file() and json.loads((d / "run.json").read_text("utf-8"))["status"] == "completed"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["bundle", "gate", "all", "unit"])
    ap.add_argument("--arm", choices=list(e5.ARMS))
    ap.add_argument("--seed", type=int, choices=e5.SEEDS)
    a = ap.parse_args(argv)
    root = core_data_root()
    out = root / "runs" / e5.EXPERIMENT_DIR
    (out / "logs").mkdir(parents=True, exist_ok=True)
    if a.command == "bundle":
        bundle(out)
        return 0
    frozen(out)
    if a.command == "all":
        gate_file = out / "preflight" / "gate.json"
        if not gate_file.is_file() or not json.loads(gate_file.read_text("utf-8"))["passed"]:
            raise SystemExit("the gate has not passed")
        failures = []
        for arm, seed in e5.UNITS:
            if completed(out, arm, seed):
                grouped_cv.log(f"skip {arm} seed {seed}: already completed")
                continue
            earlier = len(list((out / "units").glob(f"{arm}-s{seed}-*")))
            grouped_cv.log(f"start {arm} seed {seed}" + (f" (restart; {earlier} earlier attempt(s) kept)" if earlier else ""))
            with (out / "logs" / f"{arm}-s{seed}-attempt{earlier + 1}.log").open("w", encoding="utf-8") as fh:
                code = subprocess.run([sys.executable, "-u", str(Path(__file__).resolve()), "unit", "--arm", arm, "--seed",
                                       str(seed)], cwd=REPO, stdout=fh, stderr=subprocess.STDOUT).returncode
            grouped_cv.log(f"end {arm} seed {seed}: exit {code}")
            failures += [] if code == 0 else [(arm, seed, code)]
        grouped_cv.log(f"all done; failures: {failures}")
        return 1 if failures else 0
    opened: set[str] = set()
    seal(root, opened)
    if a.command == "gate":
        (out / "preflight").mkdir(exist_ok=True)
        result = e5.gate(root)
        (out / "preflight" / "gate.json").write_text(grouped_cv.dumps(result), encoding="utf-8")
        (out / "preflight" / "gate-opened-files.txt").write_text("\n".join(sorted(opened)) + "\n", encoding="utf-8")
        print(json.dumps({"passed": result["passed"], **result["reuse_of_e2_seed123"]}))
        return 0 if result["passed"] else 1
    if not a.arm or not a.seed or (a.arm, a.seed) not in e5.UNITS:
        raise SystemExit("choose a planned --arm and --seed (E2 seed 123 is reused, not run)")
    if completed(out, a.arm, a.seed):
        raise SystemExit("this arm and seed is already completed; it is never overwritten")
    unit = out / "units" / records.new_run_id(f"{a.arm}-s{a.seed}")
    unit = unit.with_name(f"{a.arm}-s{a.seed}-{unit.name.split('-', 2)[-1]}")
    code_files = [p for p in source_files() if p.suffix == ".py" or p.suffix == ".md"]
    try:
        e5.run_unit(root, a.arm, a.seed, unit, code_files, REPO)
    finally:
        if unit.is_dir():
            (unit / "opened-files.txt").write_text("\n".join(sorted(opened)) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
