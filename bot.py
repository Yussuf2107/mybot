import os
import threading
import requests
import telebot
from flask import Flask
from google import genai

TG_TOKEN = os.environ.get("TG_TOKEN")
ODDS_KEY = os.environ.get("ODDS_KEY")
GEMINI_KEY = os.environ.get("GEMINI_KEY")

bot = telebot.TeleBot(TG_TOKEN)
client = genai.Client(api_key=GEMINI_KEY)

app = Flask(__name__)

# Временное хранилище списка матчей для каждого пользователя
user_games_cache = {}

@app.route('/')
def home():
    return "Бот работает!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

@bot.message_handler(commands=['start'])
def send_welcome(message):
    text = (
        "Привет! Я твой ИИ-аналитик глубокой росписи ставок.\n\n"
        "1. Выбери вид спорта:\n"
        "⚽ /football — Футбол (АПЛ)\n"
        "🏒 /nhl — Хоккей (НХЛ)\n"
        "🏀 /nba — Баскетбол (НБА)\n\n"
        "2. Затем нажми на нужный матч (/game1, /game2...), и я просканирую всю линейку ставок "
        "(тоталы, индивидуальные тоталы, форы, двойные шансы) и выберу Топ-3 вероятных исхода с кэфом 1.25–1.50."
    )
    bot.reply_to(message, text)

@bot.message_handler(commands=['football', 'nba', 'nhl'])
def list_games(message):
    if "football" in message.text:
        sport = "soccer_epl"
        sport_name = "АПЛ (Футбол)"
    elif "nhl" in message.text:
        sport = "icehockey_nhl"
        sport_name = "НХЛ (Хоккей)"
    else:
        sport = "basketball_nba"
        sport_name = "НБА (Баскетбол)"
    
    bot.send_message(message.chat.id, f"⏳ Ищу ближайшие матчи ({sport_name})...")
    
    url = "https://api." + "the-odds-api.com" + "/v4/sports/" + sport + "/odds/"
    params = {
        "apiKey": ODDS_KEY,
        "regions": "eu",
        "markets": "h2h",
        "oddsFormat": "decimal"
    }
    
    try:
        res = requests.get(url, params=params, timeout=10).json()
        if not isinstance(res, list) or len(res) == 0:
            bot.send_message(message.chat.id, "Сейчас нет доступных матчей или закончились лимиты API.")
            return

        games = res[:5]
        user_games_cache[message.chat.id] = {"sport": sport, "games": games}

        msg = f"📋 **Ближайшие матчи ({sport_name}):**\n\n"
        for idx, g in enumerate(games, start=1):
            msg += f"👉 /game{idx} — **{g['home_team']}** vs **{g['away_team']}**\n"
        
        msg += "\nНажми на команду нужного матча (например, /game1), чтобы я разобрал всю линейку ставок!"
        bot.send_message(message.chat.id, msg, parse_mode="Markdown")

    except Exception as e:
        bot.send_message(message.chat.id, f"Ошибка при загрузке списка матчей: {e}")

@bot.message_handler(regexp=r"^/game[1-5]$")
def deep_analyze_game(message):
    chat_id = message.chat.id
    if chat_id not in user_games_cache:
        bot.send_message(chat_id, "Сначала загрузи список матчей командой /football, /nhl или /nba.")
        return

    idx = int(message.text.replace("/game", "")) - 1
    cache = user_games_cache[chat_id]
    
    if idx >= len(cache["games"]):
        bot.send_message(chat_id, "Матча под таким номером нет в списке.")
        return

    game = cache["games"][idx]
    sport = cache["sport"]
    event_id = game["id"]
    match_title = f"{game['home_team']} — {game['away_team']}"

    bot.send_message(chat_id, f"🔍 Сканирую глубокую роспись (тоталы, форы, ИТБ, 1X/X2) для матча **{match_title}**...", parse_mode="Markdown")

    url = "https://api." + "the-odds-api.com" + f"/v4/sports/{sport}/events/{event_id}/odds"
    params = {
        "apiKey": ODDS_KEY,
        "regions": "eu",
        "markets": "h2h,spreads,totals,double_chance,team_totals",
        "oddsFormat": "decimal"
    }

    try:
        data = requests.get(url, params=params, timeout=12).json()
        bookmakers = data.get("bookmakers", [])
        if not bookmakers:
            bot.send_message(chat_id, "Букмекеры еще не выкатили глубокую роспись на этот матч.")
            return

        markets_text = ""
        for bm in bookmakers[:2]:
            markets_text += f"\nБукмекер {bm['title']}:\n"
            for m in bm.get("markets", []):
                outcomes_list = []
                for o in m.get("outcomes", []):
                    point = f" ({o['point']})" if "point" in o else ""
                    desc = f" [{o['description']}]" if "description" in o else ""
                    outcomes_list.append(f"{o['name']}{desc}{point}: {o['price']}")
                markets_text += f"- {m['key']}: " + "; ".join(outcomes_list) + "\n"

        prompt = (
            f"Ты профессиональный спортивный аналитик. Матч: {match_title}.\n"
            f"Вот полная роспись коэффициентов букмекеров (исходы h2h, форы spreads, тоталы totals, двойной шанс double_chance, индивидуальные тоталы team_totals):\n"
            f"{markets_text}\n\n"
            "Задача:\n"
            "1. Проанализируй всю линейку ставок и выбери **Топ-3 самых вероятных (надежных) исхода** с коэффициентами в диапазоне **от 1.25 до 1.50** (если в линии есть хорошие варианты чуть ниже или выше этого диапазона, например 1.22–1.55, тоже можешь включить их).\n"
            "2. Для каждого из 3 вариантов укажи: точное название ставки на русском (например: 'Индивидуальный тотал больше 2.5', 'Победа в матче с учетом ОТ' или 'Фора +1.5'), точный коэффициент и короткое логичное обоснование по цифрам рынка.\n"
            "3. Пиши четко, структурированно и без воды. В конце добавь короткое напоминание, что ставки несут риск."
        )

        ai_response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        bot.send_message(chat_id, ai_response.text)

    except Exception as e:
        bot.send_message(chat_id, f"Ошибка при глубоком анализе: {e}")

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    bot.infinity_polling()
