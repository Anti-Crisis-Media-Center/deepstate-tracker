"""17.12.2026: службова – чи може бот аналітики видаляти чужі повідомлення в Суперчаті."""
import os, requests
tok = os.getenv("ANALYTICS_BOT_TOKEN", "").strip(); chat = os.getenv("ANALYTICS_CHAT_ID", "").strip()
api = f"https://api.telegram.org/bot{tok}/"
me = requests.get(api + "getMe", timeout=20).json()["result"]["id"]
m = requests.get(api + "getChatMember", params={"chat_id": chat, "user_id": me}, timeout=20).json().get("result", {})
print("Статус бота:", m.get("status"), "| може видаляти:", m.get("can_delete_messages"), "| закріплювати:", m.get("can_pin_messages"))
