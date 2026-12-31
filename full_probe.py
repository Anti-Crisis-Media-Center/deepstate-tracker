"""Службове 31.12: боти (хороші/погані) за 24 год + биті посилання в статтях і шаблоні. Лише агрегати, без IP."""
import os, re, time, datetime as dt, requests, collections as C
raw = os.getenv("CF_ZONE_TOKEN", ""); tok = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len)
H = {"Authorization": f"Bearer {tok}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
now = dt.datetime.utcnow(); s = (now - dt.timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ"); u = now.strftime("%Y-%m-%dT%H:%M:%SZ")
q = """query($z:String!,$s:Time!,$u:Time!){viewer{zones(filter:{zoneTag:$z}){httpRequestsAdaptiveGroups(limit:10000,
 filter:{datetime_geq:$s,datetime_lt:$u}){count dimensions{userAgent edgeResponseStatus}}}}}"""
j = requests.post("https://api.cloudflare.com/client/v4/graphql", headers=H, json={"query": q, "variables": {"z": zid, "s": s, "u": u}}, timeout=120).json()
rows = j["data"]["viewer"]["zones"][0]["httpRequestsAdaptiveGroups"]
GOOD = {"Googlebot": r"Googlebot|Google-InspectionTool|GoogleOther|Storebot-Google|AdsBot-Google|Mediapartners-Google|Google-Extended|APIs-Google|FeedFetcher-Google",
 "Bingbot": r"bingbot|BingPreview|msnbot", "ukr.net": r"PJD|ukr\.net", "Facebook": r"facebookexternalhit|facebookcatalog|meta-externalagent|meta-externalfetcher", "Telegram": r"TelegramBot",
 "X/Twitter": r"Twitterbot", "Apple": r"Applebot", "OpenAI GPTBot": r"GPTBot", "OpenAI пошук": r"OAI-SearchBot", "ChatGPT-User": r"ChatGPT-User", "Claude": r"ClaudeBot|Claude-User|Claude-SearchBot|anthropic",
 "Perplexity": r"Perplexity", "DuckDuckGo": r"DuckDuckBot|DuckAssist", "Make": r"Make/|Integromat", "Viber/WhatsApp/Slack/LinkedIn": r"Viber|WhatsApp|Slackbot|Discordbot|LinkedInBot", "RSS-читалки": r"Inoreader|Feedly|NewsBlur|Feedbin|FreshRSS"}
BAD = {"Bytespider (TikTok)": r"Bytespider", "AhrefsBot": r"AhrefsBot", "SemrushBot": r"SemrushBot", "MJ12bot": r"MJ12bot", "DotBot": r"DotBot", "PetalBot": r"PetalBot", "Amazonbot": r"Amazonbot",
 "DataForSeo": r"DataForSeo", "BLEXBot": r"BLEXBot", "Yandex": r"Yandex", "Barkrowler": r"Barkrowler", "ImagesiftBot": r"ImagesiftBot", "CCBot": r"CCBot", "Timpibot": r"Timpibot",
 "FaceCrawl": r"FaceCrawl", "скрипти (python/curl/go…)": r"python-requests|python-urllib|aiohttp|curl/|Go-http-client|okhttp|Java/|libwww|Wget|Scrapy|HeadlessChrome|node-fetch|axios", "інші боти": r"bot|crawl|spider"}
agg = C.defaultdict(C.Counter); tot = C.Counter()
for x in rows:
    ua = x["dimensions"]["userAgent"] or ""; st = x["dimensions"]["edgeResponseStatus"]; c = x["count"]; tot[st] += c; hit = None
    for n, p in GOOD.items():
        if re.search(p, ua, re.I): hit = "Д " + n; break
    if not hit:
        for n, p in BAD.items():
            if re.search(p, ua, re.I): hit = "П " + n; break
    if not hit:
        m = re.search(r"Chrome/(\d+)", ua)
        hit = "браузер (старий Chrome <125)" if (m and int(m.group(1)) < 125) else ("браузер" if "Mozilla" in ua else "без підпису/інше")
    agg[hit][st] += c
T = sum(tot.values()); print(f"ЗА 24 ГОД: всього {T}; рядків {len(rows)}; 200 {tot[200]}; 304 {tot[304]}; 403 {tot[403]}; 520 {tot[520]}; 500 {tot[500]}; 404 {tot[404]}; 410 {tot[410]}")
for k in sorted(agg, key=lambda k: -sum(agg[k].values())):
    d = agg[k]; n = sum(d.values()); ok = d[200] + d[304] + d[301] + d[302] + d[410] + d[404]
    print(f"BOT|{k}|{n}|ok {ok}|403 {d[403]}|520 {d[520]}|5xx інші {sum(v for kk, v in d.items() if kk >= 500 and kk != 520)}|429 {d[429]}")
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131 Safari/537.36"
BADH = re.compile(r'href=["\']((?:https?://(?:www\.)?acmc\.(?:com\.)?ua)?/+(?:goto/)?https?:/[^"\']*|https?:/[^/"\'][^"\']*|(?!https?:|mailto:|tel:|#|/|javascript)[^"\'\s]*https?://[^"\']*)["\']', re.I)
for lbl, url in [("головна", "https://acmc.ua/"), ("стаття", "https://acmc.ua/mykola-leontovych-shchedryk-donechchyna/")]:
    try:
        h = S.get(url, timeout=40).text; b = BADH.findall(h); print(f"ШАБЛОН|{lbl}|битих {len(b)}|{' ; '.join(sorted(set(b))[:6])[:300]}")
    except Exception as e: print("ШАБЛОН ERR", lbl, type(e).__name__)
users = {}; found = []; total = 0; t0 = time.time(); oldest = None
for page in range(1, 40):
    if time.time() - t0 > 480: print("STOP time"); break
    r = None
    for a in range(3):
        try:
            r = S.get("https://acmc.ua/wp-json/wp/v2/posts", params={"per_page": 20, "page": page, "_fields": "id,date,link,title,author,content"}, timeout=60)
            if r.status_code == 200: break
        except Exception: pass
        time.sleep(10)
    if r is None or r.status_code != 200: print("HTTP", page, getattr(r, "status_code", None)); continue
    for p in r.json():
        total += 1; oldest = p["date"]; b = BADH.findall(p["content"]["rendered"])
        if b: found.append((p, b))
    time.sleep(3)
print(f"СТАТТІ: переглянуто {total}, найстаріша {oldest[:10] if oldest else '-'}, з битими посиланнями {len(found)}")
for p, b in found:
    a = p["author"]
    if a not in users:
        try: users[a] = S.get(f"https://acmc.ua/wp-json/wp/v2/users/{a}", timeout=20).json().get("name", str(a))
        except Exception: users[a] = str(a)
    print(f"POST|{p['date'][:10]}|{users[a]}|{len(b)}|{re.sub('<[^>]+>','',p['title']['rendered'])[:90]}|{p['link']}|{b[0][:120]}")
