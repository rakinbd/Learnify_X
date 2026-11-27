/* StudyMate AI frontend — plain ES modules-free JS, no build step. All data comes from /api/v1. */
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const dis = (s, v) => { const e = document.querySelector(s); if (e) e.disabled = v; };
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const API = "/api/v1"; let TOKEN = localStorage.getItem("sm_token") || "", ME = null, POLL = null, COURSES = [];
const app = $("#app");

async function api(path, o = {}) {
  o.headers = Object.assign({ Authorization: "Bearer " + TOKEN }, o.headers || {});
  if (o.json !== undefined) { o.body = JSON.stringify(o.json); o.headers["Content-Type"] = "application/json"; o.method = o.method || "POST"; }
  if (o.form) { o.body = o.form; o.method = o.method || "POST"; }
  const r = await fetch(API + path, o);
  if (r.status === 401 && TOKEN && !path.startsWith("/login")) { logout(); throw new Error("Please log in again"); }
  const ct = r.headers.get("content-type") || ""; const data = ct.includes("json") ? await r.json().catch(() => ({})) : null;
  if (!r.ok) throw new Error((data && data.detail && (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail))) || ("Error " + r.status));
  return data;
}
const tok = u => `${API}${u}${u.includes("?") ? "&" : "?"}token=${TOKEN}`;
function toast(m) { const t = $("#toast"); t.textContent = m; t.style.display = "block"; clearTimeout(t._t); t._t = setTimeout(() => t.style.display = "none", 4200); }
const fail = e => toast(e.message || String(e));
function openModal(c) { const b = $("#modalBody"); b.innerHTML = ""; typeof c === "string" ? b.innerHTML = c : b.append(c); $("#modal").hidden = false; }
function closeModal() { $("#modal").hidden = true; }
function confirmBox(msg) { return new Promise(res => { const d = document.createElement("div"); d.innerHTML = `<p>${esc(msg)}</p><div class="row"><button class="fit danger" id="y">Yes, continue</button><button class="fit ghost" id="n">Cancel</button></div>`; openModal(d); $("#y").onclick = () => { closeModal(); res(true); }; $("#n").onclick = () => { closeModal(); res(false); }; }); }
function askBox(label, def = "") { return new Promise(res => { const d = document.createElement("div"); d.innerHTML = `<label>${esc(label)}</label><textarea id="v" style="min-height:70px">${esc(def)}</textarea><p><button id="ok" class="fit">OK</button></p>`; openModal(d); $("#ok").onclick = () => { const v = $("#v").value; closeModal(); res(v); }; }); }
const miniMd = s => { const L = esc(s || "").split("\n"), out = []; let list = false; const inl = t => t.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
  for (const l of L) { const h = l.match(/^(#{1,4})\s+(.*)/), li = l.match(/^\s*[-*]\s+(.*)/); if (list && !li) { out.push("</ul>"); list = false; }
    if (h) out.push(`<h${h[1].length + 1}>${inl(h[2])}</h${h[1].length + 1}>`); else if (li) { if (!list) { out.push("<ul>"); list = true; } out.push(`<li>${inl(li[1])}</li>`); } else if (l.trim()) out.push(`<p>${inl(l)}</p>`); }
  if (list) out.push("</ul>"); return out.join(""); };
const md = s => { const e = document.createElement("div"); try { e.innerHTML = window.DOMPurify && window.marked ? DOMPurify.sanitize(marked.parse(s || "")) : miniMd(s); } catch (x) { e.innerHTML = miniMd(s); } return e; };
const math = el => { if (window.renderMathInElement) try { renderMathInElement(el, { delimiters: [{ left: "$$", right: "$$", display: true }, { left: "$", right: "$", display: false }], throwOnError: false }); } catch (e) { } };
const skel = () => `<div class="skel" style="width:60%"></div><div class="skel"></div><div class="skel" style="width:80%"></div>`;
const empty = t => `<div class="empty">${t}</div>`;
const badge = (t, k = "") => `<span class="badge ${k}">${esc(t)}</span>`;
const pct = (a, b) => b ? Math.round(100 * a / b) : 0;
function table(head, rows) { return `<div class="tw"><table><thead><tr>${head.map(h => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`; }
const sel = (id, opts, cur) => `<select id="${id}">${opts.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(v)}" ${String(v) === String(cur) ? "selected" : ""}>${esc(l)}</option>`; }).join("")}</select>`;

/* ---------- charts (inline SVG, no library) ---------- */
function barChart(items, { unit = "", color = "var(--pri2)", max } = {}) {
  if (!items.length) return empty("No data yet");
  const m = max || Math.max(...items.map(i => i.v), 1);
  return `<div>${items.map(i => `<div style="display:grid;grid-template-columns:minmax(90px,200px) 1fr 56px;gap:8px;align-items:center;margin:5px 0"><span title="${esc(i.k)}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(i.k)}</span><div class="bar"><i style="width:${Math.max(2, 100 * i.v / m)}%;background:${i.c || color}"></i></div><span class="mut">${Math.round(i.v * 10) / 10}${unit}</span></div>`).join("")}</div>`;
}
function lineChart(labels, series) {
  if (!labels.length) return empty("No data yet");
  const W = 560, H = 190, p = 28, all = series.flatMap(s => s.data), mx = Math.max(...all, 1), cols = ["#4f46e5", "#8b5cf6", "#0ea5e9", "#d97706", "#16a34a", "#db2777"];
  const x = i => p + (labels.length === 1 ? (W - 2 * p) / 2 : i * (W - 2 * p) / (labels.length - 1)), y = v => H - p - v / mx * (H - 2 * p);
  const lines = series.map((s, k) => `<polyline fill="none" stroke="${cols[k % 6]}" stroke-width="2" points="${s.data.map((v, i) => x(i) + "," + y(v)).join(" ")}"/>` + s.data.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="3" fill="${cols[k % 6]}"><title>${esc(s.name)} ${esc(labels[i])}: ${v}</title></circle>`).join("")).join("");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}"><line x1="${p}" y1="${H - p}" x2="${W - p}" y2="${H - p}" stroke="var(--line)"/>${labels.map((l, i) => `<text x="${x(i)}" y="${H - 10}" text-anchor="middle">${esc(l)}</text>`).join("")}<text x="2" y="${p}">${mx}</text>${lines}</svg><div class="legend">${series.map((s, k) => `<span style="color:${cols[k % 6]}">●</span> ${esc(s.name)} `).join(" ")}</div>`;
}

/* ---------- uploads (chunked: works under serverless body limits) ---------- */
async function uploadFile(file, onProgress) {
  const init = await api("/uploads", { form: (() => { const f = new FormData(); f.append("filename", file.name); return f; })() });
  const size = 3 * 1024 * 1024; let n = 0;
  for (let off = 0; off < file.size || n === 0; off += size, n++) {
    const r = await fetch(`${API}/uploads/${init.id}/chunk/${n}`, { method: "PUT", headers: { Authorization: "Bearer " + TOKEN }, body: file.slice(off, off + size) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Upload failed");
    onProgress && onProgress(Math.min(100, Math.round(100 * (off + size) / Math.max(1, file.size))));
  }
  return init.id;
}

/* ---------- shell / routing ---------- */
const NAV = [
  ["Study", [["dashboard", "Dashboard"], ["library", "My Library"], ["notes", "Smart Notes"], ["tutor", "AI Tutor"], ["qbank", "Question Bank"]]],
  ["Exam intelligence", [["exam", "Exam Pattern Intelligence"], ["eval", "Answer Evaluation"]]],
  ["Practice", [["cards", "Flashcards"], ["planner", "Study Planner"], ["maps", "Mind Maps"], ["multi", "Multi-document"]]],
  ["Progress", [["analytics", "Study Analytics"], ["settings", "Settings"]]],
];
function logout() { api("/logout", { method: "POST" }).catch(() => { }); TOKEN = ""; localStorage.removeItem("sm_token"); ME = null; route(); }
function drawShell() {
  const side = $("#side"); side.hidden = false; $("#top").hidden = false;
  const open = JSON.parse(localStorage.getItem("sm_nav") || "{}");
  side.innerHTML = `<div class="brand"><span class="logo">SM</span><div><b>StudyMate AI</b><small>Study Smarter, Not Harder.</small></div></div>` +
    NAV.concat(ME.role === "admin" ? [["Admin", [["admin", "Admin dashboard"]]]] : []).map(([g, items]) => `<div class="navgrp" data-g="${g}">${g}<span>${open[g] === false ? "▸" : "▾"}</span></div><div ${open[g] === false ? "hidden" : ""} data-body="${g}">${items.map(([k, l]) => `<a href="#/${k}" data-k="${k}">${l}</a>`).join("")}</div>`).join("") +
    `<div class="who">${esc(ME.name)}<br><span style="opacity:.7">${ME.ai ? "AI: " + esc(ME.model) : "AI: not configured"}</span><br><a href="#" id="lo" style="padding:4px 0">Log out</a></div>`;
  $$(".navgrp", side).forEach(g => g.onclick = () => { const o = JSON.parse(localStorage.getItem("sm_nav") || "{}"), b = $(`[data-body="${g.dataset.g}"]`, side); b.hidden = !b.hidden; o[g.dataset.g] = !b.hidden; localStorage.setItem("sm_nav", JSON.stringify(o)); g.lastChild.textContent = b.hidden ? "▸" : "▾"; });
  $("#lo").onclick = e => { e.preventDefault(); logout(); };
  $$("a[data-k]", side).forEach(a => a.onclick = () => side.classList.remove("open"));
}
$("#burger").onclick = () => $("#side").classList.toggle("open");
$("#theme").onclick = () => { const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = t; localStorage.setItem("sm_theme", t); };
window.addEventListener("hashchange", route); window.addEventListener("keydown", e => { if (e.key === "Escape") closeModal(); });

const PAGES = {};
async function route() {
  clearInterval(POLL); clearTimeout(POLL);
  if (!TOKEN) { $("#side").hidden = true; $("#top").hidden = true; return authView(); }
  if (!ME) { try { ME = await api("/me"); } catch (e) { return authView(); } }
  if (!$("#side").innerHTML) drawShell();
  const parts = (location.hash.replace(/^#\/?/, "") || "dashboard").split("/"); const page = parts[0];
  $$("#side a[data-k]").forEach(a => a.classList.toggle("on", a.dataset.k === (page === "doc" ? "library" : page)));
  $("#crumb").textContent = (NAV.flatMap(g => g[1]).concat([["doc", "Document"], ["admin", "Admin"]]).find(x => x[0] === page) || ["", ""])[1];
  app.innerHTML = skel();
  try { COURSES = await api("/courses"); await (PAGES[page] || PAGES.dashboard)(parts.slice(1)); } catch (e) { app.innerHTML = `<div class="card"><h2>Something went wrong</h2><p>${esc(e.message)}</p></div>`; }
  window.scrollTo(0, 0);
}
function authView() {
  $("#side").innerHTML = "";
  app.innerHTML = `<div class="card" style="max-width:420px;margin:50px auto"><div class="brand" style="color:var(--ink)"><span class="logo">SM</span><div><b>StudyMate AI</b><small style="color:var(--mut)">Study Smarter, Not Harder.</small></div></div>
  <p class="sub">Understand → Organize → Analyze → Practice → Evaluate → Improve</p>
  <label>Name (for sign up)</label><input id="nm" autocomplete="name"><label style="margin-top:8px">Email</label><input id="em" type="email" autocomplete="email"><label style="margin-top:8px">Password (8+ characters)</label><input id="pw" type="password" autocomplete="current-password">
  <div class="row" style="margin-top:14px"><button id="li">Log in</button><button class="ghost" id="su">Create account</button></div></div>`;
  const go = async p => { try { const r = await api(p, { json: { email: $("#em").value, password: $("#pw").value, name: $("#nm").value } }); TOKEN = r.token; localStorage.setItem("sm_token", TOKEN); ME = null; location.hash = "#/dashboard"; route(); } catch (e) { fail(e); } };
  $("#li").onclick = () => go("/login"); $("#su").onclick = () => go("/register"); $("#pw").onkeydown = e => { if (e.key === "Enter") go("/login"); };
}

/* ---------- dashboard ---------- */
PAGES.dashboard = async () => {
  const d = await api("/dashboard");
  app.innerHTML = `<h1>Welcome back, ${esc(d.name)}</h1><p class="sub">Everything below is computed from your own activity. Nothing is sample data.</p>
  <div class="stat"><div><b>${d.counts.documents}</b><span>documents</span></div><div><b>${d.counts.papers}</b><span>exam papers</span></div><div><b>${d.counts.evaluations}</b><span>answer evaluations</span></div><div><b>${d.due_cards}</b><span>flashcards due</span></div><div><b>${d.study_hours_30d}</b><span>study hours (30 days)</span></div><div><b>${d.consistency_days_30}/30</b><span>active days</span></div></div>
  <div class="col2"><div class="card"><h2>Recent documents</h2>${d.recent_docs.length ? d.recent_docs.map(x => `<p><a href="#/doc/${x.id}/notes">${esc(x.title)}</a> <span class="mut">${x.pages} pages</span></p>`).join("") : empty("Open a document and it will show here.")}<p><a href="#/library">Go to library →</a></p></div>
  <div class="card"><h2>Upcoming tasks</h2>${d.upcoming_tasks.length ? d.upcoming_tasks.map(t => `<p>${esc(t.day)} · ${esc(t.title)} <span class="mut">${t.minutes} min</span></p>`).join("") : empty("No planned tasks. <a href='#/planner'>Create a study plan</a>")}</div>
  <div class="card"><h2>Recommended revision</h2>${d.weak_topics.length ? d.weak_topics.map(t => `<p>${esc(t.topic)} ${badge(t.avg_pct + "% avg", t.avg_pct < 40 ? "bad" : "warn")}</p>`).join("") : empty("Weak topics appear after you evaluate a few answers.")}</div>
  <div class="card"><h2>Recent exam analysis</h2>${d.recent_exam.length ? d.recent_exam.map(p => `<p>${esc(p.title)} ${badge(p.exam_type)} ${badge(p.status, p.status === "ready" ? "ok" : "warn")}</p>`).join("") : empty("Upload past papers in <a href='#/exam'>Exam Pattern Intelligence</a>.")}</div>
  <div class="card"><h2>Recent answer evaluations</h2>${d.recent_evals.length ? d.recent_evals.map(e => `<p>${esc(e.question_text.slice(0, 70))} — <b>${e.total}/${e.max_marks}</b> ${badge(e.mode === "ai" ? "AI estimate" : "keyword estimate", e.mode === "ai" ? "" : "warn")}</p>`).join("") : empty("None yet. <a href='#/eval'>Evaluate an answer</a>")}</div></div>`;
};

/* ---------- library ---------- */
PAGES.library = async () => {
  const q = new URLSearchParams(location.hash.split("?")[1] || "");
  const qs = new URLSearchParams(); if (q.get("q")) qs.set("q", q.get("q")); if (q.get("c")) qs.set("course_id", q.get("c"));
  const docs = await api("/documents?" + qs.toString());
  app.innerHTML = `<h1>My Library</h1><p class="sub">Upload, organise by course, and search inside your documents.</p>
  <div class="card"><h2>Upload a PDF or DOCX</h2><div class="row"><div><label>PDF or DOCX file</label><input type="file" id="f" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"></div><div><label>Course</label>${sel("co", [["", "— none —"], ...COURSES.map(c => [c.id, c.name])], "")}</div><div><label>Category</label><input id="cat" placeholder="Lecture, Book, Paper…"></div>
  <div><label>Figure extraction</label>${sel("fo", [["important", "Important figures only"], ["all", "All figures"], ["diagrams", "Diagrams and flowcharts"], ["tables", "Tables and charts"], ["manual", "Manual selection"]], "important")}</div><div class="fit"><button id="up">Upload & analyse</button></div></div><div class="bar" id="pg" hidden><i style="width:0"></i></div>
  ${ME.ai ? "" : `<p class="mut">AI is not configured on this server (GEMINI_API_KEY). Notes and questions use limited offline mode.</p>`}</div>
  <div class="card"><div class="row"><div><label>Search titles and document text</label><input id="s" value="${esc(q.get("q") || "")}" placeholder="e.g. addressing mode"></div><div><label>Course</label>${sel("fc", [["", "All courses"], ...COURSES.map(c => [c.id, c.name])], q.get("c") || "")}</div><div class="fit"><button class="ghost" id="go">Search</button></div></div></div>
  <div class="card"><h2>${docs.length} document(s)</h2>${docs.length ? table(["Title", "Course", "Pages", "Status", ""], docs.map(d => [`<a href="#/doc/${d.id}/notes"><b>${esc(d.title)}</b></a><br><span class="mut">${esc(d.filename)} ${d.category ? "· " + esc(d.category) : ""}</span>`, esc((COURSES.find(c => c.id === d.course_id) || {}).name || "—"), d.pages, badge(d.status, d.status === "ready" ? "ok" : d.status === "error" ? "bad" : "warn") + (d.error ? `<br><span class="mut">${esc(d.error)}</span>` : ""), `<button class="sm danger" data-del="${d.id}">Delete</button>`])) : empty("No documents yet. Upload your first PDF above.")}</div>`;
  $("#go").onclick = () => location.hash = `#/library?q=${encodeURIComponent($("#s").value)}&c=${$("#fc").value}`;
  $$("[data-del]").forEach(b => b.onclick = async () => { if (await confirmBox("Delete this document? It disappears from your library.")) { await api("/documents/" + b.dataset.del, { method: "DELETE" }); route(); } });
  $("#up").onclick = async () => {
    const f = $("#f").files[0]; if (!f) return toast("Choose a PDF first"); dis("#up", true); $("#pg").hidden = false;
    try {
      const id = await uploadFile(f, p => $("#pg i").style.width = p + "%"); toast("Analysing the PDF… (long files can take a minute)");
      const fd = new FormData(); fd.append("upload_id", id); fd.append("fig_option", $("#fo").value); fd.append("category", $("#cat").value); if ($("#co").value) fd.append("course_id", $("#co").value);
      const r = await api("/documents", { form: fd }); location.hash = "#/doc/" + r.id + "/notes";
    } catch (e) { fail(e); } dis("#up", false);
  };
};

/* ---------- document workspace ---------- */
function viewPage(base, page, box, title) {
  const w = document.createElement("div"); w.innerHTML = `<h3>${esc(title || "Original page")} ${page}</h3><div class="pagewrap"><img alt="Original page ${page}" src="${tok(base)}"></div>`;
  const img = $("img", w); if (box) img.onload = () => { const s = 1.6 / img.naturalWidth * 100, t = 1.6 / img.naturalHeight * 100, h = document.createElement("div"); h.className = "hl"; Object.assign(h.style, { left: box[0] * s + "%", top: box[1] * t + "%", width: (box[2] - box[0]) * s + "%", height: (box[3] - box[1]) * t + "%" }); $(".pagewrap", w).append(h); };
  openModal(w);
}
const docPage = (id, p, box) => viewPage(`/documents/${id}/page/${p}.png`, p, box);
const TABS = [["notes", "Smart Notes"], ["figs", "Figures & Tables"], ["qgen", "Question Bank"], ["practice", "Practice test"], ["chat", "AI Tutor"], ["cards", "Flashcards"], ["map", "Mind map"], ["audio", "Listen"]];
PAGES.doc = async ([id, tab = "notes"]) => {
  const d = await api("/documents/" + id); const started = Date.now();
  app.innerHTML = `<h1>${esc(d.title)}</h1><p class="sub">${d.pages} pages · ${d.units.length} sections · ${d.figures.length} visuals detected ${d.course_id ? "· " + esc((COURSES.find(c => c.id === d.course_id) || {}).name || "") : ""} <button class="ghost sm" id="sess">Log 25 min study</button> <a class="mut" href="${tok("/documents/" + id + "/pdf")}" target="_blank">open original file</a></p>
  <div class="tabs">${TABS.map(([k, v]) => `<button data-t="${k}" class="${tab === k ? "on" : ""}">${v}</button>`).join("")}</div><div id="pane"></div>`;
  $$(".tabs button").forEach(b => b.onclick = () => location.hash = `#/doc/${id}/${b.dataset.t}`);
  $("#sess").onclick = async () => { await api("/sessions", { json: { minutes: 25, doc_id: +id } }); toast("25 minutes logged"); };
  await ({ notes: notesTab, figs: figsTab, qgen: qTab, practice: practiceTab, chat: chatTab, cards: cardsTab, map: mapTab, audio: audioTab }[tab] || notesTab)(d, $("#pane"));
};
function figCard(d, f) {
  const el = document.createElement("div"); el.className = "fig";
  el.innerHTML = `<img src="${tok("/figures/" + f.id + "/image")}" alt="${esc(f.caption || f.kind)}" loading="lazy"><small>${esc(f.caption || "Extracted " + f.kind)} — page ${f.page} <a href="#" data-v>View original page</a></small>`;
  $("[data-v]", el).onclick = e => { e.preventDefault(); docPage(d.id, f.page, [f.x0, f.y0, f.x1, f.y1]); }; return el;
}
async function notesTab(d, pane) {
  const isPdf = (d.filename || "").toLowerCase().endsWith(".pdf");
  const langLabel = { english: "Simple English", bangla: "বাংলা (Bangla)", bilingual: "Bilingual" };
  pane.innerHTML = `<div class="card"><h2>Generate AI Smart Notes</h2>
  ${ME.ai ? "" : `<div class="note"><blockquote><b>AI Configuration Error:</b> <code>GEMINI_API_KEY</code> is not configured on the server. Set a valid <code>GEMINI_API_KEY</code> to generate AI Smart Notes.</blockquote></div>`}
  <div class="row"><div><label>Mode</label>${sel("mode", [["quick", "Concise revision"], ["short", "Short notes"], ["medium", "Medium study notes"], ["detailed", "Detailed study notes"], ["chapter", "Topic-wise notes"], ["exam", "Exam-focused notes"]], "medium")}</div>
  <div><label>Language</label>${sel("lang", [["english", "Simple English"], ["bangla", "বাংলা (Bangla)"], ["bilingual", "Bilingual (English + Bangla)"]], "english")}</div><div class="fit chips"><label><input type="checkbox" id="simple"> Extra-simple language</label></div><div class="fit"><button id="gen" ${ME.ai ? "" : "disabled"}>Generate Notes</button></div></div>
  <details id="sections-picker" style="margin-top:8px"><summary class="mut">Choose sections (${d.units.length})</summary><div class="chips">${d.units.map(u => `<label><input type="checkbox" class="us" value="${u.id}" checked> ${esc(u.title.slice(0, 44))} <span class="mut">p.${u.page_start}</span></label>`).join("")}</div></details></div><div id="nl">${skel()}</div>`;
  async function startGen(opts) {
    try { const n = await api(`/documents/${d.id}/notes`, { json: opts }); await load(); drive(n.id); } catch (e) { fail(e); }
  }
  $("#gen").onclick = () => {
    const ids = $$(".us:checked", pane).map(x => +x.value);
    if ($("#mode").value !== "quick" && !ids.length) return toast("Choose at least one section");
    startGen({ mode: $("#mode").value, language: $("#lang").value, simple: $("#simple").checked, unit_ids: ids.length === d.units.length ? null : ids });
  };
  $("#mode").onchange = () => { $("#sections-picker").hidden = $("#mode").value === "quick"; };
  async function drive(nid) { dis("#gen", true); try { for (; ;) { const s = await api(`/notes/${nid}/step`, { method: "POST" }); await load(); if (s.status !== "processing") { if (s.status === "error") toast(s.error); break; } } } catch (e) { fail(e); } finally { if (ME.ai) dis("#gen", false); } }
  function linkCitations(el) {
    el.innerHTML = el.innerHTML.replace(/\[Source:\s*Pages?\s*(\d+)(?:\s*[-–]\s*(\d+))?\]/gi, (m, p1) =>
      isPdf ? `<a href="#" class="cite" data-pg="${p1}">${m}</a>` : `<span class="cite">${m}</span>`
    );
    if (isPdf) $$("[data-pg]", el).forEach(a => a.onclick = e => { e.preventDefault(); docPage(d.id, +a.dataset.pg); });
  }
  async function load() {
    const notes = await api(`/documents/${d.id}/notes`), box = $("#nl"); box.innerHTML = notes.length ? "" : empty("No notes yet. Pick a mode and press Generate Notes.");
    notes.forEach(n => {
      const c = document.createElement("div"); c.className = "card note";
      c.innerHTML = `<div class="row" style="align-items:center"><div><b>${esc(n.mode)}</b> · ${esc(langLabel[n.language] || n.language)}${n.simple ? " · extra-simple" : ""} ${badge(n.status, n.status === "ready" ? "ok" : n.status === "error" ? "bad" : "warn")} ${n.status === "processing" ? `<span class="mut">${n.done}/${n.total} sections</span>` : ""}</div><div class="fit"><button class="sm ghost" data-r>Resume</button> <button class="sm ghost" data-t>Collapse all</button> <button class="sm ghost" data-c>Copy</button> <button class="sm ghost" data-g>Regenerate</button> <button class="sm ghost" data-p>Print / PDF</button> <button class="sm ghost" data-m>Markdown</button> <button class="sm danger" data-x>Delete</button></div></div>${n.error ? `<p class="mut" style="color:var(--bad)">${esc(n.error)}</p>` : ""}`;
      $("[data-r]", c).hidden = n.status !== "processing"; $("[data-r]", c).onclick = () => drive(n.id);
      $("[data-x]", c).onclick = async () => { try { await api("/notes/" + n.id, { method: "DELETE" }); await load(); } catch (e) { fail(e); } };
      $("[data-g]", c).onclick = () => startGen({ mode: n.mode, language: n.language, simple: !!n.simple, unit_ids: n.content.map(b => b.unit_id).filter(Boolean).length ? n.content.map(b => b.unit_id).filter(Boolean) : null });
      const body = document.createElement("div"); c.append(body);
      n.content.forEach(b => {
        const det = document.createElement("details"); det.className = "note-sec"; det.open = true;
        const pg = b.page_start ? ` <small class="mut">[Source: Page${b.page_end > b.page_start ? "s " + b.page_start + "–" + b.page_end : " " + b.page_start}]</small>` : "";
        det.innerHTML = `<summary><h2>${esc(b.title)}${pg}</h2></summary><div class="sec-body"></div>`;
        const sb = $(".sec-body", det); sb.append(md(b.md)); linkCitations(sb);
        d.figures.filter(f => f.selected && b.unit_id && f.unit_id === b.unit_id).forEach(f => sb.append(figCard(d, f)));
        body.append(det);
      });
      math(body);
      $("[data-t]", c).onclick = e => {
        const secs = $$(".note-sec", body), allOpen = secs.every(s => s.open);
        secs.forEach(s => s.open = !allOpen);
        e.target.textContent = allOpen ? "Expand all" : "Collapse all";
      };
      const fullMd = () => n.content.map(b => `# ${b.title}\n\n${b.page_start ? `_Source: page${b.page_end > b.page_start ? "s " + b.page_start + "–" + b.page_end : " " + b.page_start}_\n\n` : ""}${b.md}`).join("\n\n");
      $("[data-c]", c).onclick = async () => { try { await navigator.clipboard.writeText(fullMd()); toast("Notes copied to clipboard"); } catch { toast("Copy failed"); } };
      $("[data-p]", c).onclick = () => { const w = window.open("", "_blank"); w.document.write(`<title>${esc(d.title)}</title><meta charset="utf-8"><style>body{font:15px/1.65 Inter,sans-serif;max-width:820px;margin:24px auto;color:#111}h1,h2,h3{margin:16px 0 8px}img{max-width:100%}blockquote{background:#fff8e6;border-left:4px solid #e0a526;margin:8px 0;padding:4px 12px}table{border-collapse:collapse;width:100%;margin:10px 0}td,th{border:1px solid #ccc;padding:6px 10px;text-align:left}th{background:#f5f5f5}</style><link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.9/dist/katex.min.css">` + body.innerHTML); w.document.close(); setTimeout(() => w.print(), 800); };
      $("[data-m]", c).onclick = () => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([fullMd()], { type: "text/markdown" })); a.download = d.title + "-notes.md"; a.click(); };
      box.append(c);
    });
    return notes;
  }
  const existing = await load(), pend = existing.find(n => n.status === "processing"); if (pend) drive(pend.id);
}
function figsTab(d, pane) {
  pane.innerHTML = `<div class="card"><div class="row" style="align-items:center"><div><b>${d.figures.length}</b> visuals detected. Tick the ones that matter — not every image is an academic figure.</div><div class="fit">${sel("kf", [["", "All types"], "diagram", "table", "image", "manual"], "")}</div><div class="fit"><button id="man">+ Select a figure manually</button></div></div></div><div class="grid" id="g"></div>`;
  const draw = () => { const g = $("#g"); g.innerHTML = d.figures.length ? "" : empty("No figures detected in this PDF."); d.figures.filter(f => !$("#kf").value || f.kind === $("#kf").value).forEach(f => { const c = document.createElement("div"); c.className = "card"; c.innerHTML = `<img src="${tok("/figures/" + f.id + "/image")}" alt="${esc(f.caption || f.kind)}" style="max-width:100%;max-height:190px;display:block;margin:auto;background:#fff" loading="lazy"><p class="mut">${badge(f.kind)} page ${f.page} · ${f.width}×${f.height}px<br>${esc(f.caption || "No caption found")}</p><label style="display:flex;gap:6px;align-items:center"><input type="checkbox" ${f.selected ? "checked" : ""}> Use in notes</label><button class="sm ghost" data-v>View original page</button>`; $("input", c).onchange = async e => { f.selected = e.target.checked ? 1 : 0; await api("/figures/" + f.id, { method: "PATCH", json: { selected: e.target.checked } }); }; $("[data-v]", c).onclick = () => docPage(d.id, f.page, [f.x0, f.y0, f.x1, f.y1]); g.append(c); }); };
  $("#kf").onchange = draw; draw();
  $("#man").onclick = async () => {
    const p = +(await askBox(`Page number (1–${d.pages})`, "1")); if (!(p >= 1 && p <= d.pages)) return;
    const w = document.createElement("div"); w.innerHTML = `<h3>Drag a box around the figure on page ${p}</h3><div class="pagewrap" style="cursor:crosshair"><img draggable="false" alt="page" src="${tok(`/documents/${d.id}/page/${p}.png`)}"></div><p><button id="sv" disabled>Save figure</button></p>`; openModal(w);
    const pw = $(".pagewrap", w), img = $("img", w); let st = null, box = null, el = null;
    const pos = e => { const r = img.getBoundingClientRect(); const pt = e.touches ? e.touches[0] : e; return [Math.min(Math.max(pt.clientX - r.left, 0), r.width), Math.min(Math.max(pt.clientY - r.top, 0), r.height)]; };
    pw.onpointerdown = e => { st = pos(e); el?.remove(); el = document.createElement("div"); el.className = "sel"; pw.append(el); pw.setPointerCapture(e.pointerId); };
    pw.onpointermove = e => { if (!st) return; const c = pos(e); box = [Math.min(st[0], c[0]), Math.min(st[1], c[1]), Math.max(st[0], c[0]), Math.max(st[1], c[1])]; Object.assign(el.style, { left: box[0] + "px", top: box[1] + "px", width: box[2] - box[0] + "px", height: box[3] - box[1] + "px" }); };
    pw.onpointerup = () => { st = null; $("#sv").disabled = !(box && box[2] - box[0] > 10 && box[3] - box[1] > 10); };
    $("#sv").onclick = async () => { const k = img.naturalWidth / img.clientWidth / 1.6, cap = await askBox("Caption (optional)", ""); try { await api(`/documents/${d.id}/figures`, { json: { page: p, x0: box[0] * k, y0: box[1] * k, x1: box[2] * k, y1: box[3] * k, caption: cap } }); closeModal(); toast("Figure saved"); route(); } catch (e) { fail(e); } };
  };
}
const QT = { mcq: "MCQ", short: "Short", broad: "Broad", long: "Long", truefalse: "True/False", fillblank: "Fill in the blanks", analytical: "Analytical", scenario: "Scenario-based", numerical: "Numerical" };
function qCard(q, d, reload) {
  const c = document.createElement("article"); c.className = "qb-question-card";
  const typeClass = QT[q.qtype] ? `qb-${q.qtype}` : "qb-other", difficulty = ["easy", "medium", "hard"].includes(q.difficulty) ? q.difficulty : "medium";
  c.innerHTML = `<div class="qb-question-head"><div class="qb-question-label">${badge(QT[q.qtype] || q.qtype, `qb-type ${typeClass}`)} ${badge(difficulty, `qb-difficulty qb-diff-${difficulty}`)} ${q.topic ? badge(q.topic, "qb-topic-badge") : ""}</div>
    <span class="qb-difficulty-meter ${difficulty}" aria-label="${difficulty} difficulty">${difficulty === "hard" ? "▮▮▮▮" : difficulty === "easy" ? "▮▮" : "▮▮▮"} <small>${difficulty}</small></span></div>
    <p class="qb-question-text">${esc(q.question)}</p>
    ${q.options && q.options.length ? `<ol class="qb-options" type="A">${q.options.map(o => `<li>${esc(o)}</li>`).join("")}</ol>` : ""}
    <p class="qb-source">▧ &nbsp; ${esc(q.doc || d.title || "Study document")}${q.page ? ` · Page ${q.page}` : ""}${q.source === "offline" ? " · Offline generated" : ""}</p>
    <details class="qb-answer"><summary>◉ &nbsp; Preview answer & explanation</summary><div>${q.answer ? `<p><b>Answer:</b> ${esc(q.answer)}</p>` : `<p class="mut">No answer is saved for this question.</p>`}${q.explanation ? `<p class="mut">${esc(q.explanation)}</p>` : ""}</div></details>
    <div class="qb-actions"><button class="sm ghost" data-copy>Copy</button><a class="sm ghost" href="#/doc/${q.doc_id || d.id}/practice">▶ Practice</a><button class="sm ghost" data-e>Edit</button><button class="sm ghost" data-ev>Evaluate my answer</button><button class="sm ghost danger" data-x>Delete</button></div>`;
  $("[data-x]", c).onclick = async () => { if (!await confirmBox("Delete this question?")) return; try { await api("/questions/" + q.id, { method: "DELETE" }); await reload(); toast("Question deleted"); } catch (e) { fail(e); } };
  $("[data-ev]", c).onclick = () => { sessionStorage.setItem("sm_eval_q", JSON.stringify({ bank_question_id: q.id, text: q.question, course_id: d.course_id })); location.hash = "#/eval"; };
  $("[data-e]", c).onclick = async () => { const nq = await askBox("Question", q.question); if (nq === null) return; const na = await askBox("Answer", q.answer); if (na === null) return; try { await api("/questions/" + q.id, { method: "PUT", json: { question: nq, answer: na, explanation: q.explanation } }); await reload(); toast("Question updated"); } catch (e) { fail(e); } };
  $("[data-copy]", c).onclick = async () => { try { await navigator.clipboard.writeText(`${q.question}${q.options?.length ? "\n" + q.options.map((o, i) => `${String.fromCharCode(65 + i)}. ${o}`).join("\n") : ""}${q.answer ? `\nAnswer: ${q.answer}` : ""}`); toast("Question copied"); } catch { toast("Copy failed"); } };
  return c;
}
async function qTab(d, pane) {
  pane.innerHTML = `<div class="card"><h2>Generate questions</h2><div class="chips">${Object.entries(QT).map(([k, v]) => `<label><input type="checkbox" class="qt" value="${k}" ${k === "mcq" ? "checked" : ""}> ${v}</label>`).join("")}</div><div class="row" style="margin-top:8px"><div><label>Number</label><input id="qn" type="number" min="1" max="50" value="10"></div><div><label>Difficulty</label>${sel("qd", ["easy", "medium", "hard", "mixed"], "medium")}</div><div class="fit chips"><label><input type="checkbox" id="qa" checked> Answers</label><label><input type="checkbox" id="qe" checked> Explanations</label></div></div>
  <details style="margin-top:8px"><summary class="mut">Chapters / topics</summary><div class="chips">${d.units.map(u => `<label><input type="checkbox" class="qu" value="${u.id}" checked> ${esc(u.title.slice(0, 44))}</label>`).join("")}</div></details><p><button id="qg">Generate</button></p></div><div id="ql"></div>`;
  $("#qg").onclick = async () => { const ids = $$(".qu:checked", pane).map(x => +x.value); dis("#qg", true); try { const r = await api(`/documents/${d.id}/questions`, { json: { types: $$(".qt:checked", pane).map(x => x.value), count: +$("#qn").value, difficulty: $("#qd").value, unit_ids: ids.length === d.units.length ? null : ids, answers: $("#qa").checked, explanations: $("#qe").checked } }); toast(`${r.created} questions (${r.source})`); load(); } catch (e) { fail(e); } dis("#qg", false); };
  async function load() { const qs = await api(`/documents/${d.id}/questions`); $("#ql").innerHTML = `<h3>Saved questions (${qs.length})</h3>`; qs.forEach(q => $("#ql").append(qCard(q, d, load))); if (!qs.length) $("#ql").insertAdjacentHTML("beforeend", empty("No questions yet.")); }
  load();
}
async function practiceTab(d, pane) {
  const qs = (await api(`/documents/${d.id}/questions`)).reverse(); if (!qs.length) { pane.innerHTML = empty("Generate questions first (Question Bank tab)."); return; }
  let score = 0, tried = 0; pane.innerHTML = `<div class="card"><b>Practice test</b> — <span id="sc">0 / 0 auto-graded correct</span><p class="mut">MCQ and True/False are graded for you. For written questions, answer, then reveal the model answer — or use "Evaluate my answer".</p></div><div id="pq"></div>`;
  qs.forEach((q, i) => { const c = document.createElement("div"); c.className = "q"; c.innerHTML = `<b>Q${i + 1}.</b> ${badge(QT[q.qtype] || q.qtype)}<p>${esc(q.question)}</p>`;
    const reveal = () => { if (q.answer) c.insertAdjacentHTML("beforeend", `<p><b>Answer:</b> ${esc(q.answer)}${q.explanation ? `<br><span class="mut">${esc(q.explanation)}</span>` : ""}</p>`); };
    const grade = async (ok, el) => { if (c.dataset.done) return; c.dataset.done = 1; tried++; if (ok) score++; el.classList.add(ok ? "right" : "wrong"); $("#sc").textContent = `${score} / ${tried} auto-graded correct`; reveal(); api("/quiz-attempts", { json: { question_id: q.id, correct: ok } }).catch(() => { }); };
    if (q.qtype === "mcq" && q.options.length && q.answer) q.options.forEach(o => { const l = document.createElement("label"); l.className = "opt"; l.textContent = o; l.onclick = () => grade(o.trim() === q.answer.trim(), l); c.append(l); });
    else if (q.qtype === "truefalse" && q.answer) ["True", "False"].forEach(o => { const l = document.createElement("label"); l.className = "opt"; l.textContent = o; l.onclick = () => grade(o.toLowerCase() === q.answer.trim().toLowerCase(), l); c.append(l); });
    else { c.insertAdjacentHTML("beforeend", `<textarea placeholder="Your answer…"></textarea><button class="sm ghost">Show answer</button>`); $("button", c).onclick = e => { e.target.remove(); reveal(); }; }
    $("#pq").append(c); });
}
async function chatTab(d, pane, docIds) {
  const ids = docIds || [d.id]; const cs = (await api("/conversations")).filter(c => JSON.stringify(JSON.parse(c.doc_ids).sort()) === JSON.stringify([...ids].sort()));
  let cid = cs[0] && cs[0].id;
  pane.innerHTML = `<div class="card"><div class="chat" id="ch" aria-live="polite"></div><div class="row" style="margin-top:8px"><div><textarea id="msg" style="min-height:48px" placeholder="Ask about your document…"></textarea></div><div class="fit"><button id="snd">Ask</button><br><button class="ghost sm" id="new" style="margin-top:6px">New chat</button></div></div><p class="mut">Answers use only your uploaded documents. Unverifiable answers are flagged. Click a citation to open the original page.</p></div>`;
  const draw = async () => { const ch = $("#ch"); ch.innerHTML = ""; if (!cid) { ch.innerHTML = empty("Ask your first question."); return; } const c = await api("/conversations/" + cid); c.messages.forEach(m => addMsg(m.role, m.content, m.citations, m.verified)); ch.scrollTop = 1e9; };
  function addMsg(role, text, cites = [], verified = 1) { const m = document.createElement("div"); m.className = "msg " + role; m.append(md(text)); if (role === "assistant") { if (!verified) m.insertAdjacentHTML("beforeend", `<p>${badge("Not verified from your documents", "warn")}</p>`); cites.forEach(c => { const a = document.createElement("a"); a.className = "cite"; a.href = "#"; a.textContent = `[S${c.n}] ${c.doc} p.${c.page}`; a.title = c.text; a.onclick = e => { e.preventDefault(); docPage(c.doc_id, c.page); }; m.append(a); }); } math(m); $("#ch").append(m); }
  $("#snd").onclick = async () => { const t = $("#msg").value.trim(); if (!t) return; dis("#snd", true); try { if (!cid) cid = (await api("/conversations", { json: { doc_ids: ids } })).id; if ($(".empty", $("#ch"))) $("#ch").innerHTML = ""; addMsg("user", t); $("#msg").value = ""; const r = await api(`/conversations/${cid}/messages`, { json: { message: t } }); addMsg("assistant", r.answer, r.citations, r.verified); $("#ch").scrollTop = 1e9; } catch (e) { fail(e); } dis("#snd", false); };
  $("#new").onclick = () => { cid = null; draw(); }; $("#msg").onkeydown = e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) $("#snd").click(); }; draw();
}
async function cardsTab(d, pane) {
  pane.innerHTML = `<div class="card"><div class="row" style="align-items:center"><div>Generate flashcards from this document (definitions, formulas, Q&A).</div><div class="fit"><input id="cn" type="number" value="15" min="1" max="40" style="width:80px"></div><div class="fit"><button id="cg">Generate</button></div></div></div><div id="cl"></div>`;
  $("#cg").onclick = async () => { try { const r = await api(`/documents/${d.id}/flashcards`, { json: { count: +$("#cn").value } }); toast(`${r.created} cards (${r.source})`); load(); } catch (e) { fail(e); } };
  const load = async () => { const cs = await api(`/flashcards?doc_id=${d.id}`); $("#cl").innerHTML = cs.length ? table(["Type", "Front", "Back", "Due", ""], cs.map(c => [badge(c.kind), esc(c.front), esc(c.back), esc(c.due), `<button class="sm danger" data-d="${c.id}">✕</button>`])) : empty("No cards yet."); $$("[data-d]").forEach(b => b.onclick = async () => { await api("/flashcards/" + b.dataset.d, { method: "DELETE" }); load(); }); }; load();
}
function mmHtml(n, root) { const ch = n.children || []; return ch.length ? `<details ${root ? "open" : ""}><summary>${esc(n.label)} ${n.summary ? `<span class="mut">${esc(n.summary)}</span>` : ""}</summary><ul>${ch.map(c => `<li>${mmHtml(c)}</li>`).join("")}</ul></details>` : `<span class="lf"><b>${esc(n.label)}</b> ${n.summary ? `<span class="mut">${esc(n.summary)}</span>` : ""}</span>`; }
async function mapTab(d, pane) {
  pane.innerHTML = `<div class="card"><button id="mg">Generate mind map</button> <span class="mut">AI-generated from your text; it is not an original figure from the PDF.</span></div><div id="ml"></div>`;
  const load = async () => { const ms = await api(`/documents/${d.id}/mindmaps`); $("#ml").innerHTML = ms.length ? "" : empty("No mind map yet."); ms.forEach(m => { const c = document.createElement("div"); c.className = "card mm"; c.innerHTML = `<div class="row" style="align-items:center"><div>${badge(m.source === "ai" ? "AI-generated diagram" : "Built from document headings", "warn")} <span class="mut">${esc(m.created)}</span></div><div class="fit"><button class="sm ghost" data-j>Export JSON</button> <button class="sm ghost" data-s>Export SVG</button> <button class="sm danger" data-x>Delete</button></div></div>${mmHtml(m.tree.root, true)}${(m.tree.relations || []).length ? "<h3>Relations</h3>" + m.tree.relations.map(r => `<p class="mut">${esc(r.from)} → ${esc(r.to)}: ${esc(r.label || "")}</p>`).join("") : ""}`;
    $("[data-x]", c).onclick = async () => { await api("/mindmaps/" + m.id, { method: "DELETE" }); load(); };
    $("[data-j]", c).onclick = () => dl(JSON.stringify(m.tree, null, 2), d.title + "-mindmap.json", "application/json");
    $("[data-s]", c).onclick = () => { let y = 20, out = ""; const walk = (n, x) => { out += `<text x="${x}" y="${y}" font-size="13" font-family="sans-serif">${x ? "└ " : ""}${esc(n.label)}</text>`; y += 20; (n.children || []).forEach(k => walk(k, x + 22)); }; walk(m.tree.root, 8); dl(`<svg xmlns="http://www.w3.org/2000/svg" width="700" height="${y + 10}"><rect width="100%" height="100%" fill="white"/>${out}</svg>`, d.title + "-mindmap.svg", "image/svg+xml"); };
    $("#ml").append(c); }); };
  $("#mg").onclick = async () => { dis("#mg", true); try { await api(`/documents/${d.id}/mindmap`, { method: "POST" }); load(); } catch (e) { fail(e); } dis("#mg", false); }; load();
}
function dl(text, name, type) { const url = URL.createObjectURL(new Blob([text], { type })), a = document.createElement("a"); a.href = url; a.download = name; a.style.position = "fixed"; a.style.left = "-9999px"; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
async function audioTab(d, pane) {
  const notes = (await api(`/documents/${d.id}/notes`)).filter(n => n.status === "ready" && n.content.length);
  if (!("speechSynthesis" in window)) { pane.innerHTML = empty("Your browser has no text-to-speech."); return; }
  if (!notes.length) { pane.innerHTML = empty("Generate notes first, then listen to them here."); return; }
  pane.innerHTML = `<div class="card"><div class="row"><div><label>Notes</label>${sel("an", notes.map(n => [n.id, `${n.mode} · ${n.language}`]), notes[0].id)}</div><div class="fit"><label>Speed</label>${sel("sp", ["0.75", "1", "1.25", "1.5", "2"], "1")}</div><div class="fit"><label>Voice</label><select id="vc"></select></div></div><p><button id="pl">▶ Play</button> <button class="ghost" id="pa">⏸ Pause</button> <button class="ghost" id="st">⏹ Stop</button></p><div class="bar"><i id="pgs" style="width:0"></i></div><p class="mut" id="now"></p><p class="mut">Bangla needs a Bangla voice installed in your browser/OS. If none is listed, the browser will read it with a default voice.</p></div>`;
  const voices = () => { $("#vc").innerHTML = speechSynthesis.getVoices().map((v, i) => `<option value="${i}">${esc(v.name)} (${esc(v.lang)})</option>`).join(""); }; voices(); speechSynthesis.onvoiceschanged = voices;
  let parts = [], idx = 0, nid = 0;
  async function load() { nid = +$("#an").value; const s = await api(`/notes/${nid}/script`); parts = s.parts; const p = await api(`/notes/${nid}/audio-progress`); idx = Math.min(p.position, parts.length - 1); show(); }
  const show = () => { $("#pgs").style.width = pct(idx, parts.length) + "%"; $("#now").textContent = parts.length ? `Section ${idx + 1} of ${parts.length}: ${parts[idx].slice(0, 60)}…` : ""; };
  function speak() { if (idx >= parts.length) { idx = 0; api(`/notes/${nid}/audio-progress`, { method: "PUT", json: { position: 0, seconds: 0 } }); show(); return; } const u = new SpeechSynthesisUtterance(parts[idx]); u.rate = +$("#sp").value; const v = speechSynthesis.getVoices()[+$("#vc").value]; if (v) { u.voice = v; u.lang = v.lang; } u.onend = () => { idx++; api(`/notes/${nid}/audio-progress`, { method: "PUT", json: { position: idx, seconds: 0 } }); show(); if (idx < parts.length && !stopped) speak(); }; speechSynthesis.speak(u); show(); }
  let stopped = true; $("#pl").onclick = () => { speechSynthesis.cancel(); stopped = false; speak(); }; $("#pa").onclick = () => speechSynthesis.paused ? speechSynthesis.resume() : speechSynthesis.pause(); $("#st").onclick = () => { stopped = true; speechSynthesis.cancel(); }; $("#an").onchange = () => { stopped = true; speechSynthesis.cancel(); load(); }; load();
  window.addEventListener("hashchange", () => speechSynthesis.cancel(), { once: true });
}

/* ---------- pickers that lead into the document workspace ---------- */
async function picker(title, sub, tab) {
  const docs = (await api("/documents")).filter(d => d.status === "ready");
  app.innerHTML = `<h1>${title}</h1><p class="sub">${sub}</p><div class="card">${docs.length ? table(["Document", "Pages", ""], docs.map(d => [esc(d.title), d.pages, `<a href="#/doc/${d.id}/${tab}"><button class="sm">Open</button></a>`])) : empty("Upload a PDF in <a href='#/library'>My Library</a> first.")}</div>`;
}
PAGES.notes = async () => {
  let docs = [], requestId = 0, uploadBusy = false, view = "grid", debounce = 0;
  app.innerHTML = `<section class="sn-hero">
    <div class="sn-hero-copy">
      <span class="sn-kicker">YOUR STUDY WORKSPACE</span>
      <h1>Smart <span>Notes</span> <i aria-hidden="true">✧</i></h1>
      <p>Turn your documents into clear, page-cited notes. Upload a PDF or DOCX to get started.</p>
      <div class="sn-hero-actions"><button id="sn-upload">⇧ &nbsp; Upload document</button><button class="ghost" id="sn-browse">▱ &nbsp; Browse files</button></div>
      <input id="sn-file" type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" hidden>
      <details class="sn-options"><summary>Course and category (optional)</summary><div class="row"><div><label for="sn-course">Course</label>${sel("sn-course", [["", "— none —"], ...COURSES.map(c => [c.id, c.name])], "")}</div><div><label for="sn-category">Category</label><input id="sn-category" maxlength="60" placeholder="Lecture, book, class notes…"></div></div></details>
      <div id="sn-progress" class="sn-progress" hidden><span id="sn-progress-label">Preparing upload…</span><div class="bar"><i style="width:0"></i></div></div>
    </div>
    <div class="sn-illustration" aria-hidden="true"><div class="sn-sparkle">✦</div><div class="sn-book sn-book-back"></div><div class="sn-book sn-book-mid"></div><div class="sn-book sn-book-front"><span>✧</span></div><div class="sn-paper"><b>≡</b><i></i><i></i><i></i></div><div class="sn-pen"></div></div>
  </section>
  <section class="sn-documents">
    <div class="sn-section-head"><div class="sn-section-title"><span class="sn-section-icon">▤</span><div><h2>Your documents</h2><p class="mut" id="sn-count">Loading documents…</p></div></div>
      <div class="sn-controls"><label class="sn-search"><span aria-hidden="true">⌕</span><input id="sn-search" type="search" placeholder="Search title, topic, or subject…" aria-label="Search documents"></label>
      <label class="sn-sort-label">Sort by ${sel("sn-sort", [["recent", "Recently added"], ["opened", "Recently opened"], ["title", "Title A–Z"], ["pages", "Most pages"]], "recent")}</label>
      <div class="sn-view-toggle" role="group" aria-label="Document display"><button class="ghost on" id="sn-grid" aria-label="Grid view" aria-pressed="true">▦</button><button class="ghost" id="sn-list" aria-label="List view" aria-pressed="false">☷</button></div></div>
    </div>
    <div id="sn-docs" class="sn-docs"></div>
  </section>
  <section class="sn-features" aria-label="Smart Notes features">
    <article><span class="sn-feature-icon sn-feature-ai">✦</span><div><b>AI-powered summaries</b><p>Choose concise, detailed, topic-wise, or exam-focused notes.</p></div></article>
    <article><span class="sn-feature-icon sn-feature-cite">◎</span><div><b>Page-linked sources</b><p>Jump from a note citation straight to its source page.</p></div></article>
    <article><span class="sn-feature-icon sn-feature-study">▥</span><div><b>Study tools included</b><p>Create questions, flashcards, mind maps, and audio notes.</p></div></article>
    <article><span class="sn-feature-icon sn-feature-private">✓</span><div><b>Your private library</b><p>Your documents and notes are available only in your account.</p></div></article>
  </section>`;

  const docsBox = $("#sn-docs");
  function drawDocs() {
    const sort = $("#sn-sort").value;
    const items = [...docs].sort((a, b) => sort === "title" ? a.title.localeCompare(b.title) :
      sort === "pages" ? (b.pages || 0) - (a.pages || 0) :
      sort === "opened" ? String(b.last_opened || "").localeCompare(String(a.last_opened || "")) :
      String(b.created || "").localeCompare(String(a.created || "")));
    $("#sn-count").textContent = `${items.length} document${items.length === 1 ? "" : "s"}`;
    docsBox.classList.toggle("is-list", view === "list");
    docsBox.innerHTML = items.length ? items.map(d => {
      const isDocx = (d.filename || "").toLowerCase().endsWith(".docx");
      const statusClass = d.status === "ready" ? "ok" : d.status === "error" ? "bad" : "warn";
      const originalUrl = tok(isDocx ? `/documents/${d.id}/download` : `/documents/${d.id}/pdf`);
      const uploaded = d.created ? new Date(d.created).toLocaleDateString() : "";
      return `<article class="sn-doc-card">
        <div class="sn-doc-main"><div class="sn-file-icon ${isDocx ? "docx" : ""}"><span>${isDocx ? "DOCX" : "PDF"}</span></div>
          <div class="sn-doc-info"><div class="sn-doc-title">${esc(d.title)}</div><div class="sn-doc-meta">${d.pages || 0} pages${uploaded ? ` · Added ${esc(uploaded)}` : ""}${d.error ? ` · ${esc(d.error)}` : ""}</div>
            <div class="sn-tags">${d.category ? badge(d.category) : ""}${d.course_id ? badge((COURSES.find(c => c.id === d.course_id) || {}).name || "Course", "sn-course-tag") : ""}${badge(d.status, statusClass)}</div>
          </div>
        </div><div class="sn-doc-actions"><a class="sn-action-primary ${d.status !== "ready" ? "disabled" : ""}" ${d.status === "ready" ? `href="#/doc/${d.id}/notes"` : 'aria-disabled="true" tabindex="-1"'}>♧ &nbsp; Open notes</a>
          <a class="sn-action ghost" href="${originalUrl}" target="_blank" rel="noopener">${isDocx ? "Open DOCX" : "Preview"}</a>
          <a class="sn-action ghost" href="${tok(`/documents/${d.id}/download`)}">↓ &nbsp; Download</a>
          <button class="sn-action ghost danger" data-sn-delete="${d.id}" aria-label="Delete ${esc(d.title)}">Delete</button>
        </div></article>`;
    }).join("") : `<div class="empty sn-empty">${$("#sn-search").value ? "No documents match that search. Try another title, topic, or subject." : `Your library is empty. Upload a PDF or DOCX above to create your first set of Smart Notes.`}</div>`;
    $$("[data-sn-delete]", docsBox).forEach(b => b.onclick = async () => {
      if (!await confirmBox("Delete this document? It disappears from your library.")) return;
      try { await api("/documents/" + b.dataset.snDelete, { method: "DELETE" }); await loadDocs(); toast("Document deleted"); } catch (e) { fail(e); }
    });
  }
  async function loadDocs() {
    const currentRequest = ++requestId, params = new URLSearchParams(), query = $("#sn-search").value.trim();
    if (query) params.set("q", query);
    try {
      const result = await api("/documents" + (params.size ? "?" + params.toString() : ""));
      if (currentRequest !== requestId) return;
      docs = result;
      drawDocs();
    } catch (e) {
      if (currentRequest !== requestId) return;
      docsBox.innerHTML = `<div class="empty sn-empty">Could not load documents: ${esc(e.message)}</div>`;
      $("#sn-count").textContent = "Unable to load documents";
    }
  }
  async function uploadSelected(file) {
    if (!file || uploadBusy) return;
    uploadBusy = true; dis("#sn-upload", true); dis("#sn-browse", true);
    const progress = $("#sn-progress"), bar = $(".bar i", progress);
    progress.hidden = false; $("#sn-progress-label").textContent = `Uploading ${file.name}…`; bar.style.width = "0%";
    try {
      const uploadId = await uploadFile(file, p => { bar.style.width = p + "%"; });
      $("#sn-progress-label").textContent = "Analysing document…";
      const form = new FormData(); form.append("upload_id", uploadId); form.append("category", $("#sn-category").value.trim());
      if ($("#sn-course").value) form.append("course_id", $("#sn-course").value);
      const result = await api("/documents", { form }), doc = await api("/documents/" + result.id);
      if (doc.status === "ready") { location.hash = `#/doc/${result.id}/notes`; return; }
      toast(doc.error || "Document was uploaded but could not be analysed. Check its status in your library.");
      $("#sn-search").value = "";
      await loadDocs();
    } catch (e) { fail(e); }
    finally {
      uploadBusy = false; dis("#sn-upload", false); dis("#sn-browse", false); progress.hidden = true; $("#sn-file").value = "";
    }
  }
  $("#sn-upload").onclick = () => $("#sn-file").click();
  $("#sn-browse").onclick = () => $("#sn-file").click();
  $("#sn-file").onchange = () => uploadSelected($("#sn-file").files[0]);
  $("#sn-search").oninput = () => { clearTimeout(debounce); debounce = setTimeout(loadDocs, 250); };
  $("#sn-search").onkeydown = e => { if (e.key === "Enter") { clearTimeout(debounce); loadDocs(); } };
  $("#sn-sort").onchange = drawDocs;
  $("#sn-grid").onclick = () => { view = "grid"; $("#sn-grid").classList.add("on"); $("#sn-list").classList.remove("on"); $("#sn-grid").setAttribute("aria-pressed", "true"); $("#sn-list").setAttribute("aria-pressed", "false"); drawDocs(); };
  $("#sn-list").onclick = () => { view = "list"; $("#sn-list").classList.add("on"); $("#sn-grid").classList.remove("on"); $("#sn-list").setAttribute("aria-pressed", "true"); $("#sn-grid").setAttribute("aria-pressed", "false"); drawDocs(); };
  await loadDocs();
};
function mindMapSvg(tree, compact = false) {
  const root = tree?.root || { label: "Mind map", children: [] }, nodes = [], links = [];
  let leaf = 0, maxDepth = 0;
  const layout = (node, depth = 0) => {
    maxDepth = Math.max(maxDepth, depth);
    const children = depth < 3 ? (node.children || []).slice(0, depth ? 6 : 8).map(child => layout(child, depth + 1)) : [];
    const y = children.length ? (children[0].y + children[children.length - 1].y) / 2 : 34 + leaf++ * 46;
    const point = { node, depth, x: 28 + depth * 185, y, width: depth ? 142 : 150 };
    nodes.push(point);
    children.forEach(child => links.push({ from: point, to: child }));
    return point;
  };
  layout(root);
  const height = Math.max(130, 68 + leaf * 46), width = 220 + Math.min(maxDepth, 3) * 185;
  const palette = [["#6d28d9", "#fff"], ["#cffafe", "#164e63"], ["#fce7f3", "#831843"], ["#ffedd5", "#9a3412"]];
  const paths = links.map(({ from, to }) => { const middle = (from.x + from.width + to.x) / 2; return `<path d="M${from.x + from.width} ${from.y} C${middle} ${from.y},${middle} ${to.y},${to.x} ${to.y}" fill="none" stroke="#a78bfa" stroke-width="2" opacity=".8"/>`; }).join("");
  const boxes = nodes.map(({ node, depth, x, y, width: boxWidth }) => {
    const [fill, color] = palette[depth] || palette[1], label = String(node.label || "Idea");
    return `<g><title>${esc(label)}${node.summary ? ": " + esc(node.summary) : ""}</title><rect x="${x}" y="${y - 15}" width="${boxWidth}" height="30" rx="9" fill="${fill}" stroke="${depth ? "#c4b5fd" : "#6d28d9"}"/><text x="${x + boxWidth / 2}" y="${y + 4}" fill="${color}" text-anchor="middle" font-size="10" font-family="Inter, sans-serif">${esc(label.length > 21 ? label.slice(0, 20) + "…" : label)}</text></g>`;
  }).join("");
  return `<svg class="mindmap-svg${compact ? " compact" : ""}" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${esc(root.label)} mind map" xmlns="http://www.w3.org/2000/svg"><rect width="${width}" height="${height}" rx="14" fill="#f8fafc"/>${paths}${boxes}</svg>`;
}
function mindMapNodeCount(node) { return 1 + (node.children || []).reduce((n, child) => n + mindMapNodeCount(child), 0); }
function mindMapSource(source) { return ({ ai: "AI generated", structure: "Document outline", syllabus: "Syllabus topic", notes: "Study notes", outline: "Your outline" })[source] || source || "Mind map"; }
PAGES.maps = async () => {
  const [allDocs, initialMaps] = await Promise.all([api("/documents"), api("/mindmaps")]);
  const docs = allDocs.filter(d => d.status === "ready");
  const noteGroups = await Promise.all(docs.map(async d => ({ doc: d, notes: (await api(`/documents/${d.id}/notes`)).filter(n => n.status === "ready") })));
  const notes = noteGroups.flatMap(g => g.notes.map(n => ({ ...n, doc_title: g.doc.title })));
  let maps = initialMaps, mode = "document", search = "", sourceFilter = "all", sortBy = "newest";
  app.innerHTML = `<section class="mind-hero"><div class="mind-hero-copy"><span class="mind-kicker">VISUALIZE · CONNECT · REMEMBER</span><h1>Mind <span>Maps</span></h1><p>Turn complex study material into clear visual connections you can explore and revise.</p><div class="mind-hero-pills"><span>✦ Source-grounded generation</span><span>◎ Interactive maps</span><span>⇩ Export JSON / SVG</span></div></div><div class="mind-hero-art" aria-hidden="true"><div class="mind-brain"><i>⌘</i><b>✦</b><em>◎</em></div><span class="mind-bulb">☼</span><span class="mind-art-spark">✧</span></div></section>
  <section class="mind-create"><div class="mind-create-heading"><span>＋</span><div><h2>Create a mind map</h2><p>Start from a document, syllabus topic, saved notes, or your own outline.</p></div><small>${ME.ai ? "AI generation available" : "Outline-based mode · AI not configured"}</small></div>
    <div class="mind-create-modes" role="tablist" aria-label="Mind map source">${[["document", "▣", "From PDF"], ["topic", "▤", "From topic"], ["note", "▰", "From notes"], ["suggestion", "✦", "AI suggestion"]].map(([key, icon, label]) => `<button role="tab" aria-selected="${key === mode}" data-map-mode="${key}" class="${key === mode ? "on" : ""}"><i>${icon}</i><span><b>${label}</b><small>${key === "document" ? "Use a processed document" : key === "topic" ? "Use your course syllabus" : key === "note" ? "Use saved study notes" : "Start with an idea or outline"}</small></span></button>`).join("")}</div><div class="mind-create-form" id="mind-create-form"></div></section>
  <section class="mind-library"><div class="mind-library-head"><div class="mind-title"><span>▣</span><div><h2>Your mind maps</h2><p id="mind-count">Loading your saved maps…</p></div></div><div class="mind-controls"><label class="mind-search"><span>⌕</span><input id="mind-search" type="search" placeholder="Search mind maps…" aria-label="Search mind maps"></label>${sel("mind-filter", [["all", "All maps"], ["ai", "AI generated"], ["structure", "Document outline"], ["syllabus", "Syllabus"], ["notes", "From notes"], ["outline", "From outline"], ["favorites", "Favorites"]], "all")}${sel("mind-sort", [["newest", "Newest first"], ["oldest", "Oldest first"], ["title", "Title A–Z"]], "newest")}</div></div><div id="mind-map-grid" class="mind-map-grid"></div></section>
  <section class="mind-quick"><div><span>⚡</span><div><h2>Quick access</h2><p>Jump to topics from your saved maps.</p></div></div><div class="mind-quick-links" id="mind-quick-links"></div></section>`;
  const favorites = new Set(maps.filter(m => localStorage.getItem("sm_map_fav_" + m.id) === "1").map(m => +m.id));
  const drawQuick = () => {
    const counts = new Map();
    maps.forEach(m => (m.tree?.root?.children || []).forEach(n => counts.set(n.label, (counts.get(n.label) || 0) + 1)));
    const topics = [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 6);
    $("#mind-quick-links").innerHTML = topics.length ? topics.map(([label]) => `<button data-map-quick="${esc(label)}">${esc(label)} <span>›</span></button>`).join("") + `<button class="mind-view-all" data-view-all>View all <span>→</span></button>` : `<span class="mind-quick-empty">Your map topics will appear here.</span>`;
    $$("[data-map-quick]").forEach(b => b.onclick = () => { $("#mind-search").value = b.dataset.mapQuick; $("#mind-search").dispatchEvent(new Event("input")); $("#mind-map-grid").scrollIntoView({ behavior: "smooth", block: "start" }); });
    $("[data-view-all]")?.addEventListener("click", () => { $("#mind-search").value = ""; $("#mind-filter").value = "all"; search = ""; sourceFilter = "all"; drawMaps(); $("#mind-map-grid").scrollIntoView({ behavior: "smooth", block: "start" }); });
  };
  const drawMaps = () => {
    const q = search.toLowerCase();
    let rows = maps.filter(m => {
      const text = `${m.title} ${m.tree?.root?.label || ""} ${m.tree?.root?.summary || ""}`.toLowerCase();
      return text.includes(q) && (sourceFilter === "all" || (sourceFilter === "favorites" ? favorites.has(+m.id) : m.source === sourceFilter));
    });
    rows.sort((a, b) => sortBy === "title" ? String(a.title || "").localeCompare(String(b.title || "")) : sortBy === "oldest" ? String(a.created).localeCompare(String(b.created)) : String(b.created).localeCompare(String(a.created)));
    $("#mind-count").textContent = `${rows.length} of ${maps.length} saved map${maps.length === 1 ? "" : "s"}`;
    $("#mind-map-grid").innerHTML = rows.length ? rows.map(m => `<article class="mind-map-card" data-map-card="${m.id}"><div class="mind-map-thumb">${mindMapSvg(m.tree, true)}<button class="mind-favorite ${favorites.has(+m.id) ? "on" : ""}" data-favorite="${m.id}" aria-label="${favorites.has(+m.id) ? "Remove from" : "Add to"} favorites">${favorites.has(+m.id) ? "★" : "☆"}</button></div><div class="mind-map-card-body"><div class="mind-map-meta">${badge(mindMapSource(m.source), m.source === "ai" ? "ok" : "")}<span>${esc(String(m.created || "").slice(0, 10))}</span></div><h3>${esc(m.title || m.tree?.root?.label || "Untitled map")}</h3><p>${mindMapNodeCount(m.tree?.root || {})} concepts · root: ${esc(m.tree?.root?.label || "—")}</p><div class="mind-map-actions"><button class="ghost sm" data-open-map="${m.id}">◉ View</button><button class="ghost sm" data-edit-map="${m.id}">✎ Edit</button><button class="ghost sm" data-export-map="${m.id}">⇩ Export</button><button class="danger sm" data-delete-map="${m.id}" aria-label="Delete ${esc(m.title)}">⌫</button></div></div></article>`).join("") : `<div class="mind-empty">${empty(maps.length ? "No mind maps match these filters." : "No mind maps yet. Create one above to turn your study material into a visual outline.")}${maps.length ? "" : `<a href="#/library">Browse your documents →</a>`}</div>`;
    $$("[data-open-map]").forEach(b => b.onclick = () => openMindMap(maps.find(m => +m.id === +b.dataset.openMap)));
    $$("[data-edit-map]").forEach(b => b.onclick = () => editMindMap(maps.find(m => +m.id === +b.dataset.editMap)));
    $$("[data-export-map]").forEach(b => b.onclick = () => { const m = maps.find(x => +x.id === +b.dataset.exportMap); if (m) dl(mindMapSvg(m.tree), `${m.title || "mind-map"}.svg`, "image/svg+xml"); });
    $$("[data-delete-map]").forEach(b => b.onclick = async () => { const m = maps.find(x => +x.id === +b.dataset.deleteMap); if (!m || !await confirmBox(`Delete "${m.title}"? This cannot be undone.`)) return; try { await api(`/mindmaps/${m.id}`, { method: "DELETE" }); localStorage.removeItem("sm_map_fav_" + m.id); favorites.delete(+m.id); await refreshMaps(); toast("Mind map deleted"); } catch (e) { fail(e); } });
    $$("[data-favorite]").forEach(b => b.onclick = () => { const id = +b.dataset.favorite; if (favorites.has(id)) { favorites.delete(id); localStorage.removeItem("sm_map_fav_" + id); } else { favorites.add(id); localStorage.setItem("sm_map_fav_" + id, "1"); } drawMaps(); });
    drawQuick();
  };
  async function refreshMaps() { maps = await api("/mindmaps"); drawMaps(); }
  function openMindMap(m) {
    if (!m) return;
    openModal(`<section class="mindmap-modal"><div class="mindmap-modal-head"><div><span>${badge(mindMapSource(m.source))}</span><h2>${esc(m.title)}</h2><p>${esc(m.tree?.root?.summary || "Explore the main idea and its connected concepts.")}</p></div><div><button class="ghost sm" id="mind-modal-json">Export JSON</button> <button class="ghost sm" id="mind-modal-svg">Export SVG</button></div></div><div class="mindmap-visual">${mindMapSvg(m.tree)}</div>${(m.tree.relations || []).length ? `<section class="mindmap-relations"><h3>Concept relationships</h3>${m.tree.relations.map(r => `<p><b>${esc(r.from)}</b> <span>→</span> <b>${esc(r.to)}</b>${r.label ? ` · ${esc(r.label)}` : ""}</p>`).join("")}</section>` : ""}<section class="mindmap-branches"><h3>Key concepts</h3>${(m.tree.root.children || []).map(n => `<article><b>${esc(n.label)}</b>${n.summary ? `<span>${esc(n.summary)}</span>` : ""}</article>`).join("") || empty("This map contains one root concept.")}</section></section>`);
    $("#mind-modal-json").onclick = () => dl(JSON.stringify(m.tree, null, 2), `${m.title || "mind-map"}.json`, "application/json");
    $("#mind-modal-svg").onclick = () => dl(mindMapSvg(m.tree), `${m.title || "mind-map"}.svg`, "image/svg+xml");
  }
  function editMindMap(m) {
    if (!m) return;
    const tree = JSON.parse(JSON.stringify(m.tree)), children = tree.root.children || (tree.root.children = []);
    openModal(`<section class="mindmap-editor"><span class="mind-kicker">EDIT YOUR MAP</span><h2>Edit mind map</h2><label>Map name<input id="mind-edit-title" maxlength="160" value="${esc(m.title)}"></label><label>Root concept<input id="mind-edit-root" maxlength="160" value="${esc(tree.root.label)}"></label><div class="mind-edit-branch-head"><b>Branches</b><small>Edit, remove, or add top-level concepts. Nested ideas remain intact.</small></div><div id="mind-edit-branches"></div><div class="mind-add-branch"><input id="mind-new-branch" maxlength="120" placeholder="Add a branch"><button class="ghost sm" id="mind-add-branch">Add</button></div><button id="mind-save-edit">Save changes</button></section>`);
    const drawBranches = () => { $("#mind-edit-branches").innerHTML = children.map((n, i) => `<div class="mind-edit-branch" data-branch="${i}"><input data-branch-label value="${esc(n.label)}" aria-label="Branch name"><button class="ghost sm" data-remove-branch aria-label="Remove branch">×</button></div>`).join("") || `<p class="mut">No branches yet. Add one below.</p>`; };
    drawBranches();
    $("#mind-edit-branches").oninput = e => { const row = e.target.closest("[data-branch]"); if (row && e.target.matches("[data-branch-label]")) children[+row.dataset.branch].label = e.target.value; };
    $("#mind-edit-branches").onclick = e => { const b = e.target.closest("[data-remove-branch]"); if (b) { children.splice(+b.closest("[data-branch]").dataset.branch, 1); drawBranches(); } };
    $("#mind-add-branch").onclick = () => { const label = $("#mind-new-branch").value.trim(); if (!label) return toast("Enter a branch name"); children.push({ label, summary: "", children: [] }); $("#mind-new-branch").value = ""; drawBranches(); };
    $("#mind-save-edit").onclick = async () => { const title = $("#mind-edit-title").value.trim(), rootLabel = $("#mind-edit-root").value.trim(); if (!title || !rootLabel) return toast("Map name and root concept are required"); tree.root.label = rootLabel; dis("#mind-save-edit", true); try { await api(`/mindmaps/${m.id}`, { method: "PATCH", json: { title, tree } }); closeModal(); await refreshMaps(); toast("Mind map updated"); } catch (e) { fail(e); } finally { dis("#mind-save-edit", false); } };
  }
  function renderCreateForm() {
    const box = $("#mind-create-form");
    if (mode === "document") {
      box.innerHTML = docs.length ? `<div class="mind-form-fields"><label>Processed document${sel("mind-doc", docs.map(d => [d.id, `${d.title} · ${d.pages} pages`]), docs[0].id)}</label><div class="mind-form-note">Uses the document’s section structure; when AI is configured, it can enrich the map from the source text.</div><button id="mind-create-submit">Generate mind map <span>✦ →</span></button></div>` : `<div class="mind-source-empty">No processed documents yet. <a href="#/library">Upload a PDF in My Library →</a></div>`;
    } else if (mode === "topic") {
      box.innerHTML = COURSES.length ? `<div class="mind-form-fields"><label>Course${sel("mind-course", COURSES.map(c => [c.id, `${c.name}${c.code ? " · " + c.code : ""}`]), COURSES[0].id)}</label><label>Syllabus topic${sel("mind-topic", [["", "Loading topics…"]], "")}</label><label>Map name (optional)<input id="mind-topic-title" maxlength="160" placeholder="Use the topic name"></label><button id="mind-create-submit">Build from syllabus <span>→</span></button></div>` : `<div class="mind-source-empty">Add a course and syllabus first. <a href="#/settings">Set up a course →</a></div>`;
      if (COURSES.length) {
        const loadTopics = async () => { const topics = await api(`/courses/${$("#mind-course").value}/topics`); $("#mind-topic").innerHTML = topics.length ? topics.map(t => `<option value="${t.id}">${esc(t.name)} · ${esc(t.kind)}</option>`).join("") : `<option value="">No syllabus topics</option>`; };
        $("#mind-course").onchange = () => loadTopics().catch(fail); loadTopics().catch(fail);
      }
    } else if (mode === "note") {
      box.innerHTML = notes.length ? `<div class="mind-form-fields"><label>Saved study note${sel("mind-note", notes.map(n => [n.id, `${n.doc_title} · ${n.mode} · ${n.language}`]), notes[0].id)}</label><label>Map name (optional)<input id="mind-note-title" maxlength="160" placeholder="Use the note title"></label><div class="mind-form-note">The map is generated from the saved note content, not from invented examples.</div><button id="mind-create-submit">Build from notes <span>→</span></button></div>` : `<div class="mind-source-empty">No ready notes found. Generate Smart Notes from a processed document first. <a href="#/notes">Open Smart Notes →</a></div>`;
    } else {
      box.innerHTML = `<div class="mind-form-fields mind-suggestion-fields"><label>Map title<input id="mind-suggest-title" maxlength="160" placeholder="e.g. Computer Networks"></label><label>Topic outline or description<textarea id="mind-suggest-text" maxlength="10000" placeholder="Add a topic, key concepts, or a short outline. Separate ideas with bullets or headings."></textarea></label><div class="mind-form-note">${ME.ai ? "AI generation uses only the outline you provide." : "AI is not configured; your headings and bullets will still be organized into a map."}</div><button id="mind-create-submit">Generate from outline <span>✦ →</span></button></div>`;
    }
    const submit = $("#mind-create-submit");
    if (!submit) return;
    submit.onclick = async () => {
      let result;
      try {
        dis("#mind-create-submit", true);
        if (mode === "document") {
          const docId = +$("#mind-doc").value; if (!docId) return toast("Choose a processed document");
          result = await api(`/documents/${docId}/mindmap`, { method: "POST" });
        } else if (mode === "topic") {
          const topicId = +$("#mind-topic").value; if (!topicId) return toast("Choose a syllabus topic");
          result = await api("/mindmaps/generate", { json: { source: "topic", topic_id: topicId, title: $("#mind-topic-title").value.trim() } });
        } else if (mode === "note") {
          const noteId = +$("#mind-note").value; if (!noteId) return toast("Choose a saved note");
          result = await api("/mindmaps/generate", { json: { source: "note", note_id: noteId, title: $("#mind-note-title").value.trim() } });
        } else {
          result = await api("/mindmaps/generate", { json: { source: "suggestion", title: $("#mind-suggest-title").value.trim(), prompt: $("#mind-suggest-text").value.trim() } });
        }
        search = ""; sourceFilter = "all"; $("#mind-search").value = ""; $("#mind-filter").value = "all";
        await refreshMaps(); toast(`Mind map created · ${mindMapSource(result.source)}`);
      } catch (e) { fail(e); }
      finally { dis("#mind-create-submit", false); }
    };
  }
  $$("[data-map-mode]").forEach(b => b.onclick = () => { mode = b.dataset.mapMode; $$("[data-map-mode]").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-selected", String(x === b)); }); renderCreateForm(); });
  $("#mind-search").oninput = () => { search = $("#mind-search").value.trim(); drawMaps(); };
  $("#mind-filter").onchange = () => { sourceFilter = $("#mind-filter").value; drawMaps(); };
  $("#mind-sort").onchange = () => { sortBy = $("#mind-sort").value; drawMaps(); };
  renderCreateForm(); drawMaps();
};
PAGES.tutor = async () => {
  const [allDocs, conversations, analytics] = await Promise.all([api("/documents"), api("/conversations"), api("/analytics")]);
  const docs = allDocs.filter(d => d.status === "ready");
  const state = { tab: "ask", selected: new Set(), active: null, messages: [], showAll: false, filter: "" };
  const prompts = [
    ["📘", "Explain a topic", "Explain the most relevant topic in simple words and give a short example."],
    ["☑", "Generate MCQs", "Create 5 multiple-choice practice questions from the selected study resources, with answers and brief explanations."],
    ["▤", "Summarize topic", "Summarize the key ideas from the selected study resources as concise revision notes."],
    ["💡", "Exam tips", "Give exam-focused tips based only on the selected study resources. Point out key definitions and common mistakes."]
  ];
  app.innerHTML = `<section class="tutor-hero"><div class="tutor-hero-copy"><span class="tutor-kicker">UNDERSTAND · PRACTICE · IMPROVE</span><h1>AI <span>Tutor</span></h1><p>Ask questions, get clear explanations, and study from your own materials.</p><div class="tutor-hero-pills"><span>⚡ Source-grounded answers</span><span>✦ Simple explanations</span><span>◎ Exam-focused help</span></div></div><div class="tutor-hero-art" aria-hidden="true"><div class="tutor-orbit"></div><div class="tutor-bot"><i>● ●</i><b>⌣</b></div><span class="tutor-float tutor-float-book">▤</span><span class="tutor-float tutor-float-star">✦</span><span class="tutor-float tutor-float-bulb">☼</span></div></section>
  <div class="tutor-layout"><section class="tutor-workspace">
    <div class="tutor-tabs" role="tablist" aria-label="Tutor tools"><button class="on" data-tutor-tab="ask" role="tab" aria-selected="true">▰ <span>Ask a Question</span></button><button data-tutor-tab="image" role="tab" aria-selected="false">▧ <span>Upload Image</span></button><button data-tutor-tab="resources" role="tab" aria-selected="false">▤ <span>Study Resources</span><i id="tutor-resource-count">${state.selected.size}</i></button></div>
    <div id="tutor-panel" class="tutor-panel"></div>
    <div class="tutor-composer"><div class="tutor-source-summary"><span>▤ <b id="tutor-source-count">0 sources selected</b><small id="tutor-source-names">Choose processed documents to ground your answers.</small></span><button class="ghost sm" id="tutor-pick-sources">Choose resources</button></div><div class="tutor-compose-row"><textarea id="tutor-input" rows="2" placeholder="Type your question here…" aria-label="Ask the AI tutor"></textarea><button id="tutor-send" aria-label="Send question" title="Send question">➤</button></div><small class="tutor-compose-hint">Answers use your selected resources and include page citations when available. Ctrl/⌘ + Enter to send.</small></div>
  </section><aside class="tutor-sidebar"><section class="tutor-side-card tutor-tools"><div class="tutor-side-heading"><h2><span>★</span> Quick Learning Tools</h2><span>Try a prompt</span></div><div class="tutor-tool-grid">${prompts.map(([icon, title, prompt], i) => `<button class="tutor-tool" data-tutor-prompt="${i}"><i>${icon}</i><span><b>${esc(title)}</b><small>${i === 0 ? "Learn any topic simply" : i === 1 ? "Practice with questions" : i === 2 ? "Make short revision notes" : "Focus on key exam points"}</small></span><em>›</em></button>`).join("")}</div></section>
    <section class="tutor-side-card tutor-progress"><div class="tutor-side-heading"><h2><span>▥</span> Your Learning Progress</h2><a href="#/analytics">View details →</a></div><div class="tutor-progress-content"><div class="tutor-progress-orb"><b id="tutor-session-total">${conversations.length}</b><span>sessions</span></div><div class="tutor-progress-facts"><p><b>${analytics.study_hours}</b><span>study hours logged</span></p><p><b>${analytics.completed_tasks}/${analytics.total_tasks}</b><span>planned tasks complete</span></p><p><b>${docs.length}</b><span>ready study resources</span></p></div></div><div class="tutor-progress-note">${conversations.length ? "Keep asking questions to build your understanding." : "Start a source-based tutor session to begin tracking your activity."}</div></section></aside></div>
  <section class="tutor-history"><div class="tutor-history-heading"><div><span>◷</span><div><h2>Recent AI Tutor Sessions</h2><p>Your saved, source-linked conversations.</p></div></div><button class="ghost sm" id="tutor-history-toggle">${state.showAll ? "Show recent" : "View all →"}</button></div><div id="tutor-history-list"></div></section>`;

  function selectedIds() { return [...state.selected].map(Number); }
  function setTab(tab) {
    state.tab = tab;
    $$("[data-tutor-tab]").forEach(b => { const on = b.dataset.tutorTab === tab; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    renderPanel();
  }
  function updateSources() {
    const names = docs.filter(d => state.selected.has(String(d.id))).map(d => d.title);
    $("#tutor-source-count").textContent = `${names.length} source${names.length === 1 ? "" : "s"} selected`;
    $("#tutor-source-names").textContent = names.length ? names.join(" · ") : "Choose processed documents to ground your answers.";
    $("#tutor-resource-count").textContent = names.length;
  }
  function drawMessages() {
    const log = $("#tutor-chat-log"); if (!log) return;
    log.innerHTML = "";
    if (!state.messages.length) {
      log.innerHTML = `<div class="tutor-welcome"><div class="tutor-avatar">✦</div><div><b>Hello${ME?.name ? `, ${esc(ME.name.split(" ")[0])}` : ""}! 👋</b><p>I'm your AI Tutor. Ask about your syllabus, concepts, or exam preparation, and I'll explain it clearly using your selected resources.</p></div></div><div class="tutor-try"><b>💡 Try asking</b><div>${["Explain this topic simply", "What are the key ideas?", "Give me an example", "Make a quick revision summary"].map((x, i) => `<button data-tutor-suggest="${i}">${esc(x)}</button>`).join("")}</div></div>`;
      $$("[data-tutor-suggest]", log).forEach(b => b.onclick = () => { $("#tutor-input").value = ["Explain the most relevant topic in simple terms.", "What are the key ideas in my selected resources?", "Give me a practical example of the main concept.", "Summarize this topic for quick revision."][+b.dataset.tutorSuggest]; $("#tutor-input").focus(); });
      return;
    }
    state.messages.forEach(message => {
      const el = document.createElement("article"); el.className = `tutor-message ${message.role === "user" ? "user" : "assistant"}`;
      if (message.role === "assistant") { const avatar = document.createElement("span"); avatar.className = "tutor-message-avatar"; avatar.textContent = "✦"; el.append(avatar); }
      const body = document.createElement("div"); body.className = "tutor-message-body"; body.append(md(message.content || ""));
      if (message.role === "assistant" && !message.verified) { const note = document.createElement("p"); note.className = "tutor-unverified"; note.textContent = "This answer could not be verified from your selected resources."; body.append(note); }
      (message.citations || []).forEach(cite => { const a = document.createElement("a"); a.className = "cite"; a.href = "#"; a.textContent = `[S${cite.n}] ${cite.doc} p.${cite.page}`; a.title = cite.text || ""; a.onclick = e => { e.preventDefault(); docPage(cite.doc_id, cite.page); }; body.append(a); });
      el.append(body); log.append(el);
    });
    log.scrollTop = log.scrollHeight;
  }
  function renderPanel() {
    const panel = $("#tutor-panel"); if (!panel) return;
    if (state.tab === "ask") {
      panel.innerHTML = `<div class="tutor-chat-log" id="tutor-chat-log" aria-live="polite"></div>${state.selected.size ? "" : `<div class="tutor-no-sources"><b>Select study resources to begin</b><span>Answers are grounded in your processed documents, with citations where available.</span><button class="ghost sm" id="tutor-open-resources">Choose resources</button></div>`}`;
      $("#tutor-open-resources")?.addEventListener("click", () => setTab("resources"));
      drawMessages();
    } else if (state.tab === "resources") {
      panel.innerHTML = `<div class="tutor-panel-heading"><div><h3>Choose your study resources</h3><p>Select one or more processed documents to ground the tutor's answers.</p></div><div><button class="ghost sm" id="tutor-select-all" ${docs.length ? "" : "disabled"}>Select all</button> <button class="ghost sm" id="tutor-clear">Clear</button></div></div><label class="tutor-resource-search">⌕ <input id="tutor-resource-search" type="search" placeholder="Find a document…" value="${esc(state.filter)}"></label><div id="tutor-resource-list"></div><div class="tutor-resource-footer"><span id="tutor-resource-hint"></span><button id="tutor-use-resources" ${docs.length ? "" : "disabled"}>Continue to tutor →</button></div>`;
      const drawResources = () => {
        const filtered = docs.filter(d => `${d.title} ${COURSES.find(c => String(c.id) === String(d.course_id))?.name || ""}`.toLowerCase().includes(state.filter.toLowerCase()));
        $("#tutor-resource-list").innerHTML = filtered.length ? filtered.map(d => `<label class="tutor-resource-row"><input type="checkbox" data-tutor-doc="${d.id}" ${state.selected.has(String(d.id)) ? "checked" : ""}><span class="tutor-resource-icon">▤</span><span><b>${esc(d.title)}</b><small>${esc(COURSES.find(c => String(c.id) === String(d.course_id))?.name || "Unassigned")} · ${d.pages || 0} pages</small></span><em>${d.pages || 0}p</em></label>`).join("") : `<div class="tutor-empty-resource">${docs.length ? "No documents match your search." : `No processed resources yet. <a href="#/library">Open My Library →</a>`}</div>`;
        $$("#tutor-resource-list [data-tutor-doc]").forEach(input => input.onchange = () => { input.checked ? state.selected.add(input.dataset.tutorDoc) : state.selected.delete(input.dataset.tutorDoc); updateSources(); $("#tutor-resource-hint").textContent = `${state.selected.size} selected`; });
        $("#tutor-resource-hint").textContent = `${state.selected.size} selected`;
      };
      $("#tutor-resource-search").oninput = () => { state.filter = $("#tutor-resource-search").value; drawResources(); };
      $("#tutor-select-all").onclick = () => { docs.forEach(d => state.selected.add(String(d.id))); updateSources(); drawResources(); };
      $("#tutor-clear").onclick = () => { state.selected.clear(); updateSources(); drawResources(); };
      $("#tutor-use-resources").onclick = () => setTab("ask");
      drawResources();
    } else {
      panel.innerHTML = `<div class="tutor-panel-heading"><div><h3>Ask from an image</h3><p>Extract a question from a screenshot or photo, then ask about it using your selected study resources.</p></div></div><label class="tutor-image-drop" for="tutor-image-file"><input id="tutor-image-file" type="file" accept="image/png,image/jpeg,image/webp"><span class="tutor-image-icon">▧</span><b>Choose an image to upload</b><small>PNG, JPG, or WEBP</small><span id="tutor-image-name">No image selected</span></label><img id="tutor-image-preview" class="tutor-image-preview" alt="Selected image preview" hidden><div class="tutor-image-actions"><button id="tutor-image-extract" disabled>Extract question text</button><span id="tutor-image-status" aria-live="polite">Extracted text will appear below for you to review.</span></div><label class="tutor-image-text-label">Review or edit extracted text<textarea id="tutor-image-text" rows="4" placeholder="Image text appears here after extraction…"></textarea></label><button class="ghost sm" id="tutor-image-use" disabled>Use text in question →</button>`;
      let previewUrl = "";
      $("#tutor-image-file").onchange = () => {
        const file = $("#tutor-image-file").files[0];
        $("#tutor-image-name").textContent = file ? file.name : "No image selected";
        $("#tutor-image-extract").disabled = !file;
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        previewUrl = file ? URL.createObjectURL(file) : "";
        $("#tutor-image-preview").hidden = !file;
        if (file) $("#tutor-image-preview").src = previewUrl;
      };
      $("#tutor-image-extract").onclick = async () => {
        const file = $("#tutor-image-file").files[0]; if (!file) return;
        const form = new FormData(); form.append("image", file);
        const button = $("#tutor-image-extract"); button.disabled = true; button.textContent = "Reading image…";
        try {
          const result = await api("/tutor/ocr", { form });
          $("#tutor-image-text").value = result.text;
          $("#tutor-image-use").disabled = !result.text.trim();
          $("#tutor-image-status").textContent = `Text extracted · ${Math.round(result.confidence * 100)}% confidence${result.unclear ? ` · ${result.unclear} unclear part(s)` : ""}. Review it before asking.`;
        } catch (e) { $("#tutor-image-status").textContent = e.message; fail(e); }
        finally { button.disabled = false; button.textContent = "Extract question text"; }
      };
      $("#tutor-image-text").oninput = () => { $("#tutor-image-use").disabled = !$("#tutor-image-text").value.trim(); };
      $("#tutor-image-use").onclick = () => {
        const extracted = $("#tutor-image-text").value.trim(); if (!extracted) return;
        $("#tutor-input").value = `Please explain and answer this question from my image:\n${extracted}`;
        setTab("ask"); $("#tutor-input").focus();
      };
    }
  }
  function drawHistory() {
    const box = $("#tutor-history-list"); if (!box) return;
    const shown = state.showAll ? conversations : conversations.slice(0, 4);
    box.innerHTML = shown.length ? `<div class="tutor-session-list">${shown.map(c => {
      const ids = JSON.parse(c.doc_ids || "[]"), date = c.created ? new Date(String(c.created).replace(" ", "T")) : null;
      const started = date && !Number.isNaN(date.getTime()) ? date.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "Saved session";
      return `<article class="tutor-session ${state.active?.id === c.id ? "on" : ""}"><button class="tutor-session-open" data-tutor-open="${c.id}"><i>▤</i><span><b>${esc(c.title || "Tutor conversation")}</b><small>${esc(started)} · ${ids.length} resource${ids.length === 1 ? "" : "s"}</small></span><em>Open</em></button><div class="tutor-session-actions"><button class="ghost sm" data-tutor-copy="${c.id}" aria-label="Copy session summary">⧉</button><button class="danger sm" data-tutor-delete="${c.id}" aria-label="Delete tutor session">×</button></div></article>`;
    }).join("")}</div>` : `<div class="tutor-empty-history">No tutor sessions yet. Choose resources and ask your first question.</div>`;
    $$("[data-tutor-open]", box).forEach(button => button.onclick = async () => {
      const session = conversations.find(c => String(c.id) === button.dataset.tutorOpen); if (!session) return;
      try {
        const detail = await api(`/conversations/${session.id}`);
        state.active = session; state.selected = new Set(JSON.parse(session.doc_ids || "[]").map(String).filter(id => docs.some(d => String(d.id) === id)));
        state.messages = detail.messages || []; updateSources(); setTab("ask"); drawHistory();
      } catch (e) { fail(e); }
    });
    $$("[data-tutor-delete]", box).forEach(button => button.onclick = async () => {
      if (!await confirmBox("Delete this tutor session and its messages?")) return;
      try {
        await api(`/conversations/${button.dataset.tutorDelete}`, { method: "DELETE" });
        const id = Number(button.dataset.tutorDelete);
        for (let i = conversations.length - 1; i >= 0; i--) if (Number(conversations[i].id) === id) conversations.splice(i, 1);
        $("#tutor-session-total").textContent = conversations.length;
        if (Number(state.active?.id) === id) { state.active = null; state.messages = []; renderPanel(); }
        drawHistory(); toast("Tutor session deleted");
      } catch (e) { fail(e); }
    });
    $$("[data-tutor-copy]", box).forEach(button => button.onclick = async () => {
      const session = conversations.find(c => String(c.id) === button.dataset.tutorCopy);
      try {
        if (!navigator.clipboard) throw new Error("Clipboard access is not available in this browser");
        await navigator.clipboard.writeText(`${session?.title || "Tutor session"}\n${session?.created || ""}`);
        toast("Session summary copied");
      } catch (e) { fail(e); }
    });
  }
  async function sendQuestion(text = $("#tutor-input").value.trim()) {
    if (!text) return;
    const ids = selectedIds();
    if (!ids.length) { setTab("resources"); toast(docs.length ? "Choose at least one study resource first" : "Upload a processed document in My Library first"); return; }
    const send = $("#tutor-send"); send.disabled = true;
    const currentIds = JSON.parse(state.active?.doc_ids || "[]").map(Number).sort((a, b) => a - b);
    if (state.active && JSON.stringify(currentIds) !== JSON.stringify([...ids].sort((a, b) => a - b))) { state.active = null; state.messages = []; }
    try {
      if (!state.active) {
        const created = await api("/conversations", { json: { doc_ids: ids, title: text.slice(0, 120) } });
        state.active = { id: created.id, title: text.slice(0, 120), doc_ids: JSON.stringify(ids), created: new Date().toISOString() };
        conversations.unshift(state.active);
        $("#tutor-session-total").textContent = conversations.length;
      }
      const question = { role: "user", content: text };
      state.messages.push(question); $("#tutor-input").value = ""; drawMessages(); drawHistory();
      try {
        const result = await api(`/conversations/${state.active.id}/messages`, { json: { message: text } });
        state.messages.push({ role: "assistant", content: result.answer, citations: result.citations, verified: result.verified });
        drawMessages();
      } catch (e) {
        state.messages.pop(); $("#tutor-input").value = text; drawMessages(); fail(e);
      }
    } catch (e) { $("#tutor-input").value = text; fail(e); }
    finally { send.disabled = false; }
  }
  $$("[data-tutor-tab]").forEach(button => button.onclick = () => setTab(button.dataset.tutorTab));
  $("#tutor-pick-sources").onclick = () => setTab("resources");
  $("#tutor-send").onclick = () => sendQuestion();
  $("#tutor-input").onkeydown = e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendQuestion(); } };
  $$("[data-tutor-prompt]").forEach(button => button.onclick = () => sendQuestion(prompts[+button.dataset.tutorPrompt][2]));
  $("#tutor-history-toggle").onclick = () => { state.showAll = !state.showAll; $("#tutor-history-toggle").textContent = state.showAll ? "Show recent" : "View all →"; drawHistory(); };
  updateSources(); renderPanel(); drawHistory();
};
PAGES.qbank = async () => {
  const state = { q: "", topic: "", qtype: "", course_id: "", difficulty: "", page: 1 };
  let requestId = 0;
  app.innerHTML = `<section class="qb-hero"><div class="qb-hero-copy"><span class="qb-kicker">LEARN · PRACTICE · IMPROVE</span><h1>Question <span>Bank</span></h1>
    <p>Find, review, and practice questions created from your study materials.</p><div class="qb-hero-tags"><span>◈ Topic-wise</span><span>▣ Exam focused</span><span>▤ Multiple formats</span></div></div>
    <div class="qb-hero-stats"><div><i class="qb-stat-questions">▤</i><b id="qb-total">—</b><span>Total questions</span></div><div><i class="qb-stat-topics">✓</i><b id="qb-topics">—</b><span>Topics</span></div><div><i class="qb-stat-accuracy">★</i><b id="qb-accuracy">—</b><span>Practice accuracy</span></div></div>
    <div class="qb-question-art" aria-hidden="true"><div class="qb-art-card qb-art-back"></div><div class="qb-art-card qb-art-front">?</div></div></section>
  <form class="qb-filterbar" id="qb-filter-form"><label class="qb-search"><span aria-hidden="true">⌕</span><input id="qb-search" type="search" placeholder="Search questions, topics, or subjects…" aria-label="Search question bank"></label>
    <label class="qb-filter">Subject${sel("qb-course", [["", "All subjects"], ...COURSES.map(c => [c.id, c.name])], "")}</label>
    <label class="qb-filter">Type${sel("qb-type", [["", "All types"], ...Object.entries(QT)], "")}</label>
    <label class="qb-filter">Difficulty${sel("qb-difficulty", [["", "Any difficulty"], ["easy", "Easy"], ["medium", "Medium"], ["hard", "Hard"]], "")}</label>
    <button class="qb-search-button" type="submit">⌕ Search</button><button class="ghost qb-reset" id="qb-reset" type="button">↻ Reset</button></form>
  <div class="qb-layout"><aside class="qb-topic-panel"><div class="qb-panel-heading"><h2>Topics</h2><span>▦</span></div><div id="qb-topic-list"></div><div class="qb-tip"><span>✦</span><div><b>Study smarter</b><p>Choose a topic to focus on questions from that area.</p></div></div></aside>
    <section class="qb-results-panel"><div class="qb-results-head"><div class="qb-type-tabs" id="qb-type-tabs"></div>
      <div class="qb-view-toggle" role="group" aria-label="Question display"><span>View:</span><button class="ghost on" id="qb-grid" aria-label="Grid view" aria-pressed="true">▦</button><button class="ghost" id="qb-list" aria-label="List view" aria-pressed="false">☷</button></div></div>
      <div id="qb-results" class="qb-results"></div><div id="qb-pagination"></div></section></div>`;

  const results = $("#qb-results");
  function setStats(stats) {
    $("#qb-total").textContent = Number(stats.questions || 0).toLocaleString();
    $("#qb-topics").textContent = Number(stats.topics || 0).toLocaleString();
    $("#qb-accuracy").textContent = stats.accuracy == null ? "—" : stats.accuracy + "%";
  }
  function drawTopics(topics) {
    $("#qb-topic-list").innerHTML = `<button class="qb-topic ${state.topic ? "" : "on"}" data-topic=""><span>▦</span><span>All topics</span><small>${Number(topics.reduce((n, t) => n + t.count, 0)).toLocaleString()}</small></button>` +
      topics.map(t => `<button class="qb-topic ${state.topic === t.topic ? "on" : ""}" data-topic="${esc(t.topic)}"><span>⌘</span><span>${esc(t.topic)}</span><small>${Number(t.count).toLocaleString()}</small></button>`).join("");
    $$("[data-topic]", $("#qb-topic-list")).forEach(b => b.onclick = () => { state.topic = b.dataset.topic; state.page = 1; load(); });
  }
  function drawTypeTabs(data) {
    const counts = Object.fromEntries(data.types.map(t => [t.qtype, t.count]));
    const tabs = [["", "All questions", data.matching], ["mcq", "MCQ", counts.mcq || 0], ["short", "Short answer", counts.short || 0], ["long", "Long answer", counts.long || 0], ["broad", "Broad", counts.broad || 0]];
    $("#qb-type-tabs").innerHTML = tabs.map(([value, label, count]) => `<button class="${state.qtype === value ? "on" : ""}" data-qtype="${value}">${esc(label)} <small>${Number(count).toLocaleString()}</small></button>`).join("");
    $$("[data-qtype]", $("#qb-type-tabs")).forEach(b => b.onclick = () => { state.qtype = b.dataset.qtype; $("#qb-type").value = state.qtype; state.page = 1; load(); });
  }
  function drawPagination(data) {
    const start = data.total ? (data.page - 1) * data.page_size + 1 : 0, end = Math.min(data.page * data.page_size, data.total);
    if (!data.pages) { $("#qb-pagination").innerHTML = `<div class="qb-pagination"><span>Showing 0 of 0 questions</span></div>`; return; }
    const nums = new Set([1, data.pages, ...[data.page - 2, data.page - 1, data.page, data.page + 1, data.page + 2].filter(p => p > 1 && p < data.pages)]);
    const sorted = [...nums].sort((a, b) => a - b); let prev = 0;
    const buttons = sorted.map(p => { const gap = prev && p - prev > 1 ? `<span class="qb-ellipsis">…</span>` : ""; prev = p; return `${gap}<button class="${p === data.page ? "on" : ""}" data-page="${p}" aria-label="Page ${p}" ${p === data.page ? 'aria-current="page"' : ""}>${p}</button>`; }).join("");
    $("#qb-pagination").innerHTML = `<div class="qb-pagination"><span>Showing ${start}–${end} of ${Number(data.total).toLocaleString()} questions</span><div><button data-page="${Math.max(1, data.page - 1)}" aria-label="Previous page" ${data.page === 1 ? "disabled" : ""}>‹</button>${buttons}<button data-page="${Math.min(data.pages, data.page + 1)}" aria-label="Next page" ${data.page === data.pages ? "disabled" : ""}>›</button></div></div>`;
    $$("[data-page]", $("#qb-pagination")).forEach(b => b.onclick = () => { const page = +b.dataset.page; if (page !== state.page) { state.page = page; load(); } });
  }
  async function load() {
    const currentRequest = ++requestId; results.innerHTML = skel();
    const params = new URLSearchParams({ page: String(state.page), page_size: "10" });
    for (const [key, value] of Object.entries(state)) if (value && key !== "page") params.set(key, value);
    try {
      const data = await api("/question-bank?" + params.toString());
      if (currentRequest !== requestId) return;
      setStats(data.stats); drawTopics(data.topics); drawTypeTabs(data);
      results.classList.toggle("is-grid", $("#qb-grid").getAttribute("aria-pressed") === "true");
      results.innerHTML = data.questions.length ? "" : `<div class="empty qb-empty">${state.q || state.topic || state.qtype || state.course_id || state.difficulty ? "No questions match these filters. Try changing your search or reset the filters." : `No questions yet. Upload a document, then open its Question Bank tab to generate questions. <p><a href="#/library">Go to My Library →</a></p>`}</div>`;
      data.questions.forEach(q => results.append(qCard(q, { id: q.doc_id, title: q.doc, course_id: q.course_id }, load)));
      drawPagination(data);
    } catch (e) {
      if (currentRequest !== requestId) return;
      results.innerHTML = `<div class="empty qb-empty">Could not load questions: ${esc(e.message)}</div>`;
      $("#qb-pagination").innerHTML = "";
      fail(e);
    }
  }
  $("#qb-filter-form").onsubmit = e => { e.preventDefault(); state.q = $("#qb-search").value.trim(); state.course_id = $("#qb-course").value; state.qtype = $("#qb-type").value; state.difficulty = $("#qb-difficulty").value; state.page = 1; load(); };
  $("#qb-reset").onclick = () => { $("#qb-search").value = ""; $("#qb-course").value = ""; $("#qb-type").value = ""; $("#qb-difficulty").value = ""; state.q = state.course_id = state.qtype = state.difficulty = state.topic = ""; state.page = 1; load(); };
  $("#qb-grid").onclick = () => { $("#qb-grid").classList.add("on"); $("#qb-list").classList.remove("on"); $("#qb-grid").setAttribute("aria-pressed", "true"); $("#qb-list").setAttribute("aria-pressed", "false"); results.classList.add("is-grid"); };
  $("#qb-list").onclick = () => { $("#qb-list").classList.add("on"); $("#qb-grid").classList.remove("on"); $("#qb-list").setAttribute("aria-pressed", "true"); $("#qb-grid").setAttribute("aria-pressed", "false"); results.classList.remove("is-grid"); };
  await load();
};
PAGES.multi = async () => {
  const docs = (await api("/documents")).filter(d => d.status === "ready");
  app.innerHTML = `<h1>Multi-document analysis</h1><p class="sub">Compare 2–5 documents. Sources are kept for every result.</p><div class="card"><div class="chips">${docs.map(d => `<label><input type="checkbox" class="md" value="${d.id}"> ${esc(d.title)}</label>`).join("") || "Upload at least two PDFs first."}</div><p><button id="cmp">Compare</button> <button class="ghost" id="cn">Combined notes</button> <button class="ghost" id="cq">Cross-document questions</button></p></div><div id="out"></div>`;
  const ids = () => $$(".md:checked").map(x => +x.value);
  $("#cmp").onclick = async () => { $("#out").innerHTML = skel(); try { const r = await api("/multi/compare", { json: { doc_ids: ids() } });
    $("#out").innerHTML = `<div class="card"><h2>Shared terms</h2><p>${r.shared_terms.map(t => badge(t)).join(" ") || "None found"}</p><h2>Unique terms per document</h2>${Object.entries(r.unique_terms).map(([k, v]) => `<p><b>${esc(k)}</b>: ${v.map(t => badge(t)).join(" ")}</p>`).join("")}<h2>Similar sections</h2>${r.similar_sections.length ? table(["Document A", "Document B", "Score"], r.similar_sections.map(s => [`${esc(s.a.doc)} — ${esc(s.a.unit)} (p.${s.a.page})`, `${esc(s.b.doc)} — ${esc(s.b.unit)} (p.${s.b.page})`, s.score])) : empty("No strongly similar sections")}<p class="mut">Method: ${esc(r.method)}</p></div>` +
      (r.ai ? `<div class="card"><h2>AI comparison</h2><h3>Similarities</h3><ul>${r.ai.similarities.map(x => `<li>${esc(x)}</li>`).join("")}</ul><h3>Differences</h3><ul>${r.ai.differences.map(x => `<li>${esc(x)}</li>`).join("")}</ul><h3>Contradictions</h3>${r.ai.contradictions.length ? r.ai.contradictions.map(c => `<div class="q">${esc(c.claim_a)} <span class="mut">(${esc(c.source_a)})</span><br>vs<br>${esc(c.claim_b)} <span class="mut">(${esc(c.source_b)})</span><p class="mut">${esc(c.explanation)}</p></div>`).join("") : "<p class='mut'>None detected.</p>"}<h3>Consolidated topics</h3>${r.ai.consolidated_topics.map(t => `<p><b>${esc(t.topic)}</b> ${(t.sources || []).map(s => badge(s)).join(" ")}<br>${esc(t.summary)}</p>`).join("")}</div>` : `<div class="card mut">Concept comparison, contradiction detection and topic consolidation need GEMINI_API_KEY. ${esc(r.ai_error || "")}</div>`); } catch (e) { $("#out").innerHTML = ""; fail(e); } };
  $("#cn").onclick = async () => { $("#out").innerHTML = skel(); try { const r = await api("/multi/notes", { json: { doc_ids: ids() } }); $("#out").innerHTML = `<div class="card note" id="mn"></div>`; r.blocks.forEach(b => { const s = document.createElement("section"); s.innerHTML = `<h2>${esc(b.title)} <small class="mut">${esc(b.doc)} p.${b.page}</small></h2>`; s.append(md(b.md)); $("#mn").append(s); }); math($("#mn")); } catch (e) { $("#out").innerHTML = ""; fail(e); } };
  $("#cq").onclick = async () => { try { const r = await api("/multi/questions", { json: { doc_ids: ids() } }); toast(`${r.created} questions created. ${r.note}`); } catch (e) { fail(e); } };
};

/* ---------- flashcards ---------- */
PAGES.cards = async () => {
  const [all, analytics, docs] = await Promise.all([api("/flashcards"), api("/analytics"), api("/documents")]);
  const courseTopics = await Promise.all(COURSES.map(async c => [c.id, await api(`/courses/${c.id}/topics`)]));
  const topics = courseTopics.flatMap(([, ts]) => ts), topicById = new Map(topics.map(t => [t.id, t]));
  const docById = new Map(docs.map(d => [d.id, d])), today = new Date().toISOString().slice(0, 10);
  const state = { source: "docs", createCourse: "", createTopic: "", createDoc: "", filterCourse: "", filterTopic: "", stage: "", scope: "due", deck: "", queue: [], index: 0, rated: new Set(), flipped: false, library: false, focus: false, questions: [], questionQuery: "", selectedQuestions: new Set() };
  const stats = analytics.flashcards;
  const courseOf = c => topicById.get(c.topic_id)?.course_id || docById.get(c.doc_id)?.course_id || "";
  const stageOf = c => c.interval >= 21 ? "mastered" : c.reps > 0 ? "learning" : "new";
  const dueNow = c => !c.due || c.due <= today;
  const shownCards = () => all.filter(c => (!state.filterCourse || String(courseOf(c)) === String(state.filterCourse)) && (!state.filterTopic || String(c.topic_id || "") === String(state.filterTopic)) && (!state.stage || stageOf(c) === state.stage) && (!state.deck || (c.doc_id ? `doc:${c.doc_id}` : c.topic_id ? `topic:${c.topic_id}` : "manual") === state.deck));
  const topicOptions = (courseId, current = "") => {
    const ts = courseId ? topics.filter(t => String(t.course_id) === String(courseId)) : topics;
    return sel("fc-topic-select", [["", "All topics"], ...ts.map(t => [t.id, t.name])], current);
  };
  app.innerHTML = `<section class="fc-hero"><div class="fc-hero-copy"><span class="fc-kicker">PRACTISE · REMEMBER · IMPROVE</span><h1>Flash<span>cards</span></h1><p>Turn your study materials into focused cards, then use spaced repetition to make every review count.</p><div class="fc-hero-pills"><span>✓ Smart spaced repetition</span><span>✓ Topic-wise decks</span><span>✓ Track real progress</span></div></div><div class="fc-hero-art" aria-hidden="true"><div class="fc-art-orbit"></div><div class="fc-art-card fc-art-back">↗</div><div class="fc-art-card fc-art-front">✦</div><div class="fc-art-spark">✧</div></div></section>
  <section class="fc-builder"><div class="fc-builder-head"><div><span class="fc-step">1</span><div><span class="fc-eyebrow">BUILD YOUR PRACTICE</span><h2>Create flashcards from</h2></div></div><span class="fc-private">✦ Your cards stay in your library</span></div><div class="fc-source-tabs" role="tablist" aria-label="Flashcard source">
    <button data-fc-source="docs" class="on" role="tab" aria-selected="true">▤ <span>Your Documents</span></button><button data-fc-source="topic" role="tab" aria-selected="false">⌘ <span>Topic</span></button><button data-fc-source="manual" role="tab" aria-selected="false">✎ <span>Manual Input</span></button><button data-fc-source="questions" role="tab" aria-selected="false">☷ <span>Question Bank</span></button>
  </div><div id="fc-source-panel"></div></section>
  <section class="fc-filterbar"><label>Subject${sel("fc-course-filter", [["", "All subjects"], ...COURSES.map(c => [c.id, c.name])], "")}</label><label>Topic<span id="fc-topic-filter-wrap">${topicOptions("")}</span></label><label>Learning stage${sel("fc-stage-filter", [["", "All levels"], ["new", "New"], ["learning", "Learning"], ["mastered", "Mastered"]], "")}</label><div class="fc-scope-switch" role="group" aria-label="Cards to study"><button class="on" id="fc-scope-due" data-fc-scope="due" aria-pressed="true">Due today</button><button id="fc-scope-all" data-fc-scope="all" aria-pressed="false">All cards</button></div></section>
  <div class="fc-layout"><section class="fc-deck-panel"><header class="fc-section-head"><div><span class="fc-section-icon">▱</span><div><h2>Your flashcard decks</h2><p id="fc-deck-subtitle">Choose a deck to focus your review.</p></div></div><button class="fc-view-all" id="fc-view-all">View all →</button></header><div id="fc-decks"></div><div id="fc-library" hidden></div></section>
  <section class="fc-study-panel" id="fc-study-panel"><div class="fc-study-top"><div class="fc-study-progress"><div><span class="fc-step">2</span><span id="fc-position">Ready to study</span></div><div class="fc-progress"><i></i></div></div><div class="fc-study-tools"><button class="ghost" id="fc-shuffle" title="Shuffle remaining cards">⤨ <span>Shuffle</span></button><button class="ghost" id="fc-audio" title="Read the visible side aloud">◖ <span>Play audio</span></button><button class="ghost" id="fc-focus" title="Toggle focus view">⛶</button></div></div>
  <div id="fc-review-area"></div></section></div>
  <section class="fc-metrics" aria-label="Flashcard progress"><article><i class="fc-metric-due">✓</i><div><b id="fc-stat-due">${stats.due}</b><span>Due today</span></div></article><article><i class="fc-metric-total">▤</i><div><b id="fc-stat-total">${stats.total}</b><span>Total cards</span></div></article><article><i class="fc-metric-mature">★</i><div><b id="fc-stat-mature">${stats.total ? Math.round(stats.mature / stats.total * 100) + "%" : "—"}</b><span>Mastered (21+ day interval)</span></div></article><article><i class="fc-metric-reviews">↗</i><div><b id="fc-stat-reviews">${stats.reviews}</b><span>Reviews recorded</span></div></article></section>`;

  const panel = $("#fc-source-panel");
  function drawSourceTabs() {
    $$("[data-fc-source]").forEach(b => { const on = b.dataset.fcSource === state.source; b.classList.toggle("on", on); b.setAttribute("aria-selected", String(on)); });
  }
  function drawDocsSource() {
    const ready = docs.filter(d => d.status === "ready");
    panel.innerHTML = `<div class="fc-source-content"><div><b>Generate from your study documents</b><p>Select one or more processed documents. Cards are created from their extracted material.</p></div><div class="fc-source-options">${ready.length ? ready.slice(0, 80).map(d => `<label class="fc-source-option"><input class="fc-doc-check" type="checkbox" value="${d.id}"><span class="fc-source-icon">▤</span><span><b>${esc(d.title)}</b><small>${esc(COURSES.find(c => String(c.id) === String(d.course_id))?.name || "Unassigned subject")} · ${d.pages || 0} pages</small></span></label>`).join("") : `<div class="empty">No processed documents yet. <a href="#/library">Open My Library →</a></div>`}</div><div class="fc-generate-row"><label>Cards per document<input id="fc-doc-count" type="number" min="1" max="40" value="15"></label><button id="fc-generate-docs" ${ready.length ? "" : "disabled"}>✦ Generate flashcards →</button></div></div>`;
    $("#fc-generate-docs").onclick = async () => {
      const ids = $$(".fc-doc-check:checked").map(x => +x.value), count = +$("#fc-doc-count").value;
      if (!ids.length) return toast("Select at least one document");
      if (!Number.isInteger(count) || count < 1 || count > 40) return toast("Choose between 1 and 40 cards per document");
      const btn = $("#fc-generate-docs"); btn.disabled = true; let made = 0;
      try { for (const id of ids) { const result = await api(`/documents/${id}/flashcards`, { json: { count } }); made += result.created; } toast(`${made} flashcards created`); route(); }
      catch (e) { if (made) toast(`${made} cards created before an error: ${e.message}`); else fail(e); btn.disabled = false; }
    };
  }
  function drawTopicSource() {
    const courseId = state.createCourse, courseDocs = docs.filter(d => d.status === "ready" && String(d.course_id) === String(courseId));
    const courseTopicsList = topics.filter(t => String(t.course_id) === String(courseId));
    panel.innerHTML = `<div class="fc-source-content"><div><b>Build a topic-focused deck</b><p>Choose a subject, syllabus topic, and a document from that subject.</p></div>${COURSES.length ? `<div class="fc-topic-builder"><label>Subject${sel("fc-create-course", [["", "Choose a subject"], ...COURSES.map(c => [c.id, c.name])], courseId)}</label><label>Topic${sel("fc-create-topic", [["", "Choose a topic"], ...courseTopicsList.map(t => [t.id, t.name])], state.createTopic)}</label><label>Source document${sel("fc-create-doc", [["", "Choose a document"], ...courseDocs.map(d => [d.id, d.title])], state.createDoc)}</label><label>Number of cards<input id="fc-topic-count" type="number" min="1" max="40" value="12"></label><button id="fc-generate-topic" ${courseTopicsList.length && courseDocs.length ? "" : "disabled"}>✦ Generate topic deck →</button></div>${!courseTopicsList.length ? `<p class="fc-source-hint">Add a syllabus to this subject first. <a href="#/courses">Manage subjects →</a></p>` : !courseDocs.length ? `<p class="fc-source-hint">No processed document is assigned to this subject. Add one from <a href="#/library">My Library →</a>.</p>` : ""}` : `<div class="empty">Create a subject and add syllabus topics before generating a topic deck. <a href="#/courses">Manage subjects →</a></div>`}</div>`;
    if (!COURSES.length) return;
    $("#fc-create-course").onchange = () => { state.createCourse = $("#fc-create-course").value; state.createTopic = ""; state.createDoc = ""; drawTopicSource(); };
    $("#fc-create-topic").onchange = () => { state.createTopic = $("#fc-create-topic").value; };
    $("#fc-create-doc").onchange = () => { state.createDoc = $("#fc-create-doc").value; };
    $("#fc-generate-topic").onclick = async () => {
      const count = +$("#fc-topic-count").value;
      if (!state.createTopic || !state.createDoc) return toast("Choose a topic and source document");
      if (!Number.isInteger(count) || count < 1 || count > 40) return toast("Choose between 1 and 40 cards");
      const btn = $("#fc-generate-topic"); btn.disabled = true;
      try { const result = await api(`/documents/${state.createDoc}/flashcards`, { json: { count, topic_id: +state.createTopic } }); toast(`${result.created} topic cards created (${result.source})`); route(); }
      catch (e) { fail(e); btn.disabled = false; }
    };
  }
  function drawManualSource() {
    const courseId = state.createCourse, courseDocs = courseId ? docs.filter(d => d.status === "ready" && String(d.course_id) === String(courseId)) : [];
    const courseTopicsList = courseId ? topics.filter(t => String(t.course_id) === String(courseId)) : [];
    panel.innerHTML = `<div class="fc-source-content"><div><b>Create a card yourself</b><p>Write a clear prompt on the front and a concise explanation on the back.</p></div><div class="fc-manual-grid"><label>Subject (optional)${sel("fc-manual-course", [["", "No subject"], ...COURSES.map(c => [c.id, c.name])], courseId)}</label><label>Topic (optional)${sel("fc-manual-topic", [["", "No topic"], ...courseTopicsList.map(t => [t.id, t.name])], state.createTopic)}</label><label>Document (optional)${sel("fc-manual-doc", [["", "No document"], ...courseDocs.map(d => [d.id, d.title])], state.createDoc)}</label><label>Card type${sel("fc-manual-kind", [["qa", "Question & answer"], ["definition", "Definition"], ["formula", "Formula"]], "qa")}</label></div><div class="fc-manual-grid"><label>Front<textarea id="fc-manual-front" maxlength="1000" placeholder="Enter a question, term, or formula…"></textarea></label><label>Back<textarea id="fc-manual-back" maxlength="2000" placeholder="Write the answer or explanation…"></textarea></label></div><div class="fc-generate-row"><span class="fc-source-hint">Your card is added to the selected deck.</span><button id="fc-add-manual">＋ Add flashcard</button></div></div>`;
    $("#fc-manual-course").onchange = () => { state.createCourse = $("#fc-manual-course").value; state.createTopic = ""; state.createDoc = ""; drawManualSource(); };
    $("#fc-manual-topic").onchange = () => { state.createTopic = $("#fc-manual-topic").value; };
    $("#fc-manual-doc").onchange = () => { state.createDoc = $("#fc-manual-doc").value; };
    $("#fc-add-manual").onclick = async () => {
      const front = $("#fc-manual-front").value.trim(), back = $("#fc-manual-back").value.trim();
      if (!front || !back) return toast("Fill in both the front and back");
      try { await api("/flashcards", { json: { front, back, kind: $("#fc-manual-kind").value, doc_id: state.createDoc ? +state.createDoc : null, topic_id: state.createTopic ? +state.createTopic : null } }); toast("Flashcard added"); route(); }
      catch (e) { fail(e); }
    };
  }
  function drawQuestionSource() {
    const filtered = state.questions.filter(q => `${q.question} ${q.topic || ""} ${q.doc || ""}`.toLowerCase().includes(state.questionQuery.toLowerCase()));
    panel.innerHTML = `<div class="fc-source-content"><div><b>Turn saved questions into flashcards</b><p>Only questions with a saved answer or explanation can be imported.</p></div><label class="fc-question-search">⌕ <input id="fc-question-search" type="search" placeholder="Search saved questions…" value="${esc(state.questionQuery)}"></label><div class="fc-question-list">${filtered.length ? filtered.slice(0, 60).map(q => `<label class="fc-question-option"><input type="checkbox" class="fc-question-check" value="${q.id}" ${state.selectedQuestions.has(q.id) ? "checked" : ""} ${q.answer || q.explanation ? "" : "disabled"}><span><b>${esc(q.question)}</b><small>${esc(q.doc || "Question Bank")} · ${esc(q.topic || q.qtype || "")}${q.answer || q.explanation ? "" : " · no saved answer"}</small></span></label>`).join("") : `<div class="empty">${state.questions.length ? "No questions match this search." : `No saved questions yet. <a href="#/qbank">Open Question Bank →</a>`}</div>`}</div><div class="fc-generate-row"><label class="fc-select-all"><input id="fc-select-visible" type="checkbox"> Select available questions</label><button id="fc-import-questions" ${state.selectedQuestions.size ? "" : "disabled"}>＋ Add selected cards (${state.selectedQuestions.size})</button></div></div>`;
    $("#fc-question-search").oninput = () => { state.questionQuery = $("#fc-question-search").value; drawQuestionSource(); };
    $$(".fc-question-check").forEach(box => box.onchange = () => { const id = +box.value; box.checked ? state.selectedQuestions.add(id) : state.selectedQuestions.delete(id); drawQuestionSource(); });
    $("#fc-select-visible").onchange = () => { filtered.filter(q => q.answer || q.explanation).forEach(q => state.selectedQuestions[$("#fc-select-visible").checked ? "add" : "delete"](q.id)); drawQuestionSource(); };
    $("#fc-import-questions").onclick = async () => {
      const selected = state.questions.filter(q => state.selectedQuestions.has(q.id) && (q.answer || q.explanation));
      if (!selected.length) return toast("Select at least one answered question");
      const btn = $("#fc-import-questions"); btn.disabled = true; let made = 0;
      try {
        for (const q of selected) {
          const opts = Array.isArray(q.options) && q.options.length ? `\n\nOptions:\n${q.options.map(x => typeof x === "string" ? x : x.text || x.label || "").filter(Boolean).join("\n")}` : "";
          const back = [q.answer ? `Answer: ${q.answer}` : "", q.explanation ? `Explanation: ${q.explanation}` : ""].filter(Boolean).join("\n\n");
          const courseId = docById.get(q.doc_id)?.course_id;
          const topic = topics.find(t => String(t.course_id) === String(courseId) && String(t.name).toLowerCase() === String(q.topic || "").toLowerCase());
          await api("/flashcards", { json: { front: q.question + opts, back, kind: "qa", doc_id: q.doc_id || null, topic_id: topic?.id || null, page: q.page || null } }); made++;
        }
        toast(`${made} question${made === 1 ? "" : "s"} added as flashcards`); route();
      } catch (e) { if (made) toast(`${made} cards imported before an error: ${e.message}`); else fail(e); btn.disabled = false; }
    };
  }
  function drawSource() {
    drawSourceTabs();
    if (state.source === "docs") return drawDocsSource();
    if (state.source === "topic") return drawTopicSource();
    if (state.source === "manual") return drawManualSource();
    if (!state.questions.length) {
      panel.innerHTML = `<div class="fc-source-content">${skel()}</div>`;
      api("/saved/questions").then(qs => { state.questions = qs; drawQuestionSource(); }).catch(e => { panel.innerHTML = `<div class="empty">Could not load saved questions: ${esc(e.message)}</div>`; fail(e); });
    } else drawQuestionSource();
  }
  function drawDecks() {
    const cards = shownCards(), groups = new Map();
    cards.forEach(c => {
      const key = c.doc_id ? `doc:${c.doc_id}` : c.topic_id ? `topic:${c.topic_id}` : "manual";
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(c);
    });
    $("#fc-deck-subtitle").textContent = `${cards.length} matching cards · ${cards.filter(dueNow).length} due`;
    $("#fc-decks").innerHTML = groups.size ? [...groups.entries()].slice(0, 8).map(([key, cards], i) => {
      const [kind, id] = key.split(":");
      const title = kind === "doc" ? docById.get(+id)?.title || "Document deck" : kind === "topic" ? topicById.get(+id)?.name || "Topic deck" : "My cards";
      const mastered = cards.filter(c => c.interval >= 21).length, dueCount = cards.filter(dueNow).length;
      return `<button class="fc-deck-row ${state.deck === key ? "on" : ""}" data-fc-deck="${esc(key)}"><span class="fc-deck-icon fc-color-${i % 4}">${["▤", "⌘", "Σ", "✦"][i % 4]}</span><span class="fc-deck-copy"><b>${esc(title)}</b><small>${cards.length} cards · ${mastered} mastered · ${dueCount} due</small></span><span class="fc-deck-ring" style="--fc-p:${cards.length ? Math.round(mastered / cards.length * 100) : 0}%"><b>${cards.length ? Math.round(mastered / cards.length * 100) : 0}%</b></span></button>`;
    }).join("") : `<div class="empty">${all.length ? "No decks match these filters." : `No flashcards yet. Choose a source above to create your first deck.`}</div>`;
    $$("[data-fc-deck]").forEach(b => b.onclick = () => { state.deck = state.deck === b.dataset.fcDeck ? "" : b.dataset.fcDeck; state.singleCard = null; drawDecks(); resetQueue(); });
    drawLibrary();
  }
  function drawLibrary() {
    const lib = $("#fc-library");
    lib.hidden = !state.library;
    if (!state.library) return;
    const cards = shownCards();
    lib.innerHTML = cards.length ? `<div class="fc-library-list">${cards.slice(0, 100).map(c => `<article><div><span class="fc-library-kind">${esc(c.kind || "qa")}</span><b>${esc(c.front.slice(0, 120))}${c.front.length > 120 ? "…" : ""}</b><small>${esc(c.back.slice(0, 110))}${c.back.length > 110 ? "…" : ""}</small></div><div><button class="sm" data-fc-study="${c.id}">Study</button><button class="sm danger" data-fc-delete="${c.id}" aria-label="Delete card">✕</button></div></article>`).join("")}</div>${cards.length > 100 ? `<p class="fc-source-hint">Showing the first 100 cards. Refine the filters to find more.</p>` : ""}` : `<div class="empty">No cards to show.</div>`;
    $$("[data-fc-study]", lib).forEach(b => b.onclick = () => { state.scope = "all"; state.deck = ""; state.filterCourse = state.filterTopic = state.stage = ""; state.singleCard = all.find(c => String(c.id) === b.dataset.fcStudy); $("#fc-course-filter").value = ""; $("#fc-topic-select").value = ""; $("#fc-stage-filter").value = ""; $$("[data-fc-scope]").forEach(x => { x.classList.toggle("on", x.dataset.fcScope === "all"); x.setAttribute("aria-pressed", String(x.dataset.fcScope === "all")); }); resetQueue(); $("#fc-study-panel").scrollIntoView({ behavior: "smooth", block: "center" }); });
    $$("[data-fc-delete]", lib).forEach(b => b.onclick = async () => { if (!await confirmBox("Delete this flashcard? This cannot be undone.")) return; try { await api(`/flashcards/${b.dataset.fcDelete}`, { method: "DELETE" }); route(); } catch (e) { fail(e); } });
  }
  function resetQueue() {
    state.rated = new Set(); state.index = 0; state.flipped = false;
    const cards = state.singleCard ? [state.singleCard] : shownCards();
    state.queue = state.scope === "due" ? cards.filter(dueNow) : cards;
    drawStudy();
  }
  function drawStudy() {
    const area = $("#fc-review-area"), queue = state.queue, c = queue[state.index];
    const done = state.rated.size, pctDone = queue.length ? Math.round(done / queue.length * 100) : 0;
    $("#fc-position").textContent = c ? `Card ${state.index + 1} of ${queue.length} · ${done} reviewed` : `${done} cards reviewed`;
    $(".fc-progress i", $("#fc-study-panel")).style.width = `${pctDone}%`;
    $("#fc-shuffle").disabled = queue.filter(x => !state.rated.has(x.id)).length < 2;
    if (!c) {
      area.innerHTML = `<div class="fc-complete"><span>✦</span><h2>${queue.length ? "Review complete!" : all.length ? "You're all caught up" : "Ready when you are"}</h2><p>${queue.length ? `${done} of ${queue.length} cards reviewed. Great work keeping your memory active.` : all.length ? "There are no cards due for this selection. You can study ahead or choose another deck." : "Create cards from a document, topic, question bank, or add your own."}</p>${all.length && state.scope === "due" ? `<button id="fc-study-ahead">Study all cards →</button>` : all.length ? `<button id="fc-refresh">Refresh cards</button>` : `<a class="fc-link-button" href="#/library">Open My Library →</a>`}</div>`;
      $("#fc-study-ahead")?.addEventListener("click", () => { state.scope = "all"; $("#fc-scope-all")?.click(); });
      $("#fc-refresh")?.addEventListener("click", route);
      return;
    }
    area.innerHTML = `<div class="fc-card-count">${badge(c.kind || "qa")} ${c.page ? `<span>Source page ${c.page}</span>` : ""}</div><div class="fc-flashcard ${state.flipped ? "is-flipped" : ""}" id="fc-flashcard" role="button" tabindex="0" aria-label="${state.flipped ? "Answer" : "Question"}; activate to flip"><div class="fc-flashcard-inner"><div class="fc-face fc-face-front"><span class="fc-label">QUESTION</span><div class="fc-face-content" id="fc-front-content"></div><small>${esc(docById.get(c.doc_id)?.title || (c.topic_id ? topicById.get(c.topic_id)?.name : "") || "Personal card")}</small></div><div class="fc-face fc-face-back"><span class="fc-label">ANSWER</span><div class="fc-face-content" id="fc-back-content"></div><small>${esc(stageOf(c) === "mastered" ? "Mastered card" : stageOf(c) === "learning" ? "In your learning queue" : "New card")}</small></div></div></div><div class="fc-card-hint">${state.flipped ? "Answer side · click to see the question" : "Try to recall the answer before revealing it"}</div><div class="fc-study-actions"><button class="ghost" id="fc-prev" ${state.index === 0 ? "disabled" : ""}>← Previous</button><button id="fc-show-answer">${state.flipped ? "↻ Show question" : "✦ Show answer"}</button><button class="ghost" id="fc-next" ${state.index >= queue.length - 1 ? "disabled" : ""}>Next →</button></div><div class="fc-rating-row"><button class="fc-rate-again" id="fc-rate-again" ${state.rated.has(c.id) ? "disabled" : ""}>↻ <span>Need practice</span><small>Due again today</small></button><button class="fc-rate-known" id="fc-rate-known" ${state.rated.has(c.id) ? "disabled" : ""}>✓ <span>I knew it</span><small>Schedule next review</small></button></div><p class="fc-key-hint">${state.rated.has(c.id) ? "Already reviewed in this session. Continue to the next card." : "Tip: rate yourself honestly to help spaced repetition work."}</p>`;
    $("#fc-front-content").append(md(c.front)); $("#fc-back-content").append(md(c.back)); math(area);
    $("#fc-flashcard").onclick = () => { state.flipped = !state.flipped; drawStudy(); };
    $("#fc-flashcard").onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); state.flipped = !state.flipped; drawStudy(); } };
    $("#fc-show-answer").onclick = () => { state.flipped = !state.flipped; drawStudy(); };
    $("#fc-prev").onclick = () => { if (state.index > 0) { state.index--; state.flipped = false; drawStudy(); } };
    $("#fc-next").onclick = () => { if (state.index < queue.length - 1) { state.index++; state.flipped = false; drawStudy(); } };
    const rate = async known => {
      if (state.rated.has(c.id)) return;
      $("#fc-rate-again").disabled = $("#fc-rate-known").disabled = true;
      let result;
      try { result = await api(`/flashcards/${c.id}/review`, { json: { known } }); }
      catch (e) { $("#fc-rate-again").disabled = $("#fc-rate-known").disabled = false; fail(e); return; }
      state.rated.add(c.id); Object.assign(c, result);
      const next = queue.findIndex((item, index) => index > state.index && !state.rated.has(item.id));
      if (next >= 0) state.index = next;
      else if (queue.every(item => state.rated.has(item.id))) state.index = queue.length;
      state.flipped = false; drawStudy(); drawDecks();
      try {
        const updated = await api("/analytics"); Object.assign(stats, updated.flashcards);
        $("#fc-stat-due").textContent = stats.due; $("#fc-stat-total").textContent = stats.total;
        $("#fc-stat-mature").textContent = stats.total ? Math.round(stats.mature / stats.total * 100) + "%" : "—";
        $("#fc-stat-reviews").textContent = stats.reviews;
      } catch (e) { fail(e); }
    };
    $("#fc-rate-again").onclick = () => rate(false); $("#fc-rate-known").onclick = () => rate(true);
  }
  function drawFilters() {
    $("#fc-course-filter").onchange = () => { state.filterCourse = $("#fc-course-filter").value; state.filterTopic = ""; state.singleCard = null; $("#fc-topic-filter-wrap").innerHTML = topicOptions(state.filterCourse); $("#fc-topic-select").onchange = () => { state.filterTopic = $("#fc-topic-select").value; state.singleCard = null; state.deck = ""; drawDecks(); resetQueue(); }; state.deck = ""; drawDecks(); resetQueue(); };
    $("#fc-topic-select").onchange = () => { state.filterTopic = $("#fc-topic-select").value; state.singleCard = null; state.deck = ""; drawDecks(); resetQueue(); };
    $("#fc-stage-filter").onchange = () => { state.stage = $("#fc-stage-filter").value; state.singleCard = null; state.deck = ""; drawDecks(); resetQueue(); };
    $$("[data-fc-scope]").forEach(b => b.onclick = () => {
      state.scope = b.dataset.fcScope; state.singleCard = null;
      $$("[data-fc-scope]").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)); });
      resetQueue();
    });
    $("#fc-view-all").onclick = () => { state.library = !state.library; $("#fc-view-all").textContent = state.library ? "Hide cards ↑" : "View all →"; drawLibrary(); };
    $("#fc-shuffle").onclick = () => {
      const remaining = state.queue.filter(c => !state.rated.has(c.id));
      for (let i = remaining.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [remaining[i], remaining[j]] = [remaining[j], remaining[i]]; }
      state.queue = [...state.queue.filter(c => state.rated.has(c.id)), ...remaining]; state.index = state.rated.size; state.flipped = false; drawStudy();
    };
    $("#fc-audio").onclick = () => {
      if (!("speechSynthesis" in window)) return toast("Audio playback is not supported in this browser");
      const card = state.queue[state.index]; if (!card) return;
      window.speechSynthesis.cancel(); window.speechSynthesis.speak(new SpeechSynthesisUtterance(state.flipped ? card.back : card.front));
    };
    $("#fc-focus").onclick = () => { state.focus = !state.focus; $("#fc-study-panel").classList.toggle("fc-focus", state.focus); $("#fc-focus").textContent = state.focus ? "⤢" : "⛶"; };
    $$("[data-fc-source]").forEach(b => b.onclick = () => { state.source = b.dataset.fcSource; drawSource(); });
  }
  drawSource(); drawFilters(); drawDecks(); resetQueue();
};

/* ---------- planner ---------- */
PAGES.planner = async ([requestedId] = []) => {
  const [plans, docs, analytics] = await Promise.all([api("/plans"), api("/documents"), api("/analytics")]);
  const readyDocs = docs.filter(d => d.status === "ready"), topicRows = await Promise.all(COURSES.map(async c => [c.id, await api(`/courses/${c.id}/topics`)]));
  const topics = topicRows.flatMap(([, rows]) => rows), topicById = new Map(topics.map(t => [t.id, t]));
  const localDate = (offset = 0) => { const d = new Date(); d.setHours(12, 0, 0, 0); d.setDate(d.getDate() + offset); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const modeNames = { exam_focus: "Exam focus", balanced: "Balanced learning", revision_sprint: "Revision sprint" };
  const activePlanMeta = plans.find(p => String(p.id) === String(requestedId)) || (requestedId ? null : plans.find(p => p.days_left >= 0) || plans[0]) || null;
  const plan = activePlanMeta ? await api(`/plans/${activePlanMeta.id}`) : null;
  let scheduleFilter = "all";
  const updateTopStats = data => {
    $("#planner-study-hours").textContent = data.study_hours;
    $("#planner-done-tasks").textContent = `${data.completed_tasks}/${data.total_tasks}`;
    $("#planner-revision-tasks").textContent = `${data.revision_done}/${data.revision_total}`;
    $("#planner-flashcards-due").textContent = data.flashcards.due;
  };
  const completionPct = p => p?.tasks.length ? pct(p.tasks.filter(t => t.done).length, p.tasks.length) : 0;
  const topicOptions = courseId => `<option value="">All topics</option>${topics.filter(t => String(t.course_id) === String(courseId)).map(t => `<option value="${t.id}">${esc(t.name)}</option>`).join("")}`;
  const durationOptions = [["7", "1 week"], ["14", "2 weeks"], ["30", "1 month"], ["60", "2 months"], ["90", "3 months"], ["custom", "Choose exam date"]];
  const docOptions = readyDocs.length ? readyDocs.slice(0, 100).map(d => `<label class="planner-doc-option"><input class="planner-doc-check" type="checkbox" value="${d.id}"><span class="planner-doc-icon">▤</span><span><b>${esc(d.title)}</b><small>${esc(COURSES.find(c => String(c.id) === String(d.course_id))?.name || "Unassigned")} · ${d.pages || 0} pages</small></span></label>`).join("") : `<div class="planner-doc-empty">No processed documents yet. <a href="#/library">Open My Library →</a></div>`;
  app.innerHTML = `<section class="planner-hero"><div class="planner-hero-copy"><span class="planner-kicker">PLAN WITH PURPOSE · STUDY WITH CONFIDENCE</span><h1>Study <span>Planner</span></h1><p>Create a schedule from your syllabus, exam priorities, weak topics, and selected study documents.</p><div class="planner-hero-pills"><span>✓ Priority-aware planning</span><span>✓ Daily task schedule</span><span>✓ Real progress tracking</span></div></div><div class="planner-hero-art" aria-hidden="true"><div class="planner-calendar"><i></i><i></i><i></i><i></i><b>✓</b></div><div class="planner-target">◎<span>↗</span></div><div class="planner-spark">✦</div></div></section>
  <section class="stat planner-stats" aria-label="Study overview"><div><b id="planner-study-hours">0</b><span>study hours total</span></div><div><b id="planner-done-tasks">0/0</b><span>planned tasks complete</span></div><div><b id="planner-revision-tasks">0/0</b><span>revision tasks complete</span></div><div><b id="planner-flashcards-due">0</b><span>flashcards due</span></div></section>
  <section class="planner-builder" id="planner-builder"><div class="planner-builder-title"><span>⚡</span><div><h2>Create your study plan</h2><p>Choose your focus and let StudyMate arrange the work.</p></div></div>
    <div class="planner-form-grid"><label>Plan title<input id="planner-title" maxlength="120" value="Exam study plan"></label><label>Subject${sel("planner-course", [["", "Choose subject"], ...COURSES.map(c => [c.id, c.name])], "")}</label><label>Topic <small>(optional)</small><select id="planner-topic" disabled><option value="">Select a subject first</option></select></label><label>Study duration${sel("planner-duration", durationOptions, "14")}</label><label>Daily study time${sel("planner-hours", [["0.5", "30 minutes"], ["1", "1 hour"], ["1.5", "1.5 hours"], ["2", "2 hours"], ["3", "3 hours"], ["4", "4 hours"]], "2")}</label><label>Study mode${sel("planner-mode", [["exam_focus", "Exam focus"], ["balanced", "Balanced learning"], ["revision_sprint", "Revision sprint"]], "exam_focus")}</label></div>
    <div class="planner-custom-date" id="planner-custom-date" hidden><label>Exam date<input type="date" id="planner-exam-date" value="${localDate(14)}"></label><span id="planner-duration-hint">Study plan deadline</span></div>
    <details class="planner-docs-details"><summary>Include study documents <span>(${readyDocs.length} ready)</span></summary><div class="planner-docs-list">${docOptions}</div></details>
    <div class="planner-create-footer"><p id="planner-form-hint">Exam focus uses past-paper priorities and answer performance when available. Choose a subject or at least one document.</p><button id="planner-create">✦ Generate plan →</button></div>
  </section>
  <section class="planner-plan-library"><div class="planner-section-heading"><div><span class="planner-section-icon">▣</span><div><h2>Your saved plans</h2><p>Reopen a plan to continue where you left off.</p></div></div><span class="planner-plan-count">${plans.length} plan${plans.length === 1 ? "" : "s"}</span></div><div class="planner-plan-list">${plans.length ? plans.map(p => `<article class="planner-plan-chip ${plan && p.id === plan.id ? "on" : ""}"><a href="#/planner/${p.id}"><span class="planner-chip-name">${esc(p.title)}</span><small>${esc(p.exam_date)} · ${p.done}/${p.total} tasks</small><span class="planner-chip-progress"><i style="width:${pct(p.done, p.total)}%"></i></span></a><button class="planner-delete-plan" data-plan-delete="${p.id}" aria-label="Delete ${esc(p.title)}">×</button></article>`).join("") : `<div class="planner-empty-small">Your saved plans will appear here after you create one.</div>`}</div></section>
  <div class="planner-dashboard"><main class="planner-main-column"><div id="planner-detail"></div></main><aside class="planner-side-column">
    <section class="planner-side-card planner-quick"><h2><span>⚡</span> Quick actions</h2><button class="planner-action" id="planner-action-today"><i>▣</i><span><b>Study today's topics</b><small>Jump to tasks scheduled for today</small></span><em>›</em></button><button class="planner-action" id="planner-action-cards"><i>▤</i><span><b>Review flashcards</b><small>Strengthen recall with spaced practice</small></span><em>›</em></button><button class="planner-action" id="planner-action-questions"><i>？</i><span><b>Practice questions</b><small>Open your question bank</small></span><em>›</em></button><button class="planner-action" id="planner-action-analytics"><i>▥</i><span><b>View analytics</b><small>See your logged study activity</small></span><em>›</em></button></section>
    <section class="planner-side-card planner-log-card"><h2><span>◷</span> Log study time</h2><p>Record a completed focus session in your analytics.</p><label>Minutes studied${sel("planner-session-minutes", [["15", "15 minutes"], ["25", "25 minutes"], ["45", "45 minutes"], ["60", "60 minutes"]], "25")}</label><label>Link to a plan task<select id="planner-session-task"><option value="">No specific task</option>${plan ? plan.tasks.filter(t => !t.done).slice(0, 40).map(t => `<option value="${t.id}">${esc(t.title)}</option>`).join("") : ""}</select></label><button id="planner-log-session">Save study session</button></section>
    <section class="planner-side-card planner-tips"><h2><span>✦</span> Study tips</h2><p><i>✓</i>Start with the task that matters most for your exam.</p><p><i>✓</i>Break longer topics into focused sessions.</p><p><i>✓</i>Mark tasks complete as you finish them.</p><p><i>✓</i>Review flashcards between study sessions.</p></section>
  </aside></div>`;

  function drawPlan() {
    const el = $("#planner-detail");
    if (!plan) { el.innerHTML = `<section class="planner-no-plan"><div class="planner-no-plan-icon">▣</div><h2>Your plan will appear here</h2><p>Choose a subject with syllabus topics, or select processed documents, then generate a schedule.</p><button id="planner-create-first">Create your first plan →</button></section>`; $("#planner-create-first").onclick = () => $("#planner-builder").scrollIntoView({ behavior: "smooth", block: "start" }); return; }
    const tasks = plan.tasks, done = tasks.filter(t => t.done).length, percent = completionPct(plan);
    const totalMinutes = tasks.reduce((sum, t) => sum + (t.minutes || 0), 0), scheduledDays = new Set(tasks.map(t => t.day)).size;
    const dayGroups = new Map();
    tasks.filter(t => scheduleFilter === "all" || scheduleFilter === "today" && t.day === localDate() || scheduleFilter === "pending" && !t.done || scheduleFilter === "completed" && t.done)
      .forEach(t => { if (!dayGroups.has(t.day)) dayGroups.set(t.day, []); dayGroups.get(t.day).push(t); });
    const days = [...dayGroups.entries()].sort(([a], [b]) => a.localeCompare(b));
    const schedule = days.length ? days.map(([day, list]) => {
      const dayDate = new Date(day + "T12:00:00"), heading = day === localDate() ? "Today" : dayDate.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
      return `<section class="planner-day-group" ${day === localDate() ? 'id="planner-today"' : ""}><div class="planner-day-heading"><div><span class="planner-day-dot ${day < localDate() ? "past" : ""}">${day === localDate() ? "●" : "○"}</span><div><h3>${esc(heading)}</h3><small>${esc(day)} · ${list.length} task${list.length === 1 ? "" : "s"}</small></div></div><span>${list.reduce((sum, t) => sum + t.minutes, 0)} min</span></div><div class="planner-task-list">${list.map(t => {
        const status = t.done ? "Completed" : t.day < localDate() ? "Overdue" : t.day === localDate() ? "Today" : "Upcoming";
        const actionUrl = t.doc_id ? `#/doc/${t.doc_id}/notes` : t.topic_id ? "#/cards" : "#/cards";
        return `<article class="planner-task ${t.done ? "is-done" : ""} ${!t.done && t.day === localDate() ? "is-today" : ""}"><label class="planner-task-check"><input type="checkbox" data-task="${t.id}" ${t.done ? "checked" : ""} aria-label="Mark ${esc(t.title)} completed"><span></span></label><div class="planner-task-copy"><div><b>${esc(t.title)}</b>${badge(t.kind === "revision" ? "Revision" : "Study", t.kind === "revision" ? "warn" : "")}</div><p>${esc(t.reason || "Scheduled study task")}</p></div><div class="planner-task-meta"><span class="planner-status ${t.done ? "done" : t.day < localDate() ? "overdue" : t.day === localDate() ? "today" : ""}">${status}</span><small>${t.minutes} min</small><a href="${actionUrl}" aria-label="Open study tools">›</a></div></article>`;
      }).join("")}</div></section>`;
    }).join("") : `<div class="planner-empty-schedule">${scheduleFilter === "today" ? "No tasks are scheduled for today." : scheduleFilter === "completed" ? "No completed tasks yet." : "No tasks match this view."}</div>`;
    const mode = modeNames[plan.mode] || modeNames.exam_focus, topicName = plan.topic_id ? topicById.get(plan.topic_id)?.name : "";
    el.innerHTML = `<section class="planner-plan-detail"><header class="planner-detail-header"><div><span class="planner-kicker-dark">YOUR PERSONALIZED STUDY PLAN</span><h2>${esc(plan.title)}</h2><div class="planner-detail-tags">${badge(mode)}${topicName ? badge(topicName, "ok") : ""}<span>${plan.days_left >= 0 ? `${plan.days_left} days until exam` : `${Math.abs(plan.days_left)} days past exam date`}</span></div></div><div class="planner-detail-actions"><button class="ghost" id="planner-print" title="Print or save as PDF">⇩ <span>Save PDF</span></button><button class="ghost" id="planner-share" title="Share or copy plan">↗ <span>Share</span></button><button class="ghost" id="planner-delete-active" title="Delete plan">⌫</button></div></header>
      <div class="planner-overview"><div class="planner-progress-box"><div class="planner-progress-ring" style="--planner-progress:${percent}%"><b>${percent}%</b></div><div><strong>Overall progress</strong><small>${done} of ${tasks.length} tasks completed</small></div></div><div class="planner-overview-facts"><h3>Plan overview</h3><div><i>▣</i><span><small>Exam date</small><b>${esc(plan.exam_date)}</b></span></div><div><i>◷</i><span><small>Daily study time</small><b>${plan.hours_per_day} hr${plan.hours_per_day === 1 ? "" : "s"}</b></span></div><div><i>⌁</i><span><small>Schedule</small><b>${scheduledDays} active days · ${Math.round(totalMinutes / 60 * 10) / 10} planned hrs</b></span></div></div><div class="planner-progress-note"><span>✦</span><div><b>${percent === 100 ? "Plan complete!" : percent >= 60 ? "Great progress!" : percent ? "Keep building momentum" : "Ready to get started"}</b><p>${percent === 100 ? "You completed every scheduled task." : "Small, consistent study sessions move you forward."}</p></div><div class="planner-note-bars"><i></i><i></i><i></i></div></div></div>
      <div class="planner-schedule-head"><div><h3>Study schedule</h3><p>Each task shows why it is on your plan.</p></div><div class="planner-schedule-filters" role="group" aria-label="Filter scheduled tasks">${[["all", "All"], ["today", "Today"], ["pending", "Pending"], ["completed", "Done"]].map(([key, label]) => `<button class="${scheduleFilter === key ? "on" : ""}" data-schedule-filter="${key}">${label}</button>`).join("")}</div></div><div class="planner-schedule">${schedule}</div>${tasks.some(t => t.day === localDate() && !t.done) ? `<button class="planner-complete-today" id="planner-complete-today">✓ Mark today's tasks complete</button>` : ""}</section>`;
    $$("[data-schedule-filter]", el).forEach(b => b.onclick = () => { scheduleFilter = b.dataset.scheduleFilter; drawPlan(); });
    $$("[data-task]", el).forEach(input => input.onchange = async () => {
      const task = tasks.find(t => String(t.id) === input.dataset.task), next = input.checked;
      input.disabled = true;
      try { await api(`/tasks/${task.id}`, { method: "PATCH", json: { done: next } }); task.done = next; drawPlan(); }
      catch (e) { input.checked = task.done; input.disabled = false; fail(e); return; }
      try { updateTopStats(await api("/analytics")); } catch (e) { fail(e); }
    });
    $("#planner-complete-today")?.addEventListener("click", async () => {
      const pending = tasks.filter(t => t.day === localDate() && !t.done); let completed = 0;
      for (const task of pending) { try { await api(`/tasks/${task.id}`, { method: "PATCH", json: { done: true } }); task.done = true; completed++; } catch (e) { drawPlan(); toast(`${completed} tasks completed before an error: ${e.message}`); return; } }
      drawPlan(); try { updateTopStats(await api("/analytics")); } catch (e) { fail(e); }
      toast(`${completed} task${completed === 1 ? "" : "s"} marked complete`);
    });
    $("#planner-print").onclick = () => window.print();
    $("#planner-share").onclick = async () => {
      const summary = `${plan.title}\nExam date: ${plan.exam_date}\nProgress: ${done}/${tasks.length} tasks (${percent}%)\n${tasks.map(t => `${t.day} · ${t.title} · ${t.minutes} min${t.done ? " · done" : ""}`).join("\n")}`;
      try { if (navigator.share) await navigator.share({ title: plan.title, text: summary }); else if (navigator.clipboard) { await navigator.clipboard.writeText(summary); toast("Plan summary copied"); } else throw new Error("Sharing or clipboard access is not available in this browser"); }
      catch (e) { if (e.name !== "AbortError") fail(e); }
    };
    $("#planner-delete-active").onclick = async () => {
      if (!await confirmBox("Delete this study plan and all its tasks?")) return;
      try { await api(`/plans/${plan.id}`, { method: "DELETE" }); location.hash = "#/planner"; route(); } catch (e) { fail(e); }
    };
  }
  updateTopStats(analytics); drawPlan();
  $("#planner-duration").onchange = () => {
    const custom = $("#planner-duration").value === "custom"; $("#planner-custom-date").hidden = !custom;
    $("#planner-duration-hint").textContent = custom ? "Select a future exam date." : `Target date: ${localDate(+$("#planner-duration").value)}`;
  };
  $("#planner-duration").dispatchEvent(new Event("change"));
  $("#planner-course").onchange = () => {
    const courseId = $("#planner-course").value;
    $("#planner-topic").innerHTML = courseId ? topicOptions(courseId) : `<option value="">Select a subject first</option>`;
    $("#planner-topic").disabled = !courseId || !topics.some(t => String(t.course_id) === String(courseId));
  };
  $("#planner-create").onclick = async () => {
    const courseId = $("#planner-course").value ? +$("#planner-course").value : null;
    const topicId = $("#planner-topic").value ? +$("#planner-topic").value : null;
    const docIds = $$(".planner-doc-check:checked").map(x => +x.value);
    const duration = $("#planner-duration").value, examDate = duration === "custom" ? $("#planner-exam-date").value : localDate(+duration);
    const hours = +$("#planner-hours").value, title = $("#planner-title").value.trim();
    if (!title) return toast("Enter a plan title");
    if (!courseId && !docIds.length) return toast("Choose a subject or at least one processed document");
    if (!examDate || examDate <= localDate()) return toast("Choose an exam date in the future");
    if (!Number.isFinite(hours) || hours < 0.5 || hours > 14) return toast("Daily study time must be between 0.5 and 14 hours");
    const btn = $("#planner-create"); btn.disabled = true;
    try { const result = await api("/plans", { json: { title, course_id: courseId, topic_id: topicId, exam_date: examDate, hours_per_day: hours, mode: $("#planner-mode").value, doc_ids: docIds } }); toast(`${result.tasks} study tasks planned`); location.hash = `#/planner/${result.id}`; route(); }
    catch (e) { fail(e); btn.disabled = false; }
  };
  $$("[data-plan-delete]").forEach(b => b.onclick = async () => {
    if (!await confirmBox("Delete this study plan and all its tasks?")) return;
    try { await api(`/plans/${b.dataset.planDelete}`, { method: "DELETE" }); if (String(plan?.id) === b.dataset.planDelete) location.hash = "#/planner"; route(); } catch (e) { fail(e); }
  });
  $("#planner-action-today").onclick = () => { if (!plan) return $("#planner-builder").scrollIntoView({ behavior: "smooth" }); scheduleFilter = "today"; drawPlan(); $("#planner-today")?.scrollIntoView({ behavior: "smooth", block: "center" }); };
  $("#planner-action-cards").onclick = () => { location.hash = "#/cards"; };
  $("#planner-action-questions").onclick = () => { location.hash = "#/qbank"; };
  $("#planner-action-analytics").onclick = () => { location.hash = "#/analytics"; };
  $("#planner-log-session").onclick = async () => {
    const minutes = +$("#planner-session-minutes").value, selectedTask = plan?.tasks.find(t => String(t.id) === $("#planner-session-task").value);
    try { await api("/sessions", { json: { minutes, doc_id: selectedTask?.doc_id || null, topic_id: selectedTask?.topic_id || null, kind: "study" } }); toast(`${minutes} minutes added to study analytics`); }
    catch (e) { fail(e); return; }
    try { updateTopStats(await api("/analytics")); } catch (e) { fail(e); }
  };
};

/* ---------- analytics ---------- */
PAGES.analytics = async () => {
  const a = await api("/analytics"), f = a.flashcards, days = Object.entries(a.daily_minutes);
  app.innerHTML = `<h1>Study Analytics</h1><p class="sub">Real activity only. An empty chart means you haven't done that activity yet.</p>
  <div class="stat"><div><b>${a.study_hours}</b><span>study hours total</span></div><div><b>${a.consistency_days_30}/30</b><span>active days (30d)</span></div><div><b>${a.completed_tasks}/${a.total_tasks}</b><span>planned tasks done</span></div><div><b>${a.revision_done}/${a.revision_total}</b><span>revision done</span></div><div><b>${a.quiz_attempts ? pct(a.quiz_correct, a.quiz_attempts) + "%" : "—"}</b><span>quiz accuracy (${a.quiz_attempts})</span></div><div><b>${f.known_pct ?? "—"}${f.known_pct != null ? "%" : ""}</b><span>flashcards known</span></div></div>
  <div class="col2"><div class="card"><h2>Study minutes per day</h2>${days.length ? lineChart(days.map(d => d[0].slice(5)), [{ name: "minutes", data: days.map(d => d[1]) }]) : empty("Log study time from a document page.")}</div>
  <div class="card"><h2>Flashcard progress</h2>${f.total ? barChart([{ k: "New", v: f.new }, { k: "Learning", v: f.learning, c: "var(--sec)" }, { k: "Mature (21d+)", v: f.mature, c: "var(--ok)" }]) : empty("No flashcards yet.")}</div>
  <div class="card"><h2>Topic performance (answer evaluations)</h2>${a.topic_performance.length ? barChart(a.topic_performance.map(t => ({ k: t.topic, v: t.avg_pct, c: t.avg_pct < 50 ? "var(--bad)" : t.avg_pct < 70 ? "var(--warn)" : "var(--ok)" })), { unit: "%", max: 100 }) : empty("Evaluate answers and link them to a topic.")}</div>
  <div class="card"><h2>Weak topics</h2>${a.weak_topics.length ? a.weak_topics.map(t => `<p>${esc(t.topic)} ${badge(t.avg_pct + "%", "bad")} <span class="mut">${t.attempts} attempt(s)</span></p>`).join("") : empty("No weak topics found.")}</div></div>`;
};

/* ---------- settings ---------- */
PAGES.settings = async () => {
  app.innerHTML = `<h1>Settings</h1><div class="card"><h2>Appearance</h2><p><button class="ghost" id="th">Toggle dark / light</button> <span class="mut">Saved on this device.</span></p></div>
  <div class="card"><h2>Courses and syllabus</h2><p class="mut">The syllabus is the reference for classifying exam questions. Topics are never invented.</p><div class="row"><div><label>Course name</label><input id="cn"></div><div><label>University</label><input id="cu"></div><div><label>Department</label><input id="cd"></div><div><label>Code</label><input id="cc"></div><div><label>Semester</label><input id="cs"></div><div class="fit"><button id="ca">Add course</button></div></div></div>
  <div id="cl">${COURSES.length ? COURSES.map(c => `<div class="card"><div class="row" style="align-items:center"><div><b>${esc(c.name)}</b> <span class="mut">${esc(c.code)} ${esc(c.university)} ${esc(c.department)} ${esc(c.semester)}</span></div><div class="fit"><a href="#/exam/${c.id}"><button class="sm">Syllabus & papers</button></a> <button class="sm danger" data-d="${c.id}">Delete</button></div></div></div>`).join("") : empty("No courses yet.")}</div>`;
  $("#th").onclick = () => $("#theme").click();
  $("#ca").onclick = async () => { try { await api("/courses", { json: { name: $("#cn").value, university: $("#cu").value, department: $("#cd").value, code: $("#cc").value, semester: $("#cs").value } }); route(); } catch (e) { fail(e); } };
  $$("[data-d]").forEach(b => b.onclick = async () => { if (await confirmBox("Delete this course, its syllabus and topic links? Papers of this course are removed too.")) { await api("/courses/" + b.dataset.d, { method: "DELETE" }); route(); } });
};

/* ---------- Exam Pattern Intelligence ---------- */
const ETYPES = ["CT", "Midterm", "Final", "Quiz", "Assignment", "Other"];
PAGES.exam = async ([cid, tab = "dash"]) => {
  if (!COURSES.length) { app.innerHTML = `<section class="exam-hero"><div class="exam-hero-copy"><span class="exam-kicker">EVIDENCE-BASED EXAM PREPARATION</span><h1>Exam Pattern <span>Intelligence</span></h1><p>Discover historical topic frequency, marks, question trends, and revision priorities.</p><div class="exam-hero-tags"><span>✓ Pattern analysis</span><span>✓ Important topics</span><span>✓ Question trends</span></div></div><div class="exam-hero-art" aria-hidden="true"><div class="exam-art-sheet">▤<i>✓</i></div><div class="exam-art-target">◎<b>↗</b></div><span>✦</span></div></section><div class="card exam-no-course">${empty("Create a course and add its syllabus to begin exam analysis. <p><a href='#/settings'>Set up a course →</a></p>")}</div>`; return; }
  cid = +cid || +sessionStorage.getItem("sm_course") || COURSES[0].id; sessionStorage.setItem("sm_course", cid);
  const course = COURSES.find(c => c.id === cid) || COURSES[0]; cid = course.id;
  app.innerHTML = `<section class="exam-hero"><div class="exam-hero-copy"><span class="exam-kicker">EVIDENCE-BASED EXAM PREPARATION</span><h1>Exam Pattern <span>Intelligence</span></h1>
    <p>Discover historical topic frequency, marks, question trends, and revision priorities.</p><div class="exam-hero-tags"><span>✓ Pattern analysis</span><span>✓ Important topics</span><span>✓ Question trends</span><span>✓ Performance insights</span></div><label class="exam-course-inline" for="cc"><span>ACTIVE COURSE</span>${sel("cc", COURSES.map(c => [c.id, `${c.name}${c.code ? " · " + c.code : ""}`]), cid)}</label></div>
    <div class="exam-hero-art" aria-hidden="true"><div class="exam-art-sheet">▤<i>✓</i></div><div class="exam-art-target">◎<b>↗</b></div><span>✦</span><i class="exam-art-spark">⌁</i></div></section>
  <div class="tabs exam-nav">${[["dash", "Overview"], ["papers", "Papers & review"], ["syllabus", "Syllabus"], ["similar", "Repeated questions"], ["priority", "Priorities & weights"], ["report", "Reports"]].map(([k, v]) => `<button data-t="${k}" class="${tab === k ? "on" : ""}">${v}</button>`).join("")}</div><div id="ep">${skel()}</div>`;
  $("#cc").onchange = () => location.hash = `#/exam/${$("#cc").value}/${tab}`; $$(".tabs button").forEach(b => b.onclick = () => location.hash = `#/exam/${cid}/${b.dataset.t}`);
  await ({ dash: examDash, papers: examPapers, syllabus: examSyllabus, similar: examSimilar, priority: examPriority, report: examReport }[tab] || examDash)(course, $("#ep"));
};
function examUploadCard(c) {
  return `<section class="exam-upload-card"><div class="exam-upload-heading"><span>⇧</span><div><h2>Upload exam papers</h2><p>Extract questions from past papers.</p></div></div>
    <div class="exam-dropzone" id="ep-drop"><div class="exam-drop-icon">▤</div><b>Drop papers here</b><span>or choose files (PDF, PNG, JPG, WEBP)</span>
      <button class="ghost sm" type="button" id="ep-browse">Browse files</button><input id="pf" type="file" multiple accept="application/pdf,image/png,image/jpeg,image/webp" hidden><small id="ep-files">No files selected</small></div>
    <div class="exam-upload-fields"><label>Exam type${sel("pe", ETYPES, "Final")}</label><label>Academic year<input id="py" inputmode="numeric" placeholder="2025"></label><label>Semester<input id="ps" value="${esc(c.semester)}" maxlength="30"></label><label>Exam date<input id="pd" type="date"></label></div>
    <button id="pu" class="exam-upload-submit">Upload & analyse</button><div class="bar exam-upload-progress" id="pp" hidden><i style="width:0"></i></div>
    <p class="exam-upload-note">Scanned papers use OCR and need review before they count in analysis.</p></section>`;
}
function wireExamUpload(c) {
  const fileInput = $("#pf"), drop = $("#ep-drop");
  const showFiles = () => { const files = [...fileInput.files]; $("#ep-files").textContent = files.length ? files.map(f => f.name).join(", ") : "No files selected"; };
  $("#ep-browse").onclick = () => fileInput.click();
  fileInput.onchange = showFiles;
  drop.ondragover = e => { e.preventDefault(); drop.classList.add("dragging"); };
  drop.ondragleave = () => drop.classList.remove("dragging");
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove("dragging"); if (e.dataTransfer?.files.length) { fileInput.files = e.dataTransfer.files; showFiles(); } };
  $("#pu").onclick = async () => {
    const files = [...fileInput.files]; if (!files.length) return toast("Choose at least one paper");
    dis("#pu", true); $("#pp").hidden = false; $(".exam-upload-progress i").style.width = "0%";
    try {
      const uploadIds = [];
      for (let i = 0; i < files.length; i++) uploadIds.push(await uploadFile(files[i], p => { $(".exam-upload-progress i").style.width = Math.round((i + p / 100) / files.length * 100) + "%"; }));
      const form = new FormData(); form.append("upload_ids", uploadIds.join(",")); form.append("course_id", c.id); form.append("exam_type", $("#pe").value);
      form.append("academic_year", $("#py").value.trim()); form.append("semester", $("#ps").value.trim()); form.append("exam_date", $("#pd").value);
      const result = await api("/exam/papers", { form }), failed = result.results.filter(x => x.error);
      if (failed.length) toast(failed.map(x => `${x.filename}: ${x.error}`).join(" | "));
      else toast(`${result.results.length} paper(s) analysed. Review OCR or unclassified results.`);
      route();
    } catch (e) { fail(e); }
    finally { dis("#pu", false); const progress = $("#pp"); if (progress) progress.hidden = true; }
  };
}
async function examDash(c, el) {
  const qs = new URLSearchParams(location.hash.split("?")[1] || ""), f = Object.fromEntries(qs); const D = await api(`/exam/courses/${c.id}/dashboard?` + new URLSearchParams({ exam_type: f.exam_type || "", year: f.year || "", semester: f.semester || "" }));
  const papers = await api(`/exam/papers?course_id=${c.id}`), recent = [...papers].sort((a, b) => String(b.created || "").localeCompare(String(a.created || "")) || b.id - a.id).slice(0, 4), fl = D.filters;
  const fmtConfidence = D.avg_confidence == null ? "—" : Math.round(D.avg_confidence * 100) + "%";
  const latestPaper = recent[0], latestDate = latestPaper?.created ? new Date(String(latestPaper.created).replace(" ", "T")).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "—";
  el.innerHTML = `<div class="exam-filterbar"><div><label>Exam type</label>${sel("fe", [["", "All types"], ...fl.exam_types], f.exam_type || "")}</div><div><label>Academic year</label>${sel("fy", [["", "All years"], ...fl.years], f.year || "")}</div><div><label>Semester</label>${sel("fs", [["", "All semesters"], ...fl.semesters], f.semester || "")}</div><button id="fg">Apply filters</button></div>
    ${D.pending_review ? `<div class="exam-review-alert">⚠ &nbsp; ${D.pending_review} paper(s) need review before their questions count in analysis. <a href="#/exam/${c.id}/papers">Review papers →</a></div>` : ""}
    <div class="exam-stat-grid"><div><i>▤</i><b>${D.total_papers}</b><span>Exams analysed</span></div><div><i>🏆</i><b>${D.recognized_topics}</b><span>Key topics identified</span></div><div><i>◎</i><b>${fmtConfidence}</b><span>Classification confidence</span></div><div><i>◷</i><b>${latestDate}</b><span>${latestPaper ? "Latest uploaded paper" : "No analyses yet"}</span></div></div>
    <div class="exam-overview-grid"><aside class="exam-overview-side">${examUploadCard(c)}<section class="exam-recent-card"><div class="exam-subhead"><h2>Recent analyses</h2><a href="#/exam/${c.id}/papers">View all →</a></div>
      ${recent.length ? recent.map(p => `<article class="exam-recent-item"><span class="exam-file-icon">${p.mime === "application/pdf" ? "PDF" : "IMG"}</span><div><b>${esc(p.title)}</b><small>${esc([p.exam_type, p.academic_year].filter(Boolean).join(" · ") || "Exam paper")} · ${p.questions} question${p.questions === 1 ? "" : "s"}</small>${badge(p.status.replace("_", " "), p.status === "ready" ? "ok" : p.status === "error" ? "bad" : "warn")}</div><button class="ghost sm" data-review="${p.id}" aria-label="Review ${esc(p.title)}">›</button></article>`).join("") : empty("Your uploaded papers will appear here.")}</section></aside>
      <section class="exam-overview-main"><div class="exam-insight-tabs">${[["insights", "✦ Key insights"], ["topics", "▤ Topic analysis"], ["trends", "▥ Question trends"], ["tips", "★ Study tips"]].map(([key, label]) => `<button data-view="${key}" class="${key === "insights" ? "on" : ""}">${label}</button>`).join("")}</div><div id="exam-dash-panel"></div></section></div>`;
  let activeView = "insights";
  const renderPanel = () => {
    const topTopics = D.frequency.slice(0, 5), types = Object.entries(D.question_types).sort((a, b) => b[1] - a[1]);
    if (activeView === "insights") {
      const important = D.priority.rows.slice(0, 5), typeLabel = { mcq: "Multiple choice", short: "Short answer", broad: "Extended response", analytical: "Analytical", numerical: "Numerical", problem_solving: "Problem solving", definition: "Definition", comparison: "Comparison", diagram: "Diagram", truefalse: "True / false", fillblank: "Fill in the blank", "?": "Unclassified" };
      $("#exam-dash-panel").innerHTML = `<section class="exam-insight-card exam-insight-showcase"><div class="exam-subhead"><h2>⭐ Key insights from your exam pattern</h2><span class="exam-evidence-tag">● Based on ${D.total_papers} analysed exam${D.total_papers === 1 ? "" : "s"}</span></div><div class="exam-showcase-grid">
        <div class="exam-confidence-wrap"><div class="exam-confidence-ring" style="--exam-confidence:${D.avg_confidence == null ? 0 : Math.round(D.avg_confidence * 100)}%"><div><b>${fmtConfidence}</b><span>Classification<br>confidence</span></div></div><small>${D.total_questions} questions analysed</small></div>
        <section class="exam-showcase-column"><h3>Top important topics</h3>${important.length ? `<div class="exam-important-list">${important.map((r, i) => `<div><b>${i + 1}</b><span><strong>${esc(r.topic)}</strong><small>${esc(r.reason)}</small></span><em>${badge(r.level, r.level === "High" ? "bad" : r.level === "Medium" ? "warn" : "")}</em></div>`).join("")}</div>` : empty("Priorities appear after questions are classified against a course syllabus.")}<a class="exam-inline-link" href="#/exam/${c.id}/priority">View priority analysis →</a></section>
        <section class="exam-showcase-column"><h3>Exam pattern snapshot</h3>${types.length ? `<div class="exam-type-list">${types.slice(0, 5).map(([key, value]) => { const percent = D.total_questions ? Math.round(value / D.total_questions * 100) : 0; return `<div><span><b>${esc(typeLabel[key] || key)}</b><small>${value} question${value === 1 ? "" : "s"} · ${percent}%</small></span><i><em style="width:${percent}%"></em></i></div>`; }).join("")}</div>` : empty("Question format data will appear after papers are analysed.")}<p class="exam-evidence-note">${D.priority.disclaimer ? esc(D.priority.disclaimer) : "Upload and review past papers to reveal evidence-based trends."}</p></section>
        </div></section>`;
    } else if (activeView === "topics") {
      $("#exam-dash-panel").innerHTML = `<div class="exam-insight-grid"><section class="exam-insight-card"><h2>Topic frequency across papers</h2>${barChart(D.frequency.map(r => ({ k: r.topic, v: r.pct, c: r.topic_id ? "" : "var(--mut)" })), { unit: "%", max: 100 })}</section>
        <section class="exam-insight-card"><h2>Marks by topic</h2>${barChart(D.marks.by_topic.map(r => ({ k: r.key, v: r.marks })), { unit: " marks" })}<p class="mut">${D.marks.without_marks} question(s) without marks are excluded.</p></section>
        <section class="exam-insight-card exam-insight-wide"><h2>Topic evidence</h2>${D.frequency.length ? table(["Topic", "Appearances", "Papers", "% of papers", "Marks", "Confidence"], D.frequency.map(r => [esc(r.topic), r.appearances, r.papers, r.pct + "%", r.marks, r.avg_confidence])) : empty("No topic data yet.")}</section></div>`;
    } else if (activeView === "trends") {
      const typeSeries = Object.entries(D.trends.qtypes).map(([name, data]) => ({ name, data }));
      $("#exam-dash-panel").innerHTML = `<div class="exam-insight-grid"><section class="exam-insight-card"><h2>Marks by year</h2>${lineChart(D.trends.years, [{ name: "Total marks", data: D.trends.marks_by_year }])}</section>
        <section class="exam-insight-card"><h2>Papers per year</h2>${lineChart(D.trends.years, [{ name: "Reviewed papers", data: D.trends.papers_per_year }])}</section>
        <section class="exam-insight-card"><h2>Question types by year</h2>${typeSeries.length ? lineChart(D.trends.years, typeSeries) : empty("No question type data yet.")}</section>
        <section class="exam-insight-card"><h2>Topic direction</h2>${D.trends.topics.length ? table(["Topic", ...D.trends.years, "Direction"], D.trends.topics.map(t => [esc(t.topic), ...t.series, esc(t.direction)])) : empty("No trend data yet.")}<p class="mut">${esc(D.trends.note)}</p></section></div>`;
    } else {
      $("#exam-dash-panel").innerHTML = `<div class="exam-insight-grid"><section class="exam-insight-card exam-tips-card"><h2>Focus your revision</h2>${D.priority.rows.length ? D.priority.rows.slice(0, 5).map((r, i) => `<article class="exam-tip-item"><b>${i + 1}</b><div><strong>${esc(r.topic)}</strong>${badge(r.level, r.level === "High" ? "bad" : r.level === "Medium" ? "warn" : "")}<p>${esc(r.reason)}</p></div></article>`).join("") : empty("Add syllabus topics and classify questions to get evidence-based study priorities.")}<p class="exam-disclaimer">${esc(D.priority.disclaimer)}</p></section>
        <section class="exam-insight-card"><h2>Next steps</h2><a class="exam-quick-action" href="#/exam/${c.id}/papers">Review extracted questions <span>→</span></a><a class="exam-quick-action" href="#/exam/${c.id}/priority">Practise priority topics <span>→</span></a><a class="exam-quick-action" href="#/planner">Build a study plan <span>→</span></a><a class="exam-quick-action" href="#/exam/${c.id}/report">Download analysis report <span>→</span></a></section></div>`;
    }
  };
  $$(".exam-insight-tabs button").forEach(b => b.onclick = () => { activeView = b.dataset.view; $$(".exam-insight-tabs button").forEach(x => x.classList.toggle("on", x === b)); renderPanel(); });
  $$("[data-review]").forEach(b => b.onclick = () => reviewPaper(+b.dataset.review, c));
  wireExamUpload(c); renderPanel();
  $("#fg").onclick = () => location.hash = `#/exam/${c.id}/dash?exam_type=${$("#fe").value}&year=${$("#fy").value}&semester=${$("#fs").value}`;
  el.insertAdjacentHTML("beforeend", `<section class="exam-quick-panel"><div><span>⌁</span><div><h2>Quick actions</h2><p>Continue from insight to practice.</p></div></div><div class="exam-quick-links"><a href="#/exam/${c.id}/priority"><i>▥</i> View detailed analysis <b>→</b></a><a href="#/planner"><i>▣</i> Generate study plan <b>→</b></a><a href="#/exam/${c.id}/priority"><i>▷</i> Practice important questions <b>→</b></a></div></section>`);
}
function prioTable(P) { if (!P.rows.length) return empty("Priorities appear once questions are classified."); return `${P.warning ? `<p>${badge(P.warning, "warn")}</p>` : ""}${table(["Topic", "Priority", "Score", "Why"], P.rows.map(r => [esc(r.topic), badge(r.level, r.level === "High" ? "bad" : r.level === "Medium" ? "warn" : ""), r.score, `<span class="mut">${esc(r.reason)}</span>`]))}<p class="mut"><b>${esc(P.disclaimer)}</b></p>`; }
async function examPapers(c, el) {
  const papers = await api(`/exam/papers?course_id=${c.id}`);
  el.innerHTML = `${examUploadCard(c)}<div class="card"><div class="exam-subhead"><h2>${papers.length} paper(s)</h2><span>Review extracted questions before trusting the analysis.</span></div>${papers.length ? table(["Paper", "Type", "Year", "Questions", "Status", ""], papers.map(p => [esc(p.title), esc(p.exam_type), esc(p.academic_year), `${p.questions} (${p.reviewed} reviewed)`, badge(p.status.replace("_", " "), p.status === "ready" ? "ok" : p.status === "error" ? "bad" : "warn") + (p.error ? `<br><span class="mut">${esc(p.error)}</span>` : ""), `<button class="sm" data-r="${p.id}">Review questions</button> <button class="sm danger" data-x="${p.id}">Delete</button>`])) : empty("No papers yet. Upload a PDF or scanned image above to get started.")}</div>`;
  wireExamUpload(c);
  $$("[data-x]").forEach(b => b.onclick = async () => { if (await confirmBox("Delete this paper from the analysis?")) { await api("/exam/papers/" + b.dataset.x, { method: "DELETE" }); route(); } });
  $$("[data-r]").forEach(b => b.onclick = () => reviewPaper(+b.dataset.r, c));
}
async function reviewPaper(pid, c) {
  const p = await api("/exam/papers/" + pid), topics = await api(`/courses/${c.id}/topics`); const w = document.createElement("div"); w.style.minWidth = "min(860px,90vw)";
  const topt = cur => `<option value="">Unclassified</option>` + topics.map(t => `<option value="${t.id}" ${cur === t.id ? "selected" : ""}>${esc(t.name)}</option>`).join("");
  w.innerHTML = `<h2>${esc(p.title)} ${badge(p.exam_type)} ${badge(p.status.replace("_", " "), p.status === "ready" ? "ok" : "warn")}</h2><p class="mut">${p.ocr_used ? "OCR was used, so please compare each line with the original page. " : ""}Fix wording, marks or topic, then approve. Questions below 0.5 confidence are highlighted.</p>
  <p><button class="sm ghost" data-pg>View original ${p.mime === "application/pdf" ? "page 1" : "image"}</button> <button class="sm ghost" data-ra>Re-extract</button> <button class="sm ghost" data-rc>Re-classify</button> <button class="sm" data-ok>Approve all questions</button></p>
  <div class="tw"><table><thead><tr><th>#</th><th>Question text</th><th>Marks</th><th>Type</th><th>Topic</th><th>Conf.</th><th></th></tr></thead><tbody>${p.questions.map(q => `<tr data-q="${q.id}" ${(q.confidence || 0) < 0.5 || (q.ocr_conf != null && q.ocr_conf < .8) ? 'style="background:var(--warnbg)"' : ""}><td>${esc(q.number)}<br><a href="#" data-p="${q.page}" class="mut">p.${q.page}</a></td><td><textarea style="min-height:56px">${esc(q.text)}</textarea></td><td><input type="number" step="0.5" value="${q.marks ?? ""}" style="width:64px"></td><td>${sel("t" + q.id, ["", ...["mcq", "short", "broad", "analytical", "numerical", "problem_solving", "definition", "comparison", "diagram"]], q.qtype || "")}</td><td><select>${topt(q.topic_id)}</select></td><td>${q.confidence ?? 0}<br><span class="mut">${esc(q.classif_source || "")}</span></td><td><button class="sm" data-s>Save</button> <button class="sm danger" data-d>✕</button></td></tr>`).join("")}</tbody></table></div>
  <details style="margin-top:10px"><summary>Add a missing question</summary><div class="row"><div><label>Text</label><textarea id="nt"></textarea></div><div class="fit"><label>Marks</label><input id="nm" type="number" style="width:70px"></div><div class="fit"><button id="na">Add</button></div></div></details>`;
  openModal(w);
  $("[data-pg]", w).onclick = () => { closeModal(); viewPage(`/exam/papers/${pid}/page/1.png`, 1, null, "Question paper page"); };
  $$("[data-p]", w).forEach(a => a.onclick = e => { e.preventDefault(); closeModal(); viewPage(`/exam/papers/${pid}/page/${a.dataset.p}.png`, +a.dataset.p, null, "Question paper page"); });
  $$("tr[data-q]", w).forEach(tr => { const id = tr.dataset.q;
    $("[data-s]", tr).onclick = async () => { const tid = $("select:last-of-type", tr).value, body = { text: $("textarea", tr).value, qtype: $("select", tr).value || undefined, marks: $("input", tr).value === "" ? undefined : +$("input", tr).value }; if (tid) body.topic_id = +tid; else body.clear_topic = true; try { await api("/exam/questions/" + id, { method: "PATCH", json: body }); toast("Saved"); } catch (e) { fail(e); } };
    $("[data-d]", tr).onclick = async () => { await api("/exam/questions/" + id, { method: "DELETE" }); tr.remove(); }; });
  $("[data-ok]", w).onclick = async () => { await api(`/exam/papers/${pid}/approve`, { method: "POST" }); closeModal(); toast("Approved — included in the analysis"); route(); };
  $("[data-ra]", w).onclick = async () => { if (await confirmBox("Re-extract replaces the current questions (and your corrections).")) { try { await api(`/exam/papers/${pid}/extract`, { method: "POST" }); closeModal(); route(); } catch (e) { fail(e); } } };
  $("[data-rc]", w).onclick = async () => { await api(`/exam/papers/${pid}/reclassify`, { method: "POST" }); closeModal(); reviewPaper(pid, c); };
  $("#na", w).onclick = async () => { try { await api(`/exam/papers/${pid}/questions`, { json: { text: $("#nt", w).value, marks: $("#nm", w).value ? +$("#nm", w).value : null } }); closeModal(); reviewPaper(pid, c); } catch (e) { fail(e); } };
}
async function examSyllabus(c, el) {
  const ts = await api(`/courses/${c.id}/topics`), docs = (await api("/documents")).filter(d => d.status === "ready");
  el.innerHTML = `<div class="card"><h2>Import syllabus outline</h2><p class="mut">One line per item. No indent (or “Chapter…”) = chapter, indented = topic, deeper = subtopic. Add keywords after a colon, e.g. <code>  Normalization : normal form, 3NF, BCNF</code>. Keywords make classification much more accurate.</p><textarea id="sy" style="min-height:140px;font-family:monospace" placeholder="Chapter 1 Database Design&#10;  Normalization : normal form, 3NF&#10;  ER Diagram : entity, relationship"></textarea><p><button id="si">Import</button> ${docs.length ? `or build from a document’s headings: ${sel("sd", docs.map(d => [d.id, d.title]), "")} <button class="ghost" id="sf">Use headings</button>` : ""}</p></div>
  <div class="card"><h2>${ts.length} syllabus item(s)</h2>${ts.length ? table(["Item", "Kind", "Keywords", "Weight", ""], ts.map(t => [`<span style="padding-left:${t.kind === "chapter" ? 0 : t.kind === "topic" ? 14 : 28}px">${esc(t.name)}</span>`, badge(t.kind), `<input data-k="${t.id}" value="${esc(t.keywords)}" style="min-width:200px">`, `<input data-w="${t.id}" type="number" step="0.5" value="${t.weight}" style="width:70px" title="Syllabus importance used in priority score">`, `<button class="sm danger" data-d="${t.id}">✕</button>`])) : empty("No syllabus yet — classification needs one. Topics are never invented.")}</div>`;
  $("#si").onclick = async () => { try { await api(`/courses/${c.id}/syllabus`, { json: { text: $("#sy").value } }); route(); } catch (e) { fail(e); } };
  $("#sf")?.addEventListener("click", async () => { try { await api(`/courses/${c.id}/syllabus-from-document/${$("#sd").value}`, { method: "POST" }); route(); } catch (e) { fail(e); } });
  $$("[data-d]").forEach(b => b.onclick = async () => { await api("/topics/" + b.dataset.d, { method: "DELETE" }); route(); });
  $$("[data-k]").forEach(i => i.onchange = () => api("/topics/" + i.dataset.k, { method: "PATCH", json: { keywords: i.value } }).then(() => toast("Saved")).catch(fail));
  $$("[data-w]").forEach(i => i.onchange = () => api("/topics/" + i.dataset.w, { method: "PATCH", json: { weight: +i.value } }).then(() => toast("Saved")).catch(fail));
}
async function examSimilar(c, el) {
  const s = await api(`/exam/courses/${c.id}/similar`); const KL = { exact: "Exact repeat", numeric_pattern: "Same numerical pattern", reworded: "Reworded", semantic: "Semantically similar", same_concept: "Same concept" };
  el.innerHTML = `<div class="card"><button id="rs">Re-run detection</button> <span class="mut">${s.method ? "Method: " + esc(s.method) : ""} Two questions are grouped only when both their meaning/wording and their words overlap — shared keywords alone are not enough.</span></div>${s.groups.length ? s.groups.map(g => `<div class="card"><h3>${badge(KL[g.kind] || g.kind, g.kind === "exact" ? "bad" : "")} ${esc(g.concept)}</h3>${table(["Question", "Source", "Year", "Page", "Similarity"], g.members.map(m => [esc(m.text), esc(m.paper || ""), esc(m.year || ""), `<a href="#" data-pp="${m.paper_id}" data-pg="${m.page}">p.${m.page}</a>`, m.score]))}</div>`).join("") : empty("No repeated or similar questions found yet. Upload at least two reviewed papers, then run detection.")}`;
  $("#rs").onclick = async () => { dis("#rs", true); try { await api(`/exam/courses/${c.id}/similar`, { method: "POST" }); route(); } catch (e) { fail(e); } };
  $$("[data-pp]").forEach(a => a.onclick = e => { e.preventDefault(); viewPage(`/exam/papers/${a.dataset.pp}/page/${a.dataset.pg}.png`, +a.dataset.pg, null, "Question paper page"); });
}
async function examPriority(c, el) {
  const P = await api(`/exam/courses/${c.id}/priority`), pr = await api(`/exam/courses/${c.id}/practice`, { json: { top: 5 } }); const W = P.weights;
  el.innerHTML = `<div class="card"><h2>Priority list</h2>${prioTable(P)}</div><div class="card"><h2>Priority weights</h2><p class="mut">Score = weighted average of these factors (0–100). Change them and see how the ranking moves.</p><div class="row">${["frequency", "marks", "recency", "papers", "syllabus"].map(k => `<div><label>${k}</label><input type="number" step="0.05" min="0" max="1" data-w="${k}" value="${W[k]}"></div>`).join("")}<div><label>High ≥</label><input type="number" data-w="high" value="${W.high}"></div><div><label>Medium ≥</label><input type="number" data-w="medium" value="${W.medium}"></div><div class="fit"><button id="sw">Save weights</button></div></div></div>
  <div class="card"><h2>Practice from priorities</h2><p class="mut">Past questions for your top topics. These are previous questions, not predictions.</p>${pr.items.length ? pr.items.map(it => `<h3>${esc(it.topic)} ${badge(it.level, it.level === "High" ? "bad" : "warn")}</h3><p class="mut">${esc(it.reason)}</p>${it.past_questions.map(q => `<div class="q">${esc(q.text)} <span class="mut">(${q.marks ?? "?"} marks · ${esc(q.exam_type || "")} ${esc(q.academic_year || "")})</span><br><button class="sm" data-ev="${q.id}">Answer & evaluate</button></div>`).join("")}`).join("") : empty("Classify some questions first.")}</div>`;
  $("#sw").onclick = async () => { const b = {}; $$("[data-w]", el).forEach(i => b[i.dataset.w] = +i.value); try { await api(`/exam/courses/${c.id}/weights`, { method: "PUT", json: b }); route(); } catch (e) { fail(e); } };
  $$("[data-ev]").forEach(b => b.onclick = () => { sessionStorage.setItem("sm_eval_q", JSON.stringify({ exam_question_id: +b.dataset.ev, course_id: c.id })); location.hash = "#/eval"; });
}
function examReport(c, el) {
  el.innerHTML = `<div class="card"><h2>Download a PDF report</h2><p class="mut">Every table lists its source counts; repeated-question rows name paper, year and page.</p><div class="row"><div><label>Report</label>${sel("rk", [["full", "Full analysis"], ["frequency", "Topic frequency"], ["priority", "Important topics"], ["marks", "Marks distribution"], ["trends", "Historical trends"], ["repeated", "Repeated questions"]], "full")}</div><div class="fit"><a id="rl" href="#"><button>Download PDF</button></a></div></div></div>`;
  $("#rl").onclick = async e => { e.preventDefault(); try { const r = await fetch(`${API}/exam/courses/${c.id}/report.pdf?kind=${$("#rk").value}`, { headers: { Authorization: "Bearer " + TOKEN } }); if (!r.ok) throw new Error("Report failed"); const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob()); a.download = `exam-analysis-${$("#rk").value}.pdf`; a.click(); } catch (x) { fail(x); } };
}

/* ---------- Answer Evaluation ---------- */
PAGES.eval = async ([tab = "new"]) => {
  app.innerHTML = `<section class="eval-hero"><div class="eval-hero-copy"><span class="eval-kicker">PRACTISE · GET FEEDBACK · IMPROVE</span><h1>Answer <span>Evaluation</span></h1>
    <p>Get evidence-based feedback on your answers and track your progress over time.</p><div class="eval-hero-tags"><span>✦ AI or keyword feedback</span><span>✓ Rubric-based scoring</span><span>↗ Personal progress</span></div></div>
    <div class="eval-hero-goal" aria-hidden="true"><span>◎</span><b>Learn better.<br>Score higher.</b><i>↗</i></div></section>
  <div class="tabs eval-nav">${[["new", "Evaluate answer"], ["history", "Performance & history"], ["rubrics", "Rubrics"]].map(([k, v]) => `<button data-t="${k}" class="${tab === k ? "on" : ""}">${v}</button>`).join("")}</div><div id="ep">${skel()}</div>`;
  $$(".eval-nav button").forEach(b => b.onclick = () => location.hash = "#/eval/" + b.dataset.t); await ({ new: evalNew, history: evalHistory, rubrics: evalRubrics }[tab] || evalNew)($("#ep"));
};
function evalPerformance(perf) {
  const history = perf.history || [], scores = history.map(x => +x.pct).filter(Number.isFinite), avg = scores.length ? Math.round(scores.reduce((sum, n) => sum + n, 0) / scores.length) : null;
  const best = scores.length ? Math.max(...scores) : null;
  let trend = "—";
  if (scores.length >= 4) {
    const split = Math.max(1, Math.floor(scores.length / 2)), previous = scores.slice(0, split), recent = scores.slice(split);
    const delta = Math.round(recent.reduce((s, n) => s + n, 0) / recent.length - previous.reduce((s, n) => s + n, 0) / previous.length);
    trend = `${delta > 0 ? "+" : ""}${delta} pp`;
  } else if (scores.length === 2) trend = `${scores[1] - scores[0] > 0 ? "+" : ""}${scores[1] - scores[0]} pp`;
  return `<section class="eval-performance-card"><div class="eval-panel-heading"><div><span class="eval-kicker">YOUR PRACTICE</span><h2>Performance overview</h2></div><a href="#/eval/history">View analytics →</a></div>
    <div class="eval-metric-grid"><div><i>✓</i><b>${history.length}</b><span>Evaluations</span></div><div><i>🏆</i><b>${avg == null ? "—" : avg + "%"}</b><span>Average score</span></div><div><i>↗</i><b>${trend}</b><span>Recent change</span></div><div><i>★</i><b>${best == null ? "—" : best + "%"}</b><span>Best score</span></div></div>
    ${history.length ? "" : `<p class="eval-metric-empty">Complete an evaluation to see your personal progress here.</p>`}</section>`;
}
async function evalNew(el) {
  const pre = JSON.parse(sessionStorage.getItem("sm_eval_q") || "null"); sessionStorage.removeItem("sm_eval_q");
  const [rubs, perf] = await Promise.all([api("/rubrics"), api("/evaluations/performance")]);
  el.innerHTML = `<div class="eval-workspace"><div class="eval-left-column"><section class="eval-form-card">
    <div class="eval-panel-heading"><div><span class="eval-step">1</span><div><h2>Evaluate your answer</h2><p>Write an answer or upload a scan for feedback.</p></div></div><span class="eval-secure">PRIVATE · PERSONAL FEEDBACK</span></div>
    <div class="eval-mode-tabs" role="group" aria-label="Answer input method">${[["type", "✎", "Type answer"], ["image", "▧", "Upload image"], ["pdf", "▤", "Upload PDF"]].map(([mode, icon, label]) => `<button type="button" class="${mode === "type" ? "on" : ""}" data-eval-mode="${mode}" aria-pressed="${mode === "type"}"><span>${icon}</span>${label}</button>`).join("")}</div>
    <div class="eval-question-field"><label for="eq">Question <small>(from your exam or study material)</small></label><textarea id="eq" placeholder="${pre?.exam_question_id || pre?.bank_question_id ? "Linked question will be loaded from its source." : "Enter the question you are answering..."}">${esc(pre?.text || "")}</textarea>
      ${pre?.exam_question_id ? `<p class="eval-linked-note">${badge("Linked to a past exam question")} The original question will be used when submitted.</p>` : ""}${pre?.bank_question_id ? `<p class="eval-linked-note">${badge("Linked to a Question Bank question")} The original question will be used when submitted.</p>` : ""}</div>
    <div class="eval-answer-field" id="eval-answer-block"><label for="ea">Your answer</label><textarea id="ea" placeholder="Write your answer here..."></textarea><div class="eval-answer-foot"><span class="mut">Be clear and include the important points you know.</span><span id="eval-char-count">0 characters</span></div></div>
    <div class="eval-file-panel" id="eval-file-panel" hidden><div class="eval-dropzone" id="eval-dropzone"><span class="eval-upload-icon">⇧</span><b id="eval-file-title">Upload your answer image</b><span id="eval-file-hint">Use a clear photo of the complete answer.</span><button type="button" class="ghost sm" id="eval-browse">Choose file</button><input id="ef" type="file" accept="image/png,image/jpeg,image/webp" hidden><small id="eval-file-name">No file selected</small></div><p class="eval-ocr-note">Scanned answers are transcribed first. You can correct the text before evaluation.</p></div>
    <div class="eval-settings-grid"><label>Course${sel("ec", [["", "— none —"], ...COURSES.map(c => [c.id, c.name])], pre?.course_id || "")}</label><label>Topic<select id="et"><option value="">— none —</option></select></label><label>Maximum marks<input id="em" type="number" min="0.5" step="0.5" value="5"></label><label>Exam type${sel("ex", [["", "—"], ...ETYPES], "")}</label></div>
    <details class="eval-advanced"><summary>More evaluation settings</summary><div class="eval-settings-grid eval-extra-settings"><label>Expected answer length<input id="el" placeholder="e.g. 150 words"></label><label>Feedback language${sel("elg", [["english", "English"], ["bangla", "বাংলা"], ["bilingual", "Bilingual"]], "english")}</label><label>Scoring rubric${sel("er", [["", "Choose automatically"], ...rubs.map(r => [r.id, r.name])], "")}</label></div></details>
    <button id="es" class="eval-submit"><span>✦</span> Evaluate answer <b>→</b></button><div id="ocr"></div></section>
    <div id="eval-performance">${evalPerformance(perf)}</div></div>
    <aside class="eval-right-column"><section class="eval-results-card"><div class="eval-panel-heading"><div><span class="eval-step eval-step-alt">2</span><div><h2>Evaluation results</h2><p>Your feedback appears here after evaluation.</p></div></div></div><div id="res" class="eval-result-empty"><span>✦</span><b>Ready when you are</b><p>Submit an answer to see your score, strengths, and next steps.</p></div></section>
      <section class="eval-tips-card"><div class="eval-tips-heading"><span>✦</span><div><h2>Quick tips</h2><p>Small habits that improve answer quality</p></div></div><ul><li><i>✓</i> Answer the question directly before adding detail.</li><li><i>✓</i> Use clear structure and relevant examples.</li><li><i>✓</i> Check that each key part is covered.</li></ul></section></aside></div>`;
  const loadTopics = async () => { const cid = $("#ec").value, topics = cid ? await api(`/courses/${cid}/topics`) : []; $("#et").innerHTML = `<option value="">— none —</option>` + topics.map(t => `<option value="${t.id}" ${pre?.topic_id === t.id ? "selected" : ""}>${esc(t.name)}</option>`).join(""); };
  $("#ec").onchange = () => loadTopics().catch(fail); await loadTopics();
  let inputMode = "type";
  const fileInput = $("#ef"), dropzone = $("#eval-dropzone");
  const updateFileName = () => { const file = fileInput.files[0]; $("#eval-file-name").textContent = file ? `${file.name} · ${(file.size / 1024 / 1024).toFixed(1)} MB` : "No file selected"; };
  const setInputMode = mode => {
    inputMode = mode; const isText = mode === "type";
    $("#eval-answer-block").hidden = !isText; $("#eval-file-panel").hidden = isText;
    fileInput.accept = mode === "pdf" ? "application/pdf" : "image/png,image/jpeg,image/webp";
    $("#eval-file-title").textContent = mode === "pdf" ? "Upload your answer PDF" : "Upload your answer image";
    $("#eval-file-hint").textContent = mode === "pdf" ? "PDFs can contain typed or scanned answers." : "Use a clear photo of the complete answer.";
    fileInput.value = ""; updateFileName();
    $$(".eval-mode-tabs button").forEach(b => { const selected = b.dataset.evalMode === mode; b.classList.toggle("on", selected); b.setAttribute("aria-pressed", selected); });
  };
  $$(".eval-mode-tabs button").forEach(b => b.onclick = () => setInputMode(b.dataset.evalMode));
  $("#eval-browse").onclick = () => fileInput.click(); fileInput.onchange = updateFileName;
  dropzone.ondragover = e => { e.preventDefault(); dropzone.classList.add("dragging"); };
  dropzone.ondragleave = () => dropzone.classList.remove("dragging");
  dropzone.ondrop = e => {
    e.preventDefault(); dropzone.classList.remove("dragging");
    const file = e.dataTransfer?.files[0]; if (!file) return;
    const valid = inputMode === "pdf" ? file.type === "application/pdf" : ["image/png", "image/jpeg", "image/webp"].includes(file.type);
    if (!valid) return toast(inputMode === "pdf" ? "Choose a PDF file" : "Choose a PNG, JPG or WEBP image");
    fileInput.files = e.dataTransfer.files; updateFileName();
  };
  $("#ea").oninput = () => { $("#eval-char-count").textContent = `${$("#ea").value.length} character${$("#ea").value.length === 1 ? "" : "s"}`; };
  $("#es").onclick = async () => {
    const file = inputMode === "type" ? null : fileInput.files[0];
    if (inputMode !== "type" && !file) return toast("Choose an answer file first");
    const fd = new FormData(); fd.append("question_text", $("#eq").value); fd.append("max_marks", $("#em").value); fd.append("answer_text", inputMode === "type" ? $("#ea").value : "");
    fd.append("exam_type", $("#ex").value); fd.append("expected_length", $("#el").value); fd.append("language", $("#elg").value);
    if ($("#ec").value) fd.append("course_id", $("#ec").value); if ($("#et").value) fd.append("topic_id", $("#et").value);
    if ($("#er").value) fd.append("rubric_id", $("#er").value); if (pre?.exam_question_id) fd.append("exam_question_id", pre.exam_question_id); if (pre?.bank_question_id) fd.append("bank_question_id", pre.bank_question_id);
    dis("#es", true);
    try {
      if (file) fd.append("upload_id", await uploadFile(file, p => { $("#eval-file-name").textContent = `Uploading… ${p}%`; }));
      const r = await api("/answers/submit", { form: fd });
      if (r.needs_review) {
        $("#ocr").innerHTML = `<div class="eval-ocr-review"><h3>Review the extracted answer</h3>${r.warning ? `<p>${badge(r.warning, "warn")}</p>` : ""}<p>OCR confidence: <b>${Math.round(r.ocr_confidence * 100)}%</b>${r.unclear ? ` · ${r.unclear} unclear passage(s)` : ""}. Correct any mistakes before scoring. <a href="${tok("/answers/" + r.id + "/file")}" target="_blank" rel="noopener">Open original</a></p><textarea id="ot" aria-label="Correct extracted answer text">${esc(r.text)}</textarea><button id="oc" class="eval-submit">Save corrections & evaluate →</button></div>`;
        $("#oc").onclick = async () => { dis("#oc", true); try { await api("/answers/" + r.id, { method: "PATCH", json: { answer_text: $("#ot").value } }); await runEval(r.id); } catch (e) { fail(e); } finally { dis("#oc", false); } };
        $("#ocr").scrollIntoView({ behavior: "smooth", block: "nearest" });
      } else await runEval(r.id);
    } catch (e) { fail(e); }
    finally { dis("#es", false); }
  };
  async function runEval(id) {
    $("#res").className = "eval-result-empty"; $("#res").innerHTML = `<div class="eval-loading">${skel()}<span>Reviewing your answer…</span></div>`;
    try {
      const result = await api(`/answers/${id}/evaluate`, { method: "POST" }); showEval($("#res"), result);
      try { $("#eval-performance").innerHTML = evalPerformance(await api("/evaluations/performance")); } catch (e) { fail(e); }
    } catch (e) { $("#res").className = "eval-result-empty"; $("#res").innerHTML = `<span>!</span><b>Evaluation could not be completed</b><p>Check the answer and try again.</p>`; fail(e); }
  }
}
function showEval(el, r) {
  const R = r.result, ai = R.mode === "ai", max = +(r.max ?? r.max_marks) || 0, pct = max ? Math.max(0, Math.min(100, Math.round(100 * r.total / max))) : 0;
  el.className = "eval-result-content";
  el.innerHTML = `<div class="eval-score-summary"><div class="eval-score-ring" style="--eval-score:${pct}%" role="img" aria-label="${pct}% score"><div><b>${pct}%</b><span>${r.total} / ${max}</span></div></div><div class="eval-score-copy"><span class="eval-kicker">${ai ? "AI-ASSISTED REVIEW" : "KEYWORD-BASED REVIEW"}</span><h3>${ai ? "Feedback is ready" : "Practice review is ready"}</h3><p>${esc(R.summary || "")}</p><div>${badge(r.label || R.labelled, ai ? "" : "warn")} ${badge("Confidence: " + r.confidence, r.confidence === "high" ? "ok" : r.confidence === "low" ? "warn" : "")}</div></div></div>
  <div class="eval-result-metrics"><div><i>✦</i><span>Missing key points</span><b>${R.missing_points.length}</b></div><div><i>⌁</i><span>Detected mistakes</span><b>${R.mistakes.length}</b></div><div><i>✓</i><span>Review mode</span><b>${ai ? "AI" : "Keywords"}</b></div></div>
  <section class="eval-detail-section"><div class="eval-detail-heading"><h3>Detailed feedback</h3><span>${ai ? "Rubric-based assessment" : "Course-keyword coverage"}</span></div>
  ${ai ? table(["Criterion", "Marks", "Why"], R.criteria.map(c => [esc(c.name), `<b>${c.marks}</b> / ${c.max}`, esc(c.reason)])) : `<p class="eval-coverage">Key-term coverage: <b>${Math.round(R.keyword.coverage * 100)}%</b> · ${Math.round(R.keyword.coverage * R.keyword.key_terms)} of ${R.keyword.key_terms} course terms found. Keyword feedback is not a rubric-based grade.</p>`}</section>
  <div class="eval-result-grid"><section class="eval-detail-section"><h3>Missing key points</h3>${R.missing_points.length ? R.missing_points.map(m => `<article class="eval-feedback-item"><b>${esc(m.point)}</b> ${badge(m.kind || "")}<p>${esc(m.why || "")}</p></article>`).join("") : `<p class="mut">No missing points identified.</p>`}</section>
  <section class="eval-detail-section"><h3>Detected mistakes</h3>${R.mistakes.length ? R.mistakes.map(m => `<article class="eval-feedback-item"><b>${esc(m.sentence)}</b> ${badge(m.type, "bad")}<p>${esc(m.correction)}</p></article>`).join("") : `<p class="mut">No mistakes detected${ai ? "." : " (keyword mode does not check writing accuracy)."}</p>`}</section></div>
  ${ai ? `<details class="eval-detail-section eval-writing"><summary>Writing quality <span>Scored separately from marks</span></summary><p>Grammar: ${esc(R.writing?.grammar || "—")} · Clarity: ${esc(R.writing?.clarity || "—")} · Structure: ${esc(R.writing?.structure || "—")} · Vocabulary: ${esc(R.writing?.vocabulary || "—")} · Conciseness: ${esc(R.writing?.conciseness || "—")}</p></details>
  <section class="eval-detail-section"><h3>Improved answer</h3><div id="ia" class="eval-improved-answer"></div>${R.structure_suggestion ? `<h4>Suggested structure</h4><p>${esc(R.structure_suggestion)}</p>` : ""}${R.examples?.length ? `<h4>Examples</h4><ul>${R.examples.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}<div class="eval-model-controls">${sel("mm", [["2", "2-mark"], ["3", "3-mark"], ["5", "5-mark"], ["10", "10-mark"]], "5")}${sel("ml", [["english", "English"], ["bangla", "বাংলা"], ["bilingual", "Bilingual"]], "english")}<button class="ghost" id="gm">Generate model answer</button></div><div id="mo"></div></section>` : ""}
  ${R.references?.length ? `<section class="eval-detail-section"><h3>Reference material used</h3>${R.references.map(x => `<p><a href="#/doc/${x.doc_id}/notes">${esc(x.title)}</a> p.${x.page}</p>`).join("")}</section>` : ""}${recBox(r.recommendations)}`;
  if (ai) { $("#ia").append(md(R.improved_answer || "")); math($("#ia")); $("#gm").onclick = async () => { try { const m = await api(`/evaluations/${r.id}/model-answer`, { json: { marks: +$("#mm").value, language: $("#ml").value } }); $("#mo").innerHTML = `<div class="note"></div>`; $(".note", $("#mo")).append(md(m.answer)); $("#mo").insertAdjacentHTML("beforeend", `<p><b>Key points:</b> ${m.key_points.map(esc).join("; ")}</p>`); } catch (e) { fail(e); } }; }
}
function recBox(rc) {
  if (!rc || !rc.topic) return `<div class="card mut">Link the answer to a course topic to get revision, flashcard and practice recommendations.</div>`;
  return `<div class="card"><h3>What to do next — ${esc(rc.topic.name)}</h3>${rc.notes.length ? `<p><b>Review notes:</b> ${rc.notes.map(n => `<a href="#/doc/${n.doc_id}/notes">${esc(n.doc)} — ${esc(n.title)} (p.${n.page})</a>`).join(" · ")}</p>` : "<p class='mut'>No matching notes in your library.</p>"}<p><b>Flashcards for this topic:</b> ${rc.flashcards} <a href="#/cards">review</a></p>${rc.gaps.length ? `<p><b>Repeated missing points:</b> ${rc.gaps.map(g => badge(g.point + " ×" + g.times, "warn")).join(" ")}</p>` : ""}${rc.past_questions.length ? `<p><b>Practice with past questions:</b></p>${rc.past_questions.map(q => `<p class="mut">• ${esc(q.text.slice(0, 110))} (${esc(q.exam_type || "")} ${esc(q.academic_year || "")})</p>`).join("")}` : ""}<p><a href="#/planner">Add this topic to a study plan →</a></p></div>`;
}
async function evalHistory(el) {
  const [h, perf, list] = await Promise.all([api("/evaluations/history"), api("/evaluations/performance"), api("/answers")]);
  const completed = h.length, latest = h.at(-1);
  el.innerHTML = `${evalPerformance(perf)}<div class="eval-history-grid"><section class="eval-history-card"><h2>Score over time</h2>${perf.history.length ? lineChart(perf.history.map((x, i) => "#" + (i + 1)), [{ name: "% of max marks", data: perf.history.map(x => x.pct) }]) : empty("Complete an evaluation to see your score history.")}</section>
  <section class="eval-history-card"><h2>Topic performance</h2>${perf.topics.length ? barChart(perf.topics.map(t => ({ k: t.topic, v: t.avg_pct, c: t.avg_pct < 50 ? "var(--bad)" : t.avg_pct < 70 ? "var(--warn)" : "var(--ok)" })), { unit: "%", max: 100 }) : empty("Link answers to course topics to see topic-level progress.")}</section>
  <section class="eval-history-card eval-history-wide"><div class="eval-panel-heading"><h2>Repeated missing points</h2><span>${perf.gaps.length} active gap(s)</span></div>${perf.gaps.length ? table(["Missing point", "Topic", "Times", "Last seen"], perf.gaps.map(g => [esc(g.point), esc(g.topic || "—"), g.times, esc(g.last_seen)])) : empty("No repeated gaps recorded.")}</section></div>
  <section class="eval-history-card eval-submissions"><div class="eval-panel-heading"><div><h2>Submission history</h2><p>${completed} completed evaluation(s)${latest ? ` · Last evaluated ${esc(latest.created.slice(0, 10))}` : ""}</p></div></div>${list.length ? table(["Question", "Score", "Mode", "Date", ""], list.map(a => [esc(a.question_text.slice(0, 80)), a.total != null ? `${a.total} / ${a.max_marks}` : badge(a.status, "warn"), a.mode ? badge(a.mode === "ai" ? "AI" : "keyword", a.mode === "ai" ? "" : "warn") : "", esc(a.created.slice(0, 10)), a.evaluation_id ? `<button class="sm" data-v="${a.evaluation_id}">View feedback</button>` : `<button class="sm" data-e="${a.id}">Evaluate</button>`])) : empty("No answers submitted yet.")}</section><div id="vw"></div>`;
  $$("[data-v]").forEach(b => b.onclick = async () => { try { const r = await api("/evaluations/" + b.dataset.v); showEval($("#vw"), { ...r, label: r.result.labelled }); $("#vw").scrollIntoView({ behavior: "smooth" }); } catch (e) { fail(e); } });
  $$("[data-e]").forEach(b => b.onclick = async () => { b.disabled = true; try { const r = await api(`/answers/${b.dataset.e}/evaluate`, { method: "POST" }); showEval($("#vw"), r); $("#vw").scrollIntoView({ behavior: "smooth" }); } catch (e) { fail(e); } finally { b.disabled = false; } });
}
async function evalRubrics(el) {
  const rs = await api("/rubrics");
  el.innerHTML = `<div class="eval-rubric-grid"><section class="eval-rubric-list"><div class="eval-panel-heading"><div><h2>Available rubrics</h2><p>Built-in rubrics scale to the question's marks.</p></div><span>${rs.length} total</span></div>${table(["Name", "For", "Criteria", ""], rs.map(r => [esc(r.name) + (r.system ? " " + badge("built-in") : ""), esc(r.qtype), r.criteria.map(c => `${esc(c.name)} (${c.max ?? Math.round(c.frac * 100) + "%"})`).join(", "), r.system ? "" : `<button class="sm danger" data-d="${r.id}">Delete</button>`]))}</section>
  <section class="eval-rubric-form"><span class="eval-kicker">CUSTOM SCORING</span><h2>Create a rubric</h2><p>Define criteria from your teacher's marking guide. Their marks must add up to the total.</p><div class="eval-rubric-fields"><label>Name<input id="rn" placeholder="e.g. Network concepts"></label><label>Total marks<input id="rm" type="number" min="0.5" step="0.5" value="5"></label><label>Question type${sel("rq", ["short", "broad", "long", "numerical", "analytical"], "broad")}</label></div><label class="eval-rubric-criteria">Criteria <small>One per line as “Name : marks”</small><textarea id="rc" placeholder="Conceptual Understanding : 1.5&#10;Key Points : 1.5&#10;Explanation : 1&#10;Example : 0.5&#10;Presentation : 0.5"></textarea></label><button id="ra" class="eval-submit">Save rubric →</button></section></div>`;
  $$("[data-d]").forEach(b => b.onclick = async () => { try { await api("/rubrics/" + b.dataset.d, { method: "DELETE" }); route(); } catch (e) { fail(e); } });
  $("#ra").onclick = async () => { const criteria = $("#rc").value.split("\n").filter(x => x.trim()).map(l => { const [n, m] = l.split(":"); return { name: (n || "").trim(), max: parseFloat(m) || 0 }; }); try { await api("/rubrics", { json: { name: $("#rn").value, qtype: $("#rq").value, max_marks: +$("#rm").value, criteria } }); route(); } catch (e) { fail(e); } };
}

/* ---------- Admin ---------- */
PAGES.admin = async () => {
  if (ME.role !== "admin") { app.innerHTML = empty("Admins only."); return; }
  const [o, us, er, pp, rb] = await Promise.all([api("/admin/overview"), api("/admin/users"), api("/admin/errors"), api("/admin/papers"), api("/admin/rubrics")]);
  app.innerHTML = `<h1>Admin dashboard</h1><p class="sub">Operational data only. Admins cannot read students' answers.</p>
  <div class="stat"><div><b>${o.users}</b><span>users</span></div><div><b>${o.documents}</b><span>documents</span></div><div><b>${o.papers}</b><span>exam papers</span></div><div><b>${o.evaluations}</b><span>evaluations</span></div><div><b>${o.storage_mb} MB</b><span>file storage</span></div><div><b>${o.ai_calls_today}</b><span>AI calls today</span></div><div><b>${o.failed_docs}</b><span>failed documents</span></div></div>
  <div class="card"><h2>System</h2><p>AI: ${o.ai_configured ? badge("configured · " + o.model, "ok") : badge("GEMINI_API_KEY not set", "bad")}</p><div class="row"><div><label>Default AI calls per user per day</label><input id="dl" type="number" value="${esc(o.daily_default)}"></div><div class="fit"><button id="sl">Save limit</button></div></div><h3>AI calls by feature</h3>${barChart(o.ai_by_kind.map(k => ({ k: k.kind, v: k.n })))}</div>
  <div class="card"><h2>Users</h2>${table(["Email", "Role", "Docs", "AI calls", "Daily limit", "Status", ""], us.map(u => [esc(u.email), badge(u.role), u.documents, u.ai_calls, `<input data-l="${u.id}" type="number" value="${u.daily_limit ?? ""}" placeholder="default" style="width:90px">`, u.disabled ? badge("disabled", "bad") : badge("active", "ok"), `<button class="sm ghost" data-r="${u.id}" data-role="${u.role === "admin" ? "student" : "admin"}">Make ${u.role === "admin" ? "student" : "admin"}</button> <button class="sm ${u.disabled ? "" : "danger"}" data-t="${u.id}" data-v="${u.disabled ? 0 : 1}">${u.disabled ? "Enable" : "Disable"}</button>`]))}</div>
  <div class="card"><h2>Question papers (metadata)</h2>${pp.length ? table(["Paper", "Course", "Owner", "Type", "Year", "Questions", "Status"], pp.map(p => [esc(p.title), esc(p.course), esc(p.email), esc(p.exam_type), esc(p.academic_year), p.questions, esc(p.status)])) : empty("None.")}</div>
  <div class="card"><h2>Evaluation rubrics</h2><p class="mut">Built-in rubrics use fractions that add up to 1.0.</p>${table(["Name", "Type", "Criteria"], rb.map(r => [esc(r.name), esc(r.qtype), r.criteria.map(c => `${esc(c.name)} (${c.max ?? Math.round(c.frac * 100) + "%"})`).join(", ")]))}</div>
  <div class="card"><h2>Recent errors</h2>${er.length ? table(["When", "Where", "Message"], er.map(e => [esc(e.created), esc(e.where_), esc(e.message)])) : empty("No errors logged.")}</div>`;
  $("#sl").onclick = async () => { try { await api("/admin/settings", { method: "PUT", json: { daily_ai_calls: +$("#dl").value } }); toast("Saved"); } catch (e) { fail(e); } };
  $$("[data-l]").forEach(i => i.onchange = () => api("/admin/users/" + i.dataset.l, { method: "PATCH", json: { daily_limit: +i.value || 0 } }).then(() => toast("Saved")).catch(fail));
  $$("[data-r]").forEach(b => b.onclick = async () => { try { await api("/admin/users/" + b.dataset.r, { method: "PATCH", json: { role: b.dataset.role } }); route(); } catch (e) { fail(e); } });
  $$("[data-t]").forEach(b => b.onclick = async () => { try { await api("/admin/users/" + b.dataset.t, { method: "PATCH", json: { disabled: b.dataset.v === "1" } }); route(); } catch (e) { fail(e); } });
};
route();
