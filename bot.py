import os
import threading
import requests
import telebot
from flask import Flask
from google import genai

# Берем ключи из безопасных настроек облака
TG_TOKEN = os.environ.get("TG_TOKEN")
ODDS_KEY = os.environ.get("ODDS_KEY")
GEMINI_KEY = os.environ.get("GEMINI_KEY")

bot = telebot.TeleBot(TG_TOKEN)
client = genai.Client(api_key=GEMINI_KEY)

# Мини-сервер, чтобы бесплатное облако не отключало бота
app = Flask(__name__)

@app.route('/')
def home():
    return "Бот работает!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

# Команда /start
@bot.message_handler(commands=['start'])
def send_welcome(message):
    text = (
        "Привет! Я твой ИИ-аналитик коэффициентов.\n\n"
        "Отправь команду /football чтобы получить свежий разбор ближайших футбольных матчей (АПЛ), "
        "или /nba для баскетбола НБА."
    )
    bot.reply_to(message, text)

# Разбор матчей
@bot.message_handler(commands=['football', 'nba'])
def analyze_sport(message):
    sport = "soccer_epl" if "football" in message.text else "basketball_nba"
    sport_name = "АПЛ (Футбол)" if sport == "soccer_epl" else "НБА (Баскетбол)"
    
    bot.send_message(message.chat.id, f"⏳ Загружаю свежие коэффициенты для {sport_name} и подключаю нейросеть...")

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
            bot.send_message(message.chat.id, "Сейчас нет доступных матчей по этому виду спорта или закончились лимиты запросов.")
            return

        # Берем первые 3 ближайших матча, чтобы экономить запросы и текст
        games_summary = ""
        for game in res[:3]:
            home = game.get("home_team")
            away = game.get("away_team")
            bookmakers = game.get("bookmakers", [])
            if bookmakers:
                outcomes = bookmakers[0]["markets"][0]["outcomes"]
                odds_str = ", ".join([f"{o['name']}: {o['price']}" for o in outcomes])
                games_summary += f"- {home} против {away} | Коэффициенты: {odds_str}\n"

        prompt = (
            f"Ты спортивный аналитик. Вот реальные коэффициенты букмекеров на ближайшие матчи ({sport_name}):\n"
            f"{games_summary}\n"
            "Сделай краткий, понятный и объективный разбор вероятностей по этим коэффициентам на русском языке. "
            "Не давай финансовых гарантий, просто оцени расклад сил по линиям букмекеров."
        )

        ai_response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        bot.send_message(message.chat.id, ai_response.text)

    except Exception as e:
        bot.send_message(message.chat.id, f"Произошла ошибка при получении данных: {e}")

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    bot.infinity_polling()
