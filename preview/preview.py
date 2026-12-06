"""Прев'ю відео в Суперчат АКМЦ, гілка «DeepState» (тести) – з 28.11.2026, замість видаленої «Тіні».

Запускається workflow «Прев'ю в Тести», коли Claude змінює файл preview/request.json
(у ньому – що саме показати). Нічого не публікує в канали й соцмережі й нічого не комітить.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

os.environ["TIKTOK_PREVIEW"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import tracker as T  # noqa: E402



def say(text: str) -> None:
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN", ""), os.getenv("TELEGRAM_ALERT_CHAT_ID", "")
    if token and chat:
        T.tg("sendMessage", token, {"chat_id": chat, "message_thread_id": T.THREAD_TESTS, "text": text})


def video(kind: str, d0: str, d1: str) -> None:
    rows = [x for x in T.read_history() if d0 < x["date"] <= d1]   # як у справжньому запуску: день «from» не входить (30.11)
    if not rows:
        say(f"🧪 Прев'ю {kind}: даних за {d0}–{d1} немає")
        return
    start = min(x["compared_with"] for x in rows)
    nets = {k: T._net_period(rows, k) for k in T.OBLASTS}
    rp = {k: [p for x in rows for p in (x.get(f"{k}_newly_places") or "").split("; ") if p] for k in T.OBLASTS}
    main = max(T.OBLASTS, key=lambda k: abs(nets.get(k) or 0))
    mp = T.make_change_map(kind, [x["date"] for x in rows], nets, rp, f"map_{kind}.jpg", T._change_areas(rows, main))
    lbl = T._period_label(start, d1)
    if kind == "month":   # як у справжньому запуску 1-го числа: «Листопад 2026» (рішення Юлі 28.11)
        m = date.fromisoformat(d1) - timedelta(days=1)   # «to» = 1-ше наступного місяця, як у справжньому запуску
        lbl = f"{T.MONTHS_UA[m.month - 1]} {m.year}"
        lbl = lbl[0].upper() + lbl[1:]
    cover = T.COVER_WEEK if kind == "week" else getattr(T, "COVER_MONTH", T.COVER_WEEK)
    T.send_tiktok_pack(kind, rows, cover, lbl, start, mp)


def day(item: dict) -> None:
    """4.12.2026: прев'ю ЗАВТРАШНЬОГО добового допису (текст + мапа + сторіз) у гілку «DeepState».
    Рахує так само, як справжній запуск о 8:00 (порівнює з сьогоднішнім ранковим знімком), але:
    • нічого не публікує в канали й соцмережі (DRY_RUN);
    • зберігає ЛИШЕ файл змін доби на машині GitHub – без нього назви й мапа бралися б із сьогоднішнього
      ранку (так помилився тест через daily.yml 4.12); у репозиторій нічого не комітиться."""
    os.environ.pop("TIKTOK_PREVIEW", None)
    when = item.get("now") or f"{(date.today() + timedelta(days=1)).isoformat()}T08:00:00+02:00"
    os.environ["NOW"] = when
    chat = os.getenv("TELEGRAM_ALERT_CHAT_ID", "")

    def save_changes_only(path, obj):
        path = Path(path)
        if path.parent == T.CHANGES_DIR:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    real_publish = T.publish

    def to_tests(text, image=T.COVER_IMAGE, silent=True, extra_images=None, chat_id=None, thread_id=None):
        T.DRY_RUN = False
        try:
            real_publish(text, image, True, extra_images, chat, T.THREAD_TESTS)
        finally:
            T.DRY_RUN = True

    def held(what, text, image, problems, extra_images=None):
        say("⚠️ Справжній запуск ПРИТРИМАВ би цей допис (текст ≠ мапа):\n• " + "\n• ".join(problems))
        to_tests(text, image, extra_images=extra_images)

    T.save_json = save_changes_only
    T.publish = to_tests
    T.hold_for_review = held
    say(f"🧪 Добовий допис, як вийде {when[8:10]}.{when[5:7]} о 8:00 (якщо до ранку мапа не зміниться):")
    T.main()
    story = T.DATA / "story.jpg"
    if story.exists():
        with story.open("rb") as fh:
            T.tg("sendPhoto", os.getenv("TELEGRAM_BOT_TOKEN", ""),
                 {"chat_id": chat, "message_thread_id": T.THREAD_TESTS, "caption": "🧪 Сторіз (прев'ю)"}, {"photo": fh})


def _photo(path, caption: str) -> None:
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN", ""), os.getenv("TELEGRAM_ALERT_CHAT_ID", "")
    if not (token and chat and Path(path).exists()):
        print("PHOTO", path, caption[:80])
        return
    with open(path, "rb") as fh:
        T.tg("sendPhoto", token, {"chat_id": chat, "message_thread_id": T.THREAD_TESTS,
                                  "caption": caption[:1024]}, {"photo": fh})


def _results(d: str) -> dict:
    row = next(r for r in T.read_history() if r["date"] == d)
    f = lambda k, c: float(row.get(f"{k}_{c}") or 0)  # noqa: E731
    pl = lambda k, c: [p for p in (row.get(f"{k}_{c}") or "").split("; ") if p]  # noqa: E731
    return {k: {"newly_km2": f(k, "newly_occupied_km2"), "deocc_km2": f(k, "deoccupied_km2"),
                "grey_km2": f(k, "to_grey_km2"), "newly_places": pl(k, "newly_places"),
                "deocc_places": pl(k, "deoccupied_places"), "grey_places": pl(k, "to_grey_places")}
            for k in T.OBLASTS}


def pics(item: dict) -> None:
    """Хвиля 2 (5.12.2026): мапи-картинки, сторіз і мапа тихого дня – на справжніх днях з історії.
    Нічого не публікує: лише картинки й тексти в гілку «DeepState»."""
    T.WAVE2 = True
    import change_map as CM
    CM.WAVE2 = True
    os.environ["NO_VIDEO_FRAMES"] = "1"
    os.environ["STORY_PREVIEW"] = "1"
    for d in item.get("dates", []):
        res = _results(d)
        names = {k: T.place_names([d], k) for k in T.OBLASTS if res[k]["newly_km2"] or res[k]["deocc_km2"]}
        (T.DATA / "map_day_story.jpg").unlink(missing_ok=True)
        mp = T.make_change_map("day", [d], {k: res[k]["newly_km2"] - res[k]["deocc_km2"] for k in T.OBLASTS},
                               {k: res[k]["newly_places"] + res[k]["deocc_places"] for k in T.OBLASTS}, "map_day.jpg",
                               totals={k: (res[k]["newly_km2"], res[k]["deocc_km2"]) for k in T.OBLASTS})
        quiet = not mp
        if quiet:
            mp = T.quiet_day_map(d)
        label = T.fmt_date(d)
        say(f"🧪 {label}{' – тихий день (мапа замість чорної обкладинки)' if quiet else ''}")
        if not mp:
            say("⚠️ мапу не вдалося намалювати")
            continue
        _photo(mp, "Telegram (квадрат). Текст допису – як зараз, лише дата словами: "
                   f"«DeepState: зміни за добу, {label}»")
        _photo(mp.with_name(mp.stem + "_45.jpg"),
               "Threads / жовта FB (4:5):\n\n" + T.build_fb_teaser(label, res, names, T.SUB_CTA))
        sm = next((x for x in (T.DATA / "map_day_story.jpg", T.DATA / "map_day_45.jpg") if x.exists()), None)
        T.make_and_post_story(T.COVER_IMAGE, T._date_label(date.fromisoformat(d)), [], map_img=sm)
        _photo(T.DATA / "story.jpg", f"Сторіз {label} (біла й жовта FB, Instagram)")
    for kind, d0, d1 in item.get("periods", []):
        rows = [x for x in T.read_history() if d0 < x["date"] <= d1]
        nets = {k: T._net_period(rows, k) for k in T.OBLASTS}
        rp = {k: [p for x in rows for p in (x.get(f"{k}_newly_places") or "").split("; ") if p] for k in T.OBLASTS}
        main_k = max(T.OBLASTS, key=lambda k: abs(nets.get(k) or 0))
        mp = T.make_change_map(kind, [x["date"] for x in rows], nets, rp, f"map_{kind}.jpg", T._change_areas(rows, main_k))
        if mp:
            _photo(mp.with_name(mp.stem + "_45.jpg"),
                   f"{'Тижнева' if kind == 'week' else 'Місячна'} мапа-картинка (4:5), нова шапка")


def main() -> None:
    req = json.loads((Path(__file__).parent / "request.json").read_text())
    T.WAVE2 = True   # 6.12.2026: хвиля 2 увімкнена – відео в прев'ю теж у новому вигляді
    import change_map as CM
    CM.WAVE2 = True
    if not req.get("to_reels"):   # 1.12.2026: "to_reels": true – пакет іде в «Рілзи» (заміна стертого), інакше в тести
        T.THREAD_TIKTOK = T.THREAD_TESTS
    today = date.today().isoformat()
    say("🧪 ПРЕВ'Ю (не публікується): " + req.get("note", "перевірка відео"))
    for item in req.get("items", []):
        kind = item["kind"]
        d1 = item.get("to") or today
        d0 = item.get("from") or (date.fromisoformat(d1) - timedelta(days=7 if kind == "week" else 30)).isoformat()
        try:
            if kind == "day":
                day(item)
                continue
            if kind == "pics":
                pics(item)
                continue
            os.environ.pop("NO_VIDEO_FRAMES", None)   # 6.12: після «pics» кадри «до змін» мають малюватися знову
            say(f"🧪 {'Тижневе' if kind == 'week' else 'Місячне'} відео: {d0} – {d1}")
            video(kind, d0, d1)
        except Exception as e:  # noqa: BLE001
            say(f"⚠️ Прев'ю {kind} не вдалося: {str(e)[:300]}")
    say("🧪 Кінець прев'ю. Зауваження – Claude в проєкт «Автоматизація редакції АКМЦ».")


if __name__ == "__main__":
    main()
