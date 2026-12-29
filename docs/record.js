// The track record page. On top: only picks saved before kickoff, next to the sportsbook favorites on the same games.
// Below, folded and labeled: the season with its rebuilt early weeks, and tests on past seasons (moved here from the Edge tab,
// Rick 2026-12-29: "use the track record page to declutter the main page"). Everything comes from data/record.json (engine/record.py).
const esc = s => String(s ?? "").replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
const CT = { timeZone: "America/Chicago" };
const day = t => new Date(t).toLocaleDateString("en-US", { ...CT, month: "short", day: "numeric", year: "numeric" });
const time = t => new Date(t).toLocaleString("en-US", { ...CT, month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const $ = id => document.getElementById(id);
const PAIR = { aa: "A + A", ab: "A + B", bb: "B + B", cb: "C + B" };
const grd = g => PAIR[g] || g.includes(" + ") ? `<b>${esc(PAIR[g] || g)}</b>` : `<span class="grd sm g${esc(g.replace("+", "p"))}">${esc(g)}</span>`;
const rec = t => `${t.w}–${t.l}${t.t ? `–${t.t}` : ""}`, rec2 = a => `${a[0]}–${a[1]}`;
const pct = (w, l) => w + l ? Math.round(100 * w / (w + l)) + "%" : "—";
const pc = n => n == null ? "—" : n + "%";
const MARK = { W: "✅", L: "❌", T: "Tie" };
const GROUPS = {
  locks: ["Locks", "Games where our two grades both say A or B on the same team."],
  edge: ["All Edge", "Our own score, on every game. It uses no betting odds."],
  predictions: ["Predictions", "Win chance built from the sportsbook line plus late news, on every game."],
};
let D = null, cur = "locks", card = 0;
const open = new Set();      // folds stay open when another group is picked

const bar = (n, r, c) => `<div class="rc ${c}"><div class="rcn"><span>${n}</span><span class="muted">${rec2(r)}</span></div><div class="rcb"><i style="width:${(100 * r[0] / Math.max(1, r[0] + r[1])).toFixed(1)}%"></i><b>${pct(...r)}</b></div></div>`;
// won / the odds expected / the difference, on the same games
function against(v, name) {
  const d = v.w - v.exp, n = Math.round(Math.abs(d));
  return `<div class="rcx"><div><b>${v.w}</b><span>${name} won</span></div><div><b>${Math.round(v.exp)}</b><span>the odds expected</span></div><div class="${n && d > 0 ? "up" : ""}"><b>${n ? (d > 0 ? "+" : "−") + n : "Even"}</b><span>${n ? (d > 0 ? "ahead of the odds" : "behind the odds") : "with the odds"}</span></div></div>`;
}
const fold = (id, title, body) => body ? `<details class="pfold" data-id="${id}"${open.has(id) ? " open" : ""}><summary>${title}</summary><div>${body}</div></details>` : "";

// ---------- saved before kickoff ----------
function saved(k) {
  const s = D[k], v = s.vs, name = GROUPS[k][0], n = s.all.w + s.all.l;
  if (!s.rows.length) return `<p class="muted">No finished games yet.</p>`;
  const [dw, dl] = v.diff, wks = [...new Set(s.rows.map(r => r.season + "|" + r.wk))];
  const versus = v.w + v.l ? `${bar(name, [v.w, v.l], "us")}${bar("Sportsbook favorites, same games", v.fav, "book")}${against(v, name)}
    <div class="small muted" style="margin-top:10px">${dw + dl ? `When we went against the favorite: ${rec2(v.diff)}.` : `Every one of these picks was also the sportsbook's favorite.`}${v.missing ? ` ${v.missing} game${v.missing > 1 ? "s" : ""} without saved odds left out here.` : ""}</div>`
    : `<div class="small muted">The closing odds for these games are not in yet.</div>`;
  return `<div class="small muted">${GROUPS[k][1]}</div>
    <div class="rcwrap"><div class="hrec"><b>${rec(s.all)}</b><span>${pc(s.all.won)} right</span></div>
      <div class="small muted">Saved before kickoff, since ${day(s.since)}.${n < 200 ? " Still a small number of games." : ""}</div>${versus}</div>
    <div class="rcwrap"><table class="rtab"><tr><th>Grade</th><th>Record</th><th>Won</th></tr>${s.grades.map(g => `<tr><td>${grd(g.grade)}</td><td>${rec(g)}</td><td><b>${pc(g.won)}</b></td></tr>`).join("")}</table></div>
    <h2>Every pick</h2>${wks.map(w => { const rows = s.rows.filter(r => r.season + "|" + r.wk === w), c = x => rows.filter(r => r.r === x).length;
      return fold("w" + w, `<span>${esc(rows[0].wk)} · ${rec({ w: c("W"), l: c("L"), t: c("T") })}</span>`, `<table class="rtab"><tr><th>Pick</th><th>Final score</th><th>Odds gave it</th></tr>${rows.map(r =>
        `<tr><td class="nb1">${MARK[r.r]} <b>${esc(r.pick)}</b>${k === "locks" ? `<div class="tiny muted">${esc(r.grade)}</div>` : ` ${grd(r.grade)}`}</td><td><span class="nb1">${esc(r.final)}</span><div class="tiny muted">saved ${time(r.saved)}</div></td><td>${r.odds == null ? "—" : Math.round(r.odds) + "%"}</td></tr>`).join("")}</table>`); }).join("")}
    ${s.leftOut ? `<div class="small muted">${s.leftOut} finished game${s.leftOut > 1 ? "s" : ""} left out: no pick was saved in time.</div>` : ""}`;
}

// ---------- the weekly report card ----------
let pic = null;      // the picture is loaded ahead: phones only allow sharing right after a tap
const cardUrl = () => new URL(D.cards[card].file, location.href).href;
function loadPic() {
  const u = cardUrl(), c = D.cards[card]; pic = null;
  fetch(u).then(r => r.ok ? r.blob() : Promise.reject()).then(b => { if (cardUrl() === u) pic = new File([b], `${c.wk.replace(/\W+/g, "-").toLowerCase()}-report-card.png`, { type: "image/png" }); }).catch(() => {});
}
async function shareCard() {
  const c = D.cards[card];
  if (pic && navigator.canShare?.({ files: [pic] })) { try { await navigator.share({ files: [pic], title: `${c.wk} report card` }); return; } catch (e) { if (e?.name === "AbortError") return; } }
  const a = document.createElement("a"); a.href = cardUrl(); a.download = `${c.wk.replace(/\W+/g, "-").toLowerCase()}-report-card.png`; document.body.append(a); a.click(); a.remove();
}
function cards() {
  const L = D.cards || []; if (!L.length) return "";
  const c = L[card];
  return `<h2 id="card">Weekly report card</h2><img class="rcimg" src="${esc(c.file)}" width="1080" height="1350" alt="${esc(c.wk)} report card: Locks ${rec({ w: c.locks[0], l: c.locks[1], t: c.locks[2] })}, all Edge picks ${rec({ w: c.edge[0], l: c.edge[1], t: c.edge[2] })}">
    <div class="rcbtns">${L.length > 1 ? `<select id="cardWk" aria-label="Which week">${L.map((x, i) => `<option value="${i}"${i === card ? " selected" : ""}>${esc(x.wk)}</option>`).join("")}</select>` : ""}<button class="btn pri" id="cardShare">Share picture</button></div>`;
}

// ---------- the full season, early weeks rebuilt ----------
const count = l => { const c = {}; let w = 0, x = 0; l.forEach(e => { if (e.r !== "W" && e.r !== "L") return; const i = e.r === "W" ? 0 : 1; i ? x++ : w++; if (e.gr) (c[e.gr] = c[e.gr] || [0, 0])[i]++; }); return { w, l: x, c }; };
function season(k) {
  const A = D.app; if (!A) return "";
  const t = { locks: A.labTrack, edge: A.edgeTrack, predictions: A.predTrack }[k], lock = k === "locks"; if (!t?.weeks?.length) return "";
  const K = lock ? ["aa", "ab", "bb", "cb"] : ["A+", "A", "B", "C", "F"], cb = lock ? A.cbTrack?.weeks || [] : [];
  const nums = [...new Set(t.weeks.concat(cb).map(w => w.week))].sort((a, b) => b - a), of = (l, n) => l.filter(w => w.week === n).flatMap(w => w.list || []);
  const cells = (l, m) => { const r = count(l), q = count(m); return `${K.map(g => { const c = (g === "cb" ? q : r).c[g] || [0, 0]; return `<td class="${c[0] + c[1] ? "" : "nil"}${g === "cb" ? " cb" : ""}">${rec2(c)}</td>`; }).join("")}`; };
  const all = t.weeks.flatMap(w => w.list || []), a = count(all), R = A.oddsRace, r = lock ? R?.locks : k === "edge" ? R?.edge : null;
  const line = g => `<div class="etg"><span>${MARK[g.r] || "–"}</span><span>${g.gr ? grd(g.gr) + " " : ""}<b>${esc(g.pick || "")}</b>${g.rb ? ` <span class="muted">rebuilt</span>` : ""}</span><span class="muted">${esc(g.f)}</span></div>`;
  return `<div class="hrec"><b>${rec2([a.w, a.l])}</b><span>${pct(a.w, a.l)} right</span></div>
    <div class="small muted">${t.rebuilt ? `${t.rebuilt} of these games were rebuilt later from what was known before each game, so they are not proof. ` : ""}This is the season count in the app.</div>
    ${r ? bar(GROUPS[k][0], [r.w, r.l], "us") + bar("Sportsbook favorites, every game", R.edge.fav, "book") + against(r, GROUPS[k][0]) : ""}
    <table class="grtab" style="margin-top:14px"><tr><th></th>${K.map(g => `<td${g === "cb" ? ` class="cb"` : ""}>${grd(g)}</td>`).join("")}</tr><tr><th>Season</th>${cells(all, cb.flatMap(w => w.list || []))}</tr></table>
    ${lock ? `<div class="tiny muted" style="margin-top:6px">C + B is "Next best" in the app and never counts as a Lock.</div>` : ""}
    <div style="margin-top:12px">${nums.map(n => { const l = of(t.weeks, n), m = of(cb, n), x = count(l); return fold(`s${k}${n}`, `<span>Week ${n} · ${rec2([x.w, x.l])}</span>`, `<table class="grtab"><tr><th></th>${K.map(g => `<td${g === "cb" ? ` class="cb"` : ""}>${grd(g)}</td>`).join("")}</tr><tr><th></th>${cells(l, m)}</tr></table>${l.concat(m).map(line).join("")}`); }).join("")}</div>
    ${k === "edge" ? learned(t) : ""}`;
}
function learned(t) {
  const y = t.season?.types, f = t.candidate?.flips;
  return `<div class="small" style="margin-top:10px">${y ? `Spread ${rec2(y.Spread)} · Over/under ${rec2(y["Over/under"])}<br>` : ""}<b>Learned:</b> ${esc(t.learned)}${f ? `<div class="tiny muted" style="margin-top:4px">New weights (refit ${day(t.candidate.fitAt)}) would change ${f.changed} of ${f.games} picks this week. They only go live after a test and an OK.</div>` : ""}</div>`;
}

// ---------- tests on past seasons ----------
function tests() {
  const A = D.app || {}, sn = A.labInfo?.seasons || {}, past = A.labInfo?.past || [], K = ["aa", "ab", "bb", "cb"];
  const cell = x => x?.[1] ? `<b>${Math.round(x[0])}%</b><div class="tiny muted">of ${x[1]}</div>` : "—";
  const locks = past.length ? `<b>Locks</b><table class="rtab"><tr><th>Seasons</th>${K.map(k => `<th>${PAIR[k]}</th>`).join("")}</tr>${["last2", "older"].map(b => `<tr><td>${esc(sn[b])}</td>${K.map(k => `<td>${cell(past.find(r => r.id === k)?.bt?.[b])}</td>`).join("")}</tr>`).join("")}</table>` : "";
  const bt = A.edgeBacktest, s = bt?.seasons || {}, B = ["thisYear", "last2", "older"];
  const row = (n, f) => `<tr><td>${n}</td>${B.map(b => { const x = f(bt[b] || {}); return `<td>${x ? `${x.won}%<div class="tiny muted">of ${x.games}</div>` : "—"}</td>`; }).join("")}</tr>`;
  const edge = bt?.thisYear ? `<div style="margin-top:16px"><b>All Edge picks</b></div><table class="rtab"><tr><th></th>${B.map(b => `<th>${esc(s[b])}</th>`).join("")}</tr>${row("Picks", x => x)}${["A+", "A", "B", "C"].map(g => row(grd(g), x => x.grades?.[g])).join("")}${row("Spread", x => x.spread)}${row("Over/under", x => x.ou)}</table>
    <div class="tiny muted" style="margin-top:6px">Each season was picked with weights learned only from earlier seasons. Near 50% on spreads and over/unders means the Edge hasn't beaten those lines. Uses: ${USES}</div>` : "";
  const S = D.strongest, T = S?.tested || [], u = D.edge.sure;
  const strong = S ? `<div style="margin-top:16px"><b>Both of our chances ${S.min}% or more</b></div><div class="small">Saved before kickoff: ${rec(S.all)} (${pc(S.all.won)}). The rule was set on ${day(S.ruleAt)}; games since then: ${rec(S.clean)}.</div>
    ${T.length ? `<table class="rtab"><tr><th>Seasons</th><th>Record</th><th>Won</th><th>Other games</th></tr>${T.map(x => `<tr><td>${esc(x.label)}</td><td>${x.w}–${x.l}</td><td><b>${pct(x.w, x.l)}</b></td><td>${pct(x.restW, x.restL)}</td></tr>`).join("")}</table>` : ""}` : "";
  const sure = u ? `<div style="margin-top:16px"><b>Edge picks at ${u.min}% or more</b></div><div class="small">Saved before kickoff: ${rec(u.all)} (${pc(u.all.won)}). The cut was set on ${day(u.ruleAt)}; games since then: ${rec(u.clean)}.${u.tested.games ? ` Tested on ${u.tested.games.toLocaleString()} games since 2018: ${u.tested.w}–${u.tested.l}, ${pct(u.tested.w, u.tested.l)}.` : ""}</div>` : "";
  const body = locks + edge + strong + sure;
  return body && `<div class="small muted" style="margin-bottom:10px">Not real-time picks: old games replayed with final injury lists and closing lines. Some of the Edge's inputs were chosen by looking at 2024 to 2026, so those seasons may look a little better than real life.</div>${body}`;
}
const USES = "points scored and allowed (weighed separately), offense and defense success rate, play-by-play efficiency (schedule-adjusted, this season counts more), takeaways, defense/return TDs, this week's real starting QB (his play, win-loss record and the pass defense he faces), QB out, injured starters replaced by a new player (under 300 career snaps), each injured starter by position and how much better he is than his fill-in, 2+ starting WR/CB out, defense banged up (2+ starters out), all starters out (injury report, plus game-day inactives and late scratches about 90 minutes before kickoff), the biggest missing playmaker (yards and TDs), hot player streaks, close-game record, Thursday games, home field, weather. Over/under also uses the pass rush in this season's earlier meeting and both teams' red-zone touchdown rates.";

function render() {
  const a = D.audit, L = D.locks;
  $("rec").innerHTML = `<div class="seg" role="group" aria-label="Which picks">${Object.keys(GROUPS).map(k => `<button type="button" data-k="${k}" class="${k === cur ? "on" : ""}" aria-pressed="${k === cur}">${GROUPS[k][0]}</button>`).join("")}</div>
    ${saved(cur)}${cards()}
    <h2>More numbers</h2>${fold("season", "<span>Full season, early weeks rebuilt</span>", season(cur))}${fold("tests", "<span>Tests on past seasons</span>", tests())}
    <h2>How this is kept honest</h2><ul class="small">
      <li>A pick can change until kickoff as news comes in. The last one saved before the game started is the one that counts. Games often start a few minutes after the listed time.</li>
      <li>The app started showing Locks on ${day(L.ruleAt)}. Locks since then: <b>${rec(L.clean)}</b>. The earlier ones apply the same rule to picks that were already saved.</li>
      ${a ? `<li>On ${day(a.at)}, all ${a.checked} picks (Edge and Predictions) were compared with what the app was publicly showing before each game. ${a.matched === a.checked ? "Every one matched." : `${a.matched} matched.`}</li>` : ""}
      <li>"The odds expected" adds up the closing moneyline chances of our picks, with the sportsbook's cut taken out. Ties are left out.</li>
      <li>${D.buys.n ? `"Buy" calls in these games: ${D.buys.n}, and ${D.buys.won} won.` : `This is about picking winners, not money. The app has made no "Buy" call in these games.`}</li></ul>
    <p class="small muted">Updated ${time(D.at)} CT.</p>`;
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-k]"); if (b) { cur = b.dataset.k; render(); return; }
  if (e.target.id === "cardShare") shareCard();
});
document.addEventListener("change", e => { if (e.target.id === "cardWk") { card = +e.target.value; render(); loadPic(); } });
document.addEventListener("toggle", e => { const id = e.target.dataset?.id; if (id) e.target.open ? open.add(id) : open.delete(id); }, true);
fetch("data/record.json?t=" + Date.now()).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(d => {
  if (!d.locks) { $("rec").innerHTML = `<p>The record is being updated. Check back in a few minutes.</p>`; return; }      // data from before this page
  D = d; render(); if (d.cards?.length) loadPic();
  if (location.hash === "#card") $("card")?.scrollIntoView();
}).catch(() => { $("rec").innerHTML = `<p>Couldn't load the record. Check your connection and try again.</p>`; });
