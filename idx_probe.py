"""Службове 27.12: статті 24–26.12 з RSS і їхній стан у Google (URL Inspection). Лише друкує."""
import re, requests, email.utils, datetime as dt
import gsc
items = []
for p in (1, 2, 3, 4):
    x = requests.get("https://acmc.ua/feed/", params={"paged": p}, headers={"User-Agent": "Mozilla/5.0 ACMC-check"}, timeout=40).text
    for it in re.findall(r"<item>(.*?)</item>", x, re.S):
        link = re.search(r"<link>(.*?)</link>", it).group(1).strip()
        title = re.search(r"<title>(.*?)</title>", it, re.S).group(1).strip()
        d = email.utils.parsedate_to_datetime(re.search(r"<pubDate>(.*?)</pubDate>", it).group(1))
        items.append((d, link, title))
items = sorted(set(items))
t = gsc._token()
for d, u, title in items:
    k = d.astimezone(dt.timezone(dt.timedelta(hours=2)))
    if not (dt.date(2026, 12, 24) <= k.date() <= dt.date(2026, 12, 26)):
        continue
    j = requests.post("https://searchconsole.googleapis.com/v1/urlInspection/index:inspect", headers={"Authorization": f"Bearer {t}"},
                      json={"inspectionUrl": u, "siteUrl": "sc-domain:acmc.ua"}, timeout=60).json()
    i = j.get("inspectionResult", {}).get("indexStatusResult", {})
    print(f"IDX {k:%d.%m %H:%M} | {i.get('coverageState')} | {i.get('pageFetchState')} | {i.get('lastCrawlTime')} | {u} | {title[:70]}")
