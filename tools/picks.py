"""picks.py - lock a Cargaran pick for every bowl and CFP game BEFORE kickoff, grade it after the final.

Run after update_data.py (GitHub Actions, hourly):   python tools/picks.py data.js picks.json
- A pick is written once, in the last 24 hours before kickoff (game still "pre"), from that day's ratings, and is never changed afterward.
- Games already under way or over with no pick are never back-filled (no after-the-fact picks).
- Pick = pure Cargaran Rating difference (+ home-field 4.2 when not a neutral site); no Vegas line in it.
  The line at lock time is stored only so the record can be compared with Vegas.
- Grade after the final: HIT = right winner, CLOSE = right winner and margin within 3 points,
  MISS = wrong winner. (CLOSE games also count as hits.)
Writes picks.json (the locked record) and picks-record.md (plain summary for press releases).
"""
import datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from update_data import SITE, SEASON, HFA, get, game, wp, rnd, load  # noqa: E402

CLOSE_PTS = 3.0
LOCK_HOURS = 24  # lock window before kickoff: every earlier game is in the ratings, and the hourly job has many chances to catch it


def main(data_path, picks_path):
    _, D, _ = load(data_path)
    rating = {t["id"]: t.get("cargaranRating") for t in D["teams"]}
    book = json.load(open(picks_path, encoding="utf-8")) if os.path.exists(picks_path) else {"season": SEASON, "picks": []}
    have = {p["gameId"]: p for p in book["picks"]}
    ev = get(f"{SITE}/scoreboard?seasontype=3&week=1&groups=80&limit=300").get("events", [])
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    locked = graded = 0; upcoming = []
    for e in ev:
        g = game(e)
        if len(g["teams"]) != 2:
            continue
        a, b = g["teams"]
        p = have.get(g["id"])
        soon = dt.datetime.fromisoformat(g["iso"].replace("Z", "+00:00")) - dt.datetime.now(dt.timezone.utc) <= dt.timedelta(hours=LOCK_HOURS)
        if p is None and g["state"] == "pre" and not soon and rating.get(a["id"]) is not None and rating.get(b["id"]) is not None:
            home, away = (a, b) if a["home"] else (b, a); m2 = round(rating[home["id"]] - rating[away["id"]] + (0 if g["neutral"] else HFA), 1)
            f2, d2 = (home, away) if m2 >= 0 else (away, home)
            upcoming.append((g["iso"], rnd(g["name"]) if "Playoff" in g["name"] else g["name"], f2["name"], d2["name"], wp(abs(m2)), abs(m2)))
        if p is None and g["state"] == "pre" and soon and rating.get(a["id"]) is not None and rating.get(b["id"]) is not None:
            home, away = (a, b) if a["home"] else (b, a)
            mg = round(rating[home["id"]] - rating[away["id"]] + (0 if g["neutral"] else HFA), 1)
            fav, dog = (home, away) if mg >= 0 else (away, home)
            p = {"gameId": g["id"], "game": rnd(g["name"]) if "Playoff" in g["name"] else g["name"], "kickoffUtc": g["iso"],
                 "pick": fav["name"], "pickId": fav["id"], "over": dog["name"], "overId": dog["id"],
                 "winProb": wp(abs(mg)), "projectedMargin": abs(mg), "neutral": g["neutral"],
                 "vegasLineAtLock": g["line"], "lockedAtUtc": now}
            book["picks"].append(p); have[g["id"]] = p; locked += 1
        if p is not None and g["final"] and "result" not in p:
            sc = {t["id"]: float(t["score"] or 0) for t in g["teams"]}
            actual = sc[p["pickId"]] - sc[p["overId"]]
            right = actual > 0
            p["result"] = {"pickScore": sc[p["pickId"]], "overScore": sc[p["overId"]], "actualMargin": actual,
                           "marginMiss": round(abs(actual - p["projectedMargin"]), 1),
                           "grade": "MISS" if not right else ("CLOSE" if abs(actual - p["projectedMargin"]) <= CLOSE_PTS else "HIT"),
                           "gradedAtUtc": now}
            graded += 1
    book["picks"].sort(key=lambda p: p["kickoffUtc"])
    done = [p for p in book["picks"] if "result" in p]
    w = sum(p["result"]["grade"] != "MISS" for p in done)
    book["record"] = {"games": len(done), "right": w, "wrong": len(done) - w,
                      "close": sum(p["result"]["grade"] == "CLOSE" for p in done),
                      "avgMarginMiss": round(sum(p["result"]["marginMiss"] for p in done) / len(done), 1) if done else None,
                      "updatedAtUtc": now}
    json.dump(book, open(picks_path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    r = book["record"]
    md = [f"# Cargaran locked picks - {SEASON} bowls and CFP", "",
          f"Record: **{r['right']}-{r['wrong']} in {r['games']} games** (close calls, winner and margin within {CLOSE_PTS:g} points: {r['close']})"
          + (f"; average miss on the margin {r['avgMarginMiss']} points." if done else "; grading starts with the first final."),
          "Every pick is locked in the last 24 hours before kickoff and never edited afterward. Picks use the Cargaran Rating only (rerun after every game), no betting lines.", "",
          "| Kickoff (UTC) | Game | Pick | Win % | Margin | Vegas at lock | Result | Grade |", "|---|---|---|---|---|---|---|---|"]
    for p in book["picks"]:
        res = p.get("result")
        md.append(f"| {p['kickoffUtc'][:16]} | {p['game']} | {p['pick']} over {p['over']} | {p['winProb']}% | {p['projectedMargin']:g} | {p['vegasLineAtLock'] or '-'} | "
                  + (f"{p['pick']} {res['pickScore']:g}-{res['overScore']:g} | {res['grade']}" if res else "pending | -") + " |")
    if upcoming:
        md += ["", "## Coming up - current projection, NOT locked yet (locks 24 hours before kickoff; may change as ratings update)", "",
               "| Kickoff (UTC) | Game | Projected winner | Win % | Margin |", "|---|---|---|---|---|"]
        md += [f"| {k[:16]} | {gm} | {fa} over {da} | {pr}% | {mg:g} |" for k, gm, fa, da, pr, mg in sorted(upcoming)]
    open(os.path.join(os.path.dirname(os.path.abspath(picks_path)), "picks-record.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    print(f"picks: {locked} newly locked, {graded} newly graded, {len(book['picks'])} total; record {r['right']}-{r['wrong']} in {r['games']}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data.js", sys.argv[2] if len(sys.argv) > 2 else "picks.json")
