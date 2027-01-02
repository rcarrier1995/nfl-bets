/* NFL Bets — suggestions and alerts only. Never signs in, never places a bet. */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, m => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m]));
const ct = n => n == null ? "—" : (n < 1 && n > 0 ? n.toFixed(1) : Math.round(n)) + "¢";
const ct1 = n => n == null ? "—" : (Math.round(n * 10) / 10).toFixed(n < 10 ? 1 : 0) + "¢";
const pct = n => n == null ? "—" : (n < 1 ? n.toFixed(2) : n < 10 ? n.toFixed(1) : Math.round(n)) + "%";
const NOREC = hint => `<div class="empty">No recommendation.${hint ? `<div class="hint">${esc(hint)}</div>` : ""}</div>`;
const S = { B: null, L: null, tab: localGet("tab") || "pregame", q: "", chip: "All", open: new Set(), comboEdits: {}, prevPrices: {} };
const REPO = SITE.repo, OWNER_TOOLS = SITE.ownerTools;   // owner's settings: site.js. ownerTools: buttons that only work for whoever runs the app

function localGet(k) { try { return localStorage.getItem("nflbets." + k); } catch (e) { return null; } }
function localSet(k, v) { try { localStorage.setItem("nflbets." + k, v); } catch (e) {} }
function bets() { try { return JSON.parse(localGet("bets") || "[]"); } catch (e) { return []; } }
// ---------- cloud save (Rick 2026-11-25): free, no sign-in. Changes go to an ntfy mailbox; the cloud loop saves
// them to data/sync/<code>.json and every device with the same code reads that back. Newest edit wins.
const SYNC_TOPIC = SITE.syncTopic, SYNC_SERVER = SITE.syncServer;
const syncCode = () => { const c = localGet("sync") || ""; return /^[A-Z0-9]{8}$/.test(c) ? c : ""; };
const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
const nowIso = () => new Date().toISOString().slice(0, 19) + "Z";
function syncSend(d) {
  const code = syncCode(); if (!code) return;
  try { fetch(`${SYNC_SERVER}/${SYNC_TOPIC}`, { method: "POST", body: JSON.stringify({ v: 1, code, ...d }) }).catch(() => {}); } catch (e) {}
}
const strip = b => { const { upd, ...r } = b; return JSON.stringify(r); };
function saveBets(b, quiet) {
  const prev = Object.fromEntries(bets().filter(x => x.id).map(x => [x.id, x]));
  for (const x of b) {
    if (!x.id) x.id = newId();
    const p = prev[x.id];
    if (!p || strip(p) !== strip(x)) { x.upd = nowIso(); if (!quiet) syncSend({ op: "put", bet: x }); }
    delete prev[x.id];
  }
  if (!quiet) for (const id of Object.keys(prev)) syncSend({ op: "del", id, upd: nowIso() });
  localSet("bets", JSON.stringify(b));
}
// read the cloud copy, merge (newest wins), and re-send anything the cloud copy is missing
async function syncPull() {
  const code = syncCode(); if (!code) return;
  let cl;
  try { cl = await fetch(`data/sync/${code}.json?t=${Date.now()}`).then(r => r.ok ? r.json() : null); } catch (e) { return; }
  S.syncAt = cl?.at || null;
  if (cl) mergeCloudPrefs(cl);
  const cb = cl?.bets || {}, del = cl?.deleted || {};
  const loc = bets(), byId = Object.fromEntries(loc.filter(x => x.id).map(x => [x.id, x]));
  let changed = false;
  const out = [];
  for (const x of loc) {
    if (x.id && del[x.id] && del[x.id] >= (x.upd || "")) { changed = true; continue; }
    const c = x.id && cb[x.id];
    if (c && (c.upd || "") > (x.upd || "")) { out.push(c); changed = true; continue; }
    if (!c || (x.upd || "") > (c.upd || "")) syncSend({ op: "put", bet: x });   // cloud missing it or older
    out.push(x);
  }
  for (const [id, c] of Object.entries(cb)) if (!byId[id]) { out.push(c); changed = true; }
  if (changed) { out.sort((a, b) => String(a.date || "").localeCompare(String(b.date || ""))); localSet("bets", JSON.stringify(out)); }
  const lq = (() => { try { return JSON.parse(localStorage.getItem("quotes") || "[]"); } catch (e) { return []; } })();
  const cq = cl?.quotes || [];
  for (const q of lq) if (!cq.some(c => c.at === String(q.at).slice(0, 20))) syncSend({ op: "quote", quote: q });
  if (changed) render();
}
window.syncOn = () => {
  const a = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  let c = ""; for (let i = 0; i < 8; i++) c += a[Math.floor(Math.random() * a.length)];
  localSet("sync", c); saveBets(bets(), true); syncPull(); render();
};
window.syncJoin = () => {
  const c = ($("#syncIn")?.value || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  if (!/^[A-Z0-9]{8}$/.test(c)) { $("#syncMsg").textContent = "The code is 8 letters and numbers."; return; }
  localSet("sync", c); saveBets(bets(), true); syncPull(); render();
};
window.syncOff = () => { localSet("sync", ""); render(); };
function syncCard() {
  const c = syncCode();
  if (!c) return `<div class="card"><h3>Save my bets online</h3>
    <div class="small">Free, no sign-in. Your bets and Robinhood combo prices show up on your phone and your iMac, and nothing is lost if the browser clears its storage.</div>
    <button class="btn pri" style="margin-top:10px;width:100%" onclick="syncOn()">Turn on</button>
    <div class="row" style="margin-top:10px;gap:8px"><input id="syncIn" placeholder="Code from other device" style="flex:1" autocapitalize="characters"><button class="btn" onclick="syncJoin()">Use code</button></div>
    <div id="syncMsg" class="small"></div></div>`;
  return `<div class="card"><h3>Save my bets online</h3>
    <div class="small">On. Your code: <b style="font-size:18px;letter-spacing:2px">${c.slice(0, 4)}-${c.slice(4)}</b></div>
    <div class="small muted">Type this code on your other device (Settings → Save my bets online → Use code). Changes show up there in about 10 minutes.${S.syncAt ? ` Last saved ${ago(S.syncAt)}.` : ""} Anyone with the code can see the bet log, so keep it to yourself.</div>
    <button class="btn" style="margin-top:10px" onclick="syncOff()">Turn off on this device</button></div>`;
}

function ago(iso) {
  if (!iso) return "";
  const m = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000));
  return m < 1 ? "just now" : m < 60 ? `${m}m ago` : m < 1440 ? `${Math.round(m / 60)}h ago` : `${Math.round(m / 1440)}d ago`;
}
function kick(iso) {
  const d = new Date(iso);
  return d.toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit", timeZone: "America/Chicago" }).replace(":00", "");
}
// ESPN lists a game with no set time at midnight Eastern (all of Week 18 until the league picks the slots)
const noTime = iso => new Date(iso).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }) === "00:00";
// Rick 2026-12-20: small day + time line at the top of every game card ("Sun, Dec 21 · 12 PM CT")
function whenTxt(iso) {
  if (!iso) return "";
  if (noTime(iso)) return "Date and time not set yet";
  const d = new Date(iso);
  const day = d.toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "America/Chicago" });
  const t = d.toLocaleString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/Chicago" }).replace(":00", "");
  return `${day} · ${t} CT`;
}
// Rick 2026-12-27: SF's A+ for next week read as its grade in today's game, so anything from next week says so, with its date
const isNext = id => (S.B?.nextWeek || []).some(g => g.id === id);
const nextTag = id => { if (!isNext(id)) return ""; const g = gameBy()[id]; return ` <span class="nwk">Next week${g.kickoff && !noTime(g.kickoff) ? ` · ${esc(whenTxt(g.kickoff).split(" · ")[0])}` : ""}</span>`; };
const whenLine = g => (g.kickoff ? `<div class="when">${isNext(g.id) ? `<span class="nwk">Next week</span> ` : ""}${esc(whenTxt(g.kickoff))}</div>` : "") + startLine(g);
// starter check (Rick 2026-12-27), on every card in every tab: yellow when something doesn't match, quiet when it does
function startLine(g) {
  if (g.state !== "pre") return "";
  const c = g.startCheck || {};
  const bad = (c.hold || []).concat(c.warn || []), w = waitInj(g);
  const t = Object.values(c.slots || {}).sort().pop();
  const at = t ? `${esc(new Date(t).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/Chicago" }))} CT` : "";
  let h = Object.values(g.rest || {}).map(r => `<div class="tiny" style="color:var(--wait);margin-bottom:4px">⚠ ${esc(r.line)}${r.headline ? ` <span class="muted">(${esc(r.headline)})</span>` : ""}</div>`).join("");
  h += bad.length ? `<div class="tiny" style="color:var(--wait);margin-bottom:4px">⚠ Starters not confirmed: ${esc(bad.join(" · "))}</div>` : "";
  if (w.length) h += `<div class="tiny muted" style="margin-bottom:4px"><i class="gin">I</i> Waiting on ${w.slice(0, 3).map(i => `${esc(i.team)} ${esc(i.pos)} ${esc(lastName(i.player))}`).join(", ")}${w.length > 3 ? ` +${w.length - 3}` : ""}${at && !bad.length ? ` · checked ${at}` : ""}</div>`;
  else if (t && !bad.length) h += `<div class="tiny muted" style="margin-bottom:4px">✓ Double checked ${at}${c.second ? " · 2 sources agree" : ""}</div>`;
  return h;
}
// "starts in 2h 10m" when a game kicks off within 12 hours
function soon(iso) {
  const m = Math.round((Date.parse(iso) - Date.now()) / 60000);
  if (!(m > 0 && m < 720)) return "";
  return m < 60 ? `In ${m}m` : m >= 180 ? `In ${Math.round(m / 60)}h` : `In ${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ""}`;
}
const byKick = (a, b) => String(a.kickoff).localeCompare(String(b.kickoff));
// kickoff has passed but the cloud check hasn't seen it yet (it runs every 6 minutes): ask ESPN from the phone meanwhile
const due = g => g.state === "pre" && Date.parse(g.kickoff) <= Date.now();
const liveOrDue = g => g.state === "in" || due(g);
const dayKey = t => new Date(t).toLocaleDateString("en-US", { timeZone: "America/Chicago" });
// today's finals; a late game that ends after midnight still counts until 12 hours after kickoff
const finToday = g => g.state === "post" && (dayKey(g.kickoff) === dayKey(Date.now()) || Date.now() - Date.parse(g.kickoff) < 12 * 3600e3);
// Rick 2026-12-27 (JAX @ DAL sat under 14 finished games at kickoff): a game that is on, starting or still to come
// today is always above the finished list. Every game lands in exactly one group.
function weekSplit(games) {
  const out = { live: [], due: [], today: [], later: [], fin: [] };
  for (const g of games) out[g.state === "in" ? "live" : g.state === "post" ? "fin" : due(g) ? "due" : dayKey(g.kickoff) === dayKey(Date.now()) ? "today" : "later"].push(g);
  return out;
}
// Rick 2026-12-27: every finished game this week in one open list, latest time slot first (no "earlier this week" fold).
// The header folds it, like every section.
function pastGames(fin) {
  if (!fin.length) return "";
  return `<h2 id="pastFin">Finished this week <span class="cnt">${fin.length}</span></h2>${hitKey()}<div class="glist">${bySlot(fin, -1).map(finalLine).join("")}</div>`;
}
const callOf = c => { const k = c.state === "in" && c.liveCall ? c.liveCall : c.call; return k === "Pass" && c.sell && c.state !== "post" && !c.priceStale && !(c.state === "in" && (c.alertsOff || c.paused)) ? "Sell" : k; };
const nextCalls = () => (S.B?.nextWeek || []).flatMap(g => [g.teams.away, g.teams.home]);
const callsBy = () => Object.fromEntries((S.B?.calls || []).concat(nextCalls()).map(c => [c.key, c]));
const gameBy = () => Object.fromEntries((S.B?.games || []).concat(S.B?.nextWeek || []).map(g => [g.id, g]));
// Rick 2026-12-13: every matchup reads "AWAY @ HOME" in all tabs
function MU(x) {
  if (!x) return "";
  const g = x.gameId != null ? gameBy()[x.gameId] : null;
  if (g?.away && g?.home) return `${g.away} @ ${g.home}`;
  if (x.label && x.label.includes("@")) return x.label;
  if (x.side === "home") return `${x.opp} @ ${x.team}`;
  if (x.side === "away") return `${x.team} @ ${x.opp}`;
  return x.opp ? `${x.team} vs ${x.opp}` : "";
}
const COLORS = () => Object.assign({}, ...(S.B?.games || []).map(g => g.colors || {}));
const LOGOS = () => Object.assign({}, ...(S.B?.games || []).map(g => g.logos || {}));
function badge(team, size = "") {
  const c = COLORS()[team] || "#334155";
  const lg = LOGOS()[team];
  // real team logo; if it can't load, the color badge with the abbreviation shows instead
  if (lg && /^https:\/\/a\.espncdn\.com\//.test(lg)) return `<span class="tb lg-wrap ${size}" style="--c:${esc(c)}"><img src="${esc(lg)}" alt="${esc(team)}" loading="lazy" onerror="this.parentNode.classList.remove('lg-wrap');this.replaceWith(document.createTextNode('${esc(team)}'))"></span>`;
  return `<span class="tb ${size}" style="--c:${esc(c)}">${esc(team)}</span>`;
}
const ICON = {
  inj: '<path d="M12 5v14M5 12h14"/>', wx: '<path d="M3 8h10a3 3 0 1 0-3-3M3 12h15a3 3 0 1 1-3 3M3 16h7"/>',
  dome: '<path d="M3 19h18M5 19a7 7 0 0 1 14 0"/>', mu: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  to: '<path d="M4 12a8 8 0 0 1 14-5l2 2M20 12a8 8 0 0 1-14 5l-2-2M20 4v5h-5M4 20v-5h5"/>',
  ch: '<path d="M12 8v4l3 2"/><circle cx="12" cy="12" r="9"/>', link: '<path d="M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1"/>',
  line: '<path d="M4 6h16M4 12h10M4 18h6"/>', search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>'
};
const ic = k => `<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICON[k] || ""}</svg>`;
// folds (2026-11-25 layout pass): every section header is a big tap-to-fold button, remembered per device
const foldOpen = (id, def = true) => { const v = localGet("fold." + id); return v == null ? def : v === "1"; };
window.openPast = () => {
  const d = document.getElementById("pastFin"); if (!d) return;
  d.closest(".fold")?.classList.remove("shut");
  window.scrollTo({ top: d.getBoundingClientRect().top + scrollY - 140, behavior: "smooth" });
};
window.jumpTo = id => { const s = document.getElementById(id); if (!s) return; s.classList.remove("shut"); s.querySelector(".foldh")?.setAttribute("aria-expanded", true); s.scrollIntoView({ behavior: "smooth" }); };
window.foldCard = (id, def) => { localSet("fold." + id, foldOpen(id, def) ? "0" : "1"); render(); };
const FCHEV = `<span class="fchev" aria-hidden="true"></span>`;
S.nextOpen = new Set();
const shutNext = () => { S.nextOpen.clear(); if (S.bld?.week === "nextWeek") S.bld = null; if (S.sbb?.week === "nextWeek") S.sbb = null; };
function foldify(root, scope) {
  root.querySelectorAll("h2").forEach(h => {
    if (h.parentNode.classList.contains("fold") || h.closest("details.research")) return;   // research lines already open one by one
    const t = h.cloneNode(true); t.querySelectorAll(".cnt").forEach(x => x.remove());
    const key = scope + ":" + (h.dataset.key || "") + t.textContent.replace(/[\d¢%·]+/g, "").replace(/\s+/g, " ").trim().slice(0, 40);
    const sec = document.createElement("section"), body = document.createElement("div"), btn = document.createElement("button");
    sec.className = "fold"; body.className = "foldb"; btn.className = "foldh"; btn.type = "button";
    let n = h.nextSibling;
    while (n && !(n.nodeType === 1 && n.tagName === "H2")) { const nx = n.nextSibling; body.appendChild(n); n = nx; }
    if (h.id) sec.id = h.id;   // keeps "jump to" links working (season record lines)
    h.parentNode.insertBefore(sec, h);
    btn.innerHTML = `<span class="ft">${h.innerHTML}</span>${FCHEV}`;
    // Rick 2026-12-27: next week's games only when he taps for them: never remembered, shut again on every tab change or visit
    const next = h.dataset.next, o = next ? S.nextOpen.has(key) : foldOpen(key, h.dataset.fold !== "closed");
    sec.classList.toggle("shut", !o); btn.setAttribute("aria-expanded", o);
    btn.onclick = () => { const now = sec.classList.toggle("shut"); btn.setAttribute("aria-expanded", !now); if (next) now ? S.nextOpen.delete(key) : S.nextOpen.add(key); else localSet("fold." + key, now ? "0" : "1"); };
    h.remove(); sec.append(btn, body);
  });
}
function toggle(id) { S.open.has(id) ? S.open.delete(id) : S.open.add(id); render(); }
window.toggle = toggle;

// ---------- small visuals ----------
// Letter grades (Rick 2026-11-23): win chance only. Buy / Wait / Pass is the price.
const GRADE_CUTS = [[85, "A+"], [75, "A"], [60, "B"], [45, "C"]], COMBO_CUTS = [[33, "A"], [15, "B"], [7, "C"]];
const GRADE_TESTED = { "A+": 92, A: 80, B: 67, C: 54, F: 32 };
const gradeOf = (p, cuts = GRADE_CUTS) => p == null ? null : (cuts.find(([lo]) => p >= lo) || [0, "F"])[1];
// the whole % shown next to a grade never rounds up past the grade's cutoff (44.9% is an F, so it shows 44%, not 45%)
const wpc = p => { const n = Math.round(p); return gradeOf(n) === gradeOf(p) ? n : Math.floor(p); };
const grd = (g, sm, ok) => g ? `<span class="grd g${g.replace("+", "p")}${sm ? " sm" : ""}" title="Grade ${g}${ok === "inj" ? ", waiting on injury news" : ok ? ", double checked" : ""}">${g}${ok === "inj" ? `<i class="gin">I</i>` : ok ? `<i class="gck">✓</i>` : ""}</span>` : "";
// Rick 2026-12-27: ✓ in the badge once an official starter check (11 AM Sunday / 1 hour before kickoff) has run and
// everything matches right now (engine/startcheck.py). A mismatch takes it off again.
// Rick 2026-12-27: only playmakers: any starting QB, a top-10 player at his position, or a starter rated 9/10+
const playmaker = i => i.starter && (i.pos === "QB" || !!i.top10 || (i.grade != null && i.pos !== "OL" && g10(i.grade) >= 9));
// Rick 2026-12-27: an italic I instead while a playmaker is still Questionable. Settled once his team's official
// inactive list is in (about 90 minutes before kickoff) or his status changes. This week's games only.
const waitInj = g => g?.state === "pre" && g.startCheck ? (g.injuries || []).filter(i => playmaker(i) && i.status === "Questionable" && !(g.inactives?.[i.team] || []).length) : [];
const dblChk = g => waitInj(g).length ? "inj" : !!(g && g.state !== "in" && g.startCheck?.ok && Object.keys(g.startCheck.slots || {}).length);
// Rick 2026-12-27: the grade at kickoff stays; during the game an arrow and the grade now follow it when it changed
function grdLive(pre, now, sm) {
  const a = gradeOf(pre ?? now), b = gradeOf(now ?? pre);
  if (a === b) return grd(a, sm);
  const up = now > pre;
  return `<span class="gmv" title="Grade ${a} at kickoff, ${b} now">${grd(a, sm)}<i class="${up ? "up" : "dn"}" aria-label="${up ? "up to" : "down to"}">${up ? "▲" : "▼"}</i>${grd(b, sm)}</span>`;
}
// a team's Predictions grade, or its Edge grade, for whatever state the game is in
const grdOf = (c, sm) => c.state === "in" ? grdLive(c.fair, c.liveFair, sm) : grd(gradeOf(c.fair), sm, dblChk(gameBy()[c.gameId]));
// same number the Edge pick's own grade uses (not the rounded %), so the row and the pick never show two grades
const edgeP = (X, t) => !X?.score ? null : X.chance == null || !X.pick ? X.score[t] ?? null : X.pick === t ? X.chance : 100 - X.chance;
const edgeGrd = (g, t, sm) => g.state === "in" ? grdLive(edgeP(g.edge, t), edgeP(g.edge?.live, t), sm) : grd(gradeOf(edgeP(g.edge, t)), sm, dblChk(g));
const keyFold = (t, inner) => `<details class="keyfold"><summary>ⓘ ${t}</summary>${inner}</details>`;
const gradeKey = () => keyFold("What the grades mean", `<div class="gkey tiny muted">🔒 Lock = the Edge and Predictions pick the same team and both grade it A or B. Its % is how often that pair of grades has won since 2018. C + B = Next best.<br>${grd("A+", 1)} 85%+ to win ${grd("A", 1)} 75–85% ${grd("B", 1)} 60–75% ${grd("C", 1)} 45–60% ${grd("F", 1)} under 45% · Buy / Wait / Pass = the price<br>🏠 indoors · 🌤️ outdoors (with temp) · 💨 windy (15+ mph or gusts 25+) · 🌧️ rain · ❄️ snow<br>🔥 won 3+ in a row · 🥶 lost 3+ in a row · 🤕 injury · 🏆 playoff stakes · ⚠️ avoid<br>${grd("B", 1, 1)} ✓ = starters and injuries double checked before kickoff · ${grd("B", 1, "inj")} <i class="gin">I</i> = waiting on news about an injured playmaker · live: ${grdLive(70, 80, 1)} = grade at kickoff, then the grade now</div>`);
const comboKey = () => keyFold("What combo grades mean", `<div class="gkey tiny muted">Combo grade: ${grd("A", 1)} hits 1 in 3 or better ${grd("B", 1)} 1 in 7 ${grd("C", 1)} 1 in 14 ${grd("F", 1)} rarer</div>`);
function meter(conf, p) {
  const g = gradeOf(p ?? conf?.win ?? conf?.score);
  return `${grd(g)}<span class="small">Win chance</span>`;
}
function priceBar(price, fair, lo, hi, start) {
  if (price == null && fair == null) return "";
  const rng = lo != null && hi != null && hi > lo;
  let h = `<div class="pbar${rng ? " hasrng" : ""}${start != null ? " hasst" : ""}">`;
  if (start != null) h += `<div class="st" style="left:calc(${start}% - 5px)" title="Price at kickoff"></div><span class="stl" style="left:${Math.min(90, Math.max(10, start))}%">start ${Math.round(start)}¢</span>`;
  if (rng) {
    const cl = x => Math.min(92, Math.max(8, x));
    h += `<div class="rng" style="left:${lo}%;width:${hi - lo}%" title="Today's low to high"></div>` + (hi - lo < 16
      ? `<span class="rb" style="left:${cl((lo + hi) / 2)}%">today ${Math.round(lo)}–${Math.round(hi)}¢</span>`
      : `<span class="rb" style="left:${cl(lo)}%">low ${Math.round(lo)}¢</span><span class="rb" style="left:${cl(hi)}%">high ${Math.round(hi)}¢</span>`);
  }
  if (price != null && fair != null) {
    const lo = Math.min(price, fair), hi = Math.max(price, fair);
    h += `<div class="gap ${fair < price ? "neg" : ""}" style="left:${lo}%;width:${hi - lo}%"></div>`;
  }
  if (price != null) h += `<div class="mk" style="left:calc(${price}% - 1px)" title="Price"></div>`;
  if (fair != null) h += `<div class="mk f" style="left:calc(${fair}% - 1px)" title="Fair"></div>`;
  return h + `</div><div class="pkey">${price != null ? `<span><i></i>price ${ct(price)}</span>` : ""}${fair != null ? `<span><i class="f"></i>our fair price ${ct1(fair)}</span>` : ""}</div>`;
}
function move(c) {
  const p = c.price, pp = c.prevPrice;
  if (p == null) return "";
  let a = "";
  const fresh = c.priceChangedAt && Date.now() - Date.parse(c.priceChangedAt) < 10 * 60000 ? " flash" : "";
  if (pp != null && pp !== p) a = p < pp ? `<span class="mv-down${fresh}">▼ ${ct(pp - p)}</span>` : `<span class="mv-up${fresh}">▲ ${ct(p - pp)}</span>`;
  return `<span style="white-space:nowrap">${a} <span class="tiny muted">${ago(S.B.generatedAt)}</span></span>`;
}
function bestLine(c) {
  if (!c.bestTime || /^Only at/.test(c.bestTime)) return "";  // the verdict already says the buy-at price
  const now = c.bestTime.startsWith("Now");
  return `<div class="best ${now ? "now" : ""}"><span>⏱ Best time</span><b>${esc(c.bestTime)}</b></div>`;
}
// one plain verdict line, first on every card: what to do and the single main reason
function verdict(c) {
  const live = c.state === "in";
  const call = callOf(c);
  const fair = live ? c.liveFair : c.fair;
  const edge = live ? c.liveEdge : c.edge;
  const buyAt = live ? c.liveBuyAt : c.buyAt;
  const lines = c.liveLines || [];
  let t;
  if (c.priceStale) t = "Don't buy: prices are delayed right now";
  else if (c.restHold && c.state === "pre") t = "No Buy: this team has the #1 seed and may rest its starters";
  else if (c.dataHold && c.state !== "post") t = "On hold: data looks off right now — check Robinhood";
  else if (live && c.alertsOff) t = "Too late: under 5 minutes left";
  else if (call === "Value") t = `Buy now: ${ct(edge)} below fair after fees`;
  else if (call === "Wait" && c.lineCheck && !live) t = c.lineCheck.buyUnder ? `Check the line: buy under ${ct(c.lineCheck.buyUnder)} — the sportsbook line may be behind the news` : "Check the line: the sportsbook line may be behind the news";
  else if (call === "Wait") t = `Wait: buy only at ${ct(buyAt)} or less — you'll get an alert`;
  else if (call === "Sell") t = `Sell if you own it: ${ct(c.sell.bid)} now is ${ct(c.sell.edge)} above fair after fees`;
  else if (live && lines.some(l => l.kind === "to")) t = `Don't buy the drop: ${c.team} has ${lines.find(l => l.kind === "to").text.split(" ")[0]} turnovers`;
  else if (live && lines.some(l => l.kind === "pause")) t = "Don't buy: " + lines.find(l => l.kind === "pause").text.replace(/^⏸\s*/, "").replace(/ — .*/, "");
  else if (c.price == null) t = "No price yet";
  else if (fair == null) t = "Don't buy: no fair price yet";
  else if (c.price > fair) t = `Don't buy: price is ${ct(c.price - fair)} above fair`;
  else if (fair - c.price < 1) t = "Don't buy: price is about fair";
  else t = `Don't buy: only ${ct(fair - c.price)} below fair — too small after fees`;
  return `<div class="verdict v-${call}">${esc(t)}</div>`;
}
// signals that don't change the call right now stay behind one tap
function moreInfo(c, lines, grades = true) {
  const g = gameBy()[c.gameId];
  const hasGrades = grades && (g?.grades?.[c.team] || []).length;
  if (!lines.length && !hasGrades && grades) return "";
  const id = "mi:" + c.key;
  let h = `<div class="line u muted" onclick="toggle('${esc(id)}')">More info${lines.length ? ` (${lines.length})` : ""}</div>`;
  if (S.open.has(id)) h += liveInjLines({ ...c, liveLines: lines }) + (grades ? (hasGrades ? teamChips(g, c.team) : "") : teamInfo(c) + winLose(c));
  return h;
}
function fairPay(c, fair, buy, call) {
  const pay = call === "Sell" || buy == null ? "" : ` · <b>+${ct(100 - buy)}</b> if it wins${call === "Wait" ? ` at ${ct(buy)}` : ""}`;
  return `Fair ${ct1(fair)}${pay}`;
}

// close games (fair 40-60¢): only the levers that matter, only the ones that apply
function closeTag(c) {
  const live = c.state === "in";
  const fair = live ? c.liveFair : c.fair;
  if (fair == null || fair < 40 || fair > 60 || c.state === "post") return "";
  const fee = c.fee ?? 2, g = gameBy()[c.gameId] || {};
  const L = [];
  const buy = Math.floor(fair - 15 - fee), wait = Math.floor(fair - 8 - fee);
  if (buy > 0) L.push(`Buy only at ${buy}¢ or less${wait > buy ? ` (Wait zone ${buy + 1}–${wait}¢)` : ""}`);
  if (c.lag && !live) L.push("Slow price: Kalshi hasn't caught up with the line yet");
  const q = (g.injuries || []).filter(i => i.team === c.team && i.starter && i.status === "Questionable");
  if (q.length) L.push(`Injury watch: ${q.slice(0, 3).map(i => `${i.pos} ${lastName(i.player)}`).join(", ")} questionable — could tip it`);
  if (live && c.liveBuyAt) L.push(`Live dip target: ${c.liveBuyAt}¢`);
  const sharp = /Consensus/.test(g.book || "");
  L.push(sharp ? `Line: ${g.book}` : `Line: one sportsbook${g.book ? ` (${g.book})` : ""} — multi-book line is off`);
  return `<div class="note"><b>Close game</b><br>${L.map(esc).join("<br>")}</div>`;
}

// ---------- "I bought this" (idea 7): folded away, can be hidden in Setup (Rick 2026-11-25) ----------
const showBought = () => localGet("bought") !== "off";
// Rick 2026-12-29: one tap saves it, price filled in. The button then shows what was saved; tap it to change the price or contracts.
const betKey = b => (b.legs?.length ? b.legs : [b]).map(l => `${l.gameId}|${l.team}|${l.pts || 0}`).sort().join(",");
const openBet = spec => { const k = betKey(spec); return bets().findLast(b => b.result === "open" && (b.gameId || b.legs?.length) && betKey(b) === k); };
function boughtBox(spec, label = "I bought this") {
  if (!showBought() || spec.price == null) return "";
  const have = openBet(spec);
  if (have) return `<button type="button" class="btn got on" onclick="event.stopPropagation();betEdit('${esc(have.id)}')">✓ ${label === "I bought this" ? "Saved" : esc(spec.team)} ${qtyT(have.qty)} × ${ct1(have.price)}<i>Change</i></button>`;
  const id = "bb" + (S.buyN = (S.buyN || 0) + 1);
  S.buy[id] = spec;
  return `<button type="button" class="btn got" onclick="event.stopPropagation();bought('${id}')">${esc(label)} <b>${ct1(spec.price)}</b></button>`;
}
const qtyT = q => { const n = Number(q || 1); return Number.isInteger(n) ? String(n) : n.toFixed(2); };
window.bought = id => {
  const sp = S.buy[id]; if (!sp) return;
  const price = Math.round(sp.price * 10) / 10;
  // a combo starts at about $5 worth, a single at the number of contracts bought last time
  const qty = sp.kind === "combo" ? Math.max(1, Math.floor(500 / Math.max(price, 0.1))) : Number(localGet("lastQty")) || 1;
  const all = bets();
  all.push({ kind: sp.kind, team: sp.team, game: sp.game, gameId: sp.gameId, legs: sp.legs, grade: sp.grade, call: sp.call,
    price, qty, date: today(), result: "open", week: betWeek(sp.legs?.[0]?.gameId || sp.gameId), season: S.B.season });
  saveBets(all); render();
};
const today = (d = new Date()) => new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10);
const betWeek = gid => Number(/-w(\d+)\|/.exec(gameBy()[gid]?.key || "")?.[1]) || S.B.week;
// both teams of an opened game, so either side is one tap away
function buyRow(g) {
  if (!showBought() || g.state === "post") return "";
  const one = t => { const c = [g.teams.away, g.teams.home].find(x => x.team === t); if (!c) return "";
    const f = c.state === "in" ? c.liveFair ?? c.fair : c.fair;
    return boughtBox({ kind: "single", team: t, game: MU(c), gameId: g.id, grade: gradeOf(f), call: LBL(callOf(c)), price: c.price }, t); };
  const b = [g.away, g.home].sort((a, z) => (z === g.edge?.pick) - (a === g.edge?.pick)).map(one).join("");
  return b ? `<div class="buyrow"><span>I bought</span>${b}</div>` : "";
}
// final scores: this week's games, then every graded game of the season, so a bet still settles when the app wasn't opened that week
function finals() {
  const F = {};
  for (const r of Array.isArray(S.L?.graded) ? S.L.graded : []) {
    const m = /^(\w+) (\d+) — (\w+) (\d+)$/.exec(r.final || "");
    if (m) F[String(r.key).split("|").pop()] = { away: m[1], home: m[3], state: "post", score: { away: +m[2], home: +m[4] } };
  }
  return Object.assign(F, gameBy());
}
// open bets settle themselves once their games are final (you can still set it by hand)
function settleBets() {
  const all = bets();
  if (!all.some(b => b.result === "open")) return;
  const G = finals();
  let changed = false;
  for (const b of all) {
    if (b.result !== "open") continue;
    let r = null;
    if (b.legs?.length) {
      const rs = b.legs.map(l => legResult(G, l.gameId, l.team, l.pts));
      r = rs.includes("loss") ? "loss" : rs.every(x => x === "win") ? "win" : null;
    } else if (b.gameId) r = legResult(G, b.gameId, b.team);
    if (r) { b.result = r; b.auto = true; changed = true; }
  }
  if (changed) saveBets(all);
}
// Rick 2026-11-26 (idea 3): a combo down to its last game. Buying the other team's contracts (same count as the
// combo's) pays the same either way; the card shows that sure amount next to letting it ride.
function legResult(G, gid, team, pts = 0) {
  const g = G[gid];
  if (!g || g.state !== "post" || g.score?.away == null || g.score?.home == null) return null;
  const a = g.score.away, h = g.score.home;
  if (pts) return (g.home === team ? h - a : a - h) + pts > 0 ? "win" : "loss";
  return a === h ? "tie" : (a > h ? g.away : g.home) === team ? "win" : "loss";
}
// ---------- my bets, live (Rick 2027-01-01): "who has won or lost and who is winning or losing and scores etc on my
// tickets in small print", "tell me if a ticket lost, still has a chance, going to win, going to lose", "each game status too"
function legNow(G, l) {
  const g = G[l.gameId], pts = l.pts || 0, done = legResult(G, l.gameId, l.team, pts);
  const c = [g?.teams?.away, g?.teams?.home].find(x => x?.team === l.team), f = pts ? l.est : c?.fair, was = f == null ? null : f / 100;
  if (done) return { k: done, g, was, p: done === "win" ? 1 : 0 };
  if (!g) return { k: "none", was, p: null };
  if (g.state !== "in") return { k: "pre", g, was, p: was };
  const m = (g.score.home - g.score.away) * (g.home === l.team ? 1 : -1) + pts;
  return { k: m > 0 ? "up" : m < 0 ? "down" : "even", g, was, p: pts || S.stale || c?.liveFair == null ? null : c.liveFair / 100 };
}
const betLegs = b => b.legs?.length ? b.legs : b.gameId ? [{ gameId: b.gameId, team: b.team }] : [];
// one plain answer for the whole ticket. The % is every team's chance multiplied: ESPN's live win % once a game is on,
// the app's own before it. Any team without a number means no % at all, never a guess.
function betNow(b, G = finals()) {
  const legs = betLegs(b).map(l => ({ l, ...legNow(G, l) })), has = k => legs.some(x => x.k === k);
  const p = legs.length && legs.every(x => x.p != null) ? legs.reduce((a, x) => a * x.p, 1) * 100 : null;
  // where it stood before kickoff, next to where it is now (Rick 2027-01-01: "show the new odds ... as teams win and progress")
  const was = b.was ?? (legs.length && legs.every(x => x.was != null) ? legs.reduce((a, x) => a * x.was, 1) * 100 : null);
  const on = legs.some(x => x.k !== "pre" && x.k !== "none"), out = (k, t, c) => ({ k, t, c, on, was, p: k === "open" ? p : null, legs });
  if (b.result === "win") return out("win", "Won", "ok");
  if (b.result === "loss") return out("loss", "Lost", "bad");
  if (b.result === "tie" || has("tie")) return out("tie", "Tie", "muted");
  if (!legs.length) return out("open", "Open", "muted");
  if (has("loss")) return out("loss", "Lost", "bad");
  if (legs.every(x => x.k === "win")) return out("win", "Won", "ok");
  if (!on) return out("open", "Not started", "muted");
  if (p != null && Math.round(p) >= 70) return out("open", "Likely to win", "ok");
  if (p != null && Math.round(p) < 20) return has("down") ? out("open", "Likely to lose", "bad") : out("open", "Long shot", "");
  return out("open", "Still has a chance", "");
}
const pctNow = n => n.p == null ? "" : n.p < 1 ? "under 1%" : n.p > 99 ? "over 99%" : Math.round(n.p) + "%";
const LEGW = { win: ["Won", "ok"], loss: ["Lost", "bad"], tie: ["Tied", "muted"], up: ["Winning", "ok"], down: ["Losing", "bad"], even: ["Tied", ""], pre: ["", "muted"], none: ["", "muted"] };
// "Chance now 46% ▲ from 34%": only once a game is on, and only when every number is known
function oddsNow(n) {
  if (n.k !== "open" || !n.on || n.p == null) return "";
  const d = n.was == null ? 0 : Math.round(n.p) - Math.round(n.was), w = n.was == null ? "" : pctNow({ p: n.was });
  return `<div class="tko">Chance now <b class="${d > 0 ? "ok" : d < 0 ? "bad" : ""}">${pctNow(n)}</b>${w ? `<span>${d > 0 ? "▲ up from" : d < 0 ? "▼ down from" : "same as"} ${w} before kickoff</span>` : ""}</div>`;
}
const legSum = n => { const ct = k => n.legs.filter(x => k.includes(x.k)).length;
  return [[["win"], "won"], [["loss"], "lost"], [["up"], "winning"], [["down"], "losing"], [["even", "tie"], "tied"], [["pre", "none"], "to play"]].map(([k, w]) => ct(k) ? `${ct(k)} ${w}` : "").filter(Boolean).join(" · "); };
function legRow(x) {
  const g = x.g, [w, c] = LEGW[x.k];
  const info = !g ? "No score yet" : x.k === "pre" ? (due(g) ? "Kicking off" : kick(g.kickoff)) : g.state === "in" ? clkTxt(g) : "Final";
  const mu = !g ? "" : x.k === "pre" ? `${g.away} @ ${g.home}` : `${g.away} ${g.score.away} @ ${g.home} ${g.score.home}`;
  return `<div class="tkl${g?.state === "in" ? " on" : ""}">${badge(x.l.team, "sm")}<b>${esc(legName(x.l))}</b><span class="tkw ${c}">${w}</span><span class="tks">${esc(mu)}<i>${esc(info)}</i></span></div>`;
}
// one ticket, the same on saved bets, built parlays and the ready-made combos
const ticketBox = ({ n, name, end = "", sub, right = "", click, body }) => `<button type="button" class="tkt k-${n.k}" onclick="${click}"><div class="tkh"><b>${name}</b><span class="tkr ${n.c}">${n.t}${n.k === "open" && !n.on && n.p != null ? ` · ${pctNow(n)}` : ""}${end}</span></div>
    <div class="tkm"><span>${sub}</span><span>${right}</span></div>${oddsNow(n)}${body}</button>`;
function ticket(b, n) {
  const many = n.legs.length > 1, l = n.legs[0]?.l;
  return ticketBox({ n, click: `betEdit('${esc(b.id)}')`, name: many ? `${n.legs.length}-team combo` : l ? `${esc(legName(l))} to ${l.pts ? "cover" : "win"}` : esc(b.team),
    end: n.k === "open" ? "" : ` ${money(betStats([b]).pnl)}`, sub: many ? legSum(n) : l ? "" : "Season bet", right: n.k === "open" ? `pays ${usd(Number(b.qty || 1))}` : "", body: n.legs.map(legRow).join("") });
}
// a suggested or built combo once its games are on: teams in one line, tap for every game's score
function comboTicket(legs, id, was) {
  const n = betNow({ result: "open", legs, was }), o = S.open.has(id);
  return ticketBox({ n, click: `toggle('${esc(id)}')`, name: `${legs.length} teams`, sub: legSum(n), right: `<span class="tkx">${o ? "Hide scores" : "Scores"}</span>`,
    body: o ? n.legs.map(legRow).join("") : `<div class="tkc">${n.legs.map(x => `<span class="${LEGW[x.k][1]}">${esc(legName(x.l))}</span>`).join("")}</div>` });
}
// the app's combos that have kicked off (board.playing): they leave the lists below, which only use games still to come
const PLAYK = [["top", "Strongest"], ["mix", "Spread out"], ["cheap", "Under 10¢"], ["value", "Value"], ["midTier", "Mid-tier"]];
window.setPlay = k => { S.playk = k; render(); };
function playingNow() {
  const P = S.B.playing || [], ks = PLAYK.filter(([k]) => P.some(c => c.kind === k));
  if (!ks.length) return "";
  const on = ks.some(([k]) => k === S.playk) ? S.playk : ks[0][0], cs = P.filter(c => c.kind === on);
  return `<div id="playNow"><div class="tkt0"><b>Combos in play</b><span class="small muted">Week ${esc(S.B.week)}</span></div>
    <div class="gtabs tkg" role="group" aria-label="Combos in play">${ks.map(([k, t]) => `<button class="${k === on ? "on" : ""}" aria-pressed="${k === on}" onclick="setPlay('${k}')">${t}</button>`).join("")}</div>
    ${cs.map((c, i) => comboTicket(c.legs, `play:${on}:${i}`, c.hit)).join("")}</div>`;
}
// this week's tickets and anything still open: live ones first, then open, then settled
function myBets() {
  const all = bets(), G = finals();
  const L = all.filter(b => b.result === "open" || (String(b.week) === String(S.B.week) && (!b.season || b.season === S.B.season))).map(b => ({ b, n: betNow(b, G) }));
  const rank = ({ n }) => n.k !== "open" ? 3 : n.legs.some(x => x.g?.state === "in") ? 0 : n.legs.length ? 1 : 2;
  L.sort((x, y) => rank(x) - rank(y));
  if (!all.length) return `<div id="myBets"></div>`;
  return `<div id="myBets"><div class="tkt0"><b>My bets</b><button type="button" class="k-lnk" onclick="allBets()">All bets</button></div>${L.length ? L.map(x => ticket(x.b, x.n)).join("") + `<div class="tiny muted tkf">% = the chance the whole ticket wins.</div>` : `<div class="line muted small">No bets this week.</div>`}</div>`;
}
function lockIns() {
  const G = gameBy(), out = [];
  for (const b of bets()) {
    if (b.result !== "open" || b.kind !== "combo" || !(b.legs?.length >= 2) || b.legs.some(l => l.pts)) continue;   // with points the other team's contract is not a sure hedge
    const rs = b.legs.map(l => legResult(G, l.gameId, l.team));
    const left = b.legs.filter((l, i) => rs[i] == null);
    if (left.length !== 1 || rs.some(r => r === "loss" || r === "tie")) continue;
    const l = left[0], g = G[l.gameId];
    if (!g || g.state === "post") continue;
    const me = (S.B.calls || []).find(c => c.gameId === l.gameId && c.team === l.team);
    const op = (S.B.calls || []).find(c => c.gameId === l.gameId && c.team !== l.team);
    if (!op || op.price == null || op.priceStale || op.dataHold) continue;
    const q = Math.max(1, Math.round(Number(b.qty) || 1));
    const fair = me ? (me.state === "in" ? me.liveFair : me.fair) : null;
    out.push({ b, l, opp: op.team, p: op.price, q, fair, live: g.state === "in" });
  }
  return out;
}
function lockCards() {
  return lockIns().map(x => {
    const fee = 2, cost = x.q * (x.p + fee) / 100, sure = x.q * (100 - x.p - fee) / 100, ride = x.q;
    const h = Math.floor(x.q / 2), hc = h * (x.p + fee) / 100;
    const ev = x.fair != null ? ride * x.fair / 100 : null;
    const vs = ev == null ? "" : sure >= ev ? "Locking in also beats riding on average." : `Riding is worth about ${usd(ev - sure)} more on average; lock in if you'd rather have a sure thing.`;
    return `<div class="card"><div class="row"><b>Your combo needs only ${esc(x.l.team)}</b><span class="sp"></span><span class="small muted">${x.live ? "live" : "not started"}</span></div>
      <div class="small" style="margin-top:6px"><b>Lock it in:</b> buy ${x.q} × ${esc(x.opp)} at ${ct(x.p)} (about ${usd(cost)}) → you get <b>${usd(sure)}</b> back whoever wins.</div>
      <div class="small" style="margin-top:4px"><b>Let it ride:</b> ${usd(ride)} if ${esc(x.l.team)} wins${x.fair != null ? ` (${Math.round(x.fair)}% chance)` : ""}, $0 if not.</div>
      ${h >= 1 ? `<div class="tiny muted" style="margin-top:4px">In between: buy ${h} × ${esc(x.opp)} (about ${usd(hc)}) → ${usd(ride - hc)} if ${esc(x.l.team)} wins, ${usd(h - hc)} if not.</div>` : ""}
      ${vs ? `<div class="tiny muted" style="margin-top:4px">${vs} Check ${esc(x.opp)}'s price in Robinhood first.</div>` : ""}</div>`;
  }).join("");
}
// Rick 2026-11-26 (idea 4): what a $5 bonus bet brings back on average. Robinhood contracts pay $1 each, so
// $5 buys 5 / (cost + 2¢ fee) contracts and brings back about $5 × chance ÷ (cost + 2¢).
const bonusKeep = (hit, cost) => cost > 0 ? 5 * hit / (cost + 2) : 0;
const bonusLine = (hit, cost) => cost > 0 && cost <= 10 ? `<div class="tiny" style="margin-top:4px">$5 bonus bet: brings back about <b>${usd(bonusKeep(hit, cost))}</b> on average</div>` : "";
// Sports Book bonus bets keep only the winnings: $5 × chance × (decimal odds − 1)
const sbBonusKeep = p => 5 * (p.hit / 100) * (p.dec - 1);
function bestBonus(list, keep, label) {
  if (!list.length) return "";
  let bi = 0;
  list.forEach((c, i) => { if (keep(c) > keep(list[bi])) bi = i; });
  return `<div class="quiet small">Best for a $5 bonus bet: <b>#${bi + 1}</b> (${esc(label(list[bi]))}) brings back about <b>${usd(keep(list[bi]))}</b> on average.</div>`;
}
// your real record by grade (bets saved with a grade)
function gradeRecord(all) {
  const done = all.filter(b => b.result !== "open" && b.grade);
  if (!done.length) return "";
  const keys = ["A+", "A", "B", "C", "F"].filter(k => done.some(b => b.kind !== "combo" && b.grade === k));
  const row = (lab, list) => { const st = betStats(list); return `<span class="rec">${lab} <b>${st.w}–${st.l}</b> <span class="${st.pnl >= 0 ? "ok" : "bad"}">${money(st.pnl)}</span></span>`; };
  const combos = done.filter(b => b.kind === "combo");
  return `<div class="card"><div class="small" style="margin-bottom:6px"><b>Your record by grade</b></div><div class="recs">${keys.map(k => row(grd(k, 1), done.filter(b => b.kind !== "combo" && b.grade === k))).join("")}${combos.length ? row("Combos", combos) : ""}</div></div>`;
}

// ---------- bet card ----------
// Best bets cards start short (Rick 2026-12-27) so the games aren't pushed down the page
function shortCard(c, label) {
  const id = "sc:" + c.key, more = S.open.has(id);
  return [more, `<button type="button" class="showmore" onclick="toggle('${esc(id)}')">${more ? "Show less" : label}</button>`];
}
function betCard(c, opts = {}) {
  const call = callOf(c);
  const live = c.state === "in";
  const fair = live ? c.liveFair : c.fair;
  const buyAt = live ? c.liveBuyAt : c.buyAt;
  const id = "c:" + c.key;
  const buy = call === "Wait" ? buyAt : c.price;
  const tags = [];
  if (c.lag && !live) tags.push(`<span class="tag lag">slow price</span>`);
  if (c.price != null && c.price <= 10) tags.push(`<span class="tag look">longshot — cheap contracts lose most</span>`);
  const open = S.open.has(id), [more, moreBtn] = shortCard(c, "Price check, alert and why");
  return `<div class="card bg-${call}" data-card="${esc(c.key)}">
    <div class="row">${badge(c.team)}<div style="min-width:0"><b>${esc(c.name || c.team)}</b>${recOf(gameBy()[c.gameId], c.team) ? ` <span class="rec">${esc(recOf(gameBy()[c.gameId], c.team))}</span>` : ""}${opts.vs ? `<div class="tiny muted">${esc(MU(c))}</div>` : ""}</div><span class="sp"></span>${grdOf(c)}<span class="pill c-${call}">${call === "Wait" ? "Wait for a dip" : LBL(call)}</span></div>
    ${verdict(c)}
    <div class="row" style="margin-top:12px"><span class="hero">${ct(c.price)}</span><span class="sp"></span><span class="small">${move(c)}</span></div>
    <div class="sub">${fairPay(c, fair, buy, call)}</div>
    ${opts.vs && !more ? thinLine(c) + bookLine(c) + moreBtn : `${priceBar(c.price, fair, c.dayLo, c.dayHi)}
    ${priceTools(c, fair)}
    ${fair != null ? `<div class="small muted" style="margin-top:6px">Win chance ${wpc(fair)}% · grade ${gradeOf(fair)} picks won ${GRADE_TESTED[gradeOf(fair)]}% in testing</div>` : ""}
    ${tags.join("")}
    ${wherePlace(c)}${gapLine(c)}${thinLine(c)}${feedLines(c)}
    ${closeTag(c)}
    ${call !== "Pass" && call !== "Sell" ? bestLine(c) : ""}
    ${c.state !== "post" && opts.vs ? boughtBox({ kind: "single", team: c.team, game: MU(c), gameId: c.gameId, grade: gradeOf(fair), call: LBL(call), price: c.price }) : ""}
    <div class="why u" onclick="toggle('${esc(id)}')">Details</div>
    ${open ? cardMore(c) : ""}${opts.vs ? moreBtn : ""}`}
  </div>`;
}
// sportsbooks vs Robinhood (idea 9): only with the Odds API key on, only when the gap is 3¢+
function gapLine(c) {
  if (c.state !== "pre" || c.bookGap == null || Math.abs(c.bookGap) < 3) return "";
  const g = Math.round(c.bookGap);
  return `<div class="info">Sportsbooks give ${esc(c.team)} ${Math.round(c.bookP)}% · Robinhood ${ct(c.price)} → <b>${g > 0 ? `${g}¢ cheaper than the books` : `${-g}¢ dearer than the books`}</b></div>`;
}
// few trades or a wide buy/sell gap (idea 10): shown only when it applies
const thinLine = c => c.thin ? `<div class="info warn">${esc(c.thin)}</div>` : "";
// extra free feeds (2026-11-25), info only, each shown only when it matters
function practiceKey(c) {   // a QB on the report, or a starter who missed the last practice
  return (c.practice || []).filter(p => p.qb || p.dnp).slice(0, 2);
}
// Refresh button for the limited odds feeds: opens GitHub's Run page (keys never reach this site);
// the server skips the pull if one ran in the last 30 min, so taps can't burn the monthly quota.
const ODDS_RUN = `https://github.com/${REPO}/actions/workflows/refresh-odds.yml`;
function oddsBtn() { return !OWNER_TOOLS ? "" : `<a class="btn" href="${ODDS_RUN}" target="_blank" rel="noopener">↻ Update sportsbook odds</a>`; }
function oddsNote() {
  const o = S.B.odds;
  if (!o?.enabled || !o.fetchedAt || (Date.now() - Date.parse(o.fetchedAt)) < 3 * 3600e3) return "";
  return `<div class="tiny muted" style="margin:-4px 0 8px">Sportsbook odds checked ${esc(ago(o.fetchedAt))}${OWNER_TOOLS ? ` · <a href="${ODDS_RUN}" target="_blank" rel="noopener">Update now</a> (opens GitHub → Run workflow → Run)` : ""}</div>`;
}
function feedLines(c) {
  if (c.state === "post") return "";
  let h = "";
  if (c.liveBookLine && c.state === "in") h += `<div class="info">${esc(c.liveBookLine)}</div>`;
  if (c.polyLine) h += `<div class="info">${esc(c.polyLine)}</div>`;
  if (c.moneyLine) h += `<div class="info">${esc(c.moneyLine)}</div>`;
  const n = (c.news || [])[0];
  if (n && c.state === "pre") h += `<div class="info">📰 ${esc(ago(n.at))}: ${esc(n.headline)}</div>`;
  const p = c.state === "pre" ? practiceKey(c) : [];
  if (p.length) h += `<div class="info warn">Practice: ${p.map(x => `${esc(x.pos)} ${esc(x.player)} ${esc(x.line)}`).join(" · ")}</div>`;
  return h;
}
// Details: the second opinions and the full practice list; a feed that failed shows "unavailable"
function feedInfo(c) {
  const fpi = c.fpi != null ? `ESPN FPI ${Math.round(c.fpi)}%${c.fpiNote ? ` <span class="muted">(${esc(c.fpiNote)})</span>` : ""}` : `ESPN FPI <span class="muted">unavailable</span>`;
  const poly = c.poly ? `Polymarket ${ct(c.poly.ask)}` : `Polymarket <span class="muted">unavailable</span>`;
  const bk = Object.entries(c.books || {}).map(([b, v]) => `${esc(b)} ${Math.round(v)}%`).join(" · ");
  let h = `<div class="small" style="margin:4px 0"><b>Second opinions:</b> ${fpi} · ${poly}${bk ? ` · ${bk}` : ""} <span class="muted">· info only</span></div>`;
  if (c.practice == null) h += `<div class="small muted" style="margin:4px 0">Practice report unavailable</div>`;
  else if (c.practice.length) h += `<div class="small" style="margin:4px 0"><b>Practice (starters):</b><br>${c.practice.map(p => `${esc(p.pos)} ${esc(p.player)} — ${esc(p.line)}${p.injury ? ` <span class="muted">(${esc(p.injury)})</span>` : ""}`).join("<br>")}</div>`;
  if ((c.news || []).length) h += `<div class="small" style="margin:4px 0"><b>News:</b><br>${c.news.map(n => `${esc(ago(n.at))}: ${esc(n.headline)}`).join("<br>")}</div>`;
  return h;
}
// this team's own info only: its injuries, its side of the matchup, its grades
function teamInfo(c) {
  const g = gameBy()[c.gameId];
  if (!g) return "";
  const t = c.team, o = c.opp, mu = g.matchup?.[t], mo = g.matchup?.[o];
  const inj = (g.injuries || []).filter(i => i.team === t && i.starter && ["Out", "Doubtful", "Questionable"].includes(i.status));
  let h = `<div class="small" style="margin:4px 0"><b>Injuries:</b> ${inj.length ? inj.map(i => `${esc(i.pos)} ${esc(i.player)} — ${injSt(i.status)}${i.top10 ? " ⭐" : ""}${i.grade != null ? pgrade(i.grade) : ""}`).join("<br>") : "no starters out"}</div>`;
  h += mu && mo ? `<div class="small" style="margin:4px 0"><b>This season:</b> pass #${mu.passOff?.rank ?? "–"} vs ${esc(o)} pass D #${mo.passDef?.rank ?? "–"} · run #${mu.runOff?.rank ?? "–"} vs run D #${mo.runDef?.rank ?? "–"}</div>`
    : `<div class="small muted" style="margin:4px 0">Rankings unavailable</div>`;
  const ch = teamChips(g, t);
  if (ch) h += `<div class="small" style="margin:6px 0 2px"><b>Grades</b> <span class="muted">· last 17 games · #1 best, #32 worst</span></div>${ch}`;
  h += formInfo(g, t);
  h += qbInfo(g, t);
  h += feedInfo(c);
  return h;
}
// team split by starting QB + players who changed teams (Rick 2026-11-27). Info only: shown when the team changed QBs or players
function qbInfo(g, t) {
  const q = g.qbs?.[t], mv = g.moves?.[t] || [];
  if (!(q?.split) && !mv.length) return "";
  const id = "qbs:" + g.id + t, nm = lastName(q?.qb);
  let h = `<div class="small" style="margin:4px 0"><span class="u" onclick="toggle('${id}')"><b>QB${q?.new ? " change" : ""}:</b> `;
  if (q?.split) {
    h += `${esc(q.qb)}${q.new ? ` starts${q.lastQb ? ` for ${esc(lastName(q.lastQb))}` : ""}` : ""} · ${q.with ? `${esc(t)} ${esc(q.with)} with him` : "no starts for " + esc(t) + " yet"}${q.without ? `, ${esc(q.without)} with others` : ""}`;
  } else h += `${esc(q?.qb || "")} · team moves`;
  h += `</span>`;
  if (S.open.has(id)) {
    const r = [];
    if (q?.split && q.others?.length) r.push(`Others this year: ${esc(q.others.join(", "))}`);
    if (q?.withRank && q?.teamRank) r.push(`Offense with ${esc(nm)}: plays like #${q.withRank} (whole season #${q.teamRank})`);
    if (q?.career) r.push(`${esc(nm)}'s own record: #${q.careerRank} of ${q.careerOf} starters this year (this year counted most) · ${esc(q.career.starts)} as a starter since 2006`);
    for (const m of mv) r.push(`${m.dir === "in" ? "In" : "Out"}: ${esc(m.name)} (${esc(m.pos)}) ${m.dir === "in" ? "from " + esc(m.from) : "to " + esc(m.to)}, week ${m.week}`);
    if (r.length) h += `<div class="tiny" style="margin-top:3px">${r.join("<br>")}</div><div class="tiny muted">Info only. In tests the price mostly handled QB changes and trades.</div>`;
  }
  return h + `</div>`;
}
// form, coach style and backup QB (context only: none beat the price in testing)
function formInfo(g, t) {
  const f = g.form?.[t];
  if (!f) return "";
  let h = `<div class="small" style="margin:4px 0"><b>Form:</b> ${esc(f.record)}${f.last5 ? ` · last 5 ${esc(f.last5.split("").join(" "))}` : ""}${f.lines.length ? ` · ${esc(f.lines.join(" · "))}` : ""}</div>`;
  if (f.coach.length) h += `<div class="small" style="margin:4px 0"><b>Coach${f.coachName ? ` ${esc(f.coachName)}` : ""}:</b> ${esc(f.coach.join(" · "))} <span class="muted">· #1 = most</span></div>`;
  const b = f.backupQB;
  if (b) {
    const id = "bqb:" + g.id + t, p = b.profile;
    h += `<div class="note small"><span class="u" onclick="toggle('${id}')"><b>Backup QB:</b> ${esc(b.text)}${b.drop != null ? ` · about ${b.drop > 0 ? b.drop : 0} pts worse than ${esc(b.starter)}` : ""}</span>`;
    if (S.open.has(id) && p) {
      h += `<div style="margin-top:4px">${b.oppRush ? `${esc(b.oppRush)}<br>` : ""}By season: ${(p.bySeason || []).map(r => `${r[0]} ${r[2] >= 0 ? "+" : ""}${r[2].toFixed(2)} (${r[1]} db)`).join(" · ") || "—"}<br>INT rate ${p.intRate ?? "–"}%${p.byQ ? ` · by quarter ${Object.entries(p.byQ).map(([q, v]) => `Q${q} ${v[0] >= 0 ? "+" : ""}${v[0].toFixed(2)}`).join(" ")} <span class="muted">(quarter splits don't repeat year to year — noise)</span>` : ""}</div>`;
    }
    h += `<div class="tiny muted">EPA per dropback, 2021+ play-by-play. "Pts worse" is an estimate (EPA gap × 36 dropbacks); the line already prices it in tests.</div></div>`;
  }
  return h;
}
// "Why it could win / lose today": 2-3 short reasons each, only from data on the board
function winLose(c) {
  const g = gameBy()[c.gameId];
  if (!g) return "";
  const t = c.team, o = c.opp, mu = g.matchup?.[t], mo = g.matchup?.[o];
  const W = [], L = [];   // [weight, text]
  const fair = c.state === "in" ? c.liveFair : c.fair;
  if (c.state === "in" && g.score) {
    const me = g.home === t ? g.score.home : g.score.away, them = g.home === t ? g.score.away : g.score.home;
    if (me > them) W.push([99, `Leading ${me}–${them}`]); else if (me < them) L.push([99, `Trailing ${me}–${them}`]);
  } else if ((g.espnSpread ?? g.spreadHome) != null && (g.espnSpread ?? g.spreadHome) !== 0) {
    const sh = g.espnSpread ?? Math.round(g.spreadHome * 2) / 2, sp = g.home === t ? sh : -sh;   // the book's real line; negative = favored
    if (sp < 0) W.push([99, `Favored by ${Math.abs(sp)} pts`]); else L.push([99, `Underdog by ${sp} pts`]);
  }
  const outs = (g.injuries || []).filter(i => i.starter && ["Out", "Doubtful"].includes(i.status));
  const mine = outs.filter(i => i.team === t), theirs = outs.filter(i => i.team === o);
  const nm = l => l.slice(0, 2).map(i => `${i.pos} ${lastName(i.player)}`).join(", ") + (l.length > 2 ? ` +${l.length - 2}` : "");
  const DM = [];   // [weight, text] — only factors big enough to tilt a game
  const qb = l => l.find(i => i.pos === "QB");
  if (theirs.length) W.push([4 + theirs.length + (qb(theirs) ? 5 : 0), `${o} missing ${nm(theirs)}`]);
  if (mine.length) L.push([4 + mine.length + (qb(mine) ? 5 : 0), `Missing ${nm(mine)}`]);
  if (qb(theirs)) DM.push([50, `${o} without starting QB ${qb(theirs).player} (worth about 3.5 pts)`]);
  if (qb(mine)) DM.push([50, `${t} without starting QB ${qb(mine).player} (worth about 3.5 pts)`]);
  for (const l of (c.liveLines || [])) if (l.kind === "inj" && l.detail && Math.abs(l.detail.impact ?? 0) >= 1.5) DM.push([40, l.text]);
  if (mu && mo) {
    for (const [off, def, label] of [["passOff", "passDef", "pass"], ["runOff", "runDef", "run"]]) {
      const a = mu[off]?.rank, d = mo[def]?.rank, oa = mo[off]?.rank, md = mu[def]?.rank;
      if (a && d && d - a >= 8) W.push([d - a, `Its ${label} game (#${a}) vs a weak ${label} D (#${d})`]);
      if (a && d && Math.abs(d - a) >= 20) DM.push([Math.abs(d - a), `${t}'s ${label} game (#${a}) vs ${o}'s ${label} D (#${d})`]);
      if (oa && md && Math.abs(oa - md) >= 20) DM.push([Math.abs(oa - md), `${o}'s ${label} game (#${oa}) vs ${t}'s ${label} D (#${md})`]);
      if (a && d && a - d >= 8) L.push([a - d, `Its ${label} game (#${a}) vs a strong ${label} D (#${d})`]);
      if (oa && md && oa - md >= 8) W.push([oa - md, `Its ${label} D (#${md}) vs a weak ${label} attack (#${oa})`]);
      if (oa && md && md - oa >= 8) L.push([md - oa, `${o}'s ${label} attack (#${oa}) vs its ${label} D (#${md})`]);
    }
  }
  const gs = g.grades?.[t] || [];
  const best = gs.filter(x => x.r <= 5).sort((a, b) => a.r - b.r)[0], worst = gs.filter(x => x.r >= 28).sort((a, b) => b.r - a.r)[0];
  if (best) W.push([3, `${best.k} #${best.r} in the NFL`]);
  if (worst) L.push([3, `${worst.k} #${worst.r} in the NFL`]);
  const fm = g.form?.[t], fo = g.form?.[o];
  if (fm?.backupQB?.drop >= 3) DM.push([55, `${t} starting backup QB ${fm.backupQB.backup} — about ${fm.backupQB.drop} pts worse than ${fm.backupQB.starter}`]);
  if (fo?.backupQB?.drop >= 3) DM.push([55, `${o} starting backup QB ${fo.backupQB.backup} — about ${fo.backupQB.drop} pts worse than ${fo.backupQB.starter}`]);
  if (fm?.backupQB) L.push([6, `Backup QB ${fm.backupQB.backup} starting`]);
  if (fo?.backupQB) W.push([6, `${o} on backup QB ${fo.backupQB.backup}`]);
  for (const x of fm?.lines || []) (/^(Won|Lost) \d+ straight/.test(x) ? (x.startsWith("Won") ? W : L) : L).push([1, x]);
  const ex = g.experts?.top || [];
  if (ex.length >= 3) {
    const k = ex.filter(r => r.team === t).length;
    if (k >= ex.length - 1) W.push([2, `${k} of ${ex.length} top experts pick ${t}`]);
    else if (k <= 1) L.push([2, `${ex.length - k} of ${ex.length} top experts pick ${o}`]);
  }
  if (c.weatherWhy) { (/favors/.test(c.weatherWhy) && c.weatherWhy.includes(o) ? L : W).push([2, c.weatherWhy]); DM.push([30, c.weatherWhy]); }
  const dm = DM.sort((x, y) => y[0] - x[0])[0];
  const top = a => a.sort((x, y) => y[0] - x[0]).slice(0, 3).map(x => `<li>${esc(x[1])}</li>`).join("");
  if (!W.length && !L.length && !dm) return "";
  return `${dm ? `<div class="note" style="color:var(--gold)"><b>⚡ Difference maker:</b> ${esc(dm[1])}</div>` : ""}<div class="wl"><div><b class="ok">Could win</b><ul>${top(W) || "<li class=muted>Nothing stands out</li>"}</ul></div><div><b class="bad">Could lose</b><ul>${top(L) || "<li class=muted>Nothing stands out</li>"}</ul></div></div>
    <div class="tiny muted">${fair != null ? `Win chance ${Math.round(fair)}% already counts all of this.` : ""}</div>`;
}
// price-and-line chart (review 2026-11-23): Kalshi price for each team, plus the sportsbook line turned into a win %
const PHI = x => 0.5 * (1 + Math.sign(x) * Math.sqrt(1 - Math.exp(-2 * x * x / Math.PI)));
function priceChart(g) {
  const H = (g.hist || []).filter(r => r[2] != null || r[3] != null);
  if (H.length < 2) return "";
  const t = H.map(r => Date.parse(r[0])), t0 = t[0], t1 = Math.max(t[t.length - 1], t0 + 1);
  const W = 320, Ht = 130, P = 26, x = v => P + (v - t0) / (t1 - t0) * (W - P - 6), y = v => 6 + (100 - v) / 100 * (Ht - 22);
  const col = COLORS(), ca = col[g.away] || "#60a5fa", chh = col[g.home] || "#f97316";
  const path = (i, f = v => v) => H.map((r, k) => r[i] == null ? null : [x(t[k]), y(f(r[i]))]).filter(Boolean)
    .map((p, k, arr) => (k ? `L${p[0].toFixed(1)},${(arr[k - 1][1]).toFixed(1)}L` : "M") + `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
  const lineP = s => 100 * PHI(-s * 1.15 / 13.5);   // home win % implied by the line (same scale as our fair)
  const grid = [25, 50, 75].map(v => `<line x1="${P}" x2="${W - 6}" y1="${y(v)}" y2="${y(v)}" stroke="var(--faint)" stroke-width=".5" stroke-dasharray="2 3"/><text x="2" y="${y(v) + 3}" font-size="9" fill="var(--muted)">${v}¢</text>`).join("");
  const day = d => new Date(d).toLocaleDateString([], { weekday: "short", hour: "numeric" });
  const last = H[H.length - 1];
  return `<div class="small" style="margin:6px 0 2px"><b>Price &amp; line</b> <span class="muted">· since ${esc(day(t0))}</span></div>
    <svg viewBox="0 0 ${W} ${Ht}" width="100%" style="max-width:420px;display:block" role="img" aria-label="Kalshi prices and sportsbook line over time">${grid}
      <path d="${path(1, lineP)}" fill="none" stroke="var(--muted)" stroke-width="1.2" stroke-dasharray="4 3"/>
      <path d="${path(2)}" fill="none" stroke="${ca}" stroke-width="2"/><path d="${path(3)}" fill="none" stroke="${chh}" stroke-width="2"/>
      <text x="${P}" y="${Ht - 4}" font-size="9" fill="var(--muted)">${esc(day(t0))}</text><text x="${W - 6}" y="${Ht - 4}" font-size="9" fill="var(--muted)" text-anchor="end">${esc(day(t1))}</text></svg>
    <div class="tiny muted"><span style="color:${ca}">━</span> ${esc(g.away)} ${last[2] != null ? ct(last[2]) : ""} · <span style="color:${chh}">━</span> ${esc(g.home)} ${last[3] != null ? ct(last[3]) : ""} · ┄ sportsbook line as ${esc(g.home)} win % (${last[1] != null ? `${esc(g.home)} ${last[1] > 0 ? "+" : ""}${last[1]}` : "no line"})</div>`;
}
function cardMore(c) {
  const r = (c.reasons || []).map(x => `<span class="chipf">${esc(x)}</span>`).join("");
  const why = c.why && !/fair|edge/i.test(c.why) ? c.why : "";
  return `<div class="gdet">${why ? `<div class="small" style="margin-bottom:6px">${esc(why)}</div>` : ""}${r || ""}${teamInfo(c)}${winLose(c)}<div style="margin-top:8px"><button class="btn pri" onclick="openBreakdown('${esc(c.key)}')">Full breakdown</button></div></div>`;
}

// ---------- game sections ----------
function muLine(g) {
  const a = g.matchup?.[g.away], h = g.matchup?.[g.home];
  const id = "mu:" + g.id;
  if (!a || !h) return `<div class="line muted">${ic("mu")}Rankings unavailable</div>`;
  const s = `${g.away} pass #${a.passOff?.rank ?? "–"} vs ${g.home} pass D #${h.passDef?.rank ?? "–"} · ${g.home} pass #${h.passOff?.rank ?? "–"} vs D #${a.passDef?.rank ?? "–"}`;
  let out = `<div class="line u" onclick="toggle('${id}')">${ic("mu")}${esc(s)}</div>`;
  if (S.open.has(id)) out += matchupBars(g);
  return out;
}
function sitLine(g) {
  if (!g.situation?.length) return "";
  return `<div class="line">${ic("ch")}<span>${g.situation.map(esc).join(" · ")} <span class="muted">— already in the line</span></span></div>`;
}
const LBL = c => c === "Value" ? "Buy" : c;
// rank chips: #1 green ... #32 red
const chip = (k, r, tip) => `<span class="gchip" title="${esc(tip || "")}" style="--h:${Math.round((32 - r) / 31 * 120)}"><b>#${r}</b>${esc(k)}</span>`;
// player grade 1-10 (from the 0-100 percentile), colored the same way
const g10 = g => Math.max(1, Math.min(10, Math.ceil(g / 10)));
const pgrade = g => { const v = g10(g); return `<span class="gchip" style="--h:${Math.round((v - 1) / 9 * 120)};margin-left:4px"><b>${v}</b>/10</span>`; };
function teamChips(g, team, keys) {
  const gs = (g.grades || {})[team] || [];
  const list = keys ? keys.map(k => gs.find(x => x.k === k)).filter(Boolean) : gs;
  return list.length ? `<div class="gchips">${list.map(x => chip(x.k, x.r, x.tip)).join("")}</div>` : "";
}
function gradesBlock(g) {
  if (!g.grades || !(g.grades[g.away] || []).length) return "";
  return `<div style="margin:10px 0 8px"><div class="small"><b>Team grades</b> <span class="muted">· NFL rank, #1 best, #32 worst</span></div>${[g.away, g.home].map(t => `<div class="row" style="align-items:flex-start;gap:8px;margin:6px 0">${badge(t, "sm")}${teamChips(g, t)}</div>`).join("")}</div>`;
}
function gradeLines(g) {
  const ml = g.matchupLines || [];
  return ml.length ? `<div class="small" style="margin:6px 0">${ml.map(esc).join("<br>")} <span class="muted">· last 17 games</span></div>` : "";
}
function toLine(g) {
  if (!g.turnovers || g.state === "pre") return "";
  const id = "to:" + g.id;
  const t = g.turnovers;
  let h = `<div class="line u" onclick="toggle('${id}')">${ic("to")}Turnovers ${g.away} ${t[g.away] ?? 0} · ${g.home} ${t[g.home] ?? 0}</div>`;
  if (S.open.has(id)) h += quarterTable(g, ["turnovers"]);
  return h;
}
function changesLine(g) {
  if (!g.changes?.length || g.state !== "pre") return "";
  const id = "ch:" + g.id;
  let h = `<div class="line u" onclick="toggle('${id}')">${ic("ch")}What changed this week (${g.changes.length})</div>`;
  if (S.open.has(id)) h += `<div class="small">${g.changes.map(esc).join("<br>")}</div>`;
  return h;
}
function gameCombosLine(g) {
  const all = [];
  for (const cat of ["standard", "combined"]) for (const [k, r] of Object.entries(S.B.combos[cat] || {})) if (r.combo && r.combo.legs.some(l => l.gameId === g.id)) all.push(`${k}-leg ${cat === "combined" ? "combined" : ""}`.trim());
  if (!all.length) return "";
  return `<div class="line muted">${ic("link")}In ${all.join(", ")} combo</div>`;
}
function liveInjLines(c) {
  return (c.liveLines || []).map((l, i) => {
    const id = `ll:${c.key}:${i}`;
    let h = `<div class="line ${l.detail ? "u" : ""} ${l.kind === "ctx" ? "muted" : ""}" ${l.detail ? `onclick="toggle('${esc(id)}')"` : ""}>${esc(l.text)}</div>`;
    if (l.detail && S.open.has(id)) h += injTile(l.detail);
    return h;
  }).join("");
}

// "SF −3.5 (opened −3) · O/U 45.5" — the sportsbook line, favorite first
function spreadTxt(g) {
  // show the real market line (ESPN's book), not our model-equivalent spread
  const real = g.espnSpread != null;
  let sp = real ? g.espnSpread : g.spreadHome;
  if (sp == null) return "";
  if (!real) sp = Math.round(sp * 2) / 2;
  const fav = sp < 0 ? g.home : g.away, n = x => Math.abs(x) === 0 ? "PK" : "−" + Math.abs(x);
  const op = g.openSpread;
  const moved = op != null && Math.abs(op - sp) >= 0.5 ? ` (opened ${(op < 0) === (sp < 0) ? n(op) : `${op < 0 ? g.home : g.away} ${n(op)}`})` : "";
  return `${sp === 0 ? "Pick'em" : `${fav} ${n(sp)}`}${moved}${g.total != null ? ` · Total ${g.total}` : ""}`;
}
// underdog expert notes only when 3+ experts pick that underdog (Rick 2026-11-25)
const dogOK = g => ((g.experts?.count || {})[g.experts?.dog] || 0) >= 3;
const recOf = (g, t) => g?.form?.[t]?.record || ((S.B?.games || []).find(x => x.form?.[t]?.record)?.form[t].record) || "";
// watch tags (combo study) + expert spots: one skinny banner at the top of the card, on that team's side.
// Tags only — they never change the call. Tap the card for the why.
// our confidence (win chance) for both teams, on every game row
// a 5c+ gap between the sportsbooks and Robinhood shows on the game row too (only with the Odds API key on)
function rowGap(g) {
  const c = [g.teams.away, g.teams.home].filter(c => c.state === "pre" && c.bookGap != null && c.bookGap >= 5).sort((x, y) => y.bookGap - x.bookGap)[0];
  return c ? `<div class="tiny" style="color:var(--fair);margin-top:2px">${esc(c.team)} ${Math.round(c.bookGap)}¢ cheaper than the sportsbooks</div>` : "";
}
// every chip names the team to bet on first, then the reason (naming the team it's about)
const lastName = n => String(n || "").replace(/,? (Jr\.?|Sr\.?|II|III|IV|V)$/, "").replace(/ (St\.) /, " $1\u00a0").split(" ").slice(-1)[0];
function tagText(w, g) {
  const t = w.team, o = w.opp || (t === g.away ? g.home : g.away);
  const n = w.n ?? +((/without (\d+)/.exec(w.why || "") || [])[1] || 0);
  const qb = w.qb ? lastName(w.qb) : "", fe = Math.round(S.B.watch?.edges?.[w.tag] ?? 3);
  switch (w.tag) {
    case "Elite QB, weak D": return [t, `elite QB${qb ? " " + qb : ""}, ${t}'s own D is weak (market underrates)`];
    case "Their D banged up": return [t, `🤕 ${o} D banged up${n ? ` (${n} key defenders out)` : ""}`];
    case "QB + WR1 beat their secondary": return [t, `${qb && w.wr ? `${qb} + ${lastName(w.wr)}` : "QB + WR1"} beat ${o}'s pass D`];
    case "Hot streak overpriced": return [o, `🔥 ${t} on a hot streak, priced about ${fe}¢ too high`];
    case "Key WR out": return [o, `🤕 ${t} missing key WR${w.players?.length ? " " + w.players.map(lastName).join(", ") : ""}, priced about ${fe}¢ too high`];
    case "Underdog experts pick": return [t, `underdog experts like ${t}`];
    case "Division game caution": return [t, `division game, ${w.close && w.poor ? "close line and poor form" : w.close ? "close line" : "poor form"}: favorites like this have been about a coin flip`];
    case "Division big favorite": return [t, `division game, favored by ${w.pts ?? "7+"}: 7+ pt division favorites have held up (34-8 the last 2 seasons)`];
    case "Road division dog": return [t, `road division dog +${w.pts ?? "3.5 or less"} on the spread: covered about 55% since 1999`];
    case "New QB track record": return [t, `QB change${qb ? " (" + qb + ")" : ""}: QB track records lean ${t} about ${Math.round(w.cents || 0)}¢`];
  }
  return [t, w.tag];
}
// next week's game is worth betting early: a value tag says a team wins 5c+ more than its price, or the call is already Buy
function earlyValue(g) {
  return (g.watch || []).some(w => w.kind !== "fade" && (S.B.watch?.edges?.[w.tag] ?? 0) > 0 && w.price != null && (g.teams.away.team === w.team ? g.teams.away : g.teams.home).fair >= w.price)
    || [g.teams.away, g.teams.home].some(c => callOf(c) === "Value");
}
function tagBar(g, id, open = true) {
  const items = { [g.away]: [], [g.home]: [] };
  for (const w of g.watch || []) {
    if (w.tag === "Underdog experts pick" && !dogOK(g)) continue;
    const [pickT, why] = tagText(w, g);
    if (!items[pickT]) continue;
    const fade = w.kind === "fade" || w.kind === "caution";
    items[pickT].push([fade ? "fade" : "good", pickT, why + (w.inGame ? " · now" : ""), w.early]);
  }
  const e = g.experts;
  if (e?.agree && items[e.agree]) items[e.agree].push(["exp", e.agree, `all ${e.n} experts like ${e.agree}`]);
  if (e?.dogPicks?.length && items[e.dog] && dogOK(g)) items[e.dog].push(["exp", e.dog, `${e.dogPicks.map(lastName).join(", ")} pick${e.dogPicks.length > 1 ? "" : "s"} underdog ${e.dog}`]);
  const avoid = (g.avoid || []).filter(v => v.team in items).map(v => ["avoid", v.team, v.why]);   // avoid notes first
  if (!avoid.length && !items[g.away].length && !items[g.home].length) return "";
  let chips = avoid.concat(items[g.away], items[g.home]);
  const more = open ? 0 : chips.length - 1;
  if (more > 0) chips = chips.slice(0, 1);
  return `<div class="wban${more >= 0 && !open ? " one" : ""}"${id ? ` onclick="toggle('${id}')"` : ""}><div class="wcol">${chips.map(([k, p, x, early]) => `<span class="wchip ${k}"><b>${k === "avoid" ? `⚠️ Avoid · ${esc(p)} on the spread:` : `ⓘ ${early ? "Early info" : "Info"} · ${esc(p)}:`}</b> ${esc(x)}</span>`).join("")}</div>${more > 0 ? `<span class="wmore">+${more}</span>` : ""}</div>`;
}
function watchLine(g) {
  if (!g.watch?.length) return "";
  return `<div class="small" style="margin:8px 0 2px"><b>Watch tags</b> <span class="muted">· tags only, tracked live (see Learning)</span></div>` +
    g.watch.map(w => `<div class="tiny" style="margin-top:2px"><span class="tag info">${esc(w.tag)}</span> <b>${esc(w.team)}</b> · ${esc(w.why)}</div>`).join("");
}
function expertsBlock(g) {
  const e = g.experts;
  if (!e || !e.n) return "";
  const pc = x => x == null ? "" : `${x >= 0 ? "+" : ""}${x.toFixed(1)}%`;
  let h = `<div class="small" style="margin:8px 0 2px"><b>Expert picks</b> <span class="muted">· top ${e.top.length} by profit, ${esc((S.B.experts?.seasons || []).join(" + ") || "this season")}</span></div>`;
  h += e.top.map(r => `<div class="small">#${r.rank} ${esc(r.name)} → <b>${esc(r.team)}</b>${r.score ? ` (${esc(r.score)})` : ""}${r.ats ? ` · ATS ${esc(r.ats)}` : ""} <span class="muted">· ${r.pct}% right, ${pc(r.roi)} profit</span></div>`).join("");
  h += `<div class="small muted">All ${e.n} experts: ${Object.entries(e.count).map(([t, n]) => `${esc(t)} ${n}`).join(" · ")}</div>`;
  for (const r of e.reasons || []) h += `<div class="note small">“${esc(r.text)}” <span class="muted">— ${esc(r.name)}, NFL.com (picked ${esc(r.team || "")})</span></div>`;
  return h + `<div class="tiny muted">Context only. Experts haven't beaten the line yet (see Learning).</div>`;
}
// head-to-head history: this season + last
function h2hHist(g) {
  const H = g.h2h;
  if (!H || !H.meetings?.length) return "";
  const a = g.teams.away.team, h = g.teams.home.team;
  let out = `<div class="small" style="margin:8px 0 2px"><b>Met before</b> <span class="muted">· this season and last</span></div>`;
  H.meetings.slice().reverse().forEach((m, i) => {
    const id = `hh:${g.id}:${i}`;
    const ld = (m.leaders || []).filter(x => x && x !== "tied");
    const led = ld.length === 3 && new Set(ld).size === 1 ? `${ld[0]} led after Q1, Q2 and Q3` : m.leaders?.length ? `led after Q1/Q2/Q3: ${m.leaders.join(", ")}` : "";
    const cov = m.vsLine == null ? "" : m.vsLine === 0 ? "push vs line" : `${m.vsLine > 0 ? a : h} covered`;
    out += `<div class="small u" onclick="toggle('${id}')">${m.season} Wk ${m.week}: <b>${esc(a)} ${m.score[0]}–${m.score[1]} ${esc(h)}</b> · ${esc(led)}${cov ? ` · ${esc(cov)}` : ""}</div>`;
    if (S.open.has(id)) {
      out += `<div class="note small">${m.first ? `First score: ${esc(m.first)}<br>` : ""}${m.quarters?.length ? `By quarter: ${m.quarters.map((q, j) => `Q${j + 1} ${q[0]}–${q[1]}`).join(" · ")}<br>` : ""}${m.favBy != null ? `Line: ${m.favBy > 0 ? `${esc(a)} −${m.favBy}` : m.favBy < 0 ? `${esc(h)} −${-m.favBy}` : "pick'em"}<br>` : ""}Listed starting QBs: ${esc(m.qb?.[0] || "?")} vs ${esc(m.qb?.[1] || "?")}`;
      for (const t of [a, h]) { const p = m.players?.[t]; if (p) out += `<br><b>${esc(t)}</b> (${p.turnovers} TO): ${esc(p.lines.join(" · "))}`; }
      out += `</div>`;
    }
  });
  if (H.changes?.length) out += `<div class="small" style="color:var(--gold)">Since then: ${esc(H.changes.join(" · "))}</div>`;
  return out;
}
// ---------- Rick 2026-12-15: weather by the @, starred teams, time slots, changed-since dot, stakes, price tools ----------
// weather (or Indoors) right next to AWAY @ HOME at the top of every game, in every tab
// Rick 2026-12-19: small icons so it fits by the win %: indoors/outdoors, then wind and rain/snow when they matter
const WX_SNOW = c => (c >= 71 && c <= 77) || c === 85 || c === 86;
function wxIcons(g) {
  if (g.indoor) return [["🏠", "Indoors (dome or roof closed)"]];
  const w = g.weather || {}, hrs = w.hours || [], out = [["🌤️", "Outdoors"]];
  const t = w.tempMin, wind = w.windMax, gust = w.gustMax;
  if (t != null) out[0] = ["🌤️", `Outdoors · ${Math.round(t)}°F`];
  if ((wind != null && wind >= 15) || (gust != null && gust >= 25)) out.push(["💨", `Windy · wind ${Math.round(wind ?? 0)} mph${gust != null ? `, gusts ${Math.round(gust)}` : ""}`]);
  const wet = hrs.filter(h => h.rel >= 0 && (h.precip || 0) > 0);
  if (wet.some(h => WX_SNOW(h.code))) out.push(["❄️", "Snow"]);
  else if ((w.precip || 0) >= 0.02 || wet.length >= 2) out.push(["🌧️", `Rain · ${(w.precip || 0).toFixed(2)}"`]);
  return out;
}
const atMu = g => { const ic = wxIcons(g), t = !g.indoor && g.weather?.tempMin != null ? `${Math.round(g.weather.tempMin)}°` : "";
  return `<span class="tiny muted mu">${esc(g.away)} @ ${esc(g.home)}</span><span class="wxi" title="${esc(ic.map(x => x[1]).join(" · "))}">${ic.map(x => `<i>${x[0]}</i>`).join("")}${t ? `<b>${t}</b>` : ""}</span>`; };
// hourly weather chart only (the summary is already at the top of the card)
function wxHours(g) {
  if (g.indoor || !g.weather?.hours) return "";
  const id = "wx:" + g.id;
  return `<div class="line u" onclick="toggle('${id}')">${ic("wx")}${esc(g.weatherLine || "Weather")} · by hour</div>${S.open.has(id) ? wxChart(g.weather.hours) : ""}`;
}
// starred teams: on top of every tab, ★ by the name, optional "alerts only for my teams" (saved online with the bets code)
const stars = () => { try { return JSON.parse(localGet("stars") || "[]"); } catch (e) { return []; } };
const isStar = t => stars().includes(t);
const starG = g => isStar(g.away) || isStar(g.home);
// ab = also carry the short name (TB), shown on phones where a live row has no room
const nmS = (name, t, ab) => `<span class="nm${ab ? " ab" + ab : ""}">${ab ? `<span class="nf">${esc(name)}</span><span class="na">${esc(t)}</span>` : esc(name)}${isStar(t) ? `<span class="star" title="Your team">★</span>` : ""}</span>`;
function savePrefs(st, only) {
  const prefs = { stars: [...new Set(st)].sort(), starsOnly: !!only, upd: nowIso() };
  localSet("stars", JSON.stringify(prefs.stars)); localSet("starsOnly", only ? "1" : "0"); localSet("prefsUpd", prefs.upd);
  syncSend({ op: "prefs", prefs });
}
window.togStar = (t, ev) => { ev?.stopPropagation(); const s = new Set(stars()); s.has(t) ? s.delete(t) : s.add(t); savePrefs([...s], localGet("starsOnly") === "1"); render(); };
window.togStarsOnly = () => { savePrefs(stars(), localGet("starsOnly") !== "1"); render(); };
const starBar = g => `<div class="starbar">${[g.away, g.home].map(t => `<button class="btn sm${isStar(t) ? " pri" : ""}" onclick="togStar('${esc(t)}',event)">${isStar(t) ? "★" : "☆"} ${esc(t)}</button>`).join("")}<span class="tiny muted">Starred teams go first in their time slot</span></div>`;
// time slots (Central): a day and a kickoff hour, so the 3:05 and 3:25 games are one slot
const ctPart = (iso, o) => new Date(iso).toLocaleString("en-US", { timeZone: "America/Chicago", ...o });
const slotKey = g => noTime(g.kickoff) ? "tbd" : `${dayKey(g.kickoff)}-${ctPart(g.kickoff, { hour: "2-digit", hourCycle: "h23" })}`.replace(/\W/g, "-");
function slotName(l, short) {
  const k = l[0].kickoff; if (noTime(k)) return short ? "Not set" : "Date and time not set yet";
  const at = [...new Set(l.map(g => ctPart(g.kickoff, { hour: "numeric", minute: "2-digit" }).replace(":00", "")))];
  const day = dayKey(k) === dayKey(Date.now()) ? "Today" : ctPart(k, { weekday: short ? "short" : "long" });
  return `${day} ${at.length > 1 ? ctPart(k, { hour: "numeric" }) : at[0]}`;
}
// Rick 2027-01-02: "all 12 pm games are in best pick order", every slot, every day. Best = Locks first, then the win % shown
// on the row, then the Edge's own %. Uses the pick made before kickoff, so games don't jump around while they're on.
function bestFirst(l) {
  const key = g => { const k = g.lab?.pair, e = g.edge?.chance ?? -1; return [+starG(g), +isLock(g), (k ? pairStats(k).p : null) ?? e, e]; };
  return l.map(g => [key(g), g]).sort(([a, x], [b, y]) => b.map((v, i) => v - a[i]).find(d => d) || byKick(x, y)).map(r => r[1]);
}
// games split into time slots, earliest first (dir -1: latest first), best pick first inside each
function slotsOf(games, dir = 1) {
  const m = new Map();
  for (const g of games.slice().sort((a, b) => dir * byKick(a, b))) { const k = slotKey(g); m.has(k) ? m.get(k).push(g) : m.set(k, [g]); }
  return [...m].map(([k, l]) => [k, bestFirst(l)]);
}
const bySlot = (games, dir) => slotsOf(games, dir).flatMap(x => x[1]);
function slotChips(games) {
  const L = slotsOf(games);
  return L.length < 2 ? "" : `<div class="chips slots">${L.map(([k, l]) => `<button class="chip" onclick="jumpSlot('${k}')">${esc(slotName(l, 1))}</button>`).join("")}</div>`;
}
window.jumpSlot = k => { const el = document.getElementById("slot-" + k); if (!el) return; el.classList.remove("shut"); el.querySelector(".foldh")?.setAttribute("aria-expanded", true); window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - (document.querySelector("header")?.offsetHeight || 70) - 4, behavior: "smooth" }); };
// changed since you last looked: a dot on the game, the changes listed when it's opened
function sigOf(g) {
  const t = g.teams || {}, a = t.away || {}, h = t.home || {};
  const best = a.fair != null && h.fair != null ? (a.fair >= h.fair ? a : h) : null;
  return { p: best ? `${best.team} ${gradeOf(best.fair)}` : "", e: g.edge?.pick ? `${g.edge.pick} ${g.edge.grade || gradeOf(g.edge.chance) || ""}`.trim() : "",
    l: isLock(g) ? pairName(g.lab.pair) : "",
    c: [a, h].filter(x => x.call === "Value" || x.call === "Wait").map(x => `${x.team} ${LBL(x.call)}`).join(", "),
    o: (g.injuries || []).filter(i => i.starter && (i.status === "Out" || i.status === "Doubtful")).map(i => `${i.team} ${i.pos} ${i.short || i.player}`).sort() };
}
S.seen0 = (() => { try { return JSON.parse(localGet("seen") || "null"); } catch (e) { return null; } })();
function chgSince(g) {
  const o = S.seen0?.[g.id];
  if (!o || g.state !== "pre") return [];
  const n = sigOf(g), out = [];
  if (o.l != null && o.l !== n.l) out.push(n.l ? (o.l ? `Lock ${o.l} → ${n.l}` : `Now a Lock (${n.l})`) : "No longer a Lock");
  if (o.e && n.e && o.e !== n.e) out.push(`Edge ${o.e} → ${n.e}`);
  if (o.p && n.p && o.p !== n.p) out.push(`Predictions ${o.p} → ${n.p}`);
  if ((o.c || "") !== n.c) out.push(n.c ? `Now ${n.c}` : `${o.c} → Pass`);
  for (const x of n.o) if (!(o.o || []).includes(x)) out.push(`${x} now out`);
  return out;
}
const chgDot = g => chgSince(g).length ? `<span class="chg" title="Changed since you looked"></span>` : "";
const chgLine = g => { const c = chgSince(g); return c.length ? `<div class="tiny chgl">Changed since you looked: ${esc(c.join(" · "))}</div>` : ""; };
function saveSeen() {
  if (!S.B) return;
  const cur = {};
  for (const g of S.B.games.concat(S.B.nextWeek || [])) if (g.state === "pre") cur[g.id] = sigOf(g);
  localSet("seen", JSON.stringify(cur));
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") { S.hidAt = Date.now(); saveSeen(); }
  else if (S.B && S.hidAt && Date.now() - S.hidAt > 10 * 60e3) { shutNext(); render(); }   // back after a while = a new visit
});
window.addEventListener("pagehide", saveSeen);
// playoff stakes for this game, from the Playoffs sims (info only)
function stakesLine(g) {
  const P = S.B.playoffs, x = P?.stakes?.[g.id] || P?.stakes?.[`${g.away}@${g.home}`];
  if (!x || g.state === "post") return "";
  const one = t => {
    const s = x[t], now = P.teams?.[t];
    if (!s || !now) return "";
    if (now.div >= 99.95) return "";
    if (s.divWin >= 99.95) return "Win = clinches division";
    if (now.po < 99.95 && s.poWin >= 99.95) return "Win = clinches playoffs";
    if (now.po > 0.05 && s.poLose <= 0.05) return "Loss = eliminated";
    if (s.poWin - s.poLose >= 10) return `Playoffs: win ${Math.round(s.poWin)}% · lose ${Math.round(s.poLose)}%`;
    if (s.divWin - s.divLose >= 10) return `Division: win ${Math.round(s.divWin)}% · lose ${Math.round(s.divLose)}%`;
    return "";
  };
  const l = [g.away, g.home].map(t => { const y = one(t); return y ? `<b>${esc(t)}</b> ${esc(y)}` : ""; }).filter(Boolean);
  return l.length ? `<div class="tiny stk">🏆<span>${l.join(" · ")}</span></div>` : "";
}
// check another price (Robinhood or anywhere) + set a price alert: one folded line on each team card
S.pc = S.pc || {};
function priceTools(c, fair) {
  if (fair == null || c.state === "post") return "";
  const id = "pt:" + c.key, o = S.open.has(id), k = esc(c.key);
  return `<div class="why u" onclick="toggle('${esc(id)}')">${o ? "Hide price check" : "Check another price · price alert"}</div>${o ? `<div class="ptool"><div class="row" style="gap:8px"><input id="pc-${k}" type="number" inputmode="decimal" min="1" max="99" step="1" placeholder="Price you see ¢" value="${esc(S.pc[c.key] || "")}" oninput="priceChk('${k}')" style="flex:1;min-width:0"><button class="btn" onclick="alertFrom('${esc(c.team)}','${k}')">Alert me under</button></div><div id="pcr-${k}" class="small" style="margin-top:6px">${priceVerdict(c, S.pc[c.key])}</div></div>` : ""}`;
}
const callByKey = k => (S.B.calls || []).concat((S.B.nextWeek || []).flatMap(g => [g.teams?.away, g.teams?.home]).filter(Boolean)).find(c => c.key === k);
function priceVerdict(c, v) {
  const p = parseFloat(v), fair = c.state === "in" ? (c.liveFair ?? c.fair) : c.fair;
  if (!(p >= 1 && p < 100) || fair == null) return `<span class="muted">Type the price you see (Robinhood or anywhere) for Buy / Wait / Pass at that price.</span>`;
  const fee = 2, edge = fair - p - fee, waitAt = Math.floor(fair - 15 - fee), buyLbl = LBL("Value");
  if (edge >= 15) return `<span class="pill c-Value">${buyLbl}</span> at ${ct(p)}: ${Math.round(edge)}¢ under fair after fees`;
  if (edge >= 8) return `<span class="pill c-Wait">Wait</span> at ${ct(p)}: buy at ${ct(waitAt)} or less`;
  return `<span class="pill c-Pass">Pass</span> at ${ct(p)}${waitAt >= 1 ? `: Buy needs ${ct(waitAt)} or less` : ""}`;
}
window.priceChk = k => { const el = $("#pc-" + CSS.escape(k)); S.pc[k] = el?.value || ""; const c = callByKey(k); const r = $("#pcr-" + CSS.escape(k)); if (c && r) r.innerHTML = priceVerdict(c, S.pc[k]); };
// price alerts: saved online (needs the bets code) so the cloud check can buzz the phone
const myAlerts = () => { try { return JSON.parse(localGet("alerts") || "[]"); } catch (e) { return []; } };
const saveAlerts = a => localSet("alerts", JSON.stringify(a));
function addAlert(team, below) {
  if (!syncCode()) window.syncOn();
  const a = { id: newId(), team, below: Math.round(below * 10) / 10, upd: nowIso() };
  saveAlerts(myAlerts().filter(x => !(x.team === team && !x.fired)).concat(a));
  for (const x of myAlerts()) if (x.team === team && x.id !== a.id && !x.fired) syncSend({ op: "alertdel", id: x.id, upd: nowIso() });
  syncSend({ op: "alert", alert: a });
}
window.alertFrom = (team, k) => {
  const v = parseFloat(S.pc[k]); const r = $("#pcr-" + CSS.escape(k));
  if (!(v >= 1 && v < 100)) { if (r) r.innerHTML = `<span class="bad">Type the price to watch for first (1–99¢).</span>`; return; }
  addAlert(team, v); if (r) r.innerHTML = `<span class="ok">Alert set: ${esc(team)} under ${ct(v)}.</span> <span class="muted">Checked every few minutes; see Setup → My teams &amp; alerts.</span>`;
};
window.delAlert = id => { saveAlerts(myAlerts().filter(x => x.id !== id)); syncSend({ op: "alertdel", id, upd: nowIso() }); render(); };
window.addAlertSetup = () => { const t = $("#alTeam")?.value, v = parseFloat($("#alPrice")?.value); if (!t || !(v >= 1 && v < 100)) { $("#alMsg").textContent = "Pick a team and a price (1–99¢)."; return; } addAlert(t, v); render(); };
function mergeCloudPrefs(cl) {
  const p = cl?.prefs;
  if (p && (p.upd || "") > (localGet("prefsUpd") || "")) { localSet("stars", JSON.stringify(p.stars || [])); localSet("starsOnly", p.starsOnly ? "1" : "0"); localSet("prefsUpd", p.upd || ""); }
  else if (localGet("prefsUpd") && (!p || (localGet("prefsUpd") || "") > (p.upd || ""))) syncSend({ op: "prefs", prefs: { stars: stars(), starsOnly: localGet("starsOnly") === "1", upd: localGet("prefsUpd") } });
  const ca = cl?.alerts || {}, del = cl?.alertsDel || {};
  let loc = myAlerts().filter(x => !(del[x.id] && del[x.id] >= (x.upd || "")));
  for (const x of loc) { const c = ca[x.id]; if (c) { if (c.fired) x.fired = c.fired; } else syncSend({ op: "alert", alert: { id: x.id, team: x.team, below: x.below, upd: x.upd } }); }
  for (const [id, c] of Object.entries(ca)) if (!loc.some(x => x.id === id)) loc.push(c);
  saveAlerts(loc);
}
function teamsCard() {
  const all = Object.keys(S.B.playoffs?.teams || {}).sort();
  const st = stars(), only = localGet("starsOnly") === "1", al = myAlerts();
  const owner = S.B.alertCode, mine = !owner || owner === syncCode();
  return `<div class="card"><h3>My teams &amp; alerts</h3>
    <div class="small">Tap to star. Starred teams stay at the top of every tab.</div>
    <div class="tgrid">${all.map(t => `<button class="btn sm${st.includes(t) ? " pri" : ""}" onclick="togStar('${t}')">${st.includes(t) ? "★" : "☆"} ${t}</button>`).join("")}</div>
    <div class="row" style="margin-top:8px"><span class="small">Phone alerts only for my teams</span><span class="sp"></span>${[["1", "On"], ["0", "Off"]].map(([k, l]) => `<button class="btn sm${(only ? "1" : "0") === k ? " pri" : ""}" onclick="${(only ? "1" : "0") === k ? "" : "togStarsOnly()"}">${l}</button>`).join("")}</div>
    <h3 style="margin-top:12px">Price alerts</h3>
    ${al.length ? al.map(x => `<div class="row small">${badge(x.team, "sm")}<b>${esc(x.team)}</b>&nbsp;under ${ct(x.below)}<span class="sp"></span>${x.fired ? `<span class="muted">hit ${ct(x.fired.price)} ${ago(x.fired.at)}</span>` : `<span class="muted">watching</span>`}<button class="btn sm" onclick="delAlert('${esc(x.id)}')">✕</button></div>`).join("") : `<div class="small muted">None yet.</div>`}
    <div class="row" style="margin-top:8px;gap:8px"><select id="alTeam">${all.map(t => `<option${st[0] === t ? " selected" : ""}>${t}</option>`).join("")}</select><input id="alPrice" type="number" inputmode="decimal" min="1" max="99" placeholder="Under ¢" style="width:100px"><button class="btn pri" onclick="addAlertSetup()">Add</button></div>
    <div id="alMsg" class="small"></div>
    <div class="tiny muted" style="margin-top:6px">${mine ? "Checked every few minutes on the price the app shows; one buzz, then it shows “hit”. Uses your Save-my-bets code." : "Alerts and starred-team settings only buzz the app owner's phone."}</div></div>`;
}
// swipe left / right on the phone to move between Edge and Playoffs
(() => {
  const v = $("#view"); if (!v) return;
  let x0 = 0, y0 = 0, t0 = 0, ok = false;
  v.addEventListener("touchstart", e => {
    const t = e.touches[0];
    ok = e.touches.length === 1 && S.tab !== "setup" && t.clientX > 24 && !e.target.closest("input,select,textarea,button,.chips,.rail,.sizes,table,canvas,svg,.drive,.ticker,.wpbar");
    x0 = t.clientX; y0 = t.clientY; t0 = Date.now();
  }, { passive: true });
  v.addEventListener("touchend", e => {
    if (!ok) return;
    const t = e.changedTouches[0], dx = t.clientX - x0, dy = t.clientY - y0;
    if (Math.abs(dx) < 70 || Math.abs(dx) < 2 * Math.abs(dy) || Date.now() - t0 > 700) return;
    const M = ["edge", "po"], j = M.indexOf(S.mode) + (dx < 0 ? 1 : -1);
    if (j >= 0 && j < M.length) setMode(M[j]);
  }, { passive: true });
})();
// ---------- one layout for every tab (Rick 2026-12-15) ----------
// Rick 2026-12-29: one Edge tab. Locks scoring first; prices, calls and sportsbook odds sit behind the Price button of a game,
// and a game's row only carries a price tag when there is something to buy, wait for or sell.
const tName = (g, t) => (t === g.away ? g.teams?.away?.name : g.teams?.home?.name) || t;
// Rick 2026-12-27: one row of buttons in every game card (all tabs), so each detail is one tap away. The open one is remembered per game while the app is open.
S.gt = S.gt || {};
window.gameTab = (id, k, on) => { S.gt[id] = on ? "-" : k; render(); };   // tapping the open button closes it
function gameTabs(g, bare) {
  const T = [["inj", "🤕", "Injuries", () => injTab(g)], ["mu", "📊", "Matchup", () => matchupTab(g)], ["hist", "🕘", "History", () => h2hHist(g) || none("No meeting this season or last.")]];
  T.push(["exp", "🧠", "Experts", () => (g.state === "in" ? watchLine(g) : "") + expertsBlock(g) || none("No expert picks yet.")], ["px", "💵", "Price", () => priceTab(g)]);
  if (g.state !== "pre") T[g.state === "post" ? "unshift" : "push"](["rec", "🏈", "Recap", () => recapTab(g)]);
  if (g.state !== "pre") T.unshift(["sum", "📝", "Summary", () => storyBox(g)]);
  // live and finished cards start with every button closed (Rick 2026-12-27: "a tab to open and close"); before kickoff Injuries is open
  const cur = T.find(t => t[0] === S.gt[g.id]) || (g.state === "pre" && S.gt[g.id] !== "-" ? T[0] : null);
  return `<div class="gtabs${T.length > 6 ? " seven" : T.length > 5 ? " six" : T.length > 4 ? " five" : ""}" role="group" aria-label="Game details">${T.map(t => `<button type="button" class="${t === cur ? "on" : ""}" aria-expanded="${t === cur}" onclick="gameTab('${esc(g.id)}','${t[0]}',${t === cur})"><i>${t[1]}</i>${t[2]}</button>`).join("")}</div>${cur ? `<div class="gtab">${cur[3]()}</div>` : ""}${bare ? "" : starBar(g)}`;
}
// how the game went, from ESPN: scoring plays, win chance, team stats, best players and every drive
function recapTab(g) {
  const D = S.drv[g.id];
  if (!D) {
    if (S.drvErr?.[g.id]) return `<button type="button" class="showmore" onclick="S.drvErr['${esc(g.id)}']=0;render()">Couldn't load this from ESPN. Tap to try again</button>`;
    if (g.state === "post") loadRecap(g);
    return none("Loading from ESPN…");
  }
  const sec = (t, h) => h ? `<div class="gsec">${t}</div>${h}` : "";
  const qn = q => q >= 5 ? "OT" : "Q" + q;
  const score = D.scoring.map(p => `<div class="scp">${badge(p.team, "sm")}<div><span class="tiny muted">${qn(p.q)} ${esc(p.clock)} · ${esc(p.type)}</span><br>${esc(p.text)}</div><b>${p.away}–${p.home}</b></div>`).join("");
  const stats = D.stats.length ? `<table class="qt"><tr><th></th><th>${esc(g.away)}</th><th>${esc(g.home)}</th></tr>${D.stats.map(([n, a, h]) => `<tr><td>${n}</td><td>${esc(a)}</td><td>${esc(h)}</td></tr>`).join("")}</table>` : "";
  const best = [g.away, g.home].filter(t => D.best[t]?.length).map(t => `<div class="scp">${badge(t, "sm")}<div>${D.best[t].map(x => `<b>${esc(x[0])}</b> ${esc(x[1])}`).join("<br>")}</div></div>`).join("");
  const id = "ad:" + g.id;
  const all = S.open.has(id) ? D.drives.filter(d => d.plays.length).map(d => { const k = `dr:${g.id}:${d.id}`, o = S.open.has(k), p0 = d.plays[0];
    return `<div class="line u" onclick="toggle('${esc(k)}')"><span><span class="muted">${qn(p0.q)} ${esc(p0.clock)}</span> <b>${esc(d.team)}</b> ${esc([d.result, d.desc].filter(Boolean).join(" · "))}</span></div>${o ? `<div class="drvl">${d.plays.filter(p => shortPlay(p)).map(p => `<div class="pp"><span class="dotk k-${p.kind}"></span><span class="tiny muted">${qn(p.q)} ${esc(p.clock)} · ${esc(p.dd || "")}${p.spot ? " at " + esc(p.spot) : ""}</span> ${flagChips(p)}<br><span class="small">${esc(shortPlay(p))}</span>${wpTag(g, p)}</div>`).join("")}</div>` : ""}`; }).join("") : "";
  return sec("Scoring plays", score || none("No scoring yet.")) + (g.state === "post" ? winChart(g, D) : "") + sec("Team stats", stats) + sec("Top players", best)
    + (D.drives.length ? `<button type="button" class="showmore" onclick="toggle('${id}')">${S.open.has(id) ? "Hide every drive" : "Show every drive and play"}</button>${all}` : "")
    + recapMore("hl:" + g.id, "game highlights", () => clipList(g, D)) + (D.drives.some(d => d.pts) ? recapMore("bp:" + g.id, "big plays in scoring drives", () => bigPlays(g, D)) : "");
}
const recapMore = (id, what, f) => `<button type="button" class="showmore" aria-expanded="${S.open.has(id)}" onclick="toggle('${id}')">${S.open.has(id) ? "Hide" : "Show"} ${what}</button>${S.open.has(id) ? f() : ""}`;
function clipList(g, D) {
  const out = (u, t, x) => `<a class="clip" href="${esc(u)}" target="_blank" rel="noopener"><span>▶</span><b>${esc(t)}</b><i>${x}</i></a>`;
  const nm = t => D.teams[t]?.name || t, yt = `https://www.youtube.com/@NFL/search?query=${encodeURIComponent(`${nm(g.away)} vs ${nm(g.home)} week ${S.B.week} highlights`.toLowerCase())}`;
  return D.clips.map(v => out(v.u, v.t, v.s ? `${Math.floor(v.s / 60)}:${String(v.s % 60).padStart(2, "0")}` : "")).join("")
    + (D.clips.length ? "" : none("ESPN has no free clips up for this game right now."))
    + out(yt, "Look for this game on the NFL's YouTube", "") + `<div class="tiny muted" style="margin-top:6px">Clips open on ESPN, which takes them down after a few days.</div>`;
}
// in each scoring drive: gains of 15+, long returns, 4th downs made, big penalties, and the score itself
const isBig = (p, d) => p.id === d.pts.id || (/run|pass/.test(p.kind) && (p.yds >= 15 || (p.down === 4 && p.end.down === 1 && p.end.team === p.team))) || (p.kind === "kick" && p.yds >= 30 && !/field goal/i.test(p.text)) || (p.kind === "pen" && p.yds >= 15);
function bigPlays(g, D) {
  const qn = q => q >= 5 ? "OT" : "Q" + q;
  return D.drives.filter(d => d.pts).map(d => `<div class="bdrv"><div class="scp">${badge(d.team, "sm")}<div><b>${esc(d.result)}</b><br><span class="tiny muted">${esc(d.desc)}</span></div><b>${d.pts.away}–${d.pts.home}</b></div>${d.plays.filter(p => isBig(p, d)).map(p =>
    `<div class="bplay${p.id === d.pts.id ? " sc" : ""}"><b>${p.id === d.pts.id && /field goal/i.test(p.text) ? "FG" : p.yds > 0 ? `${p.yds} yd` : ""}</b><div><span class="tiny muted">${qn(p.q)} ${esc(p.clock)}${p.dd ? " · " + esc(p.dd) : ""}</span><br>${esc(shortPlay({ text: (p.kind === "pen" ? p.text.replace(/^.*(PENALTY on)/s, "$1") : p.text).replace(/(TOUCHDOWN|is GOOD)\b.*$/s, "$1").replace(/\s*\*\* Injury.*$/s, "") }))}</div></div>`).join("")}</div>`).join("")
    + `<div class="tiny muted" style="margin-top:6px">Gains of 15+ yards, returns of 30+, 4th downs made, big penalties and the score.</div>`;
}
async function loadRecap(g) {
  S.drvLoad = S.drvLoad || {}; S.drvErr = S.drvErr || {};
  if (S.drvLoad[g.id]) return;
  S.drvLoad[g.id] = 1;
  try {
    const x = await fetch(`${SITE.liveSummary}?event=${g.id}`);
    if (!x.ok) throw new Error("ESPN " + x.status);
    S.drv[g.id] = parseDrives(await x.json());
  } catch (e) { S.drvErr[g.id] = 1; }
  S.drvLoad[g.id] = 0;
  render();
}
const none = t => `<div class="small muted" style="margin:6px 0">${esc(t)}</div>`;
// every injured starter once: the fill-ins with their points first, then anyone else out or questionable
function injTab(g) {
  const e = g.edge || {}, f = e.fill || [];
  const shown = new Set(f.map(x => x.team + x.out).concat((e.qbIn || []).map(q => q.team + q.usual)));
  const more = (g.injuries || []).filter(i => i.starter && ["Out", "Doubtful", "Questionable"].includes(i.status) && !(i.status !== "Questionable" && shown.has(i.team + i.player)));
  const ORD = { Out: 0, Doubtful: 1, Questionable: 2 };
  const live = g.state === "in" ? [g.teams.away, g.teams.home].map(c => liveInjLines({ ...c, liveLines: (c.liveLines || []).filter(l => l.kind === "inj" || l.kind === "nextq") })).join("") : "";
  const h = live + fillIns(g) + (more.length ? `<div class="kv small" style="margin-top:8px">${more.sort((a, b) => ORD[a.status] - ORD[b.status]).map(i => `<span><b>${esc(i.team)}</b> ${esc(i.pos)}</span><span>${esc(i.player)} — ${injSt(i.status)}${i.top10 ? ` ⭐ top-10` : ""}${i.grade != null ? pgrade(i.grade) : ""}</span>`).join("")}</div>` : "");
  return h || none(g.injuries ? "No starters on the injury report." : "Injury report unavailable.");
}
function matchupTab(g) {
  return (g.edge?.matchup ? edgeMatchup(g.edge, g.away, g.home) : "") + gradesBlock(g) + gradeLines(g) + muLine(g) + sitLine(g) + wxHours(g);
}
// Rick 2026-12-29 (card): everything about price and odds in one place: both teams' price, call and sportsbook odds, then the charts
function priceTab(g) {
  const late = S.stale ? `<div class="tiny" style="color:var(--wait);margin-bottom:6px">Prices are ${S.stale} min old. Check the price in Robinhood.</div>` : "";
  const more = priceChart(g) + (g.bookRangeLine ? `<div class="line muted">${ic("line")}${esc(g.bookRangeLine)}</div>` : "") + rowGap(g) + changesLine(g) + gameCombosLine(g);
  if (g.state === "post") return predSaid(g) + more;
  const line = spreadTxt(g) ? `<div class="tiny muted" style="margin:0 0 6px">Sportsbook line${g.state === "in" ? " before kickoff" : ""}: ${esc(spreadTxt(g))}</div>` : "";
  if (g.state === "in") return late + liveMoves(g) + line + liveOdds(g) + teamLine(g.teams.away, liveBet) + teamLine(g.teams.home, liveBet) + (S.drv[g.id] ? winChart(g, S.drv[g.id]) : "") + more;
  return late + line + teamLine(g.teams.away, betCard) + teamLine(g.teams.home, betCard) + more;
}
// the sportsbook side in one small line (Rick 2026-12-27: this replaced the Sports Book tab)
const bookSay = (call, at) => call === "Value" ? `<b class="c-Value">Bet now</b>` : call === "Wait" ? `<b class="c-Wait">Wait for ${am(at)}</b>` : "Pass";
function bookLine(c) {
  if (c.state === "in") return c.sbLiveOdds != null ? `<div class="tiny muted bookl">Sportsbook now <b>${am(c.sbLiveOdds)}</b>${c.sbLiveBook ? ` (${esc(c.sbLiveBook)})` : ""} · ${ago(c.sbLiveAt)}${c.sbLive ? ` · ${bookSay(c.sbLive.call, c.sbLive.betAt)}` : " · too old to call"}</div>` : "";
  if (c.state !== "pre" || c.sbOdds == null) return "";
  const d = c.edge != null && c.sb?.edge != null ? c.sb.edge - c.edge : 0;
  return `<div class="tiny muted bookl">Sportsbook <b>${am(c.sbOdds)}</b>${c.sbBook ? ` (${esc(c.sbBook)})` : ""} · ${bookSay(sbCall(c), c.sb?.betAt)}${d >= 1 && sbCall(c) !== "Pass" ? " · beats Robinhood" : ""}</div>`;
}
// one short line per team: grade, fair, price, call and why. Tap for the full card (price check, alert, log a bet)
function teamLine(c, full) {
  const id = "tl:" + c.key, o = S.open.has(id), call = callOf(c), f = c.state === "in" ? c.liveFair : c.fair;
  return `<div class="tline"><div class="row u" onclick="toggle('${esc(id)}')">${badge(c.team, "sm")}<b>${esc(c.team)}</b>${grdOf(c, 1)}<span class="sp"></span><span class="tiny muted">fair ${ct1(f)}</span><b>${ct(c.price)}</b><span class="pill c-${call}">${LBL(call)}</span></div>${o ? full(c) : verdict(c) + thinLine(c) + bookLine(c)}</div>`;
}
// ---------- Locks: how every game is scored (Rick 2026-12-28 / 29) ----------
// A Lock = the Edge and Predictions pick the same team and both grade it A or B (an A+ counts as an A), engine/lab.py. The % shown for
// it is how often that combination has won since 2018. "cb" (Edge C + Predictions B) is Next best: its own record, never a Lock.
// Every other idea on trial runs in the engine only and never shows here.
const PAIRS = [["aa", "A + A"], ["ab", "A + B"], ["bb", "B + B"]];
const pairName = k => k === "cb" ? "C + B" : PAIRS.find(p => p[0] === k)?.[1] || "";
const isLock = g => !!g?.lab?.pair && g.lab.pair !== "cb";
function pairStats(k) {
  const now = grRec(((k === "cb" ? S.B.cbTrack : S.B.labTrack)?.weeks || []).flatMap(w => w.list || [])).c[k] || [0, 0];
  const bt = (S.B.labInfo?.past || []).find(r => r.id === k)?.bt || {}, old = ["last2", "older"].map(b => bt[b] || [0, 0]);
  const w = now[0] + old.reduce((a, x) => a + Math.round(x[0] * x[1] / 100), 0), n = now[0] + now[1] + old.reduce((a, x) => a + x[1], 0);
  return { now, w, n, p: n ? 100 * w / n : null };
}
const lockPill = g => `<span class="pill c-Lock">${isLock(g) ? "🔒 " : ""}${esc(g.edge?.pick || g.lab.v.edge[0])} ${pairName(g.lab.pair)}</span>`;
const gamePill = g => g.lab?.pair ? lockPill(g) : edgePill(g.edge);
// one short line saying why the game sits where it does
function lockLine(g) {
  const k = g.lab?.pair;
  if (k) { const r = pairStats(k), bi = S.B.bothInfo?.record;
    return `<div class="tiny lkl"><b>${pairName(k)}</b>${isLock(g) ? " Locks" : " picks"}: ${rec2(r.now)} this season${r.p != null ? ` · ${Math.round(r.p)}% since 2018` : ""}${g.both && bi && bi.w + bi.l ? `<br>Both give ${esc(g.both)} 70% or more: ${rec2([bi.w, bi.l])} so far` : ""}${k === "cb" ? `<br>Same team in both, but the Edge only gives it a C, so it's not a Lock` : ""}</div>`; }
  const e = g.edge, p = predPick(g); if (!e?.pick || !p) return "";
  return `<div class="tiny muted lkl">${p.team !== e.pick ? `They disagree: the Edge has ${esc(e.pick)}, Predictions has ${esc(p.team)}` : `Both pick ${esc(e.pick)}, but one grade is too low for a Lock`}</div>`;
}
// the Predictions pick (win chance from the sportsbook line plus news)
function predPick(g) {
  const { away: a, home: h } = g.teams || {};
  if (g.state === "post" && g.result?.pick) return [a, h].find(c => c.team === g.result.pick) || null;
  return a?.fair != null && h?.fair != null ? (a.fair >= h.fair ? a : h) : null;
}
// Buy / Wait / Sell only: a Pass never takes up room on the row
function dealPill(g) {
  if (g.state === "post") return "";
  const c = [g.teams.away, g.teams.home].filter(c => ["Value", "Wait", "Sell"].includes(callOf(c)) && !(g.state === "in" && c.state === "pre")).sort((x, y) => rank(callOf(y)) - rank(callOf(x)) || (y.edge ?? -99) - (x.edge ?? -99))[0];
  return c ? `<span class="pill c-${callOf(c)}">${esc(c.team)} ${LBL(callOf(c))}</span>` : "";
}
const avoidLine = g => (g.avoid || []).filter(v => v.team === g.away || v.team === g.home).map(v => `<div class="tiny" style="color:var(--wait)">⚠️ Avoid ${esc(v.team)} on the spread</div>`).join("");
const rightOf = g => g.edge?.result?.pick ? g.edge.result.pick === "W" : null;
// Edge numbers for a game: live while it's on, else pregame
const edgeX = g => (g.state === "in" && g.edge?.live) || g.edge || null;
const edgePill = X => X?.pick ? `<span class="pill c-Pick">${esc(X.pick)} ${esc(X.grade || gradeOf(X.chance) || "")}</span>` : "";
function edgeMeta(g) {
  const e = g.edge; if (!e) return "Edge score not ready yet";
  const by = Math.abs(e.margin) < 0.5 ? "toss-up" : `${e.margin > 0 ? g.home : g.away} by ${Math.abs(e.margin).toFixed(1)}`;
  const xs = (e.bets || []).filter(b => b.type !== "Win/loss").map(b => b.type === "Spread" ? `spread ${edgeLine(b)}` : edgeLine(b));
  return [`Edge: ${by}`, `${e.total} pts`, ...xs].map((x, i, l) => `<span>${esc(x)}${i < l.length - 1 ? " ·" : ""}</span>`).join(" ");
}
const edgeNotes = g => g.edge?.notes?.length && g.state !== "post" ? `<div class="tiny enotes">🤕 ${g.edge.notes.map(esc).join(" · ")}</div>` : "";
// won or lost 3+ in a row, next to the record: 🔥 hot, 🥶 cold
function stkE(g, t) {
  const f = g?.form?.[t], l5 = f?.last5 || "", k = l5.slice(-1);
  if (k !== "W" && k !== "L") return "";
  const n = Math.max(/(.)\1*$/.exec(l5)[0].length, +((/^(?:Won|Lost) (\d+) straight/.exec((f.lines || []).find(x => /straight/.test(x)) || "") || [])[1] || 0));
  return n >= 3 ? `<span class="stkE" title="${k === "W" ? "Won" : "Lost"} ${n} in a row">${k === "W" ? "🔥" : "🥶"}${n}</span>` : "";
}
function gameRow(g) {
  if (g.state === "post") return finalLine(g);
  if (g.state === "in") return liveRow(g);
  const id = "g:" + g.id, o = S.open.has(id), k = g.lab?.pair, r = k ? pairStats(k).p : null, pk = g.edge?.pick, deal = dealPill(g);
  // a Lock or Next best shows how often that combination wins; any other game shows the Edge's own % and grade
  const num = t => { if (r != null) return t === pk ? `<span class="wpct on">${Math.round(r)}%</span>` : "";
    const p = edgeP(g.edge, t); return p != null ? `<span class="wpct">${wpc(p)}%</span>${edgeGrd(g, t, 1)}` : ""; };
  const tm = t => `<div class="tm">${badge(t, "sm")}${nmS(tName(g, t), t, 3)}${recOf(g, t) ? `<span class="rec">${esc(recOf(g, t))}</span>` : ""}${stkE(g, t)}<span class="sp"></span>${num(t)}</div>`;
  let row = `<div class="grow g2" onclick="toggle('${id}')">${whenLine(g)}<div class="ghead">${soon(g.kickoff) ? `<span class="kt">${soon(g.kickoff)}</span>` : ""}${chgDot(g)}${atMu(g)}<span class="sp"></span>${gamePill(g)}${FCHEV}</div>${tm(g.away)}${tm(g.home)}${deal ? `<div>${deal}</div>` : ""}${k && !o ? "" : lockLine(g)}<div class="tiny muted meta emeta">${edgeMeta(g)}</div>${avoidLine(g)}${edgeNotes(g)}${stakesLine(g)}</div>`;
  if (o) row += `<div class="card">${tagBar(g)}${chgLine(g)}${edgePanel(g)}${buyRow(g)}${gameTabs(g)}</div>`;
  return row;
}
const rank = c => ({ Value: 3, Wait: 2, Sell: 2, Pass: 1 }[c] || 0);
// who plays for the injured (Rick 2026-12-27): shown under the Injuries button
function fillIns(g) {
  const e = g.edge || {};
  const qb = (e.qbIn || []).map(q => {
    const tie = q.wins % 1 ? 1 : 0, w = Math.floor(q.wins), v = q.vs, me = g.qbs?.[q.team];
    const b = [q.starts ? `${w}–${q.starts - w - tie}${tie ? "–1" : ""} as a starter` : "first NFL start"];
    if (me?.careerRank) b.push(`QB play #${me.careerRank} of ${me.careerOf}`);
    b.push(v ? `${v[0]}–${v[1]}${v[2] ? "–" + v[2] : ""} vs ${esc(q.opp)}` : `never started vs ${esc(q.opp)}`);
    if (q.oppPass) b.push(`faces pass D #${q.oppPass}`);
    const p = Math.abs(q.pts) < 0.3 ? "about even" : `${q.pts > 0 ? "+" : "−"}${Math.abs(q.pts).toFixed(1)} pts for ${esc(q.team)}`;
    return `<div class="small" style="margin-top:4px"><b>${esc(q.team)} QB ${esc(lastName(q.qb))}</b> in for ${esc(lastName(q.usual))}: <b>${p}</b><div class="tiny muted">${b.join(" · ")}</div></div>`;
  }).join("");
  const f = e.fill || [];
  if (!f.length) return qb;
  const nw = f.filter(x => x.new).length;
  // ratings compare a player with others at his position; linemen only have experience, so no label for them
  const tier = (r, p) => r == null || p === "OL" || p === "OT" || p === "G" || p === "C" ? "" : r >= 1 ? "star" : r >= 0.3 ? "good" : r >= -0.3 ? "average" : "below average";
  const tag = (r, p) => tier(r, p) ? ` (${tier(r, p)})` : "";
  const cost = v => v == null ? "" : Math.abs(v) < 0.1 ? "about even" : `${v > 0 ? "+" : "−"}${Math.abs(v).toFixed(1)} pts`;
  const rep = x => (g.injuries || []).find(i => i.team === x.team && i.player === x.out);
  const row = x => `<b>${esc(x.team)} ${cost(x.pts)}</b> · ${esc(x.pos)} ${esc(x.out)}${rep(x)?.grade != null ? ` (<b>${g10(rep(x).grade)}/10</b>)` : tag(x.was, x.pos)}${rep(x)?.top10 ? " ⭐ top-10" : ""} ${rep(x)?.status === "Doubtful" ? "doubtful" : "out"}, ${x.in ? `${esc(x.in)}${x.new ? " (new)" : tag(x.now, x.pos)} in` : "no backup listed"}`;
  const sum = [g.away, g.home].map(t => [t, f.filter(x => x.team === t).reduce((a, x) => a + (x.pts || 0), 0)]).filter(r => Math.abs(r[1]) >= 0.1).map(r => `${esc(r[0])} ${cost(r[1])}`).join(", ");
  return qb + `<div class="small" style="margin-top:4px"><span>${f.length} injured starter${f.length > 1 ? "s" : ""}${sum ? `: <b>${sum}</b>` : ""}${nw ? ` · ${nw} new fill-in${nw > 1 ? "s" : ""}` : ""}</span><div class="tiny fills">${f.map(row).join("<br>")}</div><div class="tiny muted" style="margin-top:3px">Points are the Edge's estimate.</div></div>`;
}
// the Edge's own panel: its picks (win/loss, spread, over/under) and notes; live: updates from the game itself
function edgePanel(g) {
  const e = g.edge; if (!e) return `<div class="tiny muted">Edge score unavailable for this game yet.</div>`;
  const L = g.state === "in" ? e.live : null;
  const bets = L ? [{ type: "Win/loss", pick: L.pick, chance: L.chance, grade: L.grade }, ...L.bets] : (e.bets || []).filter(b => b.type !== "Win/loss" || b.chance != null);
  const by = L ? (Math.abs(L.margin) < 0.5 ? "a toss-up" : `${esc(L.margin > 0 ? g.home : g.away)} by ${Math.abs(L.margin).toFixed(1)}`) : "";
  return `${L ? `<div class="tiny muted">Edge now: ${by} · heading to ${esc(g.away)} ${L.final[g.away]} – ${esc(g.home)} ${L.final[g.home]}</div>${edgeSpark(g, L)}` : ""}
    ${bets.length ? `<div class="ebets">${bets.map(b => (L && b.type !== "Win/loss" ? edgeLiveBet(b, g) : edgeBet(b, e, g)) + (b.type === "Win/loss" ? predBet(g) : "")).join("")}</div>` : ""}
    ${L ? `<div class="tiny muted" style="margin-top:6px">Edge pick before kickoff: <b>${esc(e.pick)}</b> ${wpc(e.chance)}% ${grd(e.grade, 1)}</div>` : ""}`;
}
window.openGame = gid => { S.open.add("g:" + gid); S.open.add("lv:" + gid); render(); pollDrives(true); const el = document.getElementById("gm-" + gid); if (el) el.scrollIntoView({ behavior: "smooth", block: "center" }); };
// the Predictions pick, next to the Edge's in an opened game
function predBet(g) {
  const c = predPick(g); if (!c) return "";
  const R = g.state === "post" && g.result?.winner, o = R ? (g.result.winner === c.team ? "W" : "L") : null, f = g.state === "in" ? c.liveFair ?? c.fair : c.fair;
  return `<div class="ebet ${o ? HIT(o) : "elean"}"><div class="et">Predictions win</div><div class="ep">${esc(c.team)} to win</div><div class="tiny">${grdOf(c, 1)} <b>${wpc(f)}%</b></div>${o ? `<div class="tiny res">${o === "W" ? "Hit" : "Missed"}</div>` : ""}</div>`;
}
const gItem = g => `<div class="gitem${S.open.has("g:" + g.id) ? " open" : ""}" id="gm-${esc(g.id)}">${gameRow(g)}</div>`;
const gList = l => `<div class="glist">${l.map(gItem).join("")}</div>`;
// one section per day and kickoff time, best pick first (the pill on each row says if it's a Lock)
const slotLists = (games, head) => slotsOf(games).map(([k, l]) => head(slotName(l), l.length, k) + gList(l)).join("");
function weekLists(games, opts = {}) {
  const W = weekSplit(games), lv = bySlot(W.live), fin = W.fin, top = fin.some(finToday);
  const h2 = (t, n, k) => `<h2${k ? ` id="slot-${k}" data-key="${k}"` : ""}>${t} <span class="cnt">${n}</span></h2>`;
  // with today's finals on the page, the rest of today's games go above them
  const today = top ? W.today : [], up = top ? W.later : W.today.concat(W.later);
  let h = lv.length ? `<h2>Live now <span class="cnt">${lv.length}</span></h2>${liveList(lv)}` : "";
  const past = pastGames(fin);
  if (W.due.length) h += `<h2>Kicking off <span class="cnt">${W.due.length}</span></h2>${gList(bySlot(W.due))}`;
  if (today.length) h += slotLists(today, h2);
  if (top) h += past;   // once a game ends today, the finished list sits right under the live and today's games
  if (up.length) h += slotChips(up) + slotLists(up, h2);
  else if (!today.length) h += `<div class="quiet small muted">Every game this week has started.</div>`;
  // Rick 2026-12-20: finished games (this week's right/wrong) sit right under the games still to play, above next week
  if (!top) h += past;
  h += opts.next || "";
  return h;
}
// next week stays closed until he taps it (Rick 2026-12-27), so a team never shows two grades on one screen
const nextHead = (n, label = "Next week (early)") => `<h2 data-fold="closed" data-next="1">${label} <span class="cnt">${n}</span></h2>`;
// Rick 2026-12-13: scores in bold everywhere so they're easy to see
const bSc = x => esc(x || "").replace(/\b\d+\b/g, "<b class=\"scb\">$&</b>");
// Rick 2026-12-27: no big ✅/❌. Our picks are quiet chips; the ones that hit are circled in green and bold, a miss is dim.
const injSt = x => `<b class="${x === "Questionable" ? "c-Wait" : "bad"}">${esc(x)}</b>`;
const HIT = o => o === "W" ? "hit" : o === "L" ? "miss" : "";
const hitKey = () => `<div class="hitkey"><i></i> circled = our pick hit</div>`;
function saidLine(g) {
  const e = g.edge, pk = e?.pick, rt = rightOf(g); if (!pk) return "";
  const chip = (k, o, t) => `<div class="pchip ${HIT(o)}" aria-label="${k} pick ${o === "W" ? "hit" : o === "L" ? "missed" : "no result"}"><span>${k}</span><b>${t}</b></div>`;
  const R = e.result?.bets || {}, by = t => (e.bets || []).find(b => b.type === t && b.line != null), k = g.lab?.pair;
  return `<div class="pchips">${chip(k ? `${isLock(g) ? "🔒 " : ""}${pairName(k)}` : "Win", rt == null ? "" : rt ? "W" : "L", `${esc(pk)} ${k ? "to win" : `${wpc(e.chance)}%`}`)}${["Spread", "Over/under"].map(t => by(t) ? chip(t, R[t]?.o, edgeLine(by(t))) : "").join("")}</div>`;
}
function finalLine(g) {
  const id = "f:" + g.id, sa = g.score.away ?? 0, sh = g.score.home ?? 0;
  const tm = (t, me, opp) => `<div class="tm ${me > opp ? "win" : me < opp ? "lose" : ""}">${badge(t, "sm")}${t === g.home ? `<span class="muted">@</span>` : ""}${nmS(tName(g, t), t)}${me > opp ? `<span class="wontag">Won</span>` : ""}<span class="sp"></span><span class="fsc">${me}</span></div>`;
  let h = `<div class="grow gfin" onclick="toggle('${id}')"><div class="row">${whenLine(g)}<span class="sp"></span><span class="tiny muted">${esc(g.detail || "Final")}${sa === sh ? " · Tie" : ""}</span><span class="chev ${S.open.has(id) ? "open" : ""}">›</span></div>${tm(g.away, sa, sh)}${tm(g.home, sh, sa)}${saidLine(g)}</div>`;
  if (S.open.has(id)) h += finalCard(g);
  return h;
}
// a finished game keeps everything it had before kickoff and during the game (Rick 2026-12-27: "all game data ... available to review for every game")
// Rick 2026-12-27: a short summary of each game, live and finished: what is deciding it, and what is good and bad for each team.
// Real ESPN team stats only. Each stat is turned into rough points to find the one that helps the leader most.
function gameStory(g, D) {
  if (!D.sides?.[0] || !D.sides[1]) return null;
  const pair = x => (x || "0-0").split("-").map(Number), num = x => Number(x) || 0;
  const side = ({ team, b }) => {
    const [m3, a3] = pair(b.thirdDownEff), [m4, a4] = pair(b.fourthDownEff), [rt, ra] = pair(b.redZoneAttempts), [sk] = pair(b.sacksYardsLost), [pn, py] = pair(b.totalPenaltiesYards);
    const mine = D.plays.filter(p => p.team === team);
    return { team, m3, a3, f4: a4 - m4, a4, rt, ra, sk, pn, py, to: num(b.turnovers), run: num(b.rushingYards), pass: num(b.netPassingYards), n: num(b.totalOffensivePlays),
      big: mine.filter(p => p.yds >= 20 && (/run|pass/.test(p.kind) || (p.kind === "score" && !/field goal is|kicks|punts/i.test(p.text)))).length,
      miss: mine.filter(p => /field goal is (no good|blocked)/i.test(p.text)).length };
  };
  const [A, H] = D.sides.map(side), last = D.scoring[D.scoring.length - 1], a = last?.away || 0, h = last?.home || 0, post = g.state === "post";
  const by = Math.abs(a - h), L = h > a ? H : A, O = L === A ? H : A;
  const head = by ? `${L.team} ${post ? "won" : "leads"} by ${by}` : post ? `Tied ${a}–${h}` : a ? `Tied at ${a}` : "No score yet";
  if (A.n + H.n < 24 && !post) return { head, early: 1 };
  const F = [   // [points in x's favor over y, what it says]
    ["Turnovers", (x, y) => 4 * (y.to - x.to), (x, y) => `${y.team} ${y.to}, ${x.team} ${x.to}`],
    ["Finishing drives", (x, y) => 4 * (x.rt - .57 * x.ra - y.rt + .57 * y.ra), (x, y) => `red zone touchdowns ${x.team} ${x.rt} of ${x.ra}, ${y.team} ${y.rt} of ${y.ra}`],
    ["3rd downs", (x, y) => 1.7 * (x.m3 - .4 * x.a3 - y.m3 + .4 * y.a3), (x, y) => `${x.team} made ${x.m3} of ${x.a3}, ${y.team} ${y.m3} of ${y.a3}`],
    ["Big plays", (x, y) => 2 * (x.big - y.big), (x, y) => `20+ yard gains ${x.team} ${x.big}, ${y.team} ${y.big}`],
    ["Running game", (x, y) => (x.run - y.run) / 20, (x, y) => `${x.team} ${x.run} yards, ${y.team} ${y.run}`],
    ["Passing game", (x, y) => (x.pass - y.pass) / 22, (x, y) => `${x.team} ${x.pass} yards, ${y.team} ${y.pass}`],
    ["Sacks", (x, y) => 1.7 * (y.sk - x.sk), (x, y) => `${x.team} got ${y.sk}, ${y.team} got ${x.sk}`],
    ["Penalties", (x, y) => (y.py - x.py) / 18, (x, y) => `${y.team} ${y.py} yards, ${x.team} ${x.py}`],
    ["Missed field goals", (x, y) => 3 * (y.miss - x.miss), (x, y) => `${y.team} ${y.miss}, ${x.team} ${x.miss}`],
    ["4th downs", (x, y) => 2.5 * (y.f4 - x.f4), (x, y) => `${y.team} stopped ${y.f4} time${y.f4 === 1 ? "" : "s"}, ${x.team} ${x.f4}`],
  ];
  const edges = by ? F.map(([n, f, t]) => ({ n, v: f(L, O), t: t(L, O) })).filter(x => x.v >= 1).sort((x, y) => y.v - x.v) : [];
  const why = edges.filter((x, i) => !i || x.v >= 2.5).slice(0, 2);
  // how the scoring went: the lead for good if it came late, else a run of 10+ straight points
  let flow = "", i = D.scoring.length;
  if (by) {
    const ahead = p => L === A ? p.away > p.home : p.home > p.away;
    while (i > 0 && ahead(D.scoring[i - 1])) i--;
    const go = D.scoring[i], pre = D.scoring[i - 1];
    if (go && pre && go.q >= 4) flow = `${L.team} took the lead ${post ? "for good " : ""}with ${go.clock} left in ${go.q >= 5 ? "overtime" : "the 4th"}.`;
    else {
      const mine = p => L === A ? p.away : p.home, his = p => L === A ? p.home : p.away;
      let j = D.scoring.length - 1; while (j > 0 && his(D.scoring[j - 1]) === his(D.scoring[D.scoring.length - 1])) j--;
      const base = j > 0 || his(D.scoring[0]) ? D.scoring[j] : null, run = base ? mine(last) - mine(base) : 0;
      if (base && run >= 10) flow = `${L.team} scored the last ${run} points.`;
    }
  }
  const fr = Math.min(1, (A.n + H.n) / 122), say = (x, y) => {   // yard marks grow with how much of the game has been played
    const good = [], bad = [], up = (v, t) => good.push([v, t]), dn = (v, t) => bad.push([v, t]), s = n => n === 1 ? "" : "s", tm = n => n === 1 ? "once" : n === 2 ? "twice" : n + " times";
    if (y.to >= 2 || (y.to && !x.to)) up(4 * y.to, `took the ball away ${tm(y.to)}`);
    if (!x.to && fr > .5) up(3, "no turnovers");
    if (x.to) dn(4 * x.to, `${x.to} turnover${s(x.to)}`);
    if (x.ra >= 2) { const q = x.rt / x.ra; if (q >= .66) up(4 * x.rt - 2, `touchdowns on ${x.rt} of ${x.ra} red zone trips`); else if (q < .5 || (x.ra >= 3 && q <= .5)) dn(4 * (x.ra - x.rt), `only ${x.rt} touchdown${s(x.rt)} on ${x.ra} red zone trips`); }
    if (x.a3 >= 5) { const q = x.m3 / x.a3; if (q >= .5) up(1.7 * x.m3 - 5, `${x.m3} of ${x.a3} on 3rd down`); else if (q <= .3) dn(1.7 * (x.a3 * .4 - x.m3) + 3, `${x.m3} of ${x.a3} on 3rd down`); }
    if (x.f4 >= 1) dn(2.5 * x.f4, `stopped on 4th down ${tm(x.f4)}`);
    if (x.run >= 130 * fr && x.run > y.run) up(x.run / fr / 25, `${x.run} rushing yards`); else if (x.run <= 75 * fr && fr > .35) dn((110 * fr - x.run) / 12, `only ${x.run} rushing yard${s(x.run)}`);
    if (x.pass >= 240 * fr && fr > .35) up(x.pass / fr / 45, `${x.pass} passing yards`); else if (x.pass <= 135 * fr && fr > .35) dn((210 * fr - x.pass) / 20, `only ${x.pass} passing yard${s(x.pass)}`);
    if (x.big >= 4 || (x.big >= 3 && x.big > y.big)) up(2 * x.big, `${x.big} plays of 20+ yards`);
    if (y.big >= 5 || y.big - x.big >= 3) dn(2 * (y.big - 2), `gave up ${y.big} plays of 20+ yards`);
    if (y.sk >= 3) up(1.7 * y.sk, `${y.sk} sacks`);
    if (x.sk >= 3) dn(1.7 * x.sk, `sacked ${x.sk} times`);
    if (x.py >= Math.max(40, 70 * fr)) dn(x.py / 16, `${x.pn} penalties for ${x.py} yards`);
    if (x.miss) dn(3 * x.miss, `missed ${x.miss === 1 ? "a field goal" : x.miss + " field goals"}`);
    const top = l => l.sort((p, q) => q[0] - p[0]).slice(0, 3).map(p => p[1]).join(", ");
    return { team: x.team, good: top(good), bad: top(bad) };
  };
  return { head, why, flow, post, by, teams: [say(A, H), say(H, A)] };
}
function storyBox(g) {
  const D = S.drv[g.id], wrap = h => `<div class="story" id="story-${esc(g.id)}">${h}</div>`;
  if (!D) { if (g.state === "post" && !S.drvErr?.[g.id]) loadRecap(g); return wrap(S.drvErr?.[g.id] ? `<button type="button" class="showmore" onclick="S.drvErr['${esc(g.id)}']=0;render()">Couldn't load this from ESPN. Tap to try again</button>` : none("Loading from ESPN…")); }
  const s = gameStory(g, D); if (!s) return wrap(none("No team stats from ESPN yet."));
  if (s.early) return wrap(`<b>${esc(s.head)}</b><p>Too early to say what's deciding it.</p>`);
  const cap = t => t.charAt(0).toUpperCase() + t.slice(1), nm = t => (g.teams[t === g.home ? "home" : "away"] || {}).name || t;
  return wrap(`<b>${esc(s.head)}.</b>${s.flow ? ` <span>${esc(s.flow)}</span>` : ""}
    ${s.by ? `<p><b>${s.post ? "What decided it" : "What's deciding it"}:</b> ${s.why.length ? s.why.map(w => `${w.n.toLowerCase()} (${esc(w.t)})`).join(" and ") : "no team stat stands out"}.</p>` : ""}
    ${s.teams.map(t => `<div class="stm">${badge(t.team, "sm")}<div><b>${esc(nm(t.team))}</b>${t.good ? `<div><i class="ok">Good</i>${esc(cap(t.good))}</div>` : ""}${t.bad ? `<div><i class="bad">Bad</i>${esc(cap(t.bad))}</div>` : ""}${t.good || t.bad ? "" : `<div class="muted">Nothing stands out yet</div>`}</div></div>`).join("")}`);
}
function finalCard(g) {
  return `<div class="card">${tagBar(g)}${gameTabs(g, 1)}${quarterTable(g)}${edgeSaid(g)}${starBar(g)}</div>`;
}
function edgeSaid(g) {
  const e = g.edge; if (!e?.pick) return `<div class="tiny muted">No Edge pick was saved for this game.</div>`;
  return `<div class="gsec">What we said before kickoff</div>${edgePanel(g)}${(e.notes || []).length ? `<div class="tiny enotes">🤕 ${e.notes.map(esc).join(" · ")}</div>` : ""}${e.liveHist?.length > 1 ? `<div class="gsec">How the Edge's win chance moved</div>${edgeSpark(g, { hist: e.liveHist })}` : ""}`;
}
// Predictions: each team's win chance, price and call at kickoff, then how the sportsbook line came out
function predSaid(g) {
  const { away: a, home: h } = g.score, K = g.kick?.teams || {}, out = [];
  const sp = g.espnSpread ?? (g.spreadHome != null ? Math.round(g.spreadHome * 2) / 2 : null);
  if (sp != null && a != null && h != null) {
    const m = h - a + sp, t = m > 0 ? g.home : g.away, n = m > 0 ? sp : -sp;
    out.push(m === 0 ? "Spread: push" : `${esc(t)} covered ${n === 0 ? "PK" : sgn(n)}`);
  }
  if (g.total != null && a != null && h != null) out.push(a + h === g.total ? `Total ${g.total}: push` : `${a + h > g.total ? "Over" : "Under"} ${g.total} hit (${a + h} points)`);
  const row = c => {
    const k = K[c.team] || {}, price = k.price ?? c.pregamePrice, id = "kt:" + c.key, o = S.open.has(id), won = g.result?.winner === c.team;
    const more = [k.dayLo != null && k.dayHi != null ? `Price that day: ${ct(k.dayLo)} to ${ct(k.dayHi)}` : "", k.bookP != null ? `Sportsbooks gave ${esc(c.team)} ${Math.round(k.bookP)}%` : "", k.polyLine ? esc(k.polyLine) : ""].filter(Boolean);
    return `<div class="tline"><div class="row u" onclick="toggle('${esc(id)}')">${badge(c.team, "sm")}<b>${esc(c.team)}</b>${grdOf(c, 1)}<span class="small">${g.result?.winner ? (won ? "won" : "lost") : ""}</span><span class="sp"></span><span class="tiny muted">fair ${ct1(c.fair)}</span><b>${ct(price)}</b><span class="pill c-${c.call}">${LBL(c.call)}</span></div>${bookLine({ ...c, price, state: "pre" })}${o ? `${more.length ? `<div class="small" style="margin-bottom:6px">${more.join("<br>")}</div>` : ""}${cardMore({ ...c, fpi: k.fpi, fpiNote: k.fpiNote, poly: k.poly, news: k.news })}` : ""}</div>`;
  };
  return `<div class="gsec">What we said at kickoff <span class="muted">· tap a team for details</span></div>${row(g.teams.away)}${row(g.teams.home)}<div class="small" style="margin-top:8px">${esc(spreadTxt(g))}${out.length ? `<br><b>${out.join(" · ")}</b>` : ""}</div>`;
}
// quarter and time left (Rick 2026-12-25: shown big right above the score on every live game)
function clkTxt(g) {
  if (/half/i.test(g.detail || "")) return "Halftime";
  if (!g.period) return "Live";
  const q = g.period >= 5 ? "OT" : "Q" + g.period;
  return /^0?0:00$/.test(g.clock || "") ? `End ${q}` : `${q} ${g.clock || ""}`.trim();
}
const clkIn = g => `<span class="dd">${esc(clkTxt(g) === "Halftime" ? "" : g.downDist || "")}</span><span class="sp"></span><b>${esc(clkTxt(g))}</b>`;
function scoreBlock(g) {
  const pos = t => g.possession === t ? `<span class="dot" title="ball"></span>` : "";
  return `<div class="score"><div class="tm">${badge(g.away, "lg")}<b>${esc(g.away)}${pos(g.away)}</b><span class="pts">${g.score.away ?? 0}</span></div>
    <div class="clock">${g.state === "in" ? `<b>${esc(clkTxt(g))}</b>` : `<b>${esc(g.detail || "")}</b>`}<br><span class="muted">${esc(g.downDist || "")}</span></div>
    <div class="tm">${badge(g.home, "lg")}<b><span class="muted">@</span> ${esc(g.home)}${pos(g.home)}</b><span class="pts">${g.score.home ?? 0}</span></div></div>`;
}
function quarterTable(g, only) {
  const qs = g.quarters || [];
  if (!qs.length) return "";
  if (only && only[0] === "turnovers") return `<table class="qt"><tr><th>Q</th><th>${esc(g.away)}</th><th>${esc(g.home)}</th></tr>${qs.map(q => `<tr><td>Q${q.q}</td><td>${q.turnovers?.[g.away] ?? 0}</td><td>${q.turnovers?.[g.home] ?? 0}</td></tr>`).join("")}</table>`;
  // one short row a quarter; injuries and QB changes get the full width under it, so nothing is squeezed (Rick 2026-12-27)
  const T = [g.away, g.home], ln = n => String(n).replace(/\b[A-Z]+\.(?=[A-Z])/g, "");
  const qb1 = Object.fromEntries(T.map(t => [t, qs.map(q => (q.qb?.[t] || "").split(", ")[0]).find(Boolean) || ""]));
  const indoor = qs.every(q => /indoors/i.test(q.weather || "")), wx = !indoor && qs.some(q => q.weather);
  const to = q => T.filter(t => q.turnovers?.[t]).map(t => `${esc(t)} ${q.turnovers[t]}`).join(" · ") || `<span class="muted">0</span>`;
  const rows = qs.map(q => {
    const ex = [(q.injuries || []).length ? `🤕 ${esc(q.injuries.join(", "))}` : "", ...T.filter(t => q.qb?.[t] && q.qb[t] !== qb1[t]).map(t => `${esc(t)} threw: ${esc(ln(q.qb[t]))}`)].filter(Boolean);
    const nm = q.q >= 5 ? "OT" : "Q" + q.q, c = ex.length ? ` class="nb0"` : "";
    return `<tr${c}><td>${nm}</td><td><b>${q.cumAway}–${q.cumHome}</b></td><td>${esc(q.leader)}</td><td>${to(q)}</td>${wx ? `<td>${esc((q.weather || "–").replace("°F", "°"))}</td>` : ""}</tr>${ex.length ? `<tr class="qx"><td></td><td colspan="${wx ? 4 : 3}">${ex.join("<br>")}</td></tr>` : ""}`;
  }).join("");
  const qbs = T.filter(t => qb1[t]).map(t => `${esc(t)} ${esc(ln(qb1[t]))}`).join(" · ");
  return `<table class="qt qtr"><tr><th></th><th>Score</th><th>Lead</th><th>Turnovers</th>${wx ? "<th>Weather</th>" : ""}</tr>${rows}</table><div class="tiny muted" style="margin-top:5px">${[qbs ? `QBs: ${qbs}` : "", indoor ? "Indoors" : ""].filter(Boolean).join(" · ")}</div>`;
}
// Live games start compact (Rick 2026-11-30): score, win %, grade, call and price only.
// Tap the row to open the drive tracker, calls and details.
function liveTog(id) { toggle(id); pollDrives(true); }
window.liveTog = liveTog;
function liveRow(g) {
  const id = "lv:" + g.id, o = S.open.has(id);
  const X = edgeX(g), deal = dealPill(g);
  const tm = c => { const t = c.team, p = edgeP(X, t);
    return `<div class="tm">${badge(t, "sm")}${nmS(c.name || t, t, 1)}${recOf(g, t) ? `<span class="rec">${esc(recOf(g, t))}</span>` : ""}${stkE(g, t)}${g.possession === t ? `<span class="dot" title="ball"></span>` : ""}<span class="sp"></span>${p != null ? `<span class="wpct">${wpc(p)}%</span>${edgeGrd(g, t, 1)}` : ""}<span class="lsc" data-t="${esc(t)}">${g.score[t === g.away ? "away" : "home"] ?? 0}</span></div>`; };
  let r = `<div class="grow g2" onclick="liveTog('${id}')">${whenLine(g)}<div class="ghead"><span class="live-dot"></span>${chgDot(g)}${atMu(g)}<span class="sp"></span>${gamePill(g)}${FCHEV}</div><div class="gclk">${clkIn(g)}</div>${tm(g.teams.away)}${tm(g.teams.home)}${deal ? `<div>${deal}</div>` : ""}${edgeNotes(g)}</div>`;
  if (o) r += liveCard(g, true);
  return `<div class="gitem lvi${o ? " open" : ""}" id="gm-${esc(g.id)}">${r}</div>`;
}
const liveList = lv => lv.length ? `<div class="glist">${lv.map(liveRow).join("")}</div>` : "";
function liveCard(g, inRow) {
  const id = "q:" + g.id;
  const qline = `<div class="line u" onclick="toggle('${id}')">Quarters · ${(g.quarters || []).map(q => `Q${q.q} ${q.cumAway}-${q.cumHome}`).join(" · ") || "—"}</div>${S.open.has(id) ? quarterTable(g) : ""}`;
  return `<div class="card">${inRow ? "" : scoreBlock(g)}${driveBox(g)}${tagBar(g)}${gameTabs(g, 1)}${edgePanel(g)}${buyRow(g)}${qline}${toLine(g)}${starBar(g)}</div>`;
}
// a team's live price, call and sportsbook odds: under the Price button
const liveBet = c => {
  // just kicked off: the pregame price and call are out of date, so never show them as a live call
  if (c.state === "pre") return `<div class="card" style="margin:6px 0"><div class="row">${badge(c.team, "sm")}<b>${esc(c.team)}</b><span class="sp"></span><span class="tiny muted">Live price and call in a few minutes</span></div></div>`;
  const call = callOf(c);
  const ctx = (c.liveLines || []).filter(l => l.kind !== "to" && l.kind !== "pause");
  return `<div class="card bg-${call}" style="margin:6px 0">
    <div class="row">${badge(c.team, "sm")}<b>${esc(c.team)}</b><span class="pill c-${call}">${LBL(call)}</span><span class="sp"></span><span class="hero" style="font-size:28px">${ct(c.price)}</span></div>
    ${verdict(c)}
    <div class="row small" style="margin-top:8px"><span>${fairPay(c, c.liveFair, call === "Wait" ? c.liveBuyAt : c.price, call)}</span><span class="sp"></span>${move(c)}</div>
    ${priceBar(c.price, c.liveFair, c.dayLo, c.dayHi, c.pregamePrice)}
    ${thinLine(c)}${bookLine(c)}${feedLines(c)}
    ${closeTag(c)}
    ${c.dipLine && call !== "Pass" ? `<div class="note">${esc(c.dipLine.replace("Price dropped: now ", "Price fell to ").replace(", was ", " from "))}</div>` : ""}
    ${c.bothOff && call === "Value" ? `<div class="note">${esc(c.bothOff)}</div>` : ""}
    ${call !== "Pass" && call !== "Sell" ? bestLine(c) : ""}
    ${liveInjLines({ ...c, liveLines: ctx.filter(l => l.kind === "inj" || l.kind === "nextq") })}
    ${moreInfo(c, ctx.filter(l => l.kind !== "inj" && l.kind !== "nextq"), false)}
  </div>`;
};
// both teams' live win chance from ESPN (its start uses the betting line, so it sits with the odds)
function liveOdds(g) {
  const wa = g.teams.away.liveFair, wh = g.teams.home.liveFair;
  const wp = wa != null && wh != null ? `<div class="wpbar"><i style="width:${wa / (wa + wh) * 100}%;background:${esc(COLORS()[g.away] || "#556")}"></i><i style="flex:1;background:${esc(COLORS()[g.home] || "#889")}"></i></div><div class="row tiny muted" style="margin:-6px 0 8px"><span>${pct(wa)} win${recOf(g, g.away) ? ` · ${esc(recOf(g, g.away))}` : ""}</span><span class="sp"></span><span>${recOf(g, g.home) ? `${esc(recOf(g, g.home))} · ` : ""}${pct(wh)} win</span></div>` : "";
  return wp;
}

// ---------- live drive tracker ----------
// Every play straight from ESPN's free game feed (the phone reads it every 15 s while a live card is on screen).
// Field: home end zone on the left, away on the right. x = ESPN yardLine (yards from the home goal line).
S.drv = S.drv || {};
const DS = {   // engine/drive_study.py, nflverse 2016-2025 regular season + playoffs (2,761 games)
  rzMove: 5, lateSwing: 4,
};
async function driveOdds() {
  if (S.dodds !== undefined) return S.dodds;
  S.dodds = null;
  try { S.dodds = (await fetch("data/drive_odds.json?t=" + Date.now()).then(r => r.json())).t; } catch (e) {}
  return S.dodds;
}
function scoreChance(ytez, down, dist) {
  const T = S.dodds;
  if (!T || ytez == null || !(down >= 1 && down <= 4)) return null;
  const yb = [5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100].find(h => ytez <= h) || 100;
  const db = ytez <= dist ? "goal" : dist <= 3 ? "1-3" : dist <= 6 ? "4-6" : dist <= 10 ? "7-10" : "11+";
  const r = T[`${yb}|${down}|${db}`];
  return r ? { td: r[0], fg: r[1] } : null;
}
function playKind(p) {
  const t = (p.type?.text || "").toLowerCase();
  if (/interception|fumble recovery \(opponent\)|fumble return|blocked|safety/.test(t)) return "to";
  if (p.scoringPlay) return "score";
  if (/penalty/.test(t)) return "pen";
  if (/kickoff|punt|field goal|extra point|two-point/.test(t)) return "kick";
  if (/timeout|end period|end of|two-minute|end game/.test(t)) return "skip";
  if (/sack/.test(t)) return "sack";
  if (/incompletion/.test(t)) return "inc";
  if (/pass|reception/.test(t)) return "pass";
  if (/rush/.test(t)) return "run";
  return "other";
}
function playFlags(p, kind) {
  const x = (p.text || "").toLowerCase(), f = [];
  if (p.scoringPlay && /touchdown/.test((p.type?.text || "").toLowerCase() + " " + x)) f.push("TD");
  else if (p.scoringPlay) f.push(/field goal/.test(x) ? "FG" : "Score");
  if (kind === "to") f.push(/interception|intercepted/.test(x) ? "INT" : /fumble/.test(x) ? "Fumble" : "Turnover");
  if (/injur/.test(x)) f.push("Injury");
  if (p.start?.down === 4 && /run|pass|inc|sack/.test(kind)) f.push("4th-down try");
  if (/challenge|replay|reversed|upheld/.test(x)) f.push("Review");
  if (Math.abs(p.statYardage || 0) >= 20 && /run|pass/.test(kind)) f.push("Big play");
  return f;
}
function parseDrives(sum) {
  const comp = sum.header?.competitions?.[0] || {};
  const ab = {}, teams = {};
  for (const c of comp.competitors || []) {
    const t = c.team || {};
    ab[t.id] = t.abbreviation;
    teams[t.abbreviation] = { name: (t.name || t.nickname || t.abbreviation || "").toUpperCase(), color: t.color ? "#" + t.color : null,
      alt: t.alternateColor ? "#" + t.alternateColor : null, logo: (t.logos || [])[0]?.href || null };
  }
  const wp = {};
  for (const w of sum.winprobability || []) wp[w.playId] = w.homeWinPercentage;
  const d = sum.drives || {};
  const all = [...(d.previous || [])];
  if (d.current && !all.some(x => x.id === d.current.id)) all.push(d.current);
  const plays = [];
  const drives = all.map(dr => {
    const ps = (dr.plays || []).map(p => {
      const kind = playKind(p);
      return { id: p.id, kind, flags: playFlags(p, kind), text: p.text || "", q: p.period?.number, clock: p.clock?.displayValue || "",
        team: ab[p.start?.team?.id] || dr.team?.abbreviation || "", yds: p.statYardage, down: p.start?.down,
        x0: p.start?.yardLine, x1: p.end?.yardLine, dd: p.start?.shortDownDistanceText || "", spot: p.start?.possessionText || "",
        end: { team: ab[p.end?.team?.id] || "", down: p.end?.down, dist: p.end?.distance, ytez: p.end?.yardsToEndzone, x: p.end?.yardLine },
        wp: wp[p.id], t: p.wallclock ? Date.parse(p.wallclock) : null };
    }).filter(p => p.kind !== "skip");
    const sp = (dr.plays || []).filter(p => p.scoringPlay).pop();
    plays.push(...ps);
    return { id: dr.id, team: dr.team?.abbreviation || "", desc: dr.description || "", result: dr.displayResult || dr.result || "",
      plays: ps, pts: sp ? { id: sp.id, away: sp.awayScore, home: sp.homeScore } : null, done: dr.id !== d.current?.id };
  });
  for (let i = 1; i < plays.length; i++) if (plays[i].wp != null && plays[i - 1].wp != null) plays[i].dwp = plays[i].wp - plays[i - 1].wp;
  // for the Recap: scoring plays, team stats and each team's best players
  const scoring = (sum.scoringPlays || []).map(p => ({ q: p.period?.number, clock: p.clock?.displayValue || "", team: p.team?.abbreviation || "", text: p.text || "", type: p.scoringType?.displayName || p.type?.text || "", away: p.awayScore, home: p.homeScore }));
  const box = {};
  for (const t of sum.boxscore?.teams || []) box[t.homeAway || (box.away ? "home" : "away")] = Object.fromEntries((t.statistics || []).map(x => [x.name, x.displayValue]));
  const stats = [["Total yards", "totalYards"], ["Passing yards", "netPassingYards"], ["Rushing yards", "rushingYards"], ["Yards per play", "yardsPerPlay"], ["First downs", "firstDowns"], ["3rd downs", "thirdDownEff"], ["4th downs", "fourthDownEff"], ["Red zone", "redZoneAttempts"], ["Turnovers", "turnovers"], ["Sacked (yards)", "sacksYardsLost"], ["Penalties (yards)", "totalPenaltiesYards"], ["Time with ball", "possessionTime"]]
    .filter(([, k]) => box.away?.[k] != null && box.home?.[k] != null).map(([n, k]) => [n, box.away[k], box.home[k]]);
  const best = {}, unit = { sacks: "sacks", totalTackles: "tackles" };
  for (const l of sum.leaders || []) best[l.team?.abbreviation] = (l.leaders || []).filter(x => x.leaders?.[0]).map(x => { const y = x.leaders[0]; return [y.athlete?.shortName || y.athlete?.displayName || "", `${y.displayValue}${unit[x.name] ? " " + (y.displayValue === "1" ? unit[x.name].slice(0, -1) : unit[x.name]) : ""}`]; });
  // highlight clips play on ESPN's own page; ESPN takes each one down after a few days
  const clips = (sum.videos || []).map(v => ({ t: v.headline || "", s: v.duration || 0, u: v.links?.web?.href || "", x: Date.parse(v.timeRestrictions?.expirationDate || "") || 0 }))
    .filter(v => v.t && v.u.startsWith("https://www.espn.com/") && (!v.x || v.x > Date.now())).sort((a, b) => /game highlight/i.test(b.t) - /game highlight/i.test(a.t));
  const sides = [["away", comp.competitors?.find(c => c.homeAway === "away")], ["home", comp.competitors?.find(c => c.homeAway === "home")]].map(([k, c]) => box[k] && c ? { team: ab[c.team?.id], b: box[k] } : null);
  return { drives, plays, teams, scoring, stats, best, clips, sides, at: Date.now() };
}
async function pollDrives(force) {
  if (!S.B || (!document.querySelector(".drv") && !force) || document.visibilityState !== "visible") return;
  await driveOdds();
  const lv = S.B.games.filter(g => g.state === "in");
  await Promise.all(lv.map(async g => {
    try {
      const sum = await fetch(`${SITE.liveSummary}?event=${g.id}&t=${Date.now()}`).then(r => r.json());
      S.drv[g.id] = parseDrives(sum);
      const el = document.getElementById("drv-" + g.id);
      if (el) el.outerHTML = driveBox(g);
      const st = document.getElementById("story-" + g.id);
      if (st) st.outerHTML = storyBox(g);
    } catch (e) {}
  }));
}
const KLBL = { run: "Run", pass: "Pass", inc: "Incomplete", sack: "Sack", pen: "Penalty", to: "Turnover", score: "Score", kick: "Kick", other: "Play" };
function shortPlay(p) {
  const t = p.text.replace(/^.*the play was REVERSED\.\s*/is, "").replace(/^\([^)]*\)\s*/, "").replace(/\s*\([^)]*\)\.?$/, "").replace(/\s+/g, " ");
  return t.length > 90 ? t.slice(0, 88) + "…" : t;
}
const homeWP = (g, team, v) => team === g.home ? v : 1 - v;
function wpTag(g, p) {
  if (p.wp == null) return "";
  const who = p.team === g.away ? g.away : g.home;
  const v = homeWP(g, who, p.wp), dv = p.dwp == null ? null : (who === g.home ? p.dwp : -p.dwp);
  const big = dv != null && Math.abs(dv) >= 0.05;
  return ` <span class="wpd ${big ? "big" : ""}">${esc(who)} ${Math.round(v * 100)}%${dv != null && Math.round(dv * 100) ? ` (${dv > 0 ? "+" : ""}${Math.round(dv * 100)})` : ""}</span>`;
}
const flagChips = p => (p.flags || []).map(f => `<span class="pf f-${f.split(/[ -]/)[0].toLowerCase()}">${esc(f)}</span>`).join("");
function contrast(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || ""); if (!m) return "#fff";
  const n = parseInt(m[1], 16), l = (0.299 * (n >> 16) + 0.587 * (n >> 8 & 255) + 0.114 * (n & 255)) / 255;
  return l > 0.6 ? "#111" : "#fff";
}
function ezColors(T, team, fb) {
  const t = T?.[team] || {}, bg = t.color || fb || "#334";
  const alt = t.alt && t.alt.toLowerCase() !== bg.toLowerCase() ? t.alt : null;
  return { bg, ink: contrast(bg), alt };
}
function fieldSvg(g, D, dr, sit) {
  const C = COLORS(), L = LOGOS(), T = D.teams || {};
  const W = 380, EZ = 34, Y = W - 2 * EZ, sx = y => EZ + (Math.max(0, Math.min(100, y)) / 100) * Y;
  const ps = (dr?.plays || []).filter(p => p.x0 != null && p.x1 != null && p.kind !== "kick").slice(-8);
  const lane = 14, top = 20, H = Math.max(112, top + ps.length * lane + 22);
  const hz = ezColors(T, g.home, C[g.home]), az = ezColors(T, g.away, C[g.away]);
  const logo = t => T[t]?.logo || L[t];
  let s = `<svg class="field" viewBox="0 0 ${W} ${H}" role="img" aria-label="Field with this drive's plays">
    <defs><linearGradient id="turf-${g.id}" x1="0" x2="1"><stop offset="0" stop-color="#1d5a32"/><stop offset=".5" stop-color="#23693a"/><stop offset="1" stop-color="#1d5a32"/></linearGradient>
    <clipPath id="fc-${g.id}"><rect x="0" y="0" width="${W}" height="${H}" rx="9"/></clipPath></defs><g clip-path="url(#fc-${g.id})">
    <rect x="0" y="0" width="${W}" height="${H}" fill="url(#turf-${g.id})"/>`;
  for (let y = 0; y < 100; y += 10) if ((y / 10) % 2) s += `<rect x="${sx(y)}" y="0" width="${sx(y + 10) - sx(y)}" height="${H}" fill="rgba(255,255,255,.035)"/>`;
  const ez = (x, z, team, rot) => `<rect x="${x}" y="0" width="${EZ}" height="${H}" fill="${esc(z.bg)}"/>` +
    (z.alt ? `<rect x="${rot > 0 ? x + 2 : x + EZ - 4}" y="0" width="2" height="${H}" fill="${esc(z.alt)}" opacity=".9"/>` : "") +
    `<text x="${x + EZ / 2}" y="${H / 2}" class="ezt" fill="${z.ink}" transform="rotate(${rot} ${x + EZ / 2} ${H / 2})" textLength="${Math.min(H - 16, (T[team]?.name || team).length * 9)}" lengthAdjust="spacingAndGlyphs">${esc(T[team]?.name || team)}</text>`;
  s += ez(0, hz, g.home, -90) + ez(W - EZ, az, g.away, 90);
  s += `<line x1="${EZ}" y1="0" x2="${EZ}" y2="${H}" class="gl"/><line x1="${W - EZ}" y1="0" x2="${W - EZ}" y2="${H}" class="gl"/>`;
  for (let y = 5; y < 100; y += 5) s += `<line x1="${sx(y)}" y1="0" x2="${sx(y)}" y2="${H}" class="${y % 10 ? "yl5" : "yl"}"/>`;
  for (let y = 1; y < 100; y++) if (y % 5) s += `<line x1="${sx(y)}" y1="2" x2="${sx(y)}" y2="5" class="hm"/><line x1="${sx(y)}" y1="${H - 5}" x2="${sx(y)}" y2="${H - 2}" class="hm"/>`;
  for (let y = 10; y < 100; y += 10) s += `<text x="${sx(y)}" y="15" class="yn">${y <= 50 ? y : 100 - y}</text><text x="${sx(y)}" y="${H - 8}" class="yn">${y <= 50 ? y : 100 - y}</text>`;
  const mid = logo(g.home);
  if (mid) s += `<image href="${esc(mid)}" x="${sx(50) - 22}" y="${H / 2 - 22}" width="44" height="44" opacity=".22"/>`;
  if (sit?.x != null) {
    if (sit.rz) s += `<rect x="${sit.toRight ? sx(80) : sx(0)}" y="0" width="${sx(20) - sx(0)}" height="${H}" class="rzz"/>`;
    s += `<line x1="${sx(sit.x)}" y1="0" x2="${sx(sit.x)}" y2="${H}" class="los"/>`;
    if (sit.fd != null && sit.fd > 0 && sit.fd < 100) s += `<line x1="${sx(sit.fd)}" y1="0" x2="${sx(sit.fd)}" y2="${H}" class="fdl"/>`;
  }
  ps.forEach((p, i) => {
    const y = top + 4 + i * lane, a = sx(p.x0), b = sx(p.x1), dir = b >= a ? 1 : -1;
    s += `<line x1="${a}" y1="${y}" x2="${b}" y2="${y}" class="pl k-${p.kind}"/>`;
    s += Math.abs(b - a) > 4 ? `<path d="M${b} ${y} l${-6 * dir} -4 v8 z" class="ph k-${p.kind}"/>` : `<circle cx="${a}" cy="${y}" r="3" class="ph k-${p.kind}"/>`;
  });
  if (sit?.x != null) {
    const bl = logo(sit.team);
    s += `<g transform="translate(${sx(sit.x)} ${H - 22})"><ellipse rx="7.5" ry="4.5" class="ball"/><line x1="-3" x2="3" y1="0" y2="0" stroke="#fff" stroke-width="1"/></g>`;
    if (bl) s += `<image href="${esc(bl)}" x="${sx(sit.x) + (sit.toRight ? -26 : 10)}" y="${H - 31}" width="16" height="16"/>`;
  }
  return s + `</g></svg>`;
}
function winChart(g, D) {
  // x = play number, with older plays squeezed so the latest 30 plays get half the width
  let pts = D.plays.filter(p => p.wp != null);
  if (pts.length < 4) return "";
  const zoom = S.wz?.[g.id], qNow = pts[pts.length - 1].q;
  if (zoom) { const z = pts.filter(p => p.q === qNow); if (z.length >= 4) pts = z; }
  const n = pts.length, W = 340, H = 104, P = 24, R = 46;
  const k = n > 45 ? n - 30 : 0;   // Rick's idea: squeeze older plays, the last 30 get half the width
  const fx = i => !k ? i / Math.max(1, n - 1) : i <= k ? 0.5 * i / k : 0.5 + 0.5 * (i - k) / Math.max(1, n - 1 - k);
  const x = i => P + fx(i) * (W - P - R), y = v => 8 + (100 - v) / 100 * (H - 20);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.wp * 100).toFixed(1)}`).join("");
  // Kalshi price from our own checks, placed at the play nearest in time
  const ts = pts.map(p => p.t);
  const near = t => { let b = -1, bd = Infinity; ts.forEach((v, i) => { if (v && Math.abs(v - t) < bd) { bd = Math.abs(v - t); b = i; } }); return bd < 15 * 60000 ? b : -1; };
  const K = (g.hist || []).filter(r => r[3] != null && Date.parse(r[0]) > Date.parse(g.kickoff)).map(r => [near(Date.parse(r[0])), r[3]]).filter(k => k[0] >= 0);
  const kd = K.map(([i, v]) => `<circle cx="${x(i).toFixed(1)}" cy="${y(v).toFixed(1)}" r="2.2" class="kdot"/>`).join("");
  const grid = [25, 50, 75].map(v => `<line x1="${P}" x2="${W - R + 4}" y1="${y(v)}" y2="${y(v)}" class="cg"/><text x="2" y="${y(v) + 3}" class="ct">${v}%</text>`).join("");
  // quarter breaks
  let qs = "";
  pts.forEach((p, i) => { if (i && p.q !== pts[i - 1].q) qs += `<line x1="${x(i - .5)}" x2="${x(i - .5)}" y1="6" y2="${H - 10}" class="qb"/><text x="${x(i - .5) + 2}" y="${H - 2}" class="ct">${p.q >= 5 ? "OT" : "Q" + p.q}</text>`; });
  // big plays (10+ pt swings): biggest first, skip any that would sit within 12px of one already shown
  const keep = [];
  pts.map((p, i) => [Math.abs(p.dwp || 0), i]).filter(b => b[0] >= 0.10).sort((a, b) => b[0] - a[0])
    .forEach(([, i]) => { if (i < n - 1 && keep.every(j => Math.abs(x(j) - x(i)) >= 12)) keep.push(i); });
  const big = keep.map(i => `<circle cx="${x(i).toFixed(1)}" cy="${y(pts[i].wp * 100).toFixed(1)}" r="3.2" class="sdot"><title>${esc(pts[i].flags[0] || KLBL[pts[i].kind] || "Big play")}: ${esc(shortPlay(pts[i]))}</title></circle>`).join("");
  const last = pts[pts.length - 1], lv = Math.round(last.wp * 100), lk = K.length ? K[K.length - 1][1] : null;
  const now = `<circle cx="${x(n - 1)}" cy="${y(lv)}" r="4.5" class="nowd"/><text x="${x(n - 1) + 8}" y="${y(lv) + 4}" class="nowt">${lv}%</text>` +
    (lk != null ? `<text x="${x(n - 1) + 8}" y="${Math.min(H - 4, Math.max(10, y(lk) + 4 + (Math.abs(y(lk) - y(lv)) < 12 ? 12 : 0)))}" class="nowk">${Math.round(lk)}¢</text>` : "");
  return `<div class="wch"><div class="row tiny muted" style="margin:6px 0 2px;gap:6px"><span><b style="color:var(--ink)">${esc(g.home)} win chance</b> · <span style="color:var(--fair)">━</span> ESPN · <span class="kd">●</span> Kalshi price · <span class="sd">○</span> big play</span><span class="sp"></span><button class="zbtn" onclick="S.wz=S.wz||{};S.wz['${g.id}']=!S.wz['${g.id}'];render()">${zoom ? "Whole game" : "This quarter"}</button></div>
    <svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="ESPN win chance per play and Kalshi price">${grid}${qs}<path d="${line}" fill="none" stroke="var(--fair)" stroke-width="1.8" stroke-linejoin="round"/>${kd}${big}${now}</svg></div>`;
}
// slow, readable scroll (~25 px a second, set by text length); the start point follows the clock,
// so the 15-second refresh doesn't snap the ticker back to the beginning
function tickStyle(t) {
  const d = Math.max(40, Math.round(t.replace(/<[^>]*>/g, "").length * 0.32));
  return `animation-duration:${d}s;animation-delay:-${((Date.now() / 1000) % d).toFixed(1)}s`;
}
function clockSecs(c) { const m = /^(\d+):(\d+)$/.exec(c || ""); return m ? +m[1] * 60 + +m[2] : null; }
function toDots(n) { return n == null ? "" : `<span class="tos" title="${n} timeouts left">${[0, 1, 2].map(i => `<i class="${i < n ? "on" : ""}"></i>`).join("")}</span>`; }
function driveBox(g) {
  const D = S.drv[g.id];
  if (!D) return `<div class="drv" id="drv-${g.id}"><div class="tiny muted">Loading plays from ESPN…</div></div>`;
  const last = D.drives[D.drives.length - 1];
  const dr = last && last.plays.some(p => p.kind !== "kick") ? last : D.drives[D.drives.length - 2] || last;
  const real = D.plays.filter(p => p.kind !== "other" || p.text);
  const lp = real[real.length - 1];
  // where the ball is now: the last play's end spot, down and distance (ESPN)
  let sit = null;
  if (lp && lp.end.x != null) {
    const off = lp.end.team || g.possession || lp.team, toRight = off === g.home;   // home drives toward the away end zone (right)
    const dist = lp.end.dist, ytez = lp.end.ytez;
    sit = { x: lp.end.x, team: off, toRight, ytez, down: lp.end.down, dist,
      fd: dist && ytez > dist ? lp.end.x + (toRight ? dist : -dist) : null, rz: ytez > 0 && ytez <= 20 };
  }
  const dd = sit && sit.down >= 1 && sit.down <= 4 ? `${["", "1st", "2nd", "3rd", "4th"][sit.down]} & ${sit.ytez <= sit.dist ? "Goal" : sit.dist}` : (g.downDist || "");
  const spotTxt = sit && sit.ytez != null ? (sit.ytez === 50 ? "50" : sit.ytez < 50 ? `${sit.team === g.home ? g.away : g.home} ${sit.ytez}` : `${sit.team} ${100 - sit.ytez}`) : "";
  const sc = sit ? scoreChance(sit.ytez, sit.down, sit.dist) : null;
  const secs = clockSecs(g.clock), twoMin = (g.period === 2 || g.period >= 4) && secs != null && secs <= 120;
  const head = `<div class="drvh"><div class="row" style="gap:6px;flex-wrap:wrap"><b class="dd">${esc(dd || "Between plays")}</b>${spotTxt ? `<span class="small muted">at ${esc(spotTxt)}</span>` : ""}${sit ? `<span class="small muted">· ${esc(sit.team)} ball</span>` : ""}${sit?.rz ? `<span class="tag rz">Red zone</span>` : ""}${twoMin ? `<span class="tag twom">Two-minute drill</span>` : ""}</div>
    <div class="row tiny muted" style="gap:8px;flex-wrap:wrap;margin-top:3px">${g.toA != null ? `<span>${esc(g.away)} ${toDots(g.toA)}</span><span>${esc(g.home)} ${toDots(g.toH)}</span>` : ""}${sc ? `<span>This drive: <b style="color:var(--ink)">TD ${sc.td}%</b> · FG ${sc.fg}%</span>` : ""}<span class="sp"></span><span>${dr ? esc(`${dr.team} drive: ${dr.desc || dr.plays.length + " plays"}${dr.done && dr.result ? " · " + dr.result : ""}`) : ""}</span></div></div>`;
  // win % swings and price notes sit under the Price button (liveMoves), so the field stays about the game
  const wpT = (gg, p) => S.gt[g.id] === "px" ? wpTag(gg, p) : "";
  D.now = { rz: sit?.rz ? sit.team : null, secs };
  const recent = real.filter(p => p.kind !== "other").slice(-6).reverse();
  const tick = recent.map(p => `<span class="tk k-${p.kind}"><i></i><b>${esc(p.team)}</b> ${flagChips(p)}${esc(KLBL[p.kind])}${p.yds != null && /run|pass|sack|pen/.test(p.kind) ? ` ${p.yds > 0 ? "+" : ""}${p.yds}` : ""}: ${esc(shortPlay(p))}${wpT(g, p)}</span>`).join("");
  const id = "dl:" + g.id;
  const list = S.open.has(id) ? `<div class="drvl">${(dr?.plays || []).filter(p => shortPlay(p)).slice().reverse().map(p => `<div class="pp"><span class="dotk k-${p.kind}"></span><span class="tiny muted">Q${p.q} ${esc(p.clock)} · ${esc(p.dd || "")}${p.spot ? " at " + esc(p.spot) : ""}</span> ${flagChips(p)}<br><span class="small">${esc(shortPlay(p))}</span>${wpT(g, p)}</div>`).join("")}</div>` : "";
  return `<div class="drv" id="drv-${g.id}">${head}${fieldSvg(g, D, dr, sit)}
    <div class="legend tiny muted">${[["k-run", "Run"], ["k-pass", "Pass"], ["k-inc", "Incomplete"], ["k-sack", "Sack"], ["k-pen", "Penalty"], ["k-to", "Turnover"], ["fd", "1st down"], ["los", "Ball spot"]].map(([k, t]) => `<span><i class="lg ${k}"></i>${t}</span>`).join("")}</div>
    ${recent.length ? `<div class="ticker" onclick="toggle('${id}')"><div class="tkin" style="${tickStyle(tick)}">${tick}${tick}</div></div>` : ""}
    <div class="line u tiny" onclick="toggle('${id}')">${S.open.has(id) ? "Hide" : "Show"} every play this drive</div>${list}</div>`;
}

// a big win % swing on the last play, or a team in the red zone (the price usually moves)
function liveMoves(g) {
  const D = S.drv[g.id]; if (!D) return "";
  let ban = "";
  const sw = [...D.plays].reverse().find(p => p.dwp != null);
  if (sw && Math.abs(sw.dwp) >= 0.10 && Date.now() - (sw.t || 0) < 10 * 60000) {
    const gain = sw.dwp > 0 ? g.home : g.away, to = Math.round(homeWP(g, gain, sw.wp) * 100), from = Math.round(homeWP(g, gain, sw.wp - sw.dwp) * 100);
    const late = g.period >= 4 && D.now?.secs != null && D.now.secs < 600;
    ban += `<div class="dban swing"><b>Big swing: ${esc(gain)} ${from}% → ${to}%</b> on ${sw.flags[0] === "TD" ? "a touchdown" : "a " + esc((sw.flags[0] || KLBL[sw.kind] || "play").toLowerCase())}.${late ? ` <span class="muted">Late swings run ~${DS.lateSwing} pts high.</span>` : ""}</div>`;
  }
  if (D.now?.rz) {
    ban += `<div class="dban hold"><b>${esc(D.now.rz)} in the red zone.</b> Price usually moves ~${DS.rzMove}¢ by the end of the drive.</div>`;
  }
  return ban;
}

// ---------- tabs ----------
function filt(c) {
  const q = S.q.trim().toLowerCase();
  if (q && !(c.team.toLowerCase().includes(q) || (c.name || "").toLowerCase().includes(q) || c.opp.toLowerCase().includes(q))) return false;
  return true;
}
function banners(kind) {
  const ws = (S.B.banners?.windows || []).slice().reverse();
  return ws.map((w, i) => {
    const id = `win:${w.window}:${w.week}`;
    let h = `<div class="banner"><span class="u" onclick="toggle('${id}')">${esc(w.label)}</span>`;
    if (S.open.has(id)) h += `<div class="small" style="margin-top:6px">${w.games.map(x => `${ox(x.right ? "W" : "L")} ${bSc(x.final)} · ${esc(x.review)}${x.changes?.length ? `<br><span class="muted">${esc(x.changes.join(" · "))}</span>` : ""}`).join("<br>")}<div style="margin-top:6px"><b>Lesson:</b> ${esc(w.lesson)}</div></div>`;
    return h + `</div>`;
  }).join("");
}

// anything to buy, wait for or sell, right at the top of the Edge tab. Nothing there on a normal day.
function deals() {
  const pre = S.B.calls.filter(c => c.state === "pre" && filt(c));
  const vw = pre.filter(c => ["Value", "Wait"].includes(c.call)).sort((a, b) => rank(b.call) - rank(a.call) || b.edge - a.edge);
  const sells = pre.filter(c => callOf(c) === "Sell");
  const cards = l => l.map(c => betCard(c, { vs: 1 })).join("");
  return (vw.length ? `<h2>Best bets</h2>${cards(vw)}` : "") + (sells.length ? `<h2>Sell if you own it</h2>${cards(sells)}` : "");
}
// below the games: what is good only at the sportsbook, or how close the nearest Buy is
function dealsLater() {
  const pre = S.B.calls.filter(c => c.state === "pre"), hot = c => ["Value", "Wait"].includes(c.call);
  const bk = pre.filter(c => ["Value", "Wait"].includes(sbCall(c)) && !hot(c)).filter(filt).sort((a, b) => rank(sbCall(b)) - rank(sbCall(a)) || b.sb.edge - a.sb.edge);
  const near = pre.filter(c => c.edge != null).sort((a, b) => b.edge - a.edge)[0];
  const none = pre.length && !pre.some(hot) ? `<div class="quiet small"><b>Nothing to buy right now.</b> <span class="muted">${near ? `Closest: ${esc(near.team)} at ${ct(near.price)}, needs about ${Math.max(1, Math.ceil(15 - near.edge))}¢ lower. ` : ""}${esc(S.B.nextCheck || "")}</span></div>` : "";
  return (bk.length ? `<h2>Better at the sportsbook</h2><div class="glist">${bk.map(c => `<div class="grow g2" onclick="openGame('${esc(c.gameId)}')"><div class="tm">${badge(c.team, "sm")}<span class="nm">${esc(c.name || c.team)}</span><span class="sp"></span><span class="wpct">${wpc(c.fair)}%</span>${grd(gradeOf(c.fair), 1)}</div>${bookLine(c)}</div>`).join("")}</div>` : "") + none + oddsNote();
}
// Predictions record (Rick 2026-12-11 "make it the same" as the Edge): season right/wrong, then every week; tap a week for each game.
// Weeks before the app started are rebuilt picks (nflverse line + EPA). Picks only, no money.
// Rick 2026-12-13: this week's record updates as each game finishes (graded every run), shown next to the season
// Rick 2026-12-20: this week's and today's right/wrong by grade (A+, A, B, C, F) under the record
const GRS = ["A+", "A", "B", "C", "F"];
function grRec(list) {
  const c = {}; let w = 0, l = 0;
  list.forEach(e => { if (e.r !== "W" && e.r !== "L") return; const k = e.r === "W" ? 0 : 1; k ? l++ : w++; if (e.gr) (c[e.gr] = c[e.gr] || [0, 0])[k]++; });
  return { w, l, c, by: GRS.filter(g => c[g]).map(g => `${grd(g, 1)} ${rec2(c[g])}`).join(" · ") };
}
// the scoreboard at the very top of every tab: this week first and biggest (Rick 2026-12-27: "important to know how we are
// doing for the week at the top"), then today and the season, and wins by grade
// Rick 2026-12-29: one record box. Locks first; tap to see every Edge pick or every Predictions pick instead, each with this week,
// the season and week by week. Every grade always shows (0–0 too). The C + B column is never counted in the Locks record.
// Rick 2026-12-29: "leave the weekly and season count but move the rest": grades, week by week, the odds and the tests are on record.html
function weekCard() {
  const rows = [["🔒 Locks", S.B.labTrack], ["All Edge", S.B.edgeTrack]].filter(r => r[1]?.weeks?.length); if (!rows.length) return "";
  const left = S.B.games.filter(g => g.state !== "post").length, sum = w => grRec(w.flatMap(x => x.list || []));
  return `<div class="wkcard rcard"><div class="wkh">Week ${esc(S.B.week)} · ${left ? `${left} game${left === 1 ? "" : "s"} left` : "all games done"}<span class="sp"></span><a href="record.html">Track record ›</a></div>
    <table><tr><td></td><td>This week</td><td>Season</td></tr>${rows.map(([n, t]) => { const w = sum(t.weeks.filter(x => String(x.week) === String(S.B.week))), a = sum(t.weeks);
      return `<tr><th>${n}</th><td class="u" role="button" onclick="openPast()"><b>${rec2([w.w, w.l])}</b></td><td><b>${rec2([a.w, a.l])}</b>${a.w + a.l ? ` <span>${Math.round(100 * a.w / (a.w + a.l))}%</span>` : ""}</td></tr>`; }).join("")}</table></div>`;
}
function live() {
  const lv = bySlot(S.B.games.filter(g => g.state === "in"));
  const fin = S.B.games.filter(g => g.state === "post");
  const al = S.B.alerts || [];
  let h = `${myBets()}${weekCard()}<div class="ptitle">Live</div><div class="row"><div class="psub">${lv.length ? `${lv.length} game${lv.length > 1 ? "s" : ""} in progress` : `<b>No games live yet.</b> ${esc(nextKick() || "")}`}</div><span class="sp"></span><button class="btn" onclick="refreshNow(this)">↻ Refresh</button></div>
    ${lv.length ? `<div class="tiny muted" style="margin:-4px 0 8px">${S.scoreAt ? "Score live from ESPN · " : ""}Picks and prices ${esc(ago(S.B.generatedAt))}</div>` : ""}` + lockCards();
  if (al.length) h += `<h2>Live dip alerts</h2>${al.length ? al.map(a => `<div class="card bg-Value"><div class="row"><b>${esc(a.team)}</b><span class="small muted">${esc(a.game)}</span><span class="sp"></span><span class="hero" style="font-size:26px">${ct(a.price)}</span></div><div class="small"><b>+${ct(a.profit)} if it wins</b> · ${/^[ABCF]$/.test(a.confidence) ? `grade ${grd(a.confidence, 1)}` : esc(a.confidence)}</div><div class="why">${esc(a.why)}</div></div>`).join("") : NOREC(lv.length ? "" : S.B.nextCheck)}`;
  if (lv.length) h += `<h2>Live games</h2>${liveList(lv)}`;
  const dq = bySlot(weekSplit(S.B.games).due);
  if (dq.length) h += `<h2>Kicking off <span class="cnt">${dq.length}</span></h2><div class="glist">${dq.map(g => `<div class="gitem${S.open.has("g:" + g.id) ? " open" : ""}" id="gm-${esc(g.id)}">${gameRow(g)}</div>`).join("")}</div>`;
  if (fin.length) h += `<div style="margin-top:14px">${pastGames(fin)}</div>`;
  h += banners();   // how each window went: under the games, so live games come first
  return h;
}
function nextKick() {
  const n = S.B.games.filter(g => g.state === "pre" && !due(g)).sort((a, b) => a.kickoff.localeCompare(b.kickoff))[0];
  return n ? `Next kickoff: ${n.short} ${kick(n.kickoff)}` : "";
}

// ---------- combos ----------
// estimated combo quote vs legs multiplied (same as engine/config.combo_markup) — an estimate, check Robinhood
// review 2026-11-23: real combo quotes run ~26% above the legs multiplied (Kalshi, Sept 2026 report) -- learned from
// Rick's own Robinhood quotes (saved on this device), shrunk toward 26% until there are several
const MK0 = 1.26, MK_K = 5;
const quotes = () => { try { return JSON.parse(localStorage.getItem("quotes") || "[]"); } catch (e) { return []; } };
// Markup shrinks as the combo gets pricier (Rick's quote 2026-11-24: JAX+CIN+DAL legs 61.2¢, Robinhood 60.1¢).
// ~26% on 1¢ longshots, ~20% at 8¢, ~1.5% at 61¢; then scaled by real quotes (Rick's saved + the app's shared list).
const mkCurve = c => 1 + ((S.B?.comboMarkup || MK0) - 1) * Math.pow(1 - Math.min(99, Math.max(0, c)) / 100, 3);
const allQuotes = () => { const bq = S.B?.comboQuotes || []; return [...bq, ...quotes().filter(q => !bq.some(b => b.at === String(q.at).slice(0, 20) && b.quote === q.quote))].filter(x => x.legs > 0 && x.quote > 0); };
const mkFactor = () => { const q = allQuotes(); return q.length ? (MK_K + q.reduce((a, x) => a + x.quote / (x.legs * mkCurve(x.legs)), 0)) / (MK_K + q.length) : 1; };
const mkLearned = (c = 8) => mkCurve(c) * mkFactor();
const markup = (n, c = 8) => n < 2 ? 1 : Math.max(mkLearned(c), n <= 10 ? 1 : 1.22 * Math.pow(1.08, n - 10));
window.saveQuote = () => {
  const el = document.getElementById("rhq"), v = parseFloat(el?.value);
  if (!(v > 0 && v < 100) || !S.lastLegs) return;
  const q = quotes(), nq = { legs: S.lastLegs, quote: v, n: S.lastN, at: nowIso() };
  q.push(nq); syncSend({ op: "quote", quote: nq });
  try { localStorage.setItem("quotes", JSON.stringify(q.slice(-50))); } catch (e) {}
  render();
};
window.clearQuotes = () => { try { localStorage.removeItem("quotes"); } catch (e) {} render(); };
function comboTotals(legs) {
  const hit = legs.reduce((p, l) => p * l.fair / 100, 1) * 100;
  const cost = legs.reduce((p, l) => p * l.price / 100, 1) * 100;
  const mk = markup(legs.length, cost), est = cost * mk;
  return { hit, cost, est, mk, maxPay: hit - 2, edge: hit - 2 - est };
}
function tierTag(cost) {
  if (cost < 2) return `<span class="tag look">under 2¢ — look, don't buy</span>`;
  if (cost <= 15) return `<span class="tag good">good price</span>`;
  if (cost <= 20) return "";
  return `<span class="tag above">above your usual range</span>`;
}
function comboCard(cat, k, res, safe) {
  const ek = `${cat}-${k}`;
  const legs = S.comboEdits[ek] || res?.combo?.legs;
  if (!legs || !legs.length) {
    const cl = res?.closest;
    const hint = !res ? "" : res.note && !res.checked ? res.note : `Checked ${Number(res.checked || 0).toLocaleString()} combos across ${res.games} games${cl ? ` · closest miss ${ct1(cl.edge)}` : ""}`;
    return NOREC(hint);
  }
  const t = comboTotals(legs);
  const id = "cb:" + ek;
  const edit = S.open.has(id);
  const w = Math.min(100, t.est / Math.max(t.maxPay, t.est, 0.01) * 100), mx = Math.min(100, t.maxPay / Math.max(t.maxPay, t.est, 0.01) * 100);
  const vc = t.edge >= 3 ? "Value" : t.edge >= 0 ? "Wait" : "Pass";
  const vt = vc === "Value" ? `Buy if the combo costs ${ct1(t.maxPay)} or less` : vc === "Wait" ? `Skip: about a fair price, not a bargain` : `Don't buy: costs about ${ct1(-t.edge)} more than it's worth`;
  const vtS = safe && vc === "Wait" ? `About a fair price — OK if you want a likely winner. Pay ${ct1(t.maxPay)} or less` : vt;
  return `<div class="card bg-${vc}">
    <div class="row wrapr"><span class="pill c-${vc}">${legs.length} teams${S.comboEdits[ek] ? " · edited" : ""}</span><span class="sp"></span>${hitChip(t.hit)}${tierTag(t.est)}</div>
    <div class="verdict v-${vc}">${esc(vtS)}</div>
    ${big3(t.hit, t.est)}
    <div class="mpbar"><div class="cost ${t.est > t.maxPay ? "over" : ""}" style="width:${w}%"></div><div class="max" style="left:calc(${mx}% - 1px)"></div></div>
    <div class="small" style="margin-top:8px"><b>Pay no more than ${ct1(t.maxPay)} for the combo.</b> ${t.mk > 1 ? `<span class="muted">Teams' prices multiplied ${ct1(t.cost)} + about ${Math.round((t.mk - 1) * 100)}% Robinhood combo markup.</span>` : `<span class="muted">Teams' prices multiplied: ${ct1(t.cost)}.</span>`}</div>
    <div style="margin-top:8px">${legHead}${legs.map((l, i) => [l, i]).sort((x, y) => legRank(x[0], y[0])).map(([l, i]) => `<div class="leg lt" onclick="swapLeg('${ek}',${i})">${badge(l.team, "sm")}<div style="min-width:0"><b>${esc(l.team)}</b> <span class="small muted mu">${esc(MU(l))}${l.state === "in" ? " · live" : ""}</span></div><span class="sp"></span><span class="small muted">${pct(l.fair)}</span>${grd(gradeOf(l.fair), 1)}<span class="p">${ct(l.price)}</span>${edit && legs.length > 2 ? `<button class="x" onclick="event.stopPropagation();dropLeg('${ek}',${i})" aria-label="Remove">✕</button>` : ""}<div class="ltags">${(l.tags || []).map(x => `<span class="tag ${x === "Shoe-in" ? "shoe" : ""}">${esc(x === "Shoe-in" ? "Sure thing" : x)}</span>`).join("")}</div></div>`).join("")}</div>
    ${boughtBox({ kind: "combo", team: legs.map(l => l.team).join("+"), game: `${legs.length}-team combo`, legs: legs.map(l => ({ team: l.team, gameId: l.gameId })), grade: gradeOf(t.hit, COMBO_CUTS), price: t.est })}
    <div class="row" style="margin-top:10px"><button class="btn" onclick="toggle('${id}')">${edit ? "Done" : "Edit"}</button>${edit ? `<button class="btn" onclick="addLeg('${ek}')">+ Add leg</button>` : ""}${S.comboEdits[ek] ? `<button class="btn" onclick="resetCombo('${ek}')">Reset</button>` : ""}</div>
    ${edit ? `<div class="small muted" style="margin-top:8px">Pick any leg to swap it, ✕ to drop it, or add one. Any size from 2 legs.</div>` : ""}
  </div>`;
}
const comboLegs = (ek) => { const [cat, k] = ek.split("-"); return S.comboEdits[ek] || S.B.combos[cat][k]?.combo?.legs || S.B.combos[cat][k]?.closest?.legs || []; };
window.resetCombo = ek => { delete S.comboEdits[ek]; render(); };
window.dropLeg = (ek, i) => { const l = comboLegs(ek).slice(); l.splice(i, 1); S.comboEdits[ek] = l; render(); };
function legPicker(ek, i, title) {
  const legs = comboLegs(ek);
  const used = new Set(legs.map((l, j) => j === i ? null : l.gameId));
  const alts = (S.B.combos.pool || []).filter(l => !used.has(l.gameId)).sort(legRank);
  openModal(`<h2>${title}</h2>${alts.length ? alts.map((l, j) => `<div class="leg lt" onclick="pickLeg('${ek}',${i},${j})">${badge(l.team, "sm")}<div><b>${esc(l.team)}</b> <span class="small muted mu">${esc(MU(l))}</span>${nextTag(l.gameId)}</div><span class="sp"></span><span class="small muted">${pct(l.fair)}</span><span class="p">${ct(l.price)}</span><div class="ltags">${(l.tags || []).map(x => `<span class="tag">${esc(x)}</span>`).join("")}</div></div>`).join("") : NOREC("Every game is already in this combo")}`);
  window._alts = alts;
}
window.swapLeg = (ek, i) => legPicker(ek, i, `Swap leg ${i + 1}`);
window.addLeg = ek => legPicker(ek, -1, "Add a leg");
window.pickLeg = (ek, i, j) => {
  const legs = comboLegs(ek).slice();
  if (i < 0) legs.push(window._alts[j]); else legs[i] = window._alts[j];
  S.comboEdits[ek] = legs;
  closeModal(); render();
};
function comboSizes(cat) {
  return Object.keys(S.B.combos[cat] || {}).map(Number).sort((a, b) => a - b);
}
function bestSize(cat) {
  const r = S.B.combos[cat] || {};
  const found = comboSizes(cat).filter(k => r[k].combo);
  if (!found.length) return comboSizes(cat)[0];
  return found.sort((a, b) => r[b].combo.edge - r[a].combo.edge)[0];
}
window.setCombo = (cat, k) => { shutNext(); S.ccat = cat; if (k != null) S.csize[cat] = k; render(); };
// combo from watch-tag legs only: tested win % beats the price by 5c+ (info only, calls unchanged)
function watchCombo(k) {
  const W = S.B.combos.watch || {};
  const wk = W[String(k)] ? String(k) : Object.keys(W).filter(x => W[x]?.combo).sort((a, b) => b - a)[0];
  let h = `<h2>Watch-tag combo${wk ? ` — ${wk} legs` : ""}</h2><div class="small muted" style="margin:-4px 0 8px">Only legs whose tested win % beats their price by ${W.gap || 5}¢+ (watch tags), most likely to win first. Tags are info only — check the call on each leg.</div>`;
  h += wk ? `<div class="safehit"><b>${W[wk].est}%</b><span>our chance every leg wins · costs about ${W[wk].cost}¢</span></div>${comboCard("watch", wk, W[wk], true)}` : NOREC(`${W.legs || 0} leg${W.legs === 1 ? "" : "s"} win 5¢+ more than their price right now — need 2`);
  const N = S.B.combos.watchNext || {};
  const nk = Object.keys(N).filter(x => N[x]?.combo).sort((a, b) => b - a)[0];
  if (nk) h += `<h2 data-fold="closed" data-next="1">Next week (early) · watch-tag combo — ${nk} legs</h2><div class="small muted" style="margin:-4px 0 8px">Same rule on next week's early prices and injury reports. Early: news can still change these.</div><div class="safehit"><b>${N[nk].est}%</b><span>our chance every leg wins · costs about ${N[nk].cost}¢</span></div>${comboCard("watchNext", nk, N[nk], true)}`;
  return h;
}
const ctabTop = () => `<button class="${(S.ccat || "top") === "top" ? "on" : ""}" onclick="setCombo('top')">Top picks</button>`;

// combo badge: letter grade from its real hit chance + "1 in N"
const hitChip = hit => { const n = Math.max(1, Math.round(100 / Math.max(hit, 0.1))); return `${grd(gradeOf(hit, COMBO_CUTS))}<span class="cconf">${n <= 1 ? "Hits almost always" : `Hits about 1 in ${n}`}</span>`; };
// three big numbers on every combo: chance, cost, what $5 wins
function big3(hit, cost) {
  const n = cost > 0 ? Math.floor(500 / (cost + 2)) : 0;
  return `<div class="big3"><div><b>${pct(hit)}</b><span>hit chance</span></div><div><b>${ct1(cost)}</b><span>cost</span></div><div><b>${n ? "$" + n : "—"}</b><span>$5 wins</span></div></div>`;
}
const legHead = `<div class="leghead"><span>Team</span><span class="sp"></span><span>Our chance</span><span>Price</span></div>`;
const comboWarn = () => `<details class="quiet small warnfold"><summary><b>Check Robinhood's real price first</b></summary><div class="muted" style="margin-top:6px">Cheap combos there cost more than the teams' prices multiplied (we add about ${Math.round((markup(2, 8) - 1) * 100)}% at 8¢); pricey favorite combos are close to the product (your 60.1¢ JAX+CIN+DAL quote). Skip a combo if Robinhood's price is 10%+ above our cost.</div></details>${comboKey()}`;
// Rick 2026-11-26: one short line naming the combo's weakest leg, and what dropping or swapping it does
function weakLine(legs, pool) {
  if (!legs || legs.length < 2) return "";
  const k = legs.length, ch = l => l.est ?? l.fair, w = legs.slice().sort((a, b) => ch(a) - ch(b))[0];
  const tot = ls => { const lc = ls.reduce((a, l) => a * l.price / 100, 1) * 100; return [ls.reduce((a, l) => a * ch(l) / 100, 1) * 100, lc * markup(ls.length, lc)]; };
  const rest = legs.filter(l => l !== w), r1 = x => Math.round(x * 10) / 10;
  let t = `Weakest leg: <b>${esc(w.team)}</b> ${Math.round(ch(w))}%`;
  if (rest.length >= 2) { const [h, c] = tot(rest); t += ` · drop it: ${r1(h)}% for ${r1(c)}¢`; }
  const used = new Set(legs.map(l => l.gameId));
  const alt = (pool || []).filter(x => !used.has(x.gameId) && ch(x) > ch(w)).sort((a, b) => (ch(b) - ch(a)) || (a.price - b.price))[0];
  if (alt) { const [h, c] = tot([...rest, alt]); t += ` · swap for ${esc(alt.team)}: ${r1(h)}% for ${r1(c)}¢`; }
  return `<div class="tiny muted" style="margin-top:4px">${t}</div>`;
}
const legName = l => l.team + (l.pts ? ` ${l.pts > 0 ? "+" : "−"}${Math.abs(l.pts)}` : "");
function topCard(c, i, sk = "") {
  const id = `tc:${sk}:${i}`, o = foldOpen(id, false), held = heldTeams(betKey(c));      // not counting this very combo once it's bought
  const strip = `<div class="lstrip">${c.legs.slice().sort(legRank).map(l => `<span>${badge(l.team, "sm")}${esc(legName(l))}${l.lock ? " 🔒" : ""}</span>`).join("")}</div>`;
  const head = `<button class="cardh" onclick="foldCard('${id}', false)" aria-expanded="${o}"><b>${sk.endsWith("p") ? `${c.size}-team parlay` : `#${i + 1} · ${c.size} teams`}</b><span class="sp"></span>${hitChip(c.hit)}<span class="fchev"></span></button>`;
  const buy = boughtBox({ kind: "combo", team: c.legs.map(legName).join(c.legs.some(l => l.pts) ? ", " : "+"), game: `${c.size}-team combo`, legs: c.legs.map(l => ({ team: l.team, gameId: l.gameId, ...(l.pts ? { pts: l.pts } : {}) })), grade: gradeOf(c.hit, COMBO_CUTS), price: c.cost });
  if (!o) return `<div class="card folded">${head}${big3(c.hit, c.cost)}${strip}${buy}<button class="showmore" onclick="foldCard('${id}', false)">Show teams &amp; details</button></div>`;
  return `<div class="card open">
    ${head}
    ${big3(c.hit, c.cost)}
    <div class="tiny muted">${c.hit >= c.cost + 2 ? `Our chance beats the cost by ${(c.hit - c.cost).toFixed(1)}¢` : c.hit >= c.cost ? "About a fair price" : `Costs ${(c.cost - c.hit).toFixed(1)}¢ more than our chance`}${c.cost > 10 ? " · over 10¢: not a bonus bet" : ""}${c.reused ? ` · shares ${c.reused} game${c.reused > 1 ? "s" : ""} with a pick above` : ""}</div>
    ${bonusLine(c.hit, c.cost)}
    ${c.allFav ? `<div class="tiny muted" style="margin-top:4px">All favorites instead: ${pct(c.allFav.hit)} for ${ct1(c.allFav.cost)}</div>` : ""}
    ${c.legs.some(l => l.pts) ? `<div class="tiny muted" style="margin-top:4px">+${c.legs.find(l => l.pts).pts} means the team wins, or loses by ${Math.floor(c.legs.find(l => l.pts).pts)} or less. On Robinhood it can show as No on the other team winning by more than ${c.legs.find(l => l.pts).pts}.</div>` : weakLine(c.legs, buildLegs(/^(nextWeek|mineNext)/.test(sk) ? S.B.nextWeek : S.B.games))}
    ${buy}
    <div style="margin-top:8px">${legHead}${c.legs.slice().sort(legRank).map(l => `<div class="leg lt">${badge(l.team, "sm")}<div style="min-width:0"><b>${esc(legName(l))}</b> <span class="small muted mu">${esc(MU(l))}</span>${nextTag(l.gameId)}${l.dog ? ` <span class="tag look">underdog</span>` : ""}${c.mid === l.team ? ` <span class="tag info">mid-tier</span>` : ""}</div><span class="sp"></span><span class="small muted">${wpc(l.est)}%</span>${grd(gradeOf(l.est), 1)}<span class="p">${ct(l.price)}</span><div class="ltags">${l.lock ? `<span class="tag info">🔒 Lock</span>` : ""}${l.edge != null ? `<span class="tag ${l.agree ? "info" : "look"}">Edge ${wpc(l.edge)}%${l.agree ? "" : " · picks the other team"}</span>` : ""}${heldN(held, l) ? `<span class="tag">in your bets</span>` : held[l.gameId] ? `<span class="tag look">against your bet</span>` : ""}${l.uses > 1 ? `<span class="tag">in ${l.uses} of these</span>` : ""}${(l.why || []).map(x => `<span class="tag info">${esc(x)}</span>`).join("")}</div></div>`).join("")}</div>
  </div>`;
}
// ---------- build your own combo: Rick taps teams, we analyze it (all in the browser, from the board) ----------
const lsGet = k => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} };
// same leg estimate as the Top picks (engine/topcombos.legs_for): our fair + best value tag, fades move value to the other side
function buildLegs(gl) {
  const E = S.B.watch?.edges || {}, out = [];
  for (const g of gl || []) {
    if (g.state !== "pre") continue;
    const T = [g.teams.away, g.teams.home], adj = {}, good = {}, why = {};
    for (const c of T) { adj[c.team] = 0; good[c.team] = 0; why[c.team] = []; }
    for (const w of g.watch || []) {
      if (w.kind === "caution" || w.kind === "info") continue;
      const e = E[w.tag] || 0, o = T.find(c => c.team !== w.team)?.team;
      if (w.kind === "fade") { adj[w.team] -= e; if (o) { adj[o] += e; why[o].push(`${w.team} ${w.tag.toLowerCase()}`); } }
      else if (w.team in good) { good[w.team] = Math.max(good[w.team], e); why[w.team].push(w.tag); }
    }
    for (const c of T) {
      if (!c.price || c.fair == null || c.price < 3 || c.price > 97) continue;
      out.push({ gameId: g.id, team: c.team, opp: c.opp, price: c.price, fair: c.fair, call: callOf(c), why: why[c.team], plus: c.plus,
        est: Math.max(1, Math.min(97, Math.round(c.fair * 10) / 10)) });   // tags shown, never added
    }
  }
  return out;
}
// Rick 2026-12-13: Combos always opens on this week; next week only when you tap it (never remembered or auto-switched)
const sbbInit = () => { if (!S.sbb) { const b = lsGet("sbBld"); S.sbb = b && b.week === "games" ? b : { week: "games", sel: {} }; } return S.sbb; };
const bldInit = () => { if (!S.bld) { const b = lsGet("bld"); S.bld = b && b.week === "thisWeek" ? b : { week: "thisWeek", sel: {} }; } return S.bld; };
window.buildWeek = w => { S.bld = { week: w, sel: {} }; lsSet("bld", S.bld); render(); };
window.buildTap = (gid, team) => { const s = S.bld.sel; s[gid] === team ? delete s[gid] : s[gid] = team; lsSet("bld", S.bld); render(); };
// Rick 2026-11-24: every combo list best to worst — win chance first, then cheaper
const legRank = (x, y) => ((y.est ?? y.fair) - (x.est ?? x.fair)) || (x.price - y.price);
const comboRank = (x, y) => (y.hit - x.hit) || (x.cost - y.cost);
// Rick 2026-11-24: one-tap combos. "A" = every A-graded team (75%+ to win).
// "AB" = every A and B team (60%+), no cap. Legs are listed best to worst.
function gradePick(pool, mode) {
  const ok = mode === "A+" ? ["A+"] : mode === "A" ? ["A+", "A"] : ["A+", "A", "B"];
  return pool.filter(l => ok.includes(gradeOf(l.est))).sort(legRank);
}
window.buildGrade = mode => {
  bldInit();
  const legsOf = w => buildLegs(w === "nextWeek" ? S.B.nextWeek : S.B.games);
  if (S.ccat !== "build") S.bld.week = "thisWeek";   // next week only when he tapped it in the builder
  let pick = gradePick(legsOf(S.bld.week), mode);
  if (mode === "A+" && pick.length < 3) {   // Rick 2026-11-24: A+ combo is at least 3 teams; fill with the next most likely
    const used = new Set(pick.map(l => l.gameId));
    for (const l of legsOf(S.bld.week).sort(legRank)) { if (pick.length >= 3) break; if (!used.has(l.gameId)) { pick.push(l); used.add(l.gameId); } }
  }
  S.bld.sel = {};
  for (const l of pick) S.bld.sel[l.gameId] = l.team;
  lsSet("bld", S.bld); S.ccat = "build"; render(); window.scrollTo(0, 0);
};
window.buildClear = () => { S.bld.sel = {}; lsSet("bld", S.bld); render(); };
window.buildSwap = (gid, ngid, team) => { delete S.bld.sel[gid]; S.bld.sel[ngid] = team; lsSet("bld", S.bld); render(); };
function buildView() {
  bldInit();
  const B = S.bld, gl = B.week === "nextWeek" ? S.B.nextWeek : S.B.games;
  const pool = buildLegs(gl), by = Object.fromEntries(pool.map(l => [l.gameId + "|" + l.team, l]));
  for (const gid of Object.keys(B.sel)) if (!by[gid + "|" + B.sel[gid]]) delete B.sel[gid];   // game started or no price
  const legs = Object.entries(B.sel).map(([gid, t]) => by[gid + "|" + t]).sort(legRank);
  let h = `<div class="ptitle">Combos</div><div class="psub">Build your own · tap a team in each game you want</div>${comboTabs("build")}${comboWarn()}
    <div class="ctabs" style="margin-top:6px"><button class="${B.week === "thisWeek" ? "on" : ""}" onclick="buildWeek('thisWeek')">This week</button><button class="${B.week === "nextWeek" ? "on" : ""}" onclick="buildWeek('nextWeek')">Next week (early)</button></div>`;
  h += buildAnalysis(legs, pool);
  const best = g => Math.max(...pool.filter(l => l.gameId === g.id).map(l => l.est));
  const games = (gl || []).filter(g => pool.some(l => l.gameId === g.id)).sort((x, y) => best(y) - best(x));
  const nAp = gradePick(pool, "A+").length, nA = gradePick(pool, "A").length, nAB = gradePick(pool, "AB").length;
  h += `${gradeBtns('buildGrade', [nAp, nA, nAB])}<div class="tiny muted">Tap a grade to pick all those teams. A+ adds the next best until there are 3.</div>${nA ? "" : `<div class="tiny muted">No team is graded A ${B.week === "nextWeek" ? "next week" : "in the games left this week"}.</div>`}`;
  h += `<h2>Pick teams <span class="cnt">${games.length}</span></h2>`;
  if (!games.length) return h + NOREC(B.week === "nextWeek" ? "Kalshi hasn't listed next week's games yet" : "No upcoming games with prices right now");
  const btn = (g, c) => {
    const l = by[g.id + "|" + c.team];
    if (!l) return `<button class="bt" disabled>${esc(c.team)}<span>no price</span></button>`;
    return `<button class="bt ${B.sel[g.id] === c.team ? "on" : ""}" onclick="buildTap('${esc(g.id)}','${esc(c.team)}')">${badge(c.team, "sm")}<b>${esc(c.team)}</b>${grd(gradeOf(l.est), 1)}<span>${ct(l.price)} · wins ${wpc(l.est)}%</span></button>`;
  };
  h += `<div class="card" style="padding:8px">${games.map(g => `<div class="bpair"><div class="tiny muted">${esc(g.short || "")} · ${esc(kick(g.kickoff))}</div><div class="brow">${btn(g, g.teams.away)}${btn(g, g.teams.home)}</div></div>`).join("")}</div>`;
  h += `<div class="tiny muted" style="margin-top:8px">Win chance = our fair value, same as Top picks (watch tags are shown, not added). Info only: check each leg's Buy/Wait/Pass, and Robinhood's real combo price.</div>`;
  return h;
}
function buildAnalysis(legs, pool) {
  if (legs.length < 2) return `<div class="card"><div class="small"><b>${legs.length ? "Pick at least one more team." : "Tap teams below to build a combo."}</b> <span class="muted">We'll show the chance it hits, what it costs, what $5 wins, weak legs and better swaps.</span></div></div>`;
  const k = legs.length, prod = f => legs.reduce((a, l) => a * f(l) / 100, 1) * 100;
  const hit = prod(l => l.est), legsCost = prod(l => l.price), cost = legsCost * markup(k, legsCost);
  S.lastLegs = legsCost; S.lastN = k;
  const r1 = x => Math.round(x * 10) / 10;
  // one line per leg that has a problem; Pass/Sell only flagged this week (next week's early calls are mostly Pass)
  const flags = [], bad = new Set(), early = S.bld.week === "nextWeek";
  for (const l of legs) {
    const why = [];
    if (l.est < 45) why.push("weak leg, one loss sinks the combo");
    else if (l.est < l.price - 2) why.push(`costs more than its chance (${ct(l.price)})`);
    if (l.price < 50 && l.est < 50) why.push("underdog we don't expect to win");
    if (!early && (l.call === "Pass" || l.call === "Sell")) why.push(`${LBL(l.call)} on its own`);
    if (l.est < 45 || l.est < l.price - 2) bad.add(l);
    if (why.length) flags.push(`<b>${esc(l.team)}</b> ${Math.round(l.est)}%: ${why.join(", ")}`);
  }
  // swaps: for each problem leg, the open leg that best improves chance + value (like Top picks); stay under 10c when you were
  const used = new Set(legs.map(l => l.gameId)), cap = cost <= 10 ? 10 : Infinity;
  const score = (h, c) => (h - c) + 0.15 * h;
  const swaps = [];
  for (const l of [...bad].sort((a, b) => a.est - b.est)) {
    const find = lim => {
      let best = null;
      for (const x of pool) {
        if (used.has(x.gameId) || x.est < 55 || x.est < x.price - 2 || swaps.some(s => s.alt.gameId === x.gameId)) continue;
        const nh = hit / l.est * x.est, nc = cost / l.price * x.price;
        if (nc > lim) continue;
        const sc = score(nh, nc);
        if (sc > score(hit, cost) && (!best || sc > best.sc)) best = { alt: x, nh, nc, sc };
      }
      return best;
    };
    const best = find(cap) || find(Infinity);
    if (best) swaps.push({ l, alt: best.alt, txt: `Swap <b>${esc(l.team)}</b> → <b>${esc(best.alt.team)}</b> (${ct(best.alt.price)}, wins ${Math.round(best.alt.est)}%): chance ${r1(hit)}% → ${r1(best.nh)}%, cost ${r1(cost)}¢ → ${r1(best.nc)}¢${best.nc > 10 && cost <= 10 ? " (over 10¢)" : ""}` });
  }
  const verdict = hit >= cost + 2 ? `<span style="color:var(--good)">Our chance beats the cost by ${r1(hit - cost)}¢</span>` : hit >= cost ? "About a fair price" : `<span style="color:var(--bad)">Costs ${r1(cost - hit)}¢ more than our chance</span>`;
  return `<div class="card">
    <div class="row"><b>${k}-team combo</b><span class="sp"></span>${hitChip(hit)}</div>
    ${big3(hit, cost)}
    ${bonusLine(hit, cost)}
    <div class="tiny muted">${verdict} · teams' prices multiplied ${r1(legsCost)}¢ + about ${Math.round((markup(k, legsCost) - 1) * 100)}% Robinhood markup${cost > 10 ? " · over 10¢: not a bonus bet" : ""}</div>
    <div style="margin-top:8px">${legHead}${legs.map(l => `<div class="leg lt">${badge(l.team, "sm")}<div style="min-width:0"><b>${esc(l.team)}</b> <span class="small muted mu">${esc(MU(l))}</span>${nextTag(l.gameId)} <span class="small" style="color:var(--${{ Value: "good", Wait: "wait", Pass: "bad", Sell: "sell" }[l.call] || "muted"})">${esc(LBL(l.call) || "")}</span></div><span class="sp"></span><span class="small muted">${wpc(l.est)}%</span>${grd(gradeOf(l.est), 1)}<span class="p">${ct(l.price)}</span><button class="x" onclick="buildTap('${esc(l.gameId)}','${esc(l.team)}')" aria-label="Remove">✕</button><div class="ltags">${l.why.map(x => `<span class="tag info">${esc(x)}</span>`).join("")}</div></div>`).join("")}</div>
    ${weakLine(legs, pool)}
    ${flags.length ? `<div class="small" style="margin-top:8px"><b>Watch out</b>${flags.map(f => `<div class="tiny" style="margin-top:3px">⚠ ${f}</div>`).join("")}</div>` : `<div class="small" style="margin-top:8px;color:var(--good)">No weak legs: every leg is 45%+ and priced at or under its chance.</div>`}${early ? `<div class="tiny muted" style="margin-top:4px">Next week's prices are early: news can still move them.</div>` : ""}
    ${swaps.length ? `<div class="small" style="margin-top:8px"><b>Better swaps</b>${swaps.map(s => `<div class="tiny" style="margin-top:3px">${s.txt} <button class="btn sm" onclick="buildSwap('${esc(s.l.gameId)}','${esc(s.alt.gameId)}','${esc(s.alt.team)}')">Swap</button></div>`).join("")}</div>` : ""}
    <div class="small" style="margin-top:10px"><b>Robinhood's real price?</b> <span class="muted">Type the combo quote you see and we learn the true markup.</span>
      <div class="row" style="margin-top:6px;gap:6px"><input id="rhq" type="number" inputmode="decimal" step="0.1" min="0.1" max="99" placeholder="e.g. 11.5" style="width:90px">¢ <button class="btn sm" onclick="saveQuote()">Save</button></div>
      <div class="tiny muted" style="margin-top:4px">Markup now: +${Math.round((mkLearned(8) - 1) * 100)}% on an 8¢ combo, +${Math.round((mkLearned(60) - 1) * 100)}% on a 60¢ one ${quotes().length ? `from your ${quotes().length} quote${quotes().length > 1 ? "s" : ""} (<a href="#" onclick="event.preventDefault();clearQuotes()">reset</a>)` : "(starting estimate)"}.</div></div>
    <div class="row" style="margin-top:10px;align-items:flex-end;gap:8px">${boughtBox({ kind: "combo", team: legs.map(l => l.team).join("+"), game: `${k}-team combo`, legs: legs.map(l => ({ team: l.team, gameId: l.gameId })), grade: gradeOf(hit, COMBO_CUTS), price: cost })}<button class="btn" onclick="buildClear()">Clear</button></div>
  </div>`;
}
// Rick 2026-12-29: "make the combo buttons look better, they are too big and look sloppy": one slim row, the same on every Combos page
const gradeBtns = (fn, n, first = `<span>All my</span>`) => `<div class="gfill">${first}${[["A+", grd("A+", 1)], ["A", grd("A", 1)], ["AB", grd("A", 1) + grd("B", 1)]].map(([m, b], i) => `<button type="button" aria-label="Combo of all ${m === "AB" ? "A and B" : m} picks, ${n[i]} teams"${n[i] >= (i === 2 ? 2 : 1) ? "" : " disabled"} onclick="${fn}('${m}')">${b}<b>${n[i]}</b></button>`).join("")}</div>`;
const comboTabs = cat => `<div class="ctabs">${ctabTop()}<button class="${cat === "build" ? "on" : ""}" onclick="setCombo('build')">Build</button><button class="${cat === "standard" ? "on" : ""}" onclick="setCombo('standard')">All games</button><button class="${cat === "combined" ? "on" : ""}" onclick="setCombo('combined')">Drops</button><button class="${cat === "sb" ? "on" : ""}" onclick="setCombo('sb')">Book</button></div>`;
// ---------- 3 to 6-team parlays (engine/parlays.py): strongest or spread out (Rick 2026-12-28) ----------
// one small tab per ticket, one ticket on screen (Rick 2026-12-28: "different tabs for each one inside ... neat and easy to read")
S.ptab = {};
window.setTicket = (k, i) => { S.ptab[k] = i; render(); };
function ticketTabs(cs, sk) {
  const par = sk.endsWith("p"), i = Math.min(S.ptab[sk] || 0, cs.length - 1);
  if (cs.length < 2) return topCard(cs[0], 0, sk);
  return `<div class="k-ttabs" role="group" aria-label="Tickets">${cs.map((c, j) => `<button class="${i === j ? "on" : ""}" aria-pressed="${i === j}" onclick="setTicket('${sk}',${j})"><b>${par ? `${c.size} teams` : `#${j + 1}`}</b><span>${pct(c.hit)}</span></button>`).join("")}</div>${topCard(cs[i], i, sk)}`;
}
// ---------- Build a parlay (Rick 2026-12-28): how many tickets, how many teams in each, spread out like engine/parlays.py cap_set ----------
const PB_MAX = 6, PB_TEAMS = 10;
const pbGames = w => (w === "nextWeek" ? S.B.nextWeek : S.B.games) || [];
function parLegs(w) {
  const by = Object.fromEntries(pbGames(w).map(g => [g.id, g]));
  return buildLegs(pbGames(w)).filter(l => l.est >= 50).map(l => {
    const X = by[l.gameId].edge, e = X?.chance == null ? null : edgeP(X, l.team), agree = e != null && X.pick === l.team;
    return { ...l, edge: e, agree, lock: agree && Math.min(e, l.est) >= 75, rank: (l.est + (e ?? l.est)) / 2, dog: l.price < 50 };
  }).sort((a, b) => b.rank - a.rank).filter((l, i, a) => a.findIndex(x => x.gameId === l.gameId) === i);
}
// Rick 2026-12-31: a new combo should look at his open bets and "find something different". {gameId: {team: how many open bets it is in}}
function heldTeams(not) {
  const h = {};
  for (const b of bets()) {
    if (b.result !== "open" || (not && betKey(b) === not)) continue;
    for (const l of b.legs?.length ? b.legs : [b]) if (l.gameId) { const g = h[l.gameId] ||= {}; g[l.team] = (g[l.team] || 0) + 1; }
  }
  return h;
}
const heldN = (h, l) => h[l.gameId]?.[l.team] || 0;
// never the other side of a team he already has: one of the two bets would be sure to lose
const pbLegs = P => { const L = parLegs(P.week), h = P.mine ? heldTeams() : {}; return L.filter(l => !h[l.gameId] || heldN(h, l)); };
// Rick 2026-12-28: a team must not be "spread through multiple tickets too many times". No team, Lock or not, is in more than 2 tickets
// (1 when he asks for only 2 tickets). Same rule as engine/parlays.py cap_set, change both together. Smallest ticket is filled first (as tested).
// Order: Locks, then the least-used good teams, then other teams both tabs pick; a team repeats more only when the games run out
// held: teams in his open bets come last, so they only fill in when the new teams run out (the 2-ticket limit still holds)
function spreadTickets(legs, sizes, held = {}) {
  const used = {}, seen = new Set(), out = [], cap = sizes.length === 2 ? 1 : 2;
  const key = t => t.map(l => l.gameId).sort().join();
  const any = Object.keys(held).length, turn = l => { const h = heldN(held, l); return (any && (used[l.gameId] || 0) >= cap ? 200 : 0) + (h ? 100 + 10 * h + turn0(l) / 10 : turn0(l)); };
  const turn0 = l => { const u = used[l.gameId] || 0, good = l.agree && Math.min(l.edge, l.est) >= 55;
    return u < cap && good ? (l.lock ? 0 : u) : u < cap && l.agree ? 10 + u : (good ? 20 : l.agree ? 30 : 40) + u; };
  for (const [k, at] of sizes.map((k, at) => [k, at]).sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
    if (legs.length < k) continue;
    const order = legs.slice().sort((a, b) => turn(a) - turn(b) || b.rank - a.rank);
    let t = order.slice(0, k);
    for (let i = k - 1; i >= 0 && seen.has(key(t)); i--) for (const x of order.slice(k)) { const u = order.slice(0, k); u[i] = x; if (!seen.has(key(u))) { t = u; break; } }
    if (seen.has(key(t))) continue;
    seen.add(key(t)); for (const l of t) used[l.gameId] = (used[l.gameId] || 0) + 1;
    out.push([at, t]);
  }
  return out.sort((a, b) => a[0] - b[0]).map(x => x[1]);
}
// Rick 2026-12-29: whatever helps the odds. Every team but a Lock gets +7.5 (engine/points.py: hits far more often, pays less)
const plusLeg = l => ({ ...l, est: l.plus.est, price: l.plus.price, pts: l.plus.pts, dog: false });
const givePoints = ts => ts.map(t => t.map(l => l.plus && !l.lock ? plusLeg(l) : l));
const pbTickets = P => { const ts = spreadTickets(pbLegs(P), P.sizes, P.mine ? heldTeams() : {}); return P.pts ? givePoints(ts) : ts; };
function ticketCards(ts) {
  const n = {}; for (const t of ts) for (const l of t) n[l.gameId] = (n[l.gameId] || 0) + 1;
  return ts.map(t => { const hit = t.reduce((a, l) => a * l.est / 100, 1) * 100, lc = t.reduce((a, l) => a * l.price / 100, 1) * 100;
    return { size: t.length, hit, cost: lc * markup(t.length, lc), legs: t.map(l => ({ ...l, uses: n[l.gameId] })) }; });
}
// chance at least one ticket hits, counting shared teams once
function anyHits(ts) {
  let tot = 0;
  for (let m = 1; m < 1 << ts.length; m++) { const legs = {}; let sign = -1; ts.forEach((t, i) => { if (m >> i & 1) { sign = -sign; for (const l of t) legs[l.gameId + l.team] = l.est / 100; } }); tot += sign * Object.values(legs).reduce((a, x) => a * x, 1); }
  return 100 * tot;
}
const repeats = cs => { const n = {}; for (const c of cs) for (const l of c.legs) (n[l.team] = n[l.team] || { t: 0, lock: l.lock }).t++;
  return Object.entries(n).filter(e => e[1].t > 1).sort((a, b) => b[1].t - a[1].t).map(([t, v]) => `${esc(t)}${v.lock ? " 🔒" : ""} ×${v.t}`).join(", "); };
const reuse = cs => { const n = {}; for (const c of cs) for (const l of c.legs) n[l.team] = (n[l.team] || 0) + 1; const most = Math.max(...Object.values(n));
  return most === 1 ? "No team is used twice" : most === 2 && cs.length > 2 ? "No team is in more than 2 tickets" : `Repeated: ${repeats(cs)}`; };
// which of his own teams are in these tickets, in one line
const heldLine = (cs, h) => { const t = [...new Set(cs.flatMap(c => c.legs).filter(l => heldN(h, l)).map(l => l.team))], x = [...new Set(cs.flatMap(c => c.legs).filter(l => h[l.gameId] && !heldN(h, l)).map(l => l.team))];
  return (t.length ? `Already in your bets: <b>${t.map(esc).join(", ")}</b>.` : x.length ? "" : "✓ All new teams, none from your bets.") + (x.length ? ` Against your bets: <b>${x.map(esc).join(", ")}</b>.` : ""); };
window.openPB = () => {
  const n = w => parLegs(w).length, saved = lsGet("pbSizes");
  // next week only when he taps it, or when this week has no parlay left to build
  S.pb = { week: n("thisWeek") < 2 && n("nextWeek") >= 2 ? "nextWeek" : "thisWeek", sizes: Array.isArray(saved) && saved.length ? saved.slice(0, PB_MAX) : [3, 4, 5], pts: lsGet("pbPts") === true, mine: lsGet("pbMine") !== false };
  drawPB();
};
window.pbWeek = w => { S.pb.week = w; drawPB(); };
window.pbMine = on => { S.pb.mine = on; drawPB(); };
window.pbPts = on => { S.pb.pts = on; drawPB(); };
window.pbCount = n => { const z = S.pb.sizes; while (z.length < n) z.push(z[z.length - 1] || 3); z.length = n; drawPB(); };
window.pbSize = (i, d) => { S.pb.sizes[i] += d; drawPB(); };
function drawPB() {
  const P = S.pb, H = heldTeams(), mine = parLegs(P.week).some(l => H[l.gameId]), legs = pbLegs(P), max = Math.min(PB_TEAMS, legs.length);
  P.sizes = P.sizes.map(k => Math.max(2, max >= 2 ? Math.min(k, max) : k));
  const canPts = legs.some(l => l.plus && !l.lock); if (!canPts) P.pts = false;
  const cs = max >= 2 ? ticketCards(pbTickets(P)) : [], same = cs.length === P.sizes.length;
  const wk = (w, l) => { const n = parLegs(w).length; return `<button class="${P.week === w ? "on" : ""}" aria-pressed="${P.week === w}" ${n < 2 ? "disabled" : ""} onclick="pbWeek('${w}')">${l}<i>${n} game${n === 1 ? "" : "s"} left</i></button>`; };
  openModal(`<div class="k-pbt">Build a parlay</div>
    <div class="gtabs k-pbw" role="group" aria-label="Week">${wk("thisWeek", "This week")}${wk("nextWeek", "Next week")}</div>
    ${max < 2 ? NOREC("Not enough games with prices yet") : `<div class="k-pbl">How many tickets?</div>
    <div class="k-pbn" role="group" aria-label="Tickets">${Array.from({ length: PB_MAX }, (_, i) => `<button class="${P.sizes.length === i + 1 ? "on" : ""}" aria-pressed="${P.sizes.length === i + 1}" onclick="pbCount(${i + 1})">${i + 1}</button>`).join("")}</div>
    <div class="k-pbl">Type of bet</div>
    <div class="gtabs k-pbw" role="group" aria-label="Type of bet"><button class="${P.pts ? "" : "on"}" aria-pressed="${!P.pts}" onclick="pbPts(false)">To win<i>pays more</i></button><button class="${P.pts ? "on" : ""}" aria-pressed="${!!P.pts}" ${canPts ? "" : "disabled"} onclick="pbPts(true)">+7.5 points<i>${canPts ? "hits more" : "no prices yet"}</i></button></div>
    ${P.pts ? `<div class="small muted" style="margin-top:6px">Teams can lose by 7 and still count. Locks, and teams with no price for it yet, stay as wins.</div>` : ""}
    ${mine ? `<div class="k-pbl">Teams you already bet on</div>
    <div class="gtabs k-pbw" role="group" aria-label="Teams you already bet on"><button class="${P.mine ? "on" : ""}" aria-pressed="${!!P.mine}" onclick="pbMine(true)">Use new teams<i>spreads your risk</i></button><button class="${P.mine ? "" : "on"}" aria-pressed="${!P.mine}" onclick="pbMine(false)">Use any team<i>best chance</i></button></div>` : ""}
    <div class="k-pbl">Teams in each</div>
    ${P.sizes.map((k, i) => `<div class="k-pbr"><span>Ticket ${i + 1}</span><span class="k-pbs"><button aria-label="Fewer teams" ${k <= 2 ? "disabled" : ""} onclick="pbSize(${i},-1)">−</button><b>${k}</b><button aria-label="More teams" ${k >= max ? "disabled" : ""} onclick="pbSize(${i},1)">+</button></span><span class="k-pbp">${same ? `<b>${pct(cs[i].hit)}</b> · $5 wins $${Math.floor(500 / (cs[i].cost + 2))}` : ""}</span></div>`).join("")}
    ${same ? `<div class="small muted" style="margin:10px 0">${cs.length > 1 ? `<b style="color:var(--ink)">${pct(anyHits(cs.map(c => c.legs)))}</b> chance at least one hits. ` : ""}${cs.length > 1 ? reuse(cs) + "." : ""}${mine ? `<div style="margin-top:4px">${heldLine(cs, H)}</div>` : ""}</div>` : `<div class="small muted" style="margin:10px 0">Only ${cs.length} different ticket${cs.length === 1 ? "" : "s"} can be made from the games left.</div>`}
    <button class="btn pri wide" onclick="pbBuild()">Build ${cs.length} ticket${cs.length === 1 ? "" : "s"}</button>`}`);
}
window.pbBuild = () => {
  const P = S.pb; lsSet("pbSizes", P.sizes); lsSet("pbPts", !!P.pts); lsSet("pbMine", !!P.mine);
  lsSet("pbSet", { season: S.B.season, week: P.week === "nextWeek" ? S.B.week + 1 : S.B.week, tickets: pbTickets(P) });
  S.ptab = {}; closeModal(); S.ccat = "top"; render(); window.scrollTo(0, 0);
};
window.pbClear = () => { lsSet("pbSet", null); render(); };
// a built ticket opened in Build your own, to swap teams by hand
window.pbEdit = i => { const x = lsGet("pbSet"), t = x?.tickets?.[i]; if (!t) return;
  S.bld = { week: x.week === S.B.week ? "thisWeek" : "nextWeek", sel: Object.fromEntries(t.map(l => [l.gameId, l.team])) }; lsSet("bld", S.bld); S.ccat = "build"; render(); window.scrollTo(0, 0); };
// the teams stay as built; chances and prices follow the app until each kickoff. Gone once their week is over
function myTickets() {
  const x = lsGet("pbSet"), G = gameBy();
  if (!x?.tickets?.length || x.season !== S.B.season || x.week < S.B.week) return "";
  const now = Object.fromEntries(["thisWeek", "nextWeek"].flatMap(parLegs).map(l => [l.gameId + l.team, l]));
  const all = Object.fromEntries([...buildLegs(S.B.games), ...buildLegs(S.B.nextWeek)].map(l => [l.gameId + l.team, l]));
  const ts = x.tickets.map(t => t.map(l => l.pts ? (n => n?.plus ? { ...plusLeg(n), lock: false } : l)(now[l.gameId + l.team]) : now[l.gameId + l.team] || (all[l.gameId + l.team] ? { ...l, ...all[l.gameId + l.team], lock: false, agree: false, edge: G[l.gameId]?.edge?.chance == null ? null : edgeP(G[l.gameId].edge, l.team) } : l)));
  const on = t => t.some(l => G[l.gameId] && G[l.gameId].state !== "pre"), play = x.tickets.filter(on);      // kicked off: live chance and scores
  const ix = ts.map((_, i) => i).filter(i => !on(ts[i])), left = ix.map(i => ts[i]);
  const cs = ticketCards(left), sk = "mine" + (x.week === S.B.week ? "" : "Next") + "p", i = Math.min(S.ptab[sk] || 0, cs.length - 1);
  return `<div class="k-pbmine" id="myTix"><div class="row"><b>My tickets</b> <span class="small muted">Week ${esc(x.week)}</span><span class="sp"></span>${!left.length || left[i].some(l => l.pts) ? "" : `<button class="k-lnk" onclick="pbEdit(${ix[i]})">Change teams</button>`}<button class="k-lnk" onclick="pbClear()">Clear</button></div>
    ${play.map((t, j) => comboTicket(t, "mt:" + j)).join("")}
    ${cs.length > 1 ? `<div class="small muted"><b style="color:var(--ink)">${pct(anyHits(left))}</b> chance at least one${play.length ? " of these" : ""} hits. ${reuse(cs)}</div>` : ""}
    ${cs.length ? ticketTabs(cs, sk) : ""}</div>`;
}
const parSet = () => localGet("parSet") === "mix" ? "mix" : "top";
window.setPar = v => { localSet("parSet", v); render(); };
function parlaySets(w) {
  const P = S.B.parlays, x = P?.[w]; if (!x) return "";
  const on = parSet(), s = x[on] || {}, cs = s.cards || [];
  if (!cs.length) return NOREC(w === "nextWeek" ? "These show up once Robinhood lists next week's games" : "Fewer than 3 games left this week. Tap Build a parlay for next week's games");
  return `<div class="gtabs" role="group" aria-label="Parlay style">${[["top", "💪 Strongest teams"], ["mix", "🔀 Spread out my teams"]].map(([k, l]) => `<button class="${on === k ? "on" : ""}" aria-pressed="${on === k}" onclick="setPar('${k}')">${l}</button>`).join("")}</div>
    <div class="small muted" style="margin:0 0 8px">${on === "top" ? "The most likely winners at every size. The same teams are in all of them, so one upset can sink them all." : "Spread out so one upset can't sink them all. Bigger ones pay more but hit less often."}</div>
    ${cs.length > 1 ? `<div class="quiet small"><b>${pct(s.any)} chance at least one of these ${cs.length} hits.</b> <span class="muted">${reuse(cs)}</span></div>` : ""}
    ${ticketTabs(cs, w + on + "p")}`;
}
// how the parlays did: by size this season, earlier seasons replayed, and every week with the teams that sank them
function parlayRecord() {
  const P = S.B.parlays; if (!P?.record) return "";
  const on = parSet(), K = ["3", "4", "5", "6"], res = t => !t ? null : t.won.includes(false) ? "L" : t.won.includes(null) ? null : "W";
  const cell = c => `<td${c?.[1] ? "" : ` class="nil"`}>${c?.[1] ? `<b>${c[0]}</b>/${c[1]}` : "–"}</td>`;
  const pc = c => `<td>${c?.[1] ? Math.round(100 * c[0] / c[1]) + "%" : "–"}</td>`;
  const head = `<tr><th></th>${K.map(k => `<td>${k}</td>`).join("")}<td>1+ hit</td></tr>`;
  const sunk = w => { const n = {}; for (const t of Object.values(w[on] || {})) t.teams.forEach((x, i) => { if (t.won[i] === false) n[x] = (n[x] || 0) + 1; }); return Object.entries(n).sort((a, b) => b[1] - a[1]); };
  const all = {}; for (const w of P.weeks || []) for (const [t, n] of sunk(w)) all[t] = (all[t] || 0) + n;
  const worst = Object.entries(all).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([t, n]) => `${esc(t)} ${n}`).join(", ");
  const wk = w => { const id = "parw:" + w.week, o = S.open.has(id), sk = sunk(w), ts = K.map(k => (w[on] || {})[k]);
    return `<tr class="u" role="button" aria-expanded="${o}" onclick="toggle('${id}')"><th>Wk ${esc(w.week)}</th>${ts.map(t => `<td>${ox(res(t))}</td>`).join("")}<td>${ts.some(t => res(t) === "W") ? "Yes" : ts.some(t => t && !res(t)) ? "…" : "No"}</td></tr>${o ? `<tr><td colspan="6" class="wkgames">${ts.map((t, i) => t ? `<div class="small" style="margin-top:4px">${K[i]}: ${t.teams.map((x, j) => t.won[j] === false ? `<s class="muted">${esc(x)}</s>` : t.won[j] ? `<b>${esc(x)}</b>` : esc(x)).join(", ")}</div>` : "").join("")}${sk.length ? `<div class="tiny muted" style="margin-top:4px">Sunk by ${sk.map(([t, n]) => `${esc(t)} (${n})`).join(", ")}</div>` : ""}</td></tr>` : ""}`; };
  const open = S.open.has("parwk"), rb = (P.weeks || []).filter(w => w.rb).length;
  return `<div class="card"><h3>How ready-made parlays did · ${on === "top" ? "strongest" : "spread out"}</h3><div class="tiny muted">Hits out of weeks played, by number of teams</div>
    <table class="grtab">${head}<tr><th>Season</th>${K.map(k => cell(P.record[on][k])).join("")}${cell(P.record[on].any)}</tr>${(P.tested || []).slice(1).map(t => `<tr><th>${esc(t.label.replace(/20(\d\d)–20(\d\d)/, "$1–$2"))}</th>${K.map(k => pc(t[on][k])).join("")}${pc(t[on].any)}</tr>`).join("")}</table>
    ${worst ? `<div class="tiny muted" style="margin-top:6px">Sank the most parlays this season: ${worst}</div>` : ""}
    <button class="wkbtn" aria-expanded="${open}" onclick="toggle('parwk')">Week by week <span>${open ? "▴" : "▾"}</span></button>
    ${open ? `<table class="grtab wks">${head}${(P.weeks || []).map(wk).join("")}</table><div class="tiny muted" style="margin-top:6px">Tap a week to see its teams.${rb ? ` ${rb} weeks from before this was added are replayed from that week's picks.` : ""}</div>` : ""}</div>`;
}
function topCombosView() {
  const T = S.B.topCombos || {};
  let h = `<div class="ptitle">Combos</div><div class="psub">Teams the Edge and Predictions like best</div>${comboTabs("top")}
    ${gradeBtns("buildGrade", [["A+"], ["A+", "A"], ["A+", "A", "B"]].map(m => S.B.calls.filter(c => c.state === "pre" && c.price != null && m.includes(gradeOf(c.fair))).length), `<button type="button" class="k-pbb" onclick="openPB()">Build a parlay</button>`)}
    ${myTickets()}${playingNow()}${comboWarn()}`;
  const sec = (w, title, early) => {
    const x = T[w] || {}, H = early ? "h3" : "h2";
    if (early) h += nextHead(["cheap", "value", "midTier"].reduce((n, k) => n + (x[k] || []).length, (S.B.parlays?.nextWeek?.top?.cards || []).length));
    if (early && !(x.cheap || []).length && !(x.value || []).length) {   // nothing yet: one quiet line, no empty sections
      h += `<div class="quiet"><b>${title}:</b> <span class="muted">combos show up once Robinhood lists next week's games${x.legs ? ` (${x.legs} teams so far)` : ""}.</span></div>`;
      return;
    }
    h += `<${H}${early ? "" : ` data-fold="closed"`}>${title} · ready-made parlays${early ? ` <span class="cnt">${(S.B.parlays?.nextWeek?.top?.cards || []).length}</span>` : ""}</${H}>${parlaySets(w)}`;
    h += `<${H}>${title} · 3 under ${T.cheapMax || 10}¢${early ? ` <span class="cnt">${(x.cheap || []).length}</span>` : ""}</${H}><div class="small muted" style="margin:-4px 0 8px">Best chance to hit for under ${T.cheapMax || 10}¢, using as few of the same games as possible. Only teams the Edge and Predictions both pick.${early ? " Early prices: news can change these." : ""}</div>`;
    const cheapS = (x.cheap || []).slice().sort(comboRank);
    h += cheapS.length ? bestBonus(cheapS, c => bonusKeep(c.hit, c.cost), c => c.legs.map(l => l.team).join("+")) + ticketTabs(cheapS, w + "c") : NOREC(`${x.legs || 0} teams with prices`);
    h += `<${H}>${title} · best value + chance${early ? ` <span class="cnt">${(x.value || []).length}</span>` : ""}</${H}><div class="small muted" style="margin:-4px 0 8px">Any price: the best mix of our win chance and what it costs. Only teams both tabs pick.</div>`;
    h += (x.value || []).length ? ticketTabs(x.value.slice().sort(comboRank), w + "v") : NOREC();
    h += `<${H}>${title} · 4 and 5 teams: favorites + best mid-tier${early ? ` <span class="cnt">${(x.midTier || []).length}</span>` : ""}</${H}><div class="small muted" style="margin:-4px 0 8px">The most likely winners plus the strongest 50–70% team. Cheaper than all favorites, but hits less often.</div>`;
    h += (x.midTier || []).length ? ticketTabs(x.midTier.slice().sort(comboRank), w + "m") : NOREC("Not enough teams for 4 legs with one 50–70% team");
  };
  sec("thisWeek", "This week");
  h += parlayRecord();
  const r = T.record || {};
  if (r.cheap?.n || r.value?.n) h += `<div class="small muted" style="margin-top:8px">Track record: under-10¢ picks hit ${r.cheap.won} of ${r.cheap.n} (we expected ${r.cheap.expected}); value picks ${r.value.won} of ${r.value.n} (expected ${r.value.expected}).</div>`;
  h += `<div class="tiny muted" style="margin-top:8px">Info only — check each leg's Buy/Wait/Pass. Our chance = our fair value. Watch tags are shown for info, not added to the chance.</div>`;
  sec("nextWeek", "Next week", true);   // last, so the notes above stay visible while it is shut
  return h;
}
function combosView() {
  S.csize = S.csize || {};
  const cat = S.ccat || "top";
  if (cat === "top") return topCombosView();
  if (cat === "build") return buildView();
  if (cat === "sb") return sbCombosView();
  if (cat === "sbbuild") return sbBuildView();
  const sizes = comboSizes(cat);
  const r = S.B.combos[cat] || {};
  const k = sizes.includes(S.csize[cat]) ? S.csize[cat] : bestSize(cat);
  const found = sizes.filter(x => r[x].combo).length;
  let h = `<div class="ptitle">Combos</div><div class="psub">${found ? `${found} size${found > 1 ? "s" : ""} clear the bar` : "Nothing clears the bar right now"} · live + upcoming games · win chances from Predictions</div>
    ${comboTabs(cat)}`;
  h += `<h2>${cat === "standard" ? "Weekly combos — live + upcoming" : "Big favorites + price drops: teams 70%+ to win, plus teams whose price just dropped"}</h2>`;
  if (!sizes.length) return h + NOREC(`${S.B.combos.poolGames || 0} games with prices — need 2`) + (cat === "standard" ? watchCombo() : "");
  h += `<div class="sizes">${sizes.map(x => `<button class="${x === k ? "on" : ""} ${r[x].combo ? "has" : ""}" onclick="setCombo('${cat}',${x})"><b>${x}</b><span>${r[x].combo ? "+" + ct1(r[x].combo.edge) : "teams"}</span></button>`).join("")}</div>`;
  h += comboCard(cat, String(k), r[k]);
  // Rick 2026-11-26: the 4- and 5-team "favorites + best mid-tier" combo shows on these size views too
  if (k === 4 || k === 5) {
    const mt = (S.B.topCombos?.thisWeek?.midTier || []).find(c => c.size === k);
    h += `<h2>${k} teams: favorites + best mid-tier</h2><div class="small muted" style="margin:-4px 0 8px">The ${k - 1} most likely winners plus the strongest 50–70% team. Upcoming games this week.</div>`;
    h += mt ? topCard(mt, 0, "thisWeekm" + k) : NOREC(`Not enough upcoming teams for ${k} legs with one 50–70% team`);
  }
  if (cat === "standard") {
    const sr = (S.B.combos.safer || {})[String(k)];
    const mf = sr?.minFair || 60;
    h += `<h2>Safer ${k}-leg combo — every leg ${mf}%+ to win</h2><div class="small muted" style="margin:-4px 0 8px">Most likely to hit while still costing no more than max pay. One loss loses the combo, so this favors winners over value.</div>`;
    h += sr ? comboCard("safer", String(k), sr, true) : NOREC(`Not enough teams at ${mf}%+ for ${k} legs`);
    h += watchCombo(k);
  }
  return h;
}

function betStats(list) {
  let w = 0, l = 0, pnl = 0;
  for (const b of list) {
    const qty = Number(b.qty || 1);
    if (b.result === "win") { w++; pnl += (100 - b.price) * qty; }
    else if (b.result === "loss") { l++; pnl -= b.price * qty; }
    else if (b.result === "tie") { pnl += (50 - b.price) * qty; }
  }
  return { w, l, pnl: pnl / 100 };
}
function money(x) { return (x >= 0 ? "+" : "−") + "$" + Math.abs(x).toFixed(2); }
function learning() {
  const L = S.L || {};
  const all = bets();
  let h = `<div class="ptitle">Learning</div>${moneyCard(all)}${addBtns}<h2>Your bets</h2>${betList(all)}${gradeRecord(all)}`;
  h += banners();
  h += `<a class="banner reclink" href="record.html"><b>Track record</b><span class="small muted">Every pick, grades, the odds, weekly report card</span></a>`;
  // calibration
  const bt = L.backtest;
  const useRev = (L.totals?.reviewed || 0) >= 20;
  const calRows = (useRev ? L.calibration : bt?.calibration) || [];
  const calC = (useRev ? L.calibConf : bt?.calibConf) || [];
  const id1 = "cal1";
  const head = calRows.length ? calRows.map(r => `${r.bucket}: ${Math.round(r.actual)}%`).join(" · ") : "—";
  h += `<h2>Were our chances right?</h2><div class="line u" onclick="toggle('${id1}')">${esc(head)}</div>${S.open.has(id1) ? `<div class="ig">${tile("By fair value", calibChart(calRows))}${tile("By grade", calibChart(calC))}</div><div class="tiny muted">${useRev ? "Reviewed games" : "Rebuilt backtest (Weeks 1–11) until 20 games are reviewed"}</div>` : ""}`;
  if (L.shrink) h += `<div class="line muted small">${esc(L.shrink.note)}</div>`;
  // everything below is past research: folded into one line (Rick 2026-11-25: main views = what matters now)
  const topH = h;
  h = "";
  // weekly lessons
  h += `<h2>Weekly lessons</h2>`;
  const wl = (L.weekly || []).slice().reverse();
  h += wl.length ? wl.map(w => {
    const id = "wk:" + w.week;
    const money = n => `${n >= 0 ? "+" : "−"}$${Math.abs(n / 100).toFixed(2)}`;
    const bu = w.buys?.n ? `Buy calls ${money(w.buys.net)} on ${w.buys.n} (per contract, after fees)` : "No Buy calls graded";
    return `<div class="banner"><span class="u" onclick="toggle('${id}')">${esc(w.label ? w.label.split(":")[0] : "Week " + w.week)} — ${bu}</span>${S.open.has(id) ? `<div class="small" style="margin-top:6px">${w.review ? `<b>${esc(US(w.review.learned))}</b><br>${(w.review.lossCheck?.lines || []).map(x => esc(US(x))).join("<br>")}${w.review.lossCheck ? "<br>" : ""}By grade: ${["A+", "A", "B", "C"].filter(g => w.review.byGrade?.[g]).map(g => { const o = w.review.byGrade[g]; return `${g} ${o.won}-${o.lost} (${money(o.net)} a contract)`; }).join(" · ")}<br>` : ""}${esc(w.lesson)}<br>${esc(w.shrink || "")}<br>Picks ${w.w}/${w.n - (w.t || 0)} right${w.t ? ` · ${w.t} tie` : ""} · Brier ${w.brier}<br>${calibChart(w.calibration, "By fair value")}${Object.entries(w.combos || {}).map(([k, v]) => `${k} combos hit ${v.hit}/${v.n}${v.net != null ? ` (${money(v.net)} a contract)` : ""}`).join(" · ")}</div>` : ""}</div>`;
  }).join("") : NOREC(S.B.nextCheck);
  // QB split + team moves (info only, Rick 2026-11-27)
  if (L.qbs?.rows?.length || L.qbs?.moves?.length) {
    const id = "qbsplit";
    h += `<div class="banner"><span class="u" onclick="toggle('${id}')">QB changes and trades — ${L.qbs.rows.length} teams changed QBs, ${L.qbs.moves.length} players moved</span>${S.open.has(id) ? `<div class="small" style="margin-top:6px">${esc(US(L.qbs.study || ""))}<br><br><b>Starters this year</b><br>${L.qbs.rows.map(esc).join("<br>")}${L.qbs.moves.length ? `<br><br><b>Moved mid-season</b><br>${L.qbs.moves.map(esc).join("<br>")}` : ""}</div>` : ""}</div>`;
  }
  // team tracker (info only): every team vs our picks, this year counted most
  if (L.teams?.rows?.length) {
    const id = "teams";
    h += `<div class="banner"><span class="u" onclick="toggle('${id}')">Teams vs our picks — ${esc(L.teams.status || "")}</span>${S.open.has(id) ? `<div class="small" style="margin-top:6px">${L.teams.rows.map(r => esc(US(r.line))).join("<br>")}</div>` : ""}</div>`;
  }
  // experts
  const E = S.B.experts;
  if (E?.table?.length) {
    const id = "exp";
    const pc = x => x == null ? "—" : `${x >= 0 ? "+" : ""}${x.toFixed(1)}%`;
    const top = E.table.filter(r => r.rank && r.rank <= (E.top || []).length);
    h += `<h2>Expert picks</h2><div class="line u" onclick="toggle('${id}')">Showing top ${top.length} of ${E.table.length}: ${esc(top.map(r => lastName(r.name)).join(", "))}</div>`;
    if (S.open.has(id)) {
      h += `<table class="qt"><tr><th>#</th><th>Expert</th><th>Right</th><th>Profit</th><th>Underdogs</th></tr>${E.table.map(r => `<tr><td>${r.rank || "–"}</td><td>${esc(r.name)} <span class="muted">${esc(r.source)}</span></td><td>${r.w}-${r.n - r.w} (${r.pct}%)</td><td class="${(r.roi ?? 0) >= 0 ? "ok" : "bad"}">${pc(r.roi)}${Object.keys(r.bySeason || {}).length > 1 ? `<div class="tiny muted">${Object.entries(r.bySeason).sort((a, b) => b[0] - a[0]).map(([y, v]) => `${y.slice(2)}: ${pc(v.roi)}`).join(" · ")}</div>` : ""}</td><td>${r.dog[1]}/${r.dog[0]} · ${r.dog[2] >= 0 ? "+" : ""}${r.dog[2]}u</td></tr>`).join("")}</table>`;
      const b = E.baseline || {}, a = E.agree || {};
      h += `<div class="small muted" style="margin-top:6px">Profit = per 1-unit pick at the moneyline when they picked. Always picking the favorite: ${pc(b.fav?.roi)}. Always the underdog: ${pc(b.dog?.roi)}.${a.all ? ` When every expert agreed: won ${a.all.pct}% vs ${a.all.implied}% the price implied (${a.all.n} games) — no extra edge, so it's a tag only.` : ""} ${E.dogExperts?.length && E.dogGroup?.n ? ` Underdog experts (${esc(E.dogExperts.map(n => lastName(n)).join(", "))}): their underdog picks won ${E.dogGroup.w} of ${E.dogGroup.n}, ${E.dogGroup.profit >= 0 ? "+" : ""}${E.dogGroup.profit} units — small sample, picked after the fact.` : ""} Ranked by profit over ${esc((E.seasons || []).join(" + "))}, re-ranked every week. Sources: ${esc((E.sources || []).join(", "))}.</div>`;
    }
  }
  // watch tags
  const W = S.B.watch;
  if (W?.live) {
    const id = "wt";
    const sm = Object.entries(W.live).map(([k, v]) => `${k} ${v.n ? `${v.w}/${v.n}` : "0 yet"}`).join(" · ");
    h += `<h2>Watch tags</h2><div class="line u" onclick="toggle('${id}')">${esc(sm)} · tag only</div>`;
    if (S.open.has(id)) h += `<table class="qt"><tr><th>Tag</th><th>Live</th><th>Tested</th></tr>${Object.entries(W.live).map(([k, v]) => `<tr><td>${esc(k)}${W.edges ? `<div class="tiny muted">edge now ${W.edges[k] > 0 ? "+" : ""}${W.edges[k]}¢ (started ${W.prior?.[k]}¢)</div>` : ""}</td><td>${v.n ? `${v.w}/${v.n} won at ${v.price}¢ avg · ${v.netPer >= 0 ? "+" : ""}${v.netPer}¢ each after fee` : "none graded yet"}</td><td class="small">${esc((W.study || {})[k] || "")}</td></tr>`).join("")}</table><div class="tiny muted">Both beat the price in older and recent years, but were found by searching many combinations, so they don't change prices or calls. They're tracked here from now on. Each week the edge we use moves toward how the tag actually did, slowly: our own results count as much as the study only after ${W.learnK || 150} games.</div>${(() => { const r = S.B.topCombos?.record; return r ? `<div class="small" style="margin-top:6px"><b>Suggested combos</b>: under-10¢ hit ${r.cheap.won} of ${r.cheap.n} (expected ${r.cheap.expected}, ${r.cheap.net >= 0 ? "+" : ""}${r.cheap.net}¢ for 1 contract each) · value ${r.value.won} of ${r.value.n} (expected ${r.value.expected}, ${r.value.net >= 0 ? "+" : ""}${r.value.net}¢)</div>` : ""; })()}`;
  }
  // backtest
  if (bt) {
    const id = "bt";
    h += `<h2>Backtest</h2><div class="line u" onclick="toggle('${id}')">${bt.original.right}/${bt.original.games} · ${bt.original.pct}% (Weeks 1–11)</div>`;
    if (S.open.has(id)) h += `<div class="ig">${tile("By week (rebuilt)", weekBars(bt.byWeek))}${tile("Calls", `<div class="kv"><span>Buy</span><span>${bt.value}</span><span>Wait</span><span>${bt.wait}</span><span>Max edge</span><span>${bt.maxEdge}¢</span><span>Brier</span><span>${bt.brier}</span></div><div class="tiny muted" style="margin-top:4px">Rebuilt ${bt.right}/${bt.games}. Combos hit 10–30%; P&L was Week 9 — not an edge.</div>`)}</div>`;
  }
  // injury research (every player)
  const ir = L.injuryResearch;
  if (ir?.headline) {
    const id = "ir", hd = ir.headline;
    h += `<h2>Injury research</h2><div class="line u" onclick="toggle('${id}')">${hd.out} exits · ${hd.pctReturned}% back (about ${hd.medianMinOut} min) · ${hd.keyNonQB} key non-QB</div>`;
    if (S.open.has(id)) h += `<table class="qt"><tr><th>Pos</th><th>Exits</th><th>Back</th><th>Key</th><th>Key rest Q</th><th>Key next Q</th><th>Key rest of game</th></tr>${Object.entries(ir.byPosition).map(([k, v]) => `<tr><td>${k}</td><td>${v.all.n}</td><td>${v.all.returned}</td><td>${v.key.n}</td><td>${sg(v.key.restQDelta)}</td><td>${sg(v.key.nextQDelta)}</td><td>${sg(v.key.swing)}</td></tr>`).join("")}</table><div class="tiny muted">Through week ${ir.throughWeek}. Key = starter who didn't return. Points vs team's normal pace. Small samples — direction, not proof.</div>`;
  }
  // model study
  const ms = L.modelStudy;
  if (ms) {
    const id = "ms";
    h += `<h2>Model check</h2><div class="line u" onclick="toggle('${id}')">Tested on ${ms.trainGames + ms.testGames} games · new model ≈ market</div>`;
    if (S.open.has(id)) h += `<table class="qt"><tr><th>Model</th><th>Log loss 21–25</th><th>2026</th><th>Bets</th></tr>${ms.rows.map(r => `<tr><td>${esc(r.model)}</td><td>${r.trainLogLoss}</td><td>${r.testLogLoss}</td><td>${esc(r.betPnl || "")}</td></tr>`).join("")}</table><div class="tiny muted">Lower log loss = better.</div><div class="small">${ms.findings.map(f => "• " + esc(f)).join("<br>")}</div>${tile("New model calibration, 1,359 games", calibChart(ms.calibrationNew))}`;
  }
  const ts = L.timingStudy;
  if (ts) {
    const id = "ts";
    h += `<h2>Best time to bet</h2><div class="line u" onclick="toggle('${id}')">${ts.games} games tested · no moment is cheap by itself</div>`;
    if (S.open.has(id)) h += `<div class="small" style="margin:6px 0">${esc(ts.finding)} ${esc(ts.note || "")}</div><table class="qt"><tr><th>Spot</th><th>Games</th><th>Priced</th><th>Won</th><th>2026</th></tr>${ts.rows.filter(r => r.n >= 300).map(r => `<tr><td>${esc(r.spot)}</td><td>${r.n}</td><td>${r.price}%</td><td>${r.won}%</td><td>${r.gapTest == null ? "—" : (r.gapTest > 0 ? "+" : "") + r.gapTest}</td></tr>`).join("")}</table><div class="tiny muted">Quarter ends and the play after each TD, 2021–25, checked on 2026. "2026" = won minus priced, in points.</div>`;
  }
  const ss = L.signalsStudy;
  if (ss) {
    const id = "ss";
    h += `<h2>Other signals tested</h2><div class="line u" onclick="toggle('${id}')">${ss.games.toLocaleString()} games · ${ss.rows.filter(r => r.holds).length} of ${ss.rows.length} beat the line</div>`;
    if (S.open.has(id)) h += `<div class="small" style="margin:6px 0">${esc(ss.finding)}</div><table class="qt"><tr><th>#</th><th>Situation</th><th>${esc(ss.train)}</th><th>${esc(ss.test)}</th></tr>${ss.rows.map((r, i) => `<tr><td>${i + 1}</td><td>${esc(r.signal)}</td><td>${r.pts > 0 ? "+" : ""}${r.pts} <span class="muted">(${r.n})</span></td><td>${r.ptsTest > 0 ? "+" : ""}${r.ptsTest} <span class="muted">(${r.nTest})</span></td></tr>`).join("")}</table><div class="tiny muted">Ranked by how steadily each beat (or lost to) the line across both samples. Points vs the closing line per game; ±1 pt is noise at these sizes.</div>`;
  }
  const ps = L.profilesStudy;
  if (ps) {
    const id = "ps";
    const nh = (ps.held || []).length;
    h += `<h2>Team & matchup grades tested</h2><div class="line u" onclick="toggle('${id}')">${ps.games.toLocaleString()} games · ${nh} of ${ps.rows.length} beat the line${ps.builtAt ? ` · re-tested ${ago(ps.builtAt)}` : ""}</div>`;
    if (S.open.has(id)) h += `<div class="small" style="margin:6px 0">${esc(ps.finding)}</div><table class="qt"><tr><th>#</th><th>Grade</th><th>${esc(ps.train)}</th><th>${esc(ps.test)}</th></tr>${ps.rows.map((r, i) => `<tr><td>${i + 1}</td><td>${esc(r.signal)}${r.holds ? ` <span class="ok">✓ used</span>` : ""}<br><span class="tiny muted">${esc(r.unit)}</span></td><td>${r.per1sd > 0 ? "+" : ""}${r.per1sd} <span class="muted">(${r.n})</span></td><td>${r.per1sdTest == null ? "—" : (r.per1sdTest > 0 ? "+" : "") + r.per1sdTest} <span class="muted">(${r.nTest})</span></td></tr>`).join("")}</table>
      <div class="tiny muted">Per one standard step of the grade: points vs the closing line (pre-game) or cents vs the live win price at half time / after Q3 (in-game). A grade is used only if it holds in both columns. Re-tested every week after Monday night.</div>
      ${ps.wpModel ? `<div class="small" style="margin-top:8px"><b>Our own live win %</b>: accuracy (Brier) ${ps.wpModel.brier} vs ${ps.wpModel.brierRef} for the reference model on ${ps.wpModel.nTest.toLocaleString()} 2026 plays; usually within ${ps.wpModel.medianGap}¢. Used as a second opinion: a live Buy needs both models to agree.</div>` : ""}
      ${ps.sigma ? `<div class="small" style="margin-top:6px"><b>Game total and upsets</b>: ${ps.sigma.holds ? "holds — used in the price." : "low/high totals don't change upset odds beyond the line. Not used."} <span class="muted">${esc(ps.sigma.note)}</span></div>` : ""}`;
  }
  const fs = L.formStudy;
  if (fs?.rows) {
    const id = "fs";
    const n = fs.rows.length + (fs.coach || []).length, held = (fs.held || []).length;
    const pc = x => x == null ? "—" : `${x > 0 ? "+" : ""}${x}`;
    h += `<h2>Streaks, turnovers, coaches, backup QBs</h2><div class="line u" onclick="toggle('${id}')">${held} of ${n} beat the price · context only${fs.at ? ` · tested ${ago(fs.at)}` : ""}</div>`;
    if (S.open.has(id)) {
      h += `<table class="qt"><tr><th>Spot</th><th>Older years</th><th>Recent years</th></tr>${fs.rows.map(r => `<tr><td>${esc(r.spot)}${r.note && /line/.test(r.note) ? `<br><span class="tiny muted">${esc(r.note)}</span>` : ""}</td><td>${r.fit ? `won ${r.fit.won}% vs price ${r.fit.price}% (${pc(r.fit.diff)}, ±${r.fit.se}) <span class="muted">n ${r.fit.n}</span>` : "—"}</td><td>${r.check ? `${pc(r.check.diff)} (±${r.check.se}) <span class="muted">n ${r.check.n}</span>` : "—"}</td></tr>`).join("")}</table>`;
      h += `<div class="small" style="margin-top:6px"><b>Coach style</b> vs the line (pts per 1 SD, 2021-24 / 2025-26): ${(fs.coach || []).map(c => `${esc(c.label)} ${pc(c.per1sd)} / ${pc(c.per1sdTest)}`).join(" · ")}</div>`;
      const q = fs.qbTraits || {};
      h += `<div class="small" style="margin-top:6px"><b>Do QB traits repeat next season?</b> ${Object.entries(q).filter(([k]) => k !== "n").map(([k, v]) => `${esc(k)} ${v}`).join(" · ")} <span class="muted">(1 = always, 0 = random). EPA and sack rate are real traits; INT rate and quarter splits (slow starter, strong Q3) are mostly noise.</span></div>`;
      h += `<div class="tiny muted">"vs price" = how often they won minus what the moneyline said. A spot counts only if it's 2.5+ SE in older years and holds in recent years. Older years: 2006–20 (2021–24 for turnovers).</div>`;
    }
  }
  const hs = L.h2hStudy;
  if (hs?.rows) {
    const id = "hs", pc = x => x == null ? "—" : `${x > 0 ? "+" : ""}${x}`;
    h += `<h2>Head-to-head history tested</h2><div class="line u" onclick="toggle('${id}')">${(hs.held || []).length} of ${hs.rows.length} beat the price · context only</div>`;
    if (S.open.has(id)) h += `<table class="qt"><tr><th>Last meeting (within 2 seasons)</th><th>2006–20</th><th>2021+</th></tr>${hs.rows.map(r => `<tr><td>${esc(r.spot)}</td><td>${r.fit ? `${pc(r.fit.diff)} (±${r.fit.se}) <span class="muted">n ${r.fit.n}</span>` : "—"}</td><td>${r.check ? `${pc(r.check.diff)} (±${r.check.se}) <span class="muted">n ${r.check.n}</span>` : "—"}</td></tr>`).join("")}</table><div class="tiny muted">Win % minus what the moneyline said. Last meeting's result vs the line explains ${hs.slope ? `${hs.slope.fit[0]} pts per pt (older) and ${hs.slope.check?.[0]} (recent)` : "nothing"} of this game vs the line — about zero.</div>`;
  }
  const cv = L.clv;
  h += `<h2>Beat the kickoff price?</h2>${cv && cv.n ? `<div class="line">${cv.beat} of ${cv.n} calls got a better price than kickoff · avg ${cv.avg > 0 ? "+" : ""}${cv.avg}¢</div><div class="small">${cv.recent.slice().reverse().map(r => `${esc(r.team)} ${esc(LBL(r.call))} at ${ct(r.entry)} → kickoff ${ct(r.close)} (${r.clv > 0 ? "+" : ""}${r.clv}¢)`).join("<br>")}</div><div class="tiny muted">Getting in cheaper than the kickoff price over many calls is the earliest sign the calls are sharp.</div>` : `<div class="line muted">Tracking started. Each Buy/Wait call is compared with the price at kickoff once its game starts.</div>`}`;
  const lg = L.lagStudy;
  if (lg?.summary) h += `<h2>Kalshi slow-price test</h2><div class="line txt">${esc(lg.summary)} <span class="muted">· ${ago(lg.at)}</span></div>`;
  const rt = L.retest;
  if (rt?.at) h += `<h2>Weekly re-test</h2><div class="line txt">${esc(rt.summary || "")} <span class="muted">· ${ago(rt.at)}</span></div>`;
  // patterns by call
  const bc = L.byCall || {};
  if (Object.keys(bc).length) h += `<h2>By call type</h2><div class="line">${Object.entries(bc).map(([k, v]) => `${k}: ${v.won}/${v.n} won`).join(" · ")}</div>`;
  // graded
  const gr = (L.graded || []).slice().reverse();
  const gid = "graded";
  h += `<h2>Graded games</h2>${gr.length ? `<div class="line u" onclick="toggle('${gid}')">${gr.filter(r => r.right).length}/${gr.length} right</div>${S.open.has(gid) ? gr.map(r => `<div class="small line">${r.right ? "✓" : "✗"} ${bSc(r.final)} · ${esc(r.category)} · Brier ${r.brier}<br><span class="muted">${esc(r.review)}</span></div>`).join("") : ""}` : NOREC()}`;
  const ro = localGet("research") === "1";
  const research = `<details class="others research"${ro ? " open" : ""} ontoggle="localSet('research', this.open ? '1' : '0')"><summary>Research &amp; tests · weekly lessons, experts, watch tags, studies</summary>${h}</details>`;
  return topH + research;
}
// Rick 2026-12-29: his money next to what the app's Locks made, $5 on each at the kickoff price. Only picks saved before kickoff count
function appMoney(week) {
  const px = Object.fromEntries((Array.isArray(S.L?.graded) ? S.L.graded : []).filter(r => r.season === S.B.season).map(r => [`${r.week}|${r.away} @ ${r.home}`, r.calls]));
  let pnl = 0, n = 0, from = null;
  for (const w of S.B.labTrack?.weeks || []) for (const x of w.list || []) {
    const p = x.rb ? null : px[`${w.week}|${x.g}`]?.[x.pick]?.price;
    if (p == null || (week != null && String(w.week) !== String(week))) continue;
    n++; from = Math.min(from ?? w.week, w.week);
    pnl += x.r === "W" ? 5 * (100 - p) / p : x.r === "L" ? -5 : 5 * (50 - p) / p;
  }
  return { pnl, n, from };
}
function moneyCard(all) {
  const me = l => { const d = l.filter(b => b.result !== "open"); return [betStats(d).pnl, d.length]; };
  const mine = all.filter(b => String(b.season) === String(S.B.season)), a = appMoney(), w = appMoney(S.B.week);
  const cell = ([v, n]) => `<td>${n ? `<b class="${v >= 0 ? "ok" : "bad"}">${money(v)}</b>` : `<b class="muted">$0</b>`}</td>`;
  return `<div class="wkcard rcard mny"><div class="wkh">Money</div><table><tr><td></td><td>This week</td><td>Season</td></tr>
    <tr><th>You</th>${cell(me(mine.filter(b => String(b.week) === String(S.B.week))))}${cell(me(mine))}</tr>
    <tr><th>App's Locks</th>${cell([w.pnl, w.n])}${cell([a.pnl, a.n])}</tr></table>
    <div class="tiny muted">App: $5 on each Lock at the kickoff price${a.from ? `, since week ${esc(a.from)}` : ""}. Before fees.</div></div>`;
}
const shotBtn = `<label class="btn pri shot"><span>📷 Add from screenshot</span><input type="file" accept="image/*" onchange="betShot(this)"></label>`;
// above the "Your bets" heading, so folding that section can never hide them (Rick 2026-12-30 couldn't find the button)
const addBtns = `<div class="addbet">${shotBtn}<button class="btn" onclick="betAdd()">Add by hand</button></div>`;
function betList(all) {
  const csv = `<div class="betcsv">${all.length ? `<button class="k-lnk" onclick="exportCsv()">Export CSV</button>` : ""}<label class="k-lnk">Import CSV<input type="file" accept=".csv" hidden onchange="importCsv(this)"></label></div>`;
  if (!all.length) return `<div class="line muted small">No bets yet. Add one above, or tap “I bought this” on a pick or combo.</div>${csv}`;
  const ask = syncCode() || !all.some(b => b.result === "open") ? "" : `<div class="card askp"><div><b>Phone alert when a bet wins or loses</b><div class="tiny muted">Saves your bets online under a code, in the app's public files.</div></div><button class="btn pri" onclick="syncOn();toast('✓ Alerts are on for your bets')">Turn on</button></div>`;
  const G = finals();
  const row = b => {
    const q = Number(b.qty || 1), p = betStats([b]).pnl;
    return `<button type="button" class="betr" onclick="betEdit('${esc(b.id)}')"><span class="bn"><b>${esc(b.team)}</b> ${b.grade ? grd(b.grade, 1) : ""}<span class="tiny muted">${esc([b.game, `${qtyT(q)} × ${exact(b.price)}`].filter(Boolean).join(" · "))}</span></span>${b.result === "open" ? `<span class="small muted">${(n => n.t + (n.p != null ? ` · ${pctNow(n)}` : ""))(betNow(b, G))}</span>` : `<span class="small ${p >= 0 ? "ok" : "bad"}">${{ win: "Won", loss: "Lost", tie: "Tie" }[b.result]} <b>${money(p)}</b></span>`}</button>`;
  };
  const l = all.slice().reverse(), top = l.filter(b => b.result === "open"), done = l.filter(b => b.result !== "open"), show = S.allBets ? done : done.slice(0, 5);
  return `${ask}<div class="card bets">${top.concat(show).map(row).join("")}${done.length > show.length ? `<button type="button" class="showmore" onclick="S.allBets=1;render()">Show all ${all.length}</button>` : ""}</div>${csv}`;
}
// ---------- add or change a bet: one sheet for a screenshot, by hand, or a saved bet (Rick 2026-12-29) ----------
const betGames = () => (S.B.games || []).concat(S.B.nextWeek || []).map(g => ({ id: g.id, away: g.away, home: g.home, next: isNext(g.id) }));
window.betAdd = () => { if (!S.B) return; S.bs = { legs: [{}] }; betSheet(); };
window.betEdit = id => {
  const b = bets().find(x => x.id === id); if (!b) return;
  const legs = b.legs?.length ? b.legs.map(l => ({ gid: l.gameId, team: l.team, pts: l.pts })) : b.gameId ? [{ gid: b.gameId, team: b.team }] : null;
  S.bs = { id, legs: legs || [{}], other: !legs, text: legs ? "" : b.team, price: b.price, qty: b.qty, date: b.date, result: b.result };
  betSheet();
};
window.betShot = async inp => {
  const f = inp.files[0]; inp.value = ""; if (!f) return;
  const me = S.bs = { legs: [{}], img: URL.createObjectURL(f), busy: true };
  betSheet();
  let r = null;
  try { r = await SHOT.read(f, betGames(), () => { const z = $("#bsZoom"); if (z) z.textContent = "Zooming in for a closer look…"; }); } catch (e) { console.warn("screenshot", e); }
  if (S.bs !== me) return;      // closed or started over meanwhile
  me.busy = false;
  if (r?.bets?.length > 1) {      // the Positions screen: every bet on it, saved together
    me.many = r.bets.map(b => ({ legs: b.legs.length ? b.legs : [{}], price: b.price, qty: b.qty, other: b.other, text: b.text, note: b.no ? "It says No. Pick the team you need to win." : b.cut ? "Some teams are cut off. Add the missing ones." : SHOT.whole(b) ? "" : b.other ? "Check the name." : "Check the teams." }));
    for (const b of me.many) { const x = betFrom({ ...b }); b.had = !!x.dup; b.on = !x.dup && !x.err && !b.note; }
  } else if (!r) me.notes = ["Couldn't read this picture. Fill it in below."];
  else {
    Object.assign(me, { legs: r.legs.length ? r.legs : [{}], price: r.price, qty: r.qty, other: r.other, text: r.otherText });
    const miss = [!r.other && !(r.legs.length && r.legs.every(l => l.team)) && "team", r.price == null && "price", r.qty == null && "contracts"].filter(Boolean);
    me.notes = (r.other ? ["Looks like a total or player bet. Name it, then mark it won or lost yourself."] : [])
      .concat(miss.length && !r.notes.none && !r.notes.no ? [`Couldn't read the ${miss.join(" or ").replace(/ or (?=.* or )/, ", ")}. Fill in what's blank.`] : [], SHOT.say(r.notes));
  }
  if (!$("#modal").hidden) betSheet();
};
function betSheet() {
  const s = S.bs, G = betGames();
  if (s.many && !s.busy) return betMany();
  const opts = l => {
    const opt = (g, t) => `<option value="${esc(g.id)}|${esc(t)}"${l.gid === g.id && l.team === t ? " selected" : ""}>${esc(t)} · ${esc(g.away)} @ ${esc(g.home)}</option>`;
    const grp = (n, gs) => gs.length ? `<optgroup label="${n}">${gs.map(g => opt(g, g.away) + opt(g, g.home)).join("")}</optgroup>` : "";
    const at = l.gid && !l.team ? G.filter(g => g.id === l.gid) : [], old = l.gid && l.team && !G.some(g => g.id === l.gid);
    return `<option value="">Pick your team</option>${old ? `<option value="${esc(l.gid)}|${esc(l.team)}" selected>${esc(l.team)}</option>` : ""}${grp("On the screenshot", at)}${grp("This week", G.filter(g => !g.next && !at.includes(g)))}${grp("Next week", G.filter(g => g.next && !at.includes(g)))}`;
  };
  const leg = (l, i) => `<div class="bsl"><select aria-label="Team" data-leg="${i}" onchange="bsRead();betSheet()">${opts(l)}</select>${l.pts ? `<label class="bsp">Points<input data-pts="${i}" type="text" value="${l.pts > 0 ? "+" : ""}${esc(l.pts)}"></label>` : ""}${s.legs.length > 1 ? `<button type="button" class="x" aria-label="Remove team" onclick="bsRead();S.bs.legs.splice(${i},1);betSheet()">✕</button>` : ""}</div>`;
  openModal(`<div class="k-pbt">${s.id || s.back ? "Change bet" : "Add a bet"}</div>${s.img ? `<img class="bsimg" alt="Your screenshot" src="${s.img}">` : s.id || s.back ? "" : `<div class="addbet sh">${shotBtn}</div><div class="bsor">or fill it in</div>`}
    ${s.busy ? `<div class="bsbusy" role="status"><span class="spin"></span><span id="bsZoom">Reading your screenshot…</span><div class="tiny muted">The first time takes a little longer. The picture stays on this device.</div></div>` : `
    ${(s.notes || []).map(n => `<div class="bsn">⚠ ${esc(n)}</div>`).join("")}
    ${s.other ? `<label class="bsf">What you bet on<input id="bsText" type="text" maxlength="60" value="${esc(s.text || "")}"></label><label class="bsf" style="margin-top:10px">Date<input id="bsDate" type="date" value="${esc(s.date || today())}"></label>`
      : `<div class="k-pbl" style="margin-top:4px">${s.legs.length > 1 ? `${s.legs.length}-team combo` : "Team to win"}</div>${s.legs.map(leg).join("")}`}
    <div class="bslinks">${s.other ? "" : `<button type="button" class="k-lnk" onclick="bsRead();S.bs.legs.push({});betSheet()">+ Add team</button>`}<button type="button" class="k-lnk" onclick="bsRead();S.bs.other=!S.bs.other;betSheet()">${s.other ? "It's a team to win" : "Something else"}</button></div>
    <div class="form"><label class="bsf">Price ¢<input id="bsPrice" type="number" inputmode="decimal" min="0.1" max="99.9" step="0.1" value="${esc(s.price ?? "")}" oninput="bsSum()"></label><label class="bsf">Contracts<input id="bsQty" type="number" inputmode="decimal" min="0.01" step="any" value="${esc(s.qty ?? "")}" oninput="bsSum()"></label></div>
    ${s.id ? `<label class="bsf" style="margin-top:10px">Result<select id="bsRes">${[["open", "Open (fills in by itself)"], ["win", "Won"], ["loss", "Lost"], ["tie", "Tie"]].map(([k, l]) => `<option value="${k}"${s.result === k ? " selected" : ""}>${l}</option>`).join("")}</select></label>` : ""}
    <div id="bsSum" class="small muted"></div><div id="bsMsg" class="small bad" role="alert"></div>
    <button type="button" class="btn pri wide" onclick="bsSave()">${s.back ? "Done" : "Save bet"}</button>${s.id ? `<button type="button" class="k-lnk bsdel" onclick="bsDel()">Delete this bet</button>` : ""}`}`);
  if (!s.busy && !s.id && !s.back && !s.img && S.tab !== "live" && bets().length) $("#modalBody").insertAdjacentHTML("beforeend", `<button type="button" class="k-lnk bsdel" onclick="closeModal();seeBets()">See your bets (${bets().filter(b => b.result === "open").length} open)</button>`);
  if (!s.busy) bsSum();
}
// what's typed so far, kept when the sheet is redrawn
window.bsRead = () => {
  const s = S.bs, num = id => { const v = $(id)?.value; return v === "" || v == null ? null : Number(v); };
  s.price = num("#bsPrice"); s.qty = num("#bsQty");
  if ($("#bsText")) { s.text = $("#bsText").value.trim(); s.date = $("#bsDate").value; }
  if ($("#bsRes")) s.result = $("#bsRes").value;
  document.querySelectorAll("[data-leg]").forEach(el => {
    const l = s.legs[el.dataset.leg], [gid, team] = el.value.split("|"), pi = document.querySelector(`[data-pts="${el.dataset.leg}"]`);
    if (el.value) Object.assign(l, { gid, team }); else l.team = null;
    if (pi) l.pts = Number(pi.value.replace("−", "-")) || 0;
  });
};
window.betSheet = betSheet;
window.bsSum = () => {
  const p = Number($("#bsPrice").value), q = Number($("#bsQty").value);
  $("#bsSum").textContent = p > 0 && p < 100 && q > 0 ? `Cost ${usd(p * q / 100)} · pays ${usd(q)} if it wins` : "";
};
// one bet from what's on the sheet: {b} to save, {err} when something is missing, {dup} when the same open bet is already there
function betFrom(s, all = bets()) {
  if (s.other ? !s.text : s.legs.some(l => !l.team)) return { err: s.other ? "Type what you bet on." : "Pick your team first." };
  if (!s.other && new Set(s.legs.map(l => l.gid)).size < s.legs.length) return { err: "Two teams are from the same game. Remove one." };
  if (!(s.price > 0 && s.price < 100)) return { err: "Type the price you paid, from 0.1 to 99.9¢." };
  if (!(s.qty > 0)) return { err: "Type how many contracts you bought." };
  const old = s.id && all.find(b => b.id === s.id), l0 = s.legs[0], multi = !s.other && s.legs.length > 1;
  const legs = s.legs.map(l => ({ team: l.team, gameId: l.gid, ...(l.pts ? { pts: l.pts } : {}) }));
  const g = s.other ? null : gameBy()[l0.gid], c = g && [g.teams?.away, g.teams?.home].find(x => x?.team === l0.team);
  const what = s.other ? { kind: "other", team: s.text, game: "" }
    : multi ? { kind: "combo", team: legs.map(legName).join(legs.some(l => l.pts) ? ", " : "+"), game: `${legs.length}-team combo`, legs }
      : { kind: "single", team: legName(l0), game: g ? `${g.away} @ ${g.home}` : old?.game || "", gameId: l0.gid, ...(l0.pts ? { legs } : {}) };
  const same = old && (s.other ? !old.gameId && !old.legs?.length && old.team === s.text : betKey(old) === betKey(what));
  const dup = !s.id && all.some(b => b.result === "open" && Number(b.price) === s.price && Number(b.qty || 1) === s.qty && (s.other ? b.team === s.text : betKey(b) === betKey(what)));
  // the grade is the app's grade before kickoff; a bet added later gets none
  const grade = what.kind === "single" && !l0.pts && g?.state === "pre" ? { grade: gradeOf(c?.fair), call: c ? LBL(callOf(c)) : undefined } : {};
  const b = same ? { ...old } : { ...(old ? { id: old.id, date: old.date, week: old.week, season: old.season } : { date: today(), season: S.B.season }), ...what, ...grade };
  Object.assign(b, { price: s.price, qty: s.qty, result: s.result || "open" });
  if (!same && !s.other) b.week = betWeek(l0.gid);
  if (s.other) { b.date = s.date || today(); b.week = weekOn(b.date); }
  if (!old || old.result !== b.result) delete b.auto;
  return { b, old, dup };
}
window.bsSave = () => {
  bsRead();
  const s = S.bs, no = t => { $("#bsMsg").textContent = t; }, all = bets(), x = betFrom(s, all);
  if (x.err) return no(x.err);
  if (s.back) {      // one of several from a screenshot: back to the list
    const { back, at, ...b } = s;
    back.many[at] = { ...b, img: undefined, note: "", had: !!x.dup, on: !x.dup };
    S.bs = back; return betSheet();
  }
  if (x.dup && !s.dup) { s.dup = true; return no("This bet is already saved. Tap Save again to add it twice."); }
  if (x.old) all[all.indexOf(x.old)] = x.b; else all.push(x.b);
  if (x.b.kind === "single") localSet("lastQty", x.b.qty);
  saveBets(all); S.bs = null; closeModal(); render(); savedToast("✓ Bet saved");
};
const savedToast = t => toast(t, S.tab === "learning" || S.tab === "live" ? "" : `<button type="button" onclick="seeBets()">See your bets</button>`);
// ---------- several bets on one screenshot (Rick 2026-12-31, his Positions screen) ----------
const exact = p => `${Number(p)}¢`;      // the price as Robinhood shows it, not rounded
function betMany() {
  const s = S.bs, n = s.many.filter(b => b.on).length;
  const row = (b, i) => {
    const name = b.other ? esc(b.text || "Name not read") : b.legs.map(l => l.team ? esc(legName(l)) : `<span class="bad">?</span>`).join(", ");
    return `<div class="bmr${b.on ? " on" : ""}"><button type="button" class="bmc" role="checkbox" aria-checked="${!!b.on}" aria-label="Save this bet" onclick="bmTap(${i})">${b.on ? "✓" : ""}</button>
      <div class="bmt"><b>${name}</b><span class="small muted">${b.other || b.legs.length < 2 ? "" : `${b.legs.length}-team combo · `}${qtyT(b.qty)} × ${exact(b.price)} · cost ${usd(b.price * b.qty / 100)}</span>${b.had ? `<span class="small muted">Already saved</span>` : b.note ? `<span class="small bmw">⚠ ${esc(b.note)}</span>` : b.other ? `<span class="small muted">You mark this one won or lost</span>` : ""}</div>
      <button type="button" class="k-lnk" onclick="bmEdit(${i})">Change</button></div>`;
  };
  openModal(`<div class="k-pbt">${s.many.length} bets found</div><div class="bml">${s.many.map(row).join("")}</div><div id="bsMsg" class="small bad" role="alert"></div>
    <button type="button" class="btn pri wide" onclick="bmSave()"${n ? "" : " disabled"}>${n ? `Save ${n} bet${n > 1 ? "s" : ""}` : "Nothing to save"}</button>`);
}
window.bmTap = i => {
  const b = S.bs.many[i];
  if (!b.on && (b.note || betFrom({ ...b }).err)) return bmEdit(i);      // needs a look first
  b.on = !b.on; betSheet();
};
window.bmEdit = i => { const back = S.bs; S.bs = { ...back.many[i], legs: back.many[i].legs.map(l => ({ ...l })), img: back.img, notes: back.many[i].note ? [back.many[i].note] : [], back, at: i }; betSheet(); };
window.bmSave = () => {
  const all = bets(), add = S.bs.many.filter(b => b.on).map(b => betFrom({ ...b }, all).b).filter(Boolean);
  if (!add.length) return;
  saveBets(all.concat(add)); S.bs = null; closeModal(); render(); savedToast(`✓ ${add.length} bet${add.length > 1 ? "s" : ""} saved`);
};
window.seeBets = () => { document.querySelector('[data-tab="live"]').click(); window.scrollTo(0, 0); $("#toast")?.remove(); };
window.allBets = () => { localSet("fold.learning:Your bets", "1"); document.querySelector('[data-tab="learning"]').click(); };
window.toast = (t, more = "") => {
  $("#toast")?.remove();
  document.body.insertAdjacentHTML("beforeend", `<div id="toast" role="status"><span>${esc(t)}</span>${more}</div>`);
  const el = $("#toast"); setTimeout(() => el.remove(), 5000);
};
// NFL weeks run Tuesday to Monday
function weekOn(date) {
  const tue = d => { const x = new Date(d + "T12:00:00Z"); return Math.floor((x / 864e5 - 5) / 7); };
  return Math.max(1, Number(S.B.week) - (tue(today()) - tue(date)));
}
window.bsDel = () => { const id = S.bs.id; saveBets(bets().filter(b => b.id !== id)); S.bs = null; closeModal(); render(); };
function csvDownload(name, rows) {
  const s = rows.map(r => r.map(x => `"${String(x ?? "").replace(/"/g, '""')}"`).join(",")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([s], { type: "text/csv" }));
  a.download = name; a.click();
}
window.exportCsv = () => {
  const all = bets();
  let run = 0;
  const rows = [["date", "season", "week", "team", "game", "price_c", "contracts", "result", "profit_$", "running_$"]];
  for (const b of all) {
    const q = Number(b.qty || 1);
    const p = b.result === "win" ? (100 - b.price) * q : b.result === "loss" ? -b.price * q : b.result === "tie" ? (50 - b.price) * q : 0;
    run += p;
    rows.push([b.date, b.season, b.week, b.team, b.game, b.price, q, b.result, (p / 100).toFixed(2), (run / 100).toFixed(2)]);
  }
  rows.push([]); rows.push(["weekly lessons"]);
  for (const w of (S.L?.weekly || [])) rows.push([w.at, w.season, w.week, `${w.w}-${w.l}${w.t ? "-" + w.t : ""}`, w.acc + "%", w.brier, w.lesson]);
  for (const w of (S.L?.windows || [])) rows.push([w.at, w.season, w.week, w.label, w.lesson]);
  csvDownload("nfl-bets.csv", rows);
};
window.importCsv = inp => {
  const f = inp.files[0]; if (!f) return;
  f.text().then(t => {
    const lines = t.split(/\r?\n/).filter(Boolean);
    const hdr = lines.shift().split(",").map(x => x.replace(/"/g, ""));
    const out = [];
    for (const ln of lines) {
      const v = ln.match(/("([^"]|"")*"|[^,]*)(,|$)/g).map(x => x.replace(/,$/, "").replace(/^"|"$/g, "").replace(/""/g, '"'));
      const o = Object.fromEntries(hdr.map((h, i) => [h, v[i]]));
      if (!o.team || !o.price_c) continue;
      out.push({ date: o.date, season: o.season, week: o.week, team: o.team, game: o.game, price: Number(o.price_c), qty: Number(o.contracts || 1), result: o.result || "open" });
    }
    if (out.length) { saveBets(out); render(); }
  });
};

// ---------- infographic breakdown ----------
function tile(title, body, wide) { return `<div class="tile ${wide ? "wide" : ""}"><h4>${esc(title)}</h4>${body}</div>`; }
function hbar(lab, v, max, txt, alt) { const w = Math.max(0, Math.min(100, (v / max) * 100)); return `<div class="hb"><span class="lab">${esc(lab)}</span><span class="trk"><i class="${alt ? "alt" : ""}" style="width:${w}%"></i></span><span class="val">${esc(txt)}</span></div>`; }
function edgeTile(price, fair, fee) {
  if (price == null || fair == null) return `<div class="muted small">Fair or price missing</div>`;
  const edge = fair - price - fee;
  const W = 300, x = v => 10 + v / 100 * (W - 20);
  const v15 = fair - 15 - fee, v8 = fair - 8 - fee;
  return `<div class="big ${edge >= 15 ? "ok" : edge >= 8 ? "" : "muted"}">${edge >= 0 ? "+" : ""}${edge.toFixed(1)}¢ <span class="small muted">below our fair price, after ${fee}¢ fees</span></div>
  <svg viewBox="0 0 ${W} 34" width="100%"><rect x="10" y="12" width="${W - 20}" height="8" rx="4" fill="var(--bar)"/>
   ${v15 > 0 ? `<rect x="10" y="12" width="${x(v15) - 10}" height="8" rx="4" fill="var(--good)" opacity=".35"/>` : ""}
   ${v8 > 0 ? `<line x1="${x(v8)}" x2="${x(v8)}" y1="6" y2="26" stroke="var(--wait)" stroke-width="2"/>` : ""}
   ${v15 > 0 ? `<line x1="${x(v15)}" x2="${x(v15)}" y1="6" y2="26" stroke="var(--good)" stroke-width="2"/>` : ""}
   <rect x="${x(price) - 2}" y="6" width="4" height="20" rx="2" fill="var(--ink)"/>
   <rect x="${x(fair) - 2}" y="6" width="4" height="20" rx="2" fill="var(--fair)"/></svg>
  <div class="legend"><span><i class="lg" style="--k:var(--ink)"></i>price ${Math.round(price)}</span><span><i class="lg" style="--k:var(--fair)"></i>fair ${Math.round(fair)}</span>${v15 > 0 ? `<span><i class="lg" style="--k:var(--good)"></i>15¢ bar ${Math.round(v15)}</span>` : ""}${v8 > 0 ? `<span><i class="lg" style="--k:var(--wait)"></i>8¢ bar ${Math.round(v8)}</span>` : ""}</div>`;
}
function confTile(conf) {
  if (!conf) return "";
  return `<div class="row"><span class="big">${conf.score}%</span>${meter(conf)}</div><div class="small">Chance this team wins the game. Buy / Wait / Pass tells you if the price is good.</div><div class="tiny muted">Tested on 1,521 games: A+ (85%+) won 92%, A (75–85%) won 80%, B (60–75%) won 67%, C (45–60%) won 54%, F (under 45%) won 32%.${conf.missing ? " Some data missing for this game." : ""}</div>`;
}
function calibChart(rows, title) {
  if (!rows || !rows.length) return `<div class="muted small">No data yet</div>`;
  const W = 300, H = 90, bw = (W - 20) / rows.length;
  return `${title ? `<div class="tiny muted">${esc(title)}</div>` : ""}<svg viewBox="0 0 ${W} ${H + 24}" width="100%">${rows.map((r, i) => {
    const x = 10 + i * bw, hp = r.pred / 100 * H, ha = r.actual / 100 * H;
    return `<rect x="${x + 4}" y="${H - hp}" width="${bw / 2 - 6}" height="${hp}" fill="var(--bar)"/><rect x="${x + bw / 2}" y="${H - ha}" width="${bw / 2 - 6}" height="${ha}" fill="${r.actual + 3 < r.pred ? "var(--bad)" : "var(--good)"}"/>
      <text x="${x + bw / 2}" y="${H + 10}" text-anchor="middle">${esc(r.bucket)}</text><text x="${x + bw / 2}" y="${H + 20}" text-anchor="middle">${Math.round(r.pred)}→${Math.round(r.actual)}% n${r.n}</text>`;
  }).join("")}</svg>`;
}
function weekBars(bw) {
  const ks = Object.keys(bw || {});
  if (!ks.length) return "";
  const W = 300, H = 60, w = (W - 20) / ks.length;
  return `<svg viewBox="0 0 ${W} ${H + 14}" width="100%">${ks.map((k, i) => { const v = bw[k].right / bw[k].n; return `<rect x="${10 + i * w + 2}" y="${H - v * H}" width="${w - 4}" height="${v * H}" fill="var(--accent)"/><text x="${10 + i * w + w / 2}" y="${H + 11}" text-anchor="middle">W${k}</text>`; }).join("")}</svg>`;
}
function wxChart(hours) {
  if (!hours?.length) return "";
  const W = 300, H = 60, n = hours.length, w = (W - 20) / n;
  const mx = Math.max(30, ...hours.map(h => h.gust || 0));
  return `<svg viewBox="0 0 ${W} ${H + 26}" width="100%">${hours.map((h, i) => {
    const x = 10 + i * w, g = (h.gust || 0) / mx * H, s = (h.wind || 0) / mx * H;
    return `<rect x="${x + 3}" y="${H - g}" width="${w - 6}" height="${g}" fill="var(--wait)" opacity=".45"/><rect x="${x + 3}" y="${H - s}" width="${w - 6}" height="${s}" fill="var(--accent)"/>
      <text x="${x + w / 2}" y="${H + 10}" text-anchor="middle">${h.rel >= 0 ? "+" : ""}${h.rel}h</text><text x="${x + w / 2}" y="${H + 21}" text-anchor="middle">${Math.round(h.temp ?? 0)}° ${Math.round(h.gust ?? 0)}</text>`;
  }).join("")}<line x1="10" x2="${W - 10}" y1="${H - 15 / mx * H}" y2="${H - 15 / mx * H}" stroke="var(--bad)" stroke-dasharray="3 3"/></svg><div class="tiny muted">blue wind · orange gusts · red line 15 mph · temp°/gust per hour from kickoff</div>`;
}
function matchupBars(g) {
  const a = g.matchup?.[g.away], h = g.matchup?.[g.home];
  if (!a || !h) return `<div class="muted small">Rankings unavailable</div>`;
  const row = (lab, t, k) => t?.[k] ? hbar(`${lab}`, 33 - (t[k].rank || 32), 32, `#${t[k].rank} · ${(t[k].epa >= 0 ? "+" : "") + t[k].epa.toFixed(3)} · ${Math.round(t[k].ypg)}y`, k.endsWith("Def")) : `<div class="hb small muted">${lab} — Rankings unavailable</div>`;
  return `<div class="tiny muted">rank of 32 · EPA/play · yds/g</div>
    <div class="small"><b>${esc(g.away)} offense vs ${esc(g.home)} defense</b></div>${row("Pass off", a, "passOff")}${row("Pass def", h, "passDef")}${row("Run off", a, "runOff")}${row("Run def", h, "runDef")}
    <div class="small" style="margin-top:6px"><b>${esc(g.home)} offense vs ${esc(g.away)} defense</b></div>${row("Pass off", h, "passOff")}${row("Pass def", a, "passDef")}${row("Run off", h, "runOff")}${row("Run def", a, "runDef")}
    ${keyPl(g.away, a, g.home, h)}${keyPl(g.home, h, g.away, a)}`;
}
function keyPl(tn, t, on, o) {
  const P = t.players, Q = o.players;
  if (!P && !Q) return "";
  const one = (x, lab) => x ? hbar(lab + " " + x.name, x.rank ? (x.of || 32) + 1 - x.rank : 0, x.of || 32, x.rank ? `#${x.rank}/${x.of}` : "") + `<div class="tiny muted" style="margin:-2px 0 4px 78px">${esc(x.txt)}${x.q ? ` · <span style="color:var(--wait)">questionable</span>` : ""}</div>` : "";
  return `<div class="small" style="margin-top:8px"><b>${esc(tn)} players vs ${esc(on)} defenders</b></div>${one(P?.QB, "QB")}${one(Q?.Rush, "vs")}${one(P?.WR1, "WR")}${one(Q?.Cover, "vs")}${one(P?.RB1, "RB")}`;
}
function injTile(d) {
  if (!d) return "";
  if (d.pts != null) return `<div class="small">⭐ Next quarter only: ${d.pts} pt (≈${Math.abs(d.pts * 2.5).toFixed(1)}¢), dip alerts paused, then reverts.</div>`;
  const chips = d.starter || d.isQB ? [`base ${d.base}`, `reliance ×${d.rf}`, `matchup ×${d.mf}`, `time ×${d.tf}`, d.gate?.halve ? "backup ×0.5" : "backup ×1", d.state === "confirmed" ? "confirmed ✓" : d.state === "returned" ? "returned" : "watching"] : [d.state === "returned" ? "returned" : d.state === "watch" ? "watching" : "not a starter"];
  if (d.pf) chips.push(`his history ${d.pf} pt`);
  const w = Math.min(100, Math.abs(d.impact) / 4 * 100);
  return `<div class="tile" style="margin:4px 0"><div class="row"><b>${esc(d.full || d.name)}</b><span class="small muted">${esc(d.pos)} · Q${d.q} ${esc(d.clock || "")}</span><span class="sp"></span><b class="${Math.abs(d.impact) >= 1.5 ? "bad" : ""}">${d.impact} pt</b></div>
   <div class="hb"><span class="lab">impact</span><span class="trk"><i class="alt" style="width:${w}%"></i></span><span class="val">${Math.abs(d.impact) >= 1.5 ? "cut " + (Math.abs(d.impact) * 2.5).toFixed(1) + "¢" : "watch"}</span></div>
   ${chips.map(c => `<span class="chipf">${esc(c)}</span>`).join("")}
   <div class="tiny muted" style="margin-top:4px">${esc(d.relianceText || "")}${d.gate?.note ? " · " + esc(d.gate.note) : ""}${(d.flags || []).length ? " · " + esc(d.flags.join(", ")) : ""}</div>${histBlock(d.history, d.pfSrc)}</div>`;
}
const sg = v => v == null ? "—" : (v >= 0 ? "+" : "") + v.toFixed(1);
function histBlock(h, pfSrc) {
  if (!h) return "";
  let o = `<div style="margin-top:6px"><div class="small"><b>His history</b> · ${esc(h.line || "")}</div>`;
  if (h.events?.length) o += `<table class="qt"><tr><th>Wk</th><th>Q</th><th>Back</th><th>Rest Q</th><th>Next Q</th><th>After back</th><th>EPA/pl</th></tr>${h.events.map(e => `<tr><td>${e.week} ${esc(e.opp || "")}</td><td>${e.q}${e.clock ? " " + e.clock : ""}</td><td>${e.returned ? (e.minOut != null ? e.minOut + "m" : "yes") : "no"}</td><td>${sg(e.restQDelta)}</td><td>${sg(e.nextQDelta)}</td><td>${e.returned ? sg(e.afterRetNextQDelta) : "—"}</td><td>${e.epaDelta == null ? "—" : sg(e.epaDelta * 10) + "/10"}</td></tr>`).join("")}</table><div class="tiny muted">pts vs team's normal pace · EPA per 10 plays while out</div>`;
  if (h.without) o += `<div class="small">Games without him: ${h.without.missed} (wk ${h.without.weeksMissed.join(", ")}) · team EPA/play ${sg(h.without.epaDelta * 10)}/10 vs with him (${h.without.played}g)</div>`;
  const p = h.pos;
  if (p?.all?.n) o += `<div class="small muted">All ${p.all.n} ${esc(Object.keys(h).length ? "" : "")}league exits at his position: back ${p.all.returned}/${p.all.n}, next Q ${sg(p.all.nextQDeltaAll)} pts · starters who didn't return (n=${p.key.n}): next Q ${sg(p.key.nextQDelta)}, rest of game ${sg(p.key.swing)}</div>`;
  if (pfSrc) o += `<div class="tiny muted">His own number used: ${esc(pfSrc)} — shrunk 50%, capped −1 pt.</div>`;
  return o + `</div>`;
}
function partsTile(c) {
  const p = c.parts || {};
  if (p.spread == null) return `<div class="muted small">No sportsbook line</div>`;
  const items = [["Line", p.spread], ["EPA adj", p.epa], ["Weather", p.weather], ["Injuries", p.inj]];
  if (p.ngs) items.push(["QB tracking", p.ngs]);
  const mx = Math.max(6, ...items.map(i => Math.abs(i[1] || 0)));
  return items.map(([k, v]) => `<div class="hb"><span class="lab">${k}</span><span class="trk"><i class="${(v || 0) < 0 ? "alt" : ""}" style="width:${Math.abs(v || 0) / mx * 100}%"></i></span><span class="val">${(v || 0) >= 0 ? "+" : ""}${(v || 0).toFixed(1)} pt</span></div>`).join("") +
    `<div class="tiny muted">= ${p.pts >= 0 ? "+" : ""}${p.pts} pts × ${p.shrink} ÷ 13.5 → win chance${p.eqwd ? ` ${p.eqwd > 0 ? "+" : "−"}${Math.abs(p.eqwd)}¢ Elite QB, weak D` : ""} → fair ${ct1(c.fair)}</div>`;
}
function gaugeTile(g, c) {
  if (g.spreadHome == null) return `<div class="muted small">No sportsbook line</div>`;
  const m = c.side === "home" ? -g.spreadHome : g.spreadHome;
  return `<div class="kv"><span>Spread</span><span><b>${c.team} ${m > 0 ? "−" : "+"}${Math.abs(m)}</b> ${esc(g.book || "")}</span><span>Total</span><span><b>${g.total ?? "—"}</b></span><span>Line says</span><span><b>${ct1(c.fair)}</b></span><span>Market</span><span><b>${ct(c.price)}</b></span></div>${priceBar(c.price, c.fair)}`;
}
function timeline(g) {
  const qs = g.quarters || [];
  if (!qs.length) return `<div class="muted small">Not started</div>`;
  const W = 300, H = 60, mx = Math.max(7, ...qs.map(q => Math.max(q.cumAway, q.cumHome)));
  const pts = k => qs.map((q, i) => `${10 + (i + 1) * (W - 20) / Math.max(4, qs.length)},${H - q[k] / mx * H}`).join(" ");
  return `<svg viewBox="0 0 ${W} ${H + 14}" width="100%"><polyline fill="none" stroke="var(--accent)" stroke-width="2" points="10,${H} ${pts("cumAway")}"/><polyline fill="none" stroke="var(--wait)" stroke-width="2" points="10,${H} ${pts("cumHome")}"/>${qs.map((q, i) => `<text x="${10 + (i + 1) * (W - 20) / Math.max(4, qs.length)}" y="${H + 11}" text-anchor="middle">Q${q.q} ${q.cumAway}-${q.cumHome}</text>`).join("")}</svg><div class="tiny muted">blue ${esc(g.away)} · orange ${esc(g.home)}</div>`;
}
window.openBreakdown = key => {
  const c = callsBy()[key]; if (!c) return;
  const g = gameBy()[c.gameId];
  const live = c.state === "in";
  const fair = live ? c.liveFair : c.fair;
  const L = S.L || {};
  const useRev = (L.totals?.reviewed || 0) >= 20;
  const calRows = (useRev ? L.calibration : L.backtest?.calibration) || [];
  const calC = (useRev ? L.calibConf : L.backtest?.calibConf) || [];
  const inj = (g.injLive || []).filter(i => i.team === c.team);
  const curInj = (g.injuries || []).filter(i => i.team === c.team && i.starter);
  const combos = [];
  for (const cat of ["standard", "combined"]) for (const [k, r] of Object.entries(S.B.combos[cat] || {})) if (r.combo?.legs.some(l => l.team === c.team && l.gameId === c.gameId)) combos.push({ k, cat, r });
  const call = callOf(c);
  openModal(`<div class="row"><b style="font-size:20px">${esc(c.team)}</b><span class="muted">${esc(MU(c))} · ${kick(g.kickoff)}</span></div>
   <div class="row" style="margin:6px 0 10px"><span class="hero">${ct(c.price)}</span><span class="pill c-${call}">${LBL(call)}</span><span class="sp"></span><span class="small">${call === "Wait" ? `Buy at ${ct(live ? c.liveBuyAt : c.buyAt)} · ` : ""}Fair ${ct1(fair)}</span></div>
   <div class="ig">
    ${tile("Fair vs market", edgeTile(c.price, fair, c.fee ?? 2), true)}
    ${tile("Win chance", confTile(c.confidence))}
    ${tile("How fair was built", partsTile(c))}
    ${tile("Spread / total vs market", gaugeTile(g, c))}
    ${tile("Were our chances right? — by fair price", calibChart(calRows))}
    ${tile("Were our chances right? — by win chance", calibChart(calC))}
    ${tile("Injuries", (inj.length ? inj.map(injTile).join("") : "") + (curInj.length ? curInj.map(i => `<span class="chipf">${esc(i.pos)} ${esc(i.short)} ${esc(i.status)}</span>`).join("") : (inj.length ? "" : `<div class="small muted">No key injuries</div>`)), true)}
    ${tile("Weather by hour", g.indoor ? `<div class="small">Indoors — weather not used</div>` : g.weather?.hours ? wxChart(g.weather.hours) : `<div class="small muted">Weather unavailable</div>`, true)}
    ${tile("Matchups (nflverse)", matchupBars(g), true)}
    ${tile("Score by quarter", timeline(g))}
    ${tile("Turnovers · QB", g.turnovers ? `<div class="kv"><span>${esc(g.away)}</span><span>${g.turnovers[g.away] ?? 0} TO · ${esc(g.qb?.[g.away]?.starter || "")}${g.qb?.[g.away]?.change ? " → " + esc(g.qb[g.away].change.to) : ""}</span><span>${esc(g.home)}</span><span>${g.turnovers[g.home] ?? 0} TO · ${esc(g.qb?.[g.home]?.starter || "")}${g.qb?.[g.home]?.change ? " → " + esc(g.qb[g.home].change.to) : ""}</span></div>` : `<div class="small muted">Not started</div>`)}
    ${combos.length ? tile("Combo legs", combos.map(({ k, cat, r }) => `<div class="small"><b>${k}-leg ${cat === "combined" ? "combined" : ""}</b> · hits ${pct(r.combo.hit)} · cost ${ct1(r.combo.cost)}<br>${r.combo.legs.map(l => `${l.team} ${ct(l.price)} (${pct(l.fair)})`).join(" · ")}</div>`).join(""), true) : ""}
   </div>`);
};

// ---------- share the app (Rick 2026-11-25) ----------
const APP_URL = SITE.url;
function shareCard() {
  return `<div class="card"><h3>Share the app</h3>
   <div class="small">Send the link to a friend. It works on any phone or computer, nothing to sign up for. Their bet log stays on their phone, and your alerts stay yours.</div>
   <button class="btn pri" style="margin-top:10px;width:100%" onclick="shareApp()">Share app</button>
   <div id="shareRes" class="small"></div></div>`;
}
window.shareApp = async () => {
  const data = { title: SITE.name, text: "NFL picks helper (suggestions only):", url: APP_URL };
  if (navigator.share) { try { await navigator.share(data); return; } catch (e) { if (e && e.name === "AbortError") return; } }
  let ok = false;
  try { await navigator.clipboard.writeText(APP_URL); ok = true; } catch (e) {}
  openModal(`<h2>Share the app</h2><div class="small">${ok ? `<span class="ok">Link copied.</span> Paste it in a text or email.` : `Copy this link and send it:`}</div>
   <input readonly value="${APP_URL}" style="width:100%;margin-top:8px" onclick="this.select()">
   <div class="row" style="margin-top:12px"><span class="sp"></span><button class="btn pri" onclick="closeModal()">Done</button></div>`);
};

// ---------- suggestions box (Rick 2026-11-26): anyone using the shared app can leave an idea. Sent through the same
// free ntfy mailbox as cloud save; the cloud loop saves them to data/suggestions.json for everyone to see.
// Nothing changes in the app by itself: Rick reviews each one and decides.
function ideasMine() { try { return JSON.parse(localGet("ideas") || "[]"); } catch (e) { return []; } }
async function ideasPull() {
  try { S.ideas = (await fetch("data/suggestions.json?t=" + Date.now()).then(r => r.ok ? r.json() : null))?.ideas || []; }
  catch (e) { S.ideas = S.ideas || []; }
  if (S.tab === "setup") { const el = $("#ideasList"); if (el) el.innerHTML = ideasList(); }
}
function ideasList() {
  const saved = (S.ideas || []).slice().reverse();
  const have = new Set(saved.map(x => x.id));
  const wait = ideasMine().filter(x => !have.has(x.id) && Date.now() - Date.parse(x.at) < 864e5);
  const row = (x, pend) => `<div class="idea"><div class="small"><b>${esc(x.name)}</b> <span class="muted">· ${pend ? "sending, shows for everyone in about 10 min" : ago(x.at)}</span></div>
    <div class="small">${esc(x.text)}</div>${pend ? "" : `${x.feature ? featBtn(x.feature) : ""}<button class="btn sm" onclick="ideaCopy('${esc(x.id)}',this)">Copy</button>`}</div>`;
  const all = [...wait.reverse().map(x => row(x, true)), ...saved.slice(0, S.ideasAll ? 300 : 5).map(x => row(x, false))];
  if (!all.length) return `<div class="small muted" style="margin-top:8px">No suggestions yet.</div>`;
  return all.join("") + (saved.length > 5 && !S.ideasAll ? `<button class="btn sm" style="margin-top:6px" onclick="S.ideasAll=1;$('#ideasList').innerHTML=ideasList()">Show all ${saved.length}</button>` : "");
}
// A built suggestion gets "feature": "<key>" in suggestions.json. It stays off until each person turns it on
// for their own app (this device only). Code checks featOn("<key>").
const featOn = k => localGet("feat." + k) === "1";
const featBtn = k => `<button class="btn sm ${featOn(k) ? "" : "pri"}" onclick="featToggle('${esc(k)}')">${featOn(k) ? "✓ On in my app · Turn off" : "Add to my app"}</button>`;
window.featToggle = k => { localSet("feat." + k, featOn(k) ? "" : "1"); render(); };
function ideasCard() {
  if (!S.ideas) ideasPull();
  return `<div class="card"><h3>Suggestions</h3>
   <div class="small">Have an idea for the app? Leave it here. Everyone using the app can see it. ${esc(SITE.owner)} picks which ideas get built. A built idea gets an <b>Add to my app</b> button, and it only changes your app if you tap it.</div>
   <input id="ideaName" placeholder="Your name" maxlength="30" value="${esc(localGet("ideaName") || "")}" style="width:100%;margin-top:8px">
   <textarea id="ideaText" placeholder="Your suggestion" maxlength="600" rows="3" style="width:100%;margin-top:8px;resize:vertical"></textarea>
   <button class="btn pri" style="margin-top:8px;width:100%" onclick="ideaSend()">Send suggestion</button>
   <div id="ideaMsg" class="small"></div>
   <div id="ideasList">${ideasList()}</div></div>`;
}
window.ideaSend = () => {
  const name = ($("#ideaName")?.value || "").trim().slice(0, 30), text = ($("#ideaText")?.value || "").trim().slice(0, 600);
  if (text.length < 3) { $("#ideaMsg").textContent = "Type a suggestion first."; return; }
  localSet("ideaName", name);
  const x = { id: newId(), name: name || "Someone", text, at: nowIso() };
  try { fetch(`${SYNC_SERVER}/${SYNC_TOPIC}`, { method: "POST", body: JSON.stringify({ v: 1, op: "idea", idea: { id: x.id, name: x.name, text } }) }).catch(() => {}); } catch (e) {}
  localSet("ideas", JSON.stringify([...ideasMine(), x].slice(-20)));
  $("#ideaText").value = "";
  $("#ideaMsg").innerHTML = `<span class="ok">Thanks! Sent.</span>`;
  $("#ideasList").innerHTML = ideasList();
};
window.ideaCopy = async (id, btn) => {
  const x = (S.ideas || []).find(i => i.id === id); if (!x) return;
  const t = `Suggestion for the ${SITE.name} app from ${x.name}: ${x.text}`;
  try { await navigator.clipboard.writeText(t); btn.textContent = "Copied"; } catch (e) { openModal(`<h2>Copy</h2><textarea readonly rows="4" style="width:100%">${esc(t)}</textarea><div class="row" style="margin-top:12px"><span class="sp"></span><button class="btn pri" onclick="closeModal()">Done</button></div>`); }
};

// ---------- add to home screen ----------
let _bip = null;
window.addEventListener("beforeinstallprompt", e => { e.preventDefault(); _bip = e; });
const isStandalone = () => window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const isIOS = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
function installCard() {
  if (isStandalone()) return `<div class="card"><h3>On your home screen</h3><div class="small"><span class="ok">✓ Installed.</span> You're using the app version.</div></div>`;
  return `<div class="card"><h3>Put the app on your home screen</h3>
   <div class="small">One tap from your home screen, full screen, no browser bars.</div>
   <button class="btn pri" style="margin-top:10px;width:100%" onclick="installApp()">Add to Home Screen</button></div>`;
}
const STEP = (n, html) => `<div class="leg" style="cursor:default"><span class="tb sm" style="--c:#16a34a">${n}</span><div class="small" style="min-width:0">${html}</div></div>`;
const SHARE_IC = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:-3px"><path d="M12 3v12"/><path d="M8 7l4-4 4 4"/><path d="M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7"/></svg>`;
window.installApp = async () => {
  if (_bip) { _bip.prompt(); try { await _bip.userChoice; } catch (e) {} _bip = null; render(); return; }
  const ua = navigator.userAgent;
  const chromeIOS = /CriOS/.test(ua), otherIOS = /FxiOS|EdgiOS|GSA\//.test(ua);
  let steps;
  if (isIOS() && chromeIOS) {
    steps = [
      `Tap the <b>Share</b> button ${SHARE_IC} at the top right, next to the web address.`,
      `Scroll down the list and tap <b>Add to Home Screen</b>.`,
      `Tap <b>Add</b>. The ${esc(SITE.name)} icon appears on your home screen.`];
  } else if (isIOS() && !otherIOS) {
    steps = [
      `Tap the <b>•••</b> button at the bottom right of Safari. (On older iPhones, tap the <b>Share</b> button ${SHARE_IC} at the bottom of the screen instead and skip to step 3.)`,
      `Tap <b>Share</b> ${SHARE_IC}.`,
      `Scroll down and tap <b>Add to Home Screen</b>. If you only see a short list, tap <b>View More</b> first.`,
      `Leave <b>Open as Web App</b> on, then tap <b>Add</b>.`];
  } else if (isIOS()) {
    steps = [`This browser can't add apps to the home screen. Tap <b>Copy link</b> below, open <b>Safari</b>, paste the link, then tap the button again.`];
  } else {
    steps = [
      `Open your browser menu (<b>⋮</b> or <b>•••</b>).`,
      `Tap <b>Add to Home screen</b> or <b>Install app</b>.`,
      `Tap <b>Install</b> / <b>Add</b>.`];
  }
  openModal(`<h2>Add to Home Screen</h2>${steps.map((t, i) => STEP(i + 1, t)).join("")}
    <div class="small muted" style="margin-top:10px">Apple doesn't let a website add itself, so this takes 3 taps once. Siri can't do it.</div>
    <div class="row" style="margin-top:12px"><button class="btn" onclick="copyLink()">Copy link</button><span class="sp"></span><button class="btn pri" onclick="closeModal()">Got it</button></div>
    <div id="copyRes" class="small"></div>`);
};
window.copyLink = async () => {
  const url = location.origin + location.pathname;
  try { await navigator.clipboard.writeText(url); $("#copyRes").innerHTML = `<span class="ok">Link copied.</span>`; }
  catch (e) { $("#copyRes").textContent = url; }
};

// ---------- owner tools: open GitHub, so they only work for whoever runs the app (site.js ownerTools) ----------
function ownerCards() {
  return `<div class="card"><h3>Sharper line (many sportsbooks)</h3><div class="small">${S.B.odds?.enabled ? `<span class="ok">On</span> · last check ${ago(S.B.odds.fetchedAt)}${S.B.odds.left != null ? ` · ${S.B.odds.left} free lookups left this month` : ""}${S.B.odds.error ? `<br><span class="bad">${esc(S.B.odds.error)}</span>` : ""}` : `Off — using ESPN's single sportsbook. To switch on: get a free key at the-odds-api.com and save it in GitHub settings as <b>ODDS_API_KEY</b>.`}</div>${S.B.odds?.enabled ? `<div style="margin-top:8px">${oddsBtn()}</div><div class="tiny muted" style="margin-top:4px">Opens GitHub → tap “Run workflow” → Run. Checks run by themselves every 20 min during games, every 30 min in the 2 h before kickoff and at 9 AM + 6 PM otherwise. A tap within 30 min of the last check is skipped to save the monthly limit.</div>` : ""}</div>
  <div class="card"><h3>Sunday inactives check</h3><div class="small">Re-checks inactives and backups now.</div>
   <a class="btn" href="https://github.com/${REPO}/actions/workflows/manual.yml" target="_blank" rel="noopener">Run inactives check</a>
   <div class="tiny muted" style="margin-top:4px">Opens GitHub → tap “Run workflow”, pick <code>inactives</code>.</div></div>`;
}

// ---------- setup + system ----------
function setup() {
  const p = S.B.push || {};
  const topic = localGet("topic") || "";   // never show the owner's server topic (app is shared)
  const h = S.B.health || {};
  return `<div class="ptitle">Setup</div>
  ${teamsCard()}
  ${syncCard()}
  <div class="card"><h3>Phone alerts</h3>
   <div class="small">Status: ${(p.hasTopic || p.topic) ? `<span class="ok">on — server alerts go only to the app owner's phone</span>` : `<span class="bad">no topic on server</span>`}${p.lastNote ? `<br>${esc(String(p.lastNote).replace(/^(\d{4}-\d\d-\d\dT[\d:]+Z)/, m => "Last: " + ago(m)))}` : ""}</div>
   <div class="row" style="margin-top:8px"><input id="topic" placeholder="ntfy topic" value="${esc(topic)}" style="flex:1"><button class="btn pri" onclick="testPush()">Test</button></div>
   <div id="testRes" class="small"></div>
   <div class="small" style="margin:8px 0">Buzzes for: <b>game-day summary</b> (Thu &amp; Sun 11 AM) · Buy now · Wait prices hit · slow prices · sportsbook gaps (8¢+, needs the Odds API key) · live dips · <b>big swings</b> (ESPN win % moves 15+ pts, info only) · <b>injury news</b> (starter ruled out, confirmed out in-game, QB change) · <b>your price alerts</b> · <b>pick changes</b> (a pick flips side or grade before kickoff, with the reason).</div>
   <ol class="small"><li>Install the free <b>ntfy</b> app (App Store / Google Play).</li><li>Tap <b>+</b>, type the topic above, Subscribe.</li><li>Tap <b>Test</b> here — your phone should buzz.</li></ol>
   ${OWNER_TOOLS ? `<div class="small"><a href="https://github.com/${REPO}/settings/secrets/actions" target="_blank" rel="noopener">Change the alert channel name</a> (opens GitHub settings: tap <b>NTFY_TOPIC</b>, paste the new name, tap Update).</div>` : ""}
  </div>
  <div class="card"><h3>"I bought this" button</h3><div class="small">One tap on an opened game or a combo saves the bet, price filled in.</div><div class="row" style="margin-top:8px">${[["on", "Show"], ["off", "Hide"]].map(([k, l]) => `<button class="btn${(showBought() ? "on" : "off") === k ? " pri" : ""}" onclick="localSet('bought','${k}');render()">${l}</button>`).join("")}</div></div>
  <div class="card"><h3>Display</h3><div class="row">${[["light","Light"],["dark","Dark"],["auto","Auto"]].map(([k,l]) => `<button class="btn${(document.documentElement.dataset.theme || "dark") === k ? " pri" : ""}" onclick="theme('${k}')">${l}</button>`).join("")}</div></div>
  ${shareCard()}
  ${installCard()}
  ${ideasCard()}
  ${OWNER_TOOLS ? ownerCards() : ""}
  <div class="card"><h3>Feed health</h3>${healthTable(h)}</div>
  <details class="others"><summary>How it all works · formulas, rules, data sources</summary>
  <div class="card doc"><h3>How pricing works</h3>
   <p><code>fair = Φ((line + weather + fresh injury news + QB stats) × 1.15 ÷ 13.5)</code>. The 1.15 scale was fitted on 1,359 games (2021–25) and checked on 2026: calibrated in every bucket. The old ×0.85/×0.80 shrink priced favorites too cheap and lost money in testing, so it's gone.</p>
   <p>Weather/run +1.0–1.5 pts to the run-heavy team in open air if wind ≥15 mph or ≤35°F. 2+ starting WR/CB out −3, only when the news is fresh (not already out when the week began, line moved &lt;2 pts). A starting QB out before the game is already in the line; during a game it is −3.5. The starting QBs' Next Gen Stats move a game up to 2 pts, and “Elite QB, weak D” adds 3¢.</p>
   <p>EPA is shown (matchup bars, breakdown) but not added to the price: every EPA weight tested made the fairs worse.</p>
   <p>Edge = fair − price − fee (fee 2¢: Robinhood commission ≤1¢ + exchange fee ≤1¢). <b>Buy</b> ≥15¢. <b>Wait for a dip</b> 8–15¢, buy-at = fair − 15¢ − fee. Else <b>Pass</b>.</p>
   <p>Grade = the chance the team wins the game (from the line). A+ 85%+, A 75–85%, B 60–75%, C 45–60%, F under 45%. In testing A+ picks won 92%, A 80%, B 67%, C 54%, F 32%. It is not a price rating: Buy / Wait / Pass is. Combos are graded by their hit chance: A 1 in 3 or better, B 1 in 7, C 1 in 14, F rarer.</p>
   <p>Combos: every game set, every side (2^N). Hit % = product of fairs. Max pay = fair − 2¢. One leg per game (same-game legs are correlated). Shoe-in = fair ≥70¢ only.</p></div>
  <div class="card doc"><h3>How it works — rules</h3><ul class="small">
   <li>Live dip alert needs: price ≥15¢ under live fair after fees, AND payout up ≥20% vs the pre-drop price (profit = 100 − price; 60¢→52¢ = 40→48 = +20%), AND a lopsided game (spread ≥7).</li>
   <li>No alerts with under 5:00 left in Q4 or in OT.</li><li>QB change in Q1–Q3 (or Q4 within 14) pauses that team. Q4 garbage time (lead ≥21) ignored.</li>
   <li>2+ turnovers = downgrade, never a dip buy.</li><li>Live checks every 10 min while games are on. Live fair = ESPN win probability, minus injury cuts.</li></ul></div>
  <div class="card doc"><h3>Injury formula</h3><p class="small"><code>Impact = Base × Reliance × Matchup × Time × Confirmed</code>; fair cut ≈ Impact × 2.5¢. Base WR −2.0, CB −1.0, DL −1.25, LB −1.25, ST −1.0, OL/S/RB/TE 0. Reliance clamp(0.6 + 0.4 × share ÷ median, 0.8–1.2) — the written 0.8 + 0.4 didn't match your worked examples, so this version reproduces them. Matchup CB/S: 0.7 + 0.6 × opp pass share; DL/LB: run share. Time 0.25 + 0.75 × secs left ÷ 3600. Confirmed only when out through the next quarter or ruled out. Proven backup halves. Multiple: worst + 0.5 × second, cap −3. QB −3.5 × Time (cap −4, halved for a proven backup). |Impact| &lt;1.5 = watch; ≥1.5 cut fair + pause dips that quarter; ≥2.0 also pause Buy/Wait. ⭐ NextQFactor: top-10 (prior-week EPA) or QB out → −1.0 pt (−1.5 QB) next quarter only.</p></div>
  <div class="card doc"><h3>Data sources & limits</h3><ul class="small">
   <li>Prices: Kalshi public API (no sign-in). It's a <b>proxy</b> — Robinhood routes NFL contracts to Kalshi, Rothera or Crypto.com per contract. Always confirm the price in the Robinhood app.</li>
   <li>Scores, odds (one book), injuries, win probability: ESPN unofficial API (can change without notice).</li>
   <li>Stats, EPA, depth charts, rosters, snaps: nflverse (weekly).</li><li>Weather: Open-Meteo forecast, hourly kickoff −1h to +5h, gusts included.</li>
   <li>Final inactives only at T-90 min. QB change inferred from play-by-play, with lag. No free backup grade — derived from nflverse.</li>
   <li>Bet log lives on this device only. Use Export/Import CSV to move it between phone and computer.</li></ul></div>
  <div class="card doc"><h3>Honest edge</h3><ul class="small"><li>Realistic edge 1–3¢. Model error ±3–5 pts pregame (the free model matches the sportsbook; edge = Kalshi lagging the line or late news), ±5–8 live. Markets are efficient.</li><li>Backtest market price was devigged moneyline — Kalshi history isn't free (biggest gap).</li><li>Weather rule never fired in Weeks 1–11. Live backtest estimated, not traded. 10-leg combos are essentially unplayable at a 1¢ tick after fees.</li><li>Backtest P&L was driven by Week 9 — not an edge.</li></ul></div>
  </details>`;
}
function healthTable(h) {
  const fails = Object.entries(S.B?.stepFails || {});
  const steps = `<div class="small" style="margin-top:8px"><b>Background jobs:</b> ${fails.length ? fails.map(([k, v]) => `<span class="bad">${esc(k)}</span> <span class="muted">(${esc(v.error || "")})</span>`).join(" · ") : `<span class="ok">all ran fine</span>`}</div>`;
  return `<div class="kv small">${Object.entries(h).map(([k, v]) => `<span><b>${esc(k)}</b></span><span>${v.ok ? `<span class="ok">ok</span>` : `<span class="bad">down</span>`} · last ok ${ago(v.lastOk)}${v.error && !v.ok ? " · " + esc(v.error) : ""}</span>`).join("")}</div>${steps}`;
}
const legalFoot = () => `<div class="legal">Suggestions only, not betting advice. No pick is a sure thing.<br><a href="record.html">Track record</a> · <a href="terms.html">Terms</a> · <a href="privacy.html">Privacy</a></div>`;
window.theme = t => { document.documentElement.dataset.theme = t || "auto"; localSet("theme", t || "auto"); render(); };
window.testPush = () => {
  const t = $("#topic").value.trim();
  if (!t) { $("#testRes").textContent = "Enter a topic first."; return; }
  localSet("topic", t);
  fetch(`${(S.B.push && S.B.push.server) || "https://ntfy.sh"}/${encodeURIComponent(t)}`, { method: "POST", body: `Test from ${SITE.name} ✅`, headers: { Title: `${SITE.name} test` } })
    .then(r => { $("#testRes").innerHTML = r.ok ? `<span class="ok">Sent — check your phone.</span>` : `<span class="bad">Failed (${r.status}).</span>`; })
    .catch(e => { $("#testRes").innerHTML = `<span class="bad">Failed: ${esc(e.message)}</span>`; });
};
function systemModal() {
  const h = S.B.health || {};
  const au = (S.L?.audit || []).slice().reverse();
  openModal(`<h2>⚙ System / Details</h2><div class="card"><h3>Feeds</h3>${healthTable(h)}<div class="small muted" style="margin-top:6px">Board ${ago(S.B.generatedAt)} · stats ${ago(S.B.tablesBuiltAt)}</div></div>
   <div class="card"><h3>Phone alerts</h3><div class="small">${esc(S.B.push?.lastNote || "No push sent yet")}</div></div>
   <div class="card"><h3 class="u" onclick="document.getElementById('aud').hidden=!document.getElementById('aud').hidden">Audit trail (${au.length})</h3>
   <div id="aud" hidden>${au.map(a => `<div class="small line">${esc(a.t.slice(5, 16).replace("T", " "))} · <b>${esc(a.team)}</b> ${esc(a.from || "new")} → ${esc(a.call)} · fair ${ct1(a.fair)} · price ${ct(a.price)}${a.buyAt ? ` · buy ${ct(a.buyAt)}` : ""} · conf ${a.conf}</div>`).join("")}</div></div>`);
}
window.systemModal = systemModal;

// ---------- modal / render ----------
// Rick 2026-11-26: US spelling. Saved data can still hold older UK words, so convert on the way to the screen.
const US = h => String(h).replace(/avourite/g, "avorite").replace(/([Dd])efence/g, "$1efense").replace(/([Cc])olour/g, "$1olor").replace(/([Ff])avour/g, "$1avor");
function openModal(html) { $("#modalBody").innerHTML = US(html); foldify($("#modalBody"), "m"); $("#modal").hidden = false; }
function closeModal() { $("#modal").hidden = true; }
window.closeModal = closeModal;

// ---------- modes and sportsbook odds ----------
// Rick 2026-12-15: Edge is the first tab and the default for new visitors
// Rick 2026-12-29: two tabs, Edge (Locks, Edge, Predictions and sportsbook in one) and Playoffs. Any older saved tab opens the Edge.
S.mode = localGet("mode") === "po" ? "po" : "edge";
window.setMode = m => { if (S.mode === m) return; shutNext(); S.mode = m; localSet("mode", m); window.scrollTo(0, 0); render(); };
const am = o => o == null ? "—" : Math.abs(o) === 100 ? "+100" : (o > 0 ? "+" : "−") + Math.abs(Math.round(o));
const amDec = o => o > 0 ? 1 + o / 100 : 1 + 100 / -o;
const decAm = d => d >= 2 ? Math.round((d - 1) * 100) : Math.round(-100 / (d - 1));
const pAm = p => { if (p == null || p <= 0 || p >= 100) return null; const q = p / 100, o = q >= 0.5 ? -100 * q / (1 - q) : 100 * (1 - q) / q, r = Math.ceil(o / 5 - 1e-9) * 5; return Math.abs(r) >= 100 ? r : 100; };
const sbCall = c => c.sb?.call || "Pass";
const usd = x => "$" + (x >= 100 ? Math.round(x).toLocaleString() : x.toFixed(2));
// Sportsbook edge vs Prediction edge (Rick 2026-11-25): same win chance against both prices, after costs
// (Robinhood: price + fee; sportsbook: the odds' implied %, vig included). Info only: Buy/Wait/Pass is the Robinhood price.
function wherePlace(c) {
  if (c.state !== "pre" || c.edge == null || c.sb?.edge == null || c.price == null || c.sbOdds == null) return "";
  const rhE = c.edge, sbE = c.sb.edge, d = sbE - rhE, fee = c.fee ?? 2;
  const rhOdds = decAm(100 / Math.min(99.5, c.price + fee));
  const head = Math.abs(d) < 1 ? "About the same at both" : d > 0 ? "Better at the sportsbook" : "Better on Robinhood";
  const n = x => (x >= 0 ? "+" : "−") + Math.abs(x).toFixed(1);
  return `<div class="info where"><b>${head}</b> · ${am(c.sbOdds)}${c.sbBook ? ` (${esc(c.sbBook)})` : ""} vs ${ct(c.price)} ≈ ${am(rhOdds)} after fees<br><span class="muted">Edge: sportsbook ${n(sbE)} · Robinhood ${n(rhE)} points<br>$10 wins ${usd(10 * (amDec(c.sbOdds) - 1))} at the sportsbook · fair odds ${am(pAm(c.fair))} · ${bookSay(sbCall(c), c.sb.betAt)}${sbCall(c) === "Pass" && c.fair > 15 ? ` (Buy at ${am(pAm(c.fair - 15))} or longer)` : ""}</span></div>`;
}
// ---------- The Edge (Rick 2026-12-03) ----------
// Our own score (engine/edge.py), made with NO odds or prices (Rick 2026-12-10): the Edge pick with its win chance
// and letter grade, its own margin and total, and spread / over-under picks where the book line is only the line
// being picked against. Info only: Predictions calls never change. Updates every run, so QB / WR / CB /
// defense in-or-out news moves it before kickoff.
const sgn = x => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(1).replace(".0", "");
function edgeLine(b) {
  if (b.type === "Win/loss") return `${esc(b.pick)} to win`;
  if (b.type === "Spread") return `${esc(b.pick)} ${b.line === 0 ? "PK" : sgn(b.line)}`;
  return `${esc(b.pick)} ${b.line}`;
}
function edgeBet(b, e, g) {
  const gr = b.type === "Win/loss" ? (b.grade || gradeOf(b.chance)) : "";
  const sub = gr ? `${edgeGrd(g, b.pick, 1)} <b>${wpc(b.chance)}%</b>`
    : b.type === "Spread" ? (b.edge != null ? `Edge: ${Math.abs(b.edge) < 0.5 ? "toss-up" : b.edge > 0 ? `${esc(b.pick)} by ${b.edge.toFixed(1)}` : `${esc(b.pick === g.home ? g.away : g.home)} by ${Math.abs(b.edge).toFixed(1)}`}` : "")
    : b.edge != null ? `Edge: ${b.edge} points` : "";
  const R = g.state === "post" ? e.result : null, o = R && (gr ? R.pick : R.bets?.[b.type]?.o), res = o ? `<div class="tiny res">${o === "W" ? "Hit" : o === "L" ? "Missed" : "Push"}</div>` : "";
  return `<div class="ebet ${R ? HIT(o) : gr ? "elean" : ""}"><div class="et">${gr ? "Edge win" : esc(b.type)}</div>
    <div class="ep">${edgeLine(b)}</div>
    <div class="tiny">${sub}</div>${res}</div>`;
}
// Matchup (Rick 2026-12-10, info only): where each offense's throws go and how the other defense covers each
// (#1 = best of 32), its top targets, and who it leaned on when its top target missed games.
function edgeMatchup(e, a, h) {
  const m = e.matchup; if (!m || !m[a] || !m[h]) return "";
  const r = n => n == null ? "–" : `#${n}${n >= 25 ? " (soft)" : n <= 8 ? " (tough)" : ""}`;
  const side = (o, d) => {
    const x = m[o], y = m[d].def || {};
    const top = (x.top || []).map(t => `${esc(t.name)} ${t.tpg}/g`).join(", ");
    const alt = x.alt ? ` · Without ${esc(x.alt.without)} (${x.alt.games} g): ${esc(x.alt.name)} ${x.alt.tpg}/g` : "";
    return `<div style="margin-top:6px"><b>${esc(o)}</b> throws to WR ${x.wr}% · TE ${x.te}% · RB ${x.rb}% · runs ${x.run}%<br>`
      + `<span class="muted">${esc(d)} D vs WR ${r(y.WR)} · TE ${r(y.TE)} · RB ${r(y.RB)} · run ${r(y.run)}</span>`
      + (top ? `<br><span class="muted">Top targets: ${top}${alt}</span>` : "") + `</div>`;
  };
  const ml = e.mlines || [];
  const weak = r => r.gap >= 12 && r.drank >= 17, tough = r => r.gap <= -12 && r.drank <= 12;
  const line = r => {
    const tag = weak(r) ? ` <span class="wchip weak">Weak spot</span>` : tough(r) ? ` <span class="muted">· tough</span>` : "";
    const hurt = [r.inj ? `${esc(lastName(r.name))} ${esc(r.inj)}` : "", ...(r.dinj || []).map(x => `${esc(r.def)} ${esc(x)}`)].filter(Boolean);
    return `<div style="margin-top:4px">${esc(r.off)} ${r.pos} <b>${esc(r.name)}</b> #${r.rank} of ${r.of} (${r.ypg} yds/g) vs ${esc(r.def)} D #${r.drank} vs ${r.pos}s${tag}`
      + (hurt.length ? `<br><span style="color:var(--wait)">⚠️ ${hurt.join(" · ")}</span>` : "") + `</div>`;
  };
  const box = ml.length ? `<div style="margin-top:6px"><b>Top WR & TE vs the defense</b> <span class="muted">(weakest D first)</span>${ml.map(line).join("")}</div>` : "";
  return `<div class="small">${box}${side(a, h)}${side(h, a)}</div>`;
}
function edgeSpark(g, L) {
  const h = (L.hist || []).map(x => x[2]); if (h.length < 2) return "";
  const W = 300, H = 44, n = h.length, x = i => 4 + i * (W - 8) / (n - 1), y = v => 2 + (100 - v) / 100 * (H - 4);
  const ln = h.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const c = COLORS()[g.home] || "#94a3b8";
  return `<svg class="espark" viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Live Edge win chance for ${esc(g.home)}"><line x1="0" x2="${W}" y1="${y(50)}" y2="${y(50)}" stroke="var(--line)" stroke-dasharray="3 3"/><path d="${ln}" fill="none" stroke="${esc(c)}" stroke-width="2" stroke-linejoin="round"/><circle cx="${x(n - 1)}" cy="${y(h[n - 1])}" r="3" fill="${esc(c)}"/></svg><div class="tiny muted" style="margin-top:-2px">${esc(g.home)} live win % since kickoff (dashed = 50%)</div>`;
}
function edgeLiveBet(b, g) {
  if (b.type === "Spread") {
    const early = (g.period || 0) <= 1;
    const now = b.covering ? "covering now" : "not covering now";
    return `<div class="ebet${early ? "" : " elean"}"><div class="et">Spread (pregame line)</div><div class="ep">${edgeLine(b)}</div><div class="tiny">${early ? `<span class="muted">chance from Q2</span>` : `${grd(b.grade, 1)} <b>${pct(b.chance)}</b>`} · ${now}</div></div>`;
  }
  return `<div class="ebet"><div class="et">Over/under (pregame line)</div><div class="ep">${edgeLine(b)}</div><div class="tiny">Now ${b.now} · heading to ${b.edge}</div></div>`;
}
const rec2 = a => `${a[0]}–${a[1]}`;
const ox = o => o === "W" || o === "L" ? `<i class="hd ${HIT(o)}" role="img" aria-label="${o === "W" ? "hit" : "missed"}"></i>` : o === "P" ? "–" : "";
// Rick 2026-12-29: "take it down to the Edge Tab, use the Lock algorithms and methodologies for all of the scoring": one tab with
// the Locks, the Edge, Predictions and the sportsbook in it. Anything to buy first, then every game by time slot, best pick first.
function edgeView() {
  const q = S.q.trim().toLowerCase(), hit = g => !q || [g.away, g.home, tName(g, g.away), tName(g, g.home)].some(t => t.toLowerCase().includes(q));
  const games = S.B.games.filter(hit), nw = (S.B.nextWeek || []).filter(g => g.state === "pre" && hit(g)).sort(byKick);
  const early = nw.filter(earlyValue), upd = S.B.edgeInfo?.builtAt;
  // next week's games and grades only show inside this closed section
  const next = nextHead(nw.length) + (nw.length ? (early.length ? `<div class="tiny muted grpn">Worth betting early: ${early.map(g => esc(`${g.away} @ ${g.home}`)).join(", ")}</div>` : "") + slotLists(nw, (t, n) => `<div class="subh">${t} <span class="cnt">${n}</span></div>`) : NOREC("No games yet"));
  const buy = deals(), top = weekCard() + lockCards();
  const search = `<div class="searchw">${ic("search")}<input class="search" id="q" placeholder="Search team" value="${esc(S.q)}"></div>`;
  const list = search + gradeKey() + weekLists(games, { next }) + dealsLater() + (upd ? `<div class="tiny muted" style="margin-top:8px">Team numbers updated ${ago(upd)}</div>` : "");
  // desktop: games on the left, bets on the right (one column on a phone, bets first)
  return buy ? `${top}<div class="cols"><div class="colR">${buy}</div><div class="colL">${list}</div></div>` : top + list;
}

// ---------- Playoffs (Rick 2026-12-04) ----------
// One pick per division, then the pick for every playoff game to the Super Bowl (engine/playoffs.py): the rest of
// the season is played out 10,000 times on Edge team ratings (offense and defense weighed separately, this week's QB).
// Kalshi futures prices sit next to our chances when the free feed has them. Info only: no Buy/Pass here.
const RND = { WC: "Wild Card", DIV: "Divisional", CON: "Conference title", SB: "Super Bowl" };
const ppct = n => n == null ? "—" : n < 1 ? "<1%" : n > 99 ? ">99%" : pct(n);
const cents = c => c == null ? `<span class="muted">—</span>` : `${c}¢`;
const poRec = x => `${x.w}-${x.l}${x.t ? "-" + x.t : ""}`;
const poPick = `<span class="eb">Pick</span>`;
function poTested(P) {
  const t = (P.tested || []).filter(x => x.after <= Math.max(P.playedWeek, 4)).pop() || P.tested?.[0]; if (!t) return "";
  const n = P.testedNote || {}, se = n.seasons || [];
  const ld = t.after === 12 && n.leader12 ? ` Just taking the current leader did about the same (${n.leader12[0]}% / ${n.leader12[1]}%).` : "";
  return `<div class="quiet small"><b>How accurate?</b> At this point in past seasons (after week ${t.after}), the division pick was right <b>${t.div[0]}%</b> of the time in ${esc(se[0])} and <b>${t.div[1]}%</b> in ${esc(se[1])}.${ld} The Super Bowl pick won it <b>${t.sb} of 10</b> seasons.
    <details class="warnfold"><summary><b>How it works</b></summary><div class="muted" style="margin-top:6px">Plays the rest of the season ${(P.sims || 0).toLocaleString()} times from the real standings, then the playoffs (7 teams per conference). Team ratings come from the Edge: points scored and allowed and offense/defense success rate (each adjusted for the teams played), takeaways, defense/return TDs and this week's QB. Pick = highest chance. Tiebreaks are approximate until the real seeds are set. One playoff game at a time, the Edge pick won ${n.games?.edge}% (sportsbook favorite ${n.games?.fav}%, ${n.games?.n} games 2016–25). Run-heavy / pass-heavy opponents were tested and added nothing. Game cards show the playoff stakes from these same sims (your chance if you win vs lose; “clinches” = every sim).<br><b>Prices:</b> Kalshi's price to buy, in cents (pays $1). ${esc(n.futures || "")} Info only.</div></details></div>`;
}
function poRow(t, k, P, i) {
  const x = P.teams[t], c = x.price?.[k];
  return `<div class="leg">${badge(t, "sm")}<div style="min-width:0"><b>${esc(t)}</b> <span class="small muted">${poRec(x)}</span>${t === (k === "sb" ? P.sbPick : null) ? " " + poPick : ""}</div><span class="sp"></span><span class="pob"><i style="width:${Math.min(100, x[k])}%"></i></span><b class="pop">${ppct(x[k])}</b><span class="p">${cents(c)}</span></div>`;
}
// a real bracket: both conferences meet at the Super Bowl. Phone: AFC comes down from the top, NFC up from the bottom.
// Wide screen: AFC from the left, NFC from the right. The blue line is our champion's road.
// Rick 2026-12-29: tap a team to move it on and play out your own road to the Super Bowl. Our own picks come back with one tap.
// Same steps and chances as engine/playoffs.py (bracket, game_chance); played games can't be changed. Saved on this device only.
const brKey = (a, b) => [a, b].sort().join("|");
const myBr = () => { try { return JSON.parse(localGet("mybr") || "{}"); } catch (e) { return {}; } };
window.brPick = (a, b, t) => { const m = myBr(), k = brKey(a, b), our = brPlay(S.B.playoffs, { ...m, [k]: null }).games.find(g => brKey(g.away, g.home) === k)?.pick;
  if (our === t) delete m[k]; else m[k] = t; localSet("mybr", JSON.stringify(m)); render(); };
window.brReset = () => { localSet("mybr", "{}"); render(); };
function brPlay(P, mine) {
  const B = P.bracket, games = [], champs = [];
  const play = (round, conf, home, away, sd = {}) => {
    const o = B.games.find(g => g.home === home && g.away === away), r = t => P.teams[t]?.rating ?? 0;
    const pHome = o ? o.pHome : Math.round(100 * PHI((r(home) - r(away) + (round === "SB" ? 0 : B.odds.hfa)) / B.odds.sd));
    const our = o ? o.pick : pHome >= 50 ? home : away, my = mine[brKey(home, away)], you = !o?.final && (my === home || my === away) && my !== our;
    games.push({ round, conf, home, away, hs: sd[home], as: sd[away], pHome, pick: you ? my : our, final: !!o?.final, you });
    return you ? my : our;
  };
  for (const c of ["AFC", "NFC"]) {
    const s = B.seeds[c].teams, sd = Object.fromEntries(s.map((t, i) => [t, i + 1])), by = l => l.sort((x, y) => sd[x] - sd[y]);
    const al = by([s[0], play("WC", c, s[1], s[6], sd), play("WC", c, s[2], s[5], sd), play("WC", c, s[3], s[4], sd)]);
    const [h, a] = by([play("DIV", c, al[0], al[3], sd), play("DIV", c, al[1], al[2], sd)]);
    champs.push(play("CON", c, h, a, sd));
  }
  return { seeds: B.seeds, games, champion: play("SB", "", champs[1], champs[0]) };
}
function poBracket(P) {
  if (!P.bracket) return "";
  const tap = !!P.bracket.odds, mine = tap ? myBr() : {}, B = tap ? brPlay(P, mine) : P.bracket, changed = B.games.filter(g => g.you).length;
  const gl = (c, r) => B.games.filter(g => g.conf === c && g.round === r), sb = B.games.find(g => g.round === "SB"), champ = B.champion;
  const team = (t, sd, pk, g) => `<div class="po-bt${pk ? t === pk ? " on" : " out" : " on"}" style="--c:${esc(COLORS()[t] || "#334155")}"${tap && g && !g.final ? ` role="button" aria-label="Pick ${esc(t)}" onclick="brPick('${esc(g.away)}','${esc(g.home)}','${esc(t)}')"` : ""}><small>${sd ?? ""}</small>${badge(t, "sm")}<b>${esc(t)}</b><span class="rec">${P.teams[t] ? poRec(P.teams[t]) : ""}</span></div>`;
  const say = g => g.final ? "Final" : (pp => `${pct(pp)} ${grd(gradeOf(pp), 1)}`)(g.pick === g.home ? g.pHome : 100 - g.pHome);
  const box = (g, big) => `<div class="po-bx${g.pick === champ ? " road" : ""}${big ? " big" : ""}${g.you ? " you" : ""}" role="group" aria-label="${esc(g.away)} at ${esc(g.home)}, ${g.final ? "won by" : g.you ? "your pick" : "our pick"} ${esc(g.pick)}">${team(g.away, g.as, g.pick, g)}${team(g.home, g.hs, g.pick, g)}<div class="po-bp1">${say(g)}</div></div>`;
  const bye = (t, sd) => `<div class="po-bx po-bye${t === champ ? " road" : ""}">${team(t, sd)}<div class="po-bp1">Bye</div></div>`;
  // a game with the two spots that feed it; w = who came out of each spot
  const node = (kids, w, g, lab) => `<div class="po-bn"><div class="po-bk">${kids.join("")}${lab ? `<span class="po-bl">${lab}</span>` : ""}</div><div class="po-bj"><i class="${w[0] === champ ? "road" : ""}"></i><i class="${w[1] === champ ? "road" : ""}"></i><i class="${w.includes(champ) ? "road" : ""}"></i></div>${box(g)}</div>`;
  const tree = c => {
    const wc = gl(c, "WC"), con = gl(c, "CON")[0], one = B.seeds[c].teams[0];
    const leaf = t => { const g = wc.find(x => x.pick === t); return `<div class="po-bn">${g ? box(g) : bye(t, t === one ? 1 : "")}</div>`; };
    const div = gl(c, "DIV").sort((x, y) => (y.home === one) - (x.home === one));
    return `<div class="po-bc ${c.toLowerCase()}"><div class="po-bh"><b>${c}</b><span>${B.seeds[c].real ? "Real seeds" : "Projected seeds"}</span></div><span class="po-bl wc">Wild Card</span>${node(div.map(g => node([leaf(g.home), leaf(g.away)], [g.home, g.away], g)), div.map(g => g.pick), con, "Divisional")}<span class="po-bl con">${c} title</span></div>`;
  };
  const heads = ["Wild Card", "Divisional", "AFC title", "Super Bowl", "NFC title", "Divisional", "Wild Card"];
  const road = B.games.filter(g => g.pick === champ && !g.final).reduce((a, g) => a * (g.pick === g.home ? g.pHome : 100 - g.pHome) / 100, 1) * 100;
  const bar = !tap ? "" : changed ? `<div class="po-my"><div><b>Your bracket: ${esc(champ)} wins it all</b><span>${ppct(road)} to win every game on that road · ${changed} pick${changed > 1 ? "s" : ""} changed</span></div><button class="btn" onclick="brReset()">Our picks</button></div>` : `<div class="po-my"><div><b>Our picks</b><span>Tap a team to move it on and play your own road.</span></div></div>`;
  return `<h2>Playoff bracket</h2>${bar}<div class="brk"><div class="po-bheads">${heads.map(x => `<span>${x}</span>`).join("")}</div>${tree("AFC")}
    <div class="po-bsb"><i class="po-bst${sb.away === champ ? " road" : ""}"></i><div class="po-bsbt">🏆 Super Bowl</div>${box(sb, 1)}<i class="po-bst${sb.home === champ ? " road" : ""}"></i></div>${tree("NFC")}</div>
    <div class="tiny muted" style="margin-top:10px">% = the highlighted team's chance to win that one game. Blue = the champion's road.${changed ? " Dashed = your own pick." : ""} The #1 seed gets the bye.</div>`;
}
function poDivs(P) {
  const card = d => `<div class="ecard"><div class="row"><b>${esc(d.name)}</b><span class="sp"></span><span class="tiny muted">Our % · Kalshi</span></div>
    ${d.teams.map(t => { const x = P.teams[t]; return `<div class="leg">${badge(t, "sm")}<div style="min-width:0"><b>${esc(t)}</b> <span class="small muted">${poRec(x)}</span>${t === d.pick ? " " + poPick : ""}</div><span class="sp"></span><b class="pop">${ppct(x.div)}</b><span class="p">${cents(x.price?.div)}</span></div>`; }).join("")}</div>`;
  return `<h2>Division winners</h2><div class="egrid">${P.divisions.map(card).join("")}</div>`;
}
function poSched(P) {
  const rows = Object.entries(P.teams).sort((a, b) => (a[1].sos.pastRank || 99) - (b[1].sos.pastRank || 99));
  const sg = v => v == null ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(1);
  return `<details class="quiet small warnfold"><summary><b>Strength of schedule</b> <span class="muted">· hardest first</span></summary>
    <div class="muted" style="margin:6px 0">How good the teams played were (Edge rating, points vs an average team; #1 = hardest), what's left, and the record against teams that now have a winning record. Already counted in every chance above.</div>
    <table class="etab"><tr><th>Team</th><th>Played</th><th>Left</th><th>vs winning</th></tr>${rows.map(([t, x]) => `<tr><td><span class="pbt on">${badge(t, "sm")}${esc(t)}</span></td><td>#${x.sos.pastRank ?? "—"} <span class="muted">${sg(x.sos.past)}</span></td><td>${x.sos.nLeft ? `#${x.sos.leftRank} <span class="muted">${sg(x.sos.left)}</span>` : "—"}</td><td>${x.sos.vsWinning[0]}-${x.sos.vsWinning[1]}</td></tr>`).join("")}</table></details>`;
}
function poHist(P) {
  const h = P.history || []; if (!h.length) return "";
  return `<details class="quiet small warnfold"><summary><b>Our picks week by week</b> <span class="muted">· ${h.length}</span></summary>
    <div style="margin-top:6px">${h.slice().reverse().map(x => `<div class="etg"><span>${x.sbRight === true ? "✓" : x.sbRight === false ? "✗" : ""}</span><span><b>${x.week === "playoffs" ? "Playoffs" : "After week " + esc(x.week)}</b> · Super Bowl ${esc(x.sb)} ${pct(x.sbChance)} · AFC ${esc(x.conf.AFC)} · NFC ${esc(x.conf.NFC)}</span><span class="muted">${x.divRight != null ? `Divisions ${x.divRight}/8` : ""}</span></div>`).join("")}</div>
    <div class="muted" style="margin-top:4px">Scored when the season's results are in.</div></details>`;
}
function playoffsView() {
  const P = S.B.playoffs;
  let h = `<div class="ptitle">Playoffs</div><div class="psub">Division winners and the road to the Super Bowl${P ? ` · after week ${P.playedWeek}${P.liveGames ? ` + ${P.liveGames} game${P.liveGames > 1 ? "s" : ""} live (score so far counted)` : ""} · updated ${ago(P.at)}` : ""}</div>`;
  if (!P?.teams) return h + NOREC("Playoff picks aren't ready yet");
  const T = P.teams, sb = P.sbPick;
  h += `<div class="stats"><div class="stat"><b>${badge(sb, "sm")}${esc(sb)}</b><span>Super Bowl<br>${ppct(T[sb].sb)}</span></div><div class="stat"><b>${badge(P.confPick.AFC, "sm")}${esc(P.confPick.AFC)}</b><span>AFC<br>${ppct(T[P.confPick.AFC].conf)}</span></div><div class="stat"><b>${badge(P.confPick.NFC, "sm")}${esc(P.confPick.NFC)}</b><span>NFC<br>${ppct(T[P.confPick.NFC].conf)}</span></div></div>`;
  // Rick 2026-12-27: one tap to each part instead of a 9-screen page
  const tab = ["br", "div"].includes(S.potab) ? S.potab : "sb";
  h += `<div class="gtabs" role="group" aria-label="Playoffs sections">${[["sb", "🏆", "Super Bowl"], ["br", "🗓️", "Bracket"], ["div", "🥇", "Divisions"]].map(([k, e, l]) => `<button type="button" class="${k === tab ? "on" : ""}" aria-pressed="${k === tab}" onclick="S.potab='${k}';render()"><i>${e}</i>${l}</button>`).join("")}</div>`;
  if (tab === "br") return h + (poBracket(P) || NOREC("The bracket isn't ready yet"));
  if (tab === "div") return h + poDivs(P) + poSched(P);
  const top = Object.keys(T).filter(t => T[t].sb >= 0.5).sort((a, b) => T[b].sb - T[a].sb);
  const hd = `<div class="leghead"><span>Team</span><span class="sp"></span><span>Our chance</span><span>Kalshi</span></div>`;
  h += `<h2>Super Bowl chances</h2><div class="ecard pocard">${hd}${top.slice(0, 8).map((t, i) => poRow(t, "sb", P, i)).join("")}${top.length > 8 ? `<details class="warnfold"><summary class="tiny muted">${top.length - 8} more teams</summary>${top.slice(8).map((t, i) => poRow(t, "sb", P, i)).join("")}</details>` : ""}</div>`;
  const cf = c => { const l = Object.keys(T).filter(t => T[t].conf >= 0.5 && P.divisions.find(d => d.teams.includes(t)).name.startsWith(c)).sort((a, b) => T[b].conf - T[a].conf).slice(0, 6);
    return `<div class="ecard"><div class="row"><b>${c} champion</b></div>${hd}${l.map(t => { const x = T[t]; return `<div class="leg">${badge(t, "sm")}<div style="min-width:0"><b>${esc(t)}</b> <span class="small muted">${poRec(x)}</span>${t === P.confPick[c] ? " " + poPick : ""}</div><span class="sp"></span><b class="pop">${ppct(x.conf)}</b><span class="p">${cents(x.price?.conf)}</span></div>`; }).join("")}</div>`; };
  h += `<h2>Conference champions</h2><div class="egrid">${cf("AFC")}${cf("NFC")}</div>`;
  h += poHist(P);
  h += poTested(P);
  return h;
}
// ---- sportsbook parlays ----
function sbLegs(gl) {
  const out = [];
  for (const g of gl || []) {
    if (g.state !== "pre") continue;
    for (const c of [g.teams.away, g.teams.home]) {
      if (c.sbOdds == null || c.fair == null) continue;
      out.push({ gameId: g.id, team: c.team, opp: c.opp, odds: c.sbOdds, dec: amDec(c.sbOdds), est: c.fair, call: sbCall(c), book: c.sbBook });
    }
  }
  return out;
}
function parlay(legs) {
  const hit = legs.reduce((a, l) => a * l.est / 100, 1) * 100, dec = legs.reduce((a, l) => a * l.dec, 1);
  return { legs, size: legs.length, hit, dec, odds: decAm(dec), imp: 100 / dec, fairOdds: pAm(hit), edge: hit - 100 / dec };
}
const sbRank = (x, y) => (y.hit - x.hit) || (y.dec - x.dec);
const sbLegRank = (x, y) => (y.est - x.est) || (y.dec - x.dec);
// every set of favorites (one team per game, our chance 50%+), then 3 picks that share as few games as possible
function sbTop(gl) {
  const fav = sbLegs(gl).filter(l => l.est >= 50).sort(sbLegRank).slice(0, 16);
  const all = [];
  for (let m = 1; m < (1 << fav.length); m++) {
    const legs = fav.filter((_, i) => m >> i & 1);
    if (legs.length >= 2) all.push(parlay(legs));
  }
  const pick3 = list => {
    const out = [];
    while (out.length < 3 && list.length) {
      const used = new Set(out.flatMap(p => p.legs.map(l => l.gameId)));
      const ov = p => p.legs.filter(l => used.has(l.gameId)).length;
      const pool = list.filter(p => p.hit >= list[0].hit * 0.6 && !out.includes(p));
      if (!pool.length) break;
      const best = pool.reduce((b, p) => ov(p) < ov(b) || (ov(p) === ov(b) && sbRank(p, b) < 0) ? p : b);
      best.reused = ov(best); out.push(best);
      list = list.filter(p => p !== best);
    }
    return out.sort(sbRank);
  };
  const long = pick3(all.filter(p => p.dec >= 10).sort(sbRank));
  const val = pick3(all.slice().sort((x, y) => (y.edge + 0.15 * y.hit) - (x.edge + 0.15 * x.hit)));
  return { long, val, n: fav.length };
}
const sbBig3 = p => `<div class="big3"><div><b>${pct(p.hit)}</b><span>hit chance</span></div><div><b>${am(p.odds)}</b><span>pays</span></div><div><b>${usd(5 * (p.dec - 1))}</b><span>$5 wins</span></div></div>`;
const sbPrice = p => p.edge >= 3 ? `<span style="color:var(--good)">Good price: pays ${am(p.odds)}, fair is ${am(p.fairOdds)}</span>` : p.edge >= 0 ? `About a fair price: pays ${am(p.odds)}, fair is ${am(p.fairOdds)}` : `<span style="color:var(--bad)">Pays ${am(p.odds)}, less than a fair ${am(p.fairOdds)}</span>`;
const sbLegHead = `<div class="leghead"><span>Team</span><span class="sp"></span><span>Our chance</span><span>Odds</span></div>`;
const sbLegRow = (l, x = "") => `<div class="leg">${badge(l.team, "sm")}<div style="min-width:0"><b>${esc(l.team)}</b> <span class="small muted mu">${esc(MU(l))}</span>${nextTag(l.gameId)}</div><span class="sp"></span><span class="small muted">${wpc(l.est)}%</span>${grd(gradeOf(l.est), 1)}<span class="p">${am(l.odds)}</span>${x}</div>`;
function sbTopCard(p, i, sk) {
  const id = `sbc:${sk}:${i}`, o = foldOpen(id, false);
  const head = `<button class="cardh" onclick="foldCard('${id}', false)" aria-expanded="${o}"><b>#${i + 1} · ${p.size} teams</b><span class="sp"></span>${hitChip(p.hit)}<span class="fchev"></span></button>`;
  const strip = `<div class="lstrip">${p.legs.slice().sort(sbLegRank).map(l => `<span>${badge(l.team, "sm")}${esc(l.team)}</span>`).join("")}</div>`;
  if (!o) return `<div class="card folded">${head}${sbBig3(p)}${strip}<button class="showmore" onclick="foldCard('${id}', false)">Show teams &amp; details</button></div>`;
  return `<div class="card open">${head}${sbBig3(p)}<div class="tiny" style="margin-bottom:4px">$5 bonus bet: keeps about <b>${usd(sbBonusKeep(p))}</b> on average</div><div class="tiny muted">${sbPrice(p)}${p.reused ? ` · shares ${p.reused} game${p.reused > 1 ? "s" : ""} with a pick above` : ""}</div>
    <div style="margin-top:8px">${sbLegHead}${p.legs.slice().sort(sbLegRank).map(l => sbLegRow(l)).join("")}</div></div>`;
}
const sbNote = () => `<details class="quiet small warnfold"><summary><b>How parlays are priced here</b></summary><div class="muted" style="margin-top:6px">Each team's sportsbook odds multiplied, one team per game (same-game parlays are priced differently). Some books shave parlay payouts: check your bet slip before you bet.</div></details>${comboKey()}`;
const sbTabs = cat => `${comboTabs("sb")}<div class="gtabs" role="group" aria-label="Sportsbook parlays">${[["sb", "Top parlays"], ["sbbuild", "Build your own"]].map(([k, l]) => `<button type="button" class="${k === cat ? "on" : ""}" aria-pressed="${k === cat}" onclick="setCombo('${k}')">${l}</button>`).join("")}</div>`;
const sbGradeBtns = () => { const n = m => sbLegs(S.B.games).filter(l => m.includes(gradeOf(l.est))).length; return gradeBtns("sbGrade", [n(["A+"]), n(["A+", "A"]), n(["A+", "A", "B"])]); };
function sbCombosView() {
  let h = `<div class="ptitle">Sportsbook parlays</div><div class="psub">Sportsbook odds · win chances from Predictions</div>${sbTabs("sb")}${sbNote()}${sbGradeBtns()}`;
  const note = `<div class="tiny muted" style="margin-top:8px">Info only — check each team's Buy/Wait/Pass. Our chance = our fair value.</div>`;
  for (const [w, title, early] of [["games", "This week", 0], ["nextWeek", "Next week", 1]]) {
    const T = sbTop(S.B[w]), H = early ? "h3" : "h2";
    if (early) h += note + nextHead(T.long.length + T.val.length);
    h += `<${H}>${title} · 3 paying +900 or more</${H}><div class="small muted" style="margin:-4px 0 8px">Best chance to hit for a $5 bonus bet that pays 10× or more, from teams we expect to win, sharing as few games as possible.${early ? " Early odds: news can change these." : ""}</div>`;
    h += T.long.length ? bestBonus(T.long, sbBonusKeep, p => p.legs.map(l => l.team).join("+")) + T.long.map((p, i) => sbTopCard(p, i, w + "l")).join("") : NOREC(`${T.n} favorites with odds`);
    h += `<${H}>${title} · best value + chance${early ? ` <span class="cnt">${(T.val || []).length}</span>` : ""}</${H}><div class="small muted" style="margin:-4px 0 8px">Any payout: the best mix of our chance and what the odds pay.</div>`;
    h += T.val.length ? T.val.map((p, i) => sbTopCard(p, i, w + "v")).join("") : NOREC();
  }
  return h;
}
window.sbGrade = mode => {
  sbbInit();
  const ok = mode === "A+" ? ["A+"] : mode === "A" ? ["A+", "A"] : ["A+", "A", "B"];
  const legsOf = w => sbLegs(S.B[w]).sort(sbLegRank);
  const pickOf = w => legsOf(w).filter(l => ok.includes(gradeOf(l.est)));
  if (S.ccat !== "sbbuild") S.sbb.week = "games";   // next week only when he tapped it in the builder
  let pick = pickOf(S.sbb.week);
  if (mode === "A+" && pick.length < 3) { const used = new Set(pick.map(l => l.gameId)); for (const l of legsOf(S.sbb.week)) { if (pick.length >= 3) break; if (!used.has(l.gameId)) { pick.push(l); used.add(l.gameId); } } }
  S.sbb.sel = {}; for (const l of pick) S.sbb.sel[l.gameId] = l.team;
  lsSet("sbBld", S.sbb); S.ccat = "sbbuild"; render(); window.scrollTo(0, 0);
};
window.sbWeek = w => { S.sbb = { week: w, sel: {} }; lsSet("sbBld", S.sbb); render(); };
window.sbTap = (gid, team) => { const s = S.sbb.sel; s[gid] === team ? delete s[gid] : s[gid] = team; lsSet("sbBld", S.sbb); render(); };
window.sbClear = () => { S.sbb.sel = {}; lsSet("sbBld", S.sbb); render(); };
function sbBuildView() {
  sbbInit();
  const B = S.sbb, gl = S.B[B.week] || [], pool = sbLegs(gl), by = Object.fromEntries(pool.map(l => [l.gameId + "|" + l.team, l]));
  for (const gid of Object.keys(B.sel)) if (!by[gid + "|" + B.sel[gid]]) delete B.sel[gid];
  const legs = Object.entries(B.sel).map(([gid, t]) => by[gid + "|" + t]).sort(sbLegRank);
  let h = `<div class="ptitle">Sportsbook parlays</div><div class="psub">Build your own · tap a team in each game you want</div>${sbTabs("sbbuild")}${sbNote()}
    <div class="ctabs" style="margin-top:6px"><button class="${B.week === "games" ? "on" : ""}" onclick="sbWeek('games')">This week</button><button class="${B.week === "nextWeek" ? "on" : ""}" onclick="sbWeek('nextWeek')">Next week (early)</button></div>`;
  if (legs.length < 2) h += `<div class="card"><div class="small"><b>${legs.length ? "Pick at least one more team." : "Tap teams below to build a parlay."}</b> <span class="muted">We'll show the chance it hits, what it pays and what $5 wins.</span></div></div>`;
  else {
    const p = parlay(legs), weak = legs.filter(l => l.est < 45);
    h += `<div class="card"><div class="row"><b>${legs.length}-team parlay</b><span class="sp"></span>${hitChip(p.hit)}</div>${sbBig3(p)}<div class="tiny muted">${sbPrice(p)}</div>
      <div style="margin-top:8px">${sbLegHead}${legs.map(l => sbLegRow(l, `<button class="x" onclick="sbTap('${esc(l.gameId)}','${esc(l.team)}')" aria-label="Remove">✕</button>`)).join("")}</div>
      ${weak.length ? `<div class="small" style="margin-top:8px"><b>Watch out</b>${weak.map(l => `<div class="tiny" style="margin-top:3px">⚠ <b>${esc(l.team)}</b> ${Math.round(l.est)}%: weak leg, one loss sinks the parlay</div>`).join("")}</div>` : `<div class="small" style="margin-top:8px;color:var(--good)">No weak legs: every team is 45%+ to win.</div>`}
      <div class="row" style="margin-top:10px"><button class="btn" onclick="sbClear()">Clear</button></div></div>`;
  }
  const ok = m => pool.filter(l => m.includes(gradeOf(l.est))).length, nAp = ok(["A+"]), nA = ok(["A+", "A"]), nAB = ok(["A+", "A", "B"]);
  h += `${gradeBtns('sbGrade', [nAp, nA, nAB])}<div class="tiny muted">Tap a grade to pick all those teams. A+ adds the next best until there are 3.</div>`;
  const best = g => Math.max(...pool.filter(l => l.gameId === g.id).map(l => l.est));
  const games = gl.filter(g => pool.some(l => l.gameId === g.id)).sort((x, y) => best(y) - best(x));
  h += `<h2>Pick teams <span class="cnt">${games.length}</span></h2>`;
  if (!games.length) return h + NOREC(B.week === "nextWeek" ? "No odds for next week's games yet" : "No upcoming games with odds right now");
  const btn = (g, c) => { const l = by[g.id + "|" + c.team]; if (!l) return `<button class="bt" disabled>${esc(c.team)}<span>no odds</span></button>`;
    return `<button class="bt ${B.sel[g.id] === c.team ? "on" : ""}" onclick="sbTap('${esc(g.id)}','${esc(c.team)}')">${badge(c.team, "sm")}<b>${esc(c.team)}</b>${grd(gradeOf(l.est), 1)}<span>${am(l.odds)} · wins ${wpc(l.est)}%</span></button>`; };
  return h + `<div class="card" style="padding:8px">${games.map(g => `<div class="bpair"><div class="tiny muted">${esc(g.short || "")} · ${esc(kick(g.kickoff))}</div><div class="brow">${btn(g, g.teams.away)}${btn(g, g.teams.home)}</div></div>`).join("")}</div>`;
}

function render() {
  if (!S.B) return;
  S.buy = {}; S.buyN = 0;
  settleBets();
  $("#weekLabel").innerHTML = `<span class="nb">${esc(SITE.name)} · </span>${esc(S.B.weekLabel || ("Week " + S.B.week))}`;
  const age = (Date.now() - Date.parse(S.B.generatedAt)) / 60000;
  $("#updated").innerHTML = `<span class="uw">Updated </span>${esc(ago(S.B.generatedAt))}`;
  $("#dot").classList.toggle("stale", age > 12 || !!S.offline);
  S.stale = age > 12 ? Math.round(age) : 0;
  const nLive = S.B.games.filter(g => g.state === "in").length;
  const bdg = document.querySelector('[data-tab=live] .badge'); bdg.hidden = !nLive; bdg.textContent = nLive;
  $("#gear").classList.toggle("on", S.tab === "setup");
  const fn = (S.offline ? [`Can't reach the app's data right now. Showing what was saved ${ago(S.B.generatedAt)}.`] : [])
    .concat(S.stale && (S.tab === "combos" || S.B.calls.some(c => ["Value", "Wait", "Sell"].includes(callOf(c)))) ? [`Prices are ${S.stale} min old — calls may be out of date. Check the price in Robinhood.`] : []).concat(S.B.feedNotes || []);
  $("#feedNote").hidden = !fn.length; $("#feedNote").textContent = fn.join(" · ");
  const wb = S.B.banners?.weekly;
  const wid = "weeklyban";
  // the last week's lesson lives on Learning; the records sit on the Edge tab
  $("#weeklyBanner").innerHTML = S.tab === "learning" && wb ? `<div class="banner"><span class="u" onclick="toggle('${wid}')">${esc(wb.label)}${weekPnl(wb.week)}</span>${S.open.has(wid) ? `<div class="small" style="margin-top:6px">${esc(wb.lesson)}<br>Brier ${wb.brier} · ${Object.entries(wb.categories || {}).map(([k, v]) => `${k} ${v}`).join(" · ")}</div>` : ""}</div>` : "";
  document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === S.tab));
  const views = { pregame: S.mode === "po" ? playoffsView : edgeView, live, combos: combosView, learning, setup };
  document.querySelectorAll("#modeSw button").forEach(b => b.classList.toggle("on", b.dataset.mode === S.mode));
  const y = window.scrollY;
  const v = $("#view");
  let body;
  try { body = US(views[S.tab]()); }
  catch (e) {   // one broken screen never blanks the app: say so plainly and keep every other tab working
    console.error("render", S.mode, S.tab, e);
    body = `<div class="empty errbox"><b>This screen hit a snag.</b><div class="small muted">The other tabs still work. It usually clears on the next update.</div><button class="btn pri" onclick="location.reload()">Reload</button></div>`;
  }
  v.innerHTML = body + `<button class="sysbtn" onclick="systemModal()">System / Details</button>${legalFoot()}`;
  if (S._lastTab !== S.tab) { v.classList.remove("enter"); void v.offsetWidth; v.classList.add("enter"); S._lastTab = S.tab; }
  foldify(v, S.tab);
  window.scrollTo(0, y);
  const q = $("#q");
  if (q) { q.oninput = e => { S.q = e.target.value; const pos = e.target.selectionStart; render(); const n = $("#q"); n.focus(); n.setSelectionRange(pos, pos); }; }
}
function weekPnl(week) {
  const wk = bets().filter(b => String(b.week) === String(week) && b.result !== "open");
  if (!wk.length) return "";
  return ` · bets ${money(betStats(wk).pnl)}`;
}

// score, clock and ball straight from ESPN on the phone (prices and calls still come from the
// cloud check, every 6 minutes during games: Kalshi blocks price requests from a browser)
async function liveScores() {
  try {
    const sb = await fetch(SITE.liveScoreboard + "?t=" + Date.now()).then(r => r.json());
    for (const ev of sb.events || []) {
      const g = S.B.games.find(x => x.id === ev.id);
      const comp = ev.competitions?.[0];
      if (!g || !comp || g.state === "post") continue;
      const by = {}, ids = {};
      for (const c of comp.competitors || []) { by[c.homeAway] = c; ids[c.team?.id] = c.team?.abbreviation; }
      const st = ev.status || comp.status || {};
      if (st.type?.state === "pre") continue;
      g.score = { away: +(by.away?.score ?? g.score?.away ?? 0), home: +(by.home?.score ?? g.score?.home ?? 0) };
      if (st.type?.completed) { g.state = "post"; g.detail = "Final"; continue; }
      g.state = "in";
      g.period = st.period ?? g.period; g.clock = st.displayClock ?? g.clock;
      g.detail = st.type?.shortDetail ?? g.detail;
      const sit = comp.situation || {};
      g.possession = ids[sit.possession] || null;
      g.downDist = sit.shortDownDistanceText || sit.downDistanceText || "";
      if (sit.homeTimeouts != null) { g.toH = sit.homeTimeouts; g.toA = sit.awayTimeouts; }
    }
    S.scoreAt = Date.now();
  } catch (e) { S.scoreAt = null; }
}
// keep the clock and score on each live row fresh between full loads, without redrawing the page
async function pollClock() {
  if (!S.B || document.visibilityState !== "visible" || !S.B.games.some(liveOrDue)) return;
  const B = S.B, was = B.games.map(g => g.state).join();
  await liveScores();
  if (S.B !== B) return;   // a full load came in meanwhile and already drew everything
  if (B.games.map(g => g.state).join() !== was) return render();   // kicked off or went final
  for (const g of B.games) {
    const row = g.state === "in" && document.getElementById("gm-" + g.id), k = row && row.querySelector(".gclk");
    if (!k) continue;
    k.innerHTML = clkIn(g);
    row.querySelectorAll(".lsc").forEach(e => { e.textContent = g.score[e.dataset.t === g.away ? "away" : "home"] ?? 0; });
  }
  for (const [id, f] of [["#myBets", myBets], ["#playNow", playingNow], ["#myTix", myTickets]]) { const el = $(id); if (el) el.outerHTML = US(f()); }
}
async function refreshNow(btn) {
  if (btn) { btn.disabled = true; btn.textContent = "Refreshing…"; }
  await load();
}
const getJSON = url => fetch(url + (url.includes("?") ? "&" : "?") + "t=" + Date.now()).then(r => { if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`); return r.json(); });
let loading = null;
function load() {   // one load at a time: the timer, tab focus and Refresh can all ask at once
  return loading || (loading = loadOnce().finally(() => { loading = null; }));
}
async function loadOnce() {
  let b, l;
  try {
    [b, l] = await Promise.all([getJSON("data/board.json"), getJSON("data/learning.json").catch(() => S.L || null)]);
    if (!b || !Array.isArray(b.games)) throw new Error("board.json: no games list");
  } catch (e) {
    console.warn("load", e);
    if (S.B) { S.offline = true; render(); }   // keep showing the last good data, with a note
    else $("#view").innerHTML = `<div class="empty errbox"><b>Couldn't load the app's data.</b><div class="small muted">Check your connection. It retries every minute.</div><button class="btn pri" onclick="load()">Try again</button></div>`;
    return;
  }
  S.B = b; S.L = l; S.offline = false;
  if (!S.seen0) { saveSeen(); S.seen0 = JSON.parse(localGet("seen") || "{}"); }
  try { await syncPull(); } catch (e) { console.warn("sync", e); }
  if (b.games.some(liveOrDue)) await liveScores();
  render();
  if (b.games.some(g => g.state === "in") && (!S.drvAt || Date.now() - S.drvAt > 10000)) { S.drvAt = Date.now(); pollDrives(); }
}
window.addEventListener("error", e => console.error("app error", e.message, e.filename, e.lineno));
window.addEventListener("unhandledrejection", e => console.error("app promise error", e.reason));
document.querySelectorAll("#tabs button").forEach(b => b.onclick = () => { shutNext(); S.tab = b.dataset.tab; localSet("tab", S.tab); window.scrollTo(0, 0); render(); pollDrives(); });
$("#gear").onclick = () => { S.tab = "setup"; document.querySelectorAll("#tabs button").forEach(b => b.classList.remove("on")); window.scrollTo(0, 0); render(); };
$("#modalClose").onclick = closeModal;
// iPhone bug: after the keyboard closes (or the screen resizes), iOS can leave the
// bottom bar stuck partway up the screen. Nudge the page so iOS redraws it, and if
// the screen is still taller than the page thinks, push the bar down to the real bottom.
(function keepBarAtBottom() {
  const bar = $("#tabs"), vv = window.visualViewport;
  const fix = () => {
    bar.style.transform = "";
    const gap = vv ? Math.round(vv.height + vv.offsetTop - window.innerHeight) : 0;
    if (gap > 1) bar.style.transform = `translateY(${gap}px)`;
  };
  const nudge = () => {
    const y = window.scrollY; window.scrollTo(window.scrollX, y + 1); window.scrollTo(window.scrollX, y);
    bar.style.display = "none"; void bar.offsetHeight; bar.style.display = "";
    fix();
  };
  const later = () => { [60, 350, 800].forEach(t => setTimeout(nudge, t)); };
  document.addEventListener("focusout", e => { if (/^(INPUT|SELECT|TEXTAREA)$/.test(e.target?.tagName || "")) later(); });
  window.addEventListener("orientationchange", later);
  window.addEventListener("pageshow", later);
  if (vv) { vv.addEventListener("resize", fix); vv.addEventListener("scroll", fix); }
})();
document.querySelectorAll("#modeSw button").forEach(b => b.onclick = () => setMode(b.dataset.mode));
$("#modal").onclick = e => { if (e.target.id === "modal") closeModal(); };
const th = localGet("theme"); if (th) document.documentElement.dataset.theme = th;   // default: dark
load();
setInterval(() => { if (document.visibilityState === "visible") load(); }, 60000);
setInterval(() => pollDrives(), 15000);
setInterval(() => pollClock(), 15000);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") load(); });
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js", { updateViaCache: "none" }).then(r => r.update()).catch(() => {});
  let reloaded = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => { if (!reloaded) { reloaded = true; location.reload(); } });
}
// If a newer version of the app is published, reload once so page, styles and script always match.
const MY_V = (document.querySelector('script[src*="app.js"]')?.getAttribute("src") || "").split("v=")[1] || "";
async function checkVersion() {
  try {
    const html = await fetch("./?nv=" + Date.now(), { cache: "no-store" }).then(r => r.text());
    const v = (html.match(/app\.js\?v=([0-9a-f]+)/) || [])[1];
    if (v && MY_V && v !== MY_V) location.reload();
  } catch (e) {}
}
checkVersion();
setInterval(() => { if (document.visibilityState === "visible") checkVersion(); }, 120000);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") checkVersion(); });
