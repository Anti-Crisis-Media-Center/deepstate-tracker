import time, requests
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
try:
    for i in range(2):
        r = requests.get("https://acmc.ua/feed/", headers={"User-Agent": CH}, timeout=30)
        hd = {k: v for k, v in r.headers.items() if k.lower() not in ("set-cookie","report-to","nel","cf-ray","server-timing")}
        print("FEED", i, r.status_code, round(r.elapsed.total_seconds(),1), hd)
        time.sleep(5)
    r = requests.get("https://acmc.ua/wp-json/wp/v2/posts?per_page=3&_fields=date,modified,status", headers={"User-Agent": CH}, timeout=30)
    print("FEED REST", r.status_code, r.text[:400])
except Exception as e:
    print("FEED помилка", e)
