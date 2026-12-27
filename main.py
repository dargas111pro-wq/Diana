"""Телеграм-бот и сервер мини-приложения в одном файле. Только стандартная библиотека."""
import json
import logging
import mimetypes
import os
import re
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("API_TOKEN")
PORT = int(os.getenv("PORT", "3000"))
ROOT = Path(__file__).resolve().parent
# Наружу отдаются только эти файлы: код бота через сайт не открыть.
PUBLIC = {"index.html"} | {p.name for p in ROOT.iterdir() if p.suffix in (".mp4", ".jpg")}

# Сообщение, которое приходит по /start. Меняйте как хотите.
MESSAGE = """О любимая, привет ❤️

От твоего любимого Маси"""


def webapp_url():
    url = (os.getenv("WEBAPP_URL") or os.getenv("DOMAIN") or "").strip().rstrip("/")
    if url and not url.startswith("http"):
        url = "https://" + url
    return url


class Handler(SimpleHTTPRequestHandler):
    """Отдаёт файлы мини-приложения. Поддерживает Range: без него iPhone не играет видео."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, b"ok", "text/plain")
        if not self._allowed():
            return self.send_error(404)
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        path = Path(self.translate_path(self.path))
        if not match or not any(match.groups()) or not path.is_file():
            return super().do_GET()
        size = path.stat().st_size
        first, last = match.groups()
        if first:
            start, end = int(first), min(int(last or size - 1), size - 1)
        else:
            start, end = max(size - int(last), 0), size - 1
        if start > end:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        with path.open("rb") as f:
            f.seek(start)
            body = f.read(end - start + 1)
        kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self._send(206, body, kind, {"Content-Range": f"bytes {start}-{end}/{size}"})

    def do_HEAD(self):
        if not self._allowed():
            return self.send_error(404)
        super().do_HEAD()

    def _allowed(self):
        name = self.path.split("?")[0].split("#")[0].lstrip("/") or "index.html"
        return name in PUBLIC

    def _send(self, code, body, kind, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Accept-Ranges", "bytes")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def list_directory(self, path):
        self.send_error(404)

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
