import re, time, requests
B = "https://acmc.ua"
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
def h(u, ua=CH):
    try:
        s = time.time(); r = requests.get(u, headers={"User-Agent": ua}, timeout=30)
        return r.status_code, round(time.time() - s, 2), r.headers.get("cf-cache-status"), r.headers.get("x-hyper-cache"), r.headers.get("cache-control"), r
    except Exception as e:
        return type(e).__name__, None, None, None, None, None
try:
    c = h(B + "/"); html = c[5].text if c[5] is not None else ""
    css = re.findall(r'href="(https://acmc\.ua/[^"]+\.css[^"]*)"', html)[:1]
    js = re.findall(r'src="(https://acmc\.ua/[^"]+\.js[^"]*)"', html)[:1]
    img = re.findall(r'(https://acmc\.ua/wp-content/uploads/[^"\s]+\.(?:jpe?g|png|webp))', html)[:1]
    arts = re.findall(r'href="(https://acmc\.ua/[a-z0-9\-]{20,}/)"', html)[:1]
    for name, u in [("головна", B + "/")] + [("стаття", x) for x in arts] + [("css", x) for x in css] + [("js", x) for x in js] + [("картинка", x) for x in img] + [("rss", B + "/feed/")]:
        res = []
        for i in range(3):
            r = h(u); res.append(f"{r[0]} {r[1]}с cf={r[2]} hyper={r[3]}"); time.sleep(3)
        print("CACHE", name, "|", " ; ".join(res), "| cache-control:", r[4])
    for n, ua in {"Go-http-client": "Go-http-client/1.1", "FaceCrawlOrchestrator": "FaceCrawlOrchestrator/1.0", "python-requests": "python-requests/2.32", "curl": "curl/8.5.0"}.items():
        r = h(B + "/", ua); print("BOT", n, r[0]); time.sleep(2)
except Exception as e:
    print("CACHE помилка", e)
