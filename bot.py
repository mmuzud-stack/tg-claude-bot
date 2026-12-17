import os
import requests
import telebot

bot = telebot.TeleBot(os.getenv("TG_TOKEN"))
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

API_URL = "https://" + ".".join(["models", "github", "ai"]) + "/inference/chat/completions"

SYSTEM_PROMPT = "Ты — умный ИИ-ассистент в стиле Claude. Отвечай четко, глубоко и по делу. Код пиши полностью."
history = {}

@bot.message_handler(commands=['start', 'clear'])
def start(message):
    history[message.chat.id] = [{"role": "system", "content": SYSTEM_PROMPT}]
    bot.reply_to(message, "Привет! Я на связи. Задавай любой вопрос.")

@bot.message_handler(func=lambda m: True)
def chat(message):
    cid = message.chat.id
    if cid not in history:
        history[cid] = [{"role": "system", "content": SYSTEM_PROMPT}]
    history[cid].append({"role": "user", "content": message.text})
    bot.send_chat_action(cid, 'typing')

    try:
        res = requests.post(
            API_URL,
            headers={
                "Authorization": f"Bearer {GITHUB_TOKEN}",
                "Content-Type": "application/json"
            },
            json={
                "model": "openai/gpt-4o-mini",
                "messages": history[cid][-10:]
            },
            timeout=30
        )
        data = res.json()
        if res.status_code != 200:
            err_msg = data.get("error", {}).get("message", res.text)
            bot.reply_to(message, f"Ошибка API ({res.status_code}): {err_msg}")
            return

        reply = data["choices"][0]["message"]["content"]
        history[cid].append({"role": "assistant", "content": reply})
        for i in range(0, len(reply), 4096):
            bot.send_message(cid, reply[i:i+4096])
    except Exception as e:
        bot.reply_to(message, f"Ошибка: {e}")

bot.infinity_polling()
