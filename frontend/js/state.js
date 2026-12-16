export const COLORS = ["#3b82f6", "#06b6d4", "#8b5cf6", "#ec4899", "#f59e0b", "#10b981"];

export const state = {
  projects: [],
  projectName: "",
  media: [],
  mediaMap: {},
  renders: [],
  presets: [],
  presetMap: {},
  transitions: [],
  timeline: null,
  activity: { status: "idle", currentTask: "", entries: [] },
  tasks: [],
  messages: [],
  version: 0,
  savedOnDisk: false,
  logEnabled: true,
  leftTab: "clips",
  rightTab: "inspector",
  selectedIdx: -1,
  selectedTrack: "v1",
  previewSource: null,
  playhead: 0,
  playing: false,
  zoom: 48,
  muted: false,
  undoStack: [],
  redoStack: [],
  eventSource: null,
  saveTimer: null,
  ignoreVersionUntil: 0,
  lastLoadedSrc: "",
  activeSegIdx: -1,
  renderPollTimer: null,
};

export const el = (id) => document.getElementById(id);

export function escHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function fmtTc(sec) {
  sec = Math.max(0, Number(sec) || 0);
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  const cs = Math.floor((sec - Math.floor(sec)) * 100);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}.${String(cs).padStart(2, "0")}`;
}

export function fmtBytes(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

let toastTimeout;
export function toast(msg) {
  const t = el("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => t.classList.remove("show"), 2600);
}

export function getClipColor(seg, idx) {
  return seg.color || COLORS[idx % COLORS.length];
}

export function ensureFx(seg) {
  seg.effects = seg.effects || {};
  return seg.effects;
}

export function ensureTrans(seg) {
  seg.transitionOut = seg.transitionOut || { type: "none", duration: 0.4 };
  return seg.transitionOut;
}

export function computeLayout() {
  const ranges = state.timeline?.ranges || [];
  let cursor = 0;
  const items = ranges.map((seg, idx) => {
    const srcStart = Number(seg.start) || 0;
    const srcEnd = Number(seg.end) || srcStart;
    const speed = Math.max(0.25, Math.min(4.0, Number(seg.speed) || 1.0));
    const rawDur = Math.max(0.08, srcEnd - srcStart);
    const dur = rawDur / speed;
    const prev = idx > 0 ? ranges[idx - 1] : null;
    let overlapIn = 0;
    if (prev && prev.transitionOut && prev.transitionOut.type && prev.transitionOut.type !== "none") {
      const prevSpeed = Math.max(0.25, Math.min(4.0, Number(prev.speed) || 1.0));
      const prevDur = Math.max(0.08, ((Number(prev.end) || 0) - (Number(prev.start) || 0)) / prevSpeed);
      overlapIn = Math.min(Math.max(0, Number(prev.transitionOut.duration) || 0.4), prevDur * 0.45, dur * 0.45);
    }
    const tlStart = Math.max(0, cursor - overlapIn);
    const tlEnd = tlStart + dur;
    cursor = tlEnd;
    return { idx, seg, tlStart, tlEnd, dur, rawDur, speed, srcStart, srcEnd, overlapIn };
  });
  return { items, total: cursor };
}

export function findSegmentAt(time) {
  const { items, total } = computeLayout();
  if (!items.length) return { item: null, total: 0 };
  const clamped = Math.max(0, Math.min(total - 0.001, time));
  const item = items.find((it) => clamped >= it.tlStart && clamped < it.tlEnd) || items[items.length - 1];
  return { item, total };
}

export function pushUndo() {
  if (!state.timeline) return;
  state.undoStack.push(JSON.stringify(state.timeline));
  if (state.undoStack.length > 50) state.undoStack.shift();
  state.redoStack = [];
  updateUndoButtons();
}

export function updateUndoButtons() {
  el("undoBtn").disabled = state.undoStack.length === 0;
  el("redoBtn").disabled = state.redoStack.length === 0;
}

export function setSaveState(text, color = "") {
  const s = el("saveState");
  s.textContent = text;
  s.style.color = color || "";
}

export function flashLivePill() {
  const pill = el("livePill");
  pill.classList.remove("flash");
  void pill.offsetWidth;
  pill.classList.add("flash");
}

export function thumbUrl(file, t = 0.5) {
  return `/api/thumb?project=${encodeURIComponent(state.projectName)}&file=${encodeURIComponent(file)}&t=${t.toFixed(1)}`;
}

export function mediaUrl(relPath) {
  return `/media/${encodeURIComponent(state.projectName)}/${relPath.split("/").map(encodeURIComponent).join("/")}`;
}
