#!/usr/bin/env python3
"""cli/pair_cli.py — Full-control CLI for AI agents to operate Timeline Studio live.

Works over HTTP when running locally, with automatic file-sync fallback watched by SSE.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.agent import execute_agent_command
from backend.config import VIDEO_EXTS
from backend.media import probe_video
from backend.storage import (
    append_activity,
    load_activity,
    load_messages,
    load_tasks,
    load_timeline,
    safe_project_dir,
    save_json_atomic,
)

BASE = f"http://{os.environ.get('TIMELINE_HOST', '127.0.0.1')}:{os.environ.get('TIMELINE_PORT', '8765')}"


def api_get(path: str, project: str) -> dict:
    try:
        with urllib.request.urlopen(f"{BASE}{path}", timeout=2) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        pdir = safe_project_dir(project)
        if not pdir:
            sys.exit(f"Project not found: {project}")
        clips = [f for f in sorted(pdir.iterdir()) if f.is_file() and f.suffix.lower() in VIDEO_EXTS and not f.name.startswith(".")]
        media = [probe_video(c) for c in clips]
        tl, _, _ = load_timeline(pdir, media)
        return {
            "name": pdir.name, "media": media, "timeline": tl,
            "tasks": load_tasks(pdir), "messages": load_messages(pdir), "activity": load_activity(pdir),
        }


def api_post(project: str, payload: dict) -> dict:
    url = f"{BASE}/api/agent/command?name={urllib.parse.quote(project)}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=2) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        pdir = safe_project_dir(project)
        if not pdir:
            sys.exit(f"Project not found: {project}")
        action = payload.get("action")
        if action in ("seek", "play", "pause", "select_clip", "notify"):
            save_json_atomic(pdir / "edit" / ".control.json", {"ts": time.time(), **payload})
            append_activity(pdir, "ai", f"UI control: {action}")
            return {"ok": True, "action": action, "mode": "file-sync"}
        return execute_agent_command(pdir, payload)


def main() -> None:
    p = argparse.ArgumentParser(description="Control Timeline Studio as an AI pair editor.")
    p.add_argument("project", help="Project folder name (e.g. my-shoot)")
    sub = p.add_subparsers(dest="cmd", required=True)

    for cmd in ("state", "tasks", "clear", "play", "pause", "render"):
        sub.add_parser(cmd)

    sp = sub.add_parser("status"); sp.add_argument("state", choices=["idle", "working"]); sp.add_argument("text", nargs="?", default="")
    sp = sub.add_parser("reply"); sp.add_argument("message")
    sp = sub.add_parser("place"); sp.add_argument("source"); sp.add_argument("start", type=float); sp.add_argument("end", type=float)
    sp.add_argument("--label", default=""); sp.add_argument("--index", type=int, default=None); sp.add_argument("--note", default=""); sp.add_argument("--color", default="")
    sp = sub.add_parser("trim"); sp.add_argument("index", type=int); sp.add_argument("start", type=float); sp.add_argument("end", type=float)
    sp = sub.add_parser("move"); sp.add_argument("from_idx", type=int); sp.add_argument("to_idx", type=int)
    sp = sub.add_parser("remove"); sp.add_argument("index", type=int); sp.add_argument("--track", choices=["v1", "v2"], default="v1")
    sp = sub.add_parser("split"); sp.add_argument("index", type=int); sp.add_argument("src_time", type=float)
    sp = sub.add_parser("transition"); sp.add_argument("index", type=int); sp.add_argument("type"); sp.add_argument("duration", type=float, nargs="?", default=0.4)
    sp = sub.add_parser("fx"); sp.add_argument("index", type=int)
    sp.add_argument("--speed", type=float); sp.add_argument("--zoom", type=float); sp.add_argument("--grade"); sp.add_argument("--blur", type=float)
    sp.add_argument("--vignette", action="store_true", default=None); sp.add_argument("--no-vignette", action="store_false", dest="vignette")
    sp.add_argument("--grain", action="store_true", default=None); sp.add_argument("--no-grain", action="store_false", dest="grain")
    sp.add_argument("--bw", action="store_true", default=None); sp.add_argument("--no-bw", action="store_false", dest="bw")
    sp.add_argument("--flip", action="store_true", default=None); sp.add_argument("--no-flip", action="store_false", dest="flip")
    sp.add_argument("--note")
    sp = sub.add_parser("grade"); sp.add_argument("preset")
    sp = sub.add_parser("aspect"); sp.add_argument("ratio", choices=["9:16", "16:9"])
    sp = sub.add_parser("title"); sp.add_argument("text"); sp.add_argument("--at", type=float, default=0.0); sp.add_argument("--dur", type=float, default=2.5); sp.add_argument("--pos", choices=["top", "center", "bottom"], default="center"); sp.add_argument("--size", type=int, default=58)
    sp = sub.add_parser("marker"); sp.add_argument("time", type=float); sp.add_argument("text")
    sp = sub.add_parser("seek"); sp.add_argument("time", type=float)
    sp = sub.add_parser("select"); sp.add_argument("index", type=int); sp.add_argument("--track", choices=["v1", "v2"], default="v1")
    sp = sub.add_parser("complete-task"); sp.add_argument("task_id")

    args = p.parse_args()
    qproj = urllib.parse.quote(args.project)

    if args.cmd == "state":
        data = api_get(f"/api/project?name={qproj}", args.project)
        print(json.dumps({
            "name": data["name"], "aspect": data["timeline"].get("aspect"), "grade": data["timeline"].get("grade"),
            "clips_on_v1": len(data["timeline"].get("ranges", [])), "overlays_on_v2": len(data["timeline"].get("overlays", [])),
            "media_files": [m["file"] for m in data.get("media", [])],
            "ranges": data["timeline"].get("ranges", []), "overlays": data["timeline"].get("overlays", []),
            "markers": data["timeline"].get("markers", []), "notes": data["timeline"].get("notes", ""),
            "pending_tasks": [t for t in data.get("tasks", {}).get("tasks", []) if t.get("status") != "done"],
            "recent_messages": data.get("messages", {}).get("messages", [])[:10],
        }, indent=2))
        return

    if args.cmd == "tasks":
        data = api_get(f"/api/project?name={qproj}", args.project)
        print(json.dumps({"tasks": data.get("tasks", {}).get("tasks", []), "messages": data.get("messages", {}).get("messages", [])}, indent=2))
        return

    payload: dict = {"action": args.cmd}
    if args.cmd == "status":
        payload = {"action": "set_status", "status": args.state, "currentTask": args.text}
    elif args.cmd == "reply":
        payload = {"action": "message", "sender": "ai", "text": args.message}
    elif args.cmd == "place":
        payload = {"action": "place_clip", "source": args.source, "start": args.start, "end": args.end, "label": args.label, "index": args.index, "note": args.note, "color": args.color}
    elif args.cmd == "trim":
        payload = {"action": "trim_clip", "index": args.index, "start": args.start, "end": args.end}
    elif args.cmd == "move":
        payload = {"action": "move_clip", "from": args.from_idx, "to": args.to_idx}
    elif args.cmd == "remove":
        payload = {"action": "remove_clip", "index": args.index, "track": args.track}
    elif args.cmd == "split":
        payload = {"action": "split_clip", "index": args.index, "srcTime": args.src_time}
    elif args.cmd == "transition":
        payload = {"action": "set_transition", "index": args.index, "type": args.type, "duration": args.duration}
    elif args.cmd == "fx":
        fx_fields = {k: v for k, v in (("grade", args.grade), ("blur", args.blur), ("vignette", args.vignette), ("grain", args.grain), ("bw", args.bw), ("flipH", args.flip)) if v is not None}
        payload = {"action": "set_fx", "index": args.index, "speed": args.speed, "zoom": args.zoom, "note": args.note, "effects": fx_fields}
    elif args.cmd == "grade":
        payload = {"action": "set_grade", "grade": args.preset}
    elif args.cmd == "aspect":
        payload = {"action": "set_aspect", "aspect": args.ratio}
    elif args.cmd == "title":
        payload = {"action": "add_title", "text": args.text, "at": args.at, "duration": args.dur, "position": args.pos, "fontSize": args.size}
    elif args.cmd == "marker":
        payload = {"action": "add_marker", "time": args.time, "text": args.text}
    elif args.cmd == "seek":
        payload = {"action": "seek", "time": args.time}
    elif args.cmd == "select":
        payload = {"action": "select_clip", "index": args.index, "track": args.track}
    elif args.cmd == "complete-task":
        payload = {"action": "complete_task", "taskId": args.task_id}

    print(json.dumps(api_post(args.project, payload), indent=2))


if __name__ == "__main__":
    main()
