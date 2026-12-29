"""Unit tests for Timeline Studio backend modules (stdlib unittest only)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.agent import execute_agent_command
from backend.config import TRANSITION_TYPES, get_presets_payload
from backend.fcpxml import build_fcpxml
from backend.logging_service import get_log_status, update_log_config
from backend.renderer import build_atempo_chain, escape_drawtext
from backend.storage import append_activity, append_message, load_json_file, safe_media_file, save_json_atomic


class BackendTests(unittest.TestCase):
    def test_config_presets_and_transitions(self) -> None:
        presets = get_presets_payload()
        self.assertGreaterEqual(len(presets), 8)
        self.assertTrue(any(p["id"] == "warm_cinematic" for p in presets))
        self.assertGreaterEqual(len(TRANSITION_TYPES), 13)

    def test_atempo_chaining_bounds(self) -> None:
        self.assertIn("atempo=2.0", build_atempo_chain(4.0))
        self.assertIn("atempo=0.5", build_atempo_chain(0.25))
        self.assertEqual(build_atempo_chain(1.0), "atempo=1.0000")

    def test_escape_drawtext(self) -> None:
        self.assertEqual(escape_drawtext("50%: it's ok"), r"50\%\: it\'s ok")

    def test_atomic_storage_and_path_traversal_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "test.json"
            save_json_atomic(p, {"hello": "world"})
            data, _, exists = load_json_file(p, {})
            self.assertTrue(exists)
            self.assertEqual(data["hello"], "world")
            # Path traversal outside project dir must be rejected
            self.assertIsNone(safe_media_file(Path(tmp), "../../etc/passwd"))

    def test_activity_and_messages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            act = append_activity(proj, "ai", "Unit test edit", status="working", current_task="Testing")
            self.assertEqual(act["status"], "working")
            self.assertEqual(act["entries"][0]["message"], "Unit test edit")
            msgs = append_message(proj, "user", "Tighten intro", context="00:02.00")
            self.assertEqual(msgs["messages"][-1]["text"], "Tighten intro")

    def test_agent_bounds_and_fcpxml_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            clip = proj / "sample.mp4"
            clip.write_bytes(b"fake")
            with self.assertRaises(ValueError):
                execute_agent_command(proj, {"action": "trim_clip", "index": 0, "start": 0, "end": 1})
            with self.assertRaises(ValueError):
                execute_agent_command(proj, {"action": "complete_task", "taskId": "nonexistent"})
            xml = build_fcpxml(proj, {
                "title": "Demo", "fps": 30, "aspect": "9:16",
                "sources": {"sample.mp4": "../sample.mp4"},
                "ranges": [{"source": "sample.mp4", "start": 0.0, "end": 2.0, "label": "Hook"}],
            })
            self.assertIn("<fcpxml version=\"1.9\">", xml)
            self.assertIn("asset-clip", xml)

    def test_logging_toggle_and_rotation_default(self) -> None:
        orig = get_log_status()
        try:
            s_off = update_log_config({"enabled": False})
            self.assertFalse(s_off["enabled"])
            s_on = update_log_config({"enabled": True, "maxMb": 100})
            self.assertTrue(s_on["enabled"])
            self.assertEqual(s_on["maxMb"], 100)
        finally:
            update_log_config({"enabled": orig["enabled"], "maxMb": orig["maxMb"], "level": orig["level"]})


if __name__ == "__main__":
    unittest.main()
