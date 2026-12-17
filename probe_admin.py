"""17.12.2026: службова – чи може бот аналітики видаляти чужі повідомлення в Суперчаті."""
import os, requests
tok = os.getenv("ANALYTICS_BOT_TOKEN", "").strip(); chat = os.getenv("ANALYTICS_CHAT_ID", "").strip()
api = f"https://api.telegram.org/bot{tok}/"
me = requests.get(api + "getMe", timeout=20).json()["result"]["id"]
rr = requests.get(api + "getChatMember", params={"chat_id": chat or "-1003946430136", "user_id": me}, timeout=20).json(); m = rr.get("result", {}); print("chat задано:", bool(chat), "| ok:", rr.get("ok"), rr.get("description", ""))
print("Статус бота:", m.get("status"), "| може видаляти:", m.get("can_delete_messages"), "| закріплювати:", m.get("can_pin_messages"))
