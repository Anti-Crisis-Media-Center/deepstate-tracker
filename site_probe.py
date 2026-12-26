import re, requests, time
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
S = requests.Session(); S.headers["User-Agent"] = CH
try:
    urls = []
    for sm in ["https://acmc.ua/post-sitemap19.xml", "https://acmc.ua/post-sitemap8.xml"]:
        try:
            t = S.get(sm, timeout=60).text
            urls += re.findall(r"<loc>(https://acmc\.ua/[^<]+)</loc>", t)
        except Exception as e:
            print("YTS карта", sm, type(e).__name__)
    urls = [u for u in urls if not re.search(r"\.(jpg|png|webp)$", u)]
    print("YTS статей до перевірки:", len(urls))
    ok = bad = none = err = 0; badex = []; okex = []; ref = None
    for u in urls[:400]:
        try:
            r = S.get(u, timeout=30)
            ref = ref or r.headers.get("referrer-policy")
            ifr = re.findall(r'<iframe[^>]+(?:youtube\.com|youtu\.be|youtube-nocookie\.com)[^>]*>', r.text)
            if not ifr: none += 1; continue
            if all("referrerpolicy" in x.lower() for x in ifr): ok += 1; okex.append(u)
            else: bad += 1; badex.append(u)
        except Exception:
            err += 1
        time.sleep(0.3)
    print("YTS Referrer-Policy сайту:", ref)
    print("YTS статей з YouTube:", ok + bad, "| з припискою (працює):", ok, "| без приписки (помилка 153):", bad, "| без відео:", none, "| не відкрилися:", err)
    for u in badex[:8]: print("YTS bad", u)
    for u in okex[:3]: print("YTS ok", u)
except Exception as e:
    print("YTS помилка", type(e).__name__, e)
