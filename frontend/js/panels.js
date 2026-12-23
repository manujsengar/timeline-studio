import { state, el, escHtml, fmtTc, computeLayout, ensureFx, ensureTrans, pushUndo, thumbUrl, toast } from "./state.js";
import { saveTasks, scheduleSave } from "./api.js";
import { applyMonitorVisualFX, exitSourcePreview, previewMediaFile, seekTo, syncMonitorToPlayhead } from "./monitor.js";

export function renderLeftPane(hooks) {
  const body = el("leftBody");
  body.innerHTML = "";
  el("tabClips").classList.toggle("active", state.leftTab === "clips");
  el("tabFx").classList.toggle("active", state.leftTab === "fx");
  el("tabRenders").classList.toggle("active", state.leftTab === "renders");

  if (state.leftTab === "fx") {
    el("mediaCount").textContent = "FX";
    const selSeg = state.selectedTrack === "v1" ? state.timeline?.ranges?.[state.selectedIdx] : null;
    const curTrans = selSeg?.transitionOut?.type || "none";
    const curGrade = state.timeline?.grade || "none";

    body.innerHTML = `
      <div class="fx-section-title">Color Grades</div>
      <div class="fx-grid">${state.presets.map((p) => `<button class="fx-chip ${curGrade === p.id ? "active" : ""}" data-grade="${escHtml(p.id)}">${escHtml(p.label)}</button>`).join("")}</div>
      <div class="fx-section-title">Transitions (Selected V1 Cut Out)</div>
      <div class="fx-grid">${state.transitions.map((t) => `<button class="fx-chip ${curTrans === t.id ? "active" : ""}" data-trans="${escHtml(t.id)}">${escHtml(t.label)}</button>`).join("")}</div>
      <div class="fx-section-title">Quick Special Effects (Selected Clip)</div>
      <div class="fx-grid">
        <button class="fx-chip" data-fx="slowmo">Slow-Mo 0.5x</button>
        <button class="fx-chip" data-fx="fast">Speed 1.5x</button>
        <button class="fx-chip" data-fx="zoom">Punch-In 1.2x</button>
        <button class="fx-chip" data-fx="vignette">Vignette</button>
        <button class="fx-chip" data-fx="grain">Film Grain</button>
        <button class="fx-chip" data-fx="bw">Black &amp; White</button>
        <button class="fx-chip" data-fx="blur">Soft Blur</button>
        <button class="fx-chip" data-fx="flipH">Flip Horizontal</button>
      </div>
      <div class="fx-section-title">Titles &amp; Overlays</div>
      <button class="btn btn-purple" style="width:100%;" id="fxAddTitleBtn">+ Add Title Card on V2</button>`;

    body.querySelectorAll("[data-grade]").forEach((btn) => btn.addEventListener("click", () => {
      pushUndo();
      state.timeline.grade = btn.dataset.grade;
      el("globalGradeSelect").value = btn.dataset.grade;
      renderLeftPane(hooks);
      applyMonitorVisualFX();
      scheduleSave();
      toast(`Applied global grade: ${btn.textContent}`);
    }));
    body.querySelectorAll("[data-trans]").forEach((btn) => btn.addEventListener("click", () => {
      if (!selSeg) return toast("Select a V1 clip first");
      pushUndo();
      const tr = ensureTrans(selSeg);
      tr.type = btn.dataset.trans;
      tr.duration = tr.duration || 0.4;
      hooks.refreshAll();
      scheduleSave();
      toast(`Transition → ${btn.textContent} (${tr.duration}s)`);
    }));
    body.querySelectorAll("[data-fx]").forEach((btn) => btn.addEventListener("click", () => {
      if (!selSeg) return toast("Select a V1 clip first");
      pushUndo();
      const fx = ensureFx(selSeg);
      const k = btn.dataset.fx;
      if (k === "slowmo") selSeg.speed = selSeg.speed === 0.5 ? 1.0 : 0.5;
      if (k === "fast") selSeg.speed = selSeg.speed === 1.5 ? 1.0 : 1.5;
      if (k === "zoom") selSeg.zoom = (selSeg.zoom || 1) > 1.05 ? 1.0 : 1.2;
      if (k === "vignette") fx.vignette = !fx.vignette;
      if (k === "grain") fx.grain = !fx.grain;
      if (k === "bw") fx.bw = !fx.bw;
      if (k === "blur") fx.blur = (fx.blur || 0) > 0 ? 0 : 4;
      if (k === "flipH") fx.flipH = !fx.flipH;
      hooks.refreshSelection();
      applyMonitorVisualFX();
      scheduleSave();
      toast(`Toggled ${btn.textContent}`);
    }));
    el("fxAddTitleBtn").addEventListener("click", hooks.addTitleCard);
    return;
  }

  const list = state.leftTab === "clips" ? state.media : state.renders;
  el("mediaCount").textContent = `${list.length}`;
  if (!list.length) {
    body.innerHTML = `<div class="empty-hint">No ${state.leftTab === "clips" ? "source clips" : "rendered MP4s"} found.</div>`;
    return;
  }
  list.forEach((m) => {
    const rel = m.relPath || m.file;
    const card = document.createElement("div");
    card.className = "media-card" + (state.previewSource === rel ? " active" : "");
    card.draggable = state.leftTab === "clips";
    card.addEventListener("dragstart", (e) => e.dataTransfer.setData("text/plain", JSON.stringify({ type: "media", file: m.file })));
    card.innerHTML = `
      <img class="media-thumb" src="${thumbUrl(rel, Math.min(1.0, (m.duration || 1) * 0.25))}" loading="lazy" alt="${escHtml(m.file)}" />
      <div class="media-meta">
        <div class="media-name" title="${escHtml(m.file)}">${escHtml(m.file)}</div>
        <div class="media-sub">${fmtTc(m.duration)} • ${m.height > m.width ? "9:16" : "16:9"} • ${Math.round(m.fps)}fps</div>
        <div class="media-actions">
          <button class="btn btn-sm preview-btn">Preview</button>
          ${state.leftTab === "clips" ? `<button class="btn btn-sm btn-primary add-btn">+ V1</button>` : ""}
        </div>
      </div>`;
    card.querySelector(".preview-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      previewMediaFile(rel, m.file, () => renderLeftPane(hooks));
    });
    card.querySelector(".add-btn")?.addEventListener("click", (e) => { e.stopPropagation(); hooks.addClipToV1(m.file); });
    card.addEventListener("dblclick", () => state.leftTab === "clips" ? hooks.addClipToV1(m.file) : previewMediaFile(rel, m.file, () => renderLeftPane(hooks)));
    body.appendChild(card);
  });
}

export function renderInspector(hooks) {
  const box = el("clipInspector");
  const isV2 = state.selectedTrack === "v2";
  const list = isV2 ? (state.timeline?.overlays || []) : (state.timeline?.ranges || []);
  const itemObj = list[state.selectedIdx];
  if (!itemObj) {
    el("selectedBadge").textContent = "None";
    box.innerHTML = `<div class="empty-hint">Select a clip on V1 or a title card on V2 to adjust cut points, speed, zoom, transitions, color grades, and special effects.</div>`;
    return;
  }

  if (isV2 && itemObj.kind === "text") {
    el("selectedBadge").textContent = `V2 TITLE #${state.selectedIdx + 1}`;
    box.innerHTML = `
      <div class="field"><label>Title Text</label><input id="ovText" type="text" value="${escHtml(itemObj.text || "")}" /></div>
      <div class="row-2">
        <div class="field"><label>Start (s)</label><input id="ovAt" type="number" step="0.1" min="0" value="${Number(itemObj.at || 0).toFixed(2)}" /></div>
        <div class="field"><label>Duration (s)</label><input id="ovDur" type="number" step="0.1" min="0.2" value="${Number(itemObj.duration || 2.5).toFixed(2)}" /></div>
      </div>
      <div class="row-2">
        <div class="field"><label>Position</label><select id="ovPos">
          <option value="top" ${itemObj.position === "top" ? "selected" : ""}>Top</option>
          <option value="center" ${(itemObj.position || "center") === "center" ? "selected" : ""}>Center</option>
          <option value="bottom" ${itemObj.position === "bottom" ? "selected" : ""}>Bottom</option>
        </select></div>
        <div class="field"><label>Size (px)</label><input id="ovSize" type="number" min="20" max="140" value="${itemObj.fontSize || 58}" /></div>
      </div>
      <button id="delOvBtn" class="btn btn-sm btn-danger" style="width:100%;">Remove Title Card</button>`;
    el("ovText").addEventListener("input", (e) => { itemObj.text = e.target.value; hooks.renderTimelineOnly(); applyMonitorVisualFX(); scheduleSave(); });
    el("ovAt").addEventListener("change", (e) => { itemObj.at = Math.max(0, Number(e.target.value) || 0); hooks.renderTimelineOnly(); applyMonitorVisualFX(); scheduleSave(); });
    el("ovDur").addEventListener("change", (e) => { itemObj.duration = Math.max(0.2, Number(e.target.value) || 2.5); hooks.renderTimelineOnly(); applyMonitorVisualFX(); scheduleSave(); });
    el("ovPos").addEventListener("change", (e) => { itemObj.position = e.target.value; applyMonitorVisualFX(); scheduleSave(); });
    el("ovSize").addEventListener("change", (e) => { itemObj.fontSize = Number(e.target.value) || 58; applyMonitorVisualFX(); scheduleSave(); });
    el("delOvBtn").addEventListener("click", hooks.removeSelected);
    return;
  }

  const seg = itemObj;
  const fx = ensureFx(seg);
  const tr = ensureTrans(seg);
  const layoutItem = computeLayout().items[state.selectedIdx];
  const maxSrc = Number(state.mediaMap[seg.source]?.duration) || 300;
  const speed = Number(seg.speed || 1);
  const zoom = Number(seg.zoom || 1);
  el("selectedBadge").textContent = `V1 #${state.selectedIdx + 1}`;

  box.innerHTML = `
    <div class="field"><label>Source File <span>${fmtTc(layoutItem?.tlStart || 0)}–${fmtTc(layoutItem?.tlEnd || 0)}</span></label><div style="font-family:var(--mono);font-size:11px;color:var(--cyan);word-break:break-all;">${escHtml(seg.source)}</div></div>
    <div class="field"><label>Label</label><input id="inpLabel" type="text" value="${escHtml(seg.label || "")}" /></div>
    <div class="row-2">
      <div class="field"><label>In (s)</label><input id="inpStart" type="number" step="0.1" min="0" max="${maxSrc}" value="${Number(seg.start || 0).toFixed(2)}" /><div class="nudge-row"><button class="btn btn-sm" id="inM">-0.1</button><button class="btn btn-sm" id="inP">+0.1</button></div></div>
      <div class="field"><label>Out (s)</label><input id="inpEnd" type="number" step="0.1" min="0.1" max="${maxSrc}" value="${Number(seg.end || 0).toFixed(2)}" /><div class="nudge-row"><button class="btn btn-sm" id="outM">-0.1</button><button class="btn btn-sm" id="outP">+0.1</button></div></div>
    </div>
    <div class="row-2">
      <div class="field"><label>Speed <span>${speed.toFixed(2)}x</span></label><input id="inpSpeed" type="range" min="0.25" max="3" step="0.05" value="${speed}" /></div>
      <div class="field"><label>Zoom <span>${zoom.toFixed(2)}x</span></label><input id="inpZoom" type="range" min="1" max="2" step="0.05" value="${zoom}" /></div>
    </div>
    <div class="row-2">
      <div class="field"><label>Transition Out</label><select id="inpTrans">${state.transitions.map((t) => `<option value="${escHtml(t.id)}" ${tr.type === t.id ? "selected" : ""}>${escHtml(t.label)}</option>`).join("")}</select></div>
      <div class="field"><label>Trans Dur (s)</label><input id="inpTransDur" type="number" step="0.1" min="0.1" max="2" value="${Number(tr.duration || 0.4).toFixed(1)}" /></div>
    </div>
    <div class="field"><label>Clip Color Grade</label><select id="inpGrade"><option value="" ${!fx.grade ? "selected" : ""}>Use Timeline Global</option>${state.presets.map((p) => `<option value="${escHtml(p.id)}" ${fx.grade === p.id ? "selected" : ""}>${escHtml(p.label)}</option>`).join("")}</select></div>
    <div class="field"><label>Effects</label><div class="toggle-grid">
      <label class="toggle-item"><input type="checkbox" id="fxVig" ${fx.vignette ? "checked" : ""}/>Vignette</label>
      <label class="toggle-item"><input type="checkbox" id="fxGrn" ${fx.grain ? "checked" : ""}/>Film Grain</label>
      <label class="toggle-item"><input type="checkbox" id="fxBw" ${fx.bw ? "checked" : ""}/>B&amp;W</label>
      <label class="toggle-item"><input type="checkbox" id="fxFlip" ${fx.flipH ? "checked" : ""}/>Flip H</label>
    </div></div>
    <div class="field"><label>Soft Blur <span>${Number(fx.blur || 0).toFixed(0)}px</span></label><input id="inpBlur" type="range" min="0" max="12" step="1" value="${Number(fx.blur || 0)}" /></div>
    <div class="field"><label>AI Direction Note</label><textarea id="inpNote" placeholder="e.g. Zoom in on the sign here…">${escHtml(seg.note || "")}</textarea></div>
    <div style="display:flex;gap:5px;">
      <button id="jumpToClipBtn" class="btn btn-sm" style="flex:1;">Jump</button>
      <button id="dupClipBtn" class="btn btn-sm">Duplicate</button>
      <button id="delClipInspBtn" class="btn btn-sm btn-danger">Remove</button>
    </div>`;

  const setEdge = (k, v) => {
    pushUndo();
    const n = Number(v);
    if (Number.isNaN(n)) return;
    if (k === "start") seg.start = Math.round(Math.max(0, Math.min(seg.end - 0.1, n)) * 100) / 100;
    else seg.end = Math.round(Math.max(seg.start + 0.1, Math.min(maxSrc, n)) * 100) / 100;
    hooks.refreshSelection();
    syncMonitorToPlayhead(true);
    scheduleSave();
  };
  el("inpLabel").addEventListener("change", (e) => { pushUndo(); seg.label = e.target.value; hooks.renderTimelineOnly(); scheduleSave(); });
  el("inpStart").addEventListener("change", (e) => setEdge("start", e.target.value));
  el("inpEnd").addEventListener("change", (e) => setEdge("end", e.target.value));
  el("inM").addEventListener("click", () => setEdge("start", (Number(seg.start) || 0) - 0.1));
  el("inP").addEventListener("click", () => setEdge("start", (Number(seg.start) || 0) + 0.1));
  el("outM").addEventListener("click", () => setEdge("end", (Number(seg.end) || 0) - 0.1));
  el("outP").addEventListener("click", () => setEdge("end", (Number(seg.end) || 0) + 0.1));
  el("inpSpeed").addEventListener("input", (e) => { seg.speed = Number(e.target.value) || 1; el("videoA").playbackRate = seg.speed; hooks.refreshSelection(); scheduleSave(); });
  el("inpZoom").addEventListener("input", (e) => { seg.zoom = Number(e.target.value) || 1; applyMonitorVisualFX(); hooks.refreshSelection(); scheduleSave(); });
  el("inpTrans").addEventListener("change", (e) => { pushUndo(); tr.type = e.target.value; hooks.refreshAll(); scheduleSave(); });
  el("inpTransDur").addEventListener("change", (e) => { pushUndo(); tr.duration = Math.max(0.1, Math.min(2, Number(e.target.value) || 0.4)); hooks.renderTimelineOnly(); scheduleSave(); });
  el("inpGrade").addEventListener("change", (e) => { pushUndo(); fx.grade = e.target.value; applyMonitorVisualFX(); hooks.renderTimelineOnly(); scheduleSave(); });
  ["fxVig", "fxGrn", "fxBw", "fxFlip"].forEach((id, i) => {
    const key = ["vignette", "grain", "bw", "flipH"][i];
    el(id).addEventListener("change", (e) => { pushUndo(); fx[key] = e.target.checked; applyMonitorVisualFX(); hooks.renderTimelineOnly(); scheduleSave(); });
  });
  el("inpBlur").addEventListener("input", (e) => { fx.blur = Number(e.target.value) || 0; applyMonitorVisualFX(); hooks.renderTimelineOnly(); scheduleSave(); });
  el("inpNote").addEventListener("input", (e) => { seg.note = e.target.value; hooks.renderTimelineOnly(); scheduleSave(); });
  el("jumpToClipBtn").addEventListener("click", () => { exitSourcePreview(hooks.renderLeft); seekTo(layoutItem.tlStart); });
  el("dupClipBtn").addEventListener("click", () => { pushUndo(); list.splice(state.selectedIdx + 1, 0, JSON.parse(JSON.stringify(seg))); state.selectedIdx += 1; hooks.refreshSelection(); scheduleSave(); });
  el("delClipInspBtn").addEventListener("click", hooks.removeSelected);
}

export function renderMarkers(onTimelineChange) {
  const list = el("markersList");
  const markers = state.timeline?.markers || [];
  list.innerHTML = "";
  if (!markers.length) {
    list.innerHTML = `<div style="font-size:11px;color:var(--dim);">No markers pinned yet.</div>`;
    return;
  }
  markers.map((mk, idx) => ({ mk, idx })).sort((a, b) => (a.mk.time || 0) - (b.mk.time || 0)).forEach(({ mk, idx }) => {
    const div = document.createElement("div");
    div.className = "marker-item";
    div.innerHTML = `<div><div class="marker-tc">${fmtTc(mk.time)}</div><div class="marker-text">${escHtml(mk.text)}</div></div><button class="btn btn-sm">×</button>`;
    div.addEventListener("click", () => seekTo(Number(mk.time) || 0));
    div.querySelector("button").addEventListener("click", (e) => {
      e.stopPropagation(); pushUndo(); state.timeline.markers.splice(idx, 1); renderMarkers(onTimelineChange); onTimelineChange(); scheduleSave();
    });
    list.appendChild(div);
  });
}

export function renderPairPanel() {
  const pendingCount = state.tasks.filter((t) => t.status !== "done").length;
  el("taskBadge").textContent = pendingCount ? `(${pendingCount})` : "";
  const ctxHint = el("pairContextHint");
  if (ctxHint) {
    const selSeg = state.selectedTrack === "v1" ? state.timeline?.ranges?.[state.selectedIdx] : null;
    ctxHint.textContent = selSeg ? `@${fmtTc(state.playhead)} • #${state.selectedIdx + 1}` : `@${fmtTc(state.playhead)}`;
  }

  const pill = el("aiStatusPill");
  const isWorking = state.activity.status === "working";
  pill.className = "pill " + (isWorking ? "working" : "live");
  pill.innerHTML = `<span class="dot"></span>${isWorking ? "WORKING" : "IDLE"}`;
  el("aiCurrentTask").textContent = state.activity.currentTask || (isWorking ? "Editing timeline…" : "Ready for your next voice or text direction.");

  const mList = el("pairMessagesList");
  if (mList) {
    mList.innerHTML = state.messages.length ? "" : `<div style="font-size:11px;color:var(--dim);">Type detailed edit notes above anytime — I can read them silently and reply right here.</div>`;
    state.messages.slice(-20).forEach((m) => {
      const div = document.createElement("div");
      div.className = `pair-msg ${m.sender === "ai" ? "ai" : "user"}`;
      div.innerHTML = `<div class="pair-msg-head"><span class="${m.sender === "ai" ? "log-actor-ai" : "log-actor-user"}">${m.sender === "ai" ? "AI EDITOR" : "YOU"}</span><span>${escHtml(m.ts || "")}</span></div><div>${escHtml(m.text)}</div>${m.context ? `<div class="pair-msg-ctx">${escHtml(m.context)}</div>` : ""}`;
      mList.appendChild(div);
    });
    mList.scrollTop = mList.scrollHeight;
  }

  const tList = el("tasksList");
  tList.innerHTML = state.tasks.length ? "" : `<div style="font-size:11px;color:var(--dim);">No assigned tasks yet.</div>`;
  state.tasks.forEach((tk, idx) => {
    const div = document.createElement("div");
    div.className = `task-item ${tk.status || "pending"}`;
    div.innerHTML = `<div style="flex:1;min-width:0;"><div class="task-text">${escHtml(tk.text)}</div><div class="task-meta">${escHtml((tk.status || "pending").toUpperCase())}${tk.createdAt ? ` • ${escHtml(tk.createdAt)}` : ""}</div></div><div style="display:flex;gap:3px;"><button class="btn btn-sm toggle-done">${tk.status === "done" ? "↺" : "✓"}</button><button class="btn btn-sm del-task">×</button></div>`;
    div.querySelector(".toggle-done").addEventListener("click", () => { tk.status = tk.status === "done" ? "pending" : "done"; renderPairPanel(); saveTasks(`Marked task ${tk.status}: ${tk.text}`); });
    div.querySelector(".del-task").addEventListener("click", () => { state.tasks.splice(idx, 1); renderPairPanel(); saveTasks(); });
    tList.appendChild(div);
  });

  const logBox = el("activityLog");
  logBox.innerHTML = (state.activity.entries || []).length ? "" : `<div style="font-size:11px;color:var(--dim);">Live AI &amp; user edits will stream here in real time.</div>`;
  (state.activity.entries || []).slice(0, 30).forEach((en) => {
    const div = document.createElement("div");
    div.className = "log-item";
    div.innerHTML = `<div class="log-head"><span class="${en.actor === "ai" ? "log-actor-ai" : "log-actor-user"}">${en.actor === "ai" ? "AI EDITOR" : "YOU"}</span><span>${escHtml(en.ts || "")}</span></div><div>${escHtml(en.message)}</div>`;
    logBox.appendChild(div);
  });
}
