"""Configuration, paths, presets, transitions, and cross-platform font discovery."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = APP_DIR / "frontend"
LOG_DIR = APP_DIR / "logs"
LOG_FILE = LOG_DIR / "timeline_studio.log"
LOG_CONFIG_FILE = LOG_DIR / "logging_config.json"

_env_ws = os.environ.get("TIMELINE_WORKSPACE", "").strip()
WORKSPACE_DIR = Path(_env_ws).expanduser().resolve() if _env_ws else APP_DIR.parent

HOST = os.environ.get("TIMELINE_HOST", "127.0.0.1")
PORT = int(os.environ.get("TIMELINE_PORT", "8765"))

VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
SKIP_DIRS = {
    "timeline-studio", "video-use", ".git", "__pycache__",
    "node_modules", "backend", "frontend", "cli", "tests", "logs",
}

CLIP_PALETTE = ["#3b82f6", "#06b6d4", "#8b5cf6", "#ec4899", "#f59e0b", "#10b981"]

# Optional integration with sibling video-use/helpers/grade.py
GRADE_HELPERS_DIR = WORKSPACE_DIR / "video-use" / "helpers"
if GRADE_HELPERS_DIR.is_dir() and str(GRADE_HELPERS_DIR) not in sys.path:
    sys.path.insert(0, str(GRADE_HELPERS_DIR))
try:
    import grade as vu_grade  # type: ignore
except Exception:
    vu_grade = None

GRADE_PRESETS: dict[str, dict[str, str]] = {
    "none": {"label": "None (Original)", "ffmpeg": "", "css": "none"},
    "auto": {"label": "Auto Clean (video-use)", "ffmpeg": "__AUTO__", "css": "contrast(1.04) saturate(1.02)"},
    "subtle": {"label": "Subtle Floor", "ffmpeg": "eq=contrast=1.03:saturation=0.98", "css": "contrast(1.03) saturate(0.98)"},
    "neutral_punch": {"label": "Neutral Punch", "ffmpeg": "", "css": "contrast(1.08) saturate(1.04)"},
    "warm_cinematic": {"label": "Warm Cinematic", "ffmpeg": "", "css": "contrast(1.12) brightness(0.98) saturate(0.9) sepia(0.18)"},
    "vivid_travel": {
        "label": "Vivid Travel",
        "ffmpeg": "eq=contrast=1.08:saturation=1.22:brightness=0.01",
        "css": "contrast(1.08) saturate(1.22) brightness(1.01)",
    },
    "cool_moody": {
        "label": "Cool Moody",
        "ffmpeg": "eq=contrast=1.14:brightness=-0.03:saturation=0.82,colorbalance=bs=0.06:bm=0.04:rs=-0.03",
        "css": "contrast(1.14) brightness(0.96) saturate(0.82) hue-rotate(8deg)",
    },
    "bw_noir": {
        "label": "B&W Noir",
        "ffmpeg": "hue=s=0,eq=contrast=1.22:brightness=-0.02",
        "css": "grayscale(1) contrast(1.22) brightness(0.98)",
    },
}

TRANSITION_TYPES: list[dict[str, str]] = [
    {"id": "none", "label": "Hard Cut"},
    {"id": "fade", "label": "Crossfade"},
    {"id": "fadeblack", "label": "Fade Black"},
    {"id": "fadewhite", "label": "Flash White"},
    {"id": "dissolve", "label": "Dissolve"},
    {"id": "slideleft", "label": "Slide Left"},
    {"id": "slideright", "label": "Slide Right"},
    {"id": "wipeleft", "label": "Wipe Left"},
    {"id": "wiperight", "label": "Wipe Right"},
    {"id": "smoothleft", "label": "Smooth Left"},
    {"id": "smoothright", "label": "Smooth Right"},
    {"id": "circleopen", "label": "Circle Open"},
    {"id": "zoomin", "label": "Zoom In"},
]
VALID_TRANSITION_IDS = {t["id"] for t in TRANSITION_TYPES}

SYSTEM_FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/SFNS.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/arial.ttf",
]
FONT_PATH = next((p for p in SYSTEM_FONT_CANDIDATES if Path(p).is_file()), "")


def get_presets_payload() -> list[dict[str, str]]:
    return [{"id": k, "label": v["label"], "css": v["css"]} for k, v in GRADE_PRESETS.items()]


def resolve_grade_ffmpeg(grade_key: str, src_path: Path | None = None, start: float = 0.0, duration: float = 1.0) -> str:
    if not grade_key or grade_key == "none":
        return ""
    if grade_key == "auto":
        if vu_grade is not None and src_path is not None and src_path.is_file():
            try:
                flt, _ = vu_grade.auto_grade_for_clip(src_path, start=start, duration=duration, verbose=False)
                return flt or ""
            except Exception:
                return "eq=contrast=1.03:saturation=0.98"
        return "eq=contrast=1.03:saturation=0.98"
    if vu_grade is not None and grade_key in getattr(vu_grade, "PRESETS", {}):
        return vu_grade.get_preset(grade_key)
    preset = GRADE_PRESETS.get(grade_key)
    return preset.get("ffmpeg", "") if preset else ""
