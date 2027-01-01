"""Службове 1.01: Facebook у GA4 по днях. Лише агрегати."""
import ga4, collections as C
tok = ga4._token()
r = ga4.run_report({"dateRanges": [{"startDate": "2026-11-20", "endDate": "2026-12-31"}], "dimensions": [{"name": "date"}, {"name": "sessionSource"}, {"name": "sessionMedium"}],
    "metrics": [{"name": "sessions"}], "limit": 10000}, tok)
d = C.defaultdict(C.Counter); srcs = C.Counter()
for dt_, s, m, n in ga4.rows(r):
    n = int(n); k = "fb" if "facebook" in s.lower() or s.lower() in ("fb", "ig", "instagram") or "fb" in s.lower() else ("direct" if s == "(direct)" else ("ukr" if s == "ukr.net" else "other"))
    d[dt_][k] += n
    if k == "fb": srcs[(s, m)] += n
for k in sorted(d): print(f"D|{k[4:]}|fb {d[k]['fb']}|direct {d[k]['direct']}|ukr {d[k]['ukr']}|other {d[k]['other']}")
print("FBSRC|", srcs.most_common(20))
r = ga4.run_report({"dateRanges": [{"startDate": "2026-11-24", "endDate": "2026-12-07"}, {"startDate": "2026-12-08", "endDate": "2026-12-17"}], "dimensions": [{"name": "deviceCategory"}, {"name": "sessionSource"}],
    "metrics": [{"name": "sessions"}], "limit": 200}, tok)
print("DEV|", [x for x in ga4.rows(r) if x[1] in ("(direct)",) or "facebook" in x[1]][:20])
