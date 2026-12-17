"""Звіт аналітики на вимогу — кнопками в гілці «Аналітика» службової групи.

Як це працює (з 8.12.2026, замість Make): Telegram надсилає натискання в «прийомну» на Cloudflare
(worker/worker.js, безкоштовно). Меню «📊 Замовити звіт → соцмережа → період» гортається там миттєво;
коли обрано період, «прийомна» запускає цю задачу на GitHub і передає їй натискання (параметр update, base64).
Задача відповідає «⏳ Готую…» і віддає список звітів наступному кроку (analytics.py).
Звіт приходить приблизно за хвилину після натискання (рідко – до кількох хвилин, коли GitHub завантажений).

Встановити чи оновити «прийомну»: Actions → «Кнопки аналітики – Cloudflare» → Run workflow
(вона ж публікує й закріплює меню).

Як попросити звіт:
• закріплене повідомлення бота → «📊 Замовити звіт» → соцмережа → Доба / 7 днів / 30 днів;
• «✏️ Інший період» – бот спитає число днів (1–90), дату (3.12) чи проміжок (3.12–12.12) (з 14.12.2026);
• або написати в групі /report 5 (усі соцмережі, від 1 до 90 днів).

Меню зникло: написати /start у гілці «Аналітика».
"""
import json
import os
import re
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

TOK = os.getenv("ANALYTICS_BOT_TOKEN", "").strip()
CHAT = os.getenv("ANALYTICS_CHAT_ID", "").strip() or os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
THREAD = os.getenv("THREAD_ANALYTICS", "5")
API = f"https://api.telegram.org/bot{TOK}/"
BUTTONS = [(1, "Доба"), (7, "7 днів"), (30, "30 днів")]   # 8.12.2026: як у соцмереж; 3 і 14 днів – через «Інший період»
# Меню «соцмережа → період» (рішення Юлі 3–4.12.2026): рядок на соцмережу, натискання одне – одразу звіт лише про неї.
# Двокрокове меню (спершу соцмережа, потім період) тут повільне: кожне натискання – окремий запуск на GitHub.
PLATFORMS = [("fb_yellow", "🟡 Жовта FB"), ("fb_white", "⚪ Біла FB"), ("instagram", "📸 Instagram"),
             ("threads", "🧵 Threads"), ("tiktok", "🎵 TikTok"), ("youtube", "▶️ YouTube"), ("telegram", "✈️ Telegram"),
             ("site", "🌐 Сайт – повний звіт"), ("site_traffic", "🌐 Сайт: відвідування і джерела"),
             ("site_content", "🌐 Сайт: що заходить"), ("site_audience", "🌐 Сайт: аудиторія"),
             ("prime", "⏰ Коли публікувати")]
PLAT_KEYS = {k for k, _ in PLATFORMS}


def keyboard() -> dict:
    """8.12.2026: одна кнопка, як меню в боті водоканалу; далі меню гортає «прийомна» (worker/worker.js)."""
    return {"inline_keyboard": [[{"text": "📊 Замовити звіт", "callback_data": "m:plat"}]]}


def job_key(job: str) -> str:
    """«all:7» → «7» (так повний звіт записано в .analytics_last.json), «fb_white:1» → без змін."""
    if job.startswith("article:"):
        return job
    plat, d = job.split(":")
    return d if plat == "all" else job


def job_label(job: str) -> str:
    if job.startswith("article:"):   # 11.12.2026: «🔎 Аналіз статті»
        return "аналіз статті"
    plat, d = job.split(":")
    rm = re.match(r"d(\d{8})-(\d{8})$", d)
    if rm:   # 14.12.2026: конкретні дати
        f, t = (datetime.strptime(x, "%Y%m%d") for x in rm.groups())
        per = f"{f:%d.%m}" if f == t else f"{f:%d.%m}–{t:%d.%m}"
        name = dict(PLATFORMS).get(plat)
        return f"{name} за {per}" if name else f"звіт за {per}"
    per = "добу" if d == "1" else f"{d} дн."
    name = dict(PLATFORMS).get(plat)
    return f"{name} за {per}" if name else f"звіт за {per}"


BTN_MSGS: list[int] = []   # id повідомлення з кнопками, під яким натиснули (щоб потім перенести кнопки вниз)


def tg(method: str, **data) -> dict:
    # до 3 спроб при обриві зв'язку (27.11.2026: «Connection reset by peer» на sendMessage – кнопки зникли)
    err = ""
    for attempt in range(3):
        try:
            r = requests.post(API + method, json=data, timeout=40).json()
            # 17.12.2026: усе, що бот пише в гілку «Аналітика» (крім закріпленого меню), – на нічне чищення
            if (method == "sendMessage" and str(data.get("message_thread_id")) == str(THREAD)
                    and data.get("text") != MENU_TEXT and r.get("ok")):
                import cleanup_track
                cleanup_track.track([r["result"]["message_id"]])
            return r
        except Exception as e:  # noqa: BLE001
            err = str(e)
            time.sleep(3 * (attempt + 1))
    return {"ok": False, "error": err}


def remove_old_buttons() -> None:
    """Перед новими кнопками прибрати старі, щоб у гілці не було двох наборів (25.11.2026).
    8.12.2026: бот пам'ятає номер свого меню (ключ "menu_msg" у .analytics_last.json) – знаходить його,
    навіть якщо в інших гілках Суперчату потім щось закріпили. Запасний шлях – останнє закріплене в групі."""
    ids = []
    saved = _state_get("menu_msg")
    if saved:
        ids.append(saved)
    pin = (tg("getChat", chat_id=CHAT).get("result") or {}).get("pinned_message") or {}
    me = (tg("getMe").get("result") or {}).get("id")
    if pin.get("reply_markup") and me and (pin.get("from") or {}).get("id") == me:
        ids.append(pin["message_id"])
    for mid in dict.fromkeys(ids):
        r = tg("deleteMessage", chat_id=CHAT, message_id=mid)
        print(f"Старе меню {mid}:", "видалено" if r.get("ok") else r.get("description", r))
        if not r.get("ok"):   # 14.12.2026: старше 48 год бот не видаляє – хоча б відкріпити й прибрати кнопку
            tg("unpinChatMessage", chat_id=CHAT, message_id=mid)
            tg("editMessageReplyMarkup", chat_id=CHAT, message_id=mid, reply_markup={"inline_keyboard": []})
    _state_set("menu_msg", 0)


MENU_TEXT = ("<b>Аналітика – соцмережі й сайт АКМЦ</b>\n\n"
                "🤖 Що робить – збирає охоплення, підписників і топ-дописи з Telegram, жовтої й білої FB, "
                "Instagram, Threads, TikTok і YouTube, а також сайту acmc.ua. У дужках – зміна до попереднього такого самого періоду.\n\n"
                "🌐 Сайт – ще одне меню: 🚪 Відвідування і джерела · 💛 Що заходить (теми – для журналістів) · "
                "👥 Аудиторія · 🗂 Повний звіт. ⚠️ Ботів бот визначає приблизно; Google (пошук, Discover) – на 2–3 дні "
                "раніше, ніж сайт; аудиторію краще брати за 30 днів. Що точне, а що ні – в інструкції нижче.\n\n"
                "⏰ Коли публікувати – о котрій годині дописи редакції за 90 днів набирали найбільше (жовта й біла FB, "
                "Instagram, Threads) і коли читають сайт; «Що перевірити» – години, де дописів поки замало. "
                "⚖️ У звіті «🟡 Жовта FB» – баланс: охоплення у Facebook ↔ переходи на сайт (тест форматів, підсумок 28.12).\n\n"
                "🔎 Аналіз статті – надішліть посилання на статтю acmc.ua: перегляди, звідки прийшли (з мітками FB), "
                "час читання, міста, години, стать і вік (якщо читачів досить), запити в Google.\n\n"
                "📥 Що приходить у цю гілку – щопонеділка о 10:00 короткий «Тиждень у цифрах», подробиці – кнопками нижче. Звіт на вимогу приходить "
                "приблизно за хвилину, видно, хто замовив.\n\n"
                "✅ Що робити – «📊 Замовити звіт» → своя соцмережа → "
                "період. «📅 Минулий місяць» – календарний місяць (для звітів донорам). «✏️ Інший період» – напишіть "
                "кількість днів (<b>14</b>), дату (<b>3.12</b>) або проміжок (<b>3.12–12.12</b>), до 90 днів, не пізніше вчора. "
                "За минулі дати: зміна підписників – з 13.11.2026, «що дало охоплення» – з 29.11.2026, UTM-мітки – з 30.11.2026. "
                "«← Назад» – крок назад; "
                "меню саме повертається на початок за хвилину. Кнопка зникла – напишіть сюди <code>/start</code>.\n\n"
                "📄 Докладна інструкція – «06 Аналітика – щотижневий звіт і YouTube»:\n"
                "https://docs.google.com/document/d/1wYz3L-i1epbqqXegDXzSZL1_r19n77pn5a332NBSDEE/edit\n\n"
                "🧹 Щоночі о 3:00 гілка очищується (лишається тільки це повідомлення) – потрібний звіт перешліть собі.")


def send_menu(silent: bool = False) -> dict:
    """Повідомлення-інструкція з кнопкою «📊 Замовити звіт»."""
    return tg("sendMessage", chat_id=CHAT, message_thread_id=int(THREAD), reply_markup=keyboard(), parse_mode="HTML",
              disable_web_page_preview=True, disable_notification=silent, text=MENU_TEXT)


def setup() -> None:
    r = send_menu()
    print("Кнопки:", "опубліковано" if r.get("ok") else r)
    if r.get("ok"):
        tg("pinChatMessage", chat_id=CHAT, message_id=r["result"]["message_id"], disable_notification=True)
        _state_set("menu_msg", r["result"]["message_id"])


SHORT_FILE = ".analytics_last.json"   # той самий файл, що зберігає кеш GitHub Actions; ключ "short_btn"


def _state_get(key: str) -> int | None:
    try:
        return int(json.load(open(SHORT_FILE)).get(key) or 0) or None
    except Exception:  # noqa: BLE001
        return None


def _state_set(key: str, mid: int) -> None:
    try:
        try:
            data = json.load(open(SHORT_FILE))
        except Exception:  # noqa: BLE001
            data = {}
        data[key] = mid
        json.dump(data, open(SHORT_FILE, "w"))
    except Exception as e:  # noqa: BLE001
        print(f"Не вдалося запам'ятати {key}:", e)


def _short_get() -> int | None:
    return _state_get("short_btn")


def _short_set(mid: int) -> None:
    _state_set("short_btn", mid)


def move_buttons_down(prep_ids: list[int]) -> None:
    """Після звіту на вимогу (варіант 1, рішення Юлі 26.11.2026): довгий опис із кнопками закріплений угорі
    й не чіпаємо; прибираємо «⏳ Готую…» і попередній короткий рядок, а внизу публікуємо новий короткий
    «Звіт на вимогу:» з тими самими кнопками (не закріплюємо)."""
    for pid in prep_ids:
        tg("deleteMessage", chat_id=CHAT, message_id=pid)
    prev = _short_get()
    if prev:
        tg("deleteMessage", chat_id=CHAT, message_id=prev)
    # 8.12.2026 (Юля): після звіту кнопка «📊 Замовити звіт» знову внизу гілки (меню гортає «прийомна» Cloudflare)
    # 8.12.2026 (Юля): унизу – коротке повідомлення з кнопкою (повна інструкція лише в закріпленому)
    r = tg("sendMessage", chat_id=CHAT, message_thread_id=int(THREAD), reply_markup=keyboard(),
           disable_notification=True, text="Аналітика АКМЦ – оберіть звіт:")
    print("Кнопка внизу:", "опубліковано" if r.get("ok") else r)
    if r.get("ok"):
        _short_set(r["result"]["message_id"])


def set_webhook(url: str) -> None:
    """Telegram надсилатиме натискання кнопок і повідомлення боту одразу на адресу Make."""
    r = tg("setWebhook", url=url, allowed_updates=["message", "callback_query"], drop_pending_updates=True)
    print("Вебхук:", "встановлено" if r.get("ok") else r)


def updates_from_env() -> list[dict] | None:
    """Натискання, передане з Make (base64 від JSON оновлення Telegram)."""
    raw = os.getenv("UPDATE_B64", "").strip()
    if not raw:
        return None
    import base64
    import json
    try:
        return [json.loads(base64.b64decode(raw).decode("utf-8"))]
    except Exception as e:  # noqa: BLE001
        print("Не вдалося прочитати update:", e)
        return []


def recent_reports(minutes: int = 10) -> dict:
    """Звіти, надіслані менше ніж `minutes` тому: {днів: [час, id]} з файлу .analytics_last.json
    (його пише analytics.remember_report, між запусками зберігає кеш GitHub Actions). Немає файлу — порожньо."""
    try:
        data = json.load(open(".analytics_last.json"))
        now = time.time()
        return {k: v for k, v in data.items() if isinstance(v, list) and now - v[0] < minutes * 60}
    except Exception:  # noqa: BLE001
        return {}


RESTORE = False   # хтось написав /start — опублікувати кнопки заново
WHO: dict[str, str] = {}   # «соцмережа:днів» → хто замовив звіт (видно в гілці «Аналітика», з 25.11.2026)


def _name(u: dict) -> str:
    return " ".join(x for x in [(u or {}).get("first_name", ""), (u or {}).get("last_name", "")] if x).strip() or "хтось"


def collect() -> list[str]:
    """Забирає нові запити; повертає список «соцмережа:днів» («all:7» – повний), без повторів, до 3 за раз."""
    res = updates_from_env()
    if res is None:   # запасний шлях без Make (працює, лише поки вебхук не встановлено)
        upd = tg("getUpdates", timeout=0, allowed_updates=["message", "callback_query"])
        if not upd.get("ok"):
            print("getUpdates:", upd)
            return []
        res = upd.get("result", [])
        if res:   # підтверджуємо отримане, щоб не обробити вдруге
            tg("getUpdates", offset=res[-1]["update_id"] + 1, timeout=0)
    days: list[str] = []
    for u in res:
        cq = u.get("callback_query")
        if cq:
            msg = cq.get("message") or {}
            if str(msg.get("chat", {}).get("id")) != CHAT:
                continue
            if cq.get("data") == "ask" and cq.get("id"):   # 8.12.2026: «✏️ Інший період» – бот питає кількість днів
                tg("answerCallbackQuery", callback_query_id=cq["id"])
                tg("sendMessage", chat_id=CHAT, message_thread_id=int(THREAD), disable_notification=True,
                   text=f"✏️ {_name(cq.get('from'))}, за скільки днів зробити звіт (усі соцмережі)? "
                        "Напишіть число від 1 до 90 у відповідь на це повідомлення.",
                   reply_markup={"force_reply": True, "selective": True, "input_field_placeholder": "Напр. 14"})
                continue
            art = re.match(r"art:(/[A-Za-z0-9\-_/.%~]+/)$", cq.get("data", ""))
            if art:   # 11.12.2026: «🔎 Аналіз статті» (посилання прийняла «прийомна» Cloudflare)
                job = f"article:{art.group(1)}"
                days.append(job)
                WHO.setdefault(job, _name(cq.get("from")))
                continue
            m = re.match(r"rep:(?:([a-z_]+):)?(\d+|d\d{8}-\d{8})$", cq.get("data", ""))
            if msg.get("message_id"):
                BTN_MSGS.append(int(msg["message_id"]))
            if cq.get("id"):   # з «прийомної» Cloudflare id немає – там уже відповіли
                tg("answerCallbackQuery", callback_query_id=cq["id"], text="Прийнято, звіт буде за кілька хвилин")
            if m:
                plat = m.group(1) if m.group(1) in PLAT_KEYS else "all"
                per = m.group(2)
                job = f"{plat}:{per}" if per.startswith("d") else f"{plat}:{max(1, min(90, int(per)))}"
                days.append(job)
                WHO.setdefault(job, _name(cq.get("from")))
            continue
        msg = u.get("message") or {}
        if str(msg.get("chat", {}).get("id")) != CHAT:
            continue
        text = (msg.get("text") or "").strip()
        # кнопки зникли — повернути (12.11.2026); лише «/start» у гілці «Аналітика»: «/start» в інших гілках
        # Суперчату (напр. для Меморіал-бота) кнопки не чіпає (25.11.2026)
        if re.match(r"^/(start|buttons|knopky)(@\w+)?\b", text) and str(msg.get("message_thread_id")) == str(THREAD):
            global RESTORE
            RESTORE = True
            continue
        m = re.match(r"^/report(?:@\w+)?\s+(\d+)", text) or (
            re.match(r"^(\d+)", text) if (msg.get("reply_to_message") or {}).get("from", {}).get("is_bot") else None)
        if m:
            job = f"all:{max(1, min(90, int(m.group(1))))}"
            days.append(job)
            WHO.setdefault(job, _name(msg.get("from")))
    out = []
    for d in days:
        if d not in out:
            out.append(d)
    return out[:3]


if __name__ == "__main__":
    if not TOK or not CHAT:
        print("Немає ANALYTICS_BOT_TOKEN або чату — пропускаю.")
        sys.exit(0)
    if os.getenv("REFRESH_OLD", "").strip():   # окремий крок після звітів
        move_buttons_down([int(x) for x in os.getenv("PREP_IDS", "").split() if x.isdigit()])
        sys.exit(0)
    if os.getenv("WEBHOOK_URL", "").strip():
        set_webhook(os.getenv("WEBHOOK_URL").strip())
    if os.getenv("SETUP") == "1":
        remove_old_buttons()
        setup()
    days = collect()
    if RESTORE:
        remove_old_buttons()
        setup()
    fresh = recent_reports()
    for d in list(days):   # той самий звіт уже готували менше ніж 10 хв тому — показуємо його (12.11.2026)
        if job_key(d) in fresh:
            ts, mid = fresh[job_key(d)]
            at = datetime.fromtimestamp(ts, ZoneInfo("Europe/Kyiv")).strftime("%H:%M")
            tg("sendMessage", chat_id=CHAT, message_thread_id=int(THREAD), disable_notification=True,
               text=f"👆 {job_label(d)[0].upper() + job_label(d)[1:]} уже готували о {at} — ось. Новий можна замовити через 10 хв.",
               reply_parameters={"message_id": mid, "allow_sending_without_reply": True})
            days.remove(d)
    prep: list[int] = []
    for d in days:
        r = tg("sendMessage", chat_id=CHAT, message_thread_id=int(THREAD), text=f"⏳ Готую: {job_label(d)}…\n👤 Замовлення: {WHO.get(d, 'хтось')}",
               disable_notification=True)
        if r.get("ok"):
            prep.append(r["result"]["message_id"])
    print("Запити:", days or "немає")
    gh_out = os.getenv("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a") as fh:
            fh.write(f"days={' '.join(map(str, days))}\n")
            fh.write(f"old_btn={'1' if days else ''}\n")   # після кожного звіту на вимогу – короткі кнопки внизу
            fh.write(f"prep={' '.join(map(str, prep))}\n")
            # хто замовив — у сам звіт (26.11.2026): повідомлення «⏳ Готую…» після звіту видаляється
            clean = {d: re.sub(r"[;=\r\n]", " ", WHO.get(d, "")) for d in days}
            fh.write("who=" + ";".join(f"{job_key(d)}={clean[d]}" for d in days) + "\n")
