"""16.12.2026 (хвиля 21.12, п. 8): підписи Reels – до 400 знаків, хештеги не губляться."""
import importlib
import os


def _t(monkeypatch):
    for k in ("WAVE2", "WAVE3", "WAVE4"):
        monkeypatch.setenv(k, "1")
    import tracker
    return importlib.reload(tracker)


def test_long_caption_fits_and_keeps_tags(monkeypatch):
    T = _t(monkeypatch)
    tags = "#Донеччина #DeepState #мапаDeepState #Білицьке #Костянтинівка"
    text = ("Донеччина: 0,03 км² деокупованих, +56,83 км² окупованих за листопад | мапа DeepState\n\n"
            "На Донеччині DeepState позначив деокупованими 0,03 км², окупованими – 56,83 км². Найближчі населені "
            "пункти: Ялта (деокупація); Білицьке, Софіївка, Костянтинівка, Часів Яр, Федорівка, Рай-Олександрівка "
            "(окупація).\n\nНа Луганщині змін немає.\n\nЗа даними DeepStateMap.\n\n" + T.FB_YELLOW_CTA + "\n\n" + tags)
    out = T.fit_reels_caption(text, tags)
    assert len(out) <= 400
    assert out.endswith(tags)
    assert "За даними DeepStateMap." in out and "Луганщин" in out
    assert "| мапа DeepState" in out.split("\n")[0]
    assert "Костянтинівка (окупація)" in out or "Костянтинівка," in out   # назва з хештегу лишається


def test_short_caption_untouched(monkeypatch):
    T = _t(monkeypatch)
    s = "Тема\n\nКоротко.\n\n#Донеччина"
    assert T.fit_reels_caption(s, "#Донеччина") == s


def test_apportion_sum_equals_total(monkeypatch):
    T = _t(monkeypatch)
    assert T._apportion([3.554, 3.424], 6.98) == [3.56, 3.42]
    assert abs(sum(T._apportion([1.111, 2.222, 3.333], 6.67)) - 6.67) < 1e-9
    assert T._apportion([1.0, 1.0], 3.0) is None


def test_frame_check():
    from PIL import Image, ImageDraw
    import change_map
    img = Image.new("RGB", (1080, 1350), (14, 20, 38))
    ImageDraw.Draw(img).text((40, 40), "Донеччина", fill=(255, 255, 255))
    assert change_map.frame_check(img, 300) == []
    ImageDraw.Draw(img).rectangle([1060, 100, 1075, 120], fill=(255, 255, 255))   # текст заліз на праве поле
    assert change_map.frame_check(img, 300) == ["текст шапки виходить за рамку (праве поле)"]
