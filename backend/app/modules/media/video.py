"""Video probing and representative frame extraction via FFmpeg/FFprobe (UX-4).

All work runs outside database transactions using bounded FFmpeg threads and a
temporary directory on disk so large videos never buffer into worker RAM. Every
extracted frame is passed through ``renditions.render`` to strip metadata and
produce preview/thumbnail JPEGs identical to regular uploaded photographs.
"""

from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.modules.media.renditions import Options, ProcessingFailed, Rendered, render


class VideoProcessingError(Exception):
    """Handled non-retryable video failure (corrupt, unreadable, or exceeds limits)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class VideoToolUnavailable(Exception):
    """FFmpeg or FFprobe binary is missing from the worker environment."""


@dataclass(frozen=True, slots=True)
class VideoProbe:
    width: int
    height: int
    duration_ms: int


@dataclass(frozen=True, slots=True)
class ExtractedFrame:
    frame_index: int
    timestamp_ms: int
    rendered: Rendered


def compute_timestamps_ms(
    duration_ms: int, *, interval_s: float = 2.0, max_frames: int = 24
) -> list[int]:
    """Return representative frame timestamps (ms) at ``interval_s`` capped at ``max_frames``."""
    if duration_ms <= 0:
        return []
    base_step_ms = max(1, round(interval_s * 1000))
    if duration_ms <= max_frames * base_step_ms:
        step_ms = base_step_ms
    else:
        step_ms = max(base_step_ms, math.ceil(duration_ms / max_frames))
    timestamps = list(range(0, duration_ms, step_ms))[:max_frames]
    return timestamps or [0]


def probe_video(
    path: Path, *, ffprobe_bin: str = "ffprobe", max_duration_s: int = 300
) -> VideoProbe:
    """Inspect a video file with ``ffprobe`` and enforce stream and duration limits."""
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        proc = subprocess.run(  # noqa: S603
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except FileNotFoundError as exc:
        raise VideoToolUnavailable(f"{ffprobe_bin} not found") from exc
    except subprocess.TimeoutExpired:
        raise VideoProcessingError("video_unreadable") from None

    if proc.returncode != 0:
        raise VideoProcessingError("video_unreadable")

    try:
        payload = json.loads(proc.stdout)
    except ValueError:
        raise VideoProcessingError("video_unreadable") from None

    streams = [s for s in payload.get("streams", []) if s.get("codec_type") == "video"]
    if not streams:
        raise VideoProcessingError("video_unreadable")
    stream = streams[0]

    width = _positive_int(stream.get("width"))
    height = _positive_int(stream.get("height"))
    if width is None or height is None:
        raise VideoProcessingError("video_unreadable")

    raw_dur = stream.get("duration") or payload.get("format", {}).get("duration")
    try:
        duration_s = float(raw_dur)
    except TypeError, ValueError:
        raise VideoProcessingError("video_unreadable") from None
    if not math.isfinite(duration_s) or duration_s <= 0:
        raise VideoProcessingError("video_empty")
    if duration_s > max_duration_s:
        raise VideoProcessingError("video_too_long")

    return VideoProbe(width=width, height=height, duration_ms=max(1, round(duration_s * 1000)))


def _positive_int(value: object) -> int | None:
    if not isinstance(value, (int, float, str)):
        return None
    try:
        parsed = int(value)
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def extract_frames(
    path: Path,
    probe: VideoProbe,
    work_dir: Path,
    *,
    ffmpeg_bin: str = "ffmpeg",
    interval_s: float = 2.0,
    max_frames: int = 24,
    options: Options,
) -> list[ExtractedFrame]:
    """Decode sampled frames with bounded FFmpeg threads and normalise via ``renditions.render``."""
    timestamps = compute_timestamps_ms(
        probe.duration_ms, interval_s=interval_s, max_frames=max_frames
    )
    if not timestamps:
        raise VideoProcessingError("video_empty")

    work_dir.mkdir(parents=True, exist_ok=True)
    frames: list[ExtractedFrame] = []
    for raw_idx, ts_ms in enumerate(timestamps):
        raw_out = work_dir / f"raw_{raw_idx:03d}.jpg"
        # Fast container seek before -i avoids full software decoding on long videos.
        seek_s = f"{ts_ms / 1000:.3f}"
        cmd = [
            ffmpeg_bin,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-threads",
            "2",
            "-ss",
            seek_s,
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-an",
            "-sn",
            "-dn",
            "-map_metadata",
            "-1",
            "-q:v",
            "2",
            "-y",
            str(raw_out),
        ]
        try:
            proc = subprocess.run(  # noqa: S603
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=60,
                check=False,
            )
        except FileNotFoundError as exc:
            raise VideoToolUnavailable(f"{ffmpeg_bin} not found") from exc
        except subprocess.TimeoutExpired:
            raise VideoProcessingError("video_unreadable") from None

        if proc.returncode != 0 or not raw_out.exists() or raw_out.stat().st_size == 0:
            raw_out.unlink(missing_ok=True)
            continue

        raw_bytes = raw_out.read_bytes()
        raw_out.unlink(missing_ok=True)
        try:
            rendered = render(raw_bytes, options)
        except ProcessingFailed:
            continue
        frames.append(ExtractedFrame(len(frames), ts_ms, rendered))

    if not frames:
        raise VideoProcessingError("video_unreadable")
    return frames
