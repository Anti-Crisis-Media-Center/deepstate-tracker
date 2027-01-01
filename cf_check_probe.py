"""Службове 1.01: коли з'явилися боти з реферером ukr.net – по тижнях з липня. Агрегати."""
import ga4, collections as C, datetime as dt
tok = ga4._token()
F = {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "ukr.net"}}}
r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "2026-07-01", "endDate": "2026-12-31"}], "dimensions": [{"name": "isoYearIsoWeek"}, {"name": "country"}],
    "dimensionFilter": F, "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}], "limit": 5000}, tok))
w = C.defaultdict(lambda: [0, 0, 0, 0])
for wk, c, s, e in r:
    k = 0 if c == "Ukraine" else 2; w[wk][k] += int(s); w[wk][k + 1] += int(e)
for k in sorted(w):
    v = w[k]; print(f"W|{k}|UA {v[0]} ({100*v[1]/max(1,v[0]):.0f}%)|не UA {v[2]} ({100*v[3]/max(1,v[2]):.0f}%)")
