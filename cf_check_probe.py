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
 filter:{datetime_geq:$s,datetime_lt:$u,requestSource:"eyeball"}){count dimensions{userAgent edgeResponseStatus clientRequestPath securityAction securitySource}}}}}"""
QF = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){firewallEventsAdaptiveGroups(limit:10000,
 filter:{datetime_geq:$s,datetime_lt:$u}){count dimensions{action source description userAgent}}}}}"""
def chunks(a, b, h=6):
    t = a
    while t < b:
        e = min(t + dt.timedelta(hours=h), b); yield t.strftime("%Y-%m-%dT%H:%M:%SZ"), e.strftime("%Y-%m-%dT%H:%M:%SZ"); t = e
def pcls(p):
    p=p or "/"
    if re.search(r"https?:", p[1:]): return "сміттєвий шлях /https:"
    if re.search(r"wp-login|xmlrpc|wp-admin|\.env|\.php", p): return "адмінка/php"
    if re.search(r"\.(js|css|png|jpe?g|webp|gif|svg|ico|woff2?)$", p): return "файли"
    if "/feed" in p: return "RSS"
    if p in ("/", ""): return "головна"
    if re.search(r"/page/|/tag/|/category/|/author/|\?|/search", p): return "архіви/пошук"
    return "статті/сторінки"
print(f"Зміна 31.12 13:01 Київ; вікно кожне по {span}")
for w, (a, b) in WIN.items():
    c403 = C.Counter(); uas = C.Counter()
    for s_, u in chunks(a, b):
        for x in q(QH, s_, u):
            d = x["dimensions"]
            if d["edgeResponseStatus"] != 403: continue
            k = cat(d["userAgent"]); ua = d["userAgent"] or ""
            if k == "браузер":
                m = re.search(r"Chrome/(\d+)", ua); k += (" Chrome<125" if m and int(m.group(1)) < 125 else (" Chrome>=125" if m else (" Safari/FF/інше")))
            c403[(k, pcls(d["clientRequestPath"]), d.get("securitySource"), d.get("securityAction"))] += x["count"]
            if k.startswith("Д "): uas[(k, re.sub(r"[\d.]+", "", ua)[:70])] += x["count"]
    print(f"\n== {w} 403 розклад")
    for (k, pc, src, act), n in c403.most_common(45): print(f"R|{w}|{k}|{pc}|{src}|{act}|{n}")
    for (k, ua), n in uas.most_common(10): print(f"UA|{w}|{k}|{ua}|{n}")
