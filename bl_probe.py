"""Службове 30.12: які з останніх статей містять посилання, що їх бот запитує як /https:/…"""
import json, re, time, requests, collections as C
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 Chrome/120 ACMC-check"
T = dict(json.load(open("bl_targets.json")))
keys = {re.sub(r"^https?:/+", "", t).lower(): c for t, c in T.items()}
users = {}; found = {}; forms = C.Counter(); matched = set(); t0 = time.time(); oldest = None; total = 0
for page in range(1, 16):
    if time.time() - t0 > 450: print("STOP time"); break
    try:
        r = S.get("https://acmc.ua/wp-json/wp/v2/posts", params={"per_page": 100, "page": page, "_fields": "id,date,link,title,author,content"}, timeout=90)
    except Exception as e:
        print("ERR", page, type(e).__name__); continue
    if r.status_code != 200: print("HTTP", page, r.status_code); break
    for p in r.json():
        total += 1; oldest = p["date"]
        html = p["content"]["rendered"]
        for h in re.findall(r'href="([^"]+)"', html):
            hn = re.sub(r"^(?:/goto/)?https?:/+", "", h).rstrip("/").lower()
            hn2 = re.sub(r"\?.*", "", hn)
            if hn2 in keys:
                matched.add(hn2)
                forms["single-slash" if re.match(r"^https?:/[^/]", h) else ("goto" if h.startswith("/goto/") else ("relative" if not h.startswith("http") else "ok https://"))] += 1
                d = found.setdefault(p["id"], {"p": p, "links": set(), "hits": 0}); d["links"].add(h[:100]); d["hits"] += keys[hn2]
print(f"переглянуто статей {total}, найстаріша {oldest[:10] if oldest else '-'}; знайдено статей {len(found)}; збіглося цілей {len(matched)} з {len(keys)} (запитів {sum(keys[k] for k in matched)} з {sum(keys.values())})")
print("ФОРМИ:", dict(forms))
for d in sorted(found.values(), key=lambda x: x["p"]["date"], reverse=True):
    p = d["p"]; a = p["author"]
    if a not in users:
        try: users[a] = S.get(f"https://acmc.ua/wp-json/wp/v2/users/{a}", timeout=20).json().get("name", str(a))
        except Exception: users[a] = str(a)
    print(f"POST|{p['date'][:16]}|{users[a]}|{d['hits']}|{re.sub('<[^>]+>','',p['title']['rendered'])[:90]}|{p['link']}|{' ; '.join(list(d['links'])[:2])}")
