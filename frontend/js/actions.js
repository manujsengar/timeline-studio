import { COLORS, state, el, fmtTc, computeLayout, findSegmentAt, pushUndo, updateUndoButtons, toast } from "./state.js";
import { saveTimelineNow, scheduleSave } from "./api.js";
import { applyAspectUI, applyMonitorVisualFX, exitSourcePreview, syncMonitorToPlayhead } from "./monitor.js";

export function addClipToV1(file, hooks, insertAtIdx = null, durationCap = null) {
  const info = state.mediaMap[file];
  if (!info) return;
  exitSourcePreview(hooks.renderLeft);
  pushUndo();
  const end = durationCap ? Math.min(Number(info.duration) || 3, durationCap) : (Number(info.duration) || 3);
  state.timeline.sources = state.timeline.sources || {};
  state.timeline.sources[file] = `../${file}`;
  const seg = {
    source: file, start: 0, end: Math.round(end * 100) / 100,
    label: file.replace(/\.[^.]+$/, ""), color: COLORS[state.timeline.ranges.length % COLORS.length],
    speed: 1.0, zoom: 1.0, effects: {}, transitionOut: { type: "none", duration: 0.4 }, note: "",
  };
  if (insertAtIdx === null || insertAtIdx >= state.timeline.ranges.length) {
    state.timeline.ranges.push(seg);
    state.selectedIdx = state.timeline.ranges.length - 1;
  } else {
    state.timeline.ranges.splice(insertAtIdx, 0, seg);
    state.selectedIdx = insertAtIdx;
  }
  state.selectedTrack = "v1";
  hooks.refreshSelection();
  syncMonitorToPlayhead(true);
  scheduleSave();
  toast(`Added ${file}`);
}

export function addTitleCard(hooks) {
  exitSourcePreview(hooks.renderLeft);
  pushUndo();
  state.timeline.overlays = state.timeline.overlays || [];
  state.timeline.overlays.push({
    kind: "text", text: "TITLE HERE", at: Math.round(state.playhead * 100) / 100,
    duration: 2.5, position: "center", fontSize: 58, color: "#a855f7",
  });
  state.selectedTrack = "v2";
  state.selectedIdx = state.timeline.overlays.length - 1;
  hooks.refreshSelection();
  applyMonitorVisualFX();
  scheduleSave();
  toast("Added title card on V2");
}

export function splitAtPlayhead(hooks) {
  exitSourcePreview(hooks.renderLeft);
  const { item } = findSegmentAt(state.playhead);
  if (!item) return;
  const offsetTl = state.playhead - item.tlStart;
  if (offsetTl < 0.15 || item.dur - offsetTl < 0.15) return toast("Move playhead inside a clip to split");
  pushUndo();
  const splitSrc = Math.round((item.srcStart + offsetTl * item.speed) * 100) / 100;
  const orig = state.timeline.ranges[item.idx];
  const partB = JSON.parse(JSON.stringify(orig));
  partB.start = splitSrc;
  orig.end = splitSrc;
  orig.transitionOut = { type: "none", duration: 0.4 };
  state.timeline.ranges.splice(item.idx + 1, 0, partB);
  state.selectedIdx = item.idx + 1;
  hooks.refreshSelection();
  scheduleSave();
  toast(`Split ${orig.source} at ${splitSrc.toFixed(2)}s`);
}

export function removeSelectedClip(hooks) {
  const list = state.selectedTrack === "v2" ? state.timeline.overlays : state.timeline.ranges;
  if (state.selectedIdx < 0 || state.selectedIdx >= list.length) return;
  pushUndo();
  list.splice(state.selectedIdx, 1);
  state.selectedIdx = Math.min(state.selectedIdx, list.length - 1);
  hooks.refreshSelection();
  syncMonitorToPlayhead(true);
  scheduleSave();
}

export function handleLaneDrop(e, targetIdx, hooks) {
  try {
    const payload = JSON.parse(e.dataTransfer.getData("text/plain") || "{}");
    if (payload.type === "media") addClipToV1(payload.file, hooks, targetIdx);
    else if (payload.type === "reorder" && typeof payload.idx === "number") {
      const from = payload.idx;
      const to = targetIdx === null ? state.timeline.ranges.length - 1 : targetIdx;
      if (from === to) return;
      pushUndo();
      const [moved] = state.timeline.ranges.splice(from, 1);
      state.timeline.ranges.splice(to, 0, moved);
      state.selectedIdx = to;
      hooks.refreshSelection();
      syncMonitorToPlayhead(true);
      scheduleSave();
    }
  } catch {}
}

export function restoreSnapshot(hooks) {
  el("globalGradeSelect").value = state.timeline.grade || "none";
  el("overallNotes").value = state.timeline.notes || "";
  applyAspectUI();
  updateUndoButtons();
  hooks.refreshAll();
  syncMonitorToPlayhead(true);
  scheduleSave();
}

export function copyBrief() {
  const { items, total } = computeLayout();
  const lines = [`Project: ${state.projectName}`, `Total: ${fmtTc(total)} | ${items.length} clips | ${state.timeline?.aspect || "9:16"} | Global Grade: ${state.timeline?.grade || "none"}`, "", "V1 Timeline:"];
  items.forEach((it) => {
    const fx = it.seg.effects || {};
    const tr = it.seg.transitionOut;
    const tags = [];
    if (Math.abs(it.speed - 1) > 0.02) tags.push(`speed=${it.speed}x`);
    if ((it.seg.zoom || 1) > 1.04) tags.push(`zoom=${it.seg.zoom}x`);
    if (fx.grade) tags.push(`grade=${fx.grade}`);
    if (fx.vignette) tags.push("vignette");
    if (fx.grain) tags.push("grain");
    if (fx.bw) tags.push("bw");
    if (tr && tr.type !== "none") tags.push(`out=${tr.type}(${tr.duration || 0.4}s)`);
    lines.push(`  ${it.idx + 1}. [${fmtTc(it.tlStart)}–${fmtTc(it.tlEnd)}] ${it.seg.source} (src ${it.srcStart.toFixed(2)}–${it.srcEnd.toFixed(2)}s)${tags.length ? ` [${tags.join(", ")}]` : ""}${it.seg.note ? ` // ${it.seg.note}` : ""}`);
  });
  const pending = state.tasks.filter((t) => t.status !== "done");
  if (pending.length) { lines.push("", "Assigned AI Tasks:"); pending.forEach((tk) => lines.push(`  - [ ] ${tk.text}`)); }
  if ((state.timeline?.markers || []).length) { lines.push("", "Feedback Markers:"); state.timeline.markers.forEach((mk) => lines.push(`  - [${fmtTc(mk.time)}] ${mk.text}`)); }
  if (state.timeline?.notes) lines.push("", `Overall Direction: ${state.timeline.notes}`);
  navigator.clipboard.writeText(lines.join("\n")).then(() => toast("Full pair-edit brief copied!"), () => toast("Clipboard blocked"));
}

export async function sendPairMessage(onPairUpdate) {
  const inp = el("pairMessageInput");
  const text = inp.value.trim();
  if (!text) return;
  let context = "";
  if (el("attachCtxChk")?.checked) {
    const selSeg = state.selectedTrack === "v1" ? state.timeline?.ranges?.[state.selectedIdx] : null;
    context = `Playhead ${fmtTc(state.playhead)}` + (selSeg ? ` • V1 #${state.selectedIdx + 1} ${selSeg.source}` : "");
  }
  const alsoAddTask = Boolean(el("alsoTaskChk")?.checked);
  inp.value = "";
  try {
    const res = await fetch(`/api/messages?name=${encodeURIComponent(state.projectName)}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sender: "user", text, context, alsoAddTask }),
    });
    const data = await res.json();
    if (data.ok) {
      state.messages = data.messages || [];
      onPairUpdate();
      toast(alsoAddTask ? "Sent note & added task for AI!" : "Note saved for AI!");
    }
  } catch {
    toast("Could not send note");
  }
}

export async function triggerRender(onLeftRefresh) {
  await saveTimelineNow();
  if (!(state.timeline?.ranges || []).length) return toast("Add clips to V1 first");
  const badge = el("renderStatusBadge");
  badge.style.display = "inline-flex";
  badge.style.color = "";
  badge.textContent = "Starting…";
  el("renderBtn").disabled = true;
  el("renderBtn").textContent = "Rendering…";
  await fetch(`/api/render?name=${encodeURIComponent(state.projectName)}`, { method: "POST" });
  clearInterval(state.renderPollTimer);
  state.renderPollTimer = setInterval(async () => {
    const job = await (await fetch(`/api/render/status?name=${encodeURIComponent(state.projectName)}`)).json();
    badge.textContent = job.step || job.status;
    if (job.status === "done") {
      clearInterval(state.renderPollTimer);
      el("renderBtn").disabled = false;
      el("renderBtn").textContent = "Render MP4";
      badge.style.color = "#86efac";
      toast(`Rendered edit/${job.output}!`);
      state.renders = (await (await fetch(`/api/project?name=${encodeURIComponent(state.projectName)}`)).json()).renders || [];
      if (state.leftTab === "renders") onLeftRefresh();
    } else if (job.status === "error") {
      clearInterval(state.renderPollTimer);
      el("renderBtn").disabled = false;
      el("renderBtn").textContent = "Render MP4";
      badge.style.color = "#fda4af";
      toast(`Render error: ${job.error}`);
    }
  }, 1200);
}
