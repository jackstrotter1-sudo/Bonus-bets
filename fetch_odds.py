"""Pulls US moneyline odds from The Odds API and writes them to a JSON file.

Run by GitHub once a day. Needs the ODDS_API_KEY secret. Uses about one
credit per in-season sport per run.
"""
import calendar
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

US_SPORTS = {
    "americanfootball_nfl", "americanfootball_ncaaf", "basketball_nba",
    "basketball_ncaab", "basketball_wnba", "baseball_mlb", "baseball_ncaa",
    "icehockey_nhl", "mma_mixed_martial_arts", "boxing_boxing", "soccer_usa_mls",
}
# Up to 10 books cost the same as one. Pinnacle is used only for fair odds.
BOOKS = "fanduel,draftkings,betmgm,williamhill_us,espnbet,fanatics,betrivers,pinnacle"
API = "https://api.the-odds-api.com/v4"


def get(path, **params):
    params["apiKey"] = os.environ["ODDS_API_KEY"].strip()
    url = f"{API}{path}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r), r.headers.get("x-requests-remaining")


def main(out_path):
    if not os.environ.get("ODDS_API_KEY", "").strip():
        sys.exit("ODDS_API_KEY secret is missing. Add it under Settings > Secrets and variables > Actions.")
    try:
        sports, _ = get("/sports")  # free, uses no credits
    except urllib.error.HTTPError as e:
        sys.exit(f"The odds feed rejected the request ({e.code}). Check the ODDS_API_KEY secret.")
    sports = [s for s in sports if s["key"] in US_SPORTS and s.get("active") and not s.get("has_outrights")]

    events, left = [], None
    for s in sports:
        try:
            games, left = get(f"/sports/{s['key']}/odds", markets="h2h", oddsFormat="american", bookmakers=BOOKS)
        except urllib.error.HTTPError as e:
            print(f"Skipped {s['title']}: HTTP {e.code}")
            if e.code in (401, 429):
                break
            continue
        for g in games:
            books = {}
            for bm in g.get("bookmakers", []):
                m = next((m for m in bm.get("markets", []) if m["key"] == "h2h"), None)
                if m and len(m["outcomes"]) > 1:
                    books[bm["key"]] = {o["name"]: o["price"] for o in m["outcomes"]}
            if books:
                t = calendar.timegm(time.strptime(g["commence_time"], "%Y-%m-%dT%H:%M:%SZ")) * 1000
                events.append({"s": s["title"], "g": f"{g['away_team']} at {g['home_team']}", "t": t, "b": books})
        print(f"{s['title']}: {len(games)} games")

    if not events:
        sys.exit("No games came back, so the site was left as it was.")
    with open(out_path, "w") as f:
        json.dump({"at": int(time.time() * 1000), "left": left, "ev": events}, f, separators=(",", ":"))
    print(f"Saved {len(events)} games. Credits left this month: {left}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "odds.json")
