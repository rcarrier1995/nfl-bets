"""The weekly report card (Rick 2026-12-29: "one picture each Tuesday with the week's Locks, parlays and record, ready to text").

Once a week's last game is final it is drawn to docs/data/cards/<season>-w<week>.png, and on Tuesday at 9 AM Central the phone gets
one alert with the picture. The track record page and the Learning tab show it with a Share button.

Only picks saved before kickoff are on it (engine/record.py), losses included. Parlays count only when the app saved them before their
first game; the replayed weeks (before Week 17 of 2026) are never shown. A picture is drawn again only when its facts change
(a corrected score, late closing odds), and state/cards.json remembers which facts it shows.
"""
import hashlib
import json
import os
from datetime import datetime, timedelta
from importlib.util import find_spec

from . import config as C
from .fetch import iso, load_json, save_json, week_label

DIR = os.path.join(C.DOCS_DATA, "cards")
FILE = os.path.join(C.STATE, "cards.json")
FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
LOOK = 1                      # raise it to redraw every card after a design change
PUSH_FROM, PUSH_TO = 9, 21    # Central hours, on Tuesday (Wednesday if Tuesday was missed)
LIVE_AFTER = timedelta(minutes=20)      # the picture must be on the website before the alert points at it
W, H, PAD = 1080, 1350, 64
BG, CARD, LINE, INK, MUTED, GOOD, BAD = "#05070a", "#0f141a", "#232b35", "#f3f6f9", "#98a3b1", "#00d47e", "#ff5c5c"

rec = lambda w, l, t=0: f"{w}–{l}" + (f"–{t}" if t else "")


def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


# ---------------- the facts ----------------
def finished(board, season, week):
    """A week is over when the app has moved past it, or every game on the board is final."""
    if (season, week) != (board.get("season"), board.get("week")):
        return (season, week) < (board.get("season"), board.get("week"))
    g = board.get("games") or []
    return bool(g) and all(x.get("state") == "post" for x in g)


def _parlays(board, season, week):
    """[[name, [[size, hit]]]] of the sets saved before kickoff and fully played, else None."""
    if season != board.get("season"):
        return None
    w = next((x for x in (board.get("parlays") or {}).get("weeks") or [] if x.get("week") == week and not x.get("rb")), None)
    out = []
    for key, name in (("top", "Strongest teams"), ("mix", "Spread out")):
        t = {k: x["won"] for k, x in ((w or {}).get(key) or {}).items()}
        if t and all(None not in v or False in v for v in t.values()):
            out.append([name, [[int(k), all(t[k])] for k in sorted(t, key=int)]])
    return out or None


def facts(d, board, season, week):
    """Everything on one card, from the public track record (d). None when no pick was saved that week."""
    from . import record as RD
    of = lambda k, upto=False: [r for r in d[k]["rows"] if r["season"] == season and (r["week"] <= week if upto else r["week"] == week)]
    edge, locks = of("edge"), of("locks")
    if not edge:
        return None
    days = sorted(_dt(r["kickoff"]).astimezone(C.CT) for r in edge)
    a, b = days[0], days[-1]
    when = f"{a:%b} {a.day}" + ("" if a.date() == b.date() else f" to {b.day}" if a.month == b.month else f" to {b:%b} {b.day}") + f", {b.year}"
    n = lambda rows: [RD.tally(rows)[k] for k in ("w", "l", "t")]
    lv, ev = RD.versus(locks), RD.versus(edge)
    side = lambda r: dict(zip(("away", "home"), (x.rsplit(" ", 1) for x in r["final"].split(" — "))))
    row = lambda r: {"team": r["pick"], "r": r["r"], "s": sorted(side(r).values(), key=lambda x: x[0] != r["pick"])}
    return {"look": LOOK, "app": C.SITE["name"], "url": C.SITE["url"], "label": week_label(week), "when": when, "locks": n(locks),
            "exp": round(lv["exp"], 1) if locks and not lv["missing"] else None,
            "rows": [row(r) for r in sorted(locks, key=lambda r: (r["kickoff"], r["id"]))],
            "edge": n(edge), "fav": ev["fav"] if not ev["missing"] else None, "parlays": _parlays(board, season, week),
            "season": {"locks": n(of("locks", True)), "edge": n(of("edge", True)), "since": min(r["week"] for r in of("edge", True))}}


# ---------------- the picture ----------------
def draw(f, colors, path):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(im)
    font = lambda size, bold=True: ImageFont.truetype(os.path.join(FONTS, "Inter-800ExtraBold.ttf" if bold else "Inter-500Medium.ttf"), size)

    def text(x, y, s, size, fill=INK, bold=True, anchor="ls", room=None):
        """room: the text shrinks until it fits, so nothing is ever cut off."""
        while room and size > 16 and font(size, bold).getlength(s) > room:
            size -= 1
        dr.text((x, y), s, font=font(size, bold), fill=fill, anchor=anchor)
        return font(size, bold).getlength(s)

    def mark(x, y, r, size):
        """A check, a cross or a dash (tie) in a circle, centered on x, y."""
        s, col = size / 2, {"W": GOOD, "L": BAD}.get(r, MUTED)
        dr.ellipse((x - s, y - s, x + s, y + s), fill=col)
        p = {"W": [(-.42, .04), (-.1, .36), (.44, -.3)], "T": [(-.4, 0), (.4, 0)]}.get(r)
        for q in [p] if p else [[(-.32, -.32), (.32, .32)], [(-.32, .32), (.32, -.32)]]:
            dr.line([(x + a * s, y + b * s) for a, b in q], fill=BG, width=max(3, round(size / 8)), joint="curve")

    box = lambda x0, y0, x1, y1: dr.rounded_rectangle((x0, y0, x1, y1), 28, fill=CARD, outline=LINE, width=2)
    R = W - PAD
    text(PAD, 100, f["app"], 34, GOOD)
    text(R, 100, f["when"], 30, MUTED, False, "rs")
    text(PAD, 190, f"{f['label']} report card", 76, room=R - PAD)

    # Locks
    box(PAD, 228, R, 866)
    w, l, t = f["locks"]
    text(PAD + 36, 290, "Locks", 34, MUTED)
    if w + l + t:
        n = text(PAD + 36, 396, rec(w, l, t), 112)
        x = PAD + 36 + n + 32
        if w + l:
            text(x, 352, f"{round(100 * w / (w + l))}% right", 36, room=R - 36 - x)
        if f["exp"] is not None:
            text(x, 394, f"The odds expected {f['exp']:.1f} wins", 28, MUTED, False, room=R - 36 - x)
        rows = f["rows"]
        cols = 1 if len(rows) <= 8 else 2
        per = -(-len(rows) // cols)
        step, top = min(68, 420 // per), 424
        cw = (R - PAD - 72 - (cols - 1) * 28) / cols
        bh = min(44, step - 6)
        for i, r in enumerate(rows):
            x, y = PAD + 36 + (i // per) * (cw + 28), top + (i % per) * step + step / 2
            dr.rounded_rectangle((x, y - bh / 2, x + 88, y + bh / 2), 10, fill=colors.get(r["team"], "#334155"), outline="#4b5563", width=2)
            text(x + 44, y, r["team"], round(bh * .6), "#ffffff", anchor="mm")
            (_, a), (opp, b) = r["s"]
            say = {"W": "beat", "L": "lost to"}.get(r["r"], "tied")
            text(x + 108, y, f"{say} {opp} {a}–{b}", round(bh * .68), bold=False, anchor="lm", room=cw - 108 - bh - 10)
            mark(x + cw - bh / 2, y, r["r"], bh * .86)
    else:
        text(PAD + 36, 396, "None this week", 72)
        text(PAD + 36, 452, "No game had both of our grades at A or B on the same team.", 30, MUTED, False, room=R - PAD - 72)

    # every pick next to the favorites
    mid = W / 2
    for x0, x1, name, v in ((PAD, mid - 12, "All Edge picks", f["edge"]), (mid + 12, R, "Sportsbook favorites", f["fav"])):
        box(x0, 890, x1, 1040)
        text(x0 + 36, 942, name, 30, MUTED, room=x1 - x0 - 72)
        text(x0 + 36, 1008, rec(*v) if v else "Not in yet", 60, INK if v else MUTED)

    # parlays
    box(PAD, 1064, R, 1204)
    text(PAD + 36, 1116, "Parlays", 30, MUTED)
    if f["parlays"]:
        half = (R - PAD - 72) / 2
        for i, (name, sizes) in enumerate(f["parlays"]):
            x = PAD + 36 + i * half
            n = text(x, 1167, name, 23)
            for j, (k, hit) in enumerate(sizes):
                cx = x + n + 34 + j * 54
                text(cx, 1158, str(k), 26, GOOD if hit else BAD, anchor="mm")
                dr.ellipse((cx - 22, 1136, cx + 22, 1180), outline=GOOD if hit else BAD, width=3)
        text(R - 36, 1116, "Teams per parlay. Green = hit", 24, MUTED, False, "rs")
    else:
        text(PAD + 36, 1168, "None saved before kickoff this week", 32, bold=False)

    s = f["season"]
    text(PAD, 1256, f"Since Week {s['since']}: Locks {rec(*s['locks'])}, all Edge picks {rec(*s['edge'])}", 32, room=R - PAD)
    text(PAD, 1296, "Only picks saved before kickoff count. Past results don't promise future ones.", 24, MUTED, False, room=R - PAD)
    text(PAD, 1328, f["url"].split("://")[-1].rstrip("/"), 24, MUTED, False, room=R - PAD)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.quantize(128).save(path + ".tmp", "PNG", optimize=True)
    os.replace(path + ".tmp", path)


# ---------------- every run ----------------
def run(d, board, now):
    """Draws every finished week whose card is missing or shows old facts."""
    if not find_spec("PIL"):      # the cloud job installs new packages at its next hourly restart
        print("report card: waiting for the picture library")
        return 0
    st = load_json(FILE, {}) or {}
    done, new = st.setdefault("cards", {}), 0
    colors = {t: c for g in (board.get("games") or []) + (board.get("nextWeek") or []) for t, c in (g.get("colors") or {}).items()}
    colors = {**(st.get("colors") or {}), **colors}      # a team without a game this week keeps its color
    for season, week in sorted({(r["season"], r["week"]) for r in d["edge"]["rows"]}):
        if not finished(board, season, week):
            continue
        key, path = f"{season}-w{week}", os.path.join(DIR, f"{season}-w{week}.png")
        f = facts(d, board, season, week)
        old = done.get(key) or {}
        if season != board.get("season") and old:
            continue                                        # an old season's parlays are no longer on the board
        sig = hashlib.sha1(json.dumps(f, sort_keys=True).encode()).hexdigest()[:10]
        if old.get("v") == sig and os.path.exists(path):
            continue
        draw(f, colors, path)
        done[key] = {"season": season, "week": week, "wk": f["label"], "v": sig, "at": iso(now), "first": old.get("first") or iso(now),
                     "locks": f["locks"], "edge": f["edge"]}
        new += 1
    if new:
        save_json(FILE, {**st, "colors": colors})
    return new


def listed():
    """The cards for the website, newest first."""
    c = ((load_json(FILE, {}) or {}).get("cards") or {}).items()
    return [{"wk": x["wk"], "season": x["season"], "week": x["week"], "file": f"data/cards/{k}.png?v={x['v']}", "locks": x["locks"], "edge": x["edge"]}
            for k, x in sorted(c, key=lambda t: (-t[1]["season"], -t[1]["week"]))]


def push(board, rs, now, send=None):
    """One alert a week with the newest card, Tuesday from 9 AM Central."""
    ct = now.astimezone(C.CT)
    if ct.weekday() not in (1, 2) or not PUSH_FROM <= ct.hour < PUSH_TO:
        return False
    c = next(iter(listed()), None)
    x = c and load_json(FILE, {})["cards"][f"{c['season']}-w{c['week']}"]
    if not c or rs.get("card") == f"{c['season']}-w{c['week']}" or now - _dt(x["at"]) < LIVE_AFTER:
        return False
    # only the week that just ended: never an old card when a week is still being played
    if (c["season"], c["week"]) not in ((board.get("season"), board.get("week")), (board.get("season"), (board.get("week") or 0) - 1)):
        return False
    rs["card"] = f"{c['season']}-w{c['week']}"
    if send is None:
        from .push import send
    send(f"{c['wk']} report card", f"Locks {rec(*c['locks'])}, all Edge picks {rec(*c['edge'])}. Tap to share the picture.", tags="bar_chart", always=True,
         link=C.SITE["url"] + "record.html#card", picture=C.SITE["url"] + c["file"])
    return True
