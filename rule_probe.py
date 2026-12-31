"""Службове 31.12: дія правила «Блок бота /https:». Лише лічильники."""
import os, re, datetime as dt, requests
raw = os.getenv("CF_ZONE_TOKEN", ""); tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
def gql(q, v):
    j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": q, "variables": {"z": zid, **v}}, timeout=90).json()
    if not j.get("data"): print("ERR", str(j.get("errors"))[:300]); return None
    return j["data"]["viewer"]["zones"][0]
now = dt.datetime.utcnow().replace(second=0, microsecond=0)
# періоди: 29.12 11:50–30.12 11:50 (до правила), 30.12 11:50 – 31.12 07:30 (після)
P = [("29.12 13:50 – 30.12 13:50 (до правила)", "2026-12-29T11:50:00Z", "2026-12-30T11:50:00Z"),
     ("30.12 13:50 – 31.12 " + (now + dt.timedelta(hours=2)).strftime("%H:%M") + " (з правилом)", "2026-12-30T11:50:00Z", now.strftime("%Y-%m-%dT%H:%M:%SZ"))]
qs = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:100,
 filter:{datetime_geq:$s,datetime_lt:$u}){count dimensions{edgeResponseStatus}}}}}"""
qp = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:10000,
 filter:{datetime_geq:$s,datetime_lt:$u,edgeResponseStatus_in:[403,520]}){count dimensions{edgeResponseStatus clientRequestPath}}}}}"""
for lbl, s, u in P:
    hrs = (dt.datetime.fromisoformat(u[:-1]) - dt.datetime.fromisoformat(s[:-1])).total_seconds() / 3600
    z = gql(qs, {"s": s, "u": u}); by = {}
    for x in z["httpRequestsAdaptiveGroups"]: by[x["dimensions"]["edgeResponseStatus"]] = x["count"]
    tot = sum(by.values()); e5 = sum(v for k, v in by.items() if k >= 500)
    print(f"{lbl} [{hrs:.1f} год]: всього {tot}, 5xx {e5} ({e5/tot*100:.1f}%), 520 {by.get(520,0)} ({by.get(520,0)/tot*100:.1f}%), 403 {by.get(403,0)}, 500 {by.get(500,0)}, 200 {by.get(200,0)}")
    print(f"   на добу: 520 ≈ {by.get(520,0)/hrs*24:.0f}, 403 ≈ {by.get(403,0)/hrs*24:.0f}")
    z = gql(qp, {"s": s, "u": u}); agg = {}
    if z:
        for x in z["httpRequestsAdaptiveGroups"]:
            p = x["dimensions"]["clientRequestPath"]; st = x["dimensions"]["edgeResponseStatus"]
            k = ("/https:" if p.startswith("/https:") else "інше", st); agg[k] = agg.get(k, 0) + x["count"]
        print("   403/520 за типом адреси:", {f"{a} {b}": c for (a, b), c in sorted(agg.items())})
qf = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){firewallEventsAdaptiveGroups(limit:50,
 filter:{datetime_geq:$s,datetime_lt:$u}){count dimensions{action source description}}}}}"""
z = gql(qf, {"s": "2026-12-30T11:50:00Z", "u": now.strftime("%Y-%m-%dT%H:%M:%SZ")})
if z:
    print("ПОДІЇ ЗАХИСТУ з 30.12 13:50:")
    for x in sorted(z["firewallEventsAdaptiveGroups"], key=lambda r: -r["count"]): print("  ", x["count"], x["dimensions"])
qf2 = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){firewallEventsAdaptiveGroups(limit:20,
 filter:{datetime_geq:$s,datetime_lt:$u,source:"firewallCustom"}){count dimensions{clientRequestPath}}}}}"""
z = gql(qf2, {"s": "2026-12-30T11:50:00Z", "u": now.strftime("%Y-%m-%dT%H:%M:%SZ")})
if z:
    rows = z["firewallEventsAdaptiveGroups"]
    print("ЗАБЛОКОВАНІ ПРАВИЛОМ – чи всі починаються з /https::", all(r["dimensions"]["clientRequestPath"].startswith("/https:") for r in rows), "| приклади:", [r["dimensions"]["clientRequestPath"][:45] for r in rows[:5]])
