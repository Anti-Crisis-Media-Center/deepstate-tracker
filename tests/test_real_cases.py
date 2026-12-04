"""Справжні випадки з публікацій – «набір прикладів, на яких бот перевіряє себе» (рішення Юлі 4.12.2026).

Кожен тест – помилка, яку колись знайшла Юля або Claude. Якщо зміна коду поверне стару помилку,
тест стане червоним (Actions → «Автотести») ще до публікації.
Дані – справжні знімки сірої зони з data/grey/ за потрібні дні.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tracker  # noqa: E402

GREY = ROOT / "data" / "grey"


def newly_occupied(day: str, key: str) -> list:
    p = ROOT / "data" / "changes" / f"{day}.geojson"
    if not p.exists():
        return []
    from shapely.geometry import shape
    return [shape(f["geometry"]) for f in json.loads(p.read_text())["features"]
            if f["properties"].get("oblast") == key and f["properties"].get("change") == "occupied"]


def grey_day(prev: str, cur: str, key: str = "donetsk") -> dict:
    a = json.loads((GREY / f"{prev}.json").read_text())["unknown"].get(key)
    b = json.loads((GREY / f"{cur}.json").read_text())["unknown"].get(key)
    cfg = tracker.OBLASTS[key]
    return tracker.grey_change(tracker.geom_from_json(a), tracker.geom_from_json(b),
                               tracker.get_settlements(), cfg["name_ua"], cfg["title"], newly_occupied(cur, key))


def test_dobropillia_shrunk_not_expanded_2026_12_04():
    """4.12: біля Добропілля сірої зони зникло 26,55 км², додалося 0,62 – бот писав «розширився»."""
    g = grey_day("2026-12-03", "2026-12-04")
    text = tracker.penetration_sentence(g)
    assert "Добропілля" in text
    assert "зменшився район проникнення" in text
    assert "розширився" not in text
    assert "приблизно на 26 км²" in text


def test_kostiantynivka_extended_not_new_2026_11_29():
    """29.11: біля Костянтинівки додалося ~1 км² до давньої зони – бот писав «з'явився новий»."""
    g = grey_day("2026-11-28", "2026-11-29")
    text = tracker.penetration_sentence(g)
    if "Костянтинівк" in text:   # якщо місто в тексті – лише «розширився»
        assert "з'явився новий район проникнення" not in text.split("Костянтинівк")[0][-80:]
        assert "розширився" in text


def test_crosscheck_foreign_place_is_skipped():
    """4.12: «Козачої Лопані» (Харківщина) за основою слова потрапило в Луганщину – хибна ⚠️."""
    t = datetime(2026, 12, 2, 23, 17, tzinfo=tracker.KYIV)
    raw = [{"id": 1, "time": t, "text": "Ворог просунувся поблизу Козачої Лопані."}]
    res = {k: {"newly_km2": 0, "deocc_km2": 0} for k in tracker.OBLASTS}
    warn, _ = tracker.crosscheck_messages(raw, [], res, "2026-12-04", tracker.get_settlements(), {},
                                          tracker.get_oblasts())
    assert warn == []


def test_crosscheck_grey_change_explains_message():
    """4.12: «зачистка поблизу Добропілля» – сіра зона зменшилась; це не розбіжність."""
    g = grey_day("2026-12-03", "2026-12-04")
    t = datetime(2026, 12, 3, 22, 31, tzinfo=tracker.KYIV)
    raw = [{"id": 2, "time": t, "text": "Сили Оборони України здійснили зачистку поблизу Добропілля."}]
    res = {k: {"newly_km2": 0, "deocc_km2": 0} for k in tracker.OBLASTS}
    warn, _ = tracker.crosscheck_messages(raw, [], res, "2026-12-04", tracker.get_settlements(),
                                          {"donetsk": g}, tracker.get_oblasts())
    assert warn == []


def test_crosscheck_real_mismatch_is_reported():
    """Контроль: повідомлення про наш пункт без жодних змін поруч – ⚠️ має бути."""
    t = datetime(2026, 12, 3, 3, 0, tzinfo=tracker.KYIV)
    raw = [{"id": 3, "time": t, "text": "Ворог просунувся у Костянтинівці."}]
    res = {k: {"newly_km2": 0, "deocc_km2": 0} for k in tracker.OBLASTS}
    warn, _ = tracker.crosscheck_messages(raw, [], res, "2026-12-04", tracker.get_settlements(), {},
                                          tracker.get_oblasts())
    assert len(warn) == 1


def test_month_label_is_previous_month_2026_12_01():
    """1.12: місячна мапа й шапка відео написали «за грудень 2026», а мало бути «за листопад 2026»."""
    from datetime import date, timedelta
    last_row = "2026-12-01"   # місяць закінчується 1-м числом наступного
    m = datetime.strptime(last_row, "%Y-%m-%d") - timedelta(days=1)
    assert tracker.MONTHS_UA[m.month - 1].startswith("листопад")


def test_grey_to_occupied_is_not_shrink_2026_12_03():
    """3.12: сіра зона біля Костянтинівки стала окупованою (Іванопілля, 4,56 км²) – це окупація,
    а не «зменшився район проникнення»."""
    g = grey_day("2026-12-02", "2026-12-03")
    assert "зменшився" not in tracker.penetration_sentence(g)


def test_grey_to_occupied_is_not_shrink_2026_11_29():
    """29.11: Червоне, 2,87 км² із сірої зони стало окупованим – не «зменшився біля Часового Яру»."""
    g = grey_day("2026-11-28", "2026-11-29")
    assert "Часового Яру на мапі DeepState зменшився" not in tracker.penetration_sentence(g)
