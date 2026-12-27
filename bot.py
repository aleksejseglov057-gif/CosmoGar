# -*- coding: utf-8 -*-
"""
CosmoGar — бот-компаньон для игры «Космо-Огород».
Теперь бот ещё и мини-сервер: игра отправляет сюда события
(посадка, полив, урожай), а /stats показывает настоящую статистику.
"""

import os
import json
import asyncio
import aiohttp
from aiohttp import web
from datetime import timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
GAME_URL = "https://aleksejseglov057-gif.github.io/CosmoGar/"  # адрес игры на GitHub Pages

STATS_FILE = "stats.json"
STATS = {"users": {}, "totals": {"plant": 0, "water": 0, "harvest": 0}}
FIELD = {"plant": "planted", "water": "watered", "harvest": "harvested"}

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


# ---------- хранилище статистики ----------

def load_stats():
    global STATS
    try:
        with open(STATS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "users" in data:
            STATS = data
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    STATS.setdefault("users", {})
    STATS.setdefault("totals", {"plant": 0, "water": 0, "harvest": 0})


def save_stats():
    tmp = STATS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(STATS, f, ensure_ascii=False)
    os.replace(tmp, STATS_FILE)


def record_event(uid: str, name: str, etype: str):
    user = STATS["users"].get(uid)
    if user is None:
        user = {"name": name, "planted": 0, "watered": 0, "harvested": 0}
        STATS["users"][uid] = user
    else:
        user["name"] = name
    user[FIELD[etype]] += 1
    STATS["totals"][etype] += 1
    save_stats()


def stats_text() -> str:
    t = STATS["totals"]
    lines = [
        "🌌 Статистика Космо-Огорода",
        f"👩‍🚀 Космонавтов: {len(STATS['users'])}",
        f"🌱 Посажено: {t['plant']}",
        f"💧 Поливов: {t['water']}",
        f"🧺 Урожаев: {t['harvest']}",
    ]
    top = sorted(STATS["users"].items(), key=lambda kv: kv[1]["harvested"], reverse=True)
    if top:
        lines.append("🏆 Лидеры по урожаю:")
        for i, (_, u) in enumerate(top[:5], 1):
            lines.append(f"{i}. {u['name']} — {u['harvested']} 🧺")
    return "\n".join(lines)


# ---------- HTTP-сервер ----------

@web.middleware
async def cors_middleware(request, handler):
    if request.method == "OPTIONS":
        resp = web.Response(status=204)
    else:
        resp = await handler(request)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


async def handle_root(request):
    return web.json_response({"ok": True, "service": "CosmoGar stats", "players": len(STATS["users"])})


async def handle_event(request):
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)
    etype = data.get("type")
    if etype not in FIELD:
        return web.json_response({"ok": False, "error": "unknown type"}, status=400)
    uid = str(data.get("user_id") or "guest")
    name = str(data.get("name") or "Космонавт")[:64]
    record_event(uid, name, etype)
    return web.json_response({"ok": True})


async def run_web_server():
    app = web.Application(middlewares=[cors_middleware])
    app.router.add_get("/", handle_root)
    app.router.add_post("/api/event", handle_event)
    app.router.add_options("/{tail:.*}", lambda r: web.Response(status=204))
    port = int(os.environ.get("PORT", "8080"))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"CosmoGar HTTP-сервер слушает порт {port}")


# ---------- команды бота ----------

@dp.message()
async def any_message(message):
    text = (message.text or "").lower()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌱 Играть", web_app=WebAppInfo(url=GAME_URL))]
    ])
    if text.startswith("/start"):
        await message.answer(
            "👋 Привет! Добро пожаловать в «Космо-Огород».\n\n"
            "Выращивай инопланетные культуры, поливай их и собирай урожай.\n"
            "Вся статистика учитывается — нажми 🌱 Играть и выращивай!",
            reply_markup=kb,
        )
    elif text.startswith("/stats"):
        await message.answer(stats_text())
    else:
        await message.answer(
            "Я понимаю команды: /start — играть, /stats — статистика огорода 🌱"
        )


# ---------- ежедневное напоминание в 19:00 по Москве ----------

async def reminder_loop():
    msk = ZoneInfo("Europe/Moscow")
    while True:
        now = datetime.now(msk)
        target = now.replace(hour=19, minute=0, second=0, microsecond=0)
        if now >= target:
            target += timedelta(days=1)
        await asyncio.sleep((target - now).total_seconds())
        for uid in list(STATS["users"].keys()):
            if not uid.isdigit():
                continue
            try:
                await bot.send_message(int(uid), "🚀 Урожай созрел! Загляни в Космо-Огород.")
            except Exception:
                pass


# ---------- запуск ----------

async def main():
    load_stats()
    print("CosmoGar bot запущен!")
    await asyncio.gather(run_web_server(), reminder_loop(), dp.start_polling(bot))


if __name__ == "__main__":
    asyncio.run(main())
