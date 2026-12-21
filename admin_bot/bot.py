import asyncio
import html
import logging
import os
import re
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, CallbackQuery
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton
)
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from database import (
    init_db, close_db, add_movie, add_movie_part, add_subtitle,
    get_movie, get_all_movies, update_movie_main_message,
    add_serial, get_serial, get_all_serials, update_serial_main_message,
    add_episode, get_episodes, get_episode,
    add_episode_part, get_episode_parts,
    add_episode_subtitle, get_episode_subtitles,
    increment_serial_views
)
import database
import channel_agent

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env'))

TOKEN = os.getenv("ADMIN_BOT_TOKEN")
MAIN_CHANNEL_ID = int(os.getenv("MAIN_CHANNEL_ID"))
DB_CHANNEL_ID = int(os.getenv("DB_CHANNEL_ID"))
USER_BOT_USERNAME = os.getenv("USER_BOT_USERNAME", "MovieTime_9899_Bot")
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]

bot = Bot(token=TOKEN)
dp = Dispatcher(storage=MemoryStorage())


class AddMovie(StatesGroup):
    has_parts = State()
    parts_count = State()
    has_subtitle = State()
    subtitle_count = State()
    language = State()
    title = State()
    year = State()
    imdb = State()
    duration = State()
    size_gb = State()
    quality = State()
    genres = State()
    description = State()
    tagline = State()
    poster = State()
    upload_parts = State()
    upload_subtitles = State()
    subtitle_language = State()


class AddSerial(StatesGroup):
    select_serial = State()
    title = State()
    year = State()
    imdb = State()
    quality = State()
    genres = State()
    description = State()
    tagline = State()
    poster = State()
    episode_number = State()
    episode_has_parts = State()
    episode_parts_count = State()
    episode_has_subtitle = State()
    upload_episode_parts = State()
    upload_episode_subtitle = State()

def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def cancel_kb():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Bekor qilish")]],
        resize_keyboard=True
    )


def main_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🎬 Kino qo'shish"), KeyboardButton(text="📺 Serial qo'shish")],
            [KeyboardButton(text="📊 Statistika"), KeyboardButton(text="🎞 Kinolar ro'yxati")],
            [KeyboardButton(text="📋 Seriallar ro'yxati")],
        ],
        resize_keyboard=True
    )


def yes_no_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Ha", callback_data="yes"),
        InlineKeyboardButton(text="❌ Yo'q", callback_data="no")
    ]])


@dp.message(CommandStart())
async def start_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer("👋 Salom, Admin!\n\nMovie Time Admin Botga xush kelibsiz.", reply_markup=main_menu())


# Bekor qilish handleri holatli handlerlardan OLDIN ro'yxatdan o'tishi shart.
# Aks holda matn kutayotgan holatda ("Serial nomini kiriting" va h.k.)
# "❌ Bekor qilish" matni nom/yil sifatida qabul qilinib ketadi.
@dp.message(F.text == "❌ Bekor qilish")
async def cancel_handler(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await state.clear()
    await message.answer("❌ Operatsiya bekor qilindi.", reply_markup=main_menu())


@dp.message(F.text == "📋 Seriallar ro'yxati")
async def serials_list_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    serials = await get_all_serials()
    if not serials:
        await message.answer("📭 Hozircha seriallar yo'q.")
        return
    buttons = []
    for s in serials:
        buttons.append([InlineKeyboardButton(
            text=f"📺 {s['title']} ({s['year']}) — {s['language']}",
            callback_data=f"serialinfo_{s['id']}"
        )])
    await message.answer("📋 Barcha seriallar:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


@dp.callback_query(F.data.startswith("serialinfo_"))
async def serial_info_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    serial_id = int(callback.data.split("_")[1])
    serial = await get_serial(serial_id)
    if not serial:
        await callback.answer("Serial topilmadi.")
        return
    episodes = await get_episodes(serial_id)
    text = (
        f"📺 <b>{serial['title']}</b>\n"
        f"🗓 Yili: {serial['year']}\n"
        f"🌍 Tili: {serial['language']}\n"
        f"⭐️ IMDb: {serial['imdb']}\n"
        f"🖥 Sifati: {serial['quality']}\n"
        f"🎭 Janr: {serial['genres']}\n"
        f"📊 Ko'rishlar: {serial['views']}\n"
        f"🎬 Yuklangan qismlar: {len(episodes)} ta\n"
    )
    if episodes:
        text += "\n📝 Qismlar:\n"
        for ep in episodes:
            label = ep['episode_label'] if ep['episode_label'] else f"{ep['episode_number']}-qism"
            text += f"  • {label}\n"
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@dp.message(F.text == "📺 Serial qo'shish")
async def add_serial_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await state.clear()

    serials = await get_all_serials()

    buttons = [[InlineKeyboardButton(text="➕ Yangi serial qo'shish", callback_data="newserial")]]
    for s in serials:
        buttons.append([InlineKeyboardButton(
            text=f"📺 {s['title']} ({s['year']}) — {s['language']}",
            callback_data=f"addep_{s['id']}"
        )])

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    await message.answer(
        "📺 Yangi serial qo'shish yoki mavjud serialga qism qo'shishni tanlang:",
        reply_markup=kb
    )
    await state.set_state(AddSerial.select_serial)


@dp.callback_query(AddSerial.select_serial, F.data == "newserial")
async def new_serial_handler(callback: CallbackQuery, state: FSMContext):
    await state.update_data(serial_id=None)
    await callback.message.delete()
    await callback.message.answer("🎬 Serial nomini kiriting:")
    await state.set_state(AddSerial.title)
    await callback.answer()


@dp.callback_query(AddSerial.select_serial, F.data.startswith("addep_"))
async def add_episode_to_serial(callback: CallbackQuery, state: FSMContext):
    serial_id = int(callback.data.split("_")[1])
    serial = await get_serial(serial_id)
    await state.update_data(
        serial_id=serial_id,
        title=serial["title"],
        language=serial["language"]
    )
    episodes = await get_episodes(serial_id)
    next_ep = len(episodes) + 1
    await state.update_data(episode_number=next_ep)
    await callback.message.delete()
    await callback.message.answer(
        f"📺 <b>{serial['title']}</b> serialiga yangi qism qo'shilmoqda!\n\n"
        f"📝 Qism nomini kiriting:\n(Masalan: 1-qism, 1-fasl: 8-qism)",
        parse_mode="HTML",
        reply_markup=cancel_kb()
    )
    await state.set_state(AddSerial.episode_number)
    await callback.answer()


@dp.message(AddSerial.title)
async def serial_title_handler(message: Message, state: FSMContext):
    await state.update_data(title=message.text.strip())
    await message.answer("🗓 Serial yilini kiriting:\n(Masalan: 2020)")
    await state.set_state(AddSerial.year)


@dp.message(AddSerial.year)
async def serial_year_handler(message: Message, state: FSMContext):
    try:
        year = int(message.text.strip())
    except ValueError:
        await message.answer("❌ Yilni to'g'ri kiriting. Masalan: 2020")
        return
    await state.update_data(year=year)
    await message.answer("⭐️ IMDb reytingini kiriting:\n(Masalan: 8.7/10)")
    await state.set_state(AddSerial.imdb)


@dp.message(AddSerial.imdb)
async def serial_imdb_handler(message: Message, state: FSMContext):
    await state.update_data(imdb=message.text.strip())
    quality_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🖥 FullHD", callback_data="squality_FullHD")],
        [InlineKeyboardButton(text="📺 HD", callback_data="squality_HD")],
        [InlineKeyboardButton(text="🎬 4K", callback_data="squality_4K")],
    ])
    await message.answer("🖥 Sifatini tanlang:", reply_markup=quality_kb)
    await state.set_state(AddSerial.quality)


@dp.callback_query(AddSerial.quality)
async def serial_quality_handler(callback: CallbackQuery, state: FSMContext):
    quality = callback.data.replace("squality_", "")
    await state.update_data(quality=quality)
    await callback.message.delete()
    await callback.message.answer("🎭 Janrini kiriting:\n(Masalan: #Drama #Triller)")
    await state.set_state(AddSerial.genres)
    await callback.answer()


@dp.message(AddSerial.genres)
async def serial_genres_handler(message: Message, state: FSMContext):
    await state.update_data(genres=message.text.strip())
    await message.answer("📖 Serial haqida qisqacha yozing:")
    await state.set_state(AddSerial.description)


@dp.message(AddSerial.description)
async def serial_description_handler(message: Message, state: FSMContext):
    await state.update_data(description=message.text.strip())
    await message.answer("🔥 Serialga mos chiroyli gap kiriting:")
    await state.set_state(AddSerial.tagline)


@dp.message(AddSerial.tagline)
async def serial_tagline_handler(message: Message, state: FSMContext):
    await state.update_data(tagline=message.text.strip())
    lang_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇺🇿 O'zbek tilida", callback_data="slang_O'zbek tilida")],
        [InlineKeyboardButton(text="🇷🇺 Rus tilida", callback_data="slang_Rus tilida")],
        [InlineKeyboardButton(text="🇬🇧 English", callback_data="slang_English")],
    ])
    await message.answer("🌍 Serial tilini tanlang:", reply_markup=lang_kb)


@dp.callback_query(AddSerial.tagline, F.data.startswith("slang_"))
async def serial_lang_handler(callback: CallbackQuery, state: FSMContext):
    language = callback.data.replace("slang_", "")
    await state.update_data(language=language)
    await callback.message.delete()
    await callback.message.answer("🖼 Serial posterini (rasmini) yuboring:")
    await state.set_state(AddSerial.poster)
    await callback.answer()


@dp.message(AddSerial.poster, F.photo)
async def serial_poster_handler(message: Message, state: FSMContext):
    poster_file_id = message.photo[-1].file_id
    await state.update_data(poster_file_id=poster_file_id)
    await message.answer(
        "📝 1-qism nomini kiriting:\n(Masalan: 1-qism, 1-fasl: 1-qism)",
        reply_markup=cancel_kb()
    )
    await state.update_data(episode_number=1)
    await state.set_state(AddSerial.episode_number)


@dp.message(AddSerial.episode_number)
async def episode_number_handler(message: Message, state: FSMContext):
    episode_label = message.text.strip()
    await state.update_data(episode_label=episode_label)
    await message.answer(
        "📦 Bu qism ikki bo'lakka bo'linadimi?",
        reply_markup=yes_no_kb()
    )
    await state.set_state(AddSerial.episode_has_parts)


@dp.callback_query(AddSerial.episode_has_parts)
async def episode_has_parts_handler(callback: CallbackQuery, state: FSMContext):
    has_parts = callback.data == "yes"
    await state.update_data(episode_has_parts=has_parts, episode_parts_count=1)
    await callback.message.delete()
    if has_parts:
        await callback.message.answer("🔢 Nechta qismga bo'lingan? (2 yoki 3)")
        await state.set_state(AddSerial.episode_parts_count)
    else:
        await callback.message.answer(
            "📝 Subtitle bor?",
            reply_markup=yes_no_kb()
        )
        await state.set_state(AddSerial.episode_has_subtitle)
    await callback.answer()


@dp.message(AddSerial.episode_parts_count)
async def episode_parts_count_handler(message: Message, state: FSMContext):
    try:
        count = int(message.text.strip())
        if count < 2:
            raise ValueError
    except ValueError:
        await message.answer("❌ 2 yoki undan katta raqam kiriting.")
        return
    await state.update_data(episode_parts_count=count)
    await message.answer("📝 Subtitle bor?", reply_markup=yes_no_kb())
    await state.set_state(AddSerial.episode_has_subtitle)


@dp.callback_query(AddSerial.episode_has_subtitle)
async def episode_has_subtitle_handler(callback: CallbackQuery, state: FSMContext):
    has_subtitle = callback.data == "yes"
    await state.update_data(episode_has_subtitle=has_subtitle)
    await callback.message.delete()
    data = await state.get_data()
    ep_num = data.get("episode_number", 1)
    parts_count = data.get("episode_parts_count", 1)

    if data.get("episode_has_parts"):
        await callback.message.answer(
            f"🎬 {ep_num}-qismning 1-bo'lagini yuboring:"
        )
    else:
        await callback.message.answer(f"🎬 {ep_num}-qismni yuboring:")

    await state.update_data(uploaded_episode_parts=[], current_episode_part=1)
    await state.set_state(AddSerial.upload_episode_parts)
    await callback.answer()


@dp.message(AddSerial.upload_episode_parts, F.video)
async def upload_episode_part_handler(message: Message, state: FSMContext):
    data = await state.get_data()
    current_part = data.get("current_episode_part", 1)
    parts_count = data.get("episode_parts_count", 1)
    ep_num = data.get("episode_number", 1)
    uploaded_parts = data.get("uploaded_episode_parts", [])

    lang = data.get("language", "").strip().lower()
    if "english" in lang:
        film_label, lang_val, parts_label, slogan = "Serial", "English", "Parts", "High-quality movies"
    elif "рус" in lang or "rus" in lang:
        film_label, lang_val, parts_label, slogan = "Сериал", "Русский язык", "Части", "Качественное кино"
    else:
        film_label, lang_val, parts_label, slogan = "Serial", data.get("language", ""), "Qismlar", "Sifatli kinolar maskani"

    ep_label = data.get("episode_label", f"{ep_num}-qism")
    if data.get("episode_has_parts"):
        if current_part == 1:
            caption = (
                f"🎬 {film_label}: {data['title']}\n"
                f"🌍 Til: {lang_val}\n"
                f"📺 Qism: {ep_label} ({current_part}/{parts_count})\n\n"
                f"@MovieTime_9899_Bot — {slogan}"
            )
        else:
            caption = (
                f"🎬 {film_label}: {data['title']}\n"
                f"🌍 Til: {lang_val}\n"
                f"📺 Qism: {ep_label} ({current_part}/{parts_count})\n\n"
                f"@MovieTime_9899_Bot — {slogan}"
            )
    else:
        caption = (
            f"🎬 {film_label}: {data['title']}\n"
            f"🌍 Til: {lang_val}\n"
            f"📺 Qism: {ep_label}\n\n"
            f"@MovieTime_9899_Bot — {slogan}"
        )

    sent = await bot.send_video(
        chat_id=DB_CHANNEL_ID,
        video=message.video.file_id,
        caption=caption
    )

    uploaded_parts.append({
        "part_number": current_part,
        "file_id": message.video.file_id,
        "message_id": sent.message_id
    })

    if current_part < parts_count:
        await state.update_data(uploaded_episode_parts=uploaded_parts, current_episode_part=current_part + 1)
        await message.answer(f"✅ {current_part}-bo'lak yuklandi!\n\n{current_part + 1}-bo'lakni yuboring:")
    else:
        await state.update_data(uploaded_episode_parts=uploaded_parts)
        if data.get("episode_has_subtitle"):
            await message.answer(
                "✅ Video yuklandi!\n\n"
                "📝 Subtitle ni yuboring.\n"
                "Agar bir nechta bo'lsa, birin ketin yuboring!\n\n"
                "Yuborishingizni kutayapman...",
                reply_markup=ReplyKeyboardMarkup(
                    keyboard=[[KeyboardButton(text="✅ Tayyor")]],
                    resize_keyboard=True
                )
            )
            await state.update_data(uploaded_episode_subtitles=[])
            await state.set_state(AddSerial.upload_episode_subtitle)
        else:
            await finish_episode_upload(message, state)


@dp.message(AddSerial.upload_episode_subtitle, F.text == "✅ Tayyor")
async def episode_subtitle_done_handler(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await finish_episode_upload(message, state)


@dp.message(AddSerial.upload_episode_subtitle)
async def upload_episode_subtitle_handler(message: Message, state: FSMContext):
    data = await state.get_data()
    if not message.document:
        await message.answer("❌ Subtitle faylini yuboring.")
        return

    sent = await bot.copy_message(
        chat_id=DB_CHANNEL_ID,
        from_chat_id=message.chat.id,
        message_id=message.message_id
    )

    uploaded_subtitles = data.get("uploaded_episode_subtitles", [])
    uploaded_subtitles.append({"message_id": sent.message_id})
    await state.update_data(uploaded_episode_subtitles=uploaded_subtitles)

    count = len(uploaded_subtitles)
    await message.answer(
        f"✅ {count}-subtitle yuklandi!\n\nKeyingi subtitleni yuboring yoki\n✅ Tayyor bosing.",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="✅ Tayyor")]],
            resize_keyboard=True
        )
    )


async def finish_episode_upload(message: Message, state: FSMContext):
    data = await state.get_data()
    await message.answer("⏳ Qism joylanmoqda...", reply_markup=main_menu())

    serial_id = data.get("serial_id")

    # Yangi serial bo'lsa yaratamiz
    if not serial_id:
        serial_data = {
            "title": data["title"],
            "year": data["year"],
            "language": data["language"],
            "imdb": data["imdb"],
            "quality": data["quality"],
            "genres": data["genres"],
            "description": data["description"],
            "tagline": data["tagline"],
            "poster_file_id": data["poster_file_id"],
            "has_subtitle": data.get("episode_has_subtitle", False),
        }
        serial_id = await add_serial(serial_data)

        # Asosiy kanalga joylash
        lang = data["language"].strip().lower()
        if "english" in lang:
            labels = {
                "serial": "Serial", "year": "Year", "lang": "Language",
                "sub": "Subtitle", "sub_yes": "Yes", "sub_no": "No",
                "quality": "Quality", "genre": "Genre", "about": "About",
                "lang_val": "English"
            }
        elif "рус" in lang or "rus" in lang:
            labels = {
                "serial": "Сериал", "year": "Год", "lang": "Язык",
                "sub": "Субтитры", "sub_yes": "Да", "sub_no": "Нет",
                "quality": "Качество", "genre": "Жанр", "about": "О сериале",
                "lang_val": "Русский язык"
            }
        else:
            labels = {
                "serial": "Serial", "year": "Yili", "lang": "Tili",
                "sub": "Subtitr", "sub_yes": "Bor", "sub_no": "Yo'q",
                "quality": "Sifati", "genre": "Janr", "about": "Serial haqida",
                "lang_val": data["language"]
            }

        subtitle_text = labels["sub_yes"] if data.get("episode_has_subtitle") else labels["sub_no"]

        main_caption = (
            f"───────────────\n"
            f"🎬 {labels['serial']}: {data['title']}\n"
            f"🗓 {labels['year']}: {data['year']}\n"
            f"🌍 {labels['lang']}: {labels['lang_val']}\n"
            f"📝 {labels['sub']}: {subtitle_text}\n"
            f"⭐️ IMDb: {data['imdb']}\n"
            f"🖥 {labels['quality']}: {data['quality']}\n"
            f"🎭 {labels['genre']}: {data['genres']}\n"
            f"───────────────\n\n"
            f"📖 {labels['about']}:\n{data['description'][:700]}\n\n"
            f"{data['tagline']}"
        )

        watch_button = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text="Serialni ko'rish 👀",
                url=f"https://t.me/{USER_BOT_USERNAME}?start=serial_{serial_id}"
            )
        ]])

        main_msg = await bot.send_photo(
            chat_id=MAIN_CHANNEL_ID,
            photo=data["poster_file_id"],
            caption=main_caption,
            reply_markup=watch_button
        )
        await update_serial_main_message(serial_id, main_msg.message_id)

    # Episode yaratamiz
    ep_num = data.get("episode_number", 1)
    episode_id = await add_episode(
        serial_id, ep_num, data.get("episode_has_parts", False),
        data.get("episode_label", f"{ep_num}-qism")
    )

    # Qism videolarini saqlaymiz
    for part in data.get("uploaded_episode_parts", []):
        await add_episode_part(
            episode_id, part["part_number"],
            part["file_id"], part["message_id"]
        )

    # Subtitlelarni saqlaymiz
    for sub in data.get("uploaded_episode_subtitles", []):
        await add_episode_subtitle(episode_id, sub["message_id"])

    await message.answer(
        f"✅ Muvaffaqiyatli joylandi!\n\n"
        f"📺 <b>{data['title']}</b>\n"
        f"🎬 {ep_num}-qism",
        parse_mode="HTML",
        reply_markup=main_menu()
    )
    await state.clear()



@dp.message(F.text == "\U0001f4ca Statistika")
async def stats_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="\U0001f3ac Kinolar statistikasi", callback_data="stat_movies")],
        [InlineKeyboardButton(text="\U0001f4fa Seriallar statistikasi", callback_data="stat_serials")],
        [InlineKeyboardButton(text="\U0001f4c8 Umumiy statistika", callback_data="stat_general")],
        [InlineKeyboardButton(text="\U0001f3c6 Eng ko'p ko'rilganlar", callback_data="stat_top")],
        [InlineKeyboardButton(text="\U0001f30d Tillar bo'yicha", callback_data="stat_langs")],
        [InlineKeyboardButton(text="\U0001f5a5 Sifat bo'yicha", callback_data="stat_quality")],
        [InlineKeyboardButton(text="\U0001f4e6 Qismlar bo'yicha", callback_data="stat_parts")],
    ])
    await message.answer("\U0001f4ca Qaysi statistikani ko'rmoqchisiz?", reply_markup=kb)


@dp.callback_query(F.data == "stat_movies")
async def stat_movies_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    movies = await get_all_movies()
    total = len(movies)
    await callback.message.answer(
        "\U0001f3ac <b>Kinolar statistikasi</b>\n\n"
        f"\U0001f4ca Jami kinolar: <b>{total}</b> ta",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "stat_serials")
async def stat_serials_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    serials = await get_all_serials()
    total = len(serials)
    total_eps = 0
    text = "\U0001f4fa <b>Seriallar statistikasi</b>\n\n"
    text += f"\U0001f4ca Jami seriallar: <b>{total}</b> ta\n\n"
    for s in serials:
        eps = await get_episodes(s["id"])
        total_eps += len(eps)
        text += f"\u2022 {s['title']} \u2014 {len(eps)} ta qism\n"
    text += f"\n\U0001f3ac Jami yuklangan qismlar: <b>{total_eps}</b> ta"
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data == "stat_general")
async def stat_general_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    movies = await get_all_movies()
    serials = await get_all_serials()
    async with database.pool.acquire() as conn:
        row = await conn.fetchrow("SELECT COALESCE(SUM(views), 0) as total FROM movies")
        movie_views = row["total"]
        row2 = await conn.fetchrow("SELECT COALESCE(SUM(views), 0) as total FROM serials")
        serial_views = row2["total"]
    total_views = movie_views + serial_views
    text = (
        "\U0001f4c8 <b>Umumiy statistika</b>\n\n"
        f"\U0001f3ac Jami kinolar: <b>{len(movies)}</b> ta\n"
        f"\U0001f4fa Jami seriallar: <b>{len(serials)}</b> ta\n"
        f"\U0001f441 Jami ko'rishlar: <b>{total_views}</b> ta\n"
        f"\U0001f3ac Kinolar ko'rishlari: <b>{movie_views}</b> ta\n"
        f"\U0001f4fa Seriallar ko'rishlari: <b>{serial_views}</b> ta"
    )
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data == "stat_top")
async def stat_top_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    async with database.pool.acquire() as conn:
        top_movies = await conn.fetch(
            "SELECT title, views, language FROM movies ORDER BY views DESC LIMIT 10"
        )
    text = "\U0001f3c6 <b>Eng ko'p ko'rilgan kinolar</b>\n\n"
    for i, m in enumerate(top_movies, 1):
        text += f"{i}. {m['title']} ({m['language']}) \u2014 <b>{m['views']}</b> ko'rish\n"
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data == "stat_langs")
async def stat_langs_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    async with database.pool.acquire() as conn:
        langs = await conn.fetch(
            "SELECT language, COUNT(*) as count FROM movies GROUP BY language ORDER BY count DESC"
        )
    text = "\U0001f30d <b>Tillar bo'yicha kinolar</b>\n\n"
    for l in langs:
        text += f"\u2022 {l['language']}: <b>{l['count']}</b> ta\n"
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data == "stat_quality")
async def stat_quality_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    async with database.pool.acquire() as conn:
        qualities = await conn.fetch(
            "SELECT quality, COUNT(*) as count FROM movies GROUP BY quality ORDER BY count DESC"
        )
    text = "\U0001f5a5 <b>Sifat bo'yicha kinolar</b>\n\n"
    for q in qualities:
        text += f"\u2022 {q['quality']}: <b>{q['count']}</b> ta\n"
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data == "stat_parts")
async def stat_parts_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    async with database.pool.acquire() as conn:
        parts_movies = await conn.fetch(
            "SELECT title, language FROM movies WHERE has_parts=TRUE ORDER BY title"
        )
        no_parts = await conn.fetchrow(
            "SELECT COUNT(*) as count FROM movies WHERE has_parts=FALSE"
        )
    text = "\U0001f4e6 <b>Qismlar bo'yicha kinolar</b>\n\n"
    text += f"\u2705 Qismsiz kinolar: <b>{no_parts['count']}</b> ta\n\n"
    text += f"\U0001f4e6 Qismli kinolar: <b>{len(parts_movies)}</b> ta\n"
    for m in parts_movies:
        text += f"\u2022 {m['title']} ({m['language']})\n"
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()



@dp.message(F.text == "🎞 Kinolar ro'yxati")
async def movies_list_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    movies = await get_all_movies()
    if not movies:
        await message.answer("📭 Hozircha kinolar yo'q.")
        return
    total = len(movies)
    total_pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    await show_movies_page(message, page=0)


async def show_movies_page(message, page=0, edit=False):
    movies = await get_all_movies()
    if not movies:
        await message.answer("📭 Hozircha kinolar yo'q.")
        return
    total = len(movies)
    total_pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    start = page * PAGE_SIZE
    end = start + PAGE_SIZE
    page_movies = movies[start:end]
    buttons = []
    for m in page_movies:
        buttons.append([InlineKeyboardButton(
            text=f"🎬 {m['title']} ({m['year']}) — {m['language']}",
            callback_data=f"movieinfo_{m['id']}"
        )])
    if total_pages > 1:
        nav_buttons = []
        if page > 0:
            nav_buttons.append(InlineKeyboardButton(text="⬅️", callback_data=f"moviespage_{page-1}"))
        if page < total_pages - 1:
            nav_buttons.append(InlineKeyboardButton(text="➡️", callback_data=f"moviespage_{page+1}"))
        if nav_buttons:
            buttons.append(nav_buttons)
    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    text = f"🎞 Barcha kinolar ({total} ta):"
    if edit:
        await message.edit_text(text, reply_markup=kb)
    else:
        await message.answer(text, reply_markup=kb)


@dp.callback_query(F.data.startswith("moviespage_"))
async def movies_page_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    page = int(callback.data.split("_")[1])
    await show_movies_page(callback.message, page=page, edit=True)
    await callback.answer()


@dp.callback_query(F.data == "noop")
async def noop_handler(callback: CallbackQuery):
    await callback.answer()


@dp.callback_query(F.data.startswith("movieinfo_"))
async def movie_info_handler(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    movie_id = int(callback.data.split("_")[1])
    movie = await get_movie(movie_id)
    if not movie:
        await callback.answer("Kino topilmadi.")
        return
    text = (
        f"🎬 <b>{movie['title']}</b>\n"
        f"🗓 Yili: {movie['year']}\n"
        f"🌍 Tili: {movie['language']}\n"
        f"⭐️ IMDb: {movie['imdb']}\n"
        f"⏱ Davomiyligi: {movie['duration']}\n"
        f"📦 Hajmi: {movie['size_gb']}\n"
        f"🖥 Sifati: {movie['quality']}\n"
        f"🎭 Janr: {movie['genres']}\n"
        f"📊 Ko'rishlar: {movie['views']}\n"
        f"📝 Qismlar: {'Ha' if movie['has_parts'] else 'Yoq'}"
    )
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


PAGE_SIZE = 15


@dp.message(F.text == "✅ Tayyor")
async def tayyor_handler(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    current_state = await state.get_state()
    if current_state == AddMovie.upload_subtitles.state:
        data = await state.get_data()
        if not data.get("uploaded_subtitles"):
            await message.answer("❌ Kamida bitta subtitr faylini yuboring.")
            return
        await finish_upload(message, state)
    elif current_state == AddMovie.subtitle_language.state:
        await message.answer("🌍 Avval oxirgi subtitr tilini tanlang.")
    elif current_state == AddSerial.upload_episode_subtitle.state:
        await finish_episode_upload(message, state)


@dp.message(F.text == "🎬 Kino qo'shish")
async def add_movie_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await state.clear()
    await message.answer("❌ Bekor qilish uchun tugmani bosing:", reply_markup=cancel_kb())
    await message.answer("📦 Kino qismlarga bo'linganmi?", reply_markup=yes_no_kb())
    await state.set_state(AddMovie.has_parts)


# ─── KINO QO'SHISH OQIMI ──────────────────────────────────

log = logging.getLogger(__name__)

TELEGRAM_CAPTION_LIMIT = 1000  # Telegram chegarasi 1024, ozgina zaxira bilan

MOVIE_LANGS = {
    "uz": "O'zbek tilida",
    "ru": "Rus tilida",
    "en": "English",
}


def movie_lang_kb(prefix: str):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇺🇿 O'zbek tilida", callback_data=f"{prefix}_uz")],
        [InlineKeyboardButton(text="🇷🇺 Rus tilida", callback_data=f"{prefix}_ru")],
        [InlineKeyboardButton(text="🇬🇧 English", callback_data=f"{prefix}_en")],
    ])


def movie_quality_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🖥 FullHD", callback_data="mquality_FullHD")],
        [InlineKeyboardButton(text="📺 HD", callback_data="mquality_HD")],
        [InlineKeyboardButton(text="🎬 4K", callback_data="mquality_4K")],
    ])


def tayyor_kb():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="✅ Tayyor")]],
        resize_keyboard=True
    )


def lang_pack(language: str) -> dict:
    """Post matnlari tilga qarab (DB kanal va asosiy kanal uchun)."""
    lang = (language or "").strip().lower()
    if "english" in lang:
        return {
            "film": "Movie", "lang": "Language", "lang_main": "Language", "lang_val": "English",
            "parts": "Parts", "no": "No", "enjoy": "🔥 Enjoy the movie!",
            "slogan": "High-quality movies", "year": "Year",
            "sub": "Subtitle", "sub_yes": "Yes", "sub_no": "No",
            "duration": "Duration", "size": "Size", "quality": "Quality",
            "genre": "Genre", "about": "About the movie",
        }
    if "рус" in lang or "rus" in lang:
        return {
            "film": "Фильм", "lang": "Язык", "lang_main": "Язык", "lang_val": "Русский язык",
            "parts": "Части", "no": "Нет", "enjoy": "🔥 Приятного просмотра!",
            "slogan": "Качественное кино", "year": "Год",
            "sub": "Субтитры", "sub_yes": "Да", "sub_no": "Нет",
            "duration": "Длительность", "size": "Размер", "quality": "Качество",
            "genre": "Жанр", "about": "О фильме",
        }
    return {
        "film": "Kino", "lang": "Til", "lang_main": "Tili", "lang_val": language,
        "parts": "Qismlar", "no": "Yo'q", "enjoy": "🔥 Filmdan zavqlaning!",
        "slogan": "Sifatli kinolar maskani", "year": "Yili",
        "sub": "Subtitr", "sub_yes": "Bor", "sub_no": "Yo'q",
        "duration": "Davomiyligi", "size": "Hajmi", "quality": "Sifati",
        "genre": "Janr", "about": "Kino haqida",
    }


def movie_db_caption(data: dict, part_number: int, parts_count: int) -> str:
    """DB kanaldagi video posti: sarlavha, til, qismlar, (1-qismda) shior, (oxirgisida) tilak."""
    p = lang_pack(data["language"])
    has_parts = data.get("has_parts", False)
    parts_val = f"{part_number}/{parts_count}" if has_parts else p["no"]
    lines = [
        f"🎬 {p['film']}: {data['title']}",
        f"🌍 {p['lang']}: {p['lang_val']}",
        f"📦 {p['parts']}: {parts_val}",
        "",
    ]
    if part_number == 1 and data.get("tagline"):
        lines += [data["tagline"], ""]
    if has_parts and part_number == parts_count:
        lines += [p["enjoy"], ""]
    lines.append(f"@{USER_BOT_USERNAME} — {p['slogan']}")
    return "\n".join(lines)


def movie_main_caption(data: dict) -> str:
    """Asosiy kanaldagi poster posti. Telegram caption chegarasiga sig'masa tavsif qisqartiriladi."""
    p = lang_pack(data["language"])
    subtitle = p["sub_yes"] if data.get("has_subtitle") else p["sub_no"]
    genres = " ".join(f"#{g}" for g in data["genres"])
    head = (
        "───────────────\n"
        f"🎬 {p['film']}: {data['title']}\n"
        f"🗓 {p['year']}: {data['year']}\n"
        f"🌍 {p['lang_main']}: {p['lang_val']}\n"
        f"📝 {p['sub']}: {subtitle}\n"
        f"⭐️ IMDb: {data['imdb']}\n"
        f"⏱ {p['duration']}: {data['duration']}\n"
        f"📦 {p['size']}: {data['size_gb']}\n"
        f"🖥 {p['quality']}: {data['quality']}\n"
        f"🎭 {p['genre']}: {genres}\n"
        "───────────────\n\n"
    )
    about = f"📖 {p['about']}:\n"
    tail = f"\n\n{data['tagline']}"
    budget = TELEGRAM_CAPTION_LIMIT - len(head) - len(about) - len(tail)
    if budget < 20:
        return (head + tail.lstrip("\n"))[:TELEGRAM_CAPTION_LIMIT]
    desc = data["description"]
    if len(desc) > budget:
        desc = desc[:budget - 1].rstrip() + "…"
    return head + about + desc + tail


def parse_duration(text: str):
    """'2:07' -> '2 soat 7 daqiqa', '127' -> '2 soat 7 daqiqa', boshqa matn o'zgarishsiz."""
    text = text.strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{1,2})", text)
    if m:
        hours, minutes = int(m.group(1)), int(m.group(2))
    elif re.fullmatch(r"\d{1,3}", text):
        hours, minutes = divmod(int(text), 60)
    else:
        return text if 0 < len(text) <= 40 else None
    if minutes >= 60 or (hours == 0 and minutes == 0):
        return None
    if hours == 0:
        return f"{minutes} daqiqa"
    if minutes == 0:
        return f"{hours} soat"
    return f"{hours} soat {minutes} daqiqa"


def parse_size_gb(text: str):
    """'4.3', '4,3', '4.3 gb' -> '4.3 GB'. Noto'g'ri qiymat uchun None."""
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(?:gb|гб)?\s*", text, flags=re.IGNORECASE)
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    if not 0 < value < 100:
        return None
    return f"{value:g} GB"


def parse_imdb(text: str):
    """'6.7' -> '6.7/10', '6.7/10' o'zgarishsiz."""
    text = text.strip()
    if re.fullmatch(r"\d(?:\.\d)?|10", text):
        return f"{text}/10"
    if re.fullmatch(r"\d(?:\.\d)?/10", text):
        return text
    return None


def parse_genres(text: str) -> list:
    """'#Drama #Science Fiction' yoki 'Drama, Science Fiction' -> ['Drama', 'Science_Fiction'].

    Hashtag bo'lsa '#' bo'yicha, bo'lmasa vergul/nuqtali vergul/yangi qator bo'yicha,
    ular ham bo'lmasa bo'sh joy bo'yicha ajratiladi. Ichidagi bo'sh joy '_' bo'ladi.
    """
    if "#" in text:
        chunks = text.split("#")
    elif re.search(r"[,;\n]", text):
        chunks = re.split(r"[,;\n]", text)
    else:
        chunks = text.split()
    result = []
    for chunk in chunks:
        name = re.sub(r"\s+", "_", chunk.strip(" \t,;"))
        if name and name not in result:
            result.append(name)
    return result


async def safe_delete(message):
    """Eski xabarni o'chirib bo'lmasa (48 soatdan oshgan va h.k.) oqim to'xtab qolmasin."""
    try:
        await message.delete()
    except TelegramAPIError:
        pass


@dp.callback_query(AddMovie.has_parts, F.data.in_({"yes", "no"}))
async def movie_has_parts_handler(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    has_parts = callback.data == "yes"
    await state.update_data(has_parts=has_parts, parts_count=1)
    await safe_delete(callback.message)
    if has_parts:
        await callback.message.answer("🔢 Nechta qismga bo'lingan? (2 yoki 3)")
        await state.set_state(AddMovie.parts_count)
    else:
        await callback.message.answer("📝 Subtitr bormi?", reply_markup=yes_no_kb())
        await state.set_state(AddMovie.has_subtitle)


@dp.message(AddMovie.parts_count, F.text)
async def movie_parts_count_handler(message: Message, state: FSMContext):
    try:
        count = int(message.text.strip())
        if not 2 <= count <= 10:
            raise ValueError
    except ValueError:
        await message.answer("❌ 2 dan 10 gacha raqam kiriting.")
        return
    await state.update_data(parts_count=count)
    await message.answer("📝 Subtitr bormi?", reply_markup=yes_no_kb())
    await state.set_state(AddMovie.has_subtitle)


@dp.callback_query(AddMovie.has_subtitle, F.data.in_({"yes", "no"}))
async def movie_has_subtitle_handler(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.update_data(has_subtitle=callback.data == "yes", uploaded_subtitles=[])
    await safe_delete(callback.message)
    await callback.message.answer("🌍 Kino tilini tanlang:", reply_markup=movie_lang_kb("mlang"))
    await state.set_state(AddMovie.language)


@dp.callback_query(AddMovie.language, F.data.in_({f"mlang_{k}" for k in MOVIE_LANGS}))
async def movie_language_handler(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.update_data(language=MOVIE_LANGS[callback.data.split("_")[1]])
    await safe_delete(callback.message)
    await callback.message.answer("🎬 Kino nomini kiriting:")
    await state.set_state(AddMovie.title)


@dp.message(AddMovie.title, F.text)
async def movie_title_handler(message: Message, state: FSMContext):
    title = message.text.strip()
    if not title or len(title) > 150:
        await message.answer("❌ Nom bo'sh bo'lmasligi va 150 belgidan oshmasligi kerak.")
        return
    await state.update_data(title=title)
    await message.answer("🗓 Kino yilini kiriting:\n(Masalan: 2022)")
    await state.set_state(AddMovie.year)


@dp.message(AddMovie.year, F.text)
async def movie_year_handler(message: Message, state: FSMContext):
    try:
        year = int(message.text.strip())
        if not 1888 <= year <= 2100:
            raise ValueError
    except ValueError:
        await message.answer("❌ Yilni to'g'ri kiriting. Masalan: 2022")
        return
    await state.update_data(year=year)
    await message.answer("⭐️ IMDb reytingini kiriting:\n(Masalan: 6.7 yoki 6.7/10)")
    await state.set_state(AddMovie.imdb)


@dp.message(AddMovie.imdb, F.text)
async def movie_imdb_handler(message: Message, state: FSMContext):
    imdb = parse_imdb(message.text)
    if imdb is None:
        await message.answer("❌ Reytingni to'g'ri kiriting. Masalan: 6.7 yoki 6.7/10")
        return
    await state.update_data(imdb=imdb)
    await message.answer("⏱ Davomiyligini kiriting:\n(Masalan: 2 soat 7 daqiqa, 2:07 yoki 127)")
    await state.set_state(AddMovie.duration)


@dp.message(AddMovie.duration, F.text)
async def movie_duration_handler(message: Message, state: FSMContext):
    duration = parse_duration(message.text)
    if duration is None:
        await message.answer("❌ Davomiylikni to'g'ri kiriting. Masalan: 2 soat 7 daqiqa, 2:07 yoki 127")
        return
    await state.update_data(duration=duration)
    await message.answer("📦 Hajmini GB da kiriting:\n(Masalan: 4.3)")
    await state.set_state(AddMovie.size_gb)


@dp.message(AddMovie.size_gb, F.text)
async def movie_size_handler(message: Message, state: FSMContext):
    size = parse_size_gb(message.text)
    if size is None:
        await message.answer("❌ Hajmni raqam bilan kiriting. Masalan: 4.3")
        return
    await state.update_data(size_gb=size)
    await message.answer("🖥 Sifatini tanlang:", reply_markup=movie_quality_kb())
    await state.set_state(AddMovie.quality)


@dp.callback_query(AddMovie.quality, F.data.startswith("mquality_"))
async def movie_quality_handler(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.update_data(quality=callback.data.replace("mquality_", "", 1))
    await safe_delete(callback.message)
    await callback.message.answer("🎭 Janrlarni kiriting:\n(Masalan: #Drama #Triller yoki Drama, Triller)")
    await state.set_state(AddMovie.genres)


@dp.message(AddMovie.genres, F.text)
async def movie_genres_handler(message: Message, state: FSMContext):
    genres = parse_genres(message.text)
    if not genres or len(genres) > 8:
        await message.answer("❌ 1 tadan 8 tagacha janr kiriting. Masalan: #Drama #Triller")
        return
    await state.update_data(genres=genres)
    await message.answer("📖 Kino haqida qisqacha yozing:")
    await state.set_state(AddMovie.description)


@dp.message(AddMovie.description, F.text)
async def movie_description_handler(message: Message, state: FSMContext):
    description = message.text.strip()
    if not description or len(description) > 3000:
        await message.answer("❌ Tavsif bo'sh bo'lmasligi va 3000 belgidan oshmasligi kerak.")
        return
    await state.update_data(description=description)
    await message.answer("🔥 Kinoga mos chiroyli gap kiriting:")
    await state.set_state(AddMovie.tagline)


@dp.message(AddMovie.tagline, F.text)
async def movie_tagline_handler(message: Message, state: FSMContext):
    tagline = message.text.strip()
    if not tagline or len(tagline) > 250:
        await message.answer("❌ Gap bo'sh bo'lmasligi va 250 belgidan oshmasligi kerak.")
        return
    await state.update_data(tagline=tagline)
    await message.answer("🖼 Kino posterini (rasmini) yuboring:")
    await state.set_state(AddMovie.poster)


@dp.message(AddMovie.poster, F.photo)
async def movie_poster_handler(message: Message, state: FSMContext):
    await state.update_data(
        poster_file_id=message.photo[-1].file_id,
        uploaded_parts=[], current_part=1,
    )
    data = await state.get_data()
    if data.get("has_parts"):
        await message.answer(f"🎬 Kinoning 1-qismini (video) yuboring: (1/{data['parts_count']})")
    else:
        await message.answer("🎬 Kinoni (video) yuboring:")
    await state.set_state(AddMovie.upload_parts)


@dp.message(AddMovie.poster)
async def movie_poster_invalid_handler(message: Message):
    await message.answer("❌ Poster rasm ko'rinishida bo'lishi kerak. Rasmni yuboring.")


@dp.message(AddMovie.upload_parts, F.video)
async def movie_upload_part_handler(message: Message, state: FSMContext):
    data = await state.get_data()
    current_part = data.get("current_part", 1)
    parts_count = data.get("parts_count", 1) if data.get("has_parts") else 1
    if current_part > parts_count:
        return  # kutilmagan qo'shimcha video, e'tiborsiz qoldiramiz

    try:
        sent = await bot.send_video(
            chat_id=DB_CHANNEL_ID,
            video=message.video.file_id,
            caption=movie_db_caption(data, current_part, parts_count),
        )
    except TelegramAPIError as e:
        log.exception("DB kanalga video yuborib bo'lmadi")
        await message.answer(f"❌ DB kanalga yuborib bo'lmadi: {e}\n\nVideoni qayta yuboring.")
        return
    uploaded = data.get("uploaded_parts", [])
    uploaded.append({
        "part_number": current_part,
        "file_id": message.video.file_id,
        "message_id": sent.message_id,
    })

    if current_part < parts_count:
        await state.update_data(uploaded_parts=uploaded, current_part=current_part + 1)
        await message.answer(
            f"✅ {current_part}-qism yuklandi!\n\n"
            f"{current_part + 1}-qismni yuboring: ({current_part + 1}/{parts_count})"
        )
        return

    await state.update_data(uploaded_parts=uploaded, current_part=current_part + 1)
    if data.get("has_subtitle"):
        await message.answer(
            "✅ Video yuklandi!\n\n"
            "📝 Subtitr faylini yuboring.\n"
            "Bir nechta bo'lsa, birin-ketin yuboring, oxirida ✅ Tayyor bosing.",
            reply_markup=tayyor_kb(),
        )
        await state.set_state(AddMovie.upload_subtitles)
    else:
        await finish_upload(message, state)


@dp.message(AddMovie.upload_parts)
async def movie_upload_part_invalid_handler(message: Message):
    await message.answer("❌ Video yuboring (fayl emas, video ko'rinishida).")


@dp.message(AddMovie.upload_subtitles, F.document)
async def movie_upload_subtitle_handler(message: Message, state: FSMContext):
    try:
        sent = await bot.copy_message(
            chat_id=DB_CHANNEL_ID,
            from_chat_id=message.chat.id,
            message_id=message.message_id,
        )
    except TelegramAPIError as e:
        log.exception("DB kanalga subtitr yuborib bo'lmadi")
        await message.answer(f"❌ DB kanalga yuborib bo'lmadi: {e}\n\nSubtitrni qayta yuboring.")
        return
    await state.update_data(pending_subtitle_message_id=sent.message_id)
    await message.answer(
        "🌍 Bu subtitr qaysi tilda?",
        reply_markup=movie_lang_kb("msub"),
    )
    await state.set_state(AddMovie.subtitle_language)


@dp.message(AddMovie.upload_subtitles)
async def movie_upload_subtitle_invalid_handler(message: Message):
    await message.answer("❌ Subtitr faylini yuboring (fayl ko'rinishida) yoki ✅ Tayyor bosing.")


@dp.callback_query(AddMovie.subtitle_language, F.data.in_({f"msub_{k}" for k in MOVIE_LANGS}))
async def movie_subtitle_language_handler(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    data = await state.get_data()
    subtitles = data.get("uploaded_subtitles", [])
    subtitles.append({
        "message_id": data["pending_subtitle_message_id"],
        "language": MOVIE_LANGS[callback.data.split("_")[1]],
    })
    await state.update_data(uploaded_subtitles=subtitles, pending_subtitle_message_id=None)
    await safe_delete(callback.message)
    await callback.message.answer(
        f"✅ {len(subtitles)}-subtitr yuklandi!\n\nKeyingi subtitrni yuboring yoki ✅ Tayyor bosing.",
        reply_markup=tayyor_kb(),
    )
    await state.set_state(AddMovie.upload_subtitles)


async def finish_upload(message: Message, state: FSMContext):
    """Kinoni bazaga yozadi va asosiy kanalga joylaydi.

    Tartib: avval baza (movie_id kerak), keyin asosiy kanal posti. Kanalga joylash
    xato bersa ham kino bazada qoladi va admin xabardor qilinadi.
    """
    data = await state.get_data()
    await message.answer("⏳ Kino joylanmoqda...", reply_markup=main_menu())
    stage = "bazaga yozish"
    movie_id = None
    try:
        movie_id = await add_movie({
            "title": data["title"],
            "year": data["year"],
            "language": data["language"],
            "imdb": data["imdb"],
            "duration": data["duration"],
            "size_gb": data["size_gb"],
            "quality": data["quality"],
            "genres": data["genres"],
            "description": data["description"],
            "tagline": data["tagline"],
            "poster_file_id": data["poster_file_id"],
            "main_channel_message_id": None,
            "has_parts": data.get("has_parts", False),
        })
        for part in data.get("uploaded_parts", []):
            await add_movie_part(movie_id, part["part_number"], part["file_id"], part["message_id"])
        for sub in data.get("uploaded_subtitles", []):
            await add_subtitle(movie_id, sub["language"], sub["message_id"])

        stage = "asosiy kanalga joylash"
        watch_button = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text="Kinoni ko'rish 👀",
                url=f"https://t.me/{USER_BOT_USERNAME}?start=movie_{movie_id}",
            )
        ]])
        main_msg = await bot.send_photo(
            chat_id=MAIN_CHANNEL_ID,
            photo=data["poster_file_id"],
            caption=movie_main_caption(data),
            reply_markup=watch_button,
        )
        await update_movie_main_message(movie_id, main_msg.message_id)
    except Exception:
        log.exception("Kinoni joylashda xatolik (bosqich: %s, movie_id=%s)", stage, movie_id)
        text = f"❌ Xatolik: {stage} bosqichida muammo chiqdi."
        if movie_id is not None:
            text += (
                f"\n\nKino bazaga yozilgan (ID: {movie_id}), lekin to'liq joylanmadi. "
                "Server logini ko'ring (journalctl -u movietime-admin)."
            )
        await message.answer(text, reply_markup=main_menu())
        await state.clear()
        return

    await message.answer(
        f"✅ Muvaffaqiyatli joylandi!\n\n"
        f"🎬 <b>{html.escape(data['title'])}</b> ({data['year']})\n"
        f"🆔 ID: {movie_id}",
        parse_mode="HTML",
        reply_markup=main_menu(),
    )
    await state.clear()


# Eng oxirida: hech bir handlerga mos kelmagan tugma bosilsa (masalan bot qayta
# ishga tushgach holat yo'qolgan bo'lsa), Telegram'da tugma abadiy aylanib turmasin.
# ag_ bilan boshlanadigan tugmalar kanal agentiga tegishli (channel_agent/)
@dp.callback_query(~F.data.startswith("ag_"))
async def stale_callback_handler(callback: CallbackQuery):
    await callback.answer(
        "⚠️ Bu tugma eskirgan. Jarayonni boshidan boshlang.",
        show_alert=True,
    )


async def main():
    logging.basicConfig(level=logging.INFO)
    await init_db()
    agent_task = channel_agent.setup(dp, bot, ADMIN_IDS, MAIN_CHANNEL_ID)
    try:
        await dp.start_polling(bot)
    finally:
        agent_task.cancel()
        await close_db()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())