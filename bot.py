import asyncio
import logging
import os
from collections import defaultdict

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton,
)
from aiogram.client.default import DefaultBotProperties

# ===================== КОНФИГ =====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# Провайдер: "openai" (OpenAI / OpenRouter / Groq / DeepSeek — всё OpenAI-совместимое)
#            или "gemini" (Google Gemini)
PROVIDER = os.getenv("AI_PROVIDER", "openai").lower()
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")

# Для OpenAI-совместимого провайдера
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

# Для Gemini
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

SYSTEM_PROMPT = os.getenv(
    "SYSTEM_PROMPT",
    "Ты дружелюбный и полезный ассистент. Отвечай кратко и по делу на языке пользователя.",
)

HISTORY_LIMIT = 20          # сколько последних сообщений хранить (10 пар user/assistant)
MAX_TOKENS = 1024
TEMPERATURE = 0.7
# ==================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logging.getLogger("aiohttp").setLevel(logging.WARNING)
log = logging.getLogger("ai-bot")

# память диалога: user_id -> список {"role": ..., "content": ...}
history: dict[int, list[dict]] = defaultdict(list)

dp = Dispatcher()

# ---------- Клавиатуры ----------
def main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🆕 Новый диалог", callback_data="reset")],
        [InlineKeyboardButton(text="ℹ️ Помощь", callback_data="help")],
    ])

# ---------- Запросы к AI ----------
async def ask_openai(messages: list[dict]) -> str:
    url = OPENAI_BASE_URL.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": AI_MODEL,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + messages,
        "temperature": TEMPERATURE,
        "max_tokens": MAX_TOKENS,
    }
    timeout = aiohttp.ClientTimeout(total=90)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(url, headers=headers, json=payload) as resp:
            data = await resp.json(content_type=None)
            if resp.status != 200:
                err = data.get("error", {})
                msg = err.get("message") if isinstance(err, dict) else str(err)
                raise RuntimeError(f"API {resp.status}: {msg or data}")
            return data["choices"][0]["message"]["content"].strip()

async def ask_gemini(messages: list[dict]) -> str:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{AI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    )
    contents = [
        {
            "role": "user" if m["role"] == "user" else "model",
            "parts": [{"text": m["content"]}],
        }
        for m in messages
    ]
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {
            "temperature": TEMPERATURE,
            "maxOutputTokens": MAX_TOKENS,
        },
    }
    timeout = aiohttp.ClientTimeout(total=90)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(url, json=payload) as resp:
            data = await resp.json(content_type=None)
            if resp.status != 200:
                err = data.get("error", {})
                msg = err.get("message") if isinstance(err, dict) else str(err)
                raise RuntimeError(f"API {resp.status}: {msg or data}")
            try:
                return "".join(
                    part.get("text", "")
                    for part in data["candidates"][0]["content"]["parts"]
                ).strip()
            except (KeyError, IndexError):
                raise RuntimeError(f"Пустой ответ Gemini: {data}")

async def ask_ai(messages: list[dict]) -> str:
    if PROVIDER == "gemini":
        return await ask_gemini(messages)
    return await ask_openai(messages)

# ---------- Хендлеры ----------
@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    name = message.from_user.first_name if message.from_user else ""
    await message.answer(
        f"Привет, {name}! 👋\n\n"
        "Я AI-ассистент. Просто напиши вопрос — отвечу.\n"
        f"Текущая модель: <code>{AI_MODEL}</code>",
        reply_markup=main_kb(),
    )

@dp.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "Доступные команды:\n"
        "/start — начать\n"
        "/help — эта справка\n"
        "/reset — очистить историю диалога\n"
        "/model — показать текущую модель\n\n"
        "Пиши любой вопрос обычным сообщением — я запомню контекст последних реплик.",
        reply_markup=main_kb(),
    )

@dp.message(Command("reset"))
async def cmd_reset(message: Message) -> None:
    history.pop(message.from_user.id, None)
    await message.answer("🧹 История диалога очищена. Начинаем с чистого листа!")

@dp.message(Command("model"))
async def cmd_model(message: Message) -> None:
    await message.answer(
        f"Провайдер: <b>{PROVIDER}</b>\nМодель: <code>{AI_MODEL}</code>"
    )

@dp.callback_query(F.data == "reset")
async def cb_reset(callback: CallbackQuery) -> None:
    history.pop(callback.from_user.id, None)
    await callback.message.answer("🧹 История диалога очищена.")
    await callback.answer()

@dp.callback_query(F.data == "help")
async def cb_help(callback: CallbackQuery) -> None:
    await cmd_help(callback.message)
    await callback.answer()

@dp.message(F.text & ~F.text.startswith("/"))
async def on_text(message: Message) -> None:
    uid = message.from_user.id
    user_text = message.text.strip()
    conv = history[uid]
    conv.append({"role": "user", "content": user_text})
    # обрезаем историю до лимита
    if len(conv) > HISTORY_LIMIT:
        del conv[: len(conv) - HISTORY_LIMIT]

    try:
        await message.bot.send_chat_action(message.chat.id, "typing")
        reply = await ask_ai(conv)
        conv.append({"role": "assistant", "content": reply})
        # Telegram режет сообщения длиннее 4096 символов
        for i in range(0, len(reply), 4000):
            await message.answer(reply[i:i + 4000])
    except Exception as e:
        log.exception("Ошибка при запросе к AI")
        # откатим последнюю реплику пользователя, чтобы не копить сбойные
        if conv and conv[-1]["role"] == "user":
            conv.pop()
        await message.answer(
            "⚠️ Не удалось получить ответ от AI. Попробуй ещё раз чуть позже.\n"
            f"<i>Детали: {str(e)[:200]}</i>"
        )

@dp.message()
async def on_other(message: Message) -> None:
    await message.answer("Я понимаю только текст. Напиши вопрос текстом 🙂")

# ---------- Запуск ----------
async def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("❌ Переменная окружения BOT_TOKEN не задана")
    if PROVIDER == "gemini":
        if not GEMINI_API_KEY:
            raise SystemExit("❌ Не задан GEMINI_API_KEY")
    else:
        if not OPENAI_API_KEY:
            raise SystemExit("❌ Не задан OPENAI_API_KEY")

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    log.info("Бот запущен. Провайдер=%s, модель=%s", PROVIDER, AI_MODEL)
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
