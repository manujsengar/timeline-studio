# Timeline Studio

A lightweight, **zero-dependency**, modular, local browser-based **AI Pair Video Editor** with a Premiere Pro / Final Cut Pro–style multi-track timeline, live FX & transition previews, an FFmpeg render engine, and bidirectional AI agent control.

---

## Architecture & Project Structure

Clean separation of concerns — pure Python package on the backend, native browser ES modules + split CSS on the frontend, CLI wrapper, and stdlib `unittest` suite:

```text
timeline-studio/
├── main.py                      # Primary entrypoint (python3 main.py)
├── server.py                    # Backwards-compatible shim calling main.py
├── backend/                     # Python backend package (stdlib + ffmpeg/ffprobe)
│   ├── __init__.py
│   ├── config.py                # Env vars, paths, presets, transitions, cross-platform fonts
│   ├── logging_service.py       # Toggleable 100 MB RotatingFileHandler + runtime config
│   ├── storage.py               # Thread-safe atomic JSON I/O, project/task/message state
│   ├── media.py                 # ffprobe probing, caching, lazy JPEG thumbnails
│   ├── renderer.py              # FFmpeg FX/speed/zoom/xfade/drawtext render pipeline
│   ├── fcpxml.py                # FCPXML 1.9 exporter (DaVinci Resolve / Final Cut Pro)
│   ├── agent.py                 # execute_agent_command + live SSE UI control queue
│   └── http_handler.py          # HTTP/1.1 Range streaming, SSE stream, static & REST API
├── cli/
│   └── pair_cli.py              # AI agent CLI (HTTP + direct file-sync fallback)
├── frontend/
│   ├── index.html               # App shell markup
│   ├── css/
│   │   ├── base.css             # Tokens, reset, grid layout, header, buttons, toast
│   │   ├── panels.css           # Media Bin, FX library, Monitor, Inspector, AI Pair panel
│   │   └── timeline.css         # Multi-track ruler, clip blocks, badges, transition pills
│   └── js/
│       ├── main.js              # App bootstrap, event wiring, keyboard shortcuts
│       ├── state.js             # Central state, escaping, timecode/layout math, undo/redo
│       ├── api.js               # REST + SSE client wrappers and logging toggle
│       ├── monitor.js           # Playback loop, seek, live CSS FX & transition preview
│       ├── timeline.js          # Multi-track renderer, trim handles, transition pills
│       ├── panels.js            # Media/FX/Renders, Inspector, Markers, AI Pair UI
│       └── actions.js           # Clip mutations, split, brief copy, render polling
├── tests/
│   └── test_backend.py          # Unit tests (python3 -m unittest discover tests)
├── README.md
├── .gitignore
└── LICENSE
```

---

## Features

- **Multi-Track NLE Timeline (`M1`, `V2`, `V1`, `A1`)** with HTTP Range (`206`) streaming (0 bytes of duplicated video), lazy JPEG thumbnails, drag-and-drop reordering, edge trim handles, split (`S`), undo/redo (`Cmd/Ctrl+Z`), and zoom/fit.
- **13 Native FFmpeg `xfade` Transitions**: Crossfade, Fade Black, Flash White, Dissolve, Slide Left/Right, Wipe Left/Right, Smooth Left/Right, Circle Open, Zoom In — clickable `⇄` pills right on cuts.
- **8 Color Grading Presets**: `None`, `Auto Clean` (optional `../video-use/helpers/grade.py` integration), `Subtle`, `Neutral Punch`, `Warm Cinematic`, `Vivid Travel`, `Cool Moody`, `B&W Noir`.
- **Per-Clip Special Effects & V2 Titles**: Speed (`0.25x`–`4x`), Zoom (`1.0x`–`2.0x`), Vignette, Film Grain, B&W, Soft Blur, Horizontal Flip, and FFmpeg `drawtext` title cards (with cross-platform font fallback).
- **AI Pair Editing (Voice + Silent Text Mode)**: Multi-line instruction box (`Cmd/Ctrl+Enter` to send), auto-attached playhead/clip context, two-way message thread (`edit/messages.json`), shared task queue (`edit/tasks.json`), live activity log (`edit/activity.json`), and live UI control (`seek`, `play`, `pause`, `select_clip`, `notify`) over SSE.
- **Export & Interop**: Background FFmpeg **Render MP4** (`edit/timeline_studio_render.mp4`), **FCPXML 1.9** export for DaVinci Resolve Free / Final Cut Pro, and **Copy Brief**.
- **Toggleable Rotating Logging**: Logs to `logs/timeline_studio.log` (gitignored), auto-rotates at **100 MB** (`TIMELINE_LOG_MAX_MB`), and supports live ON/OFF toggling from the header **`Logs`** button or `POST /api/logs/config` (audit-logs every toggle event).

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Backend** | Python 3.10+ stdlib (`http.server`, `threading`, `logging.handlers.RotatingFileHandler`, `xml.etree.ElementTree`, `subprocess`) — **zero pip installs** |
| **Frontend** | Vanilla HTML5, modular CSS3, native ES6 modules (`type="module"`) — **zero npm packages / bundlers** |
| **Media Engine** | System **FFmpeg & FFprobe** (`xfade`, `acrossfade`, `setpts`/`atempo`, `eq`, `colorbalance`, `boxblur`, `vignette`, `noise`, `drawtext`) |
| **Agent Control** | `cli/pair_cli.py` + `/api/agent/command` + SSE multi-file sync bus |
| **Optional Plugin** | Sibling `../video-use/helpers/grade.py` for data-driven `auto` grading (graceful fallback if absent) |

---

## Custom / Project-Specific Mechanisms

All libraries and runtimes are standard open-source tools. The project's custom mechanisms are:
1. **Dual-Mode Agent Control** (`cli/pair_cli.py` + `backend/agent.py`): Controls timelines, FX, renders, and the browser playhead via HTTP, falling back automatically to atomic file-sync watched by SSE when loopback HTTP is restricted.
2. **Multi-File SSE Sync Bus** (`backend/http_handler.py`): Streams `timeline.json`, `activity.json`, `tasks.json`, `messages.json`, and `.control.json` updates every ~350 ms using thread-locked atomic writes.
3. **Overlap-Aware Timeline Layout Engine** (`frontend/js/state.js`): Mirrors FFmpeg `xfade` transition overlaps and clip speed scaling in browser playback and ruler math.
4. **Live-Toggleable 100 MB Rotating Logger** (`backend/logging_service.py`): Persists config in `logs/logging_config.json` and records forced audit entries on enable/disable transitions.

---

## Prerequisites & Quick Start

- **Python 3.10+**
- **FFmpeg & FFprobe** on `PATH` (`brew install ffmpeg`, `sudo apt install ffmpeg`, or `winget install Gyan.FFmpeg`)

```bash
git clone https://github.com/manujsengar/timeline-studio.git
cd timeline-studio

# Point at a folder containing video project subdirectories
TIMELINE_WORKSPACE=/path/to/my-videos python3 main.py
```

Open **http://127.0.0.1:8765**.

Run the unit tests:
```bash
python3 -m unittest discover tests -v
```

---

## Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `TIMELINE_WORKSPACE` | parent directory | Root folder containing video project subdirectories |
| `TIMELINE_HOST` | `127.0.0.1` | Bind host (keep local — no built-in auth) |
| `TIMELINE_PORT` | `8765` | HTTP server port (honored by `cli/pair_cli.py`) |
| `TIMELINE_LOG_ENABLED` | `true` | Initial logging state |
| `TIMELINE_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, or `ERROR` |
| `TIMELINE_LOG_MAX_MB` | `100` | Max log file size before rotation/cleanup |
| `TIMELINE_LOG_BACKUPS` | `1` | Rotated backup files to keep (`0` deletes right after max size) |

---

## Agent CLI (`cli/pair_cli.py`)

```bash
python3 cli/pair_cli.py <project> state
python3 cli/pair_cli.py <project> place clip1.mp4 0 4.2 --label "Opening Hook"
python3 cli/pair_cli.py <project> transition 0 fade 0.4
python3 cli/pair_cli.py <project> fx 0 --speed 0.75 --zoom 1.15 --vignette
python3 cli/pair_cli.py <project> grade warm_cinematic
python3 cli/pair_cli.py <project> title "TITLE CARD" --at 0.5 --dur 2.5 --pos center
python3 cli/pair_cli.py <project> seek 1.5
python3 cli/pair_cli.py <project> reply "Updated opener and added crossfade."
python3 cli/pair_cli.py <project> render
```

---

## Known Limitations

- Designed for local single-user use (`127.0.0.1`, no authentication).
- `V2` FFmpeg render currently burns text title cards (`drawtext`); full `V2` video PiP compositing is planned next.
- `A1` waveform bars are visual placeholders rather than decoded PCM peaks.
- FCPXML export transfers `V1` cuts, labels, and notes (not FFmpeg-only filters/titles).

---

## License

MIT — see [LICENSE](LICENSE).
