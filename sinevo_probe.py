"""Службове 10.12.2026: розбір «вічнозеленої» статті про Сінево (Search Console 16 міс., GA4, сама сторінка). Лише друкує."""
import datetime as dt
import json
import re
import sys
import urllib.parse
from collections import defaultdict
import requests
import gsc
import ga4

Q = sys.argv[1] if len(sys.argv) > 1 else "сінев"
tok = gsc._token()
site = next(x["siteUrl"] for x in gsc.sites(tok) if "acmc" in x["siteUrl"])
URL = f"{gsc.API}/sites/{urllib.parse.quote(site, safe='')}/searchAnalytics/query"
end = dt.date.today() - dt.timedelta(days=3)
start = end - dt.timedelta(days=480)


def q(body):
    body = {"startDate": str(start), "endDate": str(end), "type": "web", "rowLimit": 1000, **body}
    r = requests.post(URL, json=body, headers={"Authorization": f"Bearer {tok}"}, timeout=90)
    return r.json().get("rows", [])


flt = lambda dim, op, ex: {"dimensionFilterGroups": [{"filters": [{"dimension": dim, "operator": op, "expression": ex}]}]}  # noqa
pages = q({"dimensions": ["page"], **flt("query", "contains", Q)})
pages.sort(key=lambda r: -r["clicks"])
print("== Сторінки за запитами з «%s» (16 міс.)" % Q)
for r in pages[:8]:
    print(f"  кліки {int(r['clicks'])}, покази {int(r['impressions'])}, поз. {r['position']:.1f} | {urllib.parse.unquote(r['keys'][0])}")
page = pages[0]["keys"][0]
print("\nГОЛОВНА:", urllib.parse.unquote(page))

daily = q({"dimensions": ["date"], **flt("page", "equals", page)})
mon = defaultdict(lambda: [0, 0, 0.0])
for r in daily:
    m = r["keys"][0][:7]
    mon[m][0] += r["clicks"]; mon[m][1] += r["impressions"]; mon[m][2] += r["position"] * r["impressions"]
print("\n== По місяцях (кліки / покази / CTR / сер. позиція)")
for m in sorted(mon):
    c, i, p = mon[m]
    print(f"  {m}: {int(c):5d} / {int(i):6d} / {c / i * 100 if i else 0:4.1f}% / {p / i if i else 0:5.1f}")

qs = q({"dimensions": ["query"], **flt("page", "equals", page)})
qs.sort(key=lambda r: -r["impressions"])
print(f"\n== Запити сторінки: усього {len(qs)}; топ-30 за показами (покази / кліки / CTR / поз.)")
for r in qs[:30]:
    print(f"  {int(r['impressions']):6d} / {int(r['clicks']):4d} / {r['ctr'] * 100:4.1f}% / {r['position']:5.1f}  {r['keys'][0]}")
tot_i = sum(r["impressions"] for r in qs); tot_c = sum(r["clicks"] for r in qs)
sv = [r for r in qs if "сінев" in r["keys"][0] or "sinevo" in r["keys"][0] or "синев" in r["keys"][0]]
print(f"  частка запитів зі словом «сінево»: покази {sum(r['impressions'] for r in sv) / tot_i * 100:.0f}%, кліки {sum(r['clicks'] for r in sv) / max(tot_c, 1) * 100:.0f}%")
pos_b = defaultdict(lambda: [0, 0])
for r in qs:
    b = "1–3" if r["position"] <= 3 else "4–10" if r["position"] <= 10 else "11–20" if r["position"] <= 20 else "20+"
    pos_b[b][0] += r["impressions"]; pos_b[b][1] += r["clicks"]
print("  за позицією (покази / кліки):", {k: (int(v[0]), int(v[1])) for k, v in pos_b.items()})
dev = q({"dimensions": ["device"], **flt("page", "equals", page)})
print("  пристрої:", [(r["keys"][0], int(r["clicks"]), int(r["impressions"])) for r in dev])
for typ in ("discover", "googleNews"):
    rr = q({"type": typ, "dimensions": ["page"], **flt("page", "equals", page)})
    print(f"  {typ}: {[(int(r['clicks']), int(r['impressions'])) for r in rr]}")

# GA4
path = urllib.parse.urlparse(page).path
gt = ga4._token()
fl = {"filter": {"fieldName": "pagePath", "stringFilter": {"value": path.rstrip('/'), "matchType": "BEGINS_WITH"}}}
mrows = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "2025-01-01", "endDate": "yesterday"}],
    "dimensions": [{"name": "yearMonth"}], "metrics": [{"name": "screenPageViews"}, {"name": "userEngagementDuration"}],
    "dimensionFilter": fl, "limit": 40, "orderBys": [{"dimension": {"dimensionName": "yearMonth"}}]}, gt))
print("\n== GA4 по місяцях (перегляди / сер. час на перегляд, с)")
for ym, v, d in mrows:
    print(f"  {ym}: {v} / {float(d) / max(int(v), 1):.0f}")
src = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": "90daysAgo", "endDate": "yesterday"}],
    "dimensions": [{"name": "sessionDefaultChannelGroup"}], "metrics": [{"name": "sessions"}],
    "dimensionFilter": {"filter": {"fieldName": "landingPage", "stringFilter": {"value": path.rstrip('/'), "matchType": "BEGINS_WITH"}}},
    "limit": 10, "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}, gt))
print("  джерела входу за 90 днів:", src)

# сторінка
try:
    h = requests.get(page.replace("/amp/", "/"), timeout=40, headers={"User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1)"}).text
    def tag(rx):
        m = re.search(rx, h, re.I | re.S)
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else None
    print("\n== Сторінка")
    print("  title:", tag(r"<title[^>]*>(.*?)</title>"))
    print("  meta description:", tag(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']'))
    print("  og:title:", tag(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\'](.*?)["\']'))
    print("  опубліковано:", tag(r'article:published_time["\'][^>]+content=["\'](.*?)["\']'),
          "| змінено:", tag(r'article:modified_time["\'][^>]+content=["\'](.*?)["\']'))
    print("  canonical:", tag(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\'](.*?)["\']'))
    print("  H1:", [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r"<h1[^>]*>(.*?)</h1>", h, re.S)])
    print("  H2/H3:", [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<h[23][^>]*>(.*?)</h[23]>", h, re.S)][:25])
    body = re.search(r'<div[^>]+class="[^"]*(entry-content|post-content|td-post-content|article-content)[^"]*"[^>]*>(.*?)</article>', h, re.S)
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body.group(2) if body else h))
    print("  слів у тексті (≈):", len(txt.split()))
    print("  JSON-LD типи:", re.findall(r'"@type"\s*:\s*"([^"]+)"', h)[:15])
    print("  yoast/rank math:", "yoast" in h.lower(), "rank-math" in h.lower() or "rankmath" in h.lower())
    print("  згадок «сінево» в тексті:", len(re.findall(r"сінев", txt, re.I)), "| таблиць:", h.count("<table"), "| списків:", h.count("<ul") + h.count("<ol"))
    print("  початок тексту:", txt[:600])
except Exception as e:
    print("Сторінку не вдалося завантажити:", type(e).__name__)
