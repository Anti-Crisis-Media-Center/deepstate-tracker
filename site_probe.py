"""18.12.2026: тимчасова перевірка, чи виконали програмісти рекомендації по acmc.ua. Друкує лише коди відповідей і зведення."""
import re, time, urllib.parse, xml.etree.ElementTree as ET
import requests
B = "https://acmc.ua"
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
UAS = {"Chrome": CH,
       "Googlebot": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
       "Googlebot-Image": "Googlebot-Image/1.0",
       "GoogleOther-Image": "GoogleOther-Image/1.0",
       "Go-http-client": "Go-http-client/1.1",
       "FaceCrawlOrchestrator": "FaceCrawlOrchestrator/1.0"}
def g(url, ua=CH, **kw):
    try:
        t = time.time(); r = requests.get(url, headers={"User-Agent": ua}, timeout=25, allow_redirects=False, **kw)
        return r.status_code, round(time.time() - t, 1), r
    except Exception as e:
        return type(e).__name__, None, None
print("== 1. Карти сайту")
c, t, r = g(B + "/sitemap_index.xml")
print("sitemap_index.xml:", c, t)
maps = re.findall(r"<loc>([^<]+)</loc>", r.text) if r is not None and c == 200 else []
if not maps:
    for n in ("/sitemap.xml", "/wp-sitemap.xml", "/post-sitemap.xml"):
        print(n, g(B + n)[:2])
for m in maps:
    if "post-sitemap" in m or "page-sitemap" in m or "category" in m:
        a = g(m); b = g(m, UAS["Googlebot"])
        print(f"{m.replace(B,'')}: браузер {a[0]} ({a[1]} с), Googlebot {b[0]} ({b[1]} с)")
print("\n== 2. Боти: стаття і картинка")
c, t, home = g(B + "/")
img = None
if home is not None:
    m = re.search(r'property="og:image" content="([^"]+)"', home.text) or re.search(r'(https://acmc\.ua/wp-content/uploads/[^"\s]+\.(?:jpe?g|png|webp))', home.text)
    img = m.group(1) if m else None
feed = g(B + "/feed/")[2]
items = re.findall(r"<item>.*?<link>([^<]+)</link>.*?<pubDate>([^<]+)</pubDate>", feed.text, re.S) if feed is not None else []
art = items[0][0] if items else None
for name, ua in UAS.items():
    s1 = g(art, ua)[0] if art else "-"
    s2 = g(img, ua)[0] if img else "-"
    print(f"{name}: стаття {s1}, картинка {s2}")
print("\n== 3. Головна і кеш")
if items:
    link, pub = items[0]
    path = urllib.parse.urlparse(link).path
    c, t, h1 = g(B + "/")
    c2, t2, h2 = g(B + f"/?nc={int(time.time())}")
    print("найсвіжіша в RSS:", pub)
    print("є на головній (звичайній):", h1 is not None and path in h1.text, "| з обходом кешу:", h2 is not None and path in h2.text)
    if h1 is not None:
        print("заголовки кешу:", {k: v for k, v in h1.headers.items() if re.search(r"cache|age|x-", k, re.I)})
print("\n== 4. Search Console: карти сайту очима Google")
try:
    import gsc
    tok = gsc._token()
    site = next(x["siteUrl"] for x in gsc.sites(tok) if "acmc" in x["siteUrl"])
    js = requests.get(f"https://www.googleapis.com/webmasters/v3/sites/{urllib.parse.quote(site, safe='')}/sitemaps",
                      headers={"Authorization": f"Bearer {tok}"}, timeout=30).json()
    for s in js.get("sitemap", []):
        print(s.get("path", "").replace(B, ""), "| завантажено:", s.get("lastDownloaded"), "| помилок:", s.get("errors"),
              "| попереджень:", s.get("warnings"), "| в обробці:", s.get("isPending"))
    if "error" in js:
        print("GSC:", js["error"].get("message"))
except Exception as e:
    print("GSC недоступний:", type(e).__name__, e)
