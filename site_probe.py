import re, time, requests
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
try:
    r = requests.get("https://acmc.ua/sitemap_index.xml", headers={"User-Agent": CH}, timeout=30)
    maps = re.findall(r"<loc>([^<]+)</loc>", r.text)
    res = []
    for m in maps:
        try:
            s = time.time(); x = requests.get(m, headers={"User-Agent": CH}, timeout=25); res.append((m.split("/")[-1], x.status_code, round(time.time() - s, 1)))
        except Exception as e:
            res.append((m.split("/")[-1], type(e).__name__, None))
        time.sleep(2)
    print("MAPS", len(res), "| не 200:", [z for z in res if z[1] != 200], "| повільні:", [z for z in res if z[1] == 200 and z[2] and z[2] > 5])
except Exception as e:
    print("MAPS помилка", e)
