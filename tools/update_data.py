"""Path to the Postseason - automatic data refresh (Claude, Dec 17, 2026).

Runs on GitHub Actions (see .github/workflows/refresh.yml) or by hand: python update_data.py [path/to/data.js]
Pulls ESPN's public college-football data and rewrites data.js:
  records, CFP / AP / Coaches rankings, CFP seeds, conference title-game results,
  bowl and playoff matchups (date, site, TV, DraftKings line, final score), every team's path text,
  the overview (title games, playoff field, first-round games, first teams out, top-25 lists).
Kept as-is: Cargaran Ratings (they change only when the rating engine is re-run), the bowl ladders and
rules in "reference", and the locked bowl predictions block (window.CARGARAN_BOWL_PREDICTIONS) - those are
pre-kickoff predictions and are never edited.
Purity rule: the Cargaran Rating never uses Vegas lines; lines are only shown and used for grading.
Standard library only. Exit 0 with no change when ESPN data is incomplete (the old file stays live)."""
import datetime as dt, json, math, re, sys, time, urllib.request
from zoneinfo import ZoneInfo

SITE = "https://site.api.espn.com/apis/site/v2/sports/football/college-football"
STAND = "https://site.api.espn.com/apis/v2/sports/football/college-football/standings?season={y}"
SEASON = 2026
HFA, SIGMA = 4.2, 16.06  # engine v0.3 settings (engine_config_v03.json)
try:
    ET = ZoneInfo("America/New_York")
except Exception:  # Windows without tzdata: bowl season (Dec-Jan) is Eastern Standard Time
    ET = dt.timezone(dt.timedelta(hours=-5), "ET")


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (path-to-the-postseason refresh)"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except Exception as e:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def wp(margin):
    return round(100 * 0.5 * (1 + math.erf(margin / SIGMA / math.sqrt(2))))


def when(iso):
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ET)
    h = t.strftime("%I:%M %p").lstrip("0").lower().replace("am", "a.m.").replace("pm", "p.m.")
    return t.strftime("%a, %b ") + str(t.day), h + " ET"


def game(e):
    """flatten one ESPN event"""
    c = e["competitions"][0]; v = c.get("venue") or {}; a = v.get("address") or {}
    teams = []
    for x in c["competitors"]:
        rec = next((r.get("summary") for r in x.get("records", []) if r.get("type") in ("total", None) or r.get("name") == "overall"), None)
        teams.append({"id": x["team"]["id"], "name": x["team"].get("displayName"), "short": x["team"].get("location"), "home": x.get("homeAway") == "home",
                      "score": x.get("score"), "winner": bool(x.get("winner")), "seed": (x.get("curatedRank") or {}).get("current"), "record": rec})
    odds = (c.get("odds") or [{}])[0] or {}
    day, hour = when(e["date"])
    note = ((c.get("notes") or [{}])[0] or {}).get("headline", "")
    return {"id": e["id"], "name": note, "iso": e["date"], "day": day, "hour": hour, "final": e["status"]["type"].get("completed", False),
            "state": e["status"]["type"].get("state"), "neutral": c.get("neutralSite", False), "venue": v.get("fullName", ""),
            "place": ", ".join(p for p in (a.get("city"), a.get("state")) if p), "tv": ", ".join(sum((b.get("names", []) for b in c.get("broadcasts", [])), [])),
            "line": odds.get("details"), "ou": odds.get("overUnder"), "book": (odds.get("provider") or {}).get("name"), "teams": teams}


def rnd(name):
    """short round name: "First Round", "Quarterfinal at the Rose Bowl", "National Championship" """
    n = re.sub(r"^College Football Playoff\s*", "", name or ""); n = re.sub(r"\s+Game$", "", n)
    return re.sub(r"\s+Presented by .*$", "", n).strip() or name


def vs(o):
    if not o["name"] or re.search(r"\bTBD\b", o["name"]) or (o["seed"] or 0) > 25:
        return "the first-round winner" if o.get("seed") in (None, 99) else "TBD"
    return (f"No. {o['seed']} " if o["seed"] else "") + o["name"]


def opp(g, tid):
    return next(t for t in g["teams"] if t["id"] != tid)


def me(g, tid):
    return next(t for t in g["teams"] if t["id"] == tid)


def site(g):
    return " · ".join(p for p in (g["venue"], g["place"]) if p)


def result_line(g, tid, short):
    a, b = me(g, tid), opp(g, tid)
    return f"{short} {'beat' if a['winner'] else 'lost to'} {b['name']} {a['score']}-{b['score']}"


def line_text(g):
    if not g["line"]:
        return ""
    return f" Line: {g['line']}" + (f", over/under {g['ou']}" if g["ou"] else "") + (f" ({g['book']})" if g["book"] else "") + "."


def load(path):
    t = open(path, encoding="utf-8").read()
    s = t.index("{"); obj, end = json.JSONDecoder().raw_decode(t[s:])
    return t[:s], obj, t[s + end:]


def main(path):
    head, D, tail = load(path)
    teams = {t["id"]: t for t in D["teams"]}
    # ---- ESPN pulls
    R = get(f"{SITE}/rankings?season={SEASON}")
    lists = {r["name"]: r for r in R.get("rankings", [])}
    pick = lambda pat: next((v for k, v in lists.items() if re.search(pat, k, re.I)), None)
    cfp, seeds, ap, coaches = pick("playoff committee"), pick("playoff seeding"), pick(r"^AP"), pick("coaches")
    post = [game(e) for e in get(f"{SITE}/scoreboard?seasontype=3&week=1&groups=80&limit=300").get("events", [])]
    title = []
    for wk in (13, 14, 15, 16):
        for e in get(f"{SITE}/scoreboard?seasontype=2&week={wk}&groups=80&limit=300").get("events", []):
            g = game(e)
            if re.search(r"championship", g["name"], re.I) and not re.search(r"national", g["name"], re.I):
                title.append(g)
    if not post or not cfp:
        print("ESPN data incomplete (postseason or CFP list missing) - data.js left unchanged"); return 0
    # records from standings (all conferences)
    rec = {}
    def walk(n):
        for ent in ((n.get("standings") or {}).get("entries") or []):
            st = {s.get("name"): s.get("value") for s in ent.get("stats", [])}
            st.update({s.get("type") or s.get("name"): s.get("summary") or s.get("displayValue") for s in ent.get("stats", []) if s.get("type")})
            rec[ent["team"]["id"]] = st
        for ch in n.get("children", []) or []:
            walk(ch)
    try:
        walk(get(STAND.format(y=SEASON)))
    except Exception:
        pass
    # ---- per-team facts
    rank_of = lambda lst: {r["team"]["id"]: r["current"] for r in (lst or {}).get("ranks", [])}
    cfpR, seedR, apR, coR = rank_of(cfp), rank_of(seeds), rank_of(ap), rank_of(coaches)
    pgames = {}
    for g in post:
        for t in g["teams"]:
            pgames.setdefault(t["id"], []).append(g)
    tgame = {t["id"]: g for g in title for t in g["teams"]}
    champ_of = {}
    for g in title:
        conf = next((teams[t["id"]]["conference"] for t in g["teams"] if t["id"] in teams), None)
        if conf and g["final"]:
            w = next((t for t in g["teams"] if t["winner"]), None)
            if w:
                champ_of[conf] = w["name"]
    for tid, t in teams.items():
        st = rec.get(tid, {})
        w_, l_ = st.get("wins"), st.get("losses")
        if (w_ is None or l_ is None) and re.fullmatch(r"\d+-\d+", str(st.get("total") or st.get("overall") or "")):
            w_, l_ = str(st.get("total") or st.get("overall")).split("-")
        if w_ is not None and l_ is not None:
            t["wins"], t["losses"] = int(float(w_)), int(float(l_))
        played = [g for g in pgames.get(tid, []) if g["final"]]
        t["cfpRank"] = cfpR.get(tid); t["apRank"] = apR.get(tid); t["coachesRank"] = coR.get(tid); t["playoffSeed"] = seedR.get(tid)
        p = t.setdefault("path", {}); short = t["short"]; conf = t["conference"]
        # title
        g = tgame.get(tid)
        if g and g["final"]:
            won = me(g, tid)["winner"]
            t["titleStatus"] = "in" if won else "eliminated"
            p["titleHeadline"] = f"{conf} champion" if won else f"Lost the {conf} title game"
            p["titleDetail"] = f"{result_line(g, tid, short)} in the {g['name'] or conf + ' Championship'} on {g['day']} at {site(g)}."
        elif g:
            t["titleStatus"] = "in"; p["titleHeadline"] = f"In the {conf} title game"
            p["titleDetail"] = f"{short} vs. {opp(g, tid)['name']} — {g['day']} · {g['hour']}, {site(g)}" + (f", on {g['tv']}" if g["tv"] else "") + "." + line_text(g)
        else:
            t["titleStatus"] = "eliminated"
            p["titleHeadline"] = "No conference title game" if conf == "Independent" else f"Not in the {conf} title game"
            p["titleDetail"] = (f"{champ_of[conf]} won the {conf} title." if conf in champ_of else "Independents do not play for a conference title." if conf == "Independent" else "")
        p["titleStatus"] = t["titleStatus"]
        # bowl / playoff game
        gs = sorted(pgames.get(tid, []), key=lambda g: g["iso"]); nxt = next((g for g in gs if not g["final"]), None)
        seed = t["playoffSeed"]; last = played[-1] if played else None
        lost_out = last is not None and not me(last, tid)["winner"]
        if seed:
            t["bowlStatus"] = "playoff"; t["playoffStatus"] = "in"
            bye = " · first-round bye" if seed <= 4 else ""
            p["playoffHeadline"] = f"No. {seed} seed in the College Football Playoff{bye}"
            hist = " ".join(result_line(g, tid, short) + f" ({g['name'].replace('College Football Playoff ', '')})." for g in played)
            if lost_out:
                p["playoffHeadline"] = f"No. {seed} seed — season over"
                p["playoffDetail"] = hist
            elif nxt:
                o = opp(nxt, tid)
                p["playoffDetail"] = (hist + " " if hist else "") + f"Next: {rnd(nxt['name'])} vs. {vs(o)} — {nxt['day']} · {nxt['hour']}, {site(nxt)}" + (f", on {nxt['tv']}" if nxt["tv"] else "") + "." + line_text(nxt)
            elif last and me(last, tid)["winner"] and re.search("national championship", last["name"], re.I):
                p["playoffHeadline"] = "National champion"; p["playoffDetail"] = hist
            else:
                p["playoffDetail"] = (hist + " " if hist else "") + ("Waits for its first-round opponent." if seed <= 4 else "")
            g = nxt or last
            p["bowlHeadline"] = "In the College Football Playoff"
            p["bowlDetail"] = p["playoffDetail"]
        else:
            t["playoffStatus"] = "out"
            p["playoffHeadline"] = "Not in the 12-team field"
            p["playoffDetail"] = f"No. {t['cfpRank']} in the final CFP rankings." if t["cfpRank"] else "Unranked in the final CFP rankings."
            g = gs[0] if gs else None
            if g:
                o = opp(g, tid); t["bowlStatus"] = "eligible"
                p["bowlHeadline"] = f"{g['name']} vs. {o['name']}"
                p["bowlDetail"] = (result_line(g, tid, short) + "." if g["final"] else f"{g['day']} · {g['hour']}, {site(g)}" + (f", on {g['tv']}" if g["tv"] else "") + "." + line_text(g))
            else:
                t["bowlStatus"] = "out"; p["bowlHeadline"] = "No bowl game this season"
                p["bowlDetail"] = f"Finished {t['wins']}-{t['losses']}" + (" — bowl-eligible but not selected." if t["wins"] >= 6 else ".")
        if g:
            p["bowlName"] = ("CFP " + rnd(g["name"])) if re.search("Playoff", g["name"]) else re.sub(r"\s+Presented by .*$", "", g["name"]); p["bowlDate"] = g["day"]; p["bowlLocation"] = g["place"]
        else:
            p["bowlName"] = p["bowlDate"] = p["bowlLocation"] = None
        p["bowlStatus"] = t["bowlStatus"]; p["playoffStatus"] = t["playoffStatus"]; p["playoffSeed"] = seed
    # ---- overview
    ov = D["overview"]; byname = {t["name"]: t for t in teams.values()}; rating = lambda n: (byname.get(n) or {}).get("cargaranRating")
    old_tg = {g.get("conference"): g for g in ov.get("titleGames", [])}
    tg = []
    for g in title:
        conf = next((teams[x["id"]]["conference"] for x in g["teams"] if x["id"] in teams), g["name"])
        A, B = g["teams"][0], g["teams"][1]; o = dict(old_tg.get(conf, {}))
        o.update({"conference": conf, "teamA": A["name"], "teamB": B["name"], "dateLabel": f"{g['day']} · {g['hour']}", "site": site(g), "tv": g["tv"]})
        if g["final"]:
            w, l = (A, B) if A["winner"] else (B, A); o["note"] = f"Final: {w['name']} {w['score']}, {l['name']} {l['score']}."
        if o.get("cargaranEstimate") and {o.get("teamA"), o.get("teamB")} != {(old_tg.get(conf) or {}).get("teamA"), (old_tg.get(conf) or {}).get("teamB")}:
            o.pop("cargaranEstimate")
        tg.append(o)
    if tg:
        ov["titleGames"] = tg
    if seedR:
        ov["projectedField"] = [{"seed": s, "team": teams[i]["name"] if i in teams else i,
                                 "note": f"{teams[i]['wins']}-{teams[i]['losses']}" + (f" · {teams[i]['conference']} champion" if champ_of.get(teams[i]["conference"]) == teams[i]["name"] else "")}
                                for i, s in sorted(seedR.items(), key=lambda kv: kv[1]) if i in teams]
        first = [g for g in post if re.search("first round", g["name"], re.I)]
        mm = []
        for g in sorted(first, key=lambda g: g["iso"]):
            h = next(x for x in g["teams"] if x["home"]); v = opp(g, h["id"])
            hn, vn = teams.get(h["id"], {}).get("name", h["name"]), teams.get(v["id"], {}).get("name", v["name"])
            m = {"hostSeed": seedR.get(h["id"]), "hostTeam": hn, "visitorSeed": seedR.get(v["id"]), "visitorTeam": vn}
            if rating(hn) is not None and rating(vn) is not None:
                mg = round(rating(hn) - rating(vn) + (0 if g["neutral"] else HFA), 1)
                m["cargaranEstimate"] = {"winProbA": wp(mg), "winProbB": 100 - wp(mg), "projectedMargin": mg}
            if g["final"]:
                m["final"] = f"{h['name']} {h['score']}, {v['name']} {v['score']}"
            mm.append(m)
        if mm:
            ov["playoffMatchups"] = mm
        ov["firstOut"] = [{"team": teams[i]["name"], "note": f"No. {r} in the final CFP rankings."} for i, r in sorted(cfpR.items(), key=lambda kv: kv[1]) if i in teams and i not in seedR][:3]
    top = lambda d: [{"rank": r, "team": teams[i]["name"], "record": f"{teams[i]['wins']}-{teams[i]['losses']}"} for i, r in sorted(d.items(), key=lambda kv: kv[1]) if i in teams]
    if cfpR:
        ov["rankings"] = top(cfpR)
    ov["apTop25"], ov["coachesTop25"] = top(apR), top(coR)
    for r in ov.get("cargaranTop25", []):
        t = byname.get(r["team"])
        if t:
            r["record"] = f"{t['wins']}-{t['losses']}"
    now = dt.datetime.now(ET)
    D["asOf"] = ov["asOf"] = now.strftime("%A, %B ") + str(now.day) + now.strftime(", %Y")
    D["weekLabel"] = ov["weekLabel"] = "Postseason · bowls and the College Football Playoff" if any(not g["final"] for g in post) else "Season complete"
    D["rankingsLabel"] = ov["rankingsLabel"] = f"CFP rankings: {cfp.get('headline', 'final committee release').replace('2026 NCAA Football Rankings - ', '')}"
    ov["captions"] = {
        "titleGames": "Conference championship games and final scores. Win probabilities, where shown, are the Cargaran model estimates made before kickoff.",
        "field": "The 12-team field from the committee's seeding — seeds 1-4 get first-round byes; seeds 5-8 host first-round games.",
        "firstRound": "First round — Cargaran model estimates from the Cargaran Ratings (home field 4.2 points)."}
    rounds = {}
    for g in post:
        if re.search("Playoff", g["name"]):
            k = "First round" if re.search("first round", g["name"], re.I) else "Quarterfinals" if re.search("quarterfinal", g["name"], re.I) else "Semifinals" if re.search("semifinal", g["name"], re.I) else "Title game" if re.search("national championship", g["name"], re.I) else None
            if k:
                rounds.setdefault(k, []).append(g["iso"])
    def span(isos):
        ds = sorted({when(i)[0].split(", ")[1] for i in isos}, key=lambda d: [dd["iso"] for dd in post if when(dd["iso"])[0].endswith(d)][0])
        return ds[0] if len(ds) == 1 else ds[0] + "–" + ds[-1].split(" ")[-1] if ds[0].split(" ")[0] == ds[-1].split(" ")[0] else ds[0] + "–" + ds[-1]
    ov["headerNote"] = "CFP: " + " · ".join(f"{k} {span(v)}" for k, v in sorted(rounds.items(), key=lambda kv: min(kv[1])))
    D["updatedAtUtc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    head = re.sub(r"^// Path to the Postseason.*?\n(?=window\.CARGARAN_SNAPSHOT)",
                  "// Path to the Postseason — bundled data, refreshed automatically from ESPN's public data by update_data.py\n"
                  "// (records, CFP/AP/Coaches rankings, CFP seeds, title games, bowls and playoff games, lines, final scores).\n"
                  "// Cargaran Ratings are rerun by ratings.py on every completed game; they never use polls or Vegas lines.\n", head, flags=re.S)
    new = head + json.dumps(D, ensure_ascii=False, indent=1) + tail
    if new != open(path, encoding="utf-8").read():
        open(path, "w", encoding="utf-8", newline="\n").write(new); print("data.js updated", D["asOf"])
    else:
        print("no change")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "data.js"))
