import re, requests
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
for u in ["https://acmc.ua/mykola-leontovych-shchedryk-donechchyna/", "https://acmc.ua/kutya-vechera-dlya-hreshhenyh-i-kolyadky-yak-na-donechchyni-svyatkuvaly-rizdvo/", "https://acmc.ua/video/"]:
    try:
        r = requests.get(u, headers={"User-Agent": CH}, timeout=40)
        ifr = re.findall(r'<iframe[^>]+>', r.text)[:2]
        ifr = [re.sub(r'\s+', ' ', x)[:260] for x in ifr]
        print("YT", u[16:60], r.status_code, "| RP:", r.headers.get("referrer-policy"), "| cf:", r.headers.get("cf-cache-status"), "age", r.headers.get("age"), "| meta-ref:", re.findall(r'<meta[^>]+name=.referrer[^>]*>', r.text)[:1], "| iframe:", ifr)
    except Exception as e:
        print("YT", u[16:60], type(e).__name__)
