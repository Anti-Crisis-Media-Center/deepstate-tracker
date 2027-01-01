"""Службове 1.01: стан сайту до/після (GA4, Search Console, Cloudflare по днях, зовнішні заміри). Лише агрегати, без IP."""
import os, re, time, random, datetime as dt, collections as C, requests
import ga4, gsc

def sec(t): print(f"\n##### {t}")

# ---------- GA4 по днях ----------
sec("GA4 по днях (користувачі, сесії, перегляди)")
try:
    tok = ga4._token()
    r = ga4.run_report({"dateRanges": [{"startDate": "2026-11-24", "endDate": "2026-12-31"}], "dimensions": [{"name": "date"}],
                        "metrics": [{"name": "activeUsers"}, {"name": "sessions"}, {"name": "screenPageViews"}], "limit": 100}, tok)
    for d, u, s, v in sorted(ga4.rows(r)): print(f"GA|{d}|{u}|{s}|{v}")
    for lbl, a, b in [("24.11-7.12", "2026-11-24", "2026-12-07"), ("8-17.12", "2026-12-08", "2026-12-17"), ("23-31.12", "2026-12-23", "2026-12-31"), ("24-30.12", "2026-12-24", "2026-12-30")]:
        r = ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "dimensions": [{"name": "sessionDefaultChannelGroup"}],
                            "metrics": [{"name": "sessions"}, {"name": "activeUsers"}], "limit": 30}, tok)
        print(f"GACH|{lbl}|" + "; ".join(f"{x[0]}={x[1]}" for x in sorted(ga4.rows(r), key=lambda x: -int(x[1]))[:8]))
        r = ga4.run_report({"dateRanges": [{"startDate": a, "endDate": b}], "dimensions": [{"name": "sessionSource"}],
                            "metrics": [{"name": "sessions"}], "limit": 15, "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}, tok)
        print(f"GASRC|{lbl}|" + "; ".join(f"{x[0]}={x[1]}" for x in ga4.rows(r)[:10]))
except Exception as e: print("GA ERR", type(e).__name__, str(e)[:200])

# ---------- Search Console по днях ----------
sec("Search Console по днях (кліки/покази)")
try:
    t = gsc._token(); site = next(x["siteUrl"] for x in gsc.sites(t) if "acmc" in x["siteUrl"])
    for typ in ["web", "discover", "googleNews"]:
        rows_ = gsc.query(t, site, "2026-11-24", str(dt.date.today() - dt.timedelta(days=1)), typ, ["date"], 100)
        print(f"GSC|{typ}|" + " ".join(f"{x['keys'][0][5:]}:{int(x['clicks'])}/{int(x['impressions'])}" for x in rows_))
except Exception as e: print("GSC ERR", type(e).__name__, str(e)[:200])

# ---------- Cloudflare по днях ----------
sec("Cloudflare по днях (Київ)")
raw = os.getenv("CF_ZONE_TOKEN", ""); tk = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len); H = {"Authorization": f"Bearer {tk}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
Q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:10000,
 filter:{datetime_geq:$s,datetime_lt:$u}){count sum{edgeResponseBytes} avg{originResponseDurationMs} dimensions{edgeResponseStatus cacheStatus}}}}}"""
day = dt.datetime(2026, 12, 22, 22)  # 23.12 00:00 Київ
now = dt.datetime.utcnow()
while day < now:
    st = C.Counter(); cache = C.Counter(); odur = []; tot = 0
    t = day; end = min(day + dt.timedelta(days=1), now)
    while t < end:
        e = min(t + dt.timedelta(hours=6), end)
        j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": Q, "variables": {"z": zid, "s": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "u": e.strftime("%Y-%m-%dT%H:%M:%SZ")}}, timeout=120).json()
        if j.get("errors"): print("GQL ERR", str(j["errors"])[:200]); break
        for x in j["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]:
            c = x["count"]; d = x["dimensions"]; tot += c; st[d["edgeResponseStatus"]] += c; cache[d["cacheStatus"]] += c
            if d["cacheStatus"] in ("miss", "dynamic", "expired", "bypass") and x["avg"]["originResponseDurationMs"]: odur.append((x["avg"]["originResponseDurationMs"], c))
        t = e
    if tot:
        s5 = sum(v for k, v in st.items() if k >= 500); hit = cache["hit"] + cache["stale"] + cache["revalidated"] + cache["updating"]
        od = sum(a * c for a, c in odur) / max(1, sum(c for _, c in odur))
        print(f"CF|{(day + dt.timedelta(hours=2)).date()}|{'неповна ' if end < day + dt.timedelta(days=1) else ''}всього {tot}|5xx {s5} ({100*s5/tot:.1f}%)|520 {st[520]}|504 {st[504]}|500 {st[500]}|403 {st[403]}|з кешу {100*hit/tot:.0f}%|відповідь сервера (не з кешу) {od/1000:.1f} с")
    day += dt.timedelta(days=1)

# ---------- Зовнішні заміри зараз ----------
sec("Зовнішні заміри зараз")
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
def timed(url):
    t0 = time.time()
    try:
        r = S.get(url, timeout=40); return r, time.time() - t0
    except Exception as e: return None, time.time() - t0
for lbl, url in [("головна", "https://acmc.ua/"), ("стаття", "https://acmc.ua/mykola-leontovych-shchedryk-donechchyna/"), ("рубрика", "https://acmc.ua/category/news/")]:
    c = [timed(url) for _ in range(5)]; b = [timed(url + f"?nocache={random.randint(1, 10**9)}") for _ in range(4)]
    r0 = c[-1][0]
    def bs(x):
        code = x[0].status_code if x[0] is not None else "ERR"
        return f"{x[1]:.1f}" + ("" if code == 200 else f"[{code}]")
    cc = r0.headers.get("cf-cache-status") if r0 is not None else "-"; ccl = r0.headers.get("cache-control") if r0 is not None else "-"
    print(f"T|{lbl}|з кешу: {', '.join(f'{x[1]:.2f}' for x in c)} с ({cc})|в обхід кешу: {', '.join(bs(x) for x in b)} с|Cache-Control: {ccl}")
# RSS
r, t_ = timed("https://acmc.ua/feed/")
if r is not None:
    m = re.search(r"<pubDate>([^<]+)</pubDate>", r.text.split("<item>", 1)[-1]); print(f"RSS|{r.status_code}|{t_:.2f} с|cf-cache {r.headers.get('cf-cache-status')}|останній пост {m.group(1) if m else '-'}|Cache-Control {r.headers.get('cache-control')}")
try:
    p = S.get("https://acmc.ua/wp-json/wp/v2/posts", params={"per_page": 1, "_fields": "date"}, timeout=40).json(); print(f"WP|останній пост за wp-json {p[0]['date']}")
except Exception as e: print("WP ERR", type(e).__name__)
# Карти сайту
r, t_ = timed("https://acmc.ua/sitemap_index.xml")
if r is not None:
    locs = re.findall(r"<loc>([^<]+)</loc>", r.text); print(f"SM|index {r.status_code} {t_:.1f} с|карт {len(locs)}")
    for u in locs:
        rr, tt = timed(u); print(f"SM|{u.rsplit('/', 1)[-1]}|{rr.status_code if rr is not None else 'немає відповіді'}|{tt:.1f} с")
# Googlebot (перевірка як UA), robots
for ua in ["Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"]:
    try: r = requests.get("https://acmc.ua/", headers={"User-Agent": ua}, timeout=30); print(f"UA|Googlebot-підпис ззовні|{r.status_code}")
    except Exception as e: print("UA ERR", type(e).__name__)
r, t_ = timed("https://acmc.ua/?gm11=1"); print(f"GAL|/?gm11 {r.status_code if r is not None else 'ERR'} {t_:.1f} с")
r, t_ = timed("https://acmc.ua/47454-2/"); print(f"GAL|/47454-2/ {r.status_code if r is not None else 'ERR'} {t_:.1f} с")
r, t_ = timed("https://acmc.ua/wp-login.php"); print(f"LOGIN|{r.status_code if r is not None else 'ERR'}|cf-mitigated {r.headers.get('cf-mitigated','-') if r is not None else '-'}")
