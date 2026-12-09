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
    r = requests.post(url, json=body, headers={"Authorization": f"Bearer {token}"}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"GSC {r.status_code}: {r.text[:300]}")
    return r.json().get("rows", [])


if __name__ == "__main__":
    t = _token()
    ss = sites(t)
    print("Сайти, які бачить бот:", [(s["siteUrl"], s["permissionLevel"]) for s in ss] or "жодного")
    if not ss:
        raise SystemExit("Бот поки не має доступу до Search Console.")
    site = next((s["siteUrl"] for s in ss if "acmc" in s["siteUrl"]), ss[0]["siteUrl"])
    days = int(os.getenv("DAYS") or 7)
    end = dt.date.today() - dt.timedelta(days=3)          # Search Console запізнюється на 2–3 дні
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
