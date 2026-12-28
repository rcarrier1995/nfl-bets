"""The Locks tab (first called Test) and the tests that run silently behind it (Rick 2026-12-28).

The tab shows ONLY the grade combinations: games the Edge and Predictions BOTH grade A or B on the same team, split by pairing
("can we combine the a and b?"; "just show these combinations and do the other tests silently and only add what helps").
An A+ counts as an A. Below them, as its own group with its own record (Rick 2026-12-28): the Edge gives a C and Predictions a B
on the same team ("cb"). It is never counted in the Locks record. This is the only part that looks at Predictions, which uses the betting line.

Silent tests: ideas that were close but did not pass the Edge's own backtest pick every game here, saved before every kickoff
in state/lab_log.json, never on screen (`python -m engine.lab report 2026` prints their records). No odds, same as the Edge.
Nothing in this file changes the Edge, Predictions, Playoffs, combos or alerts.

Every version is the Edge plus one or more ideas, with weights learned the same way (engine/edge_fit.py):
  best    the mix that ranked first with this season counting most (WEIGHT)
  five    Rick's rule: last season only fills in until a team has played 5 games, then this season alone
  alt     home games in Denver's thin air (found online)
Backtested on every season since 2018 (state/lab_model.json "backtest"). Many versions were tried, so the best ones look
better than they are. Rick's rules (2026-12-28): "eliminate ideas that aren't giving an advantage over edge and prediction"
(ahead() below), "every week try new ideas", "do not repeat the same idea" (state/lab_tried.json has every idea ever tried).

  python -m engine.lab [data_dir]     refit every version (data: python -m engine.edge_fit --download)
To add an idea: check lab_tried.json, give it an input in inputs() + extras() (or its own team numbers like "five"), a line
in IDEAS and in lab_tried.json, refit.
"""
import os
import sys

from . import config as C, edge as E, edgetrack as ET
from .fetch import iso, load_json, save_json, soft_fail

MODEL = os.path.join(C.STATE, "lab_model.json")
FILE = os.path.join(C.STATE, "lab_state.json")
LOG = os.path.join(C.STATE, "lab_log.json")
TRIED = os.path.join(C.STATE, "lab_tried.json")
MAIN = "best"
WEIGHT = {"thisYear": .5, "last2": .35, "older": .15}      # Rick 2026-12-28: "current year carrying the most weight"
A_MIN, B_MIN = 75, 60    # percent: where an A and a B start
IDEAS = (    # id, name, one line, extra inputs, uses the 5-game rule
    ("best", "Best mix", "5-game rule and Denver", ("alt",), True),
    ("five", "5-game rule", "This season only, once a team has played 5 games", (), True),
    ("alt", "Denver altitude", "Extra home edge in thin air", ("alt",), False),
)
PAIRS = (("aa", "A + A"), ("ab", "A + B"), ("bb", "B + B"), ("both", "All together"), ("edge", "Edge alone"), ("pred", "Predictions alone"), ("cb", "C + B"))
SHOWN = ("aa", "ab", "bb", "both", "cb")        # the tab; the rest is only for comparing


# ---------------- the ideas' inputs, shared by the fit and the live board ----------------
def altitude(home, neutral):
    return int(home == "DEN" and not neutral)


# ---------------- fit ----------------
def inputs(D):
    """(Edge rows, 5-game-rule rows, {extra input: values}) for every game since 2015."""
    from . import edge_fit as F
    G, P, sn, inj = F.load(D)
    base, _ = F.rows(G, P, sn, inj, save_base=False)
    rule, _ = F.rows(G, P, sn, inj, blend="rule5", save_base=False)
    assert list(base.game_id) == list(rule.game_id)
    g = G.set_index("game_id")
    ex = {"alt": [altitude(h, g.location[i] == "Neutral") for i, h in zip(base.game_id, base.hteam)]}
    return base, rule, ex


def score(b):
    """One number to rank by: picks right, with this season counting half, the last two 35%, older seasons 15%."""
    return round(sum(w * b[k]["won"] for k, w in WEIGHT.items()), 2)


def ahead(b, *others):
    """Rick 2026-12-28: an idea stays only with more winners than the Edge AND Predictions this season, and no fewer than
    either over the last two."""
    return all(b["thisYear"]["won"] > o["thisYear"]["won"] and b["last2"]["won"] >= o["last2"]["won"] for o in others)


def pairs(edge, pred):
    """Which merged-grade lists a game is on. edge / pred: [pick, chance]. An Edge C
    with a Predictions B on the same team is "cb", never a Lock (210-108 since 2018; the other way around won only 56%)."""
    edge, pred = (x if x and None not in x else None for x in (edge, pred))
    e, p = (x if x and x[1] >= B_MIN else None for x in (edge, pred))
    out = [k for k, x in (("edge", e), ("pred", p)) if x]
    if e and p and e[0] == p[0]:
        out += ["both", ("bb", "ab", "aa")[(e[1] >= A_MIN) + (p[1] >= A_MIN)]]
    elif edge and p and not e and edge[0] == p[0] and p[1] < A_MIN:
        out.append("cb")
    return out


def pred_study(base):
    """Predictions rebuilt from the closing line on the same games, and the merged grades: won / games per period."""
    from . import both_study as BS
    c = BS.chances(base, exact=True)
    last = max(r[0] for r in c)
    side = lambda x: ["H", x] if x >= 50 else ["A", 100 - x]
    pct = lambda hits: {"won": round(100 * sum(hits) / len(hits), 1) if hits else None, "games": len(hits)}
    pred, merged = {}, {k: {} for k, _ in PAIRS}
    for b, lo, hi in (("thisYear", last, last), ("last2", last - 2, last - 1), ("older", BS.FIRST, last - 3)):
        n = [(side(e), side(p), "H" if home else "A") for y, e, p, home in c if lo <= y <= hi]
        pred[b] = pct([p[0] == w for _, p, w in n])
        for k in merged:
            merged[k][b] = pct([(p if k == "pred" else e)[0] == w for e, p, w in n if k in pairs(e, p)])
    pred["score"] = score(pred)
    return pred, merged


def fit(D):
    """Weights and walk-forward backtest for every version -> state/lab_model.json."""
    from . import edge_fit as F
    base, rule, ex = inputs(D)
    last = int(base.season.max())
    out = {"fitAt": iso(), "seasons": f"2015-{last}", "games": len(base), "edge": F.backtest(base), "versions": {}}
    out["edge"]["score"] = score(out["edge"])
    out["pred"], out["merged"] = pred_study(base)
    for vid, _, _, add, five in IDEAS:
        R = (rule if five else base).assign(**{k: ex[k] for k in add})
        mf = E.MARGIN_F + list(add)
        out["versions"][vid] = {**F.fit(R, last, mf), "backtest": F.backtest(R, mf=mf)}
        out["versions"][vid]["backtest"]["score"] = score(out["versions"][vid]["backtest"])
    save_json(MODEL, out)
    return out


# ---------------- live ----------------
def build(season):
    """The ideas' own team and player numbers, from the same daily files the Edge uses -> state/lab_state.json."""
    import pandas as pd
    from .fetch import read_csv
    d = os.path.join(C.CACHE, "nflverse")
    at = lambda f: os.path.join(d, f)
    G = read_csv(at("games.csv"))
    G = G[(G.season >= 2014) & (G.season <= season) & (G.game_type != "PRE")]
    pbp = [at(f"play_by_play_{y}.csv.gz") for y in range(2021, season + 1)]
    cols = ["game_id", "season_type", "posteam", "defteam", "epa", "success", "pass", "rush", "sack", "qb_hit", "fumble_lost", "interception",
            "touchdown", "td_team", "wp", "game_seconds_remaining", "yardline_100", "passing_yards", "rushing_yards", "receiving_yards",
            "passer_player_id", "rusher_player_id", "receiver_player_id"]
    P = pd.concat([read_csv(p, usecols=cols) for p in pbp[-2:] if os.path.exists(p)])
    T = E.team_games(G[G.season >= season - 1], P)
    td = E.ToDate(T, (load_json(E.MODEL, {}) or {}).get("LG"), blend="rule5")
    st = {"at": iso(), "season": season, "teams": {t: td.at(t, season, "2100-01-01") for t in sorted(set(T.team))}}
    save_json(FILE, st, compact=True)
    return st


def extras(g):
    """The extra inputs of one game, for engine/edge.py game_edge()."""
    return {"alt": altitude(g.get("home"), g.get("neutral"))}


def for_board(board, games):
    """g["lab"] on every pregame game: the best mix's pick in full, plus everyone's pick and chance ("v"), for the log."""
    es, st, M = (load_json(f, {}) or {} for f in (E.FILE, FILE, MODEL))
    season = board.get("season")
    if not es.get("teams") or es.get("season") != season or st.get("season") != season or not M.get("versions"):
        return
    from .stats import load_tables
    tables, more, post = load_tables() or {}, extras, (board.get("week") or 0) >= 19
    for g in games:
        if g.get("state") != "pre":
            continue
        try:
            v, main = {}, None
            for vid, _, _, _, five in IDEAS:
                s = {**es, "more": more, "matchup": {}, **({"teams": st["teams"]} if five else {})}
                e = E.game_edge(g, s, M["versions"][vid], season, post=post, tables=tables, each=vid == MAIN)
                if e:
                    v[vid] = [e["pick"], e["chance"]]
                    main = e if vid == MAIN else main
            if main:
                e, fair = g.get("edge") or {}, {c.get("team"): c.get("fair") for c in (g.get("teams") or {}).values()}
                if e.get("pick"):
                    v["edge"] = [e["pick"], e["chance"]]
                if len(fair) == 2 and None not in fair.values():
                    p = max(fair, key=fair.get); v["pred"] = [p, round(fair[p], 1)]
                g["lab"] = {**main, "v": v, "at": iso()}
        except Exception as ex:
            soft_fail(f"Test tab {g.get('short')}", ex)


def record(season):
    """Records on the games this tab saved before kickoff: every version next to the Edge and Predictions, and the merged grades."""
    out, a = {k: [0, 0] for k in ("edge", "pred", *(i[0] for i in IDEAS))}, {k: [0, 0] for k, _ in PAIRS}
    for r in ((load_json(LOG, {}) or {}).get("games") or {}).values():
        if r.get("season") != season or not (r.get("result") or {}).get("pick"):
            continue
        won, v = r["home"] if r["result"]["home"] > r["result"]["away"] else r["away"], r.get("v") or {}
        for vid in out:
            if vid in v:
                out[vid][0 if v[vid][0] == won else 1] += 1
        for k in pairs(v.get("edge"), v.get("pred")):
            a[k][0 if v["pred" if k == "pred" else "edge"][0] == won else 1] += 1
    return out, a


def pair(v):
    """aa / ab / bb when a game is a Lock, cb when it is in the C + B group, else None."""
    return next((k for k in pairs((v or {}).get("edge"), (v or {}).get("pred")) if k in ("aa", "ab", "bb", "cb")), None)


def locks(season, L, backtest):
    """This season's finished Locks and C + B games from week 1 on, (week, home, away) -> row, "just like the other tabs" (Rick 2026-12-28): the
    same picks and grades the Edge and Predictions records show, saved before kickoff or, for early weeks, rebuilt ("rb")."""
    from . import learning as LR
    pred, out = LR.pred_rows(L, backtest), {}
    for r in ET._rows(season):
        key = (r.get("week"), r["home"], r["away"])
        p, x = pred.get(key), ET.game_line(r)
        if not p or not x["pick"] or x["r"] not in ("W", "L") or p["pick"] != x["pick"]:
            continue
        k = {"AA": "aa", "AB": "ab", "BA": "ab", "BB": "bb", "CB": "cb"}.get(x["gr"][0] + (p["gr"] or "F")[0])
        if k:
            wl = next((b.get("chance") for b in r.get("bets") or [] if b.get("type") == "Win/loss"), None)
            out[key] = {"g": x["g"], "f": x["f"], "pick": x["pick"], "gr": k, "r": x["r"], "rb": bool(x["rb"] or p.get("rb")),
                        "kickoff": r.get("kickoff") or "", "v": {"edge": [x["pick"], wl or x["s"]], "pred": [p["pick"], p["chance"]]}}
    return out


def summary(board, L=None, backtest=None):
    """What the tab shows, and nothing else (Rick 2026-12-28: "just show these combinations and do the other tests silently"):
    the season's record by week (Locks and C + B apart), the older seasons' backtest, and g["lab"] = {pair, v: both picks} on the games that are Locks or C + B."""
    M = load_json(MODEL, {}) or {}
    bt = M.get("merged") or {}
    board["labInfo"] = {"seasons": (M.get("edge") or {}).get("seasons"),
                        "past": [{"id": k, "bt": {b: [x["won"], x["games"]] for b, x in (bt.get(k) or {}).items() if b != "thisYear"}} for k in SHOWN]}
    rows = locks(board.get("season"), L, backtest) if L else {}
    won = lambda l: [sum(x["r"] == r for x in l) for r in "WL"]

    def track(cb):      # the C + B group has its own record, never mixed into the Locks
        part, weeks = {k: x for k, x in rows.items() if (x["gr"] == "cb") == cb}, {}
        for (w, _, _), x in sorted(part.items(), key=lambda t: t[1]["kickoff"]):
            weeks.setdefault(w, []).append({k: x[k] for k in ("g", "f", "pick", "gr", "r", "rb")})
        return {"season": {"pick": won(part.values())}, "rebuilt": sum(x["rb"] for x in part.values()),
                "weeks": [{"week": w, "pick": won(weeks[w]), "list": weeks[w]} for w in sorted(weeks, reverse=True)]}
    board["labTrack"], board["cbTrack"] = track(False), track(True)
    for g in (board.get("games") or []) + (board.get("nextWeek") or []):
        v, done = (g.pop("lab", None) or {}).get("v"), rows.get((board.get("week"), g.get("home"), g.get("away")))
        if g.get("state") == "post" and done:
            g["lab"] = {"pair": done["gr"], "v": done["v"]}      # the same pick the record counts
        elif pair(v):
            g["lab"] = {"pair": pair(v), "v": {k: v[k] for k in ("edge", "pred")}}


def run(board, season, now, L=None, backtest=None):
    st, es = load_json(FILE, {}) or {}, load_json(E.FILE, {}) or {}
    # rebuilt whenever the Edge's own numbers are, so both always know the same games
    if st.get("season") != season or str(st.get("at") or "") < str(es.get("at") or ""):
        try:
            build(season)
        except Exception as e:      # keep the last good numbers
            soft_fail("test tab numbers", e)
    for_board(board, (board.get("games") or []) + (board.get("nextWeek") or []))
    ET.grade(board, LOG)
    s = ET.log(board, key="lab", file=LOG)
    if s.get("games") and not s.get("since"):
        s["since"] = iso(now); save_json(LOG, s)
    ET.attach(board, "lab", LOG)
    summary(board, L, backtest)


def report(season):
    """The silent tests' live records next to the Edge and Predictions, for the weekly review."""
    ideas, merged = record(season)
    for k, (w, l) in {**ideas, **merged}.items():
        print(f"{k:6} {w}-{l}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["report"]:
        report(int(sys.argv[2]))
        sys.exit()
    M_ = fit(sys.argv[1] if len(sys.argv) > 1 else os.path.join(C.CACHE, "edgefit"))
    for k_, b_ in [("edge", M_["edge"])] + [(k, v["backtest"]) for k, v in M_["versions"].items()]:
        print(f"{k_:6}", {x: (b_[x]["won"], b_[x]["brier"]) for x in ("thisYear", "last2", "older")})
