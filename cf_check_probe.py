"""Службове 1.01: які статті дали сплеск з Facebook 26.11–7.12. Агрегати."""
import ga4
tok = ga4._token()
for a, b in [("2026-11-26", "2026-12-07"), ("2026-12-08", "2026-12-31")]:
    r = ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "dimensions": [{"name": "landingPage"}, {"name": "sessionSourceMedium"}],
        "dimensionFilter": {"filter": {"fieldName": "sessionSource", "stringFilter": {"matchType": "CONTAINS", "value": "facebook"}}},
        "metrics": [{"name": "sessions"}], "limit": 15, "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}, tok)
    for x in ga4.rows(r)[:12]: print(f"LP|{a}|{x[0][:90]}|{x[1]}|{x[2]}")
