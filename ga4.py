"""Google Analytics 4 сайту acmc.ua (9.12.2026).

Читає статистику сайту через Google Analytics Data API службовим акаунтом kartky-bot@acmc-kartky
(роль «Користувач із правами перегляду» в ресурсі acmc.ua). Ключ – секрет GOOGLE_SA_JSON (той самий, що в листівок).
До самого сайту бот не звертається.

Перевірка вручну: Actions → «Службове — перевірка GA4» → Run workflow.
"""
import json
import os
import sys

import requests

PROPERTY = os.getenv("GA4_PROPERTY_ID", "360970576").strip()
API = f"https://analyticsdata.googleapis.com/v1beta/properties/{PROPERTY}:runReport"


def _token() -> str:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    info = json.loads(os.environ["GOOGLE_SA_JSON"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/analytics.readonly"])
    creds.refresh(Request())
    return creds.token


def run_report(body: dict, token: str | None = None) -> dict:
    r = requests.post(API, json=body, timeout=60, headers={"Authorization": f"Bearer {token or _token()}"})
    if r.status_code != 200:
        raise RuntimeError(f"GA4 {r.status_code}: {r.text[:400]}")
    return r.json()


def rows(resp: dict) -> list[list[str]]:
    return [[d["value"] for d in row.get("dimensionValues", [])] + [m["value"] for m in row.get("metricValues", [])]
            for row in resp.get("rows", [])]



# ---- Підозрілий трафік – схоже на ботів (9.12.2026, рішення Юлі) ----
# Бот = відвідування без взаємодії (GA4: менше 10 с, без прокрутки й кліків) + «напряму» + з комп'ютера + не з України.
# Українці за кордоном рахуються як читачі, якщо хоч трохи взаємодіяли зі сторінкою.
COUNTRY_UA = {"Singapore": "Сінгапур", "United States": "США", "Brazil": "Бразилія", "China": "Китай",
              "Colombia": "Колумбія", "United Kingdom": "Велика Британія", "Argentina": "Аргентина", "Vietnam": "В'єтнам",
              "Ecuador": "Еквадор", "Russia": "Росія", "Venezuela": "Венесуела", "Mexico": "Мексика", "Pakistan": "Пакистан",
              "Germany": "Німеччина", "Indonesia": "Індонезія", "India": "Індія", "Netherlands": "Нідерланди",
              "France": "Франція", "Poland": "Польща", "Hong Kong": "Гонконг", "Turkey": "Туреччина", "Japan": "Японія",
              "Ireland": "Ірландія", "Canada": "Канада", "Bangladesh": "Бангладеш", "Philippines": "Філіппіни"}
LAST_BOTS: dict = {}   # для тривоги в «Помилки» після тижневого автозвіту


def _bot_filter() -> dict:
    return {"andGroup": {"expressions": [
        {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "(direct)", "matchType": "EXACT"}}},
        {"filter": {"fieldName": "deviceCategory", "stringFilter": {"value": "desktop", "matchType": "EXACT"}}},
        {"notExpression": {"filter": {"fieldName": "country", "stringFilter": {"value": "Ukraine", "matchType": "EXACT"}}}},
    ]}}


def bot_stats(start: str, end: str, total: int, tok: str) -> dict:
    """Скільки відвідувань схожі на ботів: без взаємодії, напряму, з комп'ютера, не з України."""
    rng = [{"startDate": start, "endDate": end}]
    by_c = run_report({"dateRanges": rng, "dimensions": [{"name": "country"}],
                       "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}],
                       "dimensionFilter": _bot_filter(), "limit": 50}, tok)
    countries = sorted(((c, int(n) - int(e)) for c, n, e in rows(by_c)), key=lambda x: -x[1])
    bots = sum(n for _, n in countries)
    by_p = run_report({"dateRanges": rng, "dimensions": [{"name": "landingPage"}],
                       "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}],
                       "dimensionFilter": _bot_filter(), "limit": 20}, tok)
    pages = sorted(((p, int(n) - int(e)) for p, n, e in rows(by_p)), key=lambda x: -x[1])
    return {"bots": bots, "share": round(bots / total * 100) if total else 0,
            "countries": [COUNTRY_UA.get(c, c) for c, n in countries[:3] if n > 0],
            "page": pages[0] if pages and pages[0][1] > 0 else None}


def bot_line(b: dict, prev: dict | None, fmt) -> str:
    if not b["bots"]:
        return "Схоже на ботів: майже немає"
    grow = prev is not None and prev["share"] and b["share"] >= 10 and b["share"] >= prev["share"] * 1.5
    # 9.12.2026 (Юля): завжди жовтий трикутник – щоб помітно; на різкий стрибок – ще й позначка «різкий стрибок»
    line = (f"⚠️ Схоже на ботів{' – <b>різкий стрибок!</b>' if grow else ''}: {fmt(b['bots'])} відвідувань ({b['share']}%)"
            + (f", попередній період – {prev['share']}%" if prev is not None else "")
            + (f"; переважно {', '.join(b['countries'])}" if b["countries"] else ""))
    if b["page"] and b["page"][1] >= max(20, b["bots"] * 0.2):
        import html as _h
        line += f"; найбільше на {_h.escape(b['page'][0])} ({fmt(b['page'][1])})"
    return line


# ---- Розділ «Сайт acmc.ua» для звіту аналітики (9.12.2026) ----
# Не статті – у топ не беремо. /47454-2/ – порожній допис 15.06.2022; 9.12.2026 перевірено: 100% переглядів –
# «напряму», без джерела, з комп'ютерів у Сінгапурі, США, Бразилії, Китаї – це боти, а не читачі.
SKIP_PAGES = ["/47454-2/"]
UTM_LABELS = {"tekst": "посилання в тексті", "komentar": "у коментарі", "komentar2h": "коментар через 2 год",
              "prevyu": "лінк-превʼю", "grupy": "дописи в групах", "profil": "профіль"}
MEDIUM_LABELS = {"zhovta": "Жовта FB", "bila": "Біла FB"}


def _group(source: str, medium: str) -> str:
    s, m = source.lower(), medium.lower()
    if m in ("zhovta", "bila") or "facebook" in s or s in ("fb", "m.facebook.com", "l.facebook.com", "lm.facebook.com"):
        return "Facebook"
    if "instagram" in s:
        return "Instagram"
    if "threads" in s:
        return "Threads"
    if s == "(direct)":
        return "Напряму (Telegram, Viber, закладки)"
    if s == "ukr.net":
        return "ukr.net"
    if s == "news.google.com" or "news.google" in s:
        return "Google News"
    if m == "organic":
        return "Пошук (Google, Bing)"
    if "chatgpt" in s or "perplexity" in s or "gemini" in s or m == "ai-assistant":
        return "ШІ-асистенти"
    if "t.me" in s or "telegram" in s:
        return "Telegram"
    return "Інші сайти"


def _clean_title(title: str) -> str:
    return " ".join(title.replace(" - Антикризовий медіа-центр", "").replace(" – Антикризовий медіа-центр", "").split())


def site_section(days: int, fmt, delta, log=print, part: str = "full") -> list[str]:
    """Сайт за повні дні (GA4 дораховує останню добу із запізненням): останні days днів до вчора."""
    from datetime import date, timedelta
    try:
        tok = _token()
    except Exception as e:  # noqa: BLE001
        log(f"GA4: немає доступу ({e})")
        return ["<b>Сайт acmc.ua</b>: дані недоступні (немає ключа Google)", ""]
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    pend, pstart = start - timedelta(days=1), start - timedelta(days=days)
    cur = [{"startDate": start.isoformat(), "endDate": end.isoformat()}]
    both = cur + [{"startDate": pstart.isoformat(), "endDate": pend.isoformat()}]
    try:
        tot = run_report({"dateRanges": both, "metrics": [{"name": "sessions"}, {"name": "totalUsers"},
                                                           {"name": "screenPageViews"}]}, tok)
        src = run_report({"dateRanges": cur, "dimensions": [{"name": "sessionSource"}, {"name": "sessionMedium"}],
                          "metrics": [{"name": "sessions"}], "limit": 200}, tok)
        utm = run_report({"dateRanges": cur, "dimensions": [{"name": "sessionMedium"}, {"name": "sessionManualAdContent"},
                                                             {"name": "sessionSource"}],
                          "metrics": [{"name": "sessions"}], "limit": 50,
                          "dimensionFilter": {"filter": {"fieldName": "sessionMedium",
                                                         "inListFilter": {"values": ["zhovta", "bila", "acmc"]}}}}, tok)
        top = run_report({"dateRanges": cur, "dimensions": [{"name": "pageTitle"}, {"name": "pagePath"}],
                          "metrics": [{"name": "screenPageViews"}], "limit": 6,
                          "dimensionFilter": {"notExpression": {"filter": {"fieldName": "pagePath", "inListFilter": {
                              "values": ["/"] + SKIP_PAGES}}}},
                          "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}]}, tok)
    except Exception as e:  # noqa: BLE001
        log(f"GA4: помилка {e}")
        return ["<b>Сайт acmc.ua</b>: дані тимчасово недоступні", ""]
    # підсумки: рядки з dateRange date_range_0 / date_range_1
    vals = {}
    for row in tot.get("rows", []):
        dr = next((d["value"] for d in row.get("dimensionValues", []) if d["value"].startswith("date_range")), "date_range_0")
        vals[dr] = [int(m["value"]) for m in row["metricValues"]]
    c, p = vals.get("date_range_0", [0, 0, 0]), vals.get("date_range_1", [None, None, None])
    per = f"{end:%d.%m}" if days == 1 else f"{start:%d.%m}–{end:%d.%m}"
    # 9.12.2026 (Юля: «як каша») – пронумеровані розділи з порожнім рядком між ними, списки замість полотна
    sections: list[tuple[str, list[str]]] = []
    visits = [f"• Усього: <b>{fmt(c[0])}</b>{delta(c[0], p[0])}",
              f"• Читачі: {fmt(c[1])}{delta(c[1], p[1])}",
              f"• Перегляди сторінок: {fmt(c[2])}{delta(c[2], p[2])}"]
    try:
        b = bot_stats(start.isoformat(), end.isoformat(), c[0], tok)
        pb = bot_stats(pstart.isoformat(), pend.isoformat(), p[0] or 0, tok) if p[0] else None
        if b["bots"]:
            visits.insert(1, f"• Без схожих на ботів ≈ <b>{fmt(c[0] - b['bots'])}</b>")
        visits.append(bot_line(b, pb, fmt))
        LAST_BOTS.update({"cur": b, "prev": pb, "per": per})
    except Exception as e:  # noqa: BLE001
        log(f"GA4: боти – помилка {e}")
    sections.append(("Відвідування", visits))
    groups: dict[str, int] = {}
    for s_, m, n in rows(src):
        groups[_group(s_, m)] = groups.get(_group(s_, m), 0) + int(n)
    if groups:
        total = sum(groups.values()) or 1
        bots_n = (LAST_BOTS.get("cur") or {}).get("bots", 0) if LAST_BOTS.get("per") == per else 0
        src_lines = []
        for name, n in sorted(groups.items(), key=lambda x: -x[1])[:7]:
            line = f"• {name} – {fmt(n)} ({round(n / total * 100)}%)"
            if name.startswith(("Пошук", "Google News")):   # 9.12.2026: деталі – у «Що заходить» (Search Console)
                line += (" – деталі нижче, у «Агрегатори і Google»" if part == "full"
                         else " – деталі в «📰 Що заходить»")
            if name.startswith("Напряму") and bots_n:   # боти рахуються лише серед «напряму» – див. _bot_filter
                line = (f"• {name} – {fmt(n)} ({round(n / total * 100)}%), ⚠️ з них схожі на ботів ≈ {fmt(bots_n)}; "
                        f"справжніх ≈ {fmt(max(n - bots_n, 0))}")
            src_lines.append(line)
        sections.append(("Звідки прийшли", src_lines))
    marks = rows(utm)
    if marks:
        by_med: dict[str, list] = {}
        for med, content, source, n in marks:
            name = MEDIUM_LABELS.get(med) or source.capitalize()
            by_med.setdefault(name, []).append((UTM_LABELS.get(content, content), int(n)))
        lines = []
        for name, items in sorted(by_med.items(), key=lambda x: -sum(n for _, n in x[1])):
            items.sort(key=lambda x: -x[1])
            lines.append(f"• {name}: " + ", ".join(f"{lbl} {fmt(n)}" for lbl, n in items))
        sections.append(("З наших соцмереж (UTM-мітки)", lines))
    tops = rows(top)
    if tops:
        import html as _h
        sections.append(("Топ статей на сайті (перегляди)", [
            f'{i}. <a href="https://acmc.ua{_h.escape(path)}">{_h.escape(_clean_title(title)[:70] + ("…" if len(_clean_title(title)) > 70 else ""))}</a> – {fmt(n)}'
            for i, (title, path, n) in enumerate(tops[:5], 1)]))
    try:   # 9.12.2026: Discover, Google News, пошук – із Search Console
        import gsc

        def _title(path: str) -> str | None:
            r = rows(run_report({"dateRanges": [{"startDate": "90daysAgo", "endDate": "yesterday"}],
                                 "dimensions": [{"name": "pageTitle"}], "metrics": [{"name": "screenPageViews"}],
                                 "limit": 1, "dimensionFilter": {"filter": {"fieldName": "pagePath",
                                                                            "stringFilter": {"value": path}}}}, tok))
            return _clean_title(r[0][0]) if r else None
        agg: list[str] = []
        try:   # ukr.net – з Google Analytics, той самий період, що й увесь звіт
            uk = rows(run_report({"dateRanges": cur, "dimensions": [{"name": "pageTitle"}, {"name": "pagePath"}],
                                  "metrics": [{"name": "screenPageViews"}], "limit": 5,
                                  "dimensionFilter": {"filter": {"fieldName": "sessionSource", "stringFilter": {
                                      "value": "ukr.net", "matchType": "CONTAINS"}}},
                                  "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}]}, tok))
            if uk:
                import html as _h
                n_uk = groups.get("ukr.net", 0)
                p_uk = rows(run_report({"dateRanges": [{"startDate": pstart.isoformat(), "endDate": pend.isoformat()}],
                                        "metrics": [{"name": "sessions"}],
                                        "dimensionFilter": {"filter": {"fieldName": "sessionSource", "stringFilter": {
                                            "value": "ukr.net", "matchType": "CONTAINS"}}}}, tok))
                p_uk = int(p_uk[0][0]) if p_uk else None
                agg += [f"🟦 ukr.net ({per}): відвідування – <b>{fmt(n_uk)}</b>{delta(n_uk, p_uk)}", "", "Що читали:"]
                for i, (title, path, n) in enumerate(uk, 1):
                    t = _clean_title(title)
                    t = t[:65] + ("…" if len(t) > 65 else "")
                    agg.append(f'  {i}. <a href="https://acmc.ua{_h.escape(path)}">{_h.escape(t)}</a> – {fmt(n)}')
        except Exception as e:  # noqa: BLE001
            log(f"GA4: ukr.net – помилка {e}")
        sub, lines = gsc.section(days, fmt, delta, _title, log)
        if lines:
            agg += ([""] if agg else []) + [f"<i>{sub}:</i>", ""] + lines
        if agg:
            sections.append(("Агрегатори і Google – що заходить", agg))
    except Exception as e:  # noqa: BLE001
        log(f"Search Console: {e}")
    keep = {"traffic": ("Відвідування", "Звідки прийшли", "З наших соцмереж (UTM-мітки)"),
            "content": ("Топ статей на сайті (перегляди)", "Агрегатори і Google – що заходить")}.get(part)
    if keep:
        sections = [x for x in sections if x[0] in keep]
    out = [f"<b>🌐 Сайт acmc.ua</b> (повні дні: {per})"] if part == "full" else []
    for i, (title, lines) in enumerate(sections, 1):
        out += ["", f"<b>{i}. {title}:</b>", ""] + lines   # 9.12.2026 (Юля): двокрапка й порожній рядок – «щоб око відпочивало»
    out.append("")
    return out


if __name__ == "__main__":
    tok = _token()
    days = int(os.getenv("DAYS", "7"))
    page = os.getenv("PAGE", "").strip()
    if page:   # звідки приходять на одну сторінку
        rng = [{"startDate": f"{days}daysAgo", "endDate": "yesterday"}]
        for dims in (["sessionSource", "sessionMedium"], ["pageReferrer"], ["deviceCategory", "country"]):
            r = run_report({"dateRanges": rng, "dimensions": [{"name": d} for d in dims],
                            "metrics": [{"name": "screenPageViews"}], "limit": 15,
                            "dimensionFilter": {"filter": {"fieldName": "pagePath", "stringFilter": {"value": page}}},
                            "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}]}, tok)
            print(f"\n{page} за {days} дн. – {' / '.join(dims)}:")
            for row in rows(r):
                print("  " + " / ".join(row[:-1]) + f" – {row[-1]}")
        sys.exit(0)
    rng = [{"startDate": f"{days}daysAgo", "endDate": "yesterday"}]
    tot = run_report({"dateRanges": rng, "metrics": [{"name": "sessions"}, {"name": "totalUsers"},
                                                      {"name": "screenPageViews"}]}, tok)
    print(f"GA4 ресурс {PROPERTY}, {days} дн.: сесії / користувачі / перегляди =", rows(tot))
    src = run_report({"dateRanges": rng, "dimensions": [{"name": "sessionSource"}, {"name": "sessionMedium"}],
                      "metrics": [{"name": "sessions"}], "limit": 15,
                      "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}]}, tok)
    print("Джерела (source / medium – сесії):")
    for s, m, n in rows(src):
        print(f"  {s} / {m} – {n}")
    utm = run_report({"dateRanges": rng, "dimensions": [{"name": "sessionSource"}, {"name": "sessionMedium"},
                                                         {"name": "sessionManualAdContent"}],
                      "metrics": [{"name": "sessions"}], "limit": 30,
                      "dimensionFilter": {"filter": {"fieldName": "sessionMedium",
                                                     "inListFilter": {"values": ["zhovta", "bila", "acmc"]}}}}, tok)
    print("UTM-мітки АКМЦ (source / medium / content – сесії):")
    for r in rows(utm):
        print("  " + " / ".join(r[:-1]) + f" – {r[-1]}")
    fmt = lambda n: f"{int(n):,}".replace(",", " ") if n is not None else "—"  # noqa: E731
    dl = lambda c, p: "" if not p else f" ({round((c - p) / p * 100):+d}%)"  # noqa: E731
    import re as _re
    for part in ("full", "traffic", "content"):
        txt = "\n".join(site_section(days, fmt, dl, part=part))
        print(f"\n--- Розділ звіту: {part} (видимих символів: {len(_re.sub(r'<[^>]+>', '', txt))}) ---")
        print(txt)
    sys.exit(0)
