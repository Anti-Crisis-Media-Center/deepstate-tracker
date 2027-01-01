"""Міні-мапа змін за добу/тиждень: де саме змінилися позначення на мапі DeepState.

Малюємо з того, що бот уже зберігає: межі області, окупована територія (state/current.json),
нові ділянки (changes/<дата>.geojson), населені пункти (reference/settlements.geojson).
Без підкладки-карти зі сторонніх сервісів – лише наші дані, тож ліцензійних питань немає.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from shapely.geometry import box, shape
from shapely.ops import unary_union
from shapely.geometry import Polygon

# хвиля 2: єдина легенда на всіх картках і у відео (Юля 6.12); вмикається разом із tracker.WAVE2
WAVE2 = os.getenv("WAVE2", "0") == "1"
WAVE3 = os.getenv("WAVE3", "0") == "1"
WAVE5 = os.getenv("WAVE5", "0") == "1"   # хвиля «назви» 28.12
WAVE6 = os.getenv("WAVE6", "0") == "1"   # міні-хвиля 4.01: мапи за ділянками (обидві області на одній мапі), перший кадр відео
WAVE4 = os.getenv("WAVE4", "0") == "1"   # хвиля 21.12 (п. 7): сталі розміри шапки – цифра 52, заголовок 44, назви 40   # хвиля 14.12: спершу деокупація (рядок деокупації в шапці – першим)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
FONTS = ROOT / "assets" / "fonts"

BG = (13, 20, 40)
LAND = (40, 56, 96)          # 24.11.2026: трохи світліша (було (34,46,78) – зливалася з тлом)
OCC = (66, 32, 41)           # окуповано раніше – темніше (14.11.2026: середнє між (80,38,48) і (52,26,34)), щоб нова червона ділянка «вистрибувала»
DEOCC = (88, 196, 255)   # деокуповані ділянки – блакитні
TITLE_RED = (255, 110, 110)   # назви біля окупованих у заголовку, коли є обидва напрямки
FLIP = (235, 235, 245)      # «позначили й зняли» – світлий контур
GREY = (98, 100, 114)        # район проникнення (сіра зона) – приглушена (24.11.2026), щоб домінувала нова ділянка
GREY_NEW = (190, 190, 205)   # з окупованих стали сірими – світло-сірі (це не деокупація)
NEW = (255, 204, 51)         # фірмовий жовтий – лише для акцентів (заголовок)
NEW_OCC = (255, 45, 60)      # нові окуповані ділянки – яскраво-червоні зі світінням (14.11.2026: темно-червоні
                             # губилися на темно-червоному тлі окупованого; у Threads охоплення тягне саме ділянка)
NEW_OCC_GLOW = (255, 95, 95) # світіння навколо нових окупованих
BORDER = (150, 165, 200)
NEIGH = (44, 47, 58)         # інші області в кадрі (Харківська, Дніпропетровська, Запорізька) – нейтральний колір:
                             # даних про окупацію там у нас немає, мапа нічого про них не стверджує (Юля 22.11.2026)
OBL_LINE = (190, 200, 225)   # межі областей – тонкий світлий пунктир
FRAME = (70, 84, 120)        # тонка рамка навколо мапи
OBL_LABEL = (165, 176, 205)  # підписи областей – дрібніше за назви міст; 24.11.2026: світліші (контраст із підконтрольною 5,3:1, було 4,5)
LOGO = ROOT / "assets" / "logo_white.png"   # знак АКМЦ зліва вгорі на кожній мапі (рішення Юлі 21.11.2026)
LOGO_W = 100                  # ширина знака на 1080 px (24.11.2026: у півтора раза менший, був 150)
OBL_W = os.getenv("OBL_W") or ("600" if WAVE6 else "500")   # міні-хвиля 4.01, п. 6 (Юля 31.12): назви областей трохи жирніші
OBL_NAMES = {"UA14": "ДОНЕЦЬКА ОБЛАСТЬ", "UA44": "ЛУГАНСЬКА ОБЛАСТЬ", "UA63": "ХАРКІВСЬКА ОБЛАСТЬ",
             "UA12": "ДНІПРОПЕТРОВСЬКА ОБЛАСТЬ", "UA23": "ЗАПОРІЗЬКА ОБЛАСТЬ"}
LAST_FLAGS: list[str] = []    # після render(): що не вдалося (назву з тексту не підписано тощо) – для перевірки
LAST_LABELS: set = set()      # після render(): які назви підписано на мапі
WHITE, MUTED = (250, 250, 250), (175, 185, 205)
V_NAMES_COLOR = WHITE          # колір назв у шапці відео – білий (Юля 24.11.2026; жовтий сперечався з червоним)

CITIES = {"Краматорськ", "Слов'янськ", "Дружківка", "Костянтинівка", "Покровськ", "Мирноград", "Добропілля",
          "Білозерське", "Родинське", "Білицьке", "Лиман", "Сіверськ", "Часів Яр", "Торецьк", "Бахмут",
          "Курахове", "Селидове", "Новогродівка", "Українськ", "Гірник", "Святогірськ", "Миколаївка",
          "Авдіївка", "Мар'їнка", "Вугледар", "Залізне", "Соледар", "Світлодарськ", "Красногорівка"}


def _font(w: str, n: int):
    return ImageFont.truetype(str(FONTS / f"Montserrat-{w}.ttf"), n)


def _geoms(gj):
    if gj.get("type") == "FeatureCollection":
        return [shape(f["geometry"]) for f in gj["features"]]
    return [shape(gj)]


def _net(occ_u, free_u):
    """Підсумок за період: те, що позначили окупованим і не зняли (червоне); те, з чого позначку зняли
    і не повернули (блакитне); ділянки, де за період позначку і поставили, і зняли (штрихування)."""
    def ok(g):
        return g if g is not None and not g.is_empty and g.area > 1e-9 else None
    if occ_u is None or free_u is None:
        return ok(occ_u), ok(free_u), None
    return ok(occ_u.difference(free_u)), ok(free_u.difference(occ_u)), ok(occ_u.intersection(free_u))


def _load_steps(change_files: list[Path], oblast_key: str) -> list[tuple[list, list]]:
    """Зміни по днях у хронологічному порядку: [(окуповані, зняті), ...]. «Зняті» – і деокуповані,
    і ті, що з окупованих стали сірою зоною (to_grey); їх розрізняє _grey_changes."""
    out = []
    for p in sorted(change_files, key=lambda x: x.name):
        occ, free = [], []
        if p.exists():
            for f in json.loads(p.read_text())["features"]:
                if f["properties"].get("oblast") == oblast_key:
                    (free if f["properties"].get("change") in ("deoccupied", "to_grey") else occ).append(
                        shape(f["geometry"]))
        if occ or free:
            out.append((occ, free))
    return out


def _timeline(steps: list[tuple[list, list]]):
    """Проходимо зміни по черзі. red – позначено окупованим (і ще не знято), blue – знято (і ще не повернуто),
    back – ділянки, що повернулися до стану на початок періоду («позначили й зняли»)."""
    from shapely.geometry import Polygon
    red = blue = back = Polygon()
    for occ, free in steps:
        for g in occ:   # повернули позначку на щойно зняте – ділянка знову як на початку
            back = back.union(g.intersection(blue))
            red = red.union(g.difference(blue))
            blue = blue.difference(g)
        for g in free:  # зняли щойно поставлену позначку – теж як на початку
            back = back.union(g.intersection(red))
            blue = blue.union(g.difference(red))
            red = red.difference(g)
    back = back.difference(red).difference(blue)
    ok = lambda g: g if g is not None and not g.is_empty and g.area > 1e-9 else None  # noqa: E731
    return ok(red), ok(blue), ok(back)


def step_groups(change_files: list[Path], oblast_key: str = "donetsk", max_steps: int = 5) -> list[int]:
    """Кроки для відео: межі (кількість днів зі змінами) після кожного кроку.
    16.11.2026 (Юля): показуємо динаміку за період – КОЖЕН день зі змінами окремим кроком (блимнуло й
    світиться, далі наступне), навіть якщо була лише окупація; не більше max_steps – найближчі (сусідні
    короткі) дні зливаємо. Порожньо – якщо день зі змінами лише один."""
    steps = _load_steps(change_files, oblast_key)
    if len(steps) <= 1:
        return []
    ends = list(range(1, len(steps) + 1))
    while len(ends) > max_steps:   # забагато кроків – зливаємо пару сусідніх із найменшою сумарною кількістю днів
        gaps = [ends[0]] + [ends[i] - ends[i - 1] for i in range(1, len(ends))]
        i = min(range(len(ends) - 1), key=lambda j: gaps[j] + gaps[j + 1])
        del ends[i]
    return ends


def step_info(change_files: list[Path], oblast_key: str = "donetsk") -> list[tuple[str, str]]:
    """Для кожного дня зі змінами: (дата, напрямок «occ» / «free» / «mix»)."""
    days = [p.stem for p in sorted(change_files, key=lambda x: x.name)
            if p.exists() and any(f["properties"].get("oblast") == oblast_key
                                  for f in json.loads(p.read_text())["features"])]
    return [(d, "occ" if o and not f else "free" if f and not o else "mix")
            for d, (o, f) in zip(days, _load_steps(change_files, oblast_key))]


def _grey_changes(change_files: list[Path], oblast_key: str):
    gs = []
    for p in change_files:
        if p.exists():
            gs += [shape(f["geometry"]) for f in json.loads(p.read_text())["features"]
                   if f["properties"].get("oblast") == oblast_key and f["properties"].get("change") == "to_grey"]
    return unary_union(gs) if gs else None


def _split(g, grey):
    """Ділянку «знято» ділимо на деокуповану і ту, що стала сірою."""
    if g is None or grey is None:
        return g, None
    ok = lambda x: x if not x.is_empty and x.area > 1e-9 else None  # noqa: E731
    return ok(g.difference(grey)), ok(g.intersection(grey))


def _km2(g) -> float:
    if g is None:
        return 0.0
    return round(g.area * 111.32 ** 2 * math.cos(math.radians(g.centroid.y)), 2)


def breakdown(change_files: list[Path], oblast_key: str = "donetsk") -> dict:
    """Площі за підсумком періоду (км²): окуповано, деокуповано, з окупованих – у сіру зону,
    «позначили й зняли» (не входять ні в окуповане, ні в деокуповане)."""
    red, blue, back = _timeline(_load_steps(change_files, oblast_key))
    free, grey = _split(blue, _grey_changes(change_files, oblast_key))
    return {"occupied": _km2(red), "deoccupied": _km2(free), "to_grey": _km2(grey), "flip": _km2(back)}


def velvet(cover: Path, w: int, h: int):
    """Підкладка «як обкладинка»: та сама оксамитова текстура без тексту й мапи.
    Беремо колір країв обкладинки, додаємо м'які плями, дрібне зерно й темніші краї."""
    import numpy as np
    from PIL import ImageFilter
    cv = np.asarray(Image.open(cover).convert("RGB").resize((200, 200)), dtype=np.float32)
    base = np.median(cv[60:150, 130:190].reshape(-1, 3), axis=0) * 1.1   # колір текстури праворуч від мапи (як на обкладинці)
    rng = np.random.default_rng(7)
    big = Image.fromarray((rng.random((h // 40 + 2, w // 40 + 2)) * 255).astype("uint8")).resize(
        (w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(60))
    lum = 0.75 + 0.5 * (np.asarray(big, dtype=np.float32) / 255.0)
    grain = 1 + (rng.random((h, w)) - 0.5) * 0.16
    yy, xx = np.mgrid[0:h, 0:w]
    vig = 1 - 0.25 * (((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / 2
    arr = base[None, None, :] * (lum * grain * vig)[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))


INTRO_SIZE, INTRO_STEP, NEAR_SIZE = 41, 58, 38   # 16.12: варіант «… · DeepState» (44 px) розглянули й відхилили   # хвиля 21.12: заголовок, крок рядка заголовка, назви «Поблизу»
# 16.12.2026 (Юля): назви «Поблизу» – того ж розміру, що й «позначено окупованими» (38); акцент – лише жирністю.
# Відстань між рядками шапки – однакова: від низу одного рядка до верху великих літер наступного – HEAD_GAP
HEAD_GAP, HEAD_TOP, DATE_SIZE, REST_SIZE = 18, 34, 34, 38


def _cap(size: int, w: str = "800") -> float:
    """Висота великих літер (від базової лінії до верху «ДН»)."""
    return -_font(w, size).getbbox("ДН", anchor="ls")[1]


def _desc(size: int, w: str = "500") -> float:
    """Глибина виносних елементів (у, р) нижче базової лінії."""
    return _font(w, size).getbbox("уру", anchor="ls")[3]


def _quiet_sub_y(hb: dict, hb_fix: dict, subtitle: str, title: str, isz: int, vnum: int, cur: float) -> float:
    """«Без змін» – посередині місця, яке в день змін займають цифра й «Поблизу» (шапка однакової висоти)."""
    if subtitle != "Без змін" or title:
        return cur
    slot_top = (hb["date"] + _desc(DATE_SIZE)) if "date" in hb else (hb["intro"][-1] + _desc(isz, "800"))
    cap = _cap(isz)
    base = slot_top + (hb_fix["bottom"] - slot_top + cap) / 2
    return base - vnum


def head_baselines(i_lines: list, isz: int, date_line: bool, vnum: int, two_rows: bool, has_names: bool,
                   nsz: int, top: int = HEAD_TOP) -> dict:
    """Базові лінії рядків шапки з однаковими проміжками: заголовок (1–2 рядки) → період → цифра(и) → «Поблизу»."""
    out, prev_desc, y = {"intro": []}, None, top

    def nxt(cap_):
        nonlocal y
        y = (y + prev_desc + HEAD_GAP + cap_) if prev_desc is not None else (top + cap_)
        return y
    for _ in i_lines:
        out["intro"].append(nxt(_cap(isz))); prev_desc = _desc(isz, "800")
    if date_line:
        out["date"] = nxt(_cap(DATE_SIZE, "500")); prev_desc = _desc(DATE_SIZE)
    out["num"] = [nxt(_cap(vnum))]; prev_desc = _desc(REST_SIZE)
    for _ in range(int(two_rows)):   # True = 1 додатковий рядок; 2 – коли в шапці три рядки (1.01.2027)
        out["num"].append(nxt(_cap(vnum))); prev_desc = _desc(REST_SIZE)
    if has_names:
        out["names"] = nxt(_cap(nsz)); prev_desc = _desc(nsz)
    out["bottom"] = y + prev_desc
    return out


def fit_near_line(d, title: str, width: int, size: int) -> str:
    """16.12.2026 (хвиля 21.12, п. 7): «Поблизу: A · B · C та ще N на мапі» – завжди один рядок. Перша назва,
    далі наступні, поки вміщаються разом із «та ще N на мапі»; не вміщається – назву не ставимо (N більшає).
    Запасне – «та ще N» без «на мапі»."""
    import re as _r
    if not title.startswith("Поблизу: "):
        return title
    rest = title[len("Поблизу: "):]
    m = _r.search(r" та ще (\d+) на мапі$", rest)
    extra = int(m.group(1)) if m else 0
    names = (rest[:m.start()] if m else rest).split(" · ")
    f = _font("800", size)

    def build(ns, n, tail=" на мапі"):
        return "Поблизу: " + " · ".join(ns) + (f" та ще {n}{tail}" if n else "")
    while len(names) > 1 and d.textlength(build(names, extra), font=f) > width:
        names, extra = names[:-1], extra + 1
    line = build(names, extra)
    if d.textlength(line, font=f) > width and extra:
        line = build(names, extra, "")
    return line


def _wrap_title(d, title: str, width: int, big: int, small: int, one_min: int = 46) -> tuple[list[str], int]:
    """«Поблизу: A · B · C · D · E» – якомога менше рядків (до 3), по « · »; у один рядок – не дрібніше 46 px."""
    head, rest = (title.split(": ", 1) if title.startswith("Поблизу: ") else ("", title))
    parts = rest.split(" · ") if rest else [""]
    lead = head + ": " if head else ""

    def wrap(tsz):
        f = _font("800", tsz)
        lines, cur = [], lead
        for p_ in parts:
            cand = cur + ("" if cur == lead else " · ") + p_
            if cur != lead and d.textlength(cand, font=f) > width:
                lines.append(cur)
                cur = p_
            else:
                cur = cand
        lines.append(cur)
        return lines, all(d.textlength(ln, font=f) <= width for ln in lines)
    for n_lines in (1, 2, 3):
        lo = max(small, one_min) if n_lines == 1 else small
        for tsz in range(big, lo - 1, -2):
            lines, ok = wrap(tsz)
            if ok and len(lines) <= n_lines:
                return lines, tsz
    return wrap(small)[0], small


def _dashed(d, pts, fill, width=2, dash=12, gap=8):
    """Пунктирна лінія по точках (у пікселях)."""
    on, left = True, dash
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        seg = math.hypot(x1 - x0, y1 - y0)
        pos = 0.0
        while pos < seg:
            step = min(left, seg - pos)
            if on:
                t0, t1 = pos / seg, (pos + step) / seg
                d.line([(x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0), (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1)],
                       fill=fill, width=width)
            pos += step
            left -= step
            if left <= 1e-6:
                on = not on
                left = dash if on else gap


def _oblast_shapes() -> list[tuple[str, object]]:
    """[(pcode, геометрія)]: Донецька, Луганська та сусідні (Харківська, Дніпропетровська, Запорізька)."""
    out = []
    for fn in ("oblasts.geojson", "neighbors.geojson"):
        p = DATA / "reference" / fn
        if p.exists():
            for f in json.loads(p.read_text())["features"]:
                out.append((f["properties"].get("adm1_pcode"), shape(f["geometry"]).buffer(0)))
    return out


def _two_rows(subtitle: str) -> bool:
    return subtitle.startswith("позначено окупованими") and ", деокупованими" in subtitle


V_INTRO_Y = 349   # верх рядка «Донеччина на мапі DeepState» у відео (video.INTRO_Y 345 + 4)
LEG_SIZE, LEG_ROW = 24, 36   # хвиля 2: легенда 24 px на всіх картках, рядок 36 px


def _legend_wave2(steps, new_occ, final_free, flip, mw):
    """Хвиля 2 (Юля 6.12): однакові назви на всіх картках і у відео. Повертає (список, рядки):
    рядок заповнюється до кінця, решта – на другий рядок; розмір шрифту однаковий завжди."""
    new = []
    if steps and (new_occ is not None or final_free is None):
        new.append((NEW_OCC, "нова окупована"))
    if steps and (final_free is not None or flip is not None):
        new.append((DEOCC, "нова деокупована"))
    base = [(OCC, "окупована раніше"), (GREY, "сіра зона"), (LAND, "підконтрольна Україні")]
    # Юля 6.12 (12:28): перший рядок заповнюємо до кінця, що не влазить – переносимо на другий
    f = _font("500", LEG_SIZE)
    rows, x = [[]], 0
    for item in new + base:
        w = 36 + f.getlength(item[1])
        if rows[-1] and x + w > mw:
            rows.append([])
            x = 0
        rows[-1].append(item)
        x += w + 30
    return new + base[:1], rows   # для відео: решту (сіра, підконтрольна) додає спільний код нижче


def render(change_files: list[Path], out: Path, title: str, subtitle: str, size: int = 1080,
           oblast_key: str = "donetsk", show_new: bool = True, height: int | None = None,
           upto: int | None = None, since: int = 0, caption: str | None = None,
           hide_step: bool = False, backdrop: Path | None = None, date_marks: list | None = None,
           frame_override=None, head_color=None, inset: bool | None = None,
           must_label: list | None = None, blue_label: list | None = None,
           red_label: list | None = None, vhead: bool = False, vnum: int = 64,
           intro: str | None = None, small_inside: bool = False, date_line: str | None = None,
           obl_rows: list | None = None, span_both: bool = False) -> Path | None:
    """upto – для кадрів відео: показати стан після перших upto днів зі змінами, причому зміни днів
    since..upto (поточний крок) – їхнім кольором (червоним чи блакитним), навіть якщо потім їх знімуть.
    upto=None – підсумок періоду: червоне, блакитне й контур ділянок «позначили й зняли».
    height=None – квадрат для дописів; height=1920 – вертикальна мапа для відео (TikTok/Shorts),
    з полями під інтерфейс платформ зверху і знизу."""
    H = height or size
    vertical = H >= 1600          # TikTok/Shorts 9:16
    portrait = H != size and not vertical   # 4:5 (1080×1350) – Threads/Instagram: як квадрат, лише вища мапа
    # хвиля 2 (5.12.2026): шапка мапи-картинки в стилі відео – спершу цифра, потім «Поблизу: назви» (білі)
    vh = vertical or vhead
    # міні-хвиля 4.01: мапа ділянки на межі областей – два рядки «Донеччина: … / Луганщина: …» (obl_rows)
    _tr = (max(1, len(obl_rows) - 1) if obl_rows else False) or _two_rows(subtitle)   # 1.01.2027: до 3 рядків (обидва напрямки)
    steps = _load_steps(change_files, oblast_key) if change_files else []
    if not steps and frame_override is None:
        return None
    if steps:
        allg = [g for o, f in steps for g in o + f]
        if span_both:   # міні-хвиля 4.01: кадр і підписи – по ділянках обох областей
            allg += [g for k_ in ("donetsk", "luhansk") if k_ != oblast_key
                     for o, f in _load_steps(change_files, k_) for g in o + f]
        new = unary_union(allg)   # для кадру й підписів
    else:   # день без змін (макет 24.11.2026): кадр – уся лінія фронту, нових ділянок немає
        new = frame_override.centroid.buffer(1e-7)
        show_new = False
    new_occ, new_free, flip = _timeline(steps)            # підсумок періоду
    grey_ch = _grey_changes(change_files, oblast_key)      # з окупованих – у сіру зону
    final_free, final_grey = _split(new_free, grey_ch)
    legend2, leg_rows = _legend_wave2(steps, new_occ, final_free, flip, size - 80) if WAVE2 else (None, 1)
    cur = _timeline(steps[:upto]) if upto is not None else (new_occ, new_free, flip)
    hl_occ = hl_free = None
    if upto is not None:
        ho = [g for o, _ in steps[since:upto] for g in o]
        hf = [g for _, f in steps[since:upto] for g in f]
        hl_occ = unary_union(ho) if ho else None
        hl_free = unary_union(hf) if hf else None
    st = json.loads((DATA / "state" / "current.json").read_text())
    # окупація обох областей: інакше сусідня область у кадрі (напр. Луганщина біля Сіверська)
    # зафарбовувалась як «підконтрольна Україні» (22.11.2026)
    occ = unary_union([g for v in st["occupied"].values() if v for g in _geoms(v)])
    # фон – окупація на початок періоду, щоб «до змін» і повернуті ділянки виглядали так, як були
    if new_free is not None:
        occ = occ.union(new_free)
    if new_occ is not None:
        occ = occ.difference(new_occ)
    # хвиля «назви» (Юля 22.12): ділянка на межі областей – зміни СУСІДНЬОЇ області теж малюємо (тим самим кольором,
    # без підрахунку в шапці), інакше на мапі Донеччини луганська частина тієї ж деокупації виглядала окупованою
    xo_occ = xo_free = xo_grey = None
    if WAVE5 and change_files:
        try:
            _xo_steps = [s_ for k_ in ("donetsk", "luhansk") if k_ != oblast_key
                         for s_ in _load_steps(change_files, k_)]
            if _xo_steps:
                xo_occ, xo_free, _ = _timeline(_xo_steps)
                _xo_grey = unary_union([_grey_changes(change_files, k_) or Polygon() for k_ in ("donetsk", "luhansk")
                                        if k_ != oblast_key])
                xo_free, xo_grey = _split(xo_free, None if _xo_grey.is_empty else _xo_grey)
                if xo_free is not None:
                    occ = occ.union(xo_free)
                if xo_grey is not None:
                    occ = occ.union(xo_grey)
                if xo_occ is not None:
                    occ = occ.difference(xo_occ)
        except Exception:  # noqa: BLE001
            xo_occ = xo_free = xo_grey = None
    _unk = [g for v in (st.get("unknown") or {}).values() if v for g in _geoms(v)]
    unk = unary_union(_unk) if _unk else None
    obl = json.loads((DATA / "reference" / "oblasts.geojson").read_text())
    region = unary_union([shape(f["geometry"]) for f in obl["features"]])  # обидві області

    # заголовок «Поблизу: A · B · …» – заздалегідь розбиваємо на рядки (до 3), бо від їхньої кількості
    # залежить, де починається мапа (24.11.2026: без порожньої смуги під підзаголовком – мапа більша)
    _md = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    _tw = size - 80
    # 24.11.2026 (Юля): жовті назви – трохи менші, щоб не «набрасувалися» (було 66/56)
    # 1.12.2026 (Юля): на картинках багато назв (місячний – 7) займали три рядки по 48 px – «огромні».
    # Тепер на картинках мінімум 30 px: такі назви стають у два рядки дрібніше; 1–4 назви – як було
    t_lines, t_size = _wrap_title(_md, title, _tw, 44 if vh else 48, 32 if vh else 30, one_min=32 if vh else 40)
    i_lines, i_size = ([intro] if intro else []), 38
    if WAVE4 and vh:
        # 16.12.2026 (хвиля 21.12, п. 7, Юля 9.12): сталі розміри шапки на всіх платформах – цифра найбільша (52),
        # заголовок більший, ніж був (44 замість 38), назви «Поблизу» – завжди одного розміру (40) і завжди в один рядок
        vnum = vnum + 4
        if title:
            t_lines, t_size = [fit_near_line(_md, title, _tw, NEAR_SIZE)], NEAR_SIZE
            if _md.textlength(t_lines[0], font=_font("800", NEAR_SIZE)) > _tw:   # запасне: дрібніше, але один рядок
                while t_size > 30 and _md.textlength(t_lines[0], font=_font("800", t_size)) > _tw:
                    t_size -= 2
        if intro:
            i_size = INTRO_SIZE
            if _md.textlength(intro, font=_font("800", i_size)) > _tw and " на мапі " in intro:
                a_, b_ = intro.split(" на мапі ", 1)   # «Донеччина й Луганщина» / «на мапі DeepState»
                i_lines = [a_, "на мапі " + b_]

    # кадр: нова ділянка + ~18 км навколо, з урахуванням широти
    frame = frame_override if frame_override is not None else new
    if must_label:   # назви із заголовка мають потрапити в кадр – розширюємо його до цих пунктів
        try:
            from shapely.geometry import MultiPoint
            st_all = json.loads((DATA / "reference" / "settlements.geojson").read_text())["features"]
            pts_m = [shape(f["geometry"]).centroid for f in st_all if f["properties"]["ADM4_UA"] in set(must_label)]
            pts_m = [p for p in pts_m if p.distance(new) < 0.25]       # не далі ~25 км – інакше це інший тезка
            if pts_m:
                frame = unary_union([new.envelope, MultiPoint(pts_m).envelope.buffer(0.03)])
        except Exception:  # noqa: BLE001
            frame = new
    cx, cy = frame.centroid.x, frame.centroid.y
    kx = math.cos(math.radians(cy))
    minx, miny, maxx, maxy = frame.bounds
    extra_lines = max(0, len(t_lines) - 1)
    if vertical:
        # TikTok/Shorts/Reels (24.11.2026): зверху ~300 px – інтерфейс і рядок «Донеччина на мапі DeepState»
        # (його домальовує відео); шапка: спершу що сталося (цифра), потім де (назви) – так читає новий глядач;
        # праворуч ~170 px – кнопки лайків і коментарів, тож мапа вужча й притиснута ліворуч
        v_sub_y = 440   # 30.11.2026: було 300; усе опущено на ~140 px, щоб рядок над шапкою не зрізався в стрічці FB 4:5
        v_names_y = v_sub_y + 66 + 22      # цифра у відео – велика (64 px), назви – дрібніші (Юля 24.11.2026)
        if _tr:           # окупація й деокупація – дві цифри двома рядками (Юля 27.11.2026)
            v_names_y += 74
        if vhead:   # хвиля 2 (Юля 6.12): шапка відео – ті самі розміри й відступи, що на картках
            v_sub_y = V_INTRO_Y + 106 if date_line else V_INTRO_Y + 56
            v_names_y = v_sub_y + vnum + 34 + ((vnum + 10) if _tr else 0)
        top, bottom = max(640, v_names_y + len(t_lines) * (t_size + 10) + 20), 480
        if WAVE4 and vhead and intro:   # хвиля 21.12: у відео – ті самі розміри й рівні проміжки, що на картках
            _hb = head_baselines(i_lines, i_size, bool(date_line), (i_size if subtitle == "Без змін" else vnum), _tr, bool(title), t_size,
                                 top=V_INTRO_Y)
            v_sub_y = _hb["num"][0] - vnum
            num_step = (_hb["num"][1] - _hb["num"][0]) if len(_hb["num"]) > 1 else vnum + 10
            if title:
                v_names_y = _hb["names"] - _font("800", t_size).getmetrics()[0]
            _hb_fix = head_baselines(i_lines, i_size, bool(date_line), vnum, _tr, True, NEAR_SIZE,
                                     top=V_INTRO_Y)
            v_sub_y = _quiet_sub_y(_hb, _hb_fix, subtitle, title, i_size, vnum, v_sub_y)
            top = max(640, int(max(_hb["bottom"], _hb_fix["bottom"])) + 20)
        mw = size - 40 - 170   # YouTube: кнопки ширші за TikTok (~170 px), Reels і TikTok – ~145
        mh = H - top - bottom
    elif vhead:
        # хвиля 2: як у відео, але без полів під інтерфейс – цифра зверху, під нею назви, далі мапа
        v_sub_y = 34 + (56 if intro else 0) + (50 if date_line else 0)   # «Донеччина на мапі DeepState» – першим рядком, як у відео
        v_names_y = v_sub_y + vnum + 34
        if _tr:
            v_names_y += vnum + 10
        if WAVE4 and intro:   # більший заголовок (44), можливо у два рядки; рівні проміжки між рядками (Юля 16.12)
            _hb = head_baselines(i_lines, i_size, bool(date_line), (i_size if subtitle == "Без змін" else vnum), _tr, bool(title), t_size)
            v_sub_y = _hb["num"][0] - vnum              # цифра малюється на базовій лінії v_sub_y + vnum
            num_step = (_hb["num"][1] - _hb["num"][0]) if len(_hb["num"]) > 1 else vnum + 10
            if title:
                v_names_y = _hb["names"] - _font("800", t_size).getmetrics()[0]   # текст малюється від лінії асценденту
        top = v_names_y + (len(t_lines) * (t_size + 10) if title else 0) + 34
        if WAVE4 and intro:
            # 16.12.2026 (Юля): шапка завжди заввишки як у день змін (4 рядки) – мапа однакового розміру й на тому
            # самому місці в тихі дні й дні змін (сторіз поруч не «стрибають»); «Без змін» – посередині вільного місця
            _hb_fix = head_baselines(i_lines, i_size, bool(date_line), vnum, _tr, True, NEAR_SIZE)
            v_sub_y = _quiet_sub_y(_hb, _hb_fix, subtitle, title, i_size, vnum, v_sub_y)
            top = int(max(_hb["bottom"], _hb_fix["bottom"])) + 34
        bottom = 125 + LEG_ROW * (len(leg_rows) - 1) if WAVE2 else 125
        if WAVE4 and intro:   # 16.12: під легенду завжди 2 рядки – мапа однакова і вгорі, і внизу
            bottom = 125 + LEG_ROW * max(1, len(leg_rows) - 1)
        mw, mh = size - 80, H - top - bottom
    else:
        # 4:5 і квадрат: мапа на всю ширину (1000 px), висота – усе, що лишається під заголовком і над легендою
        top, bottom = 215 + 50 * extra_lines, (125 + LEG_ROW * (len(leg_rows) - 1) if WAVE2 else 125)
        mw, mh = size - 80, H - top - bottom
    ox = 40 if vertical else (size - mw) // 2
    # пікселів на градус широти: кадр (+~18 км з кожного боку) має влізти і по ширині, і по висоті
    sc = min(mw / ((maxx - minx) * kx + 0.32), mh / ((maxy - miny) + 0.32))
    hx, hy = mw / (2 * sc), mh / (2 * sc)
    # знак АКМЦ зліва вгорі: якщо під нього потрапляє ділянка змін – зсуваємо кадр (рішення 21.11.2026)
    logo_h = round(LOGO_W * 319 / 600)
    logo_box = box(0, 0, LOGO_W + 36, logo_h + 36)            # у пікселях відносно лівого верхнього кута мапи
    for _ in range(3):
        def _pxl(x, y, cx=cx, cy=cy):
            return ((x - (cx - hx / kx)) * kx * sc, (cy + hy - y) * sc)
        try:
            from shapely.ops import transform as _tf
            under = any(_tf(lambda x, y, z=None: _pxl(x, y), g_).intersects(logo_box)
                        for g_ in getattr(new, "geoms", [new]) if not g_.is_empty)
        except Exception:  # noqa: BLE001
            under = False
        if not under:
            break
        cx -= (LOGO_W + 40) / sc / kx        # кадр – лівіше й вище: ділянка відходить від лівого верхнього кута
        cy += (logo_h + 40) / sc
    view = box(cx - hx / kx, cy - hy, cx + hx / kx, cy + hy)

    def px(x, y):
        return (ox + (x - (cx - hx / kx)) * kx * sc, top + (cy + hy - y) * sc)

    S = 2  # малюємо вдвічі більшим для згладжування
    big = Image.new("RGB", (size * S, H * S), BG)
    d = ImageDraw.Draw(big)

    def poly(g, fill=None, outline=None, width=1):
        g = g.intersection(view)
        for p in getattr(g, "geoms", [g]):
            if p.is_empty or p.geom_type != "Polygon":
                continue
            pts = [(a * S, b * S) for a, b in (px(x, y) for x, y in p.exterior.coords)]
            d.polygon(pts, fill=fill, outline=outline, width=width * S)
            for hole in p.interiors:
                d.polygon([(a * S, b * S) for a, b in (px(x, y) for x, y in hole.coords)], fill=LAND)

    obl_shapes = _oblast_shapes()
    # 24.11.2026 (Юля): сусідні області – так само, як наші: підконтрольне синім, окуповане червоним, сіра зона
    # сірим (люди думають ширше й лякаються «незрозумілого» кольору). Якщо даних про сусідів у знімку ще немає –
    # нейтральний колір, як раніше: мапа не стверджує того, чого ми не знаємо
    nb = st.get("neighbors") or {}
    nb_occ = [g for v in (nb.get("occupied") or {}).values() if v for g in _geoms(v)]
    nb_unk = [g for v in (nb.get("unknown") or {}).values() if v for g in _geoms(v)]
    for pc, g_ in obl_shapes:
        if pc not in ("UA14", "UA44"):
            poly(g_, fill=LAND if nb else NEIGH)
    poly(region, fill=LAND)
    if nb_occ:
        poly(unary_union(nb_occ), fill=OCC)
    if nb_unk:
        poly(unary_union(nb_unk), fill=GREY)
    poly(occ, fill=OCC)
    grey_bg = unk
    if upto is not None or not show_new:
        # кадри «до» і проміжні: там, де за період з'явилася окупація, до неї зазвичай була сіра зона –
        # малюємо її сірою, а не підконтрольною (знімків сірої зони на початок періоду ми не зберігаємо)
        occ_ch = [g for o, _ in steps for g in o]
        if occ_ch:
            add = unary_union(occ_ch).difference(occ)
            grey_bg = add if unk is None else unk.union(add)
        if WAVE6 and grey_ch is not None and grey_bg is not None:
            # міні-хвиля 4.01 (Юля 28.12): ділянка, що за період перейшла з окупованої в сіру зону, у кадрі «до змін» –
            # бордова (окупована, як була); сіріє лише в кадрі свого кроку (c_grey/hl_grey нижче). Було: сіра одразу
            grey_bg = grey_bg.difference(grey_ch)
    if WAVE6 and (upto is not None or not show_new) and xo_grey is not None and grey_bg is not None:
        grey_bg = grey_bg.difference(xo_grey)   # те саме для частини сусідньої області на мапі ділянки на межі
    if grey_bg is not None and not grey_bg.is_empty:
        poly(grey_bg, fill=GREY)
    # межі областей – тонкий світлий пунктир, завжди (навіть якщо сусідньої області в кадрі лише смужка; Юля 22.11)
    try:
        lines_ = []
        for i, (pa, ga) in enumerate(obl_shapes):
            for pb, gb in obl_shapes[i + 1:]:
                if "UA14" not in (pa, pb) and "UA44" not in (pa, pb):
                    continue
                ln = ga.boundary.intersection(gb.buffer(0.004)).intersection(view)
                lines_ += [l_ for l_ in getattr(ln, "geoms", [ln]) if l_.geom_type == "LineString" and not l_.is_empty]
        # 30.11.2026 (Юля): пунктир не заходить під знак АКМЦ (у тижневому 23–30.11 межа з Харківщиною
        # різала лого), а дрібні шматки, що лишаються після цього (<40 px), не малюємо – вони читаються як сміття
        from shapely.geometry import LineString as _LS, box as _lbox
        _lg_h = round(LOGO_W * 319 / 600)
        _lgb = _lbox(ox + 18 - 14, top + 18 - 14, ox + 18 + LOGO_W + 14, top + 18 + _lg_h + 14)
        for l_ in lines_:
            pl_ = _LS([px(x, y) for x, y in l_.coords]).difference(_lgb)
            for sg_ in getattr(pl_, "geoms", [pl_]):
                if sg_.is_empty or sg_.geom_type != "LineString" or sg_.length < 40:
                    continue
                _dashed(d, [(a * S, b * S) for a, b in sg_.coords], OBL_LINE, width=2 * S,
                        dash=12 * S, gap=8 * S)
    except Exception:  # noqa: BLE001
        pass
    layers = []
    if not show_new:
        new_draw = False
    else:
        new_draw = True
    # світіння навколо нових ділянок
    glow = Image.new("L", big.size, 0)
    gd = ImageDraw.Draw(glow)
    for p in getattr(new, "geoms", [new]):
        pts = [(a * S, b * S) for a, b in (px(x, y) for x, y in p.exterior.coords)]
        gd.polygon(pts, fill=255)
    glow = glow.filter(ImageFilter.MaxFilter(31)).filter(ImageFilter.GaussianBlur(14))
    if new_draw:
        c_red, c_blue, c_back = cur
        c_blue, c_grey = _split(c_blue, grey_ch)
        hl_free, hl_grey = _split(hl_free, grey_ch)
        if hide_step:   # «вимкнений» кадр для блимання: ділянки поточного кроку – без кольору, як до них
            hs = [g for g in (hl_occ, hl_free) if g is not None]   # сіре не блимає – воно просто сіріє
            hu = unary_union(hs) if hs else None
            if hu is not None:
                c_red = c_red.difference(hu) if c_red is not None else None
                c_blue = c_blue.difference(hu) if c_blue is not None else None
                c_back = c_back.difference(hu) if c_back is not None else None
            hl_occ = hl_free = None
        for h in (hl_free, hl_grey):   # поточний крок: зняте – блакитним (чи сірим), навіть якщо було червоним
            if h is not None and c_red is not None:
                c_red = c_red.difference(h)
        layers = [(c_red, NEW_OCC, NEW_OCC_GLOW), (c_blue, DEOCC, (200, 240, 255)),
                  (hl_occ, NEW_OCC, NEW_OCC_GLOW), (hl_free, DEOCC, (200, 240, 255))]
        if hl_occ is not None:
            layers[3] = (hl_free.difference(hl_occ) if hl_free is not None else None, DEOCC, (200, 240, 255))
        if WAVE5:   # сусідня область – стан після змін (див. вище), без окремого блимання
            if xo_grey is not None:
                poly(xo_grey, fill=GREY)
            layers = [(xo_occ, NEW_OCC, NEW_OCC_GLOW), (xo_free, DEOCC, (200, 240, 255))] + layers
        for g in (c_grey, hl_grey):   # з окупованих у сіру зону – просто сіре, як решта сірої зони, без підсвітки
            if g is not None:
                poly(g, fill=GREY)
        for geom, col, edge in layers:
            if geom is None:
                continue
            gl = Image.new("L", big.size, 0)
            gld = ImageDraw.Draw(gl)
            for p in getattr(geom, "geoms", [geom]):
                if p.geom_type != "Polygon" or p.is_empty:
                    continue
                pts = [(a * S, b * S) for a, b in (px(x, y) for x, y in p.exterior.coords)]
                gld.polygon(pts, fill=255)
                xs, ys = zip(*pts)
                if max(max(xs) - min(xs), max(ys) - min(ys)) < 24 * S:   # крихітна ділянка (під точкою міста) –
                    cx_, cy_ = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2   # ширше світіння, щоб її було видно
                    gld.ellipse([cx_ - 16 * S, cy_ - 16 * S, cx_ + 16 * S, cy_ + 16 * S], fill=255)
            wide = col == NEW_OCC   # червоне – ширше й щільніше світіння, як було в жовтого (14.11.2026)
            gl = gl.filter(ImageFilter.MaxFilter(45 if wide else 31)).filter(ImageFilter.GaussianBlur(22 if wide else 14))
            gcol = edge if col == NEW_OCC else col   # темно-червоне світіння на темному фоні губиться – світліше
            k_ = 1.0 if col == NEW_OCC else 0.5   # червоне світіння – яскравіше (14.11.2026)
            big.paste(Image.new("RGB", big.size, gcol), (0, 0), gl.point(lambda v, k_=k_: int(v * k_)))
            d = ImageDraw.Draw(big)
            poly(geom, fill=col, outline=edge, width=1)
    img = big.resize((size, H), Image.LANCZOS)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, size, top - 10], fill=BG)
    d.rectangle([0, top + mh + 10, size, H], fill=BG)
    if backdrop is not None and Path(backdrop).exists():   # оксамитова підкладка, як у обкладинки
        bd = velvet(Path(backdrop), size, H)
        bd.paste(img.crop((ox, top, ox + mw, top + mh)), (ox, top))
        img = bd
        d = ImageDraw.Draw(img)

    # ПІДПИСИ (24.11.2026, принцип «текст = мапа»): біля ділянок – лише назви з тексту (must_label), жирним білим;
    # «сусідні» села, яких немає в тексті, не підписуємо; великі міста – як орієнтир, іншим (приглушеним) стилем
    global LAST_FLAGS, LAST_LABELS
    LAST_FLAGS, LAST_LABELS = [], set()
    st_feats = json.loads((DATA / "reference" / "settlements.geojson").read_text())["features"]
    pts = []
    from tracker import is_city as _is_city
    for f in st_feats:
        g = shape(f["geometry"]).centroid
        if view.contains(g):
            nm = f["properties"]["ADM4_UA"]
            pts.append((_is_city(nm, f["properties"].get("ADM2_UA")), -g.distance(new), nm, g))
    must = list(dict.fromkeys(must_label or []))
    must_pts, seen_m = [], set()
    for p_ in sorted([p for p in pts if p[2] in set(must)], key=lambda p: -p[1]):   # для тезок – найближчий до змін
        if p_[2] not in seen_m:
            seen_m.add(p_[2])
            must_pts.append(p_)
    cities = sorted([p for p in pts if p[0] and p[2] not in set(must)], key=lambda p: -p[1])[:5]
    # хвиля «назви» (Юля 22.12): село, яке замінило місто чи центр громади, не зникає – звичайним (не жирним) підписом
    try:
        from tracker import W5_NEAR as _w5n
    except Exception:  # noqa: BLE001
        _w5n = {}
    near_keep = [n for m_ in must for n in _w5n.get(m_, []) if n not in set(must)]
    # хвиля 2 (Юля 5.12): села ВСЕРЕДИНІ нових ділянок – дрібно, щоб людина знайшла своє; лише ті, що в полігоні
    small_pts = []
    for nk in dict.fromkeys(near_keep):
        cand_k = sorted([p for p in pts if p[2] == nk], key=lambda p: -p[1])[:1]   # тезки – найближча до змін
        small_pts += cand_k
    if small_inside and steps:
        inside_g = new.buffer(0.002)
        seen_s = set(must) | {p_[2] for p_ in small_pts}
        for p_ in sorted(pts, key=lambda p: -p[1]):
            if p_[2] not in seen_s and inside_g.contains(p_[3]):
                seen_s.add(p_[2])
                small_pts.append(p_)
        cities = [c for c in cities if c[2] not in seen_s]
    cities = [c for c in cities if c[2] not in {p_[2] for p_ in small_pts}]
    if not steps:   # день без змін: орієнтири – найбільші міста, а не «найближчі до змін»
        key_c = ["Краматорськ", "Слов'янськ", "Костянтинівка", "Дружківка", "Добропілля", "Лиман", "Покровськ"]
        cities = sorted([p for p in pts if p[2] in key_c], key=lambda p: key_c.index(p[2]))
    lg_x, lg_y = ox + 18, top + 18
    boxes = [(lg_x - 8, lg_y - 8, lg_x + LOGO_W + 12, lg_y + round(LOGO_W * 319 / 600) + 12)]   # місце знака АКМЦ
    used = set()
    label_at: dict = {}
    from shapely.geometry import Polygon as _Poly, box as _box
    patch_px = []
    for part in getattr(new, "geoms", [new]):
        if part.is_empty or part.geom_type != "Polygon":
            continue
        try:
            patch_px.append(_Poly([px(x_, y_) for x_, y_ in part.exterior.coords]).buffer(8))
        except Exception:  # noqa: BLE001
            pass
    # мінікарта-орієнтир у відео (24.11.2026, на пробу): контур Донеччини й Луганщини з рамкою «ми тут»;
    # у нижньому правому куті мапи, а якщо там ділянки змін – у нижньому лівому; якщо й там – без неї
    # 16.12.2026 (хвиля 21.12, п. 2): мінімапа – і на картках, і в сторіз, але лише на мапах зі змінами
    # (тиха мапа і так показує всю Донеччину)
    if ((vertical or (WAVE4 and vhead and bool(steps))) if inset is None else inset):
        try:
            iw, ih = 270, 200
            spots = [(ox + mw - iw - 14, top + mh - ih - 14), (ox + 14, top + mh - ih - 14)]
            spot = next(((ix, iy) for ix, iy in spots
                         if not any(pp.intersects(_box(ix, iy, ix + iw, iy + ih)) for pp in patch_px)), None)
            if spot:
                ix, iy = spot
                rb = region.bounds
                kr = math.cos(math.radians((rb[1] + rb[3]) / 2))
                k2 = 2
                isc = min((iw - 24) / ((rb[2] - rb[0]) * kr), (ih - 24) / (rb[3] - rb[1])) * k2
                offx = (iw * k2 - (rb[2] - rb[0]) * kr * isc) / 2
                offy = (ih * k2 - (rb[3] - rb[1]) * isc) / 2
                ins = Image.new("RGB", (iw * k2, ih * k2), BG)
                di = ImageDraw.Draw(ins)

                def ip(x_, y_):
                    return (offx + (x_ - rb[0]) * kr * isc, offy + (rb[3] - y_) * isc)

                def ipoly(g_, fill):
                    for q in getattr(g_, "geoms", [g_]):
                        if q.geom_type == "Polygon" and not q.is_empty:
                            di.polygon([ip(*c_) for c_ in q.exterior.coords], fill=fill)
                ipoly(region, LAND)
                ipoly(occ.intersection(region), OCC)
                for pc_, g_o in obl_shapes:   # контури Донеччини й Луганщини – світлою лінією (окупована
                    if pc_ in ("UA14", "UA44"):   # Луганщина інакше зливається з тлом)
                        for q in getattr(g_o, "geoms", [g_o]):
                            if q.geom_type == "Polygon":
                                di.line([ip(*c_) for c_ in q.exterior.coords], fill=(150, 162, 192), width=2 * k2)
                vb = view.bounds
                di.rectangle([*ip(vb[0], vb[3]), *ip(vb[2], vb[1])], outline=WHITE, width=3 * k2)
                ins = ins.resize((iw, ih), Image.LANCZOS)
                img.paste(ins, (ix, iy))
                d = ImageDraw.Draw(img)
                d.rectangle([ix, iy, ix + iw, iy + ih], outline=FRAME, width=2)
                boxes.append((ix - 6, iy - 6, ix + iw + 6, iy + ih + 6))
        except Exception:  # noqa: BLE001
            pass
    hit = lambda bb: (any(not (bb[2] < b[0] or bb[0] > b[2] or bb[3] < b[1] or bb[1] > b[3]) for b in boxes)  # noqa: E731
                      or any(pp.intersects(_box(*bb)) for pp in patch_px))
    # хвиля «назви» (Юля 22.12, 22.12 «Невське / Новолюбівка», «Іванівка»): назва – ПОРУЧ зі своєю точкою, не далеко;
    # чужу точку назва не закриває; головна назва краще ляже на ділянку, ніж відʼїде від точки
    dot_px = {}   # точки, які точно будуть на мапі: головні назви одразу, решта – щойно їх підписано
    if WAVE5:
        for _c, _d, _nm, _g in must_pts:
            dot_px.setdefault(_nm, px(_g.x, _g.y))
    def _hits_dot(bb, own):
        return any(not (bb[2] < dx - 7 or bb[0] > dx + 7 or bb[3] < dy - 7 or bb[1] > dy + 7)
                   for n_, (dx, dy) in dot_px.items() if n_ != own)
    # 23.12 (Юля, 5.12 Федорівка/Веселе, 22.12 Невське/Новолюбівка): дві близькі точки – назви розводимо порівну:
    # назва верхньої точки трохи вище своєї точки, нижньої – трохи нижче, обидві поруч зі своїми точками.
    # _bias[назва] – на скільки px зсунути назву від рівня точки (мінус – вгору).
    _bias = {}
    if WAVE5:
        _pp = [(_nm, px(_g.x, _g.y), 34 if _k == "must" else 25)
               for _k, _grp in (("must", must_pts), ("small", small_pts)) for _c, _d, _nm, _g in _grp]
        _cty = {c_[2] for c_ in cities} if WAVE6 else set()
        if WAVE6:   # міні-хвиля 4.01 (Юля 31.12, «Мирноград» піднято, «Покровськ» на рівні точки): міста-орієнтири – теж порівну
            _pp += [(_nm, px(_g.x, _g.y), 26) for _c, _d, _nm, _g in cities]
        for _i, (_n1, (_x1, _y1), _s1) in enumerate(_pp):
            for _n2, (_x2, _y2), _s2 in _pp[_i + 1:]:
                _need = 0.42 * (_s1 + _s2) + 6           # півсуми висоти літер + проміжок
                if WAVE6 and (_n1 in _cty or _n2 in _cty):
                    _need += 14   # 31.12: з містом – більший запас: назви не ближче 8 px + повітря
                _dy = abs(_y1 - _y2)
                if _dy >= _need or abs(_x1 - _x2) > 160:
                    continue
                _b = min(14, round((_need - _dy) / 2))
                _up, _dn = (_n1, _n2) if _y1 <= _y2 else (_n2, _n1)
                _bias[_up] = min(_bias.get(_up, 0), -_b)
                _bias[_dn] = max(_bias.get(_dn, 0), _b)
    def _hits_lbl(bb, _lg=0):
        return any(not (bb[2] + _lg < b[0] or bb[0] - _lg > b[2] or bb[3] + _lg < b[1] or bb[1] - _lg > b[3])
                   for b in boxes)
    for grp_kind, group in (("must", must_pts), ("small", small_pts), ("city", cities)):
        is_must, is_small = grp_kind == "must", grp_kind == "small"
        for is_city, _, nm, g in group:
            if nm in used:
                continue
            x, y = px(g.x, g.y)
            if not (ox + 20 < x < ox + mw - 20 and top + 20 < y < top + mh - 20):
                continue
            f = _font("800", 34) if is_must else _font("500", 25 if is_small else 26)
            w = d.textlength(nm, font=f)
            hh = (40 + (26 if date_marks else 0)) if is_must else 30 if is_small else 32   # у відео під назвою – місце для дати
            cand = [(x + 12, y - 18), (x - 12 - w, y - 18)]
            if is_small:
                cand = [(x + 10, y - 16), (x - 10 - w, y - 16), (x - w / 2, y + 8), (x - w / 2, y - 38)]
            if is_must:   # назву з тексту не пропускаємо: пробуємо також під і над точкою
                cand += [(x + 12, y + 14), (x - 12 - w, y + 14), (x + 12, y - 52), (x - 12 - w, y - 52),
                         (x - w / 2, y + 14), (x - w / 2, y - 52), (x + 12, y + 48), (x - 12 - w, y + 48),
                         (x - w / 2, y + 48), (x - w / 2, y - 86)]
            if is_must:   # 24.11.2026: ще далі від точки (місяць – багато назв поруч)
                cand += [(x + 12, y + 82), (x - 12 - w, y + 82), (x - w / 2, y + 82), (x + 12, y - 120),
                         (x - 12 - w, y - 120), (x - w / 2, y - 120), (x + 40, y - 18), (x - 40 - w, y - 18)]
            fits = [c for c in cand if ox + 8 <= c[0] and c[0] + w <= ox + mw - 8
                    and top + 8 <= c[1] and c[1] + hh <= top + mh - 8]
            cand = fits or (cand[:1] if is_must else [])   # приглушене місто, що не влазить у рамку, – не підписуємо
            pos = None
            if WAVE5:
                # 22.12 (Юля, розбір 22.12 / 5.12): назва – впритул до своєї точки; не заходить на ділянки змін
                # (червоні й блакитні), якщо поруч є вільне місце; дві близькі точки – одна назва трохи вище,
                # друга трохи нижче. Порядок: праворуч, ліворуч, праворуч нижче / ліворуч нижче, праворуч вище /
                # ліворуч вище, над, під. З дозволених (без чужих назв і точок) – та, що найменше заходить на ділянку.
                dx_ = 12 if is_must else 10
                # 23.12 (Юля, 22.12 «Іванівка» низько): v=0 – середина самих літер на рівні точки
                _gb = f.getbbox(nm)
                dy_ = round((_gb[1] + _gb[3]) / 2)
                # праворуч / ліворуч на кількох висотах (від рівня точки – нижче, вище), далі над і під точкою
                _b0 = _bias.get(nm, 0)
                _vs = [_b0 + v_ for v_ in (0, 3, -3, 6, -6, 9, -9, 12, -12, 18, -18, 24, -24)]
                # 23.12 (Юля, 22.12 «Іванівка»): на рівні точки, але з трохи більшим відступом – краще, ніж нижче;
                # друге поле – наскільки далеко від бажаної висоти (кроки по 6 px): ближче – краще
                adj = [(c, abs(v_ - _b0) // 6) for v_ in _vs for g_ in (0, 8)
                       for c in ((x + dx_ + g_, y - dy_ + v_), (x - dx_ - g_ - w, y - dy_ + v_))]
                adj += [((x - w / 2, y - hh - 6), 3), ((x - w / 2, y + 10), 3)]
                adj = [(c, far) for c, far in adj if ox + 8 <= c[0] and c[0] + w <= ox + mw - 8
                       and top + 8 <= c[1] and c[1] + hh <= top + mh - 8]
                _pu = unary_union(patch_px).buffer(-5) if patch_px else None   # сама ділянка (+3 px), без світіння
                def _ov(bb):
                    return 0.0 if _pu is None or _pu.is_empty else _pu.intersection(_box(*bb)).area
                scored = []
                for i_, ((tx_, ty_), far_) in enumerate(adj):
                    # 23.12: рамка – по самих літерах (не з запасом на рядок), щоб близькі назви розводились на кілька px
                    bb = (tx_ - 4, ty_ + _gb[1] - 3, tx_ + w + 4, ty_ + (hh if (is_must and date_marks) else _gb[3] + 3))
                    if _hits_lbl(bb):
                        continue
                    _o = _ov(bb)
                    # спершу – не закрити чужу точку, далі – не заходити на ділянку змін, далі – менше заходить
                    # 23.12 (Юля, 5.12 Бурлацьке, Комишуваха): назва не відходить далеко від точки заради того, щоб
                    # не зачепити ділянку краєм: близька позиція з малим заходом (≤400 px²) краща за далеку
                    # 23.12 (Юля, 22.12 «Невське» зливається з «Новолюбівкою»): ближче 8 px до чужої назви – гірше
                    tight_ = _hits_lbl(bb, 8)
                    scored.append((_hits_dot(bb, nm), _o > 400, tight_, far_, _o > 80, round(_o / 100), i_, (tx_, ty_)))   # дотик краєм (<80 px²) – не рахуємо
                scored.sort()
                if scored and (not scored[0][0] or is_must):
                    pos = scored[0][-1]
                if pos is None and not is_must:
                    continue
            if pos is None and is_small and nm in near_keep:   # 22.12 (Юля, 11.12 «Світле»): замінене село – над точкою, не на ділянці
                cand_k = [(x - w / 2, y - 38)] + [c for c in cand if c != (x - w / 2, y - 38)]
                pos = next(((tx_, ty_) for tx_, ty_ in cand_k
                            if ox + 8 <= tx_ and tx_ + w <= ox + mw - 8 and top + 8 <= ty_
                            and not hit((tx_ - 4, ty_ - 2, tx_ + w + 4, ty_ + hh))), None)
            if pos is not None:
                pass
            elif is_small:   # дрібна назва – поверх своєї ділянки можна, але не на інших назвах; не влазить – пропускаємо
                pos = next(((tx_, ty_) for tx_, ty_ in cand
                            if not any(not (tx_ + w + 4 < b[0] or tx_ - 4 > b[2] or ty_ + hh < b[1] or ty_ - 2 > b[3])
                                       for b in boxes)), None)
            else:
                pos = None
                if False and WAVE5 and is_must:   # 22.12 (Юля, 5.12 «Комар») – замінено правилом «впритул» вище: головна назва – праворуч від своєї точки, навіть
                    # поверх ділянки, якщо ділянка велика (підпис закриває <20% її); дрібні ділянки не закриваємо
                    bb_r = (x + 12 - 4, y - 18 - 2, x + 12 + w + 4, y - 18 + hh)
                    if bb_r[2] <= ox + mw - 8 and bb_r[1] >= top + 8 and bb_r[3] <= top + mh - 8 \
                            and not any(not (bb_r[2] < b[0] or bb_r[0] > b[2] or bb_r[3] < b[1] or bb_r[1] > b[3])
                                        for b in boxes):
                        _pu = unary_union(patch_px) if patch_px else None
                        if _pu is None or _pu.is_empty or _pu.intersection(_box(*bb_r)).area < 0.2 * _pu.area:
                            pos = (x + 12, y - 18)
                if pos is None:
                    pos = next(((tx_, ty_) for tx_, ty_ in cand if not hit((tx_ - 4, ty_ - 2, tx_ + w + 4, ty_ + hh))), None)
            if pos is None and is_must:   # назву з тексту краще покласти поверх ділянки, ніж загубити
                pos = next(((tx_, ty_) for tx_, ty_ in cand
                            if not any(not (tx_ + w + 4 < b[0] or tx_ - 4 > b[2] or ty_ + hh < b[1] or ty_ - 2 > b[3])
                                       for b in boxes)), None)
            if pos is None:
                continue
            tx, ty = pos
            if WAVE5:
                _gb2 = f.getbbox(nm)
                boxes.append((tx - 4, ty + _gb2[1] - 3, tx + w + 4, ty + (hh if (is_must and date_marks) else _gb2[3] + 3)))
            else:
                boxes.append((tx - 4, ty - 2, tx + w + 4, ty + hh))
            used.add(nm)
            if WAVE5:
                dot_px.setdefault(nm, (x, y))
            r = 6 if is_must else 4
            col_ = WHITE if (is_must or is_small) else MUTED
            d.ellipse([x - r, y - r, x + r, y + r], fill=col_, outline=(0, 0, 0) if is_small else None)
            if is_small:   # на блакитному чи червоному – темний ореол навколо літер, щоб читалося
                for ddx, ddy in ((-2, 0), (2, 0), (0, -2), (0, 2), (2, 2)):
                    d.text((tx + ddx, ty + ddy), nm, font=f, fill=(10, 14, 30))
            else:
                d.text((tx + 2, ty + 2), nm, font=f, fill=(0, 0, 0))
            d.text((tx, ty), nm, font=f, fill=col_)
            if is_must:
                label_at[nm] = (tx, ty, x, y)
    LAST_LABELS = set(used)
    # 24.11.2026 (Юля): дата кроку – дрібно під назвою громади біля ділянки; з'являється й блимає разом із нею,
    # потім лишається (на фінальному кадрі – дати всіх кроків)
    if date_marks and show_new and label_at:
        dates_at: dict = {}
        for s_, u_, lab in date_marks:
            if upto is not None and (u_ > upto or (hide_step and (s_, u_) == (since, upto))):
                continue
            gs = [g for o, f_ in steps[s_:u_] for g in o + f_]
            if not gs:
                continue
            u_g = unary_union(gs)
            for part in getattr(u_g, "geoms", [u_g]):   # кожна ділянка кроку – до найближчої назви
                cpt = part.centroid
                cx_p, cy_p = px(cpt.x, cpt.y)
                nm_, dist = min(((n_, math.hypot(v[2] - cx_p, v[3] - cy_p)) for n_, v in label_at.items()),
                                key=lambda q: q[1])
                if dist <= 170 and lab not in dates_at.get(nm_, []):
                    dates_at.setdefault(nm_, []).append(lab)
        fd = _font("500", 26)
        for nm_, labs in dates_at.items():
            tx, ty = label_at[nm_][:2]
            t_ = ", ".join(dict.fromkeys(labs))
            d.text((tx + 2, ty + 42), t_, font=fd, fill=(0, 0, 0))
            d.text((tx, ty + 40), t_, font=fd, fill=(235, 238, 245))
    for m_ in must:
        if m_ not in used:
            LAST_FLAGS.append(f"назву «{m_}» з тексту не підписано на мапі")
    if any(pp.intersects(_box(*boxes[0])) for pp in patch_px):
        LAST_FLAGS.append("ділянка змін під знаком АКМЦ")

    # підписи областей у кадрі. 24.11.2026 (Юля): сусіди тепер у тих самих кольорах, тож без підпису межа
    # незрозуміла – підписуємо кожну область, якої видно хоч 1,5% мапи; якщо місця мало – дрібнішим шрифтом.
    # 24.11.2026 (Юля): і саму Донецьку (Луганську) – раніше її пропускали, і на мапі не було видно, де вона
    try:
        view_area = view.area
        for pc, g_ in obl_shapes:
            inside = g_.intersection(view)
            if inside.is_empty or inside.area < 0.015 * view_area:
                continue
            words = OBL_NAMES.get(pc, "").split(" ")
            if not words[0]:
                continue
            ip = _Poly([px(x_, y_) for x_, y_ in inside.exterior.coords]) if inside.geom_type == "Polygon" else \
                _Poly([px(x_, y_) for x_, y_ in max(inside.geoms, key=lambda q: q.area).exterior.coords])
            placed = False
            # 26.11.2026 (Юля): свою область – одним рядком («ДОНЕЦЬКА ОБЛАСТЬ»), місця вистачає;
            # у два рядки – лише сусіди (від них у кадрі зазвичай невеликі шматки) і запасний варіант
            if pc == {"donetsk": "UA14", "luhansk": "UA44"}.get(oblast_key):
                tries = [(fs_, [" ".join(words)]) for fs_ in (22, 19)] + [(fs_, words) for fs_ in (22, 19, 16)]
            else:
                tries = [(fs_, words) for fs_ in (22, 19, 16)]
            for fs, words in tries:
                fo = _font(OBL_W, fs)
                lw = max(d.textlength(w_, font=fo) for w_ in words)
                lh = (fs + 6) * len(words)
                ipb = ip.buffer(-8)
                if ipb.is_empty:
                    break
                c0 = ipb.representative_point()
                if pc == {"donetsk": "UA14", "luhansk": "UA44"}.get(oblast_key):
                    # своя область: підпис – у найбільшу «порожню» окуповану частину, подалі від назв міст
                    try:
                        io_ = inside.intersection(occ)
                        io_ = max(getattr(io_, "geoms", [io_]), key=lambda q: q.area)
                        if io_.area > 0.1 * inside.area:
                            c0 = _Poly([px(x_, y_) for x_, y_ in io_.exterior.coords]).buffer(-8).representative_point()
                    except Exception:  # noqa: BLE001
                        pass
                cands = sorted(((x_, y_) for x_ in range(int(ox + 8), int(ox + mw - lw - 8), 15)
                                for y_ in range(int(top + 8), int(top + mh - lh - 8), 15)),
                               key=lambda q: (q[0] + lw / 2 - c0.x) ** 2 + (q[1] + lh / 2 - c0.y) ** 2)
                # 26.11.2026 (Юля): «ДОНЕЦЬКА ОБЛАСТЬ» стала впритул під «Рай-Олександрівка» і читалася як її
                # адреса. Своя область – спершу з відступом ≥45 px від інших підписів, лише якщо ніде – впритул.
                own = pc == {"donetsk": "UA14", "luhansk": "UA44"}.get(oblast_key)
                if own:
                    # 26.11.2026 (Юля): область велика – ставити в найвільніше місце, а не біля назв.
                    # Сортуємо кандидатів за відстанню до найближчого іншого підпису / ділянки (більша – краще).
                    def _clear(q):
                        bx = (q[0], q[1], q[0] + lw, q[1] + lh)
                        ds = [max(b[0] - bx[2], bx[0] - b[2], b[1] - bx[3], bx[1] - b[3], 0) for b in boxes]
                        return min(ds) if ds else 9999
                    # 26.11.2026 (Юля): підпис може йти наскрізь – через синю й червону частини, щоб було видно,
                    # що обидві – Донецька область. Перевага кандидатам, що перетинають лінію фронту.
                    try:
                        _io = inside.intersection(occ)
                        occ_px = _Poly([px(x_, y_) for x_, y_ in
                                        max(getattr(_io, "geoms", [_io]), key=lambda q: q.area).exterior.coords])
                    except Exception:  # noqa: BLE001
                        occ_px = None
                    # 29.11.2026 (Юля): «наскрізь» означає синя + червона частини. Раніше рахували лише частку
                    # окупованого, тож підпис на сірій зоні й окупованому вважався «наскрізь», а в синю не заходив.
                    try:
                        _bl = inside.difference(occ)
                        if unk is not None:
                            _bl = _bl.difference(unk)
                        blue_px = _Poly([px(x_, y_) for x_, y_ in
                                         max(getattr(_bl, "geoms", [_bl]), key=lambda q: q.area).exterior.coords])
                    except Exception:  # noqa: BLE001
                        blue_px = None

                    def _both(q):
                        if occ_px is None or blue_px is None:
                            return 0
                        bx = _box(q[0], q[1], q[0] + lw, q[1] + lh)
                        f_occ = bx.intersection(occ_px).area / bx.area
                        f_blue = bx.intersection(blue_px).area / bx.area
                        return 1 if f_occ >= 0.15 and f_blue >= 0.15 else 0
                    # 27.11.2026: усі кандидати, не лише 4000 найближчих до центру окупованої частини – у високому
                    # кадрі відео (1920) місця «наскрізь через фронт» лежали далі й не потрапляли до вибору
                    cands = sorted(cands, key=lambda q: (-_both(q) if _clear(q) >= 25 else 0,
                                                                -min(_clear(q), 220)))
                # 27.11.2026: спершу – місця наскрізь через фронт із відступом ≥25 px (раніше відступ 45 px
                # відкидав їх, і підпис ішов повністю в окуповану частину); далі – як було
                passes = ([("both", 25), (None, 45), (None, 4)] if own else [(None, 4)])
                for need, gap in passes:
                    for x_, y_ in cands:
                        if need == "both" and not _both((x_, y_)):
                            continue
                        bb = (x_ - 4, y_ - 4, x_ + lw + 4, y_ + lh + 4)
                        bbg = (x_ - gap, y_ - gap, x_ + lw + gap, y_ + lh + gap)
                        if ipb.contains(_box(*bb)) and not hit(bbg):
                            for i_, w_ in enumerate(words):
                                d.text((x_, y_ + (fs + 6) * i_), w_, font=fo, fill=OBL_LABEL)
                            boxes.append(bb)
                            placed = True
                            break
                    if placed:
                        break
                if placed:
                    break
    except Exception:  # noqa: BLE001
        pass

    km_px = sc / 111.0

    lines, tsz = t_lines, t_size
    if intro and vhead and not vertical:   # хвиля 2 (Юля 5.12): заголовок, як у відео, – білим жирним
        # Юля 5.12: заголовок – підпис «що це», трохи менший; цифра й назви – однакові й головні
        if WAVE4:
            for li_, il_ in enumerate(i_lines):
                isz = i_size
                while isz > 34 and d.textlength(il_, font=_font("800", isz)) > mw:
                    isz -= 2
                d.text((ox, _hb["intro"][li_]), il_, font=_font("800", isz), fill=WHITE, anchor="ls")
            if date_line:
                d.text((ox, _hb["date"]), date_line, font=_font("500", DATE_SIZE), fill=WHITE, anchor="ls")
        else:
            isz = 38
            while isz > 30 and d.textlength(intro, font=_font("800", isz)) > mw:   # довгий заголовок – дрібніше
                isz -= 2
            d.text((ox, 34 + (38 - isz)), intro, font=_font("800", isz), fill=WHITE)
            if date_line:   # період – окремим рядком над цифрою, нежирним
                d.text((ox, 34 + 56 + 2), date_line, font=_font("500", 34), fill=WHITE)
    if vertical and date_line:   # хвиля 2 (6.12): період під рядком «Донеччина на мапі DeepState», який домальовує відео
        if WAVE4 and vhead and intro:
            d.text((ox, _hb["date"]), date_line, font=_font("500", DATE_SIZE), fill=WHITE, anchor="ls")
        else:
            d.text((ox, V_INTRO_Y + 58), date_line, font=_font("500", 34), fill=WHITE)   # як на картці: 58 px під заголовком
    ty0 = top - 200 if vertical else 60   # vertical: 300 – нижче верхніх ~285 px, що їх стрічка ховає
    if vertical and len(lines) > 2:
        ty0 -= 62 * (len(lines) - 2)
    # Заголовок, підзаголовок, легенда й підпис – рівно по лівому й правому краю мапи (рішення 11.11)
    for li, ln in enumerate(lines):
        yy = (v_names_y + li * (tsz + 10)) if vh else ty0 + 58 - tsz + li * (tsz + 10)
        xx = ox
        two_way = bool(blue_label) or bool(red_label)   # обидва напрямки: кольорові лише назви, решта – біла
        if WAVE6 and two_way and li == 0 and ln.startswith("Поблизу: "):
            # 1.01.2027 (Юля): колір має сенс, лише коли в рядку видно обидва напрямки; вліз один – усе біле
            _vis = [x.split(" та ще ")[0] for x in ln[len("Поблизу: "):].split(" · ")]
            if not (set(_vis) & set(blue_label or []) and set(_vis) & set(red_label or [])):
                two_way, blue_label, red_label = False, [], []
        name_col = head_color or (V_NAMES_COLOR if vh else NEW)
        if li == 0 and ln.startswith("Поблизу: "):   # «Поблизу:» – нежирним, назви – жирним
            d.text((xx, yy), "Поблизу: ", font=_font("500", tsz),
                   fill=WHITE if two_way else (MUTED if name_col == WHITE else name_col))
            xx += d.textlength("Поблизу: ", font=_font("500", tsz))
            ln = ln[len("Поблизу: "):]
        blue_set, red_set = set(blue_label or []), set(red_label or [])
        for ni, nm_ in enumerate(ln.split(" · ")):   # назви біля деокупованих ділянок – блакитним
            if ni:
                d.text((xx, yy), " · ", font=_font("800", tsz), fill=WHITE if two_way else (MUTED if name_col == WHITE else name_col))
                xx += d.textlength(" · ", font=_font("800", tsz))
            tail = ""
            if " та ще " in nm_:   # хвиля 2: «… та ще N на мапі» – звичайним шрифтом, приглушено
                nm_, tail = nm_.split(" та ще ", 1)
                tail = " та ще " + tail
            d.text((xx, yy), nm_, font=_font("800", tsz), fill=DEOCC if nm_ in blue_set else TITLE_RED if nm_ in red_set else name_col)
            xx += d.textlength(nm_, font=_font("800", tsz))
            if tail:
                d.text((xx, yy), tail, font=_font("500", tsz), fill=MUTED)
                xx += d.textlength(tail, font=_font("500", tsz))
    if len(lines) > 1:
        ty0 += (62 if vertical else 50) * (len(lines) - 1)   # підзаголовок – нижче, над мапою
    hw = size - 80 if vh else mw   # у відео шапка – на всю ширину (кнопки нижче)
    subtitle_full = subtitle
    ssz = 40
    while ssz > 30 and d.textlength(subtitle, font=_font("500", ssz)) > hw:
        ssz -= 2
    if d.textlength(subtitle, font=_font("500", ssz)) > hw:   # не влазить – коротший варіант
        import re as _re
        # прибираємо «за добу», але дату лишаємо (з 14.11.2026 підзаголовок закінчується датою)
        subtitle = _re.sub(r" за (добу|тиждень|місяць)(?=(,? [\d.–]+)?$)", "", subtitle).replace(" – ", " ")
        while ssz > 26 and d.textlength(subtitle, font=_font("500", ssz)) > hw:
            ssz -= 2
    if not vh and d.textlength(subtitle, font=_font("500", ssz)) > hw and subtitle.startswith("позначено "):
        # 1.12.2026: місячний з окупацією й деокупацією («… за листопад 2026») вилазив за край –
        # прибираємо «позначено» на початку, місяць лишаємо
        subtitle = subtitle[len("позначено "):]
        ssz = 30
        while ssz > 26 and d.textlength(subtitle, font=_font("500", ssz)) > hw:
            ssz -= 2
    if vh and obl_rows:
        # міні-хвиля 4.01 (Юля 28.12): ділянка на межі – «Донеччина: 50,13 км² позначено деокупованими» /
        # «Луганщина: 16,80 км² позначено деокупованими»; назва області звичайним шрифтом, цифра й слово – жирні
        rows_ = [[(f"{lab}: ", "r", WHITE), (num, "n", WHITE), (" позначено ", "r", WHITE), (wd, "b", WHITE)]
                 for lab, num, wd in obl_rows[:3]]
        nb, rs = vnum, 38
        _fw = lambda k_, nb_, rs_: _font("800", nb_) if k_ == "n" else _font("800" if k_ == "b" else "500", rs_)
        while nb > 40 and max(sum(d.textlength(t_, font=_fw(k_, nb, rs)) for t_, k_, _ in r_) for r_ in rows_) > hw:
            nb, rs = nb - 4, max(28, rs - 2)
        _b0, _st = v_sub_y + vnum, (num_step if (WAVE4 and intro and vhead) else (vnum + 10))
        if WAVE6 and WAVE4 and intro and vhead and title and "names" in _hb and len(rows_) > 1:
            # 1.01.2027 (Юля): рядки зменшеним шрифтом стояли з кроком для повного – між ними було ширше,
            # ніж до «Поблизу». Тепер однакові проміжки від періоду до «Поблизу».
            _n, _hr = len(rows_), _cap(nb) + _desc(rs)
            _top = (_hb["date"] + _desc(DATE_SIZE)) if "date" in _hb else (v_sub_y + vnum - _cap(vnum) - HEAD_GAP)
            _g = (_hb["names"] - _cap(t_size) - _top - _n * _hr) / (_n + 1)
            _b0, _st = _top + _g + _cap(nb), _hr + _g
        for ri, r_ in enumerate(rows_):
            yb, xx = _b0 + ri * _st, ox
            for t_, k_, col_ in r_:
                d.text((xx, yb), t_, font=_fw(k_, nb, rs), fill=col_, anchor="ls")
                xx += d.textlength(t_, font=_fw(k_, nb, rs))
    elif vh and _tr:
        # 27.11.2026 (Юля): «каша» з двох цифр в одному рядку – тепер два однакові рядки, вирівняні ліворуч:
        # «35,95 км² позначено окупованими за тиждень 16–23.11» / «1,66 км² – деокупованими»; цифри білі
        import re as _re3
        nums = _re3.findall(r"\d[\d,.]* км²", subtitle_full)
        word = _re3.sub(r"^.*?км²", "", subtitle_full.split(", деокупованими")[1]).strip()
        # 27.11.2026 (Юля): слово «окупованими» / «деокупованими» – жирним, цифри білі
        # 27.11.2026 (Юля, увечері): обидва слова білі жирні (кольори – лише в назвах, на мапі й у легенді);
        # період – в обох рядках
        rows_ = [[(nums[0], "n", WHITE), (" позначено ", "r", WHITE), ("окупованими", "b", WHITE),
                  (f" {word}".rstrip(), "r", WHITE)],
                 [(nums[1], "n", WHITE), (" позначено ", "r", WHITE), ("деокупованими", "b", WHITE),
                  (f" {word}".rstrip(), "r", WHITE)]]
        if WAVE3:   # 9.12 (п. 4): спершу деокупація
            rows_.reverse()
        nb, rs = vnum, 38
        _fw = lambda k_, nb_, rs_: _font("800", nb_) if k_ == "n" else _font("800" if k_ == "b" else "500", rs_)
        while nb > 40 and max(sum(d.textlength(t_, font=_fw(k_, nb, rs)) for t_, k_, _ in r_) for r_ in rows_) > hw:
            nb, rs = nb - 4, max(28, rs - 2)
        for ri, r_ in enumerate(rows_):
            yb, xx = v_sub_y + vnum + ri * (num_step if (WAVE4 and intro and vhead) else (vnum + 10)), ox
            for t_, k_, col_ in r_:
                d.text((xx, yb), t_, font=_fw(k_, nb, rs), fill=col_, anchor="ls")
                xx += d.textlength(t_, font=_fw(k_, nb, rs))
    elif vh:   # цифри – великі й жирні, решта – звичайним шрифтом, по одній базовій лінії
        import re as _re2
        # 27.11.2026 (Юля): «окупованими» / «деокупованими» – жирним (білим), щоб дрібний рядок читався
        toks = [t for t in _re2.split(r"(\d[\d,.]* км²|(?:де)?окупованими|^Без змін$)", subtitle) if t]
        nb, rs = vnum, 38
        if WAVE4 and subtitle == "Без змін":   # Юля 16.12: «Без змін» – розміром як заголовок (41)
            nb = INTRO_SIZE
        _ft = lambda t, nb_, rs_: (_font("800", nb_) if (t[0].isdigit() or t == "Без змін") else
                                   _font("800", rs_) if t.endswith("окупованими") else _font("500", rs_))
        while nb > 40 and sum(d.textlength(t, font=_ft(t, nb, rs)) for t in toks) > hw:
            nb, rs = nb - 4, max(28, rs - 2)
        xx = ox
        for t in toks:
            f_ = _ft(t, nb, rs)
            d.text((xx, v_sub_y + vnum), t, font=f_, fill=WHITE, anchor="ls")
            xx += d.textlength(t, font=f_)
    else:
        d.text((ox, ty0 + 85), subtitle, font=_font("500", ssz), fill=WHITE)
    if caption:   # для кадрів відео: коли це сталося («3–5 листопада · позначено окупованими»)
        cf = _font("800", 34)
        cw = d.textlength(caption, font=cf)
        cx0, cy0 = ox + mw - cw - 60, top + 20   # праворуч угорі (ліворуч – знак АКМЦ)
        d.rounded_rectangle([cx0, cy0, cx0 + cw + 40, cy0 + 60], radius=14, fill=(8, 12, 26))
        d.text((cx0 + 20, cy0 + 10), caption, font=cf, fill=WHITE)
    # легенда – коротша й в один рядок (24.11.2026); якщо не влазить навіть дрібно – переносимо
    if WAVE2:
        legend = legend2
    elif not steps:   # день без змін – без «нових ділянок» у легенді
        legend = [(OCC, "окуповано")]
    elif new_occ is not None and final_free is not None:
        legend = [(NEW_OCC, "позначені окупованими"), (DEOCC, "позначені деокупованими"), (OCC, "окуповано раніше")]
    elif final_free is not None and new_occ is None:
        legend = [(DEOCC, "нові деокуповані"), (OCC, "окуповано")]
    else:
        legend = [(NEW_OCC, "нові ділянки"), (OCC, "окуповано раніше")]
        if flip is not None:
            legend.insert(1, (DEOCC, "деокуповані"))
    legend += [(GREY, "сіра зона"), (LAND, "підконтрольна Україні")]
    if WAVE2 and not vertical:   # Юля 6.12: однаковий розмір на всіх картках; не влазить – другий рядок, не дрібніше
        lf = _font("500", LEG_SIZE)
        ly = top + mh + 22
        for row in leg_rows:
            lx = ox
            for col, label in row:
                d.rectangle([lx, ly + 4, lx + 24, ly + 28], fill=col)
                d.text((lx + 34, ly + 1), label, font=lf, fill=MUTED)
                lx += 36 + d.textlength(label, font=lf) + 30
            ly += LEG_ROW
        ly -= LEG_ROW
        legend = []   # уже намальовано
    lf_size = 32 if vertical else 26   # 24.11.2026: у відео легенда більша – місце внизу є
    if WAVE2 and vertical:   # хвиля 2 (6.12): у відео легенда не дрібніша за 28 px – що не влазить, переноситься
        lf_size = 28
    width_of = lambda fs: sum(36 + d.textlength(lbl, font=_font("500", fs)) + 30 for _, lbl in legend) - 30  # noqa: E731
    if legend:
        while lf_size > 19 and width_of(lf_size) > mw and not (WAVE2 and vertical):
            lf_size -= 1
        lf = _font("500", lf_size)
        lx, ly = ox, top + mh + 22
    for col, label in legend:
        if lx + 36 + d.textlength(label, font=lf) > ox + mw:   # не вміщається – новий рядок
            lx, ly = ox, ly + 36
        # 26.11.2026 (Юля): квадратик підконтрольної здавався темнішим за мапу – через світлу обвідку.
        # Колір той самий (LAND), обвідку прибрано: синій тепер достатньо відрізняється від тла.
        d.rectangle([lx, ly + 4, lx + 24, ly + 28], fill=col)
        d.text((lx + 34, ly + 1), label, font=lf, fill=MUTED)
        lx += 36 + d.textlength(label, font=lf) + 30
    # тонка рамка навколо мапи (24.11.2026)
    d.rectangle([ox - 1, top - 1, ox + mw, top + mh], outline=FRAME, width=2)
    # знак АКМЦ – зліва вгорі на кожній мапі, в одному місці (рішення Юлі 21.11.2026)
    try:
        lg = Image.open(LOGO).convert("RGBA")
        lg = lg.resize((LOGO_W, round(lg.height * LOGO_W / lg.width)), Image.LANCZOS)
        img = img.convert("RGBA")
        img.alpha_composite(lg, (ox + 18, top + 18))
        img = img.convert("RGB")
        d = ImageDraw.Draw(img)
    except Exception:  # noqa: BLE001
        pass
    # масштаб – у рядку легенди, довжина відрізка підбирається, щоб його було видно
    km = next((k for k in (5, 10, 20, 50, 100) if k * km_px >= 70), 100)
    bar = k_px = km * km_px
    t1 = "масштаб"
    w1 = d.textlength(t1, font=lf)
    t2 = f"{km} км"
    w2 = d.textlength(t2, font=lf)
    total = w1 + 14 + bar + 14 + w2
    sx = ox + mw - total
    sy2 = min(ly + 46, H - 40)
    if WAVE4 and intro and vhead and not vertical:   # підпис джерела й масштаб – завжди на тому самому місці внизу
        sy2 = max(sy2, H - 57)
    foot = "За даними DeepStateMap · АКМЦ"
    ff = _font("500", 26)
    fw = d.textlength(foot, font=ff)
    if ox + fw + 24 > sx:   # не вміщається в один рядок з підписом джерела – без слова «масштаб» (12.11.2026)
        t1, w1 = "", -14
        total = bar + 14 + w2
        sx = ox + mw - total
    fy = sy2
    if ox + fw + 24 > sx:   # і так тісно – дрібніший шрифт підпису джерела
        ff = _font("500", 22)
        fw = d.textlength(foot, font=ff)
        fy = sy2 + 3
    d.text((sx, sy2), t1, font=lf, fill=MUTED)
    bx0, bx1, by = sx + w1 + 14, sx + w1 + 14 + bar, sy2 + 17
    d.line([bx0, by, bx1, by], fill=MUTED, width=4)
    d.line([bx0, by - 9, bx0, by + 9], fill=MUTED, width=3)
    d.line([bx1, by - 9, bx1, by + 9], fill=MUTED, width=3)
    d.text((bx1 + 14, sy2), t2, font=lf, fill=MUTED)
    d.text((ox, fy), foot, font=ff, fill=MUTED)
    if WAVE4:
        LAST_FLAGS.extend(frame_check(img, top))
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=92)
    return out


def frame_check(img, top: int, margin: int = 36) -> list[str]:
    """16.12.2026 (хвиля 21.12, п. 4): запобіжник рамки – текст шапки не виходить за поля картки.
    Перевіряємо пікселі: у смузі правого й лівого поля шапки (над мапою) не має бути світлого тексту.
    Без AI: просто яскравість пікселів. Знайдено – прапорець → бот шле попередження в «Помилки»."""
    W_, _ = img.size
    g = img.convert("L")
    flags = []
    for name, box in (("праве поле", (W_ - margin + 6, 0, W_, max(1, top - 6))),
                      ("ліве поле", (0, 0, margin - 16, max(1, top - 6)))):
        if box[2] > box[0] and g.crop(box).getextrema()[1] > 170:
            flags.append(f"текст шапки виходить за рамку ({name})")
    return flags


if __name__ == "__main__":
    import sys
    p = render([DATA / "changes" / f"{sys.argv[1]}.geojson"], Path(sys.argv[2]),
               "Біля Василівки та Світлого", "+4,24 км² позначено окупованими за добу")
    print(p)
