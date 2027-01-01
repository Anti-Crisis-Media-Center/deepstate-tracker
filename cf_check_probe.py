"""Службове 1.01: ukr.net стрибок 24.11 і падіння Discover – по днях і статтях. Агрегати."""
import ga4, gsc
tok = ga4._token()
r = ga4.run_report({"dateRanges": [{"startDate": "2026-10-20", "endDate": "2026-11-30"}], "dimensions": [{"name": "date"}],
    "dimensionFilter": {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "ukr.net"}}}, "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}], "limit": 60}, tok)
print("UKRD|" + " ".join(f"{d[4:]}:{s}/{e}" for d, s, e in sorted(ga4.rows(r))))
for a, b in [("2026-10-01", "2026-10-31"), ("2026-11-24", "2026-12-17")]:
    r = ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "dimensions": [{"name": "landingPage"}],
        "dimensionFilter": {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "ukr.net"}}}, "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}], "limit": 10,
        "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}, tok)
    rows = ga4.rows(r); tot = sum(int(x[1]) for x in rows)
    print(f"UKRLP|{a}|" + " ; ".join(f"{x[0][:70]} {x[1]}/{x[2]}" for x in rows[:8]))
    r = ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "dimensions": [{"name": "deviceCategory"}, {"name": "city"}],
        "dimensionFilter": {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "ukr.net"}}}, "metrics": [{"name": "sessions"}], "limit": 8,
        "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}, tok)
    print(f"UKRDEV|{a}|" + " ; ".join(f"{x[0]} {x[1]} {x[2]}" for x in ga4.rows(r)))
t = gsc._token(); site = next(x["siteUrl"] for x in gsc.sites(t) if "acmc" in x["siteUrl"])
rows_ = gsc.query(t, site, "2026-10-01", "2026-11-30", "discover", ["date"], 100)
print("DISC|" + " ".join(f"{x['keys'][0][5:]}:{int(x['clicks'])}" for x in rows_))
rows_ = gsc.query(t, site, "2026-10-01", "2026-12-29", "googleNews", ["date"], 100)
print("NEWS|" + " ".join(f"{x['keys'][0][5:]}:{int(x['clicks'])}" for x in rows_))
