import os
import logging
from dotenv import load_dotenv

from openai import AsyncOpenAI
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application, CommandHandler, MessageHandler, filters, ContextTypes
)

load_dotenv()
logging.basicConfig(level=logging.INFO)

TELEGRAM_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
API_KEY = os.environ["LLM_API_KEY"]
BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

client = AsyncOpenAI(api_key=API_KEY, base_url=BASE_URL)

SYSTEM_PROMPT = "Ты — дружелюбный и краткий ИИ-ассистент в Telegram. Отвечай по-русски."
MAX_HISTORY = 20          # сколько сообщений помнить в диалоге
MAX_TG_LEN = 4000         # лимит Telegram ~4096 символов

# Память диалога: {chat_id: [{"role": ..., "content": ...}, ...]}
history: dict[int, list[dict]] = {}

def split_message(text: str, limit: int = MAX_TG_LEN) -> list[str]:
    parts, buf = [], ""
    for line in text.splitlines(keepends=True):
        if len(buf) + len(line) > limit:
            parts.append(buf)
            buf = line
        else:
            buf += line
    if buf:
        parts.append(buf)
    return parts

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    history.pop(update.effective_chat.id, None)
    await update.message.reply_text(
        "Привет! Я ИИ-бот. Напиши вопрос — отвечу.\n"
        "Сбросить диалог: /reset"
    )

async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    history.pop(update.effective_chat.id, None)
    await update.message.reply_text("Контекст диалога очищен.")

async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    user_text = update.message.text

    msgs = history.setdefault(chat_id, [])
    msgs.append({"role": "user", "content": user_text})
    msgs[:] = msgs[-MAX_HISTORY:]

    await update.message.chat.send_action(ChatAction.TYPING)

    try:
        response = await client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "system", "content": SYSTEM_PROMPT}] + msgs,
            temperature=0.7,
        )
        answer = response.choices[0].message.content or "…"
    except Exception as e:
        logging.exception("LLM error")
        answer = f"Ошибка запроса: {e}"

    msgs.append({"role": "assistant", "content": answer})

    for chunk in split_message(answer):
        await update.message.reply_text(chunk)

def main() -> None:
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    app.run_polling()

if __name__ == "__main__":
    main()
