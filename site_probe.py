import time, re, statistics, requests
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
def g(u, ua=CH, n=1):
    out=[]
    for _ in range(n):
        t=time.time()
        try:
            r=requests.get(u, headers={"User-Agent": ua}, timeout=30, allow_redirects=False)
            out.append((r.status_code, round(time.time()-t,2), r.headers.get("cf-cache-status"), r.headers.get("age"), r.headers.get("x-hyper-cache"), r.headers.get("cache-control"), r))
        except Exception as e:
            out.append((type(e).__name__, round(time.time()-t,2), None,None,None,None,None))
        if n>1: time.sleep(2)
    return out
def p(tag, u, ua=CH, n=1):
    try:
        res=g(u,ua,n)
        print("TZ", tag, [(a,b,c,d) for a,b,c,d,*_ in res], "| hc=", res[-1][4], "| cc=", res[-1][5])
        return res
    except Exception as e:
        print("TZ", tag, "err", e)
try:
    h=p("головна x10", "https://acmc.ua/", n=10)
    ok=[b for a,b,*_ in h if a==200]
    if ok: print("TZ головна медіана", statistics.median(ok), "до 0.8:", sum(1 for x in ok if x<=0.8), "з", len(ok))
    r=h[-1][6]
    if r is not None:
        print("TZ головна перша новина:", re.findall(r'(\d{2} Грудня, 2026 в \d{2}:\d{2})', r.text)[:2])
    p("стаття", "https://acmc.ua/?p=1", n=1)
    p("page2", "https://acmc.ua/page/2/", n=2)
    p("feed x3", "https://acmc.ua/feed/", n=3)
    si=g("https://acmc.ua/sitemap_index.xml")[0]
    print("TZ sitemap_index", si[:4])
    maps=re.findall(r"<loc>([^<]+)</loc>", si[6].text) if si[6] is not None else []
    print("TZ карт усього", len(maps))
    bad=[]
    for m in maps:
        s,t,cf,*_=g(m)[0]
        name=m.rsplit("/",1)[-1]
        if s!=200 or t>2: bad.append((name,s,t))
    print("TZ карти погані (не 200 або >2с):", bad)
    print("TZ карти добрих:", len(maps)-len(bad))
    p("wp-cron", "https://acmc.ua/wp-cron.php")
    for ua in ["Go-http-client/1.1", "FaceCrawlOrchestrator/1.0", "GoogleOther-Image/1.0", "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)", "GPTBot/1.0"]:
        p("UA "+ua.split("/")[0][:30], "https://acmc.ua/", ua=ua)
    p("amp", "https://acmc.ua/amp/")
except Exception as e:
    print("TZ помилка", e)
