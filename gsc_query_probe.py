"""Службове: на які сторінки acmc.ua Google показував за запитом (python gsc_query_probe.py "запит"). Лише друкує."""
import datetime as dt
import sys
import urllib.parse
import requests
import gsc
q = sys.argv[1] if len(sys.argv) > 1 else "patria"
tok = gsc._token()
site = next(x["siteUrl"] for x in gsc.sites(tok) if "acmc" in x["siteUrl"])
end = dt.date.today() - dt.timedelta(days=3)
body = {"startDate": str(end - dt.timedelta(days=27)), "endDate": str(end), "type": "web", "dimensions": ["page", "query"],
        "dimensionFilterGroups": [{"filters": [{"dimension": "query", "operator": "contains", "expression": q}]}], "rowLimit": 20}
r = requests.post(f"{gsc.API}/sites/{urllib.parse.quote(site, safe='')}/searchAnalytics/query", json=body,
                  headers={"Authorization": f"Bearer {tok}"}, timeout=60).json()
for x in r.get("rows", []):
    print(int(x["impressions"]), int(x["clicks"]), round(x["position"]), x["keys"][1], "|", urllib.parse.unquote(x["keys"][0]))
