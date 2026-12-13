import os, analytics as a
tok=os.getenv("FACEBOOK_PAGE_TOKEN")
pg=a.get(f"{a.G}/{a.YELLOW_PAGE_ID}", fields="access_token", access_token=tok); pt=pg.get("access_token",tok)
posts=a.get(f"{a.G}/{a.YELLOW_PAGE_ID}/posts", fields="id", limit=2, access_token=pt).get("data",[])
for m in ["post_total_media_view_unique","post_total_media_view","post_media_view","post_impressions","post_total_media_view_unique,post_total_media_view"]:
    js=a.get(f"{a.G}/{posts[0]['id']}/insights", metric=m, access_token=pt)
    print(m, "->", "ERR "+js["error"].get("message","")[:120] if "error" in js else [(d.get("name"), a._metric({"data":[d]})) for d in js.get("data",[])])
