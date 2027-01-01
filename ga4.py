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


RETRY_WAITS = (30, 60)  # секунди між повторами, якщо Google не відповів або перевантажений


def post_retry(url: str, **kw) -> requests.Response:
    """POST до API Google з повтором: тайм-аут, обрив з'єднання, 429 або 5xx – чекаємо й пробуємо ще."""
    import time
    kw.setdefault("timeout", 60)
    for i, wait in enumerate((*RETRY_WAITS, None)):
        try:
            r = requests.post(url, **kw)
            if r.status_code != 429 and r.status_code < 500:
                return r
            why = f"HTTP {r.status_code}"
        except (requests.Timeout, requests.ConnectionError) as e:
            if wait is None:
                raise
            why = type(e).__name__
            r = None
        if wait is None:
            return r
        print(f"Google не відповів ({why}), повтор {i + 1} за {wait} с", file=sys.stderr)
        time.sleep(wait)


END_DATE = None   # 14.12.2026: звіт за конкретні дати – останній день періоду (інакше вчора)


def _end():
    from datetime import date, timedelta
    return END_DATE or (date.today() - timedelta(days=1))


def run_report(body: dict, token: str | None = None) -> dict:
    r = post_retry(API, json=body, headers={"Authorization": f"Bearer {token or _token()}"})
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
    """Групи, де живуть боти (сесії без жодної дії в них рахуємо як «схожі на ботів»):
    1) напряму, з комп'ютера, не з України (9.12.2026);
    2) «з ukr.net», але не з України (1.01.2027: з кінця жовтня боти маскуються під переходи ukr.net –
       закордонні «з ukr.net» мали 64–72% залучених до жовтня, 14% у грудні; справжні читачі ukr.net – з України)."""
    not_ua = {"notExpression": {"filter": {"fieldName": "country", "stringFilter": {"value": "Ukraine", "matchType": "EXACT"}}}}
    return {"orGroup": {"expressions": [
        {"andGroup": {"expressions": [
            {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "(direct)", "matchType": "EXACT"}}},
            {"filter": {"fieldName": "deviceCategory", "stringFilter": {"value": "desktop", "matchType": "EXACT"}}},
            not_ua]}},
        {"andGroup": {"expressions": [
            {"filter": {"fieldName": "sessionSource", "stringFilter": {"value": "ukr.net", "matchType": "CONTAINS"}}},
            not_ua]}},
    ]}}


def bot_stats(start: str, end: str, total: int, tok: str) -> dict:
    """Скільки відвідувань схожі на ботів: без жодної дії, у групах із _bot_filter. Окремо – скільки з них «з ukr.net»."""
    rng = [{"startDate": start, "endDate": end}]
    by_c = run_report({"dateRanges": rng, "dimensions": [{"name": "country"}, {"name": "sessionSource"}],
                       "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}],
                       "dimensionFilter": _bot_filter(), "limit": 500}, tok)
    per_c: dict[str, int] = {}
    ukr = 0
    for c, src, n, e in rows(by_c):
        k = int(n) - int(e)
        per_c[c] = per_c.get(c, 0) + k
        if "ukr.net" in src.lower():
            ukr += k
    countries = sorted(per_c.items(), key=lambda x: -x[1])
    bots = sum(per_c.values())
    by_p = run_report({"dateRanges": rng, "dimensions": [{"name": "landingPage"}],
                       "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}],
                       "dimensionFilter": _bot_filter(), "limit": 20}, tok)
    pages = sorted(((p, int(n) - int(e)) for p, n, e in rows(by_p)), key=lambda x: -x[1])
    return {"bots": bots, "share": round(bots / total * 100) if total else 0, "ukr": ukr, "direct": bots - ukr,
            "countries": [COUNTRY_UA.get(c, c) for c, n in countries[:3] if n > 0],
            "page": pages[0] if pages and pages[0][1] > 0 else None}


def bot_line(b: dict, prev: dict | None, fmt) -> str:
    if not b["bots"]:
        return "Схоже на ботів: майже немає"
    grow = prev is not None and prev["share"] and b["share"] >= 10 and b["share"] >= prev["share"] * 1.5
    # 9.12.2026 (Юля): завжди жовтий трикутник – щоб помітно; на різкий стрибок – ще й позначка «різкий стрибок»
    line = (f"⚠️ Схоже на ботів{' – <b>різкий стрибок!</b>' if grow else ''}: {fmt(b['bots'])} відвідувань ({b['share']}%)"
            + (f", попередній період – {prev['share']}%" if prev is not None else "")
            + (f"; переважно {', '.join(b['countries'])}" if b["countries"] else "")
            + " (ознаки: з-за кордону, з комп'ютера або «з ukr.net», 0 секунд, жодної дії на сторінці)")
    if b["page"] and b["page"][1] >= max(20, b["bots"] * 0.2):
        import html as _h
        line += f"; найбільше на {_h.escape(b['page'][0])} ({fmt(b['page'][1])})"
    return line


# ---- Розділ «Сайт acmc.ua» для звіту аналітики (9.12.2026) ----
# Не статті – у топ не беремо. /47454-2/ – порожній допис 15.06.2022; 9.12.2026 перевірено: 100% переглядів –
# «напряму», без джерела, з комп'ютерів у Сінгапурі, США, Бразилії, Китаї – це боти, а не читачі.
SKIP_PAGES = ["/47454-2/"]
UTM_LABELS = {"tekst": "посилання в тексті", "komentar": "у коментарі", "komentar2h": "коментар через 2 год",
              "prevyu": "лінк-превʼю", "grupy": "дописи в групах", "profil": "профіль",
              "vidpovid": "у коментарі", "stiker": "сторіз", "storis": "сторіз", "storinka": "дописи на сторінці"}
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
    if "ukr.net" in s:
        return "ukr.net"
    if s == "news.google.com" or "news.google" in s:
        return "Google News"
    if m == "organic":
        return "Пошук (Google, Bing)"
    if s.startswith("chatgpt.com/"):   # 11.12.2026: «chatgpt.com////» – боти з Китаю (1% залучених, 0 с)
        return "⚠️ Боти під виглядом ChatGPT"
    if _ai_name(s) or m == "ai-assistant":
        return "ШІ-асистенти (ChatGPT, Gemini…)"
    if "t.me" in s or "telegram" in s:
        return "Telegram"
    return "Інші сайти"


AI_NAMES = [(("chatgpt", "openai"), "ChatGPT"), (("gemini", "bard"), "Gemini"), (("perplexity",), "Perplexity"),
            (("claude", "anthropic"), "Claude"), (("copilot", "bing.com/chat", "edgeservices"), "Copilot"),
            (("deepseek",), "DeepSeek"), (("grok",), "Grok"), (("meta.ai",), "Meta AI"), (("mistral",), "Mistral")]


def _ai_name(source: str) -> str | None:
    """Назва ШІ-асистента за джерелом GA4; None – не ШІ. «chatgpt.com////…» – боти, не люди."""
    s = source.lower()
    if s.startswith("chatgpt.com/"):
        return None
    for keys, name in AI_NAMES:
        if any(k in s for k in keys):
            return name
    return None


def ai_block(rng: list, tok: str, fmt, title_of, limit: int = 5) -> list[str]:
    """11.12.2026 (Юля): з яких ШІ-асистентів приходять люди і на які статті."""
    import html as _h
    data = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "sessionSource"}, {"name": "landingPage"}],
                            "metrics": [{"name": "sessions"}], "limit": 5000}, tok))
    by_ai: dict[str, int] = {}
    by_page: dict[str, int] = {}
    for src, page, n in data:
        name = _ai_name(src)
        if not name:
            continue
        by_ai[name] = by_ai.get(name, 0) + int(n)
        if page and page != "(not set)":
            page = page.removesuffix("/").removesuffix("/amp").rstrip("/") + "/"
            by_page[page] = by_page.get(page, 0) + int(n)
    if not by_ai:
        return []
    out = ["Хто привів: " + ", ".join(f"{k} {fmt(v)}" for k, v in sorted(by_ai.items(), key=lambda x: -x[1]))]
    tops = [x for x in sorted(by_page.items(), key=lambda x: -x[1]) if x[0] != "/"][:limit]
    if tops:
        out += ["", "На які статті:"]
        for i, (path, n) in enumerate(tops, 1):
            t = title_of(path) or path.strip("/")
            t = t[:65] + ("…" if len(t) > 65 else "")
            out.append(f'  {i}. <a href="https://acmc.ua{_h.escape(path)}">{_h.escape(t)}</a> – {fmt(n)}')
    out += ["", "ℹ️ Це люди, які клікнули посилання на нас у відповіді ШІ. Боти, що маскуються під ChatGPT, "
            "сюди не входять."]
    return out


def _clean_title(title: str) -> str:
    t = title.replace(" - Антикризовий медіа-центр", "").replace(" – Антикризовий медіа-центр", "").replace(" ➜ АКМЦ", "")
    if t.startswith("Антикризовий медіа-центр") and len(t) > 25:   # 11.12.2026: «Антикризовий медіа-центрПлацдарм…»
        t = t[len("Антикризовий медіа-центр"):]
    return " ".join(t.split())


def site_section(days: int, fmt, delta, log=print, part: str = "full", show_title: bool = True) -> list[str]:
    """Сайт за повні дні (GA4 дораховує останню добу із запізненням): останні days днів до вчора."""
    from datetime import date, timedelta
    try:
        tok = _token()
    except Exception as e:  # noqa: BLE001
        log(f"GA4: немає доступу ({e})")
        return ["<b>Сайт acmc.ua</b>: дані недоступні (немає ключа Google)", ""]
    end = _end()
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
    visits = [f"• Усього за Google Analytics: <b>{fmt(c[0])}</b>{delta(c[0], p[0])}",
              f"• Користувачі (пристрої) за Google Analytics: {fmt(c[1])}{delta(c[1], p[1])}",
              f"• Перегляди сторінок: {fmt(c[2])}{delta(c[2], p[2])}"]
    try:
        b = bot_stats(start.isoformat(), end.isoformat(), c[0], tok)
        pb = bot_stats(pstart.isoformat(), pend.isoformat(), p[0] or 0, tok) if p[0] else None
        if b["bots"]:
            pr = (p[0] - pb["bots"]) if (p[0] and pb) else None
            visits.insert(1, f"• ✅ Реальні читачі (без схожих на ботів) ≈ <b>{fmt(c[0] - b['bots'])}</b>{delta(c[0] - b['bots'], pr)}")
        visits.append(bot_line(b, pb, fmt))
        if part == "full" and b["bots"]:
            visits.append("ℹ️ Донорам і рекламодавцям показуємо «реальних читачів». Боти – це відвідування без жодної дії "
                          "(0 секунд, жодного кліку) з-за кордону з комп'ютера напряму або під виглядом ukr.net. "
                          "Справжні читачі ukr.net – з України, їх не відкидаємо. Цифра приблизна: частина ботів "
                          "вдає людей краще, частина людей іде за 2 секунди.")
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
            if name.startswith(("Пошук", "Google News", "ШІ-асистенти")):   # 9.12.2026: деталі – у «Що заходить» (Search Console)
                where = "«Із ШІ-асистентів»" if name.startswith("ШІ") else "«Агрегатори і Google»"
                line += (f" – деталі нижче, у {where}" if part == "full"
                         else " – деталі в «💛 Що заходить»")
            cur_b = (LAST_BOTS.get("cur") or {}) if bots_n else {}
            if name.startswith("Напряму") and cur_b.get("direct"):   # боти – див. _bot_filter
                line = (f"• {name} – {fmt(n)} ({round(n / total * 100)}%), ⚠️ з них схожі на ботів ≈ {fmt(cur_b['direct'])}; "
                        f"справжніх ≈ {fmt(max(n - cur_b['direct'], 0))}")
            if name == "ukr.net" and cur_b.get("ukr"):
                line = (f"• {name} – {fmt(n)} ({round(n / total * 100)}%), ⚠️ з них схожі на ботів ≈ {fmt(cur_b['ukr'])}; "
                        f"справжніх ≈ {fmt(max(n - cur_b['ukr'], 0))}")
            src_lines.append(line)
        sections.append(("Звідки прийшли", src_lines))
    marks = rows(utm)
    if marks:
        by_med: dict[str, list] = {}
        for med, content, source, n in marks:
            name = MEDIUM_LABELS.get(med) or source.capitalize()
            # 18.12.2026 (Юля): біла – лише «на сторінці» (будь-який формат) і «дописи в групах»
            lbl = "дописи на сторінці" if med == "bila" and content != "grupy" else UTM_LABELS.get(content, content)
            if source.lower() == "threads" and content == "tekst":   # 21.12.2026: як у генераторі
                lbl = "в дописі (лінк-превʼю)"
            by_med.setdefault(name, []).append((lbl, int(n)))
        for name in by_med:   # однакові підписи – додаємо
            acc: dict[str, int] = {}
            for lbl, n in by_med[name]:
                acc[lbl] = acc.get(lbl, 0) + n
            by_med[name] = list(acc.items())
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
                ub = (LAST_BOTS.get("cur") or {}).get("ukr", 0) if LAST_BOTS.get("per") == per else 0
                agg += [f"🟦 ukr.net ({per}): відвідування з ботами – <b>{fmt(n_uk)}</b>{delta(n_uk, p_uk)}"]
                if ub:
                    agg += [f"  ✅ чисті (реальні читачі) ≈ <b>{fmt(max(n_uk - ub, 0))}</b>",
                            f"  ⚠️ схожі на ботів ≈ {fmt(ub)} ({round(ub / n_uk * 100) if n_uk else 0}%) – з-за кордону, 0 секунд, жодної дії"]
                agg += ["  Звірка: кліки за ці дні – у кабінеті ukr.net (у Тані). До статті зазвичай доходить 74–75% кліків: "
                        "частина людей закриває сторінку до завантаження або читає текст на самому ukr.net.",
                        "", "Що читали:"]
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
    try:   # 11.12.2026: ШІ-асистенти
        def _t(path: str) -> str | None:
            r = rows(run_report({"dateRanges": cur, "dimensions": [{"name": "pageTitle"}],
                                 "metrics": [{"name": "screenPageViews"}], "limit": 1,
                                 "dimensionFilter": {"filter": {"fieldName": "pagePath", "stringFilter": {
                                     "value": path.rstrip("/"), "matchType": "BEGINS_WITH"}}},
                                 "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}]}, tok))
            return _clean_title(r[0][0]) if r else None
        ai = ai_block(cur, tok, fmt, _t)
        if ai:
            sections.append(("Із ШІ-асистентів (ChatGPT, Gemini, Claude…)", ai))
    except Exception as e:  # noqa: BLE001
        log(f"GA4: ШІ-асистенти – помилка {e}")
    keep = {"traffic": ("Відвідування", "Звідки прийшли", "З наших соцмереж (UTM-мітки)"),
            "content": ("Топ статей на сайті (перегляди)", "Агрегатори і Google – що заходить",
                        "Із ШІ-асистентів (ChatGPT, Gemini, Claude…)")}.get(part)
    if keep:
        sections = [x for x in sections if x[0] in keep]
    out = [f"<b>🌐 Сайт acmc.ua</b> (повні дні: {per})"] if part == "full" and show_title else []
    for i, (title, lines) in enumerate(sections, 1):
        out += ["", f"<b>{i}. {title}:</b>", ""] + lines   # 9.12.2026 (Юля): двокрапка й порожній рядок – «щоб око відпочивало»
    out.append("")
    return out


# ---- «👥 Аудиторія» (9.12.2026, запит Тані: поведінка, інтереси, хто читає) ----
# Усе рахуємо за «залученими» відвідуваннями (GA4: ≥10 с, або 2+ сторінки, або дія) – боти майже не взаємодіють,
# тож китайські/сінгапурські «відвідувачі» тут відпадають самі. Окуповані міста не показуємо (політика АКМЦ).
OCCUPIED_CITIES = {"Donetsk", "Luhansk", "Mariupol", "Makiivka", "Horlivka", "Yenakiieve", "Alchevsk", "Khartsyzk",
                   "Sievierodonetsk", "Severodonetsk", "Lysychansk", "Rubizhne", "Bakhmut", "Avdiivka", "Debaltseve",
                   "Melitopol", "Berdiansk", "Berdyansk", "Simferopol", "Sevastopol", "Kerch", "Yalta", "Yevpatoria",
                   "Krasnyi Luch", "Antratsyt", "Sverdlovsk", "Stakhanov", "Kadiivka", "Snizhne", "Torez", "Shakhtarsk",
                   "Khrestivka", "Chystiakove", "Volnovakha", "Starobilsk", "Krasnodon", "Sorokyne", "Dovzhansk"}
CITY_UA = {"Kyiv": "Київ", "Dnipro": "Дніпро", "Lviv": "Львів", "Kharkiv": "Харків", "Odesa": "Одеса",
           "Poltava": "Полтава", "Vinnytsia": "Вінниця", "Cherkasy": "Черкаси", "Zaporizhzhia": "Запоріжжя",
           "Kramatorsk": "Краматорськ", "Sloviansk": "Слов'янськ", "Kropyvnytskyi": "Кропивницький",
           "Kryvyi Rih": "Кривий Ріг", "Ivano-Frankivsk": "Івано-Франківськ", "Ternopil": "Тернопіль",
           "Khmelnytskyi": "Хмельницький", "Rivne": "Рівне", "Lutsk": "Луцьк", "Zhytomyr": "Житомир",
           "Chernivtsi": "Чернівці", "Uzhhorod": "Ужгород", "Sumy": "Суми", "Chernihiv": "Чернігів",
           "Mykolaiv": "Миколаїв", "Kherson": "Херсон", "Bila Tserkva": "Біла Церква", "Kremenchuk": "Кременчук",
           "Kamianske": "Кам'янське", "Pavlohrad": "Павлоград", "Druzhkivka": "Дружківка", "Brovary": "Бровари",
           "Irpin": "Ірпінь", "Bucha": "Буча", "Oleksandriia": "Олександрія", "Kostiantynivka": "Костянтинівка",
           "Warsaw": "Варшава", "Berlin": "Берлін", "Prague": "Прага", "London": "Лондон", "Krakow": "Краків",
           "Wroclaw": "Вроцлав", "Vienna": "Відень", "Munich": "Мюнхен", "Hamburg": "Гамбург"}
COUNTRY_NAMES = dict(COUNTRY_UA, **{"Ukraine": "Україна", "Czechia": "Чехія", "Spain": "Іспанія", "Italy": "Італія",
                                    "Lithuania": "Литва", "Latvia": "Латвія", "Estonia": "Естонія", "Slovakia": "Словаччина",
                                    "Austria": "Австрія", "Sweden": "Швеція", "Norway": "Норвегія", "Finland": "Фінляндія",
                                    "Denmark": "Данія", "Belgium": "Бельгія", "Switzerland": "Швейцарія", "Portugal": "Португалія",
                                    "Romania": "Румунія", "Moldova": "Молдова", "Hungary": "Угорщина", "Bulgaria": "Болгарія",
                                    "Israel": "Ізраїль", "Georgia": "Грузія", "Kazakhstan": "Казахстан", "Indonesia": "Індонезія",
                                    "Netherlands": "Нідерланди", "Canada": "Канада", "Ireland": "Ірландія",
                                    "Turkey": "Туреччина", "Türkiye": "Туреччина", "India": "Індія"})
AGE_UA = {"18-24": "18–24", "25-34": "25–34", "35-44": "35–44", "45-54": "45–54", "55-64": "55–64", "65+": "65+"}
INTEREST_UA = {
    "Avid News Readers": "читають багато новин", "Avid Political News Readers": "політичні новини",
    "Avid Local News Readers": "місцеві новини", "Entertainment News Enthusiasts": "розважальні новини",
    "Avid Business News Readers": "бізнес-новини", "Avid World News Readers": "світові новини",
    "Soccer Fans": "футбол", "Sports Fans": "спорт", "Health & Fitness Buffs": "здоров'я і фітнес",
    "Avid Investors": "інвестиції", "Aspiring Chefs": "кулінарія", "Cooking Enthusiasts": "кулінарія",
    "Travel Buffs": "подорожі", "Technophiles": "технології", "Shopping Enthusiasts": "покупки",
    "Pop Music Fans": "поп-музика", "Music Lovers": "музика", "Home Decor Enthusiasts": "домашній декор",
    "Movie Lovers": "кіно", "TV Lovers": "серіали й ТБ", "Pet Lovers": "домашні тварини",
    "Do-It-Yourselfers": "зроби сам", "Green Living Enthusiasts": "екологія", "Bookworms": "книжки",
    "Family-Focused": "сім'я", "Value Shoppers": "економні покупки", "Gamers": "ігри", "Auto Enthusiasts": "авто",
    "Business Professionals": "бізнес і кар'єра", "Outdoor Enthusiasts": "активний відпочинок",
    "Fashionistas": "мода", "Beauty Mavens": "краса", "Art & Theater Aficionados": "мистецтво й театр",
    "Frequently Dines Out": "ресторани", "Fast Food Cravers": "фастфуд", "Gardening Enthusiasts": "садівництво",
    "Political Junkies": "політика", "Mobile Enthusiasts": "смартфони", "Social Media Enthusiasts": "соцмережі",
    "Comics & Animation Fans": "комікси й анімація", "Avid Readers": "читання", "Hunters & Shooters": "полювання",
}


def site_summary(days: int, log=print) -> dict | None:
    """12.12.2026: для короткого тижневого підсумку – відвідування без схожих на ботів (зараз і попередній
    період) і найпопулярніша стаття. Заодно заповнює LAST_BOTS для тривоги про ботів."""
    from datetime import date, timedelta
    try:
        tok = _token()
        end = _end()
        start = end - timedelta(days=days - 1)
        pend, pstart = start - timedelta(days=1), start - timedelta(days=days)
        both = [{"startDate": start.isoformat(), "endDate": end.isoformat()},
                {"startDate": pstart.isoformat(), "endDate": pend.isoformat()}]
        tot = run_report({"dateRanges": both, "metrics": [{"name": "sessions"}]}, tok)
        vals = {}
        for row in tot.get("rows", []):
            dr = next((d["value"] for d in row.get("dimensionValues", []) if d["value"].startswith("date_range")),
                      "date_range_0")
            vals[dr] = int(row["metricValues"][0]["value"])
        c, p = vals.get("date_range_0", 0), vals.get("date_range_1")
        b = bot_stats(start.isoformat(), end.isoformat(), c, tok)
        pb = bot_stats(pstart.isoformat(), pend.isoformat(), p or 0, tok) if p else None
        per = f"{end:%d.%m}" if days == 1 else f"{start:%d.%m}–{end:%d.%m}"
        LAST_BOTS.update({"cur": b, "prev": pb, "per": per})
        top = rows(run_report({"dateRanges": both[:1], "dimensions": [{"name": "pageTitle"}, {"name": "pagePath"}],
                               "metrics": [{"name": "screenPageViews"}], "limit": 1,
                               "dimensionFilter": {"notExpression": {"filter": {"fieldName": "pagePath", "inListFilter": {
                                   "values": ["/"] + SKIP_PAGES}}}},
                               "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}]}, tok))
        return {"real": c - b.get("bots", 0), "real_prev": (p - pb.get("bots", 0)) if (p and pb) else None,
                "top": (_clean_title(top[0][0]), top[0][1], int(top[0][2])) if top else None}
    except Exception as e:  # noqa: BLE001
        log(f"GA4: підсумок – помилка {e}")
        return None


def audience_section(days: int, fmt, log=print) -> list[str]:
    from datetime import date, timedelta
    try:
        tok = _token()
        end = _end()
        start = end - timedelta(days=days - 1)
        rng = [{"startDate": start.isoformat(), "endDate": end.isoformat()}]

        def rep(dims, metrics, limit=50, order=None, flt=None):
            body = {"dateRanges": rng, "dimensions": [{"name": d} for d in dims],
                    "metrics": [{"name": m} for m in metrics], "limit": limit,
                    "orderBys": [{"metric": {"metricName": order or metrics[0]}, "desc": True}]}
            if flt:
                body["dimensionFilter"] = flt
            return rows(run_report(body, tok))
        nobot = {"notExpression": _bot_filter()}
        tot = rep([], ["sessions", "engagedSessions", "userEngagementDuration", "activeUsers"], flt=nobot)
        nvr = rep(["newVsReturning"], ["engagedSessions", "activeUsers"])
        dev = rep(["deviceCategory"], ["engagedSessions"])
        hrs = rep(["hour"], ["engagedSessions"], 24)
        age = rep(["userAgeBracket"], ["activeUsers"], 10)
        gen = rep(["userGender"], ["activeUsers"], 5)
        intr = rep(["brandingInterest"], ["activeUsers"], 40)
        ctry = rep(["country"], ["engagedSessions"], 15)
        city = rep(["city", "country"], ["engagedSessions"], 60)
        art = rep(["pageTitle", "pagePath"], ["screenPageViews", "userEngagementDuration"], 200, flt=nobot)
    except Exception as e:  # noqa: BLE001
        log(f"GA4: аудиторія – помилка {e}")
        return ["Аудиторія: дані тимчасово недоступні", ""]
    import html as _h
    per = f"{end:%d.%m}" if days == 1 else f"{start:%d.%m}–{end:%d.%m}"
    pct = lambda a, b: round(a / b * 100) if b else 0  # noqa: E731
    sections: list[tuple[str, list[str]]] = []
    # 1. поведінка
    s_, eng, dur, _u = (float(x) for x in tot[0]) if tot else (0, 0, 0, 0)
    beh = []
    if s_:
        beh.append(f"• Зацікавлені відвідування (читали ≥10 с, гортали чи клікали): <b>{fmt(int(eng))}</b> – {pct(eng, s_)}% "
                   "від усіх без ботів")
        if eng:
            sec = dur / eng
            beh.append(f"• Середній час на сайті в такому відвідуванні: <b>{int(sec // 60)} хв {int(sec % 60)} с</b>")
    nv = {r[0]: (int(r[1]), int(r[2])) for r in nvr}
    if nv.get("new") and nv.get("returning"):
        allu = nv["new"][1] + nv["returning"][1]
        beh.append(f"• Повертаються: {pct(nv['returning'][1], allu)}% читачів, решта – нові "
                   "(хто повертається, читає уважніше)")
    dv = {r[0]: int(r[1]) for r in dev}
    dall = sum(dv.values())
    if dall:
        beh.append(f"• З телефона – {pct(dv.get('mobile', 0), dall)}%, з комп'ютера – {pct(dv.get('desktop', 0), dall)}%")
    if hrs:
        hs = sorted(((int(h), int(n)) for h, n in hrs), key=lambda x: -x[1])[:3]
        beh.append("• Найбільше читають о " + ", ".join(f"{h}:00" for h, _ in sorted(hs)))
    sections.append(("Як читають", beh))
    # 2. що дочитують
    good = []
    for title, path, views, d in art:
        v, d = int(views), float(d)
        if path in ("/",) + tuple(SKIP_PAGES) or v < max(50, days * 5):
            continue
        good.append((d / v, title, path, v))
    good.sort(reverse=True)
    if good:
        lines = []
        for i, (sec, title, path, v) in enumerate(good[:5], 1):
            t = _clean_title(title)
            t = t[:60] + ("…" if len(t) > 60 else "")
            lines.append(f'  {i}. <a href="https://acmc.ua{_h.escape(path)}">{_h.escape(t)}</a> – '
                         f"{int(sec // 60)} хв {int(sec % 60):02d} с ({fmt(v)} перегл.)")
        sections.append(("Що читають найдовше (середній час на перегляд)", lines))
    # 3. звідки
    geo = []
    call = sum(int(r[1]) for r in ctry)
    ua = next((int(r[1]) for r in ctry if r[0] == "Ukraine"), 0)
    if call:
        abroad = [(COUNTRY_NAMES.get(c, c), int(n)) for c, n in ctry if c not in ("Ukraine", "(not set)", "Russia")][:5]
        geo.append(f"• З України – {pct(ua, call)}%, з-за кордону – {100 - pct(ua, call)}%")
        if abroad:
            geo.append("• За кордоном найбільше: " + ", ".join(f"{c} {fmt(n)}" for c, n in abroad))
    cities = [(CITY_UA.get(c, c), int(n)) for c, k, n in city
              if k == "Ukraine" and c not in OCCUPIED_CITIES and c != "(not set)"][:8]
    if cities:
        geo.append("• Міста України: " + ", ".join(f"{c} {fmt(n)}" for c, n in cities))
    if geo:
        sections.append(("Звідки читають (зацікавлені відвідування)", geo))
    # 4. хто
    who = []
    known_age = [(a, int(n)) for a, n in age if a in AGE_UA]
    ka = sum(n for _, n in known_age)
    if ka:
        known_age.sort(key=lambda x: list(AGE_UA).index(x[0]))
        who.append("• Вік: " + ", ".join(f"{AGE_UA[a]} – {pct(n, ka)}%" for a, n in known_age))
    g = {r[0]: int(r[1]) for r in gen}
    kg = g.get("female", 0) + g.get("male", 0)
    if kg:
        who.append(f"• Жінки – {pct(g.get('female', 0), kg)}%, чоловіки – {pct(g.get('male', 0), kg)}%")
    if intr:
        agg: dict[str, int] = {}
        for name, n in intr:
            leaf = name.split("/")[-1]
            ua_name = INTEREST_UA.get(leaf)
            if ua_name and ua_name not in agg:
                agg[ua_name] = int(n)
        top = sorted(agg.items(), key=lambda x: -x[1])[:7]
        if top:
            who.append("• Інтереси (за Google): " + ", ".join(n for n, _ in top))
    if who:
        allu = sum(int(r[1]) for r in age) or 1
        who.append(f"ℹ️ <i>Вік, стать та інтереси Google знає лише про ~{pct(ka, allu)}% читачів (тих, хто увійшов у "
                   "свій Google-акаунт) – це орієнтир, а не точний портрет.</i>")
        sections.append(("Хто читає", who))
    out: list[str] = []
    for i, (title, lines) in enumerate(sections, 1):
        out += ["", f"<b>{i}. {title}:</b>", ""] + lines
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
