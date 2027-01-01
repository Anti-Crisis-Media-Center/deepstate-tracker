"""Службове 1.01: хто забирає /feed/ (назви UA без версій), ukr.net у GA4 по днях. Без IP."""
import os, re, datetime as dt, collections as C, requests, ga4
tok = ga4._token()
r = ga4.run_report({"dateRanges": [{"startDate": "2026-12-01", "endDate": "2026-12-31"}], "dimensions": [{"name": "date"}],
    "dimensionFilter": {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "ukr.net"}}}, "metrics": [{"name": "sessions"}], "limit": 40}, tok)
print("UKR|" + " ".join(f"{d[6:]}:{s}" for d, s in sorted(ga4.rows(r))))
raw = os.getenv("CF_ZONE_TOKEN", ""); tk = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len); H = {"Authorization": f"Bearer {tk}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
Q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:10000,
 filter:{datetime_geq:$s,datetime_lt:$u,clientRequestPath_like:"/feed%"}){count dimensions{userAgent edgeResponseStatus securitySource date}}}}}"""
agg = C.Counter(); days = C.Counter()
for a, b in [("2026-12-24T00:00:00Z", "2026-12-26T00:00:00Z"), ("2026-12-26T00:00:00Z", "2026-12-28T00:00:00Z"), ("2026-12-28T00:00:00Z", "2026-12-30T00:00:00Z"), ("2026-12-30T00:00:00Z", "2027-01-01T00:00:00Z"), ("2027-01-01T00:00:00Z", dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"))]:
    j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": Q, "variables": {"z": zid, "s": a, "u": b}}, timeout=120).json()
    if j.get("errors"): print("GQL ERR", str(j["errors"])[:200]); continue
    for x in j["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]:
        d = x["dimensions"]; ua = d["userAgent"] or ""
        name = "ukr.net (PJD)" if "PJD" in ua else re.sub(r"[\d._]+", "", ua)[:60]
        agg[(name, d["edgeResponseStatus"], d["securitySource"])] += x["count"]
        if "PJD" in ua: days[(d["date"], d["edgeResponseStatus"])] += x["count"]
for k, n in agg.most_common(15): print("FEED|", k, n)
print("PJD по днях|", sorted(days.items()))
