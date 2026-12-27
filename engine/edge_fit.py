"""Fit + backtest The Edge models (run by hand or weekly): python -m engine.edge_fit [data_dir]

data_dir holds nflverse games.csv, pbp_YYYY.parquet (or play_by_play_YYYY.csv.gz), inj_YYYY.csv, snaps_YYYY.csv.
2015-now, regular season + playoffs, no preseason. Betting odds are NEVER used (Rick 2026-12-10): inputs and the
backtest use game results only; the spread / total lines are only what spread and over/under picks are graded against.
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
    need = [("schedules/games.csv", "games.csv"), ("players/players.csv", "players.csv"),
            ("nextgen_stats/ngs_passing.csv.gz", "ngs_passing.csv.gz")]
    need += [(f"pbp/play_by_play_{y}.csv.gz", f"play_by_play_{y}.csv.gz") for y in range(2014, last + 1)]
    need += [(f"injuries/injuries_{y}.csv", f"inj_{y}.csv") for y in range(2015, last + 1)]
    need += [(f"snap_counts/snap_counts_{y}.csv", f"snaps_{y}.csv") for y in range(2015, last + 1)]
    for src, dst in need:
        p = os.path.join(D, dst)
        if os.path.exists(p) and not dst.endswith(f"{last}.csv") and not dst.endswith(f"{last}.csv.gz") and dst not in ("games.csv", "players.csv", "ngs_passing.csv.gz"):
            continue
        with open(p, "wb") as fh:
            fh.write(_get(f"{B}/{src}", timeout=300, raw=True))


NGS_PA = None      # Next Gen Stats passing rows, set by load()


def load(D):
    G = pd.read_csv(os.path.join(D, 'games.csv'), low_memory=False)
    G = G[(G.season >= 2014) & (G.game_type != 'PRE')]
    cols = ['game_id', 'season_type', 'posteam', 'defteam', 'epa', 'success', 'pass', 'rush', 'wp',
            'game_seconds_remaining', 'qb_epa', 'passer_player_id', 'qb_dropback', 'interception', 'fumble_lost',
            'touchdown', 'td_team', 'sack', 'qb_hit', 'passing_yards', 'rushing_yards', 'receiving_yards',
            'rusher_player_id', 'receiver_player_id', 'rusher_player_name', 'receiver_player_name', 'td_player_id',
            'return_touchdown', 'yardline_100']
    Ps = []
    for y in range(2014, int(G.season.max()) + 1):
        pq, cz = os.path.join(D, f'pbp_{y}.parquet'), os.path.join(D, f'play_by_play_{y}.csv.gz')
        Ps.append(pd.read_parquet(pq, columns=cols) if os.path.exists(pq) else pd.read_csv(cz, usecols=cols, low_memory=False))
    P = pd.concat(Ps)
    sn = pd.concat([pd.read_csv(os.path.join(D, f'snaps_{y}.csv')) for y in range(2015, int(G.season.max()) + 1)])
    inj = pd.concat([pd.read_csv(os.path.join(D, f'inj_{y}.csv')) for y in range(2015, int(G.season.max()) + 1)])
    pl = pd.read_csv(os.path.join(D, 'players.csv'), low_memory=False, usecols=['gsis_id', 'pfr_id'])
    sn = sn.assign(gsis=sn.pfr_player_id.map(pl.dropna(subset=['pfr_id']).set_index('pfr_id').gsis_id))
    global NGS_PA
    ng = os.path.join(D, 'ngs_passing.csv.gz')
    NGS_PA = pd.read_csv(ng) if os.path.exists(ng) else None   # NFL Next Gen Stats (QB), optional
    return G, P, sn, inj


# Starters who did not play count as Out (the live Edge reads game-day inactives, engine/inactives.py).
# Research switch: EDGE_OUTS=report counts the injury report only (the old way).
OUTS_MODE = os.environ.get("EDGE_OUTS", "inactive")


GROUP = {'T': 'OL', 'G': 'OL', 'C': 'OL', 'OT': 'OL', 'OG': 'OL', 'DE': 'DL', 'DT': 'DL', 'NT': 'DL', 'OLB': 'LB', 'ILB': 'LB',
         'MLB': 'LB', 'DB': 'CB', 'FS': 'S', 'SS': 'S', 'HB': 'RB', 'FB': 'RB'}


def new_fill_ins(sn):
    """{(game_id, team): missing starters (70%+ of snaps in 2+ earlier games this season, not QB) whose stand-in - the
    non-starter at his position with the most snaps that day - had under NEW_SNAPS career snaps before the game}."""
    sn = sn[sn.game_type != 'PRE'].copy()
    sn['team'] = sn.team.map(E.TM)
    sn['pct'] = sn[['offense_pct', 'defense_pct']].max(axis=1)
    sn['n'] = sn[['offense_snaps', 'defense_snaps']].max(axis=1)
    sn['on'] = sn[['offense_pct', 'defense_pct', 'st_pct']].max(axis=1) > 0
    sn['grp'] = sn.position.map(lambda p: GROUP.get(p, p))
    career, heavy, out = {}, {}, {}
    for (ss, wk), x in sn.groupby(['season', 'week'], sort=True):
        for (gid, t), y in x.groupby(['game_id', 'team']):
            h = heavy.setdefault((ss, t), {})
            reg = {i: v[1] for i, v in h.items() if v[0] >= 2}
            on = y[y.on].sort_values('pct', ascending=False)
            here, used, c = set(on.pfr_player_id), set(), 0
            subs = [(r.pfr_player_id, r.grp) for r in on.itertuples() if r.pfr_player_id not in reg]
            for i, grp in reg.items():
                if i in here or grp == 'QB':
                    continue
                b = next((p for p, q in subs if q == grp and p not in used), None)
                used.add(b)
                c += int(b is None or career.get(b, 0) < E.NEW_SNAPS)
            out[(gid, t)] = c
        for r in x.itertuples():
            career[r.pfr_player_id] = career.get(r.pfr_player_id, 0) + r.n
            if r.pct >= .7:
                h = heavy[(r.season, r.team)]
                h[r.pfr_player_id] = (h.get(r.pfr_player_id, (0, 0))[0] + 1, r.grp)
    return out


def save_snap_base(sn, season):
    """Career snaps before this season, for players seen in the last 3 seasons -> state/snap_base.json (live Edge)."""
    x = sn[(sn.season < season) & (sn.game_type != 'PRE')]
    keep = set(x[x.season >= season - 3].pfr_player_id.dropna())
    x = x[x.pfr_player_id.isin(keep)]
    n = x.assign(n=x[['offense_snaps', 'defense_snaps']].max(axis=1)).groupby('pfr_player_id').n.sum()
    save_json(E.SNAP_FILE, {"before": int(season), "snaps": {k: int(v) for k, v in n.items()}}, compact=True)


def rows(G, P, sn, inj):
    gd = G.set_index('game_id').gameday
    T = E.team_games(G, P)
    td = E.ToDate(T)
    ex = E.Extra(T)
    pm = E.Playmakers(P)
    ngs = E.NGS(NGS_PA) if NGS_PA is not None else None
    eh, _ = E.elo(G)
    before, _, q0 = E.qb_values(P, gd)
    qbn, _ = E.qb_dropbacks(P, gd)
    qrec, _, _ = E.qb_records(G)
    newfill = new_fill_ins(sn)
    db = P[(P.qb_dropback == 1) & P.season_type.isin(['REG', 'POST'])].copy()
    db['posteam'] = db.posteam.map(E.TM)
    starter = db.groupby(['game_id', 'posteam', 'passer_player_id']).size().rename('n').reset_index() \
        .sort_values('n').groupby(['game_id', 'posteam']).tail(1).set_index(['game_id', 'posteam']).passer_player_id
    sn = sn[sn.game_type != 'PRE'].copy(); sn['team'] = sn.team.map(E.TM); sn['key'] = sn.player.map(norm)
    sn['pct'] = sn[['offense_pct', 'defense_pct']].max(axis=1)
    # who played (any snap) -> starters who did not play were inactive (Rick 2026-12-10: injuries + late scratches)
    played = sn[sn[['offense_pct', 'defense_pct', 'st_pct']].max(axis=1) > 0].groupby(['season', 'week', 'team']).key.apply(set).to_dict()
    inj = inj.copy(); inj['team'] = inj.team.map(E.TM); inj['key'] = inj.full_name.map(norm)
    inj = inj[inj.report_status.isin(['Out', 'Doubtful'])]
    outs = inj.groupby(['season', 'week', 'team']).key.apply(set).to_dict()
    outg = inj.groupby(['season', 'week', 'team']).gsis_id.apply(set).to_dict()
    # missing playmakers: Out/Doubtful + anyone with a 30%+ snap game for the team earlier this season who didn't play
    playedg = sn[sn[['offense_pct', 'defense_pct', 'st_pct']].max(axis=1) > 0].groupby(['season', 'week', 'team']).gsis.apply(set).to_dict() \
        if 'gsis' in sn else {}
    reg = {}
    if 'gsis' in sn:
        for (ss, tm), x in sn.groupby(['season', 'team']):
            seen = set()
            for wk in sorted(x.week.unique()):
                reg[(ss, tm, wk)] = set(seen)
                seen |= set(x[(x.week == wk) & (x[['offense_pct', 'defense_pct']].max(axis=1) >= .3)].gsis.dropna())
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
                 post=r.game_type != 'REG', season=r.season, thu=int(r.weekday == 'Thursday'),
                 rmr=ex.rematch(h, a, r.season, r.gameday), elo=eh.get(r.game_id))
        for s, t in (('h', h), ('a', a)):
            e = ex.at(t, r.season, r.gameday)
            x[f'pdef_{s}'], x[f'luck_{s}'], x[f'hot_{s}'] = e['pdef'], e['luck'], e['hot']
        for s, t in (('h', h), ('a', a)):
            pid = starter.get((r.game_id, t))
            x[f'qb_{s}'] = before.get((r.game_id, pid), q0) if pid is not None else q0
            x[f'qbn_{s}'] = qbn.get((r.game_id, pid)) if pid is not None else None
            x[f'rec_{s}'] = qrec.get((r.game_id, getattr(r, 'home_qb_id' if s == 'h' else 'away_qb_id')))
            x[f'nf_{s}'] = newfill.get((r.game_id, t), 0)
            x[f'ngs_{s}'] = (ngs.at(pid, r.season, r.week) if pid is not None else ngs.mu) if ngs is not None else None
            stt = starters.get((r.season, t, r.week), {}); o_ = outs.get((r.season, r.week, t), set())
            pl = played.get((r.season, r.week, t))
            gone = {k for k in stt if pl is not None and k not in pl}          # starters who were inactive
            if OUTS_MODE == "inactive":
                o_ = o_ | gone
            miss = set(outg.get((r.season, r.week, t), set()))
            pg = playedg.get((r.season, r.week, t))
            if OUTS_MODE == "inactive" and pg is not None:
                miss |= {k for k in reg.get((r.season, t, r.week), set()) if k not in pg}
            x[f'mt_{s}'] = max([pm.val(k, r.season, r.game_id) for k in miss if isinstance(k, str)] or [0.0])
            x[f'qbout_{s}'] = int(any(stt.get(k) == 'QB' for k in o_))
            x[f'wr_{s}'] = sum(1 for k in o_ if stt.get(k) == 'WR')
            x[f'cb_{s}'] = sum(1 for k in o_ if stt.get(k) in ('CB', 'DB'))
            x[f'te_{s}'] = sum(1 for k in o_ if stt.get(k) == 'TE')
            x[f'so_{s}'] = sum(1 for k in o_ if k in stt)
            x[f'dl_{s}'] = sum(1 for k in o_ if stt.get(k) in E.DEF_POS)
        f = E.factors(td.at(h, r.season, r.gameday), td.at(a, r.season, r.gameday), x)
        # spread / total lines kept only as what spread and over/under picks are graded against (never inputs)
        out.append(dict(game_id=r.game_id, season=r.season, week=r.week, espn=r.espn, hteam=h, ateam=a, gameday=r.gameday,
                        hs=r.home_score, as_=r.away_score, result=r.result, total=r.total, spread=r.spread_line,
                        tl=r.total_line, **f))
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


def fit(R, upto, mf=None, tf=None):
    mf, tf = mf or E.MARGIN_F, tf or E.TOTAL_F
    tr = (R.season <= upto).values
    w = REC ** (upto - R.season.values[tr]).astype(float)
    Xm = R.loc[tr, mf].values.astype(float); Xt = R.loc[tr, tf].values.astype(float)
    wm, bm, sm = ridge(Xm, R.result.values[tr].astype(float), w)
    wt, bt, stt = ridge(Xt, R.total.values[tr].astype(float), w)
    return {"margin": {"w": dict(zip(mf, map(float, wm))), "b0": float(bm), "sd": sm},
            "total": {"w": dict(zip(tf, map(float, wt))), "b0": float(bt), "sd": stt}}


def backtest(R, first=2018):
    """Walk-forward, game results only (no odds): how often the Edge pick won, how close its chances were (Brier),
    each letter grade, and spread / over-under picks graded against the line."""
    last = int(R.season.max())
    pm = np.full(len(R), np.nan); pt = pm.copy(); ms = pm.copy(); ts = pm.copy()
    for Y in range(first, last + 1):
        M = fit(R, Y - 1); te = (R.season == Y).values
        p = [E.predict(M, x) for x in R[te].to_dict('records')]
        pm[te] = [q[0] for q in p]; ms[te] = [q[1] for q in p]; pt[te] = [q[2] for q in p]; ts[te] = [q[3] for q in p]
    B = R.assign(pm=pm, msd=ms, pt=pt, tsd=ts)
    B = B[(B.season >= first) & B.pm.notna()].copy()
    from scipy.stats import norm as N  # research-time only
    from sklearn.linear_model import LogisticRegression
    res, tot = B.result.values, B.total.values
    ph = N.cdf(B.pm / B.msd)
    sp, tl = B.spread.values, B.tl.values          # nflverse spread_line: home favored by this many
    pc = N.cdf((B.pm - sp) / B.msd); po = N.cdf((B.pt - tl) / B.tsd)
    z = lambda p: np.log(np.clip(p, .01, .99) / (1 - np.clip(p, .01, .99)))
    calib = {}
    for k, p, won, ok in (("Win/loss", ph, res > 0, res != 0), ("Spread", pc, res > sp, (res != sp) & ~np.isnan(sp)),
                          ("Over/under", po, tot > tl, (tot != tl) & ~np.isnan(tl))):
        lr = LogisticRegression(C=1e4).fit(z(p[ok])[:, None], won[ok].astype(int))
        calib[k] = {"a": round(float(lr.intercept_[0]), 4), "b": round(float(lr.coef_[0][0]), 4)}
    cw = 1 / (1 + np.exp(-(calib["Win/loss"]["a"] + calib["Win/loss"]["b"] * z(ph))))
    pk = np.maximum(cw, 1 - cw); right = (cw >= .5) == (res > 0)
    blocks = {"thisYear": B.season.values == last, "last2": np.isin(B.season.values, [last - 2, last - 1]),
              "older": B.season.values < last - 2}
    out = {"seasons": {"thisYear": str(last), "last2": f"{last - 2}-{str(last - 1)[2:]}", "older": f"{first}-{str(last - 3)[2:]}"},
           "calib": calib}
    for b, m in blocks.items():
        m0 = m & (res != 0)
        o = {"games": int(m0.sum()), "won": round(float(right[m0].mean() * 100), 1),
             "brier": round(float(((ph[m0] - (res[m0] > 0)) ** 2).mean()), 4), "grades": {}}
        for cut, hi, gname in ((85, 101, "A+"), (75, 85, "A"), (60, 75, "B"), (0, 60, "C")):
            mm = m0 & (100 * pk >= cut) & (100 * pk < hi)
            if mm.sum():
                o["grades"][gname] = {"games": int(mm.sum()), "won": round(float(right[mm].mean() * 100), 1),
                                      "said": round(float(pk[mm].mean() * 100), 1)}
        for k, p, x in (("spread", pc, res - sp), ("ou", po, tot - tl)):
            mm = m & ~np.isnan(x) & (x != 0)
            o[k] = {"games": int(mm.sum()), "won": round(float(((p[mm] >= .5) == (x[mm] > 0)).mean() * 100), 1)}
        out[b] = o
    return out


def seed_log(R, M):
    """Rebuild this season's finished games for the Edge tracker (what the Edge would have said before each game,
    weights learned from earlier seasons only), graded from the final scores -> state/edge_seed.json.
    Games the app logged live (state/edge_log.json) always win over these."""
    from . import edgetrack as ET
    last = int(R.season.max())
    Mp = {**fit(R, last - 1), "backtest": M.get("backtest")}
    gl = {}
    for r in R[(R.season == last) & R.espn.notna() & R.result.notna()].to_dict('records'):
        gid = str(int(r["espn"]))
        g = {"home": r["hteam"], "away": r["ateam"], "spreadHome": None if pd.isna(r["spread"]) else -float(r["spread"]),
             "total": None if pd.isna(r["tl"]) else float(r["tl"])}
        e = E.game_edge(g, {}, Mp, last, f=r)
        row = {"season": last, "week": int(r["week"]), "short": f'{r["ateam"]} @ {r["hteam"]}', "home": r["hteam"], "away": r["ateam"],
               "kickoff": str(r["gameday"]), "rebuilt": True, "score": e["score"], "margin": e["margin"], "total": e["total"],
               "grade": e["grade"], "bets": [{k: b.get(k) for k in ("type", "pick", "line", "chance", "edge")} for b in e["bets"]]}
        row["result"] = ET.grade_row(row, float(r["hs"]), float(r["as_"]))
        gl[gid] = row
    save_json(ET.SEED, {"fitAt": M.get("fitAt"), "games": gl})
    return len(gl)


def main(D, candidate=False):
    G, P, sn, inj = load(D)
    R, td = rows(G, P, sn, inj)
    last = int(R.season.max())
    save_snap_base(sn, last)
    M = fit(R, last)
    # Playoffs mode keeps its team ratings on the original factors (Rick 2026-12-10: Edge tab changes only)
    M["base"] = fit(R, last, E.BASE_MARGIN_F, E.BASE_TOTAL_F)
    M.update({"fitAt": iso(), "seasons": f"2015-{last}", "games": int(len(R)),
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
