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


def site_section(days: int, fmt, delta, log=print) -> list[str]:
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
    out = [f"<b>Сайт acmc.ua</b> (повні дні: {per})",
           f"Відвідування: {fmt(c[0])}{delta(c[0], p[0])}",
           f"Читачі: {fmt(c[1])}{delta(c[1], p[1])} · перегляди сторінок: {fmt(c[2])}{delta(c[2], p[2])}"]
    groups: dict[str, int] = {}
    for s, m, n in rows(src):
        groups[_group(s, m)] = groups.get(_group(s, m), 0) + int(n)
    if groups:
        total = sum(groups.values()) or 1
        out.append("Звідки прийшли:")
        for name, n in sorted(groups.items(), key=lambda x: -x[1])[:7]:
            out.append(f"  {name} – {fmt(n)} ({round(n / total * 100)}%)")
    marks = rows(utm)
    if marks:
        out.append("За нашими UTM-мітками:")
        by_med: dict[str, list] = {}
        for med, content, source, n in marks:
            name = MEDIUM_LABELS.get(med) or source.capitalize()
            by_med.setdefault(name, []).append((UTM_LABELS.get(content, content), int(n)))
        for name, items in sorted(by_med.items(), key=lambda x: -sum(n for _, n in x[1])):
            items.sort(key=lambda x: -x[1])
            out.append(f"  {name}: " + ", ".join(f"{lbl} {fmt(n)}" for lbl, n in items))
    tops = rows(top)
    if tops:
        import html as _h
        out.append("Топ статей (перегляди):")
        for i, (title, path, n) in enumerate(tops[:5], 1):
            t = " ".join(title.replace(" - Антикризовий медіа-центр", "").replace(" – Антикризовий медіа-центр", "").split())
            t = t[:70] + ("…" if len(t) > 70 else "")
            out.append(f'{i}. <a href="https://acmc.ua{_h.escape(path)}">{_h.escape(t)}</a> — {fmt(n)}')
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
    print("\n--- Розділ звіту ---")
    print("\n".join(site_section(days, fmt, dl)))
    sys.exit(0)
