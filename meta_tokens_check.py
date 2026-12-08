"""Перевірка ключів Meta (8.12.2026): чий ключ, якого типу, коли спливає, які права, доступ до сторінок.
Самих ключів НЕ виводить і не зберігає – лише описи. Звіт – у data/meta_tokens_check.txt."""
import os, time, requests
from datetime import datetime, timezone

G = "https://graph.facebook.com/v24.0"
T = "https://graph.threads.net/v1.0"
PAGES = (("111460408546782", "біла «У фокусі»"), ("414302258746592", "жовта «Антикризовий медіа-центр»"))
out = []
def p(s=""): out.append(str(s)); print(s)
def when(ts):
    if not ts: return "НІКОЛИ (безстроковий)"
    d = datetime.fromtimestamp(int(ts), timezone.utc)
    return f"{d:%d.%m.%Y} (через {(d - datetime.now(timezone.utc)).days} дн.)"
def err(js): return (js.get("error") or {}).get("message", "")

p(f"Перевірка ключів Meta – {datetime.now(timezone.utc):%d.%m.%Y %H:%M} UTC. Самі ключі не показуються.\n")

# 1) Facebook / Instagram – FACEBOOK_PAGE_TOKEN
tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
p("=== FACEBOOK_PAGE_TOKEN (біла, жовта, Instagram; копія – у memorial-bot) ===")
if not tok:
    p("Секрету немає.")
else:
    dbg = requests.get(f"{G}/debug_token", params={"input_token": tok, "access_token": tok}, timeout=30).json()
    d = dbg.get("data") or {}
    if d:
        p(f"Тип: {d.get('type')}  |  дійсний: {d.get('is_valid')}  |  застосунок: {d.get('application')} (id {d.get('app_id')})")
        p(f"Спливає: {when(d.get('expires_at'))}")
        p(f"Доступ до даних спливає: {when(d.get('data_access_expires_at'))}")
        p(f"Права: {', '.join(sorted(d.get('scopes', [])))}")
        for g in d.get("granular_scopes", []):
            if g.get("target_ids"):
                p(f"  {g.get('scope')}: обмежено об'єктами {g.get('target_ids')}")
    else:
        p(f"debug_token: {err(dbg) or dbg}")
    me = requests.get(f"{G}/me", params={"fields": "id,name", "access_token": tok}, timeout=30).json()
    p(f"Від чийого імені: {me.get('name')} (id {me.get('id')})" if "id" in me else f"me: {err(me)}")
    biz = requests.get(f"{G}/me/businesses", params={"fields": "id,name", "access_token": tok}, timeout=30).json()
    p(f"Бізнес-портфоліо цього користувача: {[(b.get('name'), b.get('id')) for b in biz.get('data', [])] or err(biz) or 'не видно'}")
    acc = requests.get(f"{G}/me/accounts", params={"fields": "name,id,tasks", "access_token": tok}, timeout=30).json()
    p("Сторінки, до яких є доступ:")
    for a in acc.get("data", []):
        p(f"  • {a.get('name')} (id {a.get('id')}): {', '.join(a.get('tasks', []))}")
    if not acc.get("data"):
        p(f"  {err(acc) or 'список порожній'}")
    for pid, name in PAGES:
        pg = requests.get(f"{G}/{pid}", params={"fields": "name,access_token,instagram_business_account{username},business{id,name}",
                                                  "access_token": tok}, timeout=30).json()
        if "error" in pg:
            p(f"{name}: ПОМИЛКА – {err(pg)}")
            continue
        p(f"{name}: доступ є; ключ сторінки {'отримано' if pg.get('access_token') else 'НЕ отримано'}; "
          f"Instagram: {(pg.get('instagram_business_account') or {}).get('username', '—')}; "
          f"власник сторінки (портфоліо): {(pg.get('business') or {}).get('name', 'не видно')} {(pg.get('business') or {}).get('id', '')}")
        if pg.get("access_token"):
            pd = requests.get(f"{G}/debug_token", params={"input_token": pg["access_token"], "access_token": tok}, timeout=30).json().get("data") or {}
            p(f"  ключ сторінки: тип {pd.get('type')}, спливає {when(pd.get('expires_at'))}")

# 2) Threads
p("\n=== THREADS_TOKEN ===")
tt = os.getenv("THREADS_TOKEN", "").strip()
if not tt:
    p("Секрету немає.")
else:
    me = requests.get(f"{T}/me", params={"fields": "id,username", "access_token": tt}, timeout=30).json()
    p(f"Акаунт: @{me.get('username')} (id {me.get('id')})" if "id" in me else f"ПОМИЛКА: {err(me)}")
    p("Строк: ~60 днів від останнього продовження; бот продовжує його сам щотижня (потрібен GH_ADMIN_TOKEN нижче).")

# 3) GitHub-ключ, від якого залежить автопродовження Threads
p("\n=== GH_ADMIN_TOKEN (автозбереження продовженого ключа Threads) ===")
gh = os.getenv("GH_ADMIN_TOKEN", "").strip()
if not gh:
    p("Секрету немає – автопродовження Threads не збережеться!")
else:
    r = requests.get("https://api.github.com/user", headers={"Authorization": f"Bearer {gh}"}, timeout=30)
    exp = r.headers.get("github-authentication-token-expiration", "")
    p(f"Власник: {r.json().get('login') if r.ok else 'ПОМИЛКА ' + str(r.status_code)}  |  спливає: {exp or 'не вказано (безстроковий або класичний)'}")

os.makedirs("data", exist_ok=True)
open("data/meta_tokens_check.txt", "w", encoding="utf-8").write("\n".join(out) + "\n")
