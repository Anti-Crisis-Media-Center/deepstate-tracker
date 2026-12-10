"""Службове: чому праймтайм FB порожній (друкує лише тексти помилок, без ключів)."""
import os
from datetime import datetime, timedelta, timezone
import analytics as A
tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
since = int((datetime.now(timezone.utc) - timedelta(days=90)).timestamp())
for pid in (A.YELLOW_PAGE_ID, A.PAGE_ID):
    ptok = A.get(f"{A.G}/{pid}", fields="access_token", access_token=tok).get("access_token", tok)
    for f in ("id,created_time", "id,created_time,insights.metric(post_impressions_unique)",
              "id,created_time,insights.metric(post_total_media_view_unique)"):
        js = A.get(f"{A.G}/{pid}/posts", fields=f, since=since, limit=100, access_token=ptok)
        print(pid, f, "→ дописів:", len(js.get("data", [])), "помилка:", (js.get("error") or {}).get("message"))
