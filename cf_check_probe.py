"""Службове 1.01: три періоди аудиторії сайту (жовтень / після захисту сервера / Cloudflare). Лише агрегати."""
import ga4, gsc, collections as C
P = [("A жовтень", "2026-10-01", "2026-10-31"), ("B 25.11-17.12", "2026-11-25", "2026-12-17"), ("C 23-31.12", "2026-12-23", "2026-12-31")]
days = {"A жовтень": 31, "B 25.11-17.12": 23, "C 23-31.12": 9}
tok = ga4._token()
M = [{"name": "activeUsers"}, {"name": "sessions"}, {"name": "screenPageViews"}, {"name": "engagedSessions"}, {"name": "userEngagementDuration"}]
for lbl, a, b in P:
    r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "metrics": M}, tok))[0]
    u, s, v, e, d = map(float, r); n = days[lbl]
    print(f"TOT|{lbl}|users/day {u/n:.0f}|sessions/day {s/n:.0f}|views/day {v/n:.0f}|engaged {100*e/s:.0f}%|engagement sec/user {d/u:.0f}")
    r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "dimensions": [{"name": "sessionDefaultChannelGroup"}, {"name": "deviceCategory"}],
        "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}], "limit": 100}, tok))
    ch = C.defaultdict(lambda: [0, 0])
    for g, dev, s_, e_ in r:
        k = g + (" (комп)" if g == "Direct" and dev == "desktop" else (" (моб)" if g == "Direct" else ""))
        ch[k][0] += int(s_); ch[k][1] += int(e_)
    print(f"CH|{lbl}|" + "; ".join(f"{k}={v[0]/n:.0f}/д ({100*v[1]/max(1,v[0]):.0f}% залуч.)" for k, v in sorted(ch.items(), key=lambda x: -x[1][0])[:9]))
    r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "dimensions": [{"name": "sessionSource"}],
        "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}], "limit": 20, "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}, tok))
    print(f"SRC|{lbl}|" + "; ".join(f"{x[0]}={int(x[1])/n:.0f}/д ({100*int(x[2])/max(1,int(x[1])):.0f}%)" for x in r[:12]))
    r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "dimensions": [{"name": "sessionSource"}], "metrics": [{"name": "sessions"}], "limit": 200}, tok))
    ai = {x[0]: int(x[1]) for x in r if any(w in x[0].lower() for w in ("chatgpt", "openai", "perplexity", "gemini", "copilot", "claude", "bard", "deepseek"))}
    print(f"AI|{lbl}|{ai}")
for lbl, a, b in [("жовтень", "2026-10-01", "2026-10-31"), ("листопад", "2026-11-01", "2026-11-30"), ("грудень", "2026-12-01", "2026-12-31")]:
    r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "metrics": [{"name": "activeUsers"}, {"name": "screenPageViews"}]}, tok))[0]
    print(f"MON|{lbl}|users {r[0]}|views {r[1]}")
t = gsc._token(); site = next(x["siteUrl"] for x in gsc.sites(t) if "acmc" in x["siteUrl"])
P2 = [("A жовтень", "2026-10-01", "2026-10-31"), ("B 25.11-17.12", "2026-11-25", "2026-12-17"), ("C 23-29.12", "2026-12-23", "2026-12-29")]
d2 = {"A жовтень": 31, "B 25.11-17.12": 23, "C 23-29.12": 7}
for lbl, a, b in P2:
    n = d2[lbl]; out = []
    for typ in ["web", "discover", "googleNews"]:
        rr = gsc.query(t, site, a, b, typ, None, 1)
        if rr: x = rr[0]; out.append(f"{typ}: кліки {x['clicks']/n:.0f}/д, покази {x['impressions']/n:.0f}/д" + (f", позиція {x['position']:.1f}" if typ == "web" else ""))
    print(f"GSC|{lbl}|" + " | ".join(out))
    q = gsc.query(t, site, a, b, "web", ["query"], 1000)
    top10 = sum(1 for x in q if x["position"] <= 10); top3 = sum(1 for x in q if x["position"] <= 3)
    brand = sum(x["clicks"] for x in q if any(w in x["keys"][0].lower() for w in ("акмц", "acmc", "антикриз")))
    print(f"GSCQ|{lbl}|запитів {len(q)}|у топ-10 {top10}|у топ-3 {top3}|кліки за назвою АКМЦ {brand:.0f} з {sum(x['clicks'] for x in q):.0f}")
    print(f"GSCTOP|{lbl}|" + "; ".join(f"{x['keys'][0][:40]} ({x['clicks']:.0f} кл, поз {x['position']:.0f})" for x in sorted(q, key=lambda x: -x['clicks'])[:8]))
