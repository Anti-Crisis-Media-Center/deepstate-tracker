"""Службове 30.12: перевірка правила «Блок бота /https:». Лише лічильники."""
import os, re, datetime as dt, requests
raw = os.getenv("CF_ZONE_TOKEN", ""); tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
now = dt.datetime.utcnow(); s = "2026-12-30T11:00:00Z"; u = now.strftime("%Y-%m-%dT%H:%M:%SZ")
def q(flt):
    qq = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:500,
     filter:{datetime_geq:$s,datetime_lt:$u%s}){count dimensions{datetimeMinute edgeResponseStatus}}}}}""" % flt
    j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": qq, "variables": {"z": zid, "s": s, "u": u}}, timeout=60).json()
    by = {}
    for x in j["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]:
        k = (x["dimensions"]["datetimeMinute"][11:15] + "0", x["dimensions"]["edgeResponseStatus"]); by[k] = by.get(k, 0) + x["count"]
    return by
for lbl, flt in [("/https: бот", ',clientRequestPath_like:"/https:%"'), ("усі", "")]:
    by = q(flt); slots = sorted({k[0] for k in by})
    print(lbl); [print("  ", t, " ".join(f"{st}:{c}" for (tt, st), c in sorted(by.items()) if tt == t and (lbl != "усі" or st in (200, 403, 520, 500)))) for t in slots]
