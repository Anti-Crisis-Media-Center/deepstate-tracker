"""Службове 28.12.2026: перевірка відповіді підрядника – /feed/ кеш і 5xx по годинах. Лише лічильники."""
import os, re, time, datetime as dt, requests
r = requests.get("https://acmc.ua/feed/", headers={"User-Agent": "Mozilla/5.0 Chrome/120"}, timeout=40)
print("FEED", r.status_code, r.headers.get("cf-cache-status"), r.headers.get("cache-control"), r.headers.get("age"))
r = requests.get("https://acmc.ua/feed/", headers={"User-Agent": "Mozilla/5.0 Chrome/120"}, timeout=40)
print("FEED2", r.status_code, r.headers.get("cf-cache-status"), r.headers.get("cache-control"))
raw = os.getenv("CF_ZONE_TOKEN", ""); tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
now = dt.datetime.utcnow()
q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:3000,
 filter:{datetime_geq:$s,datetime_lt:$u}){count dimensions{datetimeHour edgeResponseStatus}}}}}"""
j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": q, "variables": {"z": zid,
    "s": (now - dt.timedelta(hours=10)).strftime("%Y-%m-%dT%H:00:00Z"), "u": now.strftime("%Y-%m-%dT%H:%M:%SZ")}}, timeout=60).json()
by = {}
for x in j["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]:
    h = x["dimensions"]["datetimeHour"][11:13]; s = x["dimensions"]["edgeResponseStatus"]
    d = by.setdefault(h, {"all": 0}); d["all"] += x["count"]; d[s] = d.get(s, 0) + x["count"]
for h in sorted(by):
    d = by[h]; print(f"H{h}UTC all {d['all']} 520 {d.get(520,0)} 504 {d.get(504,0)} 500 {d.get(500,0)} 5xx% {sum(v for k,v in d.items() if k!='all' and k>=500)/d['all']*100:.1f}")
