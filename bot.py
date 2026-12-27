# -*- coding: utf-8 -*-
"""
CosmoGar — бот-компаньон для игры «Космо-Огород»
Возможности:
  - приветствие с кнопкой открытия игры
  - статистика (/stats): сколько игроков, когда заходили
  - ежедневное напоминание в 19:00 по Москве: «Урожай созрел!»
Токен берётся из переменной окружения BOT_TOKEN (Railway) или строки ниже.
"""

import os
import time
import sqlite3
import threading
import datetime

import telebot
from telebot import types

# ---------- НАСТРОЙКИ ----------
BOT_TOKEN = os.environ.get("BOT_TOKEN", "ВСТАВЬТЕ_ТОКЕН_СЮДА")
GAME_URL = "https://aleksejseglov057-gif.github.io/CosmoGar/"
REMINDER_HOUR = 19  # час напоминания по Москве

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

# ---------- БАЗА ИГРОКОВ (файл players.db) ----------
db_lock = threading.Lock()
db = sqlite3.connect("players.db", check_same_thread=False)
cur = db.cursor()
cur.execute(
    "CREATE TABLE IF NOT EXISTS players ("
    " user_id INTEGER PRIMARY KEY,"
    " username TEXT,"
    " first_seen TEXT,"
    " reminded_day TEXT)"
)
db.commit()


def remember(user):
    with db_lock:
        cur.execute(
            "INSERT OR IGNORE INTO players (user_id, username, first_seen, reminded_day) "
            "VALUES (?, ?, ?, ?)",
            (user.id, user.username or "", datetime.datetime.utcnow().isoformat(), None),
        )
        db.commit()


def players_count():
    with db_lock:
        cur.execute("SELECT COUNT(*) FROM players")
        return cur.fetchone()[0]


# ---------- КОМАНДЫ ----------
@bot.message_handler(commands=["start"])
def cmd_start(message):
    remember(message.from_user)
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton(
        "🌱 Играть",
        web_app=types.WebAppInfo(url=GAME_URL),
    ))
    kb.add(types.KeyboardButton("📊 Моя статистика"))
    bot.send_message(
        message.chat.id,
        "🌌 <b>Добро пожаловать в Космо-Огород!</b>\n\n"
        "Вы — садовник на далёкой планете. Выращивайте космические растения,\n"
        "собирайте звёздную пыль, покупайте улучшения и открывайте новые миры.\n\n"
        "Нажмите кнопку «🌱 Играть» — и в добрый путь!",
        reply_markup=kb,
    )


@bot.message_handler(func=lambda m: m.text == "📊 Моя статистика")
@bot.message_handler(commands=["stats"])
def cmd_stats(message):
    n = players_count()
    bot.send_message(
        message.chat.id,
        f"📊 <b>Статистика огорода</b>\n\n"
        f"Космонавтов-садовников на борту: <b>{n}</b>\n\n"
        "Каждый новый игрок приближает открытие новых планет 🚀",
    )


@bot.message_handler(commands=["help"])
def cmd_help(message):
    bot.send_message(
        message.chat.id,
        "🌱 Играть — открыть игру\n📊 Моя статистика — сколько нас\n"
        "Каждый день в 19:00 по Москве вам напомнят про урожай.\n\n"
        "Приятного огородничества! 🚀",
    )


@bot.message_handler(content_types=["web_app_data"])
def webapp_data(message):
    # Игра может прислать сюда счёт игрока (задел на будущее)
    bot.send_message(message.chat.id, f"🌌 Записал в журнал огорода: {message.web_app_data.data}")


# ---------- ЕЖЕДНЕВНОЕ НАПОМИНАНИЕ ----------
MSK = datetime.timezone(datetime.timedelta(hours=3), "MSK")

def reminder_loop():
    while True:
        try:
            now = datetime.datetime.now(MSK)
            if now.hour == REMINDER_HOUR and now.minute == 0:
                today = now.date().isoformat()
                with db_lock:
                    cur.execute("SELECT user_id FROM players WHERE reminded_day IS NOT ?", (today,))
                    # напомним тем, кому сегодня ещё не напоминали
                    cur.execute(
                        "SELECT user_id FROM players WHERE reminded_day IS NULL OR reminded_day != ?",
                        (today,),
                    )
                    rows = cur.fetchall()
                for (user_id,) in rows:
                    try:
                        bot.send_message(
                            user_id,
                            "🌱 <b>Урожай созрел!</b>\n\n"
                            "Ваши космические растения скучали. Заходите собрать звёздную пыль 🌌",
                        )
                        with db_lock:
                            cur.execute(
                                "UPDATE players SET reminded_day = ? WHERE user_id = ?", (today, user_id)
                            )
                            db.commit()
                    except Exception:
                        pass  # игрок мог заблокировать бота — пропускаем
            time.sleep(60)
        except Exception:
            time.sleep(60)


threading.Thread(target=reminder_loop, daemon=True).start()

# ---------- ЗАПУСК ----------
if __name__ == "__main__":
    print("CosmoGar bot запущен!")
    bot.infinity_polling(skip_pending=True)
