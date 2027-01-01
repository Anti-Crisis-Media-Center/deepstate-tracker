import ga4
fmt = lambda n: f"{int(n):,}".replace(",", " ")
def delta(c, p):
    if not p: return ""
    d = round((c - p) / p * 100)
    return f" ({'+' if d >= 0 else ''}{d}%)"
for d in (7,):
    print("\n".join(ga4.site_section(d, fmt, delta, part="full")))
print("BOTS", {k: v for k, v in ga4.LAST_BOTS.get("cur", {}).items() if k != "page"})
