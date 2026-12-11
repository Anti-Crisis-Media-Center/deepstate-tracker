"""11.12.2026: службова – перегляди матеріалів рубрики «Ексклюзив» (список – excl_paths.txt). Лише зведені цифри."""
import re, urllib.parse
from ga4 import run_report, rows, _token, _bot_filter
tok = _token()
want = {}
for line in open("excl_paths.txt", encoding="utf-8"):
    d, p = line.strip().split("|")
    want[p] = d
rng = [{"startDate": "2026-06-01", "endDate": "yesterday"}]
def norm(p):
    p = urllib.parse.unquote(p)
    p = re.sub(r"/amp/?$", "/", p)
    return p if p.endswith("/") else p + "/"
data = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "pagePath"}],
                        "metrics": [{"name": "screenPageViews"}, {"name": "activeUsers"}, {"name": "userEngagementDuration"}], "limit": 100000}, tok))
eng = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "landingPage"}],
                       "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}], "limit": 100000}, tok))
agg = {}
for p, v, u, du in data:
    k = norm(p)
    if k in want:
        a = agg.setdefault(k, [0, 0, 0.0, 0, 0]); a[0] += int(v); a[1] += int(u); a[2] += float(du)
for p, s, e in eng:
    k = norm(p)
    if k in agg:
        agg[k][3] += int(s); agg[k][4] += int(e)
print("перегл | читачі | сек/читача | залуч.відвід | дата | шлях")
for k in sorted(want, key=lambda k: -agg.get(k, [0])[0]):
    a = agg.get(k, [0, 0, 0, 0, 0])
    print(a[0], a[1], round(a[2] / a[1]) if a[1] else 0, a[4], want[k], k)
