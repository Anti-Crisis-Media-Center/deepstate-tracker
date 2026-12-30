"""Службове 30.12: які статті містять посилання, що їх бот запитує як /https:/… Лише публічні дані сайту."""
import json, re, time, requests, collections as C
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 Chrome/120 ACMC-check"
T = json.load(open("bl_targets.json"))
posts = {}; users = {}; notfound = []
def search(term):
    for typ in ("posts", "pages"):
        for _ in range(2):
            try:
                r = S.get(f"https://acmc.ua/wp-json/wp/v2/{typ}", params={"search": term, "per_page": 10, "_fields": "id,date,link,title,author,content"}, timeout=40)
                if r.status_code == 200: return r.json()
            except Exception: pass
            time.sleep(2)
    return []
for t, cnt in T:
    rest = re.sub(r"^https?:/+", "", t)
    term = rest if len(rest) < 80 else rest[-60:]
    res = search(term)
    hit = False
    for p in res:
        html = p["content"]["rendered"]
        hrefs = re.findall(r'href="([^"]*' + re.escape(rest[-40:]) + r'[^"]*)"', html)
        if not hrefs: continue
        hit = True
        d = posts.setdefault(p["id"], {"date": p["date"], "link": p["link"], "title": re.sub("<[^>]+>", "", p["title"]["rendered"]), "author": p["author"], "hrefs": set(), "hits": 0})
        d["hrefs"].update(hrefs[:3]); d["hits"] += cnt
    if not hit: notfound.append((t, cnt))
    time.sleep(0.5)
for p in posts.values():
    a = p["author"]
    if a not in users:
        try: users[a] = S.get(f"https://acmc.ua/wp-json/wp/v2/users/{a}", timeout=30).json().get("name", str(a))
        except Exception: users[a] = str(a)
print("ЦІЛЕЙ", len(T), "знайдено статей", len(posts), "не знайдено цілей", len(notfound))
forms = C.Counter()
for p in sorted(posts.values(), key=lambda x: x["date"], reverse=True):
    hs = list(p["hrefs"])
    for h in hs: forms["single" if re.match(r"^https?:/[^/]", h) else ("relative" if not h.startswith("http") else "ok")] += 1
    print(f"POST|{p['date'][:10]}|{users[p['author']]}|{p['hits']}|{p['title'][:90]}|{p['link']}|{' ; '.join(hs)[:200]}")
print("ФОРМИ ПОСИЛАНЬ:", dict(forms))
for t, c in notfound[:30]: print("NF|", c, t[:100])
