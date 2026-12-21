import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (CallbackQuery, ChatMemberUpdated, InlineKeyboardButton,
                           InlineKeyboardMarkup, InputMediaPhoto, InputPollOption,
                           LinkPreviewOptions, Message, Poll)

from . import content, media, shorts
from .db import DB

TZ = ZoneInfo("Asia/Tashkent")
SLOTS = (13, 20)  # at most one item per slot, so two per day
log = logging.getLogger("agent")
YOUTUBE = re.compile(r"https://(?:www\.|m\.)?(?:youtube\.com/(?:shorts/|watch\?v=)|youtu\.be/)[\w-]{11}\S*")


def preview(item):
    if item["type"] == "post":
        return "📝 POST\n\n" + item["text"]
    lines = [f"{i + 1}. {o}" + (" ✅" if item.get("correct") == i else "")
             for i, o in enumerate(item["options"])]
    extra = "\n\nIzoh: " + item["explanation"] if item.get("explanation") else ""
    return f"📊 {item['type'].upper()}\n\n{item['question']}\n" + "\n".join(lines) + extra


async def send_item(bot, chat, item):
    """Same rendering for the admin's preview and for the channel."""
    if item["type"] in ("post", "trailer"):
        extra = {}
        if item.get("url"):
            # big playable video above the caption, no visible link
            extra["link_preview_options"] = LinkPreviewOptions(
                url=item["url"], prefer_large_media=True, show_above_text=True)
        return await bot.send_message(chat, item["text"], **extra)
    if item["type"] == "frame":
        await bot.send_photo(chat, item["photo"])
    elif item["type"] == "versus":
        await bot.send_media_group(chat, [InputMediaPhoto(media=u) for u in item["photos"]])
    extra = {}
    if item["type"] in ("quiz", "frame"):
        extra = {"type": "quiz", "correct_option_ids": [item["correct"]],
                 "explanation": item.get("explanation")}
    return await bot.send_poll(chat, item["question"],
                               [InputPollOption(text=o) for o in item["options"]], **extra)


async def ask_approval(bot, owner, item_id, item):
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Chiqar", callback_data=f"ag_ok:{item_id}"),
        InlineKeyboardButton(text="❌ Rad et", callback_data=f"ag_no:{item_id}")]])
    if item["type"] in ("trailer", "frame", "versus"):
        await send_item(bot, owner, item)  # show exactly what subscribers will see
        label = "⬆️ Shu kanalga chiqsinmi?"
        if item.get("url"):
            label += "\n" + item["url"]  # admin can copy it; hidden in the channel
    else:
        label = preview(item)
    await bot.send_message(owner, label, reply_markup=kb)


async def publish(bot, db, channel, now):
    """Publish one approved item if a slot is due. Returns True if sent."""
    if db.paused() or now.hour not in SLOTS:
        return False
    slot = f"{now:%Y-%m-%d} {now.hour}"
    if db.q("SELECT 1 FROM items WHERE slot=?", slot).fetchone():
        return False
    row = db.next_approved()
    if not row or not db.set_status(row["id"], "sending", "approved"):
        return False
    # Claimed before sending: a crash leaves 'sending', never a double post.
    db.q("UPDATE items SET slot=? WHERE id=?", slot, row["id"])
    item = json.loads(row["data"])
    msg = await send_item(bot, channel, item)
    poll_id = msg.poll.id if getattr(msg, "poll", None) else None
    db.q("UPDATE items SET status='published', message_id=?, poll_id=? WHERE id=?",
         msg.message_id, poll_id, row["id"])
    return True


def report(db, now):
    since = f"{now - timedelta(days=7):%Y-%m-%d}"
    totals = [r["total"] for r in db.q("SELECT total FROM members WHERE day>=? ORDER BY day", since)]
    ev = dict(db.q("SELECT kind, COUNT(*) FROM events WHERE day>=? GROUP BY kind", since).fetchall())
    polls = db.q("SELECT data, votes FROM items WHERE poll_id IS NOT NULL AND slot>=? "
                 "ORDER BY votes DESC", since).fetchall()
    lines = ["📈 Oxirgi 7 kun"]
    if totals:
        lines.append(f"Obunachilar: {totals[-1]} ({totals[-1] - totals[0]:+d})")
    lines.append(f"Qo'shildi: {ev.get('join', 0)}, chiqdi: {ev.get('leave', 0)}")
    if polls:
        lines.append(f"O'rtacha ovoz: {sum(p['votes'] for p in polls) / len(polls):.1f}")
        best = json.loads(polls[0]["data"])["question"]
        lines.append(f"Eng faol: {best} ({polls[0]['votes']})")
    return "\n".join(lines)


def build_router(db, admins, channel):
    r = Router()
    mine = F.from_user.id.in_(admins)

    @r.message(Command("yangi"), mine)
    async def new_drafts(m: Message):
        used = [x[0] for x in db.q("SELECT fingerprint FROM items ORDER BY id DESC LIMIT 40")]
        if os.getenv("LLM_MODEL"):
            try:
                items = await content.generate(5, used)
            except Exception:
                log.exception("LLM failed")
                await m.answer("LLM javob bermadi, logni tekshiring.")
                return
        else:
            items = json.loads(Path(__file__).with_name("seed.json").read_text("utf-8"))
        sent = 0
        for item in filter(content.valid, items):
            item_id = db.add(item)
            if item_id:
                await ask_approval(m.bot, m.chat.id, item_id, item)
                sent += 1
        await m.answer(f"{sent} ta yangi qoralama.")

    @r.message(Command("media"), mine)
    async def media_drafts(m: Message):
        if not os.getenv("TMDB_TOKEN"):
            await m.answer("Serverdagi .env faylida TMDB_TOKEN yo'q.")
            return
        await m.answer("Qidiryapman...")
        used = {x[0] for x in db.q("SELECT fingerprint FROM items")}
        try:
            items = await media.generate(used)
        except Exception as e:
            log.error("TMDB failed: %s", type(e).__name__)
            await m.answer("TMDB javob bermadi, keyinroq urinib ko'ring.")
            return
        sent = 0
        for item in items:
            item_id = db.add(item)
            if not item_id:
                continue
            try:
                await ask_approval(m.bot, m.chat.id, item_id, item)
                sent += 1
            except Exception:
                log.exception("preview failed")
                db.set_status(item_id, "rejected", "draft")
        await m.answer(f"{sent} ta media qoralama.")

    @r.message(Command("video"), mine)
    async def own_video(m: Message):
        parts = (m.text or "").split(maxsplit=2)
        if len(parts) < 3 or not YOUTUBE.fullmatch(parts[1]) or len(parts[2]) > 1000:
            await m.answer("Format: /video <YouTube havolasi> <izoh>")
            return
        item = {"type": "trailer", "url": parts[1], "text": parts[2], "key": "video:" + parts[1]}
        item_id = db.add(item)
        if not item_id:
            await m.answer("Bu video avval qo'shilgan.")
            return
        await ask_approval(m.bot, m.chat.id, item_id, item)

    @r.message(Command("shorts"), mine)
    async def short_drafts(m: Message):
        if not os.getenv("YOUTUBE_API_KEY"):
            await m.answer("Serverdagi .env faylida YOUTUBE_API_KEY yo'q.")
            return
        await m.answer("Qidiryapman...")
        used = {x[0] for x in db.q("SELECT fingerprint FROM items")}
        try:
            items = await shorts.generate(used)
        except Exception as e:
            log.error("YouTube failed: %s", type(e).__name__)
            await m.answer("YouTube javob bermadi: kalit yoki kunlik limitni tekshiring.")
            return
        sent = 0
        for item in items:
            item_id = db.add(item)
            if item_id:
                await ask_approval(m.bot, m.chat.id, item_id, item)
                sent += 1
        await m.answer(f"{sent} ta short qoralama.")

    @r.callback_query(F.data.regexp(r"^ag_(ok|no):\d+$"), mine)
    async def decide(c: CallbackQuery):
        action, item_id = c.data.split(":")
        new = "approved" if action == "ag_ok" else "rejected"
        done = db.set_status(int(item_id), new, "draft")
        await c.answer(("Navbatga qo'shildi" if action == "ag_ok" else "Rad etildi")
                       if done else "Allaqachon hal qilingan")
        if done and isinstance(c.message, Message):
            await c.message.edit_reply_markup(reply_markup=None)

    @r.message(Command("toxta"), mine)
    async def stop(m: Message):
        db.set_paused(True)
        await m.answer("To'xtatildi. Davom etish: /davom")

    @r.message(Command("davom"), mine)
    async def resume(m: Message):
        db.set_paused(False)
        await m.answer("Davom etyapman.")

    @r.message(Command("hisobot"), mine)
    async def stats(m: Message):
        await m.answer(report(db, datetime.now(TZ)))

    @r.poll()
    async def votes(p: Poll):
        db.q("UPDATE items SET votes=? WHERE poll_id=?", p.total_voter_count, p.id)

    @r.chat_member(F.chat.id == channel)
    async def membership(u: ChatMemberUpdated):
        inside = ("member", "administrator", "creator")
        was = u.old_chat_member.status in inside
        now_in = u.new_chat_member.status in inside
        if was != now_in:
            db.q("INSERT INTO events VALUES(?,?)", f"{datetime.now(TZ):%Y-%m-%d}",
                 "join" if now_in else "leave")

    return r


async def scheduler(bot, db, owner, channel):
    reported = None
    while True:
        try:
            now = datetime.now(TZ)
            await publish(bot, db, channel, now)
            day = f"{now:%Y-%m-%d}"
            if not db.q("SELECT 1 FROM members WHERE day=?", day).fetchone():
                db.q("INSERT INTO members VALUES(?,?)", day,
                     await bot.get_chat_member_count(channel))
            if now.weekday() == 6 and now.hour == 21 and reported != day:
                await bot.send_message(owner, report(db, now))
                reported = day
        except Exception as e:
            log.exception("scheduler error")
            try:
                await bot.send_message(owner, f"⚠️ Xato: {type(e).__name__}. Logni tekshiring.")
            except Exception:
                log.exception("could not notify owner")
        await asyncio.sleep(60)


def setup(dp, bot, admins, channel, db_path=None):
    """Attach the agent to the admin bot. Returns the scheduler task."""
    db = DB(db_path or str(Path(__file__).with_name("agent.db")))
    dp.include_router(build_router(db, set(admins), channel))
    return asyncio.create_task(scheduler(bot, db, admins[0], channel))
