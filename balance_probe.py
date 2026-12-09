"""Службове 9.12.2026: баланс «охоплення допису FB ↔ переходи на сайт» для тесту форматів жовтої (з 30.11).
Лише читає й друкує. Запуск: Actions → «Аналітика соцмереж — щотижневий звіт» → script=balance_probe.py, dry_run."""
import os
from datetime import datetime, timedelta, timezone
from statistics import median
os.environ.setdefault("ANALYTICS_DAYS", "10")
import analytics as A
import ga4

K = A.ZoneInfo("Europe/Kyiv")
def window(d0, d1):
    A.FBIG_SINCE = datetime.combine(d0, datetime.min.time(), K).astimezone(timezone.utc)
    A.FBIG_UNTIL = datetime.combine(d1, datetime.min.time(), K).astimezone(timezone.utc)
    d = A.facebook(A.YELLOW_PAGE_ID) or {"posts": []}
    posts = d["posts"]
    rub = set()
    for label, test in A.RUBRICS:
        rub.update(id(p) for p in posts if test(p))
    return [p for p in posts if id(p) not in rub and p.get("kind")], d

from datetime import date
test0, today = date(2026, 11, 30), date.today()
cur, dcur = window(test0, today)
pre, dpre = window(test0 - timedelta(days=28), test0)
def stats(ps, title):
    print(f"\n== {title}: {len(ps)} редакційних дописів")
    for kind, label in A.FORMATS:
        kp = [p for p in ps if p["kind"] == kind]
        if not kp: continue
        r = [p["reach"] or 0 for p in kp]
        cl = sum(p.get("lclicks") or 0 for p in kp)
        print(f"  {label:35s} дописів {len(kp):3d}  медіана охопл. {median(r):7.0f}  сума {sum(r):7d}  клік(Meta) {cl}")
stats(pre, f"ДО тесту {test0 - timedelta(days=28)}–{test0 - timedelta(days=1)}")
stats(cur, f"ТЕСТ {test0}–{today - timedelta(days=1)}")
print("\nДописи тесту (дата, формат, охоплення, кліки Meta, текст):")
for p in cur:
    print(f"  {p['kind']:13s} {p['reach'] or 0:6d} {p.get('lclicks') or 0:4d}  {(p['text'] or '')[:70]!r}")

# GA4: переходи з жовтої за варіантом UTM (з 30.11)
tok = ga4._token()
r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": str(test0), "endDate": "yesterday"}],
    "dimensions": [{"name": "sessionManualAdContent"}, {"name": "sessionCampaignName"}],
    "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}, {"name": "userEngagementDuration"}],
    "dimensionFilter": {"filter": {"fieldName": "sessionMedium", "stringFilter": {"value": "zhovta"}}}, "limit": 50}, tok))
print("\n== GA4, жовта FB з 30.11 (content / campaign / сесії / зацікавлені / сек):")
for x in r: print("  ", " / ".join(x))
r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": str(test0), "endDate": "yesterday"}],
    "dimensions": [{"name": "sessionManualAdContent"}, {"name": "landingPage"}],
    "metrics": [{"name": "sessions"}],
    "dimensionFilter": {"filter": {"fieldName": "sessionMedium", "stringFilter": {"value": "zhovta"}}}, "limit": 60,
    "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}, tok))
print("\n== GA4, жовта: варіант / стаття / сесії:")
for x in r: print("  ", " / ".join(x))
# Facebook загалом у GA4 до і під час тесту
for a, b, t in ((test0 - timedelta(days=28), test0 - timedelta(days=1), "до"), (test0, today - timedelta(days=1), "тест")):
    r = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": str(a), "endDate": str(b)}],
        "dimensions": [{"name": "sessionSource"}], "metrics": [{"name": "sessions"}],
        "dimensionFilter": {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "facebook", "matchType": "CONTAINS"}}}, "limit": 20}, tok))
    tot = sum(int(x[1]) for x in r); days = (b - a).days + 1
    print(f"\nСайт з Facebook ({t} {a}–{b}): {tot} сесій, {tot/days:.0f} на день")
print(f"\nОхоплення жовтої сторінки: до тесту {dpre.get('reach')} ({dpre.get('reach_label')}), тест {dcur.get('reach')} ({dcur.get('reach_label')})")
