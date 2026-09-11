"""Thread-safe atomic JSON storage and project/state accessors."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .config import SKIP_DIRS, VIDEO_EXTS, WORKSPACE_DIR

_file_lock = threading.Lock()


def load_json_file(path: Path, default: Any) -> tuple[Any, float, bool]:
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8")), path.stat().st_mtime, True
        except Exception:
            pass
    return default, 0.0, False


def save_json_atomic(path: Path, data: Any) -> float:
    with _file_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(data, indent=2) + "\n")
            tmp_path.replace(path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        return path.stat().st_mtime


def get_dir_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for p in path.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def list_projects() -> list[dict[str, Any]]:
    projects: list[dict[str, Any]] = []
    if not WORKSPACE_DIR.exists():
        return projects
    for entry in sorted(WORKSPACE_DIR.iterdir()):
        if not entry.is_dir() or entry.name.startswith(".") or entry.name in SKIP_DIRS:
            continue
        clips = [
            f for f in sorted(entry.iterdir())
            if f.is_file() and f.suffix.lower() in VIDEO_EXTS and not f.name.startswith(".")
        ]
        if not clips:
            continue
        edit_dir = entry / "edit"
        renders = []
        if edit_dir.is_dir():
            renders = [
                f.name for f in sorted(edit_dir.iterdir())
                if f.is_file() and f.suffix.lower() in VIDEO_EXTS and not f.name.startswith(".")
            ]
        projects.append({
            "name": entry.name,
            "clipCount": len(clips),
            "renderCount": len(renders),
            "hasTimeline": (edit_dir / "timeline.json").is_file(),
            "totalSizeBytes": sum(f.stat().st_size for f in clips),
        })
    return projects


def safe_project_dir(name: str) -> Path | None:
    if not name or "/" in name or "\\" in name or name in {".", ".."} or name in SKIP_DIRS:
        return None
    candidate = (WORKSPACE_DIR / name).resolve()
    if candidate.parent != WORKSPACE_DIR.resolve() or not candidate.is_dir():
        return None
    return candidate


def safe_media_file(project_dir: Path, rel_path: str) -> Path | None:
    if not rel_path or "\x00" in rel_path:
        return None
    candidate = (project_dir / rel_path).resolve()
    try:
        candidate.relative_to(project_dir.resolve())
    except ValueError:
        return None
    if candidate.is_file() and candidate.suffix.lower() in VIDEO_EXTS:
        return candidate
    return None


def default_timeline(project_dir: Path, media: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "project": project_dir.name,
        "title": project_dir.name,
        "fps": 30,
        "aspect": "9:16" if media and media[0]["height"] > media[0]["width"] else "16:9",
        "grade": "none",
        "sources": {m["file"]: f"../{m['file']}" for m in media},
        "ranges": [],
        "overlays": [],
        "markers": [],
        "notes": "",
    }


def load_timeline(project_dir: Path, media: list[dict[str, Any]]) -> tuple[dict[str, Any], float, bool]:
    raw, mtime, exists = load_json_file(project_dir / "edit" / "timeline.json", None)
    if isinstance(raw, dict):
        raw.setdefault("project", project_dir.name)
        raw.setdefault("title", project_dir.name)
        raw.setdefault("sources", {m["file"]: f"../{m['file']}" for m in media})
        raw.setdefault("ranges", [])
        raw.setdefault("overlays", [])
        raw.setdefault("markers", [])
        raw.setdefault("notes", "")
        raw.setdefault("grade", "none")
        raw.setdefault("fps", 30)
        if "aspect" not in raw:
            raw["aspect"] = "9:16" if media and media[0]["height"] > media[0]["width"] else "16:9"
        return raw, mtime, exists
    return default_timeline(project_dir, media), 0.0, False


def load_activity(project_dir: Path) -> dict[str, Any]:
    data, _, _ = load_json_file(project_dir / "edit" / "activity.json", {"status": "idle", "currentTask": "", "entries": []})
    if not isinstance(data, dict):
        return {"status": "idle", "currentTask": "", "entries": []}
    data.setdefault("status", "idle")
    data.setdefault("currentTask", "")
    data.setdefault("entries", [])
    return data


def append_activity(
    project_dir: Path,
    actor: str,
    message: str,
    status: str | None = None,
    current_task: str | None = None,
) -> dict[str, Any]:
    data = load_activity(project_dir)
    if status is not None:
        data["status"] = status
    if current_task is not None:
        data["currentTask"] = current_task
    data["entries"].insert(0, {
        "id": uuid.uuid4().hex[:8],
        "ts": time.strftime("%H:%M:%S"),
        "actor": actor,
        "message": message,
    })
    data["entries"] = data["entries"][:80]
    save_json_atomic(project_dir / "edit" / "activity.json", data)
    return data


def load_tasks(project_dir: Path) -> dict[str, Any]:
    data, _, _ = load_json_file(project_dir / "edit" / "tasks.json", {"tasks": []})
    if not isinstance(data, dict):
        return {"tasks": []}
    data.setdefault("tasks", [])
    return data


def load_messages(project_dir: Path) -> dict[str, Any]:
    data, _, _ = load_json_file(project_dir / "edit" / "messages.json", {"messages": []})
    if not isinstance(data, dict):
        return {"messages": []}
    data.setdefault("messages", [])
    return data


def append_message(project_dir: Path, sender: str, text: str, context: str = "") -> dict[str, Any]:
    data = load_messages(project_dir)
    data["messages"].append({
        "id": uuid.uuid4().hex[:8],
        "ts": time.strftime("%H:%M:%S"),
        "sender": sender,
        "text": text,
        "context": context,
    })
    data["messages"] = data["messages"][-120:]
    save_json_atomic(project_dir / "edit" / "messages.json", data)
    append_activity(project_dir, "ai" if sender == "ai" else "user", f"{'AI' if sender == 'ai' else 'Note'}: {text[:120]}")
    return data
