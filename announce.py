"""Одноразове оголошення в гілку «Аналітика» (14.12.2026) – після надсилання файл видаляємо."""
import os, sys, requests
TOK = os.getenv("ANALYTICS_BOT_TOKEN", "")
CHAT = os.getenv("ANALYTICS_CHAT_ID", "").strip() or os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
# старе меню 1562 бот не зміг видалити (старше 48 год) – відкріплюємо й прибираємо з нього кнопку
for m, kw in (("unpinChatMessage", {"message_id": 1562}), ("editMessageReplyMarkup", {"message_id": 1562, "reply_markup": {"inline_keyboard": []}})):
    rr = requests.post(f"https://api.telegram.org/bot{TOK}/{m}", json={"chat_id": CHAT, **kw}, timeout=30).json()
    print(m, "ok" if rr.get("ok") else rr.get("description"))
if os.getenv("ANALYTICS_DRY_RUN", "").lower() in ("1", "true"):
    print("dry run"); sys.exit(0)
TEXT = ("🆕 <b>Звіт тепер можна замовити за конкретну дату або проміжок</b>\n\n"
        "«📊 Замовити звіт» → майданчик → «✏️ Інший період» → напишіть:\n"
        "• <b>3.12</b> – один день;\n"
        "• <b>3.12–12.12</b> – проміжок;\n"
        "• <b>14</b> – останні 14 днів, як раніше.\n"
        "До 90 днів, не пізніше вчора (за сьогодні дані ще не повні).\n\n"
        "📅 Нова кнопка «Минулий місяць» – звіт за календарний місяць (наприклад, 1–30 листопада), зручно для звітів донорам.\n\n"
        "ℹ️ За минулі дати: зміна кількості підписників – з 13.11.2026, «що дало охоплення» – з 29.11.2026, "
        "переходи за UTM-мітками – з 30.11.2026. За раніші дати цих блоків не буде. "
        "TikTok і YouTube показують відео, опубліковані в ці дні, з переглядами за весь час.")
r = requests.post(f"https://api.telegram.org/bot{TOK}/sendMessage", json={
    "chat_id": CHAT, "message_thread_id": int(os.getenv("THREAD_ANALYTICS", "5")), "text": TEXT,
    "parse_mode": "HTML", "disable_web_page_preview": True}, timeout=30).json()
print("ok" if r.get("ok") else f"помилка: {r.get('description')}")
