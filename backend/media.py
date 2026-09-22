"""Video metadata probing via ffprobe and lazy cached JPEG thumbnail generation."""

from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from pathlib import Path
from typing import Any

from .storage import safe_media_file

_probe_cache: dict[str, dict[str, Any]] = {}
_probe_lock = threading.Lock()


def probe_video(path: Path) -> dict[str, Any]:
    stat = path.stat()
    cache_key = f"{path}:{stat.st_size}:{stat.st_mtime_ns}"
    with _probe_lock:
        if cache_key in _probe_cache:
            return _probe_cache[cache_key]

    info: dict[str, Any] = {
        "file": path.name,
        "sizeBytes": stat.st_size,
        "duration": 0.0,
        "width": 0,
        "height": 0,
        "fps": 30.0,
        "hasAudio": False,
        "codec": "",
        "rotation": 0,
    }
    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate:stream_side_data=rotation:stream_tags=rotate",
            "-of", "json",
            str(path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
        if res.returncode == 0:
            data = json.loads(res.stdout or "{}")
            info["duration"] = round(float((data.get("format") or {}).get("duration") or 0.0), 3)
            for stream in data.get("streams", []):
                stype = stream.get("codec_type")
                if stype == "audio":
                    info["hasAudio"] = True
                elif stype == "video" and info["width"] == 0:
                    w = int(stream.get("width") or 0)
                    h = int(stream.get("height") or 0)
                    rot = 0
                    tags = stream.get("tags") or {}
                    if "rotate" in tags:
                        try:
                            rot = int(float(tags["rotate"])) % 360
                        except ValueError:
                            rot = 0
                    for sd in stream.get("side_data_list") or []:
                        if "rotation" in sd:
                            try:
                                rot = int(float(sd["rotation"])) % 360
                            except ValueError:
                                pass
                    if rot in (90, 270):
                        w, h = h, w
                    info["width"] = w
                    info["height"] = h
                    info["rotation"] = rot
                    info["codec"] = stream.get("codec_name") or ""
                    rate_str = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "30/1"
                    if "/" in rate_str:
                        num, den = rate_str.split("/", 1)
                        den_f = float(den) if float(den) else 1.0
                        fps_val = float(num) / den_f
                        if 1.0 <= fps_val <= 240.0:
                            info["fps"] = round(fps_val, 3)
    except Exception:
        pass

    with _probe_lock:
        _probe_cache[cache_key] = info
    return info


def get_thumb_bytes(project_dir: Path, filename: str, t_sec: float) -> bytes | None:
    src = safe_media_file(project_dir, filename)
    if not src:
        return None
    thumbs_dir = project_dir / "edit" / ".thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    t_bucket = max(0.0, round(t_sec, 1))
    digest = hashlib.md5(f"{src.name}:{src.stat().st_size}:{t_bucket:.1f}".encode()).hexdigest()[:14]
    out_path = thumbs_dir / f"{digest}.jpg"
    if out_path.is_file() and out_path.stat().st_size > 0:
        return out_path.read_bytes()

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{t_bucket:.2f}",
        "-i", str(src),
        "-frames:v", "1",
        "-vf", "scale=180:-2",
        "-q:v", "7",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=15, check=False)
    if res.returncode == 0 and out_path.is_file():
        return out_path.read_bytes()
    return None
