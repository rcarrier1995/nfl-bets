"""The 3, 4, 5 and 6-team parlays at the top of Combos (Rick 2026-12-28: "I had Cleveland in several bets and they wiped me out").

  top   the most likely winners at every size, so the same strong teams are in all four
  mix   the same four sizes, spread out: no team, Lock or not, is in more than two of them while there are enough games
        (Rick, later that day: teams must not "get spread through multiple tickets too many times"; first version let Locks repeat)

Every game's leg is the Predictions favorite. The chance shown is the Predictions chance, multiplied. Info only: never changes
a pick, grade or call.

Behind the scenes (Rick 2026-12-28: "keep track of what parlays actually hit even if we didn't bet them", "find ways to improve
them every week", "most weight goes on this year"): RULES has every other way to pick the four, and POOLS counts EVERY possible
parlay from a kind of team. Neither is on screen. The two shown rules came from about 130 tried on 2018-26:
  top   ranked by the lower of the two chances: ahead of ranking by either one or by the average in 2026 and 2024-25
  mix   ranked by the average, both chances 55%+ first. Letting Locks repeat (mix-locks) hits more per ticket, but one upset sinks all four
16 weeks is few and 130 rules is many, so expect less than the 2026 numbers.

  python -m engine.parlays [data_dir]     backtest -> state/parlay_study.json (data: python -m engine.edge_fit --download)
  python -m engine.parlays report 2026    this season, every rule and pool, from the saved picks
"""
import collections
import itertools
import math
import os
import sys

from . import config as C, edgetrack as ET
from .fetch import iso, load_json, save_json
from .lab import A_MIN, WEIGHT

LOG = os.path.join(C.STATE, "parlay_log.json")
STUDY = os.path.join(C.STATE, "parlay_study.json")
SIZES = (3, 4, 5, 6)
FLOOR = 55       # percent: both chances of a spread-out leg must be at least this
MAX_USE = 2      # a spread-out team is in at most this many tickets


def mark(leg, edge_pick, edge_chance):
    """Adds what the Edge says. leg needs team and est (the Predictions chance)."""
    known = edge_pick is not None and edge_chance is not None
    e = None if not known else edge_chance if edge_pick == leg["team"] else 100 - edge_chance
    agree = known and edge_pick == leg["team"] and leg["est"] >= 50
    return {**leg, "edge": None if e is None else round(e, 1), "agree": agree, "lock": agree and min(e, leg["est"]) >= A_MIN}


def edge_of(l):
    return l["est"] if l["edge"] is None else l["edge"]      # no Edge number: go by Predictions alone


low = lambda l: min(l["est"], edge_of(l))
avg = lambda l: (l["est"] + edge_of(l)) / 2


def pool(legs, rank):
    """One leg per game: the Predictions favorite, best first."""
    best = {}
    for l in legs:
        if l["gameId"] not in best or l["est"] > best[l["gameId"]]["est"]:
            best[l["gameId"]] = l
    return sorted(best.values(), key=lambda l: -rank(l))


def top_set(legs, rank=low):
    p = pool(legs, rank)
    return {k: p[:k] for k in SIZES if len(p) >= k}


def mix_set(legs, rank=avg, floor=FLOOR, locks=True):
    """The first spread-out rule, compared behind the scenes: Locks repeat in every size, others at most twice."""
    p, used, out = pool(legs, rank), collections.Counter(), {}
    good = [l for l in p if l["agree"] and low(l) >= floor]
    for k in SIZES:
        if len(p) < k:
            break
        c = good if len(good) >= k else p[:k]
        turn = lambda l: 0 if locks and l["lock"] else used[l["gameId"]] if used[l["gameId"]] < MAX_USE else 9
        out[k] = sorted(c, key=lambda l: (turn(l), -rank(l)))[:k]
        used.update(l["gameId"] for l in out[k])
    return out


def cap_set(legs, sizes=SIZES):
    """The spread-out parlays and the Build a parlay button (docs/app.js spreadTickets, change both together): no team, Lock or not, in more than 2 tickets, or in
    both of 2 tickets. Tested 2018-26 on 8 mixes of sizes: a ticket hits a little less often than when Locks repeat (44 v 51%), the chance
    that at least one hits is the same (77 v 78%), and one upset sinks 2 tickets at most instead of nearly all. -> [tickets] by size"""
    p, used, out, seen, cap = pool(legs, avg), collections.Counter(), [], set(), 1 if len(sizes) == 2 else MAX_USE
    key = lambda t: frozenset(l["gameId"] for l in t)

    def turn(l):
        u, good = used[l["gameId"]], l["agree"] and low(l) >= FLOOR
        if u < cap and l["agree"]:
            return (0 if l["lock"] else u) if good else 10 + u
        return (20 if good else 30 if l["agree"] else 40) + u

    for k in sorted(sizes):
        if len(p) < k:
            continue
        order = sorted(p, key=lambda l: (turn(l), -avg(l)))
        swaps = (order[:i] + [x] + order[i + 1:k] for i in range(k - 1, -1, -1) for x in order[k:])
        t = next((t for t in itertools.chain([order[:k]], swaps) if key(t) not in seen), None)
        if t:
            seen.add(key(t))
            used.update(l["gameId"] for l in t)
            out.append(t)
    return out


def any_hits(tickets):
    """Chance at least one parlay hits (%), counting shared teams once (inclusion-exclusion)."""
    t, tot = list(tickets), 0.0
    for n in range(1, len(t) + 1):
        for sub in itertools.combinations(t, n):
            legs = {(l["gameId"], l["team"]): l["est"] / 100 for s in sub for l in s}
            tot += (-1) ** (n + 1) * math.prod(legs.values())
    return round(100 * tot, 1)


SETS = (("top", top_set), ("mix", lambda v: {len(t): t for t in cap_set(v)}))
RULES = SETS + (      # the rest is never shown; the weekly review compares them
    ("top-pred", lambda v: top_set(v, lambda l: l["est"])),
    ("top-edge", lambda v: top_set(v, edge_of)),
    ("top-avg", lambda v: top_set(v, avg)),
    ("top-value", lambda v: top_set(v, lambda l: avg(l) - .5 * (l.get("price") or l["est"]))),
    ("mix-pred", lambda v: mix_set(v, lambda l: l["est"])),
    ("mix-low", lambda v: mix_set(v, low)),
    ("mix-60", lambda v: mix_set(v, floor=60)),
    ("mix-locks", mix_set),
    ("mix-nolock", lambda v: mix_set(v, locks=False)),
)
POOLS = (             # every possible parlay from these teams counts, suggested or not
    ("all favorites", lambda l: True),
    ("both agree", lambda l: l["agree"]),
    ("they disagree", lambda l: not l["agree"]),
    ("locks (A+A)", lambda l: l["lock"]),
    ("both 60%+", lambda l: l["agree"] and low(l) >= 60),
    ("both 70%+", lambda l: l["agree"] and low(l) >= 70),
    ("Predictions 55-65%", lambda l: 55 <= l["est"] < 65),
    ("agree, home", lambda l: l["agree"] and l.get("home")),
    ("agree, road", lambda l: l["agree"] and not l.get("home")),
    ("Edge likes them more", lambda l: l["agree"] and l["edge"] > l["est"]),
)


# ---------------- live ----------------
def with_edge(legs, games):
    by = {g["id"]: g.get("edge") or {} for g in games or []}
    return [mark(l, by.get(l["gameId"], {}).get("pick"), by.get(l["gameId"], {}).get("chance")) for l in legs]


def cards(legs):
    from .topcombos import _card
    out = {}
    for name, fn in SETS:
        s = fn(legs)
        n = collections.Counter(l["gameId"] for t in s.values() for l in t)
        cs = [_card(t) for t in s.values()]
        for c in cs:
            for l in c["legs"]:
                l["uses"] = n[l["gameId"]]
        out[name] = {"cards": cs, "any": any_hits(s.values()) if s else None}
    return out


def replay(season, L, backtest):
    """{week: [legs]} for finished games, from the picks the Edge and Predictions records show."""
    from . import learning as LR
    edge = {}
    for r in ET._rows(season):
        x = ET.game_line(r)
        ch = next((b.get("chance") for b in r.get("bets") or [] if b.get("type") == "Win/loss"), None)
        edge[(r.get("week"), r["home"], r["away"])] = (x["pick"], ch or x["s"])
    weeks = {}
    for (w, h, a), p in LR.pred_rows(L, backtest).items():
        leg = {"gameId": f"{a}@{h}", "team": p["pick"], "est": p["chance"], "won": p["r"] == "W", "home": p["pick"] == h}
        weeks.setdefault(w, []).append(mark(leg, *edge.get((w, h, a), (None, None))))
    return weeks


def save_legs(row, games, legs):
    """Every game's favorite with its price, saved until its kickoff, so any way of picking can be checked later."""
    keep = row.setdefault("legs", {})
    for l in pool(legs, avg):
        if games.get(l["gameId"], {}).get("state") == "pre":
            keep[l["gameId"]] = {**{k: l[k] for k in ("gameId", "team", "est", "edge", "agree", "lock", "price", "plus") if k in l},
                                 "home": games[l["gameId"]].get("home") == l["team"]}
    for gid, l in keep.items():
        g = games.get(gid) or {}
        if g.get("state") == "post" and g.get("result"):
            l["won"] = g["result"].get("winner") == l["team"]


def track(board, now_cards, L, backtest, legs=()):
    """Each set is saved until its first game kicks off, then graded. -> the record and every week."""
    season, week = board.get("season"), board.get("week")
    lg = load_json(LOG, {}) or {}
    rows = lg.setdefault("weeks", {})
    games = {g["id"]: g for g in board.get("games") or []}
    row = rows.setdefault(f"{season}-{week}", {})
    pre = lambda gid: (games.get(gid) or {}).get("state") == "pre"
    for name, _ in SETS:
        old = row.get(name) or {}
        if now_cards[name]["cards"] and all(pre(g) for t in old.values() for g in t["games"]):
            row[name] = {str(c["size"]): {"teams": [l["team"] for l in c["legs"]], "games": [l["gameId"] for l in c["legs"]],
                                         "hit": c["hit"], "cost": c["cost"]} for c in now_cards[name]["cards"]}
        for t in (row.get(name) or {}).values():
            old_won = t.get("won") or [None] * len(t["teams"])
            t["won"] = [g["result"].get("winner") == tm if (g := games.get(gid)) and g.get("state") == "post" and g.get("result") else o
                        for gid, tm, o in zip(t["games"], t["teams"], old_won)]
    save_legs(row, games, legs)
    save_json(LOG, lg, compact=True)
    done = {int(k.split("-")[1]): r for k, r in rows.items() if k.startswith(f"{season}-") and any(r.get(n) for n, _ in SETS)}
    over = all(g.get("state") == "post" for g in games.values())
    for w, v in (replay(season, L, backtest) if L else {}).items():
        if w not in done and w is not None and (w < week or (w == week and over)):
            done[w] = {**graded(v, SETS), "rb": True}
    slim = lambda r: {**{n: {k: {x: t[x] for x in ("teams", "won", "cost") if x in t} for k, t in (r.get(n) or {}).items()} for n, _ in SETS},
                      **({"rb": True} if r.get("rb") else {})}
    started = lambda r: any(not pre(g) for n, _ in SETS for t in (r.get(n) or {}).values() for g in t.get("games") or [])
    weeks = [{"week": w, **slim(r)} for w, r in sorted(done.items(), reverse=True) if w != week or r.get("rb") or started(r)]
    return {"weeks": weeks, "record": record(weeks)}


def playing(board):
    """This week's saved parlays and combos that have kicked off, so the app can show their chance as the games go."""
    from . import topcombos as TC
    season, week = board.get("season"), board.get("week")
    on = {g["id"] for g in board.get("games") or [] if g.get("state") != "pre"}
    row = ((load_json(LOG, {}) or {}).get("weeks") or {}).get(f"{season}-{week}") or {}
    out = [{"kind": n, "hit": t.get("hit"), "legs": [{"gameId": g, "team": x} for g, x in zip(t["games"], t["teams"])]}
           for n, _ in SETS for t in (row.get(n) or {}).values()]
    rows = (load_json(TC.LOG, {}) or {}).get("rows") or {}
    out += [{"kind": r["kind"], "hit": r.get("hit"), "legs": r["legs"]} for k, r in sorted(rows.items()) if k.startswith(f"{season}-w{week}|")]
    return [c for c in out if any(l["gameId"] in on for l in c["legs"])]


def graded(legs, rules):
    return {n: {str(k): {"teams": [l["team"] for l in t], "won": [l["won"] for l in t],
                         **({"cost": cost(t)} if all(l.get("price") for l in t) else {})} for k, t in fn(legs).items()} for n, fn in rules}


def cost(t):
    c = math.prod(l["price"] / 100 for l in t) * 100
    return min(99.0, c * C.combo_markup(len(t), c))


def result(t):
    """True hit, False lost, None still alive."""
    return False if False in t["won"] else None if None in t["won"] else True


def record(weeks, rules=SETS):
    """[hit, played] by size, and the weeks where at least one hit."""
    out = {}
    for n, _ in rules:
        o = out[n] = {**{str(k): [0, 0] for k in SIZES}, "any": [0, 0]}
        for w in weeks:
            rs = {k: result(t) for k, t in w[n].items()}
            for k, r in rs.items():
                if r is not None:
                    o[k][0] += r; o[k][1] += 1
            if rs and (True in rs.values() or None not in rs.values()):
                o["any"][0] += True in rs.values(); o["any"][1] += 1
    return out


def build(board, L=None, backtest=None):
    from .topcombos import legs_for
    legs = {key: with_edge(legs_for(gl), gl) for key, gl in (("thisWeek", board.get("games")), ("nextWeek", board.get("nextWeek")))}
    res = {k: cards(v) for k, v in legs.items()}
    s = load_json(STUDY, {}) or {}
    return {**res, **track(board, res["thisWeek"], L, backtest, legs["thisWeek"]), "tested": s.get("periods") or []}


# ---------------- behind the scenes: every rule, and every possible parlay ----------------
def every(weeks, k):
    """{pool: [parlays that hit, all possible parlays]} of k teams, one week at a time."""
    out = {}
    for name, ok in POOLS:
        hit = tot = 0
        for legs in weeks:
            x = [l["won"] for l in pool(legs, avg) if ok(l)]
            hit += math.comb(sum(x), k)
            tot += math.comb(len(x), k)
        out[name] = [hit, tot]
    return out


def compare(weeks):
    """weeks: [[graded legs]]. Every rule's record and money back per $1 bet, and every possible 3 and 4-team parlay."""
    g = [graded(v, RULES) for v in weeks]
    back = {}
    for n, _ in RULES:
        x = [(100 / t["cost"]) * all(t["won"]) for w in g for t in w[n].values() if t.get("cost")]
        back[n] = round(sum(x) / len(x), 2) if x else None
    return {"weeks": len(weeks), "rules": record(g, RULES), "back": back, "every": {str(k): every(weeks, k) for k in (3, 4)}}


def report(season, L, backtest):
    """This season so far: picks and prices saved before kickoff, or replayed picks (no prices) for weeks from before that."""
    saved = {int(k.split("-")[1]): list((r.get("legs") or {}).values()) for k, r in ((load_json(LOG, {}) or {}).get("weeks") or {}).items()
             if k.startswith(f"{season}-")}
    old = replay(season, L, backtest)
    use = {w: saved[w] if len(saved.get(w) or []) >= len(v) and all("won" in l for l in saved[w]) else v for w, v in old.items()}
    b = load_json(os.path.join(C.DOCS_DATA, "board.json"), {}) or {}
    if b.get("season") == season and any(g.get("state") != "post" for g in b.get("games") or []):
        use.pop(b.get("week"), None)                                  # this week is not finished yet
    return compare([v for _, v in sorted(use.items())])


def study(D):
    """Every regular-season week since 2018 with 11+ games, chances from earlier seasons' weights only, closing prices."""
    import pandas as pd
    from . import both_study as BS, edge_fit as F
    from .fetch import read_csv
    R, _ = F.rows(*F.load(D), save_base=False)
    g = R[(R.season >= BS.FIRST) & R.spread.notna() & (R.result != 0)].sort_values("season", kind="stable")
    ch = BS.chances(R, exact=True)
    assert [c[0] for c in ch] == list(g.season) and [c[3] for c in ch] == list(g.result > 0)      # same games, same order
    ml = read_csv(os.path.join(D, "games.csv")).set_index("game_id")[["home_moneyline", "away_moneyline"]]
    prob = lambda m: -m / (100 - m) if m < 0 else 100 / (100 + m)
    weeks = collections.defaultdict(list)
    for (y, e, p, home), r in zip(ch, g.itertuples()):
        if r.post:
            continue
        h, a = (prob(m) if pd.notna(m) else None for m in ml.loc[r.game_id])
        fair = 100 * h / (h + a) if h and a else p
        leg = {"gameId": r.game_id, "team": "H" if p >= 50 else "A", "est": max(p, 100 - p), "won": (p >= 50) == home, "home": p >= 50,
               "price": fair if p >= 50 else 100 - fair}
        weeks[(y, r.week)].append(mark(leg, "H" if e >= 50 else "A", max(e, 100 - e)))
    last, out, sc = max(y for y, _ in weeks), [], collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    for key, label, lo, hi in (("thisYear", str(last), last, last), ("last2", f"{last - 2}–{last - 1}", last - 2, last - 1),
                               ("older", f"{BS.FIRST}–{last - 3}", BS.FIRST, last - 3)):
        c = compare([v for (y, _), v in weeks.items() if lo <= y <= hi and len(v) >= 11])
        out.append({"label": label, **c, **{n: c["rules"][n] for n, _ in SETS}})
        for n, r in c["rules"].items():
            for i, v in enumerate((sum(r[str(k)][0] / r[str(k)][1] for k in SIZES) / 4 * 100, 100 * r["any"][0] / r["any"][1], c["back"][n])):
                sc[n][i] += WEIGHT[key] * v
    save = [{k: p[k] for k in ("label", "weeks", "top", "mix")} for p in out]
    s = {"at": iso(), "periods": save, "detail": [{k: p[k] for k in ("label", "rules", "back", "every")} for p in out],
         "score": {n: {"hit": round(a, 1), "any": round(b, 1), "back": round(c, 2)} for n, (a, b, c) in sc.items()}}
    save_json(STUDY, s)
    return s


def show(c):
    for n, r in c["rules"].items():
        print(f"{n:11}", " ".join(f"{k}: {v[0]}/{v[1]}" for k, v in r.items()), " back per $1:", c["back"][n])
    for k, x in c["every"].items():
        for n, (h, t) in x.items():
            print(f"every {k}-team, {n:21} {h}/{t}", f"{100 * h / t:.0f}%" if t else "")


if __name__ == "__main__":
    if sys.argv[1:2] == ["report"]:
        show(report(int(sys.argv[2]), load_json(os.path.join(C.STATE, "learning.json"), {}), load_json(os.path.join(C.STATE, "backtest.json"), {})))
    else:
        s_ = study(sys.argv[1] if len(sys.argv) > 1 else os.path.join(C.CACHE, "edgefit"))
        for d_ in s_["detail"]:
            print("==", d_["label"]); show(d_)
        for n_, x_ in s_["score"].items():
            print(f"{n_:11}", x_)
