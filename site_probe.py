import ga4, requests
try:
    for row in ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "2026-12-22", "endDate": "today"}], "dimensions": [{"name": "dateHour"}],
                                        "metrics": [{"name": "screenPageViews"}], "orderBys": [{"dimension": {"dimensionName": "dateHour"}}]})):
        print("год", row)
    tok = ga4._token()
    r = requests.post(f"https://analyticsdata.googleapis.com/v1beta/properties/{ga4.PROPERTY}:runRealtimeReport",
                      json={"metrics": [{"name": "activeUsers"}]}, headers={"Authorization": f"Bearer {tok}"}, timeout=30)
    print("realtime:", r.status_code, r.json().get("rows", r.text[:200]))
except Exception as e:
    print("помилка", type(e).__name__, e)
