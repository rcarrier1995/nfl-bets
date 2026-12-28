"""The Edge (Rick 2026-12-03): our own score. NO betting odds or prices anywhere (Rick 2026-12-10), pregame only.

Per game it predicts the home margin (-> win chance + letter grade) and the total points. Spread and over/under
picks use the sportsbook spread / total only as the line being picked against (Rick 2026-12-10): no odds, no
"value", no money math. Model weights come from state/edge_model.json (fit by engine.edge_fit on 2015-now,
playoffs, no preseason, game results only).
Inputs, all known before kickoff:
  team (schedule-adjusted, this season blended with last season as 4 games): points scored and points allowed,
  offense and defense success rate (each weighed on its own), takeaways, defense/return TDs,
  points scored+allowed, EPA per play without garbage time, plays per game;
  this week's starting QB (career EPA per dropback, older seasons count half), QB Out/Doubtful,
  2+ starting WR/CB Out/Doubtful, starters out, starting WR/TE out, home field, wind/cold/dome.
  Added 2026-12-10 (Rick: every scenario we studied, no odds; research/edge-no-odds): QB vs the opponent's pass
  defense, their D banged up (2+ defensive starters out), hot player streaks, Thursday games (closer), close-game
  record; for the total: hot player streaks and the pass rush in this season's earlier meeting.
  Added 2026-12-11 (Rick OK'd, research/edge-more-wins): Elo team rating from final scores only (K 30, margin of
  victory, 1/3 back to average each offseason, from 2014): carries team strength across games and seasons.
  2026-12-27 (Rick: use what wins, this season first; research/fable-review): the rating is fed each game's margin with
  the turnover points given back (4 a turnover), so it follows how teams played, not who got the takeaways.
  Young QB (Rick OK'd 2026-12-11): starter with under 300 career dropbacks (~first 8 starts); teams facing one
  won 66% of 828 games 2015-26, more than their stats said.
  Who fills in (Rick 2026-12-27, research/fill-in): the starting QB's career win-loss record, and how many missing
  starters are replaced by a player with little NFL experience (under 300 career snaps). QB vs this one opponent was
  tested too and didn't help (too few games), so it is only shown. Every injured starter also counts by position
  weight x (his own rating - his fill-in's), engine/playerval.py.
Info only: never changes Buy/Wait/Pass in the other tabs.
"""
import bisect, math, os
from . import config as C, playerval as PV, qbstart
from .fetch import soft_fail, load_json, save_json, iso
from .stats import starter_of, stat_key

MODEL = os.path.join(C.STATE, "edge_model.json")
FILE = os.path.join(C.STATE, "edge_state.json")
BASE = ['off', 'de', 'off_r', 'de_r', 'offsr', 'desr', 'pf', 'pa', 'marg', 'win', 'plays', 'take', 'dtd', 'orz', 'drz']
PRIOR_W = 4.0      # last season counts as 4 games (this season counts more as it goes)
ADJ_W = 4.0
BLEND = os.environ.get("EDGE_BLEND", "fixed")   # "rule5": Rick's rule test - last season fills games 1-5, then this season only


def _pw(n, w, blend=None):
    return max(0.0, 5.0 - n) if (blend or BLEND) == "rule5" else w


PLAYMAKER_NOTE = 0.2   # note a missing playmaker worth 20%+ of an average offense
RM_MU = 15.65    # average sacks + QB hits (both teams) in an earlier meeting, 2014-26
GRADES = ((85, 'A+'), (75, 'A'), (60, 'B'), (0, 'C'))
DEF_POS = {'DE', 'DT', 'NT', 'DL', 'LB', 'OLB', 'ILB', 'MLB', 'CB', 'DB', 'S', 'FS', 'SS'}
QB_K = 150.0       # dropbacks of "slightly below average" mixed into every QB's record
TM = lambda t: C.espn_abbr(t) if isinstance(t, str) else None
ELO_K, ELO_HFA, ELO_REG = 30.0, 48.0, 1 / 3


TO_PTS = 4.0      # points one turnover is worth; the team rating gives them back (Rick 2026-12-27, research/fable-review)


def to_adj(G, P):
    """{game_id: points to add to the home margin so turnovers don't count} = TO_PTS x (home giveaways - away
    giveaways), interceptions + lost fumbles on pass and run plays. Games with no play-by-play are left out."""
    pl = P[((P['pass'] == 1) | (P['rush'] == 1)) & P.epa.notna() & P.posteam.notna() & P.season_type.isin(['REG', 'POST'])]
    to = (pl.interception.fillna(0) + pl.fumble_lost.fillna(0)).groupby([pl.game_id, pl.posteam.map(TM)]).sum().to_dict()
    seen = set(pl.game_id.unique())
    return {g.game_id: TO_PTS * (to.get((g.game_id, TM(g.home_team)), 0.0) - to.get((g.game_id, TM(g.away_team)), 0.0))
            for g in G.itertuples() if g.game_id in seen}


def elo(G, adj=None):
    """Elo from final scores only (no odds). G = games.csv rows (2014+, no preseason).
    adj = to_adj(): the margin each game is rated on has the turnover points given back (who won the turnover
    battle is mostly chance, so the rating follows how the teams played). A game not in adj uses the real score.
    Returns ({game_id: home rating - away rating before the game}, {team: (rating, season of its last game)})."""
    import numpy as np
    adj = adj or {}
    G = G[G.result.notna()].sort_values(['gameday', 'game_id'])
    r, last, pre = {}, {}, {}
    for g in G.itertuples():
        h, a = TM(g.home_team), TM(g.away_team)
        for t in (h, a):
            if t in last and last[t] != g.season:
                r[t] = 1500 + (r[t] - 1500) * (1 - ELO_REG)
            r.setdefault(t, 1500.0); last[t] = g.season
        d = r[h] - r[a]; pre[g.game_id] = d
        dh = d + (0 if g.location == 'Neutral' else ELO_HFA)
        res = g.result + adj.get(g.game_id, 0.0)
        ex = 1 / (1 + 10 ** (-dh / 400)); s = 1.0 if res > 0 else (0.5 if res == 0 else 0.0)
        m = np.log(abs(res) + 1) * 2.2 / (dh * np.sign(res) * 0.001 + 2.2)
        k = ELO_K * m * (s - ex); r[h] += k; r[a] -= k
    return pre, {t: (r[t], last[t]) for t in r}


def elo_now(ratings, season):
    """{team: rating for this season} (offseason pull back to average if the team hasn't played this season yet)."""
    return {t: round(v if s == season else 1500 + (v - 1500) * (1 - ELO_REG), 2) for t, (v, s) in ratings.items()}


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
    # pass defense, pass rush, top passer/rusher/receiver yards (Rick 2026-12-10 scenarios)
    pdef = A[A['pass'] == 1].groupby(['game_id', 'defteam']).epa.mean()
    rush = A.groupby(['game_id', 'defteam'])[['sack', 'qb_hit']].sum().sum(axis=1)
    def top(pid, yds):
        return A.groupby(['game_id', 'posteam', pid])[yds].sum().groupby(['game_id', 'posteam']).max()
    qby, rby, wry = top('passer_player_id', 'passing_yards'), top('rusher_player_id', 'rushing_yards'), top('receiver_player_id', 'receiving_yards')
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
    # red zone: TD rate per play inside the 20, offense and defense (Rick 2026-12-10 team styles; helps the total)
    if 'yardline_100' in A:
        rz = A[((A['pass'] == 1) | (A['rush'] == 1)) & (A.yardline_100 <= 20) & A.wp.between(.05, .95)]
        T['orz'] = rz.groupby(['game_id', 'posteam']).touchdown.mean().reindex(ix).values
        T['drz'] = rz.groupby(['game_id', 'defteam']).touchdown.mean().reindex(ix).values
    else:
        T['orz'] = T['drz'] = np.nan
    T['pdef'] = pdef.reindex(ix).values; T['prush'] = rush.reindex(ix).fillna(0).values
    for k, v in (('qby', qby), ('rby', rby), ('wry', wry)):
        T[k] = v.reindex(ix).values
    G = G[G.result.notna()].copy()
    G['home_team'] = G.home_team.map(TM); G['away_team'] = G.away_team.map(TM)
    pts = pd.concat([G[['game_id', 'gameday', 'season', 'home_team', 'away_team', 'home_score', 'away_score']].rename(
                        columns={'home_team': 'team', 'away_team': 'opp', 'home_score': 'pf', 'away_score': 'pa'}),
                     G[['game_id', 'gameday', 'season', 'away_team', 'home_team', 'away_score', 'home_score']].rename(
                        columns={'away_team': 'team', 'home_team': 'opp', 'away_score': 'pf', 'home_score': 'pa'})])
    T = T.merge(pts, on=['game_id', 'team'])
    T['marg'] = T.pf - T.pa; T['win'] = (T.marg > 0) + 0.5 * (T.marg == 0)
    T['onew'] = np.where(T.marg.abs() <= 8, np.sign(T.marg), 0.0)
    T['plays'] = T.offplays + T.deplays
    T = T.rename(columns={'gameday': 'day'})
    T['off_r'] = T.off_r.fillna(T.off); T['de_r'] = T.de_r.fillna(T.de)
    T['orz'] = T.orz.fillna(T.orz.mean() if T.orz.notna().any() else 0.2)
    T['drz'] = T.drz.fillna(T.drz.mean() if T.drz.notna().any() else 0.2)
    return T.sort_values(['day', 'game_id']).reset_index(drop=True)


def qb_values(P, gd):
    """{(game_id, passer_id): value before that game} and {passer_id: value now}. EPA per dropback, career,
    each older season counts half, shrunk toward slightly-below-average with QB_K dropbacks."""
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


REC_K, REC_MU = 20.0, 0.45   # a QB's record starts from 20 games at 9-11, so a few starts barely count
NEW_SNAPS = 300              # a fill-in with fewer career offense/defense snaps than this is "new"
SNAP_FILE = os.path.join(C.STATE, "snap_base.json")    # player totals before this season (written by edge_fit)


def qb_records(G):
    """Win-loss record of every starting QB from the schedule file (2014+, playoffs in, ties = half a win).
    Returns ({(game_id, qb): (wins, games) before that game}, {qb: [wins, games] now},
    {qb: {opponent: [w, l, t]}})."""
    now, before, vs = {}, {}, {}
    for g in G.sort_values(['gameday', 'game_id']).itertuples():
        for side, opp, s in (('home', g.away_team, 1), ('away', g.home_team, -1)):
            q = getattr(g, f'{side}_qb_id')
            if not isinstance(q, str):
                continue
            before[(g.game_id, q)] = tuple(now.get(q, (0.0, 0)))
            if g.result != g.result:      # not played yet
                continue
            r = s * g.result
            x = now.setdefault(q, [0.0, 0]); x[0] += 1.0 if r > 0 else 0.5 if r == 0 else 0.0; x[1] += 1
            vs.setdefault(q, {}).setdefault(TM(opp), [0, 0, 0])[0 if r > 0 else 1 if r < 0 else 2] += 1
    return before, now, vs


def real_starters(G, P):
    """Schedule rows with the QB who really played (engine/qbstart.py fix_starters), from the play-by-play."""
    db = P[(P.qb_dropback == 1) & P.passer_player_id.notna()]
    return qbstart.fix_starters(G, qbstart.count_plays(db, "posteam", "passer_player_id"))


def rec_value(x):
    """Win share, pulled toward REC_MU while he has few starts."""
    w, n = x or (0.0, 0)
    return (w + REC_MU * REC_K) / (n + REC_K)


YOUNG_QB = 300    # career dropbacks before the game


def qb_dropbacks(P, gd):
    """Career dropbacks (REG+POST, in the play-by-play we have): {(game_id, passer_id): before that game},
    {passer_id: now}."""
    db = P[(P.qb_dropback == 1) & P.season_type.isin(['REG', 'POST']) & P.qb_epa.notna()]
    qg = db.groupby(['game_id', 'passer_player_id']).size().rename('n').reset_index()
    qg['day'] = qg.game_id.map(gd)
    qg = qg.sort_values(['day', 'game_id'])
    qg['before'] = qg.groupby('passer_player_id').n.cumsum() - qg.n
    return ({(g, p): int(b) for g, p, b in zip(qg.game_id, qg.passer_player_id, qg.before)},
            {p: int(v) for p, v in qg.groupby('passer_player_id').n.sum().items()})


# NFL Next Gen Stats (Rick 2026-12-13, research/nextgen-stats): the starting QB's own career time to throw and
# aggressiveness (share of throws into tight coverage). After the other factors, QBs who hold the ball and extend
# plays win more than their numbers say; QBs who force tight throws win less. Tested: 2026 68.9 -> 70.5%,
# 2024-25 69.1 -> 69.9%, closer win chances in 2026, 2024-25 and 2018-23.
NGS_SHRINK = 200     # attempts of league-average QB added to every QB (a new QB starts near average)
NGS_DECAY = 0.5      # each older season counts half as much


class NGS:
    """Per-QB Next Gen Stats passing (nflverse release nextgen_stats/ngs_passing.csv.gz, weekly rows)."""
    def __init__(self, pa):
        import numpy as np
        pa = pa[(pa.week > 0) & pa.attempts.gt(0)].dropna(subset=['player_gsis_id', 'avg_time_to_throw', 'aggressiveness'])
        w = pa.attempts.values.astype(float)
        self.mu = (float(np.average(pa.avg_time_to_throw, weights=w)), float(np.average(pa.aggressiveness, weights=w)))
        self.by = {}
        for pid, x in pa.groupby('player_gsis_id'):
            self.by[pid] = (x.season.values.astype(int), x.week.values.astype(int), x.attempts.values.astype(float),
                            x.avg_time_to_throw.values.astype(float), x.aggressiveness.values.astype(float))

    def at(self, pid, season, week=99):
        """(time to throw, aggressiveness) from the weeks before this one; league average when unknown."""
        x = self.by.get(pid)
        if x is None:
            return self.mu
        s, wk, a, t, g = x
        m = (s < season) | ((s == season) & (wk < week))
        w = a[m] * NGS_DECAY ** (season - s[m])
        n = w.sum()
        return ((float((w * t[m]).sum()) + NGS_SHRINK * self.mu[0]) / (n + NGS_SHRINK),
                (float((w * g[m]).sum()) + NGS_SHRINK * self.mu[1]) / (n + NGS_SHRINK))


class ToDate:
    """Team stats as of a day: this season's games before that day, schedule-adjusted, blended with last season."""
    def __init__(self, T, LG=None, blend=None):
        import numpy as np
        self.T, self.blend = T, blend        # blend: the Test tab's 5-game rule (engine/lab.py); None = the Edge's own
        self.LG = {k: float(T[k].mean()) for k in BASE}
        self.LG.update(LG or {})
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
        w = _pw(i, ADJ_W, self.blend); return (cs[i] + w * self._prior(tm, ss)) / (i + w)

    def at(self, tm, ss, day):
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
            w = _pw(n, PRIOR_W, self.blend); m = (v.sum(0) + w * prior) / (n + w)
        f = dict(zip(BASE, (float(x) for x in m))); f['n'] = int(n)
        return f


class Extra:
    """Scenario numbers as of a day, this season only (Rick 2026-12-10): pass defense (EPA per pass allowed) and
    close-game record, each shrunk as if 3 average games were already played; hot player streak (top passer 250+
    yds in each of the last 3 games, or top rusher / receiver 100+ in each of the last 2); pass rush (sacks + QB
    hits, both defenses) in this season's earlier meeting of the two teams."""
    def __init__(self, T):
        self.by, self.meet = {}, {}
        for (tm, ss), x in T.groupby(['team', 'season']):
            x = x.sort_values('day')
            self.by[(tm, ss)] = (list(x.day.values), x.pdef.values.astype(float), x.onew.values.astype(float),
                                 x.qby.values.astype(float), x.rby.values.astype(float), x.wry.values.astype(float))
        pr = T.set_index(['game_id', 'team']).prush.to_dict()
        for r in T.drop_duplicates('game_id').itertuples():
            self.meet.setdefault((r.season, frozenset((r.team, r.opp))), []).append(
                (r.day, pr.get((r.game_id, r.team), 0) + pr.get((r.game_id, r.opp), 0)))
        for v in self.meet.values():
            v.sort()

    def at(self, tm, ss, day):
        import numpy as np
        if (tm, ss) not in self.by:
            return {'pdef': 0.0, 'luck': 0.0, 'hot': 0}
        days, pdef, onew, qby, rby, wry = self.by[(tm, ss)]; i = bisect.bisect_left(days, day)
        ge = lambda a, k, cut: i >= k and bool(np.all(a[i - k:i] >= cut))
        return {'pdef': float(np.nansum(pdef[:i]) / (i + 3)), 'luck': float(onew[:i].sum() / (i + 3)),
                'hot': int(ge(qby, 3, 250) or ge(rby, 2, 100) or ge(wry, 2, 100))}

    def rematch(self, h, a, ss, day):
        """Sacks + QB hits (both defenses) in the latest earlier meeting this season, or None."""
        v = [r for d, r in self.meet.get((ss, frozenset((h, a))), []) if d < day]
        return float(v[-1]) if v else None


class Playmakers:
    """How much each non-QB player makes plays on offense (Rick 2026-12-10: "are they actually playmakers that score
    points"): rushing + receiving yards / 10 + 6 per TD, per game, this season plus last season at half weight, shrunk
    by one empty game, as a share of an average team's offense (50.4 a game). Used for the biggest playmaker each
    team is missing (injury report Out/Doubtful + game-day inactives)."""
    AVG = 50.4

    def __init__(self, P):
        import pandas as pd
        A = P[P.season_type.isin(['REG', 'POST'])]
        A = A.assign(team=A.posteam.map(TM), season=A.game_id.str[:4].astype(int))
        qbs = A.groupby('passer_player_id').size()
        self.qb = set(qbs[qbs >= 20].index)
        parts = []
        for pid, yd, nm in (('rusher_player_id', 'rushing_yards', 'rusher_player_name'), ('receiver_player_id', 'receiving_yards', 'receiver_player_name')):
            x = A[A[pid].notna()]
            parts.append(pd.DataFrame({'game_id': x.game_id, 'season': x.season, 'team': x.team, 'pid': x[pid], 'name': x[nm],
                                       'v': x[yd].fillna(0) / 10}))
        td = A[(A.touchdown == 1) & (A.return_touchdown != 1) & A.td_player_id.notna() & (A.td_player_id != A.passer_player_id)]
        parts.append(pd.DataFrame({'game_id': td.game_id, 'season': td.season, 'team': td.team, 'pid': td.td_player_id, 'name': None, 'v': 6.0}))
        X = pd.concat(parts)
        X = X[~X.pid.isin(self.qb)]
        self.names = X.dropna(subset=['name']).groupby('pid').name.last().to_dict()
        X = X.groupby(['game_id', 'season', 'team', 'pid']).v.sum().reset_index().sort_values('game_id')
        self.by = {pid: (list(x.game_id), x.season.values, x.v.values) for pid, x in X.groupby('pid')}
        self.last = X.groupby('pid').tail(1).set_index('pid')[['team', 'season']].to_dict('index')

    def val(self, pid, ss, gid):
        """Value before game gid (game ids sort by date within the data: 'YYYY_WW_...')."""
        if pid in self.qb or pid not in self.by:
            return 0.0
        gids, s, v = self.by[pid]; i = bisect.bisect_left(gids, gid)
        w = (s[:i] == ss) * 1.0 + (s[:i] == ss - 1) * 0.5
        n = w.sum()
        return float((v[:i] * w).sum() / (n + 1) / self.AVG) if n else 0.0

    def now(self, ss):
        """{'TEAM|F.Last': value} for players whose latest game was this season or last, with their latest team."""
        out = {}
        for pid, x in self.last.items():
            if x['season'] < ss - 1 or pid not in self.names:
                continue
            v = self.val(pid, ss, "9999")
            if v >= 0.01:
                out[f"{x['team']}|{self.names[pid]}"] = round(v, 3)
        return out


def matchups(P, season):
    """Info only (Rick 2026-12-10, "QB preferences and how well the defense covers them"): per team this season,
    where its throws go (WR / TE / RB share of targets), how often it runs, its top targets, who led the targets in
    games its top target missed, and how its defense ranks (#1 = best) against WR, TE and RB targets and the run.
    From nflverse stats_player_week (targets, receiving EPA allowed by position) and play-by-play. {} if missing."""
    import pandas as pd
    from .fetch import read_csv, nflverse_csv
    f = os.path.join(C.CACHE, "nflverse", f"stats_player_week_{season}.csv.gz")
    if not os.path.exists(f):
        f = nflverse_csv("stats_player", f"stats_player_week_{season}.csv.gz")
    sp = read_csv(f) if f else None
    if sp is None or not len(sp):
        return {}
    sp = sp[(sp.season == season) & sp.season_type.isin(['REG', 'POST']) & sp.position_group.isin(['WR', 'TE', 'RB'])].copy()
    sp['team'] = sp.team.map(TM); sp['opp'] = sp.opponent_team.map(TM)
    sp['targets'] = sp.targets.fillna(0); sp['receiving_epa'] = sp.receiving_epa.fillna(0)
    A = P[P.season_type.isin(['REG', 'POST']) & (P.game_id.str[:4].astype(int) == season) & ((P['pass'] == 1) | (P['rush'] == 1))]
    A = A.assign(posteam=A.posteam.map(TM), defteam=A.defteam.map(TM))
    run = A.groupby('posteam')['rush'].mean()
    rdef = A[A['rush'] == 1].groupby('defteam').epa.mean().rank().astype(int)          # 1 = fewest EPA allowed per run
    d = sp.groupby(['opp', 'position_group']).agg(t=('targets', 'sum'), e=('receiving_epa', 'sum'))
    d['ept'] = d.e / (d.t + 20)                                                           # shrunk 20 targets toward 0
    drank = d.ept.unstack().rank().astype('Int64')                                       # 1 = best coverage
    # Player ranks (Rick 2026-12-12): each WR / TE with 25+ targets ranked by receiving yards per game (#1 = most)
    sp['receiving_yards'] = sp.receiving_yards.fillna(0)
    pl_rank = {}
    for pos in ('WR', 'TE'):
        q = sp[sp.position_group == pos].groupby(['team', 'player_display_name']).agg(
            t=('targets', 'sum'), y=('receiving_yards', 'sum'), g=('week', 'nunique'))
        q = q[q.t >= 25]; q['ypg'] = q.y / q.g.clip(lower=1)
        rk = q.ypg.rank(ascending=False, method='min').astype(int)
        pl_rank[pos] = {k: (int(rk[k]), len(q), round(float(q.ypg[k]))) for k in q.index}
    out = {}
    for tm, x in sp.groupby('team'):
        sh = x.groupby('position_group').targets.sum(); tot = sh.sum()
        if tot <= 0:
            continue
        games = sorted(x.week.unique())
        pl = x.groupby('player_display_name').agg(t=('targets', 'sum'), g=('week', 'nunique'), w=('week', lambda v: set(v)))
        pl = pl.sort_values('t', ascending=False)
        top = [{"name": n, "tpg": round(r.t / max(r.g, 1), 1)} for n, r in pl.head(2).iterrows()]
        alt = None
        if len(pl):
            miss = [w for w in games if w not in pl.iloc[0].w]
            if miss:
                y = x[x.week.isin(miss)].groupby('player_display_name').targets.sum().sort_values(ascending=False)
                if len(y) and y.iloc[0] > 0:
                    alt = {"without": pl.index[0], "games": len(miss), "name": y.index[0], "tpg": round(y.iloc[0] / len(miss), 1)}
        dr = drank.loc[tm] if tm in drank.index else None
        best = {}
        for pos in ('WR', 'TE'):           # top WR / TE by targets, ranked vs the league at his position by yards/game
            q = pl_rank.get(pos)
            y = x[x.position_group == pos].groupby('player_display_name').agg(t=('targets', 'sum'), g=('week', 'nunique'))
            y = y[y.g >= max(3, len(games) / 2)]                  # regulars only, then most targets per game
            if q is not None and len(y) and y.t.max() > 0:
                nm = (y.t / y.g).idxmax(); r = q.get((tm, nm))
                if r:
                    best[pos.lower() + "1"] = {"name": nm, "rank": r[0], "of": r[1], "ypg": r[2]}
        out[tm] = {"wr": round(100 * sh.get('WR', 0) / tot), "te": round(100 * sh.get('TE', 0) / tot),
                   "rb": round(100 * sh.get('RB', 0) / tot), "run": round(100 * float(run.get(tm, 0))),
                   "top": top, "alt": alt, **best,
                   "def": {k: (int(dr[k]) if dr is not None and k in dr and pd.notna(dr[k]) else None) for k in ('WR', 'TE', 'RB')}
                   | {"run": int(rdef[tm]) if tm in rdef else None}}
    return out


def grade(p):
    """Letter grade for the Edge pick's win chance (same scale as the rest of the app)."""
    return next(g for cut, g in GRADES if 100 * p >= cut)


# ---------------- factors (shared by the fit and the live board) ----------------
# Offense and defense weighed separately (Rick 2026-12-03, research/defense-weight): points allowed and points scored,
# offense and defense success rate each get their own weight instead of one net point differential / success rate.
BASE_MARGIN_F = ['off_pts', 'def_pts', 'off_sr', 'def_sr', 'qb', 'wrcbout', 'qbout', 'takeaways', 'deftd', 'startout']
BASE_TOTAL_F = ['pts', 'epa_r', 'pace', 'qbs', 'qbout2', 'wind', 'cold', 'dome', 'wrteout', 'post', 'era']
# Rick 2026-12-10 scenarios that helped this season and the last two (research/edge-no-odds)
MARGIN_F = BASE_MARGIN_F + ['qbxpd', 'dbu', 'hot', 'thu_x', 'luck', 'pm_top', 'elo', 'young', 'ngs_ttt', 'ngs_aggr',
                             'qbrec', 'newfill', 'talent']
TOTAL_F = BASE_TOTAL_F + ['hot2', 'rm_rush', 'rz_t']
LAB_X = ('pay', 'elo_lf', 'bye', 'alt')      # extra inputs only the Test tab's versions have weights for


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
    # scenarios (Rick 2026-12-10): missing -> 0 (no effect)
    g = lambda k: x.get(k) or 0
    f['qbxpd'] = x['qb_h'] * g('pdef_a') - x['qb_a'] * g('pdef_h')       # QB vs the pass defense he faces
    f['dbu'] = int(g('dl_a') >= 2) - int(g('dl_h') >= 2)                # their D banged up
    f['hot'] = g('hot_h') - g('hot_a'); f['hot2'] = g('hot_h') + g('hot_a')
    f['thu_x'] = g('thu') * (f['off_pts'] + f['def_pts'])               # Thursday games play closer
    f['luck'] = g('luck_h') - g('luck_a')                               # close-game record so far
    f['rm_rush'] = (x['rmr'] - RM_MU) if x.get('rmr') is not None else 0.0
    yq = lambda k: int(x.get(k) is not None and x[k] < YOUNG_QB)
    f['young'] = yq('qbn_a') - yq('qbn_h')                              # young QB starting (fewer wins than stats say)
    f['elo'] = g('elo')                                                  # Elo rating, home minus away
    f['pm_top'] = g('mt_a') - g('mt_h')                                  # biggest missing offensive playmaker
    f['qbrec'] = rec_value(x.get('rec_h')) - rec_value(x.get('rec_a'))   # starting QBs' career win-loss records
    f['newfill'] = g('nf_h') - g('nf_a')                                 # missing starters replaced by a new player
    f['talent'] = g('tl_h') - g('tl_a')                                  # position x (injured starter - his fill-in)
    # NFL Next Gen Stats of the starting QBs, home minus away (missing -> 0, no effect)
    nh, na = x.get('ngs_h'), x.get('ngs_a')
    f['ngs_ttt'] = nh[0] - na[0] if nh and na else 0.0
    f['ngs_aggr'] = nh[1] - na[1] if nh and na else 0.0
    f['rest'] = g('rest_a') - g('rest_h')                                # points off for resting healthy starters
    for k in LAB_X:                                                      # Test tab only (engine/lab.py); the Edge never weighs them
        f[k] = g(k)
    f['rz_t'] = h.get('orz', .2) + h.get('drz', .2) + a.get('orz', .2) + a.get('drz', .2)   # red-zone TD rates (total)
    return f


def predict(M, f):
    """Home margin, total, and their spreads (sd) from the linear models in M."""
    mm = M['margin']; tt = M['total']
    margin = mm['b0'] + sum(mm['w'][k] * f[k] for k in mm['w'])
    margin += mm.get('home', 0) * (f['home'] - 1)          # intercept already holds home field
    margin += f.get('rest') or 0          # points, not a learned weight (engine/rest.py)
    total = tt['b0'] + sum(tt['w'][k] * f[k] for k in tt['w'])
    return margin, mm['sd'], total, tt['sd']


def Phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


# ---------------- live: daily build + per-run board ----------------
def build(season):
    """Team to-date numbers and QB values from the cached nflverse files -> state/edge_state.json."""
    import pandas as pd
    from .fetch import read_csv
    d = os.path.join(C.CACHE, "nflverse")
    G = read_csv(os.path.join(d, "games.csv"))
    cols = ['game_id', 'season_type', 'posteam', 'defteam', 'epa', 'success', 'pass', 'rush', 'wp',
            'game_seconds_remaining', 'qb_epa', 'passer_player_id', 'qb_dropback', 'interception', 'fumble_lost',
            'touchdown', 'td_team', 'sack', 'qb_hit', 'passing_yards', 'rushing_yards', 'receiving_yards',
            'rusher_player_id', 'receiver_player_id', 'rusher_player_name', 'receiver_player_name', 'td_player_id',
            'return_touchdown', 'yardline_100']
    Ps = []
    for y in range(2021, season + 1):
        p = os.path.join(d, f"play_by_play_{y}.csv.gz")
        if os.path.exists(p):
            Ps.append(read_csv(p, usecols=cols))
    if G is None or not Ps:
        return None
    P = pd.concat(Ps)
    G14 = G[(G.season >= 2014) & (G.season <= season) & (G.game_type != 'PRE')]
    _, er = elo(G14, to_adj(G14, P))
    _, qrec, qvs = qb_records(real_starters(G14, P))
    G = G[(G.season >= season - 1) & (G.game_type != 'PRE')]
    T = team_games(G, P[P.game_id.str[:4].astype(int) >= season - 1])
    M = load_json(MODEL, {}) or {}
    td = ToDate(T, M.get('LG'))
    _, qnow, q0 = qb_values(P, G.set_index('game_id').gameday)
    _, qbn = qb_dropbacks(P, G.set_index('game_id').gameday)
    teams = sorted(set(T.team))
    far = "2100-01-01"
    ex = Extra(T)
    rm = {}
    for (ss, pair), v in ex.meet.items():
        if ss == season and v:
            rm["|".join(sorted(pair))] = float(v[-1][1])
    st = {"at": iso(), "season": season, "teams": {t: td.at(t, season, far) for t in teams},
          "extra": {t: ex.at(t, season, far) for t in teams}, "rematch": rm,
          "matchup": _safe(lambda: matchups(P, season), {}),
          "play": Playmakers(P[P.game_id.str[:4].astype(int) >= season - 1]).now(season),
          "qb": {k: round(v, 4) for k, v in qnow.items()}, "q0": round(q0, 4), "elo": elo_now(er, season),
          "qbrec": {q: v for q, v in qrec.items() if q in qnow}, "qbvs": _safe(lambda: qb_vs(P, qvs, season), {}),
          "players": _safe(lambda: player_ratings(d, season), {}),
          "qbn": qbn, "ngs": _safe(lambda: ngs_now(d, season, set(qnow)), {}),
          "lastGame": str(T.day.max())}
    save_json(FILE, st)
    return st


def qb_vs(P, qvs, season):
    """Shown only: {qb: {opponent: [w, l, t, dropbacks, EPA per dropback]}} for QBs who played this season or last.
    Record from 2014, plays from the play-by-play we keep (2021+)."""
    db = P[(P.qb_dropback == 1) & P.season_type.isin(['REG', 'POST']) & P.qb_epa.notna()]
    cur = set(db[db.game_id.str[:4].astype(int) >= season - 1].passer_player_id.dropna())
    db = db[db.passer_player_id.isin(cur)]
    pl = db.groupby(['passer_player_id', db.defteam.map(TM)]).qb_epa.agg(['size', 'mean'])
    out = {}
    for (q, o), r in pl.iterrows():
        w, l, t = (qvs.get(q) or {}).get(o) or (0, 0, 0)
        if w + l + t:
            out.setdefault(q, {})[o] = [w, l, t, int(r['size']), round(float(r['mean']), 3)]
    return out


def player_ratings(d, season):
    """{pfr player id: [career snaps, rating]} now: saved totals before this season + this season (engine/playerval.py)."""
    import pandas as pd
    b = load_json(SNAP_FILE, {}) or {}
    f = [os.path.join(d, x) for x in (f"snap_counts_{season}.csv.gz", f"stats_player_week_{season}.csv.gz", f"roster_{season}.csv")]
    if b.get("before") != season or "players" not in b or not all(map(os.path.exists, f)):
        return {}         # unknown: fill-ins are not judged
    sn, stats, ro = (pd.read_csv(x, low_memory=False) for x in f)
    ro = ro.dropna(subset=["pfr_id", "gsis_id"])
    ids, made = dict(zip(ro.pfr_id, ro.gsis_id)), PV.plays_made(stats[PV.STAT_COLS])
    R = PV.Ratings(b["players"], b["level"])
    for r in PV.prepare(sn, TM).itertuples():
        R.add(r.pfr_player_id, r.grp, season, r.n, made.get((ids.get(r.pfr_player_id), r.season, r.week), (0.0, 0.0)))
    out = {}
    for k, v in R.p.items():
        q = R.rate(k, v[4], season)
        out[k] = [int(v[0]), None if q is None else round(q, 2)]
    out["_new"] = {g: round(R.rate("", g, season), 2) for g in PV.POS_W}     # a player with no NFL snaps
    return out


def fill_ins(g, st, tables):
    """Who takes over for each missing starter (Out / Doubtful / inactive; QBs are handled on their own).
    Next man on the depth chart who is not out himself. [{team, pos, out, in, snaps, new, was, now, lost}]:
    "new" = under NEW_SNAPS career snaps, or nobody left on the depth chart; was / now = their ratings;
    lost = position weight x the drop. None = no data, never counted."""
    pv = st.get("players") or {}
    if not (tables or {}).get("backup_map") or not pv:
        return []
    gone = [i for i in g.get("injuries") or [] if i.get("status") in ("Out", "Doubtful")]
    names = {(i.get("team"), _nk(i.get("player"))) for i in gone}
    used, out = set(), []
    for i in gone:
        t, e = i.get("team"), starter_of(tables, i.get("team"), i.get("player"), i.get("short"))
        pos = (i.get("pos") or "").upper()
        if not i.get("starter") or not e or "next" not in e or pos in ("QB", "ST"):
            continue
        b = next((x for x in e["next"] if (t, _nk(x["name"])) not in names | used), None)
        if b:
            used.add((t, _nk(b["name"])))
        look = lambda p: pv.get(p, [0, pv.get("_new", {}).get(PV.group(pos))]) if p else [None, None]
        (_, was), (n, now) = look(e.get("pfr")), look(b.get("pfr")) if b else [None, None]
        known = was is not None and (b is None or now is not None)
        out.append({"team": t, "pos": i.get("pos"), "out": i.get("player"), "in": b and b["name"], "snaps": n,
                    "new": b is None or (n is not None and n < NEW_SNAPS), "was": was, "now": now,
                    "lost": round(PV.loss(PV.group(pos), was, now), 2) if known else None})
    return out


def ngs_now(d, season, qbs):
    """Next Gen Stats for every QB we have a value for: {passer id: [time to throw, aggressiveness]} plus '_mu'."""
    from .fetch import read_csv
    p = os.path.join(d, "ngs_passing.csv.gz")
    pa = read_csv(p) if os.path.exists(p) else None
    if pa is None or not len(pa):
        return {}
    n = NGS(pa)
    out = {q: [round(float(v), 4) for v in n.at(q, season + 1, 0)] for q in qbs if q in n.by}
    out["_mu"] = [round(float(v), 4) for v in n.mu]
    return out


def _safe(fn, dflt):
    try:
        return fn()
    except Exception as ex:   # info only: never break the Edge build
        soft_fail("Edge matchup info", ex)
        return dflt


def _inj_counts(g, t):
    c = {"qb": 0, "wr": 0, "cb": 0, "te": 0, "all": 0, "def": 0}
    for i in g.get("injuries") or []:
        if i.get("team") != t or not i.get("starter") or i.get("status") not in ("Out", "Doubtful"):
            continue
        c["all"] += 1
        pos = (i.get("pos") or "").upper()
        if pos == "QB": c["qb"] = 1
        elif pos == "WR": c["wr"] += 1
        elif pos in ("CB", "DB"): c["cb"] += 1
        elif pos == "TE": c["te"] += 1
        if pos in DEF_POS: c["def"] += 1
    return c


def game_edge(g, st, M, season, post=False, f=None, tables=None, each=True):
    """Edge numbers and the three bets for one board game. None when we lack the team numbers.
    f: ready-made factors (used to rebuild past games for the tracker). each: also work out what every injured
    starter costs, by running the game again as if he played."""
    tms = st.get("teams") or {}
    home, away = g.get("home"), g.get("away")
    qbs = g.get("qbs") or {}
    if g.get("inactives"):   # game-day inactives count as Out, late scratches included (engine/inactives.py)
        from .inactives import merged_injuries
        g = {**g, "injuries": merged_injuries(g, tables)}
    ih, ia = _inj_counts(g, home), _inj_counts(g, away)
    fills = fill_ins(g, st, tables)
    nf = lambda t: sum(1 for x in fills if x["team"] == t and x["new"])
    tl = lambda t: sum(x["lost"] or 0.0 for x in fills if x["team"] == t)
    play = st.get("play") or {}
    top = {}
    for i in g.get("injuries") or []:
        if i.get("status") in ("Out", "Doubtful") and (i.get("pos") or "").upper() != "QB":
            v = play.get(stat_key(tables, i.get("team"), i.get("player"), i.get("short")), 0.0)
            if v > top.get(i.get("team"), (0, None))[0]:
                top[i.get("team")] = (v, i.get("player"))
    if f is not None:
        return _bets(g, M, f, home, away, qbs, ih, ia)
    if home not in tms or away not in tms or not M.get("margin"):
        return None
    def qbv(t):
        """No starter known yet: None. A named starter with no NFL plays (often no id either): the new-QB value, as in edge_fit."""
        q = qbs.get(t) or {}
        return st["qb"].get(q.get("id"), st.get("q0", 0.0)) if q.get("id") or q.get("qb") else None
    qh, qa = qbv(home), qbv(away)
    if qh is None or qa is None:
        return None
    w = g.get("weather") or {}
    xe = st.get("extra") or {}
    eh, ea = xe.get(home) or {}, xe.get(away) or {}
    x = dict(pdef_h=eh.get("pdef"), pdef_a=ea.get("pdef"), luck_h=eh.get("luck"), luck_a=ea.get("luck"),
             hot_h=eh.get("hot"), hot_a=ea.get("hot"), dl_h=ih["def"], dl_a=ia["def"], thu=_thursday(g.get("kickoff")),
             rmr=(st.get("rematch") or {}).get("|".join(sorted((home, away)))),
             mt_h=top.get(home, (0, None))[0], mt_a=top.get(away, (0, None))[0],
             qbn_h=_qbn(st, qbs, home), qbn_a=_qbn(st, qbs, away),
             ngs_h=_ngs(st, qbs, home), ngs_a=_ngs(st, qbs, away),
             rec_h=_rec(st, qbs, home), rec_a=_rec(st, qbs, away), nf_h=nf(home), nf_a=nf(away), tl_h=tl(home), tl_a=tl(away),
             elo=(lambda e: e[home] - e[away] if home in e and away in e else None)(st.get("elo") or {}),
             qb_h=qh, qb_a=qa, qbout_h=ih["qb"], qbout_a=ia["qb"], wr_h=ih["wr"], wr_a=ia["wr"], cb_h=ih["cb"], cb_a=ia["cb"],
             te_h=ih["te"], te_a=ia["te"], so_h=ih["all"], so_a=ia["all"], neutral=bool(g.get("neutral")), dome=bool(g.get("indoor")),
             wind=w.get("windMax"), temp=w.get("tempMin"), post=post, season=season)
    rs = g.get("rest") or {}
    x["rest_h"], x["rest_a"] = ((rs.get(t) or {}).get("pts") for t in (home, away))
    if st.get("more"):      # Test tab: its extra inputs for this game
        x.update(st["more"](g))
    f = factors(tms[home], tms[away], x)
    out = _bets(g, M, f, home, away, qbs, ih, ia)
    if fills and each:
        m0 = predict(M, f)[0]
        for r in fills:
            inj = [i for i in g["injuries"] if (i.get("team"), i.get("player")) != (r["team"], r["out"])]
            y = game_edge({**g, "injuries": inj, "inactives": None}, st, M, season, post=post, tables=tables, each=False)
            r["pts"] = round((m0 - y["_m"]) * (1 if r["team"] == home else -1), 1)
        out["fill"] = sorted(fills, key=lambda r: r["pts"])
    if not each:
        out["_m"] = predict(M, f)[0]
        return out
    qc = [c for t, o, s in ((away, home, 'a'), (home, away, 'h')) if (c := qb_change(st, M, tms, x, qbs, t, o, s, out["margin"]))]
    if qc:
        out["qbIn"] = qc
    sc = [i for i in g.get("injuries") or [] if i.get("scratch") and i.get("starter")]
    if sc:
        out["notes"].append("Late scratch: " + ", ".join(f'{i["team"]} {i["player"]} ({i["pos"]})' for i in sc))
    for t in (home, away):
        v, nm = top.get(t, (0, None))
        if v >= PLAYMAKER_NOTE and nm:
            out["notes"].append(f"{t} missing playmaker: {nm}")
    for t in (home, away):
        if (rs.get(t) or {}).get("pts"):
            out["notes"].append(f"{t} rest risk: {rs[t]['pts']:g} points off")
    if g.get("inactives"):
        out["inactivesIn"] = True
    mu = st.get("matchup") or {}
    if home in mu and away in mu:
        out["matchup"] = {away: mu[away], home: mu[home]}
        ml = matchup_lines(g, mu, home, away)
        if ml:
            out["mlines"] = ml
    return out


def qb_change(st, M, tms, x, qbs, t, opp, s, margin):
    """Shown on the card when a team's most-used QB this season isn't starting: who is, his record, his play, this
    opponent, and what the switch does to the Edge's margin (same game run again with the usual QB)."""
    q = qbs.get(t) or {}
    u = q.get("usual") or {}
    if not q.get("qb") or not u.get("id") or u["id"] == q.get("id"):
        return None
    uq = {t: {"id": u["id"], "qb": u["qb"]}}
    y = {**x, f"qb_{s}": st["qb"].get(u["id"], st.get("q0", 0.0)), f"qbn_{s}": _qbn(st, uq, t), f"ngs_{s}": _ngs(st, uq, t),
         f"rec_{s}": _rec(st, uq, t), f"so_{s}": x[f"so_{s}"] - x[f"qbout_{s}"], f"qbout_{s}": 0}
    home, away = (t, opp) if s == 'h' else (opp, t)
    m = predict(M, factors(tms[home], tms[away], y))[0]
    pd = {k: v.get("pdef") for k, v in (st.get("extra") or {}).items() if v.get("pdef") is not None}
    vals = st.get("qb") or {}
    w, n = (st.get("qbrec") or {}).get(q.get("id")) or (0, 0)
    return {"team": t, "opp": opp, "qb": q["qb"], "usual": u["qb"], "starts": n, "wins": w,
            "play": round(vals[q["id"]], 3) if q.get("id") in vals else None,
            "usualPlay": round(vals[u["id"]], 3) if u["id"] in vals else None,
            "vs": ((st.get("qbvs") or {}).get(q.get("id")) or {}).get(opp),
            "oppPass": 1 + sum(1 for v in pd.values() if v < pd[opp]) if opp in pd else None,
            "pts": round((margin - m) * (1 if s == 'h' else -1), 1)}


COVER = {"WR": ("CB", "S"), "TE": ("S", "LB")}     # who usually covers each target type
INJ_SHOW = ("Out", "Doubtful", "Questionable")


def _nk(n):
    return "".join(ch for ch in str(n or "").lower() if ch.isalpha())


def matchup_lines(g, mu, home, away):
    """Info only (Rick 2026-12-12): each team's top WR and TE vs the defense covering them, sorted so the biggest
    weak spots come first (gap = defense rank vs that position - player's rank, scaled to 32). Flags the player
    if he is on the injury report and the other team's starting cover men (CB/S for WRs, S/LB for TEs) who are."""
    inj = [i for i in g.get("injuries") or [] if i.get("status") in INJ_SHOW]
    out = []
    for o, d in ((away, home), (home, away)):
        x, y = mu.get(o) or {}, (mu.get(d) or {}).get("def") or {}
        for pos in ("WR", "TE"):
            p = x.get(pos.lower() + "1")
            dr = y.get(pos)
            if not p or dr is None:
                continue
            pr = max(1, round(p["rank"] * 32 / max(p["of"], 1)))     # player rank on a 1-32 scale like the defense
            me = next((i for i in inj if i.get("team") == o and _nk(i.get("player")) == _nk(p["name"])), None)
            cov = [f'{i["pos"]} {i.get("short") or i["player"]} ({i["status"]})' for i in inj
                   if i.get("team") == d and i.get("starter") and (i.get("pos") or "").upper() in COVER[pos]]
            out.append({"off": o, "def": d, "pos": pos, "name": p["name"], "rank": p["rank"], "of": p["of"],
                        "ypg": p["ypg"], "drank": dr, "gap": dr - pr,
                        "inj": me["status"] if me else None, "dinj": cov})
    out.sort(key=lambda r: -r["gap"])
    return out


def _qbn(st, qbs, t):
    """Starter's career dropbacks (None if we don't know who starts or the state predates this number)."""
    q = qbs.get(t) or {}
    qid = q.get("id")
    if not (qid or q.get("qb")) or "qbn" not in st:      # named but no id: he has never played, so 0
        return None
    return st["qbn"].get(qid, 0)


def _ngs(st, qbs, t):
    """Starter's Next Gen Stats (league average for a QB with none; None if the state predates them)."""
    ng = st.get("ngs") or {}
    q = qbs.get(t) or {}
    qid = q.get("id")
    if not (qid or q.get("qb")) or "_mu" not in ng:
        return None
    return ng.get(qid, ng["_mu"])


def _rec(st, qbs, t):
    """Starter's career (wins, starts); (0, 0) for a QB who has never started or when the state predates records."""
    return (st.get("qbrec") or {}).get((qbs.get(t) or {}).get("id"))


def _thursday(kick):
    """Thursday game in US Eastern time (nflverse's weekday), from the board's UTC kickoff."""
    if not kick:
        return 0
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        d = datetime.fromisoformat(str(kick).replace("Z", "+00:00"))
        return int(d.astimezone(ZoneInfo("America/New_York")).weekday() == 3)
    except Exception:
        return 0


def _bets(g, M, f, home, away, qbs, ih, ia):
    """Edge pick + grade, its margin and total, and spread / over-under picks against the book line (the line
    is only what we pick against; no odds are used anywhere)."""
    mg, msd, tot, tsd = predict(M, f)
    cal = (M.get("backtest") or {}).get("calib") or {}
    def C_(k, p):   # tested chance: how often a stated chance really won in the walk-forward test
        c = cal.get(k)
        if not c: return p
        p = min(max(p, .01), .99); z = c["a"] + c["b"] * math.log(p / (1 - p))
        return 1 / (1 + math.exp(-z))
    ph = C_("Win/loss", Phi(mg / msd))
    pick, pc = (home, ph) if ph >= .5 else (away, 1 - ph)
    out = {"homeWin": round(100 * ph, 1), "score": {home: round(100 * ph), away: 100 - round(100 * ph)},
           "margin": round(mg, 1), "total": round(tot, 1), "pick": pick, "chance": round(100 * pc, 1), "grade": grade(pc),
           "bets": [{"type": "Win/loss", "pick": pick, "line": None, "chance": round(100 * pc, 1), "grade": grade(pc)}], "notes": []}
    for t, c in ((home, ih), (away, ia)):
        if c["qb"]:
            q = (qbs.get(t) or {}).get("qb")
            out["notes"].append(f"{t} QB out" + (f" — {q} starts" if q else ""))
        if c["wr"] + c["cb"] >= 2:
            out["notes"].append(f"{t} 2+ starting WR/CB out")
        if c.get("def", 0) >= 2:
            out["notes"].append(f"{t} D banged up ({c['def']} starters out)")
    # spread: the line is the home team's line in betting terms (+3 = home gets 3 points). The side is simply
    # where the Edge's own margin / total falls against the line (as in the backtest); "edge" = the Edge's number.
    # The book's own number (as in the backtest, and what can be bet), not our many-book line turned into points.
    sh = g["espnSpread"] if g.get("espnSpread") is not None else g.get("spreadHome")
    if sh is not None:
        t, ln, m = (home, sh, mg) if mg + sh >= 0 else (away, -sh, -mg)
        out["bets"].append({"type": "Spread", "pick": t, "line": round(ln, 1), "edge": round(m, 1)})
    tl = g.get("total")
    if tl is not None:
        out["bets"].append({"type": "Over/under", "pick": "Over" if tot >= tl else "Under", "line": tl, "edge": round(tot, 1)})
    return out


def for_board(board, games=None):
    """Adds g["edge"] to each pregame game (and next week's). Cheap: uses the daily edge_state."""
    st = load_json(FILE, {}) or {}
    M = load_json(MODEL, {}) or {}
    season = board.get("season")
    if not st.get("teams") or st.get("season") != season or not M:
        return
    from .stats import load_tables
    tables = load_tables() or {}
    for g in (games if games is not None else board.get("games") or []):
        if g.get("state") != "pre":
            continue
        try:
            e = game_edge(g, st, M, season, post=(board.get("week") or 0) >= 19, tables=tables)
        except Exception as ex:   # never break the board
            soft_fail(f"Edge {g.get('short')}", ex)
            e = None
        if e:
            e["at"] = iso()
            g["edge"] = e
    board["edgeInfo"] = {"backtest": M.get("backtest"), "builtAt": st.get("at"), "fitAt": M.get("fitAt")}
