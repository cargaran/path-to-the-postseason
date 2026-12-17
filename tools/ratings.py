"""ratings.py - rerun the Cargaran Rating on every completed 2026 game (regular season + title games + bowls + CFP).

Run first in the hourly job:   python tools/ratings.py data.js
Method = house-ratings-poc/model.py fit_margin, unchanged except K_CAP = 40 (Danny's Nov 29, 2026 decision):
least squares on K*tanh(margin/K), one home-field parameter, ridge prior of 2 games vs an average team,
FCS opponents are rated nodes but never ranked, ratings recentered so the FBS average is 0
(unit: points vs an average FBS team on a neutral field). Pure rating: no polls, no betting lines.
Writes cargaranRating / cargaranRank for every FBS team and overview.cargaranTop25 (+ ratingsAsOf / ratingsGames).
Leaves data.js unchanged if ESPN returns too few games.
"""
import datetime as dt, json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from update_data import SITE, get, load  # noqa: E402

K_CAP, RIDGE, MIN_GAMES = 40.0, 2.0, 700


def games():
    seen, out = set(), []
    urls = [f"{SITE}/scoreboard?seasontype=2&week={w}&groups=80&limit=300" for w in range(1, 17)]
    urls.append(f"{SITE}/scoreboard?seasontype=3&week=1&groups=80&limit=300")
    for u in urls:
        for e in get(u).get("events", []):
            c = e["competitions"][0]
            if e["id"] in seen or not e["status"]["type"].get("completed") or len(c["competitors"]) != 2:
                continue
            h = next((x for x in c["competitors"] if x.get("homeAway") == "home"), None)
            a = next((x for x in c["competitors"] if x.get("homeAway") == "away"), None)
            try:
                hs, as_ = float(h["score"]), float(a["score"])
            except (TypeError, ValueError, KeyError):
                continue
            seen.add(e["id"])
            out.append({"h": h["team"]["id"], "a": a["team"]["id"], "hs": hs, "as": as_, "neutral": bool(c.get("neutralSite")), "date": e["date"]})
    return out


def fit(G, fbs):
    teams = sorted({g["h"] for g in G} | {g["a"] for g in G}); ix = {t: i for i, t in enumerate(teams)}; N = len(teams)
    X = np.zeros((len(G), N + 1)); y = np.zeros(len(G))
    for r, g in enumerate(G):
        y[r] = K_CAP * np.tanh((g["hs"] - g["as"]) / K_CAP)
        X[r, ix[g["h"]]] = 1.0; X[r, ix[g["a"]]] = -1.0; X[r, N] = 0.0 if g["neutral"] else 1.0
    A = X.T @ X; A[np.arange(N), np.arange(N)] += RIDGE
    sol = np.linalg.solve(A, X.T @ y)
    shift = np.mean([sol[ix[t]] for t in fbs if t in ix])
    return {t: float(sol[ix[t]] - shift) for t in teams}, float(sol[N])


def main(path):
    head, D, tail = load(path)
    fbs = {t["id"] for t in D["teams"]}
    G = games()
    if len(G) < MIN_GAMES:
        print(f"ratings: only {len(G)} completed games from ESPN - data.js left unchanged"); return 0
    R, hfa = fit(G, fbs)
    order = sorted((t for t in D["teams"] if t["id"] in R), key=lambda t: -R[t["id"]])
    for i, t in enumerate(order, 1):
        t["cargaranRating"], t["cargaranRank"] = round(R[t["id"]], 2), i
    ov = D["overview"]
    ov["cargaranTop25"] = [{"rank": i, "team": t["name"], "rating": t["cargaranRating"], "record": f"{t.get('wins', 0)}-{t.get('losses', 0)}"}
                           for i, t in enumerate(order[:25], 1)]
    last = max(g["date"] for g in G)
    ov["ratingsAsOf"] = dt.datetime.fromisoformat(last.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    ov["ratingsGames"] = len(G)
    open(path, "w", encoding="utf-8").write(head + json.dumps(D, indent=1, ensure_ascii=False) + tail)
    print(f"ratings: {len(G)} games through {ov['ratingsAsOf']}, fitted home field {hfa:.2f}; top 5 "
          + ", ".join(f"{t['short']} {t['cargaranRating']}" for t in order[:5]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "data.js"))
