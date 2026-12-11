"""11.12.2026: службова – повні джерела однієї статті (source/medium/content/campaign/пристрій). Лише зведені цифри."""
import sys
import article
from ga4 import run_report, rows, _token
p = article.norm_path(sys.argv[1])
tok = _token()
ex = []
for v in article.variants(p):
    s = v.rstrip("/")
    ex += [{"filter": {"fieldName": "landingPage", "stringFilter": {"value": s, "matchType": "EXACT"}}},
           {"filter": {"fieldName": "landingPage", "stringFilter": {"value": s + "/", "matchType": "BEGINS_WITH"}}}]
r = rows(run_report({"dateRanges": [{"startDate": "2026-12-01", "endDate": "yesterday"}],
                     "dimensions": [{"name": d} for d in ("sessionSource", "sessionMedium", "sessionManualAdContent",
                                                          "sessionCampaignName", "deviceCategory")],
                     "metrics": [{"name": "sessions"}], "dimensionFilter": {"orGroup": {"expressions": ex}}, "limit": 100}, tok))
for x in sorted(r, key=lambda x: -int(x[-1])):
    print(*x)
