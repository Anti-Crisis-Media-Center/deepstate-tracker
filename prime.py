"""⏰ Коли публікувати (10.12.2026, запит Юлі): праймтайм по соцмережах і на сайті за останні 90 днів
+ «📈 До і після нового розкладу» (старт – PRIME_START, типово 11.12.2026).

Соцмережі: дописи редакції (без DeepState, Меморіалу, листівок і зведень – вони виходять за розкладом),
згруповані за годиною публікації (київський час); у кожному проміжку – медіана охоплення / переглядів.
Проміжок показуємо від MIN_POSTS дописів; години з меншою кількістю – у рядку «Немає даних».
TikTok – відео старші за 3 доби, YouTube – за 7 днів (перегляди ще ростуть).
Сайт – коли читають: «зацікавлені» відвідування за годинами й днями.

До/після: рекомендовані години – два найкращі проміжки за 90 днів ДО старту (заморожені, щоб мірило не
«пливло»). «До» – 4 тижні перед стартом, «після» – від старту. Порівнюємо медіану охоплення, охоплення на
1 000 підписників (з data/followers.csv на дату допису – щоб ріст аудиторії не видавався за ефект часу),
залученість (реакції + коментарі + поширення на 100 охоплених) і частку дописів у рекомендований час.
Контроль: «після» в рекомендований час проти «після» в інший час.
Сирих відповідей API не друкуємо (у paging – ключ доступу, журнали репозиторію публічні).
"""
import csv
import os
from datetime import date, datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

import requests

K = ZoneInfo("Europe/Kyiv")
DAYS = 90
MIN_POSTS = 3
# 10.12.2026 (Таня/Юля): рівні двогодинні проміжки з 6:00 + ніч, щоб ранок 6–8 рахувався окремо
SLOTS = [(0, 6), (6, 8), (8, 10), (10, 12), (12, 14), (14, 16), (16, 18), (18, 20), (20, 22), (22, 24)]
WD = ["пн", "вт", "ср", "чт", "пт", "сб", "нд"]
START = datetime.combine(date.fromisoformat(os.getenv("PRIME_START", "2026-12-11")), datetime.min.time(), K)


def _pages(A, url, **kw):
    out, js = [], A.get(url, **kw)
    while True:
        out += js.get("data", []) if isinstance(js, dict) else []
        nxt = ((js or {}).get("paging") or {}).get("next")
        if not nxt or len(out) > 2000:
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


def _cnt(obj, field):
    return int(((obj.get(field) or {}).get("summary") or {}).get("total_count") or 0)


def _rub(A, text):
    p = {"text": text or "", "id": "", "url": ""}
    return any(t(p) for _, t in A.RUBRICS)


def _slot_stats(rows):
    st = []
    for a, b in SLOTS:
        vv = [r[1] for r in rows if a <= r[0].hour < b]
        if len(vv) >= MIN_POSTS:
            st.append((median(vv), a, b, len(vv)))
    return sorted(st, reverse=True)


def _summary(rows, unit, fmt):
    """rows: [(datetime_kyiv, value, eng)] за останні 90 днів → рядки звіту."""
    if len(rows) < 8:
        return [f"замало дописів за {DAYS} днів ({len(rows)}) – висновків не робимо"]
    stats = _slot_stats(rows)
    if not stats:
        return ["дописи надто розкидані в часі – висновків не робимо"]
    best = stats[0]
    warn = lambda n: " ⚠️ мало дописів – може бути випадковість" if n < 10 else ""  # noqa: E731
    out = [f"• Найкраще: <b>{best[1]:02d}:00–{best[2]:02d}:00</b> – медіана {fmt(best[0])} {unit} ({best[3]} доп.){warn(best[3])}"]
    if len(stats) > 1:
        s = stats[1]
        out.append(f"• Далі: {s[1]:02d}:00–{s[2]:02d}:00 – {fmt(s[0])} {unit} ({s[3]} доп.){warn(s[3])}")
    if len(stats) > 2:
        w = stats[-1]
        out.append(f"• Найслабше: {w[1]:02d}:00–{w[2]:02d}:00 – {fmt(w[0])} {unit} ({w[3]} доп.)")
    # 10.12.2026 (Юля): які години бот не перевіряв і скільки дописів бракує – щоб свідомо пробувати їх
    # (приблизно кожен п'ятий допис), інакше неперевірені години так і лишаться невідомими
    todo = []
    for a, b in SLOTS:
        n = sum(1 for r in rows if a <= r[0].hour < b)
        if n < MIN_POSTS:
            todo.append(f"{a:02d}:00–{b:02d}:00 ({n} з {MIN_POSTS})")
    if todo:
        out.append("• Що перевірити (дописів поки замало, ці години не порівнювались): " + ", ".join(todo))
    # усі перевірені проміжки по порядку – щоб видно було й ранок, і обід, а не лише краще/гірше
    allst = sorted(stats, key=lambda x: x[1])
    if len(allst) > 3:
        out.append("• Усі проміжки: " + " · ".join(f"{a:02d}–{b:02d} – {fmt(m)} ({n})" for m, a, b, n in allst))
    days = []
    for i, n in enumerate(WD):
        vv = [r[1] for r in rows if r[0].weekday() == i]
        if len(vv) >= MIN_POSTS:
            days.append((median(vv), n))
    if len(days) >= 3:
        days.sort(reverse=True)
        out.append("• Кращі дні: " + ", ".join(n for _, n in days[:2]) + "; слабші: " + ", ".join(n for _, n in days[-2:]))
    return out


# ---------- збір: (час за Києвом, охоплення/перегляди, взаємодії) ----------
def _fb(A, page_id, ptok, since):
    rows = []
    for p in _pages(A, f"{A.G}/{page_id}/posts", access_token=ptok, limit=100, since=int(since.timestamp()),
                    fields="id,message,created_time,shares,reactions.summary(true).limit(0),"
                           "comments.summary(true).limit(0),insights.metric(post_total_media_view_unique)"):
        if _rub(A, p.get("message")):
            continue
        r = _ins(p, "post_total_media_view_unique")
        if r is None:
            continue
        t = datetime.fromisoformat(p["created_time"].replace("+0000", "+00:00")).astimezone(K)
        e = _cnt(p, "reactions") + _cnt(p, "comments") + int((p.get("shares") or {}).get("count") or 0)
        rows.append((t, r, e))
    return rows


def collect(A, since, log=print) -> list[tuple[str, str, str, list]]:
    """[(ключ для followers.csv, назва, одиниця, рядки)]"""
    out = []
    tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    ig = None
    if tok:
        for pid, key, name in ((A.YELLOW_PAGE_ID, "fb_yellow", "🟡 Жовта FB"), (A.PAGE_ID, "fb_white", "⚪ Біла FB")):
            try:
                pg = A.get(f"{A.G}/{pid}", fields="access_token,instagram_business_account{id}", access_token=tok)
                ptok = pg.get("access_token", tok)
                if pid == A.PAGE_ID:
                    ig = ((pg.get("instagram_business_account") or {}).get("id"), ptok)
                out.append((key, name, "охопл.", _fb(A, pid, ptok, since)))
            except Exception as e:  # noqa: BLE001
                log(f"Праймтайм {name}: помилка {type(e).__name__}")
    if ig and ig[0]:
        try:
            rows = []
            for m in _pages(A, f"{A.G}/{ig[0]}/media", access_token=ig[1], limit=100,
                            fields="id,caption,timestamp,media_product_type,like_count,comments_count,"
                                   "insights.metric(reach)"):
                t = datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00"))
                if t < since:
                    break
                if m.get("media_product_type") == "STORY" or _rub(A, m.get("caption")):
                    continue
                r = _ins(m, "reach")
                if r is not None:
                    rows.append((t.astimezone(K), r, (m.get("like_count") or 0) + (m.get("comments_count") or 0)))
            out.append(("instagram", "📸 Instagram", "охопл.", rows))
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
                ins = A.get(f"{threads_api.GRAPH}/{p['id']}/insights", metric="views,likes,replies,reposts",
                            access_token=ttok)
                v = {m["name"]: (m.get("values") or [{}])[0].get("value", 0) for m in ins.get("data", [])}
                if v.get("views") is None:
                    continue
                rows.append((datetime.fromisoformat(p["timestamp"].replace("+0000", "+00:00")).astimezone(K),
                             v["views"], (v.get("likes") or 0) + (v.get("replies") or 0) + (v.get("reposts") or 0)))
            out.append(("threads", "🧵 Threads", "перегл.", rows))
    except Exception as e:  # noqa: BLE001
        log(f"Праймтайм Threads: помилка {type(e).__name__}")
    try:   # TikTok: відео молодші за 3 доби не беремо – ще набирають
        import tiktok_api
        d = tiktok_api.stats(since, log)
        if d:
            young = datetime.now(timezone.utc) - timedelta(days=3)
            rows = [(datetime.fromtimestamp(p["created"], timezone.utc).astimezone(K), p.get("reach") or 0, p.get("eng") or 0)
                    for p in d["posts"] if p.get("created") and not _rub(A, p.get("text"))
                    and datetime.fromtimestamp(p["created"], timezone.utc) < young]
            out.append(("tiktok", "🎵 TikTok", "перегл.", rows))
    except Exception as e:  # noqa: BLE001
        log(f"Праймтайм TikTok: помилка {type(e).__name__}")
    if os.getenv("YOUTUBE_API_KEY", "").strip():   # YouTube: відео молодші за 7 днів не беремо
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
                        s = v.get("statistics", {})
                        rows.append((t.astimezone(K), Y._views(v), int(s.get("likeCount") or 0) + int(s.get("commentCount") or 0)))
                out.append((f"youtube:{ch['id']}", f"▶️ YouTube «{ch['snippet']['title']}»", "перегл.", rows))
        except Exception as e:  # noqa: BLE001
            log(f"Праймтайм YouTube: помилка {type(e).__name__}")
    return out


# ---------- до / після ----------
def _followers(key):
    try:
        rows = [(r[0], int(r[2])) for r in list(csv.reader(open("data/followers.csv")))[1:]
                if len(r) > 2 and r[1] == key and r[2].lstrip("-").isdigit()]
    except OSError:
        return lambda d: None
    rows.sort()

    def at(d: str):
        before = [c for x, c in rows if x <= d]
        return before[-1] if before else (rows[0][1] if rows else None)
    return at


def _stat(rows, fol, fmt):
    if not rows:
        return "немає дописів"
    m = median(r[1] for r in rows)
    reach = sum(r[1] for r in rows)
    eng = sum(r[2] for r in rows) / reach * 100 if reach else 0
    per = [r[1] / f * 1000 for r in rows if (f := fol(r[0].strftime("%Y-%m-%d")))]
    s = f"медіана {fmt(m)}"
    if per:
        s += f", на 1 000 підписн. {fmt(round(median(per)))}"
    return s + ", залуч. " + f"{eng:.1f}".replace(".", ",") + f"% · {len(rows)} доп."


def before_after(data, fmt) -> list[str]:
    now = datetime.now(K)
    d0 = START.strftime("%d.%m")
    if now < START + timedelta(days=7):
        return [f"Старт нового розкладу – {d0}. Порівняння з'явиться з {START + timedelta(days=7):%d.%m} "
                "(потрібен хоча б тиждень дописів), надійне – після 4 тижнів."]
    out = []
    for key, name, unit, rows in data:
        base = [r for r in rows if START - timedelta(days=DAYS) <= r[0] < START]
        allb = _slot_stats(base)   # рекомендуємо проміжки, де ≥10 дописів, якщо такі є – щоб не будувати розклад на випадковості
        st = ([x for x in allb if x[3] >= 10] or allb)[:2]
        if len(st) < 1:
            continue
        rec = [(a, b) for _, a, b, _ in st]
        in_rec = lambda r: any(a <= r[0].hour < b for a, b in rec)  # noqa: E731
        before = [r for r in base if r[0] >= START - timedelta(days=28)]
        after = [r for r in rows if r[0] >= START]
        fol = _followers(key)
        hrs = ", ".join(f"{a:02d}–{b:02d}" for a, b in rec)
        out += ["", f"<b>{name}</b> (рекомендовано: {hrs}):",
                f"• До (4 тижні): {_stat(before, fol, fmt)}",
                f"• Після: {_stat(after, fol, fmt)}"]
        if after:
            k = sum(1 for r in after if in_rec(r))
            out.append(f"• У рекомендований час: {k} з {len(after)} ({round(k / len(after) * 100)}%)")
            a1, a2 = [r for r in after if in_rec(r)], [r for r in after if not in_rec(r)]
            if len(a1) >= MIN_POSTS and len(a2) >= MIN_POSTS:
                out.append(f"• Після, у рекоменд. час – медіана {fmt(median(r[1] for r in a1))}; "
                           f"в інший час – {fmt(median(r[1] for r in a2))} (контроль)")
    return out[1:] if out and out[0] == "" else out


def lines(A, fmt, log=print) -> list[str]:
    now = datetime.now(timezone.utc)
    since90 = now - timedelta(days=DAYS)
    since = min(since90, START.astimezone(timezone.utc) - timedelta(days=DAYS))
    data = collect(A, since, log)
    blocks: list[tuple[str, list[str]]] = []
    for key, name, unit, rows in data:
        blocks.append((name, _summary([r for r in rows if r[0] >= since90], unit, fmt)))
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
            share = ev / tot   # 11.12.2026 (Юля): «21% зацікавлених» – незрозуміло; рівномірно було б 25%
            out.append("• Увечері (18–24) читають " + ("більше, ніж удень" if share > 0.3 else
                                                         "приблизно як удень" if share >= 0.23 else "менше, ніж удень"))
            d = sorted(((int(a), int(b)) for a, b in dws), key=lambda x: -x[1])
            gdw = ["нд", "пн", "вт", "ср", "чт", "пт", "сб"]   # GA4: 0 = неділя
            if len(d) >= 3:
                out.append("• Кращі дні: " + ", ".join(gdw[a] for a, _ in d[:2]) + "; слабші: "
                           + ", ".join(gdw[a] for a, _ in d[-2:]))
            blocks.append(("🌐 Сайт – коли читають", out))
        except Exception as e:  # noqa: BLE001
            log(f"Праймтайм сайт: помилка {type(e).__name__}")
    blocks.append((f"📈 До і після нового розкладу (з {START:%d.%m})", before_after(data, fmt)))
    res: list[str] = []
    for i, (name, ls) in enumerate(blocks, 1):
        res += ["", f"<b>{i}. {name}:</b>"] + ls
    while res and res[0] == "":
        res.pop(0)
    return res


if __name__ == "__main__":
    import sys
    import analytics as A
    if len(sys.argv) > 1:   # перевірка до/після на минулій даті: python prime.py 2026-11-15
        START = datetime.combine(date.fromisoformat(sys.argv[1]), datetime.min.time(), K)
    print("\n".join(lines(A, A.fmt)))
