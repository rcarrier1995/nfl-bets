"""Who still has something to play for (Rick 2026-12-27: catch teams that rest healthy starters).

Plays out the games left many times and seeds both conferences with the NFL's own tiebreak rules (head to head, division,
common games, conference, strength of victory, strength of schedule), so we know which teams' playoff seed can no longer
change, whatever happens in this game. No odds. Checked against the real seeds of every season 2002-25
(research/resting-starters)."""
import numpy as np

DIVS = {"AFC East": "BUF MIA NE NYJ", "AFC North": "BAL CIN CLE PIT", "AFC South": "HOU IND JAX TEN",
        "AFC West": "DEN KC LV LAC", "NFC East": "DAL NYG PHI WSH", "NFC North": "CHI DET GB MIN",
        "NFC South": "ATL CAR NO TB", "NFC West": "ARI LAR SF SEA"}
TEAMS = sorted(t for v in DIVS.values() for t in v.split())
IX = {t: i for i, t in enumerate(TEAMS)}
DIV = np.array([next(d for d, v in enumerate(DIVS.values()) if t in v.split()) for t in TEAMS])
CONF = DIV // 4
SAME_DIV = DIV[:, None] == DIV[None, :]
SAME_CONF = CONF[:, None] == CONF[None, :]


class _Sim:
    """One finished season: tie-break numbers for every team, and the seeding rules."""
    def __init__(self, V, N, pct, rec, pd):
        self.V, self.N, self.pct, self.rec, self.pd = V, N, pct, rec, pd

    def _share(self, i, opp):
        n = self.N[i, opp].sum()
        return self.V[i, opp].sum() / n if n else None

    def _common(self, grp):
        opp = [o for o in range(32) if all(self.N[i, o] for i in grp)]
        return opp if opp else None

    def _rounds(self, grp, wild):
        """Each tie-break in order: a score per team (None = doesn't apply)."""
        def h2h():
            if not wild:
                return [self._share(i, [o for o in grp if o != i]) for i in grp]
            if len(grp) == 2:
                return [self._share(grp[0], [grp[1]]), self._share(grp[1], [grp[0]])]
            s = []      # three or more: only a sweep counts
            for i in grp:
                v = [self._share(i, [o]) for o in grp if o != i]
                s.append(None if any(x is None for x in v) else 1 if min(v) == 1 else -1 if max(v) == 0 else 0)
            return [0 if x is None else x for x in s]

        def common():
            opp = self._common(grp)
            if not opp or (wild and min(self.N[i, opp].sum() for i in grp) < 4):
                return [None]
            return [self._share(i, opp) for i in grp]
        col = lambda k: (lambda: [self.rec[k][i] for i in grp])
        yield from ((h2h, col("conf"), common) if wild else (h2h, col("div"), common, col("conf")))
        yield from (col("sov"), col("sos"), lambda: [self.pd[i] for i in grp])

    def best(self, grp, wild):
        grp = list(grp)
        while len(grp) > 1:
            for r in self._rounds(grp, wild):
                s = r()
                if any(x is None for x in s):
                    continue
                m = max(s)
                keep = [i for i, x in zip(grp, s) if x >= m - 1e-9]
                if len(keep) < len(grp):
                    grp = keep
                    break       # fewer teams left: start again from the first rule
            else:
                break
        return grp[0]

    def order(self, teams, wild):
        """Best to worst. wild: between divisions, only each division's best team left is compared."""
        left, out = list(teams), []
        while left:
            m = max(self.pct[i] for i in left)
            top = [i for i in left if self.pct[i] >= m - 1e-9]
            if wild and len(top) > 1:
                top = [self.best([i for i in top if DIV[i] == d], False) for d in sorted({DIV[i] for i in top})]
            b = self.best(top, wild)
            out.append(b)
            left.remove(b)
        return out

    def seeds(self, n):
        """Seed 1..n per conference; 0 = missed the playoffs."""
        s = np.zeros(32, int)
        for c in (0, 1):
            win = [self.order(np.where(DIV == d)[0], False)[0] for d in range(4 * c, 4 * c + 4)]
            rest = [i for i in np.where(CONF == c)[0] if i not in win]
            for k, i in enumerate(self.order(win, True) + self.order(rest, True)[:n - 4]):
                s[i] = k + 1
        return s


def _sims(games, res):
    """games: [(home ix, away ix)], res: (sims, games) home result 1 / .5 / 0."""
    h, a = np.array([g[0] for g in games]), np.array([g[1] for g in games])
    N = np.zeros((32, 32))
    np.add.at(N, (h, a), 1); np.add.at(N, (a, h), 1)
    tot = N.sum(1)
    for r in res:
        V = np.zeros((32, 32))
        np.add.at(V, (h, a), r); np.add.at(V, (a, h), 1 - r)
        W = V.sum(1)
        with np.errstate(divide="ignore", invalid="ignore"):
            rec = {"div": (V * SAME_DIV).sum(1) / (N * SAME_DIV).sum(1), "conf": (V * SAME_CONF).sum(1) / (N * SAME_CONF).sum(1),
                   "sov": np.nan_to_num((V @ W) / (V @ tot)), "sos": (N @ W) / (N @ tot)}
            yield V, N, W / tot, rec


def outlook(games, n_seeds=7, ns=2000, seed=11, margin=None):
    """games: this regular season's [{h, a, res}] (res = home margin, None = not played).
    Returns {"seeds": (sims, 32) final seeds, "left": the unplayed games, "home": (sims, unplayed) 1 when the home team won}."""
    g = [x for x in games if x["h"] in IX and x["a"] in IX]
    pairs = [(IX[x["h"]], IX[x["a"]]) for x in g]
    left = [j for j, x in enumerate(g) if x["res"] is None]
    pd = np.zeros(32)
    for x, (h, a) in zip(g, pairs):
        if x["res"] is not None:
            pd[h] += x["res"]; pd[a] -= x["res"]
    base = np.array([0.0 if x["res"] is None else 1.0 if x["res"] > 0 else 0.5 if x["res"] == 0 else 0.0 for x in g])
    rng = np.random.default_rng(seed)
    res = np.tile(base, (ns if left else 1, 1))
    if left:
        res[:, left] = rng.integers(0, 2, (ns, len(left)))      # every result equally likely: what CAN happen, not what will
    S = np.array([_Sim(V, N, p, r, pd).seeds(n_seeds) for V, N, p, r in _sims(pairs, res)])
    return {"seeds": S, "left": [g[j] for j in left], "home": res[:, left]}


def stakes(o, home, away):
    """What this unplayed game changes for each side: {team: {"win": {seed: share}, "lose": {...}, "moves", "in", "locked"}}.
    moves = biggest change in the chance of any one seed (0 = this game changes nothing for them); locked = the seed
    that can no longer change at all (0 = out of the playoffs)."""
    j = next((k for k, x in enumerate(o["left"]) if x["h"] == home and x["a"] == away), None)
    if j is None:
        return {}
    hw, out = o["home"][:, j] == 1, {}
    for t, won in ((home, hw), (away, ~hw)):
        s = o["seeds"][:, IX[t]]
        d = [{int(k): float((s[m] == k).mean()) for k in np.unique(s)} for m in (won, ~won)]
        out[t] = {"win": d[0], "lose": d[1], "moves": max(abs(d[0][k] - d[1][k]) for k in d[0]),
                  "in": float((s > 0).mean()), "locked": int(s[0]) if (s == s[0]).all() else None}
    return out
