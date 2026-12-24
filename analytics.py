"""Щотижнева аналітика соцмереж АКМЦ у Telegram-чат редакції.

Платформи: біла сторінка Facebook, Instagram acmc.ua, Threads acmc.ua, Telegram-канал, TikTok, YouTube (АКМЦ і «Перевірено на Сході»).
Рахує всі дописи (не лише DeepState), топ-3 по кожній платформі, окремо — середнє по DeepState.

Секрети: FACEBOOK_PAGE_TOKEN, THREADS_TOKEN, TELEGRAM_BOT_TOKEN (для підписників каналу),
ANALYTICS_BOT_TOKEN + ANALYTICS_CHAT_ID (куди надсилати; якщо їх немає — бот DeepState у службовий чат).
"""
from __future__ import annotations

import html
import os
import re
import sys
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, timezone

import requests

import threads_api
import tiktok_api
import youtube_api
import ga4

G = "https://graph.facebook.com/v24.0"
PAGE_ID = os.getenv("FACEBOOK_PAGE_ID", "111460408546782")
# жовта сторінка «Антикризовий медіа-центр» (36 тис.): бот бачить її з 12.11.2026 — Тетяна призначила її
# основному портфоліо («Призначити партнерів», дозвіл «Статистика») і системному користувачу
YELLOW_PAGE_ID = os.getenv("FACEBOOK_YELLOW_PAGE_ID", "414302258746592")
# 14.12.2026 (Юля): крім «останні N днів» – конкретні дати: ANALYTICS_DAYS = «d20261203-20261212»
# (один день – обидві дати однакові). Тоді NOW – кінець останнього дня (00:00 наступного за Києвом).
_RAW_DAYS = os.getenv("ANALYTICS_DAYS", "7").strip()
_RM = re.match(r"d(\d{8})-(\d{8})$", _RAW_DAYS)
RANGE = None
if _RM:
    _kv = ZoneInfo("Europe/Kyiv")
    _f, _t = (datetime.strptime(x, "%Y%m%d").date() for x in _RM.groups())
    _f, _t = min(_f, _t), max(_f, _t)
    RANGE = (_f, _t)
    DAYS = (_t - _f).days + 1
    NOW = datetime.combine(_t + timedelta(days=1), datetime.min.time(), _kv).astimezone(timezone.utc)
    SINCE = datetime.combine(_f, datetime.min.time(), _kv).astimezone(timezone.utc)
    import gsc as _gsc
    ga4.END_DATE = _gsc.END_DATE = _t
    tiktok_api.UNTIL = youtube_api.UNTIL = NOW
else:
    DAYS = int(_RAW_DAYS or "7")
    NOW = datetime.now(timezone.utc)
    SINCE = NOW - timedelta(days=DAYS)


def range_label() -> str:
    """«03.12» або «03.12–12.12» (рік – лише якщо не поточний)."""
    f, t = RANGE
    yr = "" if t.year == datetime.now(ZoneInfo("Europe/Kyiv")).year else f".{t.year}"
    return f"{t:%d.%m}{yr}" if f == t else f"{f:%d.%m}–{t:%d.%m}{yr}"


if RANGE:
    youtube_api.RANGE_LABEL = range_label()


def fol_line(key, current) -> str:
    """14.12.2026 (Юля): у звіті за дати – підписники на кінець періоду, а не сьогодні."""
    import followers
    was = followers.at(key, NOW) if key else None
    if was is None:
        return (f"зараз: <b>{fmt(current)}</b> (за ці дні бот ще не записував підписників – записи з 13.11.2026)")
    return f"на {RANGE[1]:%d.%m}: <b>{fmt(was)}</b>" + followers.delta(key, current, SINCE, NOW)
PREV = SINCE - timedelta(days=DAYS)
# Facebook і Instagram рахують охоплення цілими днями й дораховують із запізненням, тож остання доба завжди
# неповна. Для їхнього охоплення беремо лише ЗАКРИТІ дні: DAYS днів до вчора включно проти DAYS днів перед
# ними (рішення Юлі 13.11.2026; до того звіт за добу показував «−85%» через неповну сьогоднішню добу).
_YDAY = (NOW.astimezone(ZoneInfo("Europe/Kyiv")) - timedelta(days=1)).date()
CLOSED = [_YDAY - timedelta(days=i) for i in range(DAYS)]               # закриті дні звіту
CLOSED_PREV = [_YDAY - timedelta(days=DAYS + i) for i in range(DAYS)]   # стільки ж днів перед ними
# Дописи Facebook/Instagram у звіті «Доба» – за той самий вчорашній повний день, що й охоплення сторінки
# (рішення Юлі 30.11.2026): інакше звіт, замовлений о 9:05, показував сьогоднішній DeepState 8:00 з годиною
# охоплення, а вчорашній – з повною добою – губився. Threads і Telegram – як було, останні 24 год.
if DAYS == 1:
    _k = ZoneInfo("Europe/Kyiv")
    FBIG_SINCE = datetime.combine(_YDAY, datetime.min.time(), _k).astimezone(timezone.utc)
    FBIG_UNTIL = datetime.combine(_YDAY + timedelta(days=1), datetime.min.time(), _k).astimezone(timezone.utc)
else:
    FBIG_SINCE, FBIG_UNTIL = SINCE, NOW


def closed_label() -> str:
    # 28.11.2026: «за вчора (27.11)» – щоб не плутати охоплення сторінки (вчорашній повний день)
    # з дописами нижче (останні 24 год)
    a, b = min(CLOSED), max(CLOSED)
    if RANGE:
        return f"за {range_label()}"
    return f"за вчора ({b:%d.%m})" if a == b else f"за {a:%d.%m}–{b:%d.%m}"


def log(m):
    print(m, flush=True)


def get(url, **params):
    try:
        return requests.get(url, params=params, timeout=40).json()
    except Exception as e:  # noqa: BLE001
        return {"error": {"message": str(e)}}


def fmt(n) -> str:
    return f"{int(n):,}".replace(",", " ") if n is not None else "—"


# 28.11.2026 (рішення Юлі): у звітах коротших за тиждень охоплення порівнюємо не з учорашнім днем (стрибає на
# ±60% без причини), а з медіаною за попередні 7 днів (з 29.11; до того – середнє, яке роздували вірусні дні). Для малих чисел – різниця в штуках, а не у відсотках
# (біла сторінка показувала «+1359%» з бази ~260).
BASE7 = DAYS < 7
SMALL_BASE = 300


def _median(vals: list) -> float:
    v = sorted(vals)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def delta(cur, prev, base7: bool = False) -> str:
    if cur is None or not prev:
        return ""
    diff = cur - prev
    if prev < SMALL_BASE:
        ch = f"{'+' if diff >= 0 else '−'}{fmt(abs(diff))}"
    else:
        pct = round(diff / prev * 100)
        ch = f"{'+' if pct >= 0 else ''}{pct}%"
    return f" (медіана за 7 дн.: {fmt(prev)}, {ch})" if base7 else f" ({ch})"


def short(text: str, n: int = 60) -> str:
    t = " ".join((text or "").split())
    return html.escape(t[:n] + ("…" if len(t) > n else "")) or "(без тексту)"


def post_name(p: dict, n: int = 60) -> str:
    """Назва допису у звіті. 8.12.2026 (Юля): допис без підпису видно одразу – сигнал його відредагувати."""
    video = p.get("reel") or p.get("kind") == "video"
    if not " ".join((p.get("text") or "").split()):
        return "🎬 відео без підпису" if video else "🖼 допис без підпису"
    return ("🎬 Reels: " if p.get("reel") else "") + short(p.get("text"), n)


def is_deepstate(text: str) -> bool:
    # 25.11.2026: дописи DeepState починаються не лише з «DeepState: …», а й з «Тиждень на мапі DeepState»,
    # з хвилі 2 – «Донеччина на мапі DeepState»; раніше такі рахувалися як «інші дописи»
    first = (text or "").lstrip().split("\n", 1)[0]
    return first.startswith("DeepState") or "на мапі DeepState" in first


def is_memorial(text: str) -> bool:
    # «Хвилина мовчання» (memorial-bot): допис починається з «🕯 Щодня о 9:00 Україна хвилиною мовчання…»
    first = (text or "").lstrip().split("\n", 1)[0]
    return first.startswith("🕯") or "хвилиною мовчання вшановує" in first


def _kartky_keys() -> set[str]:
    """Посилання на опубліковані листівки (data/kartky_state.json → done) — ключі для впізнавання дописів:
    id допису FB («сторінка_допис»), код допису Instagram/Threads. Текст листівок спільного початку не має."""
    import json
    import re
    keys: set[str] = set()
    try:
        done = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "kartky_state.json"))
                         ).get("done", {})
    except Exception as e:  # noqa: BLE001
        log(f"Листівки: не вдалося прочитати стан ({e})")
        return keys
    for nets in done.values():
        for url in (nets or {}).values() if isinstance(nets, dict) else []:
            m = re.search(r"facebook\.com/(\d+_\d+)", str(url)) or re.search(r"/(?:p|reel|post)/([\w-]+)", str(url))
            if m:
                keys.add(m.group(1))
    return keys


_KARTKY = None


def is_kartka(p: dict) -> bool:
    global _KARTKY
    if _KARTKY is None:
        _KARTKY = _kartky_keys()
    if p.get("id") and p["id"] in _KARTKY:
        return True
    import re
    m = re.search(r"/(?:p|reel|post)/([\w-]+)", p.get("url") or "")
    return bool(m and m.group(1) in _KARTKY)


# рубрики, які звіт показує окремими рядками (28.11.2026: раніше – лише DeepState, а меморіал і листівки
# губилися, якщо не потрапляли в топ-3)
def is_zvedennia(text: str) -> bool:
    # 30.11.2026: щоденне зведення поліції (тест Б на жовтій) – допис починається з «🚨». За словом «обстріл»
    # не розпізнаємо: так пишуть і звичайні новини про обстріли (напр. коротке зведення СБУ 30.11).
    return (text or "").lstrip().startswith("🚨")


RUBRICS = [("🗺 DeepState", lambda p: is_deepstate(p["text"])),
           ("🕯 Меморіал", lambda p: is_memorial(p["text"])),
           ("🗓 Листівки", is_kartka),
           ("🚨 Зведення поліції (тест Б)", lambda p: is_zvedennia(p["text"]))]


def _metric(js) -> int | None:
    for m in js.get("data", []):
        if "total_value" in m:
            return int(m["total_value"].get("value") or 0)
        vals = m.get("values") or []
        if vals:
            return int(sum((v.get("value") or 0) for v in vals if isinstance(v.get("value"), (int, float))))
    return None


def _closed_reach(url: str, metric: str, tok: str) -> tuple[int | None, int | None]:
    """Охоплення за закриті дні звіту й за стільки ж днів перед ними. Facebook/Instagram віддають значення
    по днях з end_time — це кінець дня за тихоокеанським часом, тож день значення = end_time мінус доба."""
    first = min(min(CLOSED_PREV), min(CLOSED) - timedelta(days=7))
    start = datetime.combine(first - timedelta(days=2), datetime.min.time(), timezone.utc)
    # 14.12.2026: для минулих дат – з запасом 2 доби (Instagram ставить end_time наступного дня за тихоокеанським часом)
    until = min(NOW + timedelta(days=2), datetime.now(timezone.utc)) if RANGE else NOW
    # 14.12.2026: Instagram віддає щонайбільше 30 днів за запит – беремо шматками (раніше у звіті за 30 днів
    # охоплення Instagram просто не було)
    data, a = [], start
    while a < until:
        b = min(a + timedelta(days=29), until)
        data += get(url, metric=metric, period="day", since=int(a.timestamp()), until=int(b.timestamp()),
                    access_token=tok).get("data", [])
        a = b
    js = {"data": data}
    days: dict = {}
    for m in js.get("data", []):
        for v in m.get("values") or []:
            if isinstance(v.get("value"), (int, float)) and v.get("end_time"):
                d = (datetime.fromisoformat(v["end_time"].replace("+0000", "+00:00")) - timedelta(days=1)).date()
                days[d] = int(v["value"])
    if not days:
        return None, None
    cur = sum(days.get(d, 0) for d in CLOSED) if any(d in days for d in CLOSED) else None
    if BASE7:   # медіана 7 днів перед звітом × кількість днів звіту
        base = [days[d] for d in (min(CLOSED) - timedelta(days=i) for i in range(1, 8)) if d in days]
        prev = round(_median(base) * DAYS) if base else None
    else:
        prev = sum(days.get(d, 0) for d in CLOSED_PREV) if any(d in days for d in CLOSED_PREV) else None
    return cur, prev


# ============================ FACEBOOK ============================
# Формат допису (28.11.2026, для тесту форматів на жовтій сторінці з 30.11): як допис веде на сайт.
FORMATS = [("none", "без посилання"), ("comment", "посилання в коментарі одразу"),
           ("comment_late", "посилання в коментарі пізніше"), ("text", "посилання в тексті"),
           ("preview", "лінк-превʼю"), ("video", "відео")]
FORMAT_LABEL = dict(FORMATS)
LATE_MIN = 15   # коментар із посиланням пізніше ніж за 15 хв після допису – «пізніше»


def _fb_format(p: dict, page_id: str, ptok: str) -> tuple[str, int | None]:
    """(формат, через скільки хвилин з'явився коментар із посиланням). Будь-яка помилка – «без посилання»."""
    import re
    url_re = re.compile(r"https?://\S+|\bacmc\.(?:ua|com\.ua)\b", re.I)
    att = ((p.get("attachments") or {}).get("data") or [{}])[0]
    if att.get("type") == "share":
        return "preview", None
    if str(att.get("type", "")).startswith("video") or p.get("status_type") == "added_video":
        return "video", None
    if url_re.search(p.get("message") or ""):
        return "text", None
    cm = get(f"{G}/{p['id']}/comments", fields="from{id},message,created_time", filter="toplevel",
             order="chronological", limit=25, access_token=ptok)
    for c in cm.get("data", []):
        if (c.get("from") or {}).get("id") == page_id and url_re.search(c.get("message") or ""):
            try:
                t0 = datetime.fromisoformat(p["created_time"].replace("+0000", "+00:00"))
                t1 = datetime.fromisoformat(c["created_time"].replace("+0000", "+00:00"))
                mins = max(0, round((t1 - t0).total_seconds() / 60))
            except Exception:  # noqa: BLE001
                mins = 0
            return ("comment_late" if mins > LATE_MIN else "comment"), mins
    return "none", None


def _link_clicks(post_id: str, ptok: str) -> int | None:
    """Натискання на посилання в самому дописі (превʼю, посилання в тексті). Кліки по посиланню в коментарі
    Meta сюди не рахує – їх покажуть лише UTM-мітки в статистиці сайту."""
    js = get(f"{G}/{post_id}/insights", metric="post_clicks_by_type", access_token=ptok)
    for m in js.get("data", []):
        val = (m.get("total_value") or {}).get("value")
        if val is None:
            vals = m.get("values") or []
            val = vals[0].get("value") if vals else None
        if isinstance(val, dict):
            return int(val.get("link clicks", 0) or 0)
    return None

def facebook(PAGE_ID: str = PAGE_ID):
    tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    if not tok:
        return None
    pg = get(f"{G}/{PAGE_ID}", fields="access_token,name,followers_count", access_token=tok)
    if "error" in pg:
        log(f"FB: {pg['error'].get('message')}")
        return None
    ptok = pg.get("access_token", tok)
    out = {"name": pg.get("name"), "followers": pg.get("followers_count"), "posts": [], "posts_day": DAYS == 1}
    # охоплення сторінки: пробуємо актуальні назви показників по черзі
    for metric in ("page_impressions_unique", "page_total_media_view_unique", "page_views_total"):
        cur, prev = _closed_reach(f"{G}/{PAGE_ID}/insights", metric, ptok)
        if cur is not None:
            out.update(reach=cur, reach_prev=prev, reach_metric=metric, reach_label=closed_label())
            break
    # підписки й відписки за закриті дні (28.11.2026): звідки приріст – видно поруч із дописами, що його дали
    out["fol"], _ = _closed_reach(f"{G}/{PAGE_ID}/insights", "page_daily_follows_unique", ptok)
    out["unf"], _ = _closed_reach(f"{G}/{PAGE_ID}/insights", "page_daily_unfollows_unique", ptok)
    posts = get(f"{G}/{PAGE_ID}/posts", fields="id,message,created_time,permalink_url,shares,status_type,"
                "attachments{media_type,type,target{id}},reactions.summary(true).limit(0),comments.summary(true).limit(0)",
                since=int(FBIG_SINCE.timestamp()), until=int(FBIG_UNTIL.timestamp()), limit=50, access_token=ptok)
    fb_data = list(posts.get("data", []))
    nxt = (posts.get("paging") or {}).get("next")
    while nxt and len(fb_data) < 400:   # 24.12.2026: за місяць дописів більше за 50 – дочитуємо сторінки
        try:
            pg2 = requests.get(nxt, timeout=30).json()
        except Exception:  # noqa: BLE001
            break
        fb_data += pg2.get("data", [])
        nxt = (pg2.get("paging") or {}).get("next")
    for p in fb_data:
        eng = ((p.get("reactions") or {}).get("summary", {}).get("total_count", 0)
               + (p.get("comments") or {}).get("summary", {}).get("total_count", 0)
               + (p.get("shares") or {}).get("count", 0))
        # 13.12.2026: охоплення (унікальні) і перегляди (з повторами – це число Facebook тепер показує під дописом)
        # одним запитом; post_impressions_unique Meta більше не приймає
        # (перевірено 13.12: перегляди – post_media_view; post_total_media_view Meta не приймає. Unique приходить
        # двома рядками – беремо перший, як і раніше)
        ins = get(f"{G}/{p['id']}/insights", metric="post_total_media_view_unique,post_media_view", access_token=ptok)
        if "error" in ins:   # якщо перегляди колись перестануть приймати – охоплення не губимо
            ins = get(f"{G}/{p['id']}/insights", metric="post_total_media_view_unique", access_token=ptok)
        by: dict = {}
        for m in ins.get("data", []):
            by.setdefault(m.get("name"), _metric({"data": [m]}))
        reach, views = by.get("post_total_media_view_unique"), by.get("post_media_view")
        kind, late = _fb_format(p, PAGE_ID, ptok)
        comm = (p.get("comments") or {}).get("summary", {}).get("total_count", 0)
        own = _own_comments(p["id"], PAGE_ID, ptok) if comm else 0   # 2.12.2026: власний коментар сторінки (посилання) – не реакція читачів
        comm = max(0, comm - own)
        eng = max(0, eng - own)
        att0 = ((p.get("attachments") or {}).get("data") or [{}])[0]
        out["posts"].append({"id": p.get("id"), "text": p.get("message", ""), "url": p.get("permalink_url"),
                             "created": p.get("created_time", ""),
                             "vid": str((att0.get("target") or {}).get("id") or ""),
                             "reach": reach, "views": views, "eng": eng, "kind": kind, "late": late,
                             "lclicks": _link_clicks(p["id"], ptok),
                             "react": (p.get("reactions") or {}).get("summary", {}).get("total_count", 0),
                             "comm": comm})
    _fb_reels(PAGE_ID, ptok, out["posts"])
    out["gains"] = _fb_gains(PAGE_ID, tok)
    return out


def _fb_gains(page_id: str, tok: str) -> dict:
    """Що дало охоплення сторінки за закриті дні звіту (28.11.2026): приріст охоплення кожного допису
    за щоденними знімками fb_snapshot.py, хоч би коли допис опублікували."""
    import fb_snapshot
    name = next((n for n, pid in fb_snapshot.PAGES.items() if pid == page_id), None)
    snaps = fb_snapshot.load()
    if not name or not snaps:
        return {"pending": True}
    a, b = min(CLOSED), max(CLOSED)
    start = a
    while str(start) not in snaps and start <= b:   # знімків ще мало – беремо найраніший у межах періоду
        start += timedelta(days=1)
    if start > b:
        return {"pending": True}
    live = None
    if str(b + timedelta(days=1)) not in snaps:
        try:
            live = {name: fb_snapshot.page_posts(page_id, tok)}
        except Exception as e:  # noqa: BLE001
            log(f"FB знімок наживо: {e}")
    g = fb_snapshot.gains(snaps, name, start, b, live)
    if g is None:
        return {"pending": True}
    return {"items": g, "from": start, "to": b, "partial": start != a}


def _own_comments(post_id: str, page_id: str, ptok: str) -> int:
    """Скільки коментарів під дописом залишила сама сторінка (2.12.2026). Помилка – 0."""
    try:
        cm = get(f"{G}/{post_id}/comments", fields="from{id}", filter="toplevel", limit=50, access_token=ptok)
        return sum(1 for c in cm.get("data", []) if (c.get("from") or {}).get("id") == page_id)
    except Exception:  # noqa: BLE001
        return 0


def _fb_reels(page_id: str, ptok: str, posts: list) -> None:
    """Reels сторінки (28.11.2026): /posts їх може не віддавати, тож добираємо окремо й не дублюємо.
    Будь-яка помилка тут лише пишеться в журнал і звіт не ламає."""
    try:
        js = get(f"{G}/{page_id}/video_reels", fields="id,description,created_time,permalink_url",
                 since=int(FBIG_SINCE.timestamp()), until=int(FBIG_UNTIL.timestamp()), limit=25, access_token=ptok)
        if "error" in js:
            log(f"FB Reels ({page_id}): {js['error'].get('message')}")
            return
        n = 0
        for v in js.get("data", []):
            ct = v.get("created_time")
            if ct and not (FBIG_SINCE <= datetime.fromisoformat(ct.replace("+0000", "+00:00")) < FBIG_UNTIL):
                continue
            vid = str(v.get("id"))
            if any(str(p.get("id", "")).endswith("_" + vid) or p.get("vid") == vid for p in posts):
                continue   # уже є серед дописів (2.12.2026: і за id відео в допису – інакше Reels рахувався двічі)
            reach = None
            for metric in ("post_impressions_unique", "blue_reels_play_count"):
                reach = _metric(get(f"{G}/{vid}/video_insights", metric=metric, access_token=ptok))
                if reach is not None:
                    break
            url = v.get("permalink_url") or ""
            if url.startswith("/"):
                url = "https://www.facebook.com" + url
            posts.append({"id": vid, "text": v.get("description") or "", "url": url or None, "reach": reach,
                          "eng": 0, "react": 0, "comm": 0, "reel": True, "kind": "video"})
            n += 1
        log(f"FB Reels ({page_id}): додано {n}")
    except Exception as e:  # noqa: BLE001
        log(f"FB Reels ({page_id}): {e}")


# ============================ INSTAGRAM ============================
def instagram():
    tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    if not tok:
        return None
    pg = get(f"{G}/{PAGE_ID}", fields="access_token,instagram_business_account{id,username,followers_count}",
             access_token=tok)
    acc = pg.get("instagram_business_account")
    if not acc:
        log(f"IG: акаунт не видно {pg.get('error', {}).get('message', '')}")
        return None
    ptok, ig = pg.get("access_token", tok), acc["id"]
    out = {"name": acc.get("username"), "followers": acc.get("followers_count"), "posts": [], "posts_day": DAYS == 1}
    cur, prev = _closed_reach(f"{G}/{ig}/insights", "reach", ptok)
    out.update(reach=cur, reach_prev=prev, reach_label=closed_label())
    media = get(f"{G}/{ig}/media", fields="id,caption,timestamp,permalink,like_count,comments_count",
                limit=50, access_token=ptok)
    for m in media.get("data", []):
        ts = datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00"))
        if not (FBIG_SINCE <= ts < FBIG_UNTIL):
            continue
        reach = _metric(get(f"{G}/{m['id']}/insights", metric="reach", access_token=ptok))
        out["posts"].append({"id": m.get("id"), "text": m.get("caption", ""), "url": m.get("permalink"), "reach": reach,
                             "eng": (m.get("like_count") or 0) + (m.get("comments_count") or 0),
                             "react": m.get("like_count") or 0, "comm": m.get("comments_count") or 0})
    return out


# ============================ THREADS ============================
def threads():
    tok = threads_api._token()
    if not tok:
        return None
    me = get(f"{threads_api.GRAPH}/me", fields="id,username", access_token=tok)
    if "error" in me:
        log(f"Threads: {me['error'].get('message')}")
        return None
    cur = threads_api.account_insights(SINCE, NOW, log)
    if BASE7:   # медіана 7 попередніх діб (кожна – окремим запитом: Threads віддає лише суму за період)
        daily = [threads_api.account_insights(SINCE - timedelta(days=i), SINCE - timedelta(days=i - 1), log).get("views")
                 for i in range(1, 8)]
        daily = [v for v in daily if v is not None]
        prev_views = round(_median(daily) * DAYS) if daily else None
    else:
        prev_views = threads_api.account_insights(PREV, SINCE, log).get("views")
    out = {"name": me.get("username"), "followers": threads_api.followers(log),
           "reach": cur.get("views"), "reach_prev": prev_views, "posts": []}
    posts = get(f"{threads_api.GRAPH}/{me['id']}/threads", fields="id,text,timestamp,permalink,link_attachment_url",
                since=int(SINCE.timestamp()), until=int(NOW.timestamp()), limit=50, access_token=tok)
    data = list(posts.get("data", []))
    nxt = (posts.get("paging") or {}).get("next")
    while nxt and len(data) < 300:   # 18.12.2026: за 30 днів дописів більше за 50 – дочитуємо сторінки
        try:
            pg = requests.get(nxt, timeout=30).json()
        except Exception:  # noqa: BLE001
            break
        data += pg.get("data", [])
        nxt = (pg.get("paging") or {}).get("next")
    in_reply = _threads_reply_links(me["id"], tok)
    for p in data:
        ins = get(f"{threads_api.GRAPH}/{p['id']}/insights", metric="views,likes,replies,reposts", access_token=tok)
        vals = {m["name"]: (m.get("values") or [{}])[0].get("value", 0) for m in ins.get("data", [])}
        out["posts"].append({"text": p.get("text", ""), "url": p.get("permalink"), "reach": vals.get("views"),
                             "eng": vals.get("likes", 0) + vals.get("replies", 0) + vals.get("reposts", 0),
                             "react": vals.get("likes", 0), "comm": vals.get("replies", 0),
                             "tlink": _threads_link_kind(p, in_reply)})
    return out


# 18.12.2026 (Юля): де стоїть посилання на сайт у дописі Threads – щоб порівняти перегляди
# «посилання в дописі» (текст, превʼю чи картинка з посиланням) і «посилання у відповіді» (у власній відповіді під дописом).
THREADS_LINKS = [("post", "посилання в дописі (лінк-превʼю)"), ("reply", "посилання в коментарі"), ("none", "без посилання на сайт")]
_SITE = re.compile(r"acmc\.ua", re.I)


def _threads_reply_links(uid: str, tok: str) -> set:
    """id дописів, під якими наша власна відповідь містить посилання на acmc.ua. Помилка – порожньо."""
    try:
        js = get(f"{threads_api.GRAPH}/{uid}/replies", fields="id,text,root_post,replied_to",
                 since=int((SINCE - timedelta(days=1)).timestamp()), limit=100, access_token=tok)
        ids = set()
        for r in js.get("data", []):
            if _SITE.search(r.get("text") or ""):
                for k in ("root_post", "replied_to"):
                    if isinstance(r.get(k), dict) and r[k].get("id"):
                        ids.add(r[k]["id"])
        return ids
    except Exception as e:  # noqa: BLE001
        log(f"Threads: відповіді не прочитали ({type(e).__name__})")
        return set()


def _threads_link_kind(p: dict, in_reply: set) -> str:
    if _SITE.search(p.get("text") or "") or _SITE.search(p.get("link_attachment_url") or ""):
        return "post"
    return "reply" if p.get("id") in in_reply else "none"


def _threads_link_lines(posts: list) -> list[str]:
    ed = [p for p in _editorial(posts) if p.get("tlink")]
    if not any(p["tlink"] != "none" for p in ed):
        return []
    out = ["Дописи редакції (без DeepState, Меморіалу й листівок):"]
    for kind, label in THREADS_LINKS:
        kp = [p["reach"] or 0 for p in ed if p["tlink"] == kind]
        if kp:
            out.append(f"• {label}: {len(kp)} доп., {_typical(kp).replace('медіана охопл.', 'медіана переглядів').replace('сер. охопл.', 'сер. переглядів').replace('охопл.', 'перегляди')}")
    out.append("ℹ️ <i>Порівнюйте від 5 дописів кожного виду – замовте звіт за 30 днів. Переходи на сайт – у звіті «🌐 Сайт» (UTM-мітки).</i>")
    return out


# ============================ TELEGRAM ============================
def telegram():
    tok = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.getenv("TELEGRAM_CHAT_ID", "@acmc_ua").strip() or "@acmc_ua"
    if not tok:
        return None
    js = get(f"https://api.telegram.org/bot{tok}/getChatMemberCount", chat_id=chat)
    return js.get("result")


def telegram_delta(now_count) -> str:
    """Зміна підписників Telegram — див. followers.py (запис щодня з 13.11.2026)."""
    import followers
    return followers.delta("telegram", now_count, SINCE, NOW)


def section(title: str, d: dict | None, reach_word: str, key: str | None = None) -> list[str]:
    if not d:
        return [f"<b>{title}</b>: дані недоступні", ""]
    # 9.12.2026 (Юля): у звіті однієї соцмережі назва вже в заголовку – другий раз не пишемо.
    # Пронумеровані розділи «N. Назва:», між розділами порожній рядок, одразу після двокрапки – без (цілісність);
    # «охоплення» скорочуємо до «охопл.»
    single = bool(key and ONLY == key)
    head = [] if single else [f"<b>{title}</b>"]
    # 8.12.2026 (Юля): Threads і TikTok віддають перегляди, а не охоплення – так і підписуємо
    views = reach_word.startswith("Перегляд")
    unit, avg_word, one_word = ("перегл.", "сер. перегляди", "перегляди") if views else ("охопл.", "сер. охопл.", "охопл.")
    rw = reach_word.replace("Охоплення", "Охопл.")
    blocks: list[tuple[str, list[str]]] = []
    # 1. Охоплення / перегляди
    b1 = []
    if d.get("reach") is not None:
        lbl = f" {d['reach_label']}" if d.get("reach_label") else ""
        b1.append(f"{rw}{lbl}: <b>{fmt(d['reach'])}</b>{delta(d.get('reach'), d.get('reach_prev'), BASE7)}")
    g = _gain_lines(d)
    if g:
        b1 += [""] + g
    blocks.append(("Перегляди" if views else "Охоплення", b1))
    # 2. Підписники
    import followers   # «(+2)» — зміна за період з власного щоденного запису (рішення 13.11.2026)
    b2 = ["Усього " + fol_line(key, d.get("followers")) if RANGE else
          f"Усього: <b>{fmt(d.get('followers'))}</b>" + (followers.delta(key, d.get("followers"), SINCE, NOW) if key else "")]
    if d.get("fol") is not None:
        b2.append(f"За даними Meta {closed_label()}: підписалися {fmt(d['fol'])}, відписалися {fmt(d.get('unf') or 0)}")
    blocks.append(("Підписники", b2))
    # 3. Дописи
    posts = d["posts"]
    per_ = (f"опубліковані {range_label()}" if RANGE else closed_label() if d.get("posts_day") else
            'за останні 7 днів' if DAYS == 7 else 'за останні 24 год' if DAYS == 1 else f'за останні {DAYS} дн.')
    b3 = [f"Дописи, {per_}: {len(posts)}" if RANGE else
          f"Дописи {per_}: {len(posts)}" if d.get("posts_day") else f"Нові дописи {per_}: {len(posts)}"]
    if any("comm" in p for p in posts):   # реакції й коментарі — щоб бачити, де реагують і що модерувати
        b3.append(f"Реакції: {fmt(sum(p.get('react', 0) for p in posts))} · "
                  f"коментарі: {fmt(sum(p.get('comm', 0) for p in posts))}")
    sk = (lambda p: p["reach"] or 0) if any(p["reach"] for p in posts) else (lambda p: p["eng"])
    top = sorted(posts, key=sk, reverse=True)[:3]
    if top:
        b3 += ["", "Найкращі нові дописи:"]
    for i, p in enumerate(top, 1):
        val = f"{fmt(p['reach'])} {unit}" if p["reach"] is not None else f"{fmt(p['eng'])} взаємодій"
        if p.get("views"):   # 13.12.2026: Facebook – ще й перегляди, як під дописом
            val += f" · {fmt(p['views'])} перегл."
        if p.get("comm"):
            val += f", коментарі: {fmt(p['comm'])}"
        if p.get("lclicks") and p.get("kind") in ("text", "preview"):
            val += f", переходи: {fmt(p['lclicks'])}"
        if p.get("kind"):
            val += f" · {_kind_label(p)}"
        name = post_name(p)
        b3.append(f"{i}. <a href=\"{p['url']}\">{name}</a> — {val}" if p.get("url") else f"{i}. {name} — {val}")
    blocks.append(("Дописи", b3))
    # 4. Рубрики
    b4 = []
    in_rubric = set()
    for label, test in RUBRICS:
        rp = [p for p in posts if test(p)]
        if not rp:
            continue
        in_rubric.update(id(p) for p in rp)
        avg = sum((p["reach"] or 0) for p in rp) / len(rp)
        b4.append(f"{label}: {len(rp)} доп., {one_word if len(rp) == 1 else avg_word} {fmt(avg)}"
                  + (f", коментарів: {fmt(sum(p.get('comm', 0) for p in rp))}" if any("comm" in p for p in rp) else "")
                  # тест Б: як подано посилання (без / в тексті / в коментарі) – видно з самого рядка
                  + ("".join(f" · {_kind_label(p)}" for p in rp if p.get("kind"))
                     if label.startswith("🚨") and len(rp) <= 3 else ""))
    if in_rubric:
        others = [p for p in posts if id(p) not in in_rubric]
        if others:
            avg_o = sum((p["reach"] or 0) for p in others) / len(others)
            b4.append(f"📰 Інші дописи: {len(others)}, {avg_word} {fmt(avg_o)}")
    idx = _index_lines(posts)
    if idx:
        b4 += ([""] if b4 else []) + idx
    if b4:
        blocks.append(("Рубрики", b4))
    # 5. Як дописи ведуть на сайт (лише Facebook)
    b5 = _format_lines(posts, in_rubric) or (_threads_link_lines(posts) if key == "threads" else [])
    if b5:
        blocks.append(("Як дописи ведуть на сайт", b5))
    out = list(head)
    for i, (name, ls) in enumerate([x for x in blocks if x[1]], 1):
        out += ["", f"<b>{i}. {name}:</b>"] + ls
    while out and out[0] == "":
        out.pop(0)
    return out + [""]


def _pct(x: float) -> str:
    return f"{x:.1f}".replace(".", ",") + "%"


def _index_lines(posts: list) -> list[str]:
    """1.12.2026 (рішення Юлі): два рядки для розбору 13.01 – щоб порівнювати майданчики між собою.
    Індекс DeepState = медіана охоплення дописів DeepState / медіана охоплення решти дописів того самого
    майданчика (без Меморіалу, листівок і зведень поліції): 2,0 – удвічі краще за наш звичайний контент.
    Залученість = (реакції + коментарі + поширення) / охоплення. Reels FB не враховуємо – Meta не віддає реакції."""
    import statistics
    rubric = [t for lbl, t in RUBRICS if not lbl.startswith("🗺")]
    ds = [p for p in posts if is_deepstate(p["text"]) and p.get("reach")]
    ot = [p for p in posts if not is_deepstate(p["text"]) and not any(t(p) for t in rubric) and p.get("reach")]
    if not ds:
        return []
    out = []
    if len(ot) >= 2:
        m_ds, m_ot = statistics.median(p["reach"] for p in ds), statistics.median(p["reach"] for p in ot)
        if m_ot:
            out.append(f"📈 Індекс DeepState: {m_ds / m_ot:.1f}".replace(".", ",")
                       + f" (медіана {fmt(m_ds)} проти {fmt(m_ot)} в інших дописах)")
    else:
        out.append("📈 Індекс DeepState: мало інших дописів для порівняння")

    def eng(ps):
        ps = [p for p in ps if "eng" in p and not p.get("reel")]
        r = sum(p["reach"] for p in ps)
        return (sum(p["eng"] or 0 for p in ps) / r * 100) if r else None
    e_ds, e_ot = eng(ds), eng(ot)
    if e_ds is not None:
        out.append(f"💬 Залученість: DeepState {_pct(e_ds)}" + (f" · інші {_pct(e_ot)}" if e_ot is not None else ""))
    return out


def _kind_label(p: dict) -> str:
    if p.get("kind") == "comment_late" and p.get("late") is not None:
        h = p["late"] / 60
        return f"посилання в коментарі через {round(h)} год" if h >= 1 else f"посилання в коментарі через {p['late']} хв"
    return FORMAT_LABEL.get(p.get("kind"), "")


def _typical(vals: list[int]) -> str:
    """Медіана для 3+ дописів (як у презентації форматів), середнє для двох, саме число для одного."""
    vals = sorted(vals)
    if not vals:
        return "—"
    if len(vals) == 1:
        return f"охопл. {fmt(vals[0])}"
    if len(vals) == 2:
        return f"сер. охопл. {fmt(sum(vals) / 2)}"
    mid = len(vals) // 2
    med = vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2
    return f"медіана охопл. {fmt(med)}"


def _format_lines(posts: list, in_rubric: set) -> list[str]:
    """Редакційні дописи (без DeepState, Меморіалу й листівок) за форматом + натискання на посилання.
    Лише для Facebook – там бот визначає формат (28.11.2026)."""
    if not any(p.get("kind") for p in posts):
        return []
    ed = [p for p in posts if id(p) not in in_rubric and p.get("kind")]
    out = []
    if ed:
        out.append("Дописи редакції (без DeepState, Меморіалу, листівок і зведень поліції):")
        for kind, label in FORMATS:
            kp = [p for p in ed if p["kind"] == kind]
            if not kp:
                continue
            line = f"• {label}: {len(kp)} доп., {_typical([p['reach'] or 0 for p in kp])}"
            if kind in ("text", "preview"):
                line += f", переходи: {fmt(sum(p.get('lclicks') or 0 for p in kp))}"
            out.append(line)
    clicks = sum(p.get("lclicks") or 0 for p in posts if p.get("kind") in ("text", "preview"))
    out.append("")
    out.append(f"🔗 Натискання на посилання в дописах: {fmt(clicks)} "
               f"<i>(лише превʼю й посилання в тексті; кліки в коментарях Meta не віддає – їх покажуть UTM-мітки)</i>")
    return out


def _gain_lines(d: dict) -> list[str]:
    g = d.get("gains")
    if not g:
        return []
    if g.get("pending"):
        return ["ℹ️ <i>Що саме дало охоплення сторінки – з 30.11 (бот щоранку записує охоплення дописів).</i>"]
    items = g["items"]
    per = (f"{g['to']:%d.%m}" if g["from"] == g["to"] else f"{g['from']:%d.%m}–{g['to']:%d.%m}")
    out = [f"Найбільше охопл. за {per} дали (зокрема старі дописи):" if items else f"Дописи сторінки за {per} охоплення не набрали."]
    for i, p in enumerate(items[:3], 1):
        extra = []
        if p.get("new_shares", 0) > 0:
            extra.append(f"поширень +{p['new_shares']}")
        try:
            c = datetime.fromisoformat(p["created"].replace("+0000", "+00:00")).astimezone(ZoneInfo("Europe/Kyiv")).date()
            if c < g["from"]:
                extra.append(f"опубл. {c:%d.%m}")
        except Exception:  # noqa: BLE001
            pass
        name = post_name(p, 50)
        link = f"<a href=\"{p['url']}\">{name}</a>" if p.get("url") else name
        out.append(f"{i}. {link} – +{fmt(p['gain'])}" + (f" ({', '.join(extra)})" if extra else ""))
    total = sum(p["gain"] for p in items)
    reach = d.get("reach") if not g.get("partial") else None
    if reach and reach > total:
        out.append(f"Дописи сторінки разом: +{fmt(total)}; решта ≈ {fmt(reach - total)} – кроспостинг у групи "
                   f"від імені сторінки, сторіз тощо (бот їх не бачить)")
    elif items:
        out.append(f"Дописи сторінки разом: +{fmt(total)}")
    if g.get("partial"):
        out.append(f"ℹ️ <i>Знімки є лише з {g['from']:%d.%m} – розкладка неповна.</i>")
    return out


# Меню «соцмережа → період» (рішення Юлі 3–4.12.2026): ANALYTICS_ONLY – лише один майданчик.
# Порожньо або «all» – повний звіт, але кожна соцмережа окремим повідомленням.
PLATFORM_NAMES = {"telegram": "Telegram", "fb_yellow": "Жовта FB", "fb_white": "Біла FB", "instagram": "Instagram",
                  "threads": "Threads", "tiktok": "TikTok", "youtube": "YouTube", "site": "Сайт acmc.ua",
                  "site_traffic": "Сайт acmc.ua – відвідування і джерела", "site_content": "Сайт acmc.ua – що заходить",
                  "site_audience": "Сайт acmc.ua – аудиторія", "prime": "Коли публікувати"}
ONLY = os.getenv("ANALYTICS_ONLY", "").strip().lower()
if ONLY not in PLATFORM_NAMES:
    ONLY = "all"
REPORT_KEY = str(DAYS) if ONLY == "all" else f"{ONLY}:{DAYS}"   # для «уже готували 10 хв тому» й «хто замовив»
SPLIT = "\n\u241e\n"   # межа між соцмережами: send() шле кожну окремим повідомленням


def _balance_yellow() -> list[str]:
    """9.12.2026: «⚖️ Баланс: охоплення у Facebook ↔ переходи на сайт» – лише у звіті «🟡 Жовта FB» (на вимогу), не в «Усе», щоб не роздувати."""
    if ONLY != "fb_yellow" or not os.getenv("GOOGLE_SA_JSON", "").strip():
        return []
    import fb_balance
    return fb_balance.lines(sys.modules[__name__], YELLOW_PAGE_ID, fmt, log) + [""]


def _platform_blocks() -> list[tuple[str, callable]]:
    blocks = [("telegram", lambda: (lambda tg: [f"<b>Telegram @acmc_ua</b>", (("Підписники " + fol_line("telegram", tg)) if RANGE else f"Підписники: {fmt(tg)}{telegram_delta(tg)}"), ""])(telegram()))]
    # жовта — основна й більша, тож першою (рішення Юлі 12.11.2026)
    if YELLOW_PAGE_ID:
        blocks.append(("fb_yellow", lambda: section("Facebook «АКМЦ» (жовта)", facebook(YELLOW_PAGE_ID), "Охоплення сторінки", "fb_yellow")
                       + _balance_yellow()))
    blocks += [("fb_white", lambda: section("Facebook «АКМЦ. У фокусі» (біла)", facebook(), "Охоплення сторінки", "fb_white")),
               ("instagram", lambda: section("Instagram acmc.ua", instagram(), "Охоплення", "instagram")),
               ("threads", lambda: section("Threads acmc.ua", threads(), "Перегляди", "threads"))]
    if os.getenv("TIKTOK_REFRESH_TOKEN", "").strip():
        blocks.append(("tiktok", lambda: section("TikTok @acmc.ua", tiktok_api.stats(SINCE, log), "Перегляди нових відео", "tiktok")))
    if os.getenv("YOUTUBE_API_KEY", "").strip():
        blocks.append(("youtube", lambda: youtube_api.sections(SINCE, log) or ["<b>YouTube</b>: дані недоступні", ""]))
    # 9.12.2026: сайт – з Google Analytics (повні дні), лише коли є ключ Google
    if os.getenv("GOOGLE_SA_JSON", "").strip():
        blocks.append(("site", lambda: ga4.site_section(DAYS, fmt, delta, log, show_title=(ONLY == "all"))))
        blocks.append(("site_traffic", lambda: ga4.site_section(DAYS, fmt, delta, log, part="traffic")))
        blocks.append(("site_content", lambda: ga4.site_section(DAYS, fmt, delta, log, part="content")))
        blocks.append(("site_audience", lambda: ga4.audience_section(DAYS, fmt, log)))
    blocks.append(("prime", lambda: __import__("prime").lines(sys.modules[__name__], fmt, log)))
    return blocks


def _footer() -> str:
    per = range_label() if RANGE else "останню добу" if DAYS == 1 else f"останні {DAYS} дн."
    prev = "попереднього такого самого періоду" if RANGE else "попередньої доби" if DAYS == 1 else ("попереднього тижня" if DAYS == 7 else f"попередніх {DAYS} дн.")
    cmp_ = ("у дужках — медіана за попередні 7 днів (типовий день без вірусних піків) і зміна до неї (для чисел до 300 — у штуках)" if BASE7
            else f"у дужках — зміна до {prev}")
    word = {"tiktok": "Перегляди", "threads": "Перегляди", "telegram": "Цифри", "youtube": "Цифри"}.get(ONLY, "Охоплення")
    if ONLY == "prime":
        return ("ℹ️ <i>За останні 90 днів. Соцмережі – дописи редакції без DeepState, Меморіалу, листівок і зведень "
                "(вони виходять за розкладом); TikTok – відео старші за 3 доби, YouTube – за 7 днів (перегляди там ще ростуть); година публікації за Києвом, проміжки по 2 години з 6:00 (00–06 – ніч); у «Усі проміжки» – медіана і в дужках кількість дописів, у кожному проміжку – медіана охоплення чи "
                "переглядів, проміжок показуємо від 3 дописів; години, де дописів менше, – у рядку «Що перевірити» (скільки дописів бракує): «найкраще» – лише серед перевірених годин; щоб їх перевірити, приблизно кожен п'ятий допис варто публікувати в такі години. Сайт – коли люди читають («зацікавлені» відвідування). "
                "Це підказка, а не закон: у різний час виходять різні теми.</i>")
    parts = [] if ONLY.startswith("site") else [f"{word} — за {per}, {cmp_}".rstrip(".") + "."]
    if RANGE and not ONLY.startswith("site"):
        # 14.12.2026 (Юля): простими словами для журналістів – як читати звіт за конкретні дати
        f, t = RANGE
        pf, pt = f - timedelta(days=DAYS), f - timedelta(days=1)
        pp = f"{pt:%d.%m}" if pf == pt else f"{pf:%d.%m}–{pt:%d.%m}"
        w = {"tiktok": "Перегляди", "threads": "Перегляди"}.get(ONLY, "Охоплення (перегляди в Threads)" if ONLY == "all" else word)
        how = ("скільки разів нас переглянули" if w.startswith("Перегляд") else "скільки людей нас побачили")
        top = (f"• Перегляди вгорі – перегляди відео, що вийшли в ці дні, за весь час." if ONLY == "tiktok" else
               "" if ONLY == "youtube" else
               f"• {w} вгорі – {how} саме в ці дні: увесь контент сторінки, і нові, і старі дописи. "
               f"У дужках – порівняння з такою самою кількістю днів перед ними ({pp}).")
        parts = [f"Як читати звіт за {range_label()}:"] + ([top] if top else []) + [
                 f"• Підписники – скільки їх було на {t:%d.%m} і скільки додалося саме за ці дні.",
                 "• Дописи – лише ті, що вийшли в ці дні. Цифри в них – за весь час до сьогодні: допис міг набирати "
                 f"перегляди й після {t:%d.%m}." + ("" if ONLY == "tiktok" else " Тому суму дописів не порівнюйте з цифрою вгорі.")]
        if ONLY in ("all", "tiktok", "youtube"):
            parts.append("• TikTok і YouTube – відео, що вийшли в ці дні, з переглядами за весь час "
                         "(скільки їх дивилися саме тоді, ці мережі не віддають).")
        parts = ["\n".join(parts) + "\n"]   # далі решта приміток – окремим абзацом
    if ONLY in ("all", "fb_yellow", "fb_white"):
        parts.append("Як допис веде на сайт, бот визначає сам: превʼю, посилання в тексті, посилання в коментарі сторінки "
                     "(одразу чи пізніше за 15 хв), відео, без посилання.")
    if ONLY in ("all", "fb_yellow", "fb_white", "instagram"):
        if not RANGE:
            parts.append("Facebook і Instagram — лише за повні дні (до вчора), бо останню добу вони дораховують із запізненням"
                         + ("; дописи там – теж за вчора." if DAYS == 1 else "."))
    if ONLY in ("all", "fb_yellow", "fb_white"):
        parts.append("«Найбільше дали» – скільки дописи сторінки набрали за ці дні, зокрема старі; «решта» – те, чого бот не бачить.")
        parts.append("У дописах «охопл.» – скільки різних людей побачили допис; «перегл.» – скільки разів він з'являвся "
                     "на екранах, з повторами (це число Facebook показує під дописом), тому воно більше.")
    if ONLY in ("all", "fb_yellow", "fb_white", "instagram", "threads"):
        parts.append(("Перегляди в Threads і TikTok – це перегляди, а не охоплення. " if ONLY == "all" else "")
                     + "Індекс DeepState – у скільки разів дописи DeepState охоплюють більше (понад 1) чи менше за решту дописів "
                     "майданчика; залученість – реакції, коментарі й поширення на 100 охоплених.")
    if ONLY == "all" or ONLY.startswith("site"):
        # 9.12.2026 (Юля): у примітці – конкретні дати, щоб було видно, що Google зсунутий назад
        _y = (NOW.astimezone(ZoneInfo("Europe/Kyiv")) - timedelta(days=1)).date()
        _g = _y - timedelta(days=2)
        if RANGE:   # 14.12.2026: Search Console – не пізніше за 3 дні тому
            _g = min(_y, datetime.now(ZoneInfo("Europe/Kyiv")).date() - timedelta(days=3))
        _d = lambda e: f"{e:%d.%m}" if DAYS == 1 else f"{e - timedelta(days=DAYS - 1):%d.%m}–{e:%d.%m}"  # noqa: E731
        site_note = (f"Сайт – за {_d(_y)} (повні дні до вчора: Google Analytics дораховує добу із запізненням); "
                     "у дужках – зміна до попереднього такого самого періоду.")
        if ONLY in ("all", "site", "site_traffic"):
            site_note += (" «Напряму» – переважно Telegram і Viber: вони не передають, звідки прийшов читач; "
                          "боти визначаються приблизно (напряму + з комп'ютера + не з України).")
        if ONLY == "site_audience":
            site_note = (f"Сайт – за {_d(_y)}. «Зацікавлені» – відвідування, де читали ≥10 с, гортали або клікали: "
                         "боти так майже не роблять, тож цифри тут про живих людей. Окуповані міста не показуємо.")
        if ONLY in ("all", "site", "site_content"):
            site_note += (f" ukr.net – теж за {_d(_y)}. Google (пошук, Discover, Google News) – за {_d(_g)}: Search Console "
                          "віддає дані на 2–3 дні пізніше, тож порівнюйте зі «серединою» періоду сайту."
                          + (" Цифри Google тут і в «Звідки прийшли» трохи різняться – це різні системи підрахунку "
                             "й різні дати." if ONLY != "site_content" else ""))
        parts.append(site_note)
    if ONLY == "youtube":
        parts.append("Канали від 1 000 підписників YouTube показує округлено – точна зміна є в YouTube Studio.")
    return ("ℹ️ <i>" + " ".join(parts) + "</i>").replace("\n ", "\n")


def build() -> str:
    # Період — ковзний: останні DAYS×24 год до моменту запуску. Тому для доби — 9.11 20:24 – 10.11 20:24,
    # а не «10.11–10.11» (рішення 10.11.2026). Час — київський.
    kyiv = ZoneInfo("Europe/Kyiv")
    s_, e_ = SINCE.astimezone(kyiv), NOW.astimezone(kyiv)
    label = (f"{s_:%d.%m %H:%M} – {e_:%d.%m %H:%M}" if DAYS <= 3 else f"{s_:%d.%m}–{e_:%d.%m}")
    if RANGE:   # 14.12.2026: звіт за конкретні дати
        label = range_label()
    elif ONLY.startswith("site"):   # 9.12.2026: сайт – лише повні дні до вчора, тож і в заголовку дати, а не години
        y = (NOW.astimezone(kyiv) - timedelta(days=1)).date()
        f = y - timedelta(days=DAYS - 1)
        label = f"{y:%d.%m}" if DAYS == 1 else f"{f:%d.%m}–{y:%d.%m}"
    # 9.12.2026 (Юля): у звітах сайту – один заголовок з тим самим значком, що на кнопці підменю
    site_head = {"site": "🗂 <b>Сайт acmc.ua – повний звіт", "site_traffic": "🚪 <b>Сайт acmc.ua – відвідування і джерела",
                 "site_content": "💛 <b>Сайт acmc.ua – що заходить", "site_audience": "👥 <b>Сайт acmc.ua – аудиторія"}
    if ONLY == "prime":   # 10.12.2026: праймтайм – завжди за 90 днів
        e2 = NOW.astimezone(kyiv)
        label = f"{e2 - timedelta(days=90):%d.%m}–{e2:%d.%m}"
        site_head["prime"] = "⏰ <b>Коли публікувати"
    head = (f"📊 <b>Аналітика АКМЦ: {label}</b>" if ONLY == "all"
            else f"{site_head[ONLY]}: {label}</b>" if ONLY in site_head
            else f"📊 <b>{PLATFORM_NAMES[ONLY]}: {label}</b>")
    chunks = []
    for key, make in _platform_blocks():
        if ONLY == key or (ONLY == "all" and not key.startswith("site_") and key != "prime"):
            chunks.append("\n".join(make()).strip())
    if not chunks:   # напр. TikTok без доступу
        chunks = [f"<b>{PLATFORM_NAMES[ONLY]}</b>: для цього майданчика в бота зараз немає даних"]
    chunks[0] = head + "\n\n" + chunks[0]
    chunks[-1] += "\n\n" + _footer()
    return SPLIT.join(chunks)


def _editorial(posts: list) -> list:
    """Дописи редакції – без DeepState, Меморіалу, листівок і зведень (вони виходять за розкладом)."""
    return [p for p in posts if p.get("reach") is not None and not is_deepstate(p.get("text", ""))
            and not is_memorial(p.get("text", "")) and not is_kartka(p) and not is_zvedennia(p.get("text", ""))]


def _best(posts: list, unit: str) -> str:
    ed = _editorial(posts)
    if not ed:
        return ""
    p = max(ed, key=lambda x: x["reach"] or 0)
    name = html.escape(short(p.get("text", "") or "допис", 45))
    link = f'<a href="{p["url"]}">{name}</a>' if p.get("url") else name
    v = f" · {fmt(p['views'])} перегл." if p.get("views") else ""
    return f"\n   ↳ найкращий допис редакції: {link} – {fmt(p['reach'])} {unit}{v}"


def _deepstate_threads_line(th: dict | None) -> str:
    """12.12.2026 (Юля): як DeepState впливає на Threads – частка переглядів дописів тижня, що припала на DeepState,
    і типові перегляди добового допису DeepState через добу (data/threads_posts_24h.csv, медіана), найсильніший день."""
    import csv
    from pathlib import Path
    kyiv = ZoneInfo("Europe/Kyiv")
    s_, e_ = SINCE.astimezone(kyiv).date().isoformat(), NOW.astimezone(kyiv).date().isoformat()
    parts = []
    posts = (th or {}).get("posts") or []
    tot = sum(p.get("reach") or 0 for p in posts)
    dsv = sum(p.get("reach") or 0 for p in posts if (p.get("text") or "").startswith("DeepState:"))
    if tot:
        parts.append(f"дав <b>{round(100 * dsv / tot)}%</b> усіх переглядів дописів Threads за тиждень ({fmt(dsv)} з {fmt(tot)})")
    f = Path(__file__).parent / "data" / "threads_posts_24h.csv"
    if f.exists():
        rows = [r for r in csv.DictReader(f.open(encoding="utf-8"))
                if r.get("kind") == "day" and s_ <= r.get("post_date", "") < e_ and (r.get("views") or "").isdigit()]
        if rows:
            vals = [int(r["views"]) for r in rows]
            best = max(rows, key=lambda r: int(r["views"]))
            place = ""
            hist = Path(__file__).parent / "data" / "history.csv"
            if hist.exists():
                h = next((x for x in csv.DictReader(hist.open(encoding="utf-8")) if x.get("date") == best["post_date"]), None)
                if h:
                    names = [n for k in ("donetsk_deoccupied_places", "donetsk_newly_places", "luhansk_deoccupied_places",
                                         "luhansk_newly_places") for n in (h.get(k) or "").split(";") if n.strip()]
                    place = (", " + re.sub(r"\s*\(.*?\)", "", names[0]).strip()) if names else ", без змін"
            d = datetime.fromisoformat(best["post_date"])
            if len(rows) >= 5:
                parts.append(f"звичайний добовий допис – <b>≈{fmt(round(_median(vals)))}</b> переглядів за першу добу "
                             f"({len(rows)} доп.); найсильніший – {d:%d.%m}{place}: {fmt(int(best['views']))}")
            else:
                # 14.12.2026 (Юля): з 2–4 дописів медіана вводить в оману (33 і 6 986 → «≈3 510») – показуємо самі цифри
                srt = sorted(rows, key=lambda r: r["post_date"])
                vals_s = ", ".join(f"{datetime.fromisoformat(r['post_date']):%d.%m} – {fmt(int(r['views']))}" for r in srt)
                parts.append(f"добові дописи за першу добу: {vals_s} (замало дописів для «звичайного», від 5); "
                             f"найсильніший – {d:%d.%m}{place}")
    return ("\n   ↳ DeepState: " + "; ".join(parts)) if parts else ""


def build_summary() -> str:
    """12.12.2026 (Юля): щопонеділка – короткий «Тиждень у цифрах» замість повного звіту (~9 повідомлень підряд).
    Подробиці кожен замовляє сам кнопками. Тривога про ботів і перевірка кнопок – як раніше."""
    import followers
    kyiv = ZoneInfo("Europe/Kyiv")
    s_, e_ = SINCE.astimezone(kyiv), NOW.astimezone(kyiv)
    L = [f"📊 <b>Тиждень у цифрах: {s_:%d.%m}–{e_:%d.%m}</b>", ""]

    def safe(name, f):
        try:
            return f()
        except Exception as e:  # noqa: BLE001
            log(f"Підсумок, {name}: {e}")
            return None

    def social(icon, title, d, key, word, unit):
        if not d:
            L.append(f"{icon} <b>{title}</b>: дані недоступні")
            return
        r = (f"{word} <b>{fmt(d['reach'])}</b>{delta(d.get('reach'), d.get('reach_prev'))}, "
             if d.get("reach") is not None else "")
        L.append(f"{icon} <b>{title}</b>: {r}підписники {fmt(d.get('followers'))}"
                 f"{followers.delta(key, d.get('followers'), SINCE, NOW)}{_best(d.get('posts') or [], unit)}")

    if YELLOW_PAGE_ID:
        social("🟡", "Жовта FB", safe("жовта", lambda: facebook(YELLOW_PAGE_ID)), "fb_yellow", "охопл.", "охопл.")
    social("⚪", "Біла FB", safe("біла", facebook), "fb_white", "охопл.", "охопл.")
    social("📸", "Instagram", safe("instagram", instagram), "instagram", "охопл.", "охопл.")
    th = safe("threads", threads)
    social("🧵", "Threads", th, "threads", "перегляди", "перегл.")
    ds = safe("deepstate-threads", lambda: _deepstate_threads_line(th))
    if ds:
        L[-1] += ds
    if os.getenv("TIKTOK_REFRESH_TOKEN", "").strip():
        tt = safe("tiktok", lambda: tiktok_api.stats(SINCE, log))
        if tt:
            vids = tt.get("posts") or []
            L.append(f"🎵 <b>TikTok</b>: нових відео {len(vids)}, перегляди в них <b>{fmt(sum(v.get('reach') or 0 for v in vids))}</b>, "
                     f"підписники {fmt(tt.get('followers'))}{followers.delta('tiktok', tt.get('followers'), SINCE, NOW)}")
        else:
            L.append("🎵 <b>TikTok</b>: дані недоступні")
    if os.getenv("YOUTUBE_API_KEY", "").strip():
        for ch in safe("youtube", lambda: youtube_api.summary(SINCE, log)) or []:
            L.append(f"▶️ <b>YouTube «{html.escape(ch['name'])}»</b>: нових відео {ch['new']}"
                     + (f", перегляди в них <b>{fmt(ch['views'])}</b>" if ch["new"] else "") + f", підписники {ch['subs']}")
    tg = safe("telegram", telegram)
    L.append(f"✈️ <b>Telegram</b>: підписники {fmt(tg)}{telegram_delta(tg)}" if tg is not None else "✈️ <b>Telegram</b>: дані недоступні")
    if os.getenv("GOOGLE_SA_JSON", "").strip():
        site = ga4.site_summary(DAYS, log)
        if site:
            line = (f"🌐 <b>Сайт</b>: відвідування без схожих на ботів ≈ <b>{fmt(site['real'])}</b>"
                    f"{delta(site['real'], site.get('real_prev'))}")
            if site.get("top"):
                t, path, n = site["top"]
                t = html.escape(t[:55] + ("…" if len(t) > 55 else ""))
                line += f'\n   ↳ найпопулярніша стаття: <a href="https://acmc.ua{html.escape(path)}">{t}</a> – {fmt(n)} перегл.'
            L.append(line)
        else:
            L.append("🌐 <b>Сайт</b>: дані тимчасово недоступні")
    L += ["", "Детальніше – «📊 Замовити звіт» → своя соцмережа, «🌐 Сайт» чи «🔎 Аналіз статті».",
          "ℹ️ <i>У дужках – зміна до попереднього тижня. Facebook, Instagram і сайт – за повні дні до вчора. "
          "Найкращий допис – серед дописів редакції, без DeepState, Меморіалу й листівок. "
          "DeepState у Threads: «звичайний» – медіана (половина днів більше, половина менше; один рекордний день її не зсуває), рахуємо від 5 дописів.</i>"]
    return "\n".join(L)


def _vis(t: str) -> int:
    import html as _hh
    return len(_hh.unescape(re.sub(r"<[^>]+>", "", t)))


def send(text: str) -> None:
    tok = os.getenv("ANALYTICS_BOT_TOKEN", "").strip() or os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.getenv("ANALYTICS_CHAT_ID", "").strip() or os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if not chat and tok:  # підказка: які чати бачить бот
        upd = get(f"https://api.telegram.org/bot{tok}/getUpdates")
        chats = {(u.get("message") or u.get("my_chat_member") or {}).get("chat", {}).get("id"):
                 (u.get("message") or u.get("my_chat_member") or {}).get("chat", {}).get("title")
                 for u in upd.get("result", [])}
        log(f"ANALYTICS_CHAT_ID не задано. Чати, які бачить бот: {chats}")
        return
    # Telegram приймає до 4096 символів; довгий звіт (30 днів, дві сторінки FB) ділимо на кілька повідомлень
    # по межі розділів (порожній рядок), а не обрізаємо посеред посилання (виправлення 12.11.2026)
    # кожна соцмережа – окремим повідомленням (3–4.12.2026), а задовгу ще й ділимо за розмірами
    parts = []
    for chunk in text.split(SPLIT):
        cur = ""
        for block in chunk.split("\n\n"):
            # 9.12.2026: Telegram рахує 4096 видимих символів (без HTML-тегів і адрес посилань) – міряємо саме їх
            if cur and _vis(cur) + 2 + _vis(block) > 3900:
                parts.append(cur)
                cur = block
            else:
                cur = f"{cur}\n\n{block}" if cur else block
        if cur:
            parts.append(cur)
    first = None
    sent_ids: list[int] = []
    for i, part in enumerate(parts):
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          data={"chat_id": chat, "message_thread_id": os.getenv("THREAD_ANALYTICS", "5"),
                                "text": part, "parse_mode": "HTML", "disable_notification": "true" if i else "false",
                                "disable_web_page_preview": "true"}, timeout=40).json()
        if not r.get("ok"):
            log(f"Не вдалося надіслати (частина {i + 1} з {len(parts)}): {r}")
            break
        first = first or r["result"]["message_id"]
        sent_ids.append(r["result"]["message_id"])
    else:
        log(f"Звіт надіслано ({len(parts)} повід.)." if len(parts) > 1 else "Звіт надіслано.")
    if os.getenv("THREAD_ANALYTICS", "5") == "5":   # 17.12.2026: звіти в гілці «Аналітика» – на нічне чищення
        import cleanup_track
        cleanup_track.track(sent_ids)
    if first:
        remember_report(REPORT_KEY, first)
        if os.getenv("AUTO_RUN", "0") == "1":   # окремо – лише автозвіт (7.12.2026, див. sent_recently)
            remember_report(f"auto:{DAYS}", first)


LAST_FILE = ".analytics_last.json"   # {днів: [час, id повідомлення]}; між запусками — у кеші GitHub Actions


def remember_report(days, msg_id: int) -> None:
    """Запам'ятати останній звіт (12.11.2026): якщо той самий звіт попросять ще раз протягом 10 хв,
    бот відповість посиланням на готовий (див. ondemand.recent_reports). Збій тут звіт не ламає."""
    import json, time
    try:
        try:
            data = json.load(open(LAST_FILE))
        except Exception:  # noqa: BLE001
            data = {}
        data[str(days)] = [int(time.time()), msg_id]
        json.dump(data, open(LAST_FILE, "w"))
    except Exception as e:  # noqa: BLE001
        log(f"Не вдалося запам'ятати звіт: {e}")

def sent_recently(days: int, hours: int = 12) -> bool:
    """5.12.2026: тижневий звіт запускається двічі (розклад GitHub + cron-job.org) – другий запуск пропускаємо.
    7.12.2026: рахуємо лише попередній АВТОзвіт – звіт на вимогу (Тетяна замовила «7 днів» 6.12 о 23:30)
    більше не скасовує понеділковий."""
    import json, time
    try:
        t = json.load(open(LAST_FILE)).get(f"auto:{days}", [0])[0]
        return time.time() - t < hours * 3600
    except Exception:  # noqa: BLE001
        return False


if __name__ == "__main__":
    if os.getenv("AUTO_RUN", "0") == "1" and sent_recently(DAYS):
        log("Звіт за цей період уже надіслано протягом 12 год – пропускаю (подвійний автозапуск).")
        raise SystemExit(0)
    # 12.12.2026 (Юля): понеділковий автозвіт – короткий «Тиждень у цифрах»; повний – лише на вимогу
    SUMMARY = os.getenv("AUTO_RUN", "0") == "1" and ONLY == "all" and os.getenv("WEEKLY_FULL", "0") != "1"
    if SUMMARY or os.getenv("ANALYTICS_SUMMARY", "0") == "1" or "--summary" in sys.argv:
        SUMMARY = True
        REPORT_KEY = "summary"   # щоб «/report 7» протягом 10 хв не відповідав посиланням на підсумок
        report = build_summary()
    else:
        report = build()
    # звіт на вимогу: хто замовив (26.11.2026). ORDERED_BY = «1=Ім'я;7=Ім'я» від ondemand.py
    import html as _html
    _who = dict(x.split("=", 1) for x in os.getenv("ORDERED_BY", "").split(";") if "=" in x).get(REPORT_KEY, "").strip()
    if _who:
        report += f"\n\n👤 Замовлення: {_html.escape(_who)}"
    log(report.replace(SPLIT, "\n\n"))
    if os.getenv("DRY_RUN", "0") != "1":
        send(report)
        # 9.12.2026: тижневий автозвіт – різкий стрибок «ботів» на сайті → тривога в гілку «Помилки»
        b, pb = ga4.LAST_BOTS.get("cur"), ga4.LAST_BOTS.get("prev")
        if os.getenv("AUTO_RUN", "0") == "1" and b and pb and b["share"] >= 10 and b["share"] >= pb["share"] * 1.5:
            tok = os.getenv("ANALYTICS_BOT_TOKEN", "").strip()
            chat = os.getenv("ANALYTICS_CHAT_ID", "").strip() or os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
            if tok and chat:
                requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", timeout=40, data={
                    "chat_id": chat, "message_thread_id": "3", "parse_mode": "HTML", "disable_web_page_preview": "true",
                    "text": "⚠️ <b>Сайт acmc.ua: різко побільшало ботів</b>\n"
                            + ga4.bot_line(b, pb, fmt).replace("⚠️ ", "").replace(" – <b>різкий стрибок!</b>", "")
                            + f" ({ga4.LAST_BOTS.get('per')}).\n\nЩо робити: переслати Тані для програмістів сайту – "
                              "перевірити захист і сторінку, на яку найбільше ходять. Подробиці – «🌐 Сайт» у гілці «Аналітика»."})
