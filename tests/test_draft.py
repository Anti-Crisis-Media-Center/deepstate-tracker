"""16.12.2026 (хвиля 21.12, п. 1): кнопка «⛔ Не публікувати» – підтверджуємо лише свої натискання."""
import importlib


def _t(monkeypatch):
    monkeypatch.setenv("WAVE4", "1")
    import tracker
    return importlib.reload(tracker)


def test_poll_acks_only_leading_own(monkeypatch):
    T = _t(monkeypatch)
    calls = []

    def fake_tg(method, token, data, files=None):
        calls.append((method, data))
        if method == "getWebhookInfo":
            return {"result": {"url": ""}}
        if method == "getUpdates" and "offset" not in data:
            return {"result": [
                {"update_id": 10, "callback_query": {"id": "a", "data": "ds_stop:2026-12-21"}},
                {"update_id": 11, "callback_query": {"id": "b", "data": "kartky_stop:2026-12-21"}},
                {"update_id": 12, "callback_query": {"id": "c", "data": "ds_stop:2026-12-21"}},
            ]}
        return {"result": []}
    monkeypatch.setattr(T, "tg", fake_tg)
    mine = T._poll_buttons("x", "ds_stop")
    assert [m["id"] for m in mine] == ["a", "c"]
    acks = [d["offset"] for m, d in calls if m == "getUpdates" and "offset" in d]
    assert acks == [11]   # листівкову (11) не підтверджено


def test_poll_foreign_first_no_ack(monkeypatch):
    T = _t(monkeypatch)
    calls = []

    def fake_tg(method, token, data, files=None):
        calls.append((method, data))
        if method == "getWebhookInfo":
            return {"result": {}}
        if method == "getUpdates" and "offset" not in data:
            return {"result": [{"update_id": 5, "callback_query": {"id": "k", "data": "kartky_stop:2026-12-21"}},
                               {"update_id": 6, "callback_query": {"id": "d", "data": "ds_stop:2026-12-21"}}]}
        return {"result": []}
    monkeypatch.setattr(T, "tg", fake_tg)
    assert [m["id"] for m in T._poll_buttons("x", "ds_stop")] == ["d"]
    assert not [d for m, d in calls if m == "getUpdates" and "offset" in d]
