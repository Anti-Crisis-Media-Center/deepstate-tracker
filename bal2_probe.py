"""Службове 27.12.2026: підсумок тесту форматів жовтої – з вибуховим дописом і без нього. Лише друкує."""
from statistics import median, mean
import analytics as A
import fb_balance as B

posts = B.collect(A, A.YELLOW_PAGE_ID)
vis = B.visits_by_path()
for p in posts:
    p["visits"] = vis.get(p["path"], 0) if p["path"] and p["kind"] != "none" else 0
OUT = "zrujnovane-zhytlo"
def table(ps, title):
    print(f"\n== {title}")
    st = {}
    for k, label in B.LABELS:
        q = [p for p in ps if p["kind"] == k]
        if not q: continue
        st[k] = dict(n=len(q), r=median(p["reach"] for p in q), v=median(p["visits"] for p in q),
                     vm=mean(p["visits"] for p in q), sv=sum(p["visits"] for p in q),
                     z=sum(1 for p in q if p["visits"] == 0), label=label)
    br = max(s["r"] for s in st.values()); bv = max(s["v"] for s in st.values()) or 1; bm = max(s["vm"] for s in st.values())
    for k, s in st.items():
        c = (s["r"]/br)**B.W_REACH * (s["v"]/bv)**B.W_SITE if s["v"] else 0
        c2 = (s["r"]/br)**B.W_REACH * (s["vm"]/bm)**B.W_SITE
        print(f"  {s['label']:30s} n={s['n']:2d} медОхопл={s['r']:6.0f} медПерех={s['v']:4.1f} серПерех={s['vm']:5.2f} "
              f"разом={s['sv']:4d} нуль={s['z']:2d} коефМед={c:.2f} коефСер={c2:.2f}")
print("W_REACH", B.W_REACH, "MIN", B.MIN_POSTS, "TEST_START", B.TEST_START)
table(posts, "усі дописи")
table([p for p in posts if not (p["path"] or "").startswith(OUT)], "без допису про списки зруйнованого житла")
print("\nДописи з посиланням (формат, охопл., переходи, шлях):")
for p in sorted(posts, key=lambda x: x["kind"]):
    if p["kind"] != "none":
        print(f"  {p['kind']:8s} {p['reach']:6d} {p['visits']:4d} {(p['path'] or '-')[:70]}")
