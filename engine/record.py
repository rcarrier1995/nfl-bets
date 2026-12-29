"""Public track record (docs/record.html): every pick the app saved before a game and how it did, by grade.

Only picks with a saved pregame copy count. Games rebuilt later (from before the app went live) are left out,
so nobody can mistake a backtest for a real record. "leftOut" counts live games without a usable pregame copy. No money.
Locks (Rick 2026-12-29: "only picks saved before kickoff, against the sportsbook favorites"): both saved picks graded A or B on the
same team, the same rule as the app. Every group carries "vs": our record, the sportsbook favorites on the same games, and the wins
the closing odds expected of our picks. The odds only judge a pick here, they never change one.
Written every run to docs/data/record.json. Never changes a pick, grade or price.

  python -m engine.record audit    compares every pick with what the app was publicly showing in the last saved
                                   version before the game (git history) -> state/record_audit.json, shown on the page
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta

from . import both_study as BS
from . import config as C
from . import edgetrack as ET
from . import model as M
from . import race as RA
from .fetch import iso, load_json, save_json, soft_fail, week_label

PUB = os.path.join(C.DOCS_DATA, "record.json")
AUDIT = os.path.join(C.STATE, "record_audit.json")
GRADES = ("A+", "A", "B", "C", "F")
LOCK_GRADES = {"AA": "A + A", "AB": "A + B", "BA": "A + B", "BB": "B + B"}
LOCK_RULE_AT = "2026-12-28T07:17Z"      # when the app started showing Locks: later games are the clean test
LATE_OK = timedelta(minutes=15)     # games start a few minutes after the listed time; saving stops when ESPN says started


def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _saved_in_time(at, kickoff):
    try:
        return _dt(at) <= _dt(kickoff) + LATE_OK
    except (AttributeError, TypeError, ValueError):
        return False


def prediction_rows(L, snaps):
    out, left = [], 0
    for k, r in (L.get("graded") or {}).items():
        s = snaps.get(k) or {}
        if s.get("backfilled"):
            continue
        if not _saved_in_time(s.get("at"), r.get("kickoff")):
            left += 1
            continue
        out.append({"id": k.split("|")[-1], "season": r["season"], "week": r["week"], "kickoff": r["kickoff"], "saved": s["at"],
                    "game": f"{r['away']} @ {r['home']}", "pick": r["pick"], "chance": r["pickFair"], "grade": M.grade(r["pickFair"]),
                    "final": r["final"], "r": "T" if r.get("tie") else "W" if r["right"] else "L"})
    return out, left


def edge_rows(games):
    out, left = [], 0
    for k, r in games.items():
        res = r.get("result")
        if not res:
            continue
        if r.get("rebuilt"):
            continue
        if not r.get("score") or not _saved_in_time(r.get("at"), r.get("kickoff")):
            left += 1
            continue
        pick = max(r["score"], key=r["score"].get)
        out.append({"id": k, "season": r["season"], "week": r["week"], "kickoff": r["kickoff"], "saved": r["at"],
                    "game": f"{r['away']} @ {r['home']}", "pick": pick, "chance": r["score"][pick], "grade": ET._grade_of(r),
                    "final": f"{r['away']} {res['away']:.0f} — {r['home']} {res['home']:.0f}", "r": res.get("pick") or "T"})
    return out, left


def strongest_rows(pr, er):
    """Games where both saved picks name the same team at 70%+ (engine/both_study.py). Chance = the average of the two.
    "early" marks games from before the rule was set, so nobody can mistake them for a clean test."""
    e = {r["id"]: r for r in er}
    return [{**p, "chance": round((p["chance"] + x["chance"]) / 2, 1), "saved": max(p["saved"], x["saved"]),
             "early": _dt(p["kickoff"]) < _dt(BS.RULE_AT)}
            for p in pr if (x := e.get(p["id"])) and BS.both(x["pick"], x["chance"], p["pick"], p["chance"])]


def lock_rows(pr, er):
    """The Locks among the saved picks (engine/lab.py locks(), without the rebuilt weeks)."""
    e = {r["id"]: r for r in er}
    return [{**p, "chance": round((p["chance"] + x["chance"]) / 2, 1), "grade": k, "saved": max(p["saved"], x["saved"]),
             "early": _dt(p["kickoff"]) < _dt(LOCK_RULE_AT)}
            for p in pr if (x := e.get(p["id"])) and x["pick"] == p["pick"] and (k := LOCK_GRADES.get(x["grade"][0] + p["grade"][0]))]


def add_odds(rows, odds):
    """row["odds"] = the closing odds' chance for our pick, in percent (None when no odds are saved)."""
    for r in rows:
        away, home = r["game"].split(" @ ")
        h = odds.get(f"{r['week']}|{home}|{away}") if r["season"] == odds.get("season") else None
        r["odds"] = None if h is None else round(h if r["pick"] == home else 100 - h, 1)


def versus(rows):
    """Us, the sportsbook favorites and what the odds expected, all on the same games. "diff": our record when we did not pick the favorite."""
    x = [r for r in rows if r["r"] != "T" and r["odds"] is not None]
    t = RA.count([(r["id"], r["pick"], r["pick"], r["r"] == "W") for r in x], {r["id"]: r["odds"] for r in x})
    dog = [r["r"] for r in x if r["odds"] < 50]
    return {**t, "diff": [dog.count("W"), dog.count("L")], "missing": sum(r["r"] != "T" and r["odds"] is None for r in rows)}


def tally(rows):
    """Wins, losses, ties, and what the app's own chances said would happen (so a lucky or bad run is easy to see)."""
    n = [r for r in rows if r["r"] != "T"]
    w = sum(r["r"] == "W" for r in n)
    return {"w": w, "l": len(n) - w, "t": len(rows) - len(n), "won": round(100 * w / len(n)) if n else None,
            "said": round(sum(r["chance"] for r in n) / len(n)) if n else None}


def _side(rows, left, grades=GRADES):
    rows = sorted(rows, key=lambda r: (r["kickoff"], r["id"]), reverse=True)
    return {"all": tally(rows), "since": rows[-1]["kickoff"] if rows else None, "leftOut": left,
            "grades": [{"grade": g, **tally(x)} for g in grades if (x := [r for r in rows if r["grade"] == g])],
            "vs": versus(rows), "rows": [{**r, "wk": week_label(r["week"])} for r in rows]}


def build(L, snaps, edge_games, odds=None):
    """odds: {"season": year, "week|home|away": home chance} (engine/race.py)."""
    pr, pl = prediction_rows(L, snaps)
    er, el = edge_rows(edge_games)
    add_odds(pr + er, odds or {})
    counted = {r["id"] for r in pr}
    buys = [(k, t) for k, r in (L.get("graded") or {}).items() if k.split("|")[-1] in counted
            for t, c in (r.get("calls") or {}).items() if c.get("call") == "Value"]
    wins = sum(L["graded"][k]["winner"] == t for k, t in buys)
    sr = strongest_rows(pr, er)
    lr = lock_rows(pr, er)
    locks = {**_side(lr, 0, tuple(dict.fromkeys(LOCK_GRADES.values()))), "ruleAt": LOCK_RULE_AT, "clean": tally([r for r in lr if not r["early"]])}
    study = load_json(BS.FILE, {}) or {}
    strongest = {**_side(sr, 0), "min": BS.MIN, "ruleAt": BS.RULE_AT, "clean": tally([r for r in sr if not r["early"]]),
                 "tested": study.get("periods") or []}
    sure = [r for r in er if r["chance"] >= BS.EDGE_MIN]
    edge = {**_side(er, el), "sure": {"min": BS.EDGE_MIN, "ruleAt": BS.EDGE_RULE_AT, "all": tally(sure),
                                      "clean": tally([r for r in sure if _dt(r["kickoff"]) >= _dt(BS.EDGE_RULE_AT)]),
                                      "tested": BS.edge_tested(study)}}
    return {"at": iso(), "locks": locks, "strongest": strongest, "edge": edge, "predictions": _side(pr, pl), "buys": {"n": len(buys), "won": wins},
            "audit": load_json(AUDIT, None)}


def publish(L, board=None, rs=None, now=None, backtest=None):
    """board: also draws the weekly report card (engine/reportcard.py), listed on the page as "cards"."""
    from . import reportcard as RC
    from .board import SNAP_FILE
    o = load_json(RA.FILE, {}) or {}
    d = build(L, load_json(SNAP_FILE, {}) or {}, (load_json(ET.FILE, {}) or {}).get("games") or {}, {**(o.get("games") or {}), "season": o.get("season")})
    try:
        if board:
            RC.run(d, board, now)
            RC.push(board, rs, now)
    except Exception as e:      # the record itself must still be saved
        soft_fail("weekly report card", e)
    d["cards"] = RC.listed()
    if board:      # the season count with its rebuilt weeks and the past-season tests: folded and labeled as such on the page
        from . import learning as LR
        d["app"] = {**{k: board.get(k) for k in ("labTrack", "cbTrack", "edgeTrack", "labInfo", "oddsRace")},
                    "edgeBacktest": (board.get("edgeInfo") or {}).get("backtest"), "predTrack": LR.pred_track(L, backtest)}
    save_json(PUB, d, compact=True)
    return d


def _git(*a):
    return subprocess.run(["git", *a], cwd=C.ROOT, capture_output=True, text=True, check=True).stdout


def compare(row, kind, board):
    """Does a public copy of the board show this same pick and chance? None = the game isn't listed as upcoming there."""
    g = next((x for x in board.get("games") or [] if str(x.get("id")) == row["id"]), None)
    if not g or g.get("state") != "pre":
        return None
    p = ((g.get("edge") or {}).get("score") or {}) if kind == "edge" else \
        {c["team"]: c.get("fair") for c in board.get("calls") or [] if str(c.get("gameId")) == row["id"]}
    if not p or any(v is None for v in p.values()):
        return False
    return p.get(row["pick"]) == max(p.values()) and abs(p[row["pick"]] - row["chance"]) < 0.06


def audit(d, commits, board_at):
    """commits: [(id, time)] newest first."""
    seen, out = {}, {"checked": 0, "matched": 0, "problems": []}
    for kind in ("edge", "predictions"):
        for r in d[kind]["rows"]:
            ko = _dt(r["kickoff"])
            ok = None
            for h, _ in [c for c in commits if c[1] <= ko + LATE_OK][:10]:
                if h not in seen:
                    seen[h] = board_at(h)
                ok = compare(r, kind, seen[h])
                if ok is not None:
                    break
            out["checked"] += 1
            if ok:
                out["matched"] += 1
            else:
                out["problems"].append(f"{kind} {r['wk']} {r['game']}: " + ("different" if ok is False else "no public copy found"))
    return out


def _board_at(h):
    try:
        return json.loads(_git("show", f"{h}:docs/data/board.json"))
    except (subprocess.CalledProcessError, ValueError):
        return {}


def main():
    d = publish(load_json(os.path.join(C.STATE, "learning.json"), {}) or {})
    if sys.argv[1:] == ["audit"]:
        if _git("rev-parse", "--is-shallow-repository").strip() == "true":
            sys.exit("needs the full history: git fetch --unshallow --filter=blob:none")
        commits = [(h, _dt(t)) for h, t in (x.split(" ") for x in _git("log", "--first-parent", "--format=%H %cI").splitlines())]
        a = {"at": iso(), **audit(d, commits, _board_at)}
        save_json(AUDIT, a)
        d["audit"] = a
        save_json(PUB, d, compact=True)
        print(a)
    print({k: d[k]["all"] for k in ("locks", "edge", "predictions")}, d["buys"])


if __name__ == "__main__":
    main()
