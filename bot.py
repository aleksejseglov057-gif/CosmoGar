# -*- coding: utf-8 -*-
"""
CosmoGar — бот-компаньон для игры «Космо-Огород».
Команды: /start, /stats, /top. Плюс мини-сервер для приёма событий из игры
и выдачи таблицы лидеров.
"""
import os
import json
import time
import threading
import logging
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import telebot
from telebot import types

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("cosmogar")

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
PORT = int(os.environ.get("PORT", "8080"))
PUBLIC_DOMAIN = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
WEBAPP_URL = (
    os.environ.get("WEBAPP_URL", "").strip()
    or ("https://" + PUBLIC_DOMAIN if PUBLIC_DOMAIN else "")
)
DATA_FILE = "cosmo_data.json"
DATA_LOCK = threading.Lock()

DEFAULT_TOTALS = {"planted": 0, "watered": 0, "harvested": 0, "dust": 0}


def load_data():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    data.setdefault("users", {})
    totals = data.setdefault("totals", dict(DEFAULT_TOTALS))
    for k, v in DEFAULT_TOTALS.items():
        totals.setdefault(k, 0)
    return data


def save_data(data):
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        log.exception("Не удалось сохранить данные")


def get_user(data, uid, name=""):
    u = data["users"].setdefault(
        str(uid),
        {"name": name or "Космонавт", "planted": 0, "watered": 0, "harvested": 0, "dust": 0, "last_seen": 0},
    )
    if name:
        u["name"] = name
    return u


def sorted_top(data, key, limit=10):
    users = [u for u in data["users"].values() if u.get(key)]
    users.sort(key=lambda u: u.get(key, 0), reverse=True)
    return users[:limit]


MEDALS = ["🥇", "🥈", "🥉"]


def leaderboard_lines(data, limit=10):
    """Рейтинг по собранным урожаям, при равенстве — по пыли."""
    users = sorted_top(data, "harvested", limit)
    users2 = sorted_top(data, "dust", limit)
    seen, merged = set(), []
    for u in users + users2:
        key = u.get("name", "") + str(u.get("last_seen", 0))
        if id(u) not in seen:
            merged.append(u)
            seen.add(id(u))
    lines = []
    for i, u in enumerate(merged[:limit]):
        medal = MEDALS[i] if i < 3 else str(i + 1) + "."
        lines.append(
            "{} {} — 🌾 {} урожаев, ⭐ {}".format(
                medal, escape(str(u.get("name", "Космонавт"))), u.get("harvested", 0), u.get("dust", 0)
            )
        )
    return lines


def process_event(ev):
    with DATA_LOCK:
        data = load_data()
        u = ev.get("user") or {}
        uid = str(u.get("id") or "").strip()
        if not uid:
            return {"ok": False, "error": "no user id"}
        user = get_user(data, uid, str(u.get("name") or "Космонавт")[:32])
        t = str(ev.get("type") or "")
        try:
            amount = max(0, int(ev.get("amount", 0)))
        except Exception:
            amount = 0
        if t == "plant":
            user["planted"] = user.get("planted", 0) + 1
            data["totals"]["planted"] += 1
        elif t == "water":
            user["watered"] = user.get("watered", 0) + 1
            data["totals"]["watered"] += 1
        elif t == "harvest":
            user["harvested"] = user.get("harvested", 0) + 1
            data["totals"]["harvested"] += 1
        if t == "harvest" and amount:
            user["dust"] = user.get("dust", 0) + amount
            data["totals"]["dust"] += amount
        user["last_seen"] = int(time.time())
        save_data(data)
    return {"ok": True}


if not BOT_TOKEN:
    raise SystemExit("BOT_TOKEN не задан! Добавьте переменную BOT_TOKEN в Railway → Variables.")

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")


@bot.message_handler(commands=["start"])
def cmd_start(m):
    rkb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    rkb.add("📊 Моя статистика", "🏆 Лидеры")
    bot.send_message(
        m.chat.id,
        "🌌 <b>Добро пожаловать в Космо-Огород!</b>\n\n"
        "Вы — садовник на далёкой планете. Выращивайте космические растения, "
        "собирайте звёздную пыль, покупайте улучшения и открывайте новые миры.\n\n"
        "Нажмите кнопку «🌱 Играть» — и в добрый путь!",
        reply_markup=rkb,
    )
    if WEBAPP_URL:
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("🌱 Играть", web_app=types.WebAppInfo(url=WEBAPP_URL)))
        bot.send_message(m.chat.id, "🌱 Кнопка игры — здесь:", reply_markup=kb)
    else:
        bot.send_message(
            m.chat.id,
            "⚠️ Кнопка игры пока не настроена: добавьте домен Railway в переменную WEBAPP_URL "
            "или убедитесь, что деплой Railway прошёл успешно.",
        )


def stats_text(data):
    t = data["totals"]
    top = leaderboard_lines(data, 3)
    lines = ["📊 <b>Статистика огорода</b>", ""]
    lines.append("Космонавтов-садовников на борту: <b>{}</b>".format(len(data["users"])))
    lines.append("Засажено грядок: <b>{}</b> 🌱".format(t["planted"]))
    lines.append("Поливов сделано: <b>{}</b> 💧".format(t["watered"]))
    lines.append("Урожаев собрано: <b>{}</b> 🌾".format(t["harvested"]))
    lines.append("Звёздной пыли заработано: <b>{}</b> ⭐".format(t["dust"]))
    lines.append("")
    if top:
        lines.append("🏆 <b>Лидеры сейчас:</b>")
        lines.extend(top)
    lines.append("")
    lines.append("Каждый новый игрок приближает открытие новых планет 🚀")
    return "\n".join(lines)


def top_text(data):
    lines = leaderboard_lines(data, 10)
    return "\n".join(["🏆 <b>Лидеры Космо-Огорода</b>", ""] + lines + ["", "Урожай ещё не собран? Всё впереди! 🌱"])


@bot.message_handler(commands=["stats"])
def cmd_stats(m):
    with DATA_LOCK:
        data = load_data()
    bot.send_message(m.chat.id, stats_text(data))


@bot.message_handler(commands=["top"])
def cmd_top(m):
    with DATA_LOCK:
        data = load_data()
    bot.send_message(m.chat.id, top_text(data))


@bot.message_handler(func=lambda m: m.text == "📊 Моя статистика")
def btn_stats(m):
    cmd_stats(m)


@bot.message_handler(func=lambda m: m.text == "🏆 Лидеры")
def btn_top(m):
    cmd_top(m)


PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>CosmoGar</title></head><body style="background:#0b0e1a;color:#e8ecff;
font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh">
<div style="text-align:center"><h1>🌌 Космо-Огород</h1>
<p>Сервер бота работает. Откройте игру через кнопку «🌱 Играть» в Telegram.</p></div>
</body></html>"""


class ApiHandler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except Exception:
            pass

    def _cors(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_OPTIONS(self):
        self._cors()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/leaderboard":
            with DATA_LOCK:
                data = load_data()
            top = []
            for u in sorted_top(data, "harvested", 10):
                top.append({"id": None, "name": u.get("name", "Космонавт"),
                            "harvested": u.get("harvested", 0), "dust": u.get("dust", 0)})
            self._send(200, {"ok": True, "top": top})
        elif path == "/api/stats":
            with DATA_LOCK:
                data = load_data()
            self._send(200, {"ok": True, "totals": data["totals"], "players": len(data["users"])})
        else:
            self._send(200, PAGE.encode("utf-8"), ctype="text/html; charset=utf-8")

    def do_POST(self):
        path = self.path.split("?")[0]
        if path != "/api/event":
            self._send(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
            body = self.rfile.read(length) if length else b"{}"
            ev = json.loads(body.decode("utf-8"))
        except Exception:
            self._send(400, {"ok": False, "error": "bad json"})
            return
        self._send(200, process_event(ev))

    def log_message(self, fmt, *args):
        pass


def run_http():
    try:
        server = ThreadingHTTPServer(("0.0.0.0", PORT), ApiHandler)
    except OSError:
        log.info("Порт %s занят — HTTP-сервер не запущен (бот продолжит работу)", PORT)
        return
    log.info("CosmoGar HTTP-сервер слушает порт %s", PORT)
    server.serve_forever()


if __name__ == "__main__":
    log.info("CosmoGar bot запущен!")
    threading.Thread(target=run_http, daemon=True).start()
    bot.infinity_polling(skip_pending=True, timeout=30)

# ---------- запуск ----------

async def main():
    load_stats()
    print("CosmoGar bot запущен!")
    await asyncio.gather(run_web_server(), reminder_loop(), dp.start_polling(bot))


if __name__ == "__main__":
    asyncio.run(main())
