"""11.12.2026: службова – матеріали з позначкою «ексклюзив» за пів року і їхні перегляди (GA4). Лише зведені дані."""
import re, urllib.parse
import requests
from ga4 import run_report, rows, _token, _clean_title
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
paths = {}
try:
    for kind in ("tags", "categories"):
        r = requests.get(f"https://acmc.ua/wp-json/wp/v2/{kind}", params={"search": "ексклюзив", "per_page": 20}, headers=UA, timeout=30)
        print(kind, r.status_code)
        for t in (r.json() if r.ok else []):
            print(" ", kind, t.get("id"), t.get("name"), t.get("slug"), t.get("count"))
            for page in range(1, 6):
                p = requests.get("https://acmc.ua/wp-json/wp/v2/posts", headers=UA, timeout=30,
                                 params={kind: t["id"], "per_page": 100, "page": page, "after": "2026-06-01T00:00:00", "_fields": "link,date,title"})
                if not p.ok or not p.json():
                    break
                for x in p.json():
                    u = urllib.parse.urlparse(x["link"]).path
                    paths[urllib.parse.unquote(u)] = (x["date"][:10], re.sub("<[^>]+>", "", x["title"]["rendered"]))
except Exception as e:
    print("WP:", type(e).__name__)
print("WP постів:", len(paths))
tok = _token()
rng = [{"startDate": "2026-06-11", "endDate": "yesterday"}]
data = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "pagePath"}, {"name": "pageTitle"}],
                        "metrics": [{"name": "screenPageViews"}, {"name": "activeUsers"}, {"name": "userEngagementDuration"}], "limit": 25000}, tok))
agg = {}
for p, t, v, u, d in data:
    key = urllib.parse.unquote(re.sub(r"amp/?$", "", p))
    if not key.endswith("/"): key += "/"
    a = agg.setdefault(key, [0, 0, 0.0, t]); a[0] += int(v); a[1] += int(u); a[2] += float(d)
print("=== WP-ексклюзиви за переглядами ===")
for k in sorted(paths, key=lambda k: -agg.get(k, [0])[0])[:15]:
    a = agg.get(k, [0, 0, 0, ""])
    print(a[0], a[1], round(a[2] / a[1]) if a[1] else 0, paths[k][0], k, "|", paths[k][1][:90])
print("=== GA4: назви з «ексклюзив» ===")
for k, a in sorted(agg.items(), key=lambda x: -x[1][0]):
    if "ксклюзив" in a[3]:
        print(a[0], a[1], round(a[2] / a[1]) if a[1] else 0, k, "|", _clean_title(a[3])[:90])
