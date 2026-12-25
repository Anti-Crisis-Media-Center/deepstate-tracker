"""25.12.2026: повна перевірка після переходу на Cloudflare. Ніколи не падає."""
import re, time, statistics, requests
B = "https://acmc.ua"
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
UAS = {"Chrome": CH, "Googlebot": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
       "Googlebot-Image": "Googlebot-Image/1.0", "GoogleOther-Image": "GoogleOther-Image/1.0",
       "Go-http-client": "Go-http-client/1.1", "FaceCrawlOrchestrator": "FaceCrawlOrchestrator/1.0",
       "GPTBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.2; +https://openai.com/gptbot)"}
def g(u, ua=CH, t=30):
    try:
        s = time.time(); r = requests.get(u, headers={"User-Agent": ua}, timeout=t)
        return r.status_code, round(time.time() - s, 1), r
    except Exception as e:
        return type(e).__name__, None, None
try:
    print("== Головна, 6 замірів")
    ts, html, codes = [], "", []
    for i in range(6):
        c, t, r = g(B + "/"); codes.append(c)
        if t: ts.append(t)
        if r is not None:
            if c == 200: html = r.text
            if i == 0: print("  заголовки:", {k: v for k, v in r.headers.items() if re.search(r"^(server|cf-|x-cache|x-hyper|cache-control|age)", k, re.I)})
        time.sleep(6)
    print("  коди:", codes, "| медіана:", statistics.median(ts) if ts else "-", "с")
    print("  GA4:", sorted(set(re.findall(r"G-[A-Z0-9]{8,12}", html))), "| GTM:", sorted(set(re.findall(r"GTM-[A-Z0-9]+", html))), "| AW:", sorted(set(re.findall(r"AW-\d+", html))), "| gtag/gtm скрипт:", "googletagmanager.com" in html)
    fc, ft, feed = g(B + "/feed/")
    items = re.findall(r"<item>.*?<link>([^<]+)</link>.*?<pubDate>([^<]+)</pubDate>", feed.text, re.S) if feed is not None and fc == 200 else []
    print("== RSS:", fc, ft, "с; найновіша:", items[0][1] if items else "-", "| на головній:", bool(items) and items[0][0].replace(B, "") in html)
    print("== Карти сайту")
    c, t, r = g(B + "/sitemap_index.xml")
    maps = re.findall(r"<loc>([^<]+)</loc>", r.text) if r is not None and c == 200 else []
    print("  індекс:", c, t, "с, карт:", len(maps))
    bad, slow = [], []
    for m in maps:
        cc, tt, _ = g(m, UAS["Googlebot"], 25); time.sleep(1.5)
        if cc != 200: bad.append(f"{m.split('/')[-1]}:{cc}")
        elif tt and tt > 5: slow.append(f"{m.split('/')[-1]}:{tt}с")
    print("  не працюють:", len(bad), bad, "| повільні >5с:", slow)
    print("== Боти (стаття і картинка)")
    art = items[0][0] if items else B + "/"
    m = re.search(r'property="og:image" content="([^"]+)"', html); img = m.group(1) if m else None
    for n, ua in UAS.items():
        a_ = g(art, ua)[0]; time.sleep(1.5); i_ = g(img, ua)[0] if img else "-"; time.sleep(1.5)
        print(f"  {n}: стаття {a_}, картинка {i_}")
    rc, _, rr = g(B + "/robots.txt")
    print("== robots.txt:", rc, "| Disallow для ботів:", re.findall(r"User-agent:\s*(GPTBot|ClaudeBot|Google-Extended|CCBot|OAI-SearchBot)", rr.text) if rr is not None else "-")
except Exception as e:
    print("перевірка перервалася:", type(e).__name__, e)
