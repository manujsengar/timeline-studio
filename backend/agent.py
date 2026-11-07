"""Programmatic AI agent command dispatcher and live SSE UI control queue."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from .config import CLIP_PALETTE, VALID_TRANSITION_IDS, VIDEO_EXTS
from .logging_service import log_event
from .media import probe_video
from .renderer import start_render_job
from .storage import (
    append_activity,
    append_message,
    load_tasks,
    load_timeline,
    save_json_atomic,
)

_control_seq = 0
_control_lock = threading.Lock()
_control_events: dict[str, list[dict[str, Any]]] = {}


def get_latest_control_seq() -> int:
    with _control_lock:
        return _control_seq


def get_control_events_since(project_name: str, seq: int) -> tuple[list[dict[str, Any]], int]:
    with _control_lock:
        new_events = [e for e in _control_events.get(project_name, []) if e["seq"] > seq]
        next_seq = max((e["seq"] for e in new_events), default=seq)
        return new_events, next_seq


def push_control(project_name: str, payload: dict[str, Any]) -> None:
    global _control_seq
    with _control_lock:
        _control_seq += 1
        evt = {"seq": _control_seq, "ts": time.time(), **payload}
        lst = _control_events.setdefault(project_name, [])
        lst.append(evt)
        if len(lst) > 40:
            _control_events[project_name] = lst[-40:]


def _require_index(idx: int, length: int, label: str = "Clip") -> int:
    if idx < 0 or idx >= length:
        raise ValueError(f"{label} index {idx} out of range (0..{max(0, length - 1)})")
    return idx


def execute_agent_command(project_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    action = str(payload.get("action") or "").strip()
    if not action:
        raise ValueError("Missing 'action'")

    clips = [f for f in sorted(project_dir.iterdir()) if f.is_file() and f.suffix.lower() in VIDEO_EXTS and not f.name.startswith(".")]
    media = [probe_video(c) for c in clips]
    media_map = {m["file"]: m for m in media}
    tl, _, _ = load_timeline(project_dir, media)
    tl_path = project_dir / "edit" / "timeline.json"
    ranges: list[dict[str, Any]] = tl.setdefault("ranges", [])
    overlays: list[dict[str, Any]] = tl.setdefault("overlays", [])
    markers: list[dict[str, Any]] = tl.setdefault("markers", [])
    sources: dict[str, str] = tl.setdefault("sources", {})

    if action in ("seek", "play", "pause", "select_clip", "notify"):
        push_control(project_dir.name, payload)
        if action == "seek":
            append_activity(project_dir, "ai", f"Moved playhead to {float(payload.get('time') or 0):.2f}s")
        elif action == "select_clip":
            append_activity(project_dir, "ai", f"Focused {payload.get('track', 'v1').upper()} clip #{int(payload.get('index', 0)) + 1}")
        return {"ok": True, "action": action}

    if action == "set_status":
        act = append_activity(
            project_dir, "ai",
            str(payload.get("currentTask") or f"Status → {payload.get('status')}"),
            status=str(payload.get("status") or "idle"),
            current_task=str(payload.get("currentTask") or ""),
        )
        return {"ok": True, "activity": act}

    if action == "message":
        msgs = append_message(project_dir, str(payload.get("sender") or "ai"), str(payload.get("text") or ""), str(payload.get("context") or ""))
        return {"ok": True, "messages": msgs["messages"][-5:]}

    if action == "complete_task":
        tdata = load_tasks(project_dir)
        tid = str(payload.get("taskId") or "")
        found = False
        for tk in tdata["tasks"]:
            if tk.get("id") == tid:
                tk["status"] = "done"
                found = True
                append_activity(project_dir, "ai", f"Completed task: {tk.get('text', tid)}")
        if not found:
            raise ValueError(f"Task '{tid}' not found")
        save_json_atomic(project_dir / "edit" / "tasks.json", tdata)
        return {"ok": True, "tasks": tdata["tasks"]}

    if action == "render":
        return {"ok": True, "render": start_render_job(project_dir)}

    log_msg = ""
    if action == "clear":
        tl["ranges"] = []
        tl["overlays"] = []
        log_msg = "Cleared timeline tracks"
    elif action == "replace_timeline" and isinstance(payload.get("timeline"), dict):
        tl = payload["timeline"]
        log_msg = f"Replaced timeline ({len(tl.get('ranges') or [])} clips)"
    elif action == "place_clip":
        src = str(payload.get("source") or "")
        if src not in media_map:
            raise ValueError(f"Unknown clip '{src}'. Available: {', '.join(media_map.keys())}")
        max_d = float(media_map[src].get("duration") or 60.0)
        start = max(0.0, min(max_d, float(payload.get("start") or 0.0)))
        end = max(start + 0.1, min(max_d, float(payload.get("end") or min(max_d, start + 4.0))))
        sources[src] = f"../{src}"
        seg = {
            "source": src, "start": round(start, 2), "end": round(end, 2),
            "label": str(payload.get("label") or Path(src).stem),
            "color": str(payload.get("color") or CLIP_PALETTE[len(ranges) % len(CLIP_PALETTE)]),
            "speed": float(payload.get("speed") or 1.0), "zoom": float(payload.get("zoom") or 1.0),
            "effects": dict(payload.get("effects") or {}),
            "transitionOut": dict(payload.get("transitionOut") or {"type": "none", "duration": 0.4}),
            "note": str(payload.get("note") or ""),
        }
        idx = payload.get("index")
        if isinstance(idx, int) and 0 <= idx <= len(ranges):
            ranges.insert(idx, seg)
        else:
            ranges.append(seg)
        log_msg = f"Placed {src} ({start:.1f}–{end:.1f}s) as '{seg['label']}'"
    elif action == "trim_clip":
        idx = _require_index(int(payload["index"]), len(ranges))
        seg = ranges[idx]
        max_d = float(media_map.get(seg["source"], {}).get("duration") or 300.0)
        seg["start"] = round(max(0.0, min(max_d, float(payload["start"]))), 2)
        seg["end"] = round(max(seg["start"] + 0.1, min(max_d, float(payload["end"]))), 2)
        log_msg = f"Trimmed #{idx + 1} {seg['source']} to {seg['start']}–{seg['end']}s"
    elif action == "move_clip":
        f_idx = _require_index(int(payload["from"]), len(ranges), "Source clip")
        moved = ranges.pop(f_idx)
        t_idx = max(0, min(len(ranges), int(payload["to"])))
        ranges.insert(t_idx, moved)
        log_msg = f"Moved {moved['source']} from #{f_idx + 1} to #{t_idx + 1}"
    elif action == "remove_clip":
        track = str(payload.get("track") or "v1")
        lst = overlays if track == "v2" else ranges
        idx = _require_index(int(payload["index"]), len(lst), track.upper())
        removed = lst.pop(idx)
        log_msg = f"Removed {track.upper()} #{idx + 1} ({removed.get('source') or removed.get('text')})"
    elif action == "split_clip":
        idx = _require_index(int(payload["index"]), len(ranges))
        split_t = float(payload["srcTime"])
        orig = ranges[idx]
        if split_t <= float(orig["start"]) + 0.1 or split_t >= float(orig["end"]) - 0.1:
            raise ValueError("split srcTime must fall inside clip range")
        part_b = json.loads(json.dumps(orig))
        part_b["start"] = round(split_t, 2)
        orig["end"] = round(split_t, 2)
        orig["transitionOut"] = {"type": "none", "duration": 0.4}
        ranges.insert(idx + 1, part_b)
        log_msg = f"Split #{idx + 1} {orig['source']} at {split_t:.2f}s"
    elif action == "set_transition":
        idx = _require_index(int(payload["index"]), len(ranges))
        ttype = str(payload.get("type") or "none")
        if ttype not in VALID_TRANSITION_IDS:
            raise ValueError(f"Invalid transition '{ttype}'")
        dur = max(0.1, min(2.0, float(payload.get("duration") or 0.4)))
        ranges[idx]["transitionOut"] = {"type": ttype, "duration": round(dur, 2)}
        log_msg = f"Set cut #{idx + 1} transition → {ttype} ({dur:.1f}s)"
    elif action == "set_fx":
        idx = _require_index(int(payload["index"]), len(ranges))
        seg = ranges[idx]
        if payload.get("speed") is not None:
            seg["speed"] = round(max(0.25, min(4.0, float(payload["speed"]))), 2)
        if payload.get("zoom") is not None:
            seg["zoom"] = round(max(1.0, min(2.2, float(payload["zoom"]))), 2)
        if payload.get("note") is not None:
            seg["note"] = str(payload["note"])
        fx = seg.setdefault("effects", {})
        for k, v in (payload.get("effects") or {}).items():
            fx[k] = v
        log_msg = f"Updated FX/speed on #{idx + 1} {seg['source']}"
    elif action == "set_grade":
        tl["grade"] = str(payload.get("grade") or "none")
        log_msg = f"Set global color grade → {tl['grade']}"
    elif action == "set_aspect":
        tl["aspect"] = "16:9" if str(payload.get("aspect") or "9:16") == "16:9" else "9:16"
        log_msg = f"Set aspect ratio → {tl['aspect']}"
    elif action == "add_title":
        card = {
            "kind": "text", "text": str(payload.get("text") or "TITLE"),
            "at": round(max(0.0, float(payload.get("at") or 0.0)), 2),
            "duration": round(max(0.2, float(payload.get("duration") or 2.5)), 2),
            "position": str(payload.get("position") or "center"),
            "fontSize": int(payload.get("fontSize") or 58), "color": "#a855f7",
        }
        overlays.append(card)
        log_msg = f"Added V2 title '{card['text']}' at {card['at']:.1f}s"
    elif action == "add_marker":
        mk = {"time": round(max(0.0, float(payload.get("time") or 0.0)), 2), "text": str(payload.get("text") or "")}
        markers.append(mk)
        log_msg = f"Pinned marker at {mk['time']:.2f}s: {mk['text']}"
    elif action == "set_notes":
        tl["notes"] = str(payload.get("notes") or "")
        log_msg = "Updated overall edit direction"
    else:
        raise ValueError(f"Unsupported action '{action}'")

    version = save_json_atomic(tl_path, tl)
    if log_msg:
        append_activity(project_dir, "ai", log_msg)
        log_event("info", f"timeline_edit project={project_dir.name} {log_msg}")
    return {"ok": True, "action": action, "version": version, "clips": len(tl.get("ranges") or [])}
