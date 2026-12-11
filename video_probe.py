"""11.12.2026: службова – назва, дата, перегляди конкретних відео YouTube і TikTok. Лише зведені поля."""
import sys
from datetime import datetime, timezone
import requests
import youtube_api, tiktok_api
yt = [a for a in sys.argv[1:] if not a.startswith("tt:")]
tt = [a[3:] for a in sys.argv[1:] if a.startswith("tt:")]
if yt:
    js = youtube_api._get("videos", part="snippet,statistics,contentDetails", id=",".join(yt))
    for v in js.get("items", []):
        s, st = v["snippet"], v["statistics"]
        print("YT|", v["id"], "|", s["publishedAt"][:10], "|", s["channelTitle"], "|", s["title"], "|",
              st.get("viewCount"), "|", st.get("likeCount"), "|", st.get("commentCount"), "|", v["contentDetails"]["duration"])
if tt:
    tok = tiktok_api.access_token()
    js = requests.post(f"{tiktok_api.API}/video/query/", headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
                       params={"fields": "id,title,video_description,create_time,view_count,like_count,comment_count,share_count,duration"},
                       json={"filters": {"video_ids": tt}}, timeout=30).json()
    for v in (js.get("data") or {}).get("videos", []):
        print("TT|", v["id"], "|", datetime.fromtimestamp(v["create_time"], timezone.utc).date(), "|",
              (v.get("title") or v.get("video_description") or "")[:150].replace("\n", " "), "|", v.get("view_count"), "|",
              v.get("like_count"), "|", v.get("comment_count"), "|", v.get("share_count"), "|", v.get("duration"))
    print("TT error:", (js.get("error") or {}).get("code"))
