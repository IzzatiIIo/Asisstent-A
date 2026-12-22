# Telegram Jarvis — Shaxsiy AI Yordamchi

Bu loyiha sizning Telegram akkauntingizga kelgan **matnli** va **ovozli** xabarlarga o'rningizga aqlli javob qaytaradigan shaxsiy yordamchi (**Userbot + Boshqaruv Boti**).

## Asosiy imkoniyatlar
- **Shaxsiy yordamchi (Telethon Userbot):** Sizga shaxsiy xabar yozganlarga Google Gemini yordamida sizning o'rningizga javob beradi.
- **Ovozli xabarlarni tushunish va ovoz bilan javob berish:** Kelgan ovozli xabarlarni Gemini bevosita tinglaydi, matnga aylantiradi (transkript qiladi) va `edge-tts` yordamida o'zbek, rus yoki ingliz tilida ovozli javob qaytaradi.
- **Disk joyini tejaydigan SQLite baza (`data/jarvis.db`):** Audio fayllar diskda saqlanmaydi (darhol o'chiriladi). Bazada faqat kontaktlar, matnlar va ovozli xabarlar transkripti saqlanadi.
- **Boshqaruv boti:** Telegram'dagi shaxsiy botingiz orqali yordamchini yoqish/o'chirish, statistikani ko'rish, persona va holat eslatmasini o'zgartirish mumkin.

## O'rnatish va ishga tushirish

1. **Kutubxonalarni o'rnating:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **`.env` faylini tekshiring:**
   - [Google AI Studio](https://aistudio.google.com/apikey) dan Gemini API kalitini oling va `.env` ichidagi `GEMINI_API_KEY=...` qatoriga qo'ying.
   - Xavfsizlik uchun `@BotFather` orqali eski bot tokenini `/revoke` qilib yangilang va `.env` dagi `TELEGRAM_BOT_TOKEN` ni yangilab qo'ying.

3. **Dasturni ishga tushiring:**
   ```powershell
   python main.py
   ```
   Birinchi marta ishga tushirganingizda Telegram telefon raqamingiz va kirish kodini (agar bor bo'lsa, 2FA parolingizni) so'raydi. Shundan keyin sessiya `data/jarvis_user.session` faylida saqlanadi.

## Ovozli xabar "pufakcha" (voice bubble) sifatida yuborilishi uchun (ixtiyoriy)
Kompyuteringizga `ffmpeg` o'rnatilgan bo'lsa, dastur ovozli javoblarni avtomatik ravishda OGG/Opus formatida haqiqiy ovozli xabar qilib yuboradi. `ffmpeg` bo'lmasa ham audio javob MP3 sifatida muammosiz yuboriladi.

## Buyruqlar

### Userbot ichida (o'zingiz yozasiz):
- `.status` — Holat va baza hajmi
- `.on` / `.off` — Avto-javobni yoqish / o'chirish
- `.voice on` / `.voice off` — Ovozli javobni yoqish / o'chirish
- `.pause` / `.resume` — Joriy chatda avto-javobni to'xtatish / davom ettirish
- `.note <matn>` — Vaqtinchalik eslatma (masalan: `.note Hozir darsdaman`)
- `.cleanup` — Eski xabarlar va vaqtinchalik fayllarni tozalash

### Boshqaruv botida:
- `/start` — Buyruqlar ro'yxati
- `/status`, `/stats`, `/recent`, `/on`, `/off`, `/voice_on`, `/voice_off`, `/persona <matn>`, `/note <matn>`, `/cleanup`

## Xavfsizlik
- `.env`, `data/*.session` va `data/*.db` fayllarini hech qachon GitHub'ga yuklamang (`.gitignore` allaqachon sozlangan).
