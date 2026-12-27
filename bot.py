# -*- coding: utf-8 -*-
"""
CosmoGar bot — Telegram-бот космо-огорода со статистикой, лидербордом и мини-сервером.
Требования: requirements.txt (pyTelegramBotAPI). Запуск: python bot.py
"""
import json
import os
import threading
import time
from collections import defaultdict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import telebot
from telebot import types

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
PORT = int(os.environ.get("PORT", "8080"))

bot = telebot.TeleBot(BOT_TOKEN, skip_pending=True) if BOT_TOKEN else None

DATA_FILE = "stats.json"
_lock = threading.Lock()

def _load():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def _save(d):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)

def register_user(uid, name):
    with _lock:
        d = _load()
        u = d.setdefault(str(uid), {"name": name, "harvested": 0, "watered": 0, "planted": 0, "dust": 0})
        if name and u.get("name") != name:
            u["name"] = name
        _save(d)
        return u

def add_event(uid, name, etype, amount=0):
    with _lock:
        d = _load()
        u = d.setdefault(str(uid), {"name": name, "harvested": 0, "watered": 0, "planted": 0, "dust": 0})
        if name and u.get("name") != name:
            u["name"] = name
        if etype == "harvest":
            u["harvested"] = u.get("harvested", 0) + 1
            u["dust"] = u.get("dust", 0) + amount
        elif etype == "water":
            u["watered"] = u.get("watered", 0) + 1
        elif etype == "plant":
            u["planted"] = u.get("planted", 0) + 1
        _save(d)

def top_players(n=10):
    d = _load()
    arr = sorted(d.items(), key=lambda kv: (kv[1].get("harvested", 0), kv[1].get("dust", 0)), reverse=True)
    return [(uid, u) for uid, u in arr[:n]]

def totals():
    d = _load()
    players = len(d)
    planted = sum(u.get("planted", 0) for u in d.values())
    watered = sum(u.get("watered", 0) for u in d.values())
    harvested = sum(u.get("harvested", 0) for u in d.values())
    dust = sum(u.get("dust", 0) for u in d.values())
    return players, planted, watered, harvested, dust

# ---------------- мини-сервер для игры ----------------

class Handler(BaseHTTPRequestHandler):
    def _send(self, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/api/leaderboard"):
            arr = []
            medals = ["🥇", "🥈", "🥉"]
            for i, (uid, u) in enumerate(top_players(10)):
                arr.append({
                    "name": u.get("name", "Космонавт"),
                    "harvested": u.get("harvested", 0),
                    "dust": u.get("dust", 0),
                })
            self._send({"ok": True, "top": arr})
        elif self.path.startswith("/ping"):
            self._send({"ok": True, "pong": True})
        else:
            self._send({"ok": False, "error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/api/event"):
            self._send({"ok": False})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self._send({"ok": False})
            return
        user = data.get("user") or {}
        uid = str(user.get("id") or "")
        name = user.get("name") or "Космонавт"
        if uid:
            add_event(uid, name, data.get("type", ""), data.get("amount", 0))
        self._send({"ok": True})

    def log_message(self, *a):
        pass

def run_server():
    httpd = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print("CosmoGar HTTP-сервер слушает порт " + str(PORT))
    httpd.serve_forever()

# ---------------- команды бота ----------------

if bot:
    @bot.message_handler(commands=["start"])
    def cmd_start(m):
        register_user(m.from_user.id, m.from_user.first_name or m.from_user.username or "Космонавт")
        kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
        kb.row(types.KeyboardButton("🌱 Играть"), types.KeyboardButton("📊 Моя статистика"))
        kb.row(types.KeyboardButton("🏆 Лидеры"))
        webapp = types.WebAppInfo(url="https://ВАШ-ЛОГИН.github.io/CosmoGar/")
        btn = types.KeyboardButton("🚀 Открыть огород", web_app=webapp)
        kb.row(btn)
        bot.send_message(m.chat.id,
            "🌌 Добро пожаловать в Космо-Огород!\n\n"
            "Вы — садовник на дальней планете. Выращивайте космические растения, "
            "собирайте звёздную пыль, покупайте улучшения и открывайте новые миры.\n\n"
            "Нажмите кнопку «🌱 Играть» — и в добрый путь!", reply_markup=kb)

    @bot.message_handler(func=lambda m: m.text == "🌱 Играть")
    def play(m):
        cmd_start(m)

    @bot.message_handler(func=lambda m: m.text in ("📊 Моя статистика",) or m.text.startswith("/stats"))
    def stats(m):
        u = register_user(m.from_user.id, m.from_user.first_name or m.from_user.username or "Космонавт")
        players, planted, watered, harvested, dust = totals()
        bot.send_message(m.chat.id,
            "📊 Статистика огорода\n\n"
            "Космонавтов-садовников на борту: " + str(players) + "\n"
            "Всего посажено: " + str(planted) + "\n"
            "Всего полито: " + str(watered) + "\n"
            "Всего урожаев: " + str(harvested) + "\n"
            "Звёздной пыли собрано: " + str(dust) + " ⭐\n\n"
            "Каждый новый игрок приближает открытие новых планет! 🚀")

    @bot.message_handler(func=lambda m: m.text == "🏆 Лидеры" or m.text.startswith("/top"))
    def top(m):
        t = top_players(10)
        if not t:
            bot.send_message(m.chat.id, "Пока пусто — станьте первым чемпионом огорода! 🌱")
            return
        medals = ["🥇", "🥈", "🥉"]
        lines = ["🏆 Лидеры Космо-Огорода\n"]
        for i, (uid, u) in enumerate(t):
            mark = medals[i] if i < 3 else str(i + 1) + "."
            me = " — это вы!" if str(uid) == str(m.from_user.id) else ""
            lines.append(mark + " " + u.get("name", "Космонавт") + me +
                         "\n    🌾 " + str(u.get("harvested", 0)) + " урожаев · ⭐ " + str(u.get("dust", 0)))
        bot.send_message(m.chat.id, "\n".join(lines))

    def reminder_loop():
        # напоминание «Урожай созрел!» в 19:00 по Москве
        import zoneinfo
        tz = zoneinfo.ZoneInfo("Europe/Moscow")
        while True:
            now = datetime.now(tz)
            target = now.replace(hour=19, minute=0, second=0, microsecond=0)
            if now >= target:
                target = target.replace(day=target.day + 1)
            time.sleep(max(1, (target - now).total_seconds()))
            d = _load()
            for uid in list(d.keys()):
                try:
                    bot.send_message(int(uid), "🍅 Урожай созрел! Загляните в Космо-Огород — грядки ждут вас!")
                except Exception:
                    pass

    if BOT_TOKEN:
        threading.Thread(target=reminder_loop, daemon=True).start()
        threading.Thread(target=run_server, daemon=True).start()
        print("CosmoGar bot запущен!")
        bot.infinity_polling(skip_pending=True)
    else:
        run_server()
else:
    run_server()
