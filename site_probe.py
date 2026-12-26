import re, time, requests
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
def h(u):
    try:
        r = requests.get(u, headers={"User-Agent": CH}, timeout=30)
        return r.status_code, r.headers.get("cf-cache-status"), r.headers.get("age"), r.headers.get("cache-control"), r.headers.get("last-modified"), r
    except Exception as e:
        return type(e).__name__, None, None, None, None, None
try:
    for u in ["https://acmc.ua/feed/", "https://acmc.ua/feed/?nc=%d" % time.time(), "https://acmc.ua/"]:
        c, cf, age, cc, lm, r = h(u)
        first = re.findall(r"<pubDate>([^<]+)</pubDate>", r.text)[1:3] if r is not None and "feed" in u else ""
        print("FEED", u[:40], c, "cf=", cf, "age=", age, "| cc=", cc, "| lm=", lm, "| перші:", first)
        time.sleep(3)
except Exception as e:
    print("FEED помилка", e)
