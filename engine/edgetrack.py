"""Edge tracker (Rick 2026-12-03: "track the progress for each game and each week, make adjustments and learn as we go").

Every run saves each pregame game's Edge (Edge Score, grade, spread and over/under picks) to state/edge_log.json,
overwriting it until kickoff, so the saved pick is the last one before the game (after the final injury news).
After the game it is graded from the board's final score: Edge pick right/wrong (by grade), and the spread and
over/under picks won/lost/push against the line. No odds and no money (Rick 2026-12-10).
Weeks before the live log are rebuilt by engine.edge_fit into state/edge_seed.json (marked rebuilt).
Summaries per week and season go to board["edgeTrack"] for the Edge tab, Learning tab and Monday recap.
Learning: "on track" compares how often Edge picks won with the chances it gave (this season counts most).
New weights (state/edge_candidate.json, refit every Tuesday) never go live by themselves: Rick OKs them.
Nothing is invented: a game without a saved pregame Edge or a final score is left out.
"""
import math, os
from . import config as C
from .fetch import soft_fail, load_json, save_json, iso

FILE = os.path.join(C.STATE, "edge_log.json")
CAND = os.path.join(C.STATE, "edge_candidate.json")
SEED = os.path.join(C.STATE, "edge_seed.json")
GRADES = ("A+", "A", "B", "C")


def _grade_of(r):
    """The pick's letter grade (older log rows have none: from the Edge Score)."""
    if r.get("grade"):
        return r["grade"]
    s = max((r.get("score") or {}).values() or [0])
    return "A+" if s >= 85 else "A" if s >= 75 else "B" if s >= 60 else "C"


def _week(g):
    k = str(g.get("key") or "")
    try:
        return int(k.split("|")[0].split("-w")[1])
    except Exception:
        return None


def log(board, games=None, key="edge", file=None):
    """key / file: the Test tab keeps its own picks (g["lab"]) in its own file (engine/lab.py)."""
    file = file or FILE
    st = load_json(file, {}) or {}
    gl = st.setdefault("games", {})
    season = board.get("season")
    for g in games if games is not None else (board.get("games") or []) + (board.get("nextWeek") or []):
        e = g.get(key)
        if g.get("state") != "pre" or not e or g.get("id") is None:
            continue
        old = gl.get(str(g["id"])) or {}
        if old.get("result"):
            continue
        gl[str(g["id"])] = {
            "season": season, "week": _week(g), "short": g.get("short"), "home": g.get("home"), "away": g.get("away"),
            "kickoff": g.get("kickoff"), "at": iso(), "score": e.get("score"), "margin": e.get("margin"),
            "total": e.get("total"), "grade": e.get("grade"),
            "bets": [{k: b.get(k) for k in ("type", "pick", "line", "chance", "edge")} for b in e.get("bets") or []],
            "changes": old.get("changes", 0) + (1 if old and old.get("score") != e.get("score") else 0)}
        if e.get("v"):
            gl[str(g["id"])]["v"] = e["v"]
    save_json(file, st)
    return st


def _grade_bet(b, home, away, hs, as_):
    """'W', 'L' or 'P' for a spread or over/under pick against its line."""
    if b["type"] == "Spread":
        m = (hs - as_) if b["pick"] == home else (as_ - hs)
        x = m + b["line"]
    else:
        x = (hs + as_ - b["line"]) * (1 if b["pick"] == "Over" else -1)
    return "P" if abs(x) < 1e-9 else "W" if x > 0 else "L"


def grade_row(r, hs, as_):
    fav = max(r["score"], key=r["score"].get) if r.get("score") else None
    win = r["home"] if hs > as_ else r["away"] if as_ > hs else None
    res = {"home": hs, "away": as_, "pick": None if win is None else ("W" if fav == win else "L"), "bets": {}}
    for b in r.get("bets") or []:
        if b.get("type") in ("Spread", "Over/under") and b.get("line") is not None:
            res["bets"][b["type"]] = {"o": _grade_bet(b, r["home"], r["away"], hs, as_)}
    return res


def _finals_from_csv(gl):
    """Back-up finals from nflverse games.csv (its 'espn' column is the ESPN game id) for logged games
    that left the board before a run saw them final."""
    out = []
    try:
        import pandas as pd
        G = pd.read_csv(os.path.join(C.CACHE, "nflverse", "games.csv"), low_memory=False, usecols=["espn", "home_score", "away_score", "result"])
        G = G[G.result.notna() & G.espn.notna()]
        by = {str(int(e)): (h, a) for e, h, a in zip(G.espn, G.home_score, G.away_score)}
        for gid, r in gl.items():
            if not r.get("result") and gid in by:
                h, a = by[gid]
                out.append({"id": gid, "state": "post", "detail": "Final", "score": {"home": h, "away": a}})
    except Exception as e:
        print("edge finals from csv failed:", e)
    return out


def grade(board, file=None):
    file = file or FILE
    st = load_json(file, {}) or {}
    gl = st.get("games") or {}
    n = 0
    on_board = {str(g.get("id")) for g in board.get("games") or []}
    extra = [x for x in _finals_from_csv(gl) if x["id"] not in on_board]
    for g in (board.get("games") or []) + extra:
        r = gl.get(str(g.get("id")))
        if not r or r.get("result") or g.get("state") != "post":
            continue
        sc = g.get("score") or {}
        hs, as_ = sc.get("home"), sc.get("away")
        if hs is None or as_ is None or not g.get("detail", "").lower().startswith("final"):
            continue
        r["result"] = grade_row(r, float(hs), float(as_)); r["gradedAt"] = iso(); n += 1
    if n:
        save_json(file, st)
    return st


def tally(rows):
    out = {"games": 0, "pick": [0, 0], "grades": {g: [0, 0] for g in GRADES},
           "types": {k: [0, 0] for k in ("Spread", "Over/under")}, "exp": 0.0}
    for r in rows:
        res = r["result"]; out["games"] += 1
        if res.get("pick"):
            j = 0 if res["pick"] == "W" else 1
            out["pick"][j] += 1; out["grades"][_grade_of(r)][j] += 1
            out["exp"] += max(r["score"].values()) / 100 if r.get("score") else 0
        for k, b in (res.get("bets") or {}).items():
            if k in out["types"] and b.get("o") in ("W", "L"):
                out["types"][k][0 if b["o"] == "W" else 1] += 1
    out["exp"] = round(out["exp"], 1)
    return out


def learned(season_t):
    """One plain line: are Edge picks winning about as often as the Edge said?"""
    w, l = season_t["pick"]; n = w + l
    if n < 20:
        return f"Edge picks {w}-{l} so far: too few games to judge."
    exp = season_t["exp"]; sd = math.sqrt(max(n * (exp / n) * (1 - exp / n), 1e-9))
    z = (w - exp) / sd
    pct, ep = round(100 * w / n), round(100 * exp / n)
    if z <= -2:
        return f"Edge picks won {pct}% vs the {ep}% it expected: off track. I'll re-test the weights before trusting it."
    if z >= 2:
        return f"Edge picks won {pct}% vs the {ep}% it expected: better than expected (could be luck)."
    return f"Edge picks won {pct}% vs the {ep}% it expected: on track."


def _rows(season):
    """Graded games this season: live-logged ones, plus rebuilt ones (state/edge_seed.json) for games not logged live."""
    live = {k: r for k, r in ((load_json(FILE, {}) or {}).get("games") or {}).items() if not r.get("rebuilt")}
    seed = (load_json(SEED, {}) or {}).get("games") or {}
    allr = {**{k: r for k, r in seed.items() if k not in live}, **live}
    return [r for r in allr.values() if r.get("season") == season and r.get("result")]


def game_line(r):
    """One graded game for the week-by-week list."""
    res = r["result"]; bt = res.get("bets") or {}
    return {"g": r["short"], "pick": max(r["score"], key=r["score"].get) if r.get("score") else None,
            "s": max(r["score"].values()) if r.get("score") else None, "gr": _grade_of(r),
            "f": f'{r["away"]} {res["away"]:.0f}-{res["home"]:.0f} {r["home"]}', "r": res.get("pick"),
            "sp": (bt.get("Spread") or {}).get("o"), "ou": (bt.get("Over/under") or {}).get("o"), "rb": bool(r.get("rebuilt"))}


def summary(board):
    season = board.get("season")
    rows = _rows(season)
    weeks = sorted({r["week"] for r in rows if r.get("week") is not None})
    wk = [{"week": w, **tally([r for r in rows if r.get("week") == w]),
           "list": [game_line(r) for r in sorted([r for r in rows if r.get("week") == w], key=lambda r: r.get("kickoff") or "")]} for w in weeks]
    sea = tally(rows)
    last = weeks[-1] if weeks else None
    out = {"season": sea, "weeks": wk[::-1], "learned": learned(sea), "lastWeek": last,
           "rebuilt": sum(1 for r in rows if r.get("rebuilt"))}
    cand = load_json(CAND, {}) or {}
    if newer(cand):
        out["candidate"] = {"fitAt": cand["fitAt"], "flips": cand.get("_flips"), "note": cand.get("_note")}
    board["edgeTrack"] = out
    return out


def newer(cand):
    """Only weights learned after the live ones are a candidate (a live refit replaces an older candidate)."""
    from . import edge as ED
    return str(cand.get("fitAt") or "") > str((load_json(ED.MODEL, {}) or {}).get("fitAt") or "")


def candidate_flips(board):
    """How many of this week's Edge picks / Leans the newest (not yet approved) weights would change."""
    from . import edge as ED
    cand = load_json(CAND, {}) or {}
    st = load_json(ED.FILE, {}) or {}
    if not cand.get("margin") or not newer(cand) or not st.get("teams"):
        return
    from .stats import load_tables
    tables = load_tables() or {}
    n = flips = 0
    for g in board.get("games") or []:
        if g.get("state") != "pre" or not g.get("edge"):
            continue
        e2 = ED.game_edge(g, st, cand, board.get("season"), post=(board.get("week") or 0) >= 19, tables=tables)
        if not e2:
            continue
        n += 1
        a, b = g["edge"]["score"], e2["score"]
        flips += (max(a, key=a.get) != max(b, key=b.get))
    cand["_flips"] = {"games": n, "changed": flips}
    save_json(CAND, cand)


def recap_line(season, week):
    """'Edge week 13: picks 9-5 · A+/A 3-1 · spread 7-7 · over/under 6-8'"""
    rows = [r for r in _rows(season) if r.get("week") == week]
    if not rows:
        return None
    w = tally(rows)
    gw = [w["grades"]["A+"][i] + w["grades"]["A"][i] for i in (0, 1)]
    s = f"Edge week {week}: picks {w['pick'][0]}-{w['pick'][1]}"
    if sum(gw):
        s += f" · A+/A {gw[0]}-{gw[1]}"
    for k, nm in (("Spread", "spread"), ("Over/under", "over/under")):
        if sum(w["types"][k]):
            s += f" · {nm} {w['types'][k][0]}-{w['types'][k][1]}"
    return s


def attach(board, key="edge", file=None):
    """Live and finished games keep their last pregame Edge on the Edge tab (Rick 2026-12-11: every game of the
    week, in kickoff order). Nothing is recomputed after kickoff: the saved pregame pick is shown as is."""
    live = (load_json(file or FILE, {}) or {}).get("games") or {}
    seed = {} if file else (load_json(SEED, {}) or {}).get("games") or {}
    for g in board.get("games") or []:
        if g.get("state") == "pre" or g.get(key) or g.get("id") is None:
            continue
        r = live.get(str(g["id"])) or seed.get(str(g["id"]))
        if not r or not r.get("score"):
            continue
        sc = r["score"]; pick = max(sc, key=sc.get)
        wl = next((b for b in r.get("bets") or [] if b.get("type") == "Win/loss"), None)
        g[key] = {"score": sc, "margin": r.get("margin"), "total": r.get("total"), "pick": pick,
                     "chance": (wl or {}).get("chance") if wl else sc[pick], "grade": _grade_of(r),
                     "bets": r.get("bets") or [], "frozen": True, "result": r.get("result")}
        if g.get("state") == "post" and r.get("liveHist"):
            g[key]["liveHist"] = r["liveHist"]      # how the live win % moved, for the finished card
        if r.get("v"):
            g[key]["v"] = r["v"]


def live_hist(board, key="edge", file=None):
    """Live Edge win % over each game (home team), for the Edge tab's line chart. Kept in the log row under "liveHist";
    the row's pregame pick and its grading never change."""
    try:
        file = file or FILE
        st = load_json(file, {}) or {}
        gl = st.get("games") or {}
        ch = False
        for g in board.get("games") or []:
            lv = (g.get(key) or {}).get("live")
            r = gl.get(str(g.get("id")))
            if g.get("state") != "in" or not lv or not r:
                continue
            h = r.setdefault("liveHist", [])
            pt = [g.get("period"), g.get("clock"), lv["homeWin"], (g.get("score") or {}).get("away"), (g.get("score") or {}).get("home")]
            if not h or h[-1][2:] != pt[2:]:
                h.append(pt); del h[:-150]; ch = True
            g[key]["live"]["hist"] = h
        if ch:
            save_json(file, st)
    except Exception as e:
        soft_fail("live edge chart", e)


def run(board):
    """run.py lists a failure in Setup. Each step runs even when one before it failed."""
    err = None
    for step in (grade, log, attach, candidate_flips, summary):
        try:
            step(board)
        except Exception as e:
            print("edge record:", step.__name__, "failed:", e)
            err = err or e
    if err:
        raise err
