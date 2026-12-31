"""Службове 31.12: биті посилання в статтях (href з /https: або без «//»)."""
import re, time, requests, collections as C
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 Chrome/120 ACMC-check"
users = {}; found = []; total = 0; forms = C.Counter(); t0 = time.time(); oldest = None
BAD = re.compile(r'href="((?:https?://(?:www\.)?acmc\.(?:com\.)?ua)?/+(?:goto/)?https?:/[^"]*|https?:/[^/"][^"]*|(?!https?:|mailto:|tel:|#|/)[^"]*https?://[^"]*)"', re.I)
for page in range(1, 17):
    if time.time() - t0 > 400: print("STOP time"); break
    r = None
    for attempt in range(4):
        try:
            r = S.get("https://acmc.ua/wp-json/wp/v2/posts", params={"per_page": 50, "page": page, "_fields": "id,date,link,title,author,content"}, timeout=90)
            if r.status_code == 200: break
            print("HTTP", page, r.status_code, "спроба", attempt + 1)
        except Exception as e: print("ERR", page, type(e).__name__)
        time.sleep(8)
    if r is None or r.status_code != 200: continue
    for p in r.json():
        total += 1; oldest = p["date"]
        bad = BAD.findall(p["content"]["rendered"])
        if bad: found.append((p, bad))
        for b in bad: forms[b[:12]] += 1
print(f"переглянуто {total}, найстаріша {oldest[:10] if oldest else '-'}; статей з битими посиланнями {len(found)}")
print("ПОЧАТКИ:", forms.most_common(8))
for p, bad in found:
    a = p["author"]
    if a not in users:
        try: users[a] = S.get(f"https://acmc.ua/wp-json/wp/v2/users/{a}", timeout=20).json().get("name", str(a))
        except Exception: users[a] = str(a)
    print(f"POST|{p['date'][:16]}|{users[a]}|{len(bad)}|{re.sub('<[^>]+>','',p['title']['rendered'])[:80]}|{p['link']}|{bad[0][:110]}")
