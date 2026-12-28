"""28.12.2026: службова – чи живий сервер acmc.ua за Cloudflare. Лише статуси."""
import requests, time
t = int(time.time())
for url in ["https://acmc.ua/", f"https://acmc.ua/?nc={t}", "https://acmc.ua/wp-login.php", f"https://acmc.ua/wp-json/?nc={t}",
            f"https://acmc.ua/feed/?nc={t}", "https://acmc.ua/robots.txt", f"https://acmc.ua/sitemap_index.xml?nc={t}"]:
    for i in range(2):
        try:
            s = time.time(); r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 Chrome/120"}, timeout=40)
            print(url, r.status_code, r.headers.get("cf-cache-status"), f"{time.time()-s:.1f}s", r.headers.get("server"))
        except Exception as e:
            print(url, "ERR", type(e).__name__)
        time.sleep(2)
