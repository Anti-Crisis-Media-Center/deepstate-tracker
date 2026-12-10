"""Службове 10.12.2026: о котрій публікувати (біла FB, Instagram, Threads) – за дописами за 90 днів. Лише друкує."""
import os
from datetime import datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo
import analytics as A
import threads_api
K = ZoneInfo("Europe/Kyiv")
since = datetime.now(timezone.utc) - timedelta(days=90)
def rub(text):
    p = {"text": text or "", "id": "", "url": ""}
    return any(t(p) for _, t in A.RUBRICS)
def report(name, rows):
    rows = [(t.astimezone(K), r) for t, r in rows if r is not None]
    print(f"\n===== {name}: {len(rows)} дописів (без DeepState, Меморіалу, листівок, зведень)")
    buckets = [(6, 9), (9, 11), (11, 13), (13, 15), (15, 17), (17, 19), (19, 21), (21, 24)]
    for a, b in buckets:
        rr = [r for t, r in rows if a <= t.hour < b]
        if rr:
            print(f"  {a:02d}–{b:02d}: дописів {len(rr):3d}, медіана {median(rr):7.0f}, середнє {sum(rr)/len(rr):7.0f}")
    for wd, n in enumerate(["пн", "вт", "ср", "чт", "пт", "сб", "нд"]):
        rr = [r for t, r in rows if t.weekday() == wd]
        if rr:
            print(f"  {n}: {len(rr):3d}, медіана {median(rr):6.0f}")
def pages(url, **kw):
    out = []
    js = A.get(url, **kw)
    while True:
        out += js.get("data", [])
        nxt = (js.get("paging") or {}).get("next")
        if not nxt or len(out) > 600:
            return out
        import requests
        js = requests.get(nxt, timeout=60).json()
tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
pg = A.get(f"{A.G}/{A.PAGE_ID}", fields="access_token,instagram_business_account{id}", access_token=tok)
ptok = pg.get("access_token", tok)
# біла FB
rows = []
for p in pages(f"{A.G}/{A.PAGE_ID}/posts", fields="id,message,created_time", since=int(since.timestamp()), limit=100, access_token=ptok):
    if rub(p.get("message")):
        continue
    r = A._metric(A.get(f"{A.G}/{p['id']}/insights", metric="post_impressions_unique", access_token=ptok))
    rows.append((datetime.fromisoformat(p["created_time"].replace("+0000", "+00:00")), r))
report("Біла FB (охоплення)", rows)
# Instagram
ig = pg["instagram_business_account"]["id"]
rows = []
for m in pages(f"{A.G}/{ig}/media", fields="id,caption,timestamp,media_type,media_product_type", limit=100, access_token=ptok):
    t = datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00"))
    if t < since or rub(m.get("caption")) or m.get("media_product_type") == "STORY":
        continue
    rows.append((t, A._metric(A.get(f"{A.G}/{m['id']}/insights", metric="reach", access_token=ptok))))
report("Instagram (охоплення)", rows)
on = A.get(f"{A.G}/{ig}/insights", metric="online_followers", period="lifetime", access_token=ptok)
# 10.12.2026: сирі відповіді Graph API НЕ друкуємо – у полі paging є ключ доступу, а журнали репозиторію публічні
print("\nIG online_followers: значень", len((on.get("data") or [{}])[0].get("values") or []))
# Threads
ttok = threads_api._token()
me = A.get(f"{threads_api.GRAPH}/me", fields="id", access_token=ttok)
rows = []
for p in pages(f"{threads_api.GRAPH}/{me['id']}/threads", fields="id,text,timestamp", since=int(since.timestamp()), limit=100, access_token=ttok):
    if rub(p.get("text")):
        continue
    ins = A.get(f"{threads_api.GRAPH}/{p['id']}/insights", metric="views", access_token=ttok)
    v = ((ins.get("data") or [{}])[0].get("values") or [{}])[0].get("value")
    rows.append((datetime.fromisoformat(p["timestamp"].replace("+0000", "+00:00")), v))
report("Threads (перегляди)", rows)
