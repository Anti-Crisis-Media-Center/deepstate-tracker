import time, re, requests
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
keys = ["FPV-дрона у Краматорськ", "246 людей", "рятувальники евакуювали 14"]
try:
    for u in ["https://acmc.ua/", "https://acmc.ua/feed/", "https://acmc.ua/novyny/", "https://acmc.ua/page/2/"]:
        for i in range(3):
            try:
                r = requests.get(u, headers={"User-Agent": CH}, timeout=30)
                print("FR", u, i, r.status_code, r.headers.get("cf-cache-status"), "age=", r.headers.get("age"), "| є:", [k[:12] for k in keys if k in r.text], "| cc=", r.headers.get("cache-control"))
            except Exception as e:
                print("FR", u, i, type(e).__name__)
            time.sleep(3)
except Exception as e:
    print("FR помилка", e)
