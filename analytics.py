"""Щотижнева аналітика соцмереж АКМЦ у Telegram-чат редакції.

Платформи: біла сторінка Facebook, Instagram acmc.ua, Threads acmc.ua, Telegram-канал, TikTok, YouTube (АКМЦ і «Перевірено на Сході»).
Рахує всі дописи (не лише DeepState), топ-3 по кожній платформі, окремо — середнє по DeepState.

Секрети: FACEBOOK_PAGE_TOKEN, THREADS_TOKEN, TELEGRAM_BOT_TOKEN (для підписників каналу),
ANALYTICS_BOT_TOKEN + ANALYTICS_CHAT_ID (куди надсилати; якщо їх немає — бот DeepState у службовий чат).
"""
from __future__ import annotations

import html
import os
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, timezone

import requests

import threads_api
import tiktok_api
import youtube_api

G = "https://graph.facebook.com/v24.0"
PAGE_ID = os.getenv("FACEBOOK_PAGE_ID", "111460408546782")
# жовта сторінка «Антикризовий медіа-центр» (36 тис.): бот бачить її з 12.11.2026 — Тетяна призначила її
# основному портфоліо («Призначити партнерів», дозвіл «Статистика») і системному користувачу
YELLOW_PAGE_ID = os.getenv("FACEBOOK_YELLOW_PAGE_ID", "414302258746592")
DAYS = int(os.getenv("ANALYTICS_DAYS", "7"))
NOW = datetime.now(timezone.utc)
SINCE = NOW - timedelta(days=DAYS)
PREV = SINCE - timedelta(days=DAYS)
# Facebook і Instagram рахують охоплення цілими днями й дораховують із запізненням, тож остання доба завжди
# неповна. Для їхнього охоплення беремо лише ЗАКРИТІ дні: DAYS днів до вчора включно проти DAYS днів перед
# ними (рішення Юлі 13.11.2026; до того звіт за добу показував «−85%» через неповну сьогоднішню добу).
_YDAY = (NOW.astimezone(ZoneInfo("Europe/Kyiv")) - timedelta(days=1)).date()
CLOSED = [_YDAY - timedelta(days=i) for i in range(DAYS)]               # закриті дні звіту
CLOSED_PREV = [_YDAY - timedelta(days=DAYS + i) for i in range(DAYS)]   # стільки ж днів перед ними


def closed_label() -> str:
    # 28.11.2026: «за вчора (27.11)» – щоб не плутати охоплення сторінки (вчорашній повний день)
    # з дописами нижче (останні 24 год)
    a, b = min(CLOSED), max(CLOSED)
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


def delta(cur, prev) -> str:
    if not cur or not prev:
        return ""
    p = round((cur - prev) / prev * 100)
    return f" ({'+' if p >= 0 else ''}{p}%)"


def short(text: str, n: int = 60) -> str:
    t = " ".join((text or "").split())
    return html.escape(t[:n] + ("…" if len(t) > n else "")) or "(без тексту)"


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
RUBRICS = [("🗺 DeepState", lambda p: is_deepstate(p["text"])),
           ("🕯 Меморіал", lambda p: is_memorial(p["text"])),
           ("🗓 Листівки", is_kartka)]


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
    start = datetime.combine(min(CLOSED_PREV) - timedelta(days=2), datetime.min.time(), timezone.utc)
    js = get(url, metric=metric, period="day", since=int(start.timestamp()), until=int(NOW.timestamp()),
             access_token=tok)
    days: dict = {}
    for m in js.get("data", []):
        for v in m.get("values") or []:
            if isinstance(v.get("value"), (int, float)) and v.get("end_time"):
                d = (datetime.fromisoformat(v["end_time"].replace("+0000", "+00:00")) - timedelta(days=1)).date()
                days[d] = int(v["value"])
    if not days:
        return None, None
    cur = sum(days.get(d, 0) for d in CLOSED) if any(d in days for d in CLOSED) else None
    prev = sum(days.get(d, 0) for d in CLOSED_PREV) if any(d in days for d in CLOSED_PREV) else None
    return cur, prev


# ============================ FACEBOOK ============================
def facebook(PAGE_ID: str = PAGE_ID):
    tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    if not tok:
        return None
    pg = get(f"{G}/{PAGE_ID}", fields="access_token,name,followers_count", access_token=tok)
    if "error" in pg:
        log(f"FB: {pg['error'].get('message')}")
        return None
    ptok = pg.get("access_token", tok)
    out = {"name": pg.get("name"), "followers": pg.get("followers_count"), "posts": []}
    # охоплення сторінки: пробуємо актуальні назви показників по черзі
    for metric in ("page_impressions_unique", "page_total_media_view_unique", "page_views_total"):
        cur, prev = _closed_reach(f"{G}/{PAGE_ID}/insights", metric, ptok)
        if cur is not None:
            out.update(reach=cur, reach_prev=prev, reach_metric=metric, reach_label=closed_label())
            break
    posts = get(f"{G}/{PAGE_ID}/posts", fields="id,message,created_time,permalink_url,shares,"
                "reactions.summary(true).limit(0),comments.summary(true).limit(0)",
                since=int(SINCE.timestamp()), limit=50, access_token=ptok)
    for p in posts.get("data", []):
        eng = ((p.get("reactions") or {}).get("summary", {}).get("total_count", 0)
               + (p.get("comments") or {}).get("summary", {}).get("total_count", 0)
               + (p.get("shares") or {}).get("count", 0))
        reach = None
        for metric in ("post_impressions_unique", "post_total_media_view_unique"):
            reach = _metric(get(f"{G}/{p['id']}/insights", metric=metric, access_token=ptok))
            if reach is not None:
                break
        out["posts"].append({"id": p.get("id"), "text": p.get("message", ""), "url": p.get("permalink_url"),
                             "reach": reach, "eng": eng,
                             "react": (p.get("reactions") or {}).get("summary", {}).get("total_count", 0),
                             "comm": (p.get("comments") or {}).get("summary", {}).get("total_count", 0)})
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


def _fb_reels(page_id: str, ptok: str, posts: list) -> None:
    """Reels сторінки (28.11.2026): /posts їх може не віддавати, тож добираємо окремо й не дублюємо.
    Будь-яка помилка тут лише пишеться в журнал і звіт не ламає."""
    try:
        js = get(f"{G}/{page_id}/video_reels", fields="id,description,created_time,permalink_url",
                 since=int(SINCE.timestamp()), limit=25, access_token=ptok)
        if "error" in js:
            log(f"FB Reels ({page_id}): {js['error'].get('message')}")
            return
        n = 0
        for v in js.get("data", []):
            ct = v.get("created_time")
            if ct and datetime.fromisoformat(ct.replace("+0000", "+00:00")) < SINCE:
                continue
            vid = str(v.get("id"))
            if any(str(p.get("id", "")).endswith("_" + vid) for p in posts):
                continue   # уже є серед дописів
            reach = None
            for metric in ("post_impressions_unique", "blue_reels_play_count"):
                reach = _metric(get(f"{G}/{vid}/video_insights", metric=metric, access_token=ptok))
                if reach is not None:
                    break
            url = v.get("permalink_url") or ""
            if url.startswith("/"):
                url = "https://www.facebook.com" + url
            posts.append({"id": vid, "text": v.get("description") or "", "url": url or None, "reach": reach,
                          "eng": 0, "react": 0, "comm": 0, "reel": True})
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
    out = {"name": acc.get("username"), "followers": acc.get("followers_count"), "posts": []}
    cur, prev = _closed_reach(f"{G}/{ig}/insights", "reach", ptok)
    out.update(reach=cur, reach_prev=prev, reach_label=closed_label())
    media = get(f"{G}/{ig}/media", fields="id,caption,timestamp,permalink,like_count,comments_count",
                limit=50, access_token=ptok)
    for m in media.get("data", []):
        ts = datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00"))
        if ts < SINCE:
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
    prev = threads_api.account_insights(PREV, SINCE, log)
    out = {"name": me.get("username"), "followers": threads_api.followers(log),
           "reach": cur.get("views"), "reach_prev": prev.get("views"), "posts": []}
    posts = get(f"{threads_api.GRAPH}/{me['id']}/threads", fields="id,text,timestamp,permalink",
                since=int(SINCE.timestamp()), limit=50, access_token=tok)
    for p in posts.get("data", []):
        ins = get(f"{threads_api.GRAPH}/{p['id']}/insights", metric="views,likes,replies,reposts", access_token=tok)
        vals = {m["name"]: (m.get("values") or [{}])[0].get("value", 0) for m in ins.get("data", [])}
        out["posts"].append({"text": p.get("text", ""), "url": p.get("permalink"), "reach": vals.get("views"),
                             "eng": vals.get("likes", 0) + vals.get("replies", 0) + vals.get("reposts", 0),
                             "react": vals.get("likes", 0), "comm": vals.get("replies", 0)})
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
    lines = [f"<b>{title}</b>"]
    if d.get("reach") is not None:
        lbl = f" {d['reach_label']}" if d.get("reach_label") else ""   # «Охоплення сторінки за 12.11: …»
        lines.append(f"{reach_word}{lbl}: {fmt(d['reach'])}{delta(d.get('reach'), d.get('reach_prev'))}")
    lines += _gain_lines(d)
    import followers   # «(+2)» — зміна за період з власного щоденного запису (рішення 13.11.2026)
    lines.append(f"Підписники: {fmt(d.get('followers'))}"
                 + (followers.delta(key, d.get("followers"), SINCE, NOW) if key else ""))
    posts = d["posts"]
    lines.append(f"Нові дописи {'за останні 7 днів' if DAYS == 7 else 'за останні 24 год' if DAYS == 1 else f'за останні {DAYS} дн.'}: {len(posts)}")
    if any("comm" in p for p in posts):   # реакції й коментарі — щоб бачити, де реагують і що модерувати
        lines.append(f"Реакції: {fmt(sum(p.get('react', 0) for p in posts))} · "
                     f"коментарі: {fmt(sum(p.get('comm', 0) for p in posts))}")
    key = (lambda p: p["reach"] or 0) if any(p["reach"] for p in posts) else (lambda p: p["eng"])
    top = sorted(posts, key=key, reverse=True)[:3]
    for i, p in enumerate(top, 1):
        val = f"{fmt(p['reach'])} охопл." if p["reach"] is not None else f"{fmt(p['eng'])} взаємодій"
        if p.get("comm"):
            val += f", коментарі: {fmt(p['comm'])}"
        name = ("🎬 Reels: " if p.get("reel") else "") + short(p["text"])
        lines.append(f"{i}. <a href=\"{p['url']}\">{name}</a> — {val}" if p.get("url") else f"{i}. {name} — {val}")
    in_rubric = set()
    for label, test in RUBRICS:
        rp = [p for p in posts if test(p)]
        if not rp:
            continue
        in_rubric.update(id(p) for p in rp)
        avg = sum((p["reach"] or 0) for p in rp) / len(rp)
        lines.append(f"{label}: {len(rp)} доп., {'охоплення' if len(rp) == 1 else 'середнє охоплення'} {fmt(avg)}"
                     + (f", коментарів: {fmt(sum(p.get('comm', 0) for p in rp))}" if any("comm" in p for p in rp) else ""))
    if in_rubric:
        others = [p for p in posts if id(p) not in in_rubric]
        if others:
            avg_o = sum((p["reach"] or 0) for p in others) / len(others)
            lines.append(f"📰 Інші дописи: {len(others)}, середнє охоплення {fmt(avg_o)}")
    return lines + [""]


def _gain_lines(d: dict) -> list[str]:
    g = d.get("gains")
    if not g:
        return []
    if g.get("pending"):
        return ["<i>Що саме дало охоплення сторінки – з 30.11 (бот щоранку записує охоплення дописів).</i>"]
    items = g["items"]
    per = (f"{g['to']:%d.%m}" if g["from"] == g["to"] else f"{g['from']:%d.%m}–{g['to']:%d.%m}")
    out = [f"Найбільше охоплення за {per} дали:" if items else f"Дописи сторінки за {per} охоплення не набрали."]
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
        name = short(p.get("text"), 50)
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
        out.append(f"<i>Знімки є лише з {g['from']:%d.%m} – розкладка неповна.</i>")
    return out


def build() -> str:
    # Період — ковзний: останні DAYS×24 год до моменту запуску. Тому для доби — 9.11 20:24 – 10.11 20:24,
    # а не «10.11–10.11» (рішення 10.11.2026). Час — київський.
    from zoneinfo import ZoneInfo
    kyiv = ZoneInfo("Europe/Kyiv")
    s_, e_ = SINCE.astimezone(kyiv), NOW.astimezone(kyiv)
    label = (f"{s_:%d.%m %H:%M} – {e_:%d.%m %H:%M}" if DAYS <= 3 else f"{s_:%d.%m}–{e_:%d.%m}")
    lines = [f"📊 <b>Аналітика АКМЦ: {label}</b>", ""]
    tg = telegram()
    lines += [f"<b>Telegram @acmc_ua</b>", f"Підписники: {fmt(tg)}{telegram_delta(tg)}", ""]
    # жовта — основна й більша, тож першою (рішення Юлі 12.11.2026)
    if YELLOW_PAGE_ID:
        lines += section("Facebook «АКМЦ» (жовта)", facebook(YELLOW_PAGE_ID), "Охоплення сторінки", "fb_yellow")
    lines += section("Facebook «АКМЦ. У фокусі» (біла)", facebook(), "Охоплення сторінки", "fb_white")
    lines += section("Instagram acmc.ua", instagram(), "Охоплення", "instagram")
    lines += section("Threads acmc.ua", threads(), "Перегляди", "threads")
    if os.getenv("TIKTOK_REFRESH_TOKEN", "").strip():
        lines += section("TikTok @acmc.ua", tiktok_api.stats(SINCE, log), "Перегляди нових відео", "tiktok")
    lines += youtube_api.sections(SINCE, log)
    per = "останню добу" if DAYS == 1 else f"останні {DAYS} дн."
    prev = "попередньої доби" if DAYS == 1 else ("попереднього тижня" if DAYS == 7 else f"попередніх {DAYS} дн.")
    lines.append(f"<i>Охоплення — за {per}, у дужках — зміна до {prev}. Facebook і Instagram — лише за "
                 f"повні дні (до вчора), бо останню добу вони дораховують із запізненням. «Найбільше дали» – скільки дописи сторінки набрали за ці дні, зокрема старі; «решта» – те, чого бот не бачить.</i>")
    return "\n".join(lines)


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
    parts, cur = [], ""
    for block in text.split("\n\n"):
        if cur and len(cur) + 2 + len(block) > 3800:
            parts.append(cur)
            cur = block
        else:
            cur = f"{cur}\n\n{block}" if cur else block
    if cur:
        parts.append(cur)
    first = None
    for i, part in enumerate(parts):
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          data={"chat_id": chat, "message_thread_id": os.getenv("THREAD_ANALYTICS", "5"),
                                "text": part, "parse_mode": "HTML", "disable_notification": "true" if i else "false",
                                "disable_web_page_preview": "true"}, timeout=40).json()
        if not r.get("ok"):
            log(f"Не вдалося надіслати (частина {i + 1} з {len(parts)}): {r}")
            break
        first = first or r["result"]["message_id"]
    else:
        log(f"Звіт надіслано ({len(parts)} повід.)." if len(parts) > 1 else "Звіт надіслано.")
    if first:
        remember_report(DAYS, first)


LAST_FILE = ".analytics_last.json"   # {днів: [час, id повідомлення]}; між запусками — у кеші GitHub Actions


def remember_report(days: int, msg_id: int) -> None:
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

if __name__ == "__main__":
    report = build()
    # звіт на вимогу: хто замовив (26.11.2026). ORDERED_BY = «1=Ім'я;7=Ім'я» від ondemand.py
    import html as _html
    _who = dict(x.split("=", 1) for x in os.getenv("ORDERED_BY", "").split(";") if "=" in x).get(str(DAYS), "").strip()
    if _who:
        report += f"\n\n👤 Замовлення: {_html.escape(_who)}"
    log(report)
    if os.getenv("DRY_RUN", "0") != "1":
        send(report)
