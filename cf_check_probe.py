"""Службове 1.01: запити з реферером ukr.net у Cloudflare – за мережами (ASN) і країнами. Без IP."""
import os, re, datetime as dt, collections as C, requests
raw = os.getenv("CF_ZONE_TOKEN", ""); tk = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len); H = {"Authorization": f"Bearer {tk}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
Q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:10000,
 filter:{datetime_geq:$s,datetime_lt:$u,clientRefererHost_like:"%ukr.net%",requestSource:"eyeball"}){count dimensions{clientAsn clientASNDescription clientCountryName clientDeviceType edgeResponseStatus}}}}}"""
now = dt.datetime.utcnow(); t = now - dt.timedelta(days=3); agg = C.Counter(); cc = C.Counter(); tot = 0
while t < now:
    e = min(t + dt.timedelta(hours=12), now)
    j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": Q, "variables": {"z": zid, "s": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "u": e.strftime("%Y-%m-%dT%H:%M:%SZ")}}, timeout=120).json()
    if j.get("errors"): print("GQL ERR", str(j["errors"])[:300]); break
    for x in j["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]:
        d = x["dimensions"]; n = x["count"]; tot += n
        agg[(d["clientAsn"], d["clientASNDescription"], d["clientCountryName"], d["clientDeviceType"])] += n; cc[d["clientCountryName"]] += n
    t = e
print(f"TOT|3 доби|запитів з реферером ukr.net {tot}")
print("CC|", cc.most_common(12))
for k, n in agg.most_common(30): print("ASN|", k, n)
