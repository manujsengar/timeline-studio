#!/usr/bin/env python3
"""Timeline Studio entrypoint — starts the local HTTP/SSE server."""

from __future__ import annotations

from http.server import ThreadingHTTPServer

from backend.config import FONT_PATH, HOST, LOG_FILE, PORT, WORKSPACE_DIR, vu_grade
from backend.http_handler import TimelineHandler
from backend.logging_service import get_log_max_mb, is_logging_enabled, log_event


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), TimelineHandler)
    log_event(
        "info",
        f"Server started http://{HOST}:{PORT} workspace={WORKSPACE_DIR} "
        f"grade_module={'loaded' if vu_grade is not None else 'fallback'} "
        f"font={FONT_PATH or 'fontconfig'} log_enabled={is_logging_enabled()} max_mb={get_log_max_mb()}",
        force=True,
    )
    print(f"Timeline Studio running at http://{HOST}:{PORT}", flush=True)
    print(f"Workspace: {WORKSPACE_DIR}", flush=True)
    print(f"video-use grade module: {'loaded' if vu_grade is not None else 'fallback'}", flush=True)
    print(f"System font for drawtext: {FONT_PATH or 'none (Fontconfig fallback)'}", flush=True)
    print(f"Logging: {'ON' if is_logging_enabled() else 'OFF'} ({LOG_FILE}, auto-rotate at {get_log_max_mb()} MB)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log_event("info", "Server stopped via KeyboardInterrupt", force=True)
        print("\nStopping Timeline Studio.", flush=True)
        server.server_close()


if __name__ == "__main__":
    main()
