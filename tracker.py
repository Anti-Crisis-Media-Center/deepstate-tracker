"""
DeepState: зміни за добу – Донецька і Луганська області.

Що робить скрипт (раз на добу, через GitHub Actions):
1. Завантажує актуальну мапу DeepState.
2. Вирізає окуповані території (включно з ОРДЛО) в межах Донецької та Луганської областей.
3. Порівнює з попереднім збереженим знімком: що додалося (окуповані) і що зникло (деокуповані).
4. Знаходить найближчі населені пункти до кожної зміни.
5. Складає текст за шаблоном (без ШІ) і надсилає пост із картинкою в Telegram.
6. Зберігає новий знімок і рядок в історію (data/history.csv).

Налаштування – у блоці CONFIG нижче та в секретах репозиторію.
"""

from __future__ import annotations

import csv
import html
import re
import json
import math
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

import ig_api
import alt_text
import threads_api
from pyproj import Geod, Transformer
import numpy as np
from shapely import force_2d, make_valid, set_precision
from shapely import transform as shp_transform
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.geometry import Point
from shapely.ops import unary_union

# ============================ CONFIG ============================

KYIV = ZoneInfo("Europe/Kyiv")

# О котрій годині за Києвом публікувати (скрипт не публікує раніше цієї години
# і не публікує двічі за день).
PUBLISH_HOUR = int(os.getenv("PUBLISH_HOUR", "8"))  # щоденний пост о 8:00 за Києвом
# GitHub стартує заплановані запуски із запізненням, тому запускаємося завчасно
# і чекаємо до PUBLISH_HOUR:00. Якщо старт раніше, ніж за стільки хвилин, – виходимо.
SUMMARY_DELAY_MINUTES = {"week": 10, "month": 20}  # тижневий о 8:10, місячний о 8:20
SHOW_DISTRICT = True  # «Миколаївка (Краматорський р-н)»
MAX_WAIT_MINUTES = int(os.getenv("MAX_WAIT_MINUTES", "100"))
SCHEDULE_LATEST_HOUR = int(os.getenv("SCHEDULE_LATEST_HOUR", "10"))   # 13.12: розклад GitHub публікує лише до 10:00

DEEPSTATE_URL = "https://deepstatemap.live/api/history/last"

OCHA_OBLASTS_URL = (
    "https://gis.unocha.org/server/rest/services/Hosted/cod_ab_ukr_v05/"
    "FeatureServer/4/query"
)
SETTLEMENTS_URL = (
    "https://services3.arcgis.com/7J7WB6yJX0pYke9q/ArcGIS/rest/services/"
    "Admin4point/FeatureServer/0/query"
)

OBLASTS = {
    "donetsk": {"pcode": "UA14", "name_ua": "Донецька", "title": "Донецька область", "short": "Донеччина"},
    "luhansk": {"pcode": "UA44", "name_ua": "Луганська", "title": "Луганська область", "short": "Луганщина"},
}

# Які шари DeepState вважаємо окупованими
OCCUPIED_MARKERS = ("geoJSON.status.occupied", "geoJSON.territories.ordlo")
# Сіра зона – «територія, що потребує уточнення»
UNKNOWN_MARKERS = ("geoJSON.status.unknown",)

# Текстові повідомлення DeepState («Оновлення мапи»)
# Сіра зона в тексті зведень вимкнена: читачам незрозуміла, перевантажує. Дані далі пишуться в history.csv.
SHOW_GREY_IN_TEXT = os.getenv("SHOW_GREY_IN_TEXT", "0") == "1"
DEEPSTATE_HISTORY_URL = "https://deepstatemap.live/api/history/public"
MAX_MESSAGES_IN_POST = 12

# Ділянки змін, менші за цю площу, ігноруємо (шум від перемальовування меж)
MIN_CHANGE_KM2 = float(os.getenv("MIN_CHANGE_KM2", "0.01"))

# Населені пункти: шукаємо в радіусі, показуємо не більше N на тип зміни
PLACES_RADIUS_KM = 5.0
PLACES_PER_CHANGE = 2      # найближчих на кожну окрему ділянку
PLACES_MAX_IN_TEXT = 6
# Міста Донеччини й Луганщини: якщо місто в радіусі – воно завжди серед названих
# Миколаївку прибрано з міст 12.11.2026: у Краматорському районі їх дві – місто біля Слов'янська
# і село біля Костянтинівки (біля фронту). Розрізнити за назвою неможливо, тож бот помилково писав «місто».
CITIES = {
    "Авдіївка", "Бахмут", "Білицьке", "Білозерське", "Волноваха", "Вугледар", "Гірник", "Добропілля",
    "Докучаєвськ", "Дружківка", "Залізне", "Костянтинівка", "Краматорськ", "Красногорівка", "Курахове",
    "Лиман", "Мар'їнка", "Мирноград", "Новогродівка", "Покровськ", "Родинське", "Святогірськ",
    "Світлодарськ", "Селидове", "Сіверськ", "Слов'янськ", "Соледар", "Торецьк", "Українськ", "Часів Яр",
    "Сєвєродонецьк", "Лисичанськ", "Рубіжне", "Кремінна", "Попасна", "Привілля", "Гірське", "Золоте",
}     # загалом у тексті на тип зміни в області
# Назви, які мають і міста, і села: містом вважаємо лише в цьому районі
CITY_DISTRICT = {"Лиман": "Краматорський", "Залізне": "Бахмутський",
                 "Гірник": "Покровський", "Українськ": "Покровський", "Білицьке": "Покровський",
                 "Родинське": "Покровський", "Білозерське": "Краматорський", "Золоте": "Сєвєродонецький",
                 "Гірське": "Сєвєродонецький", "Привілля": "Сєвєродонецький", "Світлодарськ": "Бахмутський",
                 "Рубіжне": "Сєвєродонецький", "Кремінна": "Сєвєродонецький", "Попасна": "Сєвєродонецький",
                 "Сєвєродонецьк": "Сєвєродонецький", "Лисичанськ": "Сєвєродонецький", "Добропілля": "Покровський",
                 "Костянтинівка": "Краматорський", "Дружківка": "Краматорський"}


def is_city(name: str, district: str | None = None) -> bool:
    """name може бути «Лиман (Краматорський р-н)» – тоді район беремо з дужок."""
    m = re.match(r"\s*(.*?)\s*\((.*?) р-н\)", name)
    if m:
        name, district = m.group(1), m.group(2)
    if name not in CITIES:
        return False
    need = CITY_DISTRICT.get(name)
    return not need or not district or district == need

CITY_GENITIVE = {'Авдіївка': 'Авдіївки', 'Бахмут': 'Бахмута', 'Білицьке': 'Білицького', 'Білозерське': 'Білозерського', 'Волноваха': 'Волновахи', 'Вугледар': 'Вугледара', 'Гірник': 'Гірника', 'Добропілля': 'Добропілля', 'Докучаєвськ': 'Докучаєвська', 'Дружківка': 'Дружківки', 'Залізне': 'Залізного', 'Костянтинівка': 'Костянтинівки', 'Краматорськ': 'Краматорська', 'Красногорівка': 'Красногорівки', 'Курахове': 'Курахового', 'Лиман': 'Лимана', "Мар'їнка": "Мар'їнки", 'Миколаївка': 'Миколаївки', 'Мирноград': 'Мирнограда', 'Новогродівка': 'Новогродівки', 'Покровськ': 'Покровська', 'Родинське': 'Родинського', 'Святогірськ': 'Святогірська', 'Світлодарськ': 'Світлодарська', 'Селидове': 'Селидового', 'Сіверськ': 'Сіверська', "Слов'янськ": "Слов'янська", 'Соледар': 'Соледара', 'Торецьк': 'Торецька', 'Українськ': 'Українська', 'Часів Яр': 'Часового Яру', 'Сєвєродонецьк': 'Сєвєродонецька', 'Лисичанськ': 'Лисичанська', 'Рубіжне': 'Рубіжного', 'Кремінна': 'Кремінної', 'Попасна': 'Попасної', 'Привілля': 'Привілля', 'Гірське': 'Гірського', 'Золоте': 'Золотого'}

# Показувати порівняння з футбольними полями (105×68 м)
SHOW_FOOTBALL_FIELDS = os.getenv("SHOW_FOOTBALL_FIELDS", "0") == "1"

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STATE_DIR = DATA / "state"
REF_DIR = DATA / "reference"
CHANGES_DIR = DATA / "changes"
HISTORY_CSV = DATA / "history.csv"
def _cover(name: str) -> Path:
    """Картинку шукаємо в папці assets/, а якщо там немає – у корені репозиторію."""
    p = ROOT / "assets" / name
    return p if p.exists() else ROOT / name


COVER_IMAGE = _cover("cover.jpg")          # щоденний пост
COVER_WEEK = _cover("cover_week.jpg")      # тижневий підсумок
COVER_MONTH = _cover("cover_month.jpg")    # місячний підсумок

# Тижневий підсумок – у цей день тижня (0 = понеділок), місячний – 1-го числа
WEEKLY_WEEKDAY = 0

# Тестовий запуск: нічого не публікує і нічого не зберігає
DRY_RUN = os.getenv("DRY_RUN") == "1"

MONTHS_UA = ["січень", "лютий", "березень", "квітень", "травень", "червень",
             "липень", "серпень", "вересень", "жовтень", "листопад", "грудень"]

SOURCE_LINE = 'За даними DeepStateMap.'   # без «.live» і без посилання – щоб читачі лишались у нас (рішення Юлі 17.11, увімкнено 22.11)
# Заклик підписатися на сам майданчик (рішення Юлі 15.11.2026; у Telegram не додаємо – там уже підписники, пост довгий): мета – і інформувати, і нарощувати
# аудиторію АКМЦ; підписуємо на АКМЦ, а не «на DeepState». Щоденні дописи – «підпишіться тут»,
# тижневі/місячні – як і раніше, посилання на Telegram (там повний перелік населених пунктів).
# Заклики по майданчиках (погоджено Юлею 22–23.11.2026; див. накопичувач правок, розділ «Заклики»):
# де нас бачать переважно не підписники (Threads, Reels, TikTok, YouTube) – підписатися;
# Facebook – у Telegram (посилання в першому коментарі); Telegram – без заклику.
SUB_CTA = "Підписуйтеся, аби щоранку бачити зміни на мапі Донеччини."   # Threads – усі дописи
SUB_CTA_WEEKLY = "Підписуйтеся, аби щотижня бачити зміни на мапі Донеччини."   # Reels/IG, TikTok, YouTube
SUB_CTA_YT = SUB_CTA_TT = SUB_CTA_IG = SUB_CTA_WEEKLY
FB_WHITE_CTA = "Щоранку о 8:00 – подробиці в нашому Telegram. Посилання в першому коментарі 👇"
FB_YELLOW_CTA = "Більше деталей – щоранку о 8:00 у нашому Telegram. Посилання в першому коментарі 👇"
NAMES_MAX = 8   # ліміт «4 назви» знято 24.11.2026 (текст = мапа: кожна ділянка підписана; за листопад – до 6 назв)

def editor_note(kind: str = "week") -> str:
    """Повна примітка для підсумків тижня/місяця (текст погоджено Юлею 24.11.2026)."""
    return (SOURCE_LINE + "\n\n<blockquote expandable><i>Примітка: ці цифри автоматично рахує наша програма. "
            "Вона порівнює мапу DeepState з попередньою версією і показує, що змінилось у позначеннях. "
            "Це зміни на мапі, а не точна хронологія подій на фронті. "
            "DeepState не є офіційним джерелом інформації.</i></blockquote>")

HEADERS = {"User-Agent": "ACMC-DeepState-tracker/1.0 (+https://acmc.ua)"}

GEOD = Geod(ellps="WGS84")
# UTM 37N – коректні відстані в метрах для Донеччини й Луганщини
TO_UTM = Transformer.from_crs("EPSG:4326", "EPSG:32637", always_xy=True).transform


def to_utm(geom):
    return shp_transform(geom, lambda c: np.column_stack(TO_UTM(c[:, 0], c[:, 1])))

# ============================ HELPERS ============================


def log(msg: str) -> None:
    print(f"[{datetime.now(KYIV):%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def http_get_json(url: str, params: dict | None = None, tries: int = 4) -> dict:
    last_err = None
    for attempt in range(1, tries + 1):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=120)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            last_err = e
            log(f"Спроба {attempt}/{tries} не вдалася для {url}: {e}")
            time.sleep(10 * attempt)
    raise RuntimeError(f"Не вдалося завантажити {url}: {last_err}")


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, obj) -> None:
    if DRY_RUN:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def clean_polygonal(geom):
    """Залишає лише полігони, виправляє невалідну геометрію, прибирає Z."""
    if geom is None or geom.is_empty:
        return None
    geom = force_2d(geom)
    if not geom.is_valid:
        geom = make_valid(geom)
    if isinstance(geom, (Polygon, MultiPolygon)):
        return geom
    polys = [g for g in getattr(geom, "geoms", []) if isinstance(g, (Polygon, MultiPolygon))]
    return unary_union(polys) if polys else None


def normalize(geom):
    """Однакове округлення (~0,1 м) для поточного і збереженого знімка,
    щоб ідентичні мапи давали нульову різницю."""
    if geom is None or geom.is_empty:
        return None
    return clean_polygonal(set_precision(geom, 1e-6))


def area_km2(geom) -> float:
    if geom is None or geom.is_empty:
        return 0.0
    area, _ = GEOD.geometry_area_perimeter(geom)
    return abs(area) / 1_000_000


def drop_slivers(geom):
    """Прибирає дрібні ділянки (шум) і повертає список полігонів."""
    if geom is None or geom.is_empty:
        return []
    parts = list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom]
    parts = [p for p in parts if isinstance(p, Polygon)]
    return [p for p in parts if area_km2(p) >= MIN_CHANGE_KM2]


def fmt_km2(x: float) -> str:
    return f"{x:,.2f}".replace(",", "\u00a0").replace(".", ",")  # 16 625,84


def fmt_date(d: str) -> str:
    """Хвиля 2 (5.12.2026): дата словами з роком – «5 грудня 2026» (було «05.12.2026»)."""
    if not WAVE2:
        return datetime.strptime(d, "%Y-%m-%d").strftime("%d.%m.%Y")
    x = datetime.strptime(d, "%Y-%m-%d")
    return f"{x.day} {MONTHS_GEN[x.month - 1]} {x.year}"


def football_fields(km2: float) -> int:
    fields = km2 / 0.00714
    if fields >= 100:
        return int(round(fields / 100) * 100)
    if fields >= 10:
        return int(round(fields / 10) * 10)
    return int(round(fields))


# ============================ DATA SOURCES ============================


def get_oblasts() -> dict:
    """Межі областей OCHA. Кешуються в data/reference – вони не змінюються."""
    cache = REF_DIR / "oblasts.geojson"
    try:
        if os.getenv("OBLASTS_FILE"):
            gj = load_json(Path(os.environ["OBLASTS_FILE"]))
        elif cache.exists():
            gj = load_json(cache)
        else:
            gj = http_get_json(
                OCHA_OBLASTS_URL,
                {
                    "where": "adm1_pcode IN ('UA14','UA44')",
                    "outFields": "adm1_pcode,adm1_name,area_sqkm",
                    "returnGeometry": "true",
                    "outSR": "4326",
                    "f": "geojson",
                },
            )
            if not gj.get("features"):
                raise RuntimeError(f"OCHA повернула порожню відповідь: {str(gj)[:300]}")
            save_json(cache, gj)
    except Exception as e:
        raise RuntimeError(f"Межі областей: {e}") from e

    result = {}
    for key, cfg in OBLASTS.items():
        feat = next((f for f in gj["features"] if f["properties"].get("adm1_pcode") == cfg["pcode"]), None)
        if not feat:
            raise RuntimeError(f"У межах OCHA не знайдено {cfg['title']}")
        result[key] = clean_polygonal(shape(feat["geometry"]))
    return result


def get_settlements() -> list[dict]:
    """Населені пункти (точки ADM4). Кешуються в data/reference."""
    cache = REF_DIR / "settlements.geojson"
    if os.getenv("SETTLEMENTS_FILE"):
        features = load_json(Path(os.environ["SETTLEMENTS_FILE"]))["features"]
    elif cache.exists():
        features = load_json(cache)["features"]
    else:
        features, offset = [], 0
        while True:  # сервіс віддає дані сторінками – забираємо всі
            page = http_get_json(
                SETTLEMENTS_URL,
                {
                    "where": "ADM1_PCODE IN ('UA14','UA44')",
                    "outFields": "ADM4_UA,ADM4_PCODE,ADM2_UA,ADM1_UA,ADM1_PCODE",
                    "returnGeometry": "true",
                    "outSR": "4326",
                    "resultOffset": offset,
                    "resultRecordCount": 1000,
                    "f": "geojson",
                },
            )
            batch = page.get("features", [])
            features.extend(batch)
            more = page.get("exceededTransferLimit") or page.get("properties", {}).get("exceededTransferLimit")
            if not batch or not more:
                break
            offset += len(batch)
        if not features:
            raise RuntimeError("Не вдалося отримати населені пункти")
        save_json(cache, {"type": "FeatureCollection", "features": features})
        log(f"Збережено довідник населених пунктів: {len(features)}")

    places = []
    for f in features:
        g, p = f.get("geometry"), f.get("properties", {})
        if not g or g.get("type") != "Point" or not p.get("ADM4_UA"):
            continue
        lon, lat = g["coordinates"][:2]
        x, y = TO_UTM(lon, lat)
        places.append({
            "name": p["ADM4_UA"],
            "district": p.get("ADM2_UA"),
            "oblast": p.get("ADM1_UA"),
            "x": x, "y": y,
        })
    return places


def get_deepstate() -> dict:
    if os.getenv("DEEPSTATE_FILE"):
        return load_json(Path(os.environ["DEEPSTATE_FILE"]))
    data = http_get_json(DEEPSTATE_URL)
    if not isinstance(data.get("map", {}).get("features"), list):
        raise RuntimeError("DeepState не повернув map.features")
    return data


# ============================ ANALYSIS ============================


def log_layer_names(deepstate: dict) -> None:
    """У журнал – які шари є на мапі (щоб помітити, якщо DeepState змінить формат)."""
    counts: dict[str, int] = {}
    for f in deepstate["map"]["features"]:
        name = (f.get("properties") or {}).get("name") or ""
        m = re.search(r"geoJSON\.[\w.]+", name)
        key = m.group(0) if m else (name[:40] or "<без назви>")
        counts[key] = counts.get(key, 0) + 1
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:15]
    log("Шари на мапі: " + "; ".join(f"{k} × {v}" for k, v in top))


def layer_by_oblast(deepstate: dict, oblasts: dict, markers: tuple, label: str, required: bool) -> dict:
    layer = []
    for f in deepstate["map"]["features"]:
        name = (f.get("properties") or {}).get("name") or ""
        if not f.get("geometry") or not any(m in name for m in markers):
            continue
        try:
            g = clean_polygonal(shape(f["geometry"]))
        except Exception:  # noqa: BLE001
            continue
        if g is not None:
            layer.append(g)
    if not layer and required:
        raise RuntimeError(f"На мапі DeepState не знайдено шару «{label}» – схоже, змінився формат даних")
    log(f"Шар «{label}»: {len(layer)} полігонів на всій мапі")

    result = {}
    for key, oblast in oblasts.items():
        parts = []
        for g in layer:
            if not g.intersects(oblast):
                continue
            inter = clean_polygonal(g.intersection(oblast))
            if inter is not None:
                parts.append(inter)
        merged = normalize(unary_union(parts)) if parts else None
        result[key] = merged
        log(f"{OBLASTS[key]['title']}: «{label}» {fmt_km2(area_km2(merged))} км² "
            f"({area_km2(merged) / area_km2(oblast) * 100:.2f}% області)")
    return result


def occupied_by_oblast(deepstate: dict, oblasts: dict) -> dict:
    return layer_by_oblast(deepstate, oblasts, OCCUPIED_MARKERS, "окуповано", required=True)


def unknown_by_oblast(deepstate: dict, oblasts: dict) -> dict:
    return layer_by_oblast(deepstate, oblasts, UNKNOWN_MARKERS, "сіра зона", required=False)


def neighbors_by_oblast(deepstate: dict) -> dict:
    """Окупація й сіра зона в сусідніх областях (Харківська, Дніпропетровська, Запорізька) – лише як тло мап,
    щоб сусіди мали ті самі кольори, що й Донеччина (Юля 24.11.2026). Спрощено до ~100 м – для тла досить."""
    try:
        nb = {f["properties"]["adm1_pcode"]: shape(f["geometry"]).buffer(0)
              for f in load_json(REF_DIR / "neighbors.geojson")["features"]}
        out: dict = {}
        for kind, markers in (("occupied", OCCUPIED_MARKERS), ("unknown", UNKNOWN_MARKERS)):
            layer = []
            for f in deepstate["map"]["features"]:
                name = (f.get("properties") or {}).get("name") or ""
                if f.get("geometry") and any(m in name for m in markers):
                    try:
                        g = clean_polygonal(shape(f["geometry"]))
                    except Exception:  # noqa: BLE001
                        g = None
                    if g is not None:
                        layer.append(g)
            out[kind] = {}
            for pc, o in nb.items():
                parts = [g.intersection(o) for g in layer if g.intersects(o)]
                merged = unary_union(parts).simplify(0.001) if parts else None
                out[kind][pc] = geom_to_json(merged) if merged is not None and not merged.is_empty else None
        return out
    except Exception as e:  # noqa: BLE001
        log(f"Сусідні області для тла мап: {e}")
        return {}


# ============================ MESSAGES ============================


_ALT = str.maketrans({"і": "*", "е": "*", "о": "*", "и": "*", "ї": "*", "є": "*", "'": "", "’": "", "ʼ": ""})


def _norm(word: str) -> str:
    return word.lower().translate(_ALT)


def _name_key(name: str) -> str:
    """Основа назви для пошуку у відмінках: Гранів → «гр*н*», Майське → «м*йськ»."""
    n = _norm(name)
    k = max(5, len(n) - 3) if len(n) > 5 else max(3, len(n) - 1)
    return n[:k]


def build_name_index(places: list[dict]) -> dict:
    idx: dict[str, set] = {}
    for pl in places:
        idx.setdefault(_name_key(pl["name"]), set()).add(pl["oblast"])
    return idx


def clean_description(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)   # markdown-посилання → текст
    text = re.sub(r"<[^>]+>", "", text)                       # HTML-теги
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    return " ".join(line.strip() for line in text.splitlines() if line.strip())


def message_oblasts(raw: str, oblasts: dict, name_idx: dict) -> set:
    """До яких наших областей стосується повідомлення: за координатами в посиланнях або за назвами."""
    found = set()
    coords = re.findall(r"(4[4-9]\.\d{3,})[/,\s]+(3[0-9]\.\d{3,}|4[0-1]\.\d{3,})", raw or "")
    if coords:
        for lat, lon in coords:
            pt = Point(float(lon), float(lat))
            for key, poly in oblasts.items():
                if poly.contains(pt):
                    found.add(key)
        return found
    text = clean_description(raw)
    low = text.lower()
    if "донеччин" in low or "донецьк" in low:
        found.add("donetsk")
    if "луганщин" in low or "луганськ" in low:
        found.add("luhansk")
    name_to_key = {cfg["name_ua"]: k for k, cfg in OBLASTS.items()}
    # слова з великої літери, разом із дефісами й складеними назвами (Нового Донбасу, Рай-Олександрівці)
    for m in re.finditer(r"[А-ЯҐЄІЇ][а-яґєіїʼ’'\-]+(?:\s+[А-ЯҐЄІЇ][а-яґєіїʼ’'\-]+)?", text):
        for cand in {m.group(0), m.group(0).split()[-1]}:
            key = _name_key(cand)
            for k, obl in ((k, o) for k, o in name_idx.items() if len(k) >= 4 and _norm(cand).startswith(k)):
                for o in obl:
                    if o in name_to_key:
                        found.add(name_to_key[o])
    return found


def get_messages(since_id: int | None, until_id: int | None, oblasts: dict, places: list) -> list[dict]:
    """Повідомлення DeepState між двома версіями мапи, що стосуються Донеччини/Луганщини."""
    if not since_id or not until_id or until_id <= since_id:
        return []
    try:
        if os.getenv("HISTORY_FILE"):
            items = load_json(Path(os.environ["HISTORY_FILE"]))
        else:
            items = http_get_json(DEEPSTATE_HISTORY_URL)
    except Exception as e:  # noqa: BLE001
        log(f"Не вдалося отримати повідомлення DeepState (пост вийде без них): {e}")
        return []
    if not isinstance(items, list):
        log("Повідомлення DeepState: неочікуваний формат, пропускаю.")
        return []
    name_idx = build_name_index(places)
    out = []
    for it in items:
        try:
            mid = int(it.get("id"))
        except (TypeError, ValueError):
            continue
        if not (since_id < mid <= until_id):
            continue
        if it.get("status") is False:
            log(f"Повідомлення {datetime.fromtimestamp(mid, KYIV):%d.%m %H:%M} приховане (status=false): "
                f"{clean_description(it.get('description') or '')[:120]}")
            continue
        raw = it.get("description") or ""
        text = clean_description(raw)
        if not text:
            continue
        obl = message_oblasts(raw, oblasts, name_idx)
        log(f"Повідомлення {datetime.fromtimestamp(mid, KYIV):%d.%m %H:%M}: {text[:120]} → "
            f"{', '.join(sorted(obl)) or 'не наші області'}")
        if obl:
            out.append({"id": mid, "time": datetime.fromtimestamp(mid, KYIV), "text": text, "oblasts": sorted(obl)})
    out.sort(key=lambda m: m["id"])
    return out


def nearest_places(polys: list, places: list, oblast_name: str) -> list[str]:
    found: dict[str, float] = {}
    for poly in polys:
        poly_utm = to_utm(poly)
        candidates = []
        for pl in places:
            if pl["oblast"] != oblast_name:
                continue
            d = poly_utm.distance(Point(pl["x"], pl["y"])) / 1000
            if d <= PLACES_RADIUS_KM:
                label = pl["name"]
                if SHOW_DISTRICT and pl.get("district"):
                    label += f" ({pl['district']} р-н)"
                candidates.append((d, label))
        ranked = sorted(candidates)
        # місто поблизу важливіше за найближче село: читач його знає
        city = [c for c in ranked if is_city(c[1])][:1]
        picked = city + [c for c in ranked if c not in city]
        for d, name in picked[:PLACES_PER_CHANGE]:
            found[name] = min(d, found.get(name, d))
    return [n for n, _ in sorted(found.items(), key=lambda kv: kv[1])][:PLACES_MAX_IN_TEXT]


def compare(current, previous, places, oblast_name, unknown=None):
    """unknown – сіра зона зараз: якщо з ділянки зняли червону позначку, а вона стала сірою,
    це не деокупація, а «перейшли в сіру зону» – рахуємо окремо."""
    def diff(a, b):
        if a is None:
            return []
        if b is None:
            return drop_slivers(a)
        return drop_slivers(clean_polygonal(a.difference(b)))

    newly = diff(current, previous)
    removed = diff(previous, current)
    to_grey: list = []
    deocc = removed
    if removed and unknown is not None and not unknown.is_empty:
        rem = unary_union(removed)
        to_grey = drop_slivers(clean_polygonal(rem.intersection(unknown)))
        deocc = drop_slivers(clean_polygonal(rem.difference(unknown)))
    return {
        "newly_km2": round(sum(area_km2(p) for p in newly), 2),
        "deocc_km2": round(sum(area_km2(p) for p in deocc), 2),
        "grey_km2": round(sum(area_km2(p) for p in to_grey), 2),
        "newly_polys": newly,
        "deocc_polys": deocc,
        "grey_polys": to_grey,
        "newly_places": nearest_places(newly, places, oblast_name),
        "deocc_places": nearest_places(deocc, places, oblast_name),
        "grey_places": nearest_places(to_grey, places, oblast_name),
    }


# ============================ TEXT ============================


def _short_date(d: str) -> str:
    dt = datetime.strptime(d, "%Y-%m-%d")
    return f"{dt.day} {MONTHS_GEN[dt.month - 1]}"


def _short_range(d1: str, d2: str) -> str:
    a, b = datetime.strptime(d1, "%Y-%m-%d"), datetime.strptime(d2, "%Y-%m-%d")
    if a == b:
        return _short_date(d1)
    if a.month == b.month:
        return f"{a.day}–{b.day} {MONTHS_GEN[b.month - 1]}"
    return f"{_short_date(d1)} – {_short_date(d2)}"


def _net_period(rows: list[dict], k: str) -> float:
    """Чиста зміна позначених окупованими за період (км²). Ділянки, що з червоних стали сірими,
    у неї не входять – це не деокупація."""
    first, last = rows[0], rows[-1]
    before = (_f(first[f"{k}_occupied_km2"]) - _f(first[f"{k}_newly_occupied_km2"])
              + _f(first[f"{k}_deoccupied_km2"]) + _f(first.get(f"{k}_to_grey_km2")))
    return round(_f(last[f"{k}_occupied_km2"]) - before + sum(_f(r.get(f"{k}_to_grey_km2")) for r in rows), 2)


def join_places(places: list) -> str:
    """«Русин Яр, Іллінівка (Краматорський р-н), Часів Яр (Бахмутський р-н)» –
    район один раз після групи сусідніх пунктів з того самого району."""
    groups: list[tuple[str, list[str]]] = []
    for p in places:
        m = re.match(r"^(.*?)\s*\((.+?)\)\s*$", p)
        name, district = (m.group(1), m.group(2)) if m else (p, "")
        if groups and groups[-1][0] == district:
            groups[-1][1].append(name)
        else:
            groups.append((district, [name]))
    return ", ".join(", ".join(names) + (f" ({d})" if d else "") for d, names in groups)


def change_sentence(km2: float, kind: str, places: list[str]) -> str:
    s = f"на мапі DeepState {fmt_km2(km2)} км² територій змінили позначення на {kind}"
    if SHOW_FOOTBALL_FIELDS:
        s += f" (≈ {football_fields(km2)} футбольних полів)"
    s += "."
    if places:
        label = "Найближчий населений пункт" if len(places) == 1 else "Найближчі населені пункти"
        s += f" {label}: {join_places(places)}."
    return s


def cities_near(polys: list, places: list, oblast_name: str) -> list[str]:
    """Великі міста, біля яких (до PLACES_RADIUS_KM) з'явилися нові ділянки."""
    found: dict[str, float] = {}
    for poly in polys:
        poly_utm = to_utm(poly)
        for pl in places:
            if pl["oblast"] != oblast_name or not is_city(pl["name"], pl.get("district")):
                continue
            d = poly_utm.distance(Point(pl["x"], pl["y"])) / 1000
            if d <= PLACES_RADIUS_KM:
                found[pl["name"]] = min(d, found.get(pl["name"], d))
    return [n for n, _ in sorted(found.items(), key=lambda kv: kv[1])]


def penetration_sentence(g: dict | None) -> str:
    """Район проникнення згадуємо лише біля великих міст – решта перевантажує текст.
    29.11.2026 (рішення Юлі): «з'явився новий» – лише коли нова сіра ділянка окрема; якщо вона прилягає
    до вже наявної сірої зони – «розширився» (29.11 біля Костянтинівки додалося ~1 км² до давньої зони,
    а бот написав «з'явився новий район проникнення»)."""
    g = g or {}
    cities = g.get("cities") or []
    shrunk = g.get("cities_shrunk") or []
    if not cities and not shrunk:
        return ""
    new = g.get("cities_new")
    ext = g.get("cities_ext")
    if new is None and ext is None:   # старі записи без поділу – як раніше
        new, ext = cities, []
    ext = [c for c in (ext or []) if c not in (new or [])]

    def where(cs):
        names = [CITY_GENITIVE.get(c, c) for c in cs[:3]]
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " та " + names[-1]

    note = "(територія, що потребує уточнення; окупованою її ще не позначено)."
    out = []
    if new:
        out.append(f"Біля {where(new)} на мапі DeepState з'явився новий район проникнення {note}")
    if ext:
        out.append(f"Біля {where(ext)} на мапі DeepState розширився район проникнення "
                   + ("" if new else note) + ("." if new else ""))
    for c, km in shrunk[:3]:   # 4.12.2026 (Юля): «зменшився … – приблизно на N км²»
        n = str(round(km)) if km >= 2 else fmt_km2(km)
        out.append(f"Біля {CITY_GENITIVE.get(c, c)} на мапі DeepState зменшився район проникнення (сіра зона) – приблизно на {n} км².")
    return " ".join(x.strip() for x in out)


def grey_sentence(g: dict | None) -> str:
    if not g:
        return ""
    net = g["net_km2"]
    if abs(net) < 0.01 and not g["added_km2"]:
        return ""
    if net >= 0.01:
        s = f"Сіра зона (території, що потребують уточнення) збільшилася на {fmt_km2(net)} км²"
    elif net <= -0.01:
        s = f"Сіра зона (території, що потребують уточнення) зменшилася на {fmt_km2(-net)} км²"
    else:
        s = "Сіра зона (території, що потребують уточнення) змінила обриси"
    if g["places"]:
        s += f", нові сірі ділянки – поблизу: {join_places(g['places'])}"
    return s + "."


def esc(text: str) -> str:
    return html.escape(text, quote=False)


SHORT_NOTE = (SOURCE_LINE + "\n\n<blockquote><i>Примітка: це автоматичне зведення змін на мапі DeepState, "
              "а не точна хронологія подій на фронті. "
              "DeepState не є офіційним джерелом інформації.</i></blockquote>")   # 24.11.2026 (Юля)


def build_text(period: str, results: dict, grey: dict | None = None, messages: list | None = None,
               names: dict | None = None, mentioned: dict | None = None) -> str:
    """Щоденне зведення для Telegram. Стиль як у Threads/Facebook: дата в заголовку, коротко,
    без канцеляриту; назви – ті самі, що на мапі; рядок про повідомлення DeepState – лише якщо вони є."""
    names = names or {}
    mentioned = mentioned or {}
    head = f"<b>DeepState: зміни за добу, {period}</b>"
    # 18.11.2026 (Юля): повідомлення DeepState у дописах не публікуємо – лише наша мапа
    quiet = (all(not results[k]["newly_km2"] and not results[k]["deocc_km2"] and not results[k]["grey_km2"]
                 for k in OBLASTS)
             and not any(((grey or {}).get(k) or {}).get("cities") for k in OBLASTS))
    if quiet:  # день без змін – коротка версія
        return "\n".join([head, "", "Донеччина й Луганщина: за добу на мапі DeepState без змін.", "", SHORT_NOTE])
    lines = [head, ""]
    for key, cfg in OBLASTS.items():
        if WAVE2 and len(lines) > 2:   # Юля 5.12: області – окремими абзацами, щоб не зливалися
            lines.append("")
        r = results[key]
        parts = []
        nm = names.get(key) or []
        if r["newly_km2"] > 0:
            near = tg_near(pick(nm, "occ"), r["newly_places"])
            parts.append(f"{fmt_km2(r['newly_km2'])} км² позначено окупованими" + (f" – {near}" if near else "") + ".")
        if r["deocc_km2"] > 0:
            dn = pick(nm, "deocc") if (isinstance(nm, Names) and nm.both) or r["newly_km2"] <= 0 else []
            near = tg_near(dn, r["deocc_places"])
            parts.append(f"{fmt_km2(r['deocc_km2'])} км² позначено деокупованими" + (f" – {near}" if near else "") + ".")
        if r.get("grey_km2", 0) > 0:   # червоне стало сірим – не деокупація
            g = (f"Ще {fmt_km2(r['grey_km2'])} км², раніше позначених окупованими, тепер позначено як район "
                 f"проникнення (сіра зона) – це не деокупація.")
            if r["grey_places"]:
                g += f" Поблизу: {join_places(r['grey_places'])}."
            parts.append(g)
        gs = (grey_sentence((grey or {}).get(key)) if SHOW_GREY_IN_TEXT
              else penetration_sentence((grey or {}).get(key)))
        if WAVE3 and r["newly_km2"] > 0 and r["deocc_km2"] > 0:   # 9.12 (п. 4): спершу деокупація
            parts[0], parts[1] = parts[1], parts[0]
        if not parts:
            parts.append("без змін.")
        if gs:
            parts.append(gs)
        if r["newly_km2"] > 0 and r["deocc_km2"] > 0:   # обидва напрямки – кожен окремим рядком
            lines.append(f"<b>{cfg['short']}:</b>\n" + "\n".join("– " + p.rstrip(".") for p in parts[:2])
                         + ("\n" + " ".join(parts[2:]) if parts[2:] else ""))
        else:
            lines.append(f"<b>{cfg['short']}:</b> " + " ".join(parts))
    lines.append("")
    lines.append(SHORT_NOTE)
    return "\n".join(lines)


# ============================ TELEGRAM ============================


# Гілки службової групи «Тестування ботів АКМЦ»
THREAD_ERRORS = os.getenv("THREAD_ERRORS", "3")
THREAD_TIKTOK = os.getenv("THREAD_TIKTOK", "4")
THREAD_TESTS = os.getenv("THREAD_TESTS", "407")   # гілка «DeepState» (з 25.11.2026; раніше «Тести» = 6)


def map_problems(mp) -> list[str]:
    """Перевірка «текст = мапа» (рішення Юлі 18.11.2026): кожна назва з тексту має бути підписана на мапі.
    Повертає список проблем (порожній – усе гаразд); дрібниці (напр. ділянка під знаком) – лише в журнал."""
    if not mp:
        return []
    flags = MAP_FLAGS.get(mp, []) + [f for x in EXTRA_MAPS.get(mp, []) for f in MAP_FLAGS.get(x, [])]
    other = [f for f in flags if "не підписано" not in f]
    if other:
        alert("Мапа: " + "; ".join(other))
    return [f for f in flags if "не підписано" in f]


def hold_for_review(what: str, text: str, image: Path, problems: list[str], extra_images=None) -> None:
    """Текст і мапа не збігаються – допис не публікуємо, а надсилаємо в гілку «DeepState» на ручну перевірку."""
    msg = (f"⚠️ {what}: назви в тексті не збігаються з мапою – допис НЕ опубліковано.\n• " + "\n• ".join(problems)
           + "\nПеревірте прев'ю нижче. Якщо мапа в порядку, опублікувати можна так: GitHub → deepstate-tracker → "
             "Actions → «DeepState — моніторинг змін» → Run workflow → позначте force і skip_map_check → Run workflow "
             "(через 3–5 хв допис вийде скрізь). Або напишіть Claude.")
    log(msg)
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if DRY_RUN or not token or not chat_id:
        return
    try:
        tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_TESTS, "text": msg})
        publish(text, image, silent=True, extra_images=extra_images, chat_id=chat_id, thread_id=THREAD_TESTS)
    except Exception as e:  # noqa: BLE001
        log(f"Не вдалося надіслати прев'ю в гілку «DeepState»: {e}")
    alert(msg)


def tg(method: str, token: str, data: dict, files: dict | None = None) -> dict:
    for attempt in (1, 2):   # 24.11.2026: один повтор, якщо з'єднання обірвалося (Connection reset by peer)
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/{method}", data=data, files=files, timeout=60)
            break
        except requests.exceptions.ConnectionError:
            if attempt == 2:
                raise
            time.sleep(5)
            for fh in (files or {}).values():
                if hasattr(fh, "seek"):
                    fh.seek(0)
    js = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if not js.get("ok"):
        raise RuntimeError(f"Telegram {method}: {r.status_code} {str(js or r.text)[:300]}")
    return js


def _tg_image(mp) -> Path | None:
    """Мапа для Telegram: КВАДРАТНА (16.11.2026 – 4:5 Telegram обрізав у стрічці: заголовок і легенда
    зникали). 4:5 лишається для Threads/Instagram. Немає мапи – None."""
    if not mp:
        return None
    mp = Path(mp)
    return mp if mp.exists() else None


TG_IMAGES_BRANCH = "tg-images"   # службова гілка з картинками для прев'ю над текстом (лише останні TG_IMAGES_KEEP_DAYS днів)
TG_IMAGES_KEEP_DAYS = 30


def _host_image(img: Path) -> str | None:
    """Кладе картинку в службову гілку й повертає публічну адресу (для прев'ю над текстом у Telegram) —
    так само, як у Меморіал-боті. Гілка щоразу перезаписується одним комітом без історії, тож репозиторій
    не росте. None — якщо не вдалося (тоді — картинка й текст окремо, як раніше)."""
    import secrets
    import subprocess

    def git(*a, inp=None):
        r = subprocess.run(["git", *a], input=inp, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"git {a[0]}: {r.stderr.strip()[:300]}")
        return r.stdout.strip()
    try:
        now = datetime.now(KYIV)
        name = f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(3)}.jpg"
        blob = git("hash-object", "-w", str(img))
        entries = []
        if subprocess.run(["git", "fetch", "-q", "origin", TG_IMAGES_BRANCH], capture_output=True).returncode == 0:
            cutoff = (now - timedelta(days=TG_IMAGES_KEEP_DAYS)).strftime("%Y%m%d")
            entries = [ln for ln in git("ls-tree", "FETCH_HEAD").splitlines() if ln.split("\t", 1)[-1][:8] >= cutoff]
        entries.append(f"100644 blob {blob}\t{name}")
        tree = git("mktree", inp="\n".join(entries) + "\n")
        commit = git("-c", "user.name=deepstate-bot", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                     "commit-tree", tree, "-m", f"Картинки для прев'ю в Telegram (останні {TG_IMAGES_KEEP_DAYS} днів)")
        git("push", "-q", "-f", "origin", f"{commit}:refs/heads/{TG_IMAGES_BRANCH}")
        repo = os.getenv("GITHUB_REPOSITORY", "Anti-Crisis-Media-Center/deepstate-tracker")
        time.sleep(3)
        return f"https://raw.githubusercontent.com/{repo}/{TG_IMAGES_BRANCH}/{name}"
    except Exception as e:  # noqa: BLE001
        log(f"Telegram: картинку для прев'ю не викладено — {e}")
        return None


def publish(text: str, image: Path = COVER_IMAGE, silent: bool = True, extra_images: list | None = None,
            chat_id: str | None = None, thread_id: str | None = None) -> None:
    """Telegram — ОДНИМ повідомленням (рішення Юлі 23.11.2026; впроваджено 24.11):
    • текст до 1 024 знаків — фото з підписом;
    • довший — текст із великою картинкою-прев'ю НАД текстом (до 4 096 знаків), як у «Хвилині мовчання»;
    • дві мапи (extra_images) — альбом із двох картинок, текст — підписом до альбому.
    Якщо прев'ю не вийшло — як раніше: картинка й текст окремо."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if DRY_RUN or not token or not chat_id:
        log("DRY_RUN або немає секретів Telegram – пост не надсилається. Текст:\n" + text)
        return
    base = {"chat_id": chat_id, "parse_mode": "HTML", **({"disable_notification": "true"} if silent else {}),
            **({"message_thread_id": thread_id} if thread_id else {})}
    extra = [Path(x) for x in (extra_images or []) if x and Path(x).exists()]
    if extra and image.exists():
        imgs = [image, *extra]
        files = {f"f{i}": p.open("rb") for i, p in enumerate(imgs)}
        try:
            cap = len(text) <= 1024
            media = json.dumps([{"type": "photo", "media": f"attach://f{i}",
                                 **({"caption": text, "parse_mode": "HTML"} if cap and i == 0 else {})}
                                for i in range(len(imgs))])
            tg("sendMediaGroup", token, {k: v for k, v in base.items() if k != "parse_mode"} | {"media": media}, files)
        finally:
            for fh in files.values():
                fh.close()
        if not cap:
            tg("sendMessage", token, {**base, "text": text, "disable_web_page_preview": "true"})
        log(f"Пост надіслано в Telegram (альбом із {len(imgs)} мап).")
        return
    if image.exists() and len(text) <= 1024:  # ліміт підпису до фото в Telegram
        with image.open("rb") as fh:
            tg("sendPhoto", token, {**base, "caption": text}, {"photo": fh})
        log(f"Пост надіслано в Telegram ({image.name}).")
        return
    url = _host_image(image) if image.exists() else None
    if url:
        try:
            # невидиме посилання на картинку — першим у тексті: інакше при ручному редагуванні допису
            # прев'ю зникає (досвід Меморіал-бота, 20.11)
            tg("sendMessage", token, {**base, "text": f'<a href="{url}">\u2060</a>' + text,
                                      "link_preview_options": json.dumps({"url": url, "prefer_large_media": True,
                                                                          "show_above_text": True})})
            log(f"Пост надіслано в Telegram одним повідомленням ({image.name} над текстом).")
            return
        except Exception as e:  # noqa: BLE001
            log(f"Telegram: прев'ю над текстом не вийшло ({e}) – картинка й текст окремо")
    if image.exists():
        with image.open("rb") as fh:
            tg("sendPhoto", token, {k: v for k, v in base.items() if k != "parse_mode"}, {"photo": fh})
    tg("sendMessage", token, {**base, "text": text, "disable_web_page_preview": "true"})
    log(f"Пост надіслано в Telegram ({image.name if image.exists() else 'без картинки'}, текст окремо).")


# ============================ FACEBOOK-ТИЗЕР ============================
# Короткий текст для ручної публікації у Facebook. Бот надсилає його у службовий
# чат (TELEGRAM_ALERT_CHAT_ID): Юля копіює текст і обкладинку у Facebook,
# а друге повідомлення – у перший коментар. Повна версія лишається в Telegram.

# посилання для білої сторінки: нова назва секрету FB_WHITE_TELEGRAM_LINK (16.11.2026), стара FB_TELEGRAM_LINK – запасна,
# поки Юля не перейменує; для жовтої – FB_YELLOW_TELEGRAM_LINK («FB DeepState жовта»)
FB_TELEGRAM_LINK = (os.getenv("FB_WHITE_TELEGRAM_LINK", "").strip() or os.getenv("FB_TELEGRAM_LINK", "").strip()
                    or "https://t.me/acmc_ua")
FB_YELLOW_TELEGRAM_LINK = os.getenv("FB_YELLOW_TELEGRAM_LINK", "").strip() or FB_TELEGRAM_LINK
# окреме посилання-запрошення для YouTube (створене з «АКМЦ Робочий»), щоб рахувати переходи з YouTube (11.11)
YOUTUBE_TELEGRAM_LINK = os.getenv("YOUTUBE_TELEGRAM_LINK", "https://t.me/acmc_ua").strip() or "https://t.me/acmc_ua"
FB_COMMENT = f"Telegram-канал Антикризового медіа-центру: {FB_TELEGRAM_LINK}"
FB_YELLOW_COMMENT = f"Telegram-канал Антикризового медіа-центру: {FB_YELLOW_TELEGRAM_LINK}"   # коротко: картка з логотипом з’являється сама (16.11.2026)
# міні-хвиля 4.01 (рішення Юлі 22.12): добові у FB кличуть підписатися на СТОРІНКУ, без першого коментаря;
# тижневі й місячні – той самий заклик + перший коментар із Telegram (як у Threads)
FB_PAGE_CTA = "Підписуйтеся на сторінку, аби щоранку бачити зміни на мапі Донеччини."
FB_SUMMARY_COMMENT = f"Більше деталей – щоранку о 8:00 у нашому Telegram: {FB_TELEGRAM_LINK}"
FB_YELLOW_SUMMARY_COMMENT = f"Більше деталей – щоранку о 8:00 у нашому Telegram: {FB_YELLOW_TELEGRAM_LINK}"


def fb_summary_comment(yellow: bool) -> str:
    if WAVE6:
        return FB_YELLOW_SUMMARY_COMMENT if yellow else FB_SUMMARY_COMMENT
    return FB_YELLOW_COMMENT if yellow else FB_COMMENT


def near_phrase(names: list[str], villages: list[str]) -> str:
    """Ті самі назви, що на мапі: «поблизу: Добропілля, Білицьке». Дужки з селами прибрано 12.11.2026."""
    if not names:
        return f"поблизу: {join_places(villages[:3])}" if villages else ""
    # завжди «поблизу:» і називний відмінок (рішення Юлі 10.11): однаково для міст і сіл, без
    # помилок у відмінках сіл; так само, як у заголовку мапи («Поблизу: Білицьке · Костянтинівка»)
    # без дужок із селами (рішення Юлі 12.11.2026: читачеві незрозуміло, що означають дужки) –
    # лише ті самі назви, що на мапі; села потрібні тільки тоді, коли головних назв немає
    return "поблизу: " + ", ".join(disamb(n) for n in names)   # 22.12 (хвиля «назви»): тезки – з громадою


def tg_near_summary(names: list[str], villages: list[str]) -> str:
    """Підсумки в Telegram: назви як на мапі, без громад (16.11.2026: громади лише в добових)."""
    base = near_phrase(names, [])
    return base or tg_near([], villages)


def tg_near(names: list[str], villages: list[str]) -> str:
    """Для Telegram: ті самі назви, що на мапі й у Threads, а села – з районом (Telegram читають уважно):
    «поблизу: Добропілля, Білицьке». Дужки з селами прибрано 12.11.2026."""
    if names:   # 16.11.2026: як у сторіз – села з громадою («Вільне – Шахівська громада»), міста без
        return story_near(list(names))
    vs = list(dict.fromkeys(villages))[:4]
    if not vs:
        return ""
    vtxt = re.sub(r" \((.*?)\)", r" – \1", join_places(vs))
    return "поблизу: " + vtxt


def _teaser_line(title: str, newly: float, deocc: float, newly_pl: list, deocc_pl: list,
                 grey: float = 0.0, names: list[str] | None = None) -> str | None:
    parts = []
    split = isinstance(names, Names) and names.both
    if newly > 0:
        s = f"{fmt_km2(newly)} км² позначено окупованими"
        on = pick(names, "occ")
        if on or newly_pl:
            s += " – " + near_phrase(on, newly_pl) if on else f" – поблизу: {join_places(newly_pl[:3])}"
        parts.append(s)
    if deocc > 0:
        s = f"{fmt_km2(deocc)} км² – деокупованими"
        dn = pick(names, "deocc")
        if split:
            s += " – " + near_phrase(dn, deocc_pl)
        elif deocc_pl and not (names and newly > 0):
            s += " – " + near_phrase(dn, deocc_pl) if dn else f" – поблизу: {join_places(deocc_pl[:3])}"
        parts.append(s)
    if newly > 0 and deocc > 0:   # обидва напрямки – кожен окремим рядком (рішення 10.11)
        def ln(v, w, nm_, pl):
            near = near_phrase(nm_, pl) if nm_ else (f"поблизу: {join_places(pl[:3])}" if pl else "")
            return f"– {fmt_km2(v)} км² позначено {w}" + (f" – {near}" if near else "")
        rows_ = [ln(newly, "окупованими", pick(names, "occ"), newly_pl),
                 ln(deocc, "деокупованими", pick(names, "deocc") if split else [], deocc_pl)]
        if WAVE3:   # 9.12 (п. 4): спершу деокупація
            rows_.reverse()
        if grey > 0:
            rows_.append(f"– {fmt_km2(grey)} км² – з окупованих на сіру зону")
        return f"{title}:\n" + "\n".join(rows_)
    if grey > 0:
        parts.append(f"{fmt_km2(grey)} км² – з окупованих на сіру зону")
    return f"{title}: " + "; ".join(parts) + "." if parts else None


def build_fb_teaser(day: str, results: dict, names: dict | None = None, cta: str | None = None) -> str:
    """Короткий текст доби: Threads (cta=SUB_CTA) і жовта сторінка FB (cta=FB_YELLOW_CTA).
    Рядка «За даними DeepStateMap.» немає (24.11.2026): DeepState – у заголовку, тексті й на мапі."""
    lines = [f"DeepState: зміни за добу, {day}", ""]
    names = names or {}
    found = [_teaser_line(cfg["short"], results[k]["newly_km2"], results[k]["deocc_km2"],
                          results[k]["newly_places"], results[k]["deocc_places"], results[k].get("grey_km2", 0),
                          names.get(k))
             or f"{cfg['short']}: без змін." for k, cfg in OBLASTS.items()]
    if all(f.endswith("без змін.") for f in found):   # день без змін – одне речення (рішення Юлі 17.11)
        found = ["Донеччина й Луганщина: за добу на мапі DeepState без змін."]
    if WAVE2 and len(found) > 1:   # Юля 5.12: області – окремими абзацами, щоб не зливалися
        found = [x for f_ in found for x in (f_, "")][:-1]
    lines += found
    # 1.12.2026 (Юля): на FB (біла й жовта) «За даними DeepStateMap.» – у кожному дописі, ПЕРЕД закликом, щоб 👇
    # був останнім рядком і показував на коментар. Threads – як було (без рядка джерела, рішення 24.11)
    if cta in (FB_YELLOW_CTA, FB_WHITE_CTA):
        lines += ["", SOURCE_LINE]
        if WAVE6:   # міні-хвиля 4.01: добовий у FB – заклик підписатися на сторінку, без коментаря з Telegram
            cta = FB_PAGE_CTA
    lines += ["", cta or SUB_CTA]
    return "\n".join(lines)


def build_fb_summary_teaser(kind: str, rows: list[dict], label: str | None = None) -> str:
    title = "DeepState: підсумки тижня" if kind == "week" else f"DeepState: підсумки місяця – {label}"
    if WAVE3 and kind == "week":   # 9.12 (п. 5): дата словами, як у Telegram, на мапі й у відео (було без дати)
        a = (datetime.fromisoformat(rows[0]["date"]) - timedelta(days=1)).strftime("%Y-%m-%d")
        title = f"DeepState: підсумки тижня, {_period_label(a, rows[-1]['date'])}"
    word = "тиждень" if kind == "week" else "місяць"
    lines = [title, ""]
    for key, cfg in OBLASTS.items():
        if WAVE3 and len(lines) > 2:   # 9.12 (п. 2): порожній рядок перед Луганщиною, як у добових
            lines.append("")
        near = ""
        occ, free = _period_totals(rows, key)
        # 16.11.2026: текст має збігатися з відео/обкладинкою (було 19,25 у тексті й 19,23 у відео) –
        # беремо ту саму цифру, що на мапі й у відео
        net = round(occ - free, 2)
        if occ >= 0.01 and free >= 0.01:   # обидва напрямки – дві цифри, кожна зі своїми назвами
            nm = place_names([r["date"] for r in rows], key)
            no, nd = near_phrase(pick(nm, "occ"), []), near_phrase(pick(nm, "deocc"), [])
            lo = f"– {fmt_km2(occ)} км² позначено окупованими" + (f" – {no}" if no else "")
            ld = f"– {fmt_km2(free)} км² позначено деокупованими" + (f" – {nd}" if nd else "")
            lines += [f"{cfg['short']} за {word}:", *((ld, lo) if WAVE3 else (lo, ld))]   # 9.12 (п. 4): спершу деокупація
            continue
        if abs(net) >= 0.01:
            vil = [x for r in rows for x in (r.get(f"{key}_newly_places") or "").split("; ") if x]
            near = near_phrase(place_names([r["date"] for r in rows], key), vil)
            near = (" – " + near) if near else ""   # тире перед «поблизу:», як у щоденних (16.11.2026)
        if net >= 0.01:
            lines.append(f"{cfg['short']}: за {word} {fmt_km2(net)} км² позначено окупованими{near}.")
        elif net <= -0.01:
            lines.append(f"{cfg['short']}: за {word} {fmt_km2(-net)} км² позначено деокупованими{near}.")
        else:
            lines.append(f"{cfg['short']}: за {word} без змін.")
    if all(l.endswith("без змін.") for l in lines[2:] if l):
        lines = [title, "", f"Донеччина й Луганщина: за {word} на мапі DeepState без змін."]
    # один заклик – у Telegram (23.11.2026, варіант Б); «повний перелік» прибрано: перелік тепер у самому дописі
    lines += ["", SOURCE_LINE, "", FB_PAGE_CTA if WAVE6 else FB_WHITE_CTA]   # 1.12.2026: джерело перед закликом (👇 – останнім рядком)
    return "\n".join(lines)


def _names_join(names: list[str]) -> str:
    return ", ".join(names)


def build_yellow_summary(kind: str, rows: list[dict], label: str | None = None) -> str:
    """Жовта сторінка FB, підсумок тижня/місяця – окремий текст (~50% відмінності від білої; рішення Юлі 22–23.11):
    «Тиждень на мапі DeepState / 17,94 км² – стільки DeepState позначив окупованими на Донеччині. Найближчі
    населені пункти: … / На Луганщині змін немає. / заклик у Telegram»."""
    title = "Тиждень на мапі DeepState" if kind == "week" else "Місяць на мапі DeepState"
    word = "тиждень" if kind == "week" else "місяць"
    where = {"donetsk": "на Донеччині", "luhansk": "на Луганщині"}
    dates = [r["date"] for r in rows]
    paras, quiet = [], []
    for key in OBLASTS:
        occ, free = _period_totals(rows, key)
        nm = place_names(dates, key)
        if occ >= 0.01 and free >= 0.01:
            s_ = (f"{where[key][0].upper()}{where[key][1:]} DeepState позначив окупованими {fmt_km2(occ)} км², "
                  f"деокупованими – {fmt_km2(free)} км².")
            if WAVE3:   # 9.12 (п. 4): спершу деокупація
                s_ = (f"{where[key][0].upper()}{where[key][1:]} DeepState позначив деокупованими {fmt_km2(free)} км², "
                      f"окупованими – {fmt_km2(occ)} км².")
            no, nd = pick(nm, "occ"), pick(nm, "deocc")
            if no or nd:
                po = [_names_join(no) + " (окупація)"] if no else []
                pd_ = [_names_join(nd) + " (деокупація)"] if nd else []
                s_ += " Найближчі населені пункти: " + "; ".join(pd_ + po if WAVE3 else po + pd_) + "."
        elif occ >= 0.01 or free >= 0.01:
            v, what = (occ, "окупованими") if occ >= 0.01 else (free, "деокупованими")
            s_ = f"{fmt_km2(v)} км² – стільки DeepState позначив {what} {where[key]}."
            if nm:
                s_ += (" Найближчий населений пункт: " if len(nm) == 1 else " Найближчі населені пункти: ") \
                      + _names_join(list(nm)) + "."
        else:
            quiet.append(key)
            continue
        paras.append(s_)
    if len(quiet) == len(OBLASTS):
        paras = [f"Донеччина й Луганщина: за {word} на мапі DeepState без змін."]
    else:
        paras += [f"{where[k][0].upper()}{where[k][1:]} змін немає." for k in quiet]
    return "\n\n".join([title, *paras, SOURCE_LINE, FB_PAGE_CTA if WAVE6 else FB_YELLOW_CTA])   # 1.12.2026: джерело перед закликом


FB_GRAPH = "https://graph.facebook.com/" + (os.getenv("FB_GRAPH_VERSION", "v24.0").strip() or "v24.0")


_FB_PAGE_CACHE: dict = {}


FB_YELLOW_PAGE_ID = os.getenv("FB_YELLOW_PAGE_ID", "414302258746592").strip()   # жовта «Антикризовий медіа-центр»
FB_YELLOW = os.getenv("FB_YELLOW", "1") == "1"                     # жовта сторінка: щоденні мапи й підсумки
FB_YELLOW_FROM = os.getenv("FB_YELLOW_FROM", "2026-11-25")          # перший допис на жовтій – 25.11.2026
FB_YELLOW_QUIET = os.getenv("FB_YELLOW_QUIET", "0") == "1"          # дні без змін на жовтій – поки ні (рішення 18.11)


def fb_page_credentials(page_id: str | None = None) -> tuple[str, str]:
    """(page_id, page_token). Токен може бути токеном сторінки або токеном системного
    користувача бізнес-портфоліо – тоді токен сторінки отримуємо за її ID.
    page_id=None – біла сторінка (FACEBOOK_PAGE_ID); інакше – вказана (напр. жовта)."""
    ck = page_id or "v"
    if ck in _FB_PAGE_CACHE:
        return _FB_PAGE_CACHE[ck]
    page_id = page_id or os.getenv("FACEBOOK_PAGE_ID", "").strip()
    token = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    result = (page_id, token)
    if page_id and token and page_id != "me":
        try:
            js = requests.get(f"{FB_GRAPH}/{page_id}", params={"fields": "access_token,name",
                              "access_token": token}, timeout=30).json()
            if js.get("access_token"):
                result = (page_id, js["access_token"])
                log(f"Facebook: токен сторінки «{js.get('name')}» отримано.")
        except Exception as e:  # noqa: BLE001
            log(f"Facebook: не вдалося отримати токен сторінки: {e}")
    _FB_PAGE_CACHE[ck] = result
    return result


FB_DAILY_POSTS = os.getenv("FB_DAILY_POSTS", "0") == "1"   # щоденні дописи в стрічку білої сторінки
FB_POSTS = os.getenv("FB_POSTS", "1") == "1"   # 0 – на сторінці лише сторіз, без дописів у стрічку


class _FBResp:   # щоб відповідь _fb_photo_upload читалась так само, як requests.Response (.json())
    def __init__(self, js: dict):
        self._js = js

    def json(self) -> dict:
        return self._js


def _fb_photo_upload(page_id: str, page_token: str, image: Path, data: dict, text: str, label: str) -> dict:
    """Фото на сторінку FB з альтернативним текстом (alt_text_custom, з 27.11.2026). Якщо Facebook не прийме
    поле – повтор без опису, щоб допис не зірвався. Після вдалої публікації – перевірка, чи опис зберігся (у журнал)."""
    alt = alt_text.build(text, image)
    for with_alt in (True, False):
        payload = dict(data, access_token=page_token, **({"alt_text_custom": alt} if with_alt else {}))
        with image.open("rb") as fh:
            js = requests.post(f"{FB_GRAPH}/{page_id}/photos", data=payload, files={"source": fh}, timeout=120).json()
        if "error" in js and with_alt:
            log(f"{label}: альтернативний текст не прийнято ({js['error'].get('message', '')[:150]}) – публікую без нього")
            continue
        break
    if "error" not in js and with_alt and js.get("id"):
        try:
            got = requests.get(f"{FB_GRAPH}/{js['id']}", params={"fields": "alt_text_custom,alt_text",
                                                                  "access_token": page_token}, timeout=30).json()
            log(f"{label}: альтернативний текст {'збережено' if got.get('alt_text_custom') else 'НЕ збережено'}"
                f" (alt_text_custom={str(got.get('alt_text_custom'))[:80]!r})")
        except Exception as e:  # noqa: BLE001
            log(f"{label}: не вдалося перевірити альтернативний текст – {e}")
    return js


def post_facebook(text: str, image: Path, page_id: str | None = None, comment: str | None = None,
                  extra_images: list | None = None, label: str = "Facebook") -> bool:
    """Публікує допис на сторінці Facebook і додає перший коментар із посиланням на Telegram.
    page_id=None – біла сторінка; extra_images – друга мапа (тоді допис із кількома фото).
    Повертає True, якщо Facebook налаштований і пост вийшов."""
    page_id, page_token = fb_page_credentials(page_id)
    if comment is not False:   # False – без першого коментаря (міні-хвиля 4.01, добові)
        comment = comment or FB_COMMENT
    if not page_id or not page_token:
        return False
    if not FB_POSTS:
        log(f"{label}: дописи вимкнено (FB_POSTS=0), лише сторіз.")
        return True
    if DRY_RUN:
        log(f"DRY_RUN – у {label} не публікується. Текст:\n" + text + ("\n💬 " + comment if comment else ""))
        return True
    try:
        extra = [Path(x) for x in (extra_images or []) if x and Path(x).exists()]
        if extra and image.exists():   # кілька фото в одному дописі (дві мапи – рішення Юлі 18 і 22.11)
            ids = []
            for img in [image, *extra]:
                up = _fb_photo_upload(page_id, page_token, img, {"published": "false"}, text, label)
                if "error" in up:
                    raise RuntimeError(up["error"].get("message", str(up["error"]))[:300])
                ids.append(up["id"])
            data = {"message": text, "access_token": page_token}
            for i, fid in enumerate(ids):
                data[f"attached_media[{i}]"] = json.dumps({"media_fbid": fid})
            r = requests.post(f"{FB_GRAPH}/{page_id}/feed", data=data, timeout=60)
        elif image.exists():
            r = _FBResp(_fb_photo_upload(page_id, page_token, image, {"caption": text, "published": "true"}, text, label))
        else:
            r = requests.post(f"{FB_GRAPH}/{page_id}/feed",
                              data={"message": text, "access_token": page_token}, timeout=60)
        js = r.json()
        if "error" in js:
            raise RuntimeError(js["error"].get("message", str(js["error"]))[:300])
        post_id = js.get("post_id") or js.get("id")
        log(f"Пост у {label} опубліковано: {post_id}")
        c = requests.post(f"{FB_GRAPH}/{post_id}/comments",
                          data={"message": comment, "access_token": page_token}, timeout=60).json() if comment else {}
        if "error" in c:
            log(f"Коментар у {label} не додано: {c['error'].get('message')}")
            alert(f"Пост у {label} вийшов, але перший коментар не додано: {c['error'].get('message')}")
        return True
    except Exception as e:  # noqa: BLE001
        log(f"{label}: помилка – {e}")
        alert(f"Не вдалося опублікувати у {label}: {e}. Нижче – тизер для ручної публікації.")
        return False  # тоді send_fb_teaser надішле готовий тизер у службовий чат


def post_fb_yellow(text: str, image: Path, day: str, extra_images: list | None = None, comment=None) -> None:
    """Жовта сторінка FB (з 25.11.2026): мапа + короткий текст + перший коментар-посилання на Telegram
    («FB DeepState жовта»). Збій – у «Помилки» з текстом для ручної публікації."""
    if not FB_YELLOW or day < FB_YELLOW_FROM:
        log(f"Жовта FB: ще не ввімкнено (з {FB_YELLOW_FROM}).")
        return
    comment = FB_YELLOW_COMMENT if comment is None else comment
    if not post_facebook(text, image, FB_YELLOW_PAGE_ID, comment, extra_images, label="жовта FB"):
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
        if token and chat_id and not DRY_RUN:
            tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_ERRORS,
                                      "text": "📒 Жовта FB – текст для ручної публікації:\n\n" + text
                                              + ("\n\n💬 Перший коментар:\n" + comment if comment else ""),
                                      "disable_web_page_preview": "true"})


# 30.11.2026 (Юля): місячний підсумок на жовтій – Reels (найсильніший формат), а не картинка. До автопублікації
# Reels (хвиля 2) бот картинку на жовту не ставить, а шле текст у «Рілзи» – Юля викладає відео вручну ~8:25 (з 22.12 усе зранку).
# Повернути картинку: YELLOW_MONTH_REELS=0.
YELLOW_MONTH_REELS = os.getenv("YELLOW_MONTH_REELS", "1") == "1"
# 6.12.2026 (Юля): тижневі й місячні на білій FB та в Instagram – лише Reels (вручну до 14.12, потім автоматично);
# картки й обкладинку бота там не ставимо (рішення 30.11 – Юля їх видаляла вручну). Повернути: SUMMARY_CARDS_WHITE_IG=1
SUMMARY_CARDS_WHITE_IG = os.getenv("SUMMARY_CARDS_WHITE_IG", "0") == "1"
YELLOW_WEEK_REELS = {"2026-12-07", "2026-12-21", "2027-01-04", "2027-01-18"}   # тижні Reels на жовтій (тест; 7.12 Юля продовжила чергування до рішення 27.01: 11.01 і 25.01 – картинка)


def send_yellow_reels_text(text: str, day: str) -> None:
    """Текст для ручного Reels на жовтій сторінці FB (місячний підсумок) – у гілку «Рілзи»."""
    if not FB_YELLOW or day < FB_YELLOW_FROM:
        return
    msg = ("📒 Жовта FB – місячний Reels ВРУЧНУ ~8:25, одразу як прийде відео (відео – вище в цій гілці, те саме, що для TikTok). "
           "Без хештегів. Текст:\n\n" + text + "\n\n💬 Перший коментар:\n" + fb_summary_comment(True))
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if DRY_RUN or not token or not chat_id:
        log(msg)
        return
    tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_TIKTOK, "text": msg,
                              "disable_web_page_preview": "true"})


def send_fb_teaser(text: str, image: Path, comment=None) -> None:
    """Тизер для Facebook: якщо є секрети Facebook – публікує автоматично,
    інакше надсилає готовий текст у службовий чат. Помилка тут не зупиняє бота."""
    if post_facebook(text, image, None, comment):
        return
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if DRY_RUN or not token or not chat_id:
        log("Тизер для Facebook (не надсилається):\n" + text)
        return
    try:
        head = {"chat_id": chat_id, "message_thread_id": THREAD_ERRORS, "caption": "📘 Для Facebook – обкладинка, нижче текст посту і перший коментар"}
        if image.exists():
            with image.open("rb") as fh:
                tg("sendPhoto", token, head, {"photo": fh})
        else:
            tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_ERRORS, "text": head["caption"]})
        tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_ERRORS, "text": text, "disable_web_page_preview": "true"})
        tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_ERRORS, "text": "💬 Перший коментар:"})
        tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_ERRORS, "text": FB_COMMENT, "disable_web_page_preview": "true"})
        log("Тизер для Facebook надіслано в службовий чат.")
    except Exception as e:  # noqa: BLE001
        log(f"Не вдалося надіслати тизер для Facebook: {e}")


# ============================ FACEBOOK-СТОРІЗ ============================

MONTHS_GEN = ["січня", "лютого", "березня", "квітня", "травня", "червня",
              "липня", "серпня", "вересня", "жовтня", "листопада", "грудня"]
STORY_LABELS = {"donetsk": "ДОНЕЧЧИНА", "luhansk": "ЛУГАНЩИНА"}
IG_DAILY_POSTS = os.getenv("IG_DAILY_POSTS", "0") == "1"   # щоденні дописи в стрічку Instagram вимкнено
# (9.11.2026): щоб сітка профілю не складалася з однакових мап. Щодня – лише сторіз; у стрічку – тиждень і місяць.
FB_STORIES = os.getenv("FB_STORIES", "1") != "0"  # сторіз у Facebook увімкнено (4.11.2026)
FB_YELLOW_STORIES = os.getenv("FB_YELLOW_STORIES", "1") != "0"  # сторіз на жовтій (вимкнути: "0")
# 25.11.2026 (Юля): на жовтій сторіз стартують одразу в новому дизайні (з мапою, хвиля 2), а не зі старою обкладинкою
FB_YELLOW_STORIES_FROM = os.getenv("FB_YELLOW_STORIES_FROM", "2026-12-07")   # 28.11.2026: перенесено з 30.11 разом із рештою хвилі 2


def _short_places(places: list, n: int = 3) -> str:
    return ", ".join(re.sub(r"\s*\(.*?\)", "", p) for p in places[:n])


def _date_label(d) -> str:
    return f"{d.day} {MONTHS_GEN[d.month - 1]} {d.year}"


def story_blocks_daily(results: dict, names: dict | None = None) -> list[dict]:
    """Сторіз за добу. Назви – ті самі, що на мапі й у текстах (без дужок із селами – з 12.11.2026)."""
    names = names or {}
    blocks = []
    for k in OBLASTS:
        r = results[k]
        nm = names.get(k) or []
        if r["newly_km2"] > 0:
            blocks.append({"label": STORY_LABELS[k], "big": f"{fmt_km2(r['newly_km2'])} км²",
                           "text": "позначено окупованими",
                           "note": (story_near(pick(nm, "occ")) if nm else
                                    f"поблизу: {_short_places(r['newly_places'])}" if r["newly_places"] else "")})
        if r["deocc_km2"] > 0:
            blocks.append({"label": "" if r["newly_km2"] > 0 else STORY_LABELS[k],
                           "big": f"{fmt_km2(r['deocc_km2'])} км²", "text": "позначено деокупованими",
                           "note": (story_near(pick(nm, "deocc") if (isinstance(nm, Names) and nm.both)
                                               or r["newly_km2"] <= 0 else []) if nm else
                                    f"поблизу: {_short_places(r['deocc_places'])}" if r["deocc_places"] else "")})
        if r.get("grey_km2", 0) > 0:
            blocks.append({"label": "" if (r["newly_km2"] > 0 or r["deocc_km2"] > 0) else STORY_LABELS[k],
                           "big": f"{fmt_km2(r['grey_km2'])} км²", "text": "з окупованих – на сіру зону",
                           "note": f"поблизу: {_short_places(r['grey_places'])}" if r["grey_places"] else ""})
    if not blocks:
        blocks.append({"big": "", "text": "Донеччина й Луганщина: за добу на мапі DeepState без змін."})
    else:
        for k in OBLASTS:
            if results[k]["newly_km2"] <= 0 and results[k]["deocc_km2"] <= 0 and not results[k].get("grey_km2"):
                # одним рядком – економить місце (рішення 10.11)
                blocks.append({"label": "", "big": "", "text": f"{OBLASTS[k]['short']} – без змін"})
    return blocks


def story_blocks_summary(kind: str, rows: list[dict]) -> list[dict]:
    word = "тиждень" if kind == "week" else "місяць"
    blocks = []
    dates = [r["date"] for r in rows]
    for k in OBLASTS:
        occ, free = _period_totals(rows, k)
        names = place_names(dates, k)
        nt = lambda xs: ("поблизу: " + " · ".join(xs)) if xs else ""   # noqa: E731
        split = isinstance(names, Names) and names.both
        if occ >= 0.01:
            blocks.append({"label": STORY_LABELS[k], "big": f"{fmt_km2(occ)} км²",
                           "text": f"позначено окупованими за {word}",
                           "note": nt(pick(names, "occ")) if free < 0.01 or split else ""})
        if free >= 0.01:
            blocks.append({"label": "" if occ >= 0.01 else STORY_LABELS[k], "big": f"{fmt_km2(free)} км²",
                           "text": f"позначено деокупованими за {word}", "note": nt(pick(names, "deocc"))})
        if occ < 0.01 and free < 0.01:
            blocks.append({"label": "", "big": "", "text": f"{OBLASTS[k]['short']} – без змін"})
    return blocks


def post_facebook_story(image_path: Path, page_id: str | None = None, label: str = "Facebook") -> None:
    """Публікує картинку як сторіз сторінки Facebook (page_id=None – біла). Помилка не зупиняє бота."""
    page_id, page_token = fb_page_credentials(page_id)
    if not FB_STORIES or not page_id or not page_token or DRY_RUN:
        if DRY_RUN:
            log(f"DRY_RUN – сторіз не публікується ({image_path}).")
        return
    try:
        with image_path.open("rb") as fh:
            up = requests.post(f"{FB_GRAPH}/{page_id}/photos",
                               data={"published": "false", "access_token": page_token},
                               files={"source": fh}, timeout=120).json()
        if "error" in up:
            raise RuntimeError(up["error"].get("message", str(up["error"]))[:300])
        st = requests.post(f"{FB_GRAPH}/{page_id}/photo_stories",
                           data={"photo_id": up["id"], "access_token": page_token}, timeout=60).json()
        if "error" in st:
            raise RuntimeError(st["error"].get("message", str(st["error"]))[:300])
        log(f"Сторіз ({label}) опубліковано: {st.get('post_id')}")
    except Exception as e:  # noqa: BLE001
        log(f"Сторіз ({label}): помилка – {e}")
        alert(f"Сторіз ({label}) не опубліковано: {e}")


def _period_label(start: str, end: str) -> str:
    a, b = datetime.fromisoformat(start).date(), datetime.fromisoformat(end).date()
    if a.month == b.month and a.year == b.year:
        return f"{a.day}–{b.day} {MONTHS_GEN[b.month - 1]} {b.year}"
    return f"{a.day} {MONTHS_GEN[a.month - 1]} – {b.day} {MONTHS_GEN[b.month - 1]} {b.year}"


STORY_FOOTERS = {  # підвал сторіз: заклик повертатися (посилання в сторіз не клікабельні)
    "day": ("Нові зміни на мапі DeepState", "щоранку о 8:00"),
    "week": ("Підсумки тижня", "щопонеділка"),
    "month": ("Підсумки місяця", "на початку кожного місяця"),
}


def send_tg_story_image(img: Path) -> None:
    """Сторіз у Telegram-каналі бот сам опублікувати не може – надсилає картинку в гілку «Рілзи»."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if not token or not chat_id or DRY_RUN:
        return
    try:
        with img.open("rb") as fh:
            tg("sendPhoto", token, {"chat_id": chat_id, "message_thread_id": THREAD_TIKTOK,
                                    "caption": "📱 Для сторіз у Telegram-каналі @acmc_ua (вручну)"}, {"photo": fh})
    except Exception as e:  # noqa: BLE001
        log(f"Картинка для сторіз Telegram: {e}")


def make_and_post_story(cover: Path, date_label: str, blocks: list[dict], kind: str = "day",
                        map_img: Path | None = None) -> None:
    fb_ok = FB_STORIES and os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    if not fb_ok and kind == "day" and not os.getenv("STORY_PREVIEW"):
        return
    try:
        from story import render_story, render_story_map
        foot, handle = STORY_FOOTERS.get(kind, STORY_FOOTERS["day"])
        if map_img and Path(map_img).exists():   # хвиля 2: щоденна сторіз – з мапою
            out = render_story_map(Path(map_img), date_label, DATA / "story.jpg", footer=foot, handle=handle)
        else:
            out = render_story(cover, date_label, blocks, DATA / "story.jpg", footer=foot, handle=handle)
        if os.getenv("STORY_PREVIEW"):
            return
        # 25.11.2026 (Юля): сторіз у Telegram-каналі не публікуємо – картинку в «Рілзи» більше не шлемо
        if kind in ("week", "month") and os.getenv("TG_STORY_IMAGE", "0") == "1":
            send_tg_story_image(out)
        if not fb_ok:
            return
        post_facebook_story(out)
        # 25.11.2026 (Юля): сторіз і на жовтій сторінці – щодня, і в тихі дні (дописи в стрічку там – лише в дні змін)
        if FB_YELLOW_STORIES and datetime.now(KYIV).strftime("%Y-%m-%d") >= FB_YELLOW_STORIES_FROM:
            post_facebook_story(out, FB_YELLOW_PAGE_ID, "жовта FB")
        ig_api.post_story(FB_GRAPH, *fb_page_credentials(), out, log, alert, DRY_RUN)
    except Exception as e:  # noqa: BLE001
        log(f"Не вдалося зробити сторіз: {e}")


# ============================ TIKTOK (ручна публікація) ============================
# Раз на тиждень і раз на місяць бот надсилає в службовий чат вертикальні картки й готовий підпис.
# Щодня – лише позначка «⚡ варто опублікувати», якщо зміни великі або біля міста.
TIKTOK_BIG_KM2 = float(os.getenv("TIKTOK_BIG_KM2", "10"))
TIKTOK_TAGS = "#Донеччина #DeepState #Україна #мапа"


def _tiktok_tags(places: list[str], luhansk_changed: bool = False, text: str | None = None) -> str:
    """TikTok дозволяє не більше 5 хештегів. #Луганщина – лише коли там справді були зміни,
    щоб не обманювати очікування глядачів, які шукають новини Луганщини.
    text (28.11.2026): лише міста, названі в самому підписі, і в тому ж порядку – інакше в хештеги
    потрапляло, наприклад, #Добропілля, якого немає ні в тексті, ні на мапі."""
    cities = []
    for p in places:
        name = re.sub(r"\s*\(.*?\)", "", p).strip()
        if is_city(p) and name not in cities and (text is None or name in text):
            cities.append(name)
    if text is not None:
        cities.sort(key=text.find)
    base = ["#Донеччина"] + (["#Луганщина"] if luhansk_changed else []) + ["#DeepState"]
    tags = base + ["#" + re.sub(r"[\s'’ʼ-]", "", c) for c in cities[:5 - len(base)]]
    # лише справжні місця біля змін – без «доповнення» іншими містами (рішення 9.11.2026)
    return " ".join(tags[:5])


def _rows_places(rows: list[dict]) -> list[str]:
    out = []
    for r in rows:
        for k in OBLASTS:
            for col in (f"{k}_newly_places", f"{k}_deoccupied_places", f"{k}_penetration_cities"):
                out += [x.strip() for x in (r.get(col) or "").split(";") if x.strip()]
    return out


def _rows_luhansk_changed(rows: list[dict]) -> bool:
    return any(_f(r.get("luhansk_newly_occupied_km2")) or _f(r.get("luhansk_deoccupied_km2")) for r in rows)


def _change_areas(rows: list[dict], key: str = "donetsk") -> list[str]:
    """Окремі ділянки змін за період (кожна доба – своя ділянка), від більшої до меншої.
    Для кожної – головний населений пункт: місто, якщо є, інакше перший у списку."""
    areas: dict[str, float] = {}
    for r in rows:
        km = _f(r.get(f"{key}_newly_occupied_km2")) + _f(r.get(f"{key}_deoccupied_km2"))
        ps = [p.strip() for p in ((r.get(f"{key}_newly_places") or "") + ";" + (r.get(f"{key}_deoccupied_places") or "")).split(";")
              if p.strip()]
        if km <= 0 or not ps:
            continue
        cities = [p for p in ps if is_city(p)]
        lead = _nearest_city(r.get("date", ""), key) or re.sub(r"\s*\(.*?\)", "", (cities or ps)[0]).strip()
        areas[lead] = areas.get(lead, 0) + km
    return sorted(areas, key=areas.get, reverse=True)


_CITY_POINTS: list | None = None


def _nearest_city(day: str, key: str = "donetsk", max_km: float = 20.0) -> str | None:
    """Найближче місто до ділянки змін цього дня (якщо ближче за max_km) – читачам воно знайоміше за село."""
    global _CITY_POINTS
    try:
        from shapely.geometry import shape
        from shapely.ops import nearest_points, unary_union
        f = CHANGES_DIR / f"{day}.geojson"
        if not f.exists():
            return None
        geoms = [shape(x["geometry"]) for x in json.loads(f.read_text())["features"]
                 if x["properties"].get("oblast") == key]
        if not geoms:
            return None
        g = unary_union(geoms)
        if _CITY_POINTS is None:
            feats = json.loads((DATA / "reference" / "settlements.geojson").read_text())["features"]
            _CITY_POINTS = [(x["properties"]["ADM4_UA"], shape(x["geometry"]).centroid) for x in feats
                            if is_city(x["properties"]["ADM4_UA"], x["properties"].get("ADM2_UA"))]
        k = math.cos(math.radians(g.centroid.y))
        best = None
        for name, pt in _CITY_POINTS:
            a, b = nearest_points(g, pt)
            dkm = math.hypot((a.x - b.x) * k, a.y - b.y) * 111
            if dkm <= max_km and (best is None or dkm < best[0]):
                best = (dkm, name)
        return best[1] if best else None
    except Exception:  # noqa: BLE001
        return None


def _nearest_city_geom(g, max_km: float = 20.0) -> str | None:
    """Найближче місто до геометрії (у межах max_km)."""
    global _CITY_POINTS
    from shapely.geometry import shape
    from shapely.ops import nearest_points
    if _CITY_POINTS is None:
        feats = json.loads((DATA / "reference" / "settlements.geojson").read_text())["features"]
        _CITY_POINTS = [(x["properties"]["ADM4_UA"], shape(x["geometry"]).centroid) for x in feats
                        if is_city(x["properties"]["ADM4_UA"], x["properties"].get("ADM2_UA"))]
    k = math.cos(math.radians(g.centroid.y))
    c = g.centroid
    cands = []
    for name, pt in _CITY_POINTS:
        a, b = nearest_points(g, pt)
        dkm = math.hypot((a.x - b.x) * k, a.y - b.y) * 111
        if dkm <= max_km:
            cands.append((round(dkm), math.hypot((c.x - pt.x) * k, c.y - pt.y), name))   # нічия → ближче до центру
    return min(cands)[2] if cands else None


_ALL_POINTS: list | None = None


def _nearest_settlement_geom(g) -> str | None:
    """Найближчий населений пункт будь-якого розміру (з тієї ж області)."""
    global _ALL_POINTS
    from shapely.geometry import shape
    if _ALL_POINTS is None:
        feats = json.loads((DATA / "reference" / "settlements.geojson").read_text())["features"]
        _ALL_POINTS = [(x["properties"]["ADM4_UA"], shape(x["geometry"]).centroid, x["properties"]["ADM4_PCODE"])
                       for x in feats]
    k = math.cos(math.radians(g.centroid.y))
    c = g.centroid
    best = min(_ALL_POINTS, key=lambda t: (g.distance(t[1]), math.hypot((c.x - t[1].x) * k, c.y - t[1].y)))
    _NAME_PCODE[best[0]] = best[2]   # щоб знати громаду саме цього пункту (однакових назв багато)
    return best[0]

# ---------------- хвиля «назви» (28.12.2026, прев'ю 23.12) ----------------
# Межі міст у довіднику немає (лише точки-центри), тому «в межах міста» – наближено: радіус міста від центру
# (приблизно за площею забудови) + 1 км (рішення Юлі 9.12: місто, якщо ділянка в межах міста або ≤1 км від краю).
CITY_RADIUS_KM = {"Краматорськ": 5.5, "Слов'янськ": 5.0, "Бахмут": 4.5, "Костянтинівка": 4.5, "Дружківка": 4.0,
                  "Покровськ": 4.0, "Мирноград": 3.5, "Торецьк": 3.5, "Добропілля": 3.0, "Авдіївка": 3.0,
                  "Лиман": 3.0, "Селидове": 2.5, "Курахове": 2.5, "Часів Яр": 2.5, "Новогродівка": 2.5,
                  "Білицьке": 2.0, "Родинське": 1.5, "Сіверськ": 2.0, "Соледар": 2.0, "Світлодарськ": 2.0,
                  "Вугледар": 1.5, "Українськ": 1.5, "Гірник": 1.5, "Залізне": 1.5, "Миколаївка": 2.0,
                  "Святогірськ": 1.5, "Красногорівка": 2.0, "Мар'їнка": 2.0, "Кремінна": 2.5, "Сєвєродонецьк": 5.0,
                  "Лисичанськ": 5.0, "Рубіжне": 3.5, "Попасна": 2.5, "Гірське": 2.0, "Золоте": 2.0, "Привілля": 1.5}
CITY_RADIUS_DEFAULT_KM = 1.5
W5_NEAR: dict[str, list[str]] = {}   # головна назва → найближчі села, які вона замінила (підписуємо дрібно)
CITY_EDGE_KM = 1.0
# села-тезки великих міст: у текстах – з громадою в дужках, щоб не подумали про обласний центр (1.12: «Запоріжжя»)
NAMESAKES = {"Запоріжжя", "Ялта", "Одеса", "Херсон", "Харків", "Київ", "Полтава", "Суми", "Миколаїв",
             "Дніпро", "Житомир", "Чернігів", "Луганськ", "Донецьк", "Маріуполь", "Олександрія"}


def _city_on_edge(g) -> str | None:
    """Місто, якщо ділянка в його межах або не далі 1 км від краю (наближено радіусом)."""
    global _CITY_POINTS
    from shapely.geometry import shape
    if _CITY_POINTS is None:
        feats = json.loads((DATA / "reference" / "settlements.geojson").read_text())["features"]
        _CITY_POINTS = [(x["properties"]["ADM4_UA"], shape(x["geometry"]).centroid) for x in feats
                        if is_city(x["properties"]["ADM4_UA"], x["properties"].get("ADM2_UA"))]
    from shapely.ops import nearest_points
    k = math.cos(math.radians(g.centroid.y))
    best = None
    for name, pt in _CITY_POINTS:
        a, b = nearest_points(g, pt)
        dkm = math.hypot((a.x - b.x) * k, a.y - b.y) * 111
        lim = CITY_RADIUS_KM.get(name, CITY_RADIUS_DEFAULT_KM) + CITY_EDGE_KM
        if dkm <= lim and (best is None or dkm < best[0]):
            best = (dkm, name)
    return best[1] if best else None


def _hromada_center_inside(g) -> str | None:
    """Якщо в ділянці ≥2 населені пункти і серед них центр громади (код КАТОТТГ …001) – центр громади."""
    global _ALL_POINTS
    _nearest_settlement_geom(g)   # завантажує _ALL_POINTS
    inside = [(n, pt, pc) for n, pt, pc in _ALL_POINTS if g.contains(pt)]
    if len(inside) < 2:
        return None
    centers = [t for t in inside if t[2].endswith("001")]
    if not centers:
        return None
    n, _pt, pc = centers[0]
    _NAME_PCODE[n] = pc
    return n


def _main_name_w5(g) -> str | None:
    """Головна назва ділянки за правилами хвилі «назви»: місто на околиці → центр громади → (далі як було)."""
    try:
        return _city_on_edge(g) or _hromada_center_inside(g)
    except Exception as e:  # noqa: BLE001
        log(f"Назви (хвиля «назви»): {e}")
        return None


def disamb(name: str) -> str:
    """Тезка великого міста – з громадою в дужках (лише якщо хвиля «назви» увімкнена)."""
    if WAVE5 and name in NAMESAKES:
        h = hromada_of(name)
        if h:
            return f"{name} ({h})"
    return name


_NAME_PCODE: dict[str, str] = {}
_HROMADAS: dict[str, str] | None = None


def hromada_of(name: str) -> str | None:
    """Громада населеного пункту, обраного як найближчий (за кодом КАТОТТГ; дані – KSE Loc Data Hub, MIT)."""
    global _HROMADAS
    pc = _NAME_PCODE.get(name)
    if not pc:
        return None
    if _HROMADAS is None:
        try:
            _HROMADAS = json.loads((DATA / "reference" / "hromadas.json").read_text())
        except Exception:  # noqa: BLE001
            _HROMADAS = {}
    h = _HROMADAS.get(pc[:9])
    return f"{h} громада" if h else None


_VOWELS = "аеєиіїоуюяАЕЄИІЇОУЮЯ"


def join_and(names: list[str]) -> str:
    """«A», «A й B», «A, B і C»: «й» – після голосного перед приголосним, інакше «і» (милозвучність, 22.11.2026)."""
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    a, b = names[-2], names[-1]
    conj = " й " if a[-1] in _VOWELS and b[0] not in _VOWELS else " і "
    return ", ".join(names[:-1]) + conj + b


def story_near(names: list[str]) -> str:
    """Telegram (добові) і сторіз: до села – громада в дужках, один раз на групу (рішення Юлі 16 і 18.11.2026):
    «поблизу: Василівка й Матяшеве (Криворізька громада), Русин Яр (Костянтинівська громада)».
    Села групуємо за громадою (порядок – як у списку), міста – без громади."""
    if not names:
        return ""
    groups: list[tuple[str | None, list[str]]] = []
    for n in names:
        h = None if is_city(n) else hromada_of(n)
        g = next((g for g in groups if h and g[0] == h), None)
        if g:
            g[1].append(n)
        else:
            groups.append((h, [n]))
    return "поблизу: " + ", ".join(join_and(ns) + (f" ({h})" if h else "") for h, ns in groups)



MERGE_KM = 3.0     # ділянки, ближчі за 3 км, – одне місце й одна назва (12.11.2026; до того ~5 км)
MENTION_KM = 5.0   # назва з повідомлення DeepState – лише якщо пункт не далі 5 км від змін


def _mentioned_names(dates: list[str], parts: list, text: str | None = None) -> list[tuple[str, object]]:
    """Населені пункти, які DeepState назвав у своїх повідомленнях за ці дні, – лише ті, що в межах
    MENTION_KM (5 км) від наших ділянок (щоб не зачепити тезку деінде). Порядок – як у повідомленнях.
    Рішення 12.11.2026: показуємо їх окремим рядком лише в Telegram, у графіку не додаємо."""
    global _ALL_POINTS
    try:
        if text is None:   # при публікації текст передаємо напряму – в історії доби ще немає
            rows = [r for r in read_history() if r.get("date") in set(dates)]
            text = " ".join(r.get("messages") or "" for r in rows)
        if not text.strip() or not parts:
            return []
        from shapely.geometry import shape
        from shapely.ops import unary_union
        if _ALL_POINTS is None:
            feats = json.loads((DATA / "reference" / "settlements.geojson").read_text())["features"]
            _ALL_POINTS = [(x["properties"]["ADM4_UA"], shape(x["geometry"]).centroid, x["properties"]["ADM4_PCODE"])
                           for x in feats]
        u = unary_union(parts)
        k = math.cos(math.radians(u.centroid.y))
        found = []
        for name, pt, *_ in _ALL_POINTS:
            if u.distance(pt) * 111 * max(k, 0.5) > MENTION_KM:   # запобіжник 12.11: лише справді поруч
                continue
            def word_rx(w: str) -> str:
                # відмінки: Костянтинівк-и / Костянтинівц-і, Червон-ого, Русин-ого Яр-у
                stem = w[:-1] if len(w) > 3 and w[-1] in "аяеоиіїуюь" else w
                alts = [re.escape(stem)]
                if w.endswith("ка") and len(w) > 4:
                    alts.append(re.escape(w[:-2] + "ц"))
                if WAVE5 and len(w) > 4 and w[-2:] in ("ів", "їв"):   # 22.12: Кучерів → Кучерового, Часів → Часового
                    alts.append(re.escape(w[:-2] + ("ов" if w[-2] == "і" else "оєв")))
                return "(?:" + "|".join(alts) + r")\w{0,3}"
            rx = r"(?<![\w'’ʼ])" + r"\s+".join(word_rx(w) for w in name.split()) + r"(?![\w'’ʼ])"
            pos = [m.start() for m in re.finditer(rx, text)]
            if pos:
                found.append((min(pos), u.distance(pt), name, pt))
        out, seen = [], set()
        for _, _, name, pt in sorted(found, key=lambda t: (t[0], t[1])):   # 4.12: без порівняння Point
            if name not in seen:
                seen.add(name)
                out.append((name, pt))
        return out
    except Exception as e:  # noqa: BLE001
        log(f"Назви з повідомлень DeepState: {e}")
        return []


def deepstate_mentioned(dates: list[str], key: str = "donetsk", skip: list | None = None,
                        text: str | None = None) -> list[str]:
    """Для окремого рядка в Telegram (рішення 12.11.2026): населені пункти, які DeepState назвав у
    повідомленнях за добу і які не далі 5 км від наших змін у цій області. Без тих, що вже є в
    головних назвах (skip). Далекі від змін назви сюди не потрапляють – вони й так є в самих
    повідомленнях DeepState у кінці поста."""
    try:
        import change_map
        from shapely.ops import unary_union
        files = [CHANGES_DIR / f"{d}.geojson" for d in dates]
        red, blue, _ = change_map._timeline(change_map._load_steps(files, key))
        geoms = [g for g in (red, blue) if g is not None]
        if not geoms:
            return []
        u = unary_union(geoms)
        parts = [p for p in getattr(u, "geoms", [u]) if not p.is_empty]
        skip = set(skip or [])
        return [nm for nm, _ in _mentioned_names(dates, parts, text) if nm not in skip]
    except Exception as e:  # noqa: BLE001
        log(f"Згадані DeepState пункти: {e}")
        return []


class Names(list):
    """Список назв (усі – для заголовка мапи) + ті самі назви окремо за напрямком:
    .occ – біля ділянок, позначених окупованими, .deocc – деокупованими (рішення 10.11:
    коли є обидва напрямки, назви не змішуємо, щоб було видно, де що)."""
    occ: list = []
    deocc: list = []

    @property
    def both(self) -> bool:
        return bool(self.occ) and bool(self.deocc)



_MSG_STOP = {"Ворог", "ЗСУ", "Сили", "Оборони", "Росія", "Російські", "Окупанти", "Також", "Українські",
             "Україна", "України", "DeepState", "Донеччина", "Донеччині", "Донеччини", "Луганщина", "Луганщині",
             "Луганщини", "Донецька", "Донецькій", "Луганська", "Луганській", "Мапу", "Мапа", "Оновлено"}


def _name_rx(name: str) -> str:
    def word_rx(w: str) -> str:
        stem = w[:-1] if len(w) > 3 and w[-1] in "аяеоиіїуюь" else w
        alts = [re.escape(stem)]
        if w.endswith("ка") and len(w) > 4:
            alts.append(re.escape(w[:-2] + "ц"))
        return "(?:" + "|".join(alts) + r")\w{0,3}"
    return r"(?<![\w'’ʼ])" + r"\s+".join(word_rx(w) for w in name.split()) + r"(?![\w'’ʼ])"


def localize_messages(messages: list[dict], date: str, results: dict) -> list[dict]:
    """Рішення Юлі 16.11.2026 (випадок «Вільне та Петропавлівка»):
    • повідомлення DeepState беремо, лише якщо назва з нього – це пункт поруч (≤5 км) із ділянкою, позначеною
      на нашій мапі за цю добу (назва + місце, а не лише назва: тезок по Україні багато);
    • якщо в повідомленні лише наші пункти – цитуємо дослівно;
    • якщо там є й інші назви (інша область, тезка далеко) – НЕ цитуємо, а переказуємо власним рядком лише
      з нашими пунктами: «DeepState повідомив про просування ворога поблизу: Вільне.» – щоб жителі
      донецької Петропавлівки не вирішили, що це про них;
    • у дні без змін на мапі (нема з чим звірити) – лише повідомлення, де прямо названо Донеччину/Луганщину."""
    out = []
    try:
        import change_map
        from shapely.ops import unary_union
        zones = {}
        for key in OBLASTS:
            red, blue, _ = change_map._timeline(change_map._load_steps([CHANGES_DIR / f"{date}.geojson"], key))
            geoms = [g for g in (red, blue) if g is not None]
            if geoms:
                u = unary_union(geoms)
                zones[key] = [p for p in getattr(u, "geoms", [u]) if not p.is_empty]
    except Exception as e:  # noqa: BLE001
        log(f"Повідомлення DeepState: не вдалося звірити з мапою – {e}")
        zones = {}
    for m in messages:
        text = m["text"]
        near = []   # (ключ області, назва)
        for key, parts in zones.items():
            near += [(key, nm) for nm, _ in _mentioned_names([date], parts, text)]
        if not near:
            if not zones and re.search(r"Донеччин|Луганщин|Донецьк\w* обл|Луганськ\w* обл", text):
                out.append(m)   # змін на мапі нема – лишаємо лише явно «наші» повідомлення
            else:
                log(f"Повідомлення {m['time']:%d.%m %H:%M} пропущено: назви не біля наших змін на мапі")
            continue
        covered = [(mt.start(), mt.end()) for _, nm in near for mt in re.finditer(_name_rx(nm), text)]
        foreign = []
        for mt in re.finditer(r"(?<![\w'’ʼ])[А-ЯІЇЄҐ][а-яіїєґ'’ʼ-]{2,}", text):
            w = mt.group(0)
            if w in _MSG_STOP or any(a <= mt.start() < b for a, b in covered):
                continue
            if mt.start() == 0 or text[max(0, mt.start() - 2):mt.start()].strip() in (".", "!", "?", ":"):
                continue   # перше слово речення
            foreign.append(w)
        if not foreign:
            out.append(m)
            continue
        keys = {k for k, _ in near}
        occ = any(results.get(k, {}).get("newly_km2", 0) > 0 for k in keys)
        de = any(results.get(k, {}).get("deocc_km2", 0) > 0 for k in keys)
        what = ("про просування ворога" if occ and not de else "про деокупацію" if de and not occ else "про зміни")
        names = list(dict.fromkeys(nm for _, nm in near))
        log(f"Повідомлення {m['time']:%d.%m %H:%M}: є назви не з наших змін ({', '.join(foreign)}) – переказуємо")
        out.append({**m, "text": f"Повідомлено {what} поблизу: {', '.join(names)}.", "retold": True})
    return out

FRONT_NEAR_KM = 15   # 1.01.2027: тезки (Водяне, Устинівка) – за 26–130 км від сірої зони; справжні пункти фронту – до ~5 км


def crosscheck_messages(raw: list[dict], used: list[dict], results: dict, date: str, places: list,
                        grey: dict | None = None, oblasts: dict | None = None,
                        front_zone=None) -> tuple[list, list]:
    """Звірка мапи з повідомленнями DeepState (хвиля 2, увімкнено 3.12.2026). Внутрішня – читачі не бачать.
    ⚠️ warn: DeepState написав про нашу область, а біля названого пункту за добу змін на мапі немає
       (може означати, що мапа оновиться пізніше або ми не так зіставили назву) – одразу в гілку «DeepState».
    ℹ️ info: на мапі є ділянка від 0,3 км², а в повідомленнях DeepState про неї нічого – раз на тиждень."""
    warn, info = [], []
    used_ids = {m["id"] for m in used}
    # 4.12.2026: будь-яка зміна поруч пояснює повідомлення – і окупація/деокупація, і сіра зона
    # (нова, зникла, з окупованих у сіру). Інакше «зачистка поблизу Добропілля» (сіра зона зменшилась) – хибна ⚠️.
    changed = []
    for key in OBLASTS:
        r = results.get(key, {})
        for kind in ("newly", "deocc", "grey"):
            changed += list(r.get(f"{kind}_polys") or [])
        g = (grey or {}).get(key, {})
        changed += list(g.get("added_polys") or []) + list(g.get("gone_polys") or [])
    for m in raw:
        if m["id"] in used_ids:
            continue
        # лише якщо в тексті справді наш пункт (повна назва в межах області), а не збіг основи слова:
        # 4.12 «Козачої Лопані» (Харківщина) за основою «Козач…» потрапило в Луганщину
        if oblasts and not any(_mentioned_names([date], [poly], m["text"]) for poly in oblasts.values()):
            log(f"Звірка: {m['time']:%d.%m %H:%M} – назва не з наших областей, пропускаю")
            continue
        if oblasts and front_zone is not None and not front_zone.is_empty:
            ours = [pt for poly in oblasts.values() for _, pt in _mentioned_names([date], [poly], m["text"])]
            if ours and all(front_zone.distance(pt) * 111 * 0.67 > FRONT_NEAR_KM for pt in ours):
                log(f"Звірка: {m['time']:%d.%m %H:%M} – наші назви далеко від фронту (тезки з іншої області), пропускаю")
                continue
        if changed and _mentioned_names([date], changed, m["text"]):
            continue
        q = m["text"] if len(m["text"]) <= 400 else m["text"][:400].rsplit(" ", 1)[0] + "…"   # 1.01.2027: без «…» зникала остання назва
        warn.append(f"{m['time']:%d.%m %H:%M} DeepState: «{q}» – а біля названих пунктів за добу змін на мапі немає.")
    try:
        import change_map
        from shapely.ops import unary_union
        for key, cfg in OBLASTS.items():
            red, blue, _ = change_map._timeline(change_map._load_steps([CHANGES_DIR / f"{date}.geojson"], key))
            for kind, g in (("окупованими", red), ("деокупованими", blue)):
                if g is None or g.is_empty:
                    continue
                u = unary_union(g)
                for part in [p for p in getattr(u, "geoms", [u]) if not p.is_empty]:
                    km2 = area_km2(part)
                    if km2 < 0.3:
                        continue
                    if any(_mentioned_names([date], [part], m["text"]) for m in raw):
                        continue
                    near = nearest_places([part], places, cfg["name_ua"])[:2]
                    info.append(f"{date[8:10]}.{date[5:7]}: " + f"{km2:.2f}".replace(".", ",") + f" км² позначено {kind} біля "
                                f"{', '.join(near) or cfg['name_ua']} – у повідомленнях DeepState про це нічого.")
    except Exception as e:  # noqa: BLE001
        log(f"Звірка з повідомленнями: не вдалося перевірити ділянки – {e}")
    return warn, info


def send_crosscheck(warn: list, info_week: list, today: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    parts = []
    if warn:
        parts.append("⚠️ Звірка з повідомленнями DeepState (внутрішнє, читачі не бачать):\n" + "\n".join(f"• {w}" for w in warn))
    if info_week:
        parts.append("ℹ️ Звірка за тиждень – ділянки без повідомлень DeepState (це нормально, DeepState пише не про все):\n"
                     + "\n".join(f"• {w}" for w in info_week[:15]))
    if not parts:
        return
    log("Звірка: " + " | ".join(parts)[:400])
    if DRY_RUN or not token or not chat_id:
        return
    try:
        tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_TESTS,
                                  "text": "\n\n".join(parts)[:4000], "disable_notification": True})
    except Exception as e:  # noqa: BLE001
        log(f"Звірка: не вдалося надіслати – {e}")


def pick(nm, which: str) -> list:
    """Назви для рядка про окупацію (which="occ") чи деокупацію ("deocc"). Якщо за період був лише
    один напрямок – повний список, як і раніше."""
    if isinstance(nm, Names) and nm.both:
        return list(getattr(nm, which))
    return list(nm or [])


def place_names(dates: list[str], key: str = "donetsk", n: int | None = None) -> list[str]:
    """ЄДИНИЙ список назв для всіх місць (перший кадр, заголовок мапи, останній кадр, сторіз).
    Беремо лише те, що лишилося на кінець періоду (без «позначили й зняли»). Ділянки, ближчі одна
    до одної ніж 3 км (MERGE_KM), – одне місце й одна назва (щоб «Добропілля · Білицьке» не займали два місця);
    назва – місто в межах 10 км, інакше найближчий населений пункт; до чотирьох найбільших за площею,
    перелічені зліва направо, як людина читає мапу (рішення 10.11)."""
    try:
        import change_map
        files = [CHANGES_DIR / f"{d}.geojson" for d in dates]
        red, blue, _ = change_map._timeline(change_map._load_steps(files, key))
        if WAVE3 and blue is not None:   # 9.12 (6а): «з окупованих на сіру зону» – не деокупація, назви не даємо
            blue, _grey = change_map._split(blue, change_map._grey_changes(files, key))   # (тиждень 7.12: «Білицьке»)
        geoms = [g for g in (red, blue) if g is not None]
        if not geoms:
            return []
        from shapely.ops import unary_union
        u = unary_union(geoms)
        parts = [p for p in getattr(u, "geoms", [u]) if not p.is_empty]
        # групуємо ділянки, ближчі за MERGE_KM одна до одної (справжні км, а не градуси).
        # 12.11.2026: було ~5 км – ділянка біля Часового Яру за 4,4 км «злилася» з Костянтинівкою й лишилася
        # без назви; тепер 3 км (рішення Юлі: по одній назві на кожну ділянку)
        from shapely.affinity import scale as _scale
        _k = math.cos(math.radians(u.centroid.y))
        km = {id(p): _scale(p, xfact=111.32 * _k, yfact=110.57, origin=(0, 0)) for p in parts}
        clusters: list[list] = []
        for p in parts:
            # 18.11.2026 (Юля): у ДОБОВИХ зливаємо лише майже суміжні ділянки (<1 км) – дві ділянки за 1,6 км
            # (Матяшеве / Василівка) злилися, і більша лишилася без назви
            _mk = 1.0 if len(dates) == 1 else MERGE_KM
            hit = [c for c in clusters if any(km[id(p)].distance(km[id(q)]) < _mk for q in c)]
            merged = [p] + [q for c in hit for q in c]
            clusters = [c for c in clusters if c not in hit] + [merged]
        parts = [unary_union(c) for c in clusters]
        score: dict[str, float] = {}
        west: dict[str, float] = {}        # довгота – щоб перелічувати зліва направо, як читають мапу
        side: dict[str, set] = {}          # біля якої ділянки назва: окупованої, деокупованої чи обох
        part_name: list[tuple[str, object]] = []
        for g in parts:
            # ЩОДЕННА мапа/текст (одна дата): найближчий населений пункт – той, що видно біля ділянки
            # (рішення Юлі 16.11.2026: текст «поблизу: Білицьке», а пляма біля «Вільне» – розбіжність;
            # міста лишаються на мапі як орієнтир). Тижневі/місячні – як було: місто в межах 10 км,
            # інакше найближчий пункт (рішення 9.11.2026)
            if len(dates) == 1:
                name = (_main_name_w5(g) if WAVE5 else None) or _nearest_settlement_geom(g)
                if WAVE5:   # 22.12 (Юля): найближче село, яке замінили містом / центром громади, лишаємо на мапі звичайним підписом
                    _near0 = _nearest_settlement_geom(g)
                    if _near0 and _near0 != name:
                        W5_NEAR.setdefault(name, []).append(_near0)
            else:
                name = (_nearest_city_geom(g, max_km=10.0) or (_hromada_center_inside(g) if WAVE5 else None)
                        or _nearest_settlement_geom(g))
            if name:
                part_name.append((name, g))
                score[name] = score.get(name, 0) + g.area
                west[name] = min(west.get(name, 999), g.centroid.x)
                if red is not None and g.intersection(red).area > 0:
                    side.setdefault(name, set()).add("occ")
                if blue is not None and g.intersection(blue).area > 0:
                    side.setdefault(name, set()).add("deocc")
        top = sorted(score, key=score.get, reverse=True)[:n or NAMES_MAX]   # ЯКІ назви – за площею змін
        ordered = sorted(top, key=lambda nm: west[nm])             # ПОРЯДОК – зліва направо (рішення 10.11)
        # назви з повідомлень DeepState сюди НЕ додаємо (рішення 12.11.2026): сторіз, шортси й Threads
        # не безрозмірні – тут лише головна назва кожної ділянки; згадані DeepState пункти йдуть
        # окремим рядком тільки в Telegram (див. deepstate_mentioned і build_text)
        out = Names(ordered)
        out.by_area = sorted(score, key=score.get, reverse=True)   # 28.11.2026: для шапки – 3 найбільші
        out.occ = [x for x in out if "occ" in side.get(x, ())]
        out.deocc = [x for x in out if "deocc" in side.get(x, ())]
        return out
    except Exception as e:  # noqa: BLE001
        log(f"Назви ділянок: {e}")
        return []


WAVE2 = os.getenv("WAVE2", "0") == "1"   # хвиля 2: вмикаємо після погодження Юлею прев'ю (5.12.2026)
WAVE4 = os.getenv("WAVE4", "0") == "1"   # хвиля 21.12 (прев'ю 17.12): підписи Reels ≤400, одна сума, шапка, мінімапа, чернетка 7:30
WAVE5 = os.getenv("WAVE5", "0") == "1"   # хвиля «назви» 28.12 (прев'ю 23.12): центр громади, місто на околиці, тезки, сторіз усі мапи, звірка, плейлист
WAVE6 = os.getenv("WAVE6", "0") == "1"   # міні-хвиля 4.01 (прев'ю 30.12): мапи за ділянками, заклики FB, перший кадр відео, підпис жовтої Reels ≤200
WAVE3 = os.getenv("WAVE3", "0") == "1"   # хвиля 14.12 (прев'ю 10.12): сторіз мапою, спершу деокупація, назви лише з деокупованого, хештеги Reels


def quiet_day_map(day: str, out_name: str = "map_day.jpg") -> Path | None:
    """Хвиля 2 (погоджено 28.11): у день без змін – мапа всієї Донеччини замість чорної обкладинки
    (макет 24.11.2026). Квадрат – Telegram, 4:5 – Threads і сторіз."""
    try:
        import change_map
        from shapely.geometry import shape
        obl = json.loads((DATA / "reference" / "oblasts.geojson").read_text())
        dn = next(shape(f["geometry"]) for f in obl["features"] if f["properties"]["adm1_pcode"] == "UA14")
        sub = f"Без змін за добу, {fmt_date(day)}"
        intro = "Донеччина й Луганщина на мапі DeepState"
        dl = f"за добу, {fmt_date(day)}"
        change_map.render([], DATA / out_name.replace(".jpg", "_45.jpg"), "", "Без змін", height=1350,
                          frame_override=dn, vhead=True, intro=intro, vnum=48, date_line=dl)
        change_map.render([], DATA / out_name.replace(".jpg", "_story.jpg"), "", "Без змін", height=1450,
                          frame_override=dn, vhead=True, intro=intro, vnum=52, date_line=dl)
        return change_map.render([], DATA / out_name, "", "Без змін", frame_override=dn, vhead=True, intro=intro,
                                 vnum=48, date_line=dl)
    except Exception as e:  # noqa: BLE001
        log(f"Мапа тихого дня: не вдалося – {e}")
        return None


def quiet_period_map(kind: str, date_line: str) -> Path | None:
    """9.12 (п. 3, хвиля 14.12): тиждень / місяць без змін – та сама мапа «Без змін», що в тихий день
    (уся Донеччина, без мінімапи), лише з періодом. Квадрат – Telegram, 4:5 – Threads і жовта, _story – сторіз."""
    try:
        import change_map
        from shapely.geometry import shape
        obl = json.loads((DATA / "reference" / "oblasts.geojson").read_text())
        dn = next(shape(f["geometry"]) for f in obl["features"] if f["properties"]["adm1_pcode"] == "UA14")
        intro, name = "Донеччина й Луганщина на мапі DeepState", f"map_{kind}.jpg"
        for suf, h, vn in (("_45", 1350, 48), ("_story", 1450, 52)):
            change_map.render([], DATA / name.replace(".jpg", f"{suf}.jpg"), "", "Без змін", height=h,
                              frame_override=dn, vhead=True, intro=intro, vnum=vn, date_line=date_line)
        return change_map.render([], DATA / name, "", "Без змін", frame_override=dn, vhead=True, intro=intro,
                                 vnum=48, date_line=date_line)
    except Exception as e:  # noqa: BLE001
        log(f"Мапа періоду без змін: не вдалося – {e}")
        return None


def period_quiet(rows: list[dict]) -> bool:
    """За період на мапі нічого не змінилося (ні окупації, ні деокупації, ні «з окупованих на сіру»)."""
    return all(not _f(r[f"{k}_newly_occupied_km2"]) and not _f(r[f"{k}_deoccupied_km2"]) and not _f(r.get(f"{k}_to_grey_km2"))
               for r in rows for k in OBLASTS)


def split_period(sub: str) -> tuple[str, str | None]:
    """Хвиля 2 (Юля 5.12): період – окремим рядком над цифрою на всіх картках.
    «119,52 км² позначено деокупованими за добу, 5 грудня 2026» → («119,52 км² позначено деокупованими»,
    «за добу, 5 грудня 2026»); так само «за тиждень, 23–30 листопада 2026» і «за листопад 2026»."""
    m = re.search(r"\s+(за (?:добу|тиждень)(?:,.*)?|за [а-яіїєґ]+ 20\d\d)$", sub)
    return (sub[:m.start()].rstrip(), m.group(1)) if m else (sub, None)


def pic_title(title: str, pn, dates: list[str]) -> str:
    """Хвиля 2: у шапці мапи-картинки – 3 пункти з найбільшою площею змін (як у відео) і «та ще N на мапі»;
    на самій мапі підписані всі. Обидва напрямки – хоча б одна блакитна назва серед трьох."""
    if not pn or not title.startswith("Поблизу: ") or len(pn) <= 3:
        return title
    rank = getattr(pn, "by_area", None) or list(pn)
    rank = [n for n in rank if n in pn] + [n for n in pn if n not in rank]
    top3 = rank[:3]
    deocc = list(getattr(pn, "deocc", []) or [])
    if deocc and getattr(pn, "both", False) and not any(n in deocc for n in top3):
        top3 = top3[:2] + [n for n in rank if n in deocc][:1]
    top3 = [n for n in pn if n in top3]          # порядок – як на мапі (зліва направо)
    rest = len(pn) - len(top3)
    return "Поблизу: " + " · ".join(top3) + (f" та ще {rest} на мапі" if rest else "")


def names_title(names: list[str]) -> str:
    """Завжди нейтральний перелік: «Поблизу: Білицьке» / «Поблизу: A · B · C» (рішення Юлі 9.11 –
    «Біля Білицького» звучить як анонс наступу)."""
    if not names:
        return ""
    return "Поблизу: " + " · ".join(names)


def _period_breakdown(rows: list[dict], key: str = "donetsk") -> dict | None:
    """Підсумок періоду за геометрією змін: окуповано / деокуповано / «позначили й зняли» (км²).
    Ділянку, яку за період і позначили, і зняли, не рахуємо ні туди, ні туди."""
    try:
        import change_map
        files = [CHANGES_DIR / f"{r.get('date', '')}.geojson" for r in rows]
        if not any(f.exists() for f in files):
            return None
        return change_map.breakdown(files, key)
    except Exception:  # noqa: BLE001
        return None


def _period_totals(rows: list[dict], key: str = "donetsk") -> tuple[float, float]:
    """Окуповане і деокуповане за період окремо (а не лише різниця), без «позначили й зняли»."""
    b = _period_breakdown(rows, key)
    if b:
        return round(b["occupied"], 2), round(b["deoccupied"], 2)
    return (round(sum(_f(r.get(f"{key}_newly_occupied_km2")) for r in rows), 2),
            round(sum(_f(r.get(f"{key}_deoccupied_km2")) for r in rows), 2))


def _period_flip(rows: list[dict], key: str = "donetsk") -> float:
    b = _period_breakdown(rows, key)
    return round(b["flip"], 2) if b else 0.0


def _tiktok_headline(kind: str, rows: list[dict]) -> tuple[str, str, str]:
    """Головна цифра й місце для першого кадру TikTok (по Донеччині)."""
    _o, _fr = _period_totals(rows, "donetsk")
    net = round(_o - _fr, 2)   # 16.11.2026: та сама цифра, що в тексті й на мапі (було 19,25 проти 19,23)
    places: dict[str, int] = {}
    city_names: set[str] = set()
    for r in rows:
        for p in (r.get("donetsk_newly_places") or "").split(";"):
            name = re.sub(r"\s*\(.*?\)", "", p).strip()
            if name:
                places[name] = places.get(name, 0) + (3 if is_city(p) else 1)
                if is_city(p):
                    city_names.add(name)
    if abs(net) < 0.01:
        return "Без змін", "позначень на мапі", "на Донеччині за " + ("тиждень" if kind == "week" else "місяць")
    big = f"{fmt_km2(abs(net))} км²"
    what = "позначено окупованими" if net > 0 else "позначено деокупованими"
    if not places:
        return big, what, "на Донеччині"
    names = place_names([r["date"] for r in rows], n=3)   # 28.11.2026: ті самі 3 (за площею), що в шапці відео
    if names:
        t = names_title(names)
        return big, what, t[:1].lower() + t[1:]
    top = max(places, key=places.get)
    return big, what, f"поблизу: {top}"


COVER_GAMMA, COVER_SHADE = 1.0, 0   # 16.11.2026: обкладинка TikTok/Reels – без затемнення, ті самі пікселі, що в Instagram і Facebook (фірмова скрізь однакова)


def _tiktok_first_frame(kind: str, rows: list[dict], cover: Path, date_label: str, out: Path,
                        bg: Path | None = None) -> Path:
    """Перший кадр відео: фірмове синє тло, оксамитова обкладинка – точно там і такого ж розміру,
    як мапа на наступному кадрі (тож здається, що в квадраті оксамит змінюється на мапу).
    На обкладинці: «Поблизу: …» (той самий список, що на мапі), цифра – жовта."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
    import change_map
    fonts = ROOT / "assets" / "fonts"
    f800 = lambda n: ImageFont.truetype(str(fonts / "Montserrat-800.ttf"), n)  # noqa: E731
    f500 = lambda n: ImageFont.truetype(str(fonts / "Montserrat-500.ttf"), n)  # noqa: E731
    OX, TOP, MW, MH = 40, 500, 1000, 1040            # верх – як у change_map для висоти 1920 (дата й заголовок у зоні, видимій у стрічці)
    img = Image.new("RGB", (1080, 1920), change_map.BG)
    sq = Image.open(cover).convert("RGB").resize((MH, MH), Image.LANCZOS)
    # 16.11.2026 (Юля): обкладинка в стрічці TikTok надто темна, оксамиту не видно – висвітлюємо фактуру
    if COVER_GAMMA != 1.0:   # гамма піднімає темну фактуру, а світлий текст обкладинки майже не чіпає
        sq = sq.point([round(255 * ((i / 255) ** COVER_GAMMA)) for i in range(256)] * 3)
    img.paste(sq.crop(((MH - MW) // 2, 0, (MH - MW) // 2 + MW, MH)), (OX, TOP))
    sh = Image.new("L", img.size, 0)
    ImageDraw.Draw(sh).rectangle([OX, TOP + 290, OX + MW, TOP + 730], fill=COVER_SHADE)   # легке затемнення під текстом
    box = Image.new("L", img.size, 0)
    ImageDraw.Draw(box).rectangle([OX, TOP, OX + MW, TOP + MH], fill=255)
    img.paste(Image.new("RGB", img.size, (8, 10, 18)), (0, 0), ImageChops.multiply(sh.filter(ImageFilter.GaussianBlur(70)), box))
    d = ImageDraw.Draw(img)
    yel, white = (247, 197, 49), (250, 250, 250)

    def centered(text, font, y, fill):
        d.text(((1080 - d.textlength(text, font=font)) / 2, y), text, font=font, fill=fill)

    def centered_mix(parts, y, fill):   # рядок з частин різної жирності: [(текст, шрифт), …]
        x = (1080 - sum(d.textlength(t, font=f) for t, f in parts)) / 2
        for t, f in parts:
            d.text((x, y), t, font=f, fill=fill)
            x += d.textlength(t, font=f)

    d.text((60, TOP - 200), date_label, font=f800(60), fill=yel)   # там, де далі заголовок мапи
    dates = [r["date"] for r in rows]
    names = place_names(dates, n=3)   # 28.11.2026: ті самі 3, що в шапці відео
    occ, free = _period_totals(rows, "donetsk")
    y = TOP + 300                     # текст – між заголовком обкладинки і смугою «Донеччина · Луганщина»
    word = "за тиждень" if kind == "week" else "за місяць"
    split = isinstance(names, Names) and names.both and occ >= 0.01 and free >= 0.01
    if split:
        # обидва напрямки (рішення 10.11): кожна цифра – зі своїми назвами, щоб не було каші
        y += 10
        centered(f"позначено {word}:", f500(38), y, white)
        y += 50
        pairs_ = [(occ, "окупованими", names.occ), (free, "деокупованими", names.deocc)]
        for v, w, nm_ in (pairs_[::-1] if WAVE3 else pairs_):   # 9.12 (п. 4): спершу деокупація
            num, lab = f"{fmt_km2(v)} км²", f"  {w}"
            x = (1080 - d.textlength(num, font=f800(70)) - d.textlength(lab, font=f800(42))) / 2
            d.text((x, y + 66), num, font=f800(70), fill=yel, anchor="ls")
            d.text((x + d.textlength(num, font=f800(70)), y + 66), lab, font=f800(42), fill=white, anchor="ls")
            ln = near_phrase(nm_, [])
            fs = 38
            while d.textlength(ln, font=f500(fs)) > 920 and fs > 28:
                fs -= 2
            centered(ln, f500(fs), y + 80, white)
            y += 80 + fs + 34
        img.save(out, "JPEG", quality=92)
        return out
    if names:
        # ієрархія (рішення Юлі 10.11): «Поблизу:» помітніше, назви – спокійніше, головне – цифра
        centered("Поблизу:", f500(44), y, white)
        line = " · ".join(names)
        rows_ = [line]
        if d.textlength(line, font=f800(52)) > 920 and len(names) > 2:   # 3–4 назви – на два рядки
            rows_ = [" · ".join(names[:2]), " · ".join(names[2:])]
        fs = 46 if len(rows_) > 1 else 52
        while max(d.textlength(r_, font=f800(fs)) for r_ in rows_) > 920 and fs > 38:
            fs -= 2
        for ri, r_ in enumerate(rows_):
            centered(r_, f800(fs), y + 58 + ri * (fs + 10), white)
        y += 58 + len(rows_) * (fs + 10) + 22
    big = 88 if names and len(names) > 2 else 96
    if occ >= 0.01 and free >= 0.01:
        # обидва напрямки: дві короткі рядки замість одного довгого (довгий виходив за краї кадру)
        centered(f"позначено {word}:", f500(36), y - 8, white)
        for i, (v, w) in enumerate(((free, "деокупованими"), (occ, "окупованими")) if WAVE3 else
                                   ((occ, "окупованими"), (free, "деокупованими"))):
            num, lab = f"{fmt_km2(v)} км²", f"  {w}"
            x = (1080 - d.textlength(num, font=f800(64)) - d.textlength(lab, font=f800(40))) / 2
            base = y + 86 + i * 76
            d.text((x, base), num, font=f800(64), fill=yel, anchor="ls")
            d.text((x + d.textlength(num, font=f800(64)), base), lab, font=f800(40), fill=white, anchor="ls")
    elif occ >= 0.01 or free >= 0.01:
        centered(f"{fmt_km2(max(occ, free))} км²", f800(big), y, yel)
        centered_mix([("позначено ", f500(42)), ("окупованими" if occ >= 0.01 else "деокупованими", f800(42)),
                      (f" {word}", f500(42))], y + big + 14, white)
    else:
        centered("без змін", f800(100), y, yel)
    img.save(out, "JPEG", quality=92)
    return out


END_STYLE = "full"   # останній кадр: "full" – «позначено окупованими: N км²»; "header" – «позначено як:» + коротко


def _tiktok_end_card(kind: str, rows: list[dict], cover: Path, date_label: str, out: Path) -> Path:
    """Фінальний кадр відео: коротко цифри + великий заклик. Усе вище нижньої зони інтерфейсу TikTok."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
    fonts = ROOT / "assets" / "fonts"
    f800 = lambda n: ImageFont.truetype(str(fonts / "Montserrat-800.ttf"), n)  # noqa: E731
    f500 = lambda n: ImageFont.truetype(str(fonts / "Montserrat-500.ttf"), n)  # noqa: E731
    im = Image.open(cover).convert("RGB")
    w, h = im.size
    mp = im.crop((int(w * .28), int(h * .28), int(w * .98), int(h * .64)))
    mp = mp.resize((int(1920 * mp.width / mp.height), 1920)).crop((0, 0, 1080, 1920))
    import change_map
    canvas = Image.new("RGB", (1080, 1920), change_map.BG)   # той самий темно-синій, що й фон мапи
    d = ImageDraw.Draw(canvas)
    yel, white, grey = (247, 197, 49), (250, 250, 250), (200, 200, 200)

    def centered(text, font, y, fill):
        d.text(((1080 - d.textlength(text, font=font)) / 2, y), text, font=font, fill=fill)

    red, blue = (255, 90, 90), (88, 196, 255)
    # мінімум тексту: область, дві цифри з одним словом, заклик. «Позначено» – у рядку джерела внизу.
    period = re.sub(r"\s*20\d\d", "", date_label) if kind != "month" and not WAVE3 else date_label   # 9.12 (п. 5): з роком
    if kind == "month":
        period = period[:1].lower() + period[1:]   # «Донеччина · листопад 2026» (рік – рішення Юлі 28.11)
    y = 380
    shown = False
    for k in OBLASTS:
        occ, free = _period_totals(rows, k)
        if occ < 0.01 and free < 0.01:
            continue
        shown = True
        hl_, hs_ = f"{STORY_LABELS[k][:1]}{STORY_LABELS[k][1:].lower()} · {period}", 46
        while WAVE3 and hs_ > 36 and d.textlength(hl_, font=f500(hs_)) > 960:   # 9.12: дата з роком – не за рамку
            hs_ -= 2
        centered(hl_, f500(hs_), y, white)
        y += 70
        nm = place_names([r["date"] for r in rows], k)   # 28.11.2026: усі назви з мапи (до 8)
        if isinstance(nm, Names) and nm.both and occ >= 0.01 and free >= 0.01:
            # обидва напрямки: під кожною цифрою – свої назви
            y += 20
            ends_ = [(occ, "позначено окупованими", red, nm.occ), (free, "позначено деокупованими", blue, nm.deocc)]
            for val, word, col, xs in (ends_[::-1] if WAVE3 else ends_):   # 9.12 (п. 4): спершу деокупація
                centered(f"{fmt_km2(val)} км²", f800(104), y, col)
                centered(word, f500(46), y + 120, white)
                ln = near_phrase(xs, [])
                # 1.12.2026 (Юля): у місячному 6 назв не влазили в рядок навіть дрібно й обрізалися з обох
                # боків кадру – тепер переносимо по комах на новий рядок (до 3 рядків), як в одному напрямку
                fs, parts_ = 36, ln.split(", ")
                for fs in (36, 34, 30):
                    wl, cur = [], ""
                    for i_, pt in enumerate(parts_):
                        cand = cur + (", " if cur else "") + pt
                        if cur and d.textlength(cand + ("," if i_ < len(parts_) - 1 else ""), font=f500(fs)) > 960:
                            wl.append(cur + ",")
                            cur = pt
                        else:
                            cur = cand
                    wl.append(cur)
                    if len(wl) <= 3:
                        break
                for j_, wln in enumerate(wl):
                    centered(wln, f500(fs), y + 180 + j_ * (fs + 10), grey)
                y += 260 + (len(wl) - 1) * (fs + 10)
            y += 30
            continue
        if nm:
            # усі назви, по « · », скільки влізе в рядок; більше 3 рядків – дрібніший шрифт
            for fs in (38, 34, 30):
                lines_, cur = [], "поблизу: "
                for i, n_ in enumerate(nm):
                    cand = cur + ("" if cur.endswith(": ") else " · ") + n_
                    if d.textlength(cand, font=f500(fs)) > 960 and not cur.endswith(": ") and cur:
                        lines_.append(cur)
                        cur = n_
                    else:
                        cur = cand
                lines_.append(cur)
                if len(lines_) <= 3:
                    break
            for ln in lines_:
                centered(ln, f500(fs), y, grey)
                y += fs + 12
            y += 10
        y += 20
        for val, word, col in (((free, "позначено деокупованими", blue), (occ, "позначено окупованими", red)) if WAVE3
                               else ((occ, "позначено окупованими", red), (free, "позначено деокупованими", blue))):
            if val >= 0.01:
                centered(f"{fmt_km2(val)} км²", f800(104), y, col)
                centered(word, f500(46), y + 120, white)
                y += 210
        y += 30
    if not shown:
        centered(f"Донеччина · {period}", f500(40 if WAVE3 else 46), y, white)
        centered("без змін", f800(80), y + 90, white)
        y += 220
    centered("За даними DeepStateMap", f500(34), y - 10, grey)   # джерело – одразу під цифрами
    y = max(y + 140, 1150)
    # 24.11.2026 (Юля): заклик – той самий, що в описах: щотижня бачити зміни на мапі Донеччини
    centered("Підписуйтеся,", f800(78), y, yel)
    centered("аби щотижня бачити", f800(58), y + 100, white)
    centered("зміни на мапі Донеччини", f800(58), y + 172, white)
    canvas.save(out, "JPEG", quality=90)
    return out


def _vertical_cover(cover: Path, out: Path) -> Path:
    from PIL import Image
    im = Image.open(cover).convert("RGB")
    canvas = Image.new("RGB", (1080, 1920), (10, 14, 26))
    bg = im.resize((1920, 1920)).crop((420, 0, 1500, 1920))
    from PIL import ImageFilter, ImageEnhance
    canvas.paste(ImageEnhance.Brightness(bg.filter(ImageFilter.GaussianBlur(30))).enhance(0.45), (0, 0))
    canvas.paste(im.resize((1080, 1080)), (0, 420))
    canvas.save(out, "JPEG", quality=90)
    return out


def youtube_text(kind: str, body: list[str], date_label: str, places: list[str], rows: list[dict]) -> str:
    """Назва й опис для YouTube Shorts (основний канал АКМЦ, плейлист DeepState)."""
    # 24.11.2026 (Юля): головне – у перших ~40 знаках назви (у стрічці Shorts решта обрізається):
    # «Донеччина: +17,94 км² окупованих за тиждень | мапа DeepState»
    occ, free = _period_totals(rows, "donetsk")
    net = round(occ - free, 2)
    # 1.12.2026: останній рядок місяця має дату 1-го наступного місяця – місяць з дня перед ним
    # (інакше назва YouTube була «за грудень» замість «за листопад»; так само виправлено мапу в baae579)
    _m = datetime.strptime(rows[-1]["date"], "%Y-%m-%d") - timedelta(days=1)
    span = "тиждень" if kind == "week" else MONTHS_UA[_m.month - 1]
    if occ >= 0.01 and free >= 0.01:   # 24.11.2026 (Юля): обидва напрямки – окремо, як у Telegram, без «чистої різниці»
        a, b = (f"+{fmt_km2(occ)} км² окупованих", f"{fmt_km2(free)} км² деокупованих")
        title = f"Донеччина: {a if occ >= free else b}, {b if occ >= free else a} за {span} | мапа DeepState"
        lead = (f"За {span} DeepState позначив окупованими {fmt_km2(occ)} км² Донеччини, "
                f"а деокупованими – {fmt_km2(free)} км².")
        if WAVE3:   # 9.12 (п. 4): спершу деокупація
            title = f"Донеччина: {b}, {a} за {span} | мапа DeepState"
            lead = (f"За {span} DeepState позначив деокупованими {fmt_km2(free)} км² Донеччини, "
                    f"а окупованими – {fmt_km2(occ)} км².")
    elif net >= 0.01:
        title = f"Донеччина: +{fmt_km2(net)} км² окупованих за {span} | мапа DeepState"
        lead = f"За {span} DeepState позначив окупованими ще {fmt_km2(net)} км² Донеччини."
    elif net <= -0.01:
        title = f"Донеччина: {fmt_km2(-net)} км² деокупованих за {span} | мапа DeepState"
        lead = f"За {span} DeepState позначив деокупованими {fmt_km2(-net)} км² Донеччини."
    else:
        title = f"Донеччина: за {span} без змін | мапа DeepState"
        lead = f"За {span} на мапі DeepState на Донеччині без змін."
    dates = [r["date"] for r in rows]
    try:
        names = place_names(dates, "donetsk")
    except Exception:  # noqa: BLE001
        names = []
    if names and abs(net) >= 0.01:
        lead += f" Найближчі населені пункти: {', '.join(names)}."
    luh_changed = any(_f(r.get("luhansk_newly_occupied_km2")) or _f(r.get("luhansk_deoccupied_km2")) for r in rows)
    luh = next((b for b in body if b.startswith("Луганщина")), "") if luh_changed else ""
    lead += f" {luh}" if luh else " На Луганщині змін немає."
    # хештеги: #Донеччина + два найбільші населені пункти періоду (міста – першими)
    big = sorted(names, key=lambda n: not is_city(n))[:2]
    hashtags = " ".join(["#Донеччина", *["#" + re.sub(r"[\s'’ʼ-]", "", n) for n in big]])
    desc = [lead, "", "Щопонеділка – як змінилася мапа Донеччини за тиждень. Підписуйтеся, щоб не пропустити.",
            "", hashtags]
    # 16.11.2026 (Юля): готовий рядок тегів – постійні DeepState + міста цього періоду (ті ж, що на мапі)
    # загальні теги (Донеччина, Донбас, АКМЦ, міста…) стоять у стандартних тегах каналу (Юля 16.11.2026),
    # тут – лише DeepState-специфічні + міста періоду; разом із загальними – у межах 500 знаків
    tags = ["DeepState", "ДіпСтейт", "мапа DeepState", "DeepState map", "зміни на мапі", "лінія фронту",
            "мапа бойових дій"] + (["Луганська область"] if luh_changed else [])
    try:
        tags += [n for n in place_names([r["date"] for r in rows], n=4) if n not in tags]
    except Exception:  # noqa: BLE001
        pass
    tags_line = ", ".join(tags)
    while len(tags_line) > 260 and len(tags) > 8:
        tags.pop(); tags_line = ", ".join(tags)
    return "\n".join(["▶️ YouTube Shorts", "", "Назва:", title, "", "Опис:", *desc, "",
                      "Теги (додати в кінець до тегів каналу, нічого не стирати):", tags_line, "",
                      f"Плейлист: «{YT_PLAYLIST}» · Не для дітей · Категорія: Новини та політика"])


REELS_PLAYLIST = "DeepState: мапа Донеччини" if WAVE5 else "DeepState: зміни на мапі Донеччини"   # 22.12: одна назва скрізь (TikTok – до 25 знаків)
YT_PLAYLIST = REELS_PLAYLIST if WAVE5 else "DeepState: зміни на мапі Донеччини та Луганщини"
REELS_TAG_SKIP = {"Запоріжжя", "Ялта", "Одеса", "Херсон"}   # села-тезки великих міст – хештег вів би не туди


def reels_topic(kind: str, rows: list[dict]) -> str:
    """9.12 (п. 7): перший рядок підпису Reels – тема словами (той самий, що назва YouTube Shorts)."""
    t = youtube_text(kind, [], "", [], rows)
    return t.split("Назва:\n", 1)[1].split("\n", 1)[0] if "Назва:\n" in t else ""


def reels_hashtags(rows: list[dict]) -> str:
    """9.12 (п. 7): 3 постійні вузькі хештеги + 1–2 назви тижня (спершу деокупація), без #reels/#video."""
    tags = ["#Донеччина", "#DeepState", "#мапаDeepState"]
    try:
        nm = place_names([r["date"] for r in rows], "donetsk")
        order = [n for n in (getattr(nm, "by_area", None) or list(nm)) if n not in REELS_TAG_SKIP]   # найбільші ділянки
        tags += ["#" + re.sub(r"[\s'’ʼ-]", "", n) for n in order[:2]]
    except Exception:  # noqa: BLE001
        pass
    if _rows_luhansk_changed(rows):
        tags = tags[:4] + ["#Луганщина"]
    return " ".join(dict.fromkeys(tags))


YELLOW_REELS_MAX = 200   # міні-хвиля 4.01 (Юля 28.12): порада Meta в статистиці жовтої Reels 21.12 – підпис 100–200 знаків


def yellow_reels_caption(kind: str, rows: list[dict], topic: str, tags: str) -> str:
    """Короткий підпис Reels на жовтій (≤200 знаків разом із хештегами): тема, «Поблизу: …», рядок Луганщини
    (якщо там зміни), джерело, 2–3 хештеги. Заклик у Telegram – лише в першому коментарі. Скорочуємо по черзі:
    назви з кінця (лишається одна), хештеги до двох, «За даними DeepStateMap» → «DeepStateMap»."""
    dates = [r["date"] for r in rows]
    nm = place_names(dates, "donetsk")
    rank = [n for n in (getattr(nm, "by_area", None) or list(nm)) if n in nm] or list(nm)
    first = [x for x in ([n for n in rank if n in getattr(nm, "deocc", [])][:1] + [n for n in rank if n in getattr(nm, "occ", [])][:1])]
    names = list(dict.fromkeys(first + rank))[:3]
    lug = ""
    o_, f_ = _period_totals(rows, "luhansk")
    if f_ >= 0.01 or o_ >= 0.01:
        v, w = (f_, "деокупованими") if f_ >= o_ else (o_, "окупованими")
        lug = f"Луганщина: {fmt_km2(v)} км² {w}."
    tg_ = tags.split()[:3]
    src = SOURCE_LINE

    def build() -> str:
        mid = " ".join(x for x in [("Поблизу: " + ", ".join(names) + ".") if names else "", lug] if x)
        return "\n\n".join(x for x in [topic, mid, src, " ".join(tg_)] if x)
    text = build()
    while len(text) > YELLOW_REELS_MAX and len(names) > 2:
        names = names[:-1]
        text = build()
    while len(text) > YELLOW_REELS_MAX and len(tg_) > 2:
        tg_ = tg_[:-1]
        text = build()
    while len(text) > YELLOW_REELS_MAX and len(names) > 1:
        names = names[:-1]
        text = build()
    if len(text) > YELLOW_REELS_MAX:
        src = "DeepStateMap"
        text = build()
    if len(text) > YELLOW_REELS_MAX and names:
        names = []
        text = build()
    return text


def reels_texts_for(kind: str, rows: list[dict], label: str | None, fb_text: str, ig_text: str,
                    yellow_manual: bool) -> dict:
    """Тексти для гілки «Рілзи» (Instagram, біла й жовта FB). З хвилею 14.12 (п. 7, 7а, 7б): перший рядок –
    тема словами, наприкінці 3–5 хештегів, нагадування про розташування й (на FB) про список відтворення.
    Звичайні дописи FB (картки) – без хештегів, як було."""
    yellow = build_yellow_summary(kind, rows, label)
    if not WAVE3:
        return {"instagram": ig_text, "white": fb_text, "yellow": yellow, "yellow_manual": yellow_manual}
    topic, tags = reels_topic(kind, rows), reels_hashtags(rows)
    body = lambda t: t.split("\n", 1)[1].lstrip("\n") if "\n" in t else t   # noqa: E731 – без старого заголовка
    loc = "📍 Розташування: Донецька область"
    pl = f"📋 Додати в список відтворення: «{REELS_PLAYLIST}»"
    ig = "\n\n".join([topic, body(fb_text).replace(FB_WHITE_CTA, SUB_CTA_IG).replace(FB_PAGE_CTA, SUB_CTA_IG)
                       .replace(f"\n\n{SOURCE_LINE}", ""), tags])
    white, yel = "\n\n".join([topic, body(fb_text), tags]), "\n\n".join([topic, body(yellow), tags])
    if WAVE4:   # 9.12 (п. 8, порада FB «Скоротіть субтитри»): кожен підпис Reels – до 400 знаків, хештеги не чіпаємо
        if kind == "month":
            ig = ig.replace(SUB_CTA_IG, SUB_CTA_IG.replace("щотижня", "щомісяця"))
        ig, white, yel = (fit_reels_caption(t, tags) for t in (ig, white, yel))
    if WAVE6:   # міні-хвиля 4.01: жовта – короткий підпис ≤200; біла й Instagram – як були (до 400), щоб порівняти
        yel = yellow_reels_caption(kind, rows, topic, tags)
    return {"instagram": ig, "white": white,
            "yellow": yel, "yellow_manual": yellow_manual,
            "notes": {"instagram": [loc], "white": [loc, pl], "yellow": [loc, pl]}}


REELS_MAX = 400
REELS_SHORT_CTA = "Щоранку о 8:00 – подробиці в Telegram, посилання в коментарі 👇"
REELS_SHORT_PAGE_CTA = "Підписуйтеся на сторінку, аби бачити зміни щоранку."   # міні-хвиля 4.01


def fit_reels_caption(text: str, tags: str, limit: int = REELS_MAX) -> str:
    """16.12.2026 (хвиля 21.12, п. 8): підпис Reels не довший за limit. Скорочуємо по черзі, поки не вміститься:
    1) коротший заклик у Telegram; 2) «Найближчі населені пункти:» → «Поблизу:»; 3) прибираємо з кінця назви, яких
    немає в хештегах; 4) «Луганщина: без змін.»; 5) «DeepState позначив …» → «позначено …»; 6) з кінця – решту назв
    (не менше однієї в кожному переліку). НЕ чіпаємо: хештеги (15.12: набір хештегів від публікації прибрав банер
    на білій), тему першим рядком разом із « | мапа DeepState» (Юля 16.12), «За даними DeepStateMap»."""
    if len(text) <= limit:
        return text
    for long_cta in (FB_WHITE_CTA, FB_YELLOW_CTA):
        text = text.replace(long_cta, REELS_SHORT_CTA)
    text = text.replace(FB_PAGE_CTA, REELS_SHORT_PAGE_CTA)
    if len(text) > limit:
        text = text.replace("Найближчі населені пункти: ", "Поблизу: ")
    body, sep, tail = text.rpartition(tags) if tags and tags in text else (text, "", "")
    pat = re.compile(r"((?:[Пп]облизу: |Найближчі населені пункти: |\); ))([^\n(;]+?)(?=( \(|\.?\n|\.?$))")
    tagged = {t.lstrip("#") for t in tags.split()}

    def trim(only_untagged: bool) -> None:
        nonlocal body
        while len(body + sep + tail) > limit:
            best = None
            for m in pat.finditer(body):
                names = [n.strip() for n in m.group(2).split(",")]
                cand = [i for i in range(len(names) - 1, 0, -1)
                        if not only_untagged or re.sub(r"[\s'’ʼ-]", "", names[i]) not in tagged]
                if cand and (best is None or len(m.group(2)) > len(best[0].group(2))):
                    best = (m, names, cand[0])
            if not best:
                return
            m, names, drop = best
            body = body[:m.start(2)] + ", ".join(names[:drop] + names[drop + 1:]) + body[m.end(2):]
    trim(True)
    if len(body + sep + tail) > limit:   # Луганщина лишається, коротше
        body = re.sub(r"Луганщина: за (?:тиждень|місяць) без змін\.|На Луганщині змін немає\.", "Луганщина: без змін.", body)
    if len(body + sep + tail) > limit:   # DeepState – і так у темі, «За даними DeepStateMap» і хештегах
        body = body.replace("DeepState позначив деокупованими", "позначено деокупованими").replace(
            "DeepState позначив окупованими", "позначено окупованими")
    trim(False)
    if WAVE6 and len(body + sep + tail) > limit:
        # міні-хвиля 4.01: ліміт 400 тепер дотримуємо завжди (Meta: «якісний підпис 10–400 символів»; біла Reels 28.12 –
        # 433). Перший рядок (тема) не чіпаємо; у решті – «за тиждень/місяць» (період уже в темі) і «позначено»
        head_, _, rest_ = body.partition("\n")
        rest_ = re.sub(r"\s*за (?:тиждень|місяць)(?=[\s:])", "", rest_)
        if len(head_ + "\n" + rest_ + sep + tail) > limit:
            rest_ = rest_.replace(" позначено ", " ")
        body = head_ + "\n" + rest_
    return body + sep + tail


def tiktok_caption(kind: str, rows: list[dict], date_label: str) -> tuple[str, list[str], list[str]]:
    """Підпис для TikTok + рядки новини (body) і населені пункти – для YouTube."""
    teaser = build_fb_summary_teaser(kind, rows, None if kind == "week" else date_label)
    body = [l for l in teaser.split("\n\n")[1].split("\n")] if "\n\n" in teaser else []
    if WAVE3 and "\n\n" in teaser:   # 9.12: з порожнім рядком перед Луганщиною – беремо всі абзаци до рядка джерела
        mid = teaser.split("\n\n", 1)[1].split(f"\n\n{SOURCE_LINE}", 1)[0]
        body = mid.split("\n")
    places = []
    for r in rows:
        for k in OBLASTS:
            places += [x.strip() for x in (r.get(f"{k}_newly_places") or "").split(";") if x.strip()]
            places += [x.strip() for x in (r.get(f"{k}_penetration_cities") or "").split(";") if x.strip()]
    span = date_label if WAVE3 else re.sub(r"\s*20\d\d", "", date_label)   # 9.12 (п. 5): дата з роком, як скрізь
    title = f"DeepState: підсумки тижня, {span}" if kind == "week" else f"DeepState: підсумки місяця – {date_label[:1].lower() + date_label[1:]}"
    # 23–24.11.2026: один заклик підписатися; без рядка джерела (DeepState – у заголовку й на кадрі)
    caption = "\n".join([title, "", *body, "", SUB_CTA_TT, "",
                          _tiktok_tags(places, any(_f(r.get("luhansk_newly_occupied_km2")) or _f(r.get("luhansk_deoccupied_km2")) for r in rows),
                                      text="\n".join(body))])
    return caption, body, places


def send_tiktok_pack(kind: str, rows: list[dict], cover: Path, date_label: str, start: str,
                     change_map_img: Path | None = None, texts: dict | None = None) -> None:
    """Відео + окремий текст для кожної соцмережі в гілку «Рілзи».
    1.12.2026 (Юля): кожне повідомлення – заголовок соцмережі, під ним готовий текст.
    Коли Reels піде автоматично (хвиля 2) – прибрати звідси ті мережі, що публікуються самі."""
    texts = texts or {}
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    try:
        from story import render_story
        card = render_story(cover, date_label, story_blocks_summary(kind, rows), DATA / "tiktok_card.jpg",
                            footer="Підписуйтеся, щоб не пропустити",
                            handle="Підсумки щопонеділка" if kind == "week" else "Підсумки щомісяця")
        first = _tiktok_first_frame(kind, rows, cover, date_label, DATA / "tiktok_cover.jpg")  # «оксамитовий» фон обкладинки
        end_card = _tiktok_end_card(kind, rows, cover, date_label, DATA / "tiktok_end.jpg")
        caption, body, places = tiktok_caption(kind, rows, date_label)
        if WAVE3 and period_quiet(rows):   # 9.12 (Юля): у тиждень/місяць без змін відео не публікуємо – статична мапа
            # дає перегортання й псує показники акаунта; тихий період видно в Telegram, Threads, жовтій і сторіз
            if not (DRY_RUN and not os.getenv("TIKTOK_PREVIEW")):
                tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_TIKTOK,
                                          "text": f"🎬 {'Тиждень' if kind == 'week' else 'Місяць'} без змін на мапі – "
                                                  "відео й тексти для Reels, TikTok і YouTube цього разу не публікуємо."})
            log("Період без змін – відео для Reels не робимо.")
            return
        if DRY_RUN and not os.getenv("TIKTOK_PREVIEW"):
            log("DRY_RUN – матеріали для TikTok не надсилаються. Підпис:\n" + caption)
            return
        video = None
        try:
            from video import make_video
            segs = []   # 24.11.2026: кожна мапа (Донеччина, Луганщина чи далекі ділянки) – окремою частиною відео
            for m_ in ([change_map_img] + EXTRA_MAPS.get(change_map_img, [])) if change_map_img else []:
                vf, vb = m_.with_name(m_.stem + "_v.jpg"), m_.with_name(m_.stem + "_base_v.jpg")
                if not (vf.exists() and vb.exists()):
                    continue
                sj = m_.with_name(m_.stem + "_steps.json")
                st_ = ([(m_.with_name(n), sec, m_.with_name(off)) for n, sec, off in json.loads(sj.read_text())]
                       if sj.exists() else [])
                st_ = [x for x in st_ if x[0].exists() and x[2].exists()]
                key_ = MAP_OBLAST.get(str(m_), "donetsk")
                intro_ = (f"{'Луганщина' if key_ == 'luhansk' else 'Донеччина'} на мапі DeepState" if key_ != "both"
                          else "Донеччина й Луганщина на мапі DeepState")   # міні-хвиля 4.01: ділянка на межі
                segs.append({"base": vb, "full": vf, "steps": st_ or None, "intro": intro_})
            video = make_video(first, None, change_map_img, end_card, DATA / "tiktok_video.mp4", segments=segs)
        except Exception as e:  # noqa: BLE001
            log(f"Відео для TikTok/Shorts: не вдалося – {e}")
        if video:
            with video.open("rb") as fh:
                tg("sendVideo", token, {"chat_id": chat_id, "message_thread_id": THREAD_TIKTOK, "supports_streaming": "true",
                                        "caption": "🎬 Відео для Reels: Instagram, TikTok, YouTube Shorts, Facebook. Завантажте, додайте музику. "
                                                   "Текст для кожної соцмережі – нижче, окремими повідомленнями."},
                   {"video": fh})
        else:  # запасний варіант – карусель картинок
            frames = [first] + ([_vertical(change_map_img, DATA / "tiktok_map.jpg")] if change_map_img else []) + [end_card]
            files = {f"f{i}": p.open("rb") for i, p in enumerate(frames)}
            try:
                media = json.dumps([{"type": "photo", "media": f"attach://f{i}",
                                     **({"caption": "🎵 Для TikTok: фото-допис у цьому порядку, додайте музику"} if i == 0 else {})}
                                    for i in range(len(frames))])
                tg("sendMediaGroup", token, {"chat_id": chat_id, "message_thread_id": THREAD_TIKTOK, "media": media}, files)
            finally:
                for fh in files.values():
                    fh.close()
        yt = youtube_text(kind, body, date_label, places, rows).replace("▶️ YouTube Shorts\n\n", "", 1)
        msgs = []
        notes = texts.get("notes") or {}
        nt = lambda k: ("\n\n" + "\n".join(notes[k])) if notes.get(k) else ""   # noqa: E731 – 9.12 (п. 7а, 7б)
        if texts.get("instagram"):
            msgs.append(("📱 INSTAGRAM – REELS", texts["instagram"] + nt("instagram")))
        msgs.append(("🎵 TIKTOK", caption))
        msgs.append(("▶️ YOUTUBE – SHORTS", yt))
        if texts.get("yellow"):
            msgs.append(("📒 FACEBOOK – ЖОВТА СТОРІНКА" + (" (вручну ~8:25, одразу як прийде відео)" if texts.get("yellow_manual") else ""),
                         texts["yellow"] + "\n\n💬 Перший коментар:\n" + fb_summary_comment(True) + nt("yellow")))
        if texts.get("white"):
            msgs.append(("📘 FACEBOOK – БІЛА СТОРІНКА",
                         texts["white"] + "\n\n💬 Перший коментар:\n" + fb_summary_comment(False) + nt("white")))
        for head, body_ in msgs:
            tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_TIKTOK,
                                      "text": f"{head}\n━━━━━━━━━━\n\n{body_}", "disable_web_page_preview": "true"})
        log("Матеріали для TikTok надіслано в службовий чат.")
    except Exception as e:  # noqa: BLE001
        log(f"TikTok-матеріали: помилка – {e}")


def tiktok_daily_flag(results: dict, grey: dict) -> None:
    """Щоденна підказка «⚡ Варто опублікувати в TikTok» ВИМКНЕНА 12.11.2026 (рішення Юлі: плутає;
    відео в TikTok/Shorts – лише щопонеділка і 1-го). Увімкнути знову – TIKTOK_DAILY_FLAG=1."""
    if os.getenv("TIKTOK_DAILY_FLAG", "0") != "1":
        return
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    big = [cfg["short"] for k, cfg in OBLASTS.items() if results[k]["newly_km2"] >= TIKTOK_BIG_KM2]
    near = []
    for k in OBLASTS:
        for p in results[k]["newly_places"]:
            name = re.sub(r"\s*\(.*?\)", "", p).strip()
            if is_city(p):
                near.append(name)
        near += (grey.get(k) or {}).get("cities") or []
    if not (big or near) or DRY_RUN or not token or not chat_id:
        return
    why = []
    if big:
        why.append(f"великі зміни ({', '.join(big)}: понад {fmt_km2(TIKTOK_BIG_KM2)} км²)")
    if near:
        why.append("зміни біля міст: " + ", ".join(dict.fromkeys(near)))
    try:
        tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_TIKTOK, "text": "⚡ Варто опублікувати в TikTok сьогодні: "
                                  + "; ".join(why) + ". Сторіз-картка – у Facebook/Instagram, текст – у Telegram."})
    except Exception as e:  # noqa: BLE001
        log(f"TikTok-позначка: помилка – {e}")


def hc_ping(slug: str = "deepstate") -> None:
    """Сигнал «я живий» у Healthchecks.io (4.12.2026, запобіжник без ШІ): бот шле його, щойно прокинувся й чекає 8:00,
    і ще раз після публікації; якщо до 7:50 сигналу немає,
    Юлі приходить тривога в Telegram. Ключ – секрет HC_PING_KEY; без нього, у тесті чи при збої – тихо пропускаємо."""
    key = os.getenv("HC_PING_KEY", "").strip()
    if not key or DRY_RUN:
        return
    try:
        requests.get(f"https://hc-ping.com/{key}/{slug}", timeout=15)
        log(f"Healthchecks: сигнал «{slug}» надіслано.")
    except Exception as e:  # noqa: BLE001
        log(f"Healthchecks: сигнал не пішов ({e}).")


def alert(message: str) -> None:
    """Повідомлення про помилку в окремий (службовий) чат, якщо він налаштований."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    try:
        tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_ERRORS,
                                  "text": f"⚠️ DeepState-трекер: {message}"[:4000]})
    except Exception as e:  # noqa: BLE001
        log(f"Не вдалося надіслати сповіщення про помилку: {e}")


# ============================ STATE ============================
# data/state/current.json – останній знімок (дата D)
# data/state/base.json    – знімок, з яким порівнювали сьогодні
# Повторний запуск того ж дня порівнює з тим самим base, тож дублі не виникають.


def geom_to_json(g):
    return mapping(g) if g is not None else None


GREY_DIR = DATA / "grey"


def grey_change(prev_u, cur_u, places: list, name_ua: str, title: str = "", newly_occ: list | None = None) -> dict:
    """Зміна сірої зони (району проникнення) за добу в одній області – окремою функцією для автотестів (4.12.2026)."""
    added = drop_slivers(cur_u if prev_u is None else clean_polygonal(cur_u.difference(prev_u))) if cur_u else []
    try:   # 4.12.2026: зниклі сірі ділянки – для звірки з повідомленнями («зачистка поблизу…»)
        gone = drop_slivers(clean_polygonal(prev_u.difference(cur_u)) if cur_u else prev_u) if prev_u else []
    except Exception:  # noqa: BLE001
        gone = []
    g = {
        "added_polys": added, "gone_polys": gone,
        "net_km2": round(area_km2(cur_u) - area_km2(prev_u), 2),
        "added_km2": round(sum(area_km2(p) for p in added), 2),
        "places": nearest_places(added, places, name_ua),
        "cities": cities_near(added, places, name_ua),
    }
    # 29.11.2026: окремі нові сірі ділянки («з'явився новий») і прилеглі до наявної зони («розширився»)
    if prev_u is not None and added:
        sep = [p for p in added if p.distance(prev_u) > 1e-5]   # ~1 м у градусах
        adj = [p for p in added if p.distance(prev_u) <= 1e-5]
        g["cities_new"] = cities_near(sep, places, name_ua) if sep else []
        g["cities_ext"] = cities_near(adj, places, name_ua) if adj else []
    # 4.12.2026 (рішення Юлі): біля міста сірої зони зникло більше, ніж додалося, – це «зменшився»,
    # а не «розширився» (4.12 біля Добропілля −26,55 / +0,62 км² після «зачистки», бот написав «розширився»)
    try:
        bal: dict[str, float] = {}
        # зникле сіре, що стало окупованим (newly_occ), – це окупація, а не «зменшився» (3.12 Іванопілля,
        # 29.11 Червоне): рахуємо лише ту частину, що перестала бути сірою й не стала окупованою
        cleared = g["gone_polys"]
        if newly_occ:
            from shapely.ops import unary_union
            occ = unary_union(newly_occ).buffer(1e-6)
            cleared = drop_slivers(clean_polygonal(unary_union(cleared).difference(occ))) if cleared else []
        for sign, polys in ((1, added), (-1, cleared)):
            for poly in polys:
                for c in cities_near([poly], places, name_ua):
                    bal[c] = bal.get(c, 0.0) + sign * area_km2(poly)
        shrunk = [(c, -v) for c, v in sorted(bal.items(), key=lambda kv: kv[1]) if v <= -0.5]
        if shrunk:
            gone_names = {c for c, _ in shrunk}
            g["cities_shrunk"] = shrunk
            for f in ("cities", "cities_new", "cities_ext"):
                if g.get(f) is not None:
                    g[f] = [c for c in g[f] if c not in gone_names]
            log(f"{title}: район проникнення зменшився біля " + ", ".join(f"{c} (−{v:.2f} км²)" for c, v in shrunk))
    except Exception as e:  # noqa: BLE001
        log(f"Сіра зона: не вдалося порахувати зменшення біля міст – {e}")
    return g


def save_grey_snapshot(day: str, unknown: dict) -> None:
    """Щоденний знімок сірої зони (район проникнення) по двох областях, ~25 КБ на день.
    Окуповане на будь-яку дату ми й так точно відновлюємо зі змін, а сіру зону – ні, тому зберігаємо її.
    Потрібно для тижневих/місячних мап: якою була сіра зона на початок періоду і як вона змінилася."""
    try:
        from shapely import set_precision
        GREY_DIR.mkdir(parents=True, exist_ok=True)
        save_json(GREY_DIR / f"{day}.json", {
            "date": day,
            "unknown": {k: (mapping(set_precision(v, 0.0001)) if v is not None and not v.is_empty else None)
                        for k, v in unknown.items()},
        })
    except Exception as e:  # noqa: BLE001
        log(f"Знімок сірої зони не збережено: {e}")


def geom_from_json(j):
    return normalize(shape(j)) if j else None


HISTORY_FIELDS = [
    "date", "compared_with", "deepstate_id",
    "donetsk_occupied_km2", "luhansk_occupied_km2",
    "donetsk_occupied_percent", "luhansk_occupied_percent",
    "donetsk_newly_occupied_km2", "donetsk_deoccupied_km2",
    "luhansk_newly_occupied_km2", "luhansk_deoccupied_km2",
    "donetsk_unknown_km2", "luhansk_unknown_km2",
    "donetsk_unknown_net_km2", "luhansk_unknown_net_km2",
    "messages_count", "messages",
    "donetsk_newly_places", "donetsk_deoccupied_places",
    "luhansk_newly_places", "luhansk_deoccupied_places",
    "donetsk_to_grey_km2", "luhansk_to_grey_km2", "donetsk_to_grey_places", "luhansk_to_grey_places",
    "donetsk_penetration_cities", "luhansk_penetration_cities",
    "threads_followers", "instagram_followers",
    "crosscheck_info",
]


def read_history() -> list[dict]:
    if not HISTORY_CSV.exists():
        return []
    with HISTORY_CSV.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def upsert_history(row: dict) -> None:
    """Додає рядок за день або замінює наявний (повторний запуск того ж дня)."""
    rows = [r for r in read_history() if r.get("date") != row["date"]] + [row]
    rows.sort(key=lambda r: r["date"])
    if DRY_RUN:
        return
    HISTORY_CSV.parent.mkdir(parents=True, exist_ok=True)
    with HISTORY_CSV.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=HISTORY_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ============================ SUMMARIES ============================


def _f(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _places(rows: list[dict], col: str, limit: int = PLACES_MAX_IN_TEXT) -> list[str]:
    """Населені пункти, що найчастіше траплялися за період (за кількістю днів)."""
    counts: dict[str, int] = {}
    order: list[str] = []
    for r in rows:
        for name in filter(None, (n.strip() for n in (r.get(col) or "").split(";"))):
            if name not in counts:
                order.append(name)
            counts[name] = counts.get(name, 0) + 1
    order.sort(key=lambda n: -counts[n])
    return order[:limit]


def build_summary(kind: str, rows: list[dict], period_start: str, period_end: str, label: str | None = None) -> str:
    """Підсумок для Telegram. Одна цифра на область – чистий підсумок за період (як у Threads/Facebook);
    період – від стану мапи на початок до стану на кінець (16.11.2026, Юля: «09.11–16.11», як «15.11–16.11»
    у добовому заголовку, на обкладинці й на мапі; було «09.11–15.11» – календарні дні)."""
    d0 = (datetime.fromisoformat(rows[0]["date"]) - timedelta(days=1)).strftime("%d.%m")
    d1 = datetime.fromisoformat(rows[-1]["date"]).strftime("%d.%m.%Y")
    title = (f"DeepState: підсумки тижня, {d0}–{d1}" if kind == "week"
             else f"DeepState: підсумки місяця – {label}")
    if WAVE2 and kind == "week":   # Юля 7.12: дата словами, як у добовому й на мапі («30 листопада – 7 грудня 2026»)
        a = (datetime.fromisoformat(rows[0]["date"]) - timedelta(days=1)).strftime("%Y-%m-%d")
        title = f"DeepState: підсумки тижня, {_period_label(a, rows[-1]['date'])}"
    word = "за тиждень" if kind == "week" else "за місяць"
    lines = [f"<b>{title}</b>", ""]
    if all(not _f(r[f"{k}_newly_occupied_km2"]) and not _f(r[f"{k}_deoccupied_km2"]) and not _f(r.get(f"{k}_to_grey_km2"))
           for r in rows for k in OBLASTS):   # рішення Юлі 17.11: «Донеччина й Луганщина: за тиждень … без змін.»
        return "\n".join([lines[0], "", f"Донеччина й Луганщина: {word} на мапі DeepState без змін.", "",
                          editor_note(kind)])
    for key, cfg in OBLASTS.items():
        newly = round(sum(_f(r[f"{key}_newly_occupied_km2"]) for r in rows), 2)
        deocc = round(sum(_f(r[f"{key}_deoccupied_km2"]) for r in rows), 2)
        grey_p = round(sum(_f(r.get(f"{key}_to_grey_km2")) for r in rows), 2)
        days = sum(1 for r in rows if _f(r[f"{key}_newly_occupied_km2"]) > 0 or _f(r[f"{key}_deoccupied_km2"]) > 0)
        _o, _fr = _period_totals(rows, key)
        net = round(_o - _fr, 2)   # 16.11.2026: та сама цифра, що на мапі й у відео
        if newly == 0 and deocc == 0 and not grey_p:
            body = f"{word} без змін."
        else:
            near = tg_near_summary(place_names([r["date"] for r in rows], key),
                           _places(rows, f"{key}_newly_places") + _places(rows, f"{key}_deoccupied_places"))
            near = f" – {near}" if near else ""
            nmp = place_names([r["date"] for r in rows], key)
            if newly > 0 and deocc > 0 and isinstance(nmp, Names) and nmp.both:   # назви окремо за напрямком
                no = tg_near_summary(pick(nmp, "occ"), _places(rows, f"{key}_newly_places"))
                nd = tg_near_summary(pick(nmp, "deocc"), _places(rows, f"{key}_deoccupied_places"))
                o_, f_ = _period_totals(rows, key)   # ті самі цифри, що на мапі, у відео й сторіз
                net = round(o_ - f_, 2)              # щоб підсумок точно дорівнював різниці двох цифр
                lo = f"– {fmt_km2(o_)} км² позначено окупованими" + (f" – {no}" if no else "")
                ld = f"– {fmt_km2(f_)} км² позначено деокупованими" + (f" – {nd}" if nd else "")
                body = ((f"{ld}\n{lo}" if WAVE3 else f"{lo}\n{ld}")   # 9.12 (п. 4): спершу деокупація
                        + "\nУ підсумку окупована площа "
                        + (f"зросла на {fmt_km2(net)} км²." if net >= 0.01 else
                           f"зменшилася на {fmt_km2(-net)} км²." if net <= -0.01 else "майже не змінилася."))
            elif newly > 0 and deocc > 0:   # були і окупація, і деокупація – показуємо обидві та підсумок
                body = ((f"{word} {fmt_km2(deocc)} км² позначено деокупованими, {fmt_km2(newly)} км² – "
                         f"окупованими{near}. У підсумку окупована площа ") if WAVE3 else
                        (f"{word} {fmt_km2(newly)} км² позначено окупованими, {fmt_km2(deocc)} км² – "
                         f"деокупованими{near}. У підсумку окупована площа ")
                        + (f"зросла на {fmt_km2(net)} км²." if net >= 0.01 else
                           f"зменшилася на {fmt_km2(-net)} км²." if net <= -0.01 else "майже не змінилася."))
            elif newly > 0:
                body = f"{word} {fmt_km2(net if net > 0 else newly)} км² позначено окупованими{near}."
            elif deocc > 0:
                body = f"{word} {fmt_km2(-net if net < 0 else deocc)} км² позначено деокупованими{near}."
            else:
                body = ""
            if grey_p > 0:
                body += f" Ще {fmt_km2(grey_p)} км² змінили позначення з окупованих на сіру зону."
            body += f" Зміни були в {days} із {len(rows)} днів."
        pen = []
        for r in rows:
            for c in (r.get(f"{key}_penetration_cities") or "").split(";"):
                c = c.strip()
                if c and c not in pen:
                    pen.append(c)
        if pen and not SHOW_GREY_IN_TEXT:
            nms = [CITY_GENITIVE.get(c, c) for c in pen[:4]]
            where = nms[0] if len(nms) == 1 else ", ".join(nms[:-1]) + " та " + nms[-1]
            # 30.11.2026 (Юля): «змінювалися», а не «нові … з'являлися» – за тиждень/місяць сіра зона могла
            # і розширитися (як біля Костянтинівки 29.11), і з'явитися окремо; «змінювалися» правдиве для обох
            body += f" Райони проникнення (території, що потребують уточнення) змінювалися біля {where}."
        last = rows[-1]
        pct = _f(last.get(f"{key}_occupied_percent"))
        total = f" Загалом окупованими позначено {fmt_km2(_f(last[f'{key}_occupied_km2']))} км²"
        total += f" ({str(round(pct, 1)).replace('.', ',')}% області)." if pct else "."
        body = body.strip()
        if body.startswith("– "):   # обидва напрямки – кожен окремим рядком
            lines.append(f"<b>{cfg['short']} {word}:</b>\n{body}{total}")
        else:
            lines.append(f"<b>{cfg['short']}:</b> {body if WAVE5 else body[0].upper() + body[1:]}{total}")   # 21.12: з малої, як у Threads
        lines.append("")
    # 18.11.2026 (Юля): повідомлення DeepState у підсумках більше не публікуємо
    lines.append(editor_note(kind))
    return "\n".join(lines)


def due_summaries(now: datetime) -> list[dict]:
    """Які підсумки належить опублікувати сьогодні."""
    today = now.date()
    due = []
    if today.weekday() == WEEKLY_WEEKDAY:
        due.append({"kind": "week", "start": (today - timedelta(days=7)).isoformat(), "image": COVER_WEEK})
    if today.day == 1:
        prev_last = today - timedelta(days=1)
        due.append({"kind": "month", "start": prev_last.replace(day=1).isoformat(), "image": COVER_MONTH,
                    "label": f"{MONTHS_UA[prev_last.month - 1]} {prev_last.year}"})
    return due


def wait_until(target: datetime) -> None:
    """Чекає до вказаного часу (крім ручного запуску з force, тесту і dry run)."""
    if os.getenv("FORCE_RUN") == "1" or os.getenv("NOW") or DRY_RUN:
        return
    left = (target - datetime.now(KYIV)).total_seconds()
    if left > 0:
        log(f"Чекаю до {target:%H:%M}, щоб опублікувати підсумок…")
        time.sleep(left)


def _summary_map(s: dict, rows: list[dict], today: str):
    """Мапа(и) періоду для підсумку (разом із кадрами відео); тиждень/місяць без змін – «тиха» мапа."""
    rows_places = {k: [x for r in rows for x in (r.get(f"{k}_newly_places") or "").split("; ") if x] for k in OBLASTS}
    nets = {k: _net_period(rows, k) for k in OBLASTS}
    mp = make_change_map(s["kind"], [r["date"] for r in rows], nets, rows_places, f"map_{s['kind']}.jpg",
                         _change_areas(rows, max(OBLASTS, key=lambda k: abs(nets.get(k) or 0))))
    if WAVE3 and not mp and period_quiet(rows):   # 9.12 (п. 3): тиждень/місяць без змін – мапа, не обкладинка
        a_ = (datetime.fromisoformat(rows[0]["date"]) - timedelta(days=1)).strftime("%Y-%m-%d")
        mp = quiet_period_map(s["kind"], f"за тиждень, {_period_label(a_, today)}" if s["kind"] == "week"
                              else f"за {s.get('label')}")
    return mp


def run_summaries(now: datetime, state: dict, save=None) -> None:
    today = now.strftime("%Y-%m-%d")
    done = state.setdefault("summaries_done", {})
    history = read_history()
    prepared = {}   # міні-хвиля 4.01, п. 7: намальовані наперед мапи підсумків
    for s in due_summaries(now):
        if done.get(s["kind"]) == today:
            continue
        rows = [r for r in history if s["start"] < r["date"] <= today]
        need = 6 if s["kind"] == "week" else 25
        if len(rows) < need:
            log(f"Підсумок ({s['kind']}): даних лише за {len(rows)} дн. (потрібно {need}) – пропускаю.")
            done[s["kind"]] = today
            continue
        start = min(r["compared_with"] for r in rows)
        text = build_summary(s["kind"], rows, start, today, s.get("label"))
        publish_at = now.replace(hour=PUBLISH_HOUR, minute=0, second=0, microsecond=0)
        if WAVE6:
            # міні-хвиля 4.01, п. 7 (Юля 1.01.2027): мапи й кадри відео малюємо ДО очікування – 1.01 місячне
            # малювалося 15 хв після 8:20 і вийшло о 8:35, уже після листівки 8:30; 28.12 тижневе – о 8:16 замість 8:10.
            # Кожен підсумок малюємо перед своїм часом (не всі разом): у дні збігу (1.02, 1.03) тижневе виходить
            # о 8:10, а місячне малюється після нього й виходить щойно готове (~8:25).
            log(f"Малюю підсумок ({s['kind']}) наперед…")
            prepared[s["kind"]] = _summary_map(s, rows, today)
            log(f"Підсумок ({s['kind']}) намальовано.")
        wait_until(publish_at + timedelta(minutes=SUMMARY_DELAY_MINUTES.get(s["kind"], 0)))
        mp = prepared[s["kind"]] if s["kind"] in prepared else _summary_map(s, rows, today)
        # без звуку (12.11); у Telegram – мапа періоду, якщо вона є, інакше обкладинка (рішення Юлі 14.11.2026;
        # до того – завжди обкладинка): мапу з датою охочіше пересилають, а пересилання – головне джерело нових читачів
        problems = map_problems(mp) if os.getenv("MAP_CHECK", "1") == "1" else []
        if problems:
            hold_for_review("Підсумок " + ("тижня" if s["kind"] == "week" else "місяця"), text,
                            _tg_image(mp) or s["image"], problems, EXTRA_MAPS.get(mp))
            done[s["kind"]] = today
            if save:
                save()
            continue
        publish(text, _tg_image(mp) or s["image"], silent=True, extra_images=EXTRA_MAPS.get(mp))
        done[s["kind"]] = today          # підсумок у Telegram вийшов – повтору не буде
        if save:
            save()

        def step(name, fn):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                log(f"{name}: помилка – {e}")
                alert(f"{name} (підсумок): {e}")

        fb_text = build_fb_summary_teaser(s["kind"], rows, s.get("label"))
        if SUMMARY_CARDS_WHITE_IG:   # 6.12.2026 (Юля): поки Reels вручну – картки на білу й в Instagram не ставимо
            step("Facebook", lambda: send_fb_teaser(fb_text, s["image"], fb_summary_comment(False)))   # фірмова обкладинка (рішення Юлі 9.11)
        else:
            log("Біла FB: тижневий/місячний – лише Reels вручну (SUMMARY_CARDS_WHITE_IG=0), обкладинку не ставимо.")
        step("Threads", lambda: threads_api.post(fb_text, s["image"], log, alert, DRY_RUN,
                                                 image_url=threads_url_for(mp) if mp else None, reply=True,
                                                 extra_urls=[threads_url_for(x) for x in EXTRA_MAPS.get(mp, [])]))
        # 6.12.2026 (Юля, тест до 13.01): тижневі на жовтій по черзі – 30.11 картинка, 7.12 Reels, 14.12 картинка,
        # 21.12 Reels, 28.12 картинка. У тиждень Reels бот картинку не ставить, а шле текст у «Рілзи» (вручну ~8:25)
        yellow_reels = (s["kind"] == "month" and YELLOW_MONTH_REELS) or (s["kind"] == "week" and today in YELLOW_WEEK_REELS)
        if not yellow_reels:
            step("Жовта FB", lambda: post_fb_yellow(build_yellow_summary(s["kind"], rows, s.get("label")),
                                                    (ig_version(mp) if mp else None) or s["image"], today,
                                                    [ig_version(x) for x in EXTRA_MAPS.get(mp, [])] if mp else None,
                                                    fb_summary_comment(True)))
        # Instagram (запасний підпис, доки Reels не публікується автоматично – хвиля 2): заклик підписатися
        ig_text = (fb_text.replace(FB_WHITE_CTA, SUB_CTA_IG).replace(FB_PAGE_CTA, SUB_CTA_IG) + "\n\n"
                   + _tiktok_tags(_rows_places(rows), _rows_luhansk_changed(rows), text=fb_text))
        if SUMMARY_CARDS_WHITE_IG:
            step("Instagram", lambda: ig_api.post(FB_GRAPH, *fb_page_credentials(), ig_text, s["image"], log, alert,
                                                  DRY_RUN, extra_images=([ig_version(mp)] + [ig_version(x) for x in
                                                                         EXTRA_MAPS.get(mp, [])]) if mp else None))
        else:
            log("Instagram: тижневий/місячний – лише Reels вручну (SUMMARY_CARDS_WHITE_IG=0), картки не ставимо.")
        story_date = (s["label"][0].upper() + s["label"][1:]) if s["kind"] == "month" and s.get("label") \
            else _period_label(start, today)
        if WAVE3 and mp:   # 9.12 (п. 1): сторіз мапою, як добові; дві мапи – дві сторіз поспіль (спершу деокупація)
            for m_ in [mp] + EXTRA_MAPS.get(mp, []):
                sm = next((x for x in (m_.with_name(m_.stem + "_story.jpg"), ig_version(m_)) if x and x.exists()), None)
                step("Сторіз", lambda sm=sm: make_and_post_story(s["image"], story_date,
                                                                  story_blocks_summary(s["kind"], rows), s["kind"], map_img=sm))
        else:
            step("Сторіз", lambda: make_and_post_story(s["image"], story_date, story_blocks_summary(s["kind"], rows), s["kind"]))
        # 1.12.2026 (Юля): у «Рілзах» – окремий текст для кожної соцмережі (жовта – тут же, замість send_yellow_reels_text)
        reels_texts = reels_texts_for(s["kind"], rows, s.get("label"), fb_text, ig_text, yellow_reels)
        step("TikTok", lambda: send_tiktok_pack(s["kind"], rows, s["image"], story_date, start, mp, reels_texts))
        done[s["kind"]] = today
        if save:
            save()


# ============================ МІНІ-МАПА ЗМІН ============================


EXTRA_MAPS: dict = {}   # головна мапа → [друга мапа] (дві області або далекі ділянки – рішення Юлі 18 і 22.11.2026)
MAP_FLAGS: dict = {}    # мапа → що не так (назву з тексту не підписано тощо) – перевірка «текст = мапа»
SPLIT_KM = 35.0         # ділянки в межах області далі ~35 км одна від одної – дві мапи


def _map_groups(dates: list[str], oblast_km2: dict) -> list[tuple]:
    """Скільки мап: [(ключ області, геометрія групи або None)]. Дві – якщо змінились обидві області
    або ділянки однієї області далеко одна від одної (> SPLIT_KM)."""
    changed = sorted([k for k in OBLASTS if abs(oblast_km2.get(k) or 0) >= 0.01],
                     key=lambda k: -abs(oblast_km2.get(k) or 0))
    if WAVE3 and len(changed) >= 2:   # 9.12 (п. 4): область з деокупацією – першою мапою
        try:
            import change_map
            fl = [CHANGES_DIR / f"{d}.geojson" for d in dates]
            changed.sort(key=lambda k: change_map.breakdown(fl, k)["deoccupied"] < 0.01)   # стабільно: далі – за розміром
        except Exception as e:  # noqa: BLE001
            log(f"Порядок мап: {e}")
    if len(changed) >= 2:
        return [(k, None) for k in changed[:2]]
    if not changed:
        return []
    key = changed[0]
    try:
        import change_map
        from shapely.ops import unary_union
        from shapely.affinity import scale as _scale
        steps = change_map._load_steps([CHANGES_DIR / f"{d}.geojson" for d in dates], key)
        geoms = [g for o, f in steps for g in o + f]
        if not geoms:
            return [(key, None)]
        u = unary_union(geoms)
        parts = [p for p in getattr(u, "geoms", [u]) if not p.is_empty]
        k_ = math.cos(math.radians(u.centroid.y))
        kmg = {id(p): _scale(p, xfact=111.32 * k_, yfact=110.57, origin=(0, 0)) for p in parts}
        clusters: list[list] = []
        for p in parts:   # ділянки ближчі за SPLIT_KM – одна група
            hit = [c for c in clusters if any(kmg[id(p)].distance(kmg[id(q)]) < SPLIT_KM for q in c)]
            clusters = [c for c in clusters if c not in hit] + [[p] + [q for c in hit for q in c]]
        if len(clusters) < 2:
            return [(key, None)]
        clusters.sort(key=lambda c: -sum(q.area for q in c))
        if WAVE3:   # 9.12 (п. 4, Юля 7.12): група з деокупацією (зокрема змішана) – перша мапа; далі – більша
            red_, blue_, _ = change_map._timeline(steps)
            free_, _g = change_map._split(blue_, change_map._grey_changes(
                [CHANGES_DIR / f"{d}.geojson" for d in dates], key))
            if free_ is not None:
                clusters.sort(key=lambda c: not any(q.intersects(free_) for q in c))
        g1 = unary_union(clusters[0])
        g2 = unary_union([q for c in clusters[1:] for q in c])
        return [(key, g1), (key, g2)]
    except Exception as e:  # noqa: BLE001
        log(f"Дві мапи: не вдалося розділити – {e}")
        return [(key, None)]


def _split_files(dates: list[str], key: str, group, tag: str) -> list[Path]:
    """Файли змін лише з ділянками цієї групи (для окремої мапи)."""
    from shapely.geometry import shape
    out_dir = DATA / "split"
    out_dir.mkdir(exist_ok=True)
    out = []
    area = group.buffer(0.02)
    for d in dates:
        src = CHANGES_DIR / f"{d}.geojson"
        dst = out_dir / f"{tag}_{d}.geojson"
        feats = []
        if src.exists():
            feats = [f for f in json.loads(src.read_text())["features"]
                     if f["properties"].get("oblast") == key and shape(f["geometry"]).intersects(area)]
        dst.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
        out.append(dst)
    return out


MAP_OBLAST: dict = {}   # шлях мапи → область (для рядка «Донеччина/Луганщина на мапі DeepState» у відео)


def _apportion(values: list[float], total: float) -> list[float] | None:
    """Округлює частини до сотих так, щоб їхня сума точно дорівнювала total (метод найбільших залишків).
    None – якщо частини в сумі помітно (≥0,05 км²) розходяться з total: тоді нічого не підганяємо."""
    if abs(sum(values) - total) >= 0.05:
        return None
    units = [v * 100 for v in values]
    base = [int(u // 1) for u in units]
    need = round(total * 100) - sum(base)
    order = sorted(range(len(values)), key=lambda j: units[j] - base[j], reverse=True)
    if not 0 <= need <= len(values):
        return None
    for j in order[:need]:
        base[j] += 1
    return [b / 100 for b in base]


def _apportion_groups(kind: str, dates: list[str], groups: list, totals: dict | None) -> dict:
    """16.12.2026 (хвиля 21.12, п. 9): цифри на кількох мапах однієї області в сумі = цифра в тексті.
    14.12: у тексті 6,98 км² (уся область), на мапах 3,55 + 3,42 = 6,97 – кожну частину округлювали окремо.
    Повертає {номер групи: breakdown з підігнаними цифрами}."""
    import change_map
    out = {}
    for key in OBLASTS:
        idx = [i for i, (k, g) in enumerate(groups) if k == key and g is not None]
        if len(idx) < 2:
            continue
        parts = {i: change_map.breakdown(_split_files(dates, key, groups[i][1], f"g{i + 1}"), key) for i in idx}
        if totals and key in totals:
            target = {"occupied": totals[key][0], "deoccupied": totals[key][1]}
        else:
            whole = change_map.breakdown([CHANGES_DIR / f"{d}.geojson" for d in dates], key)
            target = {f: round(whole[f], 2) for f in ("occupied", "deoccupied")}
        for f in ("occupied", "deoccupied"):
            fit = _apportion([parts[i][f] for i in idx], target[f])
            if fit is None:
                log(f"Одна сума: {key}/{f} – частини {[round(parts[i][f], 2) for i in idx]} ≠ {target[f]}, не підганяю")
                continue
            for i, v in zip(idx, fit):
                parts[i] = {**parts[i], f: v}
        out.update(parts)
    return out


MAX_MAPS = 3   # міні-хвиля 4.01 (Юля 28.12): не більше 3 мап; найдрібніші ділянки – до найближчої мапи


def _map_clusters(dates: list[str], oblast_km2: dict) -> list[dict] | None:
    """Міні-хвиля 4.01 (Юля 28.12): мапи за ДІЛЯНКАМИ, а не за областями. Зміни ближчі ~35 км одна до одної –
    одна мапа, навіть через межу областей; далекі – окремі мапи; не більше MAX_MAPS. Порядок: спершу мапа з
    деокупацією, далі – більша. [{"keys": [головна область, …], "geom": …, "area": …}] або None (змін немає)."""
    import change_map
    from shapely.ops import unary_union
    from shapely.affinity import scale as _scale
    files = [CHANGES_DIR / f"{d}.geojson" for d in dates]
    parts = []   # (область, полігон, деокупація?)
    for k in OBLASTS:
        if abs(oblast_km2.get(k) or 0) < 0.01 and change_map.breakdown(files, k)["occupied"] < 0.01 \
                and change_map.breakdown(files, k)["deoccupied"] < 0.01:
            continue
        steps = change_map._load_steps(files, k)
        if not steps:
            continue
        red_, blue_, _ = change_map._timeline(steps)
        free_, _g = change_map._split(blue_, change_map._grey_changes(files, k))
        u = unary_union([g for o, f in steps for g in o + f])
        for p in getattr(u, "geoms", [u]):
            if not p.is_empty:
                parts.append((k, p, free_ is not None and p.intersects(free_)))
    if not parts:
        return None
    k_ = math.cos(math.radians(unary_union([p for _, p, _ in parts]).centroid.y))
    km = lambda g: _scale(g, xfact=111.32 * k_, yfact=110.57, origin=(0, 0))   # noqa: E731
    kmg = [km(p) for _, p, _ in parts]
    clusters: list[list[int]] = []
    for i in range(len(parts)):
        hit = [c for c in clusters if any(kmg[i].distance(kmg[j]) < SPLIT_KM for j in c)]
        clusters = [c for c in clusters if c not in hit] + [[i] + [j for c in hit for j in c]]
    while len(clusters) > MAX_MAPS:   # найдрібніша група – до найближчої
        clusters.sort(key=lambda c: sum(parts[j][1].area for j in c))
        small, rest = clusters[0], clusters[1:]
        near = min(rest, key=lambda c: min(kmg[a].distance(kmg[b]) for a in small for b in c))
        clusters = [c for c in rest if c is not near] + [near + small]
    out = []
    for c in clusters:
        by_key: dict = {}
        for j in c:
            by_key[parts[j][0]] = by_key.get(parts[j][0], 0) + parts[j][1].area
        out.append({"keys": sorted(by_key, key=lambda x: -by_key[x]), "geom": unary_union([parts[j][1] for j in c]),
                    "area": sum(by_key.values()), "deocc": any(parts[j][2] for j in c)})
    out.sort(key=lambda g: (not g["deocc"], -g["area"]))
    return out


def _split_files_multi(dates: list[str], keys: list[str], group, tag: str) -> list[Path]:
    """Як _split_files, але з ділянками кількох областей (мапа ділянки на межі)."""
    from shapely.geometry import shape
    out_dir = DATA / "split"
    out_dir.mkdir(exist_ok=True)
    out = []
    area = group.buffer(0.02)
    for d in dates:
        src = CHANGES_DIR / f"{d}.geojson"
        dst = out_dir / f"{tag}_{d}.geojson"
        feats = []
        if src.exists():
            feats = [f for f in json.loads(src.read_text())["features"]
                     if f["properties"].get("oblast") in keys and shape(f["geometry"]).intersects(area)]
        dst.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
        out.append(dst)
    return out


def _cluster_names(dates: list[str], keys: list[str], grp, has: dict) -> "Names":
    """Назви для мапи ділянки: із загального списку кожної області – лише ті, що поруч із цією ділянкою."""
    if _ALL_POINTS is None:
        _nearest_settlement_geom(grp)
    pts = {}
    for nm, pt, *_ in (_ALL_POINTS or []):
        if nm not in pts or grp.distance(pt) < grp.distance(pts[nm]):
            pts[nm] = pt
    allc, occ, deocc = [], [], []
    for k in keys:
        pn = place_names(dates, k)
        cand = [n for n in pn if n in pts and grp.distance(pts[n]) < 0.15] or (list(pn) if len(keys) == 1 else [])
        oa, da = getattr(pn, "occ", []), getattr(pn, "deocc", [])
        ho, hd = has[k]
        cand = [n for n in cand if not ((n in da and n not in oa and not hd) or (n in oa and n not in da and not ho))]
        allc += [n for n in cand if n not in allc]
        occ += [x for x in oa if x in cand and ho]
        deocc += [x for x in da if x in cand and hd]
    if WAVE6 and occ and deocc:   # 1.01.2027 (Юля): першими – найбільша деокупована й найбільша окупована, щоб
        lead = [deocc[0]] + [occ[0]] if occ[0] != deocc[0] else [deocc[0]]   # у «Поблизу» було видно обидва напрямки
        allc = lead + [n for n in allc if n not in lead]
    nm_ = Names(allc)
    nm_.occ, nm_.deocc = occ, deocc
    return nm_


def _make_cluster_maps(kind: str, dates: list[str], oblast_km2: dict, oblast_places: dict, out_name: str,
                       areas, totals, clusters: list[dict]) -> Path | None:
    import change_map
    files_all = [CHANGES_DIR / f"{d}.geojson" for d in dates]
    per = []   # для кожної мапи: файли, {область: [окупація, деокупація]}
    for i, c in enumerate(clusters):
        fl = _split_files_multi(dates, c["keys"], c["geom"], f"c{i + 1}")
        per.append((fl, {k: [change_map.breakdown(fl, k)["occupied"], change_map.breakdown(fl, k)["deoccupied"]]
                         for k in c["keys"]}))
    # частини кожної області між мапами – так, щоб сума точно дорівнювала цифрі в тексті (як _apportion_groups)
    for k in OBLASTS:
        idx = [i for i, (_, bd) in enumerate(per) if k in bd]
        if len(idx) < 2:
            if idx and totals and k in totals:
                per[idx[0]][1][k] = list(totals[k])
            continue
        full = change_map.breakdown(files_all, k)
        tot = totals[k] if (totals and k in totals) else (full["occupied"], full["deoccupied"])
        for j, t in enumerate(tot):
            fixed = _apportion([per[i][1][k][j] for i in idx], t)
            if fixed:
                for i, v in zip(idx, fixed):
                    per[i][1][k][j] = v
    paths = []
    for i, (c, (fl, bd)) in enumerate(zip(clusters, per)):
        name_i = out_name if i == 0 else out_name.replace(".jpg", f"_{i + 1}.jpg")
        keys = [k for k in c["keys"] if bd[k][0] >= 0.01 or bd[k][1] >= 0.01] or c["keys"][:1]
        key = keys[0]
        has = {k: (bd[k][0] >= 0.01, bd[k][1] >= 0.01) for k in keys}
        nm_i = _cluster_names(dates, keys, c["geom"], has)
        net = round(bd[key][0] - bd[key][1], 2)
        if abs(net) < 0.01:   # обидва напрямки порівну – мапа однаково потрібна
            net = bd[key][0] if bd[key][0] >= 0.01 else -bd[key][1]
        cross = None
        if len(keys) > 1:
            rows = []
            for k in keys:   # 1.01.2027 (Юля, місяць грудень): обидва напрямки кожної області – окуповане не губимо
                o_, f_ = bd[k]
                if f_ >= 0.01:
                    rows.append((OBLASTS[k]["short"], f"{fmt_km2(f_)} км²", "деокупованими"))
                if o_ >= 0.01:
                    rows.append((OBLASTS[k]["short"], f"{fmt_km2(o_)} км²", "окупованими"))
            cross = {"rows": rows}
        mp = _make_one_map(kind, dates, {key: net}, oblast_places, name_i, areas,
                           {key: tuple(bd[key])}, key_override=key, files_override=fl, pn_override=nm_i,
                           video=True, cross=cross)
        if mp:
            paths.append(mp)
    if not paths:
        return None
    if len(paths) > 1:
        EXTRA_MAPS[paths[0]] = paths[1:]
        log(f"Мапи за ділянками: {', '.join(p.name for p in paths)}")
    return paths[0]


def make_change_map(kind: str, dates: list[str], oblast_km2: dict, oblast_places: dict, out_name: str,
                    areas: list[str] | None = None, totals: dict | None = None) -> Path | None:
    """Мапа змін; якщо змінились обидві області або ділянки далеко одна від одної – дві мапи окремими
    картинками повного розміру (друга – у EXTRA_MAPS[головна]). Склеювати в одну не будемо (Юля 22.11)."""
    if WAVE6:
        try:
            cl = _map_clusters(dates, oblast_km2)
        except Exception as e:  # noqa: BLE001
            log(f"Мапи за ділянками: не вдалося – {e}; як раніше")
            cl = None
        if cl is not None and not (len(cl) == 1 and len(cl[0]["keys"]) == 1):
            return _make_cluster_maps(kind, dates, oblast_km2, oblast_places, out_name, areas, totals, cl)
        if cl is not None:   # одна ділянка в одній області – звичайна одна мапа
            return _make_one_map(kind, dates, {cl[0]["keys"][0]: oblast_km2.get(cl[0]["keys"][0]) or 0},
                                 oblast_places, out_name, areas, totals, key_override=cl[0]["keys"][0])
    groups = _map_groups(dates, oblast_km2)
    if len(groups) < 2:
        mp = _make_one_map(kind, dates, oblast_km2, oblast_places, out_name, areas, totals)
        return mp
    import change_map
    pn_all = {k: place_names(dates, k) for k in OBLASTS}
    paths = []
    fixed = _apportion_groups(kind, dates, groups, totals) if WAVE4 else {}
    for i, (key, grp) in enumerate(groups):
        name_i = out_name if i == 0 else out_name.replace(".jpg", f"_{i + 1}.jpg")
        if grp is None:
            km_i = {key: oblast_km2.get(key) or 0}
            mp = _make_one_map(kind, dates, km_i, oblast_places, name_i, areas, totals, key_override=key,
                               video=True)
        else:
            files = _split_files(dates, key, grp, f"g{i + 1}")
            bd = fixed.get(i) or change_map.breakdown(files, key)
            net = round(bd["occupied"] - bd["deoccupied"], 2)
            # назви цієї групи – ті з загального списку, чий населений пункт поруч із її ділянками
            if _ALL_POINTS is None:
                _nearest_settlement_geom(grp)   # завантажує перелік населених пунктів
            pts = {}
            for nm, pt, *_ in (_ALL_POINTS or []):   # для тезок – найближчий до групи
                if nm not in pts or grp.distance(pt) < grp.distance(pts[nm]):
                    pts[nm] = pt
            cand = [n for n in pn_all[key] if (n in pts and grp.distance(pts[n]) < 0.15)] or list(pn_all[key])
            # 6.12.2026 (Юля): назва лише деокупованого пункту не може стояти на мапі групи без деокупації (і навпаки):
            # тезка («Федорівка» біля Комара деокупована, «Федорівка» біля Білицького – ні) фарбувалася блакитним
            occ_all, deocc_all = getattr(pn_all[key], "occ", []), getattr(pn_all[key], "deocc", [])
            has_occ, has_deocc = bd["occupied"] >= 0.01, bd["deoccupied"] >= 0.01
            cand = [n for n in cand if not ((n in deocc_all and n not in occ_all and not has_deocc)
                                            or (n in occ_all and n not in deocc_all and not has_occ))] or cand
            nm_i = Names(cand)
            nm_i.occ = [x for x in occ_all if x in nm_i and has_occ]
            nm_i.deocc = [x for x in deocc_all if x in nm_i and has_deocc]
            mp = _make_one_map(kind, dates, {key: net}, oblast_places, name_i, areas,
                               {key: (bd["occupied"], bd["deoccupied"])}, key_override=key, files_override=files,
                               pn_override=nm_i, video=True)   # 24.11.2026: у відео – усі мапи по черзі
        if mp:
            paths.append(mp)
    if not paths:
        return None
    if len(paths) > 1:
        EXTRA_MAPS[paths[0]] = paths[1:]
        log(f"Дві мапи: {', '.join(p.name for p in paths)}")
    return paths[0]


def _make_one_map(kind: str, dates: list[str], oblast_km2: dict, oblast_places: dict, out_name: str,
                  areas: list[str] | None = None, totals: dict | None = None, key_override: str | None = None,
                  files_override: list | None = None, pn_override=None, video: bool = True,
                  cross: dict | None = None) -> Path | None:
    """Мапа нових ділянок за добу/період. oblast_km2: {key: км² (додатне – окупованими)}."""
    try:
        import change_map
        key = key_override or max(OBLASTS, key=lambda k: abs(oblast_km2.get(k) or 0))
        km = oblast_km2.get(key) or 0
        if abs(km) < 0.01:
            return None
        pl = oblast_places.get(key) or []
        cities = [re.sub(r"\s*\(.*?\)", "", p).strip() for p in pl if is_city(p)]
        names = list(dict.fromkeys(re.sub(r"\s*\(.*?\)", "", p).strip() for p in pl))
        pn = pn_override if pn_override is not None else place_names(dates, key)
        # обидва напрямки: у заголовку назви біля окупованих – рожево-червоним, біля деокупованих – блакитним
        blue_nm = [x for x in pn.deocc if x not in pn.occ] if isinstance(pn, Names) and pn.both else []
        red_nm = [x for x in pn.occ if x not in pn.deocc] if isinstance(pn, Names) and pn.both else []
        if pn:
            title = names_title(pn)
        elif cities:
            title = "Поблизу: " + cities[0]
        elif names:
            title = "Поблизу: " + ", ".join(names[:2])
        else:
            title = OBLASTS[key]["short"]
        word = {"day": "за добу", "week": "за тиждень", "month": "за місяць"}[kind]
        # дата на самій мапі (рішення Юлі 14.11.2026): мапу пересилають і скріншотять без тексту допису
        _dd = lambda d_: f"{d_[8:10]}.{d_[5:7]}"
        # підсумки: від стану мапи на початок періоду до стану на кінець – як «15.11–16.11» у добовому
        # заголовку Telegram і «9–16 листопада» на обкладинці (Юля 16.11.2026: на мапі було «10.11–16.11»)
        _start = (datetime.strptime(dates[0], "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
        if WAVE2:   # хвиля 2: «за добу, 5 грудня 2026» / «за тиждень, 28 листопада – 5 грудня 2026»
            word += f", {fmt_date(dates[-1])}" if kind == "day" else f", {_period_label(_start, dates[-1])}"
        else:
            word += f", {_dd(dates[-1])}" if kind == "day" else f" {_dd(_start)}–{_dd(dates[-1])}"
        if kind == "month":   # 24.11.2026: «за листопад», а не «за місяць 31.10–30.11»
            # 1.12.2026: останній рядок місяця має дату 1-го наступного місяця (порівняння 30.11→1.12) –
            # місяць беремо з дня перед ним, інакше на мапі було «за грудень» замість «за листопад»
            _m = datetime.strptime(dates[-1], "%Y-%m-%d") - timedelta(days=1)
            word = "за " + MONTHS_UA[_m.month - 1] + " " + str(_m.year)   # рік – рішення Юлі 28.11
        sub = f"{fmt_km2(abs(km))} км² позначено {'окупованими' if km > 0 else 'деокупованими'} {word}"
        files = files_override or [CHANGES_DIR / f"{d}.geojson" for d in dates]
        bd = change_map.breakdown(files, key)
        if totals and key in totals:   # доба: ті самі цифри, що в тексті й сторіз (а не перерахунок площі)
            bd = {**bd, "occupied": totals[key][0], "deoccupied": totals[key][1]}
        elif kind != "day" and (bd["occupied"] >= 0.01 or bd["deoccupied"] >= 0.01):
            # 16.11.2026: підсумки – та сама цифра, що в тексті, на обкладинці й у відео (було 19,25 на мапі
            # і 19,23 на обкладинці: сума добових проти чистого результату за тиждень)
            _net = round(bd["occupied"] - bd["deoccupied"], 2)
            sub = f"{fmt_km2(abs(_net))} км² позначено {'окупованими' if _net > 0 else 'деокупованими'} {word}"
        if bd["occupied"] >= 0.01 and bd["deoccupied"] >= 0.01:   # обидва напрямки – дві цифри
            sub = (f"позначено окупованими {fmt_km2(bd['occupied'])} км², "
                   f"деокупованими – {fmt_km2(bd['deoccupied'])} км² {word}")
        # хвиля 2 (6.12, Юля): шапка карток і відео – одна; період окремим рядком, інакше довга дата словами
        # («за тиждень, 29 листопада – 6 грудня 2026») вилазила за край кадру відео
        vkw, sub_card = {}, sub
        if WAVE2:
            vkw = {"vhead": True, "intro": f"{OBLASTS[key]['short']} на мапі DeepState", "small_inside": True,
                   "vnum": 48}   # Юля 5.12: цифра – на рівні з назвами, не більша
            sub_card, vkw["date_line"] = split_period(sub)
            if cross:   # міні-хвиля 4.01: ділянка на межі – одна мапа обох областей, цифра кожної окремим рядком
                vkw.update({"intro": "Донеччина й Луганщина на мапі DeepState", "obl_rows": cross["rows"],
                            "span_both": True})
        if kind != "day" and video and os.getenv("NO_VIDEO_FRAMES") != "1":   # кадри для відео TikTok/Shorts
            frames = [("_base_v.jpg", {"show_new": False}), ("_v.jpg", {})]
            # 1–2. ділянки «позначили й зняли» блимають по черзі: червоним, потім блакитним (або навпаки)
            for f in [*DATA.glob(out_name.replace(".jpg", "_step*_v.jpg")), DATA / out_name.replace(".jpg", "_steps.json")]:
                f.unlink(missing_ok=True)
            ends = change_map.step_groups(files, key)   # окупація й деокупація – по черзі, як відбувалися
            info = change_map.step_info(files, key)
            # 24.11.2026 (Юля): дата кожного кроку – дрібно під назвою громади біля ділянки (не плашкою в куті)
            marks = []
            # 24.11.2026: якщо день зі змінами один (або мапа – окрема група ділянок), кроків немає – але дата
            # однаково потрібна; назви файлів груп мають префікс («g1_2026-11-18») – беремо лише дату
            for i, end in enumerate(ends or ([len(info)] if info else [])):
                since_ = ends[i - 1] if (ends and i) else 0
                ds = [dd[-10:] for dd, _ in info[since_:end]]
                if ds:
                    a_, b_ = date.fromisoformat(ds[0]), date.fromisoformat(ds[-1])
                    dm = lambda x: f"{x.day}.{x.month:02d}"   # noqa: E731
                    marks.append((since_, end, dm(a_) if a_ == b_ else f"{a_.day}–{dm(b_)}"
                                  if a_.month == b_.month else f"{dm(a_)}–{dm(b_)}"))
            marks = []   # 27.11.2026 (Юля): дат біля ділянок у відео не показуємо – мапа ставала строкатою
            frames = [(sfx, {**kw, "date_marks": marks}) for sfx, kw in frames]
            for i, end in enumerate(ends):
                kw = {"upto": end, "since": ends[i - 1] if i else 0, "date_marks": marks}
                frames.append((f"_step{i + 1}_v.jpg", kw))
                frames.append((f"_step{i + 1}_off_v.jpg", {**kw, "hide_step": True}))   # для блимання
            # скільки секунд показувати кожен етап – пропорційно до днів (від нього до наступного), мінімум 2,5 с
            starts = [info[(ends[i - 1] if i else 0)][0] for i in range(len(ends))]
            bounds = [dates.index(d) if d in dates else 0 for d in starts] + [len(dates)]
            total = 5.0 if kind == "week" else 6.0   # 27.11.2026 (Юля): усе відео ~16 с, як було
            # 16.11.2026 (Юля): загальний час не збільшуємо – ділимо його пропорційно до днів; кожен крок
            # щонайменше 1,2 с (щоб встигнути побачити блимання), а тоді приводимо суму назад до total
            raw = [max(1.3, total * (bounds[i + 1] - bounds[i]) / max(1, len(dates))) for i in range(len(ends))]
            secs = [max(1.5, round(x * total / sum(raw), 2)) for x in raw]   # щонайменше 1,2 с розповзання + 0,3 с
            (DATA / out_name.replace(".jpg", "_steps.json")).write_text(json.dumps(
                [[out_name.replace(".jpg", f"_step{i + 1}_v.jpg"), sec, out_name.replace(".jpg", f"_step{i + 1}_off_v.jpg")]
                 for i, sec in enumerate(secs)]))
            MAP_OBLAST[str(DATA / out_name)] = "both" if cross else key
            # 28.11.2026 (Юля): у шапці – 3 пункти з найбільшою площею змін (було – перші 3 міста, а на
            # кінцевому кадрі – інші 4 назви); на кінцевому кадрі – усі назви з мапи
            _rank = getattr(pn, "by_area", None) or getattr(place_names(dates, key), "by_area", None) or list(pn or [])
            _rank = [n for n in _rank if n in (pn or [])] + [n for n in (pn or []) if n not in _rank]
            v_names = [n for n in pn if n in _rank[:3]] if pn else []
            if blue_nm and pn and not any(n in blue_nm for n in v_names):   # 27.11.2026: обидва напрямки –
                bl = [n for n in _rank if n in blue_nm][:1]                                           # блакитна назва
                v_names = [n for n in v_names if n not in blue_nm][:2] + bl                             # теж у шапці
            title_v = ("Поблизу: " + " · ".join(v_names)) if v_names and title.startswith("Поблизу: ") else title
            for suffix, kw in frames:
                try:
                    change_map.render(files, DATA / out_name.replace(".jpg", suffix), title_v, sub_card, oblast_key=key,
                                      height=1920, must_label=pn, blue_label=blue_nm, red_label=red_nm, **{**vkw, **kw})
                except Exception as e:  # noqa: BLE001
                    log(f"Вертикальна мапа для відео: {e}")
        flags = []
        if WAVE2:   # хвиля 2 (погоджено 1.12): «Поблизу: 3 назви та ще N на мапі», шапка як у відео
            title = pic_title(title, pn, dates)
            sub = sub_card
        try:   # 4:5 – для Threads, Instagram і жовтої FB
            change_map.render(files, DATA / out_name.replace(".jpg", "_45.jpg"), title, sub, oblast_key=key,
                              height=1350, must_label=pn, blue_label=blue_nm, red_label=red_nm, **vkw)
            flags += [f"4:5: {x}" for x in change_map.LAST_FLAGS]
        except Exception as e:  # noqa: BLE001
            log(f"Мапа 4:5: {e}")
        if WAVE2 and (kind == "day" or WAVE3):   # сторіз (Юля 5.12): дата окремим рядком над цифрою, цифра більша; картка вища
            # 9.12 (п. 1): з хвилею 14.12 – і для тижневих/місячних (сторіз мапою замість обкладинки)
            try:
                change_map.render(files, DATA / out_name.replace(".jpg", "_story.jpg"), title, sub, oblast_key=key,
                                  height=1450, must_label=pn, blue_label=blue_nm, red_label=red_nm,
                                  **{**vkw, "vnum": 52})
            except Exception as e:  # noqa: BLE001
                log(f"Мапа для сторіз: {e}")
        out = change_map.render(files, DATA / out_name, title, sub, oblast_key=key, must_label=pn,
                                blue_label=blue_nm, red_label=red_nm, **vkw)
        flags += list(change_map.LAST_FLAGS)
        if out:
            MAP_FLAGS[out] = flags
            if flags:
                log(f"Мапа {out.name}: {'; '.join(flags)}")
        return out
    except Exception as e:  # noqa: BLE001
        log(f"Мапа змін: не вдалося – {e}")
        return None


def _release_image(img: Path) -> str:
    """Запасне публічне посилання на мапу: GitHub Releases (тег maps), лишаємо 10 останніх."""
    import json as _json
    import subprocess
    repo = os.getenv("GITHUB_REPOSITORY", "Anti-Crisis-Media-Center/deepstate-tracker")
    name = f"map_{datetime.now():%Y%m%d_%H%M%S}.jpg"
    dst = img.with_name(name)
    dst.write_bytes(img.read_bytes())
    if subprocess.run(["gh", "release", "view", "maps", "-R", repo], capture_output=True).returncode:
        subprocess.run(["gh", "release", "create", "maps", "-R", repo, "--title", "Мапи (тимчасові файли)",
                        "--notes", "Запасні копії мап для Threads. Бот зберігає лише 10 останніх."], check=True)
    subprocess.run(["gh", "release", "upload", "maps", str(dst), "-R", repo, "--clobber"], check=True)
    assets = _json.loads(subprocess.run(["gh", "release", "view", "maps", "-R", repo, "--json", "assets"],
                                        check=True, capture_output=True, text=True).stdout)["assets"]
    for a in sorted(assets, key=lambda a: a["name"])[:-10]:
        subprocess.run(["gh", "release", "delete-asset", "maps", a["name"], "-R", repo, "-y"], check=False)
    return f"https://github.com/{repo}/releases/download/maps/{name}"


def ig_version(img: Path | None) -> Path | None:
    """Для Instagram беремо 4:5-версію мапи, якщо вона є."""
    if not img:
        return img
    p = img.with_name(img.stem + "_45.jpg")
    return p if p.exists() else img


def threads_url_for(img: Path) -> str | None:
    """4:5-версію мапи (якщо є) віддаємо в Threads. Threads бере картинку за публічною адресою: мапу завантажуємо у Facebook,
    а якщо там збій (напр., токен) – у GitHub Releases. Тоді мапа в Threads не зникає.
    Беремо версію 4:5 (_45.jpg), якщо вона є: у каруселі Threads тоді видно край наступної картки."""
    v45 = img.with_name(img.stem + "_45.jpg")
    img = v45 if v45.exists() else img
    try:
        pid, ptok = fb_page_credentials()
        if pid and ptok:
            return ig_api._public_url(FB_GRAPH, pid, ptok, img)
    except Exception as e:  # noqa: BLE001
        log(f"Threads: мапу через Facebook не підготовлено – {e}; пробую GitHub")
    try:
        return _release_image(img)
    except Exception as e:  # noqa: BLE001
        log(f"Threads: не вдалося підготувати мапу – {e}")
        return None


def _vertical(img: Path, out: Path) -> Path:
    from PIL import Image
    canvas = Image.new("RGB", (1080, 1920), (13, 20, 40))
    canvas.paste(Image.open(img).convert("RGB").resize((1080, 1080)), (0, 420))
    canvas.save(out, "JPEG", quality=90)
    return out


# ============================ MAIN ============================


def refresh_state(current_path):
    """Підтягнути свіжий main (лише в GitHub Actions) і перечитати стан. Збій – не страшний."""
    if os.getenv("GITHUB_ACTIONS") != "true" or DRY_RUN:
        return None
    try:
        r = subprocess.run(["git", "pull", "-q", "--ff-only", "origin", "main"],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            log(f"Свіжий стан не підтягнувся (git pull): {r.stderr.strip()[:200]}")
        return load_json(current_path) if current_path.exists() else None
    except Exception as e:
        log(f"Свіжий стан не підтягнувся: {e}")
        return None


# ============================ ЧЕРНЕТКА 7:30 (хвиля 21.12, п. 1) ============================
DRAFT_ONLY = os.getenv("DRAFT_ONLY") == "1"
DRAFT_MINUTE = int(os.getenv("DRAFT_MINUTE", "30"))   # чернетка о 7:30 (за пів години до публікації)
DRAFT_FILE = DATA / "draft_state.json"
DS_STOP = "ds_stop"


def _poll_buttons(token: str, prefix: str) -> list[dict]:
    """Натискання кнопок «prefix:…» у боті. Підтверджуємо (offset) лише свої натискання, що йдуть поспіль від
    початку черги, – чужі (листівки, «kartky_stop») лишаються в черзі для свого бота. Без вебхука."""
    try:
        if tg("getWebhookInfo", token, {}).get("result", {}).get("url"):
            log("Кнопки недоступні (у бота вебхук).")
            return []
        upd = tg("getUpdates", token, {"timeout": 0, "allowed_updates": json.dumps(["callback_query"])}).get("result", [])
    except Exception as e:  # noqa: BLE001
        log(f"getUpdates: {e}")
        return []
    mine, ack = [], None
    for u in upd:
        data_ = ((u.get("callback_query") or {}).get("data") or "")
        if data_.startswith(prefix + ":"):
            mine.append(u["callback_query"])
            if ack is None or ack == u["update_id"]:
                ack = u["update_id"] + 1
        elif ack is None:
            ack = -1   # перше в черзі – чуже: нічого не підтверджуємо
    if ack and ack > 0:
        try:
            tg("getUpdates", token, {"offset": ack, "timeout": 0})
        except Exception:  # noqa: BLE001
            pass
    return mine


def draft_stop_by(today: str) -> str | None:
    """Хто натиснув «⛔ Не публікувати» під сьогоднішньою чернеткою (ім'я) або None."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if not token or not chat_id:
        return None
    st = load_json(DRAFT_FILE) if DRAFT_FILE.exists() else {}
    if st.get("date") == today and st.get("stopped_by"):
        return st["stopped_by"]
    for cq in _poll_buttons(token, DS_STOP):
        msg = cq.get("message") or {}
        if cq.get("data") != f"{DS_STOP}:{today}" or str((msg.get("chat") or {}).get("id")) != chat_id:
            continue
        who = (cq.get("from") or {}).get("first_name") or "хтось"
        st = {**st, "date": today, "stopped_by": who, "stopped_at": datetime.now(KYIV).isoformat(timespec="minutes")}
        save_json(DRAFT_FILE, st)
        try:
            tg("answerCallbackQuery", token, {"callback_query_id": cq["id"], "text": "Прийнято: о 8:00 не публікую"})
        except Exception:  # noqa: BLE001
            pass
        try:
            tg("editMessageReplyMarkup", token, {"chat_id": chat_id, "message_id": msg["message_id"],
                                                 "reply_markup": json.dumps({"inline_keyboard": []})})
            tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_TESTS,
                                      "reply_to_message_id": msg["message_id"],
                                      "text": f"⛔ Притримано ({who}): о 8:00 добовий DeepState не вийде ніде."})
        except Exception:  # noqa: BLE001
            pass
        log(f"Чернетка: «Не публікувати» натиснуто ({who})")
        return who
    return None


def send_draft(today: str, text: str, image: Path, extra_images, warn: list[str], deepstate_id) -> None:
    """16.12.2026 (хвиля 21.12, п. 1): о 7:30 – текст Telegram, мапа й звірки в гілку «DeepState» з кнопкою.
    Без AI: людина дивиться й, якщо щось не так, натискає «⛔ Не публікувати»."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    save_json(DRAFT_FILE, {"date": today, "deepstate_id": deepstate_id, "text": text})
    if DRY_RUN or not token or not chat_id:
        log("Чернетка (не надсилаю – тестовий запуск або немає ключа):\n" + text)
        return
    publish(text, image, silent=True, extra_images=extra_images, chat_id=chat_id, thread_id=THREAD_TESTS)
    note = ("📝 Чернетка: так о 8:00 вийде добовий DeepState (Telegram, далі – Threads, сторіз і FB).\n"
            + ("⚠️ Звірка з повідомленнями DeepState:\n• " + "\n• ".join(warn) + "\n" if warn else "✅ Звірка: зауважень немає.\n")
            + "О 8:00 бот ще раз візьме мапу: якщо DeepState її оновить – вийде свіжа, бот напише про це.\n"
              "Щось не так – натисніть кнопку до 8:00.")
    tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_TESTS, "text": note,
                              "reply_markup": json.dumps({"inline_keyboard": [[
                                  {"text": "⛔ Не публікувати", "callback_data": f"{DS_STOP}:{today}"}]]})})


def draft_note(text_: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
    log(text_)
    if DRY_RUN or not token or not chat_id:
        return
    try:
        tg("sendMessage", token, {"chat_id": chat_id, "message_thread_id": THREAD_TESTS, "text": text_})
    except Exception as e:  # noqa: BLE001
        log(f"Чернетка: не вдалося надіслати примітку – {e}")


def run_draft_subprocess() -> None:
    """Чернетка рахується окремим запуском того самого бота (DRAFT_ONLY): стан і історію він не зберігає."""
    import subprocess
    import sys
    env = {**os.environ, "DRAFT_ONLY": "1", "FORCE_RUN": "1"}
    try:
        subprocess.run([sys.executable, str(Path(__file__).resolve())], env=env, timeout=25 * 60, check=False)
    except Exception as e:  # noqa: BLE001
        log(f"Чернетка не вдалася: {e}")


def wait_with_draft(publish_at: datetime) -> None:
    """Очікування до 8:00 з чернеткою о 7:30 і перевіркою кнопки кожні 20 с (щоб натискання підтверджувалося одразу)."""
    draft_at = publish_at - timedelta(minutes=60 - DRAFT_MINUTE)
    now = datetime.now(KYIV)
    if now < draft_at:
        time.sleep((draft_at - now).total_seconds())
    if datetime.now(KYIV) < publish_at - timedelta(minutes=5):
        run_draft_subprocess()
    today = publish_at.strftime("%Y-%m-%d")
    while (left := (publish_at - datetime.now(KYIV)).total_seconds()) > 0:
        draft_stop_by(today)
        time.sleep(min(20, left))


def main() -> int:
    now = datetime.fromisoformat(os.environ["NOW"]).astimezone(KYIV) if os.getenv("NOW") else datetime.now(KYIV)
    today = now.strftime("%Y-%m-%d")
    force = os.getenv("FORCE_RUN") == "1"
    if DRY_RUN:
        log("ТЕСТОВИЙ ЗАПУСК: нічого не публікується і не зберігається.")

    current_path, base_path = STATE_DIR / "current.json", STATE_DIR / "base.json"
    current_state = load_json(current_path) if current_path.exists() else None

    def all_done(st) -> bool:
        if not st or st.get("date") != today or not st.get("published"):
            return False
        done = st.get("summaries_done", {})
        return all(done.get(s["kind"]) == today for s in due_summaries(now))

    # 13.12.2026 (Юля): запуск ЗА РОЗКЛАДОМ GitHub публікує лише до 10:00 за Києвом. З 5.12 GitHub запізнювався
    # на 11–19 год, і пропущений допис міг вийти ввечері. Пізніше – нічого не робимо: тривога Healthchecks уже
    # прийшла, Юля запускає вручну (workflow_dispatch, cron-job.org) – їх межа не стосується.
    if (os.getenv("GITHUB_EVENT_NAME") == "schedule" and not force
            and now.hour >= SCHEDULE_LATEST_HOUR and not os.getenv("NOW")):
        log(f"Запуск за розкладом GitHub о {now:%H:%M} – пізніше {SCHEDULE_LATEST_HOUR}:00, не публікую. Вихід.")
        return 0

    if not force:
        publish_at = now.replace(hour=PUBLISH_HOUR, minute=0, second=0, microsecond=0)
        if now < publish_at:
            wait = (publish_at - now).total_seconds()
            if wait > MAX_WAIT_MINUTES * 60:
                log(f"Зараз {now:%H:%M} за Києвом – ще зарано навіть для очікування. Вихід.")
                return 0
            if all_done(current_state):
                log("Сьогодні вже все опубліковано. Вихід.")
                return 0
            log(f"Зараз {now:%H:%M:%S}. Чекаю до {publish_at:%H:%M} за Києвом, щоб опублікувати вчасно…")
            hc_ping()   # «бот на місці» – тривога Healthchecks приходить ДО 8:00, якщо жоден ранковий запуск не стартував (Юля 4.12)
            if not os.getenv("NOW"):          # у тестах не чекаємо
                if WAVE4 and not DRY_RUN:       # хвиля 21.12: чернетка о 7:30 з кнопкою «⛔ Не публікувати»
                    wait_with_draft(publish_at)
                else:
                    time.sleep(wait)
                now = datetime.now(KYIV)
            else:
                now = publish_at
            today = now.strftime("%Y-%m-%d")
        # 3.12.2026: перед публікацією ще раз беремо свіжий стан із репозиторію – інший запуск
        # міг опублікувати, поки цей чекав (того ранку вийшло двічі: 8:00 і 8:03).
        current_state = refresh_state(current_path) or current_state
        if all_done(current_state):
            log("Сьогодні вже все опубліковано. Вихід.")
            hc_ping()
            return 0
        if current_state and current_state.get("date") == today and current_state.get("published"):
            # Щоденний пост уже вийшов, лишилися тільки підсумки
            run_summaries(now, current_state, lambda: save_json(current_path, current_state))
            save_json(current_path, current_state)
            return 0

    # Визначаємо, з чим порівнювати
    if current_state and current_state["date"] < today:
        base_state = current_state
    elif base_path.exists():
        base_state = load_json(base_path)
    else:
        base_state = None

    oblasts = get_oblasts()
    places = get_settlements()
    deepstate = get_deepstate()
    log_layer_names(deepstate)
    occupied = occupied_by_oblast(deepstate, oblasts)
    unknown = unknown_by_oblast(deepstate, oblasts)

    new_state = {
        "date": today,
        "saved_at": now.isoformat(timespec="seconds"),
        "deepstate_id": deepstate.get("id"),
        "deepstate_datetime": deepstate.get("datetime"),
        "published": False,
        "summaries_done": (current_state or {}).get("summaries_done", {}),
        "occupied": {k: geom_to_json(v) for k, v in occupied.items()},
        "occupied_km2": {k: round(area_km2(v), 2) for k, v in occupied.items()},
        "occupied_percent": {k: round(area_km2(v) / area_km2(oblasts[k]) * 100, 2) for k, v in occupied.items()},
        "unknown": {k: geom_to_json(v) for k, v in unknown.items()},
        "unknown_km2": {k: round(area_km2(v), 2) for k, v in unknown.items()},
        "neighbors": neighbors_by_oblast(deepstate),
    }

    if base_state is None:
        save_json(current_path, new_state)
        log("Це перший запуск: знімок збережено як точку відліку. Перший пост буде завтра о "
            f"{PUBLISH_HOUR}:00.")
        return 0

    results = {}
    for key, cfg in OBLASTS.items():
        prev = geom_from_json(base_state["occupied"].get(key))
        results[key] = compare(occupied[key], prev, places, cfg["name_ua"], unknown.get(key))
        log(f"{cfg['title']}: +{results[key]['newly_km2']} / −{results[key]['deocc_km2']} км²")

    period = fmt_date(today)   # одна дата, як у Threads/FB/сторіз (рішення Юлі 17.11.2026)
    # Сіра зона: чиста зміна площі + нові сірі ділянки (якщо в попередньому знімку вона є)
    grey = {}
    if "unknown" in base_state:
        for key, cfg in OBLASTS.items():
            prev_u = geom_from_json(base_state["unknown"].get(key))
            grey[key] = grey_change(prev_u, unknown[key], places, cfg["name_ua"], cfg["title"],
                                    results[key].get("newly_polys"))
            log(f"{cfg['title']}: сіра зона {grey[key]['net_km2']:+} км² (нових ділянок {grey[key]['added_km2']} км²)")
    else:
        log("У попередньому знімку немає сірої зони – її зміну покажемо з наступного дня.")

    # Геометрія змін – для мап і звірки повідомлень (16.11.2026: зберігаємо ДО тексту – раніше назви
    # й повідомлення для Telegram рахувалися ще без файлу доби)
    feats = []
    for key, r in results.items():
        for kind in ("newly", "deocc", "grey"):
            for p in r[f"{kind}_polys"]:
                feats.append({"type": "Feature", "geometry": mapping(p),
                              "properties": {"oblast": key, "change": {"newly": "occupied", "deocc": "deoccupied",
                                                                       "grey": "to_grey"}[kind],
                                             "km2": round(area_km2(p), 3)}})
    if feats:
        save_json(CHANGES_DIR / f"{today}.geojson", {"type": "FeatureCollection", "features": feats})

    messages = get_messages(base_state.get("deepstate_id"), deepstate.get("id"), oblasts, places)
    raw_messages = messages
    messages = localize_messages(messages, today, results)
    try:   # звірка мапи з повідомленнями DeepState – внутрішня, на публікацію не впливає (3.12.2026)
        from shapely.ops import unary_union as _uu
        _fz = _uu([g for g in unknown.values() if g is not None and not g.is_empty]) if unknown else None
        cc_warn, cc_info = crosscheck_messages(raw_messages, messages, results, today, places, grey, oblasts, _fz)
    except Exception as e:  # noqa: BLE001
        log(f"Звірка з повідомленнями не вдалася: {e}")
        cc_warn, cc_info = [], []
    log(f"Повідомлень DeepState про Донеччину/Луганщину за період: {len(messages)}")

    tg_names = {k: place_names([today], k) for k in OBLASTS
                if results[k]["newly_km2"] or results[k]["deocc_km2"]}
    text = build_text(period, results, grey, None, tg_names)   # повідомлення DeepState – лише в історію (звірка – з 3.12.2026, внутрішня)

    # Зберігаємо стан ДО публікації: якщо Telegram впаде, дані не загубляться
    if DRAFT_ONLY:   # чернетка 7:30: лише мапа й текст у гілку, без збереження стану й історії
        (DATA / "map_day_story.jpg").unlink(missing_ok=True)
        d_map = make_change_map("day", [today], {k: results[k]["newly_km2"] - results[k]["deocc_km2"] for k in OBLASTS},
                                {k: results[k]["newly_places"] + results[k]["deocc_places"] for k in OBLASTS}, "map_day.jpg",
                                totals={k: (results[k]["newly_km2"], results[k]["deocc_km2"]) for k in OBLASTS})
        if WAVE2 and not d_map and all(not results[k]["newly_km2"] and not results[k]["deocc_km2"] for k in OBLASTS):
            d_map = quiet_day_map(today)
        send_draft(today, text, _tg_image(d_map) or COVER_IMAGE, EXTRA_MAPS.get(d_map), cc_warn, deepstate.get("id"))
        return 0
    if current_state and current_state["date"] < today:
        save_json(base_path, current_state)
    save_json(current_path, new_state)
    save_grey_snapshot(today, unknown)


    upsert_history({
        "date": today,
        "compared_with": base_state["date"],
        "deepstate_id": deepstate.get("id"),
        **{f"{k}_occupied_km2": new_state["occupied_km2"][k] for k in OBLASTS},
        **{f"{k}_occupied_percent": new_state["occupied_percent"][k] for k in OBLASTS},
        **{f"{k}_newly_occupied_km2": results[k]["newly_km2"] for k in OBLASTS},
        **{f"{k}_deoccupied_km2": results[k]["deocc_km2"] for k in OBLASTS},
        **{f"{k}_to_grey_km2": results[k]["grey_km2"] for k in OBLASTS},
        **{f"{k}_to_grey_places": "; ".join(results[k]["grey_places"]) for k in OBLASTS},
        **{f"{k}_newly_places": "; ".join(results[k]["newly_places"]) for k in OBLASTS},
        **{f"{k}_deoccupied_places": "; ".join(results[k]["deocc_places"]) for k in OBLASTS},
        **{f"{k}_unknown_km2": new_state["unknown_km2"][k] for k in OBLASTS},
        **{f"{k}_unknown_net_km2": (grey.get(k) or {}).get("net_km2", "") for k in OBLASTS},
        **{f"{k}_penetration_cities": "; ".join((grey.get(k) or {}).get("cities") or []) for k in OBLASTS},
        "threads_followers": threads_api.followers(log) or "",
        "instagram_followers": ig_api.followers(FB_GRAPH, *fb_page_credentials(), log) or "",
        "messages_count": len(messages),
        "messages": " | ".join(f"{m['time']:%d.%m %H:%M} {m['text']}" for m in messages),
        "crosscheck_info": " || ".join(cc_info),
    })
    try:   # ⚠️ – щодня, якщо є; ℹ️ – зведення за тиждень щопонеділка (3.12.2026)
        week = []
        if now.weekday() == 0:
            since = (now - timedelta(days=7)).strftime("%Y-%m-%d")
            week = [x for r in read_history() if since < r.get("date", "") <= today
                    for x in (r.get("crosscheck_info") or "").split(" || ") if x]
        send_crosscheck(cc_warn, week, today)
    except Exception as e:  # noqa: BLE001
        log(f"Звірка: не вдалося підсумувати – {e}")

    (DATA / "map_day_story.jpg").unlink(missing_ok=True)   # хвиля 2: мапа для сторіз – лише сьогоднішня
    day_map = make_change_map("day", [today], {k: results[k]["newly_km2"] - results[k]["deocc_km2"] for k in OBLASTS},
                              {k: results[k]["newly_places"] + results[k]["deocc_places"] for k in OBLASTS}, "map_day.jpg",
                              totals={k: (results[k]["newly_km2"], results[k]["deocc_km2"]) for k in OBLASTS})
    # хвиля 2: день зовсім без змін (і сіра зона теж) – мапа Донеччини замість чорної обкладинки
    fully_quiet = (all(not results[k]["newly_km2"] and not results[k]["deocc_km2"] and not results[k]["grey_km2"]
                       for k in OBLASTS) and not any((grey.get(k) or {}).get("cities") for k in OBLASTS))
    # 12.12.2026 (Юля, хвиля 14.12): змінилася лише сіра зона (окупації й деокупації немає) – теж мапа «Без змін»,
    # не обкладинка (правило 7.12: скрізь мапа). Текст Telegram і далі пише рядок про район проникнення.
    no_front = all(not results[k]["newly_km2"] and not results[k]["deocc_km2"] for k in OBLASTS)
    if WAVE2 and not day_map and (fully_quiet or (WAVE3 and no_front)):
        day_map = quiet_day_map(today)
    # без звуку (рішення Юлі 12.11: звук лише в «Хвилини мовчання» о 9:00). Картинка (рішення 14.11.2026): у день змін –
    # мапа (як у Threads, сторіз і FB), у тихий день – фірмова обкладинка
    problems = map_problems(day_map) if os.getenv("MAP_CHECK", "1") == "1" else []
    if problems:
        hold_for_review("Добовий допис", text, _tg_image(day_map) or COVER_IMAGE, problems, EXTRA_MAPS.get(day_map))
        new_state["published"] = True   # щоб запасні запуски не публікували його самі
        new_state["held_for_review"] = True
        save_json(current_path, new_state)
        hc_ping()   # бот спрацював; допис притримано – про це окреме повідомлення в гілці «DeepState»
        run_summaries(now, new_state, lambda: save_json(current_path, new_state))
        save_json(current_path, new_state)
        return 0
    if WAVE4 and not DRY_RUN and not force:
        who = draft_stop_by(today)
        if who:   # хвиля 21.12: під чернеткою натиснули «⛔ Не публікувати» – добовий не виходить ніде
            log(f"Добовий допис притримано ({who}) – не публікую.")
            new_state["published"] = True   # щоб запасні запуски не публікували його самі
            new_state["held_for_review"] = True
            new_state["held_by"] = who
            save_json(current_path, new_state)
            hc_ping()
            run_summaries(now, new_state, lambda: save_json(current_path, new_state))
            save_json(current_path, new_state)
            return 0
        dr = load_json(DRAFT_FILE) if DRAFT_FILE.exists() else {}
        if dr.get("date") == today and dr.get("text") and dr.get("text") != text:
            draft_note("🔄 О 8:00 DeepState уже оновив мапу – текст відрізняється від чернетки 7:30. "
                       "Публікую свіжий (нижче в Telegram-каналі).")
    publish(text, _tg_image(day_map) or COVER_IMAGE, silent=True, extra_images=EXTRA_MAPS.get(day_map))
    # Позначаємо «опубліковано» одразу після Telegram: якщо далі щось впаде,
    # запасний запуск не повторить пост ще раз.
    new_state["published"] = True
    save_json(current_path, new_state)
    hc_ping()

    def step(name, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 – одна платформа не має зупиняти інші
            log(f"{name}: помилка – {e}")
            alert(f"{name}: {e}")

    fb_text = build_fb_teaser(fmt_date(today), results,
                              {k: place_names([today], k) for k in OBLASTS
                               if results[k]["newly_km2"] or results[k]["deocc_km2"]})
    day_places = [p for k in OBLASTS for p in results[k]["newly_places"] + results[k]["deocc_places"]]
    day_places += [c for k in OBLASTS for c in ((grey or {}).get(k) or {}).get("cities") or []]
    lug = bool(results["luhansk"]["newly_km2"] or results["luhansk"]["deocc_km2"])
    # «тихий» день для соцмереж – лише за змінами на мапі. Повідомлення DeepState без змін на мапі
    # показуємо тільки в Telegram, тож через них Instagram не публікує пост «без змін» (виправлення 12.11.2026)
    quiet = (all(not results[k]["newly_km2"] and not results[k]["deocc_km2"] and not results[k]["grey_km2"]
                 for k in OBLASTS)
             and not any((grey.get(k) or {}).get("cities") for k in OBLASTS))
    if quiet:  # день без змін: Facebook і Instagram пропускаємо; Threads – щодня (рішення Юлі 9.11)
        log("Змін немає – дописи у Facebook і Instagram пропускаємо; у Threads – обкладинка.")
        step("Threads", lambda: threads_api.post(fb_text, COVER_IMAGE, log, alert, DRY_RUN,
                                                 image_url=threads_url_for(day_map) if (WAVE2 and day_map) else None))
    else:
        if FB_DAILY_POSTS:   # щоденні дописи в стрічку білої сторінки вимкнено (рішення Юлі 9.11)
            step("Facebook", lambda: send_fb_teaser(fb_text, day_map or COVER_IMAGE, False if WAVE6 else None))
        else:
            log("Facebook: щоденні дописи в стрічку вимкнено (FB_DAILY_POSTS=0), лише сторіз.")
        step("Threads", lambda: threads_api.post(fb_text, COVER_IMAGE, log, alert, DRY_RUN,
                                                 image_url=threads_url_for(day_map) if day_map else None,
                                                 extra_urls=[threads_url_for(x) for x in EXTRA_MAPS.get(day_map, [])]))
    # жовта FB (з 25.11.2026): щодня о 8:00 – лише дні зі змінами (дні без змін – вимкненим перемикачем FB_YELLOW_QUIET)
    yellow_names = {k: place_names([today], k) for k in OBLASTS if results[k]["newly_km2"] or results[k]["deocc_km2"]}
    # 28.11.2026: на жовтій «день зі змінами» – лише нові окуповані/деокуповані ділянки. Новий район проникнення
    # (сіра зона) згадуємо тільки в Telegram, тож через нього на жовтій виходив допис «без змін» з обкладинкою
    map_changed = any(results[k]["newly_km2"] or results[k]["deocc_km2"] for k in OBLASTS)
    if map_changed:
        step("Жовта FB", lambda: post_fb_yellow(build_fb_teaser(fmt_date(today), results, yellow_names, FB_YELLOW_CTA),
                                                ig_version(day_map) or COVER_IMAGE, today,
                                                [ig_version(x) for x in EXTRA_MAPS.get(day_map, [])] if day_map else None,
                                                False if WAVE6 else None))
    elif FB_YELLOW_QUIET:
        step("Жовта FB", lambda: post_fb_yellow(build_fb_teaser(fmt_date(today), results, {}, FB_YELLOW_CTA),
                                                COVER_IMAGE, today, None, False if WAVE6 else None))
    step("TikTok-позначка", lambda: tiktok_daily_flag(results, grey))
    if not quiet and IG_DAILY_POSTS:   # у стрічку Instagram щодня не публікуємо – лише сторіз (рішення Юлі 9.11)
        step("Instagram", lambda: ig_api.post(FB_GRAPH, *fb_page_credentials(),
                                              fb_text + "\n\n" + _tiktok_tags(day_places, lug, text=fb_text),
                                              COVER_IMAGE, log, alert, DRY_RUN,
                                              extra_images=[ig_version(day_map)] if day_map else None))
    story_map = None
    if WAVE2 and day_map:   # хвиля 2: сторіз з мапою (у тихий день – мапа Донеччини)
        story_map = next((p_ for p_ in (DATA / "map_day_story.jpg", DATA / "map_day_45.jpg") if p_.exists()), None)
    _sb = story_blocks_daily(results, {k: place_names([today], k) for k in OBLASTS})
    step("Сторіз", lambda: make_and_post_story(COVER_IMAGE, _date_label(now.date()), _sb, map_img=story_map))
    if WAVE5 and story_map and day_map:   # 22.12: дві мапи за добу – друга теж окремою сторіз (як у тижневих)
        for _xm in EXTRA_MAPS.get(day_map, []):
            _xs = _xm.with_name(_xm.stem + "_story.jpg")
            if _xs.exists():
                step("Сторіз (друга мапа)", lambda _xs=_xs: make_and_post_story(COVER_IMAGE, _date_label(now.date()),
                                                                                  _sb, map_img=_xs))
    if now.date().weekday() == WEEKLY_WEEKDAY and not DRY_RUN:
        step("Маркер Threads", lambda: threads_api.refresh_token(log, alert))

    if not DRY_RUN:
        step("Знімок Threads через добу", lambda: threads_snapshot_24h(now))

    run_summaries(now, new_state, lambda: save_json(current_path, new_state))
    save_json(current_path, new_state)
    return 0


THREADS_SNAP = DATA / "threads_posts_24h.csv"
THREADS_SNAP_COLS = ["snap_at", "kind", "post_date", "post_id", "published_at", "hours", "views", "likes", "replies",
                     "reposts", "quotes", "shares", "account_profile_views", "followers", "followers_delta"]
# 16.12.2026 (Юля, хвиля 21.12, п. 10): у стовпчику – перегляди ВСЬОГО акаунта за той самий час, а не відвідування
# профілю (їх API для допису не дає). З хвилею 21.12 – чесна назва; старий заголовок у файлі перейменовуємо, рядки лишаються
SNAP_ACC_COL = "account_views" if WAVE4 else "account_profile_views"
if WAVE4:
    THREADS_SNAP_COLS = [SNAP_ACC_COL if c == "account_profile_views" else c for c in THREADS_SNAP_COLS]


def _migrate_snap_header() -> None:
    if not (WAVE4 and THREADS_SNAP.exists()):
        return
    head, _, rest = THREADS_SNAP.read_text(encoding="utf-8").partition("\n")
    if "account_profile_views" in head:
        THREADS_SNAP.write_text(head.replace("account_profile_views", SNAP_ACC_COL) + "\n" + rest, encoding="utf-8")


def threads_snapshot_24h(now: datetime) -> None:
    """12.12.2026 (Юля): щоранку – статистика дописів DeepState у Threads, яким 20–30 год (добовий учорашній,
    тижневий/місячний), у data/threads_posts_24h.csv. Відвідувань профілю й нових читачів для окремого допису
    API не віддає – пишемо те, що є на рівні акаунта: перегляди профілю за той самий час і зміну кількості
    читачів за добу (з history.csv). Кожен допис – один раз."""
    import csv
    _migrate_snap_header()
    seen = set()
    if THREADS_SNAP.exists():
        seen = {r["post_id"] for r in csv.DictReader(THREADS_SNAP.open(encoding="utf-8"))}
    utc_now = datetime.now(KYIV)
    rows = []
    hist = read_history()
    fol = {r["date"]: r.get("threads_followers") for r in hist}
    for p in threads_api.recent_posts(log):
        txt = (p.get("text") or "").strip()
        if not txt.startswith("DeepState:") or p.get("id") in seen:
            continue
        ts = datetime.strptime(p["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        hours = (utc_now - ts).total_seconds() / 3600
        if not 20 <= hours <= 30:
            continue
        ins = threads_api.media_insights(p["id"], log)
        acc = threads_api.account_insights(ts, utc_now, log)
        # 14.12.2026: під час збою Meta API віддав views=0 при 11 лайках (допис 13.12 мав 3 707 переглядів за 12 год).
        # 0 переглядів за наявних реакцій – неможливо: перегляди не записуємо, щоб не зіпсувати медіану в аналітиці
        if str(ins.get("views", "")) == "0" and any(int(ins.get(k) or 0) for k in ("likes", "replies", "reposts", "quotes", "shares")):
            log(f"Знімок Threads: допис {p['id']} – 0 переглядів при реакціях (збій Meta), перегляди не записую")
            ins["views"] = ""
        kind = "week" if "тижня" in txt.split("\n")[0] else "month" if "місяця" in txt.split("\n")[0] else "day"
        pd_ = ts.astimezone(KYIV).date().isoformat()
        f_now, f_prev = fol.get(now.date().isoformat()), fol.get((now.date() - timedelta(days=1)).isoformat())
        delta = (int(f_now) - int(f_prev)) if (f_now and f_prev) else ""
        rows.append({"snap_at": now.strftime("%Y-%m-%d %H:%M"), "kind": kind, "post_date": pd_, "post_id": p["id"],
                     "published_at": ts.isoformat(), "hours": round(hours, 1),
                     **{k: ins.get(k, "") for k in ("views", "likes", "replies", "reposts", "quotes", "shares")},
                     SNAP_ACC_COL: acc.get("views", ""), "followers": f_now or "", "followers_delta": delta})
    if not rows:
        log("Знімок Threads через добу: дописів DeepState віком 20–30 год немає (або вже записані).")
        return
    new = not THREADS_SNAP.exists()
    with THREADS_SNAP.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=THREADS_SNAP_COLS)
        if new:
            w.writeheader()
        w.writerows(rows)
    for r in rows:
        log(f"Знімок Threads через добу: {r['kind']} {r['post_date']} – {r['views']} переглядів, "
            f"{r['likes']} лайків (за {r['hours']} год)")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        log(f"ПОМИЛКА: {e}")
        alert(str(e))
        raise
