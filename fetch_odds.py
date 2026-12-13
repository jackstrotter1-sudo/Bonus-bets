"""Pulls US moneyline odds from The Odds API and writes them to a JSON file.

Run by GitHub when you tap Update odds. Uses the ODDS_API_KEY secret and,
if set, ODDS_API_KEY_2, spending from whichever key has more credits left.
Costs about one credit per in-season sport per run.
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

KEYS = {}  # secret name -> key
for name in ("ODDS_API_KEY", "ODDS_API_KEY_2"):
    k = os.environ.get(name, "").strip()
    if k:
        KEYS[name] = k
left = {}  # secret name -> credits left (None until known)
dead = set()


def call(name, path, **params):
    params["apiKey"] = KEYS[name]
    url = f"{API}{path}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=30) as r:
        rem = r.headers.get("x-requests-remaining")
        if rem is not None:
            left[name] = int(float(rem))
        return json.load(r)


def pick():
    usable = [n for n in KEYS if n not in dead and (left.get(n) is None or left[n] > 0)]
    if not usable:
        return None
    return max(usable, key=lambda n: 10**9 if left.get(n) is None else left[n])


def reason(e):
    try:
        return json.loads(e.read()).get("message", "")
    except Exception:
        return ""


def main(out_path):
    if not KEYS:
        sys.exit("ODDS_API_KEY secret is missing. Add it under Settings > Secrets and variables > Actions.")

    sports = None
    for name in KEYS:  # /sports is free; this also checks each key and reads its credits
        try:
            sports = call(name, "/sports")
        except urllib.error.HTTPError as e:
            dead.add(name)
            print(f"{name} was rejected ({e.code}) {reason(e)}")
    if sports is None:
        sys.exit("Every API key was rejected. Check the secrets.")
    sports = [s for s in sports if s["key"] in US_SPORTS and s.get("active") and not s.get("has_outrights")]

    events = []
    for s in sports:
        games = None
        for _ in range(len(KEYS) + 1):
            name = pick()
            if name is None:
                break
            try:
                games = call(name, f"/sports/{s['key']}/odds", markets="h2h", oddsFormat="american", bookmakers=BOOKS)
                break
            except urllib.error.HTTPError as e:
                msg = reason(e)
                if e.code == 401:  # out of credits or bad key: switch keys
                    dead.add(name)
                    print(f"{name} stopped working ({msg}). Trying the other key.")
                elif e.code == 429:  # too fast: wait and retry
                    time.sleep(2)
                else:
                    print(f"Skipped {s['title']}: HTTP {e.code} {msg}")
                    break
        if games is None:
            if pick() is None:
                print("No credits left on any key.")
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
    total = sum(v for n, v in left.items() if v is not None and n not in dead)
    with open(out_path, "w") as f:
        json.dump({"at": int(time.time() * 1000), "left": total, "ev": events}, f, separators=(",", ":"))
    print(f"Saved {len(events)} games. Credits left: " + ", ".join(f"{n} {left.get(n)}" for n in KEYS))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "odds.json")
