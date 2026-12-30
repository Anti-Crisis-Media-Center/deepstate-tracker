"""Службове 30.12: статті з посиланнями, які бот запитує як /https:/…"""
import json, re, time, requests, sys
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 Chrome/120 ACMC-check"
T = json.load(open("bl_targets.json")); t0 = time.time(); users = {}
for t, cnt in T:
    if time.time() - t0 > 420: print("STOP time"); break
    rest = re.sub(r"^https?:/+", "", t); term = rest[-50:]
    try:
        r = S.get("https://acmc.ua/wp-json/wp/v2/posts", params={"search": term, "per_page": 5, "_fields": "id,date,link,title,author,content"}, timeout=30)
        res = r.json() if r.status_code == 200 else []
    except Exception as e:
        print("ERR|", cnt, t[:80], type(e).__name__, flush=True); continue
    found = False
    for p in res:
        hrefs = re.findall(r'href="([^"]*' + re.escape(rest[-30:]) + r'[^"]*)"', p["content"]["rendered"])
        if not hrefs: continue
        found = True; a = p["author"]
        if a not in users:
            try: users[a] = S.get(f"https://acmc.ua/wp-json/wp/v2/users/{a}", timeout=20).json().get("name", str(a))
            except Exception: users[a] = str(a)
        print(f"POST|{cnt}|{p['date'][:10]}|{users[a]}|{re.sub('<[^>]+>','',p['title']['rendered'])[:80]}|{p['link']}|{hrefs[0][:120]}", flush=True)
    if not found: print("NF|", cnt, t[:100], "результатів:", len(res), flush=True)
