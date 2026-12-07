"""Stage a Vercel deployment from the repository, so no deployment depends on local files.

    python infrastructure/deploy/stage.py frontend OUT_DIR
    python infrastructure/deploy/stage.py model OUT_DIR [--onnx PATH]

Then deploy the staged folder (``npx vercel deploy OUT_DIR --prod``; see
docs/02-architecture/DEPLOYMENT.md). Only files tracked by Git are copied, so local test
output, caches and secrets never leave the machine.

* ``frontend``: ``frontend/`` and ``contracts/`` (the build imports the inference
  taxonomy). The Vercel project's Root Directory is ``frontend``.
* ``model``: the ONNX serverless function (D-051): ``ml/serving`` without the PyTorch
  entry points, the model package, ``contracts/inference/v1``, the exported ``model.onnx``
  (checked against the package's ``onnx.json``) and an ``app.py`` entry point.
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

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = Path("ml/model/core-seg-e2-seed123-repro-v1.0")
SERVING = ("__init__.py", "app.py", "onnx_model.py", "protocol.py", "segment.py", "serverless.py")

MODEL_ENTRY = '''import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "ml"))

from serving.serverless import app  # noqa: E402,F401
'''
MODEL_VERCEL = {"functions": {"app.py": {"maxDuration": 300, "includeFiles": "{ml,contracts}/**"}}}


def tracked(*paths: str) -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--", *paths], cwd=ROOT, check=True, capture_output=True
    ).stdout
    return [Path(p) for p in out.decode().split("\0") if p]


def copy(files: list[Path], out: Path) -> None:
    for rel in files:
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def stage_frontend(out: Path) -> None:
    copy(tracked("frontend", "contracts"), out)


def stage_model(out: Path, onnx: Path | None) -> None:
    copy([Path("ml/serving") / name for name in SERVING], out)
    copy(tracked(str(PACKAGE)), out)
    copy(tracked("contracts/inference/v1"), out)
    record = json.loads((ROOT / PACKAGE / "onnx.json").read_text(encoding="utf-8"))
    source = onnx or Path(
        os.environ.get("CORE_ONNX_MODEL")
        or Path(os.environ.get("CORE_DATA_ROOT", "")) / "onnx" / "model.onnx"
    )
    if not source.is_file():
        sys.exit(f"no model.onnx at {source}: run `python -m serving.export_onnx DIR` in ml/ first")
    if sha256(source) != record["sha256"]:
        sys.exit("model.onnx does not match onnx.json: export it again from this package")
    shutil.copy2(source, out / PACKAGE / record["file"])
    (out / "app.py").write_text(MODEL_ENTRY, encoding="utf-8")
    (out / "vercel.json").write_text(json.dumps(MODEL_VERCEL, indent=2) + "\n", encoding="utf-8")
    shutil.copy2(ROOT / "ml/serving/requirements-serverless.txt", out / "requirements.txt")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("unit", choices=("frontend", "model"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--onnx", type=Path, help="exported model.onnx (model only)")
    args = parser.parse_args()
    out: Path = args.out.resolve()
    if out.exists() and any(p.name != ".vercel" for p in out.iterdir()):
        sys.exit(f"{out} is not empty (a .vercel link folder is allowed)")
    out.mkdir(parents=True, exist_ok=True)
    if args.unit == "frontend":
        stage_frontend(out)
    else:
        stage_model(out, args.onnx)
    print(f"staged {args.unit} in {out}")


if __name__ == "__main__":
    main()
