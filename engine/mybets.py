"""Rick's own bets grade themselves, with one phone alert when a bet wins or loses (Rick 2026-12-29).

Only bets saved online can be seen here (docs/data/sync/<code>.json, engine/sync.py). The app grades the same way on the
phone (settleBets in docs/app.js), so a bet it already settled still gets its alert, once. A result set by hand never does.
A combo is lost as soon as one team loses. Never places or changes a bet."""
import glob
import os
import re
from datetime import timedelta

from . import sync as SY
from .board import parse_dt
from .fetch import iso, load_json, save_json

FINAL = re.compile(r"^(\w+) (\d+) — (\w+) (\d+)$")
FRESH = timedelta(hours=30)      # after this a finished game is old news: graded, but no alert


def store():
    """(path, saved bets) of the owner: the alert code, or the only code there is. With several codes and no owner we can't tell."""
    from .myalerts import owner_store
    path, st = owner_store()
    if path and st:
        return path, st
    files = glob.glob(os.path.join(SY.SYNC_DIR, "*.json"))
    return (files[0], load_json(files[0], {}) or {}) if len(files) == 1 else (None, None)


def finals(L, board=None):
    """game id -> {"score": {team: points}, "text", "kickoff"}: every graded game, then this week's finished ones."""
    out = {}
    for k, r in (L.get("graded") or {}).items():
        m = FINAL.match(r.get("final") or "")
        if m:
            out[k.split("|")[-1]] = {"score": {m[1]: int(m[2]), m[3]: int(m[4])}, "text": f"{m[1]} {m[2]}, {m[3]} {m[4]}", "kickoff": r.get("kickoff")}
    for g in (board or {}).get("games") or []:
        s = g.get("score") or {}
        if g.get("state") == "post" and s.get("away") is not None and s.get("home") is not None:
            out[str(g["id"])] = {"score": {g["away"]: s["away"], g["home"]: s["home"]}, "kickoff": g.get("kickoff"),
                                 "text": f"{g['away']} {s['away']}, {g['home']} {s['home']}"}
    return out


def legs_of(b):
    return b.get("legs") or ([{"gameId": b["gameId"], "team": b.get("team")}] if b.get("gameId") else [])


def leg_result(leg, F):
    s = (F.get(str(leg.get("gameId"))) or {}).get("score")
    if not s or leg.get("team") not in s:
        return None
    pts = float(leg.get("pts") or 0)
    m = s[leg["team"]] - sum(v for t, v in s.items() if t != leg["team"]) + pts
    return "win" if m > 0 else "loss" if pts or m < 0 else "tie"


def result(b, F):
    rs = [leg_result(x, F) for x in legs_of(b)]
    if not rs:
        return None
    if b.get("legs"):
        return "loss" if "loss" in rs else "win" if all(r == "win" for r in rs) else None
    return rs[0]


def profit(b, res):
    """Dollars, before fees."""
    q, p = float(b.get("qty") or 1), float(b["price"])
    return q * ((100 - p) if res == "win" else (50 - p) if res == "tie" else -p) / 100


def _fresh(b, F, now):
    k = [F[str(x["gameId"])]["kickoff"] for x in legs_of(b) if F.get(str(x.get("gameId")), {}).get("kickoff")]
    return bool(k) and now - max(parse_dt(x) for x in k) < FRESH


def run(board, L, rs, now, send):
    path, st = store()
    B = (st or {}).get("bets") or {}
    if not B:
        return 0
    F, told, changed, news = finals(L, board), rs.setdefault("betsTold", []), False, []
    for bid, b in B.items():
        if b.get("result") in (None, "open"):
            res = result(b, F)
            if not res:
                continue
            b.update(result=res, auto=True, upd=iso(now))
            changed = True
        if b.get("auto") and bid not in told and _fresh(b, F, now):
            news.append((bid, b))
    if changed:
        st["at"] = iso(now)
        save_json(path, st, compact=True)
    if not news:
        return 0
    word = {"win": "Won", "loss": "Lost", "tie": "Tie"}
    cash = lambda x: f"{'+' if x >= 0 else '-'}${abs(x):.2f}"
    tot = [profit(b, b["result"]) for _, b in news]
    lines = [f"{word[b['result']]} {b['team']} {cash(x)}" + (f" · {F[str(b['gameId'])]['text']}" if str(b.get("gameId")) in F else "")
             for (_, b), x in zip(news, tot)]
    title = f"{word[news[0][1]['result']]}: {news[0][1]['team']} {cash(tot[0])}" if len(news) == 1 else f"{len(news)} bets finished: {cash(sum(tot))}"
    if send(title, "\n".join(lines), tags="moneybag" if sum(tot) > 0 else "football", always=True):
        rs["betsTold"] = (told + [bid for bid, _ in news])[-400:]
        return len(news)
    return 0
