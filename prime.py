"""⏰ Коли публікувати (10.12.2026, запит Юлі): праймтайм по соцмережах і на сайті за останні 90 днів.

Соцмережі: дописи редакції (без DeepState, Меморіалу, листівок і зведень – вони виходять за розкладом),
згруповані за годиною публікації (київський час); у кожному проміжку – медіана охоплення / переглядів.
Проміжок показуємо від MIN_POSTS дописів. Сайт – коли читають: «зацікавлені» відвідування за годинами й днями.
Важливо: це кореляція – у різний час виходять різні теми, тож час – підказка, а не закон.
Сирих відповідей API не друкуємо (у paging – ключ доступу, журнали репозиторію публічні).
"""
import os
from datetime import datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

import requests

K = ZoneInfo("Europe/Kyiv")
DAYS = 90
MIN_POSTS = 3
SLOTS = [(6, 9), (9, 11), (11, 13), (13, 15), (15, 17), (17, 19), (19, 21), (21, 24)]
WD = ["пн", "вт", "ср", "чт", "пт", "сб", "нд"]


def _pages(A, url, **kw):
    out, js = [], A.get(url, **kw)
    while True:
        out += js.get("data", []) if isinstance(js, dict) else []
        nxt = ((js or {}).get("paging") or {}).get("next")
        if not nxt or len(out) > 1500:
            return out
        try:
            js = requests.get(nxt, timeout=60).json()
        except Exception:  # noqa: BLE001
            return out


def _ins(obj, name):
    for m in ((obj.get("insights") or {}).get("data") or []):
        if m.get("name") == name:
            v = (m.get("values") or [{}])[0].get("value")
            return v if isinstance(v, (int, float)) else None
    return None


def _rub(A, text):
    p = {"text": text or "", "id": "", "url": ""}
    return any(t(p) for _, t in A.RUBRICS)


def _summary(rows, unit, fmt):
    """rows: [(datetime_kyiv, value)] → рядки звіту."""
    rows = [(t, v) for t, v in rows if v is not None]
    if len(rows) < 8:
        return [f"замало дописів за {DAYS} днів ({len(rows)}) – висновків не робимо"]
    stats = []
    for a, b in SLOTS:
        vv = [v for t, v in rows if a <= t.hour < b]
        if len(vv) >= MIN_POSTS:
            stats.append((median(vv), a, b, len(vv)))
    if not stats:
        return ["дописи надто розкидані в часі – висновків не робимо"]
    stats.sort(reverse=True)
    best = stats[0]
    out = [f"• Найкраще: <b>{best[1]:02d}:00–{best[2]:02d}:00</b> – медіана {fmt(best[0])} {unit} ({best[3]} доп.)"]
    if len(stats) > 1:
        s = stats[1]
        out.append(f"• Далі: {s[1]:02d}:00–{s[2]:02d}:00 – {fmt(s[0])} {unit} ({s[3]} доп.)")
    if len(stats) > 2:
        w = stats[-1]
        out.append(f"• Найслабше: {w[1]:02d}:00–{w[2]:02d}:00 – {fmt(w[0])} {unit} ({w[3]} доп.)")
    # 10.12.2026 (Юля): видно, які години бот не перевіряв – щоб «найкраще» не читали як «найкраще з усіх»
    gaps, cur = [], None
    for a, b in SLOTS:
        if sum(1 for t, _ in rows if a <= t.hour < b) < MIN_POSTS:
            cur = [cur[0], b] if cur else [a, b]
        else:
            if cur:
                gaps.append(cur)
            cur = None
    if cur:
        gaps.append(cur)
    if gaps:
        out.append("• Немає даних (менше 3 доп.): " + ", ".join(f"{a:02d}:00–{b:02d}:00" for a, b in gaps)
                   + " – ці години не порівнювались")
    days = []
    for i, n in enumerate(WD):
        vv = [v for t, v in rows if t.weekday() == i]
        if len(vv) >= MIN_POSTS:
            days.append((median(vv), n))
    if len(days) >= 3:
        days.sort(reverse=True)
        out.append("• Кращі дні: " + ", ".join(n for _, n in days[:2]) + "; слабші: " + ", ".join(n for _, n in days[-2:]))
    return out


def _fb(A, page_id, ptok, since):
    rows = []
    for p in _pages(A, f"{A.G}/{page_id}/posts", access_token=ptok, limit=100, since=int(since.timestamp()),
                    fields="id,message,created_time,insights.metric(post_total_media_view_unique)"):
        if _rub(A, p.get("message")):
            continue
        t = datetime.fromisoformat(p["created_time"].replace("+0000", "+00:00")).astimezone(K)
        rows.append((t, _ins(p, "post_total_media_view_unique")))
    return rows


def lines(A, fmt, log=print) -> list[str]:
    since = datetime.now(timezone.utc) - timedelta(days=DAYS)
    blocks: list[tuple[str, list[str]]] = []
    tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    ig = None
    if tok:
        for pid, name in ((A.YELLOW_PAGE_ID, "🟡 Жовта FB"), (A.PAGE_ID, "⚪ Біла FB")):
            try:
                pg = A.get(f"{A.G}/{pid}", fields="access_token,instagram_business_account{id}", access_token=tok)
                ptok = pg.get("access_token", tok)
                if pid == A.PAGE_ID:
                    ig = ((pg.get("instagram_business_account") or {}).get("id"), ptok)
                blocks.append((name, _summary(_fb(A, pid, ptok, since), "охопл.", fmt)))
            except Exception as e:  # noqa: BLE001
                log(f"Праймтайм {name}: помилка {type(e).__name__}")
    if ig and ig[0]:
        try:
            rows = []
            for m in _pages(A, f"{A.G}/{ig[0]}/media", access_token=ig[1], limit=100,
                            fields="id,caption,timestamp,media_product_type,insights.metric(reach)"):
                t = datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00"))
                if t < since:
                    break
                if m.get("media_product_type") == "STORY" or _rub(A, m.get("caption")):
                    continue
                rows.append((t.astimezone(K), _ins(m, "reach")))
            blocks.append(("📸 Instagram", _summary(rows, "охопл.", fmt)))
        except Exception as e:  # noqa: BLE001
            log(f"Праймтайм Instagram: помилка {type(e).__name__}")
    try:
        import threads_api
        ttok = threads_api._token()
        if ttok:
            me = A.get(f"{threads_api.GRAPH}/me", fields="id", access_token=ttok)
            rows = []
            for p in _pages(A, f"{threads_api.GRAPH}/{me['id']}/threads", access_token=ttok, limit=100,
                            since=int(since.timestamp()), fields="id,text,timestamp"):
                if _rub(A, p.get("text")):
                    continue
                ins = A.get(f"{threads_api.GRAPH}/{p['id']}/insights", metric="views", access_token=ttok)
                v = ((ins.get("data") or [{}])[0].get("values") or [{}])[0].get("value")
                rows.append((datetime.fromisoformat(p["timestamp"].replace("+0000", "+00:00")).astimezone(K), v))
            blocks.append(("🧵 Threads", _summary(rows, "перегл.", fmt)))
    except Exception as e:  # noqa: BLE001
        log(f"Праймтайм Threads: помилка {type(e).__name__}")
    # TikTok (10.12.2026): перегляди відео за часом публікації; відео молодші за 3 доби не беремо – ще набирають
    try:
        import tiktok_api
        d = tiktok_api.stats(since, log)
        if d:
            young = datetime.now(timezone.utc) - timedelta(days=3)
            rows = [(datetime.fromtimestamp(p["created"], timezone.utc).astimezone(K), p.get("reach"))
                    for p in d["posts"] if p.get("created") and not _rub(A, p.get("text"))
                    and datetime.fromtimestamp(p["created"], timezone.utc) < young]
            blocks.append(("🎵 TikTok", _summary(rows, "перегл.", fmt)))
    except Exception as e:  # noqa: BLE001
        log(f"Праймтайм TikTok: помилка {type(e).__name__}")
    # YouTube (10.12.2026): кожен канал окремо; відео молодші за 7 днів не беремо – перегляди ще ростуть
    if os.getenv("YOUTUBE_API_KEY", "").strip():
        try:
            import youtube_api as Y
            young = datetime.now(timezone.utc) - timedelta(days=7)
            for ref in [r.strip() for r in os.getenv("YOUTUBE_CHANNELS", "").split(",") if r.strip()]:
                ch = Y._channel(ref, log)
                up = ((ch or {}).get("contentDetails") or {}).get("relatedPlaylists", {}).get("uploads")
                if not up:
                    continue
                rows = []
                for v in Y._videos(Y._playlist_ids(up)):
                    t = datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))
                    if since <= t < young and not _rub(A, v["snippet"].get("title")):
                        rows.append((t.astimezone(K), Y._views(v)))
                blocks.append((f"▶️ YouTube «{ch['snippet']['title']}»", _summary(rows, "перегл.", fmt)))
        except Exception as e:  # noqa: BLE001
            log(f"Праймтайм YouTube: помилка {type(e).__name__}")
    if os.getenv("GOOGLE_SA_JSON", "").strip():
        try:
            import ga4
            gt = ga4._token()
            rng = [{"startDate": f"{DAYS}daysAgo", "endDate": "yesterday"}]
            hrs = ga4.rows(ga4.run_report({"dateRanges": rng, "dimensions": [{"name": "hour"}],
                                           "metrics": [{"name": "engagedSessions"}], "limit": 24}, gt))
            dws = ga4.rows(ga4.run_report({"dateRanges": rng, "dimensions": [{"name": "dayOfWeek"}],
                                           "metrics": [{"name": "engagedSessions"}], "limit": 7}, gt))
            h = sorted(((int(a), int(b)) for a, b in hrs), key=lambda x: -x[1])
            tot = sum(b for _, b in h) or 1
            out = ["• Найбільше читають о " + ", ".join(f"<b>{a}:00</b>" for a, _ in sorted(h[:3])),
                   "• Найменше – о " + ", ".join(f"{a}:00" for a, _ in sorted(h[-3:]))]
            ev = sum(b for a, b in h if 18 <= a <= 23)
            out.append(f"• Увечері (18–24) – {round(ev / tot * 100)}% зацікавлених відвідувань")
            d = sorted(((int(a), int(b)) for a, b in dws), key=lambda x: -x[1])
            gdw = ["нд", "пн", "вт", "ср", "чт", "пт", "сб"]   # GA4: 0 = неділя
            if len(d) >= 3:
                out.append("• Кращі дні: " + ", ".join(gdw[a] for a, _ in d[:2]) + "; слабші: "
                           + ", ".join(gdw[a] for a, _ in d[-2:]))
            blocks.append(("🌐 Сайт – коли читають", out))
        except Exception as e:  # noqa: BLE001
            log(f"Праймтайм сайт: помилка {type(e).__name__}")
    res: list[str] = []
    for i, (name, ls) in enumerate(blocks, 1):
        res += ["", f"<b>{i}. {name}:</b>"] + ls
    while res and res[0] == "":
        res.pop(0)
    return res


if __name__ == "__main__":
    import analytics as A
    print("\n".join(lines(A, A.fmt)))
