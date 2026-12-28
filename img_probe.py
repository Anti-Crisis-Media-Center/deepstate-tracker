"""28.12.2026: службова – чи віддає acmc.ua картинку ботам Telegram. Лише статуси."""
import requests
u = "https://acmc.ua/wp-content/uploads/2026/12/sl_1-4.jpg"
for ua in ["TelegramBot (like TwitterBot)", "Mozilla/5.0 Chrome/120", "facebookexternalhit/1.1", "python-requests/2.32"]:
    for i in range(2):
        try:
            r = requests.get(u, headers={"User-Agent": ua}, timeout=30)
            print(ua[:22], r.status_code, r.headers.get("cf-cache-status"), r.headers.get("content-type"), len(r.content), r.headers.get("cf-mitigated"))
        except Exception as e:
            print(ua[:22], "ERR", type(e).__name__)
