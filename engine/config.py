"""Constants: teams, stadiums, thresholds, file paths."""
import json
import os
from zoneinfo import ZoneInfo

from . import sources as SRC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Tests point these at a temporary copy (tests/conftest.py) so a test run never changes the real saved data.
DOCS_DATA = os.environ.get("NFL_DOCS_DATA") or os.path.join(ROOT, "docs", "data")
STATE = os.environ.get("NFL_STATE_DIR") or os.path.join(ROOT, "state")
CONFIG_FILE = os.environ.get("NFL_CONFIG") or os.path.join(ROOT, "config.json")
CACHE = os.path.join(STATE, "cache")
CT = ZoneInfo("America/Chicago")


def _site():
    """The owner's settings (name, address, owner): docs/site.js, shared with the app."""
    with open(os.path.join(ROOT, "docs", "site.js"), encoding="utf-8") as f:
        s = f.read()
    return json.loads(s[s.index("window.SITE = ") + 14:].rstrip().rstrip(";"))


SITE = _site()

ESPN_SCOREBOARD = SRC.url("espn_scoreboard")      # every outside address lives in sources.py
ESPN_INJURIES = SRC.url("espn_injuries")   # every team, 25 newest each
ESPN_TEAM_INJURIES = SRC.url("espn_team_injuries")      # one team, every update, newest first (links only)
INJ_DAYS = 8    # an older entry on the injury list is not about this week's game
ESPN_SUMMARY = SRC.url("espn_summary")
KALSHI_BASE = SRC.url("kalshi")
KALSHI_EVENTS = KALSHI_BASE + "/events?series_ticker=KXNFLGAME&status=open&with_nested_markets=true&limit=200"
OPEN_METEO = SRC.url("open_meteo")
NFLVERSE = SRC.url("nflverse")

# ---- Pricing model (Version B, the one unified algorithm) ----
SIGMA = 13.5            # points -> probability scale
EPA_ADJ_CAP = 3.0       # +/- pts
MODEL_TAG = "k1.15-noepa"   # bump when the fair model changes: backfilled snapshots get re-priced and regraded
EPA_ADJ_WEIGHT = 0.0    # tested 0-0.75 on 2021-2026 (1,519 games): any weight made fairs worse -> 0 (EPA shown, not priced)
HOME_FIELD = 1.5        # pts, used only inside the EPA-implied margin
# Spread-to-probability scale. Fitted on 2021-2025 (1,359 games, log loss), checked on 2026 W1-11:
# k=1.15 is calibrated in every bucket; the old x0.85 / x0.80 shrink made favorites too cheap.
SHRINK = 1.15
SHRINK_FAV = 1.15
# NFL Next Gen Stats nudge (Rick 2026-12-13, research/nextgen-stats): starting QBs' career time to throw and
# aggressiveness vs the line. Walk-forward 2018-26: Brier vs line 2026 .2118->.2085, 2024-25 .2073->.2055, 2018-23 same.
NGS_PTS_TTT = 5.12      # pts per second of time to throw (home minus away)
NGS_PTS_AGGR = -0.337   # pts per point of aggressiveness % (tight-window throws)
NGS_PTS_CAP = 2.0       # never move the line more than this
LINE_MOVE_PRICED = 2.0  # pts: if the line moved this much since the injury news, the book already priced it
WEATHER_WIND = 15.0     # mph sustained, open-air
WEATHER_TEMP = 35.0     # F
QB_OUT_PTS = -3.5       # in-game QB injury only; pregame QB-out is priced in (2026-11-30)
WRCB_OUT_PTS = -3.0     # pregame, 2+ starting WR/CB out (2026-11-30 study: opp won 70% @59.5c, n 104, best +4)
VALUE_EDGE = 15.0       # cents after fees
WAIT_EDGE = 8.0
FEE_BUFFER_COMBO = 2.0
PREF_SINGLE = 65
PREF_COMBO = 20
GOOD_COMBO = 15
LOOK_DONT_BUY = 2
SHOE_IN = 70            # a shoe-in leg needs fair >= 70c
SAFE_LEG = 60           # safer combos: every leg needs a fair win chance of 60%+
LOPSIDED_SPREAD = 7.0
COMBO_MIN = 2           # combos can be any size from 2 legs up
COMBO_MAX = 16          # one leg per game; a full NFL week is at most 16 games
PTS_TO_CENTS = 2.5      # 1 pt ~ 2-3c of win prob near 50%

# Baseline backtest totals from Rick's original backtest files (Weeks 1-11, 151 games)
BASELINE = {"right": 97, "games": 151, "label": "Weeks 1–11 backtest", "through": "2026-11-21T00:00:00Z"}

# ESPN abbreviation is the house standard.
NFLVERSE_TO_ESPN = {"WAS": "WSH", "LA": "LAR", "JAC": "JAX", "OAK": "LV", "SD": "LAC", "STL": "LAR", "SL": "LAR",
                    "ARZ": "ARI", "BLT": "BAL", "CLV": "CLE", "HST": "HOU"}     # the official play-by-play text uses these
KALSHI_TO_ESPN = {"JAC": "JAX", "WAS": "WSH", "LA": "LAR"}

TEAM_NAMES = {
    "ARI": "Arizona", "ATL": "Atlanta", "BAL": "Baltimore", "BUF": "Buffalo", "CAR": "Carolina",
    "CHI": "Chicago", "CIN": "Cincinnati", "CLE": "Cleveland", "DAL": "Dallas", "DEN": "Denver",
    "DET": "Detroit", "GB": "Green Bay", "HOU": "Houston", "IND": "Indianapolis", "JAX": "Jacksonville",
    "KC": "Kansas City", "LV": "Las Vegas", "LAC": "LA Chargers", "LAR": "LA Rams", "MIA": "Miami",
    "MIN": "Minnesota", "NE": "New England", "NO": "New Orleans", "NYG": "NY Giants", "NYJ": "NY Jets",
    "PHI": "Philadelphia", "PIT": "Pittsburgh", "SF": "San Francisco", "SEA": "Seattle",
    "TB": "Tampa Bay", "TEN": "Tennessee", "WSH": "Washington",
}

# Home stadium lat/lon by ESPN abbreviation.
STADIUMS = {
    "ARI": (33.5276, -112.2626), "ATL": (33.7554, -84.4008), "BAL": (39.2780, -76.6227),
    "BUF": (42.7738, -78.7870), "CAR": (35.2258, -80.8528), "CHI": (41.8623, -87.6167),
    "CIN": (39.0954, -84.5160), "CLE": (41.5061, -81.6995), "DAL": (32.7473, -97.0945),
    "DEN": (39.7439, -105.0201), "DET": (42.3400, -83.0456), "GB": (44.5013, -88.0622),
    "HOU": (29.6847, -95.4107), "IND": (39.7601, -86.1639), "JAX": (30.3239, -81.6373),
    "KC": (39.0489, -94.4839), "LV": (36.0909, -115.1833), "LAC": (33.9535, -118.3392),
    "LAR": (33.9535, -118.3392), "MIA": (25.9580, -80.2389), "MIN": (44.9737, -93.2575),
    "NE": (42.0909, -71.2643), "NO": (29.9511, -90.0812), "NYG": (40.8128, -74.0742),
    "NYJ": (40.8128, -74.0742), "PHI": (39.9008, -75.1675), "PIT": (40.4468, -80.0158),
    "SF": (37.4030, -121.9700), "SEA": (47.5952, -122.3316), "TB": (27.9759, -82.5033),
    "TEN": (36.1665, -86.7713), "WSH": (38.9078, -76.8645),
}
# Neutral / international venues by a word in the city or venue name.
VENUE_OVERRIDES = {
    "Mexico City": (19.3029, -99.1505), "London": (51.5560, -0.2796), "Tottenham": (51.6043, -0.0664),
    "Munich": (48.2188, 11.6247), "Berlin": (52.5147, 13.2395), "Frankfurt": (50.0686, 8.6455),
    "Madrid": (40.4531, -3.6883), "Melbourne": (-37.8200, 144.9834), "Dublin": (53.3607, -6.2512),
    "Rio de Janeiro": (-22.9122, -43.2302), "São Paulo": (-23.5453, -46.4742), "Sao Paulo": (-23.5453, -46.4742),
    "Paris": (48.9245, 2.3602),
}

# Depth-chart slot -> position group used by the injury formula.
POS_GROUP = {
    "QB": "QB", "RB": "RB", "HB": "RB", "FB": "RB", "WR": "WR", "LWR": "WR", "RWR": "WR", "SWR": "WR",
    "TE": "TE", "LT": "OL", "LG": "OL", "C": "OL", "RG": "OL", "RT": "OL", "G": "OL", "T": "OL", "OL": "OL",
    "OT": "OL", "OG": "OL",
    "LDE": "DL", "RDE": "DL", "DE": "DL", "LDT": "DL", "RDT": "DL", "DT": "DL", "NT": "DL", "DL": "DL",
    "EDGE": "DL", "LEO": "DL",
    "WLB": "LB", "MLB": "LB", "SLB": "LB", "LILB": "LB", "RILB": "LB", "LOLB": "LB", "ROLB": "LB",
    "OLB": "LB", "ILB": "LB", "LB": "LB", "WILL": "LB", "MIKE": "LB", "SAM": "LB",
    "LCB": "CB", "RCB": "CB", "NB": "CB", "CB": "CB", "DB": "CB",
    "SS": "S", "FS": "S", "S": "S", "SAF": "S",
    "PK": "ST", "K": "ST", "P": "ST", "LS": "ST", "H": "ST", "PR": "ST", "KR": "ST",
}

# Injury formula (Section 9) - shrunk base points by position.
BASE_POS = {"WR": -2.0, "CB": -1.0, "DL": -1.25, "LB": -1.25, "ST": -1.0,
            "OL": 0.0, "S": 0.0, "RB": 0.0, "TE": 0.0}
RELIANCE_MEDIAN = {"WR": 0.23, "TE": 0.23, "RB": 0.49, "QB": 1.0,
                   "CB": 0.09, "S": 0.09, "DL": 0.09, "LB": 0.09, "ST": None, "OL": None}


def espn_abbr(a):
    a = (a or "").upper()
    return NFLVERSE_TO_ESPN.get(a, a)

OVERRIDES = os.path.join(STATE, "overrides.json")
try:
    import json as _json
    with open(OVERRIDES) as _f:
        BASE_POS.update((_json.load(_f) or {}).get("basePos", {}))
except Exception:
    pass


COMBO_MARKUP = 1.26   # review 2026-11-23: Kalshi combo quotes ran ~26% above legs multiplied (Sept 2026 report)


MK_SHRINK = 5   # each real quote counts like 1 of 6 votes vs the prior until more arrive


def markup_curve(m, legs_cost):
    """Markup shrinks as the combo gets pricier (Rick's quote 2026-11-24: JAX+CIN+DAL legs 61.2c, Robinhood 60.1c,
    so ~0% on favorite combos; the ~26% hold is a cheap-longshot number). 26% at ~1c, ~20% at 8c, ~1.5% at 61c."""
    return 1 + (m - 1) * (1 - legs_cost / 100) ** 3


def _cfg():
    try:
        import json
        return json.load(open(CONFIG_FILE)) or {}
    except Exception:
        return {}


def quote_factor(cfg=None):
    """Real Robinhood quotes vs the curve: shrunk average of quote / (legs x curve)."""
    cfg = _cfg() if cfg is None else cfg
    m = float(cfg.get("comboMarkup") or COMBO_MARKUP)
    q = [x for x in cfg.get("comboQuotes") or [] if x.get("legs") and x.get("quote")]
    if not q:
        return 1.0
    r = sum(x["quote"] / (x["legs"] * markup_curve(m, x["legs"])) for x in q)
    return (MK_SHRINK + r) / (MK_SHRINK + len(q))


def combo_markup(n, legs_cost=None):
    """Estimated Robinhood combo quote vs legs multiplied. Without a cost: flat ~26% (old behavior).
    With the legs' cost: the curve above, scaled by Rick's real quotes. Huge combos keep the old steeper curve."""
    if n < 2:
        return 1.0
    cfg = _cfg()
    m = float(cfg.get("comboMarkup") or COMBO_MARKUP)
    if legs_cost is not None:
        m = markup_curve(m, legs_cost) * quote_factor(cfg)
    old = _old_markup(n)
    try:
        import numpy as np
        if isinstance(m, np.ndarray):
            return np.maximum(m, old)
    except Exception:
        pass
    return max(m, old)


def _old_markup(n, legs_cost=None):
    """Estimated combo quote vs the legs multiplied (Robinhood prices big combos above the product).
    Estimate only: ~1.0 up to 3 legs, ~1.07 at 8, ~1.22 at 10, +8% a leg beyond. Always check the real quote."""
    if n <= 3:
        return 1.0
    if n <= 8:
        return 1.0 + 0.07 * (n - 3) / 5
    if n <= 10:
        return 1.07 + 0.075 * (n - 8)
    return 1.22 * 1.08 ** (n - 10)
