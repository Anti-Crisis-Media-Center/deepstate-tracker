"""⚖️ Баланс «охоплення у Facebook ↔ переходи на сайт» жовтої FB (9.12.2026, рішення Юлі): охоплення допису ↔ переходи на сайт.

Для кожного редакційного допису жовтої з початку тесту (30.11.2026): формат (як дали посилання), охоплення
і переходи на сайт за UTM-міткою жовтої саме на ту статтю, що в дописі. Далі по форматах:
  частка охоплення = медіана охоплення формату ÷ найкраща така медіана серед форматів із посиланням
  (9.12.2026, Юля: «без посилання» – нативні дописи, статей на сайті немає, тож це не альтернатива; лише для довідки);
  частка переходів = медіана переходів на допис формату ÷ найкраща така медіана серед форматів;
  коефіцієнт = частка охоплення^W_REACH × частка переходів^W_SITE (типово 0,5/0,5 – корінь із добутку).
Формат показуємо з коефіцієнтом, лише якщо в ньому ≥ MIN_POSTS дописів. Дописи молодші за 48 год не беремо –
їхнє охоплення ще росте. Лише жовта сторінка (на білій посилання завжди в тексті – там інша логіка).
"""
import os
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from statistics import median

TEST_START = os.getenv("FB_BALANCE_START", "2026-11-30")
W_REACH = float(os.getenv("FB_BALANCE_W_REACH", "0.5"))
W_SITE = 1 - W_REACH
MIN_POSTS = 5
LABELS = [("comment", "посилання в коментарі одразу"), ("text", "посилання в тексті"), ("preview", "лінк-превʼю")]
ACMC = re.compile(r"(?:https?://)?(?:www\.)?acmc\.(?:ua|com\.ua)(/[^\s?#\"'<>)]*)?", re.I)


def _path(s: str) -> str | None:
    if not s:
        return None
    s = urllib.parse.unquote(s)
    if "facebook.com/l.php" in s:   # обгортка посилань Facebook
        q = urllib.parse.parse_qs(urllib.parse.urlparse(s).query).get("u")
        s = urllib.parse.unquote(q[0]) if q else s
    m = ACMC.search(s)
    if not m or not m.group(1) or m.group(1) == "/":
        return None
    p = m.group(1).rstrip("/").removesuffix("/amp")
    return p.lower()


def collect(A, page_id: str) -> list[dict]:
    """Дописи жовтої з TEST_START до (зараз − 48 год): формат, охоплення, шлях статті."""
    tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    pg = A.get(f"{A.G}/{page_id}", fields="access_token", access_token=tok)
    ptok = pg.get("access_token", tok)
    since = datetime.fromisoformat(TEST_START).replace(tzinfo=timezone.utc)
    until = datetime.now(timezone.utc) - timedelta(hours=48)
    js = A.get(f"{A.G}/{page_id}/posts", fields="id,message,created_time,permalink_url,status_type,"
               "attachments{media_type,type,url,unshimmed_url,target{id}}",
               since=int(since.timestamp()), until=int(until.timestamp()), limit=100, access_token=ptok)
    data = list(js.get("data", []))
    # 27.12.2026: раніше брали лише першу сторінку (100 дописів) – ранні дописи тесту випадали. Тепер – усі сторінки.
    nxt = (js.get("paging") or {}).get("next")
    while nxt and len(data) < 1000:
        try:
            page = A.requests.get(nxt, timeout=40).json()
        except Exception:  # noqa: BLE001
            break
        data += page.get("data", [])
        nxt = (page.get("paging") or {}).get("next")
    out = []
    for p in data:
        rec = {"id": p.get("id"), "text": p.get("message", ""), "url": p.get("permalink_url")}
        if any(test(rec) for _, test in A.RUBRICS):
            continue
        kind, _ = A._fb_format(p, page_id, ptok)
        if kind == "comment_late":
            kind = "comment"
        if kind == "video":
            continue
        path = _path(p.get("message") or "")
        att = ((p.get("attachments") or {}).get("data") or [{}])[0]
        path = path or _path(att.get("unshimmed_url") or "") or _path(att.get("url") or "")
        if not path and kind == "comment":
            cm = A.get(f"{A.G}/{p['id']}/comments", fields="from{id},message", filter="toplevel",
                       order="chronological", limit=25, access_token=ptok)
            for c in cm.get("data", []):
                if (c.get("from") or {}).get("id") == page_id:
                    path = _path(c.get("message") or "")
                    if path:
                        break
        reach = None
        for metric in ("post_impressions_unique", "post_total_media_view_unique"):
            reach = A._metric(A.get(f"{A.G}/{p['id']}/insights", metric=metric, access_token=ptok))
            if reach is not None:
                break
        out.append({"kind": kind, "reach": reach or 0, "path": path, "text": rec["text"]})
    return out


def visits_by_path() -> dict[str, int]:
    import ga4
    tok = ga4._token()
    rows = ga4.rows(ga4.run_report({"dateRanges": [{"startDate": TEST_START, "endDate": "today"}],
                                    "dimensions": [{"name": "landingPage"}], "metrics": [{"name": "sessions"}],
                                    "dimensionFilter": {"filter": {"fieldName": "sessionMedium",
                                                                   "stringFilter": {"value": "zhovta"}}},
                                    "limit": 500}, tok))
    out: dict[str, int] = {}
    for lp, n in rows:
        p = _path("acmc.ua" + lp)
        if p:
            out[p] = out.get(p, 0) + int(n)
    return out


def lines(A, page_id: str, fmt, log=print) -> list[str]:
    try:
        posts = collect(A, page_id)
        vis = visits_by_path()
    except Exception as e:  # noqa: BLE001
        log(f"Баланс форматів: помилка {e}")
        return []
    if not posts or not any(p["kind"] in dict(LABELS) for p in posts):
        return []
    for p in posts:
        p["visits"] = vis.get(p["path"], 0) if p["path"] and p["kind"] != "none" else 0
    base = [p["reach"] for p in posts if p["kind"] == "none"]
    stats = {}
    for k, _ in LABELS:
        ps = [p for p in posts if p["kind"] == k]
        if ps:
            stats[k] = {"n": len(ps), "reach": median(p["reach"] for p in ps),
                        "visits": median(p["visits"] for p in ps), "sum_r": sum(p["reach"] for p in ps),
                        "sum_v": sum(p["visits"] for p in ps)}
    ok = [k for k in stats if stats[k]["n"] >= MIN_POSTS]
    best_v = max((stats[k]["visits"] for k in ok), default=0) or None
    best_r = max((stats[k]["reach"] for k in ok), default=0) or None
    d0 = datetime.fromisoformat(TEST_START)
    out = [f"⚖️ <b>Баланс: охоплення у Facebook ↔ переходи на сайт</b> (жовта, з {d0:%d.%m}, дописи старші за 2 доби):"]
    ranked = []
    for k, label in LABELS:
        if k not in stats:
            continue
        s = stats[k]
        line = (f"• {label} – {s['n']} доп., медіана охопл. {fmt(s['reach'])}, "
                f"переходів на допис {s['visits']:.1f}, разом {fmt(s['sum_v'])}".replace(".", ","))
        if k in ok and best_v and best_r:
            r_share = s["reach"] / best_r
            v_share = s["visits"] / best_v
            coef = (r_share ** W_REACH) * (v_share ** W_SITE) if r_share and v_share else 0
            ranked.append((coef, label))
            line += f" → <b>коефіцієнт {coef:.2f}</b>".replace(".", ",")
            if coef >= 0.995:
                line += " (найкращий зараз)"
        else:
            line += f" (коефіцієнт – від {MIN_POSTS} дописів)"
        out.append(line)
    if base:
        out.append(f"• для порівняння: нативні дописи без посилання (статей на сайті немає) – {len(base)} доп., "
                   f"медіана охопл. {fmt(median(base))}; у коефіцієнт не входять")
    if ranked:
        ranked.sort(reverse=True)
        top = [lbl for c, lbl in ranked if ranked[0][0] - c < 0.05]
        out += ["", f"Зараз найкращий баланс: <b>{top[0]}</b>." if len(top) == 1
                else "Зараз формати майже рівні: " + " і ".join(f"<b>{x}</b>" for x in top) + ".", ""]
    w = "охоплення і сайт – порівну" if W_REACH == 0.5 else f"охоплення {round(W_REACH * 100)}%, сайт {round(W_SITE * 100)}%"
    out.append("ℹ️ <i>Коефіцієнт від 0 до 1 – чи формат береже охоплення і веде на сайт (порівну); 1 – найкращий "
               "із форматів з посиланням. Рахуємо медіани: один вибуховий допис не перекосить картину. Підсумок – 28.12.</i>")
    return out


if __name__ == "__main__":   # перевірка: python fb_balance.py (потрібні FACEBOOK_PAGE_TOKEN і GOOGLE_SA_JSON)
    import analytics as A
    for p in collect(A, A.YELLOW_PAGE_ID):
        print(p["kind"], p["reach"], p["path"], repr(p["text"][:50]))
    print("\n".join(lines(A, A.YELLOW_PAGE_ID, A.fmt)))
