"""
Читает публичный Telegram-канал облэнерго (веб-версия t.me/s/...)
и присылает в ваш Telegram новые/изменённые графики для очереди 5.1.
Запускается по расписанию через GitHub Actions (.github/workflows/main.yml).
Нужны секреты репозитория TG_TOKEN и TG_CHAT_ID.
"""
import hashlib
import json
import os
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# ↓↓↓ Впишите сюда имя канала без @ (например, для @example_channel -> "example_channel")
CHANNEL = "zoe_alarm"
QUEUE = "5.1"

URL = f"https://t.me/s/{CHANNEL}"
STATE_FILE = Path(__file__).with_name("state.json")

TG_TOKEN = os.environ["TG_TOKEN"]
TG_CHAT_ID = os.environ["TG_CHAT_ID"]

HEADERS = {"User-Agent": "Mozilla/5.0 (outage-notifier)"}

# Строка с очередью: "5.1: 08:00 – 12:00" / "5.1 - ..." / "Черга 5.1: ..."
QUEUE_RE = re.compile(rf"(?<![\d.]){re.escape(QUEUE)}(?![\d])\s*[:\-–—]?\s*(.*)")


def fetch_posts() -> list[dict]:
    """Последние посты канала: [{id, link, date, text}] от старых к новым."""
    r = requests.get(URL, headers=HEADERS, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    posts = []
    for msg in soup.select("div.tgme_widget_message[data-post]"):
        text_el = msg.select_one("div.tgme_widget_message_text")
        if not text_el:
            continue  # пост без текста (только картинка)
        for br in text_el.find_all("br"):
            br.replace_with("\n")
        time_el = msg.select_one("time[datetime]")
        post = msg["data-post"]  # "channel/12345"
        posts.append({
            "id": post,
            "link": f"https://t.me/{post}",
            "date": time_el["datetime"][:16].replace("T", " ") if time_el else "",
            "text": text_el.get_text(),
        })
    return posts


def extract(post: dict) -> dict | None:
    """Достаёт из поста заголовок (первая строка) и строки с нужной очередью."""
    lines = [ln.strip() for ln in post["text"].splitlines() if ln.strip()]
    found = [m.group(1).strip() or "(время не указано)"
             for ln in lines if (m := QUEUE_RE.search(ln))]
    if not found:
        return None
    return {"id": post["id"], "link": post["link"], "date": post["date"],
            "title": lines[0][:200], "schedule": "\n".join(found)}


def item_key(item: dict) -> str:
    # Ключ включает текст графика: если пост отредактируют, придёт обновление.
    return hashlib.sha1(f"{item['id']}|{item['schedule']}".encode()).hexdigest()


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


def main() -> None:
    seen = load_state()
    first_run = not seen

    posts = fetch_posts()
    print(f"Загружено постов с текстом: {len(posts)}")
    items = [it for p in posts if (it := extract(p))]
    print(f"Постов с очередью {QUEUE}: {len(items)}")
    for it in items[-5:]:
        print(" -", it["date"], "|", it["title"], "|", it["schedule"].replace("\n", " / "))

    new = [it for it in items if item_key(it) not in seen]
    if first_run:
        new = new[-1:]  # при первом запуске — только самый свежий пост
    for it in new:
        send(f"⚡ Очередь {QUEUE}\n{it['title']}\n\n{it['schedule']}\n\n{it['link']}")
    print(f"Отправлено сообщений: {len(new)}")

    seen.update(item_key(it) for it in items)
    save_state(seen)


if __name__ == "__main__":
    main()
