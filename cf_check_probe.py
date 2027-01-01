"""Службове 1.01: перевірка змін Cloudflare від 31.12 (~13:00 Київ). До/після, лише агрегати за категоріями ботів, без IP."""
import os, re, datetime as dt, requests, collections as C
raw = os.getenv("CF_ZONE_TOKEN", ""); tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
GQL = "https://api.cloudflare.com/client/v4/graphql"
CHANGE = dt.datetime(2026, 12, 31, 11, 1)  # UTC = 13:01 Київ
now = dt.datetime.utcnow().replace(second=0, microsecond=0)
span = now - CHANGE
WIN = {"ДО": (CHANGE - span, CHANGE), "ПІСЛЯ": (CHANGE, now)}
GOOD = {"Googlebot": r"Googlebot|Google-InspectionTool|GoogleOther|Storebot-Google|AdsBot-Google|Mediapartners-Google|Google-Extended|APIs-Google|FeedFetcher-Google",
 "Bingbot": r"bingbot|BingPreview|msnbot", "ukr.net": r"PJD|ukr\.net", "Facebook": r"facebookexternalhit|facebookcatalog|meta-externalagent|meta-externalfetcher", "Telegram": r"TelegramBot",
 "X/Twitter": r"Twitterbot", "Apple": r"Applebot", "OpenAI GPTBot (навчання)": r"GPTBot", "OpenAI пошук": r"OAI-SearchBot", "ChatGPT-User (помічник)": r"ChatGPT-User",
 "ClaudeBot (навчання)": r"ClaudeBot", "Claude-User/Search (помічник)": r"Claude-User|Claude-SearchBot", "Perplexity": r"Perplexity", "DuckDuckGo": r"DuckDuckBot|DuckAssist",
 "Make": r"Make/|Integromat", "Viber/WhatsApp/Slack/LinkedIn": r"Viber|WhatsApp|Slackbot|Discordbot|LinkedInBot", "RSS-читалки": r"Inoreader|Feedly|NewsBlur|Feedbin|FreshRSS"}
BAD = {"Bytespider (TikTok)": r"Bytespider", "AhrefsBot": r"AhrefsBot", "SemrushBot": r"SemrushBot", "MJ12bot": r"MJ12bot", "DotBot": r"DotBot", "PetalBot": r"PetalBot", "Amazonbot": r"Amazonbot",
 "DataForSeo": r"DataForSeo", "BLEXBot": r"BLEXBot", "Yandex": r"Yandex", "Barkrowler": r"Barkrowler", "ImagesiftBot": r"ImagesiftBot", "CCBot": r"CCBot", "Timpibot": r"Timpibot",
 "скрипти (python/curl/go…)": r"python-requests|python-urllib|aiohttp|curl/|Go-http-client|okhttp|Java/|libwww|Wget|Scrapy|HeadlessChrome|node-fetch|axios", "інші боти": r"bot|crawl|spider"}
def cat(ua):
    ua = ua or ""
    for n, p in GOOD.items():
        if re.search(p, ua, re.I): return "Д " + n
    for n, p in BAD.items():
        if re.search(p, ua, re.I): return "П " + n
    return "браузер" if "Mozilla" in ua else "без підпису/інше"
def q(query, s, u):
    j = requests.post(GQL, headers=H, json={"query": query, "variables": {"z": zid, "s": s, "u": u}}, timeout=120).json()
    if j.get("errors"): print("GQL ERR", str(j["errors"])[:300]); return []
    z = j["data"]["viewer"]["zones"][0]; return z[list(z)[0]]
QH = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:10000,
 filter:{datetime_geq:$s,datetime_lt:$u,requestSource:"eyeball"}){count dimensions{userAgent edgeResponseStatus clientRequestPath}}}}}"""
QF = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){firewallEventsAdaptiveGroups(limit:10000,
 filter:{datetime_geq:$s,datetime_lt:$u}){count dimensions{action source description userAgent}}}}}"""
def chunks(a, b, h=6):
    t = a
    while t < b:
        e = min(t + dt.timedelta(hours=h), b); yield t.strftime("%Y-%m-%dT%H:%M:%SZ"), e.strftime("%Y-%m-%dT%H:%M:%SZ"); t = e
print(f"Зміна 31.12 13:01 Київ; вікно кожне по {span}")
for w, (a, b) in WIN.items():
    agg = C.defaultdict(C.Counter); tot = C.Counter(); page403 = C.Counter()
    for s, u in chunks(a, b):
        for x in q(QH, s, u):
            d = x["dimensions"]; st = d["edgeResponseStatus"]; c = x["count"]; k = cat(d["userAgent"]); agg[k][st] += c; tot[st] += c
            if st == 403 and k == "браузер":
                p = d["clientRequestPath"] or ""
                page403["статті/сторінки" if not re.search(r"\.(js|css|png|jpe?g|webp|gif|svg|ico|woff2?)$|/wp-|/xmlrpc|/\.env|/feed", p) else "службове/файли"] += c
    T = sum(tot.values())
    print(f"\n== {w}: всього {T}; 200 {tot[200]}; 304 {tot[304]}; 403 {tot[403]}; 429 {tot[429]}; 520 {tot[520]}; 5xx інші {sum(v for k, v in tot.items() if k >= 500 and k != 520)}")
    print(f"   403 у браузерів: {dict(page403)}")
    for k in sorted(agg, key=lambda k: -sum(agg[k].values())):
        d = agg[k]; n = sum(d.values()); ok = d[200] + d[304] + d[301] + d[302] + d[404] + d[410]
        print(f"BOT|{w}|{k}|{n}|ok {ok}|403 {d[403]}|429 {d[429]}|5xx {sum(v for kk, v in d.items() if kk >= 500)}")
    fw = C.Counter()
    for s, u in chunks(a, b):
        for x in q(QF, s, u):
            d = x["dimensions"]; fw[(d["source"], d["action"], (d["description"] or "")[:40], cat(d["userAgent"]))] += x["count"]
    for (src, act, desc, k), n in fw.most_common(40):
        print(f"FW|{w}|{src}|{act}|{desc}|{k}|{n}")
