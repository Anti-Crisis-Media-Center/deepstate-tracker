"""16.12.2026: службова – середня місячна аудиторія за 2026 рік по платформах (лише зведені цифри в журнал)."""
import os
from datetime import date, datetime, timedelta, timezone

import requests

import threads_api

G = "https://graph.facebook.com/v24.0"
WHITE = os.getenv("FACEBOOK_PAGE_ID", "111460408546782")
YELLOW = os.getenv("FACEBOOK_YELLOW_PAGE_ID", "414302258746592")
TOK = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
MONTHS = [(date(2026, m, 1), (date(2026, m + 1, 1) if m < 12 else date(2027, 1, 1)) - timedelta(days=1)) for m in range(1, 12)]
MONTHS.append((date(2026, 12, 1), date(2026, 12, 15)))


def ts(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())


def get(url, **p):
    try:
        return requests.get(url, params=p, timeout=60).json()
    except Exception as e:  # noqa: BLE001
        return {"error": {"message": str(e)}}


def err(js):
    return (js.get("error") or {}).get("message", "")[:120]


def page_token(pid):
    pg = get(f"{G}/{pid}", fields="access_token,name,followers_count,instagram_business_account{id,username,followers_count}",
             access_token=TOK)
    return pg


def fb_month(pid, ptok, a, b):
    """(унікальне охоплення за 28 днів на кінець місяця, сума щоденних охоплень)."""
    res = {}
    for metric in ("page_impressions_unique", "page_total_media_view_unique"):
        js = get(f"{G}/{pid}/insights", metric=metric, period="days_28", since=ts(b), until=ts(b + timedelta(days=2)),
                 access_token=ptok)
        vals = [v.get("value") for m in js.get("data", []) for v in m.get("values", []) if isinstance(v.get("value"), (int, float))]
        d = get(f"{G}/{pid}/insights", metric=metric, period="day", since=ts(a), until=ts(b + timedelta(days=1)),
                access_token=ptok)
        dv = [v.get("value") for m in d.get("data", []) for v in m.get("values", []) if isinstance(v.get("value"), (int, float))]
        if vals or dv:
            res = {"metric": metric, "28d": vals[-1] if vals else None, "sum_day": sum(dv) if dv else None,
                   "days": len(dv), "err28": err(js)}
            break
        res = {"metric": metric, "err": err(js) or err(d)}
    return res


def ig_month(ig, ptok, a, b):
    b = min(b, a + timedelta(days=29))   # Instagram: не більше 30 днів за запит
    js = get(f"{G}/{ig}/insights", metric="reach", period="day", metric_type="total_value",
             since=ts(a), until=ts(b + timedelta(days=1)), access_token=ptok)
    for m in js.get("data", []):
        if "total_value" in m:
            return m["total_value"].get("value")
    return f"помилка: {err(js)}"


def extra():
    tg = get(f"https://api.telegram.org/bot{os.getenv('TELEGRAM_BOT_TOKEN','')}/getChatMemberCount",
             chat_id=os.getenv("TELEGRAM_CHAT_ID", "@acmc_ua") or "@acmc_ua").get("result")
    print("Telegram підписники:", tg)
    since = datetime(2026, 1, 1, tzinfo=timezone.utc)
    try:
        import tiktok_api
        st = tiktok_api.stats(since, print) or {}
        by = {}
        for v in st.get("posts", []):
            m = datetime.fromtimestamp(v["created"], timezone.utc).strftime("%m")
            by.setdefault(m, [0, 0])
            by[m][0] += 1
            by[m][1] += int(v.get("reach") or v.get("views") or 0)
        print("TikTok підписники:", st.get("followers"), "| відео 2026 за місяцем публікації (к-сть, перегляди):", dict(sorted(by.items())))
    except Exception as e:  # noqa: BLE001
        print("TikTok:", e)
    try:
        import youtube_api
        for ref in (os.getenv("YOUTUBE_CHANNELS") or "").split(","):
            ch = youtube_api._channel(ref, print)
            if ch:
                print("YouTube", ref, "підписники:", ch["statistics"].get("subscriberCount"),
                      "| усього переглядів каналу:", ch["statistics"].get("viewCount"))
        print("YouTube відео 2026:", [(x.get("name"), x.get("views")) for x in youtube_api.summary(since, print)])
    except Exception as e:  # noqa: BLE001
        print("YouTube:", e)


def main():
    extra()
    if os.getenv("EXTRA_ONLY"):
        return
    if not TOK:
        print("немає FACEBOOK_PAGE_TOKEN")
        return
    w, y = page_token(WHITE), page_token(YELLOW)
    print("Підписники зараз: біла FB", w.get("followers_count"), "| жовта FB", y.get("followers_count"),
          "| IG", (w.get("instagram_business_account") or {}).get("followers_count"),
          "| Threads", threads_api.followers(print))
    ig = (w.get("instagram_business_account") or {}).get("id")
    for a, b in MONTHS:
        line = [f"{a:%m.%Y} ({a:%d}–{b:%d})"]
        for name, pg in (("біла", w), ("жовта", y)):
            r = fb_month(pg.get("id") or (WHITE if name == "біла" else YELLOW), pg.get("access_token", TOK), a, b)
            line.append(f"{name}: {r}")
        if ig:
            line.append(f"IG reach: {ig_month(ig, w.get('access_token', TOK), a, b)}")
        th = threads_api.account_insights(datetime(a.year, a.month, a.day, tzinfo=timezone.utc),
                                          datetime(b.year, b.month, b.day, tzinfo=timezone.utc) + timedelta(days=1), print)
        line.append(f"Threads views: {th.get('views')}")
        print(" | ".join(line))
    # сайт
    try:
        from ga4 import run_report, rows, _token, _bot_filter
        tok = _token()
        for a, b in MONTHS:
            rng = [{"startDate": f"{a}", "endDate": f"{b}"}]
            tot = rows(run_report({"dateRanges": rng, "metrics": [{"name": "totalUsers"}, {"name": "sessions"},
                                                                  {"name": "screenPageViews"}]}, tok))
            bot = rows(run_report({"dateRanges": rng, "metrics": [{"name": "totalUsers"}, {"name": "sessions"}],
                                   "dimensionFilter": _bot_filter()}, tok))
            print(f"Сайт {a:%m.%Y}: всього (users, sessions, views) {tot} | схожі на ботів (users, sessions) {bot}")
    except Exception as e:  # noqa: BLE001
        print("GA4:", e)


main()
