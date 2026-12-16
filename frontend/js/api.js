import { state, el, fmtBytes, fmtTc, computeLayout, setSaveState, flashLivePill, toast } from "./state.js";

export function scheduleSave(immediate = false) {
  setSaveState("Saving…", "#fbbf24");
  clearTimeout(state.saveTimer);
  state.saveTimer = setTimeout(saveTimelineNow, immediate ? 20 : 320);
}

export async function saveTimelineNow() {
  if (!state.projectName || !state.timeline) return;
  clearTimeout(state.saveTimer);
  try {
    state.ignoreVersionUntil = Date.now() + 1200;
    const res = await fetch(`/api/timeline?name=${encodeURIComponent(state.projectName)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state.timeline),
    });
    const data = await res.json();
    if (data.ok) {
      state.version = data.version;
      state.savedOnDisk = true;
      setSaveState("Saved", "#86efac");
    } else setSaveState("Save error", "#fda4af");
  } catch {
    setSaveState("Offline", "#fda4af");
  }
}

export async function saveTasks(logMessage = "") {
  if (!state.projectName) return;
  try {
    await fetch(`/api/tasks?name=${encodeURIComponent(state.projectName)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tasks: state.tasks, _logMessage: logMessage }),
    });
  } catch {}
}

export async function refreshStats() {
  try {
    const [res, lres] = await Promise.all([fetch("/api/stats"), fetch("/api/logs")]);
    const data = await res.json();
    const ldata = await lres.json();
    const cacheLabel = data.thumbCacheBytes > 0 ? ` + ${fmtBytes(data.thumbCacheBytes)} thumbs` : "";
    el("sizeBadge").textContent = `${fmtBytes(data.appBytes)} app${cacheLabel}`;
    const lb = el("logToggleBtn");
    if (lb) {
      lb.textContent = `Logs: ${ldata.enabled ? "ON" : "OFF"}`;
      lb.title = `Server log: ${fmtBytes(ldata.currentBytes)} / ${ldata.maxMb} MB max (click to toggle)`;
      lb.style.color = ldata.enabled ? "#86efac" : "#fda4af";
    }
    state.logEnabled = Boolean(ldata.enabled);
  } catch {}
}

export async function toggleLogging() {
  try {
    const res = await fetch("/api/logs/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: !state.logEnabled }),
    });
    const data = await res.json();
    if (data.ok) {
      await refreshStats();
      toast(`Server logging ${data.enabled ? "enabled" : "disabled"} (auto-rotates at ${data.maxMb} MB)`);
    }
  } catch {
    toast("Could not update logging config");
  }
}

export function connectSSE(name, callbacks) {
  if (state.eventSource) {
    state.eventSource.close();
    state.eventSource = null;
  }
  const es = new EventSource(`/api/events?name=${encodeURIComponent(name)}`);
  es.addEventListener("ready", () => {
    el("liveText").textContent = "PAIR LIVE";
    el("livePill").classList.add("live");
  });
  es.addEventListener("timeline", (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (Date.now() < state.ignoreVersionUntil && Math.abs(msg.version - state.version) < 0.01) return;
      if (!msg.timeline) return;
      state.version = msg.version;
      state.savedOnDisk = true;
      state.timeline = msg.timeline;
      state.timeline.ranges = state.timeline.ranges || [];
      state.timeline.overlays = state.timeline.overlays || [];
      state.timeline.markers = state.timeline.markers || [];
      el("globalGradeSelect").value = state.timeline.grade || "none";
      el("overallNotes").value = state.timeline.notes || "";
      callbacks.onTimelineSync();
      setSaveState("Live updated", "#22d3ee");
      flashLivePill();
      const { total } = computeLayout();
      toast(`AI updated timeline — ${state.timeline.ranges.length} clips (${fmtTc(total)})`);
    } catch {}
  });
  es.addEventListener("activity", (ev) => {
    try {
      state.activity = JSON.parse(ev.data);
      callbacks.onPairUpdate();
      flashLivePill();
    } catch {}
  });
  es.addEventListener("tasks", (ev) => {
    try {
      state.tasks = JSON.parse(ev.data).tasks || [];
      callbacks.onPairUpdate();
    } catch {}
  });
  es.addEventListener("messages", (ev) => {
    try {
      state.messages = JSON.parse(ev.data).messages || [];
      callbacks.onPairUpdate();
    } catch {}
  });
  es.addEventListener("control", (ev) => {
    try {
      callbacks.onControl(JSON.parse(ev.data));
    } catch {}
  });
  es.onerror = () => {
    el("liveText").textContent = "RECONNECTING";
    el("livePill").classList.remove("live");
  };
  state.eventSource = es;
}
