import { state, el, fmtTc, computeLayout, findSegmentAt, mediaUrl } from "./state.js";

const video = () => el("videoA");
let rafId = null;

export function applyAspectUI() {
  const aspect = state.timeline?.aspect || "9:16";
  el("aspectBtn").textContent = aspect;
  el("monitorFrame").classList.toggle("landscape", aspect === "16:9");
}

export function updatePlayheadUI() {
  el("playhead").style.left = `${state.playhead * state.zoom}px`;
  if (!state.previewSource) el("tcCurrent").textContent = fmtTc(state.playhead);
}

export function applyMonitorVisualFX(activeItem = null) {
  if (state.previewSource) return;
  if (!activeItem) activeItem = findSegmentAt(state.playhead).item;
  if (!activeItem) return;
  const v = video();
  const seg = activeItem.seg;
  const fx = seg.effects || {};
  const gradeKey = fx.grade || state.timeline?.grade || "none";
  const gradeCss = state.presetMap[gradeKey]?.css || "none";
  const filters = [];
  if (gradeCss && gradeCss !== "none") filters.push(gradeCss);
  if (fx.bw) filters.push("grayscale(1)");
  if ((fx.blur || 0) > 0) filters.push(`blur(${fx.blur}px)`);
  v.style.filter = filters.length ? filters.join(" ") : "none";

  const zoom = Number(seg.zoom || 1);
  const flip = fx.flipH ? -1 : 1;
  let tx = "";
  let opacity = 1;
  let flashOpacity = 0;
  let flashColor = "#000";

  const tr = seg.transitionOut || {};
  const timeLeft = activeItem.tlEnd - state.playhead;
  const trDur = Number(tr.duration || 0.4);
  if (tr.type && tr.type !== "none" && timeLeft >= 0 && timeLeft < trDur) {
    const p = 1 - timeLeft / Math.max(0.05, trDur);
    if (tr.type === "fade" || tr.type === "dissolve") opacity = 1 - p * 0.85;
    if (tr.type === "fadeblack") { flashColor = "#000"; flashOpacity = p; }
    if (tr.type === "fadewhite") { flashColor = "#fff"; flashOpacity = p; }
    if (tr.type === "slideleft" || tr.type === "smoothleft" || tr.type === "wipeleft") tx = ` translateX(${-p * 45}%)`;
    if (tr.type === "slideright" || tr.type === "smoothright" || tr.type === "wiperight") tx = ` translateX(${p * 45}%)`;
    if (tr.type === "zoomin") tx = ` scale(${1 + p * 0.45})`;
  }

  v.style.opacity = String(opacity);
  v.style.transform = `scale(${zoom * flip}, ${zoom})${tx}`;
  el("monitorVignette").style.opacity = fx.vignette ? "1" : "0";
  el("monitorGrain").style.opacity = fx.grain ? "0.65" : "0";
  el("monitorFlash").style.background = flashColor;
  el("monitorFlash").style.opacity = String(flashOpacity);

  const titleEl = el("monitorTitleOverlay");
  const activeCard = (state.timeline?.overlays || []).find(
    (o) => o.kind === "text" && o.text && state.playhead >= (Number(o.at) || 0) && state.playhead <= (Number(o.at) || 0) + (Number(o.duration) || 2.5)
  );
  if (activeCard) {
    titleEl.style.display = "block";
    titleEl.textContent = activeCard.text;
    titleEl.style.fontSize = `${Math.max(14, Math.round((activeCard.fontSize || 58) * 0.34))}px`;
    titleEl.style.top = activeCard.position === "top" ? "14%" : activeCard.position === "bottom" ? "72%" : "44%";
  } else {
    titleEl.style.display = "none";
  }
}

export function syncMonitorToPlayhead(forceSeek = false) {
  if (state.previewSource) return;
  const v = video();
  const { item } = findSegmentAt(state.playhead);
  if (!item) {
    el("hudClipName").textContent = "No clip";
    el("hudSrcTc").textContent = "SRC 00:00.00";
    el("monitorClipInfo").textContent = "—";
    state.activeSegIdx = -1;
    v.removeAttribute("src");
    v.load();
    state.lastLoadedSrc = "";
    return;
  }
  const desiredUrl = mediaUrl(item.seg.source);
  const localOffset = Math.max(0, Math.min(item.dur, state.playhead - item.tlStart));
  const targetSrcTime = item.srcStart + localOffset * item.speed;

  el("hudClipName").textContent = `#${item.idx + 1} ${item.seg.source}`;
  el("hudSrcTc").textContent = `SRC ${fmtTc(targetSrcTime)}`;
  el("monitorClipInfo").textContent = `${item.seg.label || item.seg.source} • ${item.speed.toFixed(1)}x`;

  const switched = state.lastLoadedSrc !== desiredUrl;
  state.activeSegIdx = item.idx;
  if (switched) {
    state.lastLoadedSrc = desiredUrl;
    v.src = desiredUrl;
    v.muted = state.muted;
    v.playbackRate = item.speed;
    const expected = desiredUrl;
    v.addEventListener("loadedmetadata", () => {
      if (state.lastLoadedSrc !== expected) return;
      v.currentTime = targetSrcTime;
      if (state.playing) v.play().catch(() => {});
    }, { once: true });
  } else {
    v.playbackRate = item.speed;
    if (forceSeek || Math.abs(v.currentTime - targetSrcTime) > 0.25) v.currentTime = targetSrcTime;
  }
  applyMonitorVisualFX(item);
  updatePlayheadUI();
}

function tickPlayback() {
  if (!state.playing) return;
  const v = video();
  if (state.previewSource) {
    el("tcCurrent").textContent = fmtTc(v.currentTime);
    el("hudSrcTc").textContent = `SRC ${fmtTc(v.currentTime)}`;
    if (v.ended) pause();
    else rafId = requestAnimationFrame(tickPlayback);
    return;
  }
  const { item, total } = findSegmentAt(state.playhead);
  if (!item || total <= 0) return pause();
  const srcTime = v.currentTime;
  state.playhead = Math.min(total, item.tlStart + Math.max(0, (srcTime - item.srcStart) / item.speed));
  applyMonitorVisualFX(item);
  updatePlayheadUI();

  if (srcTime >= item.srcEnd - 0.04 || v.ended) {
    if (item.idx + 1 < state.timeline.ranges.length) {
      state.playhead = computeLayout().items[item.idx + 1].tlStart;
      syncMonitorToPlayhead(true);
    } else {
      state.playhead = total;
      updatePlayheadUI();
      pause();
      return;
    }
  }
  rafId = requestAnimationFrame(tickPlayback);
}

export function play() {
  const v = video();
  state.playing = true;
  el("playBtn").textContent = "Pause";
  v.muted = state.muted;
  if (!state.previewSource) {
    const { total } = computeLayout();
    if (total <= 0) return pause();
    if (state.playhead >= total - 0.05) state.playhead = 0;
    syncMonitorToPlayhead(true);
  }
  v.play().catch(() => {});
  cancelAnimationFrame(rafId);
  rafId = requestAnimationFrame(tickPlayback);
}

export function pause() {
  state.playing = false;
  el("playBtn").textContent = "Play";
  video().pause();
  cancelAnimationFrame(rafId);
}

export function seekTo(sec) {
  const { total } = computeLayout();
  state.playhead = Math.max(0, Math.min(Math.max(total, 0), sec));
  syncMonitorToPlayhead(true);
  const sc = el("timelineScroll");
  const px = state.playhead * state.zoom;
  if (px < sc.scrollLeft + 30 || px > sc.scrollLeft + sc.clientWidth - 40) {
    sc.scrollLeft = Math.max(0, px - sc.clientWidth * 0.35);
  }
}

export function previewMediaFile(relPath, displayName, onLeftRefresh) {
  pause();
  const v = video();
  state.previewSource = relPath;
  el("monitorModeLabel").textContent = "SOURCE PREVIEW";
  el("monitorClipInfo").textContent = displayName;
  el("monitorEmpty").style.display = "none";
  el("hudClipName").textContent = displayName;
  state.lastLoadedSrc = mediaUrl(relPath);
  v.src = state.lastLoadedSrc;
  v.currentTime = 0;
  v.style.filter = "none";
  v.style.transform = "none";
  el("monitorVignette").style.opacity = "0";
  el("monitorGrain").style.opacity = "0";
  el("monitorTitleOverlay").style.display = "none";
  onLeftRefresh();
}

export function exitSourcePreview(onLeftRefresh) {
  if (!state.previewSource) return;
  state.previewSource = null;
  el("monitorModeLabel").textContent = "PROGRAM MONITOR";
  onLeftRefresh();
}
