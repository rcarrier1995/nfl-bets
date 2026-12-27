"""How good every non-QB is, so an injury counts by position, by the player lost and by the man who fills in
(Rick 2026-12-27: "all injuries ... the impact of the position and the original player"; research/fill-in).

Rating = plays made per 60 snaps against others at his position (0 = average, +1 = clearly better, -0.5 = backup
level), this season most and each older season half, pulled toward backup level until he has played a few games.
  WR / TE / RB: yards / 10 + 6 per touchdown.  Defense: tackles, tackles for loss, sacks, QB hits, picks, passes
  defended, forced fumbles.  Offensive line has no free play stats: rated on career snaps only.
Cost of an injury = position weight x (his rating - his fill-in's rating). The backtest (edge_fit) and the live
Edge both use this file.
"""
import math

GROUP = {'T': 'OL', 'G': 'OL', 'C': 'OL', 'OT': 'OL', 'OG': 'OL', 'DE': 'DL', 'DT': 'DL', 'NT': 'DL', 'OLB': 'LB', 'ILB': 'LB',
         'MLB': 'LB', 'DB': 'CB', 'FS': 'S', 'SS': 'S', 'HB': 'RB', 'FB': 'RB'}
OFF, DEF = ('WR', 'TE', 'RB'), ('DL', 'LB', 'CB', 'S')
# set once from general football value, not tuned: receivers and pass rushers most, no position at zero
POS_W = {'WR': 1.5, 'DL': 1.25, 'OL': 1.0, 'LB': 1.0, 'CB': 1.0, 'S': 0.75, 'TE': 0.75, 'RB': 0.75}
DECAY, SHRINK_G, MIN_G, OL_FULL = 0.5, 4.0, 4.0, 3000.0
STARTER_CUT = 0.7       # share of snaps that makes a starter
CUT = {'RB': 0.5}         # most lead backs split time
NOBODY = -0.75          # no fill-in at the position
STAT_COLS = ['player_id', 'season', 'week', 'receiving_yards', 'rushing_yards', 'receiving_tds', 'rushing_tds', 'def_tackles_solo',
             'def_tackle_assists', 'def_tackles_for_loss', 'def_fumbles_forced', 'def_sacks', 'def_qb_hits', 'def_interceptions',
             'def_pass_defended']


def group(pos):
    return GROUP.get(pos, pos)


def plays_made(S):
    """{(gsis id, season, week): (offense points, defense points)} from nflverse weekly player stats."""
    S = S.fillna(0)
    o = (S.receiving_yards + S.rushing_yards) / 10 + 6 * (S.receiving_tds + S.rushing_tds)
    d = (S.def_tackles_solo + .5 * S.def_tackle_assists + 2 * S.def_tackles_for_loss + 4 * S.def_sacks + 1.5 * S.def_qb_hits
         + 5 * S.def_interceptions + 2 * S.def_pass_defended + 4 * S.def_fumbles_forced)
    return {k: v for k, v in zip(zip(S.player_id, S.season, S.week), zip(o, d))}


class Ratings:
    """Running totals per player (pfr id): [career snaps, plays made, games of 60 snaps, season last seen, position]."""
    def __init__(self, base=None, level=None):
        self.p = {k: list(v) for k, v in (base or {}).items()}
        self.level = {k: tuple(v) for k, v in (level or {}).items()}    # position -> (average, spread)

    def new_season(self):
        for g in OFF + DEF:
            a = [v[1] / v[2] for v in self.p.values() if v[4] == g and v[2] >= MIN_G]
            if len(a) > 30:
                m = sum(a) / len(a)
                self.level[g] = (m, math.sqrt(sum((x - m) ** 2 for x in a) / len(a)) or 1.0)

    def _at(self, pid, season):
        v = self.p.get(pid)
        if v is None:
            return 0, 0.0, 0.0
        d = DECAY ** max(season - v[3], 0)
        return v[0], v[1] * d, v[2] * d

    def snaps(self, pid):
        return int((self.p.get(pid) or [0])[0])

    def rate(self, pid, g, season):
        """Rating at position group g going into his next game; None for positions we don't rate."""
        car, val, n = self._at(pid, season)
        if g == 'OL':
            return min(car, OL_FULL) / OL_FULL * 1.5 - 0.75
        if g not in OFF + DEF:
            return None
        m, sd = self.level.get(g, (4.0, 3.0))
        return ((val + (m - .5 * sd) * SHRINK_G) / (n + SHRINK_G) - m) / sd

    def add(self, pid, g, season, snaps, made):
        car, val, n = self._at(pid, season)
        o = made[0] if g in OFF else made[1] if g in DEF else 0.0
        self.p[pid] = [car + int(snaps), val + float(o), n + snaps / 60, season, g]


def loss(g, starter, fill):
    """Position weight x how much worse the fill-in is (a better fill-in lowers it below 0)."""
    return POS_W.get(g, 0.0) * (starter - (NOBODY if fill is None else fill))


def prepare(sn, tm):
    """Snap-count rows with team, position group, share and count of offense/defense snaps, and played or not."""
    sn = sn[sn.game_type != 'PRE'].copy()
    sn['team'] = sn.team.map(tm)
    sn['pct'] = sn[['offense_pct', 'defense_pct']].max(axis=1)
    sn['n'] = sn[['offense_snaps', 'defense_snaps']].max(axis=1)
    sn['on'] = sn[['offense_pct', 'defense_pct', 'st_pct']].max(axis=1) > 0
    sn['grp'] = sn.position.map(group)
    return sn


def walk(sn, made, new_snaps, base_season):
    """Go through every week in order, knowing only what came before.
    sn: prepare() rows with 'gsis'. Returns ({(game_id, team): (new fill-ins, talent lost)}, Ratings as of the start of
    base_season). Missing starter = 70%+ of snaps (RB 50%+) in 2+ earlier games this season, not a QB, didn't play; his fill-in =
    the non-starter at his position with the most snaps that day."""
    R, heavy, out, base, cur = Ratings(), {}, {}, None, None
    for (ss, wk), x in sn.groupby(['season', 'week'], sort=True):
        if ss != cur:
            R.new_season(); cur = ss
            if ss == base_season:
                base = Ratings(R.p, R.level)
        for (gid, t), y in x.groupby(['game_id', 'team']):
            reg = {i: v[1] for i, v in heavy.setdefault((ss, t), {}).items() if v[0] >= 2}
            on = y[y.on].sort_values('pct', ascending=False)
            here, used, new, lost = set(on.pfr_player_id), set(), 0, 0.0
            subs = [(p, g) for p, g in zip(on.pfr_player_id, on.grp) if p not in reg]
            for i, g in reg.items():
                if i in here or g == 'QB':
                    continue
                b = next((p for p, q in subs if q == g and p not in used), None)
                if b is not None:
                    used.add(b)
                new += int(b is None or R.snaps(b) < new_snaps)
                r = R.rate(i, g, ss)
                if r is not None:
                    lost += loss(g, r, R.rate(b, g, ss) if b is not None else None)
            out[(gid, t)] = (new, lost)
        for r in x.itertuples():
            R.add(r.pfr_player_id, r.grp, ss, r.n, made.get((r.gsis, ss, wk), (0.0, 0.0)))
            if r.pct >= CUT.get(r.grp, STARTER_CUT):
                h = heavy[(ss, r.team)]
                h[r.pfr_player_id] = (h.get(r.pfr_player_id, (0, 0))[0] + 1, r.grp)
    return out, base
