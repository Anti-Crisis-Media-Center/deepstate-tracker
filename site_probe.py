"""23.12.2026 тимчасова перевірка: сайт, RSS, GA4 по днях і годинах. Лише агрегати."""
import re, time, requests, ga4
B = "https://acmc.ua"
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
def g(u, ua=CH):
    try:
        t = time.time(); r = requests.get(u, headers={"User-Agent": ua}, timeout=30, allow_redirects=True)
        return r, round(time.time() - t, 1)
    except Exception as e:
        return e, None
print("== Сайт")
for u in ["/", "/feed/", "/sitemap_index.xml", "/?nc=%d" % time.time()]:
    r, t = g(B + u)
    if isinstance(r, Exception):
        print(u, type(r).__name__, r); continue
    hdr = {k: v for k, v in r.headers.items() if re.search(r"server|cf-|cache|x-|content-type|location", k, re.I)}
    print(u, r.status_code, t, "с, розмір", len(r.content), "| final", r.url, "|", hdr)
    if u == "/":
        tags = sorted(set(re.findall(r"G-[A-Z0-9]{8,12}", r.text)))
        print("  GA теги на головній:", tags, "| gtag.js:", "googletagmanager.com/gtag/js" in r.text, "| GTM:", "GTM-" in r.text)
        print("  перші 300 символів:", re.sub(r"\s+", " ", r.text[:300]))
        arts = re.findall(r'href="(https://acmc\.ua/[a-z0-9\-]+/)"', r.text)
        if arts:
            ra, ta = g(arts[5] if len(arts) > 5 else arts[0])
            if not isinstance(ra, Exception):
                print("  стаття:", ra.status_code, ta, "с; GA теги:", sorted(set(re.findall(r"G-[A-Z0-9]{8,12}", ra.text))), "gtag.js:", "googletagmanager.com/gtag/js" in ra.text)
    if u == "/feed/":
        items = re.findall(r"<pubDate>([^<]+)</pubDate>", r.text)
        print("  RSS елементів:", len(items), "| найновіший:", items[1] if len(items) > 1 else items[:1], "| початок:", r.text[:80].replace("\n", " "))
print("\n== GA4 по днях (сесії, користувачі, перегляди)")
for row in ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "2026-12-12", "endDate": "today"}], "dimensions": [{"name": "date"}],
                                    "metrics": [{"name": "sessions"}, {"name": "totalUsers"}, {"name": "screenPageViews"}], "orderBys": [{"dimension": {"dimensionName": "date"}}]})):
    print(row)
print("\n== GA4 по годинах 21–23.12")
for row in ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "2026-12-21", "endDate": "today"}], "dimensions": [{"name": "dateHour"}],
                                    "metrics": [{"name": "screenPageViews"}], "orderBys": [{"dimension": {"dimensionName": "dateHour"}}]})):
    print(row)
