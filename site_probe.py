import gsc
tok = gsc._token()
site = next(x["siteUrl"] for x in gsc.sites(tok) if "acmc" in x["siteUrl"])
for st in ("web", "discover", "googleNews"):
    try:
        rows = gsc.query(tok, site, "2026-12-12", "2026-12-22", st, ["date"])
        print(st, [(r["keys"][0][5:], int(r.get("clicks", 0))) for r in rows])
    except Exception as e:
        print(st, "помилка", type(e).__name__, e)
