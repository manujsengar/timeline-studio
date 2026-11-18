"""HTTP/1.1 request handler with Range video streaming, SSE live sync, and REST API."""

from __future__ import annotations

import json
import mimetypes
import re
import time
import urllib.parse
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

from .agent import execute_agent_command, get_control_events_since, get_latest_control_seq
from .config import APP_DIR, FRONTEND_DIR, LOG_DIR, TRANSITION_TYPES, VIDEO_EXTS, WORKSPACE_DIR, get_presets_payload
from .fcpxml import build_fcpxml
from .logging_service import get_log_status, log_event, update_log_config
from .media import get_thumb_bytes, probe_video
from .renderer import get_render_status, start_render_job
from .storage import (
    append_activity,
    append_message,
    get_dir_size,
    list_projects,
    load_activity,
    load_messages,
    load_tasks,
    load_timeline,
    safe_media_file,
    safe_project_dir,
    save_json_atomic,
)


def _safe_static_file(rel_path: str) -> Path | None:
    if not rel_path or "\x00" in rel_path:
        return None
    candidate = (FRONTEND_DIR / rel_path).resolve()
    try:
        candidate.relative_to(FRONTEND_DIR.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


class TimelineHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_bytes(body, "application/json; charset=utf-8", status=status)

    def send_bytes(self, body: bytes, content_type: str, status: int = 200, cache_control: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache_control)
        self.end_headers()
        self.wfile.write(body)

    def _serve_static(self, rel_path: str) -> None:
        f = _safe_static_file(rel_path)
        if not f:
            return self.send_json({"error": "Asset not found"}, 404)
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if f.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif f.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif f.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        return self.send_bytes(f.read_bytes(), ctype)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            return self._serve_static("index.html")
        if path.startswith("/css/") or path.startswith("/js/"):
            return self._serve_static(path.lstrip("/"))

        if path == "/api/projects":
            return self.send_json({"projects": list_projects()})

        if path == "/api/stats":
            app_bytes = sum(
                get_dir_size(APP_DIR / d)
                for d in ("backend", "frontend", "cli", "tests")
            ) + sum(
                (APP_DIR / fn).stat().st_size
                for fn in ("main.py", "server.py", "README.md")
                if (APP_DIR / fn).is_file()
            )
            thumb_bytes = sum(get_dir_size(WORKSPACE_DIR / p["name"] / "edit" / ".thumbs") for p in list_projects())
            log_bytes = get_dir_size(LOG_DIR)
            return self.send_json({"appBytes": app_bytes, "thumbCacheBytes": thumb_bytes, "logBytes": log_bytes, "totalBytes": app_bytes + thumb_bytes + log_bytes})

        if path == "/api/logs":
            return self.send_json(get_log_status())

        if path == "/api/project":
            pdir = safe_project_dir((qs.get("name") or [""])[0])
            if not pdir:
                return self.send_json({"error": "Project not found"}, 404)
            clips = [f for f in sorted(pdir.iterdir()) if f.is_file() and f.suffix.lower() in VIDEO_EXTS and not f.name.startswith(".")]
            media = [probe_video(c) for c in clips]
            edit_dir = pdir / "edit"
            renders = []
            if edit_dir.is_dir():
                for rf in sorted(edit_dir.iterdir()):
                    if rf.is_file() and rf.suffix.lower() in VIDEO_EXTS and not rf.name.startswith("."):
                        rinfo = probe_video(rf)
                        rinfo["relPath"] = f"edit/{rf.name}"
                        renders.append(rinfo)
            timeline, mtime, exists = load_timeline(pdir, media)
            return self.send_json({
                "name": pdir.name, "media": media, "renders": renders, "timeline": timeline,
                "activity": load_activity(pdir), "tasks": load_tasks(pdir), "messages": load_messages(pdir),
                "presets": get_presets_payload(), "transitions": TRANSITION_TYPES,
                "version": mtime, "savedOnDisk": exists, "thumbCacheBytes": get_dir_size(edit_dir / ".thumbs"),
            })

        if path == "/api/thumb":
            pdir = safe_project_dir((qs.get("project") or [""])[0])
            if not pdir:
                return self.send_json({"error": "Project not found"}, 404)
            try:
                t_val = float((qs.get("t") or ["0"])[0])
            except ValueError:
                t_val = 0.0
            data = get_thumb_bytes(pdir, (qs.get("file") or [""])[0], t_val)
            if not data:
                return self.send_bytes(b"", "text/plain", status=404)
            return self.send_bytes(data, "image/jpeg", cache_control="public, max-age=86400")

        if path == "/api/export/fcpxml":
            pdir = safe_project_dir((qs.get("name") or [""])[0])
            if not pdir:
                return self.send_json({"error": "Project not found"}, 404)
            clips = [f for f in sorted(pdir.iterdir()) if f.is_file() and f.suffix.lower() in VIDEO_EXTS and not f.name.startswith(".")]
            timeline, _, _ = load_timeline(pdir, [probe_video(c) for c in clips])
            body = build_fcpxml(pdir, timeline).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/xml; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{pdir.name}.fcpxml"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/render/status":
            return self.send_json(get_render_status((qs.get("name") or [""])[0]))

        if path == "/api/events":
            pdir = safe_project_dir((qs.get("name") or [""])[0])
            if not pdir:
                return self.send_json({"error": "Project not found"}, 404)
            return self._stream_sse(pdir)

        if path.startswith("/media/"):
            rest = urllib.parse.unquote(path[len("/media/"):])
            parts = rest.split("/", 1)
            if len(parts) != 2:
                return self.send_json({"error": "Invalid media path"}, 400)
            pdir = safe_project_dir(parts[0])
            if not pdir:
                return self.send_json({"error": "Project not found"}, 404)
            media_path = safe_media_file(pdir, parts[1])
            if not media_path:
                return self.send_json({"error": "Media not found"}, 404)
            return self._serve_range_file(media_path)

        return self.send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        length = int(self.headers.get("Content-Length") or "0")
        raw_body = self.rfile.read(length) if length > 0 else b""

        if path == "/api/logs/config":
            try:
                payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                return self.send_json({"ok": True, **update_log_config(payload)})
            except Exception as exc:
                return self.send_json({"ok": False, "error": str(exc)}, 400)

        pdir = safe_project_dir((qs.get("name") or [""])[0])
        if not pdir:
            return self.send_json({"error": "Project not found"}, 404)

        if path == "/api/timeline":
            try:
                data = json.loads(raw_body.decode("utf-8"))
            except Exception as exc:
                return self.send_json({"error": f"Invalid JSON: {exc}"}, 400)
            return self.send_json({"ok": True, "version": save_json_atomic(pdir / "edit" / "timeline.json", data)})

        if path == "/api/tasks":
            try:
                data = json.loads(raw_body.decode("utf-8"))
            except Exception as exc:
                return self.send_json({"error": f"Invalid JSON: {exc}"}, 400)
            save_json_atomic(pdir / "edit" / "tasks.json", data)
            if data.get("_logMessage"):
                append_activity(pdir, "user", str(data["_logMessage"]))
            return self.send_json({"ok": True})

        if path == "/api/activity":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as exc:
                return self.send_json({"error": f"Invalid JSON: {exc}"}, 400)
            act = append_activity(pdir, str(payload.get("actor") or "user"), str(payload.get("message") or ""), payload.get("status"), payload.get("currentTask"))
            return self.send_json({"ok": True, "activity": act})

        if path == "/api/messages":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as exc:
                return self.send_json({"error": f"Invalid JSON: {exc}"}, 400)
            text = str(payload.get("text") or "").strip()
            if not text:
                return self.send_json({"error": "Message text is required"}, 400)
            sender = str(payload.get("sender") or "user")
            context = str(payload.get("context") or "")
            msgs = append_message(pdir, sender, text, context)
            if payload.get("alsoAddTask") and sender == "user":
                tdata = load_tasks(pdir)
                tdata["tasks"].insert(0, {"id": uuid.uuid4().hex[:8], "text": text, "context": context, "status": "pending", "createdAt": time.strftime("%H:%M:%S")})
                save_json_atomic(pdir / "edit" / "tasks.json", tdata)
            return self.send_json({"ok": True, "messages": msgs["messages"]})

        if path == "/api/agent/command":
            try:
                payload = json.loads(raw_body.decode("utf-8"))
                result = execute_agent_command(pdir, payload)
                log_event("info", f"agent_command project={pdir.name} action={payload.get('action')} ok={result.get('ok')}")
                return self.send_json(result)
            except Exception as exc:
                log_event("warning", f"agent_command_error project={pdir.name} err={exc}")
                return self.send_json({"ok": False, "error": str(exc)}, 400)

        if path == "/api/render":
            return self.send_json(start_render_job(pdir))

        return self.send_json({"error": "Not found"}, 404)

    def _stream_sse(self, pdir: Path) -> None:
        edit_dir = pdir / "edit"
        files = {
            "timeline": edit_dir / "timeline.json",
            "activity": edit_dir / "activity.json",
            "tasks": edit_dir / "tasks.json",
            "messages": edit_dir / "messages.json",
            "control": edit_dir / ".control.json",
        }
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        def mtime(p: Path) -> float:
            return p.stat().st_mtime if p.is_file() else 0.0

        last_mtimes = {k: mtime(v) for k, v in files.items()}
        last_ctrl = get_latest_control_seq()
        last_beat = time.time()

        def emit(event: str, payload: Any) -> None:
            self.wfile.write(f"event: {event}\ndata: {json.dumps(payload)}\n\n".encode("utf-8"))
            self.wfile.flush()

        try:
            emit("ready", {"version": last_mtimes["timeline"]})
            while True:
                time.sleep(0.35)
                for key, fpath in files.items():
                    cur = mtime(fpath)
                    if cur == last_mtimes[key]:
                        continue
                    last_mtimes[key] = cur
                    try:
                        if key == "timeline" and fpath.is_file():
                            emit("timeline", {"version": cur, "timeline": json.loads(fpath.read_text(encoding="utf-8"))})
                        elif key == "activity":
                            emit("activity", load_activity(pdir))
                        elif key == "tasks":
                            emit("tasks", load_tasks(pdir))
                        elif key == "messages":
                            emit("messages", load_messages(pdir))
                        elif key == "control" and fpath.is_file():
                            cdata = json.loads(fpath.read_text(encoding="utf-8"))
                            if isinstance(cdata, dict) and cdata.get("action"):
                                emit("control", cdata)
                    except Exception:
                        pass
                new_ctrls, last_ctrl = get_control_events_since(pdir.name, last_ctrl)
                for ce in new_ctrls:
                    emit("control", ce)
                if time.time() - last_beat > 15:
                    last_beat = time.time()
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def _serve_range_file(self, file_path: Path) -> None:
        file_size = file_path.stat().st_size
        ctype = mimetypes.guess_type(str(file_path))[0] or "video/mp4"
        range_header = self.headers.get("Range")
        start, end, status = 0, file_size - 1, HTTPStatus.OK

        if range_header:
            match = re.match(r"bytes=(\d*)-(\d*)", range_header.strip())
            if match:
                s_str, e_str = match.groups()
                if s_str:
                    start = int(s_str)
                end = min(int(e_str), file_size - 1) if e_str else (min(file_size - 1, start + 8 * 1024 * 1024 - 1) if s_str else file_size - 1)
                if start >= file_size or start > end:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = HTTPStatus.PARTIAL_CONTENT

        content_length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(content_length))
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        try:
            with open(file_path, "rb") as fh:
                fh.seek(start)
                remaining = content_length
                while remaining > 0:
                    data = fh.read(min(256 * 1024, remaining))
                    if not data:
                        break
                    self.wfile.write(data)
                    remaining -= len(data)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return
