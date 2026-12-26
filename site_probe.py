import re, requests, gsc
try:
    tok = gsc._token()
    site = [s["siteUrl"] for s in gsc.sites(tok)]
    print("GSCI сайти", site)
    site = next((s for s in site if "acmc.ua" in s), site[0])
    feed = requests.get("https://acmc.ua/feed/", headers={"User-Agent": "Mozilla/5.0 Chrome/131"}, timeout=30).text
    urls = re.findall(r"<link>(https://acmc\.ua/[^<]+)</link>", feed)[:8]
    for u in urls:
        r = requests.post("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect",
                          headers={"Authorization": f"Bearer {tok}"}, json={"inspectionUrl": u, "siteUrl": site}, timeout=60)
        j = r.json().get("inspectionResult", {}).get("indexStatusResult", {}) if r.status_code == 200 else {"err": r.status_code, "m": r.text[:150]}
        print("GSCI", u[-50:], "|", j.get("coverageState"), "|", j.get("pageFetchState"), "|", j.get("lastCrawlTime"), "|", j.get("crawledAs"), "|", j.get("robotsTxtState"), j.get("err",""), j.get("m",""))
except Exception as e:
    print("GSCI помилка", type(e).__name__, e)
