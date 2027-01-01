"""Службове 1.01: хто хостинг (лише назва мережі, БЕЗ IP – щоб не розкрити адресу сервера за Cloudflare)."""
import os, re, requests
raw = os.getenv("CF_ZONE_TOKEN", ""); tk = max(re.findall(r"[A-Za-z0-9_-]{30,}", raw), key=len); H = {"Authorization": f"Bearer {tk}"}
zid = requests.get("https://api.cloudflare.com/client/v4/zones", params={"name": "acmc.ua"}, headers=H, timeout=30).json()["result"][0]["id"]
r = requests.get(f"https://api.cloudflare.com/client/v4/zones/{zid}/dns_records", params={"per_page": 100}, headers=H, timeout=30).json()
if not r.get("success"): print("DNS ERR", str(r.get("errors"))[:200])
seen = set()
for x in r.get("result", []):
    if x["type"] in ("A", "AAAA") and x["name"] in ("acmc.ua", "www.acmc.ua"):
        ip = x["content"]
        if ip in seen: continue
        seen.add(ip)
        try: org = requests.get(f"https://ipinfo.io/{ip}/json", timeout=20).json(); print(f"HOST|{x['name']}|{x['type']}|proxied={x['proxied']}|{org.get('org')}|{org.get('city')}, {org.get('country')}")
        except Exception as e: print("HOST ERR", type(e).__name__)
    if x["type"] == "MX": print(f"MX|{x['content'].split('.')[-2:]}")
