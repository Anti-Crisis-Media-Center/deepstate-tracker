"""Службове 1.01: по місяцях 2026 – закордонні «з ukr.net» і «напряму з комп'ютера» з залученістю. Агрегати."""
import ga4, collections as C
tok = ga4._token()
r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "2026-01-01", "endDate": "2026-12-31"}], "dimensions": [{"name": "month"}, {"name": "sessionSource"}, {"name": "country"}, {"name": "deviceCategory"}],
    "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}], "limit": 100000}, tok))
m = C.defaultdict(lambda: [0] * 6)
for mo, src, c, dev, s, e in r:
    s, e = int(s), int(e)
    if src == "ukr.net" and c == "Ukraine": m[mo][0] += s; m[mo][1] += e
    elif src == "ukr.net": m[mo][2] += s; m[mo][3] += e
    elif src == "(direct)" and dev == "desktop": m[mo][4] += s; m[mo][5] += e
for k in sorted(m):
    v = m[k]; p = lambda a, b: f"{a} ({100*b/max(1,a):.0f}%)"
    print(f"M|{k}|ukr UA {p(v[0],v[1])}|ukr закордон {p(v[2],v[3])}|напряму комп {p(v[4],v[5])}")
