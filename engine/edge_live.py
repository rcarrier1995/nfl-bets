"""The Edge, live during games (Rick 2026-12-15: "show win % changes live during the games and update all pieces").

Still NO odds (Rick 2026-12-10): the live Edge starts from the Edge's own pregame margin and total, then adds what
the game itself shows: score, time left, who has the ball, field position, timeouts, and starters confirmed out
in this game (same injury points the Predictions tab uses). Nothing from a sportsbook or Kalshi goes in.

Pieces per live game (g["edge"]["live"]):
  - live win % for each team, pick, chance and letter grade (same A+/A/B/C scale as everywhere)
  - projected final score (margin + total)
  - spread pick vs the pregame line with a live chance (calibrated); over/under side vs the pregame line (no chance:
    the live over/under chance ran too high this season in the backtest, so only the side is shown)
The pregame pick stays frozen for the Edge record (engine/edgetrack.py); live numbers never touch it.

Model file state/edge_live.json is made by `python -m engine.edge_live <nflverse dir>` (walk-forward backtest:
each season learned only from earlier seasons). Nothing goes live on new weights without Rick's OK.
"""
import json, math, os, sys
from . import config as C
from .fetch import soft_fail, load_json, save_json, iso

FILE = os.path.join(C.STATE, "edge_live.json")
GR = ((85, "A+"), (75, "A"), (60, "B"), (0, "C"))

_m = None


def _model():
    global _m
    if _m is None:
        _m = load_json(FILE, {}) or {}
    return _m


def _grade(p):
    return next(g for cut, g in GR if 100 * p >= cut)


def _Phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def _X(l0, sd, secs, pos, yl100, to_d):
    """Same features as our own live win model (engine/profiles.py), with the Edge's pregame chance as the start."""
    m = secs / 60.0
    frac = m / 60.0
    rt = 1.0 / math.sqrt(m + 1.0)
    fp = (50.0 - yl100) / 50.0
    return [1.0, l0 * frac, sd * rt, sd, pos * (0.6 + fp) * rt, to_d * rt * (1 - frac), frac]


def live(g, e, msd, tsd=None):
    """Live Edge for one game in progress. e: the game's pregame Edge (margin, total, bets); msd: the Edge model's
    margin sd. None when the model or the live situation is missing (never guessed)."""
    M = _model()
    s = g.get("liveSit") or {}
    sc = g.get("score") or {}
    if not M.get("wp") or e.get("margin") is None or s.get("secs") is None or sc.get("home") is None or sc.get("away") is None:
        return None
    home, away = g["home"], g["away"]
    secs = max(float(s["secs"]), 0.0)
    frac = secs / 3600.0
    # starters confirmed out in this game: their injury points move the pregame margin for the time that's left
    imp = s.get("imp") or {}
    pm = float(e["margin"]) + float(imp.get(home) or 0) - float(imp.get(away) or 0)
    p0 = min(max(_Phi(pm / msd), 0.01), 0.99)
    lead = sc["home"] - sc["away"]
    hb = s.get("homeBall")
    pos = 0 if hb is None else (1 if hb else -1)
    yl = 50.0 if s.get("yl") is None else float(s["yl"])
    x = _X(math.log(p0 / (1 - p0)), lead, secs, pos, yl, float(s.get("tod") or 0))
    z = sum(w * v for w, v in zip(M["wp"], x))
    ph = 1 / (1 + math.exp(-max(min(z, 30), -30)))
    if secs <= 0 and lead != 0:
        ph = 1.0 if lead > 0 else 0.0
    pick, pc = (home, ph) if ph >= .5 else (away, 1 - ph)
    # projected final score: current score + what the Edge expects in the time left (+ the drive in progress)
    pj = M["proj"]
    ball = pos * (0.6 + (50.0 - yl) / 50.0)
    fpp = (0.6 + (50.0 - yl) / 50.0) if hb is not None else 0.0
    mg = lead + pj["m"][0] * pm * frac + pj["m"][1] * ball + pj["m"][2] * frac
    cur = sc["home"] + sc["away"]
    tot = cur if e.get("total") is None else cur + pj["t"][0] * float(e["total"]) * frac + pj["t"][1] * fpp + pj["t"][2] * frac
    tot = max(tot, cur)
    sdm = max(pj["sdm"][0] * math.sqrt(frac) + pj["sdm"][1], 1.0)
    hs = round((tot + mg) / 2); as_ = round((tot - mg) / 2)
    hs, as_ = max(hs, sc["home"]), max(as_, sc["away"])
    out = {"at": iso(), "homeWin": round(100 * ph, 1), "score": {home: round(100 * ph), away: 100 - round(100 * ph)},
           "pick": pick, "chance": round(100 * pc, 1), "grade": _grade(pc), "margin": round(mg, 1), "total": round(tot, 1),
           "final": {home: hs, away: as_}, "sdm": round(sdm, 2), "bets": []}
    pre = e.get("score") or {}
    if pre.get(home) is not None:
        out["move"] = {home: out["score"][home] - pre[home], away: out["score"][away] - pre.get(away, 100 - pre[home])}
    for b in e.get("bets") or []:
        if b.get("type") == "Spread" and b.get("line") is not None:
            ln = float(b["line"])          # the pregame pick's line (e.g. +3 = picked team gets 3)
            sh = ln if b["pick"] == home else -ln   # home team's line
            p = _Phi((mg + sh) / sdm)
            ca = (M.get("calib") or {}).get("cover")
            if ca:
                q = min(max(p, .001), .999); p = 1 / (1 + math.exp(-(ca[0] + ca[1] * math.log(q / (1 - q)))))
            t, c = (home, p) if p >= .5 else (away, 1 - p)
            out["bets"].append({"type": "Spread", "pick": t, "line": round(sh if t == home else -sh, 1),
                                "chance": round(100 * c, 1), "grade": _grade(c), "pregamePick": b["pick"],
                                "covering": (lead + sh) > 0 if t == home else (lead + sh) < 0})
        elif b.get("type") == "Over/under" and b.get("line") is not None:
            ln = float(b["line"])
            out["bets"].append({"type": "Over/under", "pick": "Over" if tot >= ln else "Under", "line": ln,
                                "edge": round(tot, 1), "pregamePick": b["pick"], "now": cur})
    return out


def for_board(board, key="edge", EM=None):
    """Adds g["edge"]["live"] to every game in progress (the pregame Edge stays as it is). key / EM: the Test tab's picks
    and weights (engine/lab.py)."""
    EM = EM or load_json(os.path.join(C.STATE, "edge_model.json"), {}) or {}
    msd = ((EM.get("margin") or {}).get("sd")) or 13.0
    n = 0
    for g in board.get("games") or []:
        e = g.get(key)
        if g.get("state") != "in" or not e:
            continue
        try:
            lv = live(g, e, msd)
        except Exception as ex:      # never break the board
            soft_fail(f"live Edge {g.get('short')}", ex)
            lv = None
        if lv:
            e["live"] = lv
            n += 1
    board.setdefault("edgeInfo", {})["live"] = (_model().get("backtest") or None)
    return n


# ------------------------------------------------------------------ fit + walk-forward backtest (research / refit)
def fit(D):
    import numpy as np
    import pandas as pd
    from scipy.stats import norm
    from sklearn.linear_model import LogisticRegression
    from . import edge_fit as F, edge as E, profiles as PF
    G, P0, sn, inj = F.load(D)
    R, _ = F.rows(G, P0, sn, inj)
    last = int(R.season.max())
    pm = np.full(len(R), np.nan); pt = pm.copy(); ms = pm.copy()
    for Y in range(2016, last + 1):      # pregame Edge, each season learned only from earlier seasons
        Mf = F.fit(R, Y - 1); te = (R.season == Y).values
        p = [E.predict(Mf, x) for x in R[te].to_dict('records')]
        pm[te] = [q[0] for q in p]; ms[te] = [q[1] for q in p]; pt[te] = [q[2] for q in p]
    R = R.assign(pm=pm, msd=ms, pt=pt)
    cols = ['game_id', 'season', 'qtr', 'game_seconds_remaining', 'posteam', 'home_team', 'yardline_100',
            'total_home_score', 'total_away_score', 'home_timeouts_remaining', 'away_timeouts_remaining', 'result', 'total']
    P = pd.concat([pd.read_csv(os.path.join(D, f'play_by_play_{y}.csv.gz'), usecols=cols, low_memory=False)
                   for y in range(2016, last + 1)])
    P = P.merge(R[['game_id', 'pm', 'msd', 'pt', 'tl', 'spread']], on='game_id', how='inner')
    P = P[P.result.notna() & (P.qtr <= 4) & (P.game_seconds_remaining > 0) & P.yardline_100.notna() & P.posteam.notna()
          & P.pm.notna()].copy()
    S = P.season.values
    secs = P.game_seconds_remaining.values.astype(float); frac = secs / 3600.
    p0 = norm.cdf(P.pm / P.msd).clip(.01, .99); l0 = np.log(p0 / (1 - p0))
    lead = (P.total_home_score - P.total_away_score).values; cur = (P.total_home_score + P.total_away_score).values
    pos = np.where(P.posteam == P.home_team, 1, -1); yl = P.yardline_100.values.astype(float)
    tod = (P.home_timeouts_remaining - P.away_timeouts_remaining).fillna(0).values
    X = PF._wp_X(l0, lead, secs, pos, yl, tod)
    res, tot = P.result.values, P.total.values
    y = (res > 0).astype(float); ok = res != 0
    fp = (50 - yl) / 50.
    Xm = np.column_stack([P.pm.values * frac, pos * (0.6 + fp), frac]); ym = res - lead
    Xt = np.column_stack([P.pt.values * frac, 0.6 + fp, frac]); yt = tot - cur
    ls = lambda A, b: np.linalg.lstsq(A, b, rcond=None)[0]
    z = lambda p: np.log(np.clip(p, .001, .999) / (1 - np.clip(p, .001, .999)))
    pw = np.full(len(P), np.nan); pc = pw.copy()
    first = 2018
    for Y in range(first, last + 1):
        tr = S < Y; te = S == Y
        i = np.where(tr & ok)[0][::3]
        w = PF._logit_fit(X[i], y[i]); pw[te] = 1 / (1 + np.exp(-(X[te] @ w)))
        wm = ls(Xm[tr], ym[tr]); r = ym[tr] - Xm[tr] @ wm
        am = ls(np.column_stack([np.sqrt(frac[tr]), np.ones(tr.sum())]), np.abs(r)) * math.sqrt(math.pi / 2)
        mg = lead[te] + Xm[te] @ wm; sdm = np.maximum(am[0] * np.sqrt(frac[te]) + am[1], 1.0)
        pc[te] = norm.cdf((mg - P.spread.values[te]) / sdm)
    # spread chance calibration, walk-forward
    cov = res - P.spread.values; q = np.full(len(P), np.nan)
    for Y in range(first + 1, last + 1):
        tr = (S < Y) & (S >= first) & (cov != 0) & ~np.isnan(pc); te = S == Y
        lr = LogisticRegression(C=1e4).fit(z(pc[tr])[::5, None], (cov[tr] > 0)[::5].astype(int))
        q[te] = lr.predict_proba(z(pc[te])[:, None])[:, 1]
    # weights for the app: everything through this season
    i = np.where(ok)[0][::3]
    w = PF._logit_fit(X[i], y[i])
    wm = ls(Xm, ym); wt = ls(Xt, yt)
    am = ls(np.column_stack([np.sqrt(frac), np.ones(len(P))]), np.abs(ym - Xm @ wm)) * math.sqrt(math.pi / 2)
    m2 = (S >= first) & (cov != 0) & ~np.isnan(pc)
    lr = LogisticRegression(C=1e4).fit(z(pc[m2])[::5, None], (cov[m2] > 0)[::5].astype(int))
    blocks = {"thisYear": S == last, "last2": (S == last - 1) | (S == last - 2), "older": (S >= first) & (S < last - 2)}
    bt = {"seasons": {"thisYear": str(last), "last2": f"{last - 2}-{str(last - 1)[2:]}", "older": f"{first}-{str(last - 3)[2:]}"}}
    pre = np.asarray(p0)
    for b, mk in blocks.items():
        m0 = mk & ok & ~np.isnan(pw)
        pk = np.maximum(pw, 1 - pw); right = (pw >= .5) == (res > 0)
        o = {"plays": int(m0.sum()), "games": int(P[m0].game_id.nunique()),
             "brier": round(float(((pw[m0] - y[m0]) ** 2).mean()), 4), "brierPregame": round(float(((pre[m0] - y[m0]) ** 2).mean()), 4),
             "grades": {}, "spreadGrades": {}}
        for lo, hi, gname in ((85, 101, "A+"), (75, 85, "A"), (60, 75, "B"), (0, 60, "C")):
            mm = m0 & (100 * pk >= lo) & (100 * pk < hi)
            o["grades"][gname] = {"said": round(float(100 * pk[mm].mean()), 1), "won": round(float(100 * right[mm].mean()), 1), "n": int(mm.sum())}
            qk = np.maximum(q, 1 - q); qr = (q >= .5) == (cov > 0); mq = mk & (cov != 0) & ~np.isnan(q) & (100 * qk >= lo) & (100 * qk < hi)
            if mq.sum():
                o["spreadGrades"][gname] = {"said": round(float(100 * qk[mq].mean()), 1), "won": round(float(100 * qr[mq].mean()), 1), "n": int(mq.sum())}
        bt[b] = o
    out = {"fitAt": iso(), "seasons": f"2016-{last}", "wp": [float(v) for v in w],
           "proj": {"m": [float(v) for v in wm], "t": [float(v) for v in wt], "sdm": [float(v) for v in am]},
           "calib": {"cover": [float(lr.intercept_[0]), float(lr.coef_[0][0])]}, "backtest": bt}
    save_json(FILE, out)
    return out


if __name__ == "__main__":
    print(json.dumps(fit(sys.argv[1] if len(sys.argv) > 1 else os.path.join(C.CACHE, "nflverse")), indent=1)[:3000])
