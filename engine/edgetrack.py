"""Edge tracker (Rick 2026-12-03: "track the progress for each game and each week, make adjustments and learn as we go").

Every run saves each pregame game's Edge (Edge Score, the 3 bets, the Lean, sportsbook agrees?) to
state/edge_log.json, overwriting it until kickoff, so the saved pick is the last one before the game
(after the final injury news). After the game it is graded from the board's final score:
  Edge pick right/wrong, each of the 3 bets won/lost/push and profit per $1 (win/loss at the saved
  sportsbook odds; spread and over/under at the usual -110), Lean, and agrees/disagrees.
Summaries per week and season go to board["edgeTrack"] for the Edge tab, Learning tab and Monday recap.
Learning: "on track" compares how often Edge picks won with the chances it gave (this season counts most).
New weights (state/edge_candidate.json, refit every Tuesday) never go live by themselves: Rick OKs them.
Nothing is invented: a game without a saved pregame Edge or a final score is left out.
"""
import math, os
from . import config as C
from .fetch import load_json, save_json, iso

FILE = os.path.join(C.STATE, "edge_log.json")
CAND = os.path.join(C.STATE, "edge_candidate.json")
STD = -110


def _dec(o):
    return o / 100 if o > 0 else 100 / -o


def _week(g):
    k = str(g.get("key") or "")
    try:
        return int(k.split("|")[0].split("-w")[1])
    except Exception:
        return None


def log(board, games=None):
    st = load_json(FILE, {}) or {}
    gl = st.setdefault("games", {})
    season = board.get("season")
    for g in games if games is not None else (board.get("games") or []) + (board.get("nextWeek") or []):
        e = g.get("edge")
        if g.get("state") != "pre" or not e or g.get("id") is None:
            continue
        old = gl.get(str(g["id"])) or {}
        if old.get("result"):
            continue
        gl[str(g["id"])] = {
            "season": season, "week": _week(g), "short": g.get("short"), "home": g.get("home"), "away": g.get("away"),
            "kickoff": g.get("kickoff"), "at": iso(), "score": e.get("score"), "margin": e.get("margin"),
            "total": e.get("total"), "lean": e.get("lean"), "agree": e.get("agree"),
            "bets": [{k: b.get(k) for k in ("type", "pick", "line", "chance", "call", "odds")} for b in e.get("bets") or []],
            "changes": old.get("changes", 0) + (1 if old and old.get("score") != e.get("score") else 0)}
    save_json(FILE, st)
    return st


def _grade_bet(b, home, away, hs, as_):
    """(outcome, profit per $1). outcome: 'W', 'L' or 'P'."""
    t = b["type"]
    if t == "Win/loss":
        if hs == as_:
            return "P", 0.0
        won = (hs > as_) == (b["pick"] == home)
        return ("W", round(_dec(b["odds"]), 3)) if won else ("L", -1.0)
    if t == "Spread":
        m = (hs - as_) if b["pick"] == home else (as_ - hs)
        x = m + b["line"]
    else:
        x = (hs + as_ - b["line"]) * (1 if b["pick"] == "Over" else -1)
    if abs(x) < 1e-9:
        return "P", 0.0
    return ("W", round(_dec(STD), 3)) if x > 0 else ("L", -1.0)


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


def grade(board):
    st = load_json(FILE, {}) or {}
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
        hs, as_ = float(hs), float(as_)
        fav = max(r["score"], key=r["score"].get) if r.get("score") else None
        win = r["home"] if hs > as_ else r["away"] if as_ > hs else None
        res = {"home": hs, "away": as_, "pick": None if win is None else ("W" if fav == win else "L"), "bets": {}}
        for b in r.get("bets") or []:
            if b.get("line") is None or (b["type"] == "Win/loss" and b.get("odds") is None):
                continue
            o, p = _grade_bet(b, r["home"], r["away"], hs, as_)
            res["bets"][b["type"]] = {"o": o, "pnl": p, "chance": b.get("chance")}
        res["lean"] = res["bets"].get(r.get("lean"))
        r["result"] = res; r["gradedAt"] = iso(); n += 1
    if n:
        save_json(FILE, st)
    return st


def _tally(rows):
    out = {"games": 0, "pick": [0, 0], "lean": [0, 0, 0.0], "agree": [0, 0], "disagree": [0, 0],
           "types": {k: [0, 0, 0.0] for k in ("Win/loss", "Spread", "Over/under")}, "exp": 0.0}
    for r in rows:
        res = r["result"]; out["games"] += 1
        if res.get("pick"):
            out["pick"][0 if res["pick"] == "W" else 1] += 1
            out["exp"] += max(r["score"].values()) / 100 if r.get("score") else 0
        lb = res.get("lean")
        if lb and lb["o"] != "P":
            out["lean"][0 if lb["o"] == "W" else 1] += 1; out["lean"][2] += lb["pnl"]
        wl = res["bets"].get("Win/loss")
        if wl and wl["o"] != "P" and r.get("agree") is not None:
            out["agree" if r["agree"] else "disagree"][0 if wl["o"] == "W" else 1] += 1
        for k, b in res["bets"].items():
            if b["o"] != "P":
                out["types"][k][0 if b["o"] == "W" else 1] += 1; out["types"][k][2] += b["pnl"]
    out["lean"][2] = round(out["lean"][2], 2)
    for k in out["types"]:
        out["types"][k][2] = round(out["types"][k][2], 2)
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


def summary(board):
    st = load_json(FILE, {}) or {}
    season = board.get("season")
    rows = [r for r in (st.get("games") or {}).values() if r.get("season") == season and r.get("result")]
    weeks = sorted({r["week"] for r in rows if r.get("week") is not None})
    def gm(r):
        res = r["result"]; lb = res.get("lean") or {}
        return {"g": r["short"], "pick": max(r["score"], key=r["score"].get) if r.get("score") else None,
                "s": max(r["score"].values()) if r.get("score") else None, "f": f'{r["away"]} {res["away"]:.0f}-{res["home"]:.0f} {r["home"]}',
                "r": res.get("pick"), "agree": r.get("agree"), "lean": r.get("lean"), "lo": lb.get("o"), "rb": bool(r.get("rebuilt"))}
    wk = [{"week": w, **_tally([r for r in rows if r.get("week") == w]),
           "list": [gm(r) for r in sorted([r for r in rows if r.get("week") == w], key=lambda r: r.get("kickoff") or "")]} for w in weeks]
    sea = _tally(rows)
    last = weeks[-1] if weeks else None
    out = {"season": sea, "weeks": wk[::-1], "learned": learned(sea), "lastWeek": last,
           "rebuilt": sum(1 for r in rows if r.get("rebuilt"))}
    cand = load_json(CAND, {}) or {}
    if cand.get("fitAt"):
        out["candidate"] = {"fitAt": cand["fitAt"], "flips": cand.get("_flips"), "note": cand.get("_note")}
    board["edgeTrack"] = out
    return out


def candidate_flips(board):
    """How many of this week's Edge picks / Leans the newest (not yet approved) weights would change."""
    from . import edge as ED
    cand = load_json(CAND, {}) or {}
    st = load_json(ED.FILE, {}) or {}
    if not cand.get("margin") or not st.get("teams"):
        return
    n = flips = 0
    for g in board.get("games") or []:
        if g.get("state") != "pre" or not g.get("edge"):
            continue
        e2 = ED.game_edge(g, st, cand, board.get("season"))
        if not e2:
            continue
        n += 1
        a, b = g["edge"]["score"], e2["score"]
        flips += (max(a, key=a.get) != max(b, key=b.get))
    cand["_flips"] = {"games": n, "changed": flips}
    save_json(CAND, cand)


def recap_line(season, week):
    """'Edge week 13: picks 9-5 · Lean 9-5 (+$0.31 per $1 each) · sportsbook agreed 8-3'"""
    st = load_json(FILE, {}) or {}
    rows = [r for r in (st.get("games") or {}).values() if r.get("season") == season and r.get("week") == week and r.get("result")]
    if not rows:
        return None
    w = _tally(rows)
    lw, ll, lp = w["lean"]
    s = f"Edge week {week}: picks {w['pick'][0]}-{w['pick'][1]} · highlighted bet {lw}-{ll} ({'+' if lp >= 0 else '−'}${abs(lp):.2f} with $1 on each)"
    if sum(w["agree"]):
        s += f" · sportsbook agreed {w['agree'][0]}-{w['agree'][1]}"
    return s


def run(board):
    try:
        grade(board)
        log(board)
        candidate_flips(board)
        summary(board)
    except Exception as e:
        print("edge track failed:", e)
