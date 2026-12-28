"""28.12.2026: службова – свіжий RSS проти кешованого. Лише заголовки й дати."""
import requests, re, time
for url in ["https://acmc.ua/feed/", f"https://acmc.ua/feed/?nc={int(time.time())}"]:
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 Chrome/120"}, timeout=40)
    print("===", url, r.status_code, r.headers.get("cf-cache-status"), "age", r.headers.get("age"), "lm", r.headers.get("last-modified"))
    for t, d in re.findall(r"<item>.*?<title>(.*?)</title>.*?<pubDate>(.*?)</pubDate>", r.text, re.S)[:6]:
        print("   ", d, "|", t[:70])
