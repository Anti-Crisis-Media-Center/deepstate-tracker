import os
os.environ["ANALYTICS_ONLY"] = "threads"
import analytics as a
d = a.threads()
ps = (d or {}).get("posts", [])
print("posts:", len(ps), "kinds:", {k: sum(1 for p in ps if p.get("tlink") == k) for k in ("post", "reply", "none")})
print("\n".join(a._threads_link_lines(ps)))
