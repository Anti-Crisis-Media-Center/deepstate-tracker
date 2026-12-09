"""Службове 9.12.2026: чи ті самі люди заходять кілька разів за посиланнями з жовтої (UTM). Лише друкує."""
import ga4
tok = ga4._token()
r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "2026-11-30", "endDate": "yesterday"}],
    "dimensions": [{"name": "sessionManualAdContent"}, {"name": "landingPage"}],
    "metrics": [{"name": "sessions"}, {"name": "totalUsers"}, {"name": "newUsers"}, {"name": "engagedSessions"}],
    "dimensionFilter": {"filter": {"fieldName": "sessionMedium", "stringFilter": {"value": "zhovta"}}},
    "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}], "limit": 12}, tok))
print("варіант / стаття / сесії / людей / нових / зацікавлених")
for x in r: print("  ", " / ".join(x))
r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "2026-11-30", "endDate": "yesterday"}],
    "dimensions": [{"name": "date"}],
    "metrics": [{"name": "sessions"}, {"name": "totalUsers"}],
    "dimensionFilter": {"andGroup": {"expressions": [
        {"filter": {"fieldName": "sessionMedium", "stringFilter": {"value": "zhovta"}}},
        {"filter": {"fieldName": "landingPage", "stringFilter": {"value": "zrujnovane-zhytlo", "matchType": "CONTAINS"}}}]}},
    "orderBys": [{"dimension": {"dimensionName": "date"}}], "limit": 20}, tok))
print("\nСписки житла з жовтої по днях: дата / сесії / людей")
for x in r: print("  ", " / ".join(x))
r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "2026-11-30", "endDate": "yesterday"}],
    "dimensions": [{"name": "deviceCategory"}, {"name": "country"}],
    "metrics": [{"name": "sessions"}],
    "dimensionFilter": {"filter": {"fieldName": "sessionMedium", "stringFilter": {"value": "zhovta"}}}, "limit": 10,
    "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}, tok))
print("\nЖовта: пристрій / країна / сесії")
for x in r: print("  ", " / ".join(x))
