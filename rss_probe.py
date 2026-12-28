"""28.12.2026: службова – свіжість RSS acmc.ua/feed (Make не бачить нових новин). Лише заголовки, дати, кеш-заголовки."""
import requests, re, time
for ua in ["Make/production", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 Safari/537.36"]:
    for url in ["https://acmc.ua/feed/", f"https://acmc.ua/feed/?nocache={int(time.time())}"]:
        try:
            r = requests.get(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip"}, timeout=40)
        except Exception as e:
            print(ua[:12], url, "ERR", e); continue
        h = r.headers
        print("===", ua[:12], url, r.status_code, "len", len(r.content))
        for k in ["content-type", "cf-cache-status", "age", "cache-control", "last-modified", "expires", "date"]:
            print("  ", k, h.get(k))
        print("   lastBuildDate", re.findall(r"<lastBuildDate>(.*?)</lastBuildDate>", r.text)[:1])
        items = re.findall(r"<item>.*?<title>(.*?)</title>.*?<pubDate>(.*?)</pubDate>", r.text, re.S)
        for t, d in items[:8]:
            print("   ", d, "|", t[:80])
