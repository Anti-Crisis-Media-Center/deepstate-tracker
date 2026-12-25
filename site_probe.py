import ga4
def rep(body):
    try:
        return ga4.rows(ga4.run_report(body))
    except Exception as e:
        return [["помилка", str(e)[:200]]]
D = [{"startDate": "2026-11-20", "endDate": "2026-11-20", "name": "d20"}]
print("TOTAL", rep({"dateRanges": D, "metrics": [{"name": n} for n in ("sessions", "totalUsers", "screenPageViews", "engagementRate", "averageSessionDuration")]}))
print("CHAN", rep({"dateRanges": D, "dimensions": [{"name": "sessionDefaultChannelGroup"}], "metrics": [{"name": "sessions"}], "limit": 12}))
print("SRC", rep({"dateRanges": D, "dimensions": [{"name": "sessionSource"}], "metrics": [{"name": "sessions"}], "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}], "limit": 10}))
print("CTRY", rep({"dateRanges": D, "dimensions": [{"name": "country"}], "metrics": [{"name": "totalUsers"}], "orderBys": [{"metric": {"metricName": "totalUsers"}, "desc": True}], "limit": 8}))
print("TOP", rep({"dateRanges": D, "dimensions": [{"name": "pageTitle"}], "metrics": [{"name": "screenPageViews"}], "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}], "limit": 4}))
