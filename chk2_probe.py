"""Службове 28.12.2026 вечір: 5xx по годинах після змін підрядника. Лише лічильники."""
import os, re, datetime as dt, requests
r = requests.get("https://acmc.ua/feed/", headers={"User-Agent": "Mozilla/5.0 Chrome/120"}, timeout=40)
print("FEED", r.status_code, r.headers.get("cf-cache-status"), r.headers.get("cache-control"))
raw = os.getenv("CF_ZONE_TOKEN", ""); tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
now = dt.datetime.utcnow()
def q(flt=""):
    qq = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:3000,
     filter:{datetime_geq:$s,datetime_lt:$u%s}){count dimensions{datetimeHour edgeResponseStatus}}}}}""" % flt
    j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": qq, "variables": {"z": zid,
        "s": (now - dt.timedelta(hours=8)).strftime("%Y-%m-%dT%H:00:00Z"), "u": now.strftime("%Y-%m-%dT%H:%M:%SZ")}}, timeout=60).json()
    by = {}
    for x in j["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]:
        h = x["dimensions"]["datetimeHour"][11:13]; s = x["dimensions"]["edgeResponseStatus"]
        d = by.setdefault(h, {"all": 0}); d["all"] += x["count"]; d[s] = d.get(s, 0) + x["count"]
    return by
a = q(); e = q(',userAgent_like:"%early hints%"')
for h in sorted(a):
    d = a[h]; eh = sum(v for k, v in e.get(h, {}).items() if k != "all")
    print(f"H{h}UTC all {d['all']} 520 {d.get(520,0)} 504 {d.get(504,0)} 500 {d.get(500,0)} earlyhints {eh} 5xx% {sum(v for k,v in d.items() if k!='all' and k>=500)/d['all']*100:.1f}")
