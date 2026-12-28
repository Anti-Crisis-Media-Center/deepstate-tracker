"""Службове 28.12.2026: що Cloudflare віддає TelegramBot і загалом (520 тощо) – агреговані лічильники без IP."""
import os, re, datetime as dt, requests
raw = os.getenv("CF_ZONE_TOKEN", "")
tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
since = (dt.datetime.utcnow() - dt.timedelta(hours=20)).strftime("%Y-%m-%dT%H:00:00Z")
def run(flt, title):
    q = """query($z:String!,$s:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:3000,
     filter:{datetime_geq:$s%s},orderBy:[datetimeHour_ASC]){count dimensions{datetimeHour edgeResponseStatus}}}}}""" % flt
    r = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": q, "variables": {"z": zid, "s": since}}, timeout=60).json()
    rows = r["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"] if r.get("data") else []
    if not rows: print(title, "errors/none:", r.get("errors"))
    by = {}
    for x in rows:
        h = x["dimensions"]["datetimeHour"][:13]; s = x["dimensions"]["edgeResponseStatus"]
        by.setdefault(h, {}); by[h][s] = by[h].get(s, 0) + x["count"]
    print("==", title)
    for h in sorted(by): print(" ", h, " ".join(f"{k}:{v}" for k, v in sorted(by[h].items())))
run(',userAgent_like:"%TelegramBot%"', "TelegramBot")
run(',clientRequestPath_like:"/wp-content/uploads/2026/12/%"', "картинки грудня, усі")
run(',edgeResponseStatus_geq:500', "усі 5xx")
