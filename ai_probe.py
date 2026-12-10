"""11.12.2026: службова перевірка – чи пускає acmc.ua пошукових ботів ШІ і звідки з ШІ приходять люди.
Лише читає. Друкує robots.txt (він публічний) і зведені цифри GA4, жодних сирих відповідей API."""
import os
import urllib.robotparser
from datetime import date, timedelta

import requests

SITE = "https://acmc.ua"
BOTS = {
    "OAI-SearchBot": "пошук ChatGPT", "ChatGPT-User": "ChatGPT відкриває сторінку на запит",
    "Claude-SearchBot": "пошук Claude", "Claude-User": "Claude відкриває сторінку на запит",
    "PerplexityBot": "пошук Perplexity", "Perplexity-User": "Perplexity на запит",
    "Bingbot": "Bing і Copilot", "Googlebot": "Google",
    "GPTBot": "навчання OpenAI", "ClaudeBot": "навчання Anthropic", "Google-Extended": "навчання Gemini",
}
TEST_PAGES = ["/", "/u-sinevo-mozhna-bezplatno-zdavaty-analizy-za-napravlennyam-likarya-ale-ne-v-usih-regionah/"]
UA = {
    "OAI-SearchBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; OAI-SearchBot/1.4; +https://openai.com/searchbot",
    "ChatGPT-User": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; ChatGPT-User/1.0; +https://openai.com/bot",
    "Claude-SearchBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Claude-SearchBot/1.0; +Claude-SearchBot@anthropic.com)",
    "Claude-User": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Claude-User/1.0; +Claude-User@anthropic.com)",
    "PerplexityBot": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)",
    "Bingbot": "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)",
    "звичайний браузер": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
}
AI_HINTS = ("chatgpt", "openai", "perplexity", "claude", "anthropic", "copilot", "gemini", "bard",
            "deepseek", "grok", "mistral", "you.com", "phind", "meta.ai", "poe.com")


def robots():
    print("=== robots.txt ===")
    r = requests.get(SITE + "/robots.txt", timeout=30, headers={"User-Agent": UA["звичайний браузер"]})
    print(f"HTTP {r.status_code}")
    print(r.text[:4000])
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(r.text.splitlines())
    print("\n=== Що дозволяє robots.txt ===")
    for bot, what in BOTS.items():
        ok = all(rp.can_fetch(bot, SITE + p) for p in TEST_PAGES)
        print(f"{'✅' if ok else '⛔'} {bot} ({what})")


def firewall():
    print("\n=== Чи пускає сервер / захист від ботів (запит з GitHub, не з IP самих ботів) ===")
    for bot, ua in UA.items():
        for p in TEST_PAGES:
            try:
                r = requests.get(SITE + p, timeout=30, headers={"User-Agent": ua}, allow_redirects=True)
                cf = r.headers.get("cf-mitigated") or ("challenge" if "challenge-platform" in r.text[:20000] else "")
                print(f"{bot:18} {p[:40]:42} HTTP {r.status_code} {len(r.content)} байт {cf}")
            except Exception as e:  # noqa: BLE001
                print(f"{bot:18} {p[:40]:42} помилка {type(e).__name__}")


def ga4(days=90):
    from ga4 import run_report, rows, _token
    tok = _token()
    end = date.today() - timedelta(days=1)
    rng = [{"startDate": (end - timedelta(days=days - 1)).isoformat(), "endDate": end.isoformat()}]
    print(f"\n=== GA4: джерела, схожі на ШІ, {days} днів ===")
    src = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "sessionSource"}, {"name": "sessionMedium"}],
                           "metrics": [{"name": "sessions"}], "limit": 2000}, tok))
    ai = [r for r in src if any(h in r[0].lower() for h in AI_HINTS)]
    for s, m, n in sorted(ai, key=lambda r: -int(r[2])):
        print(f"{s} / {m}: {n}")
    print("\n=== GA4: на які сторінки (ШІ) ===")
    land = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "sessionSource"}, {"name": "landingPage"}],
                            "metrics": [{"name": "sessions"}], "limit": 5000}, tok))
    land = [r for r in land if any(h in r[0].lower() for h in AI_HINTS)]
    for s, p, n in sorted(land, key=lambda r: -int(r[2]))[:40]:
        print(f"{n:>4}  {s:22} {p[:110]}")
    print("\n=== GA4: по місяцях (ШІ) ===")
    mon = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "yearMonth"}, {"name": "sessionSource"}],
                           "metrics": [{"name": "sessions"}], "limit": 2000}, tok))
    agg = {}
    for ym, s, n in mon:
        if any(h in s.lower() for h in AI_HINTS):
            agg[ym] = agg.get(ym, 0) + int(n)
    for ym in sorted(agg):
        print(ym, agg[ym])


if __name__ == "__main__":
    for f in (robots, firewall):
        try:
            f()
        except Exception as e:  # noqa: BLE001
            print(f"{f.__name__}: сайт не відповів ({type(e).__name__})")
    if os.environ.get("GOOGLE_SA_JSON"):
        ga4(int(os.environ.get("DAYS", "90")))


def quality(days=90):
    """Чи це люди: залучені відвідування і час – окремо «чисті» chatgpt.com і з косими рисками."""
    from ga4 import run_report, rows, _token
    tok = _token()
    end = date.today() - timedelta(days=1)
    rng = [{"startDate": (end - timedelta(days=days - 1)).isoformat(), "endDate": end.isoformat()}]
    r = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "sessionSource"}],
                         "metrics": [{"name": "sessions"}, {"name": "engagedSessions"}, {"name": "userEngagementDuration"},
                                     {"name": "screenPageViews"}], "limit": 2000}, tok))
    agg = {}
    for s, n, e, d, pv in r:
        sl = s.lower()
        if not any(h in sl for h in AI_HINTS):
            continue
        k = "chatgpt.com з ////" if sl.startswith("chatgpt.com/") else sl
        a = agg.setdefault(k, [0, 0, 0.0, 0])
        a[0] += int(n); a[1] += int(e); a[2] += float(d); a[3] += int(pv)
    print("\n=== Якість: відвідування / залучені / сек на відвід. / перегл. на відвід. ===")
    for k, (n, e, d, pv) in sorted(agg.items(), key=lambda x: -x[1][0]):
        print(f"{k:28} {n:>5} {e:>5} ({round(e / n * 100)}%)  {round(d / n)} с  {pv / n:.1f}")
    print("\n=== По днях, останні 45 днів: чисті / з //// ===")
    rng2 = [{"startDate": (end - timedelta(days=44)).isoformat(), "endDate": end.isoformat()}]
    r = rows(run_report({"dateRanges": rng2, "dimensions": [{"name": "date"}, {"name": "sessionSource"}],
                         "metrics": [{"name": "sessions"}], "limit": 5000}, tok))
    by = {}
    for dt, s, n in r:
        sl = s.lower()
        if any(h in sl for h in AI_HINTS):
            i = 1 if sl.startswith("chatgpt.com/") else 0
            by.setdefault(dt, [0, 0])[i] += int(n)
    print(" ".join(f"{d[6:]}.{d[4:6]}:{a[0]}/{a[1]}" for d, a in sorted(by.items())))
    print("\n=== Країни (чисті ШІ-джерела) ===")
    r = rows(run_report({"dateRanges": rng, "dimensions": [{"name": "sessionSource"}, {"name": "country"}],
                         "metrics": [{"name": "sessions"}], "limit": 5000}, tok))
    cc = {}
    for s, c, n in r:
        sl = s.lower()
        if any(h in sl for h in AI_HINTS):
            k = ("////" if sl.startswith("chatgpt.com/") else "чисті") + " " + c
            cc[k] = cc.get(k, 0) + int(n)
    for k, n in sorted(cc.items(), key=lambda x: -x[1])[:16]:
        print(k, n)


if os.environ.get("AI_QUALITY"):
    quality()
