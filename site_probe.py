import requests, subprocess
CH = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
for u in ["https://acmc.ua/playlists/perevireno-na-shodi/", "https://acmc.ua/playlists/vsi-video/", "https://acmc.ua/mykola-leontovych-shchedryk-donechchyna/"]:
    for i in range(2):
        try:
            r = requests.get(u, headers={"User-Agent": CH}, timeout=40)
            print("H2", u[16:], i, r.status_code, round(r.elapsed.total_seconds(),1), "cf", r.headers.get("cf-cache-status"), "| довжина заголовків", sum(len(k)+len(v) for k,v in r.headers.items()), "| link:", len(r.headers.get("link","")), "| hdrs:", sorted(r.headers.keys()))
        except Exception as e:
            print("H2", u[16:], i, type(e).__name__, str(e)[:150])
    try:
        out = subprocess.run(["curl","-sS","--http2","-o","/dev/null","-w","%{http_version} %{http_code} %{size_header}","-A",CH,u], capture_output=True, text=True, timeout=60)
        print("H2 curl", u[16:], out.stdout.strip(), out.stderr.strip()[:200])
    except Exception as e:
        print("H2 curl err", e)
