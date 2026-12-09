"""Службове 9.12.2026: що GA4 віддає про аудиторію (поведінка, інтереси, демографія). Лише читає."""
import ga4
tok = ga4._token()
rng = [{"startDate": "28daysAgo", "endDate": "yesterday"}]
def show(title, dims, metrics, limit=10, flt=None):
    body = {"dateRanges": rng, "dimensions": [{"name": d} for d in dims], "metrics": [{"name": m} for m in metrics],
            "limit": limit, "orderBys": [{"metric": {"metricName": metrics[0]}, "desc": True}]}
    if flt: body["dimensionFilter"] = flt
    try:
        r = ga4.run_report(body, tok)
        print(f"\n== {title}  (рядків: {r.get('rowCount', 0)})")
        for row in ga4.rows(r): print("  ", " / ".join(row))
    except Exception as e:
        print(f"\n== {title}: ПОМИЛКА {e}")
notbot = {"notExpression": ga4._bot_filter()}
show("Залученість (без ботів)", [], ["sessions", "engagedSessions", "engagementRate", "averageSessionDuration", "screenPageViewsPerSession", "userEngagementDuration", "activeUsers"], flt=notbot)
show("Нові/повторні (без ботів)", ["newVsReturning"], ["activeUsers", "engagementRate"], flt=notbot)
show("Пристрої (без ботів)", ["deviceCategory"], ["sessions", "engagementRate"], flt=notbot)
show("Вік", ["userAgeBracket"], ["activeUsers"])
show("Стать", ["userGender"], ["activeUsers"])
show("Інтереси", ["brandingInterest"], ["activeUsers"], 15)
show("Країни (без ботів)", ["country"], ["activeUsers"], 8, notbot)
show("Міста (без ботів)", ["city"], ["activeUsers"], 15, notbot)
show("Час читання по статтях (без ботів)", ["pageTitle"], ["screenPageViews", "userEngagementDuration"], 10, notbot)
show("Години (без ботів)", ["hour"], ["sessions"], 24, notbot)
show("Події", ["eventName"], ["eventCount"], 20)
