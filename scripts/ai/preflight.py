"""CORE AI environment preflight (read-only; installs nothing, downloads nothing).

Records interpreter, package, driver and GPU facts, runs small CPU smoke tests, and runs
GPU / FP16-vs-FP32 checks only if the installed PyTorch build has CUDA. Writes a JSON
record to $CORE_DATA_ROOT/runs/preflight/preflight-<UTC timestamp>.json (outside Git).

Usage (do NOT use `python -I`: packages may live in the user site-packages):
    python scripts/ai/preflight.py [--no-dinov2] [--out DIR]

The DINOv2 timing uses a ViT-S/14 configuration with RANDOM weights (no download) to
measure CPU feasibility of frozen-feature extraction for experiment E2. Its outputs are
meaningless as features; only time, memory and token counts are recorded.
GPU and FP16 checks run only with a CUDA build; the same code path is smoke-tested on CPU
(labelled "not GPU evidence") so it is known to execute.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import platform
import shutil
import site
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ["torch", "torchvision", "numpy", "PIL", "yaml", "scipy", "transformers", "psutil",
            "timm", "pycocotools", "ultralytics", "sam2", "segmentation_models_pytorch", "onnxruntime"]


def step(name: str, fn: Callable[[], Any], out: dict) -> Any:
    t0 = time.perf_counter()
    try:
        res = fn()
        out[name] = {"status": "ok", "seconds": round(time.perf_counter() - t0, 3), **(res or {})}
        return res
    except Exception as e:  # noqa: BLE001 - recorded, never hidden
        out[name] = {"status": "error", "error": f"{type(e).__name__}: {e}"}
        return None


def skip(name: str, reason: str, out: dict) -> None:
    out[name] = {"status": "skipped", "reason": reason}


def redact(p: str | None) -> str | None:
    """Replace the user's home directory so records can be shared."""
    if not p:
        return p
    home = str(Path.home())
    return p.replace(home, "%USERPROFILE%") if p.startswith(home) else p


def interpreter() -> dict:
    user_site = site.getusersitepackages() if hasattr(site, "getusersitepackages") else None
    return {"version": sys.version.split()[0], "implementation": platform.python_implementation(),
            "executable": redact(sys.executable), "platform": platform.platform(), "machine": platform.machine(),
            "user_site": redact(user_site), "enable_user_site": site.ENABLE_USER_SITE,
            "flags_isolated": bool(sys.flags.isolated)}


def packages() -> dict:
    res = {}
    for m in PACKAGES:
        try:
            mod = importlib.import_module(m)
            f = getattr(mod, "__file__", "") or ""
            res[m] = {"version": getattr(mod, "__version__", "?"),
                      "location": "user_site" if "AppData" in f and "Roaming" in f else redact(str(Path(f).parent))}
        except Exception as e:  # noqa: BLE001
            res[m] = {"version": None, "error": type(e).__name__}
    return res


def nvidia_smi() -> dict:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"available": False}
    q = "name,compute_cap,driver_version,memory.total,memory.used,memory.free,pstate"
    r = subprocess.run([exe, f"--query-gpu={q}", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=30)
    head = subprocess.run([exe], capture_output=True, text=True, timeout=30).stdout.splitlines()
    cuda_line = next((l for l in head if "CUDA" in l), "")
    gpus = []
    for line in r.stdout.strip().splitlines():
        name, cc, drv, tot, used, free, pst = [x.strip() for x in line.split(",")]
        gpus.append({"name": name, "compute_capability": cc, "driver_version": drv, "memory_total_mib": int(tot),
                     "memory_used_mib": int(used), "memory_free_mib": int(free), "pstate": pst})
    return {"available": True, "gpus": gpus, "header_cuda": " ".join(cuda_line.replace("|", " ").split())}


def torch_facts() -> dict:
    import torch
    d = {"torch": torch.__version__, "cuda_built": torch.version.cuda, "cuda_available": torch.cuda.is_available(),
         "arch_list": torch.cuda.get_arch_list() if hasattr(torch.cuda, "get_arch_list") else None,
         "cudnn": torch.backends.cudnn.version() if torch.backends.cudnn.is_available() else None,
         "num_threads": torch.get_num_threads(), "default_dtype": str(torch.get_default_dtype())}
    if d["cuda_available"]:
        p = torch.cuda.get_device_properties(0)
        d["device"] = {"name": p.name, "capability": f"{p.major}.{p.minor}", "total_mib": p.total_memory // 2**20}
        free, total = torch.cuda.mem_get_info()
        d["device"]["free_mib"] = free // 2**20
        d["sm_in_arch_list"] = f"sm_{p.major}{p.minor}" in (d["arch_list"] or [])
    return d


def cpu_smoke() -> dict:
    import torch
    torch.manual_seed(0)
    net = torch.nn.Sequential(torch.nn.Conv2d(3, 8, 3, padding=1), torch.nn.ReLU(), torch.nn.Conv2d(8, 4, 1))
    x = torch.randn(2, 3, 32, 32)
    y = net(x)
    loss = torch.nn.functional.cross_entropy(y, torch.randint(0, 4, (2, 32, 32)))
    loss.backward()
    g = sum(float(p.grad.abs().sum()) for p in net.parameters())
    y2 = net(x)
    return {"loss_finite": bool(torch.isfinite(loss)), "grad_finite": g == g and g != float("inf"),
            "repeat_forward_identical": bool(torch.equal(y, y2))}


def torchvision_smoke() -> dict:
    import torch
    from torchvision.ops import nms
    boxes = torch.tensor([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60]], dtype=torch.float32)
    keep = nms(boxes, torch.tensor([0.9, 0.8, 0.7]), 0.5).tolist()
    return {"nms_keep": keep, "nms_expected": [0, 2], "ok": keep == [0, 2]}


def transformers_smoke() -> dict:
    import transformers
    from transformers import Dinov2Config, Dinov2Model  # noqa: F401
    return {"version": transformers.__version__, "dinov2_classes_importable": True}


def dinov2_cpu_timing(sizes: list[int]) -> dict:
    """Random-weight ViT-S/14 (DINOv2-S architecture) forward timing on CPU. No download."""
    import psutil
    import torch
    from transformers import Dinov2Config, Dinov2Model
    torch.manual_seed(0)
    cfg = Dinov2Config(hidden_size=384, num_hidden_layers=12, num_attention_heads=6, intermediate_size=1536,
                       patch_size=14, image_size=518)
    model = Dinov2Model(cfg).eval()
    params = sum(p.numel() for p in model.parameters())
    proc = psutil.Process()
    res: dict[str, Any] = {"params": params, "weights": "random (architecture timing only)", "per_size": {}}
    for s in sizes:
        x = torch.randn(1, 3, s, s)
        with torch.inference_mode():
            model(pixel_values=x)  # warm-up
            times = []
            for _ in range(3):
                t0 = time.perf_counter()
                out = model(pixel_values=x)
                times.append(time.perf_counter() - t0)
        tokens = out.last_hidden_state.shape[1]
        res["per_size"][str(s)] = {"tokens": int(tokens), "patch_grid": s // 14,
                                   "median_seconds": round(sorted(times)[1], 3),
                                   "feature_bytes_fp32": int((tokens - 1) * 384 * 4)}
    # non-square padded input as specified for E2 (518 x 392 -> 37 x 28 patches + CLS = 1037 tokens)
    with torch.inference_mode():
        ns = model(pixel_values=torch.randn(1, 3, 392, 518))
    res["non_square_392x518"] = {"tokens": int(ns.last_hidden_state.shape[1]), "expected": 37 * 28 + 1,
                                 "ok": int(ns.last_hidden_state.shape[1]) == 37 * 28 + 1}
    res["rss_end_mib"] = round(proc.memory_info().rss / 2**20, 1)
    if hasattr(proc.memory_info(), "peak_wset"):
        res["peak_wset_mib"] = round(proc.memory_info().peak_wset / 2**20, 1)
    # linear head forward/backward on cached-feature-sized tensors
    head = torch.nn.Conv2d(384, 9, 1)
    feats = torch.randn(4, 384, 37, 37)
    loss = torch.nn.functional.cross_entropy(head(feats), torch.randint(0, 9, (4, 37, 37)), ignore_index=255)
    loss.backward()
    res["linear_head_backward_ok"] = bool(torch.isfinite(loss))
    return res


def precision_checks(device: str) -> dict:
    """FP32 forward/backward plus FP16-vs-FP32 numerics on `device`.

    Raw FP16 numerics use explicit `.half()` casts (autocast would silently keep softmax and
    layer_norm in FP32 and report a false pass). A separate end-to-end autocast check measures
    what AMP actually does on a tiny conv+softmax network. On CPU this only smoke-tests the code
    path and is NOT evidence about any GPU.
    """
    import torch
    dev = torch.device(device)
    is_cuda = dev.type == "cuda"
    torch.manual_seed(0)
    if is_cuda:
        torch.cuda.reset_peak_memory_stats()
    net = torch.nn.Sequential(torch.nn.Conv2d(3, 32, 3, padding=1), torch.nn.ReLU(), torch.nn.Conv2d(32, 8, 1)).to(dev)
    x = torch.randn(2, 3, 64, 64, device=dev)
    target = torch.randint(0, 8, (2, 64, 64), device=dev)
    loss = torch.nn.functional.cross_entropy(net(x), target)
    loss.backward()
    if is_cuda:
        torch.cuda.synchronize()
    res: dict[str, Any] = {"device": device, "evidence": "gpu" if is_cuda else "code-path smoke test only (not GPU evidence)",
                           "fp32_forward_backward_ok": bool(torch.isfinite(loss))}
    if is_cuda:
        res["fp32_peak_allocated_mib"] = round(torch.cuda.max_memory_allocated() / 2**20, 2)

    a = torch.randn(256, 256, device=dev)
    b = torch.randn(256, 256, device=dev)
    ops = {
        "matmul": lambda u, v: u @ v,
        "conv2d": lambda u, v: torch.nn.functional.conv2d(u[None, None], v[:3, :3][None, None]),
        "softmax_large_logits": lambda u, v: torch.softmax(u * 50, dim=-1),
        "layer_norm_large_values": lambda u, v: torch.nn.functional.layer_norm(u * 1e3, u.shape[-1:]),
        "sum_large": lambda u, v: (u * 100).sum(dim=-1),
    }
    raw = {}
    for name, fn in ops.items():
        try:
            ref = fn(a, b).float()
            half = fn(a.half(), b.half())
            entry = {"computed_dtype": str(half.dtype)}
            half = half.float()
            entry.update({"max_abs_diff": float((ref - half).abs().max()),
                          "rel_l2": float((ref - half).norm() / ref.norm()),
                          "nan_or_inf": bool((~torch.isfinite(half)).any())})
        except Exception as e:  # noqa: BLE001 - e.g. op not implemented for Half on this device
            entry = {"error": f"{type(e).__name__}: {e}"}
        raw[name] = entry
    res["fp16_raw_vs_fp32"] = raw

    try:
        net.zero_grad()
        if is_cuda:
            torch.cuda.reset_peak_memory_stats()
        with torch.autocast(dev.type, dtype=torch.float16 if is_cuda else torch.bfloat16):
            logits = net(x)
            probs = torch.softmax(logits, dim=1)
        amp_loss = torch.nn.functional.cross_entropy(logits.float(), target)
        amp_loss.backward()
        ref_logits = net(x).float()
        res["autocast_end_to_end"] = {
            "dtype": "float16" if is_cuda else "bfloat16 (CPU autocast)",
            "logits_dtype": str(logits.dtype), "softmax_dtype": str(probs.dtype),
            "max_abs_diff_logits": float((ref_logits - logits.float()).detach().abs().max()),
            "loss_finite": bool(torch.isfinite(amp_loss)),
            **({"peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20, 2)} if is_cuda else {}),
        }
    except Exception as e:  # noqa: BLE001
        res["autocast_end_to_end"] = {"error": f"{type(e).__name__}: {e}"}
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-dinov2", action="store_true")
    ap.add_argument("--sizes", default="224,448,518")
    ap.add_argument("--out")
    a = ap.parse_args()
    if not a.out and not os.environ.get("CORE_DATA_ROOT"):
        sys.exit("CORE_DATA_ROOT is not set (and no --out given); refusing to choose a location")

    rec: dict[str, Any] = {"tool": "scripts/ai/preflight.py", "version": "0.1",
                           "utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    rec["interpreter"] = interpreter()
    rec["packages"] = packages()
    checks: dict[str, Any] = {}
    step("nvidia_smi", nvidia_smi, checks)
    tf = step("torch_facts", torch_facts, checks)
    step("cpu_forward_backward", cpu_smoke, checks)
    step("torchvision_ops", torchvision_smoke, checks)
    step("transformers_import", transformers_smoke, checks)
    if a.no_dinov2:
        skip("dinov2_cpu_timing", "--no-dinov2", checks)
    else:
        step("dinov2_cpu_timing", lambda: dinov2_cpu_timing([int(s) for s in a.sizes.split(",")]), checks)
    if tf and tf.get("cuda_available"):
        step("gpu_checks", lambda: precision_checks("cuda:0"), checks)
    else:
        reason = ("installed PyTorch build has no CUDA support (torch.version.cuda is None)"
                  if tf and tf.get("cuda_built") is None else "CUDA not available to PyTorch")
        skip("gpu_checks", reason, checks)
    step("precision_code_path_cpu", lambda: precision_checks("cpu"), checks)
    rec["checks"] = checks

    if not a.out and not os.environ.get("CORE_DATA_ROOT"):
        sys.exit("CORE_DATA_ROOT is not set (and no --out given); refusing to choose a location")
    out_dir = Path(a.out) if a.out else Path(os.environ["CORE_DATA_ROOT"]) / "runs" / "preflight"
    try:
        out_dir.resolve().relative_to(REPO_ROOT)
        sys.exit("refusing to write preflight output inside the repository")
    except ValueError:
        pass
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"preflight-{rec['utc'].replace(':', '').replace('-', '')}.json"
    path.write_text(json.dumps(rec, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: v.get("status") for k, v in checks.items()}, indent=1))
    print(f"-> {redact(str(path))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
