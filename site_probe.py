import requests
for vid in ["DWiVC0aGpcQ", "WiT9C0ObJK0"]:
    try:
        r = requests.get(f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}&format=json", timeout=30)
        j = r.json() if r.status_code == 200 else {}
        print("OE", vid, r.status_code, j.get("title","")[:80], "|", j.get("author_name",""))
    except Exception as e:
        print("OE", vid, type(e).__name__)
