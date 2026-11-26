/* Larry 2.0 control station client. No build step, no external libraries. */
"use strict";

const $ = (id) => document.getElementById(id);
const CLS_COL = {
  tab_red: "#e0533f", tab_blue: "#4f93e6", tab_yellow: "#e8cf3a", tab_green: "#6dbb4a",
  switch: "#b9bfb3", button: "#d08a78", clue_card: "#e2a73b",
};
const C = { olive: "#8b9b4c", oliveHi: "#b2c665", amber: "#e2a73b", cyan: "#52c4d0", red: "#e0533f",
            dim: "#7b8476", faint: "#4b5248", line: "#252a24", line2: "#323830", text: "#cfd5c9" };

let ws = null, tel = null, staticInfo = null, model = null;
let rtt = null, lastPong = 0, logFilter = "all", evalSplit = "test";
const vHist = [];
const events = [];

// ------------------------------------------------------------------ websocket
function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onopen = () => {
    localEvent("info", "LINK", "connected to control station");
    // the MJPEG stream dies silently when Larry restarts: reopen it on every (re)connect
    $("cam-img").src = "/video.mjpg?" + Date.now();
  };
  ws.onclose = () => { ws = null; setLink(false); setTimeout(connect, 1000); };
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.type === "telemetry") { tel = msg.data; render(); }
    else if (msg.type === "events") { msg.events.forEach(addEvent); }
    else if (msg.type === "pong") { rtt = performance.now() - msg.t; lastPong = performance.now(); }
    else if (msg.type === "ack" && !msg.ok) { localEvent("warn", "OPERATOR", `${msg.cmd} refused${msg.error ? ": " + msg.error : ""}`); }
  };
}
function send(cmd, extra = {}) {
  if (!ws || ws.readyState !== 1) { localEvent("warn", "LINK", `not connected - '${cmd}' not sent`); return; }
  ws.send(JSON.stringify({ cmd, ...extra }));
}
setInterval(() => { if (ws && ws.readyState === 1) ws.send(JSON.stringify({ cmd: "ping", t: performance.now() })); }, 250);

function setLink(ok) {
  $("tb-link").innerHTML = ok
    ? `<i class="dot ok"></i>${rtt == null ? "—" : rtt.toFixed(0) + " ms"}`
    : `<i class="dot bad"></i>OFFLINE`;
}

// ------------------------------------------------------------------ helpers
const fmtHMS = (s) => { s = Math.floor(s); return [s / 3600, (s % 3600) / 60, s % 60].map((v) => String(Math.floor(v)).padStart(2, "0")).join(":"); };
const pct = (v) => (v == null ? "—" : (v * 100).toFixed(1) + "%");
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function setDisabled(id, v) { const el = $(id); if (el) el.disabled = !!v; }

const spoken = new Set();
function speak(e) {
  if (e.source !== "LARRY" || !$("voice-on").checked || !("speechSynthesis" in window)) return;
  if (spoken.has(e.seq) || Date.now() / 1000 - e.t > 15) return;   // don't replay old events on reload
  spoken.add(e.seq);
  const u = new SpeechSynthesisUtterance(e.message);
  u.rate = 1.0; u.pitch = 0.9;
  speechSynthesis.speak(u);
}
function addEvent(e) {
  speak(e);
  events.push(e);
  if (events.length > 400) events.shift();
  appendLogRow(e);
  if (e.source === "TRIAL") loadTrials();
}
function localEvent(level, source, message) { addEvent({ t: Date.now() / 1000, level, source, message }); }
function appendLogRow(e) {
  if (logFilter === "warn" && !(e.level === "warn" || e.level === "alert")) return;
  const log = $("log");
  const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 30;
  const d = new Date(e.t * 1000);
  const row = document.createElement("div");
  row.className = `row ${e.level}`;
  row.innerHTML = `<span class="t">${d.toTimeString().slice(0, 8)}</span><span class="src">${esc(e.source)}</span><span class="msg">${esc(e.message)}</span>`;
  log.appendChild(row);
  while (log.children.length > 300) log.removeChild(log.firstChild);
  if (atBottom) log.scrollTop = log.scrollHeight;
}
function redrawLog() { $("log").innerHTML = ""; events.forEach(appendLogRow); }

// ------------------------------------------------------------------ render
function render() {
  if (!tel) return;
  const s = tel.safety, m = tel.mission, a = tel.arm, v = tel.vision;
  const sim = tel.platform === "sim", simCam = v.source === "sim";

  // top bar
  $("tb-uptime").textContent = fmtHMS(tel.uptime_s);
  setLink(performance.now() - lastPong < 1500);
  $("tb-arm").innerHTML = sim ? `<span class="tag sim">SIM ARM</span>` : `<span class="tag olive">xARM USB</span>`;
  $("tb-cam").innerHTML = simCam ? `<span class="tag sim">SIM CAMERA</span>` : `<span class="tag olive">WEBCAM</span>`;
  $("tb-det").innerHTML = `<span class="tag ${v.detector === "yolo" ? "cyan" : ""}">${esc(v.detector.toUpperCase())}</span>`;
  const pill = $("tb-state");
  pill.className = `state-pill ${s.state}`;
  pill.textContent = s.state.replace("_", " ");

  // banner
  const simParts = [];
  if (sim) simParts.push("arm motion, joint temperatures and battery are simulated");
  if (simCam) simParts.push("camera images are rendered synthetically (inert mock training device)");
  $("sim-banner").hidden = simParts.length === 0;
  $("sim-banner-text").textContent = simParts.length ? simParts.join("; ") + ". Results from this mode are labelled SIM and are not hardware measurements." : "";
  document.querySelectorAll(".sim-only").forEach((el) => (el.hidden = !sim));

  renderSupervision(s, m);
  renderTrial(tel.trial, sim);
  renderCamera(v, m, s);
  renderDetections(v, m);
  renderArm(a, s, m);
  renderPower(a.power);
  renderDiag(tel, s);
  drawMap();
}

function renderSupervision(s, m) {
  const busy = ["EXECUTING", "PAUSED"].includes(m.phase) || !!tel.trial;
  document.querySelectorAll("#mode-seg button").forEach((b) => {
    b.classList.toggle("on", b.dataset.mode === tel.mode);
    b.disabled = busy;
  });
  const st = $("sv-state");
  st.textContent = s.state.replace("_", " ");
  st.className = s.state === "NOMINAL" ? "c-ok" : s.state === "SAFE_HOLD" ? "c-warn" : "c-bad";
  const ph = $("sv-phase");
  ph.textContent = m.phase.replaceAll("_", " ");
  ph.className = { EXECUTING: "c-cyan", AWAITING_APPROVAL: "c-warn", PAUSED: "c-warn", COMPLETE: "c-ok", REJECTED: "c-bad", ABORTED: "c-warn" }[m.phase] || "";
  $("sv-reason").textContent = s.reason || m.reject_reason || (s.link_ok ? "—" : "operator link not established");
  if (m.rehearsal_offset_cm > 0 && !s.reason && !m.reject_reason)
    $("sv-reason").innerHTML = `<span class="c-warn">REHEARSAL MODE: all moves lifted +${m.rehearsal_offset_cm} cm (arm acts in mid-air)</span>`;

  const tc = $("sv-target");
  if (m.target) {
    tc.innerHTML = `<div class="tc-cls">${esc(m.target.cls.toUpperCase())}</div>
      <div class="mono small dim">TRACK #${m.target.track ?? "—"} · TABLE (${m.target.xy_cm[0]}, ${m.target.xy_cm[1]}) cm · ${m.steps.length} STEPS</div>`;
  } else {
    tc.innerHTML = `<div class="dim small">${tel.mode === "assisted" ? "NO TARGET SELECTED — click a confirmed detection in the camera view" : "MANUAL MODE — jog joints from the Manipulator panel"}</div>`;
  }
  const awaiting = (m.phase === "AWAITING_APPROVAL" || (tel.auto && tel.auto.phase === "AWAITING_APPROVAL")) && s.approval_pending;
  $("sv-approve").hidden = !awaiting;
  if (awaiting) {
    const left = Math.max(0, s.approval_ttl_s - (s.approval_age_s || 0));
    $("sv-ttl").textContent = `EXPIRES ${left.toFixed(1)} s`;
    $("sv-ttl-bar").style.width = `${(left / s.approval_ttl_s) * 100}%`;
  }
  const ol = $("sv-steps");
  const html = m.steps.map((st, i) => {
    const cls = m.phase === "COMPLETE" || i < m.step_idx ? "done" : (i === m.step_idx && ["EXECUTING", "PAUSED"].includes(m.phase) ? "active" : "");
    return `<li class="${cls}">${esc(st.name)}<span class="ms">${(st.ms / 1000).toFixed(1)}s</span></li>`;
  }).join("");
  if (ol.dataset.h !== html) { ol.innerHTML = html; ol.dataset.h = html; }

  const armCam = tel.vision.mount === "arm";
  $("scan-row").hidden = !armCam;
  if (armCam) {
    const at = tel.vision.at_scan_pose;
    $("scan-state").innerHTML = at ? '<span class="c-ok">AT SCAN POSE · camera mapping valid</span>'
                                   : '<span class="c-warn">NOT AT SCAN POSE · selection disabled</span>';
    setDisabled("btn-scan", s.state !== "NOMINAL" || ["EXECUTING", "PAUSED"].includes(m.phase));
  }
  renderDecision(s, m);
  setDisabled("btn-resume", s.state !== "SAFE_HOLD");
  setDisabled("btn-abort", !["EXECUTING", "PAUSED", "AWAITING_APPROVAL"].includes(m.phase));
  setDisabled("btn-reset-task", !["COMPLETE", "ABORTED", "REJECTED"].includes(m.phase));
  setDisabled("btn-reset-estop", s.state !== "ESTOP");
}

const WIRE_CSS = { red: "#e0533f", blue: "#4f93e6", yellow: "#e8cf3a", green: "#6dbb4a", white: "#e6e6e6" };
function renderDecision(s, m) {
  const a = tel.auto || { phase: "IDLE" };
  const autoBusy = !["IDLE", "DONE", "FAILED", "ABORTED"].includes(a.phase);
  setDisabled("btn-find", autoBusy || s.state !== "NOMINAL" || ["EXECUTING", "PAUSED", "AWAITING_APPROVAL"].includes(m.phase));
  if (a.phase !== "IDLE") {
    const box = $("decision");
    const cls = a.phase === "FAILED" || a.phase === "ABORTED" ? "warn" : "ok";
    const tgt = a.target ? ` · target <b style="color:${WIRE_CSS[a.target.colour] || "#fff"}">${esc(a.target.colour.toUpperCase())} WIRE</b>` +
      (a.target.size ? ` · size ${a.target.size}px · off-centre ${a.target.err_px ?? "—"}px` : "") : "";
    const html = `<b class="${cls === "warn" ? "c-warn" : "c-cyan"}">${esc(a.phase.replace("_", " "))}</b>${tgt}<br><span class="small">${esc(a.message)}</span>` +
      (a.phase === "AWAITING_APPROVAL" ? `<br><b class="c-warn">Press APPROVE PLAN to let Larry touch it.</b>` : "");
    box.className = `decision ${cls}`;
    if (box.dataset.h !== html) { box.innerHTML = html; box.dataset.h = html; }
    if (autoBusy) { setDisabled("btn-defuse", true); return; }
  }
  const d = tel.decision || { stage: "idle" };
  const busy = ["looking", "awaiting_approval", "executing"].includes(d.stage) || ["EXECUTING", "PAUSED"].includes(m.phase);
  setDisabled("btn-defuse", busy || s.state !== "NOMINAL");
  const box = $("decision");
  let html, cls = "";
  const wire = (w) => `<span class="big-wire" style="color:${WIRE_CSS[w] || "#fff"}">${esc(String(w).toUpperCase())} WIRE</span>`;
  switch (d.stage) {
    case "looking": html = `<b class="c-cyan">LARRY IS LOOKING…</b> reading the clue card`; break;
    case "no_clue": cls = "warn"; html = `<b class="c-warn">NO CLUE CARD SEEN</b><br>Put the card inside the amber CLUE CARD ZONE box on the camera, then press DEFUSE.`; break;
    case "not_taught": cls = "warn"; html = `<b>DECISION:</b> ${wire(d.wire)} (clue card: ${esc(d.clue)})<br><span class="c-warn">Not taught yet: teach ABOVE + GRASP for this wire.</span>`; break;
    case "awaiting_approval": cls = "ok"; html = `<b>LARRY DECIDES:</b> ${wire(d.wire)}<br><span class="small">${esc(d.reason)}${d.camera_sees_wire ? " · wire seen by camera" : ""}</span><br><b class="c-warn">Press APPROVE PLAN to defuse.</b>`; break;
    case "executing": cls = "ok"; html = `<b class="c-cyan">DEFUSING:</b> pulling the ${wire(d.wire)}`; break;
    case "done": cls = "ok"; html = `<b class="c-ok">DEVICE MADE SAFE</b> (training) · ${wire(d.wire)} pulled`; break;
    case "aborted": case "cancelled": case "failed": cls = "warn"; html = `<b class="c-warn">${esc(d.stage.toUpperCase())}</b> ${esc(d.said || "")}`; break;
    default: html = `<span class="dim small">Press DEFUSE: Larry reads the clue card, picks the wire and asks for approval.</span>`;
  }
  box.className = `decision ${cls}`;
  if (box.dataset.h !== html) { box.innerHTML = html; box.dataset.h = html; }
}

function renderTrial(t, sim) {
  $("trial-plat").textContent = sim ? "SIM PLATFORM" : "HARDWARE";
  $("trial-plat").className = `tag ${sim ? "sim" : "olive"}`;
  $("tr-id").textContent = t ? `#${t.trial_id} ${t.mode.toUpperCase()}` : "—";
  $("tr-elapsed").textContent = t ? `${t.elapsed_s.toFixed(1)} s` : "00.0 s";
  $("tr-inputs").textContent = t ? t.operator_inputs : "0";
  setDisabled("btn-trial-start", !!t || tel.safety.state !== "NOMINAL");
  setDisabled("btn-new-scene", !!t || !tel.sim || ["EXECUTING", "PAUSED"].includes(tel.mission.phase));
  document.querySelectorAll("#trial-end-row button").forEach((b) => (b.disabled = !t));
}

// ------------------------------------------------------------------ camera overlay
const cam = { canvas: $("cam-overlay"), scale: 1, w: 640, h: 480 };
function renderCamera(v, m, s) {
  const [fw, fh] = staticInfo ? staticInfo.frame : [640, 480];
  cam.w = fw; cam.h = fh;
  $("cam-tag").textContent = (v.source === "sim" ? "SIMULATED RENDER" : "WEBCAM") + (v.mount === "arm" ? " · ARM-MOUNTED" : " · OVERHEAD");
  $("cam-tag").className = `tag ${v.source === "sim" ? "sim" : "olive"}`;
  $("cam-meta").textContent = `${fw}×${fh} · ${v.fps.toFixed(1)} FPS · FRAME ${v.frame_seq}`;
  const conf = v.tracks.filter((t) => t.confirmed).length;
  $("hud-tl").innerHTML = `${v.source === "sim" ? "SIM RENDER" : "CAM 0"} · ${v.fps.toFixed(1)} FPS<br>DET ${esc(v.detector)} · ${v.det_ms.toFixed(1)} ms`;
  $("hud-tr").innerHTML = `TRACKS ${v.tracks.length} · CONFIRMED ${conf}<br>MODE ${tel.mode.toUpperCase()}`;
  const tip = tel.arm.tip_cm;
  $("hud-bl").innerHTML = tip ? `TOOL X ${tip[0].toFixed(1)} Y ${tip[1].toFixed(1)} Z ${tip[2].toFixed(1)} cm<br>GRIP ${tel.arm.gripper_closed ? "CLOSED" : "OPEN"}` : "TOOL —";
  $("hud-br").innerHTML = tel.sim ? `SCENE ${tel.sim.seed}<br>PROP ${tel.sim.outcome ? tel.sim.outcome.toUpperCase().replace("_", " ") : "ARMED (INERT)"}` : "";
  const al = $("cam-alert");
  al.hidden = s.state === "NOMINAL";
  al.className = `cam-alert ${s.state}`;
  al.textContent = s.state === "ESTOP" ? "EMERGENCY STOP" : "SAFE HOLD · GRIP KEPT";

  const cv = cam.canvas, dpr = window.devicePixelRatio || 1;
  const cw = cv.clientWidth, ch = cv.clientHeight;
  if (cv.width !== Math.round(cw * dpr)) { cv.width = Math.round(cw * dpr); cv.height = Math.round(ch * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, cw, ch);
  const sx = cw / fw, sy = ch / fh;
  cam.scale = sx;
  // centre reticle
  ctx.strokeStyle = "rgba(82,196,208,.25)"; ctx.lineWidth = 1;
  ctx.beginPath(); ctx.moveTo(cw / 2 - 14, ch / 2); ctx.lineTo(cw / 2 + 14, ch / 2); ctx.moveTo(cw / 2, ch / 2 - 14); ctx.lineTo(cw / 2, ch / 2 + 14); ctx.stroke();

  // clue card zone (where Larry reads the clue)
  if (tel.defuse) {
    const [zx1, zy1, zx2, zy2] = tel.defuse.clue_zone;
    const card = tel.decision && tel.decision.clue;
    ctx.setLineDash([6, 4]); ctx.lineWidth = 1.5;
    ctx.strokeStyle = card ? (WIRE_CSS[card] || C.amber) : C.amber;
    ctx.strokeRect(zx1 * cw, zy1 * ch, (zx2 - zx1) * cw, (zy2 - zy1) * ch);
    ctx.setLineDash([]);
    ctx.fillStyle = "rgba(6,8,7,.75)"; ctx.fillRect(zx1 * cw, zy2 * ch + 2, 118, 14);
    ctx.fillStyle = C.amber; ctx.font = "600 10px Bahnschrift, Segoe UI, sans-serif";
    ctx.fillText(card ? `CLUE CARD: ${card.toUpperCase()}` : "CLUE CARD ZONE", zx1 * cw + 4, zy2 * ch + 12.5);
  }
  const selId = m.target ? m.target.track : null;
  const sugId = v.suggestion ? v.suggestion.track_id : null;
  ctx.font = "600 10.5px Bahnschrift, Segoe UI, sans-serif";
  // While Larry is working on his own, show ONLY the wire he chose
  const auto = tel.auto || { phase: "IDLE" };
  const autoOn = auto.target && !["IDLE", "SEARCHING"].includes(auto.phase);
  if (autoOn) {
    const [px, py] = auto.target.px;
    const X = px * sx, Y = py * sy, r = Math.max(26, (auto.target.size || 40) * sx * 0.7);
    const col = WIRE_CSS[auto.target.colour] || C.amber;
    ctx.strokeStyle = C.red; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(X, Y, r, 0, Math.PI * 2); ctx.stroke();
    ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.moveTo(X - r - 14, Y); ctx.lineTo(X - r + 8, Y); ctx.moveTo(X + r - 8, Y); ctx.lineTo(X + r + 14, Y);
    ctx.moveTo(X, Y - r - 14); ctx.lineTo(X, Y - r + 8); ctx.moveTo(X, Y + r - 8); ctx.lineTo(X, Y + r + 14); ctx.stroke();
    const label = `TRIGGER WIRE (${auto.target.colour.toUpperCase()}) · REMOVE`;
    ctx.font = "800 13px Bahnschrift, Segoe UI, sans-serif";
    const tw = ctx.measureText(label).width + 14;
    const LX = Math.min(Math.max(4, X - tw / 2), cw - tw - 4), LY = Math.max(22, Y - r - 18);
    ctx.fillStyle = "rgba(120,20,10,.88)"; ctx.fillRect(LX, LY - 16, tw, 22);
    ctx.fillStyle = "#fff"; ctx.fillText(label, LX + 7, LY);
    ctx.fillStyle = col; ctx.fillRect(LX, LY + 6, tw, 3);
    if (auto.finger_px) {           // where the fingertips are: the aim point
      const [fx, fy] = auto.finger_px;
      ctx.strokeStyle = C.cyan; ctx.lineWidth = 1.5; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.arc(fx * sx, fy * sy, 10, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = C.cyan; ctx.font = "10px Cascadia Mono, Consolas, monospace"; ctx.fillText("FINGERTIPS", fx * sx + 13, fy * sy + 4);
    }
  }
  for (const t of (autoOn ? [] : v.tracks)) {
    const [x1, y1, x2, y2] = t.box;
    const X = x1 * sx, Y = y1 * sy, W = (x2 - x1) * sx, H = (y2 - y1) * sy;
    let col = t.confirmed ? C.oliveHi : C.faint, lw = 1.5;
    if (t.id === sugId) { col = C.amber; lw = 2; }
    if (t.id === selId) { col = C.cyan; lw = 2.5; }
    ctx.strokeStyle = col; ctx.lineWidth = lw;
    ctx.setLineDash(t.confirmed ? [] : [4, 3]);
    const k = Math.min(10, W / 3, H / 3);
    ctx.beginPath();
    [[X, Y, 1, 1], [X + W, Y, -1, 1], [X, Y + H, 1, -1], [X + W, Y + H, -1, -1]].forEach(([px, py, dx, dy]) => {
      ctx.moveTo(px + dx * k, py); ctx.lineTo(px, py); ctx.lineTo(px, py + dy * k);
    });
    ctx.stroke();
    ctx.setLineDash([]);
    if (t.confirmed) {
      ctx.strokeStyle = col + "55"; ctx.lineWidth = 1; ctx.strokeRect(X, Y, W, H);
    }
    const label = `${t.cls.replace("tab_", "")} ${(t.conf * 100).toFixed(0)}%`;
    const tw = ctx.measureText(label).width + 8;
    ctx.fillStyle = "rgba(6,8,7,.82)"; ctx.fillRect(X, Y - 15, tw, 14);
    ctx.fillStyle = col; ctx.fillRect(X, Y - 15, 2, 14);
    ctx.fillStyle = t.confirmed ? C.text : C.dim; ctx.fillText(label, X + 5, Y - 4.5);
    if (t.id === selId) {
      const cx = t.centre[0] * sx, cy = t.centre[1] * sy;
      ctx.strokeStyle = C.cyan; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(cx, cy, Math.max(W, H) * 0.85, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(cx - 26, cy); ctx.lineTo(cx - 8, cy); ctx.moveTo(cx + 8, cy); ctx.lineTo(cx + 26, cy);
      ctx.moveTo(cx, cy - 26); ctx.lineTo(cx, cy - 8); ctx.moveTo(cx, cy + 8); ctx.lineTo(cx, cy + 26); ctx.stroke();
    }
  }
  if (tel.sim && tel.sim.tip_px) {
    const [u, w] = tel.sim.tip_px;
    const X = u * sx, Y = w * sy;
    ctx.strokeStyle = C.cyan; ctx.lineWidth = 1; ctx.setLineDash([2, 3]);
    ctx.beginPath(); ctx.arc(X, Y, 7, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = C.cyan; ctx.font = "10px Cascadia Mono, Consolas, monospace";
    if (tip) ctx.fillText(`TOOL z${tip[2].toFixed(1)}`, X + 10, Y + 3);
  }
}

cam.canvas.addEventListener("click", (ev) => {
  if (!tel) return;
  if (tel.mode !== "assisted") { localEvent("warn", "OPERATOR", "switch to ASSISTED mode to select targets"); return; }
  const r = cam.canvas.getBoundingClientRect();
  const x = (ev.clientX - r.left) / (r.width / cam.w), y = (ev.clientY - r.top) / (r.height / cam.h);
  let best = null, bestD = 1e9;
  for (const t of tel.vision.tracks) {
    const [x1, y1, x2, y2] = t.box;
    const inside = x >= x1 - 6 && x <= x2 + 6 && y >= y1 - 6 && y <= y2 + 6;
    const d = Math.hypot(t.centre[0] - x, t.centre[1] - y);
    if ((inside || d < 30) && d < bestD) { best = t; bestD = d; }
  }
  if (!best) return;
  if (!best.confirmed) { localEvent("warn", "VISION", `#${best.id} ${best.cls} not confirmed yet`); return; }
  send("select", { track_id: best.id });
});

// ------------------------------------------------------------------ detections
function renderDetections(v, m) {
  const sel = m.target ? m.target.track : null;
  const rows = [...v.tracks].sort((a, b) => b.conf - a.conf);
  $("det-empty").hidden = rows.length > 0;
  const html = rows.map((t) => `
    <tr class="${t.confirmed && tel.mode === "assisted" ? "clickable" : ""} ${t.id === sel ? "sel" : ""}" data-id="${t.id}" data-ok="${t.confirmed}">
      <td>#${t.id}</td>
      <td><span class="cls-chip"><i style="background:${CLS_COL[t.cls] || "#888"}"></i>${esc(t.cls)}</span>${t.confirmed ? "" : ' <span class="dim">(tent.)</span>'}</td>
      <td><span class="confbar"><span class="track"><i style="width:${(t.conf * 100).toFixed(0)}%;background:${t.conf > 0.7 ? C.olive : t.conf > 0.5 ? C.amber : C.red}"></i></span>${(t.conf * 100).toFixed(0)}%</span></td>
      <td>${t.xy_cm[0].toFixed(1)}, ${t.xy_cm[1].toFixed(1)}</td>
      <td class="${t.reachable ? "c-ok" : "c-bad"}">${t.cls === "clue_card" ? "—" : t.reachable ? "OK" : "OUT"}</td>
    </tr>`).join("");
  const tb = $("det-table").querySelector("tbody");
  if (tb.dataset.h !== html) { tb.innerHTML = html; tb.dataset.h = html; }
  const sg = $("det-suggest");
  if (v.suggestion) {
    sg.className = "suggest on";
    sg.innerHTML = `CLUE CARD → <b>${esc(v.suggestion.colour.toUpperCase())} WIRE</b> ${v.suggestion.track_id ? `· track #${v.suggestion.track_id}` : ""}<div class="small dim">Rule-based suggestion only. The operator decides and approves.</div>`;
  } else {
    sg.className = "suggest";
    sg.innerHTML = `<span class="dim small">No clue card read${v.clue_colour === null ? "" : ""}</span>`;
  }
  const seg = $("det-seg");
  const DET_LABEL = { hsv: "HSV BASELINE", wires: "WIRE ENDS", yolo: "YOLO" };
  const segHtml = v.detectors.map((d) => `<button data-det="${d}" class="${d === v.detector ? "on" : ""}">${DET_LABEL[d] || d.toUpperCase()}</button>`).join("");
  if (seg.dataset.h !== segHtml) { seg.innerHTML = segHtml; seg.dataset.h = segHtml; }
}
$("det-table").addEventListener("click", (ev) => {
  const tr = ev.target.closest("tr[data-id]");
  if (tr && tr.dataset.ok === "true" && tel && tel.mode === "assisted") send("select", { track_id: Number(tr.dataset.id) });
});
$("det-seg").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-det]");
  if (b) send("set_detector", { name: b.dataset.det });
});

// ------------------------------------------------------------------ arm
function buildServos(servos) {
  const list = $("servo-list");
  list.innerHTML = Object.entries(servos).map(([id, s]) => `
    <div class="servo" data-sid="${id}">
      <span class="sid">S${id}</span>
      <span class="nm">${esc(s.name.replace("_", " "))}</span>
      <div class="rail"><div class="lim" style="left:${s.min / 10}%;width:${(s.max - s.min) / 10}%"></div><div class="tgt"></div><div class="pos"></div></div>
      <span class="val pos-v">—</span>
      <span class="val tmp-v dim">—</span>
      <span class="jog"><button data-d="-1" title="jog -">−</button><button data-d="1" title="jog +">+</button></span>
    </div>`).join("");
}
function renderArm(a, s, m) {
  $("arm-tag").textContent = a.kind === "sim" ? "SIMULATED" : "xARM · BUS SERVO FEEDBACK";
  $("arm-tag").className = `tag ${a.kind === "sim" ? "sim" : "olive"}`;
  $("arm-tip").textContent = a.tip_cm ? `TIP ${a.tip_cm.map((v) => v.toFixed(1)).join(" ")}` : "TIP —";
  const manualOk = tel.mode === "manual" && s.state === "NOMINAL" && !["EXECUTING", "PAUSED"].includes(m.phase);
  for (const sv of a.servos) {
    const row = document.querySelector(`.servo[data-sid="${sv.servo_id}"]`);
    if (!row) continue;
    row.querySelector(".pos").style.left = `${(sv.position ?? 0) / 10}%`;
    row.querySelector(".pos").style.display = sv.position == null ? "none" : "";
    row.querySelector(".tgt").style.left = `${sv.target / 10}%`;
    row.querySelector(".pos-v").textContent = `${sv.position ?? "—"}/${sv.target}`;
    row.querySelector(".tmp-v").innerHTML = sv.temperature_c == null ? `<span title="not reported by the xArm bus">n/a</span>`
      : `${sv.temperature_c.toFixed(0)}°C${sv.source === "sim" ? ' <span class="tag sim" style="padding:0 3px">S</span>' : ""}`;
    row.querySelectorAll(".jog button").forEach((b) => (b.disabled = !manualOk));
  }
  setDisabled("btn-grip", !manualOk);
  setDisabled("btn-home", !manualOk);
  renderTaught(manualOk, s, m);
  $("manual-hint").textContent = tel.mode === "manual" ? "Each jog / grip / home press counts as one operator input." : "Jog controls are enabled in MANUAL mode only.";
}
let jogStep = 25, teachColour = "red";
$("servo-list").addEventListener("click", (ev) => {
  const b = ev.target.closest(".jog button");
  if (!b || b.disabled) return;
  const sid = Number(b.closest(".servo").dataset.sid);
  send("jog", { servo: sid, delta: Number(b.dataset.d) * jogStep });
});
$("jog-step").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-step]");
  if (!b) return;
  jogStep = Number(b.dataset.step);
  $("jog-step").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
});
$("teach-colour").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-c]");
  if (!b) return;
  teachColour = b.dataset.c;
  $("teach-colour").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
});
$("btn-teach-above").onclick = () => send("teach_pose", { name: `above_${teachColour}` });
$("btn-teach-grasp").onclick = () => send("teach_pose", { name: `grasp_${teachColour}` });
$("btn-teach-bin").onclick = () => send("teach_pose", { name: "bin" });
$("btn-teach-grip").onclick = () => send("teach_pose", { name: "grip_closed" });
$("taught-table").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-act]");
  if (!b || b.disabled) return;
  if (b.dataset.act === "del" && !confirm(`Delete taught pose '${b.dataset.name}'?`)) return;
  send(b.dataset.act === "go" ? "goto_pose" : "delete_pose", { name: b.dataset.name });
});
$("taught-run").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-pull]");
  if (b && !b.disabled) send("run_taught", { colour: b.dataset.pull });
});

function renderTaught(manualOk, s, m) {
  const t = tel.taught || { poses: {}, ready: [] };
  const busy = ["EXECUTING", "PAUSED"].includes(m.phase);
  ["btn-teach-above", "btn-teach-grasp", "btn-teach-bin", "btn-teach-grip"].forEach((id) => setDisabled(id, busy));
  const rows = Object.entries(t.poses).sort().map(([name, p]) => {
    const sv = Object.entries(p.servos).map(([k, v]) => `${k}:${v}`).join(" ");
    return `<tr><td>${esc(name)}</td><td class="dim">${sv}</td>
      <td><button data-act="go" data-name="${esc(name)}" ${manualOk ? "" : "disabled"} title="MANUAL mode: move the arm to this pose">GO</button>
          <button data-act="del" data-name="${esc(name)}">×</button></td></tr>`;
  }).join("") || `<tr><td class="dim">No taught poses yet.</td></tr>`;
  const tb = $("taught-table").querySelector("tbody");
  if (tb.dataset.h !== rows) { tb.innerHTML = rows; tb.dataset.h = rows; }
  const canRun = tel.mode === "assisted" && s.state === "NOMINAL" && !busy && m.phase !== "AWAITING_APPROVAL";
  const verb = ((tel.defuse && tel.defuse.action) || "pull").toUpperCase();
  const runs = t.ready.map((c) => `<button class="btn pull" data-pull="${c}" ${canRun ? "" : "disabled"}>${verb} ${c.toUpperCase()} WIRE</button>`).join("")
    || `<span class="small dim">Teach ABOVE + TOUCH POINT for a wire to enable its ${verb} button.</span>`;
  const rr = $("taught-run");
  if (rr.dataset.h !== runs) { rr.innerHTML = runs; rr.dataset.h = runs; }
}

// ------------------------------------------------------------------ power & diag
function renderPower(p) {
  if (!p) return;
  const v = p.voltage;
  $("pw-volt").textContent = v == null ? "— V" : `${v.toFixed(2)} V`;
  $("pw-src").innerHTML = p.source === "sim" ? `<span class="tag sim">SIM MODEL</span> ${p.percent != null ? p.percent.toFixed(0) + "% est." : ""}`
    : `<span class="tag olive">MEASURED</span> xArm controller`;
  const f = p.percent != null ? p.percent : (v == null ? 0 : Math.max(0, Math.min(100, (v - 6.4) / 2 * 100)));
  const g = $("pw-fill");
  g.style.height = `${f}%`;
  const warn = staticInfo ? staticInfo.safety.battery_warn_v : 7.0, crit = staticInfo ? staticInfo.safety.battery_critical_v : 6.6;
  g.style.background = v == null ? C.faint : v < crit ? C.red : v < warn ? C.amber : C.olive;
  if (v != null) { vHist.push(v); if (vHist.length > 200) vHist.shift(); }
  const cv = $("pw-spark"), dpr = window.devicePixelRatio || 1;
  cv.width = cv.clientWidth * dpr; cv.height = cv.clientHeight * dpr;
  const ctx = cv.getContext("2d"); ctx.scale(dpr, dpr);
  const W = cv.clientWidth, H = cv.clientHeight;
  ctx.strokeStyle = C.line; ctx.strokeRect(0.5, 0.5, W - 1, H - 1);
  if (vHist.length > 1) {
    const lo = Math.min(...vHist, crit) - 0.05, hi = Math.max(...vHist, warn) + 0.05;
    const y = (val) => H - 2 - ((val - lo) / (hi - lo)) * (H - 4);
    ctx.setLineDash([3, 3]); ctx.strokeStyle = C.amber + "88";
    ctx.beginPath(); ctx.moveTo(0, y(warn)); ctx.lineTo(W, y(warn)); ctx.stroke();
    ctx.strokeStyle = C.red + "88"; ctx.beginPath(); ctx.moveTo(0, y(crit)); ctx.lineTo(W, y(crit)); ctx.stroke();
    ctx.setLineDash([]); ctx.strokeStyle = C.oliveHi; ctx.lineWidth = 1.3; ctx.beginPath();
    vHist.forEach((val, i) => { const X = (i / (vHist.length - 1)) * W; i ? ctx.lineTo(X, y(val)) : ctx.moveTo(X, y(val)); });
    ctx.stroke();
  }
}
function renderDiag(t, s) {
  $("dg-ctl").textContent = `${t.loop.control_hz.toFixed(1)} Hz · ${t.loop.control_ms.toFixed(1)} ms`;
  $("dg-vis").textContent = `${t.loop.vision_hz.toFixed(1)} Hz`;
  $("dg-inf").textContent = `${t.vision.det_ms.toFixed(1)} ms`;
  $("dg-rtt").textContent = rtt == null ? "—" : `${rtt.toFixed(1)} ms`;
  const hb = $("dg-hb");
  hb.textContent = s.heartbeat_age_s == null ? "—" : `${s.heartbeat_age_s.toFixed(2)} / ${s.link_timeout_s.toFixed(1)} s`;
  hb.className = `mono ${s.link_ok ? "c-ok" : "c-bad"}`;
  if (staticInfo) $("dg-cal").textContent = `${staticInfo.calibration.source}`;
}

// ------------------------------------------------------------------ workspace map
function drawMap() {
  const cv = $("map"), dpr = window.devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  if (cv.width !== Math.round(W * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
  const ctx = cv.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  if (!staticInfo || !tel) return;
  const xr = [-32, 32], yr = [-6, 40];
  const sc = Math.min(W / (xr[1] - xr[0]), (H - 10) / (yr[1] - yr[0]));
  const ox = W / 2, oy = H - 8 - (0 - yr[0]) * sc;
  const P = (x, y) => [ox + x * sc, oy - y * sc];
  // grid
  ctx.lineWidth = 1;
  for (let g = -30; g <= 40; g += 5) {
    ctx.strokeStyle = g % 10 === 0 ? "#1e231d" : "#151915";
    let [a1, b1] = P(g, yr[0]), [a2, b2] = P(g, yr[1]);
    if (g >= xr[0] && g <= xr[1]) { ctx.beginPath(); ctx.moveTo(a1, b1); ctx.lineTo(a2, b2); ctx.stroke(); }
    [a1, b1] = P(xr[0], g); [a2, b2] = P(xr[1], g);
    if (g >= yr[0]) { ctx.beginPath(); ctx.moveTo(a1, b1); ctx.lineTo(a2, b2); ctx.stroke(); }
  }
  ctx.font = "10px Cascadia Mono, Consolas, monospace";
  // camera footprint
  const cal = staticInfo.calibration.table_cm;
  ctx.fillStyle = "rgba(82,196,208,.05)"; ctx.strokeStyle = "rgba(82,196,208,.35)"; ctx.setLineDash([4, 4]);
  ctx.beginPath(); cal.forEach(([x, y], i) => { const [X, Y] = P(x, y); i ? ctx.lineTo(X, Y) : ctx.moveTo(X, Y); }); ctx.closePath(); ctx.fill(); ctx.stroke();
  ctx.setLineDash([]);
  { const [X, Y] = P(cal[0][0], cal[0][1]); ctx.fillStyle = "rgba(82,196,208,.6)"; ctx.fillText("CAMERA FOV", X + 4, Y + 12); }
  // payload rings (theoretical)
  const [bx, by] = P(0, 0);
  for (const r of staticInfo.payload) {
    if (r.reach_cm > staticInfo.reach_cm + 1) continue;
    ctx.strokeStyle = "rgba(139,155,76,.28)";
    ctx.beginPath(); ctx.arc(bx, by, r.reach_cm * sc, Math.PI, 2 * Math.PI); ctx.stroke();
    // label each ring on the baseline, alternating above/below so they don't collide
    const [lx, ly] = P(r.reach_cm, 0);
    const idx = staticInfo.payload.indexOf(r);
    ctx.fillStyle = "rgba(178,198,101,.6)";
    ctx.save(); ctx.translate(lx + 2, ly + (idx % 2 ? 12 : -4)); ctx.rotate(-Math.PI / 2.6);
    ctx.fillText(`${r.reach_cm}cm·${r.kg}kg`, 0, 0); ctx.restore();
  }
  ctx.strokeStyle = "rgba(226,167,59,.55)"; ctx.setLineDash([6, 4]);
  ctx.beginPath(); ctx.arc(bx, by, staticInfo.reach_cm * sc, Math.PI, 2 * Math.PI); ctx.stroke(); ctx.setLineDash([]);
  ctx.fillStyle = "rgba(226,167,59,.75)";
  ctx.fillText(`MAX REACH ${staticInfo.reach_cm} cm (theor.)`, bx + staticInfo.reach_cm * sc * 0.25, by - staticInfo.reach_cm * sc - 4);
  // safe bin
  const [sbx, sby] = staticInfo.workspace.safe_bin_xy_cm;
  { const [X, Y] = P(sbx, sby); ctx.strokeStyle = C.amber; ctx.strokeRect(X - 14, Y - 14, 28, 28);
    ctx.fillStyle = C.amber; ctx.fillText("SAFE BIN", X - 22, Y - 18); }
  // detections
  const sel = tel.mission.target ? tel.mission.target.track : null;
  for (const t of tel.vision.tracks) {
    const [X, Y] = P(t.xy_cm[0], t.xy_cm[1]);
    ctx.globalAlpha = t.confirmed ? 1 : 0.4;
    ctx.fillStyle = CLS_COL[t.cls] || "#999";
    ctx.beginPath(); ctx.arc(X, Y, 4.5, 0, Math.PI * 2); ctx.fill();
    if (t.id === sel) { ctx.strokeStyle = C.cyan; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(X, Y, 10, 0, Math.PI * 2); ctx.stroke(); ctx.lineWidth = 1; }
    if (!t.reachable && t.cls !== "clue_card") { ctx.strokeStyle = C.red; ctx.beginPath(); ctx.moveTo(X - 6, Y - 6); ctx.lineTo(X + 6, Y + 6); ctx.stroke(); }
    ctx.fillStyle = C.dim; ctx.fillText(`#${t.id}`, X + 7, Y - 5);
    ctx.globalAlpha = 1;
  }
  // arm (projected)
  const pts = tel.arm.joint_points_cm;
  if (pts && pts.length) {
    ctx.strokeStyle = C.oliveHi; ctx.lineWidth = 3; ctx.beginPath();
    pts.forEach(([x, y], i) => { const [X, Y] = P(x, y); i ? ctx.lineTo(X, Y) : ctx.moveTo(X, Y); }); ctx.stroke();
    ctx.lineWidth = 1; ctx.fillStyle = C.oliveHi;
    pts.forEach(([x, y]) => { const [X, Y] = P(x, y); ctx.beginPath(); ctx.arc(X, Y, 2.5, 0, Math.PI * 2); ctx.fill(); });
    const [tx, ty] = P(pts[pts.length - 1][0], pts[pts.length - 1][1]);
    ctx.fillStyle = C.cyan; ctx.beginPath(); ctx.arc(tx, ty, 4, 0, Math.PI * 2); ctx.fill();
  }
  ctx.fillStyle = C.line2; ctx.fillRect(bx - 12, by - 6, 24, 12);
  ctx.fillStyle = C.dim; ctx.fillText("BASE", bx - 12, by + 16 > H ? by - 10 : by + 16);
  // side elevation inset
  const iw = 170, ih = 110, ix = W - iw - 8, iy = 8;
  ctx.fillStyle = "rgba(8,10,8,.9)"; ctx.fillRect(ix, iy, iw, ih); ctx.strokeStyle = C.line2; ctx.strokeRect(ix + 0.5, iy + 0.5, iw - 1, ih - 1);
  ctx.fillStyle = C.dim; ctx.fillText("SIDE ELEVATION r/z", ix + 6, iy + 13);
  const es = 2.4, ex = ix + 20, ey = iy + ih - 12;
  ctx.strokeStyle = C.line2; ctx.beginPath(); ctx.moveTo(ix + 6, ey); ctx.lineTo(ix + iw - 6, ey); ctx.stroke();
  if (pts && pts.length) {
    ctx.strokeStyle = C.oliveHi; ctx.lineWidth = 2; ctx.beginPath();
    pts.forEach(([x, y, z], i) => { const X = ex + Math.hypot(x, y) * es, Y = ey - z * es; i ? ctx.lineTo(X, Y) : ctx.moveTo(X, Y); });
    ctx.stroke(); ctx.lineWidth = 1;
    const [x, y, z] = pts[pts.length - 1];
    ctx.fillStyle = C.cyan; ctx.beginPath(); ctx.arc(ex + Math.hypot(x, y) * es, ey - z * es, 3, 0, Math.PI * 2); ctx.fill();
  }
}

// ------------------------------------------------------------------ model card / eval
async function loadModel() {
  const r = await fetch("/api/model");
  model = r.ok ? await r.json() : null;
  renderModel();
}
function renderModel() {
  const body = $("model-body");
  if (!model) {
    body.innerHTML = `<div class="warnbox">No evaluation report yet. Train with <code>ml/train.py</code>, then run <code>ml/evaluate.py</code>.
      Until then the runtime uses the HSV colour baseline.</div>`;
    $("eval-body").innerHTML = `<div class="dim small">No evaluation report yet.</div>`;
    return;
  }
  const t = model.splits.test, s = model.splits.shift;
  const tr = model.training || {};
  const tc = (sp, k) => sp.tabs_only_comparison[k];
  body.innerHTML = `
    <div class="metric-row">
      <div class="metric"><span>mAP50 · TEST</span><b>${t.yolo.mAP50.toFixed(3)}</b></div>
      <div class="metric"><span>mAP50-95 · TEST</span><b>${t.yolo.mAP50_95.toFixed(3)}</b></div>
      <div class="metric"><span>mAP50 · SHIFT</span><b class="${s.yolo.mAP50 < t.yolo.mAP50 - 0.1 ? "c-warn" : ""}">${s.yolo.mAP50.toFixed(3)}</b></div>
      <div class="metric"><span>CPU LATENCY</span><b>${t.yolo.latency_ms.mean.toFixed(0)}</b><small> ms</small></div>
    </div>
    <table class="tbl compact">
      <thead><tr><th>WIRE TABS @ conf ${model.operating_conf}</th><th>PREC</th><th>RECALL</th><th>FP</th></tr></thead>
      <tbody>
        <tr><td>YOLO · test</td><td>${pct(tc(t, "yolo").precision)}</td><td>${pct(tc(t, "yolo").recall)}</td><td>${tc(t, "yolo").fp}</td></tr>
        <tr><td>HSV baseline · test</td><td>${pct(tc(t, "hsv_baseline").precision)}</td><td>${pct(tc(t, "hsv_baseline").recall)}</td><td>${tc(t, "hsv_baseline").fp}</td></tr>
        <tr><td>YOLO · shift</td><td>${pct(tc(s, "yolo").precision)}</td><td>${pct(tc(s, "yolo").recall)}</td><td>${tc(s, "yolo").fp}</td></tr>
        <tr><td>HSV baseline · shift</td><td>${pct(tc(s, "hsv_baseline").precision)}</td><td>${pct(tc(s, "hsv_baseline").recall)}</td><td>${tc(s, "hsv_baseline").fp}</td></tr>
      </tbody>
    </table>
    <div class="warnbox">${esc(model.disclaimer)}</div>
    <div class="small dim mono">${esc(model.weights)} · ${tr.args ? `${tr.args.model} · ${tr.args.epochs} ep · imgsz ${tr.args.imgsz} · seed ${tr.args.seed}` : ""}
      ${tr.train_seconds ? ` · trained ${(tr.train_seconds / 60).toFixed(0)} min on CPU` : ""}${tr.git_commit ? ` · ${tr.git_commit.slice(0, 7)}` : ""}</div>`;
  renderEval();
}
function renderEval() {
  if (!model) return;
  const seg = $("eval-split");
  seg.innerHTML = ["test", "shift"].map((k) => `<button data-s="${k}" class="${k === evalSplit ? "on" : ""}">${k === "test" ? "TEST (IN-DIST.)" : "DOMAIN SHIFT"}</button>`).join("");
  const sp = model.splits[evalSplit];
  const bars = model.classes.map((c) => {
    const y = sp.yolo.per_class[c] || {}, h = sp.hsv_baseline.per_class[c];
    const yr = y.recall ?? 0, hr = h ? (h.recall ?? 0) : null;
    return `<div class="bar"><span class="cls-chip"><i style="background:${CLS_COL[c]}"></i>${c}</span>
      <span class="b y"><i style="width:${yr * 100}%"></i></span><span class="n">${pct(y.recall)}</span>
      <span class="b h"><i style="width:${(hr ?? 0) * 100}%"></i></span><span class="n">${h ? pct(h.recall) : "n/a"}</span></div>`;
  }).join("");
  const fpt = (o) => Object.entries(o || {}).map(([k, v]) => `${k}: <b>${v}</b>`).join(" · ") || "none";
  $("eval-body").innerHTML = `
    <div class="small dim" style="margin-bottom:6px">Recall per class at conf ${model.operating_conf}, IoU ${model.iou_threshold}:
      <span style="color:${C.oliveHi}">■ YOLO</span> &nbsp; <span style="color:${C.amber}">■ HSV baseline</span> · ${sp.images} images</div>
    <div class="bars">${bars}</div>
    <div class="small" style="margin-top:8px">YOLO false positives by cause: ${fpt(sp.yolo.false_positive_types)}</div>
    <div class="small">HSV false positives by cause: ${fpt(sp.hsv_baseline.false_positive_types)}</div>
    <div class="eval-cols">
      <div><img src="/reports/conf_hist_${evalSplit}.png" alt="confidence histogram"></div>
      <div><img src="/reports/val_${evalSplit}/confusion_matrix_normalized.png" alt="confusion matrix" onerror="this.style.display='none'"></div>
    </div>
    <div class="small dim" style="margin-top:6px">Highest-confidence false positives (${evalSplit}):</div>
    <img src="/reports/false_positives_${evalSplit}.jpg" alt="false positive gallery" onerror="this.style.display='none'">`;
}
$("eval-split").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-s]");
  if (b) { evalSplit = b.dataset.s; renderEval(); }
});

// ------------------------------------------------------------------ trials
async function loadTrials() {
  const r = await fetch("/api/trials");
  if (!r.ok) return;
  const d = await r.json();
  const sum = Object.entries(d.summary).map(([k, v]) => `
    <div class="metric"><span>${esc(k.toUpperCase())} · n=${v.n}</span>
      <b>${(v.success_rate * 100).toFixed(0)}%</b> <small>success</small><br>
      <small>median ${v.median_time_s ?? "—"} s · ${v.median_inputs ?? "—"} inputs</small></div>`).join("");
  $("trial-summary").innerHTML = sum || `<div class="dim small">No trials recorded yet. Use START TRIAL in both MANUAL and ASSISTED mode to build the comparison (the doc's plan: ~20 attempts each).</div>`;
  $("trial-table").querySelector("tbody").innerHTML = d.rows.slice().reverse().slice(0, 40).map((r) => `
    <tr><td>${r.trial_id}</td><td>${esc(r.mode)}</td><td>${r.platform === "sim" ? '<span class="tag sim">SIM</span>' : '<span class="tag olive">HW</span>'}</td>
      <td class="${r.outcome === "made_safe" ? "c-ok" : "c-warn"}">${esc(r.outcome)}</td><td>${r.duration_s}</td><td>${r.operator_inputs}</td><td>${esc(r.target || "")}</td></tr>`).join("");
}

// ------------------------------------------------------------------ wiring
$("btn-estop").onclick = () => send("estop");
$("btn-reset-larry").onclick = () => {
  if (confirm("Reset Larry? This stops any task, clears E-STOP / SAFE HOLD and slowly moves the arm back to its watch position. Make sure the area is clear.")) send("reset_larry");
};
$("btn-reset-estop").onclick = () => send("reset_estop");
$("btn-resume").onclick = () => send("resume");
$("btn-abort").onclick = () => send("abort");
$("btn-reset-task").onclick = () => send("reset_task");
$("btn-approve").onclick = () => send("approve");
$("btn-deny").onclick = () => send("deny");
$("btn-grip").onclick = () => send("grip");
$("btn-scan").onclick = () => send("scan_pose");
$("btn-defuse").onclick = () => send("defuse");
$("btn-find").onclick = () => send("find_defuse");
$("btn-home").onclick = () => send("home");
$("btn-trial-start").onclick = () => send("start_trial");
$("btn-new-scene").onclick = () => send("new_scene");
document.querySelectorAll("#trial-end-row button").forEach((b) => (b.onclick = () => send("end_trial", { outcome: b.dataset.outcome })));
document.querySelectorAll("#mode-seg button").forEach((b) => (b.onclick = () => send("set_mode", { mode: b.dataset.mode })));
document.querySelectorAll("[data-fault]").forEach((b) => (b.onclick = () => send("inject_fault", { servo: b.dataset.fault || null })));
$("log-filter").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-f]");
  if (!b) return;
  logFilter = b.dataset.f;
  $("log-filter").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
  redrawLog();
});
document.addEventListener("keydown", (ev) => {
  if (ev.target.tagName === "INPUT") return;
  if (ev.code === "Space") { ev.preventDefault(); send("estop"); }
  if (ev.code === "Escape") send("deny");
});
setInterval(() => { $("tb-clock").textContent = new Date().toTimeString().slice(0, 8); }, 500);
// the MJPEG stream can stall if the server restarts: reconnect it
$("cam-img").onerror = () => setTimeout(() => { $("cam-img").src = "/video.mjpg?" + Date.now(); }, 1000);

(async function init() {
  staticInfo = await (await fetch("/api/static")).json();
  buildServos(staticInfo.servos);
  connect();
  loadModel();
  loadTrials();
  setInterval(loadTrials, 5000);
  window.addEventListener("resize", () => render());
})();
