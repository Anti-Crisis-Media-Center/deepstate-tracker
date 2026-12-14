import os, analytics as a
from datetime import datetime, timedelta, timezone
tok=os.getenv("FACEBOOK_PAGE_TOKEN")
pg=a.get(f"{a.G}/{a.PAGE_ID}", fields="access_token,instagram_business_account{id}", access_token=tok)
pt, ig = pg["access_token"], pg["instagram_business_account"]["id"]
print("CLOSED", min(a.CLOSED), max(a.CLOSED), "PREV", min(a.CLOSED_PREV))
for days_back in (10, 25, 31, 40):
    s=datetime.now(timezone.utc)-timedelta(days=days_back)
    js=a.get(f"{a.G}/{ig}/insights", metric="reach", period="day", since=int(s.timestamp()), until=int((s+timedelta(days=5)).timestamp()), access_token=pt)
    print(days_back, "ERR "+js["error"]["message"][:150] if "error" in js else [ (v["end_time"][:10], v["value"]) for v in js["data"][0]["values"]][:2])
print("closed_reach", a._closed_reach(f"{a.G}/{ig}/insights", "reach", pt))
