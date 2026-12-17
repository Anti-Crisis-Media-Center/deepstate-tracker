"""17.12.2026: номери повідомлень гілки «Аналітика» → «прийомна» Cloudflare, щоб щоночі о 3:00 їх прибрати
(див. worker/worker.js, cleanThread). Збій тут нічого не ламає."""
import hashlib
import os

import requests

WORKER = "https://acmc-analytics.acmc-ua.workers.dev"


def track(ids) -> None:
    ids = [int(i) for i in ids if i]
    tok = os.getenv("ANALYTICS_BOT_TOKEN", "").strip()
    if not ids or not tok or os.getenv("DRY_RUN", "0") == "1":
        return
    sec = hashlib.sha256(("acmc:" + tok).encode()).hexdigest()[:48]
    try:
        requests.post(WORKER + "/track", json={"ids": ids}, headers={"x-acmc-secret": sec}, timeout=15)
    except Exception as e:  # noqa: BLE001
        print("Нічне чищення: не вдалося записати", ids, e)
