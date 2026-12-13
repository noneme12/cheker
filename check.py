import os
import sys
import json
import requests
import feedparser
from urllib.parse import urljoin
from bs4 import BeautifulSoup

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
TARGET_NICK = os.getenv("TARGET_NICK", "Lee_Savchuk")
FORUM_LOGIN = os.getenv("FORUM_LOGIN")
FORUM_PASSWORD = os.getenv("FORUM_PASSWORD")

BASE = "https://forum.hassle.online"
RSS_URL = f"{BASE}/forums/zhaloby-na-administratsiyu.41/index.rss"
HTML_URL = f"{BASE}/forums/zhaloby-na-administratsiyu.41/"
DB_FILE = "seen_threads.json"
MAX_SEEN = 500

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
})
if os.getenv("XF_COOKIES"):
    session.headers["Cookie"] = os.environ["XF_COOKIES"]


def login():
    r = session.get(f"{BASE}/login/", timeout=20)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    tok = soup.find("input", {"name": "_xfToken"})
    token = tok["value"] if tok else ""
    r = session.post(
        f"{BASE}/login/login",
        data={
            "login": FORUM_LOGIN,
            "password": FORUM_PASSWORD,
            "remember": 1,
            "_xfRedirect": f"{BASE}/",
            "_xfToken": token,
        },
        timeout=20,
    )
    print("Статус входа:", r.status_code, "| URL:", r.url)
    print("Cookies:", list(session.cookies.get_dict().keys()))
    page = BeautifulSoup(r.text, "html.parser")
    msg = page.select_one(".blockMessage--error, .blockMessage, .js-formError")
    if msg:
        print("Сообщение форума:", msg.get_text(" ", strip=True)[:300])
    if "xf_user" not in session.cookies.get_dict():
        raise RuntimeError("Вход не удался: неверный пароль, капча или 2FA")
    print("Вход на форум выполнен")


def fetch_rss():
    r = session.get(RSS_URL, timeout=20)
    r.raise_for_status()
    feed = feedparser.parse(r.text)
    if not feed.entries:
        raise ValueError("RSS пустой")
    return [(e.link, e.title, f"{e.title} {e.get('summary', '')}") for e in feed.entries]


def fetch_html():
    r = session.get(HTML_URL, timeout=20)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    items = []
    for div in soup.select(".structItem-title"):
        a = div.find("a", href=lambda h: h and "/threads/" in h)
        if a:
            title = a.get_text(strip=True)
            items.append((urljoin(BASE, a["href"]), title, title))
    if not items:
        raise ValueError("HTML: темы не найдены")
    return items


def send_telegram(text):
    r = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML",
              "disable_web_page_preview": True},
        timeout=15,
    )
    return r.ok


def main():
    first_run = not os.path.exists(DB_FILE)
    seen = []
    if not first_run:
        with open(DB_FILE, encoding="utf-8") as f:
            seen = json.load(f)
    seen_set = set(seen)

    if FORUM_LOGIN and FORUM_PASSWORD and not os.getenv("XF_COOKIES"):
        login()

    try:
        items = fetch_rss()
    except Exception as e:
        print(f"RSS не сработал ({e}), пробую HTML")
        items = fetch_html()

    failed = False
    for link, title, text in items:
        if link in seen_set:
            continue
        if first_run or TARGET_NICK.lower() not in text.lower():
            seen.append(link)
            seen_set.add(link)
            continue
        msg = (f"🚨 <b>Новая жалоба на {TARGET_NICK}!</b>\n\n"
               f"📌 {title}\n🔗 <a href='{link}'>Открыть на форуме</a>")
        if send_telegram(msg):
            seen.append(link)
            seen_set.add(link)
            print(f"[Отправлено] {title}")
        else:
            failed = True

    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(seen[-MAX_SEEN:], f, ensure_ascii=False, indent=2)

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
