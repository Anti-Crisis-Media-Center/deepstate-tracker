"""11.12.2026: службова – місячна аудиторія сайту (30 днів до вчора), зведені цифри."""
from ga4 import run_report, rows, _token, _bot_filter
tok = _token()
for label, rng in (("30 днів", ("30daysAgo", "yesterday")), ("листопад", ("2026-11-01", "2026-11-30"))):
    d = [{"startDate": rng[0], "endDate": rng[1]}]
    a = rows(run_report({"dateRanges": d, "metrics": [{"name": m} for m in ("totalUsers", "activeUsers", "sessions", "screenPageViews", "engagedSessions")]}, tok))
    b = rows(run_report({"dateRanges": d, "metrics": [{"name": "totalUsers"}, {"name": "sessions"}, {"name": "engagedSessions"}], "dimensionFilter": _bot_filter()}, tok))
    ua = rows(run_report({"dateRanges": d, "dimensions": [{"name": "country"}], "metrics": [{"name": "activeUsers"}], "limit": 3,
                          "orderBys": [{"metric": {"metricName": "activeUsers"}, "desc": True}]}, tok))
    print(label, "всього(totalUsers,activeUsers,sessions,views,engaged):", a, "| боти-фільтр(users,sessions,engaged):", b, "| країни:", ua)
