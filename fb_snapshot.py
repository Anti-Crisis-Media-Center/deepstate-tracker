"""Щоденний знімок охоплення дописів обох сторінок FB (28.11.2026, рішення Юлі).

Навіщо: охоплення сторінки за день включає ВСЕ, що люди бачили від сторінки, – і старі дописи, і
кроспостинг у групи від імені сторінки, і сторіз. А список у звіті показував лише нові дописи. Тепер щоранку
записуємо загальне (накопичене) охоплення кожного допису за 30 днів; різниця між двома ранками = скільки
допис набрав за день, хоч би коли його опублікували. Що лишається від охоплення сторінки понад суму дописів –
групи (кроспостинг від імені сторінки бот не бачить: API груп Meta закрила у 2024), сторіз, Reels тощо.

Запуск: .github/workflows/fb-snapshot.yml щодня ~10:20 за Києвом (день Facebook закінчується о 10:00 за
Києвом – це північ за тихоокеанським часом). Файл: data/fb_reach_snapshots.json {дата: {сторінка: {допис: {...}}}}.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

G = "https://graph.facebook.com/v24.0"
PAGES = {"yellow": os.getenv("FACEBOOK_YELLOW_PAGE_ID", "414302258746592"),
         "white": os.getenv("FACEBOOK_PAGE_ID", "111460408546782")}
FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "fb_reach_snapshots.json")
KEEP_DAYS = 40
METRICS = ("post_impressions_unique", "post_total_media_view_unique")


def log(m):
    print(m, flush=True)


def _get(url, **params):
    try:
        return requests.get(url, params=params, timeout=60).json()
    except Exception as e:  # noqa: BLE001
        return {"error": {"message": str(e)}}


def _val(ins) -> int | None:
    for m in (ins or {}).get("data", []):
        if "total_value" in m:
            return int(m["total_value"].get("value") or 0)
        vals = m.get("values") or []
        if vals and isinstance(vals[0].get("value"), (int, float)):
            return int(vals[0]["value"])
    return None


def page_posts(page_id: str, tok: str, days: int = 30) -> dict:
    """{id допису: {reach, text, url, created, shares}} для дописів сторінки за останні days днів."""
    pg = _get(f"{G}/{page_id}", fields="access_token", access_token=tok)
    if "error" in pg:
        log(f"{page_id}: {pg['error'].get('message')}")
        return {}
    ptok = pg.get("access_token", tok)
    since = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())
    base = "id,message,created_time,permalink_url,shares"
    out: dict = {}
    for metric in METRICS:   # охоплення одним запитом разом із дописами; не вийшло – наступний показник
        js = _get(f"{G}/{page_id}/posts", fields=f"{base},insights.metric({metric})", since=since, limit=100,
                  access_token=ptok)
        if "error" not in js:
            break
        log(f"{page_id}: {metric}: {js['error'].get('message')}")
    else:
        return {}
    while True:
        for p in js.get("data", []):
            out[p["id"]] = {"reach": _val(p.get("insights")), "text": " ".join((p.get("message") or "").split())[:90],
                            "url": p.get("permalink_url"), "created": p.get("created_time"),
                            "shares": (p.get("shares") or {}).get("count", 0)}
        nxt = (js.get("paging") or {}).get("next")
        if not nxt or len(out) > 400:
            break
        try:
            js = requests.get(nxt, timeout=60).json()
        except Exception:  # noqa: BLE001
            break
    return out


RETRIES = int(os.getenv("SNAP_RETRIES", "3"))
RETRY_WAIT_S = int(os.getenv("SNAP_RETRY_WAIT_S", "180"))


def take(tok: str) -> dict:
    """22.12.2026 (Юля, «Роби»): Meta інколи відповідає «unexpected error… retry later» – тоді сторінка
    поверталася порожньою й записувалася як {} (а це в звіті = «увесь накопичений охват за один день»).
    Тепер: порожню сторінку пробуємо ще RETRIES разів через RETRY_WAIT_S с; не вийшло – сторінку
    НЕ записуємо (звіт покаже «немає даних», а не хибний приріст)."""
    import time
    snap = {name: page_posts(pid, tok) for name, pid in PAGES.items()}
    for attempt in range(1, RETRIES + 1):
        empty = [n for n, posts in snap.items() if not posts]
        if not empty:
            break
        log(f"Порожні сторінки {empty} – повтор {attempt}/{RETRIES} через {RETRY_WAIT_S} с")
        time.sleep(RETRY_WAIT_S)
        for n in empty:
            snap[n] = page_posts(PAGES[n], tok)
    for n in [n for n, posts in snap.items() if not posts]:
        log(f"{n}: даних немає після повторів – сторінку в знімок не записую")
        snap.pop(n)
    return snap


def load() -> dict:
    try:
        return json.load(open(FILE))
    except Exception:  # noqa: BLE001
        return {}


def gains(snaps: dict, page: str, day_from, day_to, live: dict | None = None) -> list[dict] | None:
    """Скільки кожен допис набрав за дні day_from..day_to включно (дні Facebook). Знімок, зроблений уранці
    дня D, = стан на кінець дня D-1. Тож приріст = знімок(day_to+1) − знімок(day_from); якщо кінцевого знімка
    ще нема (звіт раніше за ранковий запуск) – беремо live (поточні значення). None – якщо даних немає."""
    start = snaps.get(str(day_from), {}).get(page)
    end = snaps.get(str(day_to + timedelta(days=1)), {}).get(page)
    if end is None and live is not None:
        end = live.get(page)
    if start is None or not end:
        return None
    res = []
    for pid, p in end.items():
        if p.get("reach") is None:
            continue
        before = (start.get(pid) or {}).get("reach") or 0
        g = p["reach"] - before
        if g > 0:
            res.append({**p, "id": pid, "gain": g,
                        "new_shares": p.get("shares", 0) - (start.get(pid) or {}).get("shares", 0)})
    return sorted(res, key=lambda x: x["gain"], reverse=True)


if __name__ == "__main__":
    tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    if not tok:
        raise SystemExit("Немає FACEBOOK_PAGE_TOKEN")
    today = datetime.now(ZoneInfo("Europe/Kyiv")).date()
    snaps = load()
    # 5.12.2026: запуск подвійний (розклад GitHub + cron-job.org). Перший знімок дня – найближчий до 10:00,
    # тож пізніший запуск (GitHub буває на години пізніше) його не перезаписує. FORCE=1 – перезаписати.
    if str(today) in snaps and os.getenv("FORCE", "0") != "1":
        log(f"Знімок {today} уже є – пропускаю")
        raise SystemExit(0)
    snap = take(tok)
    for name, posts in snap.items():
        log(f"{name}: дописів {len(posts)}, з охопленням {sum(1 for p in posts.values() if p['reach'] is not None)}")
    if not any(snap.values()):
        raise SystemExit("Порожній знімок – не записую")
    snaps[str(today)] = snap
    for d in sorted(snaps)[:-KEEP_DAYS]:
        snaps.pop(d, None)
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    json.dump(snaps, open(FILE, "w"), ensure_ascii=False, separators=(",", ":"))
    log(f"Записано знімок {today}")
