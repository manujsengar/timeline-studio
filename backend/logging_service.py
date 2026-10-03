"""Toggleable rotating logging service (auto-rotates at 100 MB by default)."""

from __future__ import annotations

import json
import logging
import os
import threading
from logging.handlers import RotatingFileHandler
from typing import Any

from .config import APP_DIR, LOG_CONFIG_FILE, LOG_DIR, LOG_FILE
from .storage import get_dir_size, save_json_atomic


def _load_log_config() -> dict[str, Any]:
    defaults = {
        "enabled": os.environ.get("TIMELINE_LOG_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off"),
        "level": os.environ.get("TIMELINE_LOG_LEVEL", "INFO").strip().upper(),
        "maxMb": max(1, int(os.environ.get("TIMELINE_LOG_MAX_MB", "100"))),
        "backupCount": max(0, int(os.environ.get("TIMELINE_LOG_BACKUPS", "1"))),
    }
    if LOG_CONFIG_FILE.is_file():
        try:
            saved = json.loads(LOG_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                defaults.update({k: saved[k] for k in ("enabled", "level", "maxMb", "backupCount") if k in saved})
        except Exception:
            pass
    if defaults["level"] not in ("DEBUG", "INFO", "WARNING", "ERROR"):
        defaults["level"] = "INFO"
    return defaults


_log_config: dict[str, Any] = _load_log_config()
_log_lock = threading.Lock()
_logger = logging.getLogger("timeline_studio")
_logger.setLevel(logging.DEBUG)
_logger.propagate = False
_handler: RotatingFileHandler | None = None


def _configure_logger(cfg: dict[str, Any]) -> None:
    global _handler
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if _handler is not None:
        _logger.removeHandler(_handler)
        try:
            _handler.close()
        except Exception:
            pass
        _handler = None
    handler = RotatingFileHandler(
        str(LOG_FILE),
        maxBytes=int(cfg["maxMb"]) * 1024 * 1024,
        backupCount=int(cfg["backupCount"]),
        encoding="utf-8",
    )
    handler.setLevel(getattr(logging, str(cfg["level"]), logging.INFO))
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
    _logger.addHandler(handler)
    _handler = handler


_configure_logger(_log_config)


def is_logging_enabled() -> bool:
    with _log_lock:
        return bool(_log_config.get("enabled", True))


def get_log_max_mb() -> int:
    with _log_lock:
        return int(_log_config.get("maxMb", 100))


def log_event(level: str, message: str, force: bool = False) -> None:
    with _log_lock:
        if not force and not _log_config.get("enabled", True):
            return
        fn = getattr(_logger, level.lower(), _logger.info)
        try:
            fn(message)
        except Exception:
            pass


def get_log_status(tail_lines: int = 50) -> dict[str, Any]:
    with _log_lock:
        cfg = dict(_log_config)
    cur_bytes = LOG_FILE.stat().st_size if LOG_FILE.is_file() else 0
    tail: list[str] = []
    if LOG_FILE.is_file():
        try:
            with open(LOG_FILE, "rb") as fh:
                fh.seek(max(0, cur_bytes - 16384))
                chunk = fh.read().decode("utf-8", errors="replace")
            tail = chunk.splitlines()[-tail_lines:]
        except Exception:
            pass
    return {
        "enabled": cfg["enabled"],
        "level": cfg["level"],
        "maxMb": cfg["maxMb"],
        "maxBytes": cfg["maxMb"] * 1024 * 1024,
        "backupCount": cfg["backupCount"],
        "currentBytes": cur_bytes,
        "totalLogDirBytes": get_dir_size(LOG_DIR),
        "file": str(LOG_FILE.relative_to(APP_DIR)),
        "tail": tail,
    }


def update_log_config(updates: dict[str, Any]) -> dict[str, Any]:
    with _log_lock:
        prev_enabled = _log_config["enabled"]
        if "enabled" in updates:
            _log_config["enabled"] = bool(updates["enabled"])
        if "level" in updates and str(updates["level"]).upper() in ("DEBUG", "INFO", "WARNING", "ERROR"):
            _log_config["level"] = str(updates["level"]).upper()
        if "maxMb" in updates:
            _log_config["maxMb"] = max(1, min(2048, int(updates["maxMb"])))
        if "backupCount" in updates:
            _log_config["backupCount"] = max(0, min(10, int(updates["backupCount"])))
        save_json_atomic(LOG_CONFIG_FILE, _log_config)
        if updates.get("clear"):
            for p in LOG_DIR.glob("timeline_studio.log*"):
                try:
                    p.unlink()
                except OSError:
                    pass
        _configure_logger(_log_config)
        now_enabled = _log_config["enabled"]
        cfg_copy = dict(_log_config)

    if prev_enabled and not now_enabled:
        log_event("info", "Logging DISABLED by user/API", force=True)
    elif not prev_enabled and now_enabled:
        log_event("info", f"Logging ENABLED by user/API (level={cfg_copy['level']}, maxMb={cfg_copy['maxMb']})", force=True)
    elif updates.get("clear"):
        log_event("info", "Log files cleared manually", force=True)
    else:
        log_event("info", f"Logging config updated: level={cfg_copy['level']}, maxMb={cfg_copy['maxMb']}, backups={cfg_copy['backupCount']}", force=True)
    return get_log_status()
