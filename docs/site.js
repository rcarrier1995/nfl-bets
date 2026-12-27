// Everything that belongs to the owner, not to the app: name, address, who runs it. To rename the app, move it or
// hand it over, edit this file and run `python -m engine.stamp` (also updates the page title and home-screen name).
// engine/config.py reads the same file (C.SITE), so keep the part between the braces plain JSON.
window.SITE = {
  "name": "NFL Bets",
  "about": "NFL picks and prediction-market assistant. Suggestions and alerts only.",
  "owner": "Rick",
  "url": "https://rcarrier1995.github.io/nfl-bets/",
  "repo": "rcarrier1995/nfl-bets",
  "contact": "",
  "ownerTools": true,
  "syncServer": "https://ntfy.sh",
  "syncTopic": "nflbets-sync-7k2q9w4m",
  "liveScoreboard": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",
  "liveSummary": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary"
};
