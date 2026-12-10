"""11.12.2026: службова – UTM-мітки жовтої/білої FB по тижнях (чи є «grupy» у жовтої). Лише зведені цифри."""
from datetime import date, timedelta
from ga4 import run_report, rows, _token
tok = _token()
end = date.today() - timedelta(days=1)
rng = [{"startDate": (end - timedelta(days=55)).isoformat(), "endDate": end.isoformat()}]
r = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "isoYearIsoWeek"}, {"name": "sessionMedium"},
                                                       {"name": "sessionManualAdContent"}, {"name": "sessionSource"}],
                     "metrics": [{"name": "sessions"}], "limit": 2000,
                     "dimensionFilter": {"filter": {"fieldName": "sessionMedium", "inListFilter": {"values": ["zhovta", "bila"]}}}}, tok))
for w, m, c, s, n in sorted(r):
    print(w, m, c, s, n)
print("--- landing pages з grupy, 14 днів ---")
rng = [{"startDate": (end - timedelta(days=13)).isoformat(), "endDate": end.isoformat()}]
r = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "sessionMedium"}, {"name": "sessionManualAdContent"}, {"name": "date"}],
                     "metrics": [{"name": "sessions"}], "limit": 500,
                     "dimensionFilter": {"filter": {"fieldName": "sessionManualAdContent", "stringFilter": {"value": "grupy"}}}}, tok))
for x in sorted(r, key=lambda x: x[2]):
    print(*x)
