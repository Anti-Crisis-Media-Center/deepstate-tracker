"""24.12.2026: проміжні підсумки тесту форматів жовтої FB (30.11–23.12). Лише агрегати. Не падає."""
import os, statistics
os.environ["ANALYTICS_DAYS"] = "d20261130-20261223"
try:
    import analytics as a, ga4
    data = a.facebook(a.YELLOW_PAGE_ID) or {}
    posts = a._editorial(data.get("posts", []))
    print("дописів редакції:", len(posts))
    by = {}
    for p in posts:
        by.setdefault(p.get("kind"), []).append(p.get("reach") or 0)
    for k, v in sorted(by.items(), key=lambda kv: -len(kv[1])):
        cl = [q.get("lclicks") or 0 for q in posts if q.get("kind") == k]
        print(f"FMT|{k}|{len(v)}|{int(statistics.median(v))}|{int(statistics.mean(v))}|{max(v)}|clicks_sum={sum(cl)}|clicks_med={statistics.median(cl)}|ctr={round(100*sum(cl)/max(1,sum(v)),2)}%")
    # переходи за UTM: лише дні, коли GA4 рахував (30.11–17.12)
    resp = ga4.run_report({"dateRanges": [{"startDate": "2026-11-30", "endDate": "2026-12-17"}],
                           "dimensions": [{"name": "sessionMedium"}, {"name": "sessionCampaignName"}, {"name": "sessionManualAdContent"}],
                           "metrics": [{"name": "sessions"}],
                           "dimensionFilter": {"filter": {"fieldName": "sessionMedium", "stringFilter": {"value": "zhovta"}}}})
    for r in ga4.rows(resp):
        print("UTM|" + "|".join(r))
    # дописи по форматах лише за 30.11–17.12, щоб ділити переходи на ту саму кількість
    import datetime as dt
    cnt = {}
    for p in posts:
        d = (p.get("created") or "")[:10]
        if d and d <= "2026-12-17":
            cnt[p.get("kind")] = cnt.get(p.get("kind"), 0) + 1
    print("CNT_TO_1712|" + str(cnt))
    print("DATES|", min((q.get("created") or "z")[:10] for q in posts), max((q.get("created") or "")[:10] for q in posts), "| усього дописів сторінки:", len(data.get("posts", [])))
except Exception as e:
    import traceback; traceback.print_exc(); print("помилка", type(e).__name__, e)
