/* ER Fight Timeline GUI - vanilla JS, no external assets. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const SERIES = ["var(--s0)", "var(--s1)", "var(--s2)"];
const SVGNS = "http://www.w3.org/2000/svg";
const state = { jobs: [], uploads: [], sel: null, detail: null, excluded: new Set(), cfg: null, def: null, draft: null };

function store(key, val) {
  try { if (val === undefined) return JSON.parse(localStorage.getItem(key)); localStorage.setItem(key, JSON.stringify(val)); }
  catch (e) { return null; }
}
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, suf = "") => v === null || v === undefined ? "—" : `${v}${suf}`;
const faceUrl = (j, k) => j && j.faces ? `/api/jobs/${j.id}/face/${k}?v=${j.finished || 0}` : null;
const deathOf = (j, k) => { const d = j.metrics && j.metrics.deaths.find(x => x[1] === k); return d ? d[0] : null; };
/* round character portrait with a ring in the series colour; falls back to a coloured dot */
function faceHtml(j, k, size, dead, live) {
  const u = faceUrl(j, k), cls = "face" + (dead ? " dead" : "") + (live ? " live" : "");
  const st = `width:${size}px;height:${size}px;--c:${SERIES[k]}`;
  return u ? `<img class="${cls}" data-k="${k}" src="${u}" alt="" style="${st}">`
    : `<span class="${cls} nofig" data-k="${k}" style="${st}"></span>`;
}
/* Live portraits (cards + legend): coloured while alive, monochrome once dead at time t. */
let hovering = false;
function setLiveTime(t) {
  const j = state.detail;
  if (!j || j.status !== "done") return;
  document.querySelectorAll("#detail .face.live").forEach(f => {
    const d = deathOf(j, Number(f.dataset.k));
    f.classList.toggle("dead", d !== null && t >= d);
  });
}
const videoTime = () => $("#video").currentTime || 0;

async function api(path, opts = {}) {
  const o = Object.assign({}, opts);
  if (o.json !== undefined) { o.body = JSON.stringify(o.json); o.headers = { "Content-Type": "application/json" }; delete o.json; }
  const r = await fetch(path, o);
  const ct = r.headers.get("Content-Type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error((data && data.error) || r.statusText);
  return data;
}

/* ------------------------------------------------------------ theme (auto follows Windows) */
const THEMES = ["auto", "dark", "light"];
function applyTheme(t) {
  if (t === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  $("#theme").textContent = { auto: "◐ Auto", dark: "☾ Dark", light: "☀ Light" }[t];
}
let theme = THEMES.includes(store("erhp.theme")) ? store("erhp.theme") : "auto";
applyTheme(theme);
$("#theme").addEventListener("click", () => {
  theme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
  store("erhp.theme", theme); applyTheme(theme);
});

/* ------------------------------------------------------------ tabs */
document.querySelectorAll(".tabs button").forEach(b => b.addEventListener("click", () => showView(b.dataset.view)));
function showView(v) {
  document.querySelectorAll(".tabs button").forEach(b => b.classList.toggle("active", b.dataset.view === v));
  $("#view-clips").hidden = v !== "clips";
  $("#view-calib").hidden = v !== "calib";
  store("erhp.view", v);
  if (v === "calib") enterCalib();
}

/* ------------------------------------------------------------ upload */
const drop = $("#drop"), fileIn = $("#file");
drop.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileIn.click(); } });
fileIn.addEventListener("change", () => { queueFiles([...fileIn.files]); fileIn.value = ""; });
["dragenter", "dragover"].forEach(ev => document.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
document.addEventListener("dragleave", e => { if (!e.relatedTarget) drop.classList.remove("over"); });
document.addEventListener("drop", e => { e.preventDefault(); drop.classList.remove("over"); });
document.addEventListener("drop", e => { if (e.dataTransfer && e.dataTransfer.files.length) queueFiles([...e.dataTransfer.files]); });

$("#fps").value = store("erhp.fps") || "15";
$("#fps").addEventListener("change", () => store("erhp.fps", $("#fps").value));
$("#names").value = store("erhp.names") || "";
$("#names").addEventListener("change", () => store("erhp.names", $("#names").value));

let uploading = false;
function queueFiles(files) {
  for (const f of files) state.uploads.push({ file: f, name: f.name, progress: 0, error: null });
  renderJobs();
  if (!uploading) nextUpload();
}
function nextUpload() {
  const u = state.uploads.find(x => !x.done && !x.error);
  if (!u) { uploading = false; return; }
  uploading = true;
  // lastModified of the original file = when it was recorded (fights.csv "recorded_at")
  const q = new URLSearchParams({ name: u.name, fps: $("#fps").value, mtime: String(u.file.lastModified || "") });
  if ($("#names").value.trim()) q.set("names", $("#names").value);
  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/jobs?" + q);
  xhr.upload.onprogress = e => { if (e.lengthComputable) { u.progress = e.loaded / e.total; renderJobs(); } };
  xhr.onload = () => {
    let data = {};
    try { data = JSON.parse(xhr.responseText); } catch (e) { /* keep {} */ }
    if (xhr.status === 201) {
      u.done = true;
      state.uploads = state.uploads.filter(x => x !== u);
      if (!state.sel) state.sel = data.id;
    } else u.error = data.error || ("upload failed (" + xhr.status + ")");
    refresh(); nextUpload();
  };
  xhr.onerror = () => { u.error = "upload failed (server not reachable)"; renderJobs(); nextUpload(); };
  xhr.send(u.file);
}

/* ------------------------------------------------------------ job list + summary */
state.excluded = new Set(store("erhp.excluded") || []);
let pollTimer = null;
async function refresh() {
  clearTimeout(pollTimer);
  try {
    state.jobs = await api("/api/jobs");
    renderJobs();
    await renderSummary();
    await syncDetail();
    if ($("#banner").textContent.startsWith("Lost connection")) banner("");
  } catch (e) { banner("Lost connection to the local server: " + e.message); }
  const active = state.jobs.some(j => ["queued", "running", "uploading"].includes(j.status));
  pollTimer = setTimeout(refresh, active ? 700 : 4000);
}

function statusLabel(j) {
  if (j.status === "running") return j.progress ? `analysing ${Math.round(j.progress * 100)}%` : "analysing";
  if (j.status === "done") {
    const m = j.metrics, n = j.names;
    const d = m.deaths.length ? m.deaths.map(([t, k]) => `${n[k]} ${t.toFixed(1)}s`).join(", ") : "no deaths";
    return d;
  }
  if (j.status === "error") return j.error;
  return j.status;
}

function renderJobs() {
  const ul = $("#jobs");
  ul.textContent = "";
  for (const u of state.uploads) {
    const li = document.createElement("li");
    li.className = "job";
    li.innerHTML = `<span></span><span class="name">${esc(u.name)}</span><span class="badge ${u.error ? "err" : ""}">${u.error ? "failed" : "uploading"}</span>
      <span class="sub">${u.error ? esc(u.error) : Math.round(u.progress * 100) + "%"}</span>
      ${u.error ? "" : `<span class="bar"><i style="width:${u.progress * 100}%"></i></span>`}`;
    if (u.error) li.addEventListener("click", () => { state.uploads = state.uploads.filter(x => x !== u); renderJobs(); });
    ul.appendChild(li);
  }
  for (const j of state.jobs) {
    const li = document.createElement("li");
    li.className = "job" + (j.id === state.sel ? " sel" : "");
    const done = j.status === "done";
    let badge = `<span class="badge">${esc(j.status)}</span>`;
    if (done && j.metrics.hud_warning) badge = `<span class="badge err" title="HP bars not found in most frames">HUD not found</span>`;
    else if (done) badge = j.metrics.peel_flag ? `<span class="badge flag" title="Teammate died first while you were at 50%+">check peel</span>` : `<span class="badge">ok</span>`;
    if (j.status === "error") badge = `<span class="badge err">error</span>`;
    const running = ["queued", "running"].includes(j.status);
    const faces = done ? `<span class="faces">${[0, 1, 2].map(k => faceHtml(j, k, 20, deathOf(j, k) !== null)).join("")}</span>` : "";
    li.innerHTML = `<input type="checkbox" ${done ? "" : "disabled"} ${done && !state.excluded.has(j.id) ? "checked" : ""} aria-label="include in summary">
      <span class="name" title="${esc(j.name)}">${esc(j.name)}</span>
      <span class="right-col">${badge}<button class="job-del" title="Delete this clip and its results" aria-label="Delete">×</button></span>
      <span class="sub">${faces}${esc(statusLabel(j))}${done ? ` · ${fmtBytes(j.bytes)}${j.video ? "" : " (no video)"}` : ""}</span>
      ${running ? `<span class="bar ${j.progress ? "" : "indet"}"><i style="width:${(j.progress || 0) * 100}%"></i></span>` : ""}`;
    const cb = li.querySelector("input");
    cb.addEventListener("click", e => e.stopPropagation());
    cb.addEventListener("change", () => {
      cb.checked ? state.excluded.delete(j.id) : state.excluded.add(j.id);
      store("erhp.excluded", [...state.excluded]);
      renderSummary();
    });
    li.querySelector(".job-del").addEventListener("click", e => { e.stopPropagation(); deleteJob(j); });
    li.addEventListener("click", () => { state.sel = j.id; renderJobs(); syncDetail(); });
    ul.appendChild(li);
  }
  if (!state.jobs.length && !state.uploads.length) ul.innerHTML = `<li class="muted small">No clips yet.</li>`;
  const total = state.jobs.reduce((s, j) => s + (j.bytes || 0), 0);
  const vids = state.jobs.filter(j => j.video).length;
  $("#storage").textContent = state.jobs.length ? `Stored: ${fmtBytes(total)} · ${vids} video cop${vids === 1 ? "y" : "ies"}` : "";
  $("#drop-videos").hidden = !vids;
  $("#delete-all").hidden = !state.jobs.length;
}

function fmtBytes(n) {
  if (!n) return "0 KB";
  return n >= 1 << 30 ? (n / (1 << 30)).toFixed(2) + " GB" : n >= 1 << 20 ? (n / (1 << 20)).toFixed(1) + " MB" : Math.ceil(n / 1024) + " KB";
}
async function deleteJob(j) {
  if (!confirm(`Delete "${j.name}" and its results from this tool?\nOnly the stored copy is removed - your original recording is untouched.`)) return;
  try {
    await api(`/api/jobs/${j.id}`, { method: "DELETE" });
    if (state.sel === j.id) { state.sel = null; state.detail = null; $("#video").removeAttribute("src"); }
    refresh();
  } catch (e) { banner(e.message); }
}
$("#delete-all").addEventListener("click", async () => {
  if (!confirm(`Delete ALL ${state.jobs.length} clips and their results from this tool?\nYour original recordings are untouched. This cannot be undone.`)) return;
  try { await api("/api/jobs", { method: "DELETE" }); state.sel = null; state.detail = null; $("#video").removeAttribute("src"); refresh(); }
  catch (e) { banner(e.message); }
});
$("#drop-videos").addEventListener("click", async () => {
  if (!confirm("Delete the stored video copies of all finished clips?\nCharts, metrics and portraits are kept; you won't be able to watch them here or re-analyse without uploading again.")) return;
  try { await api("/api/jobs/videos", { method: "DELETE" }); $("#video").removeAttribute("src"); if (state.detail) state.detail._key = null; refresh(); }
  catch (e) { banner(e.message); }
});

async function renderSummary() {
  const ids = state.jobs.filter(j => j.status === "done" && !state.excluded.has(j.id)).map(j => j.id);
  const box = $("#summary");
  if (!ids.length) { $("#sum-scope").textContent = "0 clips"; box.innerHTML = `<p class="muted small">Finished clips show up here.</p>`; return; }
  const s = await api("/api/summary?ids=" + ids.join(","));
  $("#sum-scope").textContent = `${s.clips} clip${s.clips === 1 ? "" : "s"}` +
    (s.skipped_hud_warning ? ` (${s.skipped_hud_warning} skipped: HUD not found)` : "");
  if (!s.clips) { box.innerHTML = `<p class="muted small">No usable clips selected.</p>`; return; }
  const c = s.first_to_die_counts;
  const tiles = [
    [s.peel_flag_pct === null ? "—" : s.peel_flag_pct + "%", `Mate died first while you were 50%+ (${s.peel_flags}/${s.clips_with_teammate_death})`],
    [fmt(s.avg_start_to_first_death, "s"), "Avg fight start → first mate death"],
    [fmt(s.avg_my_hp_at_first_mate_death, "%"), "Avg your HP when first mate died"],
    [`${c[0]} / ${c[1] + c[2]}`, "First to die: you / a teammate"],
  ];
  box.innerHTML = tiles.map(([v, l]) => `<div class="tile"><div class="v">${esc(v)}</div><div class="l">${esc(l)}</div></div>`).join("");
}

/* ------------------------------------------------------------ detail */
async function syncDetail() {
  const j = state.jobs.find(x => x.id === state.sel);
  $("#empty").hidden = !!j;
  $("#detail").hidden = !j;
  if (!j) { state.detail = null; return; }
  const key = `${j.id}:${j.status}:${j.finished || 0}:${j.video}`;
  if (state.detail && state.detail._key === key) { $("#d-status").textContent = j.status === "done" ? "" : statusLabel(j); return; }
  const full = j.status === "done" ? await api(`/api/jobs/${j.id}`) : Object.assign({}, j);
  full._key = key;
  full.video = j.video;
  const sameClip = state.detail && state.detail.id === full.id;
  state.detail = full;
  renderDetail(sameClip);
}

function renderDetail(sameClip) {
  const j = state.detail, done = j.status === "done";
  $("#d-title").textContent = j.name;
  $("#d-status").textContent = done ? "" : statusLabel(j);
  for (const [id, path] of [["#d-csv", "csv"], ["#d-report", "report"], ["#d-fightcsv", "fight.csv"]]) {
    const a = $(id);
    a.href = done ? `/api/jobs/${j.id}/${path}` : "#";
    a.setAttribute("aria-disabled", done ? "false" : "true");
  }
  $("#d-rerun").disabled = ["queued", "running"].includes(j.status) || !j.video;
  $("#d-rerun").title = j.video ? "" : "Video copy was removed";
  $("#d-dropvideo").hidden = !j.video || ["queued", "running"].includes(j.status);
  const v = $("#video");
  v.hidden = !j.video;
  $("#novideo").hidden = !!j.video;
  if (!j.video) v.removeAttribute("src");
  else if (!sameClip || !v.getAttribute("src")) v.src = `/api/jobs/${j.id}/video`;
  renderNames();
  renderFight();
  const flag = $("#d-flag");
  flag.hidden = !(done && (j.metrics.peel_flag || j.metrics.hud_warning));
  if (done && j.metrics.hud_warning) flag.textContent = `HP bars were found in only ${j.metrics.hud_seen_pct}% of frames, so these numbers are not reliable and this clip is left out of the session summary. ` +
    `The recording's resolution, aspect ratio or UI scale probably doesn't match the HUD layout. Open Calibrate to check where the boxes land.`;
  else if (done && j.metrics.peel_flag) flag.textContent = `A teammate died first while you were at ${j.metrics.my_hp_at_first_mate_death}%. Review your peel/positioning in the seconds before (click the chart to jump there).`;
  renderChart();
  renderMetrics();
}

function renderNames() {
  const j = state.detail, box = $("#d-names");
  box.textContent = "";
  const done = j.status === "done";
  j.names.forEach((n, k) => {
    const lab = document.createElement("label");
    lab.className = "cast";
    const died = done ? deathOf(j, k) : null;
    const minHp = done ? Math.min(...j.rows.map(r => r[k + 1])) : null;
    const line = !done ? "" : died !== null ? `<span class="bad">✕ ${k === 0 ? "downed/dead" : "dead"} ${died.toFixed(1)}s</span>`
      : `<span class="muted">alive · min ${minHp}%</span>`;
    lab.innerHTML = faceHtml(j, k, 44, false, true) + `<span class="cast-txt"><span class="cast-line">${line}</span></span>`;
    const inp = document.createElement("input");
    inp.value = n; inp.setAttribute("aria-label", ["You", "Top teammate", "Bottom teammate"][k]);
    inp.addEventListener("change", async () => {
      const names = [...j.names]; names[k] = inp.value.trim() || ["You", "Teammate 1", "Teammate 2"][k];
      try {
        const upd = await api(`/api/jobs/${j.id}`, { method: "PATCH", json: { names } });
        j.names = upd.names;
        const lj = state.jobs.find(x => x.id === j.id); if (lj) lj.names = upd.names;
        renderJobs(); renderChart(); renderMetrics();
      } catch (e) { banner(e.message); }
    });
    lab.querySelector(".cast-txt").prepend(inp); box.appendChild(lab);
  });
}

/* Fight log: manual fields of fights.csv (auto fields come from the analysis). Saved on change. */
const FIGHT_CHOICES = {  // must match erhp/fights.py CHOICES
  build: ["tank", "hybrid", "damage"],
  engaged_by: ["me", "mate", "enemy", "third-party"],
  result: ["won", "lost", "traded"],
  enemies_killed: ["0", "1", "2", "3"],
};
const FIGHT_FIELDS = ["my_char", "build", "engaged_by", "result", "enemies_killed", "notes"];
for (const [k, opts] of Object.entries(FIGHT_CHOICES))
  $("#f-" + k).innerHTML = `<option value="">—</option>` + opts.map(o => `<option>${o}</option>`).join("");
function renderFight() {
  const j = state.detail, box = $("#d-fight");
  box.hidden = j.status !== "done";
  if (box.hidden) return;
  const f = j.fight || {};
  for (const k of FIGHT_FIELDS) $("#f-" + k).value = f[k] || "";
  const chars = new Set(["Mai", "Lenox"]);
  state.jobs.forEach(x => x.fight && x.fight.my_char && chars.add(x.fight.my_char));
  $("#char-list").innerHTML = [...chars].sort().map(c => `<option value="${esc(c)}">`).join("");
  $("#f-saved").textContent = j.metrics.hud_warning ? "not in fights.csv (HUD not found)" : "";
}
for (const k of FIGHT_FIELDS) {
  $("#f-" + k).addEventListener("change", async e => {
    const j = state.detail;
    if (!j) return;
    try {
      const upd = await api(`/api/jobs/${j.id}`, { method: "PATCH", json: { fight: { [k]: e.target.value } } });
      j.fight = upd.fight;
      const lj = state.jobs.find(x => x.id === j.id); if (lj) lj.fight = upd.fight;
      const st = await api("/api/fights");
      $("#f-saved").textContent = st.error ? st.error : "saved to fights.csv";
      $("#f-saved").className = "small " + (st.error ? "bad" : "ok");
    } catch (err) { $("#f-saved").textContent = err.message; $("#f-saved").className = "small bad"; }
  });
}

function recordingText(j) {
  const g = j.geometry || (j.src_size ? { src: j.src_size, crop: j.crop } : null);
  if (!g || !g.src) return "—";
  let s = `${g.src[0]}×${g.src[1]}`;
  if (g.crop) s += ` → game area ${g.crop[0]}×${g.crop[1]} (black bars removed)`;
  if (g.hud_scale && Math.abs(g.hud_scale - 1) > 0.005) s += ` · HUD scale ${g.hud_scale}`;
  return s;
}

function renderMetrics() {
  const j = state.detail, t = $("#metrics");
  if (j.status !== "done") { t.innerHTML = ""; return; }
  const m = j.metrics, n = j.names;
  const deaths = m.deaths.length ? m.deaths.map(([tt, k]) => `${n[k]} at ${tt.toFixed(1)}s`).join(", ") : "none";
  const rows = [
    [`Fight start (first HP < ${j.config_used.fight_start_pct}%)`, m.fight_start === null ? "—" : m.fight_start.toFixed(1) + "s"],
    ["Deaths (in order)", deaths],
    ["First to die", m.first_to_die === null ? "—" : n[m.first_to_die]],
    ["Your HP when first teammate died", fmt(m.my_hp_at_first_mate_death, "%")],
    ["Fight start → first teammate death", fmt(m.start_to_first_death, "s")],
    ["Your minimum HP", m.my_min + "%"],
    ["Your HP at end of clip", m.my_end + "%"],
    ["Frames", `${m.frames} at ${m.fps} fps`],
    ["Recording", recordingText(j)],
    ["HUD found in", m.hud_seen_pct === undefined ? "—" : `${m.hud_seen_pct}% of frames`],
  ];
  t.innerHTML = rows.map(([a, b]) => `<tr><td>${esc(a)}</td><td>${esc(b)}</td></tr>`).join("") +
    `<tr><td colspan="2" class="muted small">Yours = downed or dead; teammates = HP bar at 0. Your bar ±~1.5%, teammate bars ±~4%.</td></tr>`;
}

/* chart */
const CH = { w: 900, h: 320, pl: 40, pr: 12, pt: 14, pb: 26 };
let chartGeom = null;
function el(name, attrs, parent) {
  const e = document.createElementNS(SVGNS, name);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(e);
  return e;
}
function renderChart() {
  const svg = $("#chart"), j = state.detail;
  svg.textContent = "";
  $("#legend").textContent = "";
  svg.setAttribute("viewBox", `0 0 ${CH.w} ${CH.h}`);
  if (j.status !== "done") { svg.style.display = "none"; return; }
  svg.style.display = "";
  const rows = j.rows, m = j.metrics, n = j.names;
  CH.pt = j.faces ? 58 : 14;
  const defs = el("defs", {}, svg), cp = el("clipPath", { id: "fc", clipPathUnits: "objectBoundingBox" }, defs);
  el("circle", { cx: 0.5, cy: 0.5, r: 0.5 }, cp);
  const tMax = rows[rows.length - 1][0] || 1;
  const X = t => CH.pl + (CH.w - CH.pl - CH.pr) * t / tMax;
  const Y = v => CH.pt + (CH.h - CH.pt - CH.pb) * (1 - v / 100);
  chartGeom = { X, tMax, rows };
  const firstMate = m.deaths.find(d => d[1] !== 0);
  if (m.fight_start !== null && firstMate)
    el("rect", { class: "window", x: X(m.fight_start), y: CH.pt, width: Math.max(1, X(firstMate[0]) - X(m.fight_start)), height: CH.h - CH.pt - CH.pb }, svg);
  for (const v of [0, 25, 50, 75, 100]) {
    el("line", { class: "grid", x1: CH.pl, x2: CH.w - CH.pr, y1: Y(v), y2: Y(v) }, svg);
    el("text", { x: CH.pl - 6, y: Y(v) + 4, "text-anchor": "end" }, svg).textContent = v + "%";
  }
  const step = Math.max(1, Math.round(tMax / 12));
  for (let s = 0; s <= tMax; s += step) el("text", { x: X(s), y: CH.h - 8, "text-anchor": "middle" }, svg).textContent = s + "s";
  let lastEnd = -1e9;
  m.deaths.forEach(([t, k], i) => {
    el("line", { class: "death", x1: X(t), x2: X(t), y1: CH.pt, y2: CH.h - CH.pb, style: `stroke:${SERIES[k]}` }, svg);
    if (j.faces) { // portrait marker at the top of each death line; close deaths are pushed right
      const S = 46, fx = Math.min(CH.w - CH.pr - S - 50, Math.max(X(t) - S / 2, lastEnd + 6));
      lastEnd = fx + S + 52;
      const g = el("g", { class: "death-mark" }, svg);
      el("title", {}, g).textContent = `${n[k]} ${k === 0 ? "downed/dead" : "dead"} at ${t.toFixed(1)}s`;
      el("image", { href: faceUrl(j, k), x: fx, y: 4, width: S, height: S, preserveAspectRatio: "xMidYMid slice", "clip-path": "url(#fc)", class: "face-dead" }, g);
      el("circle", { cx: fx + S / 2, cy: 4 + S / 2, r: S / 2, style: `fill:none;stroke:${SERIES[k]};stroke-width:2` }, g);
      const a = 13, b = S - 13; // red X across the portrait
      el("path", { d: `M${fx + a},${4 + a} L${fx + b},${4 + b} M${fx + b},${4 + a} L${fx + a},${4 + b}`, class: "x-mark" }, g);
      el("text", { x: fx + S + 5, y: 4 + S / 2 + 5, style: `fill:${SERIES[k]};font-weight:600;font-size:14px` }, g).textContent = `${t.toFixed(1)}s`;
    } else {
      const lab = el("text", { x: X(t) + 4, y: CH.pt + 12 + 13 * i, style: `fill:${SERIES[k]}` }, svg);
      lab.textContent = `✕ ${n[k]} ${t.toFixed(1)}s`;
    }
  });
  for (const k of [2, 1, 0]) { // you drawn last (on top) and thicker than teammates
    const pts = rows.map(r => `${X(r[0]).toFixed(1)},${Y(r[k + 1]).toFixed(1)}`).join(" ");
    el("polyline", { class: "series", points: pts, style: `stroke:${SERIES[k]};stroke-width:${k === 0 ? 3.5 : 2}` }, svg);
  }
  chartGeom.cursor = el("line", { class: "cursor", y1: CH.pt, y2: CH.h - CH.pb, visibility: "hidden" }, svg);
  chartGeom.playhead = el("line", { class: "playhead", y1: CH.pt, y2: CH.h - CH.pb, visibility: "hidden" }, svg);
  chartGeom.dots = [0, 1, 2].map(k => el("circle", { r: 3.5, style: `fill:${SERIES[k]}`, visibility: "hidden" }, svg));
  chartGeom.Y = Y;
  $("#legend").innerHTML = n.map((x, k) => `<span class="lg">${faceHtml(j, k, 20, false, true)}${esc(x)}</span>`).join("") +
    (firstMate && m.fight_start !== null ? `<span><i style="background:var(--warn);opacity:.3"></i>fight start → first mate death</span>` : "") +
    `<span>click to jump the video</span>`;
  updatePlayhead();
  setLiveTime(videoTime());
}
function chartIndexAt(evt) {
  const svg = $("#chart"), r = svg.getBoundingClientRect();
  const x = (evt.clientX - r.left) * CH.w / r.width;
  const t = Math.min(chartGeom.tMax, Math.max(0, (x - CH.pl) / (CH.w - CH.pl - CH.pr) * chartGeom.tMax));
  const rows = chartGeom.rows;
  let lo = 0, hi = rows.length - 1;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (rows[mid][0] < t) lo = mid + 1; else hi = mid; }
  if (lo > 0 && t - rows[lo - 1][0] < rows[lo][0] - t) lo--;
  return lo;
}
$("#chart").addEventListener("pointermove", e => {
  if (!chartGeom || state.detail.status !== "done") return;
  const i = chartIndexAt(e), r = chartGeom.rows[i], x = chartGeom.X(r[0]);
  hovering = true;
  setLiveTime(r[0]);
  chartGeom.cursor.setAttribute("x1", x); chartGeom.cursor.setAttribute("x2", x);
  chartGeom.cursor.setAttribute("visibility", "visible");
  chartGeom.dots.forEach((d, k) => { d.setAttribute("cx", x); d.setAttribute("cy", chartGeom.Y(r[k + 1])); d.setAttribute("visibility", "visible"); });
  const tip = $("#tip"), n = state.detail.names;
  const dj = state.detail;
  tip.innerHTML = `<b>${r[0].toFixed(2)}s</b>` + n.map((nm, k) => {
    const d = deathOf(dj, k), dead = d !== null && r[0] >= d;
    return `<div class="tip-row">${faceHtml(dj, k, 22, dead)}<span>${esc(nm)}</span><b>${dead ? (k === 0 ? "downed" : "✕") : r[k + 1] + "%"}</b></div>`;
  }).join("");
  tip.hidden = false;
  const wrap = $(".chart-wrap").getBoundingClientRect(), px = e.clientX - wrap.left;
  tip.style.left = (px + tip.offsetWidth + 16 > wrap.width ? px - tip.offsetWidth - 12 : px + 12) + "px";
  tip.style.top = "8px";
});
$("#chart").addEventListener("pointerleave", () => {
  if (!chartGeom) return;
  chartGeom.cursor.setAttribute("visibility", "hidden");
  chartGeom.dots.forEach(d => d.setAttribute("visibility", "hidden"));
  $("#tip").hidden = true;
  hovering = false;
  setLiveTime(videoTime());
});
$("#chart").addEventListener("click", e => {
  if (!chartGeom || state.detail.status !== "done") return;
  const v = $("#video");
  v.currentTime = chartGeom.rows[chartIndexAt(e)][0];
  updatePlayhead();
});
function updatePlayhead() {
  if (!chartGeom || !chartGeom.playhead) return;
  const v = $("#video"), x = chartGeom.X(Math.min(v.currentTime || 0, chartGeom.tMax));
  chartGeom.playhead.setAttribute("x1", x); chartGeom.playhead.setAttribute("x2", x);
  chartGeom.playhead.setAttribute("visibility", v.currentTime > 0 ? "visible" : "hidden");
}
for (const ev of ["timeupdate", "seeked"])
  $("#video").addEventListener(ev, () => { updatePlayhead(); if (!hovering) setLiveTime(videoTime()); });

$("#d-rerun").addEventListener("click", async () => {
  try { await api(`/api/jobs/${state.detail.id}/rerun`, { method: "POST", json: { fps: Number($("#fps").value) } }); refresh(); }
  catch (e) { banner(e.message); }
});
$("#d-delete").addEventListener("click", () => deleteJob(state.detail));
$("#d-dropvideo").addEventListener("click", async () => {
  const j = state.detail;
  if (!confirm(`Remove the stored video copy of "${j.name}"?\nThe chart, metrics and portraits are kept.`)) return;
  try { $("#video").removeAttribute("src"); $("#video").load(); await api(`/api/jobs/${j.id}/video`, { method: "DELETE" }); refresh(); }
  catch (e) { banner(e.message); }
});

/* ------------------------------------------------------------ calibration */
const canvas = $("#c-canvas"), ctx = canvas.getContext("2d");
const frameImg = new Image();
let calibActive = null, drag = null;
frameImg.onload = drawCalib;
frameImg.onerror = () => { calibMsg("Could not load a frame from this clip.", true); drawCalib(); };

async function loadConfig() {
  const r = await api("/api/config");
  state.cfg = r.config; state.def = r.default;
  state.draft = JSON.parse(JSON.stringify(r.config));
}
async function enterCalib() {
  if (!state.cfg) await loadConfig();
  const sel = $("#c-job"), prev = sel.value || state.sel;
  const usable = state.jobs.filter(j => j.status !== "uploading" && j.video);
  sel.innerHTML = usable.length ? usable.map(j => `<option value="${j.id}">${esc(j.name)}</option>`).join("")
    : `<option value="">(upload a clip first)</option>`;
  if (usable.some(j => j.id === prev)) sel.value = prev;
  setCalibJob();
  renderForm();
}
function setCalibJob() {
  const j = state.jobs.find(x => x.id === $("#c-job").value);
  const r = $("#c-t");
  r.max = j && j.metrics ? Math.max(0.1, j.metrics.duration).toFixed(1) : 60;
  if (Number(r.value) > Number(r.max)) r.value = r.max;
  loadFrame();
}
let frameTimer = null;
function loadFrame() {
  $("#c-tval").textContent = Number($("#c-t").value).toFixed(1) + "s";
  clearTimeout(frameTimer);
  frameTimer = setTimeout(() => {
    const id = $("#c-job").value;
    if (!id) { frameImg.removeAttribute("src"); drawCalib(); return; }
    frameImg.src = `/api/jobs/${id}/frame?t=${$("#c-t").value}`;
  }, 150);
}
$("#c-job").addEventListener("change", setCalibJob);
$("#c-t").addEventListener("input", loadFrame);

/* Config boxes are in 1280x720 reference space. Frames of non-16:9 clips are decoded at
   HUD scale 1 (e.g. 1280x800 for 16:10), so each box just shifts with its anchor
   (same rule as erhp/layout.py): your bar/portrait = bottom-centre, teammates = bottom-right. */
function anchorOffset(key) {
  const W = canvas.width, H = canvas.height, dy = H - 720;
  const center = key === "bar0" || key === "face0" || key === "portrait";
  return center ? [Math.floor(W / 2) - 640, dy] : [W - 1280, dy];
}
function boxes() {
  const d = state.draft;
  const out = d.bars.map((b, i) => ({ key: "bar" + i, x: b.x0, y: b.rows[0] - 2, w: b.x1 - b.x0 + 1, h: b.rows[b.rows.length - 1] - b.rows[0] + 5, color: "#ff3b30", b }));
  d.faces.forEach((f, i) => out.push({ key: "face" + i, x: f.x0, y: f.y0, w: f.x1 - f.x0, h: f.y1 - f.y0, color: "#32d2ff" }));
  const p = d.my_portrait;
  out.push({ key: "portrait", x: p.x0, y: p.y0, w: p.x1 - p.x0, h: p.y1 - p.y0, color: "#ffd60a" });
  for (const bx of out) { const [dx, dy] = anchorOffset(bx.key); bx.x += dx; bx.y += dy; bx.dy = dy; }
  return out;
}
function drawCalib() {
  if (frameImg.complete && frameImg.naturalWidth &&
      (canvas.width !== frameImg.naturalWidth || canvas.height !== frameImg.naturalHeight)) {
    canvas.width = frameImg.naturalWidth; canvas.height = frameImg.naturalHeight;
  }
  ctx.fillStyle = "#000"; ctx.fillRect(0, 0, canvas.width, canvas.height);
  if (frameImg.complete && frameImg.naturalWidth) ctx.drawImage(frameImg, 0, 0);
  else { ctx.fillStyle = "#888"; ctx.font = "20px sans-serif"; ctx.fillText("No frame loaded", 40, 60); }
  if (!state.draft) return;
  for (const bx of boxes()) {
    ctx.strokeStyle = bx.color; ctx.lineWidth = bx.key === calibActive ? 2 : 1;
    ctx.strokeRect(bx.x + 0.5, bx.y + 0.5, bx.w, bx.h);
    if (bx.b) { // tick marks on the rows actually read
      ctx.fillStyle = bx.color;
      for (const r of bx.b.rows) { ctx.fillRect(bx.x - 6, r + bx.dy, 4, 1); ctx.fillRect(bx.x + bx.w + 2, r + bx.dy, 4, 1); }
    }
  }
}
function canvasPt(e) {
  const r = canvas.getBoundingClientRect();
  return { x: (e.clientX - r.left) * canvas.width / r.width, y: (e.clientY - r.top) * canvas.height / r.height };
}
canvas.addEventListener("pointerdown", e => {
  if (!state.draft) return;
  const p = canvasPt(e), pad = 4;
  const hit = boxes().reverse().find(b => p.x >= b.x - pad && p.x <= b.x + b.w + pad && p.y >= b.y - pad && p.y <= b.y + b.h + pad);
  if (!hit) return;
  calibActive = hit.key;
  drag = { key: hit.key, x: p.x, y: p.y, start: JSON.parse(JSON.stringify(state.draft)) };
  canvas.setPointerCapture(e.pointerId); canvas.classList.add("dragging");
  renderForm(); drawCalib();
});
canvas.addEventListener("pointermove", e => {
  if (!drag) return;
  const p = canvasPt(e), dx = Math.round(p.x - drag.x), dy = Math.round(p.y - drag.y);
  const d = state.draft, s = drag.start;
  const shift = b => ({ x0: b.x0 + dx, x1: b.x1 + dx, y0: b.y0 + dy, y1: b.y1 + dy });
  if (drag.key === "portrait") d.my_portrait = shift(s.my_portrait);
  else if (drag.key.startsWith("face")) { const i = Number(drag.key.slice(4)); d.faces[i] = shift(s.faces[i]); }
  else {
    const i = Number(drag.key.slice(3)), sb = s.bars[i];
    Object.assign(d.bars[i], { x0: sb.x0 + dx, x1: sb.x1 + dx, rows: sb.rows.map(r => r + dy) });
  }
  drawCalib();
});
const endDrag = () => { if (drag) { drag = null; canvas.classList.remove("dragging"); renderForm(); } };
canvas.addEventListener("pointerup", endDrag);
canvas.addEventListener("pointercancel", endDrag);

function renderForm() {
  const d = state.draft, f = $("#c-form");
  if (!d) return;
  const labels = ["You (big bar)", "Teammate 1 (top)", "Teammate 2 (bottom)"];
  const num = (path, v, lab, step = 1) => `<label>${lab}<input type="number" step="${step}" data-path="${path}" value="${v}"></label>`;
  let h = d.bars.map((b, i) => `<div class="cbox ${calibActive === "bar" + i ? "active" : ""}"><h4>${labels[i]}</h4><div class="row">
    ${num(`bars.${i}.x0`, b.x0, "x0")}${num(`bars.${i}.x1`, b.x1, "x1")}
    <label>rows<input data-path="bars.${i}.rows" value="${b.rows.join(",")}"></label>
    <label>mode<select data-path="bars.${i}.mode"><option ${b.mode === "dark" ? "selected" : ""}>dark</option><option ${b.mode === "green" ? "selected" : ""}>green</option></select></label>
    </div></div>`).join("");
  const p = d.my_portrait;
  h += `<div class="cbox ${calibActive === "portrait" ? "active" : ""}"><h4>Your portrait</h4><div class="row">
    ${num("my_portrait.x0", p.x0, "x0")}${num("my_portrait.x1", p.x1, "x1")}${num("my_portrait.y0", p.y0, "y0")}${num("my_portrait.y1", p.y1, "y1")}</div></div>`;
  h += d.faces.map((f, i) => `<div class="cbox ${calibActive === "face" + i ? "active" : ""}"><h4>Chart portrait: ${["you", "teammate 1", "teammate 2"][i]}</h4><div class="row">
    ${num(`faces.${i}.x0`, f.x0, "x0")}${num(`faces.${i}.x1`, f.x1, "x1")}${num(`faces.${i}.y0`, f.y0, "y0")}${num(`faces.${i}.y1`, f.y1, "y1")}</div></div>`).join("");
  h += `<div class="cbox"><h4>Thresholds</h4><div class="row">
    ${num("downed_jump", d.downed_jump, "downed R−G jump")}${num("dead_hold_s", d.dead_hold_s, "death hold (s)", 0.1)}${num("fight_start_pct", d.fight_start_pct, "fight start %")}${num("face_at_s", d.face_at_s, "portrait at (s)", 0.1)}</div></div>`;
  h += `<div class="cbox"><h4>Default names</h4><input data-path="names" value="${esc(d.names.join(", "))}" style="width:100%"></div>`;
  f.innerHTML = h;
  f.querySelectorAll("[data-path]").forEach(inp => inp.addEventListener("change", () => {
    const path = inp.dataset.path.split("."), last = path.pop();
    let o = state.draft; for (const k of path) o = o[k];
    if (last === "rows") o[last] = inp.value.split(/[,\s]+/).filter(Boolean).map(Number).filter(Number.isFinite);
    else if (last === "names") o[last] = inp.value.split(",").map(s => s.trim()).filter(Boolean);
    else if (last === "mode") o[last] = inp.value;
    else o[last] = Number(inp.value);
    drawCalib();
  }));
}

function calibMsg(t, bad) { const m = $("#c-msg"); m.textContent = t; m.className = "small " + (bad ? "bad" : "ok"); }
$("#c-save").addEventListener("click", async () => {
  try {
    const r = await api("/api/config", { method: "PUT", json: state.draft });
    state.cfg = r.config; state.draft = JSON.parse(JSON.stringify(r.config)); renderForm(); drawCalib();
    calibMsg("Saved. Re-analyse clips to apply.");
  } catch (e) { calibMsg(e.message, true); }
});
$("#c-revert").addEventListener("click", () => { state.draft = JSON.parse(JSON.stringify(state.cfg)); renderForm(); drawCalib(); calibMsg("Reverted to saved config."); });
$("#c-default").addEventListener("click", () => { state.draft = JSON.parse(JSON.stringify(state.def)); renderForm(); drawCalib(); calibMsg("Defaults loaded (not saved yet)."); });
$("#c-measure").addEventListener("click", async () => {
  const id = $("#c-job").value;
  if (!id) return;
  const out = $("#c-readout");
  out.textContent = "Measuring…";
  try {
    const r = await api("/api/measure", { method: "POST", json: { id, t: Number($("#c-t").value), config: state.draft } });
    const n = state.draft.names;
    out.innerHTML = r.hp.map((v, k) => `<div><span style="color:${SERIES[k]}">■</span> ${esc(n[k])}: <b>${v === null ? "hidden (covered)" : v + "%"}</b></div>`).join("") +
      `<div class="muted">Portrait R−G: ${r.portrait_red}</div>`;
  } catch (e) { out.innerHTML = `<span class="bad">${esc(e.message)}</span>`; }
});

/* ------------------------------------------------------------ boot */
function banner(t) { const b = $("#banner"); b.textContent = t; b.hidden = !t; }

/* ffmpeg missing -> offer a one-time, user-started download (lite release) */
let ffTimer = null;
function renderFfmpeg(s) {
  const box = $("#ff"), inst = s.ffmpeg_install || {}, offer = s.ffmpeg_offer;
  const busy = ["starting", "downloading", "verifying", "unpacking"].includes(inst.stage);
  box.hidden = s.ffmpeg && !busy && inst.stage !== "done";
  if (s.ffmpeg && inst.stage === "done") {
    box.hidden = false;
    $("#ff-msg").textContent = "ffmpeg is installed. You're all set; it won't be downloaded again.";
    $("#ff-detail").textContent = "Clips that failed earlier: select them and click Re-analyse.";
    $("#ff-go").hidden = true; $("#ff-bar").hidden = true;
    setTimeout(() => { $("#ff").hidden = true; }, 8000);
    return;
  }
  if (box.hidden) return;
  const go = $("#ff-go"), bar = $("#ff-bar");
  if (offer) {
    $("#ff-detail").innerHTML = offer.can_download
      ? `One-time download of ffmpeg ${esc(offer.version)} (about ${offer.mb} MB) from its official release page ` +
        `(<span class="mono">github.com/GyanD/codexffmpeg</span>). It is checked against a built-in fingerprint and kept in this app's folder; ` +
        `after that everything works offline. Prefer to install it yourself? Run <span class="mono">winget install Gyan.FFmpeg</span> and restart.`
      : `Install ffmpeg with your package manager, then restart.`;
    go.hidden = !offer.can_download;
    go.textContent = `Download ffmpeg (${offer.mb} MB)`;
  }
  go.disabled = busy;
  bar.hidden = !busy;
  if (busy) {
    $("#ff-msg").textContent = "Getting ffmpeg, the free program this tool uses to read video files…";
    const p = inst.progress;
    bar.classList.toggle("indet", p === null || p === undefined);
    bar.firstElementChild.style.width = ((p || 0) * 100) + "%";
    go.textContent = { starting: "Starting…", downloading: `Downloading… ${Math.round((p || 0) * 100)}%`,
                       verifying: "Checking fingerprint…", unpacking: "Unpacking…" }[inst.stage];
  }
  if (inst.stage === "error") {
    $("#ff-msg").innerHTML = `<span class="bad">ffmpeg download failed: ${esc(inst.error)}</span>`;
    go.textContent = "Try again";
  }
}
async function pollFfmpeg() {
  clearTimeout(ffTimer);
  try {
    const s = await api("/api/status");
    renderFfmpeg(s);
    const st = (s.ffmpeg_install || {}).stage;
    if (["starting", "downloading", "verifying", "unpacking"].includes(st)) ffTimer = setTimeout(pollFfmpeg, 400);
  } catch (e) { /* the main poll reports connection problems */ }
}
$("#ff-go").addEventListener("click", async () => {
  try { await api("/api/ffmpeg/install", { method: "POST" }); } catch (e) { banner(e.message); }
  pollFfmpeg();
});

(async function boot() {
  try {
    const s = await api("/api/status");
    $("#version").textContent = "v" + s.version;
    renderFfmpeg(s);
  } catch (e) { banner("Cannot reach the local server."); }
  await refresh();
  if (store("erhp.view") === "calib") showView("calib");
})();
