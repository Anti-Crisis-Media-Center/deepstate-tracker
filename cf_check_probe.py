"""Службове 1.01: якість трафіку з ukr.net – країни/міста/пристрої/залученість, по місяцях і днях. Агрегати."""
import ga4, collections as C
tok = ga4._token()
F = {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "ukr.net"}}}
for lbl, a, b in [("жовтень", "2026-10-01", "2026-10-31"), ("листопад", "2026-11-01", "2026-11-30"), ("грудень", "2026-12-01", "2026-12-31")]:
    r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "dimensions": [{"name": "country"}, {"name": "city"}, {"name": "deviceCategory"}],
        "dimensionFilter": F, "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}, {"name": "averageSessionDuration"}], "limit": 400}, tok))
    tot = sum(int(x[3]) for x in r); ua = sum(int(x[3]) for x in r if x[0] == "Ukraine"); uae = sum(int(x[4]) for x in r if x[0] == "Ukraine")
    nua = [x for x in r if x[0] != "Ukraine"]; nuas = sum(int(x[3]) for x in nua); nuae = sum(int(x[4]) for x in nua)
    ns = [x for x in r if x[1] == "(not set)"]; nss = sum(int(x[3]) for x in ns); nse = sum(int(x[4]) for x in ns)
    print(f"M|{lbl}|усього {tot}|Україна {ua} ({100*uae/max(1,ua):.0f}% залуч.)|не Україна {nuas} ({100*nuae/max(1,nuas):.0f}%)|місто не визначене {nss} ({100*nse/max(1,nss):.0f}%)")
    print(f"NUA|{lbl}|" + "; ".join(f"{x[0]}/{x[1]}/{x[2]} {x[3]} ({100*int(x[4])/max(1,int(x[3])):.0f}%, {float(x[5]):.0f}с)" for x in sorted(nua, key=lambda x: -int(x[3]))[:10]))
    r2 = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "dimensions": [{"name": "sessionMedium"}, {"name": "sessionCampaignName"}],
        "dimensionFilter": F, "metrics": [{"name": "sessions"}], "limit": 20}, tok))
    print(f"MED|{lbl}|" + "; ".join(f"{x[0]}/{x[1]} {x[2]}" for x in r2))
r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "2026-11-10", "endDate": "2026-12-31"}], "dimensions": [{"name": "date"}, {"name": "country"}],
    "dimensionFilter": F, "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}], "limit": 2000}, tok))
d = C.defaultdict(lambda: [0, 0, 0, 0])
for dt_, c, s, e in r:
    k = 0 if c == "Ukraine" else 2; d[dt_][k] += int(s); d[dt_][k + 1] += int(e)
print("DAY|" + " ".join(f"{k[6:]}.{k[4:6]}:UA{v[0]}/{v[1]} не{v[2]}/{v[3]}" for k, v in sorted(d.items())))
