"""Звіт аналітики на вимогу — кнопками в гілці «Аналітика» службової групи.

Як це працює (з 10.11.2026): Telegram одразу пересилає натискання кнопок у Make (вебхук),
Make запускає цю задачу на GitHub і передає їй натискання (параметр update, base64).
Задача відповідає «⏳ Готую…» і віддає список днів наступному кроку (analytics.py).
Звіт приходить через 2–5 хвилин після натискання.

Сценарій Make: «Webhooks → Custom webhook» (JSON pass-through) → «HTTP → Make a request»:
POST https://api.github.com/repos/Anti-Crisis-Media-Center/deepstate-tracker/actions/workflows/analytics-ondemand.yml/dispatches
тіло: {"ref":"main","inputs":{"update":"{{base64(1.value)}}"}}, токен GitHub — у заголовку Authorization.
Адресу вебхука Make бот отримує один раз: Run workflow → поле «webhook_url».

Як попросити звіт:
• кнопка під закріпленим повідомленням бота: Доба / 3 дні / 7 днів / 14 днів / 30 днів;
• або відповісти (Reply) на це повідомлення числом днів, напр. «5»;
• або написати в групі /report 5 (від 1 до 90 днів).

Перший раз (і якщо закріплене повідомлення загубилось): Actions → «Аналітика на вимогу»
→ Run workflow → поставити галочку «Опублікувати кнопки».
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
THREAD = os.getenv("THREAD_ANALYTICS", "587")
API = f"https://api.telegram.org/bot{TOK}/"
BUTTONS = [(1, "Доба"), (3, "3 дні"), (7, "7 днів"), (14, "14 днів"), (30, "30 днів")]


BTN_MSGS: list[int] = []   # id повідомлення з кнопками, під яким натиснули (щоб потім перенести кнопки вниз)


def tg(method: str, **data) -> dict:
    # до 3 спроб при обриві зв'язку (27.11.2026: «Connection reset by peer» на sendMessage – кнопки зникли)
    err = ""
    for attempt in range(3):
        try:
            return requests.post(API + method, json=data, timeout=40).json()
        except Exception as e:  # noqa: BLE001
            err = str(e)
            time.sleep(3 * (attempt + 1))
    return {"ok": False, "error": err}


def remove_old_buttons() -> None:
    """Перед новими кнопками прибрати старі (закріплене повідомлення цього бота з кнопками),
    щоб у гілці не було двох наборів (25.11.2026)."""
    pin = (tg("getChat", chat_id=CHAT).get("result") or {}).get("pinned_message") or {}
    me = (tg("getMe").get("result") or {}).get("id")
    if pin.get("reply_markup") and me and (pin.get("from") or {}).get("id") == me:
        tg("deleteMessage", chat_id=CHAT, message_id=pin["message_id"])


def setup() -> None:
    kb = {"inline_keyboard": [[{"text": t, "callback_data": f"rep:{d}"} for d, t in BUTTONS]]}
    r = tg("sendMessage", chat_id=CHAT, message_thread_id=int(THREAD), reply_markup=kb, parse_mode="HTML",
           text="📊 <b>Аналітика соцмереж АКМЦ</b>\n\n"
                "Щопонеділка о 10:00 сюди сам приходить звіт за тиждень: Telegram, Facebook, Instagram, "
                "Threads, TikTok і обидва YouTube-канали – охоплення, підписники, топ-дописи. "
                "У дужках – зміна до попереднього такого самого періоду.\n\n"
                "<b>Звіт на вимогу</b> – натисніть, за який період (рахується від цієї хвилини назад). "
                "Інший період – напишіть <code>/report</code>, пробіл і кількість днів (від 1 до 90), "
                "наприклад <code>/report 5</code>. Звіт приходить через 2–5 хвилин, видно, хто замовив.\n"
                "Після кожного звіту кнопки є й унизу гілки. Кнопки зникли – напишіть сюди <code>/start</code>.\n\n"
                "<i>Докладно – «06 Аналітика» в папці «00 Автоматизація АКМЦ – інструкції» на Google Диску АКМЦ.</i>")
    print("Кнопки:", "опубліковано" if r.get("ok") else r)
    if r.get("ok"):
        tg("pinChatMessage", chat_id=CHAT, message_id=r["result"]["message_id"], disable_notification=True)


SHORT_FILE = ".analytics_last.json"   # той самий файл, що зберігає кеш GitHub Actions; ключ "short_btn"


def _short_get() -> int | None:
    try:
        return int(json.load(open(SHORT_FILE)).get("short_btn") or 0) or None
    except Exception:  # noqa: BLE001
        return None


def _short_set(mid: int) -> None:
    try:
        try:
            data = json.load(open(SHORT_FILE))
        except Exception:  # noqa: BLE001
            data = {}
        data["short_btn"] = mid
        json.dump(data, open(SHORT_FILE, "w"))
    except Exception as e:  # noqa: BLE001
        print("Не вдалося запам'ятати короткі кнопки:", e)


def move_buttons_down(prep_ids: list[int]) -> None:
    """Після звіту на вимогу (варіант 1, рішення Юлі 26.11.2026): довгий опис із кнопками закріплений угорі
    й не чіпаємо; прибираємо «⏳ Готую…» і попередній короткий рядок, а внизу публікуємо новий короткий
    «Звіт на вимогу:» з тими самими кнопками (не закріплюємо)."""
    for pid in prep_ids:
        tg("deleteMessage", chat_id=CHAT, message_id=pid)
    prev = _short_get()
    if prev:
        tg("deleteMessage", chat_id=CHAT, message_id=prev)
    kb = {"inline_keyboard": [[{"text": t, "callback_data": f"rep:{d}"} for d, t in BUTTONS]]}
    r = tg("sendMessage", chat_id=CHAT, message_thread_id=int(THREAD), reply_markup=kb,
           disable_notification=True, text="Звіт на вимогу:")
    print("Короткі кнопки:", "опубліковано" if r.get("ok") else r)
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
WHO: dict[int, str] = {}   # днів → хто замовив звіт (видно в гілці «Аналітика», з 25.11.2026)


def _name(u: dict) -> str:
    return " ".join(x for x in [(u or {}).get("first_name", ""), (u or {}).get("last_name", "")] if x).strip() or "хтось"


def collect() -> list[int]:
    """Забирає нові запити; повертає список днів (без повторів, до 3 звітів за раз)."""
    res = updates_from_env()
    if res is None:   # запасний шлях без Make (працює, лише поки вебхук не встановлено)
        upd = tg("getUpdates", timeout=0, allowed_updates=["message", "callback_query"])
        if not upd.get("ok"):
            print("getUpdates:", upd)
            return []
        res = upd.get("result", [])
        if res:   # підтверджуємо отримане, щоб не обробити вдруге
            tg("getUpdates", offset=res[-1]["update_id"] + 1, timeout=0)
    days: list[int] = []
    for u in res:
        cq = u.get("callback_query")
        if cq:
            msg = cq.get("message") or {}
            if str(msg.get("chat", {}).get("id")) != CHAT:
                continue
            m = re.match(r"rep:(\d+)$", cq.get("data", ""))
            if msg.get("message_id"):
                BTN_MSGS.append(int(msg["message_id"]))
            tg("answerCallbackQuery", callback_query_id=cq["id"], text="Прийнято, звіт буде за кілька хвилин")
            if m:
                days.append(int(m.group(1)))
                WHO.setdefault(max(1, min(90, int(m.group(1)))), _name(cq.get("from")))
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
            days.append(int(m.group(1)))
            WHO.setdefault(max(1, min(90, int(m.group(1)))), _name(msg.get("from")))
    out = []
    for d in days:
        d = max(1, min(90, d))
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
        if str(d) in fresh:
            ts, mid = fresh[str(d)]
            per = "добу" if d == 1 else f"{d} дн."
            at = datetime.fromtimestamp(ts, ZoneInfo("Europe/Kyiv")).strftime("%H:%M")
            tg("sendMessage", chat_id=CHAT, message_thread_id=int(THREAD), disable_notification=True,
               text=f"👆 Звіт за {per} уже готували о {at} — ось він. Новий можна замовити через 10 хв.",
               reply_parameters={"message_id": mid, "allow_sending_without_reply": True})
            days.remove(d)
    prep: list[int] = []
    for d in days:
        per = "добу" if d == 1 else f"{d} дн."
        r = tg("sendMessage", chat_id=CHAT, message_thread_id=int(THREAD), text=f"⏳ Готую звіт за {per}…\n👤 Замовлення: {WHO.get(d, 'хтось')}",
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
            fh.write("who=" + ";".join(f"{d}={clean[d]}" for d in days) + "\n")
