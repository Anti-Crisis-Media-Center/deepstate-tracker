import ga4
try:
    tok = ga4._token()
    for d in ["2026-12-24", "2026-12-25", "2026-12-26"]:
        body = {"dateRanges": [{"startDate": d, "endDate": d}],
                "dimensions": [{"name": "pageTitle"}, {"name": "hostName"}, {"name": "pagePathPlusQueryString"}],
                "metrics": [{"name": "screenPageViews"}, {"name": "activeUsers"}],
                "dimensionFilter": {"filter": {"fieldName": "pageTitle", "stringFilter": {"matchType": "BEGINS_WITH", "value": "➜"}}},
                "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}], "limit": 15}
        for r in ga4.rows(ga4.run_report(body, tok)):
            print("ARR", d, r)
        body2 = {"dateRanges": [{"startDate": d, "endDate": d}],
                 "dimensions": [{"name": "pageTitle"}, {"name": "country"}, {"name": "sessionDefaultChannelGroup"}, {"name": "deviceCategory"}],
                 "metrics": [{"name": "screenPageViews"}, {"name": "userEngagementDuration"}],
                 "dimensionFilter": {"filter": {"fieldName": "pageTitle", "stringFilter": {"matchType": "BEGINS_WITH", "value": "➜"}}},
                 "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}], "limit": 8}
        for r in ga4.rows(ga4.run_report(body2, tok)):
            print("ARR2", d, r)
except Exception as e:
    print("ARR помилка", e)
