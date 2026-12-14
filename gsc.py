"""Google Search Console сайту acmc.ua (9.12.2026).

Discover, Google News і пошук Google – дані, яких немає в Google Analytics.
Той самий службовий акаунт kartky-bot@acmc-kartky (дозвіл «Обмежений» у Search Console), ключ – секрет GOOGLE_SA_JSON.
Перевірка вручну: Actions → «Службове — перевірка GA4» → Run workflow (з галочкою Search Console).
"""
import datetime as dt
import json
import os
import urllib.parse

import requests

API = "https://searchconsole.googleapis.com/webmasters/v3"



END_DATE = None   # 14.12.2026: звіт за конкретні дати – не пізніше за останній день періоду


def _gend():
    import datetime as _dt
    lag = _dt.date.today() - _dt.timedelta(days=3)   # Search Console запізнюється на 2–3 дні
    return min(END_DATE, lag) if END_DATE else lag

def _token() -> str:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    info = json.loads(os.environ["GOOGLE_SA_JSON"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/webmasters.readonly"])
    creds.refresh(Request())
    return creds.token


def sites(token: str) -> list[dict]:
    r = requests.get(f"{API}/sites", headers={"Authorization": f"Bearer {token}"}, timeout=60)
    r.raise_for_status()
    return r.json().get("siteEntry", [])


def query(token: str, site: str, start: str, end: str, search_type: str, dims: list[str] | None = None,
          limit: int = 10) -> list[dict]:
    url = f"{API}/sites/{urllib.parse.quote(site, safe='')}/searchAnalytics/query"
    body = {"startDate": start, "endDate": end, "type": search_type, "rowLimit": limit}
    if dims:
        body["dimensions"] = dims
    import ga4
    r = ga4.post_retry(url, json=body, headers={"Authorization": f"Bearer {token}"})
    if r.status_code != 200:
        raise RuntimeError(f"GSC {r.status_code}: {r.text[:300]}")
    return r.json().get("rows", [])


def _total(rows_: list[dict]) -> int:
    return int(rows_[0]["clicks"]) if rows_ else 0


def section(days: int, fmt, delta, title_of=None, log=print) -> tuple[str, list[str]]:
    """Розділ «Google» для звіту про сайт: (підзаголовок, рядки). Search Console запізнюється на 2–3 дні,
    тому період зсунутий: останні days днів, що закінчуються 3 дні тому.
    Для журналістів: що саме підхопив Discover і як він поводиться за 3 місяці (сплески)."""
    import html as _h
    try:
        tok = _token()
        site = next((x["siteUrl"] for x in sites(tok) if "acmc" in x["siteUrl"]), None)
        if not site:
            return "", []
        end = _gend()
        start = end - dt.timedelta(days=days - 1)
        pend, pstart = start - dt.timedelta(days=1), start - dt.timedelta(days=days)
        cur, prev = (str(start), str(end)), (str(pstart), str(pend))
        per = f"{end:%d.%m}" if days == 1 else f"{start:%d.%m}–{end:%d.%m}"

        def link(url: str, n: int) -> str:
            path = urllib.parse.urlparse(url).path.removesuffix("amp/")
            t = (title_of(path) if title_of else None) or path.strip("/").split("/")[-1]
            t = t[:65] + ("…" if len(t) > 65 else "")
            return f'<a href="{_h.escape(url)}">{_h.escape(t)}</a> – {fmt(n)}'

        out: list[str] = []
        for typ, name, dim, n_top, intro in (
                ("discover", "🔥 Discover («Рекомендації» – стрічка Google на телефоні)", "page", 5, "Що підхопив:"),
                ("web", "🔎 Пошук Google", "query", 5, "📈 За якими запитами знайшли наш сайт:"),
                ("googleNews", "📰 Google News", "page", 3, "Найбільше:")):
            c = _total(query(tok, site, *cur, typ))
            p = _total(query(tok, site, *prev, typ))
            if out:
                out.append("")
            out.append(f"{name}: переходи – <b>{fmt(c)}</b>{delta(c, p)}")
            tops = [r for r in query(tok, site, *cur, typ, [dim], n_top + 3) if int(r["clicks"]) >= 2][:n_top]
            if tops:
                out += ["", intro]
                for i, r in enumerate(tops, 1):
                    n = int(r["clicks"])
                    out.append(f"  {i}. «{_h.escape(r['keys'][0])}» – {fmt(n)}" if dim == "query"
                               else f"  {i}. {link(r['keys'][0], n)}")
            if typ == "web":   # 10.12.2026 (Юля): запити, де нас показали, але клікнули на когось іншого
                o_start = end - dt.timedelta(days=max(days, 28) - 1)
                rows_ = query(tok, site, str(o_start), str(end), "web", ["query"], 1000)
                miss = [r for r in rows_ if r.get("impressions", 0) >= 50 and 5 <= r.get("position", 0) <= 30
                        and r.get("clicks", 0) / max(r.get("impressions", 1), 1) < 0.03]
                miss.sort(key=lambda r: -r["impressions"])
                if miss:
                    out += ["", f"📉 Де нас бачать, але не клікають ({o_start:%d.%m}–{end:%d.%m}; запит, де Google "
                                "показав наш сайт, але ми не нагорі – люди клікнули на інших):"]
                    for i, r in enumerate(miss[:5], 1):
                        out.append(f"  {i}. «{_h.escape(r['keys'][0])}» – покази {fmt(int(r['impressions']))}, "
                                   f"переходи {fmt(int(r['clicks']))}, позиція {round(r['position'])}")
            if typ == "discover":   # картина за 3 місяці – Discover приходить сплесками
                q_end, q_start = end, end - dt.timedelta(days=89)
                daily = query(tok, site, str(q_start), str(q_end), typ, ["date"], 100)
                if daily:
                    total = sum(int(r["clicks"]) for r in daily)
                    peak = max(daily, key=lambda r: r["clicks"])
                    pday = dt.date.fromisoformat(peak["keys"][0])
                    avg = total / 90
                    line = (f"Переходи за 3 місяці: {fmt(total)}, у середньому {fmt(round(avg))} на день; "
                            f"найбільший сплеск {pday:%d.%m} – {fmt(int(peak['clicks']))}")
                    top_day = query(tok, site, str(pday), str(pday), typ, ["page"], 1)
                    if top_day:
                        line += " (" + link(top_day[0]["keys"][0], int(top_day[0]["clicks"])) + ")"
                    out += ["", line]
                    if days >= 7 and avg:
                        ratio = c / days / avg
                        verdict = ("вище" if ratio >= 1.3 else "нижче" if ratio <= 0.7 else "на рівні")
                        out += [""]; out.append(f"Цей період – {verdict} звичайного для Discover (≈{fmt(round(c / days))} на день).")
        return f"Далі – Google (Search Console, {per}; дані запізнюються на 2–3 дні)", out
    except Exception as e:  # noqa: BLE001
        log(f"Search Console: помилка {e}")
        return "", []


if __name__ == "__main__":
    t = _token()
    ss = sites(t)
    print("Сайти, які бачить бот:", [(s["siteUrl"], s["permissionLevel"]) for s in ss] or "жодного")
    if not ss:
        raise SystemExit("Бот поки не має доступу до Search Console.")
    site = next((s["siteUrl"] for s in ss if "acmc" in s["siteUrl"]), ss[0]["siteUrl"])
    days = int(os.getenv("DAYS") or 7)
    end = _gend()          # Search Console запізнюється на 2–3 дні
    start = end - dt.timedelta(days=days - 1)
    print(f"\n{site}: {start} – {end}")
    for typ, name in [("discover", "Discover"), ("googleNews", "Google News"), ("news", "Пошук → вкладка «Новини»"),
                      ("web", "Пошук Google")]:
        tot = query(t, site, str(start), str(end), typ)
        tot = tot[0] if tot else {"clicks": 0, "impressions": 0}
        print(f"\n== {name}: переходи {int(tot['clicks'])}, покази {int(tot['impressions'])}")
        dim = "query" if typ == "web" else "page"
        for r in query(t, site, str(start), str(end), typ, [dim], 5):
            print(f"   {int(r['clicks']):>5}  {r['keys'][0]}")
