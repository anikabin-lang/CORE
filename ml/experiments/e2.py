"""E2: frozen DINOv2 ViT-S/14 features + linear segmentation head on CDW-Seg v1 (train/val only).

Implements docs/03-ai-and-data/EVALUATION_HARNESS.md §5 (preprocessing and feature-to-mask
alignment) and docs/03-ai-and-data/E2_EXPERIMENT.md. The test split is never readable from here:
all data access goes through `GuardedSplit` (allowed partitions {"train", "val"}).

Settings the benchmark protocol does not fix are marked `proposed` in `E2Config` and documented in
E2_EXPERIMENT.md; they are pre-registered in code before any real run.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import time
import traceback
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

import numpy as np
import torch
import yaml
from PIL import Image

from evaluation import (LabelSpace, MajorityClassBaseline, Sample, SemSegEvaluator, TrainingCompositionBaseline,
                        evaluate_fraction_predictions, label_space_from_mapping, to_json)
from evaluation.semseg import map_to_scored

from . import records
from .cache import FeatureCache, cache_key
from .guard import E2_ALLOWED, AccessLog, GuardedSplit
from .paths import REPO_ROOT, core_data_root
from .weights import DINOV2_SMALL, PinnedModel, model_dir, sha256_file, verify_all

IGNORE_INDEX = 255


def _log(msg: str) -> None:
    """Timestamped progress line on stderr (captured in the execution log)."""
    import sys
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def _memory() -> dict:
    try:
        import psutil
        mi = psutil.Process().memory_info()
        out = {"rss_mib": round(mi.rss / 2**20, 1)}
        if hasattr(mi, "peak_wset"):
            out["peak_working_set_mib"] = round(mi.peak_wset / 2**20, 1)
        return out
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}
SPEC_MEAN = (0.485, 0.456, 0.406)
SPEC_STD = (0.229, 0.224, 0.225)


# ============================================================================ configuration

@dataclass(frozen=True)
class PreprocessConfig:
    long_side: int = 518
    rounding: str = "round_half_up_exact_integer"      # w' = floor((2*w*L + m) / (2*m)), m = max(w, h)
    resize_library: str = "PIL.Image.resize"
    resample: str = "BILINEAR"                          # Pillow convolution resampling (antialiased on downscale)
    mean: tuple[float, float, float] = SPEC_MEAN
    std: tuple[float, float, float] = SPEC_STD
    pad_multiple: int = 14
    pad_side: str = "bottom_right"
    pad_value_after_normalisation: float = 0.0
    exif_transpose: bool = False                        # manifest images are already EXIF-oriented


@dataclass(frozen=True)
class ExtractionConfig:
    output: str = "last_hidden_state"                   # post final layernorm
    drop_cls: bool = True
    register_tokens: int = 0
    dtype: str = "float32"
    layout: str = "C,H_patch,W_patch from row-major patch tokens"
    attn_implementation: str = "eager"


@dataclass(frozen=True)
class TargetConfig:
    rule: str = "majority scored class within per-axis-scaled patch footprint at original label resolution"
    min_scored_fraction: float = 0.5
    tie_break: str = "lowest scored index"
    ignore_index: int = IGNORE_INDEX


@dataclass(frozen=True)
class TrainConfig:  # all values below are PROPOSED defaults (protocol does not fix them)
    seed: int = 0
    optimizer: str = "AdamW"
    lr: float = 1e-3
    betas: tuple[float, float] = (0.9, 0.999)
    weight_decay: float = 1e-4
    epochs: int = 30
    batch_images: int = 8
    loss: str = "cross_entropy, unweighted, mean over non-ignored patches in the batch"
    init: str = "torch default Conv2d init under torch.manual_seed(seed)"
    eval_every: int = 5                                  # plus the final epoch
    num_threads: int = 6
    # E4 (optional; None = E2 behaviour, bit-identical): "inv_sqrt_freq" = weights from TRAIN patch-target
    # frequencies f_c (ignore excluded): w_c = f_c^-1/2, normalised so sum_c f_c*w_c = 1, then capped at
    # class_weight_cap; classes with no train patches get weight 0 (cannot occur as targets).
    class_weighting: str | None = None
    class_weight_cap: float = 5.0


@dataclass(frozen=True)
class SelectionConfig:
    metric: str = "mean IoU over material classes present in val GT, excluding `exclude_classes`"
    exclude_classes: tuple[str, ...] = ("soil_fines", "gypsum_plasterboard")  # below coverage thresholds in val
    mode: str = "max"
    tie_break: str = "earliest_epoch"


@dataclass(frozen=True)
class E2Config:
    experiment_id: str = "E2"
    dataset_id: str = "cdw-seg"
    dataset_version: str = "v1"
    split_id: str = "cdw-seg-v1-inferred-groups-v0"
    mapping_file: str = "datasets/mappings/cdw-seg-v1.yaml"
    cache_name: str = "e2"   # feature-cache directory; E4 (518 px) reuses "e2" because its keys are identical
    preprocess: PreprocessConfig = field(default_factory=PreprocessConfig)
    extraction: ExtractionConfig = field(default_factory=ExtractionConfig)
    targets: TargetConfig = field(default_factory=TargetConfig)
    train: TrainConfig = field(default_factory=TrainConfig)
    selection: SelectionConfig = field(default_factory=SelectionConfig)


@dataclass(frozen=True)
class E2Paths:
    manifest_dir: Path
    mapping_path: Path
    data_root: Path
    experiment: str = "e2"
    cache_name: str = "e2"

    @classmethod
    def default(cls, cfg: E2Config) -> "E2Paths":
        return cls(REPO_ROOT / "datasets" / "manifests" / "public" / cfg.dataset_id / cfg.dataset_version,
                   REPO_ROOT / cfg.mapping_file, core_data_root(), cfg.experiment_id.lower(), cfg.cache_name)

    @property
    def runs_root(self) -> Path:
        return self.data_root / "runs" / self.experiment

    @property
    def cache_root(self) -> Path:
        return self.data_root / "cache" / "core" / self.cache_name

    @property
    def access_log(self) -> Path:
        return self.runs_root / "test_access.jsonl"


# ============================================================================ data

def load_label_space(mapping_path: Path) -> LabelSpace:
    """From the committed mapping's `source_id` fields (never from COCO annotations, which hold test labels)."""
    m = yaml.safe_load(Path(mapping_path).read_text("utf-8"))
    idx = {l["source_label"]: int(l["source_id"]) for l in m["labels"] if l.get("source_id") is not None}
    return label_space_from_mapping(m, idx)


def read_jsonl(path: Path) -> Iterator[dict]:
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


_ID_RE = re.compile(r'"source_image_id"\s*:\s*"((?:[^"\\]|\\.)*)"')


def read_manifest_allowed(path: Path, allowed_ids: set[str]) -> Iterator[dict]:
    """Yield parsed manifest rows ONLY for allowed ids. Other lines are skipped on their raw id and are
    never JSON-parsed, so per-image labels of blocked (e.g. test) rows are never loaded."""
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            m = _ID_RE.search(line)
            if not m or json.loads(f'"{m.group(1)}"') not in allowed_ids:
                continue
            yield json.loads(line)


def open_guarded(cfg: E2Config, paths: E2Paths, run_id: str) -> tuple[GuardedSplit, Path, dict]:
    ds_yaml = yaml.safe_load((paths.manifest_dir / "dataset.yaml").read_text("utf-8"))
    split_file = paths.manifest_dir / "splits" / f"{cfg.split_id}.jsonl"
    split_rows = list(read_jsonl(split_file))  # ids + partition names only (needed to recognise refusals)
    allowed_ids = {r["source_image_id"] for r in split_rows if r["split"] in E2_ALLOWED}
    guard = GuardedSplit(split_rows, read_manifest_allowed(paths.manifest_dir / "manifest.jsonl", allowed_ids),
                         AccessLog(paths.access_log), run_id=run_id, allowed=E2_ALLOWED)
    files_root = paths.data_root / ds_yaml["extraction"]["files_root"]
    return guard, files_root, ds_yaml


def load_image(rec: dict, files_root: Path, verify_sha: bool = True) -> Image.Image:
    p = files_root / rec["relative_path"]
    if verify_sha and sha256_file(p) != rec["checksum_sha256"]:
        raise ValueError(f"{rec['source_image_id']}: image sha256 differs from manifest")
    im = Image.open(p)
    im.load()
    return im.convert("RGB")


def load_mask(rec: dict, files_root: Path, expected_size: tuple[int, int] | None = None) -> np.ndarray:
    ap = rec["annotation_path"]
    p = files_root / (ap["voc_class_png"] if isinstance(ap, dict) else ap)
    with Image.open(p) as m:
        if m.mode not in ("P", "L"):
            raise ValueError(f"{rec['source_image_id']}: mask mode {m.mode} is not an index map")
        if expected_size is not None and m.size != expected_size:
            raise ValueError(f"{rec['source_image_id']}: mask size {m.size} != image size {expected_size}")
        return np.asarray(m, dtype=np.uint8).copy()


# ============================================================================ preprocessing

def resize_dims(w: int, h: int, long_side: int) -> tuple[int, int]:
    """Aspect-preserving resize with the long side = `long_side`, exact round-half-up."""
    m = max(w, h)
    return (2 * w * long_side + m) // (2 * m), (2 * h * long_side + m) // (2 * m)


def padded(n: int, multiple: int) -> int:
    return -(-n // multiple) * multiple


def preprocess(img: Image.Image, cfg: PreprocessConfig) -> tuple[torch.Tensor, dict]:
    w, h = img.size
    nw, nh = resize_dims(w, h, cfg.long_side)
    resized = img.resize((nw, nh), resample=getattr(Image.Resampling, cfg.resample))
    x = torch.from_numpy(np.asarray(resized, dtype=np.float32) / 255.0).permute(2, 0, 1)
    x = (x - torch.tensor(cfg.mean).view(3, 1, 1)) / torch.tensor(cfg.std).view(3, 1, 1)
    ph, pw = padded(nh, cfg.pad_multiple), padded(nw, cfg.pad_multiple)
    out = torch.full((3, ph, pw), cfg.pad_value_after_normalisation, dtype=torch.float32)
    out[:, :nh, :nw] = x
    geom = {"original_wh": [w, h], "content_wh": [nw, nh], "padded_wh": [pw, ph],
            "grid_hw": [ph // cfg.pad_multiple, pw // cfg.pad_multiple]}
    return out, geom


# ============================================================================ frozen backbone

class FrozenDinov2:
    def __init__(self, model: PinnedModel = DINOV2_SMALL, directory: Path | None = None,
                 cfg: ExtractionConfig = ExtractionConfig(), pre: PreprocessConfig = PreprocessConfig()) -> None:
        from transformers import Dinov2Model
        d = directory or model_dir(model)
        self.verification = verify_all(model, d)  # sha256 / git-blob check before loading
        pp = json.loads((d / "preprocessor_config.json").read_text("utf-8"))
        if tuple(pp["image_mean"]) != tuple(pre.mean) or tuple(pp["image_std"]) != tuple(pre.std):
            raise ValueError("checkpoint mean/std differ from the E2 specification")
        self.model = Dinov2Model.from_pretrained(str(d), local_files_only=True, use_safetensors=True,
                                                 attn_implementation=cfg.attn_implementation)
        if self.model.config.model_type != "dinov2" or getattr(self.model.config, "num_register_tokens", 0):
            raise ValueError("expected a DINOv2 model without register tokens")
        self.model.eval()
        self.model.requires_grad_(False)
        self.patch = int(self.model.config.patch_size)
        self.channels = int(self.model.config.hidden_size)
        self.spec = model
        self.checkpoint_sha256 = next(v["sha256"] for v in self.verification if v["file"] == "model.safetensors")

    def assert_frozen(self) -> None:
        if self.model.training or any(p.requires_grad for p in self.model.parameters()):
            raise RuntimeError("backbone is not frozen")

    def features(self, x: torch.Tensor) -> np.ndarray:
        """x: (3, H, W) normalised, H and W multiples of patch. Returns float32 (C, H/patch, W/patch)."""
        self.assert_frozen()
        _, h, w = x.shape
        gh, gw = h // self.patch, w // self.patch
        with torch.inference_mode():
            tokens = self.model(pixel_values=x[None]).last_hidden_state
        if tokens.shape[1] != gh * gw + 1:
            raise ValueError(f"token count {tokens.shape[1]} != {gh}x{gw}+1")
        f = tokens[0, 1:].reshape(gh, gw, self.channels).permute(2, 0, 1).contiguous()
        return f.numpy().astype(np.float32, copy=False)


# ============================================================================ targets & alignment

def patch_index_map(orig_hw: tuple[int, int], content_hw: tuple[int, int], grid_hw: tuple[int, int], patch: int) -> np.ndarray:
    """Patch index for every ORIGINAL pixel, using per-axis scales (matches the inference upsampling)."""
    H, W = orig_hw
    h, w = content_hw
    gh, gw = grid_hw
    rows = (np.arange(H, dtype=np.int64) * h) // (patch * H)
    cols = (np.arange(W, dtype=np.int64) * w) // (patch * W)
    if rows.max(initial=0) >= gh or cols.max(initial=0) >= gw:
        raise ValueError("patch index outside grid")
    return rows[:, None] * gw + cols[None, :]


def patch_targets(mask: np.ndarray, space: LabelSpace, content_hw: tuple[int, int], grid_hw: tuple[int, int],
                  patch: int, cfg: TargetConfig = TargetConfig()) -> np.ndarray:
    k = len(space.scored)
    g = map_to_scored(space, mask)          # K = not scored (ignore / unmapped)
    pidx = patch_index_map(mask.shape, content_hw, grid_hw, patch)
    p = grid_hw[0] * grid_hw[1]
    footprint = np.bincount(pidx.ravel(), minlength=p)
    sc = g < k
    hist = np.bincount((pidx[sc] * k + g[sc]).ravel(), minlength=p * k).reshape(p, k)
    scored = hist.sum(axis=1)
    target = hist.argmax(axis=1).astype(np.int64)  # lowest index on ties
    target[(footprint == 0) | (scored < cfg.min_scored_fraction * footprint)] = cfg.ignore_index
    return target.reshape(grid_hw)


def logits_to_mask(logits: torch.Tensor, geom: dict, patch: int, scored_ids: np.ndarray) -> np.ndarray:
    """(K, gh, gw) logits -> source-id mask at ORIGINAL resolution (spec §5 'Inference to mask')."""
    gh, gw = logits.shape[-2:]
    nw, nh = geom["content_wh"]
    W, H = geom["original_wh"]
    x = torch.nn.functional.interpolate(logits[None].float(), size=(gh * patch, gw * patch), mode="bilinear",
                                        align_corners=False)[:, :, :nh, :nw]
    x = torch.nn.functional.interpolate(x, size=(H, W), mode="bilinear", align_corners=False)
    return scored_ids[x[0].argmax(0).numpy()]


# ============================================================================ head & training

class LinearHead(torch.nn.Module):
    """A single 1x1 convolution over frozen features: genuinely linear, no hidden layers."""

    def __init__(self, channels: int, classes: int) -> None:
        super().__init__()
        self.proj = torch.nn.Conv2d(channels, classes, kernel_size=1)

    def forward(self, f: torch.Tensor) -> torch.Tensor:
        return self.proj(f)


def set_determinism(seed: int, threads: int) -> None:
    torch.manual_seed(seed)
    np.random.seed(seed)
    torch.set_num_threads(threads)
    torch.use_deterministic_algorithms(True)


def head_state_sha(head: LinearHead) -> str:
    h = hashlib.sha256()
    for k, v in sorted(head.state_dict().items()):
        h.update(k.encode() + v.detach().cpu().numpy().tobytes())
    return h.hexdigest()


def selection_score(result: dict, sel: SelectionConfig) -> float | None:
    vals = [v["iou"] for n, v in result["per_class"].items()
            if v["role"] == "material" and v["status"] == "present" and n not in sel.exclude_classes]
    return float(sum(vals) / len(vals)) if vals else None


def select_checkpoint(history: list[dict], sel: SelectionConfig) -> dict:
    """history items: {"epoch": int, "score": float|None, ...}. Max score; ties -> earliest epoch."""
    scored = [h for h in history if h.get("score") is not None]
    if not scored:
        raise ValueError("no evaluated checkpoint has a selection score")
    best = max(scored, key=lambda h: (h["score"], -h["epoch"]))
    return best


def class_weights(train_items: list[tuple[np.ndarray, np.ndarray]], classes: int, cfg: TrainConfig) -> dict | None:
    """Class weights from TRAIN patch targets only (see TrainConfig.class_weighting)."""
    if cfg.class_weighting is None:
        return None
    if cfg.class_weighting != "inv_sqrt_freq":
        raise ValueError(f"unknown class_weighting {cfg.class_weighting!r}")
    counts = np.zeros(classes, dtype=np.int64)
    for _, t in train_items:
        v = t[t != IGNORE_INDEX]
        counts += np.bincount(v.ravel(), minlength=classes)[:classes]
    f = counts / counts.sum()
    w = np.where(f > 0, np.power(f, -0.5, where=f > 0, out=np.zeros_like(f)), 0.0)
    w = w / float((f * w).sum())
    capped = np.minimum(w, cfg.class_weight_cap)
    return {"rule": "w=f^-0.5, normalised sum(f*w)=1, then capped", "cap": cfg.class_weight_cap,
            "train_patch_counts": counts.tolist(), "frequencies": [round(float(x), 6) for x in f],
            "weights_before_cap": [round(float(x), 6) for x in w], "weights": [round(float(x), 6) for x in capped],
            "_tensor": torch.tensor(capped, dtype=torch.float32)}


def train_head(train_items: list[tuple[np.ndarray, np.ndarray]], classes: int, cfg: TrainConfig,
               evaluate: Callable[[LinearHead], dict], sel: SelectionConfig) -> dict:
    set_determinism(cfg.seed, cfg.num_threads)
    cw = class_weights(train_items, classes, cfg)
    wt = None if cw is None else cw.pop("_tensor")
    channels = train_items[0][0].shape[0]
    head = LinearHead(channels, classes)
    opt = torch.optim.AdamW(head.parameters(), lr=cfg.lr, betas=cfg.betas, weight_decay=cfg.weight_decay)
    gen = torch.Generator().manual_seed(cfg.seed)
    feats = [torch.from_numpy(f) for f, _ in train_items]
    tgts = [torch.from_numpy(t) for _, t in train_items]
    history, train_log, states = [], [], {}
    eval_seconds = 0.0
    t_start = time.perf_counter()
    for epoch in range(1, cfg.epochs + 1):
        head.train()
        order = torch.randperm(len(feats), generator=gen).tolist()
        tot_loss, tot_n, correct = 0.0, 0, 0
        for b in range(0, len(order), cfg.batch_images):
            idx = order[b:b + cfg.batch_images]
            opt.zero_grad(set_to_none=True)
            loss_sum = torch.zeros(())
            n = 0
            for i in idx:
                logits = head(feats[i][None])
                t = tgts[i][None]
                loss_sum = loss_sum + torch.nn.functional.cross_entropy(logits, t, weight=wt, ignore_index=IGNORE_INDEX,
                                                                        reduction="sum")
                valid = t != IGNORE_INDEX
                n += int(valid.sum())
                correct += int((logits.argmax(1)[valid] == t[valid]).sum())
            if n == 0:
                continue
            (loss_sum / n).backward()
            opt.step()
            tot_loss += float(loss_sum.detach())
            tot_n += n
        train_log.append({"epoch": epoch, "loss": tot_loss / max(tot_n, 1), "patch_accuracy": correct / max(tot_n, 1),
                          "train_patches": tot_n})
        if epoch % cfg.eval_every == 0 or epoch == cfg.epochs:
            head.eval()
            te = time.perf_counter()
            with torch.no_grad():
                res = evaluate(head)
            eval_seconds += time.perf_counter() - te
            score = selection_score(res, sel)
            _log(f"epoch {epoch}: train loss {train_log[-1]['loss']:.4f}, val selection score {score}")
            history.append({"epoch": epoch, "score": score, "summary": res["summary"]})
            states[epoch] = (copy.deepcopy(head.state_dict()), res)
    best = select_checkpoint(history, sel)
    final_state, final_res = states[cfg.epochs]
    best_state, best_res = states[best["epoch"]]
    total = time.perf_counter() - t_start
    return {"train_log": train_log, "history": history, "selected_epoch": best["epoch"], "selected_score": best["score"],
            "selected_state": best_state, "selected_result": best_res, "last_state": final_state,
            "last_result": final_res, "train_seconds_excl_validation": round(total - eval_seconds, 2), "class_weights": cw,
            "validation_seconds": round(eval_seconds, 2)}


# ============================================================================ pipeline

def _cache_inputs(cfg: E2Config, backbone: FrozenDinov2, image_sha: str, geom: dict, space: LabelSpace) -> dict:
    import PIL
    import transformers
    return {"image_sha256": image_sha, "model_repo": backbone.spec.repo, "model_revision": backbone.spec.revision,
            "checkpoint_sha256": backbone.checkpoint_sha256, "preprocess": asdict(cfg.preprocess),
            "input_geometry": geom, "extraction": asdict(cfg.extraction), "dataset": f"{cfg.dataset_id}@{cfg.dataset_version}",
            "taxonomy_version": space.version,
            "libs": {"torch": torch.__version__, "transformers": transformers.__version__, "pillow": PIL.__version__}}


def extract_all(ids: list[str], guard: GuardedSplit, files_root: Path, backbone: FrozenDinov2, cache: FeatureCache,
                cfg: E2Config, space: LabelSpace) -> dict[str, dict]:
    out = {}
    for n, sid in enumerate(ids, 1):
        if n % 25 == 0 or n == len(ids):
            _log(f"features {n}/{len(ids)} (cache hits {cache.hits}, misses {cache.misses})")
        rec = guard.record(sid)
        img = load_image(rec, files_root)
        x, geom = preprocess(img, cfg.preprocess)
        inputs = _cache_inputs(cfg, backbone, rec["checksum_sha256"], geom, space)
        f = cache.get(inputs)
        if f is None:
            f = backbone.features(x)
            cache.put(inputs, f)
        if list(f.shape) != [backbone.channels, *geom["grid_hw"]]:
            raise ValueError(f"{sid}: feature shape {f.shape} != expected")
        out[sid] = {"features": f, "geom": geom, "cache_key": cache_key(inputs), "rec": rec}
    return out


def run_e2(cfg: E2Config = E2Config(), paths: E2Paths | None = None, model: PinnedModel = DINOV2_SMALL,
           model_directory: Path | None = None, extra_code_files: tuple[Path, ...] = ()) -> dict:
    t0 = time.perf_counter()
    started = records.utc_now()
    paths = paths or E2Paths.default(cfg)
    run_id = records.new_run_id(cfg.experiment_id)
    run_dir = records.make_run_dir(paths.runs_root, run_id)
    stages: list[str] = []
    ctx: dict[str, Any] = {}
    try:
        return _run_body(cfg, paths, model, model_directory, extra_code_files, run_id, run_dir, started, t0, stages, ctx)
    except BaseException as exc:
        failed = {k: None for k in records.REQUIRED_KEYS}
        guard_obj = ctx.get("guard")
        failed.update({
            "run_id": run_id, "utc_started": started, "utc_finished": records.utc_now(),
            "duration_seconds": round(time.perf_counter() - t0, 2), "experiment_id": cfg.experiment_id,
            "status": "failed", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc(),
            "stages_completed": stages, "test_split_accessed": False,
            "test_access_log": {"path": str(paths.access_log),
                                "rejections_this_run": guard_obj.rejections if guard_obj else 0},
            "artifacts": {"run_dir": str(run_dir)}, "git": records.git_state(),
        })
        records.write_record(run_dir, failed)
        raise


def _run_body(cfg: E2Config, paths: E2Paths, model: PinnedModel, model_directory: Path | None,
              extra_code_files: tuple[Path, ...], run_id: str, run_dir: Path, started: str, t0: float,
              stages: list[str], ctx: dict[str, Any]) -> dict:
    set_determinism(cfg.train.seed, cfg.train.num_threads)
    timings: dict[str, float] = {}
    tic = time.perf_counter()
    _log(f"run {run_id}: seed {cfg.train.seed}, loading backbone")

    space = load_label_space(paths.mapping_path)
    scored_ids = np.array([c.id for c in space.scored], dtype=np.int64)
    backbone = FrozenDinov2(model, model_directory, cfg.extraction, cfg.preprocess)
    stages.append("backbone_loaded_and_verified")
    guard, files_root, ds_yaml = open_guarded(cfg, paths, run_id)
    ctx["guard"] = guard
    cache = FeatureCache(paths.cache_root)
    train_ids, val_ids = guard.ids("train"), guard.ids("val")
    stages.append("split_opened")

    # features (train + val only)
    timings["setup_and_backbone_load"] = round(time.perf_counter() - tic, 2)
    tic = time.perf_counter()
    feats = extract_all(train_ids + val_ids, guard, files_root, backbone, cache, cfg, space)
    stages.append("features_extracted")
    timings["feature_extraction_or_cache_load"] = round(time.perf_counter() - tic, 2)
    tic = time.perf_counter()

    # training targets
    train_items = []
    for sid in train_ids:
        fe = feats[sid]
        mask = load_mask(fe["rec"], files_root, tuple(fe["geom"]["original_wh"]))
        t = patch_targets(mask, space, tuple(fe["geom"]["content_wh"][::-1]), tuple(fe["geom"]["grid_hw"]),
                          backbone.patch, cfg.targets)
        train_items.append((fe["features"], t))
    ignored_target_fraction = float(np.mean([np.mean(t == IGNORE_INDEX) for _, t in train_items]))
    stages.append("train_targets_built")
    timings["train_targets"] = round(time.perf_counter() - tic, 2)
    _log("train targets built; loading val masks and evaluating baselines")
    tic = time.perf_counter()

    # validation ground truth (uint8, original resolution)
    val_gt = {sid: load_mask(feats[sid]["rec"], files_root, tuple(feats[sid]["geom"]["original_wh"])) for sid in val_ids}

    def train_samples() -> Iterator[Sample]:
        for sid in train_ids:
            fe = feats[sid]
            yield Sample(sid, fe["rec"]["_partition"], load_mask(fe["rec"], files_root, tuple(fe["geom"]["original_wh"])))

    # baselines (fit on train only; evaluated on val)
    maj = MajorityClassBaseline(space).fit(train_samples())
    ev = SemSegEvaluator(space)
    for sid in val_ids:
        ev.add(sid, val_gt[sid], maj.predict(val_gt[sid].shape))
    majority_result = ev.result()
    comp = TrainingCompositionBaseline(space).fit(train_samples())
    comp_result = evaluate_fraction_predictions(space, ((sid, val_gt[sid], None) for sid in val_ids), comp.predict_fractions())
    stages.append("baselines_evaluated")
    timings["val_masks_and_baselines"] = round(time.perf_counter() - tic, 2)
    _log("baselines done; training linear head")

    def evaluate(head: LinearHead) -> dict:
        e = SemSegEvaluator(space)
        for sid in val_ids:
            fe = feats[sid]
            logits = head(torch.from_numpy(fe["features"])[None])[0]
            e.add(sid, val_gt[sid], logits_to_mask(logits, fe["geom"], backbone.patch, scored_ids))
        return e.result()

    trained = train_head(train_items, len(scored_ids), cfg.train, evaluate, cfg.selection)
    backbone.assert_frozen()
    stages.append("head_trained_and_selected")
    timings["head_training_excl_validation"] = trained["train_seconds_excl_validation"]
    timings["validation_passes"] = trained["validation_seconds"]
    _log(f"selected epoch {trained['selected_epoch']} (score {trained['selected_score']})")

    # artefacts
    from safetensors.torch import save_file
    art = {}
    for name, state in (("head_selected", trained["selected_state"]), ("head_last", trained["last_state"])):
        p = run_dir / f"{name}.safetensors"
        save_file({k: v.contiguous() for k, v in state.items()}, str(p))
        art[name] = {"path": str(p), "sha256": sha256_file(p)}
    for name, obj in (("val_result_selected", trained["selected_result"]), ("val_result_last_epoch", trained["last_result"]),
                      ("baseline_majority_val", majority_result),
                      ("baseline_composition_val", comp_result)):
        p = run_dir / f"{name}.json"
        p.write_text(to_json(obj), encoding="utf-8")
        art[name] = {"path": str(p), "sha256": sha256_file(p)}

    code_files = sorted({*(REPO_ROOT / "ml" / "evaluation").glob("*.py"), *(REPO_ROOT / "ml" / "experiments").glob("*.py"),
                         *extra_code_files})
    split_file = paths.manifest_dir / "splits" / f"{cfg.split_id}.jsonl"
    sel_res = trained["selected_result"]
    record = {
        "run_id": run_id, "utc_started": started, "utc_finished": records.utc_now(),
        "duration_seconds": round(time.perf_counter() - t0, 2), "experiment_id": cfg.experiment_id,
        "dataset": {"id": cfg.dataset_id, "version": cfg.dataset_version, "files_root": "$CORE_DATA_ROOT/" + ds_yaml["extraction"]["files_root"]},
        "split": {"id": cfg.split_id, "partitions_used": ["train", "val"], "counts": guard.counts()},
        "taxonomy_version": space.version,
        "label_space": space.describe(),
        "model": {"repo": backbone.spec.repo, "revision": backbone.spec.revision, "checkpoint_sha256": backbone.checkpoint_sha256,
                  "files": backbone.verification, "licence": backbone.spec.licence, "frozen": True},
        "preprocessing": asdict(cfg.preprocess), "extraction": asdict(cfg.extraction), "targets": asdict(cfg.targets),
        "feature_cache": {**cache.stats(), "entries_used": len(feats)},
        "training": {**asdict(cfg.train), "train_log": trained["train_log"], "ignored_target_fraction": ignored_target_fraction,
                     "class_weights": trained["class_weights"]},
        "selection_rule": asdict(cfg.selection),
        "selection": {"selected_epoch": trained["selected_epoch"], "selected_score": trained["selected_score"],
                      "history": [{k: h[k] for k in ("epoch", "score")} for h in trained["history"]]},
        "environment": records.environment(), "device": "cpu" if not torch.cuda.is_available() else torch.cuda.get_device_name(0),
        "metrics": {
            "linear_head_val_selected": {"summary": sel_res["summary"], "per_class": sel_res["per_class"],
                                         "composition": {k: v for k, v in sel_res.get("composition", {}).items() if k != "per_image"}},
            "baseline_majority_val": {"summary": majority_result["summary"], "chosen": maj.provenance},
            "baseline_composition_val": {"composition": {k: v for k, v in comp_result["composition"].items() if k != "per_image"},
                                         "fit": comp.provenance},
            "val_coverage_note": {"excluded_from_selection": list(cfg.selection.exclude_classes),
                                  "classes_absent_from_val_gt": sel_res["summary"]["classes_absent_from_gt"]},
        },
        "artifacts": {**art, "run_dir": str(run_dir)},
        "git": records.git_state(),
        "code_hashes": records.file_hashes(code_files),
        "input_hashes": records.file_hashes([paths.manifest_dir / "manifest.jsonl", paths.manifest_dir / "dataset.yaml",
                                             split_file, paths.mapping_path], base=REPO_ROOT),
        "test_split_accessed": guard.test_split_accessed,
        "test_access_log": {"path": str(paths.access_log), "rejections_this_run": guard.rejections},
        "status": "completed",
        "timings_seconds": timings,
        "resources": {**_memory(), "note": "Windows peak working set of this process, measured at end of run"},
        "stages_completed": stages + ["record_written"],
        "notes": {"test_split_accessed": "false by construction: blocked rows are never stored and every request "
                                         "for them raises before a path is built",
                  "code_hashes": "CORE code files only; third-party code is identified by recorded versions",
                  "input_hashes": "manifest bytes are hashed, not interpreted; only train/val rows are parsed"},
    }
    record["record_path"] = str(records.write_record(run_dir, record))
    return record


def smoke(model: PinnedModel = DINOV2_SMALL, directory: Path | None = None, cfg: E2Config = E2Config()) -> dict:
    """Load the pinned checkpoint and run synthetic inputs only (no dataset access)."""
    set_determinism(cfg.train.seed, cfg.train.num_threads)
    t0 = time.perf_counter()
    bb = FrozenDinov2(model, directory, cfg.extraction, cfg.preprocess)
    load_s = time.perf_counter() - t0
    out: dict[str, Any] = {"checkpoint_sha256": bb.checkpoint_sha256, "load_seconds": round(load_s, 2),
                           "frozen": all(not p.requires_grad for p in bb.model.parameters()) and not bb.model.training,
                           "params": sum(p.numel() for p in bb.model.parameters())}
    # (a) non-square synthetic image through the full preprocessing path
    rng = np.random.default_rng(0)
    img = Image.fromarray(rng.integers(0, 256, (480, 640, 3), dtype=np.uint8))
    x, geom = preprocess(img, cfg.preprocess)
    t1 = time.perf_counter()
    f1 = bb.features(x)
    out["forward_seconds"] = round(time.perf_counter() - t1, 3)
    f2 = bb.features(x)
    out["geometry_640x480"] = geom
    out["feature_shape"] = list(f1.shape)
    out["feature_shape_ok"] = list(f1.shape) == [bb.channels, *geom["grid_hw"]]
    out["finite"] = bool(np.isfinite(f1).all())
    out["repeat_identical"] = bool(np.array_equal(f1, f2))
    # (b) layout check: a contrasting block on one patch (r, c), r != c, non-square grid
    gh, gw, p, (r, c) = 28, 37, bb.patch, (5, 20)
    base = np.full((gh * p, gw * p, 3), 128, dtype=np.uint8)
    probe = base.copy()
    probe[r * p:(r + 1) * p, c * p:(c + 1) * p] = (255, 30, 30)
    norm = lambda a: (torch.from_numpy(a.astype(np.float32) / 255).permute(2, 0, 1)  # noqa: E731
                      - torch.tensor(cfg.preprocess.mean).view(3, 1, 1)) / torch.tensor(cfg.preprocess.std).view(3, 1, 1)
    d = np.linalg.norm(bb.features(norm(probe)) - bb.features(norm(base)), axis=0)
    am = np.unravel_index(int(d.argmax()), d.shape)
    out["layout_probe"] = {"block_at": [r, c], "max_change_at": [int(am[0]), int(am[1])],
                           "ok": [int(am[0]), int(am[1])] == [r, c]}
    out["ok"] = bool(out["frozen"] and out["feature_shape_ok"] and out["finite"] and out["repeat_identical"]
                     and out["layout_probe"]["ok"])
    return out


def dry_run(cfg: E2Config = E2Config(), paths: E2Paths | None = None) -> dict:
    """Metadata only: opens the guarded split and counts partitions. Opens no image or mask."""
    paths = paths or E2Paths.default(cfg)
    guard, files_root, _ = open_guarded(cfg, paths, run_id="dry-run")
    space = load_label_space(paths.mapping_path)
    grids: dict[str, int] = {}
    feat_bytes = 0
    problems = []
    p = cfg.preprocess.pad_multiple
    for part in ("train", "val"):
        for rec in guard.iter_records(part):
            w, h = rec.get("image_width"), rec.get("image_height")
            if not (w and h):
                problems.append(f"{rec['source_image_id']}: no width/height in manifest")
                continue
            nw, nh = resize_dims(w, h, cfg.preprocess.long_side)
            gh, gw = padded(nh, p) // p, padded(nw, p) // p
            if ((h - 1) * nh) // (p * h) >= gh or ((w - 1) * nw) // (p * w) >= gw:
                problems.append(f"{rec['source_image_id']}: patch map exceeds grid")
            key = f"{w}x{h} -> {nw}x{nh} -> grid {gh}x{gw}"
            grids[key] = grids.get(key, 0) + 1
            feat_bytes += 384 * gh * gw * 4
    return {"counts": guard.counts(), "label_space": space.describe(), "files_root": str(files_root),
            "train_ids": len(guard.ids("train")), "val_ids": len(guard.ids("val")),
            "geometry_from_manifest_metadata": dict(sorted(grids.items())), "geometry_problems": problems,
            "expected_feature_cache_mb": round(feat_bytes / 2**20, 1),
            "note": "metadata only; no image or mask was opened"}
