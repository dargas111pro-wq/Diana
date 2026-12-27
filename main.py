"""Телеграм-бот и сервер мини-приложения в одном файле. Только стандартная библиотека."""
import json
import logging
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("API_TOKEN")
PORT = int(os.getenv("PORT", "3000"))
PAGE = Path(__file__).resolve().parent / "index.html"

# Сообщение, которое приходит по /start. Меняйте как хотите.
MESSAGE = """О любимая, привет ❤️

От твоего любимого Маси"""


def webapp_url():
    url = (os.getenv("WEBAPP_URL") or os.getenv("DOMAIN") or "").strip().rstrip("/")
    if url and not url.startswith("http"):
        url = "https://" + url
    return url


class Handler(BaseHTTPRequestHandler):
    """Отдаёт одну страницу мини-приложения. Остальные файлы через сайт не открыть."""

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            body, kind = b"ok", "text/plain"
        elif path in ("/", "/index.html"):
            body, kind = PAGE.read_bytes(), "text/html; charset=utf-8"
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def api(method, **params):
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=json.dumps(params).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)["result"]


def send_welcome(chat_id):
    url = webapp_url()
    params = {"chat_id": chat_id, "text": MESSAGE}
    if url:
        params["reply_markup"] = {
            "inline_keyboard": [[{"text": "💝 Для любимой", "web_app": {"url": url}}]]
        }
    api("sendMessage", **params)


def run_bot():
    url = webapp_url()
    if not url:
        log.warning("Нет DOMAIN/WEBAPP_URL: кнопки мини-приложения не будет. Включите домен в Bothost.")
    ready = False
    offset = 0
    while True:
        try:
            if not ready:
                api("deleteWebhook")
                if url:
                    api("setChatMenuButton", menu_button={
                        "type": "web_app", "text": "Для любимой", "web_app": {"url": url}})
                ready = True
                log.info("Бот запущен, мини-приложение: %s", url or "не настроено")
            for update in api("getUpdates", offset=offset, timeout=30, allowed_updates=["message"]):
                offset = update["update_id"] + 1
                message = update.get("message", {})
                if message.get("chat", {}).get("type") == "private":
                    try:
                        send_welcome(message["chat"]["id"])
                    except Exception as error:
                        log.error("Не удалось отправить сообщение: %s", error)
        except Exception as error:
            log.error("Ошибка Telegram: %s", error)
            time.sleep(5)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    if TOKEN:
        threading.Thread(target=run_bot, daemon=True).start()
    else:
        log.error("Нет BOT_TOKEN: работает только сайт.")
    log.info("Сайт слушает порт %s", PORT)
    server.serve_forever()
