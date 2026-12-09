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


if __name__ == "__main__":
    tok = _token()
    days = int(os.getenv("DAYS", "7"))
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
    sys.exit(0)
