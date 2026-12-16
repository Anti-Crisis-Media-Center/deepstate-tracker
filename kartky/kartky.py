"""Листівки до визначних дат АКМЦ: календар → превʼю → публікація в соцмережах.

Як це працює (узгоджено з Юлею 18.11.2026):
• Дати — у Google-календарі «Визначні події АКМЦ». В описі події тексти під мітками,
  кожна мітка окремим рядком: #TG, #FB_БІЛА, #FB_ЖОВТА, #IG, #THREADS, #СТОРІЗ (+ необов'язкові #ALT і #СТОП).
  Стара мітка #FB = #FB_БІЛА (працює й далі, рішення 19.11: у шаблонах пишемо #FB_БІЛА, щоб було зрозуміло).
  Немає мітки — у цю мережу нічого не йде. Текст над першою міткою — нотатки, не публікується.
  У розділі #THREADS рядок «Тема: …» стає темою допису (topic_tag), а не текстом.
• Картки — на Диску АКМЦ, папка «03 Визначні дати АКМЦ (листівки для соцмереж)», підпапка
  «ММ.ДД Назва». Формат бот визначає за розміром: 1:1 → Telegram і Facebook, 4:5 → Instagram
  і Threads, 9:16 → сторіз (Facebook + Instagram). Файли зі словом «вручну» в назві бот не бере.
• Напередодні о 18:00 — превʼю в гілку «Тести» Суперчату (кожна мережа окремо + перелік ✅/❌/⚠️
  і кнопка «❌ Не публікувати»). О 8:30 — публікація і звіт із посиланнями. Після публікації
  папка дати переїжджає в «Опубліковано РРРР», тож наступного року старий текст сам не вийде.
• Facebook — поки лише біла сторінка «У фокусі». Telegram — канал @acmc_ua, без звуку.
• Тестовий режим (KARTKY_TEST=1): у соцмережі нічого не йде, вранці — «Опублікувала б: …».

Режими (KARTKY_MODE): preview | publish | poll. Дата — KARTKY_DATE (РРРР-ММ-ДД), інакше:
preview — завтра, publish — сьогодні.
"""
from __future__ import annotations

import html
import io
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ig_api  # noqa: E402  (спільні помічники Instagram із DeepState-трекера)

KYIV = ZoneInfo("Europe/Kyiv")
CALENDAR_ID = "4f25090a1ec5507f89f9a45f76d7691a824918276a1109522baf0ea5931a47fc@group.calendar.google.com"
ROOT_FOLDER = "Визначні дати АКМЦ"
FB_GRAPH = "https://graph.facebook.com/" + (os.getenv("FB_GRAPH_VERSION", "v24.0").strip() or "v24.0")
THREADS_GRAPH = "https://graph.threads.net/v1.0"
STATE_FILE = ROOT / "data" / "kartky_state.json"
WORK = ROOT / "data" / "kartky_tmp"

PUBLISH_AT = (8, 30)
PREVIEW_AT = (18, 0)

MODE = os.getenv("KARTKY_MODE", "preview").strip()
TEST = os.getenv("KARTKY_TEST", "1").strip() != "0"
FORCE = os.getenv("KARTKY_FORCE", "0").strip() == "1"
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
REVIEW_CHAT = os.getenv("KARTKY_CHAT_ID", "-1003946430136").strip()      # Суперчат АКМЦ
REVIEW_THREAD = os.getenv("KARTKY_THREAD_ID", "6").strip()              # гілка «Тести»
CHANNEL = os.getenv("TELEGRAM_CHAT_ID", "@acmc_ua").strip() or "@acmc_ua"

MARKERS = {"#TG": "tg", "#FB": "fb", "#FB_БІЛА": "fb", "#FBБІЛА": "fb", "#FB-БІЛА": "fb",
           "#FB_ЖОВТА": "fby", "#FBЖОВТА": "fby", "#FB-ЖОВТА": "fby", "#ЖОВТА": "fby", "#IG": "ig", "#THREADS": "threads",
           # перший коментар (рішення 19.11): посилання — у коментар, бо FB ріже охоплення постів із лінками
           "#FB_КОМЕНТАР": "fbc", "#FBКОМЕНТАР": "fbc", "#FB-КОМЕНТАР": "fbc", "#КОМЕНТАР_FB": "fbc",
           "#FB_БІЛА_КОМЕНТАР": "fbcw", "#FB_ЖОВТА_КОМЕНТАР": "fbcy",
           "#THREADS_КОМЕНТАР": "thc", "#THREADSКОМЕНТАР": "thc", "#THREADS-КОМЕНТАР": "thc", "#СТОРІЗ": "stories",
           "#STORIES": "stories", "#ALT": "alt", "#СТОП": "stop", "#STOP": "stop"}
NET_LABEL = {"tg": "Telegram", "fb": "Facebook (біла сторінка)", "fby": "Facebook (жовта сторінка)", "ig": "Instagram",
             "threads": "Threads", "stories": "Сторіз (обидві сторінки FB + Instagram)"}
NET_FORMAT = {"tg": "square", "fb": "square", "fby": "square", "ig": "45", "threads": "45", "stories": "story"}
# Жовта сторінка «Антикризовий медіа-центр» (рішення Юлі 19.11): свій текст під міткою #FB_ЖОВТА (СММ-ниця: для жовтої
# текст має відрізнятися), картка 1:1 та сама. Немає #FB_ЖОВТА — на жовту нічого не йде;
# сторіз — теж на обидві сторінки й Instagram. Вимкнути жовту — KARTKY_FB_YELLOW=0.
FB_WHITE = "111460408546782"
FB_YELLOW = "414302258746592"
FB_YELLOW_ON = os.getenv("KARTKY_FB_YELLOW", "1").strip() != "0"
SHORT = {"tg": "Telegram", "fb": "FB біла", "fby": "FB жовта", "ig": "Instagram", "threads": "Threads",
         "stories": "сторіз"}
FORMAT_LABEL = {"square": "1:1", "45": "4:5", "story": "9:16"}
LIMITS = {"tg": 1024, "fb": 60000, "fby": 60000, "ig": 2200, "threads": 500}
WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "нд"]
MONTHS_GEN = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня",
              "вересня", "жовтня", "листопада", "грудня"]


LOG: list[str] = []


def log(msg: str) -> None:
    line = f"[{datetime.now(KYIV):%Y-%m-%d %H:%M:%S}] {msg}"
    LOG.append(line)
    print(line, flush=True)


def save_log() -> None:
    """Останній запуск — у data/kartky_last_run.txt (щоб розбиратися без доступу до Actions)."""
    try:
        (ROOT / "data").mkdir(exist_ok=True)
        (ROOT / "data" / "kartky_last_run.txt").write_text(
            f"Режим: {MODE}, тест: {TEST}, force: {FORCE}\n" + "\n".join(LOG) + "\n", encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def human_date(d: date) -> str:
    return f"{d.day} {MONTHS_GEN[d.month - 1]} ({WEEKDAYS[d.weekday()]})"


# ============================ СТАН ============================

def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_state(st: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


# ============================ GOOGLE ============================

_SESSION = None


def google():
    global _SESSION
    if _SESSION is None:
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2 import service_account
        info = json.loads(os.environ["GOOGLE_SA_JSON"])
        creds = service_account.Credentials.from_service_account_info(info, scopes=[
            "https://www.googleapis.com/auth/calendar.readonly", "https://www.googleapis.com/auth/drive"])
        _SESSION = AuthorizedSession(creds)
    return _SESSION


def events_on(d: date) -> list[dict]:
    start = datetime(d.year, d.month, d.day, tzinfo=KYIV)
    r = google().get(f"https://www.googleapis.com/calendar/v3/calendars/{quote(CALENDAR_ID)}/events",
                     params={"timeMin": start.isoformat(), "timeMax": (start + timedelta(days=1)).isoformat(),
                             "singleEvents": "true", "orderBy": "startTime"}, timeout=30)
    r.raise_for_status()
    out = []
    for ev in r.json().get("items", []):
        if ev.get("status") == "cancelled":
            continue
        day = (ev.get("start") or {}).get("date") or ((ev.get("start") or {}).get("dateTime") or "")[:10]
        if day == d.isoformat():
            out.append(ev)
    return out


def drive_list(q: str, fields: str = "files(id,name,mimeType,parents,modifiedTime,imageMediaMetadata(width,height))") -> list:
    r = google().get("https://www.googleapis.com/drive/v3/files",
                     params={"q": q, "fields": fields, "pageSize": 200, "supportsAllDrives": "true",
                             "includeItemsFromAllDrives": "true"}, timeout=30)
    r.raise_for_status()
    return r.json().get("files", [])


FOLDER = "application/vnd.google-apps.folder"


def root_folder() -> dict | None:
    found = drive_list(f"mimeType='{FOLDER}' and trashed=false and name contains '{ROOT_FOLDER}'")
    return found[0] if found else None


def date_folders(root: dict, d: date) -> list[dict]:
    prefix = f"{d.month:02d}.{d.day:02d}"
    subs = drive_list(f"'{root['id']}' in parents and trashed=false and mimeType='{FOLDER}'")
    return [f for f in subs if f["name"].strip().startswith(prefix)]


def _norm_title(s: str) -> str:
    return re.sub(r"[^\w]+", " ", s.lower().replace("~", "")).strip()


def pick_folder(folders: list[dict], title: str, n_events: int) -> tuple[dict | None, str | None]:
    if not folders:
        return None, None
    if len(folders) == 1 and n_events == 1:
        return folders[0], None
    t = _norm_title(title)
    match = [f for f in folders if t and t in _norm_title(f["name"])]
    if len(match) == 1:
        return match[0], None
    return None, "кілька папок на цю дату — не знаю, яку взяти (назва папки має містити назву події)"


def classify(w: int, h: int) -> str | None:
    if not w or not h:
        return None
    r = w / h
    if 0.95 <= r <= 1.05:
        return "square"
    if 0.76 <= r <= 0.84:
        return "45"
    if 0.53 <= r <= 0.60:
        return "story"
    return None


def folder_cards(folder: dict) -> tuple[dict, list[str]]:
    """{формат: файл} і зауваження (два файли одного формату, невідомі розміри)."""
    files = drive_list(f"'{folder['id']}' in parents and trashed=false and mimeType!='{FOLDER}'")
    by_fmt: dict[str, list] = {}
    notes = []
    for f in files:
        if "вручну" in f["name"].lower():
            continue
        m = f.get("imageMediaMetadata") or {}
        fmt = classify(m.get("width"), m.get("height"))
        if not fmt:
            if f.get("mimeType", "").startswith("image/"):
                notes.append((None, f"файл «{f['name']}» має незвичний розмір {m.get('width')}×{m.get('height')} — пропускаю"))
            continue
        by_fmt.setdefault(fmt, []).append(f)
    cards = {}
    for fmt, lst in by_fmt.items():
        if len(lst) == 1:
            cards[fmt] = lst[0]
        else:
            names = ", ".join(f"«{x['name']}»" for x in lst)
            notes.append((fmt, f"кілька карток {FORMAT_LABEL[fmt]} ({names}) — не знаю, яку взяти. "
                               f"Зайву перейменуй, додавши слово «вручну»"))
            cards[fmt] = None
    return cards, notes


def download(f: dict) -> Path:
    WORK.mkdir(parents=True, exist_ok=True)
    out = WORK / f"{f['id']}{Path(f['name']).suffix or '.png'}"
    if not out.exists():
        r = google().get(f"https://www.googleapis.com/drive/v3/files/{f['id']}",
                         params={"alt": "media", "supportsAllDrives": "true"}, timeout=120)
        r.raise_for_status()
        out.write_bytes(r.content)
    return out


def prepared(f: dict, fmt: str) -> Path:
    """JPEG точного розміру: 1080×1080, 1080×1350 (Instagram не бере 1080×1351), 1080×1920."""
    from PIL import Image
    size = {"square": (1080, 1080), "45": (1080, 1350), "story": (1080, 1920)}[fmt]
    src = Image.open(download(f)).convert("RGB")
    w, h = src.size
    scale = max(size[0] / w, size[1] / h)
    img = src.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    left, top = (img.width - size[0]) // 2, (img.height - size[1]) // 2
    img = img.crop((left, top, left + size[0], top + size[1]))
    out = WORK / f"{f['id']}_{fmt}.jpg"
    img.save(out, "JPEG", quality=93)
    return out


def archive_folder(root: dict, folder: dict, year: int) -> str:
    name = f"Опубліковано {year}"
    found = [f for f in drive_list(f"'{root['id']}' in parents and trashed=false and mimeType='{FOLDER}'")
             if f["name"] == name]
    if found:
        arch = found[0]
    else:
        r = google().post("https://www.googleapis.com/drive/v3/files", params={"supportsAllDrives": "true"},
                          json={"name": name, "mimeType": FOLDER, "parents": [root["id"]]}, timeout=30)
        r.raise_for_status()
        arch = r.json()
    r = google().patch(f"https://www.googleapis.com/drive/v3/files/{folder['id']}",
                       params={"addParents": arch["id"], "removeParents": root["id"], "supportsAllDrives": "true"},
                       timeout=30)
    r.raise_for_status()
    return name


# ============================ ОПИС ПОДІЇ ============================

ALLOWED = {"b": "b", "strong": "b", "i": "i", "em": "i", "u": "u", "s": "s", "strike": "s", "a": "a"}


def unwrap_link(href: str) -> str:
    """Календар загортає посилання в google.com/url?q=… — дістаємо справжню адресу."""
    try:
        p = urlparse(href)
        if "google." in p.netloc and p.path == "/url":
            q = parse_qs(p.query).get("q")
            if q:
                return q[0]
    except Exception:  # noqa: BLE001
        pass
    return href


class _Walker(HTMLParser):
    """Розбирає один рядок опису: tg — HTML для Telegram, plain — звичайний текст."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tg: list[str] = []
        self.plain: list[str] = []
        self.stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        t = ALLOWED.get(tag)
        if not t:
            return
        if t == "a":
            href = unwrap_link(dict(attrs).get("href") or "")
            if not href:
                self.stack.append("")
                return
            self.tg.append(f'<a href="{html.escape(href, quote=True)}">')
        else:
            self.tg.append(f"<{t}>")
        self.stack.append(t)

    def handle_endtag(self, tag):
        t = ALLOWED.get(tag)
        if not t or not self.stack:
            return
        # закриваємо найближчий відкритий такий самий тег
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i] == t or (t == "a" and self.stack[i] == ""):
                opened = self.stack.pop(i)
                if opened:
                    self.tg.append(f"</{opened}>")
                return

    def handle_data(self, data):
        data = data.replace("\xa0", " ")
        self.tg.append(html.escape(data, quote=False))
        self.plain.append(data)

    def result(self) -> tuple[str, str]:
        while self.stack:
            t = self.stack.pop()
            if t:
                self.tg.append(f"</{t}>")
        return "".join(self.tg), "".join(self.plain)


def split_lines(desc: str) -> list[str]:
    if "<" not in desc:   # звичайний текст (подію створено не через вебінтерфейс)
        return [html.escape(x, quote=False) for x in desc.replace("\r", "").split("\n")]
    s = desc.replace("\r", "").replace("\n", "")
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</(p|div|li|h\d)>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "• ", s, flags=re.I)
    s = re.sub(r"<(p|div|ul|ol|h\d)[^>]*>", "", s, flags=re.I)
    return s.split("\n")


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def parse_description(desc: str) -> dict:
    """{мережа: {"tg": html, "plain": текст}}, плюс "stop", "stories" (без тексту), "alt", "topic"."""
    sections: dict[str, list[tuple[str, str]]] = {}
    unknown: list[str] = []
    current = None
    for line in split_lines(desc or ""):
        w = _Walker()
        w.feed(line)
        tg, plain = w.result()
        raw = plain.strip()
        # «#FB_КОМЕНТАР (для обох сторінок)» — пояснення в дужках після мітки ігноруємо
        key = re.sub(r"\(.*?\)", "", raw).upper().replace(" ", "") if raw.startswith("#") else raw.upper().replace(" ", "")
        if key in MARKERS:
            current = MARKERS[key]
            sections.setdefault(current, [])
            continue
        tok = re.sub(r"\(.*?\)", "", raw).strip()
        if re.fullmatch(r"#[A-ZА-ЯІЇЄҐ0-9_\-]{2,}", tok) and tok == tok.upper() and not tok[1:].isdigit():
            # невідома мітка великими літерами — не приклеюємо її текст до попередньої мережі
            unknown.append(tok)
            current = None
            continue
        if current:
            sections[current].append((tg, plain))
    out: dict = {}
    for net, lines in sections.items():
        if net == "threads":
            topic = None
            keep = []
            for tg, plain in lines:
                m = re.match(r"\s*Тема\s*:\s*(.+?)\s*$", plain)
                if m and topic is None:
                    topic = re.sub(r"[.&]", "", m.group(1)).strip()[:50] or None
                    continue
                keep.append((tg, plain))
            lines = keep
            out["topic"] = topic
        out[net] = {"tg": _tidy("\n".join(t for t, _ in lines)), "plain": _tidy("\n".join(p for _, p in lines))}
    if unknown:
        out["unknown"] = unknown
    return out


# ============================ ПЛАН ПУБЛІКАЦІЇ ============================

def build_plan(d: date) -> list[dict]:
    """Для кожної події дня: що, куди і з якою карткою піде, і що не так."""
    events = events_on(d)
    if not events:
        return []
    root = root_folder()
    folders = date_folders(root, d) if root else []
    plans = []
    for ev in events:
        title = (ev.get("summary") or "").strip()
        parsed = parse_description(ev.get("description") or "")
        p = {"title": title, "event_id": ev.get("id"), "link": ev.get("htmlLink"), "parsed": parsed, "nets": {}, "warn": [], "skip": [],
             "folder": None, "root": root, "stop": "stop" in parsed}
        upd = (ev.get("updated") or "")[:4]
        texts = [n for n in ("tg", "fb", "ig", "threads") if parsed.get(n, {}).get("plain")]
        if texts and upd.isdigit() and int(upd) < d.year:
            p["warn"].append(f"текст востаннє змінювали в {upd} році — перевір, чи він актуальний")
        folder, why = pick_folder(folders, title, len(events))
        if why:
            p["warn"].append(why)
        cards, notes = ({}, [])
        if folder:
            p["folder"] = folder
            cards, notes = folder_cards(folder)
            needed = {NET_FORMAT[n] for n in NET_FORMAT if n in parsed}
            # дві картки одного формату заважають лише тоді, коли цей формат потрібен (28.11: дві сторіз, але без #СТОРІЗ)
            p["warn"] += [t for fmt, t in notes if fmt is None or fmt in needed]
        p["cards"] = cards
        for net in ("tg", "fb", "fby", "ig", "threads", "stories"):
            if net == "fby" and not FB_YELLOW_ON:
                continue
            if net not in parsed:
                p["skip"].append(net)
                continue
            fmt = NET_FORMAT[net]
            card = cards.get(fmt)
            text = (parsed[net]["plain"] if net != "stories" else "")
            n = {"fmt": fmt, "card": card, "text": text, "html": parsed[net]["tg"] if net != "stories" else "",
                 "problems": [], "notes": []}
            if not folder:
                n["problems"].append(f"немає папки «{d.month:02d}.{d.day:02d} …» з картками")
            elif card is None:
                n["problems"].append(f"немає картки {FORMAT_LABEL[fmt]}")
            if net != "stories" and not text:
                n["problems"].append("немає тексту під міткою")
            if net in LIMITS and len(text) > LIMITS[net]:
                if net == "tg":
                    n["notes"].append(f"текст {len(text)} знаків — більше за 1024, тож вийде двома повідомленнями "
                                      f"(картка, потім текст). Скороти, щоб було одне")
                else:
                    n["problems"].append(f"текст {len(text)} знаків — ліміт {LIMITS[net]}")
            if net == "threads" and parsed.get("topic"):
                n["notes"].append(f"тема «{parsed['topic']}»")
            if net == "ig" and parsed.get("alt", {}).get("plain"):
                n["notes"].append("є альт-текст")
            ckey = {"fb": ("fbcw", "fbc"), "fby": ("fbcy", "fbc"), "threads": ("thc",)}.get(net, ())
            comment = next((parsed[k]["plain"] for k in ckey if parsed.get(k, {}).get("plain")), "")
            n["comment"] = comment
            if comment:
                n["notes"].append(f"+ перший коментар ({len(comment)} зн.)")
                if net == "threads" and len(comment) > 500:
                    n["problems"].append(f"коментар {len(comment)} знаків — ліміт 500")
            elif ckey and re.search(r"перш\w*\s+коментар|[ув]\s+коментарі\b|коментарі?\s*👇", text, re.I):
                n["notes"].append("у тексті згадано коментар, але розділу "
                                  + ("#THREADS_КОМЕНТАР" if net == "threads" else "#FB_КОМЕНТАР") + " немає — допиши або прибери згадку")
            p["nets"][net] = n
        for k in parsed.get("unknown", []):
            p["warn"].append(f"мітку {k} бот не знає — текст під нею ніде не публікується")
        plans.append(p)
    return plans


def checklist(p: dict, d: date, when: str) -> str:
    lines = [f"🗓 <b>{html.escape(when)}, {human_date(d)} — {html.escape(p['title'])}</b>"]
    if p["stop"]:
        lines.append("🚫 В описі є #СТОП — нічого не публікую.")
    if not p["nets"]:
        if p["folder"]:
            lines.append("❌ В описі події немає жодної мітки (#TG, #FB_БІЛА, #FB_ЖОВТА, #IG, #THREADS, #СТОРІЗ) — "
                         "картки є, але бот не знає, куди їх ставити.")
        else:
            lines.append("Листівки й текстів поки немає. Якщо цю дату відзначаємо — "
                         f"поклади картки в папку «{d.month:02d}.{d.day:02d} …» і допиши тексти під мітками.")
        for w in p["warn"]:
            lines.append(f"⚠️ {html.escape(w)}")
        return "\n".join(lines)
    lines.append(f"О {PUBLISH_AT[0]}:{PUBLISH_AT[1]:02d} вийде:")
    for net, n in p["nets"].items():
        mark = "❌" if n["problems"] else ("⚠️" if (net == "tg" and len(n["text"]) > 1024)
                                          or any(x.startswith("у тексті згадано коментар") for x in n["notes"]) else "✅")
        info = [f"картка {FORMAT_LABEL[n['fmt']]}"]
        if net in LIMITS and n["text"]:
            info.append(f"текст {len(n['text'])}/{LIMITS[net]}" if net not in ("fb", "fby") else f"текст {len(n['text'])} зн.")
        info += n["notes"]
        info += n["problems"]
        lines.append(f"{mark} {NET_LABEL[net]} — {html.escape('; '.join(info))}")
    if p["skip"]:
        lines.append("➖ Без мітки, не публікую: " + ", ".join(SHORT[s] for s in p["skip"]))
    for w in p["warn"]:
        lines.append(f"⚠️ {html.escape(w)}")
    if any(n["problems"] for n in p["nets"].values()):
        lines.append("\nДе ❌ — ця мережа не вийде, доки не виправиш. Решта вийде.")
    return "\n".join(lines)


# ============================ TELEGRAM ============================

def tg(method: str, data: dict, files: dict | None = None) -> dict:
    url = f"https://api.telegram.org/bot{TG_TOKEN}/{method}"
    if files:
        payload = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in data.items()}
        r = requests.post(url, data=payload, files=files, timeout=120)
    else:
        r = requests.post(url, json=data, timeout=60)
    js = r.json()
    if not js.get("ok"):
        raise RuntimeError(f"Telegram {method}: {js.get('description')}")
    return js["result"]


def review(method: str, data: dict, files: dict | None = None) -> dict:
    log(f"→ гілка «Тести»: {method}")
    data = {"chat_id": REVIEW_CHAT, **data}
    if REVIEW_THREAD:
        data["message_thread_id"] = int(REVIEW_THREAD)
    # 9.12.2026: превʼю Threads не прийшло через короткий обрив зв'язку з Telegram (Connection reset).
    # Службові повідомлення (превʼю, звіти) повторюємо до 3 разів – дубль тут не страшний.
    for attempt in range(1, 4):
        try:
            if files:
                for fh in files.values():
                    if hasattr(fh, "seek"):
                        fh.seek(0)
            return tg(method, data, files)
        except (requests.ConnectionError, requests.Timeout) as e:
            if attempt == 3:
                raise
            log(f"   зв'язок з Telegram обірвався ({e.__class__.__name__}) – повторю за {attempt * 10} с")
            time.sleep(attempt * 10)


def review_text(text: str, button: dict | None = None) -> dict:
    data = {"text": text[:4096], "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    if button:
        data["reply_markup"] = button
    return review("sendMessage", data)


def review_photo(img: Path, caption: str, parse_html: bool) -> None:
    with img.open("rb") as fh:
        data = {"caption": caption[:1024]}
        if parse_html:
            data["parse_mode"] = "HTML"
        review("sendPhoto", data, {"photo": fh})


def preview_network(net: str, n: dict, parsed: dict) -> None:
    label = {"tg": "✈️ Telegram", "fb": "📘 Facebook — біла «У фокусі»", "fby": "📙 Facebook — жовта «Антикризовий медіа-центр»", "ig": "📷 Instagram", "threads": "🧵 Threads",
             "stories": "📱 Сторіз"}[net]
    card = n["card"]
    img = prepared(card, n["fmt"]) if card else None
    if net == "stories":
        if img:
            review_photo(img, f"{label} — " + ("Facebook (обидві сторінки)" if FB_YELLOW_ON else "Facebook") + " + Instagram", False)
        return
    if net == "tg" and img and len(n["text"]) <= 1024:   # саме так, як вийде в каналі
        review_text(f"{label} — так виглядатиме в каналі:")
        review_photo(img, n["html"], True)
        return
    body = n["html"] if net == "tg" else html.escape(n["text"])
    extra = ""
    if net == "threads" and parsed.get("topic"):
        extra = f"\n\n<i>Тема: {html.escape(parsed['topic'])}</i>"
    if net == "ig" and parsed.get("alt", {}).get("plain"):
        extra = f"\n\n<i>Альт-текст: {html.escape(parsed['alt']['plain'])}</i>"
    if img:
        review_photo(img, f"{label} — картка {FORMAT_LABEL[n['fmt']]}", False)
    else:
        review_text(f"{label} — ❌ картки немає")
    if n.get("comment"):
        extra += f"\n\n💬 <i>Перший коментар:</i>\n{html.escape(n['comment'])}"
    if n["text"]:
        review_text((body + extra)[:4096])


def stop_button(d: date) -> dict:
    return {"inline_keyboard": [[{"text": "❌ Не публікувати", "callback_data": f"kartky_stop:{d.isoformat()}"}]]}


def buttons_work() -> bool:
    """Кнопки працюють, лише якщо в бота немає вебхука (інакше натискання йдуть туди)."""
    try:
        return not tg("getWebhookInfo", {}).get("url")
    except Exception:  # noqa: BLE001
        return False


def poll(st: dict) -> None:
    """Забирає натискання «❌ Не публікувати» і позначає дату скасованою."""
    if not buttons_work():
        log("Кнопки недоступні (вебхук) — скасування лише через #СТОП в описі.")
        return
    try:
        upd = tg("getUpdates", {"timeout": 0, "allowed_updates": ["callback_query"]})
    except Exception as e:  # noqa: BLE001
        log(f"getUpdates: {e}")
        return
    if not upd:
        return
    # 16.12.2026: той самий бот з хвилі 21.12 приймає й кнопку чернетки DeepState («ds_stop»). Підтверджуємо лише
    # свої натискання, що йдуть поспіль від початку черги, – чужі лишаються для DeepState (інакше губилися б)
    ack = None
    for u in upd:
        if ((u.get("callback_query") or {}).get("data") or "").startswith("kartky_stop:"):
            if ack is None or ack == u["update_id"]:
                ack = u["update_id"] + 1
        elif ack is None:
            ack = -1
    if ack and ack > 0:
        tg("getUpdates", {"offset": ack, "timeout": 0})
    for u in upd:
        cq = u.get("callback_query") or {}
        m = re.match(r"kartky_stop:(\d{4}-\d{2}-\d{2})$", cq.get("data", ""))
        msg = cq.get("message") or {}
        if not m or str((msg.get("chat") or {}).get("id")) != REVIEW_CHAT:
            continue
        day = m.group(1)
        who = (cq.get("from") or {}).get("first_name") or "хтось"
        if day in st.get("cancelled", {}):
            continue
        st.setdefault("cancelled", {})[day] = {"by": who, "at": datetime.now(KYIV).isoformat(timespec="minutes")}
        save_state(st)
        try:
            tg("answerCallbackQuery", {"callback_query_id": cq["id"], "text": "Прийнято: не публікую"})
        except Exception:  # noqa: BLE001
            pass
        try:
            tg("editMessageReplyMarkup", {"chat_id": REVIEW_CHAT, "message_id": msg["message_id"],
                                          "reply_markup": {"inline_keyboard": []}})
        except Exception:  # noqa: BLE001
            pass
        d = date.fromisoformat(day)
        review_text(f"🚫 Скасовано ({html.escape(who)}): листівка на {human_date(d)} не вийде. "
                    f"Щоб повернути — напиши мені в чат або запусти публікацію вручну.")
        log(f"Скасовано {day} ({who})")


# ============================ ПУБЛІКАЦІЯ ============================

_FB: dict = {}


# ============================ НОВІ КАРТКИ НА ДИСКУ (рішення 21.11) ============================

SEC_LABEL = {"tg": "#TG", "fb": "#FB_БІЛА", "fby": "#FB_ЖОВТА", "ig": "#IG", "threads": "#THREADS",
             "stories": "#СТОРІЗ", "fbc": "#FB_КОМЕНТАР", "fbcw": "#FB_БІЛА_КОМЕНТАР", "fbcy": "#FB_ЖОВТА_КОМЕНТАР",
             "thc": "#THREADS_КОМЕНТАР", "alt": "#ALT", "stop": "#СТОП", "topic": "Тема Threads"}


def _h(x: str) -> str:
    import hashlib
    return hashlib.sha1(x.encode("utf-8")).hexdigest()[:12]


def _card_changes(st: dict) -> list[str]:
    root = root_folder()
    if not root:
        return []
    folders = [f for f in drive_list(f"'{root['id']}' in parents and trashed=false and mimeType='{FOLDER}'")
               if re.match(r"\s*\d{2}\.\d{2}", f["name"])]
    first = "seen_cards" not in st
    seen = st.setdefault("seen_cards", {})
    out, alive = [], set()
    flds = "files(id,name,mimeType,modifiedTime,imageMediaMetadata(width,height),lastModifyingUser(displayName))"
    for fo in sorted(folders, key=lambda f: f["name"]):
        files = drive_list(f"'{fo['id']}' in parents and trashed=false and mimeType!='{FOLDER}'", flds)
        old = seen.get(fo["id"], {})
        cur = {f["id"]: f.get("modifiedTime", "") for f in files}
        alive.add(fo["id"])
        added = [f for f in files if f["id"] not in old]
        changed = [f for f in files if f["id"] in old and old[f["id"]] != cur[f["id"]]]
        seen[fo["id"]] = cur
        if first or not (added or changed):
            continue
        fmts = set()
        for f in files:
            m = f.get("imageMediaMetadata") or {}
            fm = None if "вручну" in f["name"].lower() else classify(m.get("width"), m.get("height"))
            if fm:
                fmts.add(fm)
        who = sorted({(f.get("lastModifyingUser") or {}).get("displayName", "") for f in added + changed} - {""})
        def names(lst):
            return ", ".join(f"«{html.escape(x['name'])}»" for x in lst[:6]) + (" …" if len(lst) > 6 else "")
        part = [f"📁 <b>{html.escape(fo['name'].strip())}</b>" + (f" – {html.escape(', '.join(who))}" if who else "")]
        if added:
            part.append(f"   ➕ нові: {names(added)}")
        if changed:
            part.append(f"   ✏️ замінені: {names(changed)}")
        have = [FORMAT_LABEL[k] for k in ("square", "45", "story") if k in fmts]
        miss = [FORMAT_LABEL[k] for k in ("square", "45", "story") if k not in fmts]
        part.append("   Є формати: " + (", ".join(have) if have else "жодного придатного")
                    + (f"; бракує: {', '.join(miss)}" if miss else " – усі три ✅"))
        out.append("\n".join(part))
    for k in list(seen):
        if k not in alive:
            seen.pop(k)
    return out


def _calendar_changes(st: dict) -> list[str]:
    now = datetime.now(KYIV)
    r = google().get(f"https://www.googleapis.com/calendar/v3/calendars/{quote(CALENDAR_ID)}/events",
                     params={"timeMin": now.replace(hour=0, minute=0).isoformat(),
                             "timeMax": (now + timedelta(days=90)).isoformat(),
                             "singleEvents": "true", "orderBy": "startTime", "maxResults": 250}, timeout=30)
    r.raise_for_status()
    first = "seen_cal" not in st
    seen = st.setdefault("seen_cal", {})
    # подія, що просто «заїхала» у 90-денне вікно, – не зміна; нова лише якщо її створили/редагували після минулої перевірки
    since = st.get("seen_cal_ts") or (now - timedelta(days=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    st["seen_cal_ts"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out, alive = [], set()
    for ev in r.json().get("items", []):
        if ev.get("status") == "cancelled":
            continue
        day = (ev.get("start") or {}).get("date") or ((ev.get("start") or {}).get("dateTime") or "")[:10]
        parsed = parse_description(ev.get("description") or "")
        sec = {k: _h(v["plain"] if isinstance(v, dict) else str(v)) for k, v in parsed.items() if k in SEC_LABEL}
        sig = _h((ev.get("summary") or "") + "\n" + (ev.get("description") or ""))
        alive.add(ev["id"])
        old = seen.get(ev["id"])
        seen[ev["id"]] = {"sig": sig, "sec": sec}
        if first or (old and old["sig"] == sig):
            continue
        if not old and (ev.get("updated") or "")[:19] < since[:19]:
            continue
        if old:
            diff = [SEC_LABEL[k] for k in SEC_LABEL if old["sec"].get(k) != sec.get(k)]
            what = ("змінено: " + ", ".join(diff)) if diff else "змінено назву або нотатки"
        else:
            what = "нова подія"
        d = date.fromisoformat(day)
        probs = []
        if d.isoformat() in st.get("published", {}):
            # уже опубліковано: папку бот переніс в «Опубліковано», перевіряти картки нема сенсу (28.11)
            out.append(f"🗓 <b>{human_date(d)} – {html.escape((ev.get('summary') or '').strip())}</b>\n   {what}"
                       "\n   ✅ уже опубліковано сьогодні – зміни підуть у наступному році")
            continue
        for pl in build_plan(d):
            if pl["event_id"] != ev["id"]:
                continue
            probs += pl["warn"]
            for net, n in pl["nets"].items():
                probs += [f"{SHORT[net]}: {x}" for x in n["problems"]]
        line = f"🗓 <b>{human_date(d)} – {html.escape((ev.get('summary') or '').strip())}</b>\n   {what}"
        line += ("\n   ⚠️ " + "\n   ⚠️ ".join(html.escape(x) for x in probs[:8])) if probs else "\n   ✅ бот усе розуміє, мітки й ліміти в нормі"
        out.append(line)
    for k in list(seen):
        if k not in alive:
            seen.pop(k)
    return out


def watch_cards(st: dict) -> None:
    """Раз на добу після превʼю: «сьогодні відбулися зміни» – картки на Диску й тексти в календарі (рішення 21.11)."""
    cards = cal = []
    try:
        cards = _card_changes(st)
    except Exception as e:  # noqa: BLE001
        log(f"Зведення: картки не перевірено – {e}")
    try:
        cal = _calendar_changes(st)
    except Exception as e:  # noqa: BLE001
        log(f"Зведення: календар не перевірено – {e}")
    if not (cards or cal):
        log("Зведення: змін за добу немає (або перший запуск – запам'ятала поточний стан).")
        return
    parts = ["📝 <b>Сьогодні відбулися зміни</b>"]
    if cards:
        parts.append("🎨 <b>Картки на Google Диску</b>\n\n" + "\n\n".join(cards))
    if cal:
        parts.append("✏️ <b>Тексти в Google Календарі</b>\n\n" + "\n\n".join(cal))
    parts.append("<i>Повна перевірка – у превʼю о 18:00 напередодні дати.</i>")
    review_text("\n\n".join(parts)[:4000])

def fb_credentials(page: str | None = None) -> tuple[str, str]:
    page_id = page or os.getenv("FACEBOOK_PAGE_ID", "").strip() or FB_WHITE   # за замовчуванням біла «У фокусі»
    if page_id in _FB:
        return _FB[page_id]
    token = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    res = (page_id, token)
    if page_id and token and page_id != "me":
        js = requests.get(f"{FB_GRAPH}/{page_id}", params={"fields": "access_token,name", "access_token": token},
                          timeout=30).json()
        if js.get("access_token"):
            res = (page_id, js["access_token"])
    _FB[page_id] = res
    return res


def _fb_check(js: dict) -> dict:
    if "error" in js:
        raise RuntimeError(js["error"].get("message", str(js["error"]))[:300])
    return js


def pub_tg(n: dict) -> str:
    img = prepared(n["card"], n["fmt"])
    base = {"chat_id": CHANNEL, "disable_notification": "true"}
    if len(n["text"]) <= 1024:
        with img.open("rb") as fh:
            res = tg("sendPhoto", {**base, "caption": n["html"], "parse_mode": "HTML"}, {"photo": fh})
    else:
        with img.open("rb") as fh:
            tg("sendPhoto", base, {"photo": fh})
        res = tg("sendMessage", {"chat_id": CHANNEL, "disable_notification": True, "text": n["html"],
                                 "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}})
    chat = res.get("chat") or {}
    if chat.get("username"):
        return f"https://t.me/{chat['username']}/{res['message_id']}"
    return f"повідомлення {res['message_id']}"


def pub_fb(n: dict, alt: str | None, page: str | None = None) -> str:
    page_id, token = fb_credentials(page)
    img = prepared(n["card"], n["fmt"])
    data = {"caption": n["text"], "published": "true", "access_token": token}
    if alt:
        data["alt_text_custom"] = alt[:1000]
    with img.open("rb") as fh:
        js = requests.post(f"{FB_GRAPH}/{page_id}/photos", data=data, files={"source": fh}, timeout=120).json()
    if "error" in js and alt:   # альт-текст не прийняли — публікуємо без нього
        data.pop("alt_text_custom", None)
        with img.open("rb") as fh:
            js = requests.post(f"{FB_GRAPH}/{page_id}/photos", data=data, files={"source": fh}, timeout=120).json()
    js = _fb_check(js)
    post_id = js.get("post_id") or js.get("id")
    link = f"https://www.facebook.com/{post_id}"
    if n.get("comment"):   # помилка коментаря не скасовує вже опублікований пост
        try:
            time.sleep(3)
            _fb_check(requests.post(f"{FB_GRAPH}/{post_id}/comments",
                                    data={"message": n["comment"], "access_token": token}, timeout=60).json())
            link += " + коментар"
        except Exception as e:  # noqa: BLE001
            link += f" (⚠️ коментар не додано: {e}; додай вручну)"
    return link


def pub_ig(n: dict, alt: str | None) -> str:
    page_id, token = fb_credentials()
    ig_id = ig_api.ig_user_id(FB_GRAPH, page_id, token)
    if not ig_id:
        raise RuntimeError("Instagram не підключений до сторінки або немає дозволів")
    url = ig_api._public_url(FB_GRAPH, page_id, token, prepared(n["card"], n["fmt"]))
    data = {"image_url": url, "caption": n["text"]}
    if alt:
        data["alt_text"] = alt[:1000]
    media_id = ig_api._publish(FB_GRAPH, ig_id, token, data)
    js = requests.get(f"{FB_GRAPH}/{media_id}", params={"fields": "permalink", "access_token": token},
                      timeout=30).json()
    return js.get("permalink") or f"Instagram {media_id}"


def pub_threads(n: dict, topic: str | None) -> str:
    tok = os.getenv("THREADS_TOKEN", "").strip()
    if not tok:
        raise RuntimeError("немає THREADS_TOKEN")
    page_id, fb_token = fb_credentials()
    url = ig_api._public_url(FB_GRAPH, page_id, fb_token, prepared(n["card"], n["fmt"]))
    uid = _fb_check(requests.get(f"{THREADS_GRAPH}/me", params={"fields": "id", "access_token": tok},
                                 timeout=30).json())["id"]
    data = {"media_type": "IMAGE", "image_url": url, "text": n["text"], "access_token": tok}
    if topic:
        data["topic_tag"] = topic
    js = requests.post(f"{THREADS_GRAPH}/{uid}/threads", data=data, timeout=60).json()
    if "error" in js and topic:   # тему не прийняли — без неї
        data.pop("topic_tag")
        js = requests.post(f"{THREADS_GRAPH}/{uid}/threads", data=data, timeout=60).json()
    cid = _fb_check(js)["id"]
    for _ in range(30):   # до ~90 с: Threads буває довго обробляє картку
        stt = requests.get(f"{THREADS_GRAPH}/{cid}", params={"fields": "status,error_message", "access_token": tok},
                           timeout=30).json()
        if stt.get("status") == "FINISHED":
            break
        if stt.get("status") in ("ERROR", "EXPIRED"):
            raise RuntimeError(stt.get("error_message") or stt.get("status"))
        time.sleep(3)
    pid = _fb_check(requests.post(f"{THREADS_GRAPH}/{uid}/threads_publish",
                                  data={"creation_id": cid, "access_token": tok}, timeout=60).json())["id"]
    js = requests.get(f"{THREADS_GRAPH}/{pid}", params={"fields": "permalink", "access_token": tok},
                      timeout=30).json()
    link = js.get("permalink") or f"Threads {pid}"
    if n.get("comment"):   # відповідь під власним дописом = «перший коментар»
        try:
            time.sleep(5)
            rid = _fb_check(requests.post(f"{THREADS_GRAPH}/{uid}/threads",
                                          data={"media_type": "TEXT", "text": n["comment"], "reply_to_id": pid,
                                                "access_token": tok}, timeout=60).json())["id"]
            for _ in range(10):
                stt = requests.get(f"{THREADS_GRAPH}/{rid}", params={"fields": "status", "access_token": tok},
                                   timeout=30).json()
                if stt.get("status") in ("FINISHED", "ERROR", "EXPIRED"):
                    break
                time.sleep(3)
            _fb_check(requests.post(f"{THREADS_GRAPH}/{uid}/threads_publish",
                                    data={"creation_id": rid, "access_token": tok}, timeout=60).json())
            link += " + коментар"
        except Exception as e:  # noqa: BLE001
            link += f" (⚠️ коментар не додано: {e}; додай вручну)"
    return link


def pub_stories(n: dict) -> str:
    """Сторіз: біла сторінка FB, жовта сторінка FB (з 19.11, рішення Юлі) і Instagram (прив'язаний до білої)."""
    img = prepared(n["card"], n["fmt"])
    done = []
    errors = []
    pages = [(FB_WHITE, "Facebook біла")] + ([(FB_YELLOW, "Facebook жовта")] if FB_YELLOW_ON else [])
    for pid, name in pages:
        try:
            page_id, token = fb_credentials(pid)
            with img.open("rb") as fh:
                up = _fb_check(requests.post(f"{FB_GRAPH}/{page_id}/photos",
                                             data={"published": "false", "access_token": token},
                                             files={"source": fh}, timeout=120).json())
            _fb_check(requests.post(f"{FB_GRAPH}/{page_id}/photo_stories",
                                    data={"photo_id": up["id"], "access_token": token}, timeout=60).json())
            done.append(name)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {e}")
    try:
        page_id, token = fb_credentials(FB_WHITE)
        ig_id = ig_api.ig_user_id(FB_GRAPH, page_id, token)
        if not ig_id:
            raise RuntimeError("Instagram не підключений")
        url = ig_api._public_url(FB_GRAPH, page_id, token, img)
        ig_api._publish(FB_GRAPH, ig_id, token, {"image_url": url, "media_type": "STORIES"})
        done.append("Instagram")
    except Exception as e:  # noqa: BLE001
        errors.append(f"Instagram: {e}")
    if errors and not done:
        raise RuntimeError("; ".join(errors))
    return ("опубліковано: " + ", ".join(done)) + (f" (помилка — {'; '.join(errors)})" if errors else "")


PUBLISHERS = {
    "tg": lambda n, p: pub_tg(n),
    "fb": lambda n, p: pub_fb(n, (p["parsed"].get("alt") or {}).get("plain"), FB_WHITE),
    "fby": lambda n, p: pub_fb(n, (p["parsed"].get("alt") or {}).get("plain"), FB_YELLOW),
    "ig": lambda n, p: pub_ig(n, (p["parsed"].get("alt") or {}).get("plain")),
    "threads": lambda n, p: pub_threads(n, p["parsed"].get("topic")),
    "stories": lambda n, p: pub_stories(n),
}


# ============================ РЕЖИМИ ============================

def wait_until(hm: tuple[int, int], d: date, slug: str = "") -> None:
    target = datetime(d.year, d.month, d.day, hm[0], hm[1], tzinfo=KYIV)
    now = datetime.now(KYIV)
    if now < target and not FORCE:
        secs = (target - now).total_seconds()
        if secs > 3 * 3600:
            log(f"До {hm[0]}:{hm[1]:02d} ще {secs / 3600:.1f} год — завершую, запуститься пізніше.")
            sys.exit(0)
        if slug:   # «бот на місці» – тривога Healthchecks приходить ДО публікації, якщо бот не прокинувся (Юля 4.12)
            hc_ping(slug)
        log(f"Чекаю до {hm[0]}:{hm[1]:02d} ({secs / 60:.0f} хв)…")
        time.sleep(secs)


def run_preview(d: date, st: dict) -> None:
    key = d.isoformat()
    if key in st.get("previewed", {}) and not FORCE:
        log(f"Превʼю на {key} вже надсилали.")
        return
    wait_until(PREVIEW_AT, d - timedelta(days=1), "kartky-preview")
    plans = build_plan(d)
    if not plans:
        log(f"На {key} подій у календарі немає.")
        st.setdefault("previewed", {})[key] = "no-events"
        return
    btn = buttons_work()
    for p in plans:
        when = "Завтра" if d == datetime.now(KYIV).date() + timedelta(days=1) else "Превʼю"
        if p["nets"] and not p["stop"]:
            for net, n in p["nets"].items():
                try:
                    preview_network(net, n, p["parsed"])
                except Exception as e:  # noqa: BLE001
                    review_text(f"⚠️ Не вдалося показати превʼю {NET_LABEL[net]}: {html.escape(str(e))}")
        text = checklist(p, d, when)
        if p["nets"] and not p["stop"]:
            text += ("\n\n🧪 <b>Тестовий режим:</b> у соцмережі нічого не піде, вранці лише звіт." if TEST else "")
            text += ("\n\nЩоб скасувати — кнопка нижче" if btn else "\n\nЩоб скасувати") + \
                " або рядок <code>#СТОП</code> в описі події."
            cal = f'<a href="{p["link"]}">Google Календарі АКМЦ</a>' if p.get("link") else "Google Календарі АКМЦ"
            fid = (p.get("folder") or p.get("root") or {}).get("id")
            drv = (f'<a href="https://drive.google.com/drive/folders/{fid}">папці на Google Диску АКМЦ</a>'
                   if fid else "папці на Google Диску АКМЦ")
            text += (f"\n\n✏️ <i>Щось не так? Тексти – у {cal}, "
                     f"картки – у {drv}. Якщо щось не виходить – пишіть Юлі.</i>")
        review_text(text, stop_button(d) if (btn and p["nets"] and not p["stop"]) else None)
    if not FORCE:   # ручний тестовий запуск не рахується — справжнє превʼю однаково прийде о 18:00
        st.setdefault("previewed", {})[key] = datetime.now(KYIV).isoformat(timespec="minutes")


# ---- Збої Meta (рішення Юлі 14.12.2026): спроби до 12:00, вручну новинар на чергуванні до 12:30 ----
RETRY_UNTIL = (12, 0)
MANUAL_UNTIL = (12, 30)
RETRY_EVERY = 300   # секунд між спробами
_PERMANENT = ("token", "access token", "permission", "(#10)", "(#200)", "not authorized", "invalid parameter",
              "error validating", "session has expired", "не підключений", "немає threads_token", "chat not found",
              "forbidden", "not enough rights", "unsupported")
_TRANSIENT = ("retry", "unexpected error", "temporar", "try again", "rate limit", "too many requests",
              "please reduce", "internal server error", "bad gateway", "service unavailable", "timed out")


def is_transient(e: Exception, net: str) -> bool:
    """Чи варто пробувати ще: тимчасові збої Meta/мережі – так; ключ, доступ, параметри – ні.
    Telegram: обрив зв'язку – НЕ повторюємо (могло вже вийти, перевірити неможливо), лише явну відмову API."""
    msg = str(e).lower()
    if any(k in msg for k in _PERMANENT):
        return False
    if net == "tg":
        return isinstance(e, RuntimeError) and any(k in msg for k in _TRANSIENT)
    if net == "stories":
        return False    # сторіз не повторюємо: надійно перевірити, чи вийшла, неможливо (ризик дубля)
    return True         # невідома помилка Meta – пробуємо ще, перед кожною спробою перевіряючи, чи допис уже є


def _key(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()[:80]


def already_out(net: str, n: dict, hours: int = 8, limit: int = 10) -> str | None:
    """Чи допис уже є на майданчику (Meta інколи відповідає помилкою, а допис створює). Посилання або None.
    hours / limit – ширше вікно лише для режиму outcheck (перевірка без публікації)."""
    key = _key(n["text"])
    if not key:
        return None
    if net in ("fb", "fby"):
        page_id, tok = fb_credentials(FB_WHITE if net == "fb" else FB_YELLOW)
        js = _fb_check(requests.get(f"{FB_GRAPH}/{page_id}/posts", params={
            "fields": "id,message", "since": int((datetime.now(KYIV) - timedelta(hours=hours)).timestamp()),
            "limit": max(25, limit), "access_token": tok}, timeout=60).json())
        for p in js.get("data", []):
            if key in _key(p.get("message")):
                return f"https://www.facebook.com/{p['id']}"
    elif net == "ig":
        page_id, tok = fb_credentials()
        ig_id = ig_api.ig_user_id(FB_GRAPH, page_id, tok)
        js = _fb_check(requests.get(f"{FB_GRAPH}/{ig_id}/media", params={
            "fields": "caption,permalink", "limit": limit, "access_token": tok}, timeout=60).json())
        for m in js.get("data", []):
            if key in _key(m.get("caption")):
                return m.get("permalink") or "Instagram"
    elif net == "threads":
        tok = os.getenv("THREADS_TOKEN", "").strip()
        js = _fb_check(requests.get(f"{THREADS_GRAPH}/me/threads", params={
            "fields": "text,permalink", "limit": limit, "access_token": tok}, timeout=60).json())
        for m in js.get("data", []):
            if key in _key(m.get("text")):
                return m.get("permalink") or "Threads"
    return None


def hand_off(p: dict, net: str, n: dict, err: Exception, transient: bool) -> None:
    """Листівку не вдалося опублікувати – картка й текст у гілку для новинаря на чергуванні."""
    why = (f"бот пробував до {RETRY_UNTIL[0]}:{RETRY_UNTIL[1]:02d}, остання помилка: {err}" if transient
           else f"{err} – це не тимчасовий збій (ключ, доступ чи налаштування), повтори не допоможуть; Юлі – розібратися")
    review_text(f"⛔ <b>{html.escape(p['title'])}</b> – {NET_LABEL[net]} не вийшло ({html.escape(str(why))[:600]}).\n"
                f"<b>Новинар на чергуванні:</b> опублікуй вручну до {MANUAL_UNTIL[0]}:{MANUAL_UNTIL[1]:02d} – "
                f"картка й текст нижче. Після {MANUAL_UNTIL[0]}:{MANUAL_UNTIL[1]:02d} не публікуємо.")
    try:
        review_photo(prepared(n["card"], n["fmt"]), f"Картка для: {NET_LABEL[net]}", False)
    except Exception as e:  # noqa: BLE001
        log(f"   картку для ручної публікації не надіслано: {e}")
    review_text(html.escape(n["text"])[:4000])
    if n.get("comment"):
        review_text(("Відповідь під дописом" if net == "threads" else "Перший коментар") + ":\n"
                    + html.escape(n["comment"]))


def run_publish(d: date, st: dict) -> None:
    key = d.isoformat()
    if key in st.get("published", {}) and not FORCE:
        log(f"На {key} вже публікували.")
        return
    wait_until(PUBLISH_AT, d, "kartky")
    poll(st)
    plans = build_plan(d)
    if not plans:
        log(f"На {key} подій немає.")
        st.setdefault("published", {})[key] = "no-events"
        return
    if key in st.get("cancelled", {}):
        c = st["cancelled"][key]
        review_text(f"🚫 Листівку на {human_date(d)} не публікую — скасувала {html.escape(c.get('by', ''))}.")
        st.setdefault("published", {})[key] = "cancelled"
        return
    report_all = []
    runs = []      # (p, lines, ready, broken, done)
    pending = []   # [p, net, n, done, остання помилка]
    for p in plans:
        if p["stop"] or not p["nets"]:
            if p["stop"]:
                report_all.append(f"🚫 {html.escape(p['title'])}: в описі #СТОП — не публікую.")
            continue
        ready = {net: n for net, n in p["nets"].items() if not n["problems"]}
        broken = {net: n for net, n in p["nets"].items() if n["problems"]}
        lines = [f"<b>{html.escape(p['title'])}</b>"]
        if TEST:
            lines.insert(0, "🧪 <b>Тест.</b> Зараз опублікувала б:")
            for net in ready:
                lines.append(f"✅ {NET_LABEL[net]}")
            runs.append((p, lines, ready, broken, None))
            continue
        done = st.setdefault("done", {}).setdefault(f"{key}:{p['event_id']}", {})
        for net, n in ready.items():
            if net in done:   # уже вийшло при попередньому запуску — не дублюємо
                continue
            try:
                done[net] = PUBLISHERS[net](n, p)
                save_state(st)   # одразу: якщо запуск обірветься, повтор не продублює
            except Exception as e:  # noqa: BLE001
                log(f"   {NET_LABEL[net]}: {e}")
                pending.append([p, net, n, done, e])
        runs.append((p, lines, ready, broken, done))

    # Повтори (14.12): лише тимчасові збої; одне попередження на весь запуск, далі – передача людям
    deadline = datetime.now(KYIV).replace(hour=RETRY_UNTIL[0], minute=RETRY_UNTIL[1], second=0, microsecond=0)
    retry = [x for x in pending if is_transient(x[4], x[1])]
    give_up = [x for x in pending if x not in retry]
    tries = 1
    if retry and datetime.now(KYIV) + timedelta(seconds=RETRY_EVERY) <= deadline:
        names = ", ".join(f"{NET_LABEL[x[1]]} ({html.escape(x[0]['title'])})" for x in retry)
        review_text(f"⚠️ Листівки: не вийшло – {names}. Остання помилка: {html.escape(str(retry[0][4]))[:300]}\n"
                    f"Бот пробує сам кожні 5 хв до {RETRY_UNTIL[0]}:{RETRY_UNTIL[1]:02d} – <b>НІЧОГО НЕ РОБИ</b>, "
                    f"інакше буде дубль. Якщо не вийде – надішлю картку й текст для ручної публікації.")
        while retry and datetime.now(KYIV) + timedelta(seconds=RETRY_EVERY) <= deadline:
            time.sleep(RETRY_EVERY)
            tries += 1
            still = []
            for x in retry:
                p, net, n, done, _ = x
                try:
                    link = already_out(net, n)
                    if link:
                        done[net] = f"{link} (Meta відповіла помилкою, але допис вийшов)"
                    else:
                        done[net] = PUBLISHERS[net](n, p) + f" (з {tries}-ї спроби)"
                    save_state(st)
                except Exception as e:  # noqa: BLE001
                    log(f"   {NET_LABEL[net]}, спроба {tries}: {e}")
                    x[4] = e
                    (still if is_transient(e, net) else give_up).append(x)
            retry = still
    for x in retry + give_up:
        p, net, n, done, e = x
        if net != "stories":   # сторіз вручну не передаємо (як у DeepState) – лише рядок у звіті
            hand_off(p, net, n, e, x in retry)

    for p, lines, ready, broken, done in runs:
        if done is not None:
            ok_any = any(net in done for net in ready)
            fail_any = any(net not in done for net in ready)
            for net in ready:
                if net in done:
                    lines.append(f"✅ {NET_LABEL[net]}: {html.escape(done[net])}")
                else:
                    err = next((x[4] for x in pending if x[0] is p and x[1] == net), "")
                    lines.append(f"❌ {NET_LABEL[net]}: {html.escape(str(err))} – "
                                 + ("сторіз не повторюємо й вручну не ставимо" if net == "stories"
                                    else "передано новинарю на чергуванні"))
            if ok_any and not fail_any and not broken and p["folder"] and p["root"]:
                try:
                    where = archive_folder(p["root"], p["folder"], d.year)
                    lines.append(f"📁 Папку перенесено в «{where}».")
                except Exception as e:  # noqa: BLE001
                    lines.append(f"⚠️ Папку не перенесено в архів: {html.escape(str(e))}")
        for net, n in broken.items():
            lines.append(f"❌ {NET_LABEL[net]} — не вийшло: {html.escape('; '.join(n['problems']))}")
        report_all.append("\n".join(lines))
    if report_all:
        review_text("\n\n".join(report_all))
    if not (FORCE and TEST):
        st.setdefault("published", {})[key] = datetime.now(KYIV).isoformat(timespec="minutes")


# ============================ СТАТИСТИКА ЛИСТІВОК (рішення 21.11) ============================

def _ins_value(js) -> int | None:
    for m in (js or {}).get("data", []):
        if "total_value" in m:
            return int((m["total_value"] or {}).get("value") or 0)
        vals = m.get("values") or []
        if vals and isinstance(vals[0].get("value"), (int, float)):
            return int(vals[0]["value"])
    return None


def _median(xs: list) -> float | None:
    xs = sorted(x for x in xs if isinstance(x, (int, float)))
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def _fb_posts(page_id: str, since: datetime) -> dict:
    _, tok = fb_credentials(page_id)
    js = requests.get(f"{FB_GRAPH}/{page_id}/posts", params={
        "fields": "id,message,shares,reactions.summary(true).limit(0),comments.summary(true).limit(0)",
        "since": int(since.timestamp()), "limit": 100, "access_token": tok}, timeout=60).json()
    out = {}
    for p in js.get("data", []):
        if (p.get("message") or "").lstrip().startswith("DeepState"):
            continue
        eng = ((p.get("reactions") or {}).get("summary", {}).get("total_count", 0)
               + (p.get("comments") or {}).get("summary", {}).get("total_count", 0)
               + (p.get("shares") or {}).get("count", 0))
        reach = None
        for metric in ("post_impressions_unique", "post_total_media_view_unique"):
            reach = _ins_value(requests.get(f"{FB_GRAPH}/{p['id']}/insights",
                                            params={"metric": metric, "access_token": tok}, timeout=30).json())
            if reach is not None:
                break
        out[p["id"]] = (reach, eng)
    return out


def _ig_posts(since: datetime) -> dict:
    page_id, tok = fb_credentials()
    ig = ig_api.ig_user_id(FB_GRAPH, page_id, tok)
    js = requests.get(f"{FB_GRAPH}/{ig}/media", params={
        "fields": "id,caption,timestamp,permalink,like_count,comments_count", "limit": 60,
        "access_token": tok}, timeout=60).json()
    out = {}
    for m in js.get("data", []):
        ts = datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00"))
        if ts < since or (m.get("caption") or "").lstrip().startswith("DeepState"):
            continue
        reach = _ins_value(requests.get(f"{FB_GRAPH}/{m['id']}/insights",
                                        params={"metric": "reach", "access_token": tok}, timeout=30).json())
        out[(m.get("permalink") or "").rstrip("/").split("/")[-1]] = (reach, (m.get("like_count") or 0) + (m.get("comments_count") or 0))
    return out


def _threads_posts(since: datetime) -> dict:
    tok = os.getenv("THREADS_TOKEN", "").strip()
    js = requests.get(f"{THREADS_GRAPH}/me/threads", params={
        "fields": "id,text,timestamp,permalink", "since": int(since.timestamp()), "limit": 60,
        "access_token": tok}, timeout=60).json()
    out = {}
    for p in js.get("data", []):
        if (p.get("text") or "").lstrip().startswith("DeepState"):
            continue
        ins = requests.get(f"{THREADS_GRAPH}/{p['id']}/insights",
                           params={"metric": "views,likes,replies,reposts", "access_token": tok}, timeout=30).json()
        v = {m["name"]: (m.get("values") or [{}])[0].get("value", 0) for m in ins.get("data", [])}
        out[(p.get("permalink") or "").rstrip("/").split("/")[-1]] = (v.get("views"), v.get("likes", 0) + v.get("replies", 0) + v.get("reposts", 0))
    return out


def card_stats(st: dict, days: int = 35) -> list[str]:
    """Результати опублікованих листівок порівняно з медіаною інших дописів сторінки за той самий період."""
    today = datetime.now(KYIV).date()
    items = []
    for key, nets in (st.get("done") or {}).items():
        d = date.fromisoformat(key.split(":")[0])
        if today - timedelta(days=days) <= d <= today - timedelta(days=1):
            items.append((d, key.split(":", 1)[1], nets))
    if not items:
        return []
    since = datetime.combine(min(i[0] for i in items) - timedelta(days=21), datetime.min.time(), KYIV)
    src = {}
    for net, fn in (("fb", lambda: _fb_posts(FB_WHITE, since)), ("fby", lambda: _fb_posts(FB_YELLOW, since)),
                    ("ig", lambda: _ig_posts(since)), ("threads", lambda: _threads_posts(since))):
        try:
            src[net] = fn()
        except Exception as e:  # noqa: BLE001
            log(f"Статистика {net}: {e}")
            src[net] = {}
    def key_of(net, link):
        link = (link or "").split(" ")[0].rstrip("/")
        return link.split("facebook.com/")[-1] if net in ("fb", "fby") else link.split("/")[-1]
    card_keys = {net: {key_of(net, n.get(net)) for _, _, n in items} for net in src}
    med = {net: (_median([r for k, (r, e) in data.items() if k not in card_keys[net]]),
                 _median([e for k, (r, e) in data.items() if k not in card_keys[net]])) for net, data in src.items()}
    lines = []
    for d, ev_id, nets in sorted(items):
        title = ""
        try:
            title = next((p["title"] for p in build_plan(d) if p["event_id"] == ev_id), "")
        except Exception:  # noqa: BLE001
            pass
        parts = []
        for net in ("fby", "fb", "ig", "threads"):
            if net not in nets or net not in src:
                continue
            r, e = src[net].get(key_of(net, nets[net]), (None, None))
            mr, me = med[net]
            if r is None and e is None:
                parts.append(f"{SHORT[net]}: немає даних")
                continue
            mark = "✅" if (r or 0) >= (mr or 0) else ("➖" if mr and (r or 0) >= mr / 2 else "❌")
            unit = "переглядів" if net == "threads" else "охопл."
            parts.append(f"{mark} {SHORT[net]}: {r if r is not None else '?'} {unit}, {e or 0} взаєм."
                         + (f" (зазвичай {round(mr)} / {round(me or 0)})" if mr is not None else ""))
        if parts:
            lines.append(f"<b>{d.day}.{d.month:02d} {html.escape(title)}</b>\n   " + "\n   ".join(parts))
    return lines


def run_week(start: date) -> None:
    """Щопонеділковий огляд (рішення Юлі 19.11): усі дати на 14 днів уперед — що готово, чого бракує."""
    end = start + timedelta(days=13)
    lines = [f"📅 <b>Листівки на два тижні: {start.day}.{start.month:02d}–{end.day}.{end.month:02d}</b>"]
    found = False
    for i in range(14):
        d = start + timedelta(days=i)
        for p in build_plan(d):
            found = True
            head = f"{d.day}.{d.month:02d} ({WEEKDAYS[d.weekday()]}) {html.escape(p['title'])}"
            if p["stop"]:
                lines.append(f"🚫 {head} — #СТОП, не публікуємо")
                continue
            if not p["nets"]:
                what = "немає текстів під мітками" + ("" if p["folder"] else f" і папки «{d.month:02d}.{d.day:02d} …»")
                lines.append(f"❌ {head} — {what}")
                continue
            miss_cards = sorted({FORMAT_LABEL[n["fmt"]] for n in p["nets"].values()
                                 if any("картки" in x or "папки" in x for x in n["problems"])})
            other = []
            for net, n in p["nets"].items():
                for x in n["problems"]:
                    if "картки" in x or "папки" in x:
                        continue
                    other.append(f"{SHORT[net]}: {x}")
            probs = []
            if not p["folder"]:
                probs.append(f"немає папки «{d.month:02d}.{d.day:02d} …» з картками")
            elif miss_cards:
                probs.append("немає карток " + ", ".join(miss_cards))
            probs += list(dict.fromkeys(other))
            nets = ", ".join(SHORT[n] for n in p["nets"])
            if probs:
                lines.append(f"❌ {head} — " + html.escape("; ".join(probs)))
            else:
                lines.append(f"✅ {head} — усе готово ({nets})")
            for w in p["warn"]:
                lines.append(f"   ⚠️ {html.escape(w)}")
    if not found:
        lines.append("Дат у календарі на ці два тижні немає.")
    else:
        lines.append("\nДе ❌ — виправ до вечора напередодні: о 18:00 бот надішле превʼю, о 8:30 опублікує готове.")
    review_text("\n".join(lines))
    try:
        res = card_stats(STATE_FOR_WEEK)
    except Exception as e:  # noqa: BLE001
        res = []
        log(f"Статистика листівок: {e}")
    if res:
        review_text(("📊 <b>Як спрацювали листівки (останні 5 тижнів)</b>\n\n" + "\n\n".join(res)
                     + "\n\n<i>«Зазвичай» – медіана інших дописів сторінки за той самий час (без DeepState). "
                       "✅ не гірше за звичайне, ➖ від половини, ❌ менше половини. Telegram: перегляди бот не бачить.</i>")[:4000])


STATE_FOR_WEEK: dict = {}



def hc_ping(slug: str) -> None:
    """Сигнал «я живий» у Healthchecks.io (4.12.2026, запобіжник без ШІ): якщо сигналу немає вчасно,
    Юлі приходить тривога в Telegram. Ключ – секрет HC_PING_KEY; без нього або при збої – тихо пропускаємо."""
    key = os.getenv("HC_PING_KEY", "").strip()
    if not key or os.getenv("KARTKY_TEST") == "1":
        return
    try:
        requests.get(f"https://hc-ping.com/{key}/{slug}", timeout=15)
        log(f"Healthchecks: сигнал «{slug}» надіслано.")
    except Exception as e:  # noqa: BLE001
        log(f"Healthchecks: сигнал не пішов ({e}).")

def main() -> int:
    st = load_state()
    STATE_FOR_WEEK.update(st)
    today = datetime.now(KYIV).date()
    forced = os.getenv("KARTKY_DATE", "").strip()
    try:
        if MODE == "poll":
            poll(st)
        elif MODE == "watch":
            watch_cards(st)
        elif MODE == "statsdry":   # статистика листівок лише в журнал (для перевірки Claude)
            for line in card_stats(st):
                log(re.sub(r"<[^>]+>", "", line))
        elif MODE == "digestdry":   # те саме зведення, але лише в журнал (для перевірки Claude)
            globals()["review_text"] = lambda text, button=None: log("ЗВЕДЕННЯ (не надіслано):\n" + re.sub(r"<[^>]+>", "", text))
            watch_cards(st)
        elif MODE == "fbcheck":   # чи має наш токен доступ до сторінок (нічого не публікує)
            tok = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
            for pid, name in (("111460408546782", "біла"), ("414302258746592", "жовта")):
                js = requests.get(f"{FB_GRAPH}/{pid}", params={"fields": "name,access_token", "access_token": tok},
                                  timeout=30).json()
                if "error" in js:
                    log(f"{name}: помилка — {js['error'].get('message')}")
                else:
                    log(f"{name}: {js.get('name')} — токен сторінки {'є' if js.get('access_token') else 'немає'}, "
                        "")
            dbg = requests.get(f"{FB_GRAPH}/me/accounts", params={"fields": "name,id,tasks", "access_token": tok}, timeout=30).json()
            log(f"me/accounts: {[(a.get('name'), a.get('id'), a.get('tasks')) for a in dbg.get('data', [])] or dbg.get('error', {}).get('message')}")
            perms = requests.get(f"{FB_GRAPH}/me/permissions", params={"access_token": tok}, timeout=30).json()
            log(f"FB дозволи: {[x.get('permission') for x in perms.get('data', []) if x.get('status') == 'granted'] or perms.get('error', {}).get('message')}")
            ttok = os.getenv("THREADS_TOKEN", "").strip()
            lim = requests.get(f"{THREADS_GRAPH}/me/threads_publishing_limit",
                               params={"fields": "quota_usage,reply_quota_usage,reply_config", "access_token": ttok}, timeout=30).json()
            log(f"Threads ліміти/відповіді: {lim}")
        elif MODE == "outcheck":   # 15.12: чи бачить бот уже опубліковану листівку (захист від дублів при збої Meta).
            # Нічого не публікує й не пише в Telegram – лише журнал. Дата – KARTKY_DATE або остання опублікована.
            pub = [k for k, v in sorted(st.get("published", {}).items()) if v not in ("no-events", "cancelled")]
            d = date.fromisoformat(forced) if forced else (date.fromisoformat(pub[-1]) if pub else today)
            hours = int((datetime.now(KYIV) - datetime(d.year, d.month, d.day, tzinfo=KYIV)).total_seconds() // 3600) + 2
            log(f"Перевірка «чи вже вийшло» для листівок {d.isoformat()} (вікно {hours} год, без публікації):")
            for p in build_plan(d):
                log(f"• {p['title']}")
                for net in ("fb", "fby", "ig", "threads"):
                    n = p["nets"].get(net)
                    if not n or not n.get("text"):
                        continue
                    try:
                        link = already_out(net, n, hours=hours, limit=50)
                        log(f"   {NET_LABEL[net]}: {'ЗНАЙДЕНО – ' + link if link else 'НЕ ЗНАЙДЕНО'}")
                    except Exception as e:  # noqa: BLE001 – лише текст помилки, без відповіді API (там токени)
                        log(f"   {NET_LABEL[net]}: помилка перевірки – {str(e)[:200]}")
        elif MODE == "week":
            run_week(date.fromisoformat(forced) if forced else today)
        elif MODE == "check":   # лише перевірка у файл журналу, нічого в Telegram (для Claude)
            for ds in (forced or (today + timedelta(days=1)).isoformat()).split(","):
                d = date.fromisoformat(ds.strip())
                for p in build_plan(d):
                    log("\n" + re.sub(r"<[^>]+>", "", checklist(p, d, "Перевірка")))
                    for fmt, f in (p.get("cards") or {}).items():
                        if f:
                            log(f"   картка {FORMAT_LABEL[fmt]}: {f['name']}, змінено {f.get('modifiedTime')}")
        elif MODE == "publish":
            run_publish(date.fromisoformat(forced) if forced else today, st)
            hc_ping("kartky")
        else:
            run_preview(date.fromisoformat(forced) if forced else today + timedelta(days=1), st)
            hc_ping("kartky-preview")
            watch_cards(st)   # раз на добу, після превʼю: зведення нових карток (рішення 21.11)
    except Exception as e:  # noqa: BLE001
        import traceback
        log(f"Помилка: {e}\n{traceback.format_exc()}")
        try:
            review_text(f"⚠️ Бот листівок: помилка — {html.escape(str(e))[:3000]}")
        except Exception:  # noqa: BLE001
            pass
        save_state(st)
        save_log()
        return 1
    save_state(st)
    log("Готово.")
    save_log()
    return 0


if __name__ == "__main__":
    sys.exit(main())
