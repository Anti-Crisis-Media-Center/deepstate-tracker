"""Щотижнева перевірка кнопок аналітики (8.12.2026, запобіжник без ШІ).

Запускається після понеділкового звіту (analytics.yml). Перевіряє, що бот аналітики досі надсилає натискання
в «прийомну» Cloudflare і що вона відповідає. Якщо ні – пише в гілку «Помилки» Суперчату.
Усе гаразд – мовчить (лише рядок у журналі).
"""
import os
import time

import requests

TOK = os.getenv("ANALYTICS_BOT_TOKEN", "").strip()
CHAT = os.getenv("ANALYTICS_CHAT_ID", "").strip() or os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
THREAD_ERRORS = 3
WORKER = "https://acmc-analytics.acmc-ua.workers.dev"
FIX = ("Що робити: GitHub → Actions → «Кнопки аналітики – Cloudflare» → Run workflow. "
       "Докладно – інструкція «06б Кнопки аналітики — Cloudflare».")


def problems() -> list[str]:
    out = []
    try:
        info = requests.get(f"https://api.telegram.org/bot{TOK}/getWebhookInfo", timeout=30).json().get("result") or {}
    except Exception as e:  # noqa: BLE001
        return [f"не вдалося спитати Telegram про стан кнопок ({e})"]
    if "acmc-analytics" not in (info.get("url") or ""):
        out.append("бот аналітики більше не надсилає натискання в Cloudflare – кнопки, найімовірніше, мовчать")
    last = info.get("last_error_date") or 0
    if last and time.time() - last < 7 * 86400:
        out.append(f"Telegram за останній тиждень не зміг достукатися до кнопок: {info.get('last_error_message') or 'без пояснення'}")
    if (info.get("pending_update_count") or 0) > 50:
        out.append(f"у черзі {info['pending_update_count']} необроблених натискань/повідомлень")
    try:
        r = requests.get(WORKER, timeout=30)
        if r.status_code != 200:
            out.append(f"«прийомна» Cloudflare відповідає помилкою {r.status_code}")
    except Exception as e:  # noqa: BLE001
        out.append(f"«прийомна» Cloudflare не відповідає ({e.__class__.__name__})")
    return out


if __name__ == "__main__":
    if not TOK or not CHAT:
        print("Немає ключа бота аналітики або чату – пропускаю.")
        raise SystemExit(0)
    found = problems()
    if not found:
        print("Кнопки аналітики: усе гаразд.")
        raise SystemExit(0)
    text = "⚠️ Кнопки аналітики: " + "; ".join(found) + ".\n\n" + FIX
    print(text)
    requests.post(f"https://api.telegram.org/bot{TOK}/sendMessage", timeout=30,
                  json={"chat_id": CHAT, "message_thread_id": THREAD_ERRORS, "text": text})
