import re, requests
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
import time
t = ""
for i in range(6):
    try:
        t = requests.get("https://acmc.ua/", headers={"User-Agent": CH}, timeout=30).text; print("спроба", i+1, "ок"); break
    except Exception as e:
        print("спроба", i+1, type(e).__name__); time.sleep(20)
for m in re.finditer(r"gtag|googletagmanager|analytics|G-[A-Za-z0-9]{6,}", t):
    s = max(0, m.start() - 150); print("…", re.sub(r"\s+", " ", t[s:m.end() + 250]), "…\n")
    if m.start() > 0 and t.count("gtag") > 40: break
print("скриптів:", len(re.findall(r"<script", t)), "| defer/delay ознаки:", sorted(set(re.findall(r"(?:data-[a-z\-]*delay[a-z\-]*|type=\"rocketlazyloadscript\"|lazyload|wpmeteor|flying-scripts|type=\"[a-z/]*delay[a-z/]*\")", t)))[:10])
