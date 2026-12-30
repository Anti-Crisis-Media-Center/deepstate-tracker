"""Службове 30.12.2026: повна перевірка сайту за ТЗ. Лише агреговані цифри, без IP."""
import os, re, time, datetime as dt, statistics as st, requests
import ga4, gsc

S = requests.Session()
UA_BR = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
def get(url, ua=UA_BR, t=30, method="GET"):
    s = time.time()
    try:
        r = S.request(method, url, headers={"User-Agent": ua}, timeout=t, allow_redirects=False)
        return r, time.time() - s
    except Exception as e:
        return type(e).__name__, time.time() - s

# ---------- Cloudflare ----------
raw = os.getenv("CF_ZONE_TOKEN", "")
tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
def cf(flt, dims, since, until, limit=5000):
    q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:%d,
     filter:{datetime_geq:$s,datetime_lt:$u%s}){count dimensions{%s}}}}}""" % (limit, flt, dims)
    r = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H,
                      json={"query": q, "variables": {"z": zid, "s": since, "u": until}}, timeout=90).json()
    if not r.get("data"):
        print("   CF error:", str(r.get("errors"))[:300]); return []
    return r["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]

now = dt.datetime.utcnow().replace(minute=0, second=0, microsecond=0)
days = []
for d in range(3, -1, -1):
    a = (now - dt.timedelta(days=d)).replace(hour=0)
    b = min(a + dt.timedelta(days=1), now)
    days.append((a.strftime("%Y-%m-%dT%H:%M:%SZ"), b.strftime("%Y-%m-%dT%H:%M:%SZ"), a.strftime("%d.%m") + ("" if b - a == dt.timedelta(days=1) else f" до {b:%H}:00 UTC")))

print("\n===== П.15: статуси відповідей Cloudflare за добу (усі запити) =====")
for s, u, lbl in days:
    rows = cf("", "edgeResponseStatus", s, u)
    tot = sum(x["count"] for x in rows); by = {}
    for x in rows: by[x["dimensions"]["edgeResponseStatus"]] = by.get(x["dimensions"]["edgeResponseStatus"], 0) + x["count"]
    top = " ".join(f"{k}:{v}" for k, v in sorted(by.items(), key=lambda z: -z[1])[:10])
    e5 = sum(v for k, v in by.items() if k >= 500)
    print(f" {lbl}: всього {tot}, 5xx {e5} ({e5/tot*100:.1f}%), 520 {by.get(520,0)} ({by.get(520,0)/tot*100:.1f}%), 504 {by.get(504,0)} ({by.get(504,0)/tot*100:.1f}%) | {top}")

print("\n===== 5xx по годинах (UTC), 48 год =====")
rows = cf("", "datetimeHour edgeResponseStatus", (now - dt.timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ"), now.strftime("%Y-%m-%dT%H:%M:%SZ"))
hb = {}
for x in rows:
    h = x["dimensions"]["datetimeHour"][8:13]; d = hb.setdefault(h, {}); s_ = x["dimensions"]["edgeResponseStatus"]; d[s_] = d.get(s_, 0) + x["count"]
for h in sorted(hb):
    d = hb[h]; a = sum(d.values()); e = sum(v for k, v in d.items() if k >= 500)
    print(f"  {h} всього {a} 5xx {e} ({e/a*100:.1f}%) 520 {d.get(520,0)} 504 {d.get(504,0)} 500 {d.get(500,0)} 502 {d.get(502,0)} 503 {d.get(503,0)}")
s24, u24 = (now - dt.timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ"), now.strftime("%Y-%m-%dT%H:%M:%SZ")
print("\n===== 5xx за 24 год: які адреси (топ-15) =====")
rows = cf(",edgeResponseStatus_geq:500", "clientRequestPath edgeResponseStatus", s24, u24)
agg = {}
for x in rows:
    p = re.sub(r"\d{2,}", "N", x["dimensions"]["clientRequestPath"])[:70]
    agg[(p, x["dimensions"]["edgeResponseStatus"])] = agg.get((p, x["dimensions"]["edgeResponseStatus"]), 0) + x["count"]
for (p, s_), c in sorted(agg.items(), key=lambda z: -z[1])[:15]: print(f"  {c:6} {s_} {p}")

print("\n===== 5xx за 24 год: хто запитує (User-Agent, топ-12) =====")
rows = cf(",edgeResponseStatus_geq:500", "userAgent", s24, u24)
agg = {}
for x in rows: agg[x["dimensions"]["userAgent"][:90]] = agg.get(x["dimensions"]["userAgent"][:90], 0) + x["count"]
for ua, c in sorted(agg.items(), key=lambda z: -z[1])[:12]: print(f"  {c:6} {ua}")

print("\n===== Хто ходить на сайт за 24 год: User-Agent (топ-25), статуси =====")
rows = cf("", "userAgent edgeResponseStatus", s24, u24)
agg = {}
for x in rows:
    ua = x["dimensions"]["userAgent"]
    m = re.search(r"(Googlebot-Image|Googlebot|GoogleOther[-\w]*|bingbot|YandexBot|AhrefsBot|SemrushBot|MJ12bot|DotBot|PetalBot|Bytespider|GPTBot|ClaudeBot|Amazonbot|meta-externalagent|facebookexternalhit|TelegramBot|Twitterbot|Applebot|Go-http-client|python-requests|curl|FaceCrawlOrchestrator|ukr\.net|UkrNet|Feedly|Inoreader|Make|axios|okhttp|HeadlessChrome|Chrome|Firefox|Safari)", ua or "")
    k = m.group(1) if m else (ua[:30] or "(порожній)")
    d = agg.setdefault(k, {}); s_ = x["dimensions"]["edgeResponseStatus"]; d[s_] = d.get(s_, 0) + x["count"]
for k, d in sorted(agg.items(), key=lambda z: -sum(z[1].values()))[:30]:
    print(f"  {sum(d.values()):7} {k:24} " + " ".join(f"{s_}:{c}" for s_, c in sorted(d.items(), key=lambda z: -z[1])[:6]))

print("\n===== Кеш Cloudflare за 24 год =====")
rows = cf("", "cacheStatus", s24, u24)
tot = sum(x["count"] for x in rows)
for x in sorted(rows, key=lambda z: -z["count"]): print(f"  {x['dimensions']['cacheStatus']:12} {x['count']} ({x['count']/tot*100:.0f}%)")

print("\n===== П.13/5: Googlebot / GoogleOther / ukr.net за 24 год =====")
for pat in ["%Googlebot%", "%GoogleOther%", "%ukr.net%", "%UkrNet%", "%FaceCrawl%", "%Go-http-client%"]:
    rows = cf(f',userAgent_like:"{pat}"', "edgeResponseStatus", s24, u24); by = {}
    for x in rows: by[x["dimensions"]["edgeResponseStatus"]] = by.get(x["dimensions"]["edgeResponseStatus"], 0) + x["count"]
    print(f"  {pat:18} " + (" ".join(f"{k}:{v}" for k, v in sorted(by.items(), key=lambda z: -z[1])) or "запитів немає"))
print(" Googlebot по годинах (UTC), 48 год:")
rows = cf(',userAgent_like:"%Googlebot%"', "datetimeHour edgeResponseStatus", (now - dt.timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ"), u24)
by = {}
for x in rows:
    h = x["dimensions"]["datetimeHour"][5:13]; by.setdefault(h, {}); s_ = x["dimensions"]["edgeResponseStatus"]; by[h][s_] = by[h].get(s_, 0) + x["count"]
print("  " + " | ".join(f"{h} " + ",".join(f"{k}:{v}" for k, v in sorted(d.items())) for h, d in sorted(by.items())))

print("\n===== П.18/19: wp-login, xmlrpc, галерея gm11, wp-cron за 24 год =====")
for flt, lbl in [(',clientRequestPath:"/wp-login.php",clientRequestHTTPMethodName:"POST"', "POST /wp-login.php"),
                 (',clientRequestPath:"/xmlrpc.php"', "/xmlrpc.php"),
                 (',clientRequestPath_like:"/47454-2/%"', "/47454-2/ (галерея)"),
                 (',clientRequestPath:"/wp-cron.php"', "/wp-cron.php (через Cloudflare)")]:
    rows = cf(flt, "edgeResponseStatus cacheStatus", s24, u24); by = {}
    for x in rows:
        k = f'{x["dimensions"]["edgeResponseStatus"]}/{x["dimensions"]["cacheStatus"]}'; by[k] = by.get(k, 0) + x["count"]
    print(f"  {lbl:32} всього {sum(by.values())} | " + " ".join(f"{k}:{v}" for k, v in sorted(by.items(), key=lambda z: -z[1])[:6]))

print("\n===== Країни за 24 год (топ-10) і частка України =====")
rows = cf("", "clientCountryName", s24, u24); tot = sum(x["count"] for x in rows)
for x in sorted(rows, key=lambda z: -z["count"])[:10]: print(f"  {x['dimensions']['clientCountryName']} {x['count']} ({x['count']/tot*100:.0f}%)")

# ---------- Зовнішні перевірки ----------
print("\n===== П.2: карти сайту =====")
r, t = get("https://acmc.ua/sitemap_index.xml", t=40)
maps = re.findall(r"<loc>(.*?)</loc>", r.text) if not isinstance(r, str) else []
print(f"  sitemap_index: {getattr(r,'status_code',r)} {t:.1f}s, карт {len(maps)}")
bad = []
for m in maps:
    r, t = get(m, t=30)
    code = getattr(r, "status_code", r); cache = r.headers.get("cf-cache-status") if not isinstance(r, str) else "-"
    if code != 200 or t > 2: bad.append(f"{m.rsplit('/',1)[-1]}:{code}/{t:.1f}s/{cache}")
print(f"  не 200 або довше 2 с: {len(bad)} з {len(maps)}: " + "; ".join(bad))

print("\n===== П.11: головна, 10 разів =====")
ts, codes = [], []
for i in range(10):
    r, t = get("https://acmc.ua/"); ts.append(t); codes.append(f"{getattr(r,'status_code',r)}/{r.headers.get('cf-cache-status') if not isinstance(r,str) else '-'}"); time.sleep(1)
print("  ", " ".join(f"{t:.2f}" for t in ts), "|", " ".join(codes))
print("  в обхід кешу (?nc=), 5 разів:")
ts2 = []
for i in range(5):
    r, t = get(f"https://acmc.ua/?nc={time.time()}"); ts2.append(f"{getattr(r,'status_code',r)}/{t:.1f}s"); time.sleep(1)
print("  ", " ".join(ts2))

print("\n===== П.17/14: заголовки =====")
for u in ["https://acmc.ua/", "https://acmc.ua/mykola-leontovych-shchedryk-donechchyna/", "https://acmc.ua/feed/"]:
    r, t = get(u)
    if isinstance(r, str): print(" ", u, r); continue
    print(f"  {u[-45:]}: {r.status_code} cache={r.headers.get('cf-cache-status')} cache-control={r.headers.get('cache-control')} referrer-policy={r.headers.get('referrer-policy')}")
r, _ = get("https://acmc.ua/mykola-leontovych-shchedryk-donechchyna/")
if not isinstance(r, str):
    fr = re.findall(r"<iframe[^>]*youtube[^>]*>", r.text)
    print("  Щедрик: iframe YouTube:", len(fr), "; з referrerpolicy:", sum("referrerpolicy" in f for f in fr), "|", (fr[0][:200] if fr else ""))

print("\n===== П.16/10: свіжість RSS і нових статей =====")
r, _ = get(f"https://acmc.ua/wp-json/wp/v2/posts?per_page=3&_fields=date_gmt,link&nc={time.time()}")
latest = r.json() if not isinstance(r, str) and r.status_code == 200 else []
print("  WP REST останні:", [(p["date_gmt"], p["link"][-50:]) for p in latest] if latest else getattr(r, "status_code", r))
for u in ["https://acmc.ua/feed/", "https://acmc.ua/page/2/", "https://acmc.ua/sitemap_index.xml"]:
    r, t = get(u)
    if isinstance(r, str): print(" ", u, r); continue
    has = [p["link"] in r.text for p in latest]
    print(f"  {u}: {r.status_code} cache={r.headers.get('cf-cache-status')} age={r.headers.get('age')} last-mod={r.headers.get('last-modified')} | нові статті в ньому: {has}")
if latest:
    amp = latest[0]["link"].rstrip("/") + "/amp/"
    r, t = get(amp); print(f"  AMP останньої: {getattr(r,'status_code',r)} {t:.1f}s cache={r.headers.get('cf-cache-status') if not isinstance(r,str) else '-'} loc={r.headers.get('location') if not isinstance(r,str) else ''}")

print("\n===== П.5/6: боти (зовнішній запит із чужим UA; справжні боти Google перевіряються за IP) =====")
for ua in ["Googlebot/2.1 (+http://www.google.com/bot.html)", "Googlebot-Image/1.0", "GoogleOther-Image/1.0",
           "Go-http-client/1.1", "FaceCrawlOrchestrator/1.0", "TelegramBot (like TwitterBot)", "facebookexternalhit/1.1", "UkrNet News Crawler"]:
    r, t = get("https://acmc.ua/", ua=ua)
    print(f"  {ua[:34]:34} {getattr(r,'status_code',r)} {r.headers.get('cf-mitigated','') if not isinstance(r,str) else ''}")

print("\n===== П.13: Search Console – свіжі статті =====")
t_ = gsc._token()
for p in latest[:3] + [{"link": "https://acmc.ua/"}]:
    j = requests.post("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect", headers={"Authorization": f"Bearer {t_}"},
                      json={"inspectionUrl": p["link"], "siteUrl": "sc-domain:acmc.ua"}, timeout=60).json()
    i = j.get("inspectionResult", {}).get("indexStatusResult", {})
    print(f"  {p['link'][-55:]} | {i.get('coverageState')} | {i.get('pageFetchState')} | {i.get('lastCrawlTime')}")

print("\n===== GA4: відвідування сайту по днях (14 днів) і за джерелами =====")
tk = ga4._token()
r = ga4.run_report({"dateRanges": [{"startDate": "14daysAgo", "endDate": "today"}], "dimensions": [{"name": "date"}],
                    "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}, {"name": "screenPageViews"}],
                    "orderBys": [{"dimension": {"dimensionName": "date"}}]}, tk)
for d, s_, e, v in ga4.rows(r): print(f"  {d[6:]}.{d[4:6]} відвідувань {s_}, залучених {e}, переглядів {v}")
for rng, lbl in [([{"startDate": "2026-12-21", "endDate": "2026-12-23"}], "21–23.12"), ([{"startDate": "2026-12-27", "endDate": "2026-12-29"}], "27–29.12")]:
    r = ga4.run_report({"dateRanges": rng, "dimensions": [{"name": "sessionDefaultChannelGroup"}], "metrics": [{"name": "sessions"}],
                        "limit": 12}, tk)
    print(f"  {lbl}: " + ", ".join(f"{c} {n}" for c, n in sorted(ga4.rows(r), key=lambda z: -int(z[1]))))
for rng, lbl in [([{"startDate": "2026-12-21", "endDate": "2026-12-23"}], "21–23.12"), ([{"startDate": "2026-12-27", "endDate": "2026-12-29"}], "27–29.12")]:
    r = ga4.run_report({"dateRanges": rng, "dimensions": [{"name": "sessionSource"}], "metrics": [{"name": "sessions"}],
                        "limit": 12, "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}, tk)
    print(f"  {lbl} джерела: " + ", ".join(f"{c} {n}" for c, n in ga4.rows(r)))

print("\n===== GSC: кліки й покази по днях (14 днів), Discover і News =====")
for typ in ["web", "discover", "googleNews"]:
    try:
        rr = gsc.query(t_, "sc-domain:acmc.ua", (dt.date.today() - dt.timedelta(days=16)).isoformat(), dt.date.today().isoformat(), typ, ["date"], 30)
        print(f"  {typ}: " + " ".join(f"{x['keys'][0][8:]}.{x['keys'][0][5:7]}:{int(x['clicks'])}/{int(x['impressions'])}" for x in rr))
    except Exception as e:
        print(" ", typ, "err", str(e)[:150])
