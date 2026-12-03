"""The Edge (Rick 2026-12-03): our own score from everything EXCEPT betting odds.

Per game it predicts the home margin (-> win chance) and the total points, then compares them with the
sportsbook spread / total and the moneyline to pick the best of the three bets (win/loss, spread, over/under).
Model weights come from state/edge_model.json (fit by engine.edge_fit on 2015-now, playoffs, no preseason).
Inputs, all known before kickoff:
  team (schedule-adjusted, this season blended with last season as 4 games): points scored and points allowed,
  offense and defense success rate (each weighed on its own),
  points scored+allowed, EPA per play without garbage time, plays per game;
  this week's starting QB (career EPA per dropback, older seasons count half), QB Out/Doubtful,
  2+ starting WR/CB Out/Doubtful, starting WR/TE out, OL out, home field, wind/cold/dome.
Info only: never changes Buy/Wait/Pass. A bet type says "Bet" only when its tested value bar made money in
this season AND the last two (Rick's backtest priority); otherwise Pass. Never invents a line: no line -> no call.
"""
import bisect, math, os
from . import config as C
from .fetch import load_json, save_json, iso

MODEL = os.path.join(C.STATE, "edge_model.json")
FILE = os.path.join(C.STATE, "edge_state.json")
BASE = ['off', 'de', 'off_r', 'de_r', 'offsr', 'desr', 'pf', 'pa', 'marg', 'win', 'plays', 'take', 'dtd']
PRIOR_W = 4.0      # last season counts as 4 games (this season counts more as it goes)
ADJ_W = 4.0
BLEND = os.environ.get("EDGE_BLEND", "fixed")   # "rule5": Rick's rule test - last season fills games 1-5, then this season only


def _pw(n, w):
    return max(0.0, 5.0 - n) if BLEND == "rule5" else w
QB_K = 150.0       # dropbacks of "slightly below average" mixed into every QB's record
SPREAD_ODDS = -110  # break-even for spread/total bets when the book's odds aren't in our feed (labelled in the app)
TM = lambda t: C.espn_abbr(t) if isinstance(t, str) else None


# ---------------- tables from nflverse ----------------
def team_games(G, P):
    """One row per team-game with that game's stats. G = games.csv rows, P = play-by-play (REG+POST plays)."""
    import pandas as pd, numpy as np
    A = P[P.season_type.isin(['REG', 'POST'])].copy()
    A['posteam'] = A.posteam.map(TM); A['defteam'] = A.defteam.map(TM); A['td_team'] = A.td_team.map(TM)
    # takeaways forced and defense/return TDs (Rick 2026-12-03, edge-score-v2 study)
    sc = A[((A['pass'] == 1) | (A['rush'] == 1))]
    sc = sc.assign(to=sc.interception.fillna(0) + sc.fumble_lost.fillna(0))
    take = sc.groupby(['game_id', 'defteam']).to.sum()
    dtd = A[(A.touchdown == 1) & A.td_team.notna() & (A.td_team == A.defteam)].groupby(['game_id', 'defteam']).size()
    P = A[((A['pass'] == 1) | (A['rush'] == 1)) & A.epa.notna()].copy()
    gt = ((P.wp < .05) | (P.wp > .95)) | (((P.wp < .10) | (P.wp > .90)) & (P.game_seconds_remaining < 900))
    P['real'] = ~gt

    def agg(by, pre):
        a = P.groupby(['game_id', by]).agg(**{pre: ('epa', 'mean'), f'{pre}sr': ('success', 'mean'), f'{pre}plays': ('epa', 'size')})
        b = P[P.real].groupby(['game_id', by]).agg(**{f'{pre}_r': ('epa', 'mean')})
        return a.join(b).reset_index().rename(columns={by: 'team'})
    T = agg('posteam', 'off').merge(agg('defteam', 'de'), on=['game_id', 'team'])
    ix = pd.MultiIndex.from_frame(T[['game_id', 'team']])
    T['take'] = take.reindex(ix).fillna(0).values; T['dtd'] = dtd.reindex(ix).fillna(0).values
    G = G[G.result.notna()].copy()
    G['home_team'] = G.home_team.map(TM); G['away_team'] = G.away_team.map(TM)
    pts = pd.concat([G[['game_id', 'gameday', 'season', 'home_team', 'away_team', 'home_score', 'away_score']].rename(
                        columns={'home_team': 'team', 'away_team': 'opp', 'home_score': 'pf', 'away_score': 'pa'}),
                     G[['game_id', 'gameday', 'season', 'away_team', 'home_team', 'away_score', 'home_score']].rename(
                        columns={'away_team': 'team', 'home_team': 'opp', 'away_score': 'pf', 'home_score': 'pa'})])
    T = T.merge(pts, on=['game_id', 'team'])
    T['marg'] = T.pf - T.pa; T['win'] = (T.marg > 0) + 0.5 * (T.marg == 0)
    T['plays'] = T.offplays + T.deplays
    T = T.rename(columns={'gameday': 'day'})
    T['off_r'] = T.off_r.fillna(T.off); T['de_r'] = T.de_r.fillna(T.de)
    return T.sort_values(['day', 'game_id']).reset_index(drop=True)


def qb_values(P, gd):
    """{(game_id, passer_id): value before that game} and {passer_id: value now}. EPA per dropback, career,
    each older season counts half, shrunk toward slightly-below-average with QB_K dropbacks."""
    import numpy as np
    db = P[(P.qb_dropback == 1) & P.season_type.isin(['REG', 'POST']) & P.qb_epa.notna()]
    q0 = float(db.qb_epa.mean()) - 0.05
    qg = db.groupby(['game_id', 'passer_player_id']).agg(q=('qb_epa', 'sum'), n=('qb_epa', 'size')).reset_index()
    qg['day'] = qg.game_id.map(gd); qg['season'] = qg.game_id.str[:4].astype(int)
    before, now = {}, {}
    last_season = int(qg.season.max()) if len(qg) else 0
    for pid, x in qg.sort_values('day').groupby('passer_player_id'):
        q, n, s = x.q.values, x.n.values, x.season.values
        for i, gid in enumerate(x.game_id.values):
            w = 0.5 ** (s[i] - s[:i]); before[(gid, pid)] = ((q[:i] * w).sum() + q0 * QB_K) / ((n[:i] * w).sum() + QB_K)
        w = 0.5 ** (last_season - s); now[pid] = float(((q * w).sum() + q0 * QB_K) / ((n * w).sum() + QB_K))
    return before, now, q0


class ToDate:
    """Team stats as of a day: this season's games before that day, schedule-adjusted, blended with last season."""
    def __init__(self, T, LG=None):
        import numpy as np
        self.T = T
        self.LG = LG if LG is not None else {k: float(T[k].mean()) for k in BASE}
        self.lg = np.array([self.LG[k] for k in BASE])
        sm = T.groupby(['team', 'season'])[BASE].mean()
        self.prev = {k: v.values for k, v in sm.iterrows()}
        self.ix = {k: i for i, k in enumerate(BASE)}
        self.by = {}
        for (tm, ss), x in T.groupby(['team', 'season']):
            x = x.sort_values('day')
            self.by[(tm, ss)] = (list(x.day.values), list(x.opp.values), x[BASE].values.astype(float),
                                 np.vstack([np.zeros(len(BASE)), x[BASE].cumsum().values]))

    def _prior(self, tm, ss):
        return self.prev.get((tm, ss - 1), self.lg)

    def simple(self, tm, ss, day):
        if (tm, ss) not in self.by:
            return self._prior(tm, ss)
        days, _, _, cs = self.by[(tm, ss)]; i = bisect.bisect_left(days, day)
        w = _pw(i, ADJ_W); return (cs[i] + w * self._prior(tm, ss)) / (i + w)

    def at(self, tm, ss, day):
        import numpy as np
        prior = self._prior(tm, ss); ix = self.ix
        if (tm, ss) not in self.by:
            m = prior.copy(); n = 0
        else:
            days, opps, vals, _ = self.by[(tm, ss)]; n = bisect.bisect_left(days, day)
            v = vals[:n].copy()
            for j in range(n):
                o = self.simple(opps[j], ss, day)
                for k, ko in (('off', 'de'), ('off_r', 'de_r'), ('offsr', 'desr'), ('pf', 'pa')):
                    v[j, ix[k]] -= o[ix[ko]] - self.LG[ko]
                    v[j, ix[ko]] -= o[ix[k]] - self.LG[k]
            if n:
                v[:, ix['marg']] = v[:, ix['pf']] - v[:, ix['pa']]
            w = _pw(n, PRIOR_W); m = (v.sum(0) + w * prior) / (n + w)
        f = dict(zip(BASE, (float(x) for x in m))); f['n'] = int(n)
        return f


# ---------------- factors (shared by the fit and the live board) ----------------
# Offense and defense weighed separately (Rick 2026-12-03, research/defense-weight): points allowed and points scored,
# offense and defense success rate each get their own weight instead of one net point differential / success rate.
MARGIN_F = ['off_pts', 'def_pts', 'off_sr', 'def_sr', 'qb', 'wrcbout', 'qbout', 'takeaways', 'deftd', 'startout']
TOTAL_F = ['pts', 'epa_r', 'pace', 'qbs', 'qbout2', 'wind', 'cold', 'dome', 'wrteout', 'post', 'era']


def factors(h, a, x):
    """h, a: ToDate dicts; x: game info (qb_h, qb_a, qbout_h/a, wr/cb/te out counts, neutral, wind, temp, dome, post, season)."""
    f = {}
    f['pointdiff'] = h['marg'] - a['marg']
    f['success'] = (h['offsr'] - h['desr']) - (a['offsr'] - a['desr'])
    f['off_pts'] = h['pf'] - a['pf']          # scoring (higher = home better)
    f['def_pts'] = a['pa'] - h['pa']          # points allowed (higher = home allows fewer)
    f['off_sr'] = h['offsr'] - a['offsr']
    f['def_sr'] = a['desr'] - h['desr']
    f['qb'] = x['qb_h'] - x['qb_a']
    f['qbout'] = x['qbout_h'] - x['qbout_a']
    f['wrcbout'] = int(x['wr_h'] + x['cb_h'] >= 2) - int(x['wr_a'] + x['cb_a'] >= 2)
    f['home'] = 0 if x['neutral'] else 1
    f['takeaways'] = h['take'] - a['take']
    f['deftd'] = h['dtd'] - a['dtd']
    f['startout'] = x.get('so_h', 0) - x.get('so_a', 0)
    f['pts'] = h['pf'] + h['pa'] + a['pf'] + a['pa']
    f['epa_r'] = h['off_r'] + h['de_r'] + a['off_r'] + a['de_r']
    f['pace'] = h['plays'] + a['plays']
    f['qbs'] = x['qb_h'] + x['qb_a']
    f['qbout2'] = x['qbout_h'] + x['qbout_a']
    outdoor = 0 if x['dome'] else 1
    f['wind'] = min(max(x.get('wind') or 0, 0), 30) * outdoor
    f['cold'] = int((x.get('temp') if x.get('temp') is not None else 60) <= 32) * outdoor
    f['dome'] = 1 - outdoor
    f['wrteout'] = x['wr_h'] + x['wr_a'] + x['te_h'] + x['te_a']
    f['post'] = int(bool(x.get('post')))
    f['era'] = x['season'] - 2020
    return f


def predict(M, f):
    """Home margin, total, and their spreads (sd) from the linear models in M."""
    mm = M['margin']; tt = M['total']
    margin = mm['b0'] + sum(mm['w'][k] * f[k] for k in mm['w'])
    margin += mm.get('home', 0) * (f['home'] - 1)          # intercept already holds home field
    total = tt['b0'] + sum(tt['w'][k] * f[k] for k in tt['w'])
    return margin, mm['sd'], total, tt['sd']


def Phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def _dec(ml):
    return ml / 100 if ml > 0 else 100 / -ml


# ---------------- live: daily build + per-run board ----------------
def build(season):
    """Team to-date numbers and QB values from the cached nflverse files -> state/edge_state.json."""
    import pandas as pd
    from .fetch import read_csv
    d = os.path.join(C.CACHE, "nflverse")
    G = read_csv(os.path.join(d, "games.csv"))
    cols = ['game_id', 'season_type', 'posteam', 'defteam', 'epa', 'success', 'pass', 'rush', 'wp',
            'game_seconds_remaining', 'qb_epa', 'passer_player_id', 'qb_dropback', 'interception', 'fumble_lost',
            'touchdown', 'td_team']
    Ps = []
    for y in range(2021, season + 1):
        p = os.path.join(d, f"play_by_play_{y}.csv.gz")
        if os.path.exists(p):
            Ps.append(read_csv(p, usecols=cols))
    if G is None or not Ps:
        return None
    P = pd.concat(Ps)
    G = G[(G.season >= season - 1) & (G.game_type != 'PRE')]
    T = team_games(G, P[P.game_id.str[:4].astype(int) >= season - 1])
    M = load_json(MODEL, {}) or {}
    td = ToDate(T, M.get('LG'))
    _, qnow, q0 = qb_values(P, G.set_index('game_id').gameday)
    teams = sorted(set(T.team))
    far = "2100-01-01"
    st = {"at": iso(), "season": season, "teams": {t: td.at(t, season, far) for t in teams},
          "qb": {k: round(v, 4) for k, v in qnow.items()}, "q0": round(q0, 4),
          "lastGame": str(T.day.max())}
    save_json(FILE, st)
    return st


def _inj_counts(g, t):
    c = {"qb": 0, "wr": 0, "cb": 0, "te": 0, "all": 0}
    for i in g.get("injuries") or []:
        if i.get("team") != t or not i.get("starter") or i.get("status") not in ("Out", "Doubtful"):
            continue
        c["all"] += 1
        pos = (i.get("pos") or "").upper()
        if pos == "QB": c["qb"] = 1
        elif pos == "WR": c["wr"] += 1
        elif pos in ("CB", "DB"): c["cb"] += 1
        elif pos == "TE": c["te"] += 1
    return c


def _bar_ok(M, kind):
    """A bet type may say Bet only if its value bar made money in this season and the last two (walk-forward test)."""
    bt = (M.get("backtest") or {}).get(kind) or {}
    return bool(bt.get("barOk"))


def game_edge(g, st, M, season, post=False, f=None):
    """Edge numbers and the three bets for one board game. None when we lack the team numbers.
    f: ready-made factors (used to rebuild past games for the tracker)."""
    tms = st.get("teams") or {}
    home, away = g.get("home"), g.get("away")
    qbs = g.get("qbs") or {}
    ih, ia = _inj_counts(g, home), _inj_counts(g, away)
    if f is not None:
        return _bets(g, M, f, home, away, qbs, ih, ia)
    if home not in tms or away not in tms or not M.get("margin"):
        return None
    def qbv(t):
        qid = (qbs.get(t) or {}).get("id")
        return st["qb"].get(qid, st.get("q0", 0.0)) if qid else None
    qh, qa = qbv(home), qbv(away)
    if qh is None or qa is None:
        return None
    w = g.get("weather") or {}
    x = dict(qb_h=qh, qb_a=qa, qbout_h=ih["qb"], qbout_a=ia["qb"], wr_h=ih["wr"], wr_a=ia["wr"], cb_h=ih["cb"], cb_a=ia["cb"],
             te_h=ih["te"], te_a=ia["te"], so_h=ih["all"], so_a=ia["all"], neutral=bool(g.get("neutral")), dome=bool(g.get("indoor")),
             wind=w.get("windMax"), temp=w.get("tempMin"), post=post, season=season)
    f = factors(tms[home], tms[away], x)
    return _bets(g, M, f, home, away, qbs, ih, ia)


def _bets(g, M, f, home, away, qbs, ih, ia):
    mg, msd, tot, tsd = predict(M, f)
    cal = (M.get("backtest") or {}).get("calib") or {}
    def C_(k, p):   # tested chance: how often a stated chance really won in the walk-forward test
        c = cal.get(k)
        if not c: return p
        p = min(max(p, .01), .99); z = c["a"] + c["b"] * math.log(p / (1 - p))
        return 1 / (1 + math.exp(-z))
    rh = Phi(mg / msd); ph = C_("Win/loss", rh)
    out = {"homeWin": round(100 * ph, 1), "score": {home: round(100 * ph), away: 100 - round(100 * ph)},
           "margin": round(mg, 1), "total": round(tot, 1), "bets": [], "notes": []}
    for t, c in ((home, ih), (away, ia)):
        if c["qb"]:
            q = (qbs.get(t) or {}).get("qb")
            out["notes"].append(f"{t} QB out" + (f" — {q} starts" if q else ""))
        if c["wr"] + c["cb"] >= 2:
            out["notes"].append(f"{t} 2+ starting WR/CB out")
    be = 1 / (1 + _dec(SPREAD_ODDS))            # break-even at the usual odds (52.4%)
    # 1) win/loss vs the sportsbook moneyline (only when we have it)
    T = g.get("teams") or {}
    for side, t, p, r in (("home", home, ph, rh), ("away", away, 1 - ph, 1 - rh)):
        o = (T.get(side) or {}).get("sbOdds")
        if o is not None:
            ev = p * _dec(o) - (1 - p)
            out["bets"].append({"type": "Win/loss", "pick": t, "line": o, "chance": round(100 * p, 1), "raw": r,
                                "need": round(100 / (1 + _dec(o)), 1), "value": round(100 * ev, 1), "odds": o})
    # 2) spread: spreadHome is the home team's line in betting terms (+3 = home gets 3 points)
    sh = g.get("spreadHome")
    if sh is not None:
        rc = Phi((mg + sh) / msd); pc = C_("Spread", rc)
        for t, p, ln, r in ((home, pc, sh, rc), (away, 1 - pc, -sh, 1 - rc)):
            out["bets"].append({"type": "Spread", "pick": t, "line": round(ln, 1), "chance": round(100 * p, 1), "raw": r,
                                "need": round(100 * be, 1), "value": round(100 * (p * _dec(SPREAD_ODDS) - (1 - p)), 1), "odds": None})
    tl = g.get("total")
    if tl is not None:
        ro = Phi((tot - tl) / tsd); po = C_("Over/under", ro)
        for k, p, r in (("Over", po, ro), ("Under", 1 - po, 1 - ro)):
            out["bets"].append({"type": "Over/under", "pick": k, "line": tl, "chance": round(100 * p, 1), "raw": r,
                                "need": round(100 * be, 1), "value": round(100 * (p * _dec(SPREAD_ODDS) - (1 - p)), 1), "odds": None})
    # each type shows the Edge's side (the more likely one); Bet only past the tested bar
    side = {}
    for b in out["bets"]:
        if b["type"] not in side or b["raw"] > side[b["type"]]["raw"]:   # the side the Edge numbers point to
            side[b["type"]] = b
    bar = M.get("bar", 10.0)
    for b in side.values():
        b["call"] = "Bet" if b["value"] >= bar and _bar_ok(M, b["type"]) else "Pass"
    out["bets"] = [{k: v for k, v in side[t].items() if k != "raw"} for t in ("Win/loss", "Spread", "Over/under") if t in side]
    # the Lean: one of the 3, by the rule that tested best (this season first, then the last two)
    rule = (M.get("backtest") or {}).get("leanRule", "winloss")
    def sc(b):
        p, need = b["chance"] / 100, b["need"] / 100
        if rule == "winloss": return 1.0 if b["type"] == "Win/loss" else 0.0
        if rule == "chance": return p
        if rule == "gap": return p - need
        return b["value"]
    if out["bets"]:
        out["lean"] = max(out["bets"], key=sc)["type"]
    # does the Edge's team match the sportsbook favorite? (when they disagree, the price side usually won in tests)
    ho, ao = (T.get("home") or {}).get("sbOdds"), (T.get("away") or {}).get("sbOdds")
    if ho is not None and ao is not None:
        ih, ia = 1 / (1 + _dec(ho)), 1 / (1 + _dec(ao))
        out["agree"] = (ih >= ia) == (rh >= .5)
    return out


def for_board(board, games=None):
    """Adds g["edge"] to each pregame game (and next week's). Cheap: uses the daily edge_state."""
    st = load_json(FILE, {}) or {}
    M = load_json(MODEL, {}) or {}
    season = board.get("season")
    if not st.get("teams") or st.get("season") != season or not M:
        return
    for g in (games if games is not None else board.get("games") or []):
        if g.get("state") != "pre":
            continue
        try:
            e = game_edge(g, st, M, season, post=(board.get("week") or 0) >= 19)
        except Exception as ex:   # never break the board
            print("edge game failed:", g.get("short"), ex)
            e = None
        if e:
            e["at"] = iso()
            g["edge"] = e
    board["edgeInfo"] = {"bar": M.get("bar"), "backtest": M.get("backtest"), "builtAt": st.get("at"),
                         "fitAt": M.get("fitAt"), "spreadOdds": SPREAD_ODDS}
