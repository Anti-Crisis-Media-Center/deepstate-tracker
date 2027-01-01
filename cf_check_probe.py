"""Службове 1.01: запити з реферером ukr.net у Cloudflare – за країнами/пристроями/UA (без IP, без ASN – недоступно на Free)."""
import os, re, datetime as dt, collections as C, requests
raw = os.getenv("CF_ZONE_TOKEN", ""); tk = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len); H = {"Authorization": f"Bearer {tk}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
Q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:10000,
 filter:{datetime_geq:$s,datetime_lt:$u,clientRefererHost_like:"%ukr.net%"}){count dimensions{clientCountryName clientDeviceType userAgent clientRequestPath}}}}}"""
now = dt.datetime.utcnow(); t = now - dt.timedelta(days=3); cc = C.Counter(); ua = C.Counter(); tot = 0; pg = C.Counter()
while t < now:
    e = min(t + dt.timedelta(hours=12), now)
    j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": Q, "variables": {"z": zid, "s": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "u": e.strftime("%Y-%m-%dT%H:%M:%SZ")}}, timeout=120).json()
    if j.get("errors"): print("GQL ERR", str(j["errors"])[:300]); break
    for x in j["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]:
        d = x["dimensions"]; n = x["count"]; p = d["clientRequestPath"] or ""
        if re.search(r"\.(js|css|png|jpe?g|webp|gif|svg|ico|woff2?)$|/wp-", p): continue
        tot += n; cc[(d["clientCountryName"], d["clientDeviceType"])] += n
        u = d["userAgent"] or ""; m = re.search(r"Chrome/(\d+)", u)
        ua[(d["clientCountryName"] == "UA", re.sub(r"[\d._]+", "", u)[:70], (int(m.group(1)) if m else 0) < 125)] += n
    t = e
print(f"TOT|3 доби|сторінок з реферером ukr.net {tot}")
print("CC|", cc.most_common(15))
for k, n in ua.most_common(15): print("UA|", k, n)
