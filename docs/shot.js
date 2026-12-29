/* Add a bet from a Robinhood screenshot (Rick 2026-12-29). The picture is read on the device itself: the reader
   (Tesseract, free, files in ocr/) loads from this site and nothing is ever uploaded.
   Rule: never guess. Anything that can't be read for sure stays blank, with a note, for the person to fill in. */
"use strict";
const SHOT = (() => {
  const NAMES = {
    ARI: ["Arizona", "Cardinals"], ATL: ["Atlanta", "Falcons"], BAL: ["Baltimore", "Ravens"], BUF: ["Buffalo", "Bills"],
    CAR: ["Carolina", "Panthers"], CHI: ["Chicago", "Bears"], CIN: ["Cincinnati", "Bengals"], CLE: ["Cleveland", "Browns"],
    DAL: ["Dallas", "Cowboys"], DEN: ["Denver", "Broncos"], DET: ["Detroit", "Lions"], GB: ["Green Bay", "Packers"],
    HOU: ["Houston", "Texans"], IND: ["Indianapolis", "Colts"], JAX: ["Jacksonville", "Jaguars", "Jags"], KC: ["Kansas City", "Chiefs"],
    LAC: ["Los Angeles Chargers", "Los Angeles C", "LA Chargers", "Chargers"], LAR: ["Los Angeles Rams", "Los Angeles R", "LA Rams", "Rams"],
    LV: ["Las Vegas", "Raiders"], MIA: ["Miami", "Dolphins"], MIN: ["Minnesota", "Vikings"], NE: ["New England", "Patriots"],
    NO: ["New Orleans", "Saints"], NYG: ["New York Giants", "New York G", "NY Giants", "Giants"], NYJ: ["New York Jets", "New York J", "NY Jets", "Jets"],
    PHI: ["Philadelphia", "Eagles"], PIT: ["Pittsburgh", "Steelers"], SEA: ["Seattle", "Seahawks"], SF: ["San Francisco", "49ers", "Niners"],
    TB: ["Tampa Bay", "Buccaneers", "Bucs"], TEN: ["Tennessee", "Titans"], WSH: ["Washington", "Commanders"],
    "NYG|NYJ": ["New York"], "LAC|LAR": ["Los Angeles"],
  };
  const SHORT = { WAS: "WSH", JAC: "JAX", ...Object.fromEntries(Object.keys(NAMES).filter(k => !k.includes("|")).map(k => [k, k])) };
  const BY = Object.fromEntries(Object.entries(NAMES).flatMap(([k, l]) => l.map(n => [n.toLowerCase(), k])));
  const NAME_RE = new RegExp("\\b(" + Object.keys(BY).sort((a, b) => b.length - a.length).map(n => n.replace(/ /g, "\\s+")).join("|") + ")\\b", "gi");
  const SHORT_RE = new RegExp("\\b(" + Object.keys(SHORT).sort((a, b) => b.length - a.length).join("|") + ")\\b", "g");

  // every team named in the text, in order. "NO" is also the No side of a contract, so it only counts next to a matchup, price or spread
  function mentions(t) {
    const out = [];
    const masked = t.replace(NAME_RE, (m, _, at) => { out.push({ at, end: at + m.length, teams: BY[m.toLowerCase().replace(/\s+/g, " ")].split("|") }); return "\0".repeat(m.length); });
    for (const m of masked.matchAll(SHORT_RE)) {
      if (m[1] === "NO" && !/^\s*(@|vs\b|at\b|\d+\s*[¢c]|[+-]\d)/.test(t.slice(m.index + 2)) && !/(@|\bvs\.?|\bat)\s*$/.test(t.slice(0, m.index))) continue;
      out.push({ at: m.index, end: m.index + m[1].length, teams: [SHORT[m[1]]] });
    }
    out.sort((a, b) => a.at - b.at);
    return out.filter((x, i) => {      // "Kansas City Chiefs" is one team, not two
      const p = out[i - 1];
      if (!p || x.at - p.end > 3 || t.slice(p.end, x.at).includes("\n")) return true;
      const both = p.teams.filter(k => x.teams.includes(k));
      if (!both.length) return true;
      x.teams = both; p.gone = true; x.at = p.at;
      return true;
    }).filter(x => !x.gone);
  }

  // games: [{id, away, home, next}] this week's first. Returns the teams bet on: [{gid, team, pts}] (team null = can't tell which side)
  function readTeams(t, games, notes) {
    const ms = mentions(t), solo = [], seen = new Set();
    const find = (a, b) => { for (const g of games) for (const [x, y] of [[g.away, g.home], [g.home, g.away]]) if (a.teams.includes(x) && b.teams.includes(y)) return g; return null; };
    for (let i = 0; i < ms.length; i++) {
      const a = ms[i], b = ms[i + 1], gap = b ? t.slice(a.end, b.at) : "";
      const joined = b && /^\s*(at|vs?\.?|@)\s*$/i.test(gap), g = b && find(a, b);
      if (g && (joined || (!gap.includes("\n") && gap.length <= 14))) { seen.add(g.id); i++; continue; }
      if (joined || (b && /^[\d\s.:¢%–-]*$/.test(gap) && !gap.includes("\n") && !a.teams.some(k => b.teams.includes(k)))) { notes.off = true; i++; continue; }        // a matchup that isn't on the board: an older game or another sport
      solo.push(a);
    }
    const byGame = {};
    for (const m of solo) {
      const hits = games.filter(g => m.teams.some(k => k === g.away || k === g.home));
      const g = hits.find(x => seen.has(x.id)) || (m.teams.length === 1 ? hits[0] : null);
      if (!g) { if (m.teams.length > 1) notes.which = true; else notes.off = true; continue; }
      const team = m.teams.includes(g.away) ? g.away : g.home;
      const s = t.lastIndexOf("\n", m.at) + 1, e = t.indexOf("\n", m.end), line = t.slice(s, e < 0 ? t.length : e);
      const after = t.slice(m.end, m.end + 48).split("\n").slice(0, 2).join(" ");
      const p = /^\s*([+\-−–]\s?\d{1,2}(?:\.5)?)(?![\d¢%:])/.exec(after), by = /^\s*(?:to\s+)?wins?\s+by\s+(?:over|more\s+than|at\s+least)?\s*(\d{1,2}(?:\.5)?)/i.exec(after);
      const pts = by ? -Number(by[1]) : p ? Number(p[1].replace(/[−–]/, "-").replace(/\s/g, "")) : 0;
      (byGame[g.id] ||= []).push({ team, pts, no: /\bNo\b/.test(line), yes: /\byes\b|\bwins?\b|\bto win\b|\bbuy\b|\bbought\b|contracts?/i.test(line) });
      seen.add(g.id);
    }
    const legs = [];
    for (const g of games) {
      if (!seen.has(g.id)) continue;
      const l = byGame[g.id] || [], marked = l.filter(x => x.yes && !x.no), use = marked.length ? marked : l;
      const teams = [...new Set(use.map(x => x.team))];
      if (use.some(x => x.no)) notes.no = true;
      const ok = teams.length === 1 && !use.some(x => x.no);
      const pts = ok ? use.map(x => x.pts).find(Boolean) || 0 : 0;
      legs.push({ gid: g.id, team: ok ? teams[0] : null, ...(pts ? { pts } : {}) });
    }
    // the header of a page can name other games: when some teams are clear, a bare matchup is not a bet of its own
    const clear = legs.filter(l => l.team);
    return clear.length && !/combo|parlay|\blegs?\b/i.test(t) ? clear : legs;
  }

  const LAB = { good: /\b(avg|average|filled|fill|paid|purchase|entry)\b/i, ok: /\bprice\b|\bper contract\b|\bat\s*$|@\s*$|[x×]\s*$/i, bad: /\b(current|market|last|now|mark|bid|ask|sell|live|today)\b/i };
  // the words a number belongs to: before it on its line, or the line above when it stands alone
  function label(t, at) {
    const s = t.lastIndexOf("\n", at - 1) + 1, before = t.slice(s, at);
    if (/[a-z@×]/i.test(before)) return before;
    const p = t.slice(0, Math.max(0, s - 1));
    return p.slice(p.lastIndexOf("\n") + 1) + " ";
  }
  const best = (l, notes) => {      // the best-labeled value; two different ones that are equally good = can't tell
    const top = Math.max(0, ...l.map(x => x.s)), v = [...new Set(l.filter(x => x.s === top && x.s > 0).map(x => x.v))];
    if (v.length > 1) notes.price = true;
    return v.length === 1 ? v[0] : null;
  };
  function readMoney(t, notes) {
    const cents = [], cost = [], payout = [];
    const sc = lab => LAB.bad.test(lab) ? 0 : LAB.good.test(lab) ? 3 : LAB.ok.test(lab) ? 2 : 1;
    for (const m of t.matchAll(/(?<![\d.$])(\d{1,2}(?:\.\d{1,2})?)\s*(?:[¢€]|c\b)/g)) if (+m[1] > 0) cents.push({ v: +m[1], s: sc(label(t, m.index)) });
    for (const m of t.matchAll(/\$\s?(\d[\d,]*(?:\.\d{1,4})?|\.\d{2,4})/g)) {
      const v = Number(m[1].replace(/,/g, "")), lab = label(t, m.index);
      if (!(v > 0)) continue;
      if (/payout|\bpays?\b|\bif\b.*\bwins?\b|you(?:'ll)? (?:get|receive)/i.test(lab)) payout.push({ v, s: 1 });
      else if (v < 1 && (LAB.good.test(lab) || LAB.ok.test(lab) || !/cost|total|amount|fee|return|gain|value/i.test(lab))) cents.push({ v: Math.round(v * 1000) / 10, s: sc(lab) });
      else if (/cost|total|amount|paid|invest|spent|stake|wager/i.test(lab) && !/return|value|fee|gain|profit/i.test(lab)) cost.push({ v, s: /total/i.test(lab) ? 2 : 1 });
    }
    const q = [];
    for (const m of t.matchAll(/(?<![\d.$¢])(\d[\d,]*(?:\.\d{1,2})?)\s*(?:yes\s+|no\s+)?contracts?\b/gi)) q.push({ v: Number(m[1].replace(/,/g, "")), s: 2 });
    for (const m of t.matchAll(/\b(?:contracts?|quantity|qty|shares)\b(?:\s+(?:bought|owned|filled))?[ :]{0,40}\n?[ ]*(\d[\d,]*(?:\.\d{1,2})?)(?![\d.,]*\s*(?:[¢€%:]|c\b))/gi)) q.push({ v: Number(m[1].replace(/,/g, "")), s: 2 });
    for (const m of t.matchAll(/(?<![\d.$])(\d+)\s*[x×]\s*\$?\d/g)) q.push({ v: +m[1], s: 1 });
    const n2 = {};
    let price = best(cents, notes), qty = best(q.filter(x => x.v > 0), n2), calc = null;
    if (price != null && qty == null && !cents.some(x => x.s > 1)) price = null;      // a loose number with no label and no contracts could be anything
    const c = best(cost, n2), pay = best(payout, n2);
    if (qty == null && pay != null && Number.isInteger(pay) && (price == null || c == null || Math.abs(pay * price / 100 - c) <= 0.05 * pay + 0.02)) { qty = pay; calc = "contracts"; }      // each contract pays $1
    if (price == null && !notes.price && c != null && qty && c / qty < 1) { price = Math.round(1000 * c / qty) / 10; calc = "price"; }
    else if (qty == null && c != null && price) { qty = Math.round(10000 * c / price) / 100; calc = "contracts"; if (Math.abs(qty - Math.round(qty)) < 0.05) qty = Math.round(qty); }
    else if (price != null && qty && c != null && Math.abs(c - price * qty / 100) > 0.04 * qty + 0.02) notes.sum = c;      // fees are at most about 2¢ a contract
    return { price, qty, calc };
  }

  function parse(text, games) {
    const t = String(text || "").replace(/\r/g, "").replace(/[‘’]/g, "'").replace(/[ \t]+/g, " ").replace(/ *\n+ */g, "\n").trim();
    const notes = {};
    const other = /\b(over|under)\s+\d|\btotal points\b|\b(anytime|first) touchdown\b|\d\+\s+(\w+\s+)?(touchdowns?|yards|receptions?)\b/i.test(t.replace(/\bby\s+(over|under)\s+\d/gi, ""));
    const legs = readTeams(t, games, notes), m = readMoney(t, notes);
    if (/\b(sold|sell order|sell filled)\b/i.test(t)) notes.sold = true;
    const combo = /combo|parlay|\blegs?\b/i.test(t);
    if (legs.length > 1 && !combo) notes.many = true;
    // a game page or a news story: no price paid and no contracts means no bet was read, so no team is picked either
    if (t && m.price == null && m.qty == null) { legs.forEach(l => { l.team = null; delete l.pts; }); return { legs: legs.slice(0, 1), ...m, other: false, combo, notes: { none: true } }; }
    return { legs, ...m, other, combo, notes };
  }
  const SAY = { none: "No bought bet found on this picture. Use the screen that shows your contracts and price.", no: "It says No. Pick the team you need to win.", which: "Couldn't tell which New York or Los Angeles team.", off: "One team or game isn't on this week's board.",
    price: "Found more than one price. Type what you paid.", sold: "This looks like a sale, not a buy.", many: "More than one team found. Remove any that isn't part of this bet." };
  const say = n => Object.keys(SAY).filter(k => n[k]).map(k => SAY[k]).concat(n.sum ? [`Price × contracts doesn't match the $${n.sum.toFixed(2)} on the screenshot. Check both.`] : []);

  // ---------- reading the picture ----------
  const DIR = "ocr/v7/";
  let worker = null;
  const script = src => new Promise((ok, no) => { const s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = () => { s.remove(); no(new Error("reader didn't load")); }; document.head.append(s); });
  function reader() {
    return worker ||= (async () => {
      if (!window.Tesseract) await script(DIR + "tesseract.min.js");
      const at = f => new URL(DIR + f, location.href).href;
      return Tesseract.createWorker("eng", 1, { workerPath: at("worker.min.js"), corePath: at("tesseract-core-simd-lstm.wasm.js"), langPath: at("").replace(/\/$/, ""), workerBlobURL: false });
    })().catch(e => { worker = null; throw e; });
  }
  // black text on white, about 1300 px wide: dark-mode screenshots are flipped
  async function clean(file, width) {
    const url = URL.createObjectURL(file), im = new Image();
    try { im.src = url; await im.decode(); } finally { URL.revokeObjectURL(url); }
    const k = Math.min(width / im.naturalWidth, 3, 5000 / im.naturalHeight), c = document.createElement("canvas");
    c.width = Math.round(im.naturalWidth * k); c.height = Math.round(im.naturalHeight * k);
    const x = c.getContext("2d", { willReadFrequently: true }); x.imageSmoothingQuality = "high"; x.drawImage(im, 0, 0, c.width, c.height);
    const d = x.getImageData(0, 0, c.width, c.height), p = d.data;
    let sum = 0;
    for (let i = 0; i < p.length; i += 4) { const y = 0.3 * p[i] + 0.59 * p[i + 1] + 0.11 * p[i + 2]; sum += y; p[i] = y; }
    const dark = sum / (p.length / 4) < 110;
    for (let i = 0; i < p.length; i += 4) p[i] = p[i + 1] = p[i + 2] = dark ? 255 - p[i] : p[i];
    x.putImageData(d, 0, 0);
    return c;
  }
  const full = r => r.legs.length && r.legs.every(l => l.team) && r.price != null && r.qty != null;
  const score = r => r.legs.filter(l => l.team).length + (r.price != null) + (r.qty != null) - (r.notes.sum ? 1 : 0);
  async function read(file, games) {
    const w = await reader();
    let top = null;
    for (const [mode, width] of [["6", 1300], ["4", 1700]]) {      // a second look only when the first one missed something
      await w.setParameters({ tessedit_pageseg_mode: mode, preserve_interword_spaces: "0" });
      const { data } = await w.recognize(await clean(file, width));
      const r = { ...parse(data.text, games), text: data.text };
      if (!top || score(r) > score(top)) top = r;
      if (full(top) && !top.notes.sum) break;
    }
    return top;
  }
  return { parse, say, read };
})();
if (typeof module !== "undefined") module.exports = SHOT;
