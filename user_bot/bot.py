import asyncio
import os
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import (
    init_db, close_db, get_movie, get_movie_parts, get_subtitles, increment_views,
    get_serial, get_episodes, get_episode, get_episode_parts,
    get_episode_subtitles, increment_serial_views
)

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env'))

TOKEN = os.getenv("USER_BOT_TOKEN")
DB_CHANNEL_ID = int(os.getenv("DB_CHANNEL_ID"))

bot = Bot(token=TOKEN)
dp = Dispatcher()


@dp.message(CommandStart())
async def start_handler(message: Message):
    args = message.text.split()
    
    if len(args) < 2:
        await message.answer(
            "🎬 <b>Movie Time</b> ga xush kelibsiz!\n\nKinolarni tomosha qilish uchun asosiy kanalga o'ting.",
            parse_mode="HTML"
        )
        return

    # Serial handler
    if args[1].startswith("serial_"):
        try:
            serial_id = int(args[1].replace("serial_", ""))
        except Exception:
            await message.answer("❌ Noto'g'ri havola.")
            return

        serial = await get_serial(serial_id)
        if not serial:
            await message.answer("❌ Serial topilmadi.")
            return

        await increment_serial_views(serial_id)
        episodes = await get_episodes(serial_id)

        if not episodes:
            await message.answer("❌ Hozircha qismlar yo'q.")
            return

        await show_episodes_page(message, serial, episodes, page=0)
        return

    try:
        movie_id = int(args[1].replace("movie_", ""))
    except Exception:
        await message.answer("❌ Noto'g'ri havola.")
        return

    movie = await get_movie(movie_id)
    if not movie:
        await message.answer("❌ Kino topilmadi.")
        return

    await increment_views(movie_id)

    parts = await get_movie_parts(movie_id)
    subtitles = await get_subtitles(movie_id)

    sending_msg = await message.answer("⏳ Kino yuborilmoqda...")

    if movie["has_parts"] and parts:
        for part in parts:
            await bot.copy_message(
                chat_id=message.chat.id,
                from_chat_id=DB_CHANNEL_ID,
                message_id=part["db_channel_message_id"],
            )
    else:
        if parts:
            part = parts[0]
            await bot.copy_message(
                chat_id=message.chat.id,
                from_chat_id=DB_CHANNEL_ID,
                message_id=part["db_channel_message_id"],
            )

    if subtitles:
        for sub in subtitles:
            await bot.copy_message(
                chat_id=message.chat.id,
                from_chat_id=DB_CHANNEL_ID,
                message_id=sub["db_message_id"],
            )

    await sending_msg.delete()



EP_PAGE_SIZE = 15


async def show_episodes_page(message, serial, episodes, page=0, edit=False):
    total = len(episodes)
    total_pages = (total + EP_PAGE_SIZE - 1) // EP_PAGE_SIZE
    start = page * EP_PAGE_SIZE
    end = start + EP_PAGE_SIZE
    page_episodes = episodes[start:end]

    buttons = []
    for ep in page_episodes:
        label = ep['episode_label'] if ep['episode_label'] else f"{ep['episode_number']}-qism"
        buttons.append([InlineKeyboardButton(
            text=f"▶️ {label}",
            callback_data=f"episode_{ep['id']}"
        )])

    if total_pages > 1:
        nav_buttons = []
        if page > 0:
            nav_buttons.append(InlineKeyboardButton(text="⬅️", callback_data=f"eppage_{serial['id']}_{page-1}"))
        if page < total_pages - 1:
            nav_buttons.append(InlineKeyboardButton(text="➡️", callback_data=f"eppage_{serial['id']}_{page+1}"))
        if nav_buttons:
            buttons.append(nav_buttons)

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    text = f"📺 <b>{serial['title']}</b>\n\nQaysi qismni ko'rmoqchisiz? ({total} ta qism)"

    if edit:
        await message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    else:
        await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data.startswith("eppage_"))
async def episodes_page_handler(callback: CallbackQuery):
    parts = callback.data.split("_")
    serial_id = int(parts[1])
    page = int(parts[2])
    serial = await get_serial(serial_id)
    episodes = await get_episodes(serial_id)
    await show_episodes_page(callback.message, serial, episodes, page=page, edit=True)
    await callback.answer()


@dp.callback_query(F.data.startswith("episode_"))
async def episode_select_handler(callback: CallbackQuery):
    episode_id = int(callback.data.split("_")[1])
    episode = await get_episode(episode_id)
    if not episode:
        await callback.answer("❌ Qism topilmadi.")
        return

    parts = await get_episode_parts(episode_id)
    subtitles = await get_episode_subtitles(episode_id)

    sending_msg = await callback.message.answer("⏳ Qism yuborilmoqda...")

    for part in parts:
        await bot.copy_message(
            chat_id=callback.message.chat.id,
            from_chat_id=DB_CHANNEL_ID,
            message_id=part["db_message_id"],
        )

    if subtitles:
        for sub in subtitles:
            await bot.copy_message(
                chat_id=callback.message.chat.id,
                from_chat_id=DB_CHANNEL_ID,
                message_id=sub["db_message_id"],
            )

    await sending_msg.delete()
    await callback.answer()


async def main():
    await init_db()
    try:
        await dp.start_polling(bot)
    finally:
        await close_db()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())