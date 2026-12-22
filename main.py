"""Telegram Jarvis — Shaxsiy yordamchi Userbot + Boshqaruv Boti."""

import asyncio
import logging
import sys

from telethon import TelegramClient, events
from telethon.errors import AccessTokenInvalidError
from telethon.tl.types import DocumentAttributeAudio, User

from ai_service import AIService
from config import load_config
from db import Database
from voice_service import VoiceService, clear_tmp_dir, safe_delete

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("jarvis")


def _extract_sender_info(sender) -> tuple[str, str, bool]:
    if isinstance(sender, User):
        name_parts = [sender.first_name or "", sender.last_name or ""]
        full_name = " ".join(p for p in name_parts if p).strip() or "Foydalanuvchi"
        username = sender.username or ""
        is_bot = bool(sender.bot or sender.id == 777000)
        return full_name, username, is_bot
    return "Noma'lum", "", True


def _get_audio_meta(message) -> tuple[bool, int, str]:
    """Xabar ovozli xabar yoki audio ekanini tekshiradi.

    Qaytaradi: (is_voice_or_audio, duration_seconds, mime_type)
    """
    is_voice = bool(message.voice)
    is_audio = bool(message.audio)
    if not (is_voice or is_audio):
        return False, 0, ""

    doc = message.document
    mime_type = getattr(doc, "mime_type", None) or ("audio/ogg" if is_voice else "audio/mpeg")
    duration = 0
    if doc and getattr(doc, "attributes", None):
        for attr in doc.attributes:
            if isinstance(attr, DocumentAttributeAudio):
                duration = int(getattr(attr, "duration", 0) or 0)
                break
    return True, duration, mime_type


def _format_status(db: Database, ai: AIService, retention_days: int) -> str:
    stats = db.get_stats()
    auto_reply = "YOQILGAN ✅" if db.get_bool_setting("auto_reply", True) else "O'CHIRILGAN ⏸"
    voice_reply = "YOQILGAN 🎙" if db.get_bool_setting("voice_reply", True) else "O'CHIRILGAN 🔇"
    ai_status = "ULANGAN ✅" if ai.is_configured else "KALIT KIRITILMAGAN ⚠️"
    busy_note = db.get_setting("busy_note", "").strip() or "(belgilanmagan)"
    return (
        "📊 Jarvis holati\n"
        f"• Avto-javob: {auto_reply}\n"
        f"• Ovozli javob: {voice_reply}\n"
        f"• Gemini AI: {ai_status}\n"
        f"• Eslatma (holat): {busy_note}\n\n"
        "💾 Ma'lumotlar bazasi\n"
        f"• Kontaktlar: {stats['contacts']}\n"
        f"• Jami xabarlar: {stats['messages']}\n"
        f"• Ovozli xabarlar: {stats['voice_messages']}\n"
        f"• Bugungi xabarlar: {stats['today_messages']}\n"
        f"• Pauzadagi chatlar: {stats['paused_chats']}\n"
        f"• Baza hajmi: {stats['db_size_kb']} KB\n"
        f"• Saqlash muddati: {retention_days} kun"
    )


async def run() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    config = load_config()
    removed_tmp = clear_tmp_dir(config.tmp_dir)
    if removed_tmp:
        logger.info("Vaqtinchalik papkadan %d ta eski fayl tozalandi.", removed_tmp)

    db = Database(config.db_path)
    db.seed_defaults(
        {
            "auto_reply": "1" if config.auto_reply_enabled else "0",
            "voice_reply": "1" if config.voice_reply_enabled else "0",
            "persona": config.default_persona,
            "busy_note": "",
        }
    )

    ai = AIService(
        api_key=config.gemini_api_key,
        model=config.gemini_model,
        assistant_name=config.assistant_name,
        owner_name=config.owner_name,
    )
    voice_service = VoiceService(
        tmp_dir=config.tmp_dir,
        voice_uz=config.tts_voice_uz,
        voice_ru=config.tts_voice_ru,
        voice_en=config.tts_voice_en,
    )

    if not ai.is_configured:
        logger.warning(
            "GEMINI_API_KEY hali kiritilmagan! .env faylini yangilang. "
            "Hozircha standart javoblar ishlaydi."
        )

    user_session = str(config.session_dir / "jarvis_user")
    user_client = TelegramClient(user_session, config.api_id, config.api_hash)

    logger.info("Telegram akkauntingizga ulanilmoqda...")
    await user_client.start()
    me = await user_client.get_me()
    owner_id = config.owner_id or me.id
    logger.info("Userbot ishga tushdi: %s (ID: %s)", me.first_name, me.id)

    # --- Egasi uchun qisqa buyruqlar (.status, .on, .off, .pause, ...) ---
    @user_client.on(events.NewMessage(outgoing=True, pattern=r"^\.[a-zA-Z]+"))
    async def owner_command_handler(event):
        text = (event.raw_text or "").strip()
        cmd, _, arg = text.partition(" ")
        cmd = cmd.lower()
        arg = arg.strip()

        if cmd == ".status" or cmd == ".stats":
            await event.edit(_format_status(db, ai, config.retention_days))
        elif cmd == ".on":
            db.set_setting("auto_reply", "1")
            await event.edit("✅ Jarvis avto-javob rejimi YOQILDI.")
        elif cmd == ".off":
            db.set_setting("auto_reply", "0")
            await event.edit("⏸ Jarvis avto-javob rejimi O'CHIRILDI.")
        elif cmd == ".voice":
            if arg.lower() in {"on", "1", "yoq"}:
                db.set_setting("voice_reply", "1")
                await event.edit("🎙 Ovozli javoblar YOQILDI.")
            elif arg.lower() in {"off", "0", "ochir"}:
                db.set_setting("voice_reply", "0")
                await event.edit("🔇 Ovozli javoblar O'CHIRILDI.")
            else:
                await event.edit("Ishlatish: `.voice on` yoki `.voice off`")
        elif cmd == ".pause":
            db.set_chat_paused(event.chat_id, True)
            await event.edit("⏸ Ushbu chat uchun avto-javob vaqtincha to'xtatildi.")
        elif cmd == ".resume":
            db.set_chat_paused(event.chat_id, False)
            await event.edit("▶️ Ushbu chat uchun avto-javob qayta yoqildi.")
        elif cmd == ".note":
            if arg.lower() in {"clear", "tozalash", ""}:
                db.set_setting("busy_note", "")
                await event.edit("🧹 Holat eslatmasi tozalandi.")
            else:
                db.set_setting("busy_note", arg)
                await event.edit(f"📝 Holat eslatmasi saqlandi:\n{arg}")
        elif cmd == ".cleanup":
            deleted_msgs = db.cleanup_old_messages(config.retention_days)
            deleted_tmp = clear_tmp_dir(config.tmp_dir)
            stats = db.get_stats()
            await event.edit(
                f"🧹 Tozalash yakunlandi:\n"
                f"• O'chirilgan eski xabarlar: {deleted_msgs}\n"
                f"• O'chirilgan vaqtinchalik fayllar: {deleted_tmp}\n"
                f"• Hozirgi baza hajmi: {stats['db_size_kb']} KB"
            )

    # --- Kiruvchi shaxsiy xabarlar (matn + ovozli) ---
    @user_client.on(events.NewMessage(incoming=True))
    async def incoming_message_handler(event):
        if not event.is_private and not config.reply_in_groups:
            return
        if event.sender_id == owner_id:
            return

        sender = await event.get_sender()
        full_name, username, is_bot = _extract_sender_info(sender)
        if is_bot:
            return

        chat_id = event.chat_id
        is_audio_msg, duration, mime_type = _get_audio_meta(event.message)
        raw_text = (event.raw_text or "").strip()

        if not is_audio_msg and not raw_text:
            return

        if not db.get_bool_setting("auto_reply", True):
            return
        if db.is_chat_paused(chat_id):
            return

        persona = db.get_setting("persona", config.default_persona)
        busy_note = db.get_setting("busy_note", "")
        history = db.get_recent_history(chat_id, limit=config.max_history_messages)

        # --- Ovozli xabar / audio ---
        if is_audio_msg:
            if duration > config.max_voice_seconds:
                reply_text = (
                    f"Ovozli xabaringiz biroz uzun ({duration} soniya). "
                    f"Iltimos, qisqaroq yuboring yoki matn shaklida yozing — {config.owner_name}ga albatta yetkazaman."
                )
                db.save_message(
                    chat_id=chat_id,
                    direction="in",
                    content=f"[Uzun ovozli xabar: {duration}s]",
                    msg_type="voice",
                    telegram_msg_id=event.id,
                    full_name=full_name,
                    username=username,
                )
                await event.reply(reply_text)
                db.save_message(
                    chat_id=chat_id,
                    direction="out",
                    content=reply_text,
                    msg_type="text",
                )
                return

            logger.info("Ovozli xabar qabul qilindi: %s (%s, %ss)", full_name, chat_id, duration)
            async with user_client.action(chat_id, "record-audio"):
                audio_bytes = await event.message.download_media(file=bytes)
                if not audio_bytes:
                    return

                result = await ai.process_voice_message(
                    audio_bytes=audio_bytes,
                    mime_type=mime_type,
                    history=history,
                    persona=persona,
                    busy_note=busy_note,
                    sender_name=full_name,
                )

                db.save_message(
                    chat_id=chat_id,
                    direction="in",
                    content=result.transcript,
                    msg_type="voice",
                    telegram_msg_id=event.id,
                    full_name=full_name,
                    username=username,
                )

                sent_voice = False
                if db.get_bool_setting("voice_reply", True):
                    audio_path, as_voice_note = await voice_service.synthesize(
                        result.reply,
                        lang_hint=result.language,
                    )
                    try:
                        if audio_path and audio_path.exists():
                            caption = result.reply if len(result.reply) <= 1000 else result.reply[:997] + "..."
                            await user_client.send_file(
                                chat_id,
                                file=str(audio_path),
                                reply_to=event.id,
                                voice_note=as_voice_note,
                                caption=caption,
                            )
                            sent_voice = True
                    finally:
                        safe_delete(audio_path)

                if not sent_voice:
                    await event.reply(result.reply)

                db.save_message(
                    chat_id=chat_id,
                    direction="out",
                    content=result.reply,
                    msg_type="voice" if sent_voice else "text",
                )
            return

        # --- Oddiy matnli xabar ---
        logger.info("Matnli xabar qabul qilindi: %s (%s)", full_name, chat_id)
        db.save_message(
            chat_id=chat_id,
            direction="in",
            content=raw_text,
            msg_type="text",
            telegram_msg_id=event.id,
            full_name=full_name,
            username=username,
        )

        async with user_client.action(chat_id, "typing"):
            reply_text = await ai.generate_text_reply(
                user_text=raw_text,
                history=history,
                persona=persona,
                busy_note=busy_note,
                sender_name=full_name,
            )
            await event.reply(reply_text)
            db.save_message(
                chat_id=chat_id,
                direction="out",
                content=reply_text,
                msg_type="text",
            )

    # --- Ixtiyoriy boshqaruv boti (@BotFather token orqali) ---
    bot_client: TelegramClient | None = None
    if config.bot_token:
        try:
            bot_session = str(config.session_dir / "jarvis_bot")
            bot_client = TelegramClient(bot_session, config.api_id, config.api_hash)
            await bot_client.start(bot_token=config.bot_token)
            bot_me = await bot_client.get_me()
            logger.info("Boshqaruv boti ishga tushdi: @%s", bot_me.username)

            @bot_client.on(events.NewMessage(incoming=True))
            async def control_bot_handler(event):
                if event.sender_id != owner_id:
                    return
                text = (event.raw_text or "").strip()
                cmd, _, arg = text.partition(" ")
                cmd = cmd.lower().split("@")[0]
                arg = arg.strip()

                if cmd in {"/start", "/help"}:
                    await event.reply(
                        "🤖 Jarvis boshqaruv paneli\n\n"
                        "/status — Umumiy holat va baza hajmi\n"
                        "/on — Avto-javobni yoqish\n"
                        "/off — Avto-javobni o'chirish\n"
                        "/voice_on — Ovozli javobni yoqish\n"
                        "/voice_off — Ovozli javobni o'chirish\n"
                        "/recent — Oxirgi 8 ta xabar (ovoz transkriptlari bilan)\n"
                        "/persona <matn> — Yordamchi xarakterini o'zgartirish\n"
                        "/note <matn> — Vaqtinchalik holat eslatmasi (clear — tozalash)\n"
                        "/stats — Statistika\n"
                        "/cleanup — Eski xabarlar va vaqtinchalik fayllarni tozalash"
                    )
                elif cmd in {"/status", "/stats"}:
                    await event.reply(_format_status(db, ai, config.retention_days))
                elif cmd == "/on":
                    db.set_setting("auto_reply", "1")
                    await event.reply("✅ Avto-javob YOQILDI.")
                elif cmd == "/off":
                    db.set_setting("auto_reply", "0")
                    await event.reply("⏸ Avto-javob O'CHIRILDI.")
                elif cmd == "/voice_on":
                    db.set_setting("voice_reply", "1")
                    await event.reply("🎙 Ovozli javoblar YOQILDI.")
                elif cmd == "/voice_off":
                    db.set_setting("voice_reply", "0")
                    await event.reply("🔇 Ovozli javoblar O'CHIRILDI.")
                elif cmd == "/recent":
                    rows = db.get_recent_dialogs(limit=8)
                    if not rows:
                        await event.reply("Hozircha bazada xabarlar yo'q.")
                        return
                    lines = ["🕘 Oxirgi xabarlar:"]
                    for r in rows:
                        arrow = "⬅️" if r["direction"] == "in" else "➡️"
                        kind = "🎙" if r["msg_type"] in {"voice", "audio"} else "💬"
                        name = r["full_name"] or str(r["chat_id"])
                        snippet = r["content"][:100].replace("\n", " ")
                        lines.append(f"{arrow} {kind} {name}: {snippet}")
                    await event.reply("\n".join(lines))
                elif cmd == "/persona":
                    if not arg:
                        current = db.get_setting("persona", config.default_persona)
                        await event.reply(f"Hozirgi persona:\n{current}\n\nO'zgartirish: /persona <yangi matn>")
                    else:
                        db.set_setting("persona", arg)
                        await event.reply("✅ Yangi persona saqlandi!")
                elif cmd == "/note":
                    if arg.lower() in {"clear", "tozalash", ""}:
                        db.set_setting("busy_note", "")
                        await event.reply("🧹 Holat eslatmasi tozalandi.")
                    else:
                        db.set_setting("busy_note", arg)
                        await event.reply(f"📝 Holat eslatmasi saqlandi:\n{arg}")
                elif cmd == "/cleanup":
                    deleted_msgs = db.cleanup_old_messages(config.retention_days)
                    deleted_tmp = clear_tmp_dir(config.tmp_dir)
                    stats = db.get_stats()
                    await event.reply(
                        f"🧹 Tozalash yakunlandi:\n"
                        f"• Eski xabarlar: {deleted_msgs}\n"
                        f"• Vaqtinchalik fayllar: {deleted_tmp}\n"
                        f"• Baza hajmi: {stats['db_size_kb']} KB"
                    )
        except AccessTokenInvalidError:
            logger.error(
                "TELEGRAM_BOT_TOKEN noto'g'ri yoki bekor qilingan! "
                "Userbot ishlashda davom etadi, bot tokenini .env da yangilang."
            )
            bot_client = None
        except Exception:
            logger.exception("Boshqaruv botini ishga tushirishda xatolik. Userbot davom etadi.")
            bot_client = None

    logger.info("Jarvis to'liq ishga tushdi! To'xtatish uchun Ctrl+C bosing.")
    tasks = [user_client.run_until_disconnected()]
    if bot_client is not None:
        tasks.append(bot_client.run_until_disconnected())
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        logger.info("Jarvis to'xtatildi.")
