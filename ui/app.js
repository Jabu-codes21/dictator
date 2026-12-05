// Dictator main window. Served by window.py on 127.0.0.1; every /api call carries the token from the page URL.
"use strict";

// The launch URL carries the token once; keep it in sessionStorage and take it out of the address, so it never shows in
// a hover bubble, history or a copied link. A reload then works from the storage.
let TOKEN = new URLSearchParams(location.search).get("t") || "";
try {
  if (TOKEN) sessionStorage.setItem("dictatorToken", TOKEN);
  else TOKEN = sessionStorage.getItem("dictatorToken") || "";
} catch { /* storage blocked: the token only lives until a reload */ }
history.replaceState(null, "", `/${location.hash}`);
const $ = (s, el = document) => el.querySelector(s);
const content = $("#content");
const state = { page: null, range: "7", theme: document.body.dataset.theme || "dictator", stamp: null, q: "", settings: null,
  jobs: [], uploads: [], homeReq: 0, notesReq: 0, meetReq: 0, kind: "all", mq: "", refocusVocab: false };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => Number(n || 0).toLocaleString();
// 100,000 and up would overflow a stat card: 1.2L / 3.4M style, the full figure goes in the title
const compact = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
const big = (n) => (Number(n || 0) >= 100000 ? compact.format(Number(n)) : fmt(n));
const themed = () => state.theme === "dictator";

async function api(path, opts = {}) {
  const r = await fetch(path, { ...opts, headers: { "X-Dictator-Token": TOKEN, ...(opts.body && !(opts.body instanceof Blob) ? { "Content-Type": "application/json" } : {}), ...(opts.headers || {}) } });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
  return j;
}
const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) });

let toastTimer;
function toast(msg, kind = "") {
  const t = $("#toast");
  t.textContent = "";
  if (themed() && msg.startsWith("Aladeen!")) {  // only the word itself is gold
    const g = document.createElement("span");
    g.className = "gold";
    g.textContent = "Aladeen!";
    t.append(g, document.createTextNode(msg.slice("Aladeen!".length)));
  } else t.textContent = msg;
  t.className = `toast show ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = "toast"), 2200);
}
const savedWord = () => (themed() ? "Aladeen! Saved" : "Saved");

// ------------------------------------------------------------------ router

const PAGES = { home: renderHome, notes: renderNotes, meetings: renderMeetings, transcribe: renderTranscribe, settings: renderSettings, setup: renderSetup, meeting: renderMeeting };

function go(page) {
  let mid = null;
  const m = /^meeting\/([0-9]{8}-[0-9]{4}-[0-9a-f]{4})$/.exec(page || "");
  if (m) { mid = m[1]; page = "meeting"; }
  if (!PAGES[page] || (page === "meeting" && !mid)) page = "home";
  if (state.page === page && (page !== "meeting" || state.mid === mid)) return;  // already here: keep what is on screen
  state.mid = mid;
  const hash = mid ? `meeting/${mid}` : page;
  if (location.hash !== `#${hash}`) history.replaceState(null, "", `${location.pathname}${location.search}#${hash}`);
  const navPage = page === "meeting" ? "meetings" : page;  // one meeting's page sits under Meetings
  document.querySelectorAll(".nav-item").forEach((a) => a.classList.toggle("on", a.dataset.page === navPage));
  document.querySelectorAll(".nav-item").forEach((a) => a.setAttribute("aria-current", a.dataset.page === navPage ? "page" : "false"));
  state.page = page;
  content.classList.remove("enter");
  void content.offsetWidth;
  content.classList.add("enter");
  PAGES[page]();
}
document.querySelectorAll(".nav-item").forEach((b) => b.addEventListener("click", () => go(b.dataset.page)));
window.addEventListener("hashchange", () => go(location.hash.slice(1)));

function page(title, sub, body) {
  content.innerHTML = `<header class="page-head"><h1>${esc(title)}</h1>${sub ? `<p class="sub">${sub}</p>` : ""}</header>${body}`;
  content.scrollTop = 0;
}

// Edge's own right-click menu (Back, Reload, View source ...) has no place in an app: keep it for text only
document.addEventListener("contextmenu", (e) => { if (!e.target.closest("input, textarea, .note-text")) e.preventDefault(); });

// ------------------------------------------------------------------ Home

function minutes(m) {
  if (m < 1) return { v: "<1", u: "min" };
  if (m < 90) return { v: Math.round(m), u: "min" };
  return { v: (m / 60).toFixed(m < 600 ? 1 : 0), u: "h" };
}

async function renderHome() {
  if (!content.querySelector(".home")) page("Home", "", `<div class="home"><div class="loading">Loading</div></div>`);
  const req = ++state.homeReq;
  let d;
  try { d = await api(`/api/home?range=${state.range}`); } catch (e) { return fail(e); }
  if (state.page !== "home" || req !== state.homeReq) return;  // left the page, or a newer range was asked for
  state.theme = d.theme;
  document.body.dataset.theme = d.theme;
  const keyName = { RALT: "Right Alt", RCTRL: "Right Ctrl", CAPSLOCK: "Caps Lock" }[d.hold_key] || d.hold_key;
  const saved = minutes(d.saved_min);
  const ranges = [["7", "7 days"], ["30", "30 days"], ["90", "90 days"], ["all", "All time"]];
  const seg = ranges.map(([v, l]) => `<button class="seg ${state.range === v ? "on" : ""}" data-range="${v}" aria-pressed="${state.range === v}">${l}</button>`).join("");
  const card = (label, value, unit, cap, title = "") => `<div class="stat"><div class="stat-label">${label}</div><div class="stat-num"${title ? ` title="${esc(title)}"` : ""}>${value}${unit ? `<span class="unit">${unit}</span>` : ""}</div><div class="stat-cap">${cap}</div></div>`;
  const week = `<div class="week" aria-label="Last 7 days">${d.week.map((w, i) => `<span class="${w.on ? "on" : ""}${i === d.week.length - 1 ? " today" : ""}" title="${esc(w.d)}: ${w.on ? "dictated" : "no dictation"}"></span>`).join("")}</div>`;
  const rank = themed()
    ? `<section class="rank card"><div class="rank-top"><div><div class="rank-label">Your rank</div><div class="rank-name">${esc(d.rank)}</div></div>
        <img class="rank-mark" src="/icon-64.png" width="40" height="40" alt=""></div>
        <div class="rank-line"><span style="width:${Math.round(Math.min(1, d.rank_progress) * 100)}%"></span></div>
        <div class="rank-cap">${d.next_rank ? `${fmt(d.need)} more words to ${esc(d.next_rank)}` : "The top. Aladeen!"} &middot; ${fmt(d.total_words)} words all time</div></section>`
    : `<section class="rank card plain"><div class="rank-label">Total words</div><div class="stat-num" title="${esc(fmt(d.total_words))}">${big(d.total_words)}</div><div class="rank-cap">since you started</div></section>`;
  const maxW = Math.max(1, ...d.top_apps.map((a) => a.words));
  const apps = d.top_apps.length
    ? d.top_apps.map((a) => `<li><span class="app-name">${esc(a.app)}</span><span class="app-bar"><span style="width:${Math.max(4, Math.round((a.words / maxW) * 100))}%"></span></span><span class="app-n">${fmt(a.words)}</span></li>`).join("")
    : `<li class="empty">Nothing yet in this range.</li>`;
  const recent = d.recent.length
    ? d.recent.slice(0, 4).map((r) => `<li><div class="rec-meta">${esc(r.time)} &middot; ${esc(r.app)}</div><div class="rec-text">${esc(r.text)}</div></li>`).join("")
    : `<li class="empty">Hold ${esc(keyName)} anywhere and speak. Your words land here.</li>`;
  const head = content.querySelector(".page-head");
  if (!head.querySelector(".segs")) head.insertAdjacentHTML("beforeend", `<div class="segs" role="group" aria-label="Range"></div>`);
  head.querySelector(".segs").innerHTML = seg;
  content.querySelector(".home").innerHTML = `
    <div class="stats">
      ${card("Words dictated", big(d.words), "", `${fmt(d.dictations)} dictation${d.dictations === 1 ? "" : "s"}`, d.words >= 100000 ? fmt(d.words) : "")}
      ${card("Time saved", saved.v, saved.u, "vs typing at 40 wpm")}
      ${card("Speaking speed", fmt(d.wpm), "wpm", "words per minute")}
      ${card("Day streak", fmt(d.streak), d.streak === 1 ? "day" : "days", week)}
    </div>
    ${rank}
    <div class="grid2">
      <section class="card"><h2>Top apps</h2><ul class="apps">${apps}</ul></section>
      <section class="card"><h2>Recent</h2><ul class="recent">${recent}</ul>
        ${d.recent.length ? `<button type="button" class="link" data-go="notes">All notes</button>` : ""}</section>
    </div>`;
  content.querySelectorAll("[data-go]").forEach((b) => b.addEventListener("click", () => go(b.dataset.go)));
  content.querySelectorAll(".seg").forEach((b) => b.addEventListener("click", () => { state.range = b.dataset.range; renderHome(); }));
}

// ------------------------------------------------------------------ Notes

const dayFmt = new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long" });
const dayLabel = (d) => (day) => day === d.today ? "Today" : day === d.yesterday ? "Yesterday" : dayFmt.format(new Date(`${day}T12:00:00`));

async function renderNotes() {
  if (!content.querySelector(".notes")) {
    if (!["all", "note", "dictation", "flagged"].includes(state.kind)) state.kind = "all";
    page("Notes", "Your dictations and quick notes, newest first, in your PC's time zone. Calls are under Meetings.",
      `<div class="toolbar"><input type="search" id="q" class="search" placeholder="Search notes" value="${esc(state.q)}" aria-label="Search notes">
        <div class="segs" id="kinds" role="group" aria-label="Show">${[["all", "All"], ["note", "Notes"], ["dictation", "Dictations"], ["flagged", "Flagged"]].map(([v, l]) => `<button class="seg ${state.kind === v ? "on" : ""}" data-kind="${v}" aria-pressed="${state.kind === v}">${l}</button>`).join("")}</div></div><div class="notes"><div class="loading">Loading</div></div>`);
    $("#kinds").addEventListener("click", (e) => {
      const b = e.target.closest("[data-kind]");
      if (!b) return;
      state.kind = b.dataset.kind;
      $("#kinds").querySelectorAll(".seg").forEach((x) => { const on = x.dataset.kind === state.kind; x.classList.toggle("on", on); x.setAttribute("aria-pressed", on); });
      renderNotes();
    });
    let t;
    $("#q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { state.q = e.target.value; renderNotes(); }, 160); });
  }
  const req = ++state.notesReq;
  let d;
  try { d = await api(`/api/notes?q=${encodeURIComponent(state.q)}&kind=${state.kind}`); } catch (e) { return fail(e); }
  if (state.page !== "notes" || req !== state.notesReq) return;  // a newer search is on its way
  const box = content.querySelector(".notes");
  const failed = d.notes.filter((n) => n.failed);
  const ok = d.notes.filter((n) => !n.failed);
  if (!ok.length && !failed.length) {
    box.innerHTML = `<div class="empty-state">${state.q ? "No notes match that search. Meeting notes are searched on the Meetings page." : state.kind === "flagged" ? "Nothing flagged. Flag a dictation that came out wrong: it is kept here, with its recording, to check later." : state.kind === "note" ? "No quick notes yet. Add a note shortcut in Settings, hold it and speak." : state.kind === "dictation" ? "No dictations yet. Hold the key, speak, let go." : "Nothing here yet. Hold the key, speak, let go: your dictations and quick notes land here. Notes from calls are on the Meetings page."}</div>`;
    return;
  }
  const label = dayLabel(d);
  let html = "";
  if (failed.length) {
    html += `<section class="day"><h2 class="day-h warn">Couldn't transcribe</h2><ul class="note-list">` +
      failed.map((n) => `<li class="note failed"><div class="note-meta"><span>${label(n.day)}, ${esc(n.time)}</span><span>${esc(n.app)}</span><span>${Number(n.secs).toFixed(1)} s</span></div>
        <div class="note-text muted">The recording is ${n.can_retry ? "kept for 24 hours" : "no longer kept"}.</div>
        ${n.can_retry ? `<div class="note-actions show"><button class="btn small accent" data-retry="${n.id}">Try again</button></div>` : ""}</li>`).join("") + `</ul></section>`;
  }
  let cur = null;
  for (const n of ok) {
    if (n.day !== cur) {
      if (cur !== null) html += `</ul></section>`;
      cur = n.day;
      html += `<section class="day"><h2 class="day-h">${esc(label(n.day))}</h2><ul class="note-list">`;
    }
    html += `<li class="note${n.flagged ? " flagged" : ""}"><div class="note-meta"><span>${esc(n.time)}</span>${n.kind === "note" ? `<span class="tag">Note</span>` : `<span>${esc(n.app)}</span>`}<span>${fmt(n.words)} words</span>${n.flagged ? `<span class="tag warn">Flagged</span>` : ""}</div>
      <div class="note-text">${esc(n.text)}</div>
      ${n.engine ? `<div class="note-engine" title="Which engine heard this, the clean-up model, and how long it took">${esc(n.engine)}</div>` : ""}
      <div class="note-actions">${n.has_audio ? `<button class="btn small" data-play="${n.id}" aria-label="Play the recording">Play</button>` : ""}<button class="btn small" data-flag="${n.id}" aria-pressed="${n.flagged}" title="${n.flagged ? "Remove the flag" : "Came out wrong: keep it, with its recording, to check later"}">${n.flagged ? "Unflag" : "Flag"}</button><button class="btn small" data-copy="${n.id}">Copy</button><button class="btn small" data-del="${n.id}" aria-label="Delete this dictation">Delete</button></div></li>`;
  }
  if (cur !== null) html += `</ul></section>`;
  if (d.capped) html += `<p class="notes-cap">Showing the latest ${fmt(d.limit)} of ${fmt(d.total)}. Search to find older ones.</p>`;
  box.innerHTML = html;
  const byId = Object.fromEntries(d.notes.map((n) => [n.id, n]));
  box.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
    try { await post("/api/copy", { text: byId[b.dataset.copy].text }); toast("Copied"); } catch (e) { toast(e.message, "err"); }
  }));
  box.querySelectorAll("[data-play]").forEach((b) => b.addEventListener("click", () => playNote(b)));
  box.querySelectorAll("[data-del]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm("Delete this dictation and its recording? This cannot be undone.")) return;
    b.disabled = true;
    try { await post("/api/delete", { id: Number(b.dataset.del) }); toast("Deleted", "ok"); renderNotes(); }
    catch (e) { toast(e.message, "err"); b.disabled = false; }
  }));
  box.querySelectorAll("[data-flag]").forEach((b) => b.addEventListener("click", async () => {
    const on = b.getAttribute("aria-pressed") !== "true";
    b.disabled = true;
    try {
      const r = await post("/api/flag", { id: Number(b.dataset.flag), on });
      toast(on ? (r.kept_audio ? "Flagged, recording kept" : "Flagged") : "Flag removed", "ok");
      renderNotes();
    } catch (e) { toast(e.message, "err"); b.disabled = false; }
  }));
  box.querySelectorAll("[data-retry]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true; b.textContent = "Transcribing";
    try { await post("/api/retry", { id: Number(b.dataset.retry) }); toast(themed() ? "Aladeen! Copied to clipboard" : "Done. Copied to clipboard"); renderNotes(); }
    catch (e) { toast(e.message, "err"); b.disabled = false; b.textContent = "Try again"; }
  }));
}

// ------------------------------------------------------------------ Meetings

const clockTime = (s) => { s = Math.max(0, Math.round(s || 0)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60; return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`; };
const mins = (s) => { const m = Math.round((s || 0) / 60); return m < 1 ? "under a minute" : `${m} min`; };
const linesSoFar = (n) => `${fmt(n)} line${n === 1 ? "" : "s"} so far`;

async function renderMeetings() {
  if (!content.querySelector(".meetings")) {
    page("Meetings", "Notes from your calls, newest first, in your PC's time zone.",
      `<div class="toolbar"><input type="search" id="mq" class="search" placeholder="Search meetings" value="${esc(state.mq)}" aria-label="Search meetings"></div><div class="meetings"><div class="loading">Loading</div></div>`);
    let t;
    $("#mq").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { state.mq = e.target.value; renderMeetings(); }, 160); });
  }
  const req = ++state.meetReq;
  let d;
  try { d = await api(`/api/notes?q=${encodeURIComponent(state.mq)}&kind=meeting`); } catch (e) { return fail(e); }
  if (state.page !== "meetings" || req !== state.meetReq) return;  // left the page, or a newer search is on its way
  const box = content.querySelector(".meetings");
  let html = meetingBanner(d.live);
  if (!d.notes.length) {
    html += `<div class="empty-state">${state.mq ? "No meetings match that search." : "No meetings yet. Start meeting notes from the bar's notes button, the tray menu, or the button above. Dictator hears both sides of the call through your microphone and your speakers: no bot joins."}</div>`;
  } else {
    const label = dayLabel(d);
    let cur = null;
    for (const n of d.notes) {
      if (n.day !== cur) {
        if (cur !== null) html += `</ul></section>`;
        cur = n.day;
        html += `<section class="day"><h2 class="day-h">${esc(label(n.day))}</h2><ul class="note-list">`;
      }
      html += meetingRow(n);
    }
    html += `</ul></section>`;
    if (d.capped) html += `<p class="notes-cap">Showing the latest ${fmt(d.limit)} of ${fmt(d.total)}. Search to find older ones.</p>`;
  }
  box.innerHTML = html;
  wireBanner(box);
}

function meetingBanner(live) {
  if (live) {
    return `<section class="live-meeting card" aria-live="polite"><span class="rec-dot" aria-hidden="true"></span>
      <div class="live-text"><strong>${live.busy ? "Writing the meeting notes" : "Taking meeting notes"}</strong>
        <span>${live.app ? `${esc(live.app)} &middot; ` : ""}<span class="live-time" data-since="${Date.now() - live.secs * 1000}">${clockTime(live.secs)}</span> &middot; <span class="live-lines">${linesSoFar(live.lines)}</span>${live.busy ? "" : " &middot; tell the others on the call"}</span></div>
      <div class="live-actions"><button class="btn small" data-open-meeting="${esc(live.id)}">Open</button>${live.busy ? "" : `<button class="btn small danger" data-meeting-stop>Stop</button>`}</div></section>`;
  }
  return `<section class="meeting-start"><button class="btn small" data-meeting-start>Take meeting notes</button>
    <span class="hint">Both sides of a call, through your mic and speakers. No bot joins. Tell the others you're taking notes.</span></section>`;
}

function wireBanner(box) {
  const st = box.querySelector("[data-meeting-start]");
  if (st) st.addEventListener("click", async () => {
    st.disabled = true;
    try { const r = await post("/api/meeting/start"); toast("Taking notes. Tell the others on the call"); location.hash = `meeting/${r.id}`; }
    catch (e) { toast(e.message, "err"); st.disabled = false; }
  });
  box.querySelectorAll("[data-meeting-stop]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true; b.textContent = "Stopping";
    if (meetingUi.flush) await meetingUi.flush();  // the last typed notes go in before the summary is written
    try { await post("/api/meeting/stop"); toast("Writing the meeting notes"); } catch (e) { toast(e.message, "err"); b.disabled = false; b.textContent = "Stop"; }
  }));
  box.querySelectorAll("[data-open-meeting]").forEach((b) => b.addEventListener("click", () => { location.hash = `meeting/${b.dataset.openMeeting}`; }));
}

function meetingRow(n) {
  const m = n.meeting;
  const bits = [`<span>${esc(n.time)}</span>`, n.app && n.app !== "Meeting" ? `<span>${esc(n.app)}</span>` : "",
    `<span>${mins(n.secs)}</span>`, m.actions ? `<span>${m.actions} action item${m.actions === 1 ? "" : "s"}</span>` : "",
    m.failed ? `<span class="tag warn">${m.failed} piece${m.failed === 1 ? "" : "s"} not heard</span>` : "",
    m.local ? `<span class="tag">${m.local} heard on this PC</span>` : ""].join("");
  return `<li class="note meeting-row"><div class="note-meta">${bits}</div>
    <button type="button" class="meeting-title" data-open-meeting="${esc(m.mid)}">${esc(m.title)}</button>
    ${m.first ? `<div class="note-text">${esc(m.first)}</div>` : ""}
    <div class="note-actions"><button class="btn small" data-open-meeting="${esc(m.mid)}">Open</button></div></li>`;
}

const meetingUi = { timer: null, editing: false, keys: [], noteTimer: null, flush: null };

const lineKey = (x) => `${x.who}:${x.t}`;
function tlineHtml(x, editable) {
  return `<li class="tline ${x.who}" data-t="${x.t}" data-who="${x.who}"><span class="t-clock">${esc(x.clock)}</span><span class="t-who">${esc(x.label)}</span><span class="t-text">${esc(x.text)}${x.edited ? ` <span class="t-ed">edited</span>` : ""}</span>${editable ? `<span class="t-acts"><button class="btn small" data-line-edit>Edit</button><button class="icon-btn" data-line-del title="Delete this line" aria-label="Delete this line">&times;</button></span>` : ""}</li>`;
}
function tlinesHtml(d, editable) {
  const ls = d.lines.map((x) => tlineHtml(x, editable)).join("");
  return ls ? `<ol class="tlines">${ls}</ol>` : `<p class="muted">${d.live ? "Lines show up here about 5 to 10 seconds after they are said." : "Nothing was heard."}</p>`;
}
// while the call runs: new lines are added at the end (a selection, the scroll position and focus stay put)
function updateLines(pg, d) {
  const box = pg.querySelector(".m-tbody");
  if (!box) return;
  const sel = window.getSelection();
  if (sel && !sel.isCollapsed && box.contains(sel.anchorNode)) return;  // never redraw under a selection
  const keys = d.lines.map(lineKey);
  const old = meetingUi.keys;
  const atBottom = content.scrollHeight - content.scrollTop - content.clientHeight < 60;
  const list = box.querySelector(".tlines");
  if (list && old.length <= keys.length && old.every((k, i) => k === keys[i])) {
    if (keys.length > old.length) list.insertAdjacentHTML("beforeend", d.lines.slice(old.length).map((x) => tlineHtml(x, false)).join(""));
  } else box.innerHTML = tlinesHtml(d, false);
  if (atBottom && keys.length > old.length && old.length) content.scrollTop = content.scrollHeight;
  meetingUi.keys = keys;
}
function heardText(s) {
  if (s < 0) return "not heard yet";
  if (s <= 2) return "talking";
  return s < 60 ? `quiet ${s} s` : `quiet ${Math.round(s / 60)} min`;
}
function soundHtml(d) {
  const sides = [["you", "You"], ["them", d.them || "Them"]].filter(([w]) => d.meters && w in d.meters);
  const meters = sides.map(([w, lab]) => `<div class="meter ${w}" data-side="${w}"><span class="m-lab">${esc(lab)}</span><span class="m-bar" role="meter" aria-label="${esc(lab)} sound level" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(d.meters[w] * 100)}"><i style="width:${Math.round(d.meters[w] * 100)}%"></i></span><span class="m-heard">${heardText(d.heard[w])}</span></div>`).join("");
  const warn = (d.warnings || []).map((w) => `<li>${esc(w)}</li>`).join("");
  const stop = d.stopping ? `<div class="m-stopping"><span>Notes stop in <strong>${d.stopping.in} s</strong> (${esc({ silence: "quiet for a while", "time limit": "time limit reached", "call ended": "the call ended" }[d.stopping.reason] || d.stopping.reason)}).</span><button class="btn small accent" data-keep>Keep going</button></div>` : "";
  return `${stop}<div class="meters">${meters}</div>${warn ? `<ul class="m-warn">${warn}</ul>` : ""}${d.queue > 3 ? `<p class="hint">Catching up: ${d.queue} pieces waiting.</p>` : ""}`;
}
function wireSound(pg, mid) {
  const k = pg.querySelector("[data-keep]");
  if (k) k.addEventListener("click", async () => { k.disabled = true; try { await post("/api/meeting/keep", { id: mid }); toast("Notes go on", "ok"); } catch (e) { toast(e.message, "err"); } renderMeeting(); });
}
function notesBox(d, mid) {
  return `<section class="card m-sec m-mine"><div class="m-sec-head"><h2>My notes</h2><span class="hint m-note-st" aria-live="polite"></span></div>
    <textarea class="m-notes" rows="${d.live ? 4 : 3}" maxlength="20000" aria-label="My notes" placeholder="${d.live ? "Type points as they come up. The summary covers every one, in your words." : "Your own notes on this call."}">${esc(d.my_notes || "")}</textarea></section>`;
}
function wireNotes(pg, mid) {
  const ta = pg.querySelector(".m-notes");
  if (!ta) return;
  const st = pg.querySelector(".m-note-st");
  let last = ta.value;
  const save = async () => {
    clearTimeout(meetingUi.noteTimer);
    meetingUi.noteTimer = null;
    if (ta.value === last) return;
    const v = ta.value;
    try { await post("/api/meeting/note", { id: mid, text: v }); last = v; if (st) st.textContent = "Saved"; } catch (e) { if (st) st.textContent = e.message; }
  };
  ta.addEventListener("input", () => { if (st) st.textContent = ""; clearTimeout(meetingUi.noteTimer); meetingUi.noteTimer = setTimeout(save, 700); });
  ta.addEventListener("blur", save);
  meetingUi.flush = save;
}

async function renderMeeting() {
  clearTimeout(meetingUi.timer);
  if (state.page !== "meeting" || !state.mid) return;  // left the page: a refresh still due must not draw over another page
  const mid = state.mid;
  if (!content.querySelector(".meeting-page")) { page("Meeting", "", `<div class="meeting-page"><div class="loading">Loading</div></div>`); meetingUi.keys = []; }
  let d;
  try { d = await api(`/api/meeting?id=${encodeURIComponent(mid)}`); } catch (e) {
    const pg = state.page === "meeting" && state.mid === mid && content.querySelector(".meeting-page");
    if (pg) pg.innerHTML = `<div class="empty-state">${esc(e.message)}</div>`;
    return;
  }
  if (state.page !== "meeting" || state.mid !== mid) return;
  const live = !!d.live;
  const pg = content.querySelector(".meeting-page");
  const typing = document.activeElement && pg.contains(document.activeElement) && document.activeElement.matches("input, textarea, select");
  const liveKey = live ? `${mid}:${!!d.finishing}` : "";
  if (live && pg.dataset.live === liveKey) {  // still recording: refresh lines and meters only (Stop and My notes stay put)
    updateLines(pg, d);
    const snd = pg.querySelector(".m-sound");
    if (snd) { snd.innerHTML = soundHtml(d); wireSound(snd, mid); }
    meetingUi.timer = setTimeout(renderMeeting, 1000);
    return;
  }
  if (meetingUi.editing || (typing && pg.dataset.live === liveKey && !live)) { meetingUi.timer = setTimeout(renderMeeting, 1500); return; }  // never redraw under typing
  const oldBox = pg.querySelector(".m-notes");
  const typed = oldBox ? oldBox.value : null;
  const hadFocus = oldBox && document.activeElement === oldBox;
  if (meetingUi.flush) await meetingUi.flush();  // a pending autosave goes in before the page is drawn again
  if (state.page !== "meeting" || state.mid !== mid) return;
  pg.dataset.live = liveKey;
  meetingUi.keys = d.lines.map(lineKey);
  meetingUi.flush = null;
  const n = d.notes || {};
  const head = content.querySelector(".page-head");
  head.classList.add("m-head");
  head.innerHTML = `<button type="button" class="link back" data-back>Meetings</button>
    <h1 class="meeting-h1">${esc(d.title || (live ? "Meeting notes on" : "Meeting"))}</h1>
    <p class="sub">${esc(d.when)} &middot; ${live ? `<span class="live-time" data-since="${Date.now() - d.secs * 1000}">${clockTime(d.secs)}</span>` : mins(d.secs)}${d.app ? ` &middot; ${esc(d.app)}` : ""} &middot; ${esc(d.engine || "")}</p>
    ${live ? "" : `<div class="head-actions">${d.can_resume ? `<button class="btn small" data-resume title="Carry on taking notes in this meeting">Resume</button>` : ""}<button class="btn small" data-rename>Rename</button><button class="btn small danger" data-delete-meeting>Delete</button></div>`}`;
  const list = (arr) => `<ul class="m-list">${arr.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  let body = "";
  if (live) {
    body += d.finishing
      ? `<section class="live-meeting card"><span class="spin" aria-hidden="true"></span><div class="live-text"><strong>Writing the notes</strong><span>Finishing the last pieces and the summary. This takes a few seconds.</span></div></section>`
      : `<section class="live-meeting card"><span class="rec-dot" aria-hidden="true"></span><div class="live-text"><strong>Taking notes</strong>
      <span>Tell the people on the call you're taking notes: in some places everyone has to agree first. Headphones give the cleanest You / Them split.</span></div>
      <div class="live-actions"><button class="btn small danger" data-meeting-stop>Stop and write the notes</button></div></section>
      <section class="card m-sec m-sound" aria-live="off">${soundHtml(d)}</section>`;
    body += notesBox(d, mid);
  } else {
    if (d.working) body += `<div class="m-working">Working on it&hellip;</div>`;
    const tplSel = `<select data-tpl aria-label="Notes style">${(d.templates || []).map(([k, lab]) => `<option value="${esc(k)}"${k === d.template ? " selected" : ""}>${esc(lab)}</option>`).join("")}</select>`;
    const again = d.kind !== "local" || d.summary_online
      ? `<div class="m-tools m-again"><span class="hint">Write again as</span>${tplSel}<button class="btn small" data-summarise-tpl>Write again</button></div>` : "";
    if ((n.topics && n.topics.length) || (n.summary && n.summary.length)) {
      const topics = (n.topics || []).map((tp) => `<h3>${esc(tp.name)}</h3>${list(tp.points || [])}`).join("");
      body += `<section class="card m-sec"><div class="m-sec-head"><h2>Summary</h2>${again}</div>${n.tldr ? `<p class="m-tldr">${esc(n.tldr)}</p>` : ""}${topics || list(n.summary)}${n.fallback ? `<p class="hint">Written by ${esc(n.fallback)}: your usual engine could not do it then.</p>` : ""}</section>`;
    } else if (n.how === "rules") {
      const why = d.kind === "local" && !d.summary_online ? "Heard on this PC, so no summary was written (it needs a language model online)." : "The summary could not be written" + (n.error ? `: ${esc(n.error)}` : "") + "." + (n.pending ? " Dictator tries again by itself every 30 minutes." : "");
      body += `<section class="card m-sec"><div class="m-sec-head"><h2>Summary</h2>${again}</div><p class="muted">${why}</p>${d.can_online ? `<div class="m-tools"><span class="hint">Send only the transcript text to your own online engine, once, as</span>${tplSel}<button class="btn small accent" data-summarise-tpl>Summarise online</button></div>` : ""}</section>`;
    } else if (n.how === "too short" || n.how === "empty") body += `<section class="card m-sec"><h2>Summary</h2><p class="muted">Too little was said for a summary.</p></section>`;
    const acts = n.actions || [];
    if (acts.length) {
      const owners = [];
      acts.forEach((a, i) => { const w = a.who || ""; let g = owners.find((o) => o.who === w); if (!g) owners.push(g = { who: w, items: [] }); g.items.push([a, i]); });
      const rows = owners.map((g) => `${owners.length > 1 || g.who ? `<h3>${esc(g.who || "Not said who")}</h3>` : ""}<ul class="m-acts">${g.items.map(([a, i]) => `<li><label class="a-item${a.done ? " done" : ""}"><input type="checkbox" data-act="${i}"${a.done ? " checked" : ""}><span>${esc(a.what)}${a.when ? ` <span class="a-when">${esc(a.when)}</span>` : ""}</span></label></li>`).join("")}</ul>`).join("");
      body += `<section class="card m-sec"><div class="m-sec-head"><h2>Next steps</h2><button class="btn small" data-copy-actions>Copy</button></div>${rows}${n.how === "rules" ? `<p class="hint">Picked by rules from what was said: check them.</p>` : ""}</section>`;
    }
    if (n.decisions && n.decisions.length) body += `<section class="card m-sec"><h2>Decisions</h2>${list(n.decisions)}</section>`;
    if (n.open_questions && n.open_questions.length) body += `<section class="card m-sec"><h2>Open questions</h2>${list(n.open_questions)}</section>`;
    if (d.failed.length) body += `<section class="card m-sec warn"><h2>Not heard</h2><p class="muted">${d.failed.length} piece${d.failed.length === 1 ? "" : "s"} of the call could not be sent (${esc(d.failed[0].error.replace(/: Try again from Notes$/, ""))}). ${d.failed.some((f) => f.kept) ? "Their audio is kept on this PC for 24 hours." : "Their audio is no longer kept."}</p>${d.failed.some((f) => f.kept) ? `<button class="btn small accent" data-retry-meeting>Try again</button>` : ""}</section>`;
    body += notesBox(d, mid);
  }
  body += `<section class="card m-sec"><div class="m-sec-head"><h2>Transcript</h2>${live ? "" : `<div class="m-tools"><button class="btn small" data-rename-them>Rename “${esc(d.them || "Them")}”</button><button class="btn small" data-copy-all>Copy all</button><button class="btn small" data-save="md">Save .md</button><button class="btn small" data-save="txt">Save .txt</button></div>`}</div>
    <div class="m-tbody">${tlinesHtml(d, !live)}</div></section>`;
  if (d.cost) body += `<p class="m-cost">${esc(d.cost)}</p>`;
  pg.innerHTML = body;
  const root = content;
  root.querySelector("[data-back]").addEventListener("click", () => go("meetings"));
  if (typed !== null) {  // what was in the box stays, cursor and all
    const nb = pg.querySelector(".m-notes");
    if (nb && nb.value !== typed) nb.value = typed;
    if (nb && hadFocus) nb.focus();
  }
  wireBanner(pg);
  wireNotes(pg, mid);
  const snd = pg.querySelector(".m-sound");
  if (snd) wireSound(snd, mid);
  // inline edit: the button's row turns into a field with Save / Cancel (Enter / Esc)
  const inline = (btn, label, value, max, onSave, wide) => {
    meetingUi.editing = true;
    const f = document.createElement("form");
    f.className = "inline-edit" + (wide ? " wide" : "");
    f.innerHTML = `<input type="text" maxlength="${max}" aria-label="${esc(label)}" placeholder="${esc(label)}" value="${esc(value)}"><button class="btn small accent" type="submit">Save</button><button class="btn small" type="button" data-cancel>Cancel</button>`;
    btn.replaceWith(f);
    const inp = f.querySelector("input");
    inp.focus(); inp.select();
    const done = () => { meetingUi.editing = false; renderMeeting(); };
    f.querySelector("[data-cancel]").addEventListener("click", done);
    inp.addEventListener("keydown", (e) => { if (e.key === "Escape") done(); });
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      try { await onSave(inp.value); toast(savedWord(), "ok"); done(); } catch (err) { toast(err.message, "err"); }
    });
  };
  const rn = root.querySelector("[data-rename]");
  if (rn) rn.addEventListener("click", () => inline(rn, "Meeting title", d.title || "", 80, (v) => post("/api/meeting/edit", { id: mid, title: v })));
  const rt = root.querySelector("[data-rename-them]");
  if (rt) rt.addEventListener("click", () => inline(rt, "The other side: a name, or e.g. Ravi + team", d.them === "Them" ? "" : d.them, 40, (v) => post("/api/meeting/edit", { id: mid, them: v })));
  pg.querySelectorAll("[data-line-edit]").forEach((b) => b.addEventListener("click", () => {
    const li = b.closest(".tline");
    const x = d.lines.find((l) => String(l.t) === li.dataset.t && l.who === li.dataset.who);
    if (!x) return;
    inline(li.querySelector(".t-text"), "The words of this line", x.text, 4000, (v) => post("/api/meeting/line", { id: mid, t: x.t, who: x.who, text: v }), true);
    li.querySelector(".t-acts").remove();
  }));
  pg.querySelectorAll("[data-line-del]").forEach((b) => b.addEventListener("click", async () => {
    const li = b.closest(".tline");
    if (!confirm("Delete this line from the transcript?")) return;
    try { await post("/api/meeting/line", { id: mid, t: Number(li.dataset.t), who: li.dataset.who, delete: true }); toast("Line deleted"); renderMeeting(); } catch (e) { toast(e.message, "err"); }
  }));
  pg.querySelectorAll("[data-act]").forEach((c) => c.addEventListener("change", async () => {
    c.closest(".a-item").classList.toggle("done", c.checked);
    try { await post("/api/meeting/action", { id: mid, i: Number(c.dataset.act), done: c.checked }); } catch (e) { toast(e.message, "err"); c.checked = !c.checked; }
  }));
  const copy = async (text, msg) => { try { await post("/api/copy", { text }); toast(msg || "Copied"); } catch (e) { toast(e.message, "err"); } };
  const ca = root.querySelector("[data-copy-actions]");
  if (ca) ca.addEventListener("click", () => copy((n.actions || []).map((a) => `- ${a.who ? `${a.who}: ` : ""}${a.what}${a.when ? ` (${a.when})` : ""}`).join("\n")));
  const cl = root.querySelector("[data-copy-all]");
  if (cl) cl.addEventListener("click", () => copy(d.md));
  root.querySelectorAll("[data-save]").forEach((b) => b.addEventListener("click", () => {
    const md = b.dataset.save === "md";
    const blob = new Blob([md ? d.md : d.md.replace(/^#+ /gm, "").replace(/\*\*/g, "").replace(/- \[[ x]\] /g, "- ")], { type: md ? "text/markdown" : "text/plain" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${(d.title || "meeting").replace(/[\\/:*?"<>|]+/g, " ").trim()}.${b.dataset.save}`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }));
  const job = async (path, btn, extra) => {
    btn.disabled = true;
    try { await post(path, { id: mid, ...(extra || {}) }); toast("Working on it"); renderMeeting(); } catch (e) { toast(e.message, "err"); btn.disabled = false; }
  };
  root.querySelectorAll("[data-summarise-tpl]").forEach((b) => b.addEventListener("click", () => {
    const s = b.parentElement.querySelector("[data-tpl]");
    job("/api/meeting/summarise", b, { template: s ? s.value : undefined });
  }));
  const rm = root.querySelector("[data-retry-meeting]");
  if (rm) rm.addEventListener("click", () => job("/api/meeting/retry", rm));
  const rs = root.querySelector("[data-resume]");
  if (rs) rs.addEventListener("click", async () => {
    rs.disabled = true;
    try { await post("/api/meeting/resume", { id: mid }); toast("Notes go on. Tell the others on the call"); pg.dataset.live = ""; renderMeeting(); } catch (e) { toast(e.message, "err"); rs.disabled = false; }
  });
  const del = root.querySelector("[data-delete-meeting]");
  if (del) del.addEventListener("click", async () => {
    if (!confirm(`Delete “${d.title || "this meeting"}”: its notes, transcript and any kept audio? This cannot be undone.`)) return;
    try { await post("/api/meeting/delete", { id: mid }); toast("Meeting deleted"); go("meetings"); } catch (e) { toast(e.message, "err"); }
  });
  if (live || d.working) meetingUi.timer = setTimeout(renderMeeting, live ? 1000 : 1500);
}

// the running clocks on the live banner tick every second without a request
setInterval(() => document.querySelectorAll(".live-time[data-since]").forEach((el) => { el.textContent = clockTime((Date.now() - Number(el.dataset.since)) / 1000); }), 1000);

const player = { audio: null, url: null, btn: null };
function stopPlayer() {
  if (player.audio) { player.audio.pause(); player.audio = null; }
  if (player.url) { URL.revokeObjectURL(player.url); player.url = null; }
  if (player.btn) { player.btn.textContent = "Play"; player.btn = null; }
}
async function playNote(b) {
  if (player.btn === b) return stopPlayer();  // second click stops it
  stopPlayer();
  b.textContent = "Loading";
  try {
    const r = await fetch(`/api/audio?id=${encodeURIComponent(b.dataset.play)}`, { headers: { "X-Dictator-Token": TOKEN } });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `HTTP ${r.status}`);
    player.url = URL.createObjectURL(await r.blob());
    player.audio = new Audio(player.url);
    player.btn = b;
    b.textContent = "Stop";
    player.audio.addEventListener("ended", stopPlayer);
    await player.audio.play();
  } catch (e) { stopPlayer(); b.textContent = "Play"; toast(e.message, "err"); }
}

// ------------------------------------------------------------------ Transcribe

const ACCEPT = ".wav,.mp3,.m4a,.mp4,.ogg,.opus,.flac,.webm,.aac,.wma,.mov,.mkv";

function renderTranscribe() {
  page("Transcribe", "Turn a recording into text on this PC. Nothing is uploaded.",
    `<label class="drop" id="drop" tabindex="0">
       <svg viewBox="0 0 32 32" aria-hidden="true"><path d="M9 5h10.5L25 10.5V26a1.5 1.5 0 0 1-1.5 1.5h-14A1.5 1.5 0 0 1 8 26V6.5A1.5 1.5 0 0 1 9.5 5Z"/><path d="M16 23v-9M12.5 17.5 16 14l3.5 3.5"/></svg>
       <span>Drop an audio or video file here, or <u>choose one</u></span>
       <input type="file" id="file" accept="${ACCEPT}" multiple hidden>
     </label>
     <ul class="queue" id="queue"></ul>`);
  const drop = $("#drop");
  const pick = $("#file");
  pick.addEventListener("change", () => { upload([...pick.files]); pick.value = ""; });
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick.click(); } });
  $("#queue").addEventListener("click", onQueueClick);
  renderQueue();
  refreshJobs();
}

// A file dropped anywhere in the window (near-misses included) is a Transcribe upload on that page, and never a
// navigation of the app window to the file.
["dragenter", "dragover"].forEach((ev) => window.addEventListener(ev, (e) => {
  e.preventDefault();
  if (state.page === "transcribe") $("#drop")?.classList.add("over");
}));
window.addEventListener("dragleave", (e) => { if (!e.relatedTarget) $("#drop")?.classList.remove("over"); });
window.addEventListener("drop", (e) => {
  e.preventDefault();
  $("#drop")?.classList.remove("over");
  const files = [...(e.dataTransfer?.files || [])];
  if (state.page === "transcribe" && files.length) upload(files);
  else if (files.length) toast("Open Transcribe to turn a file into text");
});

async function upload(files) {
  for (const f of files) {
    const row = { id: `up-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`, name: f.name, status: "reading" };
    state.uploads.push(row);
    renderQueue();
    try {
      await api(`/api/transcribe?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } });
    } catch (e) { toast(`${f.name}: ${e.message}`, "err"); }
    state.uploads = state.uploads.filter((u) => u !== row);
    await refreshJobs();
  }
}

const jobStatus = (j) => ({
  reading: "Reading file",
  queued: "Waiting",
  running: `Transcribing, ${Math.round(j.elapsed)} s`,
  done: `Done in ${Math.round(j.elapsed)} s${j.duration ? `, ${fmtDur(j.duration)} of audio` : ""}`,
  failed: `Failed: ${j.error || ""}`,
}[j.status] || j.status);

const jobExtra = (j) => {
  if (j.status === "running" || j.status === "reading") return `<progress></progress>`;
  if (j.status === "queued") return `<progress value="0" max="1"></progress>`;
  if (j.status === "done") return `<div class="save"><button class="btn small" data-save="txt">Save as TXT</button><button class="btn small" data-save="srt">SRT</button><button class="btn small" data-save="json">JSON</button><button class="btn small" data-copyjob="1">Copy text</button></div>`;
  return "";
};

// Keyed update: one <li data-id> per job. The text of the status changes every second; the bar and the buttons are only
// swapped when the status itself changes, so a click on "Save as TXT" is never eaten by a rebuild.
function renderQueue() {
  const q = $("#queue");
  if (!q) return;
  const rows = [...state.uploads, ...state.jobs];
  const keep = new Set(rows.map((r) => r.id));
  q.querySelectorAll("li[data-id]").forEach((li) => { if (!keep.has(li.dataset.id)) li.remove(); });
  rows.forEach((j, i) => {
    let li = [...q.children].find((c) => c.dataset.id === j.id);
    if (!li) {
      li = document.createElement("li");
      li.dataset.id = j.id;
      li.innerHTML = `<div class="job-row"><span class="job-name"></span><span class="job-st"></span></div><div class="job-extra"></div>`;
      li.querySelector(".job-name").textContent = j.name;
    }
    if (q.children[i] !== li) q.insertBefore(li, q.children[i] || null);
    li.className = `job ${j.status}`;
    li.querySelector(".job-st").textContent = jobStatus(j);
    if (li.dataset.status !== j.status) {
      li.dataset.status = j.status;
      li.querySelector(".job-extra").innerHTML = jobExtra(j);
    }
  });
}

async function onQueueClick(e) {
  const b = e.target.closest("button");
  if (!b) return;
  const li = b.closest("li");
  try {
    if (b.dataset.save) await saveJob(li.dataset.id, b.dataset.save, li.querySelector(".job-name").textContent);
    else if (b.dataset.copyjob) {
      const r = await api(`/api/job?id=${li.dataset.id}`);
      await post("/api/copy", { text: r.text });
      toast("Copied");
    }
  } catch (err) { toast(err.message, "err"); }
}

let jobsTimer;
async function refreshJobs() {
  clearTimeout(jobsTimer);
  if (state.page !== "transcribe") return;
  try { state.jobs = (await api("/api/jobs")).jobs; } catch { return; }
  renderQueue();
  if (state.uploads.length || state.jobs.some((j) => j.status === "running" || j.status === "queued")) jobsTimer = setTimeout(refreshJobs, 1000);
}

const fmtDur = (s) => (s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min` : s >= 60 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${Math.round(s)} s`);
const srtTime = (s) => { const ms = Math.round(s * 1000); const p = (n, w = 2) => String(n).padStart(w, "0"); return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`; };

async function saveJob(id, kind, name) {
  const r = await api(`/api/job?id=${id}`);
  let body, type;
  if (kind === "txt") { body = r.text; type = "text/plain"; }
  else if (kind === "srt") { body = r.segments.map((s, i) => `${i + 1}\n${srtTime(s.start)} --> ${srtTime(s.end)}\n${s.text.trim()}\n`).join("\n"); type = "application/x-subrip"; }
  else { body = JSON.stringify(r, null, 2); type = "application/json"; }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([body], { type: `${type};charset=utf-8` }));
  a.download = `${name.replace(/\.[^.]+$/, "")}.${kind}`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

// ------------------------------------------------------------------ Settings

const keyCaps = (keys) => String(keys || "").split(" ").filter(Boolean).map((k) => `<kbd>${esc({ SPACE: "Space", RETURN: "Enter", ENTER: "Enter", ESCAPE: "Esc", ESC: "Esc" }[k.toUpperCase()] || k)}</kbd>`).join(" ");
const KEY_LABELS = { RALT: "Right Alt", RCTRL: "Right Ctrl", CAPSLOCK: "Caps Lock", APPS: "Menu key", RWIN: "Right Windows", SCROLL: "Scroll Lock", PAUSE: "Pause", INSERT: "Insert" };

async function renderSettings() {
  page("Settings", "", `<div class="settings"><div class="loading">Loading</div></div>`);
  let d;
  try { d = await api("/api/settings"); } catch (e) { return fail(e); }
  if (state.page !== "settings") return;
  state.settings = d;
  const v = d.values;
  const opt = (list, cur) => list.map(([val, lab]) => `<option value="${esc(val)}" ${String(val) === String(cur) ? "selected" : ""}>${esc(lab)}</option>`).join("");
  const row = (title, desc, control) => `<div class="row"><div class="row-text"><div class="row-title">${title}</div>${desc ? `<div class="row-desc">${desc}</div>` : ""}</div><div class="row-ctl">${control}</div></div>`;
  const check = (key, on) => `<label class="switch"><input type="checkbox" data-key="${key}" ${on ? "checked" : ""}><span class="switch-label">${on ? "On" : "Off"}</span></label>`;
  const sel = (key, list, cur) => `<select data-key="${key}">${opt(list, cur)}</select>`;
  const mics = [["", "Windows default"], ...d.mics.map((m) => [m.value, m.label])];
  if (v.mic_device && !mics.some(([val]) => val === v.mic_device)) mics.push([v.mic_device, v.mic_device]);
  const dict = Object.entries(v.dictionary || {});
  const snips = Object.entries(v.snippets || {});
  content.querySelector(".settings").innerHTML = `
    <section class="group"><h2>Shortcuts</h2>
      <p class="group-desc">Up to three each. Keys or mouse buttons (wheel click, back, forward).</p>
      ${d.altgr_conflict ? `<p class="group-desc">Your keyboard types characters with AltGr (Right Alt). While Right Alt is a Dictator key, those characters do not type. Right Ctrl makes a good dictation key instead.</p>` : ""}
      ${row("Hold to dictate", "Hold, speak, let go.", chips("hold_keys", d.shortcuts.hold_keys))}
      ${row("Dictate a note", "Hold, speak, let go: the words are saved to Notes and not pasted.", chips("note_keys", d.shortcuts.note_keys))}
      ${row("Hands-free on and off", "Press once and talk, press again to finish. Or hold to dictate and tap " + keyCaps(d.handsfree) + ". " + keyCaps("ESCAPE") + " cancels.", chips("handsfree_toggle", d.shortcuts.handsfree_toggle))}
    </section>
    <section class="group"><h2>Dictation</h2>
      ${row("Stop after", "Long recordings stop on their own.", sel("max_seconds", [[0, "No limit"], [30, "30 seconds"], [60, "1 minute"], [120, "2 minutes"], [300, "5 minutes"], [600, "10 minutes"]], v.max_seconds))}
      ${row("End with a period", "", check("end_with_period", v.end_with_period))}
      ${row("Capital first letter", "", check("capitalize", v.capitalize))}
      ${row("Remove filler words", "Um, uh, you know.", check("remove_fillers", v.remove_fillers))}
      ${row("Space after each dictation", "So back-to-back dictations don't run together.", check("trailing_space", v.trailing_space))}
      ${row("How text goes in", "Type is for apps that block paste.", sel("insert_mode", [["paste", "Paste"], ["type", "Type"]], v.insert_mode))}
      ${row("Copy only", "Put every dictation on the clipboard instead of pasting.", check("always_copy", v.always_copy))}
    </section>
    <section class="group"><h2>Microphone</h2>
      ${row("Input", "", sel("mic_device", mics, v.mic_device || ""))}
      ${row("Keep the mic ready", "After a dictation the mic stays on this long, so the next one starts at once and keeps your first word (Windows shows the mic in use). Nothing from that time is kept except the 0.4 seconds just before you press.", sel("mic_warm_seconds", [[0, "Off"], [20, "20 seconds"], [60, "1 minute"]], v.mic_warm_seconds ?? 20))}
      ${row("Quiet voice boost", "Lifts soft speech before it is transcribed. Strong is for talking from across the room.", sel("mic_boost", [["off", "Off"], ["auto", "Auto (up to +20 dB)"], ["strong", "Strong (up to +32 dB)"]], v.mic_boost || "auto"))}
      ${row("Language", "", sel("language", [["en", "English"], ["hi", "Hindi"], ["auto", "Detect"]], v.language))}
    </section>
    <section class="group"><h2>Bar</h2>
      ${row("Show the bar", "The small bar above the taskbar.", check("show_pill", v.show_pill))}
      ${row("Keep it there when idle", "Off: it appears only while you dictate.", check("pill_always", v.pill_always))}
      ${row("Follow my screen", "With more than one monitor, the bar moves to the screen you are working on. Off: it stays where you drag it.", check("bar_follow", v.bar_follow !== false))}
      ${row("Position", {left: "Left edge (drag it to move).", right: "Right edge (drag it to move)."}[d.bar_dock] || "Bottom centre (drag it to a side).", `<button class="btn" id="resetBar">Reset position</button>`)}
    </section>
    <section class="group"><h2>Meeting notes</h2>
      ${row("Ask when a call starts", "When Zoom, Teams, Meet, WhatsApp or another call app starts using the mic, the bar asks “take notes?”. It never starts by itself. Notes started that way stop when the call ends, after a 25-second Keep going card.", check("meeting_detect", v.meeting_detect !== false))}
      ${row("Open the notes page when notes start", "The live page shows both sides' sound levels, the lines as they come in, and a box for your own notes.", check("meeting_open_window", v.meeting_open_window !== false))}
      ${row("Notes style", "The shape of the summary. You can write any meeting again in another style from its page.", sel("meeting_template", [["auto", "Auto"], ["one_on_one", "1:1"], ["sales", "Sales or parent call"], ["standup", "Stand-up"], ["interview", "Interview"], ["custom", "My own"]], v.meeting_template || "auto"))}
      ${(v.meeting_template === "custom") ? row("My own style", "What the notes should always cover, in your words. Saved when you click away.", `<textarea class="m-custom" data-key="meeting_custom_instructions" rows="3" maxlength="1500" placeholder="e.g. Always list the fee, the camp dates and what the parent worries about.">${esc(v.meeting_custom_instructions || "")}</textarea>`) : ""}
      <p class="group-desc">Start or stop any time from the bar's round button, the tray menu, or Meetings. Dictator hears both sides through your mic and every speaker or headset the PC plays on; no bot joins the call. Tell the others you're taking notes. On your online engine, each 4 to 30 second piece of audio is sent, answered and forgotten; the notes stay on this PC, and any audio kept for Try again is deleted after 24 hours.</p>
    </section>
    <section class="group"><h2>Theme</h2>
      <div class="row"><div class="row-text"><div class="row-title">Look and words</div><div class="row-desc">Dictator: "Aladeen!", a rocket that gets its round nose sharpened to a point, and ranks. Plain: none of it.</div></div>
      <div class="row-ctl radios">
        <label><input type="radio" name="theme" value="dictator" ${v.theme === "dictator" ? "checked" : ""}> Dictator</label>
        <label><input type="radio" name="theme" value="plain" ${v.theme === "plain" ? "checked" : ""}> Plain</label></div></div>
    </section>
    <section class="group"><h2>Engine</h2>
      ${row("Set up or change the engine", "Checks this PC, suggests a way, explains each one. You choose.", `<button class="btn accent" data-go="setup">Open setup</button>`)}
      ${row("Speech to text", "Groq: free online, your own key. Cloudflare: free online, your own Cloudflare account. Parakeet / Whisper: on this PC, offline.", sel("engine", [...(v.engine ? [] : [["", "Not chosen yet: Open setup"]]), ["groq", "Groq (free, online)"], ["cloud", "Cloudflare (your account)"], ["parakeet", "Parakeet (this PC)"], ["whisper", "Whisper (this PC)"]], v.engine))}
    </section>
    <section class="group"><h2>Words to spell right</h2>
      <p class="group-desc">Names and terms Dictator should get right, like "Figma" and not "fig ma". Keep it short: a long list makes the ear worse. Up to 40, each up to 40 characters.</p>
      <div class="vocab" id="vocab">${vocabChips(v.vocabulary || [])}</div>
      <div class="vocab-add"><input type="text" id="vocabIn" class="vocab-in" maxlength="40" placeholder="Add a word or name" aria-label="Add a word or name"><button class="btn" id="vocabAdd">Add</button></div>
      <div class="learn-box">
        ${row("Learn from my corrections", "When you fix a name Dictator got wrong, right after it pastes, it adds the name here and a rule to the Dictionary. It reads only the box it typed into, for 45 seconds, never a password box. Nothing leaves this PC.", check("learn_words", v.learn_words !== false))}
        ${(d.learned || []).length ? `<div class="learned" id="learned"><div class="learned-h">Learned from your corrections</div>${d.learned.map((x) => `<div class="learned-row"><span class="learned-word">${esc(x.word)}</span><span class="learned-said">${x.said.length ? `heard as ${x.said.map((w) => `&ldquo;${esc(w)}&rdquo;`).join(", ")}` : ""}</span><button class="btn small" data-unlearn="${esc(x.word)}">Undo</button></div>`).join("")}</div>` : ""}
      </div>
    </section>
    <section class="group"><h2>Dictionary</h2>
      <p class="group-desc">When you say the left side, Dictator writes the right side.</p>
      <div class="dict" id="dict">${dict.map(([a, b]) => dictRow(a, b)).join("")}</div>
      <button class="btn" id="addWord">Add a word</button>
    </section>
    <section class="group"><h2>Quick inserts</h2>
      <p class="group-desc">Say the phrase and Dictator puts in the saved text, on its own or in the middle of a sentence. Pick a phrase you would not say otherwise, like "insert my email". Up to 100.</p>
      <div class="snips" id="snips">${snips.map(([a, b]) => snipRow(a, b)).join("")}</div>
      <button class="btn" id="addSnip">Add a quick insert</button>
    </section>
    <section class="group"><h2>Tone per app</h2>
      <p class="group-desc">How your words read in each kind of app. Formal is the usual full punctuation. Your words are never changed, only the casing and the full stop.</p>
      ${TONE_GROUPS.map(([g, title, desc]) => row(title, desc, `<select class="select" data-tone="${g}" aria-label="${esc(title)} tone">${TONE_CHOICES.map(([tv, tl]) => `<option value="${tv}" ${(v.tones || {})[g] === tv || (!(v.tones || {})[g] && tv === "formal") ? "selected" : ""}>${tl}</option>`).join("")}</select>`)).join("")}
    </section>
    <section class="group"><h2>Startup and data</h2>
      ${row("Start Dictator when you sign in", "", `<label class="switch"><input type="checkbox" id="login" ${d.start_at_login ? "checked" : ""}><span class="switch-label">${d.start_at_login ? "On" : "Off"}</span></label>`)}
      ${row("Save what I dictate", "Off: dictations are pasted and not kept in Notes (only the word count, for Home). Quick notes are always saved.", check("save_history", v.save_history !== false))}
      ${row("Keep dictations for", "Older dictations are deleted from Notes. Quick notes and meetings stay.", sel("history_keep_days", [[0, "Until I delete them"], [30, "30 days"], [7, "7 days"], [1, "1 day"]], v.history_keep_days || 0))}
      ${row("Clear all dictations", "Every dictation and quick note in Notes, with their recordings. Meetings stay.", `<button class="btn" id="clearAll">Clear all</button>`)}
      ${row("Keep recordings for", "For Try again on a failed dictation.", sel("keep_audio_hours", [[1, "1 hour"], [24, "24 hours"], [72, "3 days"], [168, "7 days"]], v.keep_audio_hours))}
      ${row("Data folder", esc(d.data_dir), `<button class="btn" id="openData">Open</button>`)}
      ${row("Feedback", "Found a bug or want something? It opens a new issue on GitHub with your Dictator and Windows version filled in.", `<button class="btn" id="feedback">Send feedback</button>`)}
      ${row("Version", `Dictator ${esc(d.version)}. To get the newest: run <code>dictator.cmd update</code>, or ask your agent to update Dictator.`, "")}
    </section>`;

  const box = content.querySelector(".settings");
  box.querySelectorAll("[data-go]").forEach((b) => b.addEventListener("click", () => go(b.dataset.go)));
  wireChips(box);
  box.querySelectorAll("[data-key]").forEach((el) => el.addEventListener("change", async () => {
    const key = el.dataset.key;
    let value = el.type === "checkbox" ? el.checked : el.value;
    if (["max_seconds", "keep_audio_hours"].includes(key)) value = Number(value);
    await save(key, value, el);
    if (key === "meeting_template") renderSettings();  // "My own" shows its box
  }));
  box.querySelectorAll('input[name="theme"]').forEach((el) => el.addEventListener("change", async () => {
    state.theme = el.value; document.body.dataset.theme = el.value;
    await save("theme", el.value);
  }));
  $("#login").addEventListener("change", async (e) => save("start_at_login", e.target.checked, e.target));
  $("#clearAll").addEventListener("click", async () => {
    if (!confirm("Delete every dictation and quick note, with their recordings? Meetings stay. This cannot be undone.")) return;
    try { const r = await post("/api/delete", { all: true }); toast(`Deleted ${r.deleted}`, "ok"); } catch (e) { toast(e.message, "err"); }
  });
  $("#resetBar").addEventListener("click", async () => { await post("/api/reset_bar"); toast(themed() ? "Aladeen! Bar is home" : "Bar is home"); });
  $("#openData").addEventListener("click", () => post("/api/open_data"));
  $("#feedback").addEventListener("click", () => post("/api/feedback"));
  $("#addSnip").addEventListener("click", () => { $("#snips").insertAdjacentHTML("beforeend", snipRow("", "")); wireSnips(); $("#snips .snip-row:last-child input").focus(); });
  wireSnips();
  box.querySelectorAll("[data-unlearn]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    try { await post("/api/unlearn", { word: b.dataset.unlearn }); toast(`Undone: ${b.dataset.unlearn} won't be learned again`, "ok"); renderSettings(); }
    catch (e) { toast(e.message, "err"); b.disabled = false; }
  }));
  box.querySelectorAll("[data-tone]").forEach((el) => el.addEventListener("change", async () => {
    const tones = {};
    box.querySelectorAll("[data-tone]").forEach((s2) => { tones[s2.dataset.tone] = s2.value; });
    await save("tones", tones);
  }));
  $("#addWord").addEventListener("click", () => { $("#dict").insertAdjacentHTML("beforeend", dictRow("", "")); wireDict(); $("#dict .dict-row:last-child input").focus(); });
  wireDict();
  wireVocab(v.vocabulary || []);
  if (state.refocusVocab) { state.refocusVocab = false; $("#vocabIn")?.focus(); }
}

const vocabChips = (list) => list.length
  ? list.map((w) => `<span class="chip" data-word="${esc(w)}">${esc(w)}<button class="chip-x" data-vremove="${esc(w)}" title="Remove ${esc(w)}" aria-label="Remove ${esc(w)}">&times;</button></span>`).join("")
  : `<span class="vocab-empty">No words yet.</span>`;

function wireVocab(list) {
  const saveList = async (next, refocus) => {
    try { await post("/api/settings", { key: "vocabulary", value: next }); toast(savedWord(), "ok"); }
    catch (e) { toast(e.message, "err"); return; }
    state.refocusVocab = refocus;
    reloadSettings();
  };
  const add = () => {
    const input = $("#vocabIn");
    const w = input.value.replace(/\s+/g, " ").trim();
    if (!w) return;
    if (w.length > 40) return toast("Keep each word or phrase to 40 characters", "err");
    if (list.some((x) => x.toLowerCase() === w.toLowerCase())) { input.value = ""; return toast("Already in the list"); }
    if (list.length >= 40) return toast("Up to 40 words: a short list works best", "err");
    saveList([...list, w], true);
  };
  $("#vocabAdd").addEventListener("click", add);
  $("#vocabIn").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } });
  $("#vocab").querySelectorAll("[data-vremove]").forEach((b) => b.addEventListener("click", () => saveList(list.filter((x) => x !== b.dataset.vremove), false)));
}

function chips(key, list) {
  const items = list.map((b) => `<span class="chip" data-name="${esc(b.name)}">${esc(b.label)}<button class="chip-x" data-remove="${esc(key)}" data-name="${esc(b.name)}" title="Remove ${esc(b.label)}" aria-label="Remove ${esc(b.label)}">&times;</button></span>`).join("");
  const add = list.length < 3 ? `<button class="btn small chip-add" data-add="${esc(key)}">Add</button>` : "";
  return `<div class="chips" data-list="${esc(key)}">${items}${add}</div>`;
}

function wireChips(box) {
  box.querySelectorAll("[data-add]").forEach((b) => b.addEventListener("click", async () => {
    const key = b.dataset.add;
    b.disabled = true;
    b.textContent = "Press a key or mouse button";
    b.classList.add("listening");
    try {
      const r = await post("/api/capture", { key });
      if (r.cancelled) toast("No shortcut added");
      else toast(themed() ? `Aladeen! ${r.label} added` : `${r.label} added`, "ok");
    } catch (e) { toast(e.message, "err"); }
    reloadSettings();
  }));
  box.querySelectorAll("[data-remove]").forEach((b) => b.addEventListener("click", async () => {
    const key = b.dataset.remove;
    const list = [...box.querySelectorAll(`.chips[data-list="${key}"] .chip`)].map((c) => c.dataset.name).filter((n) => n !== b.dataset.name);
    try { await post("/api/settings", { key, value: list }); toast(savedWord(), "ok"); } catch (e) { toast(e.message, "err"); }
    reloadSettings();
  }));
}

function reloadSettings() { if (state.page === "settings") renderSettings(); }

const TONE_GROUPS = [
  ["chats", "Chats", "WhatsApp, Telegram, Signal, Discord, Messenger, also in the browser."],
  ["work", "Work chat", "Slack, Teams, Google Chat, Zoom chat."],
  ["email", "Email", "Gmail and Outlook (also in the browser), Thunderbird. A greeting and a sign-off go on their own lines."],
  ["other", "Everything else", "Documents, notes, AI chats, code."]];
const TONE_CHOICES = [["formal", "Formal"], ["casual", "Casual: no full stop at the end"], ["very_casual", "Very casual: lower-case, no full stop"]];

function snipRow(a, b) {
  return `<div class="snip-row"><input type="text" class="say" maxlength="60" value="${esc(a)}" placeholder="You say" aria-label="You say"><span class="arrow" aria-hidden="true">&rarr;</span><textarea class="write" rows="1" maxlength="4000" placeholder="Dictator puts in" aria-label="Dictator puts in">${esc(b)}</textarea><button class="icon-btn" title="Remove" aria-label="Remove">&times;</button></div>`;
}

function wireSnips() {
  document.querySelectorAll(".snip-row").forEach((r) => {
    if (r.dataset.wired) return;
    r.dataset.wired = "1";
    r.querySelectorAll("input, textarea").forEach((i) => i.addEventListener("change", saveSnips));
    r.querySelector(".icon-btn").addEventListener("click", () => { r.remove(); saveSnips(); });
    const ta = r.querySelector("textarea");
    const fit = () => { ta.style.height = "auto"; ta.style.height = `${Math.min(ta.scrollHeight + 2, 160)}px`; };
    ta.addEventListener("input", fit);
    requestAnimationFrame(fit);  // once it is on screen and has a width
  });
}

async function saveSnips() {
  const out = {};
  document.querySelectorAll(".snip-row").forEach((r) => {
    const a = r.querySelector(".say").value.trim(), b = r.querySelector(".write").value.trim();
    if (a && b) out[a] = b;
  });
  await save("snippets", out);
}

function dictRow(a, b) {
  return `<div class="dict-row"><input type="text" class="say" value="${esc(a)}" placeholder="You say" aria-label="You say"><span class="arrow" aria-hidden="true">&rarr;</span><input type="text" class="write" value="${esc(b)}" placeholder="Dictator writes" aria-label="Dictator writes"><button class="icon-btn" title="Remove" aria-label="Remove">&times;</button></div>`;
}

function wireDict() {
  document.querySelectorAll(".dict-row").forEach((r) => {
    if (r.dataset.wired) return;
    r.dataset.wired = "1";
    r.querySelectorAll("input").forEach((i) => i.addEventListener("change", saveDict));
    r.querySelector(".icon-btn").addEventListener("click", () => { r.remove(); saveDict(); });
  });
}

async function saveDict() {
  const out = {};
  document.querySelectorAll(".dict-row").forEach((r) => {
    const a = r.querySelector(".say").value.trim(), b = r.querySelector(".write").value.trim();
    if (a && b) out[a] = b;
  });
  await save("dictionary", out);
}

async function save(key, value, el) {
  try {
    const r = await post("/api/settings", { key, value });
    if (el && el.type === "checkbox") { el.checked = !!r.value; const l = el.parentElement.querySelector(".switch-label"); if (l) l.textContent = r.value ? "On" : "Off"; }
    toast(savedWord(), "ok");
  } catch (e) {
    toast(e.message, "err");
    if (el && el.type === "checkbox") { el.checked = !el.checked; const l = el.parentElement.querySelector(".switch-label"); if (l) l.textContent = el.checked ? "On" : "Off"; }
  }
}


// ------------------------------------------------------------------ Setup (the owner chooses the engine)

const OPTION_ORDER = ["groq", "cloudflare", "parakeet", "whisper-gpu"];
const OPTION_TITLE = { groq: "A. Groq: free, online", cloudflare: "B. Your own Cloudflare: free, online",
  parakeet: "C. On this PC's processor: free, offline", "whisper-gpu": "D. On this PC's graphics card: free, offline" };
const FIT_LABEL = { recommended: "Suggested for this PC", ok: "Fits", possible: "Possible: read the caution",
  not_recommended: "Not a good fit", unavailable: "Not available" };
const ENGINE_OF = { groq: (s) => s.engine === "groq", cloudflare: (s) => s.engine === "cloud",
  parakeet: (s) => s.engine === "parakeet", "whisper-gpu": (s) => s.engine === "whisper" && s.whisper_device === "cuda" };
let setupTimer = null;
const setupUi = { lang: null, gpuOk: false, account: "" };

async function renderSetup() {
  if (!content.querySelector(".setup")) {
    page("Set up how Dictator hears you",
      "Dictator checks this PC and suggests a way. Every way is free. <b>The choice is yours</b>: nothing changes until you pick one.",
      `<div class="setup"><div class="loading">Loading</div></div>`);
  }
  let st;
  try { st = await api("/api/setup"); } catch (e) { return fail(e); }
  if (state.page !== "setup") return;
  drawSetup(st);
  clearTimeout(setupTimer);
  if (st.job && st.job.status === "running") setupTimer = setTimeout(() => { if (state.page === "setup") renderSetup(); }, 1000);
}

function drawSetup(st) {
  const box = content.querySelector(".setup");
  if (setupUi.lang === null) setupUi.lang = st.language && st.language !== "en" ? "hi" : "en";
  // the page redraws every second while a step runs: keep what the person is typing and where the cursor is
  const keep = { groq: $("#groqKey") ? $("#groqKey").value : "", acct: $("#cfAcct") ? $("#cfAcct").value : null,
    focus: document.activeElement && document.activeElement.id };
  const job = st.job, running = job && job.status === "running";
  const hw = st.hw;
  const h = hw && hw.hardware;
  const gb = (n) => (n || n === 0 ? `${n} GB` : "");
  const pcRows = h ? [
    ["Processor", `${esc(h.cpu)} (${h.cores} cores, ${h.threads} threads)`],
    ["Memory", gb(h.ram_gb)],
    ...h.gpus.map((g) => ["Graphics", `${esc(g.name)}${g.vram_gb ? `, ${g.vram_gb} GB video memory` : ""}`]),
    ["Type", h.laptop ? `Laptop, ${h.on_ac === true ? "on the charger" : h.on_ac === false ? "on battery" : "charger unknown"}` : "Desktop"],
    ["Busy now", h.cpu_busy_pct == null ? "unknown" : `processor ${h.cpu_busy_pct}%${h.gpus.filter((g) => g.busy_pct != null && g.temp_c != null).map((g) => `, graphics ${Math.round(g.busy_pct)}% at ${Math.round(g.temp_c)} °C`).join("")}`],
  ].map(([k, v]) => `<div class="pc-row"><span class="pc-k">${k}</span><span class="pc-v">${v}</span></div>`).join("") : "";
  const checking = running && job.kind === "check";
  const sug = hw && hw.suggested;
  const opts = hw ? Object.fromEntries(hw.options.map((o) => [o.id, o])) : {};

  const jobBox = (kinds) => (job && kinds.includes(job.kind) ? `<div class="job ${job.status}">
      ${job.status === "running" ? `<div class="job-head"><span class="spin" aria-hidden="true"></span>Working… ${job.secs}s${job.progress ? ` · ${esc(job.progress)}` : ""}</div>` : ""}
      ${job.lines.length ? `<pre class="job-lines">${esc(job.lines.slice(-8).join("\n"))}</pre>` : ""}
      ${job.status === "failed" && job.result && job.result.error ? `<div class="job-err">${esc(job.result.error)}</div>` : ""}
      ${job.kind === "use" && job.result && job.result.ok ? `<div class="job-ok">Works. Heard: “${esc(job.result.text)}” (${esc(job.result.how)}, ${job.result.secs} s)</div>` : ""}
      ${job.kind === "use" && job.result && job.result.ok === false && job.result.text ? `<div class="job-err">The test came back as “${esc(job.result.text)}”: that looks wrong.</div>` : ""}
    </div>` : "");
  const using = (id) => ENGINE_OF[id](st) && st.setup_done;
  const useBtn = (id, enabled, label = "Use this") => using(id)
    ? `<span class="in-use">In use</span> <button class="btn small" data-use="${id}" ${running ? "disabled" : ""}>Test again</button>`
    : `<button class="btn accent" data-use="${id}" ${enabled && !running ? "" : "disabled"}>${label}</button>`;

  const actions = {
    groq: `<ol class="steps">
        <li>Sign in to Groq (free; Google, GitHub or email). <button class="btn small" data-url="https://console.groq.com/keys">Open console.groq.com</button></li>
        <li>Click <b>Create API Key</b>, name it Dictator, click <b>Copy</b>.</li>
        <li>Paste it here. It is saved only on this PC.
          <div class="key-row"><input type="password" id="groqKey" autocomplete="off" spellcheck="false" placeholder="${st.groq_key ? "Key saved. Paste a new one to replace it" : "Paste your Groq key"}" aria-label="Groq key"><button class="btn" id="saveGroq" ${running ? "disabled" : ""}>Save key</button></div></li>
      </ol>
      <div class="opt-act">${useBtn("groq", st.groq_key, "Use Groq")}${st.groq_key ? "" : `<span class="hint">Save a key first.</span>`}</div>`,
    cloudflare: `<ol class="steps">
        <li>Node.js: ${st.node ? `<span class="okmark">installed</span>` : `<button class="btn small" id="node" ${running ? "disabled" : ""}>Install Node.js</button> (Windows may ask you to allow it)`}</li>
        <li>Sign in to your Cloudflare (free) when the browser opens, and click <b>Allow</b>. Dictator then puts its small server on <b>your</b> account with its own key.
          ${st.cloud_saved && !st.cloud_ours ? `<div class="hint">A Cloudflare server that was set up another way is saved on this PC. Setup leaves it alone; you can keep using it.</div>`
            : st.cloud_saved ? `<div class="hint">Your Cloudflare server is set up on this PC.</div>` : ""}
          ${st.cloud_saved && !st.cloud_ours ? "" : `<div class="key-row"><input type="text" id="cfAcct" placeholder="Account ID (only if asked)" value="${esc(setupUi.account)}" aria-label="Cloudflare account ID"><button class="btn" id="cfGo" ${st.node && !running ? "" : "disabled"}>${st.cloud_saved ? "Set up again" : "Set up on my Cloudflare"}</button></div>`}</li>
        <li>If it says there is no workers.dev address yet: <button class="btn small" data-url="https://dash.cloudflare.com/">Open dash.cloudflare.com</button>, click Workers &amp; Pages once, accept the free name, then set up again.</li>
      </ol>
      <div class="opt-act">${useBtn("cloudflare", st.cloud_saved, "Use my Cloudflare")}</div>`,
    parakeet: `<div class="opt-act">${useBtn("parakeet", true)}<span class="hint">The first test downloads the model, about 650 MB.</span></div>`,
    "whisper-gpu": (opts["whisper-gpu"] && ["possible", "recommended"].includes(opts["whisper-gpu"].fit)) ? `
      <label class="ack"><input type="checkbox" id="gpuAck" ${setupUi.gpuOk ? "checked" : ""}> I have read the caution above.</label>
      <ol class="steps">
        <li>Graphics-card libraries (about 1.5 GB): ${st.gpu_libs ? `<span class="okmark">installed</span>` : `<button class="btn small" id="gpuLibs" ${setupUi.gpuOk && !running ? "" : "disabled"}>Install</button>`}</li>
      </ol>
      <div class="opt-act">${useBtn("whisper-gpu", st.gpu_libs && setupUi.gpuOk)}<span class="hint">The first test downloads the Whisper model, about 1.6 GB.</span></div>` : "",
  };
  const jobKinds = { groq: ["use"], cloudflare: ["node", "cloudflare", "use"], parakeet: ["use"], "whisper-gpu": ["gpu", "use"] };

  const cards = hw ? OPTION_ORDER.map((id) => {
    const o = opts[id];
    if (!o) return "";
    const isSug = sug && sug.id === id;
    const show = state.setupOpen === id;
    return `<section class="opt card ${isSug ? "sug" : ""} ${o.fit}" data-opt="${id}">
      <button class="opt-head" data-toggle="${id}" aria-expanded="${show}">
        <span class="opt-title">${esc(OPTION_TITLE[id])}</span>
        <span class="fit ${o.fit}">${FIT_LABEL[o.fit] || ""}</span>${using(id) ? `<span class="in-use">In use</span>` : ""}
      </button>
      <p class="opt-why">${esc(o.why)}</p>
      ${o.caution ? `<p class="opt-caution ${id === "whisper-gpu" ? "strong" : ""}"><b>Caution:</b> ${esc(o.caution)}</p>` : ""}
      ${show ? `<div class="opt-body">${actions[id] || ""}${state.setupJobFor === id ? jobBox(jobKinds[id]) : ""}</div>`
             : (o.fit === "unavailable" ? "" : `<button class="btn" data-toggle="${id}">Choose this</button>`)}
    </section>`;
  }).join("") : "";

  box.innerHTML = `
    <section class="card pc">
      <div class="pc-top"><h2>Your PC</h2>
        <div class="pc-ctl"><label>I will dictate in <select id="lang"><option value="en" ${setupUi.lang === "en" ? "selected" : ""}>English</option><option value="hi" ${setupUi.lang === "hi" ? "selected" : ""}>Hindi or Hinglish too</option></select></label>
        <button class="btn ${hw ? "" : "accent"}" id="check" ${running ? "disabled" : ""}>${hw ? "Check again" : "Check my PC"}</button></div></div>
      ${checking ? `<div class="job-head"><span class="spin" aria-hidden="true"></span>Checking this PC…</div>` : ""}
      ${h ? `<div class="pc-rows">${pcRows}</div><div class="pc-at">Checked ${esc(hw.at)}. Close heavy apps (games, renders) before checking for a fair reading.</div>`
          : (checking ? "" : `<p class="hint">Takes 10-30 seconds. Nothing is sent anywhere.</p>`)}
    </section>
    ${sug ? `<section class="card suggest"><div class="sug-label">Suggested for this PC</div>
      <div class="sug-name">${esc(OPTION_TITLE[sug.id])}</div><p>${esc(sug.reason)}</p>
      <p class="sug-note">This is only a suggestion. Pick any way below; you can change it later here.</p></section>` : ""}
    ${cards}
    <section class="card data-note"><h2>Your data</h2><ul>
      <li>The text of your dictations is saved only on this PC, until you delete it. No account, no tracking.</li>
      <li>Recordings are deleted automatically after 24 hours (Settings &gt; Keep recordings for).</li>
      <li>On this PC (C or D): nothing ever leaves your PC.</li>
      <li>Online (A or B): only the audio of each dictation goes to the service you picked, with its text for the clean-up, the name of the app you are typing into, and your "Words to spell right" list. Dictator stores nothing there.</li>
    </ul></section>
    ${st.setup_done ? `<div class="setup-done"><button class="btn accent" data-go="home">Done</button></div>` : ""}`;

  $("#lang").addEventListener("change", (e) => { setupUi.lang = e.target.value; });
  $("#check").addEventListener("click", async () => { try { await post("/api/setup/check", { lang: setupUi.lang }); } catch (e) { toast(e.message, "err"); } renderSetup(); });
  box.querySelectorAll("[data-toggle]").forEach((b) => b.addEventListener("click", () => { state.setupOpen = state.setupOpen === b.dataset.toggle ? null : b.dataset.toggle; drawSetup(st); }));
  box.querySelectorAll("[data-url]").forEach((b) => b.addEventListener("click", () => post("/api/setup/open_url", { url: b.dataset.url }).catch((e) => toast(e.message, "err"))));
  box.querySelectorAll("[data-go]").forEach((b) => b.addEventListener("click", () => go(b.dataset.go)));
  const step = async (path, body, forId) => {
    state.setupJobFor = forId;
    try { await post(path, body); } catch (e) { toast(e.message, "err"); }
    renderSetup();
  };
  box.querySelectorAll("[data-use]").forEach((b) => b.addEventListener("click", () => step("/api/setup/use", { name: b.dataset.use, lang: setupUi.lang }, b.dataset.use)));
  const sg = $("#saveGroq");
  if (sg) sg.addEventListener("click", async () => {
    const i = $("#groqKey");
    try { const r = await post("/api/setup/groq_key", { key: i.value }); i.value = ""; toast(r.message, "ok"); } catch (e) { toast(e.message, "err"); }
    renderSetup();
  });
  const nd = $("#node");
  if (nd) nd.addEventListener("click", () => step("/api/setup/node", {}, "cloudflare"));
  const cf = $("#cfGo");
  if (cf) cf.addEventListener("click", () => {
    setupUi.account = $("#cfAcct").value.trim();
    if (st.cloud_saved && !window.confirm("Set up your Cloudflare server again? It gets a new key, and the old key stops working on any other PC that uses it.")) return;
    step("/api/setup/cloudflare", { account: setupUi.account, replace: !!st.cloud_saved }, "cloudflare");
  });
  const gk = $("#groqKey");
  if (gk && keep.groq) gk.value = keep.groq;
  const ca = $("#cfAcct");
  if (ca && keep.acct !== null) ca.value = keep.acct;
  if (keep.focus && $(`#${keep.focus}`)) $(`#${keep.focus}`).focus();
  const ack = $("#gpuAck");
  if (ack) ack.addEventListener("change", (e) => { setupUi.gpuOk = e.target.checked; drawSetup(st); });
  const gl = $("#gpuLibs");
  if (gl) gl.addEventListener("click", () => step("/api/setup/gpu", {}, "whisper-gpu"));
}

// ------------------------------------------------------------------ live updates

function fail(e) {
  content.insertAdjacentHTML("beforeend", `<div class="empty-state">Couldn't load: ${esc(e.message)}. Is Dictator still running?</div>`);
}

// After two failed polls in a row this window is talking to a Dictator that is gone (every run has a new port and token):
// say so instead of showing stale numbers. Polls at once when the window becomes visible again.
let pollTimer, pollFails = 0, polling = false;
async function poll() {
  clearTimeout(pollTimer);
  if (polling) return;
  polling = true;
  try {
    const p = await api("/api/poll");
    pollFails = 0;
    $("#offline").hidden = true;
    const nav = $("#navStatus");
    nav.hidden = !p.paused;
    nav.textContent = p.paused ? "Dictation paused" : "";
    if (p.theme !== state.theme) { state.theme = p.theme; document.body.dataset.theme = p.theme; if (state.page === "home") renderHome(); }
    if (p.nav) { if (location.hash !== `#${p.nav}`) location.hash = p.nav; else go(p.nav); }
    const mk = p.meeting ? `${p.meeting.id}:${p.meeting.busy}` : "";
    const meetingChanged = state.meetKey !== undefined && mk !== state.meetKey;
    state.meetKey = mk;
    if (state.stamp && p.stamp !== state.stamp && ["home", "notes", "meetings"].includes(state.page) || meetingChanged && state.page === "meetings") PAGES[state.page]();
    else if (meetingChanged && state.page === "meeting") renderMeeting();
    else if (p.meeting && state.page === "meetings") { const el = $(".live-lines"); if (el) el.textContent = linesSoFar(p.meeting.lines); }
    state.stamp = p.stamp;
  } catch {
    if (++pollFails >= 2) $("#offline").hidden = false;
  } finally {
    polling = false;
    pollTimer = setTimeout(poll, 1500);
  }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });

go(location.hash.slice(1) || "home");
poll();
