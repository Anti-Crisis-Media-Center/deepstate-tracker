"""Службове 1.01: п.6 (Go-http-client, FaceCrawl) – тест і дані Cloudflare; п.13 – Googlebot 403 по годинах 26.12. Без IP."""
import os, re, datetime as dt, requests, collections as C
raw = os.getenv("CF_ZONE_TOKEN", ""); tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
def q(query, v):
    j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": query, "variables": dict(z=zid, **v)}, timeout=120).json()
    if j.get("errors"): print("GQL ERR", str(j["errors"])[:250]); return []
    return j["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]
# 1) живий тест
for ua in ["Go-http-client/1.1", "Go-http-client/2.0", "FaceCrawlOrchestrator/1.0", "Mozilla/5.0 (compatible; FaceCrawlOrchestrator)", "Mozilla/5.0 (compatible; YandexBot/3.0)", "Mozilla/5.0 (compatible; AhrefsBot/7.0)"]:
    for url in ["https://acmc.ua/", "https://acmc.ua/mykola-leontovych-shchedryk-donechchyna/"]:
        try:
            r = requests.get(url, headers={"User-Agent": ua}, timeout=30, allow_redirects=False)
            print(f"TEST|{ua}|{url[16:40] or '/'}|{r.status_code}|cf-mitigated={r.headers.get('cf-mitigated','-')}")
        except Exception as e: print("TEST ERR", ua, type(e).__name__)
# 2) реальні запити з такими UA за 20 год після змін
Q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:5000,
 filter:{datetime_geq:$s,datetime_lt:$u,userAgent_like:"%%UA%%"}){count dimensions{edgeResponseStatus securitySource securityAction}}}}}"""
now = dt.datetime.utcnow(); st = dt.datetime(2026, 12, 31, 11, 1)
for ua in ["Go-http-client", "FaceCrawl"]:
    agg = C.Counter(); t = st
    while t < now:
        e = min(t + dt.timedelta(hours=6), now)
        for x in q(Q.replace("%UA%", ua), {"s": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "u": e.strftime("%Y-%m-%dT%H:%M:%SZ")}):
            d = x["dimensions"]; agg[(d["edgeResponseStatus"], d["securitySource"], d["securityAction"])] += x["count"]
        t = e
    print(f"REAL|{ua}|{dict(agg) or 'немає запитів'}")
# 3) п.13: Googlebot по годинах 26.12 15:00–22:00 Київ
QG = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:5000,
 filter:{datetime_geq:$s,datetime_lt:$u,userAgent_like:"%Googlebot%"}){count dimensions{datetimeHour edgeResponseStatus securitySource}}}}}"""
rows = q(QG, {"s": "2026-12-26T13:00:00Z", "u": "2026-12-26T20:00:00Z"})
h = C.defaultdict(C.Counter)
for x in rows: d = x["dimensions"]; h[d["datetimeHour"]][(d["edgeResponseStatus"], d["securitySource"])] += x["count"]
for k in sorted(h): print(f"GB|{k}|{dict(h[k])}")
if not rows: print("GB|даних за 26.12 немає (зберігання Free)")
