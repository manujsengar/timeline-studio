import { state, el, escHtml, fmtTc, getClipColor, computeLayout, pushUndo, thumbUrl, toast } from "./state.js";
import { scheduleSave } from "./api.js";
import { exitSourcePreview, seekTo, syncMonitorToPlayhead, updatePlayheadUI } from "./monitor.js";

export function fitZoom(renderAll) {
  const { total } = computeLayout();
  const viewW = el("timelineScroll").clientWidth || 800;
  state.zoom = Math.max(14, Math.min(160, total > 0 ? Math.floor((viewW - 60) / (total + 1)) : 48));
  el("zoomSlider").value = String(state.zoom);
  renderAll();
}

export function renderTimeline(hooks) {
  const { items, total } = computeLayout();
  const overlays = state.timeline?.overlays || [];
  const markers = state.timeline?.markers || [];
  const maxOvEnd = overlays.reduce((m, o) => Math.max(m, (Number(o.at) || 0) + (Number(o.duration) || ((Number(o.end) || 0) - (Number(o.start) || 0)) || 2)), 0);
  const maxMk = markers.reduce((m, mk) => Math.max(m, Number(mk.time) || 0), 0);
  const displayDur = Math.max(total, maxOvEnd, maxMk, 10) + 4;
  el("timelineCanvas").style.width = `${Math.max(el("timelineScroll").clientWidth || 800, displayDur * state.zoom)}px`;
  el("clipCountLabel").textContent = `${items.length} clip${items.length === 1 ? "" : "s"}`;
  el("tcTotal").textContent = fmtTc(total);
  el("monitorEmpty").style.display = (items.length === 0 && !state.previewSource) ? "flex" : "none";

  const ruler = el("ruler");
  ruler.innerHTML = "";
  const step = state.zoom >= 80 ? 1 : state.zoom >= 35 ? 2 : 5;
  for (let t = 0; t <= displayDur; t += step) {
    const tick = document.createElement("div");
    tick.className = "tick major";
    tick.style.left = `${t * state.zoom}px`;
    const lbl = document.createElement("div");
    lbl.className = "tick-label";
    lbl.textContent = fmtTc(t).slice(0, 5);
    lbl.style.left = `${t * state.zoom}px`;
    ruler.append(tick, lbl);
    if (step >= 2) {
      const sub = document.createElement("div");
      sub.className = "tick minor";
      sub.style.left = `${(t + step / 2) * state.zoom}px`;
      ruler.appendChild(sub);
    }
  }

  const laneM = el("laneM");
  laneM.innerHTML = "";
  markers.forEach((mk) => {
    const mEl = document.createElement("div");
    mEl.className = "tl-marker";
    mEl.style.left = `${(Number(mk.time) || 0) * state.zoom}px`;
    mEl.title = `${fmtTc(mk.time)}: ${mk.text}`;
    mEl.addEventListener("click", (e) => {
      e.stopPropagation();
      seekTo(Number(mk.time) || 0);
      toast(`Marker ${fmtTc(mk.time)}: ${mk.text}`);
    });
    laneM.appendChild(mEl);
  });

  const laneV2 = el("laneV2");
  laneV2.innerHTML = "";
  overlays.forEach((ov, idx) => {
    const dur = Math.max(0.2, ov.kind === "text" ? (Number(ov.duration) || 2.5) : ((Number(ov.end) || 0) - (Number(ov.start) || 0)));
    const clip = document.createElement("div");
    clip.className = "tl-clip" + (state.selectedTrack === "v2" && state.selectedIdx === idx ? " selected" : "");
    clip.style.left = `${(Number(ov.at) || 0) * state.zoom}px`;
    clip.style.width = `${Math.max(26, dur * state.zoom)}px`;
    clip.style.background = ov.kind === "text" ? "#3b1d5e" : "#1f2e4d";
    clip.innerHTML = `
      <div class="tl-clip-bar" style="background:${escHtml(ov.color || "#a855f7")}"></div>
      <div class="tl-clip-content">
        <div class="tl-clip-title">${escHtml(ov.kind === "text" ? `T: ${ov.text}` : (ov.label || ov.source))}</div>
        <div class="tl-clip-meta">${dur.toFixed(1)}s</div>
      </div>`;
    clip.addEventListener("click", (e) => {
      e.stopPropagation();
      state.selectedTrack = "v2";
      state.selectedIdx = idx;
      hooks.refreshSelection();
    });
    laneV2.appendChild(clip);
  });

  const laneV1 = el("laneV1");
  const laneA1 = el("laneA1");
  laneV1.innerHTML = "";
  laneA1.innerHTML = "";

  items.forEach((item) => {
    const { idx, seg, tlStart, tlEnd, dur, srcStart, srcEnd, speed } = item;
    const w = Math.max(24, dur * state.zoom);
    const fx = seg.effects || {};
    const badges = [];
    if (Math.abs(speed - 1) > 0.02) badges.push(`${speed.toFixed(1)}x`);
    if ((seg.zoom || 1) > 1.04) badges.push(`Z${Number(seg.zoom).toFixed(1)}`);
    if (fx.grade && fx.grade !== "none") badges.push(fx.grade.slice(0, 4).toUpperCase());
    if (fx.vignette) badges.push("VIG");
    if (fx.grain) badges.push("GRN");
    if (fx.bw) badges.push("B&W");
    if ((fx.blur || 0) > 0) badges.push("BLR");
    if (fx.flipH) badges.push("FLIP");

    const thumbCount = Math.min(4, Math.max(1, Math.floor(w / 72)));
    let thumbsHtml = "";
    for (let ti = 0; ti < thumbCount; ti++) {
      const ts = srcStart + (thumbCount === 1 ? 0.5 : ti / (thumbCount - 1)) * (srcEnd - srcStart);
      thumbsHtml += `<img src="${thumbUrl(seg.source, ts)}" loading="lazy" alt="" />`;
    }

    const clip = document.createElement("div");
    clip.className = "tl-clip" + (state.selectedTrack === "v1" && state.selectedIdx === idx ? " selected" : "");
    clip.style.left = `${tlStart * state.zoom}px`;
    clip.style.width = `${w}px`;
    clip.draggable = true;
    clip.innerHTML = `
      <div class="tl-clip-thumbs">${thumbsHtml}</div>
      <div class="tl-clip-bar" style="background:${escHtml(getClipColor(seg, idx))}"></div>
      ${seg.note ? `<div class="tl-clip-note-dot" title="${escHtml(seg.note)}"></div>` : ""}
      <div class="tl-clip-content">
        <div class="tl-clip-title">${escHtml(seg.label || seg.source)}</div>
        <div class="tl-clip-badges">${badges.map((b) => `<span class="fx-badge">${escHtml(b)}</span>`).join("")}</div>
        <div class="tl-clip-meta">${escHtml(seg.source)} • ${srcStart.toFixed(1)}–${srcEnd.toFixed(1)}s (${dur.toFixed(1)}s)</div>
      </div>
      <div class="trim-handle left" title="Drag to trim start"></div>
      <div class="trim-handle right" title="Drag to trim end"></div>`;

    clip.addEventListener("click", (e) => {
      e.stopPropagation();
      exitSourcePreview(hooks.renderLeft);
      state.selectedTrack = "v1";
      state.selectedIdx = idx;
      hooks.refreshSelection();
    });
    clip.addEventListener("dragstart", (e) => {
      if (e.target.classList.contains("trim-handle")) return e.preventDefault();
      e.dataTransfer.setData("text/plain", JSON.stringify({ type: "reorder", idx }));
    });
    clip.addEventListener("dragover", (e) => e.preventDefault());
    clip.addEventListener("drop", (e) => {
      e.preventDefault();
      e.stopPropagation();
      hooks.handleDrop(e, idx);
    });
    clip.querySelector(".trim-handle.left").addEventListener("mousedown", (e) => startTrim(e, idx, "left", hooks));
    clip.querySelector(".trim-handle.right").addEventListener("mousedown", (e) => startTrim(e, idx, "right", hooks));
    laneV1.appendChild(clip);

    if (idx < items.length - 1) {
      const tr = seg.transitionOut || { type: "none", duration: 0.4 };
      const hasTr = tr.type && tr.type !== "none";
      const pill = document.createElement("div");
      pill.className = "tl-trans-pill" + (hasTr ? " active" : "");
      pill.style.left = `${tlEnd * state.zoom}px`;
      pill.textContent = hasTr ? "FX" : "⇄";
      pill.title = hasTr ? `Transition: ${tr.type} (${tr.duration || 0.4}s) — click to cycle` : "Click to add transition";
      pill.addEventListener("click", (e) => {
        e.stopPropagation();
        pushUndo();
        const order = ["none", "fade", "fadeblack", "slideleft", "wipeleft", "zoomin"];
        const nextType = order[(order.indexOf(tr.type || "none") + 1) % order.length];
        seg.transitionOut = { type: nextType, duration: tr.duration || 0.4 };
        state.selectedTrack = "v1";
        state.selectedIdx = idx;
        hooks.refreshSelection();
        scheduleSave();
        toast(`Cut #${idx + 1}→#${idx + 2}: ${nextType === "none" ? "Hard Cut" : nextType}`);
      });
      laneV1.appendChild(pill);
    }

    const au = document.createElement("div");
    au.className = "tl-audio";
    au.style.left = `${tlStart * state.zoom}px`;
    au.style.width = `${w}px`;
    const bars = Math.min(48, Math.max(4, Math.floor(w / 7)));
    let barsHtml = "";
    for (let b = 0; b < bars; b++) {
      const seed = Math.sin((idx + 1) * 19.3 + b * 1.7 + seg.source.length) * 0.5 + 0.5;
      barsHtml += `<div class="wave-bar" style="height:${Math.round(18 + seed * 76)}%"></div>`;
    }
    au.innerHTML = barsHtml;
    laneA1.appendChild(au);
  });

  updatePlayheadUI();
}

function startTrim(e, idx, edge, hooks) {
  e.stopPropagation();
  e.preventDefault();
  const seg = state.timeline.ranges[idx];
  if (!seg) return;
  const maxDur = Number(state.mediaMap[seg.source]?.duration) || 300;
  const startX = e.clientX;
  const origStart = Number(seg.start) || 0;
  const origEnd = Number(seg.end) || maxDur;
  const speed = Math.max(0.25, Number(seg.speed) || 1);
  pushUndo();

  const onMove = (mv) => {
    const dt = ((mv.clientX - startX) / state.zoom) * speed;
    if (edge === "left") seg.start = Math.round(Math.max(0, Math.min(origEnd - 0.15, origStart + dt)) * 100) / 100;
    else seg.end = Math.round(Math.max(origStart + 0.15, Math.min(maxDur, origEnd + dt)) * 100) / 100;
    hooks.refreshSelection();
  };
  const onUp = () => {
    window.removeEventListener("mousemove", onMove);
    window.removeEventListener("mouseup", onUp);
    syncMonitorToPlayhead(true);
    scheduleSave();
  };
  window.addEventListener("mousemove", onMove);
  window.addEventListener("mouseup", onUp);
}
