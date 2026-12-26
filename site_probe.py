# Тимчасова перевірка Cloudflare. Результат шифрується (журнал публічний) – друкується лише шифр.
import os, io, json, base64, subprocess, tempfile, datetime as dt, requests, contextlib
PUB = """-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAsa7jKwp9JxolJGg0vSRj
U+bDqYorei9NmNYy9crIvh0DoA7c8bjuj3kM2u2D1KJC1xjXn6OB35QTNy96nt33
cl7hHuCKeLKPJldC+8CwzqYyMS3H8Cy+Melhh99ZFhmO9SglxsR5COtkopNbzYRB
/t8i6YZEHc9sr9FXIcfzNs4iLSpW0DmeLlvvb9jxWxqNO3EiLQEohubyv0avNe7N
uOkcGbmiqzQz7VcmuPjVm/IeZbQMUovFNmhSbeGuqdjUYyopuK6xw3Vz+SpKtrbA
XPEl7Fbk08XfJURlRgM65GxdbKUfyhF5rTHinxM7JC0vNzaSMW3g8p+NaduhmZKb
wkc1SvEQZolVDGM1wS2aMpLttw8eveTTk5+f7lkBHjgFAQxOcZhRFFQZAHV8BbLF
cT7t6dCM/6ePZSpV3vjz3Y6wFCXwk+ZK6NeCOBSB9lNh8Z0IFCcxRo0p7yFDLqz4
Kk9osYnyskuQ/eH65PYeyy1A59KmcWd3kHUp2rRaXTwVAgMBAAE=
-----END PUBLIC KEY-----"""
import re
RAW = os.getenv("CF_ZONE_TOKEN", "")
_m = re.findall(r"[A-Za-z0-9_\-]{30,}", RAW)
T = max(_m, key=len) if _m else RAW.strip()
FORM = f"довжина {len(RAW)}, пробіли/переноси: {any(c.isspace() for c in RAW)}, схоже на команду: {'curl' in RAW or 'Bearer' in RAW}, кандидатів: {len(_m)}"
H = {"Authorization": f"Bearer {T}"}
B = "https://api.cloudflare.com/client/v4"
out = io.StringIO()
def p(*a): print(*a, file=out)
def g(path, **kw):
    try:
        r = requests.get(B + path, headers=H, timeout=30, **kw); j = r.json()
        return j if j.get("success") else {"_err": r.status_code, "_msg": str(j.get("errors"))[:200]}
    except Exception as e:
        return {"_err": type(e).__name__}
try:
    p("форма секрету:", FORM)
    if not T: p("секрету CF_ZONE_TOKEN немає")
    else:
        v = g("/user/tokens/verify"); p("токен:", v.get("result", {}).get("status") if "result" in v else v)
        z = g("/zones", params={"name": "acmc.ua"})
        if "_err" in z or not z.get("result"): p("зона недоступна", z)
        else:
            zone = z["result"][0]; Z = zone["id"]
            p("зона:", zone["name"], zone["status"], zone.get("plan", {}).get("name"))
            s = g(f"/zones/{Z}/settings")
            want = {"cache_level","browser_cache_ttl","always_online","security_level","challenge_ttl","development_mode","rocket_loader","brotli","http3","ssl","always_use_https","browser_check","early_hints"}
            p("налаштування:", {x["id"]: x["value"] for x in s.get("result", []) if x["id"] in want} if "result" in s else s)
            bm = g(f"/zones/{Z}/bot_management"); p("бот-менеджмент:", bm.get("result", bm))
            for ph in ["http_request_cache_settings","http_request_firewall_custom","http_ratelimit","http_request_firewall_managed","http_config_settings","http_response_headers_transform"]:
                r = g(f"/zones/{Z}/rulesets/phases/{ph}/entrypoint")
                if "result" in r:
                    rules = r["result"].get("rules", [])
                    if not rules: p("правило", ph, "порожньо")
                    for rule in rules:
                        p("правило", ph, "|", rule.get("enabled"), "|", rule.get("description"), "|", rule.get("action"), "|", rule.get("expression","")[:400], "|", json.dumps(rule.get("action_parameters", {}), ensure_ascii=False)[:500])
                else: p("правило", ph, r.get("_err"), r.get("_msg","")[:150])
            pr = g(f"/zones/{Z}/pagerules"); p("page rules:", [(x.get("targets"), x.get("actions"), x.get("status")) for x in pr.get("result", [])] if "result" in pr else pr)
            end = dt.datetime.utcnow().replace(microsecond=0); start = end - dt.timedelta(hours=24)
            q = """query($z:String!,$s:Time!,$e:Time!){viewer{zones(filter:{zoneTag:$z}){
 cache:httpRequestsAdaptiveGroups(limit:20,filter:{datetime_geq:$s,datetime_lt:$e},orderBy:[count_DESC]){count dimensions{cacheStatus}}
 st:httpRequestsAdaptiveGroups(limit:20,filter:{datetime_geq:$s,datetime_lt:$e},orderBy:[count_DESC]){count dimensions{edgeResponseStatus}}
 fw:firewallEventsAdaptiveGroups(limit:30,filter:{datetime_geq:$s,datetime_lt:$e},orderBy:[count_DESC]){count dimensions{action source description}}
 ua:firewallEventsAdaptiveGroups(limit:25,filter:{datetime_geq:$s,datetime_lt:$e},orderBy:[count_DESC]){count dimensions{userAgent action}}
 goi:httpRequestsAdaptiveGroups(limit:10,filter:{datetime_geq:$s,datetime_lt:$e,userAgent_like:"%GoogleOther%"},orderBy:[count_DESC]){count dimensions{edgeResponseStatus userAgent}}
 gb:httpRequestsAdaptiveGroups(limit:10,filter:{datetime_geq:$s,datetime_lt:$e,userAgent_like:"%Googlebot%"},orderBy:[count_DESC]){count dimensions{edgeResponseStatus}}
 feed:httpRequestsAdaptiveGroups(limit:10,filter:{datetime_geq:$s,datetime_lt:$e,clientRequestPath:"/feed/"},orderBy:[count_DESC]){count dimensions{edgeResponseStatus cacheStatus}}
 gm:httpRequestsAdaptiveGroups(limit:5,filter:{datetime_geq:$s,datetime_lt:$e,clientRequestPath:"/47454-2/"},orderBy:[count_DESC]){count dimensions{edgeResponseStatus}}
 sm:httpRequestsAdaptiveGroups(limit:30,filter:{datetime_geq:$s,datetime_lt:$e,clientRequestPath_like:"/post-sitemap%"},orderBy:[count_DESC]){count dimensions{clientRequestPath edgeResponseStatus}}
}}}"""
            import re as _re
            body = q[q.index("{viewer{zones(filter:{zoneTag:$z}){")+len("{viewer{zones(filter:{zoneTag:$z}){"):q.rindex("}}}")]
            for part in [x for x in body.strip().split("\n") if x.strip()]:
              try:
                qq = "query($z:String!,$s:Time!,$e:Time!){viewer{zones(filter:{zoneTag:$z}){" + part + "}}}"
                r = requests.post(B + "/graphql", headers=H, json={"query": qq, "variables": {"z": Z, "s": start.isoformat()+"Z", "e": end.isoformat()+"Z"}}, timeout=60).json()
                if r.get("errors"): p("graphql помилка", part.split(":")[0].strip(), str(r["errors"])[:200])
                d = ((r.get("data") or {}).get("viewer") or {}).get("zones") or [{}]
                for k, rows in (d[0] or {}).items():
                    for row in (rows or []): p("доба", k, row["count"], row["dimensions"])
              except Exception as e: p("graphql exc", e)
except Exception as e:
    p("помилка", type(e).__name__, e)
try:
    d = tempfile.mkdtemp()
    open(f"{d}/pub.pem","w").write(PUB); open(f"{d}/m.txt","w").write(out.getvalue())
    subprocess.run(["openssl","rand","-out",f"{d}/k.bin","32"], check=True)
    subprocess.run(["openssl","enc","-aes-256-cbc","-pbkdf2","-salt","-in",f"{d}/m.txt","-out",f"{d}/m.enc","-pass",f"file:{d}/k.bin"], check=True)
    subprocess.run(["openssl","pkeyutl","-encrypt","-pubin","-inkey",f"{d}/pub.pem","-pkeyopt","rsa_padding_mode:oaep","-in",f"{d}/k.bin","-out",f"{d}/k.enc"], check=True)
    print("ENCK", base64.b64encode(open(f"{d}/k.enc","rb").read()).decode())
    data = base64.b64encode(open(f"{d}/m.enc","rb").read()).decode()
    for i in range(0, len(data), 3000): print("ENCM", f"{i:08d}", data[i:i+3000])
except Exception as e:
    print("ENC помилка", type(e).__name__)
