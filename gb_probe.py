"""Службове 27.12.2026: чи Cloudflare ще блокує Googlebot. Друкує лише агреговані лічильники (без IP)."""
import os, re, json, datetime as dt, requests
import gsc

raw = os.getenv("CF_ZONE_TOKEN", "")
tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
now = dt.datetime.utcnow().replace(minute=0, second=0, microsecond=0)
since = (now - dt.timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
q = """query($z:String!,$s:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:2000,
 filter:{datetime_geq:$s,userAgent_like:"%Googlebot%"},orderBy:[datetimeHour_ASC]){count dimensions{datetimeHour edgeResponseStatus}}}}}"""
r = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": q, "variables": {"z": zid, "s": since}}, timeout=60).json()
rows = r["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"] if r.get("data") else []
if not rows: print("CF errors:", r.get("errors"))
by = {}
for x in rows:
    h = x["dimensions"]["datetimeHour"][:13]; s = x["dimensions"]["edgeResponseStatus"]
    by.setdefault(h, {}); by[h][s] = by[h].get(s, 0) + x["count"]
print("== Googlebot UA за годинами (UTC): статус: кількість")
for h in sorted(by):
    print(" ", h, " ".join(f"{k}:{v}" for k, v in sorted(by[h].items())))
t = gsc._token()
for u in ["https://acmc.ua/na-rizdvo-ryatuvalnyky-evakuyuvaly-14-lyudej-iz-pryfrontovyh-gromad-donechchyny/", "https://acmc.ua/"]:
    j = requests.post("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect", headers={"Authorization": f"Bearer {t}"},
                      json={"inspectionUrl": u, "siteUrl": "sc-domain:acmc.ua"}, timeout=60).json()
    i = j.get("inspectionResult", {}).get("indexStatusResult", {})
    print("== GSC", u[-60:], "|", i.get("coverageState"), "|", i.get("pageFetchState"), "|", i.get("lastCrawlTime"), "|", i.get("crawledAs"))
