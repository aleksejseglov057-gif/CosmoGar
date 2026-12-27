# -*- coding: utf-8 -*-
# CosmoGar — Telegram-бот + мини-сервер для игры «Космо-Огород»
# Команды: /start, /stats, /top, кнопка "🏆 Лидеры"
# Сервер принимает события игры и отдаёт таблицу лидеров.

import os
import json
import time
import threading
import logging
from datetime import datetime, timezone, timedelta

import telebot
from telebot import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------- Настройки ----------
TOKEN = os.environ.get("BOT_TOKEN", "")
PORT = int(os.environ.get("PORT", "8080"))
DATA_FILE = "/tmp/cosmogar_data.json"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("cosmogar")

bot = telebot.TeleBot(TOKEN, skip_pending=True)

# ---------- Хранилище ----------
_lock = threading.Lock()
DATA = {"players": {}}  # user_id -> {name, planted, watered, harvested, dust, last_seen}

def load_data():
    global DATA
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            DATA = json.load(f)
            if "players" not in DATA:
                DATA = {"players": {}}
    except Exception:
        DATA = {"players": {}}

def save_data():
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(DATA, f, ensure_ascii=False)
    except Exception as e:
        log.warning("Не удалось сохранить данные: %s", e)

load_data()

def touch_player(uid, name):
    with _lock:
        p = DATA["players"].setdefault(str(uid), {
            "name": name, "planted": 0, "watered": 0, "harvested": 0, "dust": 0, "last_seen": 0
        })
        if name:
            p["name"] = name
        p["last_seen"] = int(time.time())
    save_data()

# ---------- HTTP-сервер ----------
class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/api/leaderboard"):
            with _lock:
                players = list(DATA["players"].values())
            players.sort(key=lambda p: (-p.get("harvested", 0), -p.get("dust", 0)))
            top = [{
                "name": p.get("name", "???"),
                "harvested": p.get("harvested", 0),
                "dust": p.get("dust", 0)
            } for p in players[:10]]
            self._json(200, {"ok": True, "top": top})
        elif self.path.startswith("/"):
            self._json(200, {"ok": True, "service": "CosmoGar"})
        else:
            self._json(404, {"ok": False})

    def do_POST(self):
        if not self.path.startswith("/api/event"):
            self._json(404, {"ok": False})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            user = body.get("user", {})
            uid, name = user.get("id"), user.get("name", "Космонавт")
            if uid is not None:
                touch_player(uid, name)
                with _lock:
                    p = DATA["players"][str(uid)]
                    t = body.get("type")
                    if t == "plant":
                        p["planted"] = p.get("planted", 0) + 1
                    elif t == "water":
                        p["watered"] = p.get("watered", 0) + 1
                    elif t == "harvest":
                        p["harvested"] = p.get("harvested", 0) + 1
                        p["dust"] = p.get("dust", 0) + int(body.get("amount", 0))
                save_data()
            self._json(200, {"ok": True})
        except Exception as e:
            log.warning("Ошибка обработки события: %s", e)
            self._json(400, {"ok": False, "error": str(e)})

    def log_message(self, *args):
        pass  # не засоряем логи HTTP-запросами

def run_http():
    try:
        server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
        log.info("CosmoGar HTTP-сервер слушает порт %s", PORT)
        server.serve_forever()
    except Exception as e:
        log.error("HTTP-сервер упал: %s", e)

# ---------- Команды бота ----------
WELCOME = ("🌌 Добро пожаловать в Космо-Огород!\n\n"
           "Вы — садовник на далёкой планете. Выращивайте космические растения,\n"
           "собирайте звёздную пыль, покупайте улучшения и открывайте новые миры.\n\n"
           "Нажмите кнопку «🌱 Играть» — и в добрый путь!")

def main_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton("🌱 Играть"))
    kb.add(types.KeyboardButton("📊 Моя статистика"), types.KeyboardButton("🏆 Лидеры"))
    return kb

@bot.message_handler(commands=["start"])
def cmd_start(m):
    touch_player(m.from_user.id, m.from_user.first_name or m.from_user.username or "Космонавт")
    bot.send_message(m.chat.id, WELCOME, reply_markup=main_keyboard())

@bot.message_handler(func=lambda m: m.text == "🌱 Играть")
def btn_play(m):
    bot.send_message(m.chat.id, "🌾 Огород ждёт! Открываю игру...",
                     reply_markup=types.InlineKeyboardMarkup().add(
                         types.InlineKeyboardButton("🌱 Играть", web_app=types.WebAppInfo(
                             url=os.environ.get("GAME_URL", "https://ваш-ник.github.io/CosmoGar/")))))

def stats_text(uid):
    with _lock:
        p = DATA["players"].get(str(uid))
    if not p:
        return "📊 Пока пусто — откройте игру и посадите первое растение!"
    return ("📊 Ваша статистика\n\n"
            "🌱 Посажено: %s\n💧 Полито: %s\n🌾 Собрано: %s\n⭐ Звёздная пыль: %s"
            % (p.get("planted", 0), p.get("watered", 0), p.get("harvested", 0), p.get("dust", 0)))

@bot.message_handler(commands=["stats"])
@bot.message_handler(func=lambda m: m.text == "📊 Моя статистика")
def cmd_stats(m):
    bot.send_message(m.chat.id, stats_text(m.from_user.id))

def top_text():
    with _lock:
        players = list(DATA["players"].values())
    if not players:
        return "🏆 Таблица лидеров пуста — станьте первым!"
    players.sort(key=lambda p: (-p.get("harvested", 0), -p.get("dust", 0)))
    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 Лидеры Космо-Огорода\n"]
    for i, p in enumerate(players[:10]):
        icon = medals[i] if i < 3 else "%d." % (i + 1)
        lines.append("%s %s — 🌾 %s | ⭐ %s" % (icon, p.get("name", "???"),
                                               p.get("harvested", 0), p.get("dust", 0)))
    return "\n".join(lines)

@bot.message_handler(commands=["top"])
@bot.message_handler(func=lambda m: m.text == "🏆 Лидеры")
def cmd_top(m):
    bot.send_message(m.chat.id, top_text())

# ---------- Ежедневное напоминание (19:00 МСК) ----------
def reminder_loop():
    msk = timezone(timedelta(hours=3))
    while True:
        now = datetime.now(msk)
        nxt = now.replace(hour=19, minute=0, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        time.sleep(max(1, (nxt - now).total_seconds()))
        try:
            with _lock:
                ids = list(DATA["players"].keys())
            for uid in ids:
                try:
                    bot.send_message(int(uid), "🚀 Урожай созрел! Загляните на космо-огород 🌱",
                                     reply_markup=main_keyboard())
                except Exception:
                    pass
        except Exception as e:
            log.warning("Ошибка напоминаний: %s", e)

# ---------- Запуск ----------
def main():
    log.info("CosmoGar bot запущен!")
    threading.Thread(target=run_http, daemon=True).start()
    threading.Thread(target=reminder_loop, daemon=True).start()
    # infinity_polling сам переживает ошибки сети и конфликты 409 — процесс не умрёт
    bot.infinity_polling(timeout=30, long_polling_timeout=10, skip_pending=True)

if __name__ == "__main__":
    main()
