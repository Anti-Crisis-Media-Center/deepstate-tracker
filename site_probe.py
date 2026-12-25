import ga4
def rep(body):
    try:
        return ga4.rows(ga4.run_report(body))
    except Exception as e:
        return [["помилка", str(e)[:200]]]
D = [{"startDate": "2026-12-24", "endDate": "2026-12-24", "name": "d24"}, {"startDate": "2026-12-17", "endDate": "2026-12-17", "name": "d17"}]
print("TOTAL", rep({"dateRanges": D, "metrics": [{"name": n} for n in ("sessions", "totalUsers", "screenPageViews", "engagementRate", "averageSessionDuration")]}))
print("CHAN", rep({"dateRanges": D, "dimensions": [{"name": "sessionDefaultChannelGroup"}], "metrics": [{"name": "sessions"}], "limit": 12}))
print("SRC", rep({"dateRanges": D, "dimensions": [{"name": "sessionSource"}], "metrics": [{"name": "sessions"}], "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}], "limit": 15}))
print("CTRY", rep({"dateRanges": D, "dimensions": [{"name": "country"}], "metrics": [{"name": "totalUsers"}], "orderBys": [{"metric": {"metricName": "totalUsers"}, "desc": True}], "limit": 6}))
print("TOP24", rep({"dateRanges": [D[0]], "dimensions": [{"name": "pageTitle"}], "metrics": [{"name": "screenPageViews"}], "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}], "limit": 5}))
print("TOP17", rep({"dateRanges": [D[1]], "dimensions": [{"name": "pageTitle"}], "metrics": [{"name": "screenPageViews"}], "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}], "limit": 5}))
