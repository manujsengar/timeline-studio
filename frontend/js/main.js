import { COLORS, state, el, computeLayout, pushUndo, updateUndoButtons, setSaveState, toast } from "./state.js";
import { connectSSE, refreshStats, saveTimelineNow, scheduleSave, toggleLogging } from "./api.js";
import { applyAspectUI, applyMonitorVisualFX, exitSourcePreview, pause, play, seekTo, syncMonitorToPlayhead } from "./monitor.js";
import { fitZoom, renderTimeline } from "./timeline.js";
import { renderInspector, renderLeftPane, renderMarkers, renderPairPanel } from "./panels.js";
import { addClipToV1, addTitleCard, copyBrief, handleLaneDrop, removeSelectedClip, restoreSnapshot, sendPairMessage, splitAtPlayhead, triggerRender } from "./actions.js";

const hooks = {
  renderLeft: () => renderLeftPane(hooks),
  renderTimelineOnly: () => renderTimeline(hooks),
  refreshSelection: () => {
    renderTimeline(hooks);
    renderInspector(hooks);
    if (state.leftTab === "fx") renderLeftPane(hooks);
  },
  refreshAll: () => {
    renderLeftPane(hooks);
    renderTimeline(hooks);
    renderInspector(hooks);
    renderMarkers(() => renderTimeline(hooks));
    renderPairPanel();
  },
  addClipToV1: (file, idx = null) => addClipToV1(file, hooks, idx),
  addTitleCard: () => addTitleCard(hooks),
  removeSelected: () => removeSelectedClip(hooks),
  handleDrop: (e, idx) => handleLaneDrop(e, idx, hooks),
};

async function loadProjects() {
  const data = await (await fetch("/api/projects")).json();
  state.projects = data.projects || [];
  const sel = el("projectSelect");
  sel.innerHTML = "";
  state.projects.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.name;
    opt.textContent = `${p.name} (${p.clipCount} clips${p.hasTimeline ? " • saved" : ""})`;
    sel.appendChild(opt);
  });
  if (state.projects.length > 0) {
    const saved = localStorage.getItem("ts_last_project");
    const target = state.projects.find((p) => p.name === saved)?.name || state.projects[0].name;
    sel.value = target;
    await openProject(target);
  } else {
    el("leftBody").innerHTML = `<div class="empty-hint">No project folders with video clips found in TIMELINE_WORKSPACE.</div>`;
    refreshStats();
  }
}

async function openProject(name) {
  pause();
  clearInterval(state.renderPollTimer);
  state.renderPollTimer = null;
  el("renderStatusBadge").style.display = "none";
  el("renderBtn").disabled = false;
  el("renderBtn").textContent = "Render MP4";
  state.projectName = name;
  localStorage.setItem("ts_last_project", name);
  state.selectedIdx = -1;
  state.selectedTrack = "v1";
  state.previewSource = null;
  state.playhead = 0;
  state.activeSegIdx = -1;
  state.lastLoadedSrc = "";
  state.undoStack = [];
  state.redoStack = [];
  updateUndoButtons();

  const data = await (await fetch(`/api/project?name=${encodeURIComponent(name)}`)).json();
  state.media = data.media || [];
  state.mediaMap = Object.fromEntries(state.media.map((m) => [m.file, m]));
  state.renders = data.renders || [];
  state.presets = data.presets || [];
  state.presetMap = Object.fromEntries(state.presets.map((p) => [p.id, p]));
  state.transitions = data.transitions || [];
  state.timeline = data.timeline;
  state.activity = data.activity || { status: "idle", currentTask: "", entries: [] };
  state.tasks = data.tasks?.tasks || [];
  state.messages = data.messages?.messages || [];
  state.version = data.version || 0;
  state.savedOnDisk = Boolean(data.savedOnDisk);

  const gSel = el("globalGradeSelect");
  gSel.innerHTML = "";
  state.presets.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = `Grade: ${p.label}`;
    gSel.appendChild(opt);
  });
  gSel.value = state.timeline.grade || "none";
  el("overallNotes").value = state.timeline.notes || "";
  applyAspectUI();
  setSaveState(state.savedOnDisk ? "Saved" : "Draft", state.savedOnDisk ? "#86efac" : "#fbbf24");

  hooks.refreshAll();
  syncMonitorToPlayhead(true);
  fitZoom(hooks.renderTimelineOnly);
  connectSSE(name, {
    onTimelineSync: () => {
      applyAspectUI();
      hooks.refreshAll();
      syncMonitorToPlayhead(true);
    },
    onPairUpdate: () => renderPairPanel(),
    onControl: (ctrl) => {
      if (ctrl.action === "seek") { exitSourcePreview(hooks.renderLeft); seekTo(Number(ctrl.time) || 0); }
      else if (ctrl.action === "play") play();
      else if (ctrl.action === "pause") pause();
      else if (ctrl.action === "select_clip") {
        exitSourcePreview(hooks.renderLeft);
        state.selectedTrack = ctrl.track || "v1";
        state.selectedIdx = Number(ctrl.index) || 0;
        hooks.refreshSelection();
      } else if (ctrl.action === "notify" && ctrl.text) toast(ctrl.text);
    },
  });
  refreshStats();
}

function bindEvents() {
  el("projectSelect").addEventListener("change", (e) => openProject(e.target.value));
  el("globalGradeSelect").addEventListener("change", (e) => { pushUndo(); state.timeline.grade = e.target.value; applyMonitorVisualFX(); if (state.leftTab === "fx") hooks.renderLeft(); scheduleSave(); });
  el("tabClips").addEventListener("click", () => { state.leftTab = "clips"; hooks.renderLeft(); });
  el("tabFx").addEventListener("click", () => { state.leftTab = "fx"; hooks.renderLeft(); });
  el("tabRenders").addEventListener("click", () => { state.leftTab = "renders"; hooks.renderLeft(); });
  el("tabInspector").addEventListener("click", () => {
    state.rightTab = "inspector";
    el("tabInspector").classList.add("active"); el("tabPair").classList.remove("active");
    el("rightInspectorView").style.display = "block"; el("rightPairView").style.display = "none";
  });
  el("tabPair").addEventListener("click", () => {
    state.rightTab = "pair";
    el("tabPair").classList.add("active"); el("tabInspector").classList.remove("active");
    el("rightPairView").style.display = "block"; el("rightInspectorView").style.display = "none";
  });
  el("logToggleBtn").addEventListener("click", toggleLogging);
  el("sendPairMsgBtn").addEventListener("click", () => sendPairMessage(renderPairPanel));
  el("pairMessageInput").addEventListener("keydown", (e) => { if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); sendPairMessage(renderPairPanel); } });
  el("copyTasksBtn").addEventListener("click", copyBrief);
  el("copyFeedbackBtn").addEventListener("click", copyBrief);
  el("autoPopulateBtn").addEventListener("click", () => {
    if (!state.media.length) return;
    pushUndo();
    state.media.forEach((m, i) => {
      state.timeline.sources[m.file] = `../${m.file}`;
      state.timeline.ranges.push({
        source: m.file, start: 0, end: Math.round(Math.min(Number(m.duration) || 3, 4) * 100) / 100,
        label: m.file.replace(/\.[^.]+$/, ""), color: COLORS[i % COLORS.length],
        speed: 1.0, zoom: 1.0, effects: {}, transitionOut: { type: "none", duration: 0.4 }, note: "",
      });
    });
    state.selectedIdx = 0;
    hooks.refreshSelection();
    fitZoom(hooks.renderTimelineOnly);
    syncMonitorToPlayhead(true);
    scheduleSave();
  });

  el("playBtn").addEventListener("click", () => (state.playing ? pause() : play()));
  el("stepBackBtn").addEventListener("click", () => { pause(); seekTo(state.playhead - 0.2); });
  el("stepFwdBtn").addEventListener("click", () => { pause(); seekTo(state.playhead + 0.2); });
  el("prevCutBtn").addEventListener("click", () => { const prev = [...computeLayout().items].reverse().find((it) => it.tlStart < state.playhead - 0.05); seekTo(prev ? prev.tlStart : 0); });
  el("nextCutBtn").addEventListener("click", () => { const next = computeLayout().items.find((it) => it.tlStart > state.playhead + 0.05); if (next) seekTo(next.tlStart); });
  el("muteBtn").addEventListener("click", () => { state.muted = !state.muted; el("videoA").muted = state.muted; el("muteBtn").textContent = state.muted ? "Muted" : "Audio On"; });
  el("splitBtn").addEventListener("click", () => splitAtPlayhead(hooks));
  el("addTitleBtn").addEventListener("click", () => addTitleCard(hooks));
  el("deleteClipBtn").addEventListener("click", () => removeSelectedClip(hooks));
  el("saveNowBtn").addEventListener("click", () => saveTimelineNow().then(() => toast("Saved edit/timeline.json")));
  el("clearBtn").addEventListener("click", () => { pushUndo(); state.timeline.ranges = []; state.timeline.overlays = []; state.selectedIdx = -1; state.playhead = 0; hooks.refreshSelection(); syncMonitorToPlayhead(true); scheduleSave(); });
  el("aspectBtn").addEventListener("click", () => { pushUndo(); state.timeline.aspect = state.timeline.aspect === "9:16" ? "16:9" : "9:16"; applyAspectUI(); scheduleSave(); });
  el("exportFcpxmlBtn").addEventListener("click", async () => { await saveTimelineNow(); window.location.href = `/api/export/fcpxml?name=${encodeURIComponent(state.projectName)}`; toast("Exporting FCPXML…"); });
  el("renderBtn").addEventListener("click", () => triggerRender(hooks.renderLeft));
  el("addMarkerBtn").addEventListener("click", () => {
    const text = el("markerInput").value.trim();
    if (!text) return;
    pushUndo();
    state.timeline.markers = state.timeline.markers || [];
    state.timeline.markers.push({ time: Math.round(state.playhead * 100) / 100, text });
    el("markerInput").value = "";
    renderMarkers(hooks.renderTimelineOnly);
    hooks.renderTimelineOnly();
    scheduleSave();
  });
  el("markerInput").addEventListener("keydown", (e) => { if (e.key === "Enter") el("addMarkerBtn").click(); });
  el("overallNotes").addEventListener("input", (e) => { if (state.timeline) { state.timeline.notes = e.target.value; scheduleSave(); } });
  el("undoBtn").addEventListener("click", () => { if (!state.undoStack.length) return; state.redoStack.push(JSON.stringify(state.timeline)); state.timeline = JSON.parse(state.undoStack.pop()); restoreSnapshot(hooks); });
  el("redoBtn").addEventListener("click", () => { if (!state.redoStack.length) return; state.undoStack.push(JSON.stringify(state.timeline)); state.timeline = JSON.parse(state.redoStack.pop()); restoreSnapshot(hooks); });
  el("zoomSlider").addEventListener("input", (e) => { state.zoom = Number(e.target.value); hooks.renderTimelineOnly(); });
  el("zoomOutBtn").addEventListener("click", () => { state.zoom = Math.max(14, state.zoom - 12); el("zoomSlider").value = String(state.zoom); hooks.renderTimelineOnly(); });
  el("zoomInBtn").addEventListener("click", () => { state.zoom = Math.min(160, state.zoom + 12); el("zoomSlider").value = String(state.zoom); hooks.renderTimelineOnly(); });
  el("zoomFitBtn").addEventListener("click", () => fitZoom(hooks.renderTimelineOnly));

  let scrubbing = false;
  const scrubAt = (e) => { exitSourcePreview(hooks.renderLeft); seekTo(Math.max(0, e.clientX - el("ruler").getBoundingClientRect().left) / state.zoom); };
  el("ruler").addEventListener("mousedown", (e) => { scrubbing = true; pause(); scrubAt(e); });
  window.addEventListener("mousemove", (e) => { if (scrubbing) scrubAt(e); });
  window.addEventListener("mouseup", () => { scrubbing = false; });

  const v1 = el("laneV1");
  v1.addEventListener("dragover", (e) => { e.preventDefault(); v1.classList.add("drag-over"); });
  v1.addEventListener("dragleave", () => v1.classList.remove("drag-over"));
  v1.addEventListener("drop", (e) => { e.preventDefault(); v1.classList.remove("drag-over"); handleLaneDrop(e, null, hooks); });

  window.addEventListener("keydown", (e) => {
    if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
    if (e.code === "Space") { e.preventDefault(); state.playing ? pause() : play(); }
    else if (e.key.toLowerCase() === "s") { e.preventDefault(); splitAtPlayhead(hooks); }
    else if (e.key === "Backspace" || e.key === "Delete") removeSelectedClip(hooks);
    else if (e.key === "ArrowLeft") { e.preventDefault(); pause(); seekTo(state.playhead - (e.shiftKey ? 1 : 0.1)); }
    else if (e.key === "ArrowRight") { e.preventDefault(); pause(); seekTo(state.playhead + (e.shiftKey ? 1 : 0.1)); }
    else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z") { e.preventDefault(); if (e.shiftKey) el("redoBtn").click(); else el("undoBtn").click(); }
  });
}

bindEvents();
loadProjects();
