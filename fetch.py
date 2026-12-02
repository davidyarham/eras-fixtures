"""Fetches each club's season from API-Football and writes data/<club>.json for the Eras Football app.

Runs every few hours from .github/workflows/update.yml with the key in the API_FOOTBALL_KEY secret. Per club and run:
one request for the season's fixtures (every competition, friendlies too), one for the league table, and one per 20
newly finished matches for their details (scorers, cards, line-ups), which are kept from run to run (a finished match
never changes). Six clubs cost about a dozen requests a run, well inside the free plan's 100 a day.
Plain Python 3, no packages. Without the key it does nothing (and says so).
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

HOST = "https://v3.football.api-sports.io"
HERE = os.path.dirname(os.path.abspath(__file__))
FINISHED = {"FT", "AET", "PEN", "AWD", "WO"}


def get(path, **params):
    url = f"{HOST}/{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"x-apisports-key": os.environ["API_FOOTBALL_KEY"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    errors = body.get("errors")
    if errors:
        raise RuntimeError(f"{path} {params}: {errors}")
    time.sleep(6.5)  # the free plan allows 10 requests a minute
    return body.get("response", [])


def season_now(today):
    """API-Football names a season by its first year: 2026 for 2026-27 (a new season from July)."""
    return today.year if today.month >= 7 else today.year - 1


def team_id(club, prev):
    """The club's team id: remembered from the last run, else found by its exact name among England's men's clubs
    (a search also finds the women's and youth sides: "Manchester United W", "Arsenal U21")."""
    if prev.get("team"):
        return prev["team"]
    found = [t["team"] for t in get("teams", search=club["search"], country="England")]
    exact = [t for t in found if t.get("name") == club["name"] and not t.get("national")]
    if not exact:
        raise RuntimeError(f"no team named {club['name']!r} (found {[t.get('name') for t in found]})")
    return exact[0]["id"]


def side(team, ours):
    return "us" if team == ours else "them"


def details(fx, ours):
    """Scorers, cards, substitutions and line-ups of one finished match, ours and theirs."""
    events = []
    for e in fx.get("events") or []:
        kind = e.get("type")
        if kind not in ("Goal", "Card", "subst"):
            continue
        events.append({
            "min": (e.get("time") or {}).get("elapsed"),
            "extra": (e.get("time") or {}).get("extra"),
            "type": {"Goal": "goal", "Card": "card", "subst": "sub"}[kind],
            "detail": e.get("detail"),
            "side": side((e.get("team") or {}).get("id"), ours),
            "player": (e.get("player") or {}).get("name"),
            "assist": (e.get("assist") or {}).get("name"),
        })
    lineups = {}
    for l in fx.get("lineups") or []:
        who = side((l.get("team") or {}).get("id"), ours)
        lineups[who] = {
            "formation": l.get("formation"),
            "xi": [{"name": p["player"].get("name"), "num": p["player"].get("number"), "pos": p["player"].get("pos")}
                   for p in l.get("startXI") or []],
            "subs": [{"name": p["player"].get("name"), "num": p["player"].get("number"), "pos": p["player"].get("pos")}
                     for p in l.get("substitutes") or []],
        }
    return {"events": events, "lineups": lineups}


def match(fx, ours, old):
    f, lg, teams, goals = fx["fixture"], fx["league"], fx["teams"], fx["goals"]
    home = teams["home"]["id"] == ours
    opp = teams["away"] if home else teams["home"]
    status = f["status"]["short"]
    m = {
        "id": f["id"], "date": f["date"], "status": status,
        "comp": lg.get("name"), "round": lg.get("round"), "country": lg.get("country"),
        "home": home, "opp": opp.get("name"), "oppId": opp.get("id"),
        "venue": (f.get("venue") or {}).get("name"),
        "gf": goals["home"] if home else goals["away"], "ga": goals["away"] if home else goals["home"],
    }
    pens = (fx.get("score") or {}).get("penalty") or {}
    if pens.get("home") is not None:
        m["pf"], m["pa"] = (pens["home"], pens["away"]) if home else (pens["away"], pens["home"])
    if status in FINISHED and old.get(f["id"], {}).get("events") is not None:
        m["events"], m["lineups"] = old[f["id"]]["events"], old[f["id"]].get("lineups", {})
    return m


def table(rows, ours):
    out = []
    for r in rows:
        a = r.get("all") or {}
        out.append({"pos": r["rank"], "team": r["team"]["name"], "id": r["team"]["id"], "p": a.get("played"),
                    "w": a.get("win"), "d": a.get("draw"), "l": a.get("lose"), "gd": r.get("goalsDiff"),
                    "pts": r.get("points"), "form": r.get("form"), "us": r["team"]["id"] == ours})
    return out


def run_club(club, season, now):
    path = os.path.join(HERE, "data", f"{club['id']}.json")
    prev = json.load(open(path)) if os.path.exists(path) else {}
    old = {m["id"]: m for m in prev.get("matches", []) if prev.get("season") == season}
    ours = team_id(club, prev if prev.get("club") == club["id"] else {})

    matches = [match(fx, ours, old) for fx in get("fixtures", team=ours, season=season)]
    matches.sort(key=lambda m: m["date"])

    # Details for finished matches not yet fetched, 20 at a time.
    todo = [m for m in matches if m["status"] in FINISHED and "events" not in m]
    for i in range(0, len(todo), 20):
        batch = {m["id"]: m for m in todo[i:i + 20]}
        for fx in get("fixtures", ids="-".join(str(k) for k in batch)):
            batch[fx["fixture"]["id"]].update(details(fx, ours))

    # The league table: England's (a Champions League phase table comes back too; the domestic one first).
    league = None
    groups = [g["league"] for g in get("standings", team=ours, season=season) if g["league"].get("standings")]
    groups.sort(key=lambda lg: lg.get("country") != "England")
    if groups:
        lg = groups[0]
        rows = next((t for t in lg["standings"] if any(r["team"]["id"] == ours for r in t)), lg["standings"][0])
        mine = next((r for r in rows if r["team"]["id"] == ours), None)
        league = {"name": lg["name"], "position": mine["rank"] if mine else None,
                  "points": mine["points"] if mine else None, "table": table(rows, ours)}

    out = {"club": club["id"], "team": ours, "season": season, "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "league": league, "matches": matches}
    with open(path, "w") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{club['id']}: {len(matches)} matches, {len(todo)} new details, table {'yes' if league else 'no'}")


def main():
    if not os.environ.get("API_FOOTBALL_KEY"):
        print("No API_FOOTBALL_KEY yet: nothing fetched. Add it as the repo's secret.")
        return 0
    now = dt.datetime.now(dt.timezone.utc)
    season = int(os.environ.get("SEASON") or season_now(now))
    clubs = json.load(open(os.path.join(HERE, "clubs.json")))
    failed = 0
    for club in clubs:
        try:
            run_club(club, season, now)
        except Exception as e:  # one club's failure never stops the others
            failed += 1
            print(f"{club['id']}: FAILED {e}", file=sys.stderr)
    return 1 if failed == len(clubs) else 0


if __name__ == "__main__":
    sys.exit(main())
