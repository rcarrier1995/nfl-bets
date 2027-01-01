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
    for (const m of t.matchAll(/(?<![\d.$,])(\d[\d,]*)\s*(?:yes\s*)?@\s*\d{1,2}(?:\.\d{1,2})?\s*¢/gi)) q.push({ v: Number(m[1].replace(/,/g, "")), s: 2 });
    const n2 = {};
    let price = best(cents, notes), qty = best(q.filter(x => x.v > 0), n2), calc = null;
    if (price != null && qty == null && !cents.some(x => x.s > 1)) price = null;      // a loose number with no label and no contracts could be anything
    if (price == null && !cost.length && !q.some(x => x.s > 1)) qty = null;
    const c = best(cost, n2), pay = best(payout, n2);
    if (qty == null && pay != null && Number.isInteger(pay) && (price == null || c == null || Math.abs(pay * price / 100 - c) <= 0.05 * pay + 0.02)) { qty = pay; calc = "contracts"; }      // each contract pays $1
    if (price == null && !notes.price && c != null && qty && c / qty < 1) { price = Math.round(1000 * c / qty) / 10; calc = "price"; }
    else if (qty == null && c != null && price) { qty = Math.round(10000 * c / price) / 100; calc = "contracts"; if (Math.abs(qty - Math.round(qty)) < 0.05) qty = Math.round(qty); }
    else if (price != null && qty && c != null && Math.abs(c - price * qty / 100) > 0.04 * qty + 0.02) notes.sum = c;      // fees are at most about 2¢ a contract
    return { price, qty, calc };
  }

  // Robinhood's Positions screen (Rick's own screenshot, 2026-12-31): each bet is a line of teams with "20 Yes @ 45.5¢ · Combo" under it.
  // Returns one entry per bet: {legs, price, qty, other, text, cut, no}. A piece that isn't a team stays a blank leg, so nothing goes missing quietly
  const ROW = /^\W{0,3}(\d[\d,]*(?:\.\d{1,2})?)\s*(Yes|No)\s*[@©®(&aQ]{1,3}\s*(\d{1,2}(?:\.\d{1,2})?)\s*[¢€ce](?![a-z\d])\W*(.*)$/i;
  const FUTURE = /\b20\d\d\b|champ|\bcha\b|super|conference|division|playoff|season|award|\bmvp\b|\bwins? total/i;
  function readList(t, games) {
    const lines = t.split("\n"), out = [];
    for (let i = 0; i < lines.length; i++) {
      if (/^\W*History\W*$/i.test(lines[i])) break;      // past orders, not open bets
      const m = ROW.exec(lines[i]);
      if (!m) continue;
      let title = "";
      for (let j = i - 1; j >= 0 && i - j < 4; j--) {      // a long combo can run over more than one line: the line above then ends with a comma
        const l = lines[j].replace(/\s*[+\-−–]?\s?\$[\d.,]+.*$/, "").trim();
        if (title && !/,$/.test(l)) break;
        title = l + (title ? " " + title : "");
      }
      const tail = m[4].trim(), combo = /combo|parlay/i.test(tail) || /,/.test(title), cut = /(\.\.|…)\s*$/.test(title);
      const b = { legs: [], price: Number(m[3]), qty: Number(m[1].replace(/,/g, "")), other: false, no: /^no$/i.test(m[2]), cut };
      const parts = title.replace(/[.…]+\s*$/, "").split(/\s*,\s*/).filter(Boolean);
      if (cut && parts.length > 1 && !SHORT[parts[parts.length - 1]]) parts.pop();      // half a team name
      const over = parts.some(p => /\b(over|under|o\/u)\b/i.test(p));
      if (over || (!combo && FUTURE.test(tail))) {
        const k = mentions(SHORT[title] ? title + " @" : title).flatMap(x => x.teams);
        Object.assign(b, { other: true, unsure: !over && k.length !== 1, text: [!over && k.length !== 1 ? "" : title, !/^\W*combo\W*$/i.test(tail) && tail].filter(Boolean).join(" · ").slice(0, 60), legs: [] });
      } else {
        for (const p of parts.length ? parts : [""]) {
          const ms = mentions(p), ks = SHORT[p.toUpperCase()] ? [SHORT[p.toUpperCase()]] : ms.length === 1 ? ms[0].teams : [], k = ks.length === 1 ? ks[0] : null;
          const both = mentions(tail).flatMap(x => x.teams), g = k && ((!combo && games.find(x => (x.away === k || x.home === k) && both.includes(x.away) && both.includes(x.home))) || games.find(x => x.away === k || x.home === k));
          const pt = /(?:^|\s)([+\-−–]\d{1,2}(?:\.5)?)$/.exec(p);
          b.legs.push(g && !b.no ? { gid: g.id, team: k, ...(pt ? { pts: Number(pt[1].replace(/[−–]/, "-")) } : {}) } : g ? { gid: g.id, team: null } : { team: null });
        }
      }
      out.push(b);
    }
    return out;
  }
  const whole = b => b.price != null && b.qty != null && !b.cut && (b.other ? !!b.text && !b.unsure : b.legs.length > 0 && b.legs.every(l => l.team) && new Set(b.legs.map(l => l.gid)).size === b.legs.length);

  function parse(text, games) {
    const t = String(text || "").replace(/\r/g, "").replace(/[‘’]/g, "'").replace(/[ \t]+/g, " ").replace(/ *\n+ */g, "\n").trim();
    const notes = {}, bets = readList(t, games);
    if (bets.length) {
      const b = bets[0];
      if (b.no) notes.no = true;
      if (b.cut) notes.cut = true;
      return { bets, legs: b.legs, price: b.price, qty: b.qty, calc: null, other: b.other, otherText: b.text, combo: b.legs.length > 1, notes };
    }
    const other = /\b(over|under)\s+\d|\btotal points\b|\b(anytime|first) touchdown\b|\d\+\s+(\w+\s+)?(touchdowns?|yards|receptions?)\b/i.test(t.replace(/\bby\s+(over|under)\s+\d/gi, ""));
    const legs = readTeams(t, games, notes), m = readMoney(t, notes);
    if (/\b(sold|sell order|sell filled)\b/i.test(t)) notes.sold = true;
    const combo = /combo|parlay|\blegs?\b/i.test(t);
    if (legs.length > 1 && !combo) notes.many = true;
    // a game page or a news story: no price paid and no contracts means no bet was read, so no team is picked either
    if (t && m.price == null && (m.qty == null || !/\b(positions?|bought|filled|yes|combo|legs?|wins)\b/i.test(t))) { m.qty = null; legs.forEach(l => { l.team = null; delete l.pts; }); return { legs: legs.slice(0, 1), ...m, other: false, combo, notes: { none: true } }; }
    return { legs, ...m, other, combo, notes };
  }
  const SAY = { none: "No bought bet found on this picture. Use the screen that shows your contracts and price.", no: "It says No. Pick the team you need to win.", which: "Couldn't tell which New York or Los Angeles team.", off: "One team or game isn't on this week's board.",
    cut: "The list of teams is cut off on the picture. Add the missing ones.",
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
  async function picture(file) {
    const url = URL.createObjectURL(file), im = new Image();
    try { im.src = url; await im.decode(); } finally { URL.revokeObjectURL(url); }
    return im;
  }
  function draw(im, k, sx = 0, sy = 0, sw = im.naturalWidth, sh = im.naturalHeight) {
    const c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(sw * k)); c.height = Math.max(1, Math.round(sh * k));
    const x = c.getContext("2d", { willReadFrequently: true }); x.imageSmoothingQuality = "high"; x.drawImage(im, sx, sy, sw, sh, 0, 0, c.width, c.height);
    const d = x.getImageData(0, 0, c.width, c.height), p = d.data, g = new Float32Array(c.width * c.height);
    for (let i = 0; i < g.length; i++) g[i] = 0.3 * p[4 * i] + 0.59 * p[4 * i + 1] + 0.11 * p[4 * i + 2];
    return { c, x, d, g, w: c.width, h: c.height };
  }
  const put = (v, f) => { const p = v.d.data; for (let i = 0; i < v.g.length; i++) { p[4 * i] = p[4 * i + 1] = p[4 * i + 2] = f(i); p[4 * i + 3] = 255; } v.x.putImageData(v.d, 0, 0); return v.c; };
  // first look: black text on white, about 1300 px wide. Dark-mode screenshots are flipped
  function plain(im) {
    const v = draw(im, Math.min(1300 / im.naturalWidth, 3, 5000 / im.naturalHeight));
    let sum = 0; for (const y of v.g) sum += y;
    const dark = sum / v.g.length < 110;
    return put(v, i => dark ? 255 - v.g[i] : v.g[i]);
  }
  // how much each dot stands out from what is right around it: finds light and dark text on any background, faint text too
  function stand(v, rad) {
    const { w, h, g } = v, I = new Float64Array((w + 1) * (h + 1)), o = new Float32Array(w * h);
    for (let y = 0; y < h; y++) for (let x = 0, r = 0; x < w; x++) { r += g[y * w + x]; I[(y + 1) * (w + 1) + x + 1] = I[y * (w + 1) + x + 1] + r; }
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const a = Math.max(0, x - rad), b = Math.min(w, x + rad + 1), c = Math.max(0, y - rad), d = Math.min(h, y + rad + 1);
      o[y * w + x] = Math.abs(g[y * w + x] - (I[d * (w + 1) + b] - I[c * (w + 1) + b] - I[d * (w + 1) + a] + I[c * (w + 1) + a]) / ((b - a) * (d - c)));
    }
    return o;
  }
  // second look: zooms in on the part with writing, in up to 3 pieces cut between lines, each enlarged and sharpened
  function zoomed(im) {
    const W = im.naturalWidth, H = im.naturalHeight, k = Math.min(1, 900 / Math.max(W, H)), v = draw(im, k), o = stand(v, 12);
    const row = new Float32Array(v.h), col = new Float32Array(v.w);
    for (let y = 0; y < v.h; y++) for (let x = 0; x < v.w; x++) if (o[y * v.w + x] > 22) { row[y]++; col[x]++; }
    const ends = l => { const f = l.findIndex(n => n > 1); let e = l.length - 1; while (e > f && l[e] <= 1) e--; return f < 0 ? [0, l.length - 1] : [Math.max(0, f - 8), Math.min(l.length - 1, e + 8)]; };
    const [x0, x1] = ends(col), [y0, y1] = ends(row), tall = y1 - y0, n = Math.max(1, Math.min(3, Math.round(1.6 * tall / (x1 - x0)))), cuts = [y0];
    for (let j = 1; j < n; j++) {      // the emptiest row near each even split
      const mid = y0 + tall * j / n; let at = Math.round(mid), low = Infinity;
      for (let y = Math.round(mid - tall / n / 4); y < mid + tall / n / 4; y++) { const q = (row[y - 2] || 0) + 2 * (row[y] || 0) + (row[y + 2] || 0) + Math.abs(y - mid) / 1e3; if (q < low) { low = q; at = y; } }
      cuts.push(at);
    }
    cuts.push(y1);
    return cuts.slice(1).map((e, j) => {
      const sy = cuts[j] / k, sw = (x1 - x0) / k, sh = Math.max(1, (e - cuts[j]) / k), z = draw(im, Math.min(4, 1900 / sw, 2600 / sh), x0 / k, sy, sw, sh), s = stand(z, Math.round(z.w / 40));
      const hi = Float32Array.from(s).filter((_, i) => i % 37 === 0).sort(), top = Math.max(40, hi[Math.floor(hi.length * 0.995)]);
      return put(z, i => 255 - Math.min(255, Math.max(0, s[i] - top * 0.12) * 330 / top));
    });
  }
  const all = r => r.bets || [r];
  const full = r => all(r).every(b => r.bets ? whole(b) : b.legs.length && b.legs.every(l => l.team) && b.price != null && b.qty != null) && !r.notes.sum;
  const score = r => all(r).reduce((n, b) => n + (b.other && r.bets ? +!b.unsure : b.legs.filter(l => l.team).length) + (b.price != null) + (b.qty != null), 0) - (r.notes.sum ? 1 : 0);
  // what one look missed, another look of the same picture may have
  function fill(a, b) {
    if (a.bets || b.bets || a.notes.none || b.notes.none) return;
    for (const k of ["price", "qty"]) if (a[k] == null && b[k] != null && !a.notes.price) a[k] = b[k];
    if (!a.legs.some(l => l.team) && !a.notes.no && b.legs.length && b.legs.every(l => l.team)) { a.legs = b.legs; a.other = b.other; }
  }
  async function read(file, games, onZoom) {
    const w = await reader(), im = await picture(file);
    let top = null;
    const look = async (mode, pics) => {
      await w.setParameters({ tessedit_pageseg_mode: mode, preserve_interword_spaces: "0" });
      let text = "";
      for (const c of pics) { text += (await w.recognize(c)).data.text + "\n"; c.width = c.height = 0; }      // gives the memory back: phones have little
      const r = { ...parse(text, games), text };
      if (!top) top = r;
      else if (top.bets && r.bets && top.bets.length === r.bets.length) top.bets = top.bets.map((b, i) => !whole(b) && whole(r.bets[i]) && b.price === r.bets[i].price && b.qty === r.bets[i].qty ? r.bets[i] : b);
      else if (score(r) > score(top)) { const o = top; top = r; fill(top, o); } else fill(top, r);
      return full(top);
    };
    if (await look("6", [plain(im)])) return top;      // the closer looks only run when the first one missed something
    onZoom?.();
    if (await look("6", zoomed(im))) return top;
    await look("4", zoomed(im));
    return top;
  }
  return { parse, say, read, whole };
})();
if (typeof module !== "undefined") module.exports = SHOT;
