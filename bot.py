import asyncio
import json
import logging
import os
import re
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.enums import ChatMemberStatus, ParseMode

# --- НАСТРОЙКИ ---
# Токен берется из переменных окружения Koyeb (или вставь сюда строкой, если репозиторий приватный)
API_TOKEN = os.getenv("BOT_TOKEN", "ВАШ_ТОКЕН_БОТА")
DATA_FILE = "bot_data.json"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=API_TOKEN)
dp = Dispatcher()

RULES_TEXT = (
    "📜 <b>ПРАВИЛА СЪЁМОК И ЧАТА</b>\n"
    "━━━━━━━━━━━━━━━━━━\n"
    "• <b>Не было на съёмках 3–5 раз</b> — пред\n"
    "• <b>Мешаете / орёте не по сценарию</b> — пред\n"
    "• <b>Конфликты в ЛС или чате</b> — пред\n"
    "• <b>4 предупреждения</b> — кик из группы\n"
    "━━━━━━━━━━━━━━━━━━"
)


# --- РАБОТА С БАЗОЙ ДАННЫХ (JSON) ---
def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            loaded = json.load(f)
            if "warns" not in loaded:
                loaded["warns"] = {}
            if "users" not in loaded:
                loaded["users"] = {}
            if "schedule" not in loaded:
                loaded["schedule"] = "Расписание пока не задано."
            return loaded
    return {"schedule": "Расписание пока не задано.", "users": {}, "warns": {}}


def save_data(d):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=4)


data = load_data()


def save_user(chat_id: int, user: types.User):
    if not user or user.is_bot:
        return
    cid = str(chat_id)
    uid = str(user.id)
    if cid not in data["users"]:
        data["users"][cid] = {}
    data["users"][cid][uid] = f"@{user.username}" if user.username else user.first_name
    save_data(data)


async def is_admin(chat_id: int, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception as e:
        logging.error(f"Ошибка проверки админа: {e}")
        return False


# --- 1. ОТВЕТ В ЛИЧНЫХ СООБЩЕНИЯХ (ЛС) ---
@dp.message(F.chat.type == "private")
async def private_help(message: types.Message):
    user = message.from_user
    help_text = (
        f"👋 <b>Привет, {user.first_name}!</b>\n"
        "Я бот для управления группой съёмок.\n\n"
        "👤 <b>Автор бота:</b> @xinkali8\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📌 <b>Основные команды в группе:</b>\n\n"
        "• <code>/правила</code> (или <code>правила</code>) — показать правила чата и съёмок\n"
        "• <code>/расписание</code> (или <code>расписание</code>) — узнать актуальное расписание\n"
        "• <code>/расписание [текст]</code> — обновить расписание <i>(только для админов)</i>\n"
        "• <code>/созыв [текст]</code> или <code>/all [текст]</code> — тегнуть всех участников <i>(только для админов)</i>\n"
        "• <code>/пред [причина]</code> — выдать предупреждение ответом на сообщение <i>(только для админов, 4 преда = кик)</i>\n"
        "• <code>/снятьпред</code> — снять 1 пред ответом на сообщение <i>(только для админов)</i>\n"
        "• <code>/преды</code> — проверить количество предупреждений\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "💡 <i>Чтобы бот работал в группе, добавьте его туда и выдайте права администратора.</i>"
    )
    await message.answer(help_text, parse_mode=ParseMode.HTML)


# --- 2. ВХОД НОВОГО УЧАСТНИКА В ГРУППУ ---
@dp.message(F.new_chat_members)
async def on_user_join(message: types.Message):
    schedule = data.get("schedule", "Расписание пока не задано.")
    for new_member in message.new_chat_members:
        if new_member.is_bot:
            continue
        save_user(message.chat.id, new_member)
        mention = f'<a href="tg://user?id={new_member.id}">{new_member.first_name}</a>'
        welcome_text = (
            f"👋 <b>Добро пожаловать, {mention}!</b>\n\n"
            f"{RULES_TEXT}\n\n"
            f"📅 <b>АКТУАЛЬНОЕ РАСПИСАНИЕ:</b>\n{schedule}"
        )
        await message.answer(welcome_text, parse_mode=ParseMode.HTML)


# --- 3. ОБРАБОТКА ВСЕХ СООБЩЕНИЙ И КОМАНД В ГРУППЕ ---
@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def group_handler(message: types.Message):
    chat_id = message.chat.id
    cid = str(chat_id)
    user = message.from_user
    if user:
        save_user(chat_id, user)

    if not message.text:
        return

    text = message.text.strip()
    lower_text = text.lower()

    # /правила или просто "правила"
    if lower_text in ("/правила", "правила"):
        await message.reply(RULES_TEXT, parse_mode=ParseMode.HTML)
        return

    # /расписание или просто "расписание"
    if lower_text.startswith("/расписание") or lower_text == "расписание":
        new_schedule = re.sub(r"^/?расписание(@\w+)?\s*", "", text, flags=re.IGNORECASE).strip()

        if not new_schedule:
            await message.reply(
                f"📅 <b>АКТУАЛЬНОЕ РАСПИСАНИЕ:</b>\n━━━━━━━━━━━━━━━━━━\n{data['schedule']}",
                parse_mode=ParseMode.HTML,
            )
            return

        if not await is_admin(chat_id, user.id):
            await message.reply(
                f"⛔️ Изменять расписание могут только админы.\n\n📅 <b>АКТУАЛЬНОЕ РАСПИСАНИЕ:</b>\n{data['schedule']}",
                parse_mode=ParseMode.HTML,
            )
            return

        data["schedule"] = new_schedule
        save_data(data)
        await message.reply(
            f"✅ <b>Расписание успешно обновлено!</b>\n━━━━━━━━━━━━━━━━━━\n{new_schedule}",
            parse_mode=ParseMode.HTML,
        )
        return

    # /all, /созыв или просто "созыв ..."
    if lower_text.startswith(("/all", "/созыв", "созыв")):
        if not await is_admin(chat_id, user.id):
            await message.reply("⛔️ Только администраторы могут делать общий созыв.")
            return

        users = data["users"].get(cid, {})
        if not users:
            await message.reply(
                "ℹ️ Я пока не запомнил участников чата. Как только они напишут сообщение, я смогу их тегать."
            )
            return

        extra_text = re.sub(r"^/?(all|созыв)(@\w+)?\s*", "", text, flags=re.IGNORECASE).strip()
        if not extra_text:
            extra_text = "Внимание! Общий созыв!"

        mentions = [f'<a href="tg://user?id={uid}">{name}</a>' for uid, name in users.items()]
        chunk_size = 5
        for i in range(0, len(mentions), chunk_size):
            chunk = ", ".join(mentions[i:i + chunk_size])
            await message.answer(
                f"📢 <b>{extra_text}</b>\n━━━━━━━━━━━━━━━━━━\n{chunk}",
                parse_mode=ParseMode.HTML,
            )
            await asyncio.sleep(0.5)
        return

    # /пред [причина] (ответом на сообщение)
    if lower_text.startswith("/пред") or lower_text.startswith("пред "):
        if not await is_admin(chat_id, user.id):
            await message.reply("⛔️ Только администраторы могут выдавать предупреждения.")
            return

        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply(
                "ℹ️ Чтобы выдать предупреждение, ответьте (Reply) на сообщение нарушителя командой <code>/пред [причина]</code>.",
                parse_mode=ParseMode.HTML,
            )
            return

        target = message.reply_to_message.from_user
        if target.is_bot:
            return

        tid = str(target.id)
        if cid not in data["warns"]:
            data["warns"][cid] = {}
        data["warns"][cid][tid] = data["warns"][cid].get(tid, 0) + 1
        count = data["warns"][cid][tid]

        reason = re.sub(r"^/?пред(@\w+)?\s*", "", text, flags=re.IGNORECASE).strip() or "Нарушение правил"
        target_mention = f'<a href="tg://user?id={target.id}">{target.first_name}</a>'

        if count >= 4:
            data["warns"][cid][tid] = 0
            save_data(data)
            await message.answer(
                f"🚨 <b>ЛИМИТ ПРЕДУПРЕЖДЕНИЙ (4/4)!</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"Участник {target_mention} получил 4-е предупреждение!\n"
                f"Причина: <i>{reason}</i>\n\n"
                f"❌ <b>По правилам группы — КИК!</b> (Администраторы, исключите участника).",
                parse_mode=ParseMode.HTML,
            )
        else:
            save_data(data)
            await message.answer(
                f"⚠️ <b>ВЫДАНО ПРЕДУПРЕЖДЕНИЕ ({count}/4)</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"Участник: {target_mention}\n"
                f"Причина: <i>{reason}</i>\n"
                f"Осталось до кика: <b>{4 - count}</b>",
                parse_mode=ParseMode.HTML,
            )
        return

    # /снятьпред (ответом на сообщение)
    if lower_text.startswith("/снятьпред"):
        if not await is_admin(chat_id, user.id):
            await message.reply("⛔️ Только администраторы могут снимать предупреждения.")
            return

        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply(
                "ℹ️ Ответьте (Reply) на сообщение участника командой <code>/снятьпред</code>.",
                parse_mode=ParseMode.HTML,
            )
            return

        target = message.reply_to_message.from_user
        tid = str(target.id)
        current = data["warns"].get(cid, {}).get(tid, 0)
        target_mention = f'<a href="tg://user?id={target.id}">{target.first_name}</a>'

        if current <= 0:
            await message.reply(
                f"ℹ️ У участника {target_mention} и так нет предупреждений (0/4).",
                parse_mode=ParseMode.HTML,
            )
            return

        data["warns"][cid][tid] = current - 1
        save_data(data)
        await message.answer(
            f"✅ С участника {target_mention} снято одно предупреждение. Теперь: <b>{current - 1}/4</b>.",
            parse_mode=ParseMode.HTML,
        )
        return

    # /преды или просто "преды"
    if lower_text in ("/преды", "преды"):
        target = (
            message.reply_to_message.from_user
            if message.reply_to_message and message.reply_to_message.from_user
            else user
        )
        current = data["warns"].get(cid, {}).get(str(target.id), 0)
        target_mention = f'<a href="tg://user?id={target.id}">{target.first_name}</a>'
        await message.reply(
            f"📊 Предупреждения участника {target_mention}: <b>{current}/4</b>",
            parse_mode=ParseMode.HTML,
        )


# --- МИНИ-СЕРВЕР ДЛЯ KOYEB (Health Check) ---
async def health_check(request):
    return web.Response(text="Bot is running!")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", 8000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Веб-сервер для Koyeb запущен на порту {port}")


# --- ЗАПУСК БОТА ---
async def main():
    await start_web_server()
    print("Бот запущен...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())