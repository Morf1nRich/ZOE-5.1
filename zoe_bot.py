"""
Проверяет https://www.zoe.com.ua/outage/ и присылает в Telegram
новые/изменённые графики отключений для очереди 5.1.
Запускается по расписанию через GitHub Actions (.github/workflows/check.yml).
Нужны секреты репозитория TG_TOKEN и TG_CHAT_ID.
"""
import hashlib
import json
import os
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

URL = "https://www.zoe.com.ua/outage/"
QUEUE = "5.1"

STATE_FILE = Path(__file__).with_name("state.json")

TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT_ID = os.environ["TG_CHAT_ID"]

HEADERS = {"User-Agent": "Mozilla/5.0 (outage-notifier)"}

# Строка с очередью: "5.1: 08:00 – 12:00, 16:00 – 20:00" / "5.1 - ..." / "черга 5.1 ..."
QUEUE_RE = re.compile(rf"(?<![\d.]){re.escape(QUEUE)}(?![\d])\s*[:\-–—]?\s*(.*)")
# Любая строка очереди вида "4.2: ..." — это не заголовок
ANY_QUEUE_RE = re.compile(r"\s*\d\.\d\s*[:\-–—]")
# Заголовок записи с датой: "ГПВ на 02.12.2026", "графік ... 2 грудня" и т.п.
DATE_RE = re.compile(r"\d{1,2}\.\d{1,2}(\.\d{2,4})?|\d{1,2}\s+(січня|лютого|березня|квітня|травня|"
                     r"червня|липня|серпня|вересня|жовтня|листопада|грудня)", re.I)


def fetch_lines() -> list[str]:
    r = requests.get(URL, headers=HEADERS, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    text = soup.get_text("\n")
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def extract_schedules(lines: list[str]) -> list[dict]:
    """Возвращает список {title, schedule} для каждой записи, где упомянута 5.1."""
    result, title = [], ""
    for ln in lines:
        if DATE_RE.search(ln) and len(ln) < 200 and not ANY_QUEUE_RE.match(ln):
            title = ln
        m = QUEUE_RE.search(ln)
        if m:
            sched = m.group(1).strip() or "(время не указано)"
            item = {"title": title, "schedule": sched}
            if item not in result:
                result.append(item)
    return result


def item_id(item: dict) -> str:
    return hashlib.sha1(f"{item['title']}|{item['schedule']}".encode()).hexdigest()


def load_state() -> set[str]:
    try:
        return set(json.loads(STATE_FILE.read_text()))
    except Exception:
        return set()


def save_state(seen: set[str]) -> None:
    STATE_FILE.write_text(json.dumps(sorted(seen)))


def send(text: str) -> None:
    requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        data={"chat_id": TG_CHAT_ID, "text": text, "disable_web_page_preview": True},
        timeout=30,
    ).raise_for_status()


def check_once(seen: set[str], first_run: bool) -> None:
    items = extract_schedules(fetch_lines())
    new = [it for it in items if item_id(it) not in seen]
    # При первом запуске присылаем только самую свежую запись, чтобы не заспамить.
    if first_run:
        new = new[:1]
    for it in reversed(new):  # от старых к новым
        send(f"⚡ Очередь {QUEUE}\n{it['title']}\n\n{it['schedule']}\n\n{URL}")
    seen.update(item_id(it) for it in items)
    save_state(seen)


def main() -> None:
    # Одна проверка за запуск: расписание задаёт GitHub Actions.
    seen = load_state()
    lines = fetch_lines()
    print(f"Страница загружена, строк текста: {len(lines)}")
    found = extract_schedules(lines)
    print(f"Найдено записей с {QUEUE}: {len(found)}")
    for it in found[:5]:
        print(" -", it["title"], "|", it["schedule"])
    check_once(seen, first_run=not seen)


if __name__ == "__main__":
    main()
