import re, time, requests
B = "https://acmc.ua"
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
try:
    ip = requests.get("https://api.ipify.org", timeout=10).text
    print("CACHE моя адреса (зашифровано):", ip.split(".")[0] + ".x.x.x")
except Exception:
    pass
def h(u):
    try:
        s = time.time(); r = requests.get(u, headers={"User-Agent": CH, "Accept": "text/html,image/*,*/*", "Accept-Language": "uk-UA,uk;q=0.9"}, timeout=30)
        return f"{r.status_code} {round(time.time()-s,2)}с cf={r.headers.get('cf-cache-status')} hyper={r.headers.get('x-hyper-cache')}", r
    except Exception as e:
        return type(e).__name__, None
try:
    s, r = h(B + "/"); print("CACHE головна-1", s)
    html = r.text if r is not None and r.status_code == 200 else ""
    css = re.findall(r'href="(https://acmc\.ua/[^"]+\.css[^"]*)"', html)[:1]
    img = re.findall(r'(https://acmc\.ua/wp-content/uploads/[^"\s]+\.(?:jpe?g|png|webp))', html)[:1]
    time.sleep(10)
    for name, u in [("головна-2", B + "/")] + [("css", x) for x in css] + [("картинка", x) for x in img]:
        a, _ = h(u); time.sleep(5); b, _ = h(u); print("CACHE", name, "|", a, ";", b); time.sleep(5)
except Exception as e:
    print("CACHE помилка", e)
