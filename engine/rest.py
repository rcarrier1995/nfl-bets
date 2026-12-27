"""Teams that may rest healthy starters (Rick 2026-12-27: "checking if teams are not playing starters, not just injured but
holding them so they don't get hurt for the playoffs ... make sure that is always updated once teams start clinching").

Turns itself on every season, five weeks before the last one, and works again after every final score:
  1. engine/seeds.py: whose playoff seed can no longer change, whatever happens in this game (NFL tiebreaks; right for all
     24 seasons 2002-25). ESPN's own clinch mark is read too and wins if it says a team has the #1 seed.
  2. For those teams only: ESPN's team news for "will rest / sit / won't play" (hourly; every run on game day), and the
     official inactive list (healthy starters held out).
  3. A starting QB named as resting is treated as not playing, so every tab uses the backup.
  4. The Edge takes points off (PTS), the card shows a yellow line in every tab, and the phone buzzes once per change.

What the past says (research/resting-starters): in the last week a team with a locked seed played its QB under 70% of
the snaps in 81% of games, and the Edge, even knowing who was inactive, rated it 7.7 points too high (21 games 2017-25,
z 3.0). Before the last week nobody without a locked seed rested. Eliminated teams play their starters. Teams that
rested did no better or worse than expected in their next playoff game. #1 seeds in the last week won 6 of 24 (the betting
line said 11): no Buy call on them. Other locked teams did at least as well as their price, so prices are left alone.
"""
import os
import re
from datetime import datetime, timedelta, timezone

from . import config as C
from . import seeds as S
from . import sources as SRC
from .fetch import _get, cached, iso, load_json, save_json, soft_fail

FILE = os.path.join(C.STATE, "rest.json")
URL = SRC.url("espn_standings") + "&seasontype=2"
NEWS = SRC.url("espn_team_news")
START = 4                  # weeks before the last one
SEEDS = 7
# Points off the Edge's margin: average miss in past games, pulled toward 0 as if 8 more games had missed by nothing.
PTS = {"one": 7.0, "early": 2.5, "locked": 2.3, "qb": 2.8}
SURE = 0.9995
HELD_OUT = 4               # healthy starters inactive = resting
NEWS_MIN, NEWS_MIN_GAMEDAY = 60, 5
NEWS_DAYS = 7

_REST = r"(?:rest(?:s|ed|ing)?|sit(?:s|ting)?(?: out)?|sat(?: out)?|bench(?:es|ed|ing)?|hold(?:s|ing)? out|held out|shut(?:s|ting)? down)"
_OUT = r"(?:won't (?:play|start|suit up)|will not (?:play|start|suit up)|not (?:expected|going) to play|out for|to miss|will miss|inactive|healthy scratch)"
_WHO = r"(?:starters|regulars|starting (?:quarterback|qb)|key players|top players|stars|veterans)"
_NO = re.compile(rf"\b(?:won't|not|no|don't|doesn't|isn't|aren't|never|without|against|rules? out|refuses?)\b[^.;]{{0,45}}\b{_REST}\b"
                 rf"|\b{_WHO} (?:will|to|are going to|are expected to|expected to|set to) (?:play|start|suit up)\b"
                 rf"|\bplay(?:ing)? (?:(?:his|its|their|the|all) )*{_WHO}\b", re.I)
_MAYBE = re.compile(r"\b(?:could|may|might|should|would|consider\w*|undecided|decid\w*|question\w*|if|whether|weigh\w*|debat\w*)\b|\?", re.I)

NICK = dict(p.split(":") for p in (
    "ARI:Cardinals ATL:Falcons BAL:Ravens BUF:Bills CAR:Panthers CHI:Bears CIN:Bengals CLE:Browns DAL:Cowboys DEN:Broncos "
    "DET:Lions GB:Packers HOU:Texans IND:Colts JAX:Jaguars KC:Chiefs LV:Raiders LAC:Chargers LAR:Rams MIA:Dolphins MIN:Vikings "
    "NE:Patriots NO:Saints NYG:Giants NYJ:Jets PHI:Eagles PIT:Steelers SF:49ers SEA:Seahawks TB:Buccaneers TEN:Titans "
    "WSH:Commanders").split())


def _whose(s, m):
    """Which team a match in a sentence is about: the last one named before it, else the first one after."""
    at = sorted((x.start(), t) for t, n in NICK.items() for x in re.finditer(rf"\b(?:{n}|{C.TEAM_NAMES.get(t, n)})\b", s))
    before = [t for i, t in at if i <= m.start()]
    return before[-1] if before else at[0][1] if at else None


# ---------------- who has nothing to play for ----------------
def parse(d):
    """{team: clincher code} from ESPN standings JSON ('*' #1 seed, 'z' division, 'y'/'x' playoffs, 'e' out)."""
    out = {}
    for conf in (d or {}).get("children") or []:
        for e in ((conf.get("standings") or {}).get("entries")) or []:
            t = C.espn_abbr(((e.get("team") or {}).get("abbreviation")) or "")
            code = next((s.get("displayValue") for s in e.get("stats") or [] if s.get("name") == "clincher"), None)
            if t and code:
                out[t] = code
    return out


def clinchers(season):
    val, _ = cached("standings", str(season), lambda: parse(_get(URL.format(season=season))))
    return val or {}


def situation(x, code, left):
    """One team's stake in one game (seeds.stakes) -> {"kind", "seed", "pts", "text"} or None when it still matters.
    kind: "one" (#1 seed locked), "locked" (another seed locked), "seed" (last week: in, only the seed number can move)."""
    if code == "*" or x["locked"] == 1:
        return {"kind": "one", "seed": 1, "pts": PTS["early" if left else "one"],
                "text": "has the #1 seed locked" if code == "*" else "has the #1 seed all but locked"}
    if x["locked"]:
        return {"kind": "locked", "seed": x["locked"], "pts": PTS["locked"], "text": f"is locked into the #{x['locked']} seed"}
    if left or x["in"] < SURE:
        return None
    share = lambda d, lo, hi: sum(p for s, p in d.items() if lo <= s <= hi)
    if abs(share(x["win"], 1, 1) - share(x["lose"], 1, 1)) < .02 and abs(share(x["win"], 1, 4) - share(x["lose"], 1, 4)) < .02:
        return {"kind": "seed", "seed": None, "pts": 0.0, "text": "is in the playoffs and can only move a seed or two"}
    return None


def situations(sched, games, codes):
    """{gameId: {team: situation}} for the unplayed board games; {} outside the last weeks."""
    reg = [g for g in sched if g["type"] == "REG"]
    if not reg or all(g["res"] is not None for g in reg):
        return {}
    last = max(g["week"] for g in reg)
    week = {(g["a"], g["h"]): g["week"] for g in reg if g["res"] is None}
    if min(week.values()) < last - START and "*" not in codes.values():
        return {}
    o, out = S.outlook(reg, SEEDS), {}
    for g in games:
        w = week.get((g.get("away"), g.get("home")))
        if g.get("state") != "pre" or w is None:
            continue
        r = {t: s for t, x in S.stakes(o, g["home"], g["away"]).items() if (s := situation(x, codes.get(t), last - w))}
        if r:
            out[str(g["id"])] = r
    return out


# ---------------- what has been announced ----------------
def read_news(articles, team, qb, since):
    """Newest clear story about this team resting: {"says": "rest" / "play" / "maybe", "qb": True if its starting QB is named
    as resting, "headline", "at"} or None. Only sentences that name the team or its QB count, so a story about the
    opponent, or a league round-up, is not taken for this team's plan."""
    last = re.sub(r"\s+(jr|sr|ii|iii|iv)\.?$", "", qb or "", flags=re.I).split()[-1:] or [None]
    maybe = None
    for a in sorted(articles or [], key=lambda a: a.get("published") or "", reverse=True):
        if a.get("type") == "Media" or (a.get("published") or "") < since:
            continue
        text = f"{a.get('headline') or ''}. {a.get('description') or ''}"
        text = re.sub(r"\bvs\.", "vs", re.sub(r"\bNo\. ?(\d)", r"#\1", text)).replace("’", "'")     # "No. 1" is not a "no", nor a full stop
        for s in re.split(r"(?<=[.!?;])\s+", text):
            q = bool(last[0] and re.search(rf"\b{re.escape(last[0])}\b", s))
            near = lambda who: re.search(rf"\b{who}\b[^.;]{{0,60}}\b(?:{_REST}|{_OUT})\b|\b{_REST}\b[^.;]{{0,40}}\b{who}\b", s, re.I)
            qr = bool(q and near(re.escape(last[0])))
            no, who = _NO.search(s), near(_WHO)
            if not qr:
                m = no or who
                if not m or not re.search(rf"\b{_WHO}\b", s, re.I) or _whose(s, m) != team:
                    continue
            r = {"headline": (a.get("headline") or "")[:140], "at": a.get("published"), "qb": False}
            if _MAYBE.search(s):
                maybe = maybe or {**r, "says": "maybe"}
            elif no and not re.search(rf"\b{_OUT}\b", s, re.I):
                return {**r, "says": "play"}
            else:
                return {**r, "says": "rest", "qb": qr}
    return maybe


def held_out(g, team, tables):
    """Starters on the official inactive list with no injury listed for this game."""
    from .stats import full_key, starter_of
    hurt = {full_key(team, i.get("player")) for i in g.get("injuries") or [] if i.get("team") == team and i.get("detail") != "Coach's Decision"}
    rows = {full_key(team, p.get("player")): p for p in ((g.get("inactives") or {}).get(team) or [])
            + [i for i in g.get("injuries") or [] if i.get("team") == team and i.get("detail") == "Coach's Decision"]}
    return [p.get("player") for k, p in rows.items() if k not in hurt and starter_of(tables, team, p.get("player"))]


def usual_qb(team, tables):
    """The team's QB1 by the season's snap counts / depth chart, whoever is listed this week."""
    from .stats import starter_of
    try:
        from .qbstart import FILE as QF
        for q in ((load_json(QF, {}) or {}).get(team) or {}).get("qbs") or []:
            if (starter_of(tables, team, q["name"]) or {}).get("pos") == "QB":
                return q["name"]
    except Exception as e:
        soft_fail("resting starters", e)
    return None


# ---------------- every run ----------------
def _age_min(s, now):
    try:
        return (now - datetime.fromisoformat(str(s).replace("Z", "+00:00"))).total_seconds() / 60
    except ValueError:
        return 1e9


def line(team, r):
    if r.get("says") == "rest" or r.get("held"):
        what = f"QB {r['qb']} is not expected to play" if r.get("qb") else "starters are being rested"
        return f"{team} {r['text']}: {what}"
    if r.get("says") == "play":
        return f"{team} {r['text']}, but says its starters will play. They could still leave early"
    return f"{team} {r['text']}: healthy starters may sit. Nothing announced yet"


def run(board, tables, now=None, sched=None, codes=None, get=_get):
    """Attach g["rest"] = {team: {...}} to every unplayed game of this week and next. Returns [(game, team, line)] that changed
    since the last run (for the phone)."""
    now = now or datetime.now(timezone.utc)
    games = (board.get("games") or []) + (board.get("nextWeek") or [])
    for g in games:
        g.pop("rest", None)
    st = load_json(FILE, {}) or {}
    season = board.get("season")
    if st.get("season") != season:
        st = {"season": season}
    if (board.get("week") or 0) >= 19:
        return []
    if sched is None:
        from .playoffs import season_games
        sched = season_games(season, board)
    codes = clinchers(season) if codes is None else codes
    pre = [g for g in games if g.get("state") == "pre"]
    sig = f"{sum(g['res'] is not None for g in sched)}|{sum(hash_(g) for g in sched)}|{','.join(sorted(t for t, c in codes.items() if c == '*'))}|{','.join(str(g['id']) for g in pre)}"
    if st.get("sig") != sig:
        st["games"], st["sig"] = situations(sched, pre, codes), sig
    news, told, changed = st.setdefault("news", {}), st.setdefault("told", {}), []
    sit = {}
    for g in pre:
        mins = -_age_min(g.get("kickoff"), now)
        for t, s in (st["games"].get(str(g["id"])) or {}).items():
            qb = usual_qb(t, tables)
            n = news.get(t) or {}
            if mins <= NEWS_DAYS * 1440 and _age_min(n.get("read"), now) >= (NEWS_MIN_GAMEDAY if mins <= 24 * 60 else NEWS_MIN):
                try:
                    a = get(NEWS.format(t=t.lower())).get("articles") or []
                    # only stories since the last game day: an old plan is not this week's plan
                    since = iso(max(now - timedelta(days=NEWS_DAYS), now + timedelta(minutes=mins) - timedelta(days=6)))
                    n = news[t] = {"read": iso(now), "gid": str(g["id"]), "found": read_news(a, t, qb, since)}
                except Exception as e:
                    soft_fail("resting starters news", e)
            f = (n.get("found") if n.get("gid") == str(g["id"]) else None) or {}
            r = {**s, "says": f.get("says"), "headline": f.get("headline"), "qb": qb if f.get("qb") else None}
            out = held_out(g, t, tables)
            if qb and qb in out:
                r["qb"] = qb
            if r["qb"] or len(out) >= HELD_OUT:
                r["held"], r["says"] = out, "rest"
            if r["kind"] == "one" and r["says"] == "rest":
                r["pts"] = PTS["one"]        # announced: the full amount, in any week
            if r["kind"] == "seed":
                if r["says"] != "rest":
                    continue        # most of these teams play it straight: nothing to say until something is announced
                r["pts"] = PTS["qb"] if r["qb"] else 0.0
            r["line"] = line(t, r)
            g.setdefault("rest", {})[t] = r
            if r["qb"]:
                sit.setdefault(str(g["id"]), {})[t] = r["qb"]
            k = f"{g['id']}|{t}"
            mark = f"{r['kind']}|{r['says']}|{r['qb'] or ''}"
            if told.get(k) != mark:
                told[k] = mark
                changed.append((g, t, r["line"]))
    # teams with a locked seed in a given week: engine/playoffs.py must not take that week's fill-in for their playoff QB
    weeks = {(g["a"], g["h"]): g["week"] for g in sched}
    flag = st.setdefault("flagged", {})
    for g in pre:
        for t in g.get("rest") or {}:
            flag[f"{weeks.get((g['away'], g['home']))}|{t}"] = True
    st["sit"], st["at"] = sit, iso(now)
    save_json(FILE, st, compact=True)
    return changed


def hash_(g):
    """A number that changes when a result does."""
    return 0 if g["res"] is None else (g["week"] * 1009 + S.IX.get(g["h"], 0) * 37 + 1) * (int(g["res"]) + 101)


def _saved():
    return load_json(FILE, {}) or {}


def sitting(gid, team):
    """Full name of this team's healthy QB who is being rested in this game, or None (engine/qbstart.py)."""
    return ((_saved().get("sit") or {}).get(str(gid)) or {}).get(team)


def flagged(season):
    """{(week, team)} that had nothing to play for (engine/playoffs.py)."""
    st = _saved()
    return {(int(k.split("|")[0]), k.split("|")[1]) for k in st.get("flagged") or {} if k[0].isdigit()} if st.get("season") == season else set()


def no_buy(board):
    """No Buy on a team that has locked the #1 seed: they won 6 of 24 last-week games, the line said 11. Read from the last run."""
    st = _saved()
    if st.get("season") != board.get("season"):
        return 0
    n = 0
    early = [c for g in board.get("nextWeek") or [] for c in (g.get("teams") or {}).values()]
    for c in (board.get("calls") or []) + early:
        s = ((st.get("games") or {}).get(str(c.get("gameId"))) or {}).get(c.get("team"))
        if s and s["kind"] == "one" and c.get("state") == "pre" and c.get("call") in ("Value", "Wait"):
            c["call"], c["restHold"] = "Pass", True
            n += 1
    off = {c.get("key") for c in board.get("calls") or [] if c.get("restHold")}
    if off:
        board["top3"] = [k for k in board.get("top3") or [] if k not in off]
        board["alerts"] = [a for a in board.get("alerts") or [] if a.get("key") not in off]
    return n
