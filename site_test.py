"""Службове 31.12: зовнішній тест сайту + хто ці 15 заблокованих. Лише агрегати, без IP."""
import os, re, time, datetime as dt, requests
S = requests.Session(); UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
def get(u, ua=UA, t=30):
    s = time.time()
    try:
        r = S.get(u, headers={"User-Agent": ua}, timeout=t, allow_redirects=False); return r, time.time() - s
    except Exception as e: return type(e).__name__, time.time() - s
def show(lbl, u, **k):
    r, t = get(u, **k)
    if isinstance(r, str): print(f"  {lbl:30} {r} {t:.1f}s"); return None
    print(f"  {lbl:30} {r.status_code} {t:.2f}s cache={r.headers.get('cf-cache-status')} cc={r.headers.get('cache-control')} loc={r.headers.get('location','')[:60]}"); return r
raw = os.getenv("CF_ZONE_TOKEN", ""); tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
now = dt.datetime.utcnow()
q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:2000,
 filter:{datetime_geq:$s,datetime_lt:$u,edgeResponseStatus:403}){count dimensions{clientRequestPath userAgent clientCountryName}}}}}"""
j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": q, "variables": {"z": zid, "s": "2026-12-30T11:50:00Z", "u": now.strftime("%Y-%m-%dT%H:%M:%SZ")}}, timeout=60).json()
rows = [x for x in j["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"] if x["dimensions"]["clientRequestPath"].startswith("/https:")]
print("ЗАБЛОКОВАНІ /https: — всього", sum(x["count"] for x in rows))
for x in rows: print("  ", x["count"], x["dimensions"]["clientCountryName"], x["dimensions"]["userAgent"][:90], "|", x["dimensions"]["clientRequestPath"][:50])
print("\nТЕСТ СТОРІНОК")
r = S.get(f"https://acmc.ua/wp-json/wp/v2/posts?per_page=2&_fields=link&nc={time.time()}", headers={"User-Agent": UA}, timeout=40)
links = [p["link"] for p in r.json()] if r.status_code == 200 else []
show("головна", "https://acmc.ua/")
show("головна в обхід кешу", f"https://acmc.ua/?nc={time.time()}")
for i, l in enumerate(links): show(f"свіжа стаття {i+1}", l); show(f"свіжа стаття {i+1} в обхід кешу", l + f"?nc={time.time()}"); show(f"AMP {i+1}", l.rstrip('/') + "/amp/")
show("стара стаття (Щедрик)", "https://acmc.ua/mykola-leontovych-shchedryk-donechchyna/")
show("/page/2/", "https://acmc.ua/page/2/")
show("RSS /feed/", "https://acmc.ua/feed/")
show("пошук ?s=", f"https://acmc.ua/?s=краматорськ&nc={time.time()}")
show("неіснуюча сторінка", "https://acmc.ua/nema-takoi-storinky-31-12/")
show("/wp-login.php", "https://acmc.ua/wp-login.php")
show("/xmlrpc.php", "https://acmc.ua/xmlrpc.php")
show("/go/beetroot-academy/", "https://acmc.ua/go/beetroot-academy/")
show("/go/bilyardnyj-klub-svoyak/", "https://acmc.ua/go/bilyardnyj-klub-svoyak/")
show("галерея /47454-2/", "https://acmc.ua/47454-2/")
show("робот /https:", "https://acmc.ua/https:/t.me/test")
show("robots.txt", "https://acmc.ua/robots.txt")
print("\nКАРТИ САЙТУ")
r, _ = get("https://acmc.ua/sitemap_index.xml", t=40)
maps = re.findall(r"<loc>(.*?)</loc>", r.text) if not isinstance(r, str) else []
res = []
for m in maps:
    r2, t = get(m, t=30); c = getattr(r2, "status_code", r2); res.append((m.rsplit('/', 1)[-1], c, t))
ok = [x for x in res if x[1] == 200 and x[2] <= 2]; slow = [x for x in res if x[1] == 200 and x[2] > 2]; bad = [x for x in res if x[1] != 200]
print(f"  всього {len(res)}: швидко і 200 – {len(ok)}, 200 але повільно – {len(slow)}, помилка – {len(bad)}")
print("  помилка:", ", ".join(f"{n}:{c}/{t:.0f}s" for n, c, t in bad)); print("  повільно:", ", ".join(f"{n}:{t:.1f}s" for n, c, t in slow))
print("\nШВИДКІСТЬ ГОЛОВНОЇ 5 разів в обхід кешу:", " ".join(f"{get(f'https://acmc.ua/?nc={time.time()}')[1]:.1f}" for _ in range(5)))
print("\nЗАГОЛОВКИ БЕЗПЕКИ головної:")
r, _ = get("https://acmc.ua/")
for h in ["strict-transport-security", "x-frame-options", "x-content-type-options", "referrer-policy", "content-security-policy", "server", "x-powered-by"]:
    print(f"  {h}: {r.headers.get(h)}")
