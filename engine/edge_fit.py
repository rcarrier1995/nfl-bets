"""Fit + backtest The Edge models (run by hand or weekly): python -m engine.edge_fit [data_dir]

data_dir holds nflverse games.csv, pbp_YYYY.parquet (or play_by_play_YYYY.csv.gz), inj_YYYY.csv, snaps_YYYY.csv.
2015-now, regular season + playoffs, no preseason. Betting odds are NEVER inputs: they are only used to grade bets.
Walk-forward: each test season learns only from earlier seasons (recent seasons weigh more, 0.8 per year back).
Writes state/edge_model.json: the weights fit on every season so far, plus the backtest Rick reads in the app
(this season first, then the last two, older seasons only as a variance check)."""
import os, re, sys
import numpy as np, pandas as pd
from . import config as C
from .fetch import save_json, iso
from . import edge as E

REC = 0.8
ALPHA = 10.0
BAR = 10.0   # value (% of stake) a bet must show before it can be a "Bet"


def norm(s):
    s = str(s).lower()
    for x in (' jr', ' sr', ' iii', ' ii', ' iv'):
        s = s.replace(x, '')
    return re.sub(r'[^a-z]', '', s)


def download(D):
    """Fetch the nflverse files this fit needs (weekly re-learn in GitHub Actions)."""
    from .fetch import _get
    os.makedirs(D, exist_ok=True)
    B = C.NFLVERSE
    last = int(pd.Timestamp.now().year if pd.Timestamp.now().month >= 8 else pd.Timestamp.now().year - 1)
    need = [("schedules/games.csv", "games.csv")]
    need += [(f"pbp/play_by_play_{y}.csv.gz", f"play_by_play_{y}.csv.gz") for y in range(2014, last + 1)]
    need += [(f"injuries/injuries_{y}.csv", f"inj_{y}.csv") for y in range(2015, last + 1)]
    need += [(f"snap_counts/snap_counts_{y}.csv", f"snaps_{y}.csv") for y in range(2015, last + 1)]
    for src, dst in need:
        p = os.path.join(D, dst)
        if os.path.exists(p) and not dst.endswith(f"{last}.csv") and not dst.endswith(f"{last}.csv.gz") and dst != "games.csv":
            continue
        with open(p, "wb") as fh:
            fh.write(_get(f"{B}/{src}", timeout=300, raw=True))


def load(D):
    G = pd.read_csv(os.path.join(D, 'games.csv'), low_memory=False)
    G = G[(G.season >= 2014) & (G.game_type != 'PRE')]
    cols = ['game_id', 'season_type', 'posteam', 'defteam', 'epa', 'success', 'pass', 'rush', 'wp',
            'game_seconds_remaining', 'qb_epa', 'passer_player_id', 'qb_dropback', 'interception', 'fumble_lost',
            'touchdown', 'td_team']
    Ps = []
    for y in range(2014, int(G.season.max()) + 1):
        pq, cz = os.path.join(D, f'pbp_{y}.parquet'), os.path.join(D, f'play_by_play_{y}.csv.gz')
        Ps.append(pd.read_parquet(pq, columns=cols) if os.path.exists(pq) else pd.read_csv(cz, usecols=cols, low_memory=False))
    P = pd.concat(Ps)
    sn = pd.concat([pd.read_csv(os.path.join(D, f'snaps_{y}.csv')) for y in range(2015, int(G.season.max()) + 1)])
    inj = pd.concat([pd.read_csv(os.path.join(D, f'inj_{y}.csv')) for y in range(2015, int(G.season.max()) + 1)])
    return G, P, sn, inj


def rows(G, P, sn, inj):
    gd = G.set_index('game_id').gameday
    T = E.team_games(G, P)
    td = E.ToDate(T)
    before, _, q0 = E.qb_values(P, gd)
    db = P[(P.qb_dropback == 1) & P.season_type.isin(['REG', 'POST'])].copy()
    db['posteam'] = db.posteam.map(E.TM)
    starter = db.groupby(['game_id', 'posteam', 'passer_player_id']).size().rename('n').reset_index() \
        .sort_values('n').groupby(['game_id', 'posteam']).tail(1).set_index(['game_id', 'posteam']).passer_player_id
    sn = sn[sn.game_type != 'PRE'].copy(); sn['team'] = sn.team.map(E.TM); sn['key'] = sn.player.map(norm)
    sn['pct'] = sn[['offense_pct', 'defense_pct']].max(axis=1)
    inj = inj[inj.report_status.isin(['Out', 'Doubtful'])].copy(); inj['team'] = inj.team.map(E.TM); inj['key'] = inj.full_name.map(norm)
    outs = inj.groupby(['season', 'week', 'team']).key.apply(set).to_dict()
    starters = {}
    for (ss, tm), x in sn.groupby(['season', 'team']):
        cnt, pos = {}, {}
        for wk in sorted(x.week.unique()) + [99]:
            starters[(ss, tm, wk)] = {k: pos[k] for k, c in cnt.items() if c >= 2}
            if wk == 99:
                break
            for r in x[(x.week == wk) & (x.pct >= 0.7)].itertuples():
                cnt[r.key] = cnt.get(r.key, 0) + 1; pos[r.key] = r.position
    out = []
    for r in G[(G.season >= 2015) & G.result.notna()].sort_values('gameday').itertuples():
        h, a = E.TM(r.home_team), E.TM(r.away_team)
        x = dict(neutral=r.location == 'Neutral', dome=r.roof in ('dome', 'closed'),
                 wind=None if pd.isna(r.wind) else r.wind, temp=None if pd.isna(r.temp) else r.temp,
                 post=r.game_type != 'REG', season=r.season)
        for s, t in (('h', h), ('a', a)):
            pid = starter.get((r.game_id, t))
            x[f'qb_{s}'] = before.get((r.game_id, pid), q0) if pid is not None else q0
            stt = starters.get((r.season, t, r.week), {}); o_ = outs.get((r.season, r.week, t), set())
            x[f'qbout_{s}'] = int(any(stt.get(k) == 'QB' for k in o_))
            x[f'wr_{s}'] = sum(1 for k in o_ if stt.get(k) == 'WR')
            x[f'cb_{s}'] = sum(1 for k in o_ if stt.get(k) in ('CB', 'DB'))
            x[f'te_{s}'] = sum(1 for k in o_ if stt.get(k) == 'TE')
            x[f'so_{s}'] = sum(1 for k in o_ if k in stt)
        f = E.factors(td.at(h, r.season, r.gameday), td.at(a, r.season, r.gameday), x)
        out.append(dict(game_id=r.game_id, season=r.season, week=r.week, espn=r.espn, hteam=h, ateam=a, gameday=r.gameday,
                        hs=r.home_score, as_=r.away_score, result=r.result, total=r.total, spread=r.spread_line,
                        hso=r.home_spread_odds, aso=r.away_spread_odds, tl=r.total_line, oo=r.over_odds, uo=r.under_odds,
                        hml=r.home_moneyline, aml=r.away_moneyline, **f))
    return pd.DataFrame(out), td


def ridge(X, y, w):
    """Weighted ridge on standardized columns -> raw-unit weights, intercept, residual sd."""
    mu = np.average(X, axis=0, weights=w); sd = X.std(0); sd[sd == 0] = 1
    Z = (X - mu) / sd; ym = np.average(y, weights=w)
    A = Z.T @ (Z * w[:, None]) + ALPHA * np.eye(Z.shape[1])
    beta = np.linalg.solve(A, Z.T @ (w * (y - ym)))
    wr = beta / sd; b0 = ym - (mu * wr).sum()
    res = y - (X @ wr + b0)
    return wr, b0, float(np.sqrt(np.average(res ** 2, weights=w)))


def fit(R, upto):
    tr = (R.season <= upto).values
    w = REC ** (upto - R.season.values[tr]).astype(float)
    Xm = R.loc[tr, E.MARGIN_F].values.astype(float); Xt = R.loc[tr, E.TOTAL_F].values.astype(float)
    wm, bm, sm = ridge(Xm, R.result.values[tr].astype(float), w)
    wt, bt, stt = ridge(Xt, R.total.values[tr].astype(float), w)
    return {"margin": {"w": dict(zip(E.MARGIN_F, map(float, wm))), "b0": float(bm), "sd": sm},
            "total": {"w": dict(zip(E.TOTAL_F, map(float, wt))), "b0": float(bt), "sd": stt}}


def dec(ml):
    return np.where(ml > 0, ml / 100, 100 / -ml)


def backtest(R, first=2018):
    last = int(R.season.max())
    pm = np.full(len(R), np.nan); pt = pm.copy(); ms = pm.copy(); ts = pm.copy()
    for Y in range(first, last + 1):
        M = fit(R, Y - 1); te = (R.season == Y).values
        f = R[te].to_dict('records')
        p = [E.predict(M, x) for x in f]
        pm[te] = [q[0] for q in p]; ms[te] = [q[1] for q in p]; pt[te] = [q[2] for q in p]; ts[te] = [q[3] for q in p]
    B = R.assign(pm=pm, msd=ms, pt=pt, tsd=ts)
    B = B[(B.season >= first) & B.pm.notna() & B.hml.notna() & B.aml.notna() & B.hso.notna() & B.tl.notna() & B.oo.notna()].copy()
    from scipy.stats import norm as N  # research-time only
    ph = N.cdf(B.pm / B.msd); pc = N.cdf((B.pm - B.spread) / B.msd); po = N.cdf((B.pt - B.tl) / B.tsd)
    res, sp, tot, tl = B.result.values, B.spread.values, B.total.values, B.tl.values
    bets = {
        "Win/loss": [(ph, dec(B.hml.values), res > 0, res == 0), (1 - ph, dec(B.aml.values), res < 0, res == 0)],
        "Spread": [(pc, dec(B.hso.values), res > sp, res == sp), (1 - pc, dec(B.aso.values), res < sp, res == sp)],
        "Over/under": [(po, dec(B.oo.values), tot > tl, tot == tl), (1 - po, dec(B.uo.values), tot < tl, tot == tl)]}
    blocks = {"thisYear": B.season.values == last, "last2": np.isin(B.season.values, [last - 2, last - 1]),
              "older": B.season.values < last - 2}
    out = {"seasons": {"thisYear": str(last), "last2": f"{last - 2}-{str(last - 1)[2:]}", "older": f"{first}-{str(last - 3)[2:]}"}}
    for k, ((p1, d1, w1, u1), (p2, d2, w2, u2)) in bets.items():
        ev1, ev2 = p1 * d1 - (1 - p1), p2 * d2 - (1 - p2)
        pnl1 = np.where(u1, 0, np.where(w1, d1, -1.0)); pnl2 = np.where(u2, 0, np.where(w2, d2, -1.0))
        side = (p1 >= p2)
        every = np.where(side, pnl1, pnl2)                    # the Edge side every game
        pick_ev = np.where(side, ev1, ev2); pick_pnl = every        # the Edge side, same as the app shows
        o = {}
        for b, m in blocks.items():
            sel = m & (pick_ev * 100 >= BAR)
            o[b] = {"games": int(m.sum()), "won": round(float((every[m] > 0).mean() * 100), 1),
                    "brier": round(float(((p1[m] - w1[m]) ** 2)[~u1[m]].mean()), 4),
                    "roi": round(float(every[m].mean() * 100), 1),
                    "barBets": int(sel.sum()), "barRoi": round(float(pick_pnl[sel].mean() * 100), 1) if sel.sum() else None}
        o["barOk"] = all((o[b]["barRoi"] or -1) > 0 and o[b]["barBets"] >= 20 for b in ("thisYear", "last2"))
        out[k] = o
    # calibration: how often the Edge side really won at each stated chance (walk-forward, pushes left out).
    # The app shows calibrated chances so a "68%" means 68% happened in testing.
    from sklearn.linear_model import LogisticRegression
    out["calib"] = {}
    for k, ((p1, d1, w1, u1), _) in bets.items():
        m = ~u1; z = np.log(np.clip(p1[m], .01, .99) / (1 - np.clip(p1[m], .01, .99)))
        lr = LogisticRegression(C=1e4).fit(z[:, None], w1[m].astype(int))
        out["calib"][k] = {"a": round(float(lr.intercept_[0]), 4), "b": round(float(lr.coef_[0][0]), 4)}
    # the Lean: one of the 3 per game (Edge side of each type), chosen by a rule. Rules compared here; the app
    # uses LEAN_RULE. value = expected profit per $1; gap = Edge chance minus the chance the odds need.
    sides = []
    for k, ((p1, d1, w1, u1), (p2, d2, w2, u2)) in bets.items():
        one = p1 >= p2
        p = np.where(one, p1, p2); d = np.where(one, d1, d2)
        pnl = np.where(one, np.where(u1, 0, np.where(w1, d1, -1.0)), np.where(u2, 0, np.where(w2, d2, -1.0)))
        sides.append((k, p, d, pnl))
    rules = {"value": lambda p, d: p * d - (1 - p), "gap": lambda p, d: p - 1 / (1 + d), "chance": lambda p, d: p,
             "winloss": None}
    out["lean"] = {}
    for rn, fn in rules.items():
        sc = np.vstack([fn(p, d) if fn else np.full(len(p), 1.0 if k == "Win/loss" else 0.0) for k, p, d, _ in sides])
        pn = np.vstack([x[3] for x in sides])
        i = sc.argmax(0); pick = pn[i, np.arange(len(i))]
        o = {}
        for b, m in blocks.items():
            o[b] = {"games": int(m.sum()), "won": round(float((pick[m] > 0).mean() * 100), 1), "roi": round(float(pick[m].mean() * 100), 1),
                    "mix": {k: int((i[m] == j).sum()) for j, (k, *_) in enumerate(sides)}}
        out["lean"][rn] = o
    # Rick's priority: this season first, the last two second -> score = this season ROI + half of last-two ROI
    # win/loss pick when the Edge agrees / disagrees with the price favorite (Rick 2026-12-03: help pick the best bet)
    imp = lambda ml: np.where(ml > 0, 100 / (ml + 100), -ml / (-ml + 100))
    mh = imp(B.hml.values) / (imp(B.hml.values) + imp(B.aml.values))
    ag = (mh >= .5) == (ph >= .5)
    wl = np.where(ph >= .5, np.where(res == 0, 0, np.where(res > 0, dec(B.hml.values), -1.0)),
                  np.where(res == 0, 0, np.where(res < 0, dec(B.aml.values), -1.0)))
    out["agree"] = {}
    for nm, mm in (("agree", ag), ("disagree", ~ag)):
        out["agree"][nm] = {b: {"games": int((m & mm).sum()), "won": round(float((wl[m & mm] > 0).mean() * 100), 1),
                                "roi": round(float(wl[m & mm].mean() * 100), 1)} for b, m in blocks.items()}
    out["leanRule"] = max(out["lean"], key=lambda r: out["lean"][r]["thisYear"]["roi"] + 0.5 * out["lean"][r]["last2"]["roi"])
    return out


def seed_log(R, M):
    """Rebuild this season's finished games for the Edge tracker (what the Edge would have said before
    each game, weights learned from earlier seasons only), marked rebuilt. Live-logged games are kept."""
    from . import edgetrack as ET
    from .fetch import load_json
    last = int(R.season.max())
    Mp = {**fit(R, last - 1), "backtest": M.get("backtest"), "bar": M.get("bar")}
    st = load_json(ET.FILE, {}) or {}
    gl = st.setdefault("games", {})
    n = 0
    for r in R[(R.season == last) & R.espn.notna()].to_dict('records'):
        gid = str(int(r["espn"]))
        if gid in gl:
            continue
        g = {"home": r["hteam"], "away": r["ateam"], "spreadHome": None if pd.isna(r["spread"]) else -float(r["spread"]),
             "total": None if pd.isna(r["tl"]) else float(r["tl"]),
             "teams": {"home": {"sbOdds": None if pd.isna(r["hml"]) else float(r["hml"])},
                       "away": {"sbOdds": None if pd.isna(r["aml"]) else float(r["aml"])}}}
        e = E.game_edge(g, {}, Mp, last, f=r)
        gl[gid] = {"season": last, "week": int(r["week"]), "short": f'{r["ateam"]} @ {r["hteam"]}', "home": r["hteam"], "away": r["ateam"],
                   "kickoff": str(r["gameday"]), "rebuilt": True, "score": e["score"], "margin": e["margin"], "total": e["total"],
                   "lean": e.get("lean"), "agree": e.get("agree"),
                   "bets": [{k: b.get(k) for k in ("type", "pick", "line", "chance", "call", "odds")} for b in e["bets"]]}
        n += 1
    save_json(ET.FILE, st)
    board = {"games": [{"id": str(int(r["espn"])), "state": "post", "detail": "Final", "score": {"home": r["hs"], "away": r["as_"]}}
                       for r in R[(R.season == last) & R.espn.notna()].to_dict('records')]}
    ET.grade(board)
    return n


def main(D, candidate=False):
    G, P, sn, inj = load(D)
    R, td = rows(G, P, sn, inj)
    last = int(R.season.max())
    M = fit(R, last)
    M.update({"fitAt": iso(), "seasons": f"2015-{last}", "games": int(len(R)), "bar": BAR,
              "LG": {k: float(v) for k, v in td.LG.items()}, "backtest": backtest(R)})
    if candidate:   # weekly re-learn: saved next to the live weights; Rick OKs before it replaces them
        from . import edgetrack as ET
        save_json(ET.CAND, M)
    else:
        save_json(E.MODEL, M)
        seed_log(R, M)
    return M


if __name__ == '__main__':
    import json
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    D = args[0] if args else os.path.join(C.CACHE, 'edgefit')
    if '--download' in sys.argv:
        download(D)
    print(json.dumps(main(D, candidate='--candidate' in sys.argv), indent=1)[:2000])
