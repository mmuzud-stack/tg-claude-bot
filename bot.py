import os
import telebot
from openai import OpenAI

bot = telebot.TeleBot(os.getenv("9051150096:AAG8N5NyzW1-q49S8h7B-4AYPWUl8vdMVc4"))

API_URL = "/".join(["https:/", "models.github.ai", "inference"])

client = OpenAI(
    base_url=API_URL,
    api_key=os.getenv("GITHUB_TOKEN"),
)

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
        res = client.chat.completions.create(
            model="openai/gpt-4o-mini",
            messages=history[cid][-10:]
        )
        reply = res.choices[0].message.content
        history[cid].append({"role": "assistant", "content": reply})
        for i in range(0, len(reply), 4096):
            bot.send_message(cid, reply[i:i+4096])
    except Exception as e:
        bot.reply_to(message, f"Ошибка: {e}")

bot.infinity_polling()
