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
        if T.WAVE6:   # 30.12: добовий на жовтій – новий заклик, без першого коментаря
            say("Жовта FB (добовий), без першого коментаря:\n\n" + T.build_fb_teaser(label, res, names, T.FB_YELLOW_CTA))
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


def summary(item: dict) -> None:
    """9.12.2026 (прев'ю хвилі 14.12): тижневий/місячний підсумок ПОВНІСТЮ, як вийде на всіх майданчиках –
    Telegram (текст + мапи), Threads, жовта, сторіз (мапою), відео й тексти для «Рілзів». Нічого не публікує."""
    kind = item["kind2"]
    chat = os.getenv("TELEGRAM_ALERT_CHAT_ID", "")
    if item.get("quiet"):   # тиждень без змін: майбутні дати (файлів змін немає), усі зміни – нуль
        base = [x for x in T.read_history()][-7:]
        rows, d = [], date.fromisoformat(item["to"]) - timedelta(days=6)
        for i, r in enumerate(base):
            r = dict(r)
            r["date"] = (d + timedelta(days=i)).isoformat()
            r["compared_with"] = (d + timedelta(days=i - 1)).isoformat()
            for k in T.OBLASTS:
                for c in ("newly_occupied_km2", "deoccupied_km2", "to_grey_km2"):
                    r[f"{k}_{c}"] = "0"
                for c in ("newly_places", "deoccupied_places", "to_grey_places", "penetration_cities"):
                    r[f"{k}_{c}"] = ""
            rows.append(r)
    else:
        rows = [x for x in T.read_history() if item["from"] < x["date"] <= item["to"]]
    d1 = rows[-1]["date"]
    start = min(x["compared_with"] for x in rows)
    label = None
    if kind == "month":
        m = date.fromisoformat(d1) - timedelta(days=1)
        label = f"{T.MONTHS_UA[m.month - 1]} {m.year}"
    story_date = (label[0].upper() + label[1:]) if label else T._period_label(start, d1)
    cover = T.COVER_WEEK if kind == "week" else getattr(T, "COVER_MONTH", T.COVER_WEEK)
    text = T.build_summary(kind, rows, start, d1, label)
    nets = {k: T._net_period(rows, k) for k in T.OBLASTS}
    rp = {k: [p for x in rows for p in (x.get(f"{k}_newly_places") or "").split("; ") if p] for k in T.OBLASTS}
    main_k = max(T.OBLASTS, key=lambda k: abs(nets.get(k) or 0))
    mp = None
    if not item.get("quiet"):
        mp = T.make_change_map(kind, [x["date"] for x in rows], nets, rp, f"map_{kind}.jpg", T._change_areas(rows, main_k))
    if not mp and T.period_quiet(rows):
        a_ = (date.fromisoformat(rows[0]["date"]) - timedelta(days=1)).isoformat()
        mp = T.quiet_period_map(kind, f"за тиждень, {T._period_label(a_, d1)}" if kind == "week" else f"за {label}")
    extra = T.EXTRA_MAPS.get(mp, []) if mp else []
    say(f"🧪 ── {item.get('title', story_date)} ──\n1) Telegram:")
    T.DRY_RUN = False
    try:
        T.publish(text, T._tg_image(mp) or cover, True, extra, chat, T.THREAD_TESTS)
    finally:
        T.DRY_RUN = True
    fb_text = T.build_fb_summary_teaser(kind, rows, label)
    if mp:
        maps = [mp] + extra
        for i, m_ in enumerate(maps):
            _photo(T.ig_version(m_), (f"2) Threads – карусель {i + 1}/{len(maps)}" if len(maps) > 1 else "2) Threads")
                   + (f" ({len(fb_text)} знаків з 500):\n\n{fb_text}" if i == 0 else ""))
    say("3) Жовта FB (у тиждень картинки):\n\n" + T.build_yellow_summary(kind, rows, label))
    os.environ["STORY_PREVIEW"] = "1"
    for i, m_ in enumerate([mp] + extra if mp else []):
        sm = next((x for x in (m_.with_name(m_.stem + "_story.jpg"), T.ig_version(m_)) if x and x.exists()), None)
        T.make_and_post_story(cover, story_date, [], kind, map_img=sm)
        _photo(T.DATA / "story.jpg", f"4) Сторіз {i + 1} (біла, жовта FB, Instagram) – мапою замість обкладинки")
    os.environ.pop("STORY_PREVIEW", None)
    say("5) Відео й тексти для «Рілзів» (тема першим рядком, хештеги, розташування, плейлист):")
    ig_text = (fb_text.replace(T.FB_WHITE_CTA, T.SUB_CTA_IG).replace(T.FB_PAGE_CTA, T.SUB_CTA_IG) + "\n\n"
               + T._tiktok_tags(T._rows_places(rows), T._rows_luhansk_changed(rows), text=fb_text))
    T.send_tiktok_pack(kind, rows, cover, story_date, start, mp,
                       T.reels_texts_for(kind, rows, label, fb_text, ig_text, False))


def main() -> None:
    req = json.loads((Path(__file__).parent / "request.json").read_text())
    T.WAVE2 = True   # 6.12.2026: хвиля 2 увімкнена – відео в прев'ю теж у новому вигляді
    import change_map as CM
    CM.WAVE2 = True
    if req.get("wave3"):   # 9.12: прев'ю хвилі 14.12 (сторіз мапою, спершу деокупація, назви, хештеги Reels)
        T.WAVE3 = CM.WAVE3 = True
        import story as ST
        ST.STORY_FEED_SHIFT = 35   # п. 1а: STORY_FEED_SAFE (вмикаємо 13.12 разом із хвилею)
    if req.get("wave4"):   # 16.12: прев'ю хвилі 21.12 (шапка, мінімапа, Reels ≤400, одна сума, чернетка 7:30)
        os.environ["WAVE4"] = "1"
        T.WAVE4 = CM.WAVE4 = True
        import video as VD   # noqa: F401 – читає change_map.WAVE4
    if req.get("wave5"):   # 30.12: хвиля «назви» (увімкнена 27.12) – прев'ю має малювати так само, як бот
        os.environ["WAVE5"] = "1"
        T.WAVE5 = CM.WAVE5 = True
    if req.get("wave6"):   # 30.12: міні-хвиля 4.01 – мапи за ділянками, заклики FB, перший кадр відео, жовта Reels ≤200
        os.environ["WAVE6"] = "1"
        T.WAVE6 = CM.WAVE6 = True
    if not req.get("to_reels"):   # 1.12.2026: "to_reels": true – пакет іде в «Рілзи» (заміна стертого), інакше в тести
        T.THREAD_TIKTOK = T.THREAD_TESTS
    today = date.today().isoformat()
    say("🧪 ПРЕВ'Ю (не публікується): " + req.get("note", "перевірка відео"))
    for item in req.get("items", []):
        kind = item["kind"]
        d1 = item.get("to") or today
        d0 = item.get("from") or (date.fromisoformat(d1) - timedelta(days=7 if kind == "week" else 30)).isoformat()
        if kind != "pics":   # 16.12: після «pics» кадри «до змін» (поетапне світіння у відео) мають малюватися знову
            os.environ.pop("NO_VIDEO_FRAMES", None)
        try:
            if kind == "day":
                day(item)
                continue
            if kind == "summary":
                summary(item)
                continue
            if kind == "pics":
                pics(item)
                continue
            if kind == "draft":   # 16.12: справжня чернетка з кнопкою «⛔ Не публікувати» (нічого не публікує)
                import subprocess
                say("🧪 Чернетка 7:30 – так вона виглядатиме щоранку (кнопку можна натиснути для перевірки):")
                env = {**os.environ, "DRAFT_ONLY": "1", "FORCE_RUN": "1", "WAVE2": "1", "WAVE3": "1", "WAVE4": "1"}
                env.pop("DRY_RUN", None)
                subprocess.run([sys.executable, str(Path(T.__file__).resolve())], env=env, timeout=1500, check=False)
                continue
            if kind == "draftcheck":   # 16.12: чи бачить бот натискання кнопки (як о 8:00)
                who = T.draft_stop_by(today)
                say(f"🧪 Перевірка кнопки: {'натиснуто – ' + who + '. О 8:00 бот нічого б не опублікував.' if who else 'натискань немає – о 8:00 допис вийшов би як звичайно.'}")
                continue
            os.environ.pop("NO_VIDEO_FRAMES", None)   # 6.12: після «pics» кадри «до змін» мають малюватися знову
            say(f"🧪 {'Тижневе' if kind == 'week' else 'Місячне'} відео: {d0} – {d1}")
            video(kind, d0, d1)
        except Exception as e:  # noqa: BLE001
            say(f"⚠️ Прев'ю {kind} не вдалося: {str(e)[:300]}")
    say("🧪 Кінець прев'ю. Зауваження – Claude в проєкт «Автоматизація редакції АКМЦ».")


if __name__ == "__main__":
    main()
