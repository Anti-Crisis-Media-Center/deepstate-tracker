"""🔎 Аналіз однієї статті acmc.ua (11.12.2026, запит Тані).

Запуск: ARTICLE_PATH=/назва-статті/ python article.py  (кнопка «🔎 Аналіз статті» в гілці «Аналітика»).
Дані – Google Analytics (GA4) і Search Console, за весь час від першого перегляду до вчора.
Окуповані міста не показуємо (політика АКМЦ). Сирих відповідей API не друкуємо (репозиторій публічний).
"""
import html
import os
import re
import sys
import urllib.parse
from datetime import date, datetime, timedelta

import requests

import ga4
from ga4 import (AGE_UA, CITY_UA, COUNTRY_NAMES, MEDIUM_LABELS, OCCUPIED_CITIES, UTM_LABELS, _bot_filter,
                 _clean_title, _group, rows, run_report)

DAYS_UA = {"0": "нд", "1": "пн", "2": "вт", "3": "ср", "4": "чт", "5": "пт", "6": "сб"}
MIN_DEMO = 30   # менше людей з відомою статтю/віком – не показуємо (і Google часто ховає сам)


def fmt(n) -> str:
    return f"{int(round(n)):,}".replace(",", " ")


def pct(a, b) -> int:
    return round(a / b * 100) if b else 0


def mmss(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60} хв {sec % 60:02d} с" if sec >= 60 else f"{sec} с"


def norm_path(raw: str) -> str | None:
    """Посилання або шлях → «/назва-статті/» (без /amp/, параметрів і домену). None – не стаття acmc.ua."""
    raw = (raw or "").strip()
    if not raw:
        return None
    if "://" not in raw and not raw.startswith("/"):
        raw = "https://" + raw
    u = urllib.parse.urlparse(raw)
    if u.netloc and not re.fullmatch(r"(www\.)?acmc\.(ua|com\.ua)", u.netloc.lower()):
        return None
    p = urllib.parse.unquote(u.path or "/")
    p = re.sub(r"/amp/?$", "/", p)
    if not p.endswith("/"):
        p += "/"
    if p == "/" or re.search(r"\s", p) or len(p) > 300:
        return None
    return p


def variants(path: str) -> list[str]:
    """11.12.2026: «zv’yazok» GA4 може зберігати і як ’, і як %e2%80%99 / %E2%80%99 – шукаємо всі форми."""
    enc = urllib.parse.quote(path, safe="/-_.~")
    return list(dict.fromkeys([path, enc, enc.lower(), re.sub(r"%[0-9a-f]{2}", lambda m: m.group(0).upper(), enc.lower())]))


def build(path: str, tok: str) -> str:
    end = date.today() - timedelta(days=1)
    def one(field):   # «/назва» і «/назва/…» (зокрема /amp/), але не «/назва-2/»; усі форми запису адреси
        ex = []
        for v in variants(path):
            slug = v.rstrip("/")
            ex += [{"filter": {"fieldName": field, "stringFilter": {"value": slug, "matchType": "EXACT"}}},
                   {"filter": {"fieldName": field, "stringFilter": {"value": slug + "/", "matchType": "BEGINS_WITH"}}}]
        return {"orGroup": {"expressions": ex}}
    page, land = one("pagePath"), one("landingPage")

    def rep(dims, metrics, flt, start="2020-01-01", limit=100, order=None):
        body = {"dateRanges": [{"startDate": start, "endDate": end.isoformat()}],
                "dimensions": [{"name": d} for d in dims], "metrics": [{"name": m} for m in metrics],
                "dimensionFilter": flt, "limit": limit}
        if order:
            body["orderBys"] = [{"metric": {"metricName": order}, "desc": True}]
        return rows(run_report(body, tok))

    by_day = rep(["date"], ["screenPageViews"], page, limit=5000)
    by_day = sorted((d, int(n)) for d, n in by_day if int(n) > 0)
    if not by_day:
        return (f"🔎 <b>Аналіз статті</b>\n\nНа сторінці <code>{html.escape(path)}</code> переглядів не знайдено. "
                "Перевірте посилання (стаття acmc.ua, не головна й не рубрика).")
    start = datetime.strptime(by_day[0][0], "%Y%m%d").date()
    s = start.isoformat()
    title_rows = rep(["pageTitle"], ["screenPageViews"], page, s, 1, "screenPageViews")
    title = _clean_title(title_rows[0][0]) if title_rows else path.strip("/")
    tot = rep([], ["screenPageViews", "activeUsers", "userEngagementDuration"], page, s)
    views, users, dur = (float(x) for x in tot[0]) if tot else (0, 0, 0)
    bots = rep([], ["sessions", "engagedSessions"], {"andGroup": {"expressions": [land, _bot_filter()]}}, s)
    bot_n = int(float(bots[0][0]) - float(bots[0][1])) if bots else 0
    out = [f"🔎 <b>Аналіз статті</b>", "",
           f'<a href="https://acmc.ua{html.escape(urllib.parse.quote(path, safe="/-_.~"))}">{html.escape(title)}</a>',
           f"Дані з {start:%d.%m.%Y} (перший перегляд) до {end:%d.%m.%Y}"]
    sections: list[tuple[str, list[str]]] = []

    # 1. перегляди
    v = [f"• Перегляди: <b>{fmt(views)}</b>, читачі: {fmt(users)}"]
    peak = max(by_day, key=lambda x: x[1])
    v.append(f"• Найбільше за день – {datetime.strptime(peak[0], '%Y%m%d'):%d.%m.%Y}: {fmt(peak[1])}")
    first3 = sum(n for d, n in by_day if datetime.strptime(d, "%Y%m%d").date() <= start + timedelta(days=2))
    if 7 <= (end - start).days <= 120:   # для давніх статей GA4 могла почати рахувати не з дня публікації
        v.append(f"• За перші 3 доби – {pct(first3, views)}% усіх переглядів")
    last30 = sum(n for d, n in by_day if datetime.strptime(d, "%Y%m%d").date() > end - timedelta(days=30))
    if (end - start).days > 45:
        v.append(f"• За останні 30 днів – {fmt(last30)}")
    sections.append(("Перегляди", v))

    # 2. звідки прийшли (відвідування, що почалися з цієї статті)
    src = rep(["sessionSource", "sessionMedium", "sessionManualAdContent"], ["sessions"], land, s, 500)
    groups: dict[str, int] = {}
    utm: dict[str, dict[str, int]] = {}
    for so, me, co, n in src:
        groups[_group(so, me)] = groups.get(_group(so, me), 0) + int(n)
        if me in MEDIUM_LABELS or me == "acmc":
            name = MEDIUM_LABELS.get(me) or so.capitalize()
            utm.setdefault(name, {})
            lbl = UTM_LABELS.get(co, co if co not in ("(not set)", "") else "без мітки варіанта")
            utm[name][lbl] = utm[name].get(lbl, 0) + int(n)
    if groups:
        total = sum(groups.values())
        sl = []
        for name, n in sorted(groups.items(), key=lambda x: -x[1])[:7]:
            line = f"• {name} – {fmt(n)} ({pct(n, total)}%)"
            if name.startswith("Напряму") and bot_n:
                line += f", ⚠️ з них схожі на ботів ≈ {fmt(min(bot_n, n))}"
            sl.append(line)
            # 11.12.2026 (Юля): мітки – одразу під своєю соцмережею; решта Facebook – «без наших міток»
            fb_tagged = 0
            for uname, items in sorted(utm.items(), key=lambda x: -sum(x[1].values())):
                if (name == "Facebook") == (uname in MEDIUM_LABELS.values()) and name in ("Facebook", "Instagram", "Threads", "Telegram"):
                    if name != "Facebook" and uname.lower() != name.lower():
                        continue
                    sl.append("  ↳ " + (f"{uname}: " if name == "Facebook" else "") + ", ".join(f"{k} {fmt(m)}" for k, m in sorted(items.items(), key=lambda x: -x[1])))
                    fb_tagged += sum(items.values())
            if name == "Facebook" and n - fb_tagged > 0:
                sl.append(f"  ↳ без наших міток: {fmt(n - fb_tagged)} (поширення, групи, Messenger, чужі дописи)")
        sections.append(("Звідки прийшли", sl))

    # 3. як читали
    r = []
    if users:
        r.append(f"• Середній час читання: <b>{mmss(dur / users)}</b> на читача")
    try:
        sc = rep([], ["eventCount"], {"andGroup": {"expressions": [page, {"filter": {"fieldName": "eventName",
                                       "stringFilter": {"value": "scroll", "matchType": "EXACT"}}}]}}, s)
        scn = int(float(sc[0][0])) if sc else 0
        if scn and views:
            r.append(f"• Догорнули сторінку майже донизу (90%, разом із підвалом сайту): ≈ {min(100, pct(scn, views))}% "
                     "переглядів")
    except Exception as e:  # noqa: BLE001
        print("scroll:", type(e).__name__)
    dev = {d: int(n) for d, n in rep(["deviceCategory"], ["screenPageViews"], page, s)}
    if sum(dev.values()):
        r.append(f"• З телефона – {pct(dev.get('mobile', 0), sum(dev.values()))}%, "
                 f"з комп'ютера – {pct(dev.get('desktop', 0), sum(dev.values()))}%")
    hrs = sorted(((int(h), int(n)) for h, n in rep(["hour"], ["screenPageViews"], page, s, 24)), key=lambda x: -x[1])
    if hrs:
        r.append("• Найбільше читали о " + ", ".join(f"<b>{h}:00</b>" for h, _ in sorted(hrs[:3])))
    if (end - start).days >= 13:
        dws = sorted(((d, int(n)) for d, n in rep(["dayOfWeek"], ["screenPageViews"], page, s, 7)), key=lambda x: -x[1])
        if len(dws) >= 3:
            r.append(f"• Кращі дні: {', '.join(DAYS_UA[d] for d, _ in dws[:2])}; слабші: "
                     f"{', '.join(DAYS_UA[d] for d, _ in dws[-2:])}")
    sections.append(("Як читали", r))

    # 4. географія (зацікавлені відвідування – боти майже не взаємодіють)
    eng = land
    ctry = rep(["country"], ["engagedSessions"], eng, s, 20, "engagedSessions")
    city = rep(["city", "country"], ["engagedSessions"], eng, s, 60, "engagedSessions")
    geo = []
    call = sum(int(n) for _, n in ctry)
    if call:
        ua = next((int(n) for c, n in ctry if c == "Ukraine"), 0)
        geo.append(f"• З України – {pct(ua, call)}%, з-за кордону – {100 - pct(ua, call)}%")
        abroad = [(COUNTRY_NAMES.get(c, c), int(n)) for c, n in ctry if c not in ("Ukraine", "(not set)", "Russia")
                  and int(n) > 0][:5]
        if abroad:
            geo.append("• За кордоном: " + ", ".join(f"{c} {fmt(n)}" for c, n in abroad))
        cities = [(CITY_UA.get(c, c), int(n)) for c, k, n in city
                  if k == "Ukraine" and c not in OCCUPIED_CITIES and c != "(not set)" and int(n) > 0][:8]
        if cities:
            geo.append("• Міста України: " + ", ".join(f"{c} {fmt(n)}" for c, n in cities))
    if geo:
        sections.append(("Звідки читали", geo))

    # 5. стать і вік
    who = []
    age = [(a, int(n)) for a, n in rep(["userAgeBracket"], ["activeUsers"], page, s, 10) if a in AGE_UA]
    gen = {g: int(n) for g, n in rep(["userGender"], ["activeUsers"], page, s, 5)}
    ka = sum(n for _, n in age)
    kg = gen.get("female", 0) + gen.get("male", 0)
    if ka >= MIN_DEMO:
        age.sort(key=lambda x: list(AGE_UA).index(x[0]))
        who.append("• Вік: " + ", ".join(f"{AGE_UA[a]} – {pct(n, ka)}%" for a, n in age))
    if kg >= MIN_DEMO:
        who.append(f"• Жінки – {pct(gen.get('female', 0), kg)}%, чоловіки – {pct(gen.get('male', 0), kg)}%")
    if who:
        who.append(f"ℹ️ Google знає стать і вік лише частини читачів (тут ≈ {pct(max(ka, kg), users)}%).")
    else:
        who.append("• Замало даних: Google знає стать і вік лише частини читачів і на малих цифрах їх ховає.")
    sections.append(("Хто читав", who))

    # 6. пошук Google (Search Console)
    try:
        import gsc
        gt = gsc._token()
        site = next((x["siteUrl"] for x in gsc.sites(gt) if "acmc" in x["siteUrl"]), None)
        if site:
            g_start = max(start, end - timedelta(days=480)).isoformat()
            g_end = (date.today() - timedelta(days=3)).isoformat()
            url = f"{gsc.API}/sites/{urllib.parse.quote(site, safe='')}/searchAnalytics/query"
            rx = "(" + "|".join(re.escape(v) for v in variants(path)) + ")"
            flt = [{"filters": [{"dimension": "page", "operator": "includingRegex", "expression": rx}]}]
            hdr = {"Authorization": f"Bearer {gt}"}
            body = {"startDate": g_start, "endDate": g_end, "type": "web", "dimensionFilterGroups": flt}
            t = requests.post(url, json=body, headers=hdr, timeout=60).json().get("rows", [])
            q = requests.post(url, json=dict(body, dimensions=["query"], rowLimit=6), headers=hdr,
                              timeout=60).json().get("rows", [])
            dsc = requests.post(url, json=dict(body, type="discover"), headers=hdr, timeout=60).json().get("rows", [])
            gl = []
            if t:
                gl.append(f"• Пошук: покази {fmt(t[0]['impressions'])}, переходи {fmt(t[0]['clicks'])}, "
                          f"середня позиція {round(t[0]['position'])}")
            if dsc and dsc[0].get("impressions"):
                gl.append(f"• Discover: покази {fmt(dsc[0]['impressions'])}, переходи {fmt(dsc[0]['clicks'])}")
            if q:
                gl.append("• Що шукали:")
                for x in sorted(q, key=lambda x: (-x["clicks"], -x["impressions"]))[:5]:
                    gl.append(f"  – «{html.escape(x['keys'][0])}» – покази {fmt(x['impressions'])}, "
                              f"переходи {fmt(x['clicks'])}, позиція {round(x['position'])}")
            if gl:
                gl.append(f"ℹ️ Google – за {datetime.fromisoformat(g_start):%d.%m.%Y}–"
                          f"{datetime.fromisoformat(g_end):%d.%m.%Y} (Search Console – із запізненням 2–3 дні).")
                sections.append(("Google", gl))
    except Exception as e:  # noqa: BLE001
        print("Search Console:", type(e).__name__)

    for i, (t, lines) in enumerate(sections, 1):
        if lines:
            out += ["", f"<b>{i}. {t}:</b>", ""] + lines
    who_ord = next((v for k, v in (x.split("=", 1) for x in os.getenv("ORDERED_BY", "").split(";") if "=" in x)
                    if k.startswith("article:") and norm_path(k[len("article:"):]) == path), "")
    if who_ord.strip():
        out += ["", f"👤 Замовлення: {html.escape(who_ord.strip())}"]
    return "\n".join(out)


def _vis(t: str) -> int:
    return len(html.unescape(re.sub(r"<[^>]+>", "", t)))


def send(text: str) -> None:
    tok = os.getenv("ANALYTICS_BOT_TOKEN", "").strip()
    chat = os.getenv("ANALYTICS_CHAT_ID", "").strip() or os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if os.getenv("DRY_RUN") == "1" or not tok or not chat:
        print(text)
        return
    parts, cur = [], ""
    for block in text.split("\n\n"):
        if cur and _vis(cur) + 2 + _vis(block) > 3900:
            parts.append(cur)
            cur = block
        else:
            cur = f"{cur}\n\n{block}" if cur else block
    parts.append(cur)
    for i, part in enumerate(parts):
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", timeout=60,
                          data={"chat_id": chat, "message_thread_id": os.getenv("THREAD_ANALYTICS", "5"), "text": part,
                                "parse_mode": "HTML", "disable_web_page_preview": "true",
                                "disable_notification": "true" if i else "false"})
        if not r.json().get("ok"):
            print("Telegram: не надіслано", r.status_code)


if __name__ == "__main__":
    path = norm_path(os.getenv("ARTICLE_PATH", "") or (sys.argv[1] if len(sys.argv) > 1 else ""))
    if not path:
        send("🔎 Не схоже на посилання на статтю acmc.ua. Надішліть повне посилання, напр. https://acmc.ua/назва-статті/")
        sys.exit(0)
    try:
        send(build(path, ga4._token()))
    except Exception as e:  # noqa: BLE001
        print("Помилка:", type(e).__name__, str(e)[:200])
        send("⚠️ Аналіз статті не вдався (помилка Google Analytics). Спробуйте за кілька хвилин; не вийде – напишіть Юлі.")
