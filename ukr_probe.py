"""Службове 28.12.2026: чи Cloudflare пропускає краулер ukr.net (UA з «PJD»). Лише лічильники."""
import os, re, datetime as dt, requests
raw = os.getenv("CF_ZONE_TOKEN", ""); tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
now = dt.datetime.utcnow().replace(minute=0, second=0, microsecond=0)
for d in range(3, -1, -1):
    a = (now - dt.timedelta(days=d)).replace(hour=0); b = min(a + dt.timedelta(days=1), now)
    q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:500,
     filter:{datetime_geq:$s,datetime_lt:$u,userAgent_like:"%PJD%"}){count dimensions{edgeResponseStatus clientRequestPath}}}}}"""
    r = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": q, "variables": {"z": zid,
        "s": a.strftime("%Y-%m-%dT%H:%M:%SZ"), "u": b.strftime("%Y-%m-%dT%H:%M:%SZ")}}, timeout=60).json()
    rows = r["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"] if r.get("data") else []
    if not rows: print(a.date(), "немає / ", str(r.get("errors"))[:200])
    agg = {}
    for x in rows:
        k = (x["dimensions"]["clientRequestPath"][:20], x["dimensions"]["edgeResponseStatus"]); agg[k] = agg.get(k, 0) + x["count"]
    print(a.date(), sorted(agg.items(), key=lambda z: -z[1])[:6])
# Early hints: чи доходять до сервера (дивимось, що в них за адреси)
q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:20,
 filter:{datetime_geq:$s,datetime_lt:$u,userAgent_like:"%early hints%"},orderBy:[count_DESC]){count dimensions{edgeResponseStatus clientRequestPath originResponseDurationMs}}}}}"""
r = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": q, "variables": {"z": zid,
    "s": (now - dt.timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ"), "u": now.strftime("%Y-%m-%dT%H:%M:%SZ")}}, timeout=60).json()
print("early hints:", (r.get("data") or {}).get("viewer", {}).get("zones", [{}])[0].get("httpRequestsAdaptiveGroups") if r.get("data") else r.get("errors"))
