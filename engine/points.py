"""Give a team points in a parlay (Rick 2026-12-29: "parlays could be a combination of over under, spread and win, whatever helps the odds").

"KC +7.5" pays if KC wins, or loses by 7 or less: Kalshi's "other team wins by over 7.5 points" contract, bought on the No side.
Tested on 2018-26 (python -m engine.points <data_dir> -> state/points_study.json), four parlays of 3, 4, 5 and 6 teams, Locks kept as
plain winners. Giving the other teams +7.5 made a parlay hit far more often for a smaller payout. It is safer, not better value: money
back per $1 was lower than plain winners in 2024-26 and a little higher in 2018-23.
Over/unders and the normal spread did not help: our picks there win about half the time.
The chance shown comes from how often teams with the same Predictions chance stayed within 7. Info only: never changes a pick or call.
"""
import math
import os
import re
import sys

from . import config as C
from .fetch import _get, cached, iso, load_json, save_json

PTS = 7.5
MAX_GAP = 6          # cents between buy and sell: a wider market has no real price
STUDY = os.path.join(C.STATE, "points_study.json")
URL = C.KALSHI_BASE + "/markets?series_ticker=KXNFLSPREAD&status=open&limit=1000"


def fetch():
    def go():
        out, cursor = [], ""
        for _ in range(4):
            d = _get(URL + (f"&cursor={cursor}" if cursor else ""))
            out += d.get("markets", [])
            cursor = d.get("cursor") or ""
            if not cursor:
                break
        return out
    return cached("spreads", "kalshi", go)


def index(markets):
    """{(game code, Kalshi team code): cents for that team's opponent +7.5}"""
    out = {}
    for m in markets or []:
        x = re.fullmatch(r"KXNFLSPREAD-(\w+)-([A-Z]+)\d+", m.get("ticker") or "")
        try:
            strike, bid, ask = float(m["floor_strike"]), 100 * float(m["yes_bid_dollars"]), 100 * float(m["yes_ask_dollars"])
        except (KeyError, TypeError, ValueError):
            continue
        if x and strike == PTS and m.get("status") in ("active", "open") and 0 < bid < ask < 100 and ask - bid <= MAX_GAP:
            out[x.groups()] = round(100 - bid, 1)
    return out


def chance(fair, curve):
    """Our chance (%) that a team with this win chance wins or loses by 7 or less. curve: [[win chance, chance], ...]"""
    if not curve or fair is None or not curve[0][0] <= fair <= 99:
        return None
    for (a, x), (b, y) in zip(curve, curve[1:]):
        if a <= fair <= b:
            return round(x + (y - x) * (fair - a) / (b - a), 1)
    return curve[-1][1]


def for_games(games, markets, curve):
    """c["plus"] on every favorite before kickoff that has a real price for it."""
    ix = index(markets)
    for g in games or []:
        T = [g["teams"]["away"], g["teams"]["home"]]
        for c, o in (T, T[::-1]):
            c.pop("plus", None)
            p = (o.get("ticker") or "").split("-")
            price, est = ix.get(tuple(p[1:])) if len(p) == 3 else None, chance(c.get("fair"), curve)
            # never "safer" than winning itself but cheaper: a price like that is stale
            if g.get("state") == "pre" and price and est and c.get("price") and c["price"] <= price <= 97:
                c["plus"] = {"pts": PTS, "price": price, "est": min(97.0, max(est, c["fair"]))}


def for_board(board):
    curve = (load_json(STUDY, {}) or {}).get("curve")
    d, stale = fetch()
    d = None if stale else d            # no fresh prices: the choice is switched off, never an old price
    for gl in (board.get("games"), board.get("nextWeek")):
        for_games(gl, d, curve)


# ---------------- the backtest ----------------
def study(D):
    import collections
    import numpy as np
    from . import both_study as BS, edge_fit as F, parlays as P
    R, _ = F.rows(*F.load(D), save_base=False)
    g = R[(R.season >= BS.FIRST) & R.spread.notna() & (R.result != 0)].sort_values("season", kind="stable")
    ch = BS.chances(R, exact=True)
    assert [c[0] for c in ch] == list(g.season)
    rows = []
    for (y, e, p, _), r in zip(ch, g.itertuples()):
        if not r.post:
            s = 1 if p >= 50 else -1
            rows.append((y, r.week, r.game_id, max(p, 100 - p), e if s > 0 else 100 - e, s * r.result, s * r.spread))
    x, m = np.array([r[3] for r in rows]), np.array([r[5] for r in rows])

    def near(at, hit, scale, v):
        k = np.exp(-.5 * ((v - at) / scale) ** 2)
        return float(100 * (k * hit).sum() / k.sum())
    curve = [[a, round(near(a, m > -PTS, 4, x), 1)] for a in range(50, 96, 5)]
    for i in range(1, len(curve)):                       # a better team is never less likely to stay close
        curve[i][1] = max(curve[i][1], curve[i - 1][1])
    line = np.array([r[6] for r in rows])
    fair = {s: (near(s, m > 0, 1.5, line), near(s, m > -PTS, 1.5, line)) for s in set(line)}      # fair prices, from the spread
    weeks = collections.defaultdict(list)
    for y, w, gid, p, e, mm, sp in rows:
        weeks[(y, w)].append({**P.mark({"gameId": gid, "team": "F", "est": p}, "F" if e >= 50 else "D", max(e, 100 - e)),
                              "win": (fair[sp][0], mm > 0), "plus": (fair[sp][1], mm > -PTS)})
    last, out = max(r[0] for r in rows), []
    for label, lo, hi in ((str(last), last, last), (f"{last - 2}–{last - 1}", last - 2, last - 1), (f"{BS.FIRST}–{last - 3}", BS.FIRST, last - 3)):
        use = [v for (y, _), v in weeks.items() if lo <= y <= hi and len(v) >= 11]
        row = {"label": label, "weeks": len(use)}
        for name in ("win", "plus"):
            h, back = collections.Counter(), 0
            for v in use:
                T = [[l["win" if l["lock"] else name] for l in t] for t in P.cap_set(v)]
                ok = [all(w for _, w in t) for t in T]
                h.update(str(len(t)) for t, k in zip(T, ok) if k)
                h["any"] += any(ok)
                for t, k in zip(T, ok):
                    c = 100 * math.prod(q / 100 for q, _ in t)
                    back += k * 100 / min(99, c * C.combo_markup(len(t), c)) / len(T)
            row[name] = {**{k: h[k] for k in ("3", "4", "5", "6", "any")}, "back": round(back / len(use), 2)}
        out.append(row)
    s = {"at": iso(), "pts": PTS, "curve": curve, "periods": out}
    save_json(STUDY, s)
    return s


if __name__ == "__main__":
    s_ = study(sys.argv[1] if len(sys.argv) > 1 else os.path.join(C.CACHE, "edgefit"))
    print(s_["curve"])
    for p_ in s_["periods"]:
        print(p_)
