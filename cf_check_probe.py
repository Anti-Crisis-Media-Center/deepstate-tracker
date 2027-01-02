import os, re, json, requests, datetime as dt
from collections import Counter, defaultdict
raw = os.getenv("CF_ZONE_TOKEN", ""); T = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len); H = {"Authorization": f"Bearer {T}"}
z = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
def gql(q, v):
    a = dt.datetime.strptime(v["a"], "%Y-%m-%dT%H:%M:%SZ"); b = dt.datetime.strptime(v["b"], "%Y-%m-%dT%H:%M:%SZ"); out = []
    while a < b:
        e = min(a + dt.timedelta(hours=3), b)
        out += gql1(q, {"z": v["z"], "a": a.strftime("%Y-%m-%dT%H:%M:%SZ"), "b": e.strftime("%Y-%m-%dT%H:%M:%SZ")}); a = e
    return out
def gql1(q, v):
    r = requests.post("https://api.cloudflare.com/client/v4/graphql", json={"query": q, "variables": v}, headers=H, timeout=90).json()
    if r.get("errors"): print("ERR", r["errors"][:1]); return []
    return r["data"]["viewer"]["zones"][0]["g"]
Q = """query($z:String!,$a:Time!,$b:Time!){viewer{zones(filter:{zoneTag:$z}){g:httpRequestsAdaptiveGroups(limit:10000,filter:{datetime_geq:$a,datetime_lt:$b},orderBy:[count_DESC]){count dimensions{%s}}}}}"""
W = {"ДО (31.12 17:27 – 1.01 14:27)": ("2026-12-31T15:27:00Z", "2027-01-01T12:27:00Z"),
     "ПІСЛЯ (1.01 14:27 – 2.01 11:27)": ("2027-01-01T12:27:00Z", "2027-01-02T09:27:00Z")}
TARGET = ["FaceCrawlOrchestrator", "GPTBot", "ClaudeBot", "CCBot"]
OLD = ["Yandex", "MJ12bot", "Bytespider", "Barkrowler", "PetalBot", "DataForSeo", "AhrefsBot", "SemrushBot", "BLEXBot", "DotBot"]
GOOD = {"Googlebot": "Googlebot", "bingbot": "bingbot", "facebookexternalhit": "facebookexternalhit", "TelegramBot": "TelegramBot",
        "Make": "Make/", "ChatGPT-User": "ChatGPT-User", "Claude-User": "Claude-User", "PerplexityBot": "PerplexityBot",
        "ukr.net (PJD)": "PJD", "Go-http-client": "Go-http-client"}
BOTWORDS = ["bot", "crawl", "spider", "http", "python", "curl", "facebookexternal", "make/", "pjd", "java", "go-"]
print("===== 520 і 5xx по годинах (Київ)")
import collections
hh = collections.Counter(); h5 = collections.Counter(); ht = collections.Counter()
rows = gql(Q % "datetimeHour edgeResponseStatus", {"z": z, "a": "2026-12-31T15:00:00Z", "b": "2027-01-02T09:00:00Z"})
for r in rows:
    h = r["dimensions"]["datetimeHour"]; st_ = r["dimensions"]["edgeResponseStatus"]; n = r["count"]
    ht[h] += n
    if st_ == 520: hh[h] += n
    if st_ >= 500: h5[h] += n
for h in sorted(ht):
    k = (dt.datetime.strptime(h, "%Y-%m-%dT%H:%M:%SZ") + dt.timedelta(hours=2)).strftime("%d.%m %H")
    print(k, ht[h], "520:", hh[h], f"{round(hh[h]/ht[h]*100,1)}%")
raise SystemExit
for name, (a, b) in W.items():
    print("\n=====", name)
    rows = gql(Q % "userAgent edgeResponseStatus clientRequestPath", {"z": z, "a": a, "b": b})
    tot = sum(r["count"] for r in rows); st = Counter()
    tgt = defaultdict(Counter); old = Counter(); good = defaultdict(Counter); brw403 = Counter()
    for r in rows:
        d = r["dimensions"]; ua = d["userAgent"] or ""; s = d["edgeResponseStatus"]; n = r["count"]
        st[s] += n
        for t in TARGET:
            if t in ua: tgt[t][s] += n
        if any(o in ua for o in OLD): old[s] += n
        for g, key in GOOD.items():
            if key in ua: good[g][s] += n
        if s == 403 and ua.startswith("Mozilla") and not any(w in ua.lower() for w in BOTWORDS):
            p = d["clientRequestPath"] or ""
            brw403["/https: (сміття)" if p.startswith("/https:") else ("wp-" if "/wp-" in p else "інші шляхи")] += n
    print("усього запитів (у вибірці)", tot, "| 403:", st[403], "| 5xx:", sum(v for k, v in st.items() if k >= 500),
          f"({round(sum(v for k,v in st.items() if k>=500)/tot*100,1) if tot else 0}%) | 520:", st[520], "| 500:", st[500])
    for t in TARGET: print("  ціль", t, dict(tgt[t]))
    print("  старі боти з правила", dict(old))
    for g in GOOD: print("  ", g, dict(good[g]))
    print("  403 у «браузерів»", dict(brw403))
    c = gql(Q % "cacheStatus securitySource", {"z": z, "a": a, "b": b})
    cs = Counter(); ss = Counter()
    for r in c:
        cs[r["dimensions"]["cacheStatus"]] += r["count"]; ss[r["dimensions"]["securitySource"]] += r["count"]
    ct = sum(cs.values())
    print("  кеш:", {k: v for k, v in cs.most_common(6)}, "| частка hit:", round(cs["hit"]/ct*100,1) if ct else 0,
          "| до сервера (не hit/не заблоковано):", sum(v for k, v in cs.items() if k in ("miss","dynamic","bypass","expired","revalidated","stale","updating")))
    print("  securitySource:", dict(ss.most_common(6)))
print("\n===== Cloudflare по днях (Київ)")
for day in ["2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01"]:
    d0 = dt.datetime.fromisoformat(day) - dt.timedelta(hours=2)
    rows = gql(Q % "edgeResponseStatus cacheStatus", {"z": z, "a": d0.strftime("%Y-%m-%dT%H:%M:%SZ"), "b": (d0+dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")})
    t = sum(r["count"] for r in rows); f5 = sum(r["count"] for r in rows if r["dimensions"]["edgeResponseStatus"] >= 500)
    e520 = sum(r["count"] for r in rows if r["dimensions"]["edgeResponseStatus"] == 520)
    e500 = sum(r["count"] for r in rows if r["dimensions"]["edgeResponseStatus"] == 500)
    hit = sum(r["count"] for r in rows if r["dimensions"]["cacheStatus"] == "hit")
    print(day, "запитів", t, "5xx", f5, f"{round(f5/t*100,1) if t else 0}%", "520", e520, "500", e500, "hit%", round(hit/t*100,1) if t else 0)

# GA4
import ga4
tok = ga4._token()
print("\n===== GA4 по днях")
def one(d, flt=None, m=("sessions","totalUsers","engagedSessions")):
    body = {"dateRanges": [{"startDate": d, "endDate": d}], "metrics": [{"name": x} for x in m]}
    if flt: body["dimensionFilter"] = flt
    r = ga4.rows(ga4.run_report(body, tok)); return [int(x) for x in r[0]] if r else [0]*len(m)
ukr = {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "ukr.net", "matchType": "CONTAINS"}}}
ukr_bot = {"andGroup": {"expressions": [ukr, {"notExpression": {"filter": {"fieldName": "country", "stringFilter": {"value": "Ukraine", "matchType": "EXACT"}}}}]}}
org = {"filter": {"fieldName": "sessionMedium", "stringFilter": {"value": "organic", "matchType": "EXACT"}}}
for i in range(8, 0, -1):
    d = (dt.date(2027, 1, 2) - dt.timedelta(days=i)).isoformat()
    s, u, e = one(d); bs, _, be = one(d, ga4._bot_filter()); us, _, ue = one(d, ukr); ubs, _, ube = one(d, ukr_bot)
    os_, _, _ = one(d, org)
    print(d, "сесій", s, "| реальні ≈", s - (bs - be), "| боти ≈", bs - be, "| ukr.net", us, "чисті ≈", us - (ubs - ube), "| органіка", os_)
import gsc
gt = gsc._token(); ss_ = gsc.sites(gt); site = next((x["siteUrl"] for x in ss_ if "acmc.ua" in x["siteUrl"]), ss_[0]["siteUrl"])
print("\n===== Search Console (site:", site, ")")
for typ in ("web", "discover", "news"):
    try:
        r = gsc.query(gt, site, "2026-12-24", "2027-01-01", typ, ["date"], 20)
        print(typ, [(x["keys"][0][5:], int(x["clicks"])) for x in r])
    except Exception as ex:
        print(typ, "ERR", str(ex)[:120])
