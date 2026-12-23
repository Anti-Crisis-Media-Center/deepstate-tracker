"""23.12.2026 вечір: перевірка після вимкнення кешу. Ніколи не падає (щоб не було листа про збій)."""
import re, time, statistics, requests
B = "https://acmc.ua"
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
UAS = {"Googlebot-Image": "Googlebot-Image/1.0", "GoogleOther-Image": "GoogleOther-Image/1.0",
       "Go-http-client": "Go-http-client/1.1", "FaceCrawlOrchestrator": "FaceCrawlOrchestrator/1.0"}
def g(u, ua=CH, t=30):
    try:
        s = time.time(); r = requests.get(u, headers={"User-Agent": ua}, timeout=t)
        return r.status_code, round(time.time() - s, 1), r
    except Exception as e:
        return type(e).__name__, None, None
try:
    print("== Головна, 5 замірів з паузою 8 с")
    ts, html = [], ""
    for i in range(5):
        c, t, r = g(B + "/")
        print(" ", c, t, "с", (r.headers.get("X-Hyper-Cache") or r.headers.get("cf-cache-status") or "") if r is not None else "")
        if t: ts.append(t)
        if r is not None and c == 200: html = r.text
        time.sleep(8)
    if ts: print("  медіана:", statistics.median(ts), "с")
    print("  GA4 тег G-…:", sorted(set(re.findall(r"G-[A-Z0-9]{8,12}", html))), "| AW:", sorted(set(re.findall(r"AW-\d+", html))))
    feed = g(B + "/feed/")
    if feed[2] is not None:
        items = re.findall(r"<item>.*?<link>([^<]+)</link>.*?<pubDate>([^<]+)</pubDate>", feed[2].text, re.S)
        print("== RSS:", feed[0], feed[1], "с; найновіша:", items[0][1] if items else "-",
              "| є на головній:", bool(items) and items[0][0].replace(B, "") in html)
    print("== Карти сайту")
    c, t, r = g(B + "/sitemap_index.xml")
    maps = re.findall(r"<loc>([^<]+post-sitemap[^<]*)</loc>", r.text) if r is not None else []
    bad = []
    for m in maps:
        cc, tt, _ = g(m, t=25); time.sleep(2)
        if cc != 200: bad.append(f"{m.split('/')[-1]}:{cc}")
    print("  усього", len(maps), "| не працюють:", len(bad), bad)
    print("== Боти (стаття)")
    art = items[0][0] if feed[2] is not None and items else B + "/"
    for n, ua in UAS.items():
        print(" ", n, g(art, ua)[0]); time.sleep(2)
except Exception as e:
    print("перевірка перервалася:", type(e).__name__, e)
