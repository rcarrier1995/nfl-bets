"""Division & playoff picks (Rick 2026-12-04): who wins each division, then each playoff game to the Super Bowl.

Plays out the rest of the season SIMS times from the real standings, using Edge team ratings (offense and defense
weighed separately, this week's QB; engine/edge.py) plus a little extra rating uncertainty, then the playoff
bracket (7 teams per conference). Pick = the team with the highest chance. Kalshi futures prices are shown next to
our chances when the free feed has them (never invented). Info only: never changes any call or price.
Backtest (research/playoff-picks-study, 2016-25): division pick after week 12 right ~80% (2016-23) / 62% (2024-25),
about the same as the current division leader; Super Bowl pick after week 12 won 2 of 10 seasons.
Strength of schedule: average Edge rating of opponents played / still to play (shown, and already inside the
Edge ratings, which are schedule-adjusted). Run/pass opponent-style adjustment was tested and added nothing
(2026 67.4% vs 66.9% picks, 2024-25 65.4% vs 66.1%, Brier same), so it is not used."""
import math, os
import numpy as np
from . import config as C
from . import sources as SRC
from . import edge as E
from .seeds import DIVS, TEAMS, IX
from .fetch import soft_fail, load_json, save_json, iso, _get

FILE = os.path.join(C.STATE, "playoffs.json")
LOG = os.path.join(C.STATE, "playoff_log.json")
SIMS = 10000
RN = 2.5    # extra rating uncertainty (points) per simulated season: keeps chances honest
DN = list(DIVS)
DIVOF = np.array([next(d for d, (k, v) in enumerate(DIVS.items()) if t in v.split()) for t in TEAMS])
CONF = np.array([0 if DN[d].startswith("AFC") else 1 for d in DIVOF])
CN = ["AFC", "NFC"]
# What the backtest found at each point of the season (research/playoff-picks-study, Edge split ratings, 2016-25)
TESTED = [
    {"after": 4, "div": [69, 31], "conf": [19, 0], "sb": 0},
    {"after": 8, "div": [72, 44], "conf": [50, 25], "sb": 1},
    {"after": 12, "div": [80, 62], "conf": [50, 25], "sb": 2},
    {"after": 18, "div": [95, 88], "conf": [38, 50], "sb": 3},
]
TESTED_NOTE = {"seasons": ["2016–23", "2024–25"], "games": {"edge": 65, "fav": 62, "n": 122},
               "leader12": [78, 62], "futures": "2025 (Kalshi prices): buying our pick, or any team our chance put above the price, lost money; the prices were as accurate as our chances."}
KALSHI_NAMES = {"Arizona": "ARI", "Atlanta": "ATL", "Baltimore": "BAL", "Buffalo": "BUF", "Carolina": "CAR", "Chicago": "CHI",
                "Cincinnati": "CIN", "Cleveland": "CLE", "Dallas": "DAL", "Denver": "DEN", "Detroit": "DET", "Green Bay": "GB",
                "Houston": "HOU", "Indianapolis": "IND", "Jacksonville": "JAX", "Kansas City": "KC", "Las Vegas": "LV",
                "Los Angeles C": "LAC", "Los Angeles R": "LAR", "Miami": "MIA", "Minnesota": "MIN", "New England": "NE",
                "New Orleans": "NO", "New York G": "NYG", "New York J": "NYJ", "Philadelphia": "PHI", "Pittsburgh": "PIT",
                "San Francisco": "SF", "Seattle": "SEA", "Tampa Bay": "TB", "Tennessee": "TEN", "Washington": "WSH"}
FUT_SERIES = {"sb": ["KXSB"], "conf": ["KXNFLAFCCHAMP", "KXNFLNFCCHAMP"],
              "div": [f"KXNFL{c}{d}" for c in ("AFC", "NFC") for d in ("EAST", "WEST", "NORTH", "SOUTH")]}
# ---------------- inputs ----------------
def season_games(season, board=None):
    """This season's games (regular + playoffs): teams, week, type, home margin if final. Board finals fill gaps."""
    from .fetch import read_csv
    G = read_csv(os.path.join(C.CACHE, "nflverse", "games.csv"))
    if G is None:
        return []
    G = G[(G.season == season) & (G.game_type != "PRE")]
    fin = {}
    for g in (board or {}).get("games") or []:
        if g.get("state") == "post" and g.get("score"):
            fin[str(g.get("id"))] = g["score"]["home"] - g["score"]["away"]
    live = {}      # games in progress (Rick 2026-12-15): live Edge projected margin and its spread
    for g in (board or {}).get("games") or []:
        lv = (g.get("edge") or {}).get("live")
        if g.get("state") == "in" and lv and lv.get("sdm"):
            live[str(g.get("id"))] = (float(lv["margin"]), float(lv["sdm"]))
    rest = {str(g.get("id")): sum(s * ((g["rest"].get(g.get(k)) or {}).get("pts") or 0) for s, k in ((1, "away"), (-1, "home")))
            for g in ((board or {}).get("games") or []) + ((board or {}).get("nextWeek") or []) if g.get("rest")}
    out = []
    for r in G.itertuples():
        res = None if r.result != r.result else float(r.result)
        if res is None and str(getattr(r, "espn", "")).split(".")[0] in fin:
            res = float(fin[str(r.espn).split(".")[0]])
        lvx = live.get(str(getattr(r, "espn", "")).split(".")[0]) if res is None else None
        out.append(dict(h=E.TM(r.home_team), a=E.TM(r.away_team), week=int(r.week), type=r.game_type, res=res, live=lvx, rest=rest.get(str(getattr(r, "espn", "")).split(".")[0], 0.0),
                        eid=str(getattr(r, "espn", "")).split(".")[0],
                        neutral=r.location == "Neutral", hq=getattr(r, "home_qb_id", None), aq=getattr(r, "away_qb_id", None)))
    return [g for g in out if g["h"] in IX and g["a"] in IX]


def power(st, M, qb_ids):
    """Each team's Edge rating in points vs an average team (QB = this week's starter)."""
    W = (M.get("base") or M)["margin"]["w"]; q0 = st.get("q0", 0.0)
    qv = {t: st["qb"].get(qb_ids.get(t), q0) if qb_ids.get(t) else q0 for t in TEAMS}
    qm = float(np.mean(list(qv.values())))
    p = np.zeros(32)
    for t in TEAMS:
        f = (st.get("teams") or {}).get(t)
        if not f:
            return None
        p[IX[t]] = (W.get("off_pts", 0) * f["pf"] - W.get("def_pts", 0) * f["pa"] + W.get("off_sr", 0) * f["offsr"]
                    - W.get("def_sr", 0) * f["desr"] + W.get("takeaways", 0) * f["take"] + W.get("deftd", 0) * f["dtd"]
                    + W.get("qb", 0) * (qv[t] - qm))
    return p - p.mean()


def qb_ids(board, games):
    """Each team's QB. A week when a team had nothing to play for doesn't count (its QB may only have been rested)."""
    from .rest import flagged
    ids, skip = {}, flagged((board or {}).get("season"))
    for g in sorted([g for g in games if g["res"] is not None], key=lambda g: g["week"]):
        for t, q in ((g["h"], g["hq"]), (g["a"], g["aq"])):
            if q == q and q and (g["week"], t) not in skip:
                ids[t] = q
    for g in ((board or {}).get("games") or []) + ((board or {}).get("nextWeek") or []):
        for t, q in (g.get("qbs") or {}).items():
            if q and q.get("id") and t in IX and g.get("state") == "pre" and not ((g.get("rest") or {}).get(t) or {}).get("qb"):
                ids[t] = q["id"]
    return ids


def _kget(url):
    """Kalshi GET with patience for its rate limit (429)."""
    import time
    for i in range(5):
        try:
            time.sleep(0.4)
            return _get(url, tries=1)
        except Exception as ex:
            if "429" not in str(ex) or i == 4:
                raise
            time.sleep(2 + 2 * i)


def futures():
    """Kalshi futures, cents to buy (yes ask). Missing -> not shown."""
    out = {"sb": {}, "conf": {}, "div": {}}
    for kind, series in FUT_SERIES.items():
        for s in series:
            try:
                ev = _kget(f"{C.KALSHI_BASE}/events?series_ticker={s}&status=open&with_nested_markets=true&limit=20").get("events") or []
                for e in sorted(ev, key=lambda e: e.get("event_ticker", ""))[-1:]:
                    for m in e.get("markets") or []:
                        t = KALSHI_NAMES.get(m.get("yes_sub_title") or "")
                        a = m.get("yes_ask_dollars")
                        if t and a is not None and 0 < float(a) < 0.99:
                            out[kind][t] = round(float(a) * 100)
            except Exception as ex:
                soft_fail("playoff prices", ex)
    return out


# ---------------- simulation ----------------
def standings(games):
    W = np.zeros(32); L = np.zeros(32); T = np.zeros(32); PD = np.zeros(32)
    for g in games:
        if g["type"] != "REG" or g["res"] is None:
            continue
        h, a, r = IX[g["h"]], IX[g["a"]], g["res"]
        PD[h] += r; PD[a] -= r
        if r > 0: W[h] += 1; L[a] += 1
        elif r < 0: W[a] += 1; L[h] += 1
        else: T[h] += 1; T[a] += 1
    return W, L, T, PD


def simulate(games, p, hfa, sd, ns=SIMS, seed=7, seeds_fixed=None):
    rng = np.random.default_rng(seed)
    W, L, T, PD = standings(games)
    rem = [g for g in games if g["type"] == "REG" and g["res"] is None]
    hi = np.array([IX[g["h"]] for g in rem], int); ai = np.array([IX[g["a"]] for g in rem], int)
    neu = np.array([g["neutral"] for g in rem], bool)
    P = p[None, :] + RN * rng.standard_normal((ns, 32))
    ar = np.arange(ns)
    Ws = np.tile(W + 0.5 * T, (ns, 1)); PDs = np.tile(PD, (ns, 1))
    if len(rem):
        m = P[:, hi] - P[:, ai] + hfa * (~neu)[None, :] + sd * rng.standard_normal((ns, len(rem)))
        m += np.array([g.get("rest") or 0.0 for g in rem])      # resting healthy starters (engine/rest.py)
        for j, g in enumerate(rem):       # game in progress: its live projected final margin
            if g.get("live"):
                m[:, j] = g["live"][0] + g["live"][1] * rng.standard_normal(ns)
        hw = (m > 0).astype(float)
        np.add.at(Ws.T, hi, hw.T); np.add.at(Ws.T, ai, 1 - hw.T)
        np.add.at(PDs.T, hi, m.T); np.add.at(PDs.T, ai, -m.T)
    key = Ws + PDs * 1e-4 + rng.random((ns, 32)) * 1e-7   # tiebreak: point differential (approximate)
    divwin = np.zeros((ns, 8), int)
    for d in range(8):
        mm = np.where(DIVOF == d)[0]; divwin[:, d] = mm[np.argmax(key[:, mm], 1)]
    seeds = np.zeros((2, ns, 7), int)
    for c in range(2):
        if seeds_fixed and all(seeds_fixed.get(CN[c], {}).get(str(s)) in IX for s in range(1, 8)):
            seeds[c] = np.array([IX[seeds_fixed[CN[c]][str(s)]] for s in range(1, 8)])[None, :]
            continue
        dw = divwin[:, [d for d in range(8) if (d < 4) == (c == 0)]]
        o = np.argsort(-key[ar[:, None], dw], 1); seeds[c, :, :4] = dw[ar[:, None], o]
        k2 = key.copy(); k2[:, CONF != c] = -1e9; k2[ar[:, None], dw] = -1e9
        seeds[c, :, 4:] = np.argsort(-k2, 1)[:, :3]
    done = {}
    for g in games:
        if g["type"] != "REG" and g["res"] is not None and g["res"] != 0:
            w, l = (IX[g["h"]], IX[g["a"]]) if g["res"] > 0 else (IX[g["a"]], IX[g["h"]])
            done[(w, l)] = w; done[(l, w)] = w

    def play(h, a, neutral=False):
        mm = P[ar, h] - P[ar, a] + (0 if neutral else hfa) + sd * rng.standard_normal(len(h))
        win = np.where(mm > 0, h, a)
        for (x, y), w in done.items():
            win = np.where((h == x) & (a == y), w, win)
        return win
    po = np.zeros((ns, 32)); cg = np.zeros((ns, 32)); cc = np.zeros((ns, 32)); champs = []
    seedcnt = np.zeros((2, 7, 32))
    for c in range(2):
        s = seeds[c]
        for k in range(7):
            po[ar, s[:, k]] = 1; seedcnt[c, k] += np.bincount(s[:, k], minlength=32)
        w1 = play(s[:, 1], s[:, 6]); w2 = play(s[:, 2], s[:, 5]); w3 = play(s[:, 3], s[:, 4])
        alive = np.stack([s[:, 0], w1, w2, w3], 1)
        sn = np.argmax(s[:, None, :] == alive[:, :, None], 2)
        o = np.argsort(sn, 1); alive = alive[ar[:, None], o]
        d1 = play(alive[:, 0], alive[:, 3]); d2 = play(alive[:, 1], alive[:, 2])
        cg[ar, d1] = 1; cg[ar, d2] = 1
        s1 = np.argmax(s == d1[:, None], 1); s2 = np.argmax(s == d2[:, None], 1)
        ch = play(np.where(s1 < s2, d1, d2), np.where(s1 < s2, d2, d1)); cc[ar, ch] = 1; champs.append(ch)
    sbw = play(champs[0], champs[1], neutral=True)
    pdiv = np.zeros(32)
    for d in range(8):
        pdiv += np.bincount(divwin[:, d], minlength=32) / ns
    stakes = _stakes(rem, hw if len(rem) else None, po, divwin, ns)
    return dict(stakes=stakes, div=pdiv, po=po.mean(0), cg=cg.mean(0), conf=cc.mean(0), sb=np.bincount(sbw, minlength=32) / ns,
                wins=Ws.mean(0), seedcnt=seedcnt / ns, W=W, L=L, T=T)


def _stakes(rem, hw, po, divwin, ns):
    """Playoff stakes for the next week's unplayed games (Rick 2026-12-15): each team's playoff and division
    chance if it wins vs if it loses, from the same sims. Keyed by ESPN game id and by "AWAY@HOME"."""
    if hw is None or not len(rem):
        return {}
    wk = min(g["week"] for g in rem)
    isdiv = np.zeros((ns, 32))
    for d in range(8):
        isdiv[np.arange(ns), divwin[:, d]] = 1
    out = {}
    for j, g in enumerate(rem):
        if g["week"] != wk or g.get("live"):
            continue
        hwin = hw[:, j] > 0.5
        x = {}
        for t, won in ((g["h"], hwin), (g["a"], ~hwin)):
            i = IX[t]
            if won.sum() < 50 or (~won).sum() < 50:
                continue
            r1 = lambda a: round(float(a) * 100, 1)
            x[t] = {"poWin": r1(po[won, i].mean()), "poLose": r1(po[~won, i].mean()),
                    "divWin": r1(isdiv[won, i].mean()), "divLose": r1(isdiv[~won, i].mean())}
        if x:
            k = f'{g["a"]}@{g["h"]}'
            out[k] = x
            if g.get("eid"):
                out[g["eid"]] = x
    return out


def game_chance(p, hfa, sd, h, a, neutral=False):
    """Chance home team h beats a in one game (rating uncertainty included)."""
    mu = p[IX[h]] - p[IX[a]] + (0 if neutral else hfa)
    return 0.5 * (1 + math.erf(mu / math.sqrt(2 * (sd ** 2 + 2 * RN ** 2))))


def bracket(res, p, hfa, sd, games, seeds_fixed=None):
    """Most likely seeds (or the real ones), then the pick for every playoff game to the Super Bowl.
    Games already played use the real winner."""
    played = {}
    for g in games:
        if g["type"] != "REG" and g["res"] is not None and g["res"] != 0:
            played[frozenset((g["h"], g["a"]))] = g["h"] if g["res"] > 0 else g["a"]
    out = {"seeds": {}, "games": []}
    champs = []
    for c in range(2):
        if seeds_fixed and all(seeds_fixed.get(CN[c], {}).get(str(s)) in IX for s in range(1, 8)):
            sd_ = [seeds_fixed[CN[c]][str(s)] for s in range(1, 8)]; real = True
        else:
            real = False
            divw = [max([TEAMS[i] for i in np.where(DIVOF == d)[0]], key=lambda t: res["div"][IX[t]])
                    for d in range(8) if (d < 4) == (c == 0)]
            divw.sort(key=lambda t: -res["wins"][IX[t]])
            wc = sorted([t for t in TEAMS if CONF[IX[t]] == c and t not in divw], key=lambda t: -res["po"][IX[t]])[:3]
            wc.sort(key=lambda t: -res["wins"][IX[t]])
            sd_ = divw + wc
        out["seeds"][CN[c]] = {"teams": sd_, "real": real}
        seed = {t: i + 1 for i, t in enumerate(sd_)}

        def g(rnd, h, a):
            fin = played.get(frozenset((h, a)))
            ph = game_chance(p, hfa, sd, h, a)
            w = fin or (h if ph >= 0.5 else a)
            out["games"].append({"round": rnd, "conf": CN[c], "home": h, "away": a, "hs": seed[h], "as": seed[a],
                                 "pHome": round(ph * 100), "pick": w, "final": bool(fin)})
            return w
        w1 = g("WC", sd_[1], sd_[6]); w2 = g("WC", sd_[2], sd_[5]); w3 = g("WC", sd_[3], sd_[4])
        alive = sorted([sd_[0], w1, w2, w3], key=lambda t: seed[t])
        d1 = g("DIV", alive[0], alive[3]); d2 = g("DIV", alive[1], alive[2])
        hh, aa = sorted([d1, d2], key=lambda t: seed[t])
        champs.append(g("CON", hh, aa))
    a, h = champs[0], champs[1]
    fin = played.get(frozenset((h, a)))
    ph = game_chance(p, hfa, sd, h, a, neutral=True)
    out["games"].append({"round": "SB", "conf": "", "home": h, "away": a, "pHome": round(ph * 100),
                         "pick": fin or (h if ph >= 0.5 else a), "final": bool(fin)})
    out["champion"] = out["games"][-1]["pick"]
    out["odds"] = {"hfa": round(hfa, 2), "sd": round(math.sqrt(sd ** 2 + 2 * RN ** 2), 2)}   # so the app can score a matchup Rick picks himself
    return out


def schedule_strength(games, p):
    """Average Edge rating of opponents played and still to play (points vs an average team), ranks 1 = hardest,
    plus record against teams that now have a winning record."""
    W, L, T, _ = standings(games)
    winning = {TEAMS[i] for i in range(32) if W[i] > L[i]}
    past = {t: [] for t in TEAMS}; left = {t: [] for t in TEAMS}; vs = {t: [0, 0] for t in TEAMS}
    for g in games:
        if g["type"] != "REG":
            continue
        for t, o, s in ((g["h"], g["a"], 1), (g["a"], g["h"], -1)):
            (past if g["res"] is not None else left)[t].append(p[IX[o]])
            if g["res"] is not None and o in winning and g["res"] != 0:
                vs[t][0 if g["res"] * s > 0 else 1] += 1
    avg = lambda x: float(np.mean(x)) if x else None

    def rank(d):
        ok = sorted([t for t in d if d[t] is not None], key=lambda t: -d[t])
        return {t: i + 1 for i, t in enumerate(ok)}
    pa = {t: avg(past[t]) for t in TEAMS}; la = {t: avg(left[t]) for t in TEAMS}
    rp, rl = rank(pa), rank(la)
    return {t: {"past": None if pa[t] is None else round(pa[t], 1), "pastRank": rp.get(t),
                "left": None if la[t] is None else round(la[t], 1), "leftRank": rl.get(t), "nLeft": len(left[t]),
                "vsWinning": vs[t]} for t in TEAMS}


# ---------------- build + board ----------------
def espn_seeds(season):
    """Official playoff seeds from ESPN standings once the regular season is over (tiebreaks done right)."""
    try:
        d = _get(SRC.url("espn_standings").format(season=season))
    except Exception as ex:
        soft_fail("playoff seeds", ex); return None
    out = {}
    for ch in d.get("children") or []:
        cn = "AFC" if "American" in (ch.get("name") or "") or ch.get("abbreviation") == "AFC" else "NFC"
        for e in (ch.get("standings") or {}).get("entries") or []:
            t = C.espn_abbr((e.get("team") or {}).get("abbreviation") or "")
            sd = next((s.get("value") for s in e.get("stats") or [] if s.get("name") == "playoffSeed"), None)
            if t in IX and sd and 1 <= int(sd) <= 7:
                out.setdefault(cn, {})[str(int(sd))] = t
    return out if all(len(out.get(c, {})) == 7 for c in CN) else None


def build(season, board=None, with_futures=True):
    st = load_json(E.FILE, {}) or {}
    M = load_json(E.MODEL, {}) or {}
    if not st.get("teams") or st.get("season") != season or not M.get("margin"):
        return None
    games = season_games(season, board)
    reg = [g for g in games if g["type"] == "REG"]
    if not reg:
        return None
    p = power(st, M, qb_ids(board, games))
    if p is None:
        return None
    mb = (M.get("base") or M)["margin"]
    hfa, sd = float(mb["b0"]), float(mb.get("sd") or 13.0)
    reg_done = all(g["res"] is not None for g in reg)
    seeds_fixed = espn_seeds(season) if reg_done else None
    res = simulate(games, p, hfa, sd, seeds_fixed=seeds_fixed)
    played_wk = max([g["week"] for g in reg if g["res"] is not None] or [0])
    sos = schedule_strength(games, p)
    br = bracket(res, p, hfa, sd, games, seeds_fixed)
    old = load_json(FILE, {}) or {}
    if old.get("futures") and old.get("futuresAt") and _age_h(old["futuresAt"]) < 1:
        fut = old["futures"]          # prices at most an hour old: don't ask Kalshi again
    else:
        fut = futures() if with_futures else {"sb": {}, "conf": {}, "div": {}}
    r1 = lambda x: round(float(x) * 100, 1)
    teams = {}
    for t in TEAMS:
        i = IX[t]
        teams[t] = {"w": int(res["W"][i]), "l": int(res["L"][i]), "t": int(res["T"][i]), "rating": round(float(p[i]), 1),
                    "div": r1(res["div"][i]), "po": r1(res["po"][i]), "cg": r1(res["cg"][i]), "conf": r1(res["conf"][i]),
                    "sb": r1(res["sb"][i]), "wins": round(float(res["wins"][i]), 1), "sos": sos[t],
                    "price": {k: fut[k].get(t) for k in ("div", "conf", "sb") if fut[k].get(t) is not None}}
    divs = []
    for d, name in enumerate(DN):
        tl = sorted([TEAMS[i] for i in np.where(DIVOF == d)[0]], key=lambda t: -teams[t]["div"])
        divs.append({"name": name, "teams": tl, "pick": tl[0]})
    conf = {CN[c]: max([t for t in TEAMS if CONF[IX[t]] == c], key=lambda t: teams[t]["conf"]) for c in range(2)}
    sbp = max(TEAMS, key=lambda t: teams[t]["sb"])
    out = {"at": iso(), "season": season, "playedWeek": played_wk, "liveGames": sum(1 for g in reg if g.get("live")), "sims": SIMS, "regDone": reg_done,
           "teams": teams, "stakes": res.get("stakes") or {}, "divisions": divs, "confPick": conf, "sbPick": sbp, "bracket": br,
           "futures": fut, "futuresAt": (old.get("futuresAt") if fut is old.get("futures") else iso()) if any(fut.values()) else None,
           "finals": [g.get("id") for g in (board or {}).get("games") or [] if g.get("state") == "post"], "tested": TESTED, "testedNote": TESTED_NOTE}
    out["history"] = log_picks(out)
    save_json(FILE, out)
    return out


def _age_h(s):
    from datetime import datetime, timezone
    try:
        return (datetime.now(timezone.utc) - datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).total_seconds() / 3600
    except Exception:
        return 99


def log_picks(out):
    """Save the picks once per played week; score them when the season's results are in."""
    L = load_json(LOG, {}) or {}
    s = L.setdefault(str(out["season"]), {})
    wk = str(out["playedWeek"]) if not out["regDone"] else "playoffs"
    if wk not in s:
        s[wk] = {"at": out["at"], "div": {d["name"]: d["pick"] for d in out["divisions"]}, "conf": out["confPick"],
                 "sb": out["sbPick"], "sbChance": out["teams"][out["sbPick"]]["sb"]}
    br = out["bracket"]
    # actual results once known: division winners = real seeds 1-4, conference + SB from final playoff games
    if br["seeds"]["AFC"]["real"] and br["seeds"]["NFC"]["real"]:
        real_div = {}
        for c in CN:
            for t in br["seeds"][c]["teams"][:4]:
                real_div[DN[DIVOF[IX[t]]]] = t
        s["_actual"] = s.get("_actual", {}); s["_actual"]["div"] = real_div
    fin = {g["round"] + g["conf"]: g["pick"] for g in br["games"] if g["final"] and g["round"] in ("CON", "SB")}
    if fin:
        s["_actual"] = s.get("_actual", {}); s["_actual"]["conf"] = {c: fin.get("CON" + c) for c in CN if fin.get("CON" + c)}
        if fin.get("SB"):
            s["_actual"]["sb"] = fin["SB"]
    save_json(LOG, L)
    act = s.get("_actual") or {}
    hist = []
    for wk_, x in s.items():
        if wk_.startswith("_"):
            continue
        h = {"week": wk_, "sb": x["sb"], "sbChance": x.get("sbChance"), "conf": x["conf"]}
        if act.get("div"):
            h["divRight"] = sum(1 for k, v in x["div"].items() if act["div"].get(k) == v)
        if act.get("sb"):
            h["sbRight"] = x["sb"] == act["sb"]
        hist.append(h)
    return sorted(hist, key=lambda h: (h["week"] == "playoffs", int(h["week"]) if h["week"].isdigit() else 99))


def for_board(board):
    st = load_json(FILE, {}) or {}
    if st.get("season") == board.get("season"):
        board["playoffs"] = st
