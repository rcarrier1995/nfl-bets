"""Every outside data address the engine uses, in one place, so a licensed feed can replace a free one later.

Each entry: the address, who runs it, what it gives, and "sell" = what has to happen before the app is sold
(the "Selling the app" guide has the details). A test fails if an address shows up in any other
engine file.

To replace a feed:
  1. Same kind of answer, new address: change "url" here.
  2. Different provider: write one function that takes the old address (it holds the game, team or week id), calls the
     new provider and returns the answer in the OLD shape, and register it: REPLACE["espn_"] = my_function.
     fetch._get then uses it for every address whose name starts with "espn_". Nothing else changes.
     (Sportsbook odds, Polymarket and expert picks have their own small readers: odds.py, books.py, feeds.py, experts.py.)
The phone also reads live scores straight from ESPN: those two addresses are in docs/site.js.
"""
import re

_SITE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
_STAND = "https://site.api.espn.com/apis/v2/sports/football/nfl/standings"
_ESPN = "replace with a licensed feed"

SOURCES = {
    "espn_scoreboard": {"url": f"{_SITE}/scoreboard", "by": "ESPN", "gives": "schedule, scores, one sportsbook line", "sell": _ESPN},
    "espn_injuries": {"url": f"{_SITE}/injuries", "by": "ESPN", "gives": "injury list, every team", "sell": _ESPN},
    "espn_team_injuries": {"url": "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/teams/{t}/injuries?limit=200",
                           "by": "ESPN", "gives": "one team's older injury updates", "sell": _ESPN},
    "espn_summary": {"url": f"{_SITE}/summary", "by": "ESPN", "gives": "plays, box score, win chance", "sell": _ESPN},
    "espn_news": {"url": f"{_SITE}/news?limit=50", "by": "ESPN", "gives": "headlines", "sell": _ESPN},
    "espn_team_news": {"url": f"{_SITE}/news?limit=50&team=" + "{t}", "by": "ESPN", "gives": "one team's headlines", "sell": _ESPN},
    "espn_depth": {"url": _SITE + "/teams/{t}/depthcharts", "by": "ESPN", "gives": "depth charts", "sell": _ESPN},
    "espn_schedule": {"url": _SITE + "/teams/{t}/schedule?season={y}", "by": "ESPN", "gives": "a team's games", "sell": _ESPN},
    "espn_standings": {"url": _STAND + "?season={season}", "by": "ESPN", "gives": "standings", "sell": _ESPN},
    "espn_roster": {"url": "https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/{e}/competitions/{e}/competitors",
                    "by": "ESPN", "gives": "game-day inactives", "sell": _ESPN},
    "kalshi": {"url": "https://external-api.kalshi.com/trade-api/v2", "by": "Kalshi", "gives": "contract prices",
               "sell": "written permission"},
    "open_meteo": {"url": "https://api.open-meteo.com/v1/forecast", "by": "Open-Meteo", "gives": "weather",
                   "sell": "paid plan"},
    "nflverse": {"url": "https://github.com/nflverse/nflverse-data/releases/download", "by": "nflverse",
                 "gives": "play-by-play, stats, snaps, injuries history", "sell": "credit it; confirm the terms"},
    "sleeper": {"url": "https://api.sleeper.app/v1/players/nfl", "by": "Sleeper", "gives": "second starter check",
                "sell": "confirm the terms or drop"},
    "odds_api": {"url": "https://api.the-odds-api.com/v4/sports/americanfootball_nfl/odds", "by": "The Odds API",
                 "gives": "sportsbook odds", "sell": "bigger plan"},
    "rundown": {"url": "https://therundown.io/api/v2/sports/2/events/{ds}", "by": "TheRundown", "gives": "extra sportsbook odds",
                "sell": "paid plan or drop"},
    "polymarket": {"url": "https://gamma-api.polymarket.com/events?series_id=12185&closed=false&limit=50&offset={off}",
                   "by": "Polymarket", "gives": "second market price", "sell": "confirm the terms or drop"},
    "cbs_experts": {"url": "https://www.cbssports.com/nfl/picks/experts/{kind}/{week}/", "by": "CBS Sports",
                    "gives": "expert picks", "sell": "license or drop"},
    "nfl_experts": {"url": "https://www.nfl.com/news/nfl-picks-week-{week}-{season}-nfl-season", "by": "NFL.com",
                    "gives": "expert picks", "sell": "license or drop"},
    "nfl_experts_alt": {"url": "https://www.nfl.com/news/nfl-week-{week}-picks-upset-and-score-predictions-matchup-breakdowns-for-every-game",
                        "by": "NFL.com", "gives": "expert picks", "sell": "license or drop"},
}

REPLACE = {}    # "espn_" or "espn_scoreboard" -> function(old_url) returning the answer in the old shape


def url(name):
    return SOURCES[name]["url"]


def name_of(address):
    """Which source an address belongs to (longest match wins), or None."""
    best = None
    for n, s in SOURCES.items():
        pat = "[^/?]+".join(re.escape(p) for p in re.split(r"\{\w+\}", s["url"].split("?")[0]))
        m = re.match(pat + r"(?=$|[/?])", address)
        if m and (best is None or m.end() > best[0]):
            best = (m.end(), n)
    return best and best[1]


def replacement(address):
    """The licensed stand-in for this address, if one is registered."""
    if not REPLACE:
        return None
    n = name_of(address)
    hits = [k for k in REPLACE if n and n.startswith(k)]
    return REPLACE[max(hits, key=len)] if hits else None
